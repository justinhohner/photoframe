# ABOUTME: Validates staged application releases and reads protected service configuration.
# ABOUTME: Replaces the fixed application pointer without running release code as root.
import fcntl
import http.client
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
import time


def release_path(directory, revision):
    if not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('Invalid deployment revision')
    directory = Path(directory).resolve()
    release = directory / revision
    if release.is_symlink() or release.resolve().parent != directory:
        raise ValueError('Invalid release path')
    if not (release / 'manage.py').is_file() or not (release / 'venv/bin/python').is_file() or not (release / '.ready').is_file():
        raise ValueError('Incomplete release')
    if (release / '.ready').read_text() != revision + '\n':
        raise ValueError('Incomplete release')
    return release


def application_environment(path):
    allowed = {'SECRET_KEY', 'ALLOWED_HOSTS', 'PHOTOFRAME_DATA_DIR', 'PHOTOFRAME_STATIC_ROOT', 'PHOTOFRAME_HTTPS', 'DEBUG', 'CSRF_TRUSTED_ORIGINS', 'PYTHONDONTWRITEBYTECODE'}
    environment = {'PATH': '/usr/bin:/bin', 'HOME': '/var/lib/photoframe', 'LANG': 'C.UTF-8'}
    for entry in shlex.split(Path(path).read_text(), comments=True):
        key, separator, value = entry.partition('=')
        if not separator or key not in allowed:
            raise ValueError('Invalid application environment key')
        environment[key] = value
    return environment


def activate_pointer(pointer, release):
    pointer = Path(pointer)
    pending = pointer.with_name('.current.pending')
    pending.unlink(missing_ok=True)
    pending.symlink_to(release, target_is_directory=True)
    os.replace(pending, pointer)


BACKUP_CODE = """import os, sqlite3, sys
from contextlib import closing
from pathlib import Path
os.umask(0o077)
data = Path(sys.argv[1])
backup = data / 'backups' / (sys.argv[2] + '.sqlite3')
if (data / 'db.sqlite3').exists() and not backup.exists():
    with closing(sqlite3.connect(data / 'db.sqlite3')) as source:
        with closing(sqlite3.connect(backup)) as destination:
            source.backup(destination)
"""


def application_command(command, environment, log):
    subprocess.run(['/usr/bin/setpriv', '--reuid=photoframe', '--regid=photoframe',
        '--clear-groups', '--no-new-privs', '--'] + command,
        cwd='/', env=environment, stdin=subprocess.DEVNULL,
        stdout=log, stderr=subprocess.STDOUT, check=True, timeout=900)


SERVICES = ('photoframe-prepare.service', 'photoframe-sync.service', 'photoframe.service')


def service(action, unit):
    subprocess.run(['/usr/bin/systemctl', action, unit],
        env={'PATH': '/usr/bin:/bin'}, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=120)


def healthy(socket_path='/run/photoframe/gunicorn.sock'):
    connection = http.client.HTTPConnection('localhost', timeout=3)
    transport = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    transport.settimeout(3)
    try:
        transport.connect(socket_path)
        connection.sock = transport
        connection.request('GET', '/admin/login/', headers={'Host': 'localhost', 'X-Forwarded-Proto': 'https'})
        response = connection.getresponse()
        return response.status == 200
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()
        transport.close()


def activate(revision):
    if os.geteuid() != 0:
        raise PermissionError('Activation requires the installed privileged helper')
    release = release_path('/var/lib/photoframe-releases', revision)
    environment = application_environment('/etc/photoframe/environment')
    if environment.get('PHOTOFRAME_DATA_DIR') != '/var/lib/photoframe':
        raise ValueError('Unsupported application data directory')
    os.umask(0o077)
    with open('/run/lock/photoframe-deployment.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        maintenance = Path('/run/photoframe-maintenance')
        maintenance.touch(mode=0o644)
        maintenance.chmod(0o644)
        # Background workers write the same database, so they stop before the backup and migrations.
        for unit in SERVICES:
            service('stop', unit)
        with open('/var/log/photoframe-deployment.log', 'w') as log:
            application_command(['/usr/bin/python3', '-I', '-c', BACKUP_CODE,
                '/var/lib/photoframe', revision], environment, log)
            python = str(release / 'venv/bin/python')
            for arguments in [['check', '--deploy', '--fail-level', 'WARNING'],
                    ['migrate', '--noinput'], ['collectstatic', '--noinput']]:
                application_command([python, str(release / 'manage.py')] + arguments, environment, log)
            activate_pointer('/opt/photoframe/current', release)
            service('start', 'photoframe.service')
            for attempt in range(30):
                if healthy():
                    service('start', 'photoframe-sync.service')
                    service('start', 'photoframe-prepare.service')
                    maintenance.unlink()
                    return
                time.sleep(2)
            service('stop', 'photoframe.service')
            raise RuntimeError('Application health check failed; maintenance remains enabled')


def main():
    if len(sys.argv) != 2 or not re.fullmatch('[0-9a-f]{40}', sys.argv[1]):
        print('Invalid deployment revision', file=sys.stderr)
        return 2
    try:
        activate(sys.argv[1])
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        print('Activation failed; inspect the protected device deployment log and maintenance state', file=sys.stderr)
        return 1
    print('Application release activated and healthy')
    return 0


if __name__ == '__main__':
    sys.exit(main())
