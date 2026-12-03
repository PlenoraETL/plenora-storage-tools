"""Compare complete fixture transfer campaigns from the same measured environment."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import strict_json
import math
from fixture_connections import BUFFERED, PROVIDERS
from pathlib import Path
import sys
from statistics import median
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
# Exit code of an unreliable measurement, distinct from a regression (1).
UNRELIABLE_EXIT = 3


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_transfers(report, binary, *, size, workers, rounds, spool_uploads=False, paired_allowed=False):
    """A complete transfer campaign of the given binary, size and concurrency, within the memory policy."""
    require(report.get('spool_uploads', False) is spool_uploads, 'transfer upload strategy differs')
    require(paired_allowed or 'paired_measurement' not in report, 'transfer report declares an unexpected pairing')
    require(report['status'] == 'PASS' and report['binary_sha256'] == binary,
            'transfer evidence failed or describes another binary')
    require(report['platform'] == 'linux' and report['payload_bytes'] == size
            and report['workers'] == workers and report['rounds'] >= rounds,
            'transfer campaign does not meet the required size/concurrency')
    require(0 < report['rss_limit_bytes'] <= 256 * 1024**2, 'transfer memory policy was weakened')
    expected = Counter({(p, r): workers for p in PROVIDERS for r in range(report['rounds'])})
    actual = Counter((row['provider'], row['round']) for row in report['results'])
    require(actual == expected, 'transfer campaign omitted or duplicated provider rounds')
    for row in report['results']:
        bounded = not spool_uploads and row['provider'] in BUFFERED and size > 64 * 1024**2
        mode = ('documented_limit_preserves_destination' if bounded else
                'buffered_roundtrip' if row['provider'] in BUFFERED else 'streaming_roundtrip')
        if spool_uploads and row['provider'] in BUFFERED:
            mode = 'private_file_roundtrip'
        require(row['status'] == 'PASS' and row['payload_bytes'] == size and row['mode'] == mode,
                'transfer outcome differs from the declared provider guarantee')
        operations = Counter(m['operation'] for m in row['measurements'])
        minimum = {'test': 1, 'put': 2 if bounded else 1, 'get': 1, 'delete': 2}
        if not bounded:
            minimum.update(stat=1, copy=1)
        if row['provider'] == 's3' and size > 64 * 1024**2:
            minimum.update(put=2, stat=2)
        require(all(operations[k] >= v for k, v in minimum.items()), 'transfer measurements are incomplete')
        for measure in row['measurements']:
            require(measure['status'] == 'PASS'
                    and 0 < measure['peak_rss_bytes'] <= report['rss_limit_bytes']
                    and measure['elapsed_seconds'] > 0, 'invalid transfer measurement')


def compare(baseline, candidate, binary, policy):
    for report in (baseline, candidate):
        require(str(UUID(report['campaign_id'])) == report['campaign_id'], 'invalid performance campaign identity')
        validate_transfers(report, report['binary_sha256'], size=1024**2, workers=4,
                           rounds=policy['minimum_rounds'], paired_allowed=True)
        require(report['dirty'] is False and len(report['source_revision']) == 40,
                'performance campaigns require clean identified source')
    require(candidate['binary_sha256'] == binary, 'performance used another candidate binary')
    require(baseline['campaign_id'] != candidate['campaign_id'], 'performance baseline and candidate must be separate campaigns')
    require(baseline['environment'] == candidate['environment'] and candidate['environment'],
            'performance environments differ')
    require(set(candidate['environment']) == {'machine', 'kernel', 'cpu_count', 'cpu_model', 'fixture_sha256'},
            'performance environment is incomplete')
    require(baseline['rounds'] == candidate['rounds'], 'performance sample counts differ')
    # A paired run measures both binaries alternately; its two reports must
    # name each other and record the ABBA order of their rounds and providers.
    # Reports without the field, as earlier campaigns produced, compare as before.
    from fixture_connections import PROVIDERS
    from performance_order import validate_pairing
    paired = validate_pairing(baseline, candidate, PROVIDERS)

    def samples(report):
        result = defaultdict(list)
        for row in report['results']:
            for measure in row['measurements']:
                for metric in ('elapsed_seconds', 'peak_rss_bytes'):
                    value = measure[metric]
                    require(math.isfinite(value) and value > 0, 'invalid performance sample')
                    result[(row['provider'], measure['operation'], metric)].append(value)
        return result

    # Validate even excluded samples: warmup is not an escape from correctness,
    # finite timing or RSS limits. Keep the raw reports for pairing validation.
    for report in (baseline, candidate):
        samples(report)
    warmup = 0
    if paired and policy['schema_version'] >= 3:
        warmup = policy['paired_warmup_rounds']
        require(type(warmup) is int and warmup > 0 and warmup % 4 == 0,
                'invalid warmup policy')
        for report in (baseline, candidate):
            require(type(report.get('warmup_rounds')) is int and report['warmup_rounds'] == warmup,
                    'performance warmup differs from policy')
            require(report['rounds'] - warmup >= policy['minimum_paired_measurement_rounds'],
                    'performance measured rounds are incomplete')
    else:
        require(all(report.get('warmup_rounds', 0) == 0 for report in (baseline, candidate)),
                'warmup requires the paired performance policy')

    def measurement(report):
        return dict(report, rounds=report['rounds'] - warmup,
                    results=[dict(row, round=row['round'] - warmup) for row in report['results']
                             if row['round'] >= warmup])

    baseline, candidate = measurement(baseline), measurement(candidate)
    old, new = samples(baseline), samples(candidate)
    require(old.keys() == new.keys(), 'performance operation inventory differs')
    results = []
    for key in sorted(old):
        require(len(old[key]) == len(new[key]) and len(new[key]) >= policy['minimum_rounds'],
                'performance samples are incomplete')
        for statistic in (('median', 'p95') if key[2] == 'elapsed_seconds' else ('maximum',)):
            def measure(values):
                return (median(values) if statistic == 'median' else max(values) if statistic == 'maximum'
                        else sorted(values)[math.ceil(len(values) * .95) - 1])
            previous, current = measure(old[key]), measure(new[key])
            limit = policy['maximum_regression_percent'][statistic]
            delta = (current / previous - 1) * 100
            absolute = (policy['minimum_timing_budget_seconds'][statistic]
                        if key[2] == 'elapsed_seconds' else 0)
            require(math.isfinite(absolute) and absolute >= 0, 'invalid absolute performance budget')
            allowed = previous + max(previous * limit / 100, absolute)
            results.append(dict(provider=key[0], operation=key[1], metric=key[2], statistic=statistic,
                                baseline=previous, candidate=current, regression_percent=delta,
                                allowed_maximum=allowed,
                                status='PASS' if current <= allowed else 'FAIL'))
    status = 'PASS' if all(r['status'] == 'PASS' for r in results) else 'FAIL'
    comparison = {'status': status, 'binary_sha256': binary, 'policy': policy, 'results': results}
    if paired:
        comparison['sampling'] = {'warmup_rounds': warmup, 'measured_rounds': baseline['rounds']}
        stability = [row for report, role in ((baseline, 'baseline'), (candidate, 'candidate'))
                     for row in stability_checks(report, role, policy)]
        comparison['stability'] = stability
        if any(row['status'] != 'STABLE' for row in stability):
            # Not a verdict on the candidate: the environment changed during
            # the measurement, so neither PASS nor a regression can be read.
            comparison['status'] = UNRELIABLE
    return comparison


UNRELIABLE = 'UNRELIABLE'


def stability_checks(report, role, policy):
    """Median elapsed time of each provider and operation in the first and in
    the second half of the rounds, for one binary of a paired run.

    The allowance is `stability_allowance` of the policy: half of the median
    budget (5 %) with the comparison's own 10 ms floor. A binary that moves
    more than that against itself during the run means the environment moved,
    and ABBA balances a drift but not a jump between the two runs of a pair.
    The policy file records why the floor is 10 ms and not 5 ms.
    """
    halves = defaultdict(lambda: ([], []))
    middle = report['rounds'] / 2
    for row in report['results']:
        for measure in row['measurements']:
            halves[(row['provider'], measure['operation'])][row['round'] >= middle].append(measure['elapsed_seconds'])
    percent = policy['stability_allowance']['median_percent']
    floor = policy['stability_allowance']['minimum_seconds']
    checks = []
    for (provider, operation), (first, second) in sorted(halves.items()):
        early, late = median(first), median(second)
        allowance = max(early * percent / 100, floor)
        checks.append({'role': role, 'provider': provider, 'operation': operation, 'first_half': early,
                       'second_half': late, 'allowance': allowance,
                       'status': 'STABLE' if abs(late - early) <= allowance else 'UNSTABLE'})
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text('{"status": "RUNNING"}\n')
    report = {'status': 'FAIL'}
    try:
        baseline, candidate = (strict_json.loads(path.read_bytes()) for path in (args.baseline, args.candidate))
        policy = strict_json.loads((ROOT / 'scripts/performance-policy.json').read_text())
        report = compare(baseline, candidate, candidate['binary_sha256'], policy)
        report['baseline_sha256'] = hashlib.sha256(args.baseline.read_bytes()).hexdigest()
        report['candidate_sha256'] = hashlib.sha256(args.candidate.read_bytes()).hexdigest()
    finally:
        args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    if report['status'] == UNRELIABLE:
        print('performance measurement unreliable: a binary changed against itself between the first and the '
              'second half of the run; repeat the campaign on a stable host', file=sys.stderr)
        raise SystemExit(UNRELIABLE_EXIT)
    if report['status'] != 'PASS':
        raise SystemExit('performance regression budget exceeded')


if __name__ == '__main__':
    main()
