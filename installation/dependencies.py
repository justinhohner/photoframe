# ABOUTME: Validates locally built dependency wheels and emits installation hashes.
# ABOUTME: Checks package identity, compatibility tags, and archive integrity.
import argparse
import hashlib
import json
from email.parser import Parser
from pathlib import Path

from packaging.tags import parse_tag, sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version
from wheel.wheelfile import WheelFile


def wheel_lock(sources, directory, supported_tags=None):
    supported_tags = set(sys_tags()) if supported_tags is None else supported_tags
    lines = []
    for source in sources:
        candidates = []
        for path in Path(directory).glob('*.whl'):
            name, version, _, tags = parse_wheel_filename(path.name)
            if name == canonicalize_name(source['package']) and version == Version(source['version']):
                candidates.append((path, tags))
        if len(candidates) != 1:
            raise ValueError('Expected one compatible wheel for ' + source['package'])
        path, tags = candidates[0]
        with WheelFile(path) as archive:
            for member in archive.namelist():
                archive.read(member)
            metadata = Parser().parsestr(archive.read(archive.dist_info_path + '/METADATA').decode())
            wheel = Parser().parsestr(archive.read(archive.dist_info_path + '/WHEEL').decode())
        internal_tags = set().union(*(parse_tag(tag) for tag in wheel.get_all('Tag', [])))
        if tags != internal_tags:
            raise ValueError('Wheel metadata tags disagree with filename')
        if not tags & supported_tags:
            raise ValueError('Expected a compatible wheel for ' + source['package'])
        if canonicalize_name(metadata['Name']) != canonicalize_name(source['package']) or Version(metadata['Version']) != Version(source['version']):
            raise ValueError('Wheel package name or version disagrees with source')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(source['package'] + '==' + source['version'] + ' --hash=sha256:' + digest)
    return '\n'.join(lines) + '\n'


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--sources', required=True)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--package')
    args = parser.parse_args()
    sources = json.loads(Path(args.sources).read_text())
    if args.package:
        sources = [source for source in sources if source['package'] == args.package]
        if not sources:
            parser.error('Package is absent from source manifest')
    print(wheel_lock(sources, args.directory), end='')


if __name__ == '__main__':
    main()
