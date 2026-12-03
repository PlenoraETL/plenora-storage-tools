"""Assets of a tag release: shared archives once, platform files per target, exact sums."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_assets

VERSION = '9.9.9'


def tar_gz(members, mtime):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w') as stream:
        for name, data in members:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            stream.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), mtime=mtime)


def build(release, target, *, source_members, wheel_tag, extra=()):
    folder = release / target
    folder.mkdir(parents=True)
    files = {
        f'plenora-storage-core-{VERSION}.crate': tar_gz([('Cargo.toml', b'[package]\n')], mtime=1),
        f'plenora-storage-{VERSION}-source.tar.gz': tar_gz(source_members, mtime=7 if 'windows' in target else 3),
        f'plenora-storage-contracts-{VERSION}.tar.gz': tar_gz([('c.json', b'{}')], mtime=2),
        f'plenora_storage-{VERSION}-{wheel_tag}.whl': b'wheel ' + target.encode(),
        f'plenora-storage-{VERSION}-{target}' + ('.zip' if 'windows' in target else '.tar.gz'): b'cli ' + target.encode(),
        'storage-sbom.cdx.json': json.dumps({'target': target}).encode(),
        'adoption-manifest-v4.json': json.dumps({'adopted': target}).encode(),
        'qualification-sbom.cdx.json': b'{"tools": true}',
        'plenora-storage.exe' if 'windows' in target else 'plenora-storage': b'MZ' + target.encode(),
        'python-tests.json': json.dumps({'passed': target}).encode(),
        'python-tests.log': b'log ' + target.encode(),
        'source-consumer.json': json.dumps({'consumer': target}).encode(),
        'source-consumer.log': b'consumer ' + target.encode(),
    }
    files.update(extra)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    manifest = {'version': VERSION, 'target': target, 'artifacts': [
        {'name': name, 'sha256': hashlib.sha256(data).hexdigest(), 'size': len(data)} for name, data in files.items()]}
    (folder / 'release-manifest.json').write_text(json.dumps(manifest))
    return files


class ReleaseAssetsTests(unittest.TestCase):
    def test_shared_once_platform_files_per_target_and_sums_cover_everything(self):
        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp) / 'dist' / VERSION
            members = [('plenora-storage/README.md', b'# x\n')]
            build(release, release_assets.TARGETS[0], source_members=members, wheel_tag='cp314-abi3-manylinux_2_34_x86_64')
            build(release, release_assets.TARGETS[1], source_members=members, wheel_tag='cp314-abi3-win_amd64')
            output = Path(temp) / 'assets'
            published = release_assets.assemble(release, output)
            names = set(published)
            self.assertEqual(sum(n.endswith('.crate') for n in names), 1)
            self.assertEqual(sum(n.endswith('-source.tar.gz') for n in names), 1)
            self.assertEqual(sum(n.endswith('.whl') for n in names), 2)
            self.assertIn(f'plenora-storage-{VERSION}-x86_64-pc-windows-msvc.sbom.cdx.json', names)
            self.assertIn(f'plenora-storage-{VERSION}-x86_64-unknown-linux-gnu.adoption-manifest-v4.json', names)
            self.assertNotIn('qualification-sbom.cdx.json', names)
            self.assertNotIn('storage-sbom.cdx.json', names)
            # Per-target documents never collide: each carries its target; the raw executable stays in its archive.
            for target in release_assets.TARGETS:
                for document in ('python-tests.json', 'python-tests.log', 'source-consumer.json', 'source-consumer.log'):
                    self.assertIn(f'plenora-storage-{VERSION}-{target}.{document}', names)
                    self.assertNotIn(document, names)
            self.assertFalse({'plenora-storage', 'plenora-storage.exe'} & names)
            self.assertEqual(len(names), 1 + 1 + 1 + 2 * (1 + 1 + 6) + 1)  # crate, source, contracts, per target, index
            sums = dict(line.split('  ', 1)[::-1] for line in (output / 'SHA256SUMS').read_text().splitlines())
            self.assertEqual(set(sums), set(published))
            for name, sha in sums.items():
                self.assertEqual(hashlib.sha256((output / name).read_bytes()).hexdigest(), sha)
            # The published source bytes are the Linux build's, with a different gzip header on Windows.
            self.assertEqual((output / f'plenora-storage-{VERSION}-source.tar.gz').read_bytes(),
                             (release / release_assets.TARGETS[0] / f'plenora-storage-{VERSION}-source.tar.gz').read_bytes())

    def test_different_shared_content_missing_target_or_changed_artifact_is_refused(self):
        with tempfile.TemporaryDirectory() as temp:
            release = Path(temp) / 'dist' / VERSION
            build(release, release_assets.TARGETS[0], source_members=[('a', b'1')], wheel_tag='cp314-abi3-manylinux_2_34_x86_64')
            with self.assertRaisesRegex(ValueError, 'missing target build'):
                release_assets.assemble(release, Path(temp) / 'out1')
            files = build(release, release_assets.TARGETS[1], source_members=[('a', b'2')], wheel_tag='cp314-abi3-win_amd64')
            with self.assertRaisesRegex(ValueError, 'shared archive contents differ'):
                release_assets.assemble(release, Path(temp) / 'out2')
            (release / release_assets.TARGETS[1] / f'plenora-storage-{VERSION}-source.tar.gz').write_bytes(
                (release / release_assets.TARGETS[0] / f'plenora-storage-{VERSION}-source.tar.gz').read_bytes())
            wheel = next(n for n in files if n.endswith('.whl'))
            (release / release_assets.TARGETS[1] / wheel).write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError, 'artifact differs from its manifest'):
                release_assets.assemble(release, Path(temp) / 'out3')


if __name__ == '__main__':
    unittest.main()
