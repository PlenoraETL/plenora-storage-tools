"""Assemble the GitHub release assets of a tag from the two verified target builds.

Every artifact a target manifest declares is one of four kinds, by name:
shared archives (crates, source, contracts) are published once, from the Linux
build, after the Windows copy proved to carry the same content; platform files
(wheels, CLI archives) carry their target in the name and keep it; the raw CLI
executable and the qualification SBOM are not assets; every other file is a
per-target document (SBOM, adoption manifest, test and consumer reports) and
takes the target as prefix, so two targets can never collide on a name.
SHA256SUMS covers the published set. Nothing is downloaded or uploaded here.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

import strict_json

ROOT = Path(__file__).resolve().parents[1]
TARGETS = ('x86_64-unknown-linux-gnu', 'x86_64-pc-windows-msvc')
# Built for the qualification only, or carried by the CLI archive: not assets.
UNPUBLISHED = ('qualification-sbom.cdx.json', 'plenora-storage', 'plenora-storage.exe')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def is_shared(name):
    return name.endswith(('.crate', '-source.tar.gz')) or name.startswith('plenora-storage-contracts-')


def is_platform(name, target):
    return name.endswith('.whl') or f'-{target}.' in name


def public_name(name, version, target):
    if is_shared(name) or is_platform(name, target):
        return name
    return f'plenora-storage-{version}-{target}.' + name.removeprefix('storage-')


def members_digest(archive):
    """The regular members of a tar.gz by name and content: what a consumer extracts.

    Each target builds its own archive, and the tar metadata (times, owners,
    gzip header) differs between Linux and Windows; the source bundle comes from
    `git archive` and is also compared this way, which is stricter than the
    uncompressed stream only when metadata differs and never looser on content.
    """
    with tarfile.open(archive, 'r:gz') as stream:
        return sorted((member.name, hashlib.sha256(stream.extractfile(member).read()).hexdigest())
                      for member in stream.getmembers() if member.isfile())


def same_content(paths):
    if paths[0].name.endswith(('.crate', '.tar.gz')):
        reference = members_digest(paths[0])
        return all(members_digest(path) == reference for path in paths[1:])
    reference = digest(paths[0])
    return all(digest(path) == reference for path in paths[1:])


def assemble(release, output):
    """release = dist/<version> with one verified folder per target."""
    version = release.name
    manifests = {}
    for target in TARGETS:
        path = release / target / 'release-manifest.json'
        require(path.is_file(), 'missing target build: ' + target)
        manifests[target] = strict_json.loads(path.read_text(encoding='utf-8'))
        require(manifests[target]['version'] == version and manifests[target]['target'] == target,
                'release manifest identity differs')
    output.mkdir(parents=True, exist_ok=False)
    published = {}

    def publish(source, name):
        require(name not in published, 'duplicate asset name: ' + name)
        shutil.copyfile(source, output / name)
        published[name] = digest(output / name)

    linux = release / TARGETS[0]
    for item in manifests[TARGETS[0]]['artifacts']:
        name = item['name']
        if is_shared(name):
            copies = [release / target / name for target in TARGETS]
            require(all(path.is_file() for path in copies), 'shared archive missing on one target: ' + name)
            require(same_content(copies), 'shared archive contents differ: ' + name)
            publish(linux / name, name)
    for target in TARGETS:
        folder = release / target
        for item in manifests[target]['artifacts']:
            name = item['name']
            if is_shared(name) or name in UNPUBLISHED:
                continue
            require(digest(folder / name) == item['sha256'], 'artifact differs from its manifest: ' + name)
            publish(folder / name, public_name(name, version, target))
    require(sum(name.endswith('.whl') for name in published) == 2, 'expected one wheel per target')
    require(sum(name.endswith(('.zip', f'-{TARGETS[0]}.tar.gz')) for name in published) == 2,
            'expected one CLI archive per target')
    index = {'version': version, 'files': dict(sorted(published.items()))}
    (output / 'release-index.json').write_text(json.dumps(index, indent=2) + '\n', encoding='utf-8')
    published['release-index.json'] = digest(output / 'release-index.json')
    (output / 'SHA256SUMS').write_text(''.join(f'{sha}  {name}\n' for name, sha in sorted(published.items())),
                                       encoding='utf-8')
    return published


def smoke(binary, version):
    """The machine protocol every installed CLI consumer relies on."""
    identity = strict_json.loads(subprocess.check_output([str(binary), '--format', 'json', '--version'], text=True))
    require(identity['status'] == 'ok' and identity['component_version'] == version
            and identity['result'] == {'component_version': version, 'cli_protocol_version': 2},
            'CLI version or protocol differs')
    catalog = strict_json.loads(subprocess.check_output([str(binary), '--format', 'json', 'capabilities'], text=True))
    require(catalog['status'] == 'ok' and catalog['result']['component_version'] == version
            and len(catalog['result']['operations']) == 7, 'CLI discovery differs')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('release', type=Path, nargs='?', help='dist/<version> with both verified targets')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--smoke', type=Path, help='built CLI binary of this host to exercise')
    parser.add_argument('--smoke-only', type=Path, help='exercise a built CLI against the workspace version and stop')
    args = parser.parse_args()
    if args.smoke_only:
        from versioning import workspace_version
        smoke(args.smoke_only, workspace_version().native)
        print('PASS CLI smoke')
        return
    if args.release is None or args.output is None:
        parser.error('release and --output are required')
    subprocess.run([sys.executable, str(ROOT / 'scripts/verify_release.py'), str(args.release)], check=True)
    published = assemble(args.release.resolve(), args.output.resolve())
    if args.smoke:
        smoke(args.smoke, args.release.resolve().name)
    print(f'PASS release assets: {len(published)} files in {args.output}')


if __name__ == '__main__':
    main()
