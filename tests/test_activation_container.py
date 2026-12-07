# ABOUTME: Exercises the installed activation helper with real systemd and Django services.
# ABOUTME: Verifies application-user migrations and fail-closed handling of migration failures.
import json
import hashlib
from pathlib import Path
import secrets
import subprocess
import time

from jinja2 import Environment, FileSystemLoader
import pytest
import yaml


ROOT = Path(__file__).resolve().parent.parent
LATEST_SITES_MIGRATION = max(path.stem for path in (ROOT / 'sites/migrations').glob('[0-9][0-9][0-9][0-9]_*.py'))
SHA = 'a' * 40
BAD_SHA = 'b' * 40


@pytest.mark.container
def test_bounded_activation_with_real_systemd(tmp_path):
    identity = secrets.token_hex(4)
    base = 'photoframe-activation-base:' + identity
    image = 'photoframe-activation:' + identity
    container = None
    build_log = tmp_path / 'build.log'
    with build_log.open('w') as output:
        result = subprocess.run(['docker', 'build', '-t', base, str(ROOT)], stdout=output, stderr=subprocess.STDOUT)
    assert result.returncode == 0, build_log.read_text()
    try:
        environment = Environment(loader=FileSystemLoader(ROOT / 'ansible/templates'))
        (tmp_path / 'photoframe.service').write_text(environment.get_template('photoframe.service.j2').render(photoframe_platform={'workers': 1}))
        (tmp_path / 'photoframe-sync.service').write_text(environment.get_template('photoframe-sync.service.j2').render(photoframe_drive_poll_interval=1))
        (tmp_path / 'photoframe-prepare.service').write_text(environment.get_template('photoframe-prepare.service.j2').render())
        (tmp_path / 'environment').write_text(environment.get_template('environment.j2').render(
            photoframe_credentials={'secret_key': secrets.token_urlsafe(64)}, photoframe_names=['localhost', '127.0.0.1']))
        (tmp_path / 'activation.py').write_bytes((ROOT / 'installation/activation.py').read_bytes())
        tasks = yaml.safe_load((ROOT / 'ansible/deployment-device.yml').read_text())[0]['tasks']
        policy = next(task['ansible.builtin.copy']['content'] for task in tasks if task.get('name') == 'Grant only isolated execution of the bounded activation helper')
        (tmp_path / 'sudoers').write_text(Environment().from_string(policy).render())
        (tmp_path / 'Dockerfile').write_text('''# ABOUTME: Runs real systemd for bounded deployment integration.
# ABOUTME: Contains no host mounts, deployment keys, or vault credentials.
ARG PHOTOFRAME_IMAGE
FROM ${PHOTOFRAME_IMAGE}
USER root
RUN apt-get update && apt-get install -y --no-install-recommends systemd-sysv python3 util-linux sudo && rm -rf /var/lib/apt/lists/*
COPY photoframe.service /etc/systemd/system/photoframe.service
COPY photoframe-sync.service /etc/systemd/system/photoframe-sync.service
COPY photoframe-prepare.service /etc/systemd/system/photoframe-prepare.service
COPY environment /etc/photoframe/environment
COPY activation.py /usr/local/lib/photoframe-deploy/activation.py
COPY sudoers /etc/sudoers.d/photoframe-deploy
RUN useradd --system --no-create-home photoframe-deploy && chmod 440 /etc/sudoers.d/photoframe-deploy && visudo -cf /etc/sudoers.d/photoframe-deploy
RUN mkdir -p /var/lib/photoframe-releases /opt/photoframe /var/lib/photoframe/images /var/lib/photoframe/backups /var/cache/photoframe/static \\
    && chmod 600 /etc/photoframe/environment \\
    && chown -R photoframe:photoframe /var/lib/photoframe /var/cache/photoframe
STOPSIGNAL SIGRTMIN+3
ENTRYPOINT ["/sbin/init"]
''')
        with build_log.open('w') as output:
            result = subprocess.run(['docker', 'build', '--build-arg', 'PHOTOFRAME_IMAGE=' + base, '-t', image, str(tmp_path)], stdout=output, stderr=subprocess.STDOUT)
        assert result.returncode == 0, build_log.read_text()
        container = subprocess.check_output(['docker', 'run', '-d', '--privileged', '--cgroupns=private',
            '--tmpfs', '/run', '--tmpfs', '/run/lock', '--tmpfs', '/tmp', image], text=True).strip()
        def execute(arguments):
            return subprocess.run(['docker', 'exec', container] + arguments, capture_output=True, text=True)
        for _ in range(60):
            result = execute(['/usr/bin/systemctl', 'show', '--property=SystemState', '--value'])
            if result.returncode == 0 and result.stdout.strip() in ['running', 'degraded']:
                break
            time.sleep(0.5)
        else:
            pytest.fail('Container systemd did not become ready: ' + result.stdout + result.stderr)
        for revision in [SHA, BAD_SHA]:
            code = ('from pathlib import Path; import shutil; '
                'release=Path("/var/lib/photoframe-releases/' + revision + '"); '
                'shutil.copytree("/app",release,ignore=shutil.ignore_patterns("data","staticfiles")); '
                '(release/"venv").symlink_to("/opt/venv"); '
                '(release/".ready").write_text("' + revision + '\\n")')
            result = execute(['/usr/bin/python3', '-c', code])
            assert result.returncode == 0, result.stderr
        helper = '/usr/local/lib/photoframe-deploy/activation.py'
        for arguments in [['/usr/bin/id'], ['/usr/bin/python3', '-c', 'print(1)'],
                ['/usr/bin/python3', '-I', helper, '../escape']]:
            denied = execute(['/usr/sbin/runuser', '-u', 'photoframe-deploy', '--', '/usr/bin/sudo', '-n'] + arguments)
            assert denied.returncode == 1
            assert denied.stdout == ''
            assert 'is not allowed to execute' in denied.stderr or 'a password is required' in denied.stderr
        allowed = execute(['/usr/sbin/runuser', '-u', 'photoframe-deploy', '--', '/usr/bin/sudo', '-n', '-l', '/usr/bin/python3', '-I', helper, SHA])
        assert allowed.returncode == 0, allowed.stderr
        assert allowed.stderr == ''
        covered = set()
        def activate(revision):
            program = """import json, runpy, sys, trace
sys.argv = [sys.argv[1], sys.argv[2]]
helper = sys.argv[0]
tracer = trace.Trace(count=True, trace=False)
status = 0
try:
    tracer.runfunc(runpy.run_path, helper, run_name='__main__')
except SystemExit as error:
    status = error.code or 0
finally:
    lines = [number for (filename, number), count in tracer.results().counts.items() if filename == helper and count]
    with open('/tmp/activation-lines.json', 'w') as output:
        json.dump(lines, output)
sys.exit(status)
"""
            result = execute(['/usr/bin/python3', '-I', '-c', program, helper, revision])
            lines = execute(['/usr/bin/cat', '/tmp/activation-lines.json'])
            assert lines.returncode == 0, lines.stderr
            covered.update(json.loads(lines.stdout))
            return result
        result = activate(SHA)
        assert result.returncode == 0, result.stdout + result.stderr
        assert result.stderr == ''
        result = execute(['/usr/bin/systemctl', 'is-active', 'photoframe.service'])
        assert result.returncode == 0 and result.stdout == 'active\n'
        result = execute(['/usr/bin/systemctl', 'is-active', 'photoframe-sync.service'])
        assert result.returncode == 0 and result.stdout == 'active\n'
        result = execute(['/usr/bin/systemctl', 'is-active', 'photoframe-prepare.service'])
        assert result.returncode == 0 and result.stdout == 'active\n'
        def polling_started(times):
            for _ in range(120):
                log = execute(['/usr/bin/journalctl', '-u', 'photoframe-sync.service', '--no-pager', '-o', 'cat'])
                if log.stdout.count('Polling Drive every 1 seconds') >= times:
                    return
                time.sleep(0.5)
            pytest.fail('Synchronization service did not start polling: ' + log.stdout)
        polling_started(1)
        first = execute(['/usr/bin/systemctl', 'show', '--property=MainPID', '--value', 'photoframe-sync.service']).stdout.strip()
        assert execute(['/usr/bin/systemctl', 'kill', '--signal=SIGKILL', 'photoframe-sync.service']).returncode == 0
        for _ in range(120):
            current = execute(['/usr/bin/systemctl', 'show', '--property=MainPID', '--value', 'photoframe-sync.service']).stdout.strip()
            if current not in ('0', first) and execute(['/usr/bin/systemctl', 'is-active', 'photoframe-sync.service']).stdout == 'active\n':
                break
            time.sleep(0.5)
        else:
            pytest.fail('Synchronization service did not restart after being killed')
        polling_started(2)
        assert execute(['/usr/bin/systemctl', 'is-active', 'photoframe.service']).stdout == 'active\n'
        result = execute(['/usr/bin/python3', '-c',
            'from pathlib import Path; assert not Path("/run/photoframe-maintenance").exists(); '
            'assert Path("/opt/photoframe/current").resolve().name == "' + SHA + '"'])
        assert result.returncode == 0, result.stderr
        migration = '''# ABOUTME: Checks the migration identity and rejects the test release.
# ABOUTME: Exercises an actual Django migration failure before release activation.
import os
from pathlib import Path
from django.db import migrations

def reject(apps, schema_editor):
    Path('/var/lib/photoframe/migration-uid').write_text(str(os.geteuid()))
    Path('/var/lib/photoframe/migration-cwd').write_text(str(Path.cwd()))
    raise RuntimeError('Intentional deployment migration rejection')

class Migration(migrations.Migration):
    dependencies = [('sites', LATEST)]
    operations = [migrations.RunPython(reject)]
'''.replace('LATEST', repr(LATEST_SITES_MIGRATION))
        result = execute(['/usr/bin/python3', '-c',
            'from pathlib import Path; Path(' + repr('/var/lib/photoframe-releases/' + BAD_SHA + '/sites/migrations/9999_reject.py') + ').write_text(' + repr(migration) + ')'])
        assert result.returncode == 0, result.stderr
        result = activate(BAD_SHA)
        assert execute(['/usr/bin/systemctl', 'is-active', 'photoframe-sync.service']).stdout == 'inactive\n'
        assert execute(['/usr/bin/systemctl', 'is-active', 'photoframe-prepare.service']).stdout == 'inactive\n'
        assert result.returncode == 1
        assert result.stdout == ''
        assert result.stderr == 'Activation failed; inspect the protected device deployment log and maintenance state\n'
        result = execute(['/usr/bin/python3', '-c',
            'from pathlib import Path; import pwd; '
            'assert Path("/run/photoframe-maintenance").exists(); '
            'assert Path("/opt/photoframe/current").resolve().name == "' + SHA + '"; '
            'assert Path("/var/lib/photoframe/migration-uid").read_text() == str(pwd.getpwnam("photoframe").pw_uid); '
            'assert Path("/var/lib/photoframe/migration-cwd").read_text() == "/"; '
            'assert Path("/var/lib/photoframe/backups/' + BAD_SHA + '.sqlite3").is_file(); '
            'assert "Intentional deployment migration rejection" in Path("/var/log/photoframe-deployment.log").read_text()'])
        assert result.returncode == 0, result.stderr
        import coverage
        source = execute(['/usr/bin/sha256sum', helper])
        assert source.returncode == 0
        assert source.stdout.split()[0] == hashlib.sha256((ROOT / 'installation/activation.py').read_bytes()).hexdigest()
        measured = coverage.CoverageData(basename=str(ROOT / '.coverage.activation'))
        measured.erase()
        measured.add_lines({str(ROOT / 'installation/activation.py'): covered})
        measured.write()
    finally:
        if container:
            subprocess.run(['docker', 'rm', '-f', container], check=True, capture_output=True)
        for tag in [image, base]:
            inspect = subprocess.run(['docker', 'image', 'inspect', tag], capture_output=True)
            if inspect.returncode == 0:
                subprocess.run(['docker', 'image', 'rm', tag], check=True, capture_output=True)
