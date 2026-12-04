"""Archives whose bytes depend only on their members.

Members are written in name order with a zero timestamp (also in the gzip
header), owner 0 without names, mode 0o755 for executables and 0o644 for the
rest: two builds from the same bytes give the same archive, which is what
`costruzione_riproducibile.py` checks before a release and what lets the two
release targets agree on the shared archives. Family rule (2026-12-04).
"""
import gzip
import io
import os
from pathlib import Path
import tarfile
import zipfile

ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)


def write_tar_gz(archive, members):
    """members: iterable of (source path, archive name); regular files only."""
    members = sorted(((Path(source), name) for source, name in members), key=lambda member: member[1])
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode='w', format=tarfile.PAX_FORMAT) as stream:
        for source, name in members:
            info = tarfile.TarInfo(name)
            info.size = source.stat().st_size
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ''
            info.mode = 0o755 if os.access(source, os.X_OK) else 0o644
            with source.open('rb') as data:
                stream.addfile(info, data)
    with open(archive, 'wb') as file:
        with gzip.GzipFile(fileobj=file, mode='wb', mtime=0) as compressed:
            compressed.write(raw.getvalue())


def write_zip(archive, members, executable=()):
    """members: iterable of (source path, archive name); `executable` names get mode 0o755."""
    members = sorted(((Path(source), name) for source, name in members), key=lambda member: member[1])
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED) as stream:
        for source, name in members:
            info = zipfile.ZipInfo(name, date_time=ZIP_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (0o100755 if name in executable else 0o100644) << 16
            stream.writestr(info, source.read_bytes())


def tree_members(root, prefix, skip=('__pycache__',)):
    """Every regular file under `root` as (path, f'{prefix}/relative'), skipping `skip` parts."""
    root = Path(root)
    return [(path, f'{prefix}/{path.relative_to(root).as_posix()}')
            for path in sorted(root.rglob('*'))
            if path.is_file() and not any(part in skip for part in path.relative_to(root).parts)]
