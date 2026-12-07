# ABOUTME: Verifies deployment artifacts against locked dependencies and real tooling.
# ABOUTME: Checks installer templates, database backups, and native dependency readiness.
import json
import copy
import re
import sqlite3
from contextlib import closing

import yaml
import subprocess
import sys
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parent.parent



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


def render_sync_unit(interval=60):
    from jinja2 import Environment, FileSystemLoader
    environment = Environment(loader=FileSystemLoader(ROOT / 'ansible/templates'))
    return environment.get_template('photoframe-sync.service.j2').render(photoframe_drive_poll_interval=interval)


def unit_settings(text):
    return dict(line.split('=', 1) for line in text.splitlines() if '=' in line and not line.startswith('#'))


def test_sync_service_is_independent_unprivileged_and_low_priority():
    unit = unit_settings(render_sync_unit(45))
    assert unit['ExecStart'] == '/opt/photoframe/current/venv/bin/python /opt/photoframe/current/manage.py poll_drive --interval 45 --no-color'
    assert (unit['User'], unit['Group']) == ('photoframe', 'photoframe')
    assert unit['EnvironmentFile'] == '/etc/photoframe/environment'
    assert unit['ReadWritePaths'] == '/var/lib/photoframe'
    assert (unit['Nice'], unit['IOSchedulingClass'], unit['CPUSchedulingPolicy']) == ('10', 'idle', 'batch')
    assert (unit['Restart'], unit['RestartSec']) == ('on-failure', '30')
    assert unit['KillSignal'] == 'SIGTERM'
    assert unit['Environment'] == 'PYTHONUNBUFFERED=1'
    assert unit['WantedBy'] == 'multi-user.target'
    for setting in ['NoNewPrivileges=true', 'ProtectSystem=strict', 'ProtectHome=true', 'PrivateTmp=true', 'PrivateDevices=true']:
        assert setting in render_sync_unit()
    text = render_sync_unit()
    for dependency in ['Requires=', 'BindsTo=', 'PartOf=', 'kiosk', 'graphical', 'photoframe.service', 'MemoryMax', 'CPUQuota']:
        assert dependency not in text


def test_application_service_does_not_depend_on_sync():
    template = (ROOT / 'ansible/templates/photoframe.service.j2').read_text()
    assert 'photoframe-sync' not in template


def test_installer_and_standalone_playbook_provision_the_sync_service():
    install = yaml.safe_load((ROOT / 'ansible/install.yml').read_text())[0]
    assert {'name': 'Run Drive synchronization in the background', 'ansible.builtin.import_tasks': 'tasks/sync.yml'} in install['tasks']
    handlers = {handler['name']: handler['ansible.builtin.systemd_service'] for handler in install['handlers']}
    assert handlers['Restart photoframe-sync'] == {'name': 'photoframe-sync', 'daemon_reload': True, 'state': 'restarted'}
    standalone = yaml.safe_load((ROOT / 'ansible/sync.yml').read_text())[0]
    assert standalone['become'] is True
    assert {'ansible.builtin.import_tasks': 'tasks/sync.yml', 'name': 'Run Drive synchronization in the background'} in standalone['tasks']
    assert standalone['handlers'] == [h for h in install['handlers'] if h['name'] in ('Restart photoframe-sync', 'Restart photoframe-prepare')]
    assert yaml.safe_load((ROOT / 'ansible/vars.yml').read_text())['photoframe_drive_poll_interval'] == 60
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/sync.yml').read_text())
    unit = next(t['ansible.builtin.template'] for t in tasks if 'ansible.builtin.template' in t)
    assert unit == {'src': 'photoframe-sync.service.j2', 'dest': '/etc/systemd/system/photoframe-sync.service',
                    'owner': 'root', 'group': 'root', 'mode': '0644'}
    enable = next(t['ansible.builtin.systemd_service'] for t in tasks if 'ansible.builtin.systemd_service' in t)
    assert enable == {'name': 'photoframe-sync', 'enabled': True, 'state': 'started', 'daemon_reload': True}
    application = yaml.safe_load((ROOT / 'ansible/tasks/application.yml').read_text())
    pointer = next(t for t in application if t['name'] == 'Activate the committed release')
    assert pointer['notify'] == ['Restart photoframe', 'Restart photoframe-sync', 'Restart photoframe-prepare']


def test_preparation_service_is_independent_unprivileged_and_lowest_priority():
    from jinja2 import Environment, FileSystemLoader
    text = Environment(loader=FileSystemLoader(ROOT / 'ansible/templates')).get_template('photoframe-prepare.service.j2').render()
    unit = unit_settings(text)
    assert unit['ExecStart'] == '/opt/photoframe/current/venv/bin/python /opt/photoframe/current/manage.py prepare_images --no-color'
    assert (unit['User'], unit['Group'], unit['ReadWritePaths']) == ('photoframe', 'photoframe', '/var/lib/photoframe')
    assert (unit['Nice'], unit['IOSchedulingClass'], unit['CPUSchedulingPolicy']) == ('15', 'idle', 'batch')
    assert (unit['Restart'], unit['RestartSec'], unit['Environment']) == ('on-failure', '30', 'PYTHONUNBUFFERED=1')
    for setting in ['NoNewPrivileges=true', 'ProtectSystem=strict', 'ProtectHome=true', 'PrivateTmp=true', 'PrivateDevices=true']:
        assert setting in text
    for dependency in ['Requires=', 'BindsTo=', 'PartOf=', 'kiosk', 'graphical', 'photoframe.service', 'photoframe-sync', 'MemoryMax', 'CPUQuota']:
        assert dependency not in text
    install = yaml.safe_load((ROOT / 'ansible/install.yml').read_text())[0]
    assert {'name': 'Prepare display copies in the background', 'ansible.builtin.import_tasks': 'tasks/prepare.yml'} in install['tasks']
    handlers = {handler['name']: handler['ansible.builtin.systemd_service'] for handler in install['handlers']}
    assert handlers['Restart photoframe-prepare'] == {'name': 'photoframe-prepare', 'daemon_reload': True, 'state': 'restarted'}
    standalone = yaml.safe_load((ROOT / 'ansible/sync.yml').read_text())[0]
    assert {'name': 'Prepare display copies in the background', 'ansible.builtin.import_tasks': 'tasks/prepare.yml'} in standalone['tasks']
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/prepare.yml').read_text())
    assert next(t['ansible.builtin.template'] for t in tasks if 'ansible.builtin.template' in t) == {
        'src': 'photoframe-prepare.service.j2', 'dest': '/etc/systemd/system/photoframe-prepare.service',
        'owner': 'root', 'group': 'root', 'mode': '0644'}
    assert next(t['ansible.builtin.systemd_service'] for t in tasks if 'ansible.builtin.systemd_service' in t) == {
        'name': 'photoframe-prepare', 'enabled': True, 'state': 'started', 'daemon_reload': True}


@pytest.mark.parametrize('playbook', ['install.yml', 'sync.yml'])
def test_sync_playbooks_pass_syntax_check(playbook):
    result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', str(ROOT / 'ansible/inventory.yml'),
        str(ROOT / 'ansible' / playbook), '--syntax-check'], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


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
    with closing(sqlite3.connect(source)) as database, database:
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
        with closing(sqlite3.connect(backup)) as database:
            assert database.execute('SELECT name FROM photos').fetchall() == [('photo.jpg',)]


def test_dependency_readiness_loads_native_extensions():
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/application.yml').read_text())
    task = next(task for task in tasks if task['name'] == 'Verify installed Python dependencies')
    code = task['ansible.builtin.command']['argv'][-1]
    code += '; import sys; assert "cryptography.hazmat.bindings._rust" in sys.modules; assert "_cffi_backend" in sys.modules; assert "PIL._imaging" in sys.modules'
    result = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr == ''


def test_application_automation_directories_are_private():
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/application.yml').read_text())
    directories = next(task for task in tasks if task['name'] == 'Create application directories')['loop']
    for path in ['/var/lib/photoframe/.ansible', '/var/lib/photoframe/.ansible/tmp']:
        entry = next((entry for entry in directories if entry['path'] == path), None)
        assert entry == {'path': path, 'owner': 'photoframe', 'mode': '0700'}


def test_management_commands_pass_configuration_only_through_standard_input():
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/application.yml').read_text())
    names = ['Validate production configuration', 'Apply database migrations', 'Collect application static assets',
        'Provision administrator using secret standard input']
    for task in tasks:
        if task['name'] in names:
            assert 'photoframe_environment' not in str(task.get('environment', {}))
            assert 'photoframe_environment' in task['ansible.builtin.command']['stdin']
            assert task['ansible.builtin.command']['argv'][1] == 'management.py'
            assert task['no_log'] is True
