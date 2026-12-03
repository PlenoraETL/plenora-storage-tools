"""Verify artifact manifests, checksums and available qualification digests."""
import argparse
import hashlib
import json
import strict_json
from pathlib import Path
import sys
from versioning import parse_version
from package_cli import verify_archive
from package_source import content_digest
from check_packages import classify_member, verify_distribution
from qualify_local_faults import validate_report as validate_local_faults
from release_scope import validate_scope

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'contracts/upstream'))
from conformance_checks import adoption_errors


def validate_identity(folder, manifest):
    if manifest['version'] != folder.parent.name:
        raise ValueError('manifest version differs from the release directory')
    parse_version(manifest['version'])
    if manifest['target'] != folder.name or folder.name not in {
        'x86_64-pc-windows-msvc', 'x86_64-unknown-linux-gnu'
    }:
        raise ValueError('manifest target differs from its supported platform directory')


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def main():
    if not __debug__:
        raise RuntimeError('release verification cannot run with Python optimization enabled')
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path, help='A version directory under dist/')
    args = parser.parse_args()
    manifests = sorted(args.directory.glob('*/release-manifest.json'))
    assert manifests, 'no release manifests'
    sources = set()
    source_contents = set()
    results = []
    for path in manifests:
        folder = path.parent
        manifest = strict_json.loads(path.read_text())
        validate_identity(folder, manifest)
        sources.add(manifest['source_sha256'])
        sums = {}
        for line in (folder / 'SHA256SUMS').read_text().splitlines():
            expected, name = line.split('  ', 1)
            assert Path(name).name == name and name not in sums, 'invalid checksum entry'
            actual = digest(folder / name)
            assert actual == expected, f'checksum mismatch: {name}'
            sums[name] = actual
        assert set(sums) == {'release-manifest.json'} | {item['name'] for item in manifest['artifacts']}
        for item in manifest['artifacts']:
            path = folder / item['name']
            if path.name.endswith(('.crate', '.whl', '.tar.gz', '.zip')):
                verify_distribution(path)  # exact inventory and content of the archive
            elif path.name in ('plenora-storage', 'plenora-storage.exe'):
                pass  # the executable is compared byte for byte with the CLI archive below
            else:
                classify_member(path.read_bytes(), path.name)  # build report: UTF-8 text without private material
            assert sums[item['name']] == item['sha256'], item['name']
            assert (folder / item['name']).stat().st_size == item['size'], item['name']
        if parse_version(manifest['version']).requires((1, 0, 0)):
            validate_scope(manifest['qualification_scope'])
            binary = 'plenora-storage.exe' if 'windows' in manifest['target'] else 'plenora-storage'
            extension = '.zip' if 'windows' in manifest['target'] else '.tar.gz'
            archive = f"plenora-storage-{manifest['version']}-{manifest['target']}{extension}"
            assert archive in sums, 'missing platform CLI archive'
            verify_archive(folder / archive, folder / binary)
            source_report = strict_json.loads((folder / 'source-consumer.json').read_text())
            assert source_report['status'] == 'PASS'
            assert source_report['source_revision'] == manifest['source_revision']
            assert sums[source_report['archive']] == source_report['archive_sha256']
            source_contents.add(content_digest(folder / source_report['archive']))
            assert sums['source-consumer.log'] == source_report['log_sha256']
        if parse_version(manifest['version']).requires((0, 2, 1)):
            sbom = strict_json.loads((folder / 'storage-sbom.cdx.json').read_text())
            assert sbom['bomFormat'] == 'CycloneDX' and sbom['specVersion'] == '1.6'
            for component in sbom['components']:
                if component['type'] == 'file':
                    assert component['hashes'] == [{'alg': 'SHA-256', 'content': sums[component['name']]}]
            python_report = strict_json.loads((folder / 'python-tests.json').read_text())
            assert python_report['status'] == 'PASS'
            assert sums[python_report['wheel']] == python_report['wheel_sha256']
            assert sums['python-tests.log'] == python_report['tests_log_sha256']
        adoption = strict_json.loads((folder / 'adoption-manifest-v4.json').read_text())
        assert adoption['schema_version'] == 4 and not adoption_errors(adoption)
        for artifact in adoption['artifacts']:
            name = artifact['name']
            if name == 'plenora-storage-runtime-binding':
                name = f"plenora-storage-core-{manifest['version']}.crate"
            assert artifact['version'] == manifest['version']
            assert artifact['digest'] == 'sha256:' + sums[name], name
        qualification_path = folder / 'qualification.json'
        if qualification_path.exists():
            qualification = strict_json.loads(qualification_path.read_text())
            binary = 'plenora-storage.exe' if 'windows' in manifest['target'] else 'plenora-storage'
            assert qualification['binary_sha256'] == sums[binary], 'qualification binary differs'
        for name in ['extended-qualification.json', 'extended-regressions.json', 'cli-regressions.json',
                     'commit-faults.json', 'spooled-qualification.json', 'spooled-regressions.json']:
            report_path = folder / name
            if report_path.exists():
                report = strict_json.loads(report_path.read_text())
                binary = 'plenora-storage.exe' if 'windows' in manifest['target'] else 'plenora-storage'
                assert report['binary_sha256'] == sums[binary], f'{name}: binary differs'
        local_faults_path = folder / 'local-faults.json'
        if local_faults_path.exists():
            binary = 'plenora-storage.exe' if 'windows' in manifest['target'] else 'plenora-storage'
            validate_local_faults(strict_json.loads(local_faults_path.read_text()), sums[binary])
        spooled_faults_path = folder / 'spooled-local-faults.json'
        if spooled_faults_path.exists():
            binary = 'plenora-storage.exe' if 'windows' in manifest['target'] else 'plenora-storage'
            validate_local_faults(strict_json.loads(spooled_faults_path.read_text()), sums[binary], spool_uploads=True)
        results.append({'target': manifest['target'], 'artifacts': len(manifest['artifacts']),
                        'qualification_present': qualification_path.exists(), 'status': 'PASS'})
    assert len(sources) == 1, 'source snapshots differ across targets'
    assert len(source_contents) <= 1, 'source archive contents differ across targets'
    print(json.dumps({'source_sha256': sources.pop(), 'results': results}, indent=2))


if __name__ == '__main__':
    main()
