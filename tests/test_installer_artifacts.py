# ABOUTME: Verifies deployment artifacts against locked dependencies and real tooling.
# ABOUTME: Checks that installer templates and ARMv6 wheels retain security controls.
import json
import copy
import re
import sqlite3

import yaml
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent


def test_pi_wheels_are_hash_locked():
    records = json.loads((ROOT / 'ansible/files/pi-wheels.json').read_text())
    lock = (ROOT / 'requirements.txt').read_text()
    assert {record['package'] for record in records} == {'cryptography', 'pillow', 'cffi'}
    assert {record['filename'].rsplit('-', 1)[1] for record in records} == {'linux_armv6l.whl', 'linux_armv7l.whl'}
    for record in records:
        assert f"{record['package']}=={record['version']}" in lock
        assert '--hash=sha256:' + record['sha256'] in lock
        assert record['filename'].endswith(('linux_armv6l.whl', 'linux_armv7l.whl'))
        assert '-cp313-' in record['filename']
        assert record['url'].startswith('https://www.piwheels.org/simple/')
        assert record['apt_dependencies']


def test_ansible_playbook_syntax():
    result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', str(ROOT / 'ansible/inventory.yml'),
        str(ROOT / 'ansible/install.yml'), '--syntax-check'], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'playbook:' in result.stdout
    assert_expected_controller_output(result.stderr)


def test_secret_template_has_restricted_persistent_paths():
    template = (ROOT / 'ansible/templates/environment.j2').read_text()
    assert 'PHOTOFRAME_DATA_DIR="/var/lib/photoframe"' in template
    assert 'PHOTOFRAME_STATIC_ROOT="/var/cache/photoframe/static"' in template
    assert 'DEBUG="0"' in template
    assert 'PHOTOFRAME_HTTPS="1"' in template


def test_service_uses_unix_socket_and_unprivileged_identity():
    template = (ROOT / 'ansible/templates/photoframe.service.j2').read_text()
    assert 'User=photoframe' in template
    assert 'unix:/run/photoframe/gunicorn.sock' in template
    assert 'ProtectSystem=strict' in template
    assert 'NoNewPrivileges=true' in template


def assert_expected_controller_output(stderr):
    if stderr:
        assert re.fullmatch(
            r'[^\n]+/_ssh_agent\.py:\d+: CryptographyDeprecationWarning: DSA is deprecated and support will be removed in a future release\. Use a more modern signature algorithm\.\n  from cryptography\.hazmat\.primitives\.asymmetric\.dsa import \(\n', stderr
        ), stderr


@pytest.mark.parametrize('release_changes', [False, True])
def test_database_backup_only_runs_for_a_release_change(tmp_path, release_changes):
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/application.yml').read_text())
    task = copy.deepcopy(next(task for task in tasks if task['name'] == 'Back up the database before release migrations'))
    source = tmp_path / 'source.sqlite3'
    backup = tmp_path / 'backup.sqlite3'
    with sqlite3.connect(source) as database:
        database.execute('CREATE TABLE photos (name TEXT)')
        database.execute("INSERT INTO photos VALUES ('photo.jpg')")
    releases = tmp_path / 'releases'
    releases.mkdir()
    (releases / 'active').mkdir()
    current = tmp_path / 'current'
    current.symlink_to(releases / 'active')
    selected = releases / ('selected' if release_changes else 'active')
    command = task['ansible.builtin.command']
    command['argv'][0] = sys.executable
    command['argv'][-2:] = [str(source), str(backup)]
    command['creates'] = str(backup)
    task['become'] = False
    play = [{'name': 'Verify database backup policy', 'hosts': 'localhost', 'gather_facts': False,
        'vars': {'ansible_python_interpreter': sys.executable, 'photoframe_database': {'stat': {'exists': source.exists()}},
            'photoframe_active_release': {'stat': {'lnk_source': str(current.resolve())}},
            'photoframe_release': str(selected)}, 'tasks': [task]}]
    path = tmp_path / 'backup.yml'
    path.write_text(yaml.safe_dump(play))
    result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', 'localhost,',
        '-c', 'local', str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_expected_controller_output(result.stderr)
    assert backup.exists() is release_changes
    if release_changes:
        with sqlite3.connect(backup) as database:
            assert database.execute('SELECT name FROM photos').fetchall() == [('photo.jpg',)]


def test_dependency_readiness_loads_native_extensions():
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/application.yml').read_text())
    task = next(task for task in tasks if task['name'] == 'Verify installed Python dependencies')
    code = task['ansible.builtin.command']['argv'][-1]
    code += '; import sys; assert "cryptography.hazmat.bindings._rust" in sys.modules; assert "_cffi_backend" in sys.modules; assert "PIL._imaging" in sys.modules'
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr == ''
