"""Release notes come from the dated CHANGELOG entry of the tagged version only."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import release_notes

CHANGELOG = '''# Changelog

## 2.0.0 — Non rilasciata

- in lavorazione

## 1.2.3 — 2026-01-02

- prima voce
- seconda voce

## 1.2.2 — 2025-12-01

- vecchia
'''


class ReleaseNotesTests(unittest.TestCase):
    def test_dated_entry_is_printed_alone(self):
        text = release_notes.notes('1.2.3', CHANGELOG)
        self.assertTrue(text.startswith('plenora-storage-tools 1.2.3 (2026-01-02)\n\n- prima voce\n- seconda voce\n'))
        self.assertNotIn('vecchia', text)

    def test_undated_or_unknown_version_is_refused(self):
        for version in ('2.0.0', '9.9.9'):
            with self.assertRaises(ValueError):
                release_notes.notes(version, CHANGELOG)

    def test_repository_changelog_has_the_current_dated_or_unreleased_head(self):
        text = (release_notes.ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')
        import re
        self.assertTrue(re.search(r'^## \d+\.\d+\.\d+ — (\d{4}-\d{2}-\d{2}|Non rilasciata)$', text, re.M))


if __name__ == '__main__':
    unittest.main()
