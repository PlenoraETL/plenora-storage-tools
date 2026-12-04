"""Piano eseguibile condiviso da qualifica, CI e gruppi.

I workflow custodiscono provisioning, fixture Docker, matrici e campagne; qui
si dichiarano comandi, ambienti e rinvii. Nessun comando viene indovinato dai
blocchi shell dei workflow.
"""
from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]

GRUPPI = {
    'rust': {'cargo-fetch', 'fmt', 'clippy', 'clippy-all-features', 'anti-panic', 'workspace',
             'build-cli', 'check-features', 'rust-docs', 'sbom', 'sbom-check', 'sbom-qualifica',
             'sbom-qualifica-check', 'source-bundle'},
    'statici': set(),
}
# Su Windows il checkout con autocrlf cambia i byte dei sorgenti: l'inventario esatto dei pacchetti
# (check_packages) si verifica su Linux, dove nascono gli archivi pubblicati.
GRUPPI['windows'] = GRUPPI['rust'] | {'sdk-offline'}

# Comandi statici: nessuna build, rete o misura sostituita da uno snapshot.
STATIC = [
    ['check_comments.py'],
    ['check_dependencies.py'],
    ['check_docs.py'],
    ['check_contract_adoption.py'],
    ['check_python_version.py', '--runtime'],
    ['check_test_layout.py'],
    ['code_size.py', '--check'],
    ['check_packages.py'],
    ['verifica_policy.py'],
]

# Rinvii per ambiente: Docker, toolchain nightly, matrici e campagne restano nei workflow.
AMBIENTI_CI = (
    '.github/workflows/ci.yml:qualifica[0]',
    '.github/workflows/notturno.yml:windows[0]',
    '.github/workflows/notturno.yml:python-compatibility-windows[0]',
    '.github/workflows/ci.yml:python-compatibility[0]',
    '.github/workflows/notturno.yml:coverage[0]',
    '.github/workflows/notturno.yml:parser-fuzz[0]',
    '.github/workflows/notturno.yml:dipendenze[0]',
    '.github/workflows/notturno.yml:conformance[0]',
    '.github/workflows/notturno.yml:windows-native[0]',
    '.github/workflows/lunghe.yml:transfers[0]',
    '.github/workflows/lunghe.yml:disk-pressure[0]',
    '.github/workflows/lunghe.yml:parser-fuzz[0]',
    '.github/workflows/release.yml:linux[0]',
    '.github/workflows/release.yml:windows[0]',
    '.github/workflows/release.yml:python-compatibility[0]',
    '.github/workflows/release.yml:native-components[0]',
    '.github/workflows/release.yml:pubblicazione[0]',
)


def piano(rigenera=False):
    py = sys.executable
    commands = []

    def add(name, args, env=None, deferred=None):
        commands.append(dict(gate=name, argv=args, ambiente=env or {}, motivo=deferred))

    add('cargo-fetch', ['cargo', 'fetch', '--locked'])
    add('fmt', ['cargo', 'fmt', '--all', '--', '--check'])
    add('clippy', ['cargo', 'clippy', '--workspace', '--all-targets', '--locked', '--', '-D', 'warnings'])
    add('clippy-all-features', ['cargo', 'clippy', '--workspace', '--all-targets', '--all-features', '--locked', '--', '-D', 'warnings'])
    add('anti-panic', [py, 'scripts/check_anti_panic.py'])
    add('workspace', ['cargo', 'test', '--workspace', '--locked'])
    add('build-cli', ['cargo', 'build', '--locked', '-p', 'plenora-storage-cli'])
    add('check-features', [py, 'scripts/check_features.py'])
    add('rust-docs', [py, 'scripts/check_rust_docs.py'])
    add('packages-build', [py, 'scripts/check_packages.py', '--build'])
    add('sdk-offline', [py, 'scripts/build_python.py', '--debug'])
    # Piano piatto: qualifica e' l'unico runner, anche per la discovery.
    for path in discover_tests(ROOT):
        name = 'self-test/' + path.relative_to(ROOT).as_posix()
        add(name, [py, '-m', 'unittest', 'discover', '-s', 'scripts/tests', '-p', path.name])
        GRUPPI['statici'].add(name)
    for command in STATIC:
        name = 'statico/' + command[0]
        add(name, [py, 'scripts/' + command[0], *command[1:]])
        GRUPPI['statici'].add(name)
    add('sbom', [py, 'scripts/render_sbom.py', 'target/storage-sbom.cdx.json'])
    add('sbom-check', [py, 'scripts/render_sbom.py', 'target/storage-sbom.cdx.json', '--check'])
    add('sbom-qualifica', [py, 'scripts/render_sbom.py', 'target/qualification-sbom.cdx.json', '--qualification'])
    add('sbom-qualifica-check', [py, 'scripts/render_sbom.py', 'target/qualification-sbom.cdx.json', '--qualification', '--check'])
    add('source-bundle', [py, 'scripts/package_source.py'])
    add('deny', ['cargo', 'deny', '--locked', 'check'],
        deferred='Workflow notturno: dipendenze (cargo-audit, cargo-deny, audit del fork SMB)')
    add('fuzz-replay', [py, 'scripts/fuzz_parsers.py', '--seconds', '0'],
        deferred='Workflow notturno: parser-fuzz (toolchain nightly in Docker)')
    add('coverage', ['bash', 'scripts/coverage.sh'],
        deferred='Workflow notturno: coverage (fixture Docker)')
    for job in AMBIENTI_CI:
        commands.append(dict(gate='ambiente/' + job, ambiente={},
            motivo='Docker, matrice, toolchain o campagna: ' + job,
            comando='Workflow: ' + job))
    return commands


def discover_tests(root: Path) -> list[Path]:
    """Discovery di scripts/tests/test_*.py; nessun elenco nominale da aggiornare."""
    return sorted((root / 'scripts/tests').glob('test_*.py'))
