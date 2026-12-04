"""Dependency requirements: exact pins where they matter, lines elsewhere.

Family rule (2026-12-05): the lock is the pin. A registry dependency states a
full `x.y.z` line; the exact `=x.y.z` form is required for the family
interfaces (`[[interfaces]]` of the shared policy in `.ci/plenora-dependencies/`),
with the reviewed public-boundary exceptions declared as a deviation. Python
requirement files and the SDK build backend stay exact: pip resolves anything
unlisted at install time."""
import json
import strict_json
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[1]
EXACT = re.compile(r'=\d+\.\d+\.\d+(?:[-+][0-9A-Za-z.-]+)?')
COMPATIBLE = re.compile(r'\d+\.\d+\.\d+')
PYTHON_PIN = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]*==[0-9][0-9A-Za-z.+!-]*')


def dependencies(document, prefix=''):
    for section, value in document.items():
        if not isinstance(value, dict):
            continue
        if section in {'dependencies', 'dev-dependencies', 'build-dependencies'}:
            for name, spec in value.items():
                yield prefix + section, name, spec
        elif section in {'workspace', 'target'} or prefix.startswith('target.'):
            yield from dependencies(value, prefix + section + '.')


def check_manifest(document, *, workspace=False, exceptions=(), interfaces=frozenset()):
    """Registry dependencies only (no git); interfaces exact, the others a full
    `x.y.z` line (the lock is the pin); a reviewed workspace exception may keep an
    interface on a line."""
    errors = []
    for section, name, spec in dependencies(document):
        if isinstance(spec, dict) and (spec.get('workspace') or 'path' in spec):
            continue
        version = spec if isinstance(spec, str) else spec.get('version', '')
        crate = spec.get('package', name) if isinstance(spec, dict) else name
        if EXACT.fullmatch(version):
            continue
        if crate not in interfaces and COMPATIBLE.fullmatch(version):
            continue
        if workspace and section == 'workspace.dependencies' and name in exceptions and COMPATIBLE.fullmatch(version):
            continue
        errors.append(f'{section}.{name}: ' + ('exact version pin required' if crate in interfaces else 'full x.y.z line required'))
    return errors


DEVIATION_FIELDS = ('id', 'rule', 'scope', 'hazard', 'reentry')


def check_deviation(deviation):
    """The range exception is a declared deviation: rule, scope, hazard and
    re-entry condition are all stated."""
    if not isinstance(deviation, dict):
        return ['dependency-policy.json: deviation required for compatible requirements']
    return [f'dependency-policy.json: deviation.{field} required' for field in DEVIATION_FIELDS
            if not (isinstance(deviation.get(field), str) and deviation[field].strip())]


def check_range_motivations(text, names, deviation_id):
    """Each compatible requirement has its motivation next to it: a comment
    block immediately above the entry that names the declared deviation."""
    errors = []
    lines = text.splitlines()
    section = ''
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith('['):
            section = stripped
            continue
        name = stripped.split('=', 1)[0].strip()
        if section != '[workspace.dependencies]' or name not in names or '=' not in stripped:
            continue
        block = []
        above = index - 1
        while above >= 0 and lines[above].strip().startswith('#'):
            block.append(lines[above].strip().lstrip('#').strip())
            above -= 1
        comment = ' '.join(reversed(block))
        if deviation_id not in comment or len(comment.replace(deviation_id, '')) < 40:
            errors.append(f'Cargo.toml: {name}: motivation naming {deviation_id} required next to the range')
    return errors


def check_python_pins(name, requirements):
    """Every entry is an exact `name==version`; transitive dependencies are
    listed explicitly, since pip resolves anything unlisted at install time."""
    return [f'{name}: {requirement!r}: exact version pin required'
            for requirement in requirements if not PYTHON_PIN.fullmatch(requirement)]


def main():
    policy = strict_json.loads((ROOT / 'scripts/dependency-policy.json').read_text())
    exceptions = set(policy['compatible_workspace_requirements'])
    manifest_text = (ROOT / 'Cargo.toml').read_text(encoding='utf-8')
    workspace = tomllib.loads(manifest_text)
    if not exceptions <= set(workspace['workspace']['dependencies']):
        raise ValueError('stale dependency exception')
    deviation = policy.get('deviation')
    failures = check_deviation(deviation) if exceptions else []
    if exceptions and not failures:
        failures.extend(check_range_motivations(manifest_text, exceptions, deviation['id']))
    family = tomllib.loads((ROOT / '.ci/plenora-dependencies/plenora-dependencies.toml').read_text(encoding='utf-8'))
    interfaces = {item['crate'] for item in family.get('interfaces', [])}
    manifests = [ROOT / 'Cargo.toml', *sorted((ROOT / 'crates').glob('*/Cargo.toml')),
                 ROOT / 'fuzz/Cargo.toml']
    for path in manifests:
        failures.extend(f'{path.relative_to(ROOT)}: {error}' for error in check_manifest(
            tomllib.loads(path.read_text()), workspace=path == ROOT / 'Cargo.toml', exceptions=exceptions,
            interfaces=interfaces))
    for path in sorted((ROOT / 'scripts').glob('requirements-*.txt')):
        lines = [line.strip() for line in path.read_text().splitlines()]
        failures.extend(check_python_pins(path.relative_to(ROOT).as_posix(), [line for line in lines if line]))
    pyproject = tomllib.loads((ROOT / 'crates/plenora-storage-py/pyproject.toml').read_text())
    failures.extend(check_python_pins('crates/plenora-storage-py/pyproject.toml build-system',
                                      pyproject['build-system']['requires']))
    if failures:
        raise SystemExit('\n'.join(failures))
    print('PASS dependency requirements: interfaces exact, lines elsewhere, Python exact')


if __name__ == '__main__':
    main()
