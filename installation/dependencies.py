# ABOUTME: Prepares verified dependency wheels and emits installation hashes.
# ABOUTME: Checks package identity, compatibility tags, and archive integrity.
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from email.parser import Parser
from pathlib import Path

from packaging.tags import cpython_tags, parse_tag, sys_tags
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version
from wheel.wheelfile import WheelFile


def wheel_lock(records, directory, supported_tags=None):
    supported_tags = set(sys_tags()) if supported_tags is None else supported_tags
    lines = []
    for record in records:
        candidates = []
        for path in Path(directory).glob('*.whl'):
            name, version, _, tags = parse_wheel_filename(path.name)
            if name == canonicalize_name(record['package']) and version == Version(record['version']):
                candidates.append((path, tags))
        if len(candidates) != 1:
            raise ValueError('Expected one compatible wheel for ' + record['package'])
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
            raise ValueError('Expected a compatible wheel for ' + record['package'])
        if canonicalize_name(metadata['Name']) != canonicalize_name(record['package']) or Version(metadata['Version']) != Version(record['version']):
            raise ValueError('Wheel package name or version disagrees with manifest')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(record['package'] + '==' + record['version'] + ' --hash=sha256:' + digest)
    return '\n'.join(lines) + '\n'



def verify_payload(original, prepared):
    payloads = []
    headers = []
    for path in [original, prepared]:
        with WheelFile(path) as archive:
            ignored = {archive.dist_info_path + '/WHEEL', archive.dist_info_path + '/RECORD'}
            payloads.append({name: archive.read(name) for name in archive.namelist()
                if not name.endswith('/') and name not in ignored})
            metadata = Parser().parsestr(archive.read(archive.dist_info_path + '/WHEEL').decode())
            headers.append(sorted((name, value) for name, value in metadata.items() if name != 'Tag'))
    if payloads[0] != payloads[1] or headers[0] != headers[1]:
        raise ValueError('Wheel payload changed during metadata correction')


def prepare_wheels(records, originals, destination, platform):
    if platform not in ['linux_armv6l', 'linux_armv7l']:
        raise ValueError('Unsupported wheel platform')
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    supported = set(cpython_tags((3, 13), abis=['cp313'], platforms=[platform]))
    with tempfile.TemporaryDirectory(dir=destination.parent) as temporary:
        staging = Path(temporary)
        inputs = staging / 'originals'
        prepared = staging / 'prepared'
        inputs.mkdir()
        prepared.mkdir()
        for record in records:
            filename = record['filename']
            if Path(filename).name != filename or not filename.endswith('-linux_armv6l.whl'):
                raise ValueError('Expected a published ARMv6 wheel filename')
            original = Path(originals) / filename
            if hashlib.sha256(original.read_bytes()).hexdigest() != record['sha256']:
                raise ValueError('Published wheel hash mismatch')
            if record['metadata_platform'] != 'linux_armv7l':
                raise ValueError('Unapproved wheel metadata platform')
            staged = inputs / filename.replace('-linux_armv6l.whl', '-linux_armv7l.whl')
            shutil.copyfile(original, staged)
            wheel_lock([record], inputs, set(cpython_tags((3, 13), abis=['cp313'], platforms=['linux_armv7l'])))
            result = subprocess.run([sys.executable, '-m', 'wheel', 'tags', '--platform-tag', platform, str(staged)],
                check=True, capture_output=True, text=True, env=dict(os.environ, SOURCE_DATE_EPOCH='315532800'))
            expected = filename.replace('-linux_armv6l.whl', '-' + platform + '.whl')
            if result.stdout.strip() != expected or result.stderr:
                raise ValueError('Unexpected wheel correction output')
            corrected = inputs / expected
            verify_payload(original, corrected)
            shutil.copyfile(corrected, prepared / expected)
        wheel_lock(records, prepared, supported)
        for path in prepared.glob('*.whl'):
            target = destination / path.name
            if not target.exists() or target.read_bytes() != path.read_bytes():
                os.replace(path, target)
    return wheel_lock(records, destination, supported)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--manifest', required=True)
    parser.add_argument('--originals', required=True)
    parser.add_argument('--directory', required=True)
    parser.add_argument('--platform', required=True, choices=['linux_armv6l', 'linux_armv7l'])
    args = parser.parse_args()
    records = json.loads(Path(args.manifest).read_text())
    print(prepare_wheels(records, args.originals, args.directory, args.platform), end='')



if __name__ == '__main__':
    main()
