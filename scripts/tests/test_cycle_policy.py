"""Adversarial cycle and work-budget oracles; discovered by product-quality CI."""
from copy import deepcopy
from pathlib import Path
import sys
import json
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from soak_policy import POLICY, analyze, validate_calibration, validate_cycles
from copy import deepcopy
from fixture_connections import PROVIDERS

WHEEL = 'c' * 64


def soak():
    from soak_policy import POLICY, analyze
    resources = dict(rss_bytes=1000, threads=4, file_descriptors=10, temporary_files=0)
    samples = [resources.copy() for _ in range(POLICY['cycles'])]
    return dict(schema_version=2, policy=deepcopy(POLICY), status='PASS', wheel_sha256=WHEEL,
                version='1.0.0rc1', elapsed_seconds=1, workers=4, completed_cycles=POLICY['cycles'],
                warmup_completed=POLICY['warmup_cycles'], providers=list(PROVIDERS), samples=samples,
                cycle_matrix=[[dict(mode='buffered', provider=p, workers=4, resources=resources.copy()) for p in PROVIDERS] for _ in samples],
                lifecycle=[[dict(mode='buffered', cancel_phase='resolver', **{k: resources.copy() for k in ('close_before', 'close_after', 'cancel_before', 'cancel_after')})] for _ in samples],
                warmup_lifecycle=[dict(mode='buffered', cancel_phase='resolver', close_after=resources.copy(), cancel_after=resources.copy())],
                after_warmup=resources.copy(), analysis=analyze(samples), before_open=resources.copy(), after_close=resources.copy(),
                after_cancel=resources.copy(), after_provider={p: resources.copy() for p in PROVIDERS})


class CyclePolicyTests(unittest.TestCase):
    def real_replay(self):
        fixture = json.loads((Path(__file__).parent / 'fixtures/soak-campaign-4.0.0-resources.json').read_text())
        report = fixture['report']
        report['policy'] = deepcopy(POLICY)
        report['after_warmup'] = deepcopy(report['samples'][0])
        report['warmup_lifecycle'] = deepcopy(report['lifecycle'][0])
        return report

    def test_real_campaign_resources_pass_with_explicit_replay_reference(self):
        report = self.real_replay()
        validate_cycles(report)
        self.assertEqual(analyze(report['samples'])['rss_bytes']['window_growth'], 1306624)
        self.assertGreater(report['after_close']['rss_bytes'] - report['before_open']['rss_bytes'], 16 * 1024**2)

    def test_real_lifecycle_accumulation_fails_in_each_mode_and_phase(self):
        for mode in range(2):
            for phase in ('close', 'cancel'):
                for key, step in [('rss_bytes', 1024**2), ('file_descriptors', 1), ('threads', 1), ('temporary_files', 1)]:
                    report = self.real_replay()
                    for i, cycle in enumerate(report['lifecycle']):
                        cycle[mode][phase + '_after'][key] += (i + 1) * step
                    with self.subTest(mode=mode, phase=phase, key=key), self.assertRaises(ValueError):
                        validate_cycles(report)

    def test_warmup_references_required_and_temporary_files_always_zero(self):
        for mutate in (lambda r: r.pop('after_warmup'), lambda r: r.pop('warmup_lifecycle'),
                       lambda r: r['warmup_lifecycle'].pop(),
                       lambda r: r['after_warmup'].update(temporary_files=1),
                       lambda r: r['warmup_lifecycle'][0]['close_after'].update(temporary_files=1),
                       lambda r: r['policy'].update(id='storage-sdk-cycles-v1')):
            report = self.real_replay()
            mutate(report)
            with self.assertRaises((KeyError, ValueError)):
                validate_cycles(report)

    def test_stable_pool_allowance_and_final_accumulation(self):
        report = soak()
        for cycle in report['lifecycle']:
            for phase in ('close', 'cancel'):
                cycle[0][phase + '_after']['threads'] += 2
                cycle[0][phase + '_after']['file_descriptors'] += 2
        validate_cycles(report)
        for label in ('after_close', 'after_cancel'):
            for key, step in [('rss_bytes', 16 * 1024**2 + 1), ('threads', 3),
                              ('file_descriptors', 3), ('temporary_files', 1)]:
                bad = deepcopy(report)
                bad[label][key] += step
                with self.subTest(label=label, key=key), self.assertRaises(ValueError):
                    validate_cycles(bad)

    def test_calibration_uses_fixed_warm_reference(self):
        samples = soak()['samples']
        normal = dict(status='PASS', after_warmup=samples[0], samples=samples, analysis=analyze(samples))
        control = dict(status='FAIL', injected_bytes_per_cycle=1024**2,
                       samples=[dict(row, rss_bytes=row['rss_bytes']+i*1024**2) for i, row in enumerate(samples)])
        report = dict(status='PASS', policy=POLICY, normal=[deepcopy(normal) for _ in range(3)], leak_control=control)
        for run in report['normal']:
            for row in run['samples']:
                row['threads'] += 2
                row['file_descriptors'] += 2
            # Avoid sharing the synthetic reference with a measured sample.
            run['after_warmup'] = dict(soak()['samples'][0])
            run['analysis'] = analyze(run['samples'])
        validate_calibration(report)
        for key in ('threads', 'file_descriptors', 'temporary_files'):
            bad = deepcopy(report)
            bad['normal'][0]['samples'][20][key] += 1
            bad['normal'][0]['analysis'] = analyze(bad['normal'][0]['samples']) if key != 'temporary_files' else {}
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_calibration(bad)

    def test_growth_that_fits_old_absolute_budget_is_rejected(self):
        samples = soak()['samples']
        for key, step in [('rss_bytes', 1024**2), ('file_descriptors', 1), ('threads', 1), ('temporary_files', 1)]:
            rows = deepcopy(samples)
            for i, row in enumerate(rows):
                row[key] += i * step
            with self.subTest(resource=key), self.assertRaises(ValueError):
                analyze(rows)


    def test_control_must_detect_real_trend_not_invalid_or_missing_samples(self):
        samples = soak()['samples']
        normal = dict(status='PASS', after_warmup=samples[0], samples=samples, analysis=analyze(samples))
        control = dict(status='FAIL', injected_bytes_per_cycle=1024**2,
                       samples=[dict(row, rss_bytes=row['rss_bytes']+i*1024**2) for i,row in enumerate(samples)])
        report = dict(status='PASS', policy=POLICY, normal=[normal]*3, leak_control=control)
        validate_calibration(report)
        for bad in (samples, samples[:-1], [dict(row, rss_bytes=-1) for row in samples]):
            altered = deepcopy(report)
            altered['leak_control']['samples'] = bad
            with self.assertRaises(ValueError):
                validate_calibration(altered)


if __name__ == '__main__':
    unittest.main()
