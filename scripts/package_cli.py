"""Package the CLI with its licenses and verify the bytes users will extract."""
import hashlib
from pathlib import Path
import stat
import tarfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
from archivio import write_tar_gz, write_zip
from check_packages import registry, verify_distribution

DOCUMENTS = [n for n in registry()['cli-linux'] if n != 'plenora-storage']


def verify_archive(archive, binary):
    archive, binary = Path(archive), Path(binary)
    expected = hashlib.sha256(binary.read_bytes()).hexdigest()
    if archive.suffix == '.zip':
        with zipfile.ZipFile(archive) as stream:
            if any(stat.S_IFMT(member.external_attr >> 16) not in (0, stat.S_IFREG)
                   for member in stream.infolist()):
                raise ValueError('CLI archive contains a non-file member')
            names = stream.namelist()
            actual = hashlib.sha256(stream.read(binary.name)).hexdigest()
    else:
        with tarfile.open(archive) as stream:
            members = stream.getmembers()
            if any(not member.isfile() for member in members):
                raise ValueError('CLI archive contains a non-file member')
            names = [member.name for member in members]
            actual = hashlib.sha256(stream.extractfile(binary.name).read()).hexdigest()
    if len(names) != len(set(names)) or set(names) != {binary.name, *DOCUMENTS}:
        raise ValueError('CLI archive has unexpected or missing members')
    if actual != expected:
        raise ValueError('archived CLI differs from qualified binary')


def build(output, binary, version, target):
    suffix = '.zip' if 'windows' in target else '.tar.gz'
    archive = Path(output) / f'plenora-storage-{version}-{target}{suffix}'
    files = [(Path(binary), Path(binary).name)] + [(ROOT / name, name) for name in DOCUMENTS]
    # Bytes that depend only on the members: two builds give the same archive.
    if suffix == '.zip':
        write_zip(archive, files, executable=(Path(binary).name,))
    else:
        write_tar_gz(archive, files)
    verify_archive(archive, binary)
    verify_distribution(archive)
    return archive
