# ABOUTME: Verifies deployment execution boundaries and rejection of unsafe revisions.
# ABOUTME: Checks that only the trusted host can admit releases and access the Pi key.
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parent.parent


@pytest.mark.parametrize('revision', ['main', '../main', '--upload-pack=command', 'a' * 39])
def test_deployment_rejects_non_commit_arguments_before_reading_configuration(revision):
    script = ROOT / 'ansible/files/deploy.sh'
    result = subprocess.run(['bash', str(script), revision], capture_output=True, text=True)
    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr == 'Invalid deployment revision\n'


def test_deployment_requires_both_gates_and_drops_host_privileges():
    script = (ROOT / 'ansible/files/check-deployment.sh').read_text()
    assert 'runs ci.yml' in script
    assert 'runs build.yml' in script
    assert '--ci-file' in script and '--build-file' in script
    assert 'setpriv --reuid=photoframe-deploy --regid=photoframe-deploy --init-groups --reset-env' in script
    assert 'last-success' in script
    child = (ROOT / 'ansible/files/deploy.sh').read_text()
    assert 'FETCH_HEAD' in child
    assert 'ansible/release.yml' in child
    for filename in ['check-deployment.sh', 'deploy.sh']:
        result = subprocess.run(['bash', '-n', str(ROOT / 'ansible/files' / filename)], capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        assert result.stderr == ''


def test_deployment_service_protects_app_key_and_uses_a_nonoverlapping_timer():
    service = (ROOT / 'ansible/templates/deployment.service.j2').read_text()
    timer = (ROOT / 'ansible/templates/deployment.timer.j2').read_text()
    assert 'Type=oneshot' in service
    assert 'NoNewPrivileges=true' in service
    assert 'ProtectSystem=strict' in service
    assert 'ReadWritePaths=/var/lib/photoframe-deployment /var/lib/photoframe-deploy /run' in service
    assert 'OnUnitInactiveSec=60' in timer
    assert 'Unit=photoframe-deployment.service' in timer


def test_delivery_only_stages_unprivileged_code_and_invokes_fixed_helper():
    import yaml
    play = yaml.safe_load((ROOT / 'ansible/release.yml').read_text())[0]
    assert play['become'] is False
    source = (ROOT / 'ansible/release.yml').read_text()
    assert 'tasks/wheels.yml' in source
    assert '/usr/local/lib/photoframe-deploy/activation.py' in source
    assert 'ansible.builtin.apt' not in source
    assert 'provision_admin' not in source
    assert '/var/lib/photoframe-releases/' in source
    script = (ROOT / 'ansible/files/deploy.sh').read_text()
    assert 'ansible/release.yml' in script
    assert 'ansible/install.yml' not in script


def test_device_privileges_allow_only_the_installed_activation_program():
    source = (ROOT / 'ansible/deployment-device.yml').read_text()
    assert 'NOPASSWD: ALL' not in source
    assert '/usr/bin/python3 ^-I /usr/local/lib/photoframe-deploy/activation[.]py [0-9a-f]{40}$' in source
    assert 'visudo -cf %s' in source
    assert 'owner: root' in source
    assert "mode: '0644'" in source


def test_proxy_rejects_requests_while_release_migrations_are_in_progress():
    source = (ROOT / 'ansible/templates/nginx.conf.j2').read_text()
    assert 'if (-f /run/photoframe-maintenance) { return 503; }' in source


def test_host_deployer_is_separate_and_disabled_until_device_verification():
    import yaml
    play = yaml.safe_load((ROOT / 'ansible/deployment.yml').read_text())[0]
    tasks = play['tasks']
    identity = next(task['ansible.builtin.user'] for task in tasks if 'ansible.builtin.user' in task)
    assert identity['name'] == 'photoframe-deploy'
    assert 'groups' not in identity
    assert identity['password_lock'] is True
    timer = next(task['ansible.builtin.systemd_service'] for task in tasks if task.get('name') == 'Set deployment polling activation policy')
    assert timer['enabled'] == '{{ deployment_enabled | bool }}'
    assert play['vars']['deployment_enabled'] is False
    state = next(task['ansible.builtin.file'] for task in tasks if task.get('name') == 'Protect root-owned deployment admission state')
    assert state['owner'] == 'root'
    assert state['path'] == '/var/lib/photoframe-deployment'
    assert state['mode'] == '0700'


@pytest.mark.parametrize('playbook,inventory', [('release.yml', 'inventory.yml'), ('deployment-device.yml', 'inventory.yml'), ('deployment.yml', 'runner-inventory.yml')])
def test_delivery_playbook_syntax(playbook, inventory):
    import sys
    from tests.test_installer_artifacts import assert_expected_controller_output
    result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', str(ROOT / 'ansible' / inventory),
        str(ROOT / 'ansible' / playbook), '--syntax-check'], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'playbook:' in result.stdout
    assert_expected_controller_output(result.stderr)


def test_host_controller_installs_venv_support_and_retries_incomplete_setup():
    import yaml
    tasks = yaml.safe_load((ROOT / 'ansible/deployment.yml').read_text())[0]['tasks']
    dependency = next(task for task in tasks if 'ansible.builtin.apt' in task)
    assert 'python3-venv' in dependency['ansible.builtin.apt']['name']
    create = next(task for task in tasks if task.get('name') == 'Create private delivery controller environment')
    assert tasks.index(dependency) < tasks.index(create)
    assert create['ansible.builtin.command']['creates'].endswith('/bin/pip')


def test_release_completes_a_partial_virtualenv(tmp_path):
    import copy
    import sys
    import yaml
    from tests.test_installer_artifacts import assert_expected_controller_output
    release = tmp_path / 'release'
    release.mkdir()
    environment = release / 'venv'
    subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(environment)], check=True, capture_output=True)
    tasks = yaml.safe_load((ROOT / 'ansible/release.yml').read_text())[0]['tasks']
    task = copy.deepcopy(next(task for task in tasks if task.get('name') == 'Create unprivileged application environment'))
    task['ansible.builtin.command']['argv'][0] = sys.executable
    play = [{'hosts': 'localhost', 'gather_facts': False, 'become': False,
        'vars': {'ansible_python_interpreter': sys.executable, 'photoframe_release': str(release)}, 'tasks': [task]}]
    path = tmp_path / 'complete.yml'
    path.write_text(yaml.safe_dump(play))
    result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', 'localhost,', '-c', 'local', str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_expected_controller_output(result.stderr)
    assert (environment / 'bin/pip').is_file()
    result = subprocess.run([str(environment / 'bin/python'), '-m', 'pip', '--version'], capture_output=True, text=True)
    assert result.returncode == 0 and result.stderr == ''


def test_templated_files_end_with_a_real_newline():
    import yaml
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template
    templar = Templar(loader=DataLoader(), variables={
        'deployment_public_key': 'ssh-ed25519 AAAA deploy', 'deployment_known_hosts': 'pi ssh-ed25519 AAAA',
        'photoframe_wheel_lock': 'lock', 'photoframe_revision': 'a' * 40})
    rendered = []
    for playbook in [ROOT / 'ansible' / name for name in ('deployment.yml', 'deployment-device.yml', 'release.yml')]:
        for play in yaml.safe_load(playbook.read_text()) or []:
            for task in play.get('tasks', []) if isinstance(play, dict) else []:
                content = (task.get('ansible.builtin.copy') or {}).get('content')
                if isinstance(content, str):
                    rendered.append((playbook.name, templar.template(trust_as_template(content))))
    assert len(rendered) >= 5
    for name, text in rendered:
        assert text.endswith('\n') and '\\n' not in text, name


def test_delivered_releases_include_the_management_launcher():
    import yaml
    tasks = yaml.safe_load((ROOT / 'ansible/release.yml').read_text())[0]['tasks']
    copies = [task['ansible.builtin.copy'] for task in tasks if 'ansible.builtin.copy' in task]
    launcher = [c for c in copies if c.get('src', '').endswith('installation/management.py')]
    assert launcher == [{'src': '{{ playbook_dir }}/../installation/management.py',
                         'dest': '{{ photoframe_release }}/management.py', 'mode': '0644'}]
    names = [task['name'] for task in tasks]
    assert names.index('Install the private management command launcher') < names.index('Mark the staged release ready')
