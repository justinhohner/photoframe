# ABOUTME: Verifies application deployment reuses installed credentials without vault access.
# ABOUTME: Exercises protected environment parsing and checks credential-changing task guards.
import json
from pathlib import Path
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parent.parent


def application_tasks():
    return yaml.safe_load((ROOT / 'ansible/tasks/application.yml').read_text())


def test_deployment_reads_existing_environment_without_changing_it(tmp_path):
    tasks = application_tasks()
    task = next(task for task in tasks if task['name'] == 'Read installed application environment')
    path = tmp_path / 'environment'
    content = '# Protected configuration\nSECRET_KEY="existing secret#value"\nDEBUG="0"\nALLOWED_HOSTS="piframe,127.0.0.1"\n'
    path.write_text(content)
    path.chmod(0o600)
    command = list(task['ansible.builtin.command']['argv'])
    command[0] = sys.executable
    command[-1] = str(path)
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stderr == ''
    assert json.loads(result.stdout) == {'SECRET_KEY': 'existing secret#value', 'DEBUG': '0', 'ALLOWED_HOSTS': 'piframe,127.0.0.1'}
    assert path.read_text() == content
    assert task['no_log'] is True
    assert task['changed_when'] is False
    assert 'not photoframe_manage_credentials' in task['when']


def test_deployment_does_not_generate_rotate_or_persist_credentials():
    tasks = application_tasks()
    names = ['Prepare installation credentials on the controller', 'Hold credentials only in installer memory',
        'Define installation command environment', 'Provision administrator using secret standard input',
        'Persist and verify administrator credentials in the personal vault', 'Write protected application configuration']
    for name in names:
        task = next(task for task in tasks if task['name'] == name)
        assert task['when'] == 'photoframe_manage_credentials | bool'
    preflight = yaml.safe_load((ROOT / 'ansible/tasks/preflight.yml').read_text())
    vault = next(task for task in preflight if task['name'] == 'Verify personal vault access without creating credentials')
    assert vault['when'] == 'photoframe_manage_credentials | bool'
    protection = next(task for task in preflight if task['name'] == 'Require existing application configuration for deployment')
    assert protection['when'] == 'not photoframe_manage_credentials | bool'
    assert protection['ansible.builtin.assert']['that'] == 'photoframe_environment_status.stat.exists'
    assert yaml.safe_load((ROOT / 'ansible/vars.yml').read_text())['photoframe_manage_credentials'] is True
