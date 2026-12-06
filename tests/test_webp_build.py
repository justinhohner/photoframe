# ABOUTME: Verifies the bounded native WebP rebuild inputs and execution policy.
# ABOUTME: Requires hash-pinned sources, ARMv6 code and runtime NEON detection.
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parent.parent


def test_webp_rebuild_requires_explicit_inputs_before_any_build():
    result = subprocess.run(['bash', str(ROOT / 'ansible/files/build-webp.sh')], capture_output=True, text=True)
    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr == 'Usage: build-webp.sh SOURCE_DIRECTORY\n'


def test_webp_rebuild_retains_native_cpu_dispatch_and_standard_packaging():
    source = (ROOT / 'ansible/files/build-webp.sh').read_text()
    assert 'DEB_CPPFLAGS_MAINT_APPEND=-DWEBP_HAVE_NEON_RTCD=1' in source
    assert '-march=armv6 -mfpu=vfp -mfloat-abi=hard' in source
    assert 'dpkg-buildpackage --build=binary --no-sign --jobs=1' in source
    assert 'EUID == 0' in source
    assert 'armv6l' in source
    assert '--nocheck' not in source and 'nocheck' not in source
    result = subprocess.run(['bash', '-n', str(ROOT / 'ansible/files/build-webp.sh')], capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout == result.stderr == ''


def test_webp_source_manifest_pins_original_and_debian_packaging():
    manifest = json.loads((ROOT / 'ansible/files/libwebp-source.json').read_text())
    assert manifest['version'] == '1.5.0'
    assert manifest['package_version'] == '1.5.0-0.1+photoframe1'
    assert {item['sha256'] for item in manifest['archives']} == {
        '7d6fab70cf844bf6769077bd5d7a74893f8ffd4dfb42861745750c63c2a5c92c',
        '0dc0e727dc5f5e04ddd41b482f964626e92658099981b57ddd156b530ae01826'}


def test_webp_build_tasks_validate_privately_before_optional_installation():
    import yaml
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/webp.yml').read_text())
    build = next(task for task in tasks if task.get('name') == 'Build native WebP packages without application credentials')
    assert build['become_user'] == 'photoframe-build'
    assert build['ansible.builtin.command']['argv'][0] == '/bin/bash'
    probe = next(task for task in tasks if task.get('name') == 'Verify all image formats against staged WebP libraries')
    install = next(task for task in tasks if task.get('name') == 'Install verified WebP packages atomically')
    assert probe['become_user'] == 'photoframe-build'
    assert probe['environment']['LD_LIBRARY_PATH'].endswith('/usr/lib/arm-linux-gnueabihf')
    assert tasks.index(probe) < tasks.index(install)
    assert install['when'] == 'photoframe_webp_install | bool'
    assert '--no-remove' in install['ansible.builtin.command']['argv']
    assert 'photoframe_webp.archives' in str(tasks)
    download = next(task for task in tasks if 'ansible.builtin.get_url' in task)
    assert download['ansible.builtin.get_url']['checksum'] == 'sha256:{{ item.sha256 }}'


def test_installation_checks_real_formats_before_credentials_and_activation():
    import yaml
    application = yaml.safe_load((ROOT / 'ansible/tasks/application.yml').read_text())
    names = [task['name'] for task in application]
    assert names.index('Verify real image formats before provisioning') < names.index('Prepare installation credentials on the controller')
    repair = next(task for task in application if task['name'] == 'Repair the reviewed ARMv6 WebP dispatch failure')
    assert repair['ansible.builtin.include_tasks'] == 'webp.yml'
    assert "photoframe_platform.architecture == 'armv6l'" in repair['when']
    assert 'photoframe_native_format_probe.rc == -4' in repair['when']
    release = yaml.safe_load((ROOT / 'ansible/release.yml').read_text())[0]['tasks']
    names = [task['name'] for task in release]
    assert names.index('Verify release image formats') < names.index('Mark the staged release ready')
    assert 'tasks/webp.yml' not in (ROOT / 'ansible/release.yml').read_text()


def test_webp_rebuild_playbook_parses_with_the_locked_controller():
    import sys
    from tests.test_installer_artifacts import assert_expected_controller_output
    result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', str(ROOT / 'ansible/inventory.yml'),
        str(ROOT / 'ansible/webp-rebuild.yml'), '--syntax-check'], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_expected_controller_output(result.stderr)


def test_build_cache_identity_includes_sources_and_recipe():
    import yaml
    tasks = yaml.safe_load((ROOT / 'ansible/tasks/webp.yml').read_text())
    cache = next(task['ansible.builtin.set_fact']['photoframe_webp_work'] for task in tasks
        if 'photoframe_webp_work' in task.get('ansible.builtin.set_fact', {}))
    assert 'photoframe_webp | to_json' in cache
    assert 'build-webp.sh' in cache
    assert "hash('sha256')" in cache


def test_real_ansible_resolves_exact_build_and_installation_paths():
    import copy
    import hashlib
    import sys
    import tempfile
    import yaml
    from tests.test_installer_artifacts import assert_expected_controller_output
    source = ROOT / 'ansible/tasks/webp.yml'
    names = {'Read the approved native WebP source manifest', 'Identify immutable native build inputs',
        'Collect exact native package installation paths'}
    tasks = [copy.deepcopy(task) for task in yaml.safe_load(source.read_text()) if task['name'] in names]
    manifest = json.loads((ROOT / 'ansible/files/libwebp-source.json').read_text())
    recipe = (ROOT / 'ansible/files/build-webp.sh').read_text().rstrip()
    digest = hashlib.sha256((json.dumps(manifest) + recipe).encode()).hexdigest()
    expected = '/var/cache/photoframe-build/webp-' + manifest['package_version'] + '-' + digest
    paths = ['/var/cache/photoframe-native/' + name + '_' + manifest['package_version'] + '_armhf.deb'
        for name in ['libwebp7', 'libsharpyuv0']]
    tasks.append({'name': 'Check resolved public paths', 'ansible.builtin.assert': {'that': [
        'photoframe_webp_work == expected_work', 'photoframe_webp_install_paths == expected_paths']}})
    play = [{'hosts': 'localhost', 'gather_facts': False, 'become': False,
        'vars': {'ansible_python_interpreter': sys.executable, 'photoframe_webp_packages': ['libwebp7', 'libsharpyuv0'],
            'expected_work': expected, 'expected_paths': paths}, 'tasks': tasks}]
    with tempfile.NamedTemporaryFile(mode='w', suffix='.yml', prefix='.webp-path-test-', dir=ROOT / 'ansible') as stream:
        stream.write('# ABOUTME: Verifies actual public build path templating.\n# ABOUTME: Runs no device or package mutation tasks.\n' + yaml.safe_dump(play))
        stream.flush()
        result = subprocess.run([str(Path(sys.executable).with_name('ansible-playbook')), '-i', 'localhost,', '-c', 'local', stream.name], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert_expected_controller_output(result.stderr)
