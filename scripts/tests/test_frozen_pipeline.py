"""Artifact classifier, provenance and execution boundaries, without build tools."""
from contextlib import ExitStack
from copy import deepcopy
import hashlib
import gzip
import io
import json
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import check_packages as gate
import record_package_digests as recorder


def digest(data):
    return hashlib.sha256(data).hexdigest()


def archive(entries, zipped=False):
    buffer = io.BytesIO()
    if zipped:
        with zipfile.ZipFile(buffer, 'w') as out:
            for name, data in entries:
                out.writestr(zipfile.ZipInfo(name), data)
    else:
        with tarfile.open(fileobj=buffer, mode='w') as out:
            for name, data in entries:
                info = tarfile.TarInfo(name)
                info.size = len(data)
                out.addfile(info, io.BytesIO(data))
    return buffer.getvalue() if zipped else gzip.compress(buffer.getvalue(), mtime=0)


def corpus():
    """Independent bytes and expected verdicts, shared by every boundary."""
    private = b'-----BEGIN PRIVATE KEY-----\nYWJj\n-----END PRIVATE KEY-----\n'
    good = archive([('member.txt', b'ordinary text')], True)
    nested = {'format': 'zip', 'members': {'member.txt': {}}}
    return [
        ('text', b'ordinary text', {}, True),
        ('private-text', private, {}, False),
        ('zip', good, {'container': nested}, True),
        ('nested-private', archive([('member.txt', private)], True), {'container': nested}, False),
        ('extra-member', archive([('member.txt', b'ordinary text'), ('extra', b'extra')], True),
         {'container': nested}, False),
        ('truncated-zip', good[:-12], {'container': nested}, False),
        ('undeclared-container', good, {}, False),
    ]


class PipelineTests(unittest.TestCase):
    def authorities(self, data, rule):
        """Replace only the source store/policy, never parser or classifier.

        No builder state, Cargo cache or network is supplied to the verifier.
        This deliberately permits hostile *source* bytes, so classification
        cannot accidentally pass a test merely by rejecting provenance first.
        """
        stack = ExitStack()
        stack.enter_context(patch.object(gate, 'registry', return_value={
            'source': ['payload.dat'], 'member_rules': {'source': {'payload.dat': rule}}}))
        stack.enter_context(patch.object(gate, 'tracked_paths', return_value={'payload.dat': 'payload.dat'}))
        stack.enter_context(patch.object(gate, 'checkout_source_bytes', return_value=data))
        stack.enter_context(patch.object(gate.subprocess, 'run', side_effect=AssertionError('external tool forbidden')))
        stack.enter_context(patch.object(gate.subprocess, 'check_output', side_effect=AssertionError('external tool forbidden')))
        return stack


    def test_consistent_digest_cannot_promote_foreign_source(self):
        committed, foreign = b'reviewed source', b'foreign but harmless source'
        rule = {'source': 'payload.dat', 'sha256': digest(foreign)}
        with self.authorities(committed, rule):
            for name, action in {
                'classifier': lambda: gate.classify_member(foreign, 'payload.dat', rule=rule, distribution='source'),
                'recorder': lambda: recorder.record_rule(deepcopy(rule), foreign, 'payload.dat', 'source'),
            }.items():
                with self.subTest(boundary=name), self.assertRaises(ValueError):
                    action()


if __name__ == '__main__':
    unittest.main()
