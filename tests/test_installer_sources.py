# ABOUTME: Tests source-built wheel validation and hash-locked installation inputs.
# ABOUTME: Rejects renamed compatibility tags and preserves source version pins.
import hashlib
from pathlib import Path
from zipfile import ZipFile

import pytest
from packaging.tags import Tag


@pytest.fixture
def source_record():
    return {'package': 'example', 'version': '1.0.0'}


def make_wheel(directory, filename='example-1.0.0-py3-none-any.whl', tag='py3-none-any', version='1.0.0'):
    from wheel.wheelfile import WheelFile
    path = directory / filename
    with WheelFile(path, 'w') as wheel:
        wheel.writestr('example/__init__.py', '# ABOUTME: Provides the test package.\n# ABOUTME: Exercises wheel integrity validation.\n')
        wheel.writestr('example-1.0.0.dist-info/METADATA', 'Metadata-Version: 2.1\nName: example\nVersion: ' + version + '\n')
        wheel.writestr('example-1.0.0.dist-info/WHEEL', 'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: ' + tag + '\n')
    return path


def test_source_wheel_lock_contains_verified_artifact_hash(tmp_path, source_record):
    from installation.dependencies import wheel_lock
    path = make_wheel(tmp_path)
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    assert wheel_lock([source_record], tmp_path) == 'example==1.0.0 --hash=sha256:' + expected + '\n'


def test_renamed_platform_tag_is_rejected(tmp_path, source_record):
    from installation.dependencies import wheel_lock
    make_wheel(tmp_path, 'example-1.0.0-cp313-cp313-linux_armv6l.whl', 'cp313-cp313-linux_armv7l')
    with pytest.raises(ValueError, match='metadata tags'):
        wheel_lock([source_record], tmp_path, {Tag('cp313', 'cp313', 'linux_armv6l')})


def test_unsupported_platform_is_rejected(tmp_path, source_record):
    from installation.dependencies import wheel_lock
    make_wheel(tmp_path, 'example-1.0.0-cp313-cp313-linux_armv7l.whl', 'cp313-cp313-linux_armv7l')
    with pytest.raises(ValueError, match='compatible wheel'):
        wheel_lock([source_record], tmp_path, {Tag('cp313', 'cp313', 'linux_armv6l')})


def test_source_wheel_metadata_version_must_match(tmp_path, source_record):
    from installation.dependencies import wheel_lock
    make_wheel(tmp_path, version='2.0.0')
    with pytest.raises(ValueError, match='version'):
        wheel_lock([source_record], tmp_path)


def test_missing_source_wheel_is_rejected(tmp_path, source_record):
    from installation.dependencies import wheel_lock
    with pytest.raises(ValueError, match='compatible wheel'):
        wheel_lock([source_record], tmp_path)


def test_installer_builds_hash_checked_sources_under_separate_identity():
    import json
    import yaml
    root = Path(__file__).resolve().parent.parent
    sources = json.loads((root / 'ansible/files/native-sources.json').read_text())
    runtime = (root / 'requirements.txt').read_text()
    assert [source['package'] for source in sources] == ['cffi', 'pillow', 'cryptography']
    for source in sources:
        assert source['package'] + '==' + source['version'] in runtime
        assert source['sha256'] in runtime
        assert source['url'].startswith('https://files.pythonhosted.org/')
        assert source['filename'].endswith('.tar.gz')
    task = yaml.safe_load((root / 'ansible/tasks/build-source.yml').read_text())[0]
    assert task['become_user'] == 'photoframe-build'
    command = task['ansible.builtin.command']['argv']
    assert '--no-binary=:all:' in command
    assert '--require-hashes' in command
    assert '--no-build-isolation' in command
    assert task['environment']['CARGO_BUILD_JOBS'] == '1'
    application = (root / 'ansible/tasks/application.yml').read_text()
    assert 'piwheels.org' not in application
    assert 'sources.yml' in application


@pytest.mark.parametrize('package', [None, 'example', 'absent'])
def test_wheel_lock_command_line(tmp_path, source_record, package, monkeypatch, capsys):
    import json
    import sys
    from installation.dependencies import main
    make_wheel(tmp_path)
    manifest = tmp_path / 'sources.json'
    manifest.write_text(json.dumps([source_record]))
    args = ['dependencies', '--sources', str(manifest), '--directory', str(tmp_path)]
    if package:
        args += ['--package', package]
    monkeypatch.setattr(sys, 'argv', args)
    if package == 'absent':
        with pytest.raises(SystemExit) as error:
            main()
        assert error.value.code == 2
        assert 'Package is absent from source manifest' in capsys.readouterr().err
    else:
        main()
        captured = capsys.readouterr()
        assert captured.out.startswith('example==1.0.0 --hash=sha256:')
        assert captured.err == ''


def test_native_install_retries_until_verified_success():
    import yaml
    root = Path(__file__).resolve().parent.parent
    tasks = yaml.safe_load((root / 'ansible/tasks/sources.yml').read_text())
    install = next(task for task in tasks if task['name'] == 'Install locally compiled application dependencies')
    assert 'photoframe_installed_native' in install['when']
    application = yaml.safe_load((root / 'ansible/tasks/application.yml').read_text())
    names = [task['name'] for task in application]
    assert names.index('Record verified native installation') > names.index('Check installed dependency consistency')


def test_builder_remote_temporary_directories_are_private():
    import yaml
    root = Path(__file__).resolve().parent.parent
    tasks = yaml.safe_load((root / 'ansible/tasks/sources.yml').read_text())
    directories = {}
    for task in tasks:
        if task.get('ansible.builtin.file', {}).get('mode') == '0700':
            for path in task.get('loop', []):
                directories[path] = task['ansible.builtin.file']
    for path in ['/var/cache/photoframe-build/.ansible', '/var/cache/photoframe-build/.ansible/tmp']:
        assert directories[path]['owner'] == 'photoframe-build'


def test_modified_wheel_payload_is_rejected(tmp_path, source_record):
    from installation.dependencies import wheel_lock
    from wheel.wheelfile import WheelError
    path = make_wheel(tmp_path)
    with ZipFile(path) as archive:
        entries = {name: archive.read(name) for name in archive.namelist()}
    entries['example/__init__.py'] = b'print("modified package bytes")\n'
    with ZipFile(path, 'w') as archive:
        for name, contents in entries.items():
            archive.writestr(name, contents)
    with pytest.raises(WheelError, match='Hash mismatch'):
        wheel_lock([source_record], tmp_path)


def test_source_build_exposes_pinned_frontend_executables():
    import yaml
    root = Path(__file__).resolve().parent.parent
    task = yaml.safe_load((root / 'ansible/tasks/build-source.yml').read_text())[0]
    path = task['environment'].get('PATH', '').split(':')
    assert path[0] == '/var/cache/photoframe-build/venv/bin'
    assert '/usr/bin' in path
