# ABOUTME: Exercises release validation and protected environment parsing with real files.
# ABOUTME: Rejects deployment arguments and paths outside the application release store.
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parent.parent
SHA = 'a' * 40


@pytest.mark.parametrize('revision', ['main', '../main', 'a' * 39, 'A' * 40, 'a' * 40 + '\n'])
def test_activation_rejects_invalid_revisions(revision, tmp_path):
    from installation.activation import release_path
    with pytest.raises(ValueError, match='revision'):
        release_path(tmp_path, revision)


def test_activation_requires_a_complete_release(tmp_path):
    from installation.activation import release_path
    release = tmp_path / SHA
    release.mkdir()
    with pytest.raises(ValueError, match='Incomplete'):
        release_path(tmp_path, SHA)
    (release / 'venv/bin').mkdir(parents=True)
    (release / 'venv/bin/python').touch()
    (release / 'manage.py').touch()
    (release / '.ready').write_text(SHA + '\n')
    assert release_path(tmp_path, SHA) == release


def test_activation_rejects_release_symlink_escape(tmp_path):
    from installation.activation import release_path
    (tmp_path / SHA).symlink_to(tmp_path.parent, target_is_directory=True)
    with pytest.raises(ValueError, match='release path'):
        release_path(tmp_path, SHA)


def test_environment_is_data_and_cannot_override_execution_paths(tmp_path):
    from installation.activation import application_environment
    config = tmp_path / 'environment'
    config.write_text('SECRET_KEY="$(touch /tmp/never-executed)"\nALLOWED_HOSTS="localhost,127.0.0.1"\nPHOTOFRAME_DATA_DIR="/var/lib/photoframe"\nPHOTOFRAME_STATIC_ROOT="/var/cache/photoframe/static"\n')
    environment = application_environment(config)
    assert environment['SECRET_KEY'] == '$(touch /tmp/never-executed)'
    assert environment['PATH'] == '/usr/bin:/bin'
    assert environment['HOME'] == '/var/lib/photoframe'
    config.write_text('PYTHONPATH=/tmp/evil\n')
    with pytest.raises(ValueError, match='environment key'):
        application_environment(config)


def test_pointer_replacement_is_atomic_and_preserves_release(tmp_path):
    from installation.activation import activate_pointer
    release = tmp_path / SHA
    release.mkdir()
    pointer = tmp_path / 'current'
    activate_pointer(pointer, release)
    assert pointer.is_symlink() and pointer.resolve() == release
    activate_pointer(pointer, release)
    assert pointer.resolve() == release
    assert not (tmp_path / '.current.pending').exists()


def test_activation_command_rejects_arguments_before_privileged_operations():
    result = subprocess.run([sys.executable, '-I', str(ROOT / 'installation/activation.py'), '../invalid'], capture_output=True, text=True)
    assert result.returncode == 2
    assert result.stdout == ''
    assert result.stderr == 'Invalid deployment revision\n'


def test_installer_environment_is_accepted(tmp_path):
    from installation.activation import application_environment
    config = tmp_path / 'environment'
    config.write_text('PYTHONDONTWRITEBYTECODE="1"\n')
    assert application_environment(config)['PYTHONDONTWRITEBYTECODE'] == '1'


def test_activation_has_a_fixed_root_boundary():
    source = (ROOT / 'installation/activation.py').read_text()
    assert "'/usr/bin/setpriv', '--reuid=photoframe', '--regid=photoframe'" in source
    assert "'--clear-groups', '--no-new-privs'" in source
    assert "['/usr/bin/systemctl', action, unit]" in source
    assert "SERVICES = ('photoframe-prepare.service', 'photoframe-sync.service', 'photoframe.service')" in source
    assert "'/run/photoframe-maintenance'" in source
    assert "'/etc/photoframe/environment'" in source
    assert 'shell=True' not in source


def test_backup_command_creates_a_consistent_private_database_copy(tmp_path):
    from contextlib import closing
    import sqlite3
    from installation.activation import BACKUP_CODE
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'backups').mkdir()
    with closing(sqlite3.connect(data / 'db.sqlite3')) as database, database:
        database.execute('CREATE TABLE images (name TEXT)')
        database.execute("INSERT INTO images VALUES ('photo.jpg')")
    result = subprocess.run([sys.executable, '-c', BACKUP_CODE, str(data), SHA], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout == result.stderr == ''
    backup = data / 'backups' / (SHA + '.sqlite3')
    assert backup.stat().st_mode & 0o777 == 0o600
    with closing(sqlite3.connect(backup)) as database:
        assert database.execute('SELECT name FROM images').fetchall() == [('photo.jpg',)]
    result = subprocess.run([sys.executable, '-c', BACKUP_CODE, str(data), SHA], capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout == result.stderr == ''


@pytest.fixture
def socket_directory():
    import tempfile
    with tempfile.TemporaryDirectory(dir='/tmp') as directory:
        yield Path(directory)


@pytest.mark.parametrize('reply,expected', [(b'HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n', True),
    (b'HTTP/1.1 500 Internal Server Error\r\nContent-Length: 0\r\n\r\n', False), (b'broken\r\n\r\n', False)])
def test_health_check_uses_a_real_unix_socket(socket_directory, reply, expected):
    import socket
    import threading
    from installation.activation import healthy
    path = str(socket_directory / 'app.sock')
    requests = []
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(path)
        server.listen(1)
        server.settimeout(5)
        def respond():
            connection, _ = server.accept()
            with connection:
                requests.append(connection.recv(4096))
                connection.sendall(reply)
        worker = threading.Thread(target=respond)
        worker.start()
        try:
            result = healthy(path)
        finally:
            worker.join(timeout=6)
        assert result is expected
        assert not worker.is_alive()
    assert b'GET /admin/login/ HTTP/1.1' in requests[0]
    assert b'X-Forwarded-Proto: https' in requests[0]


def test_health_check_rejects_unavailable_socket(tmp_path):
    from installation.activation import healthy
    assert healthy(str(tmp_path / 'missing.sock')) is False


def test_release_marker_must_match_revision(tmp_path):
    from installation.activation import release_path
    release = tmp_path / SHA
    (release / 'venv/bin').mkdir(parents=True)
    (release / 'venv/bin/python').touch()
    (release / 'manage.py').touch()
    (release / '.ready').write_text('b' * 40 + '\n')
    with pytest.raises(ValueError, match='Incomplete'):
        release_path(tmp_path, SHA)
