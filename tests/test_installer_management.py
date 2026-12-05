# ABOUTME: Verifies private configuration and password delivery to real Django commands.
# ABOUTME: Checks that management subprocess arguments contain no installation secrets.
import io
import json
import os
from pathlib import Path
import select
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def configuration():
    password = 'test-only-administrator-password-123456789'
    return {'environment': {'SECRET_KEY': 'test-only-signing-key-' * 4, 'ALLOWED_HOSTS': 'localhost',
        'DJANGO_SETTINGS_MODULE': 'photoframe.settings', 'DEBUG': '0', 'PHOTOFRAME_HTTPS': '1', 'EXPECTED_PASSWORD': password}, 'password': password}


def test_management_applies_private_configuration_and_password(configuration, monkeypatch, capsys):
    from installation.management import main
    for name in configuration['environment']:
        monkeypatch.setenv(name, 'before-installation')
    monkeypatch.setattr(sys, 'stdin', io.StringIO(json.dumps(configuration)))
    monkeypatch.setattr(sys, 'argv', ['management.py', 'check'])
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.setattr(sys, 'dont_write_bytecode', False)
    main()
    assert os.environ['SECRET_KEY'] == configuration['environment']['SECRET_KEY']
    assert sys.stdin.read() == configuration['password']
    output = capsys.readouterr()
    assert output.out == 'System check identified no issues (0 silenced).\n'
    assert output.err == ''


def test_management_subprocess_arguments_do_not_contain_secrets(tmp_path, configuration):
    finished = tmp_path / 'finished'
    code = ('import os, sys, time\nfrom pathlib import Path\n'
        'assert len(os.environ["SECRET_KEY"]) >= 64\n'
        'assert sys.stdin.read() == os.environ["EXPECTED_PASSWORD"]\n'
        'print("ready", flush=True)\n'
        f'while not Path({str(finished)!r}).exists(): time.sleep(0.01)\n')
    with subprocess.Popen([sys.executable, str(ROOT / 'installation/management.py'), 'shell', '--no-imports',
            '--verbosity', '0', '-c', code], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True) as process:
        process.stdin.write(json.dumps(configuration))
        process.stdin.close()
        process.stdin = None
        try:
            assert select.select([process.stdout], [], [], 20)[0], 'Management command did not become ready'
            assert process.stdout.readline() == 'ready\n'
            result = subprocess.run(['ps', '-ww', '-o', 'command=', '-p', str(process.pid)],
                capture_output=True, text=True, check=True)
            assert configuration['environment']['SECRET_KEY'] not in result.stdout
            assert configuration['password'] not in result.stdout
            assert 'management.py' in result.stdout
            assert result.stderr == ''
        finally:
            finished.touch()
        stdout, stderr = process.communicate(timeout=10)
        assert process.returncode == 0, stderr
        assert stdout == stderr == ''
