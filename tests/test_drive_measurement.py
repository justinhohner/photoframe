# ABOUTME: Checks that live metadata measurements reuse the protected installer input path.
# ABOUTME: Keeps content downloading and production credential output outside benchmarks.
from pathlib import Path
import subprocess
import sys

import yaml


ROOT = Path(__file__).resolve().parent.parent


def test_drive_measurement_uses_private_stdin_and_metadata_only():
    play = yaml.safe_load((ROOT / 'ansible/measure-drive.yml').read_text())[0]
    task = next(task for task in play['tasks'] if task['name'] == 'Measure authenticated folder metadata requests')
    assert task['become_user'] == 'photoframe'
    assert task['no_log'] is True
    assert '--forward-stdin' in task['ansible.builtin.command']['argv']
    assert 'test_drive' in task['ansible.builtin.command']['argv']
    assert 'environment' in task['ansible.builtin.command']['stdin']
    assert 'download_images' not in str(play)
    assert 'op ' not in str(play)


def test_drive_measurement_playbook_syntax():
    from tests.test_installer_artifacts import assert_expected_controller_output
    result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', str(ROOT / 'ansible/inventory.yml'),
        str(ROOT / 'ansible/measure-drive.yml'), '--syntax-check'], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_expected_controller_output(result.stderr)


def test_real_ansible_reuses_the_exact_installer_environment_reader():
    import copy
    import tempfile
    from tests.test_installer_artifacts import assert_expected_controller_output
    task = copy.deepcopy(yaml.safe_load((ROOT / 'ansible/measure-drive.yml').read_text())[0]['tasks'][0])
    play = [{'hosts': 'localhost', 'gather_facts': False,
        'vars': {'ansible_python_interpreter': sys.executable}, 'tasks': [task,
            {'name': 'Verify the selected protected reader', 'ansible.builtin.assert': {'that': [
                "photoframe_measure_environment_argv[0] == '/usr/bin/python3'",
                "photoframe_measure_environment_argv[-1] == '/etc/photoframe/environment'",
                "'shlex.split' in photoframe_measure_environment_argv[-2]"]}}]}]
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', prefix='.drive-reader-test-', dir=ROOT / 'ansible') as stream:
        stream.write('# ABOUTME: Checks actual installer-reader selection.\n# ABOUTME: Executes no private reader or network commands.\n' + yaml.safe_dump(play))
        stream.flush()
        result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', 'localhost,', '-c', 'local', stream.name], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_expected_controller_output(result.stderr)
