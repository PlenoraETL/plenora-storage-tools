"""Integrita dello snapshot della politica comune delle dipendenze, al pin approvato."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PIN = "2c4be41fe50be84d7dcc77c222a655190fdf6e78e2beb19b2f90cc3f108fcd21  plenora-dependencies.toml"


def check(root=ROOT):
    folder = root / '.ci/plenora-dependencies'
    expected, filename = PIN.split()
    if hashlib.sha256((folder / filename).read_bytes()).hexdigest() != expected:
        raise ValueError('policy diversa dal pin approvato')
    found = set()
    for line in (folder / 'snapshot.sha256').read_text('ascii').splitlines():
        digest, name = line.split()
        if name in found or name not in {'plenora-dependencies.toml', 'plenora-dependencies.sha256', 'controlla_dipendenze.py'}:
            raise ValueError('snapshot ambiguo o percorso estraneo')
        if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
            raise ValueError('snapshot alterato')
        found.add(name)
    if len(found) != 3:
        raise ValueError('snapshot incompleto')


if __name__ == '__main__':
    check()
    print('Pin e snapshot dipendenze: OK')
