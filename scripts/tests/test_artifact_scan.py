from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scan_artifacts import CONFIG, SYFT_VERSION, digest, native_inventory, unpack, validate


class ArtifactScanTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.target = 'x86_64-unknown-linux-gnu'
        self.prefix = 'native-components/' + self.target
        self.subjects = {'binary_sha256': 'b' * 64, 'wheel_sha256': 'c' * 64, 'cli_archive_sha256': 'd' * 64}
        self.revision = 'a' * 40

    def write(self, name, value):
        path = self.root / self.prefix / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
        return digest(path)

    def bundle(self):
        rows = []
        for role in ('cli', 'wheel'):
            name = 'plenora-storage' if role == 'cli' else 'package/native.so'
            native = {name: {'sha256': self.subjects['binary_sha256'] if role == 'cli' else 'e' * 64, 'size': 12}}
            raw = {'descriptor': {'name': 'syft', 'version': SYFT_VERSION}, 'artifacts': [],
                   'source': {'name': role, 'version': '2.0.0'},
                   'files': [{'location': {'path': '/' + name}, 'metadata': {'size': 12},
                              'executable': {'format': 'elf', 'importedLibraries': ['libc.so.6']}}]}
            cdx = {'bomFormat': 'CycloneDX', 'specVersion': '1.6',
                   'metadata': {'component': {'name': role, 'version': '2.0.0'}}}
            rows.append({'role': role, 'artifact': role,
                         'artifact_sha256': self.subjects['cli_archive_sha256' if role == 'cli' else 'wheel_sha256'],
                         'native_files': native, 'native_imports': native_inventory(raw, native),
                         'packages_detected': 0, 'raw': role + '.json',
                         'raw_sha256': self.write(role + '.json', raw),
                         'cyclonedx': role + '.cdx.json',
                         'cyclonedx_sha256': self.write(role + '.cdx.json', cdx)})
        report = {'status': 'PASS', 'source_revision': self.revision, 'dirty': False,
                  'version': '2.0.0', 'target': self.target,
                  'scanner': {'name': 'syft', 'version': SYFT_VERSION, 'config_sha256': digest(CONFIG)},
                  'results': rows}
        self.write('report.json', report)
        return report


    def test_extraction_rejects_traversal_and_aliases(self):
        for name in ('../outside', '/absolute', 'C:/drive', 'a\\b', './alias'):
            archive = self.root / 'bad.zip'
            with zipfile.ZipFile(archive, 'w') as stream:
                member = zipfile.ZipInfo('placeholder')
                member.filename = name
                stream.writestr(member, b'payload')
            with self.subTest(name=name), self.assertRaises(ValueError):
                unpack(archive, self.root / 'extract')
