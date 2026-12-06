# ABOUTME: Identifies Raspberry Pi hardware and validates the installation platform.
# ABOUTME: Reports compatibility without exposing device serial numbers or changing the OS.
import json
import os
import platform
import shlex
import shutil
import sys
from pathlib import Path


def parse_os_release(text):
    values = {}
    for line in text.splitlines():
        key, separator, value = line.partition('=')
        if separator and not key.startswith('#'):
            parts = shlex.split(value)
            values[key] = parts[0] if parts else ''
    return values


def parse_cpu_info(text):
    fields = {}
    for line in text.splitlines():
        key, separator, value = line.partition(':')
        if separator and key.strip() in ['Model', 'Revision']:
            fields[key.strip().lower()] = value.strip()
    return fields


def evaluate(facts):
    errors = []
    if not facts.get('model', '').startswith('Raspberry Pi'):
        errors.append('A Raspberry Pi is required')
    if facts.get('os_id') not in ['raspbian', 'debian']:
        errors.append('Raspberry Pi OS is required')
    if facts.get('os_version') != '13' or facts.get('os_codename') != 'trixie':
        errors.append('Install current Raspberry Pi OS Trixie; major OS release upgrades require a clean image')
    if facts.get('architecture') not in ['armv6l', 'armv7l', 'aarch64']:
        errors.append('Unsupported CPU architecture')
    if facts.get('python', [])[:2] != [3, 13]:
        errors.append('The system Python 3.13 interpreter is required')
    if facts.get('memory_mb', 0) < 256:
        errors.append('At least 256 MB of memory is required')
    if facts.get('free_bytes', 0) < 1024**3:
        errors.append('At least 1 GB of free disk space is required')
    workers = 1 if facts.get('memory_mb', 0) < 1024 else min(max(facts.get('cores', 1), 1), 2)
    return dict(facts, supported=not errors, errors=errors, workers=workers)


def inspect(root=Path('/')):
    release = parse_os_release((root / 'etc/os-release').read_text())
    cpu = parse_cpu_info((root / 'proc/cpuinfo').read_text())
    model = (root / 'proc/device-tree/model')
    if model.exists():
        cpu['model'] = model.read_text().rstrip('\x00\n')
    memory = next(line for line in (root / 'proc/meminfo').read_text().splitlines() if line.startswith('MemTotal:'))
    return evaluate(dict(cpu, os_id=release.get('ID'), os_version=release.get('VERSION_ID'),
        os_codename=release.get('VERSION_CODENAME'), architecture=platform.machine(),
        python=list(sys.version_info[:3]), memory_mb=int(memory.split()[1]) // 1024,
        free_bytes=shutil.disk_usage(root).free, cores=os.cpu_count() or 1))


if __name__ == '__main__':
    print(json.dumps(inspect()))
