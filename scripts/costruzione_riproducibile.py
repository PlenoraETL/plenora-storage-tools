"""The release candidate is rebuilt once more and must give the same bytes.

Given a verified candidate folder (`dist/<version>/<target>`, with its
`release-manifest.json`), this rebuilds in a fresh Cargo target directory the
artifacts that a build produces from the sources alone: the CLI binary, its
archive, the crate archives, the contracts archive and the wheel. Each is
compared by SHA-256 with the candidate's manifest entry. The source bundle
comes from `git archive` of the committed revision and is not rebuilt here;
the qualification reports describe a run, not the sources, and are not
compared. Family rule (2026-12-04): what is published is what could be rebuilt.

    python scripts/costruzione_riproducibile.py dist/4.1.0/x86_64-unknown-linux-gnu
"""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import strict_json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from build_python import build as build_python  # noqa: E402
from package_cli import build as package_cli  # noqa: E402
from archivio import tree_members, write_tar_gz  # noqa: E402


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidate', type=Path, help='dist/<version>/<target> of the verified candidate')
    args = parser.parse_args()
    candidate = args.candidate.resolve()
    manifest = strict_json.loads((candidate / 'release-manifest.json').read_text(encoding='utf-8'))
    version, target = manifest['version'], manifest['target']
    expected = {item['name']: item['sha256'] for item in manifest['artifacts']}
    binary_name = 'plenora-storage.exe' if 'windows' in target else 'plenora-storage'

    target_dir = ROOT / 'target' / 'riproducibile'
    if target_dir.exists():
        shutil.rmtree(target_dir)
    env = dict(os.environ, CARGO_TARGET_DIR=str(target_dir))
    subprocess.run(['cargo', 'build', '--release', '--locked', '--offline', '-p', 'plenora-storage-cli'],
                   cwd=ROOT, check=True, env=env)
    subprocess.run(['cargo', 'package', '--workspace', '--exclude', 'plenora-storage-py', '--locked', '--offline',
                    '--no-verify'], cwd=ROOT, check=True, env=env)

    rebuilt = {}
    with tempfile.TemporaryDirectory(prefix='storage-riproducibile-') as temporary:
        output = Path(temporary)
        binary = output / binary_name
        shutil.copy2(target_dir / 'release' / binary_name, binary)
        rebuilt[binary_name] = digest(binary)
        rebuilt[Path(package_cli(output, binary, version, target)).name] = None
        for crate in sorted((target_dir / 'package').glob(f'*-{version}.crate')):
            rebuilt[crate.name] = digest(crate)
        contracts = output / f'plenora-storage-contracts-{version}.tar.gz'
        write_tar_gz(contracts, tree_members(ROOT / 'contracts', 'contracts'))
        rebuilt[contracts.name] = digest(contracts)
        for path in build_python(output, environment=target_dir / 'python-sdk-test'):
            if path.suffix == '.whl':
                rebuilt[path.name] = digest(path)
        for name in list(rebuilt):
            if rebuilt[name] is None:
                rebuilt[name] = digest(output / name)

    missing = sorted(name for name in rebuilt if name not in expected)
    differing = sorted(name for name in rebuilt if name in expected and expected[name] != rebuilt[name])
    for name in sorted(rebuilt):
        state = 'MISSING' if name in missing else ('DIFFERS' if name in differing else 'same')
        print(f'{rebuilt[name]}  {name}  {state}')
    if missing or differing:
        raise SystemExit('rebuild is not reproducible: ' + ', '.join(missing + differing))
    print(f'PASS rebuild reproducible: {len(rebuilt)} artifacts identical to the candidate')


if __name__ == '__main__':
    main()
