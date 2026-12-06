# ABOUTME: Verifies real WebP decoding on the configured Pi against a pinned photograph.
# ABOUTME: Exercises system or privately staged libraries without production credentials.
import os
import re
import shlex
import subprocess

import pytest


@pytest.mark.device
def test_armv6_webp_decoder():
    directory = os.environ.get('PHOTOFRAME_BASELINE_DIRECTORY', '')
    assert re.fullmatch('/var/tmp/photoframe-baseline-19[.][A-Za-z0-9]+', directory), 'Set the existing isolated baseline directory'
    library = os.environ.get('PHOTOFRAME_WEBP_LIBRARY_DIRECTORY')
    code = '''import hashlib, resource
from pathlib import Path
from PIL import Image
resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
source = Path(DIRECTORY) / 'fixtures/landscape.webp'
assert hashlib.sha256(source.read_bytes()).hexdigest() == '51eba45e2969c79eaa1b3400cb28105cc8dd955e757dd995ba947a66147c5ca2'
with Image.open(source) as image:
    image.load()
    assert image.size == (4000, 3000)
print('WebP decode 4000x3000 verified')
'''.replace('DIRECTORY', repr(directory))
    command = '/opt/photoframe/current/venv/bin/python -c ' + shlex.quote(code)
    if library:
        assert library.startswith(directory + '/')
        command = 'env LD_LIBRARY_PATH=' + shlex.quote(library) + ' ' + command
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
        'justin@192.168.1.52', command], capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, 'Actual Pi WebP decode failed: ' + str(result.returncode) + '\n' + result.stderr
    assert result.stdout == 'WebP decode 4000x3000 verified\n'
    assert result.stderr == ''
