"""Closed generated-text exceptions; additions require code review.

Cargo and core wheel metadata have strict Git-derived validators below.
The wheel SBOM retains STOR-LIMIT-003.
Every entry is still inventoried, must be UTF-8 text and is scanned for private
material/credentials. Containers and natives have separate closed authorities.
No suffix, directory or policy rule can grant a generated-text exemption.
"""

GENERATED_MEMBERS = {
    'crates': (
        '.cargo_vcs_info.json',
        'Cargo.lock',
        'Cargo.toml',
    ),
    'wheel': (
        'plenora_storage-{version}.dist-info/METADATA',
        'plenora_storage-{version}.dist-info/RECORD',
        'plenora_storage-{version}.dist-info/WHEEL',
        'plenora_storage-{version}.dist-info/sboms/plenora-storage-py.cyclonedx.json',
    ),
}

# Generated archives are allowed only at these exact distribution members.
GENERATED_CONTAINERS = {}


def cargo_reference():
    """Let the pinned Cargo normalize the release tree, entirely offline."""
    import check_packages as gate
    import os
    import subprocess
    import tarfile
    import tomllib
    with gate.release_checkout() as work:
        env = dict(os.environ, CARGO_TARGET_DIR=str(work.parent / 'cargo-target'))
        result = subprocess.run(['cargo', 'package', '--workspace', '--exclude',
                                 'plenora-storage-py', '--no-verify', '--locked',
                                 '--offline', '--allow-dirty'], cwd=work, env=env,
                                capture_output=True)
        if result.returncode:
            raise ValueError('cannot reproduce Cargo metadata offline from Git')
        output = {}
        for path in (work.parent / 'cargo-target/package').glob('*.crate'):
            with tarfile.open(path) as archive:
                manifest = next(m for m in archive if m.name.endswith('/Cargo.toml'))
                data = archive.extractfile(manifest).read()
                name = tomllib.loads(data.decode())['package']['name']
                root = manifest.name.rsplit('/', 1)[0]
                output[name] = {key: archive.extractfile(root + '/' + key).read()
                                for key in ('Cargo.toml', 'Cargo.lock')}
        return output


def wheel_metadata(distribution):
    import check_packages as gate
    import tomllib
    base = 'crates/plenora-storage-py/'
    config = tomllib.loads(gate.source_bytes(base + 'pyproject.toml').decode())
    project = config['project']
    # Closed supported PEP 621 surface: changes require a deliberate gate update.
    if set(project) != {'name', 'version', 'description', 'requires-python', 'license',
                        'readme', 'authors', 'urls'}:
        raise ValueError('unsupported Python project metadata')
    # Producer order is part of the byte contract, not an unordered header set.
    fields = [('Metadata-Version', '2.4'), ('Name', project['name']),
              ('Version', project['version']), ('License-File', 'LICENSE'),
              ('Summary', project['description']),
              ('Author', ', '.join(a['name'] for a in project['authors'])),
              ('License', project['license']['text']),
              ('Requires-Python', project['requires-python']),
              ('Description-Content-Type', 'text/markdown; charset=UTF-8; variant=GFM')]
    fields += [('Project-URL', key + ', ' + value) for key, value in project['urls'].items()]
    readme = gate.checkout_source_bytes(base + project['readme']).decode().replace('\r\n', '\n') + '\n'
    return fields, readme, config['build-system']['requires'][0].split('==')[1]


def validate_generated(data, name, distribution, entries=None):
    import check_packages as gate
    import json
    distribution = gate.normalize_path(distribution)
    if distribution.startswith('crates/'):
        crate = distribution[7:]
        if name.lower() == '.cargo_vcs_info.json':
            expected = json.dumps({'git': {'sha1': gate.release_revision()},
                                   'path_in_vcs': 'crates/' + crate}, indent=2).encode('utf-8')
            if data != expected:
                raise ValueError('generated Cargo VCS metadata differs from Git')
        else:
            expected = gate.git_input(('cargo-generated',), cargo_reference)
            if data != gate.path_lookup(gate.path_lookup(expected, crate), name):
                raise ValueError('generated Cargo metadata differs from Git')
    elif distribution.startswith('cp'):
        leaf = name.rsplit('/', 1)[-1].upper()
        if leaf not in {'METADATA', 'WHEEL', 'RECORD'}:
            return  # Generated SBOM remains within STOR-LIMIT-003.
        if leaf == 'RECORD':
            if entries is None or (name, data) not in entries:
                raise ValueError('wheel RECORD requires complete wheel context')
            validate_record(entries, distribution)
            return
        fields, body, maturin = wheel_metadata(distribution)
        if leaf == 'WHEEL':
            expected = ('Wheel-Version: 1.0\nGenerator: maturin (' + maturin + ')\n'
                        'Root-Is-Purelib: false\nTag: ' + distribution + '\n')
            if data != expected.encode('utf-8'):
                raise ValueError('unexpected wheel WHEEL fields')
        else:
            expected = ('\n'.join(key + ': ' + value for key, value in fields)
                        + '\n\n' + body).encode('utf-8')
            if data != expected:
                raise ValueError('wheel METADATA differs from pyproject/README')


def validate_record(entries, distribution):
    if not distribution.lower().startswith('cp'):
        return
    import base64
    import csv
    import hashlib
    import io
    records = [(name, data) for name, data in entries if name.lower().endswith('.dist-info/record')]
    if not records:
        return  # Single-member classifier tests; complete inventory requires RECORD.
    if len(records) != 1:
        raise ValueError('invalid wheel RECORD count')
    record, data = records[0]
    expected = [[name, '' if name == record else 'sha256=' + base64.urlsafe_b64encode(
        hashlib.sha256(payload).digest()).rstrip(b'=').decode(),
        '' if name == record else str(len(payload))] for name, payload in entries]
    canonical = io.StringIO(newline='')
    csv.writer(canonical, lineterminator='\n').writerows(expected)
    if data != canonical.getvalue().encode('utf-8'):
        raise ValueError('wheel RECORD members, hashes or sizes differ')
