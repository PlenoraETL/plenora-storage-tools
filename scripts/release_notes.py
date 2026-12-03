"""Print the dated CHANGELOG entry of one version as GitHub release notes."""
import argparse
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]


def notes(version, text):
    match = re.search(r'^## ' + re.escape(version) + r' — (\d{4}-\d{2}-\d{2})\n(.*?)(?=^## |\Z)', text, re.S | re.M)
    if not match:
        raise ValueError('CHANGELOG: manca la voce datata della versione ' + version)
    return f'plenora-storage-tools {version} ({match.group(1)})\n\n{match.group(2).strip()}\n'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('version')
    print(notes(parser.parse_args().version, (ROOT / 'CHANGELOG.md').read_text(encoding='utf-8')), end='')
