#!/usr/bin/env python3
"""Build verified local installer ZIPs for Ubuntu and Windows."""
import argparse
import json
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from audit_release import ROOT, audit, digest, public_files

PLATFORMS = ('linux', 'windows')


def release_version(root):
    versions = [json.loads((root / platform / 'science-installer-release.json').read_text())['InstallerVersion']
                for platform in PLATFORMS]
    if versions[0] != versions[1] or not re.fullmatch(r'\d+\.\d+\.\d+', versions[0]):
        raise ValueError('Windows and Ubuntu must declare the same Scientific Python version.')
    return versions[0]


def write_entry(archive, root, entry, name):
    # A date inside the ZIP range survives extraction across time zones.
    info = ZipInfo((Path(name) / entry.relative_to(root)).as_posix(), (2000, 1, 1, 0, 0, 0))
    info.create_system = 3
    content = entry.read_bytes()
    # Filesystem execute bits vary on Windows and DrvFS. Linux shebang files
    # need the same permissions in a ZIP rebuilt from either platform.
    mode = 0o100755 if entry.is_relative_to(root / 'linux') and content.startswith(b'#!') else 0o100644
    info.external_attr = mode << 16
    archive.writestr(info, content, compress_type=ZIP_DEFLATED, compresslevel=9)


def write_checksum(path):
    path.with_suffix('.zip.sha256').write_bytes(f'{digest(path)}  {path.name}\n'.encode('ascii'))


def build(root, output):
    version = release_version(root)
    checks = audit(root)
    if not checks['pass']:
        raise ValueError('\n'.join(checks['errors']))
    output.mkdir(parents=True, exist_ok=True)
    files = [path.relative_to(root) for path in public_files(root)]
    archives = []
    for platform in PLATFORMS:
        name = f'scientific-python-v{version}-{platform}'
        path = output / (name + '.zip')
        with ZipFile(path, 'x', ZIP_DEFLATED) as archive:
            for entry in files:
                if entry.parts[0] in (platform, 'shared', 'LICENSE', 'THIRD_PARTY_NOTICES.md'):
                    write_entry(archive, root, root / entry, name)
        write_checksum(path)
        archives.append(path)
    return archives


def build_candidate(root, output, candidate):
    """Package one standalone cross-platform candidate from the audited public tree."""
    if not re.fullmatch(r'rc[1-9][0-9]*', candidate):
        raise ValueError('Use a candidate identifier such as rc1.')
    checks = audit(root)
    if not checks['pass']:
        raise ValueError('\n'.join(checks['errors']))
    output.mkdir(parents=True, exist_ok=True)
    name = f'scientific-python-{release_version(root)}-{candidate}'
    path = output / (name + '.zip')
    entries = public_files(root)
    with ZipFile(path, 'x', ZIP_DEFLATED) as archive:
        for entry in entries:
            write_entry(archive, root, entry, name)
    write_checksum(path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='Directory for the two local ZIP archives.')
    parser.add_argument('--candidate', metavar='rc1', help='Build a complete cross-platform release candidate.')
    args = parser.parse_args()
    try:
        if args.candidate:
            print(build_candidate(ROOT, args.output, args.candidate))
        else:
            for path in build(ROOT, args.output):
                print(path)
    except (OSError, ValueError) as error:
        parser.exit(1, str(error) + '\n')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
