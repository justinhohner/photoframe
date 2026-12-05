# ABOUTME: Tests dependency wheel validation and hash-locked installation inputs.
# ABOUTME: Rejects renamed compatibility tags and preserves source version pins.
import hashlib
from pathlib import Path
from zipfile import ZipFile

import pytest
from packaging.tags import Tag


@pytest.fixture
def package_record():
    return {'package': 'example', 'version': '1.0.0'}


def make_wheel(directory, filename='example-1.0.0-py3-none-any.whl', tag='py3-none-any', version='1.0.0'):
    from wheel.wheelfile import WheelFile
    path = directory / filename
    with WheelFile(path, 'w') as wheel:
        wheel.writestr('example/__init__.py', '# ABOUTME: Provides the test package.\n# ABOUTME: Exercises wheel integrity validation.\n')
        wheel.writestr('example-1.0.0.dist-info/METADATA', 'Metadata-Version: 2.1\nName: example\nVersion: ' + version + '\n')
        wheel.writestr('example-1.0.0.dist-info/WHEEL', 'Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: ' + tag + '\n')
    return path


def test_wheel_lock_contains_verified_artifact_hash(tmp_path, package_record):
    from installation.dependencies import wheel_lock
    path = make_wheel(tmp_path)
    expected = hashlib.sha256(path.read_bytes()).hexdigest()
    assert wheel_lock([package_record], tmp_path) == 'example==1.0.0 --hash=sha256:' + expected + '\n'


def test_renamed_platform_tag_is_rejected(tmp_path, package_record):
    from installation.dependencies import wheel_lock
    make_wheel(tmp_path, 'example-1.0.0-cp313-cp313-linux_armv6l.whl', 'cp313-cp313-linux_armv7l')
    with pytest.raises(ValueError, match='metadata tags'):
        wheel_lock([package_record], tmp_path, {Tag('cp313', 'cp313', 'linux_armv6l')})


def test_unsupported_platform_is_rejected(tmp_path, package_record):
    from installation.dependencies import wheel_lock
    make_wheel(tmp_path, 'example-1.0.0-cp313-cp313-linux_armv7l.whl', 'cp313-cp313-linux_armv7l')
    with pytest.raises(ValueError, match='compatible wheel'):
        wheel_lock([package_record], tmp_path, {Tag('cp313', 'cp313', 'linux_armv6l')})


def test_wheel_metadata_version_must_match(tmp_path, package_record):
    from installation.dependencies import wheel_lock
    make_wheel(tmp_path, version='2.0.0')
    with pytest.raises(ValueError, match='version'):
        wheel_lock([package_record], tmp_path)


def test_missing_wheel_is_rejected(tmp_path, package_record):
    from installation.dependencies import wheel_lock
    with pytest.raises(ValueError, match='compatible wheel'):
        wheel_lock([package_record], tmp_path)


def test_installer_uses_hash_checked_prebuilt_dependencies():
    import json
    import yaml
    root = Path(__file__).resolve().parent.parent
    records = json.loads((root / 'ansible/files/pi-wheels.json').read_text())
    runtime = (root / 'requirements.txt').read_text()
    assert {record['package'] for record in records} == {'cffi', 'pillow', 'cryptography'}
    for record in records:
        assert record['package'] + '==' + record['version'] in runtime
        assert record['sha256'] in runtime
        assert record['url'].startswith('https://www.piwheels.org/simple/')
        assert record['filename'].endswith('-linux_armv6l.whl')
        assert record['metadata_platform'] == 'linux_armv7l'
    tasks = yaml.safe_load((root / 'ansible/tasks/wheels.yml').read_text())
    preparation = next(task for task in tasks if task['name'] == 'Prepare verified native wheels on the controller')
    assert preparation['delegate_to'] == 'localhost'
    assert preparation['become'] is False
    download = next(task for task in tasks if task['name'] == 'Download hash-pinned published wheels on the controller')
    assert 'sha256:' in download['ansible.builtin.get_url']['checksum']
    assert 'cargo' not in (root / 'ansible/tasks/application.yml').read_text()
    application = yaml.safe_load((root / 'ansible/tasks/application.yml').read_text())
    names = [task['name'] for task in application]
    assert names.index('Record verified native installation') > names.index('Check installed dependency consistency')
    install = next(task for task in tasks if task['name'] == 'Install verified native dependencies')
    assert 'photoframe_installed_native' in install['when']
    assert '--require-hashes' in install['ansible.builtin.pip']['extra_args']


@pytest.mark.parametrize('platform', ['linux_armv6l', 'linux_armv7l'])
def test_prebuilt_wheel_command_line(tmp_path, published_wheel, platform, monkeypatch, capsys):
    import json
    import sys
    from installation.dependencies import main
    record, originals = published_wheel
    manifest = tmp_path / 'wheels.json'
    manifest.write_text(json.dumps([record]))
    monkeypatch.setattr(sys, 'argv', ['dependencies', '--manifest', str(manifest), '--originals', str(originals),
        '--directory', str(tmp_path / 'prepared'), '--platform', platform])
    main()
    output = capsys.readouterr()
    assert output.out.startswith('example==1.0.0 --hash=sha256:')
    assert output.err == ''


def test_modified_wheel_payload_is_rejected(tmp_path, package_record):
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
        wheel_lock([package_record], tmp_path)


@pytest.fixture
def published_wheel(tmp_path):
    directory = tmp_path / 'originals'
    directory.mkdir()
    path = make_wheel(directory, 'example-1.0.0-cp313-cp313-linux_armv6l.whl', 'cp313-cp313-linux_armv7l')
    return {'package': 'example', 'version': '1.0.0', 'filename': path.name,
        'metadata_platform': 'linux_armv7l', 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}, directory


def test_prebuilt_correction_preserves_payload_and_checks_tags(tmp_path, published_wheel):
    from installation.dependencies import prepare_wheels, verify_payload, wheel_lock
    record, originals = published_wheel
    destination = tmp_path / 'prepared'
    lock = prepare_wheels([record], originals, destination, 'linux_armv6l')
    output = destination / record['filename']
    verify_payload(originals / record['filename'], output)
    assert lock == wheel_lock([record], destination, {Tag('cp313', 'cp313', 'linux_armv6l')})
    assert hashlib.sha256((originals / record['filename']).read_bytes()).hexdigest() == record['sha256']


def test_prebuilt_correction_checks_published_hash(tmp_path, published_wheel):
    from installation.dependencies import prepare_wheels
    record, originals = published_wheel
    record['sha256'] = '0' * 64
    with pytest.raises(ValueError, match='hash'):
        prepare_wheels([record], originals, tmp_path / 'prepared', 'linux_armv6l')


def test_prebuilt_correction_is_deterministic(tmp_path, published_wheel, monkeypatch):
    from installation.dependencies import prepare_wheels
    record, originals = published_wheel
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '315532800')
    first = prepare_wheels([record], originals, tmp_path / 'prepared', 'linux_armv6l')
    monkeypatch.setenv('SOURCE_DATE_EPOCH', '631152000')
    second = prepare_wheels([record], originals, tmp_path / 'prepared', 'linux_armv6l')
    assert first == second


def test_prebuilt_payload_verification_rejects_changed_package_bytes(tmp_path, published_wheel):
    from installation.dependencies import verify_payload
    record, originals = published_wheel
    changed = make_wheel(tmp_path, version='2.0.0')
    with pytest.raises(ValueError, match='payload'):
        verify_payload(originals / record['filename'], changed)


@pytest.mark.parametrize('field,value,message', [
    ('filename', '../example.whl', 'filename'),
    ('metadata_platform', 'linux_aarch64', 'metadata platform'),
])
def test_prebuilt_correction_rejects_unapproved_inputs(tmp_path, published_wheel, field, value, message):
    from installation.dependencies import prepare_wheels
    record, originals = published_wheel
    record[field] = value
    with pytest.raises(ValueError, match=message):
        prepare_wheels([record], originals, tmp_path / 'prepared', 'linux_armv6l')


def test_prebuilt_correction_rejects_unsupported_target(tmp_path, published_wheel):
    from installation.dependencies import prepare_wheels
    record, originals = published_wheel
    with pytest.raises(ValueError, match='Unsupported wheel platform'):
        prepare_wheels([record], originals, tmp_path / 'prepared', 'linux_aarch64')


def test_payload_verification_rejects_other_wheel_header_changes(tmp_path, published_wheel):
    from installation.dependencies import verify_payload
    from wheel.wheelfile import WheelFile
    record, originals = published_wheel
    original = originals / record['filename']
    with WheelFile(original) as archive:
        entries = {name: archive.read(name) for name in archive.namelist() if not name.endswith('/RECORD')}
    name = next(name for name in entries if name.endswith('/WHEEL'))
    entries[name] = entries[name].replace(b'Root-Is-Purelib: true', b'Root-Is-Purelib: false')
    prepared = tmp_path / record['filename']
    with WheelFile(prepared, 'w') as archive:
        for name, contents in entries.items():
            archive.writestr(name, contents)
    with pytest.raises(ValueError, match='payload'):
        verify_payload(original, prepared)
