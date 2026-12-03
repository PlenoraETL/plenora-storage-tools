"""Regression tests run by the existing script unittest CI jobs."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from canonical_digest import canonical_digest
from proof_collection import Collection, export_reports
import render_sbom
import build_release


class Post400Tests(unittest.TestCase):
    def test_text_identity_is_lf_and_artifact_identity_is_exact(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'input'
            expected = hashlib.sha256(b'one\ntwo\n').hexdigest()
            for data in (b'one\ntwo\n', b'one\r\ntwo\r\n', b'one\rtwo\r'):
                path.write_bytes(data)
                self.assertEqual(canonical_digest(path), expected)
                self.assertEqual(build_release.digest(path), hashlib.sha256(data).hexdigest())

    def test_sbom_and_source_digest_survive_working_tree_conversion(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            files = {'Cargo.toml': '[workspace.package]\nversion="4.0.0"\n',
                     'Cargo.lock': 'version = 4\npackage = []\n',
                     'rust-toolchain.toml': '[toolchain]\nchannel="1.98.1"\n',
                     'contracts/example.json': '{}\n'}
            for name, data in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data.encode())
            with patch.object(render_sbom, 'ROOT', root), patch.object(build_release, 'ROOT', root):
                baseline = render_sbom.render(), build_release.source_digest()
                for name, data in files.items():
                    (root / name).write_bytes(data.replace('\n', '\r\n').encode())
                self.assertEqual((render_sbom.render(), build_release.source_digest()), baseline)

    def test_failure_exports_fresh_redacted_collection_before_raising(self):
        with tempfile.TemporaryDirectory() as temp:
            source, exported = Path(temp) / 'temporary.json', Path(temp) / 'campaign/report.json'
            source.write_text('stale PASS')
            with self.assertRaises(RuntimeError):
                with export_reports([(source, exported)]):
                    self.assertFalse(source.exists())
                    collection = Collection()
                    with collection.case('internal-case'):
                        raise ValueError('secret endpoint and callback')
                    collection.finish(source)
            report = json.loads(exported.read_text())
            self.assertEqual(report['results'], [{'name': 'internal-case', 'status': 'FAIL',
                                                'failure_type': 'ValueError'}])
            self.assertNotIn('secret', exported.read_text())
            with self.assertRaises(OSError):
                with export_reports([(source, exported)]):
                    raise OSError('no report produced')
            self.assertFalse(exported.exists())

    def test_git_process_policy_is_private_without_changing_parent_mask(self):
        import os
        import private_git
        with patch.object(private_git.os, 'name', 'posix'):
            with patch.object(private_git.subprocess, 'run') as run:
                private_git.run(['git', 'status'], env={'FIXTURE': 'value'})
            self.assertEqual(run.call_args.kwargs['umask'], 0o077)
            self.assertEqual(run.call_args.kwargs['env'], {'FIXTURE': 'value', 'GIT_OPTIONAL_LOCKS': '0'})
        with patch.object(private_git.os, 'name', 'nt'):
            self.assertNotIn('umask', private_git.options({}))

