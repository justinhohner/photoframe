# ABOUTME: Verifies the installed device using its real HTTPS endpoint and personal vault entry.
# ABOUTME: Exercises administrator login without exposing credentials in test failures.
from html.parser import HTMLParser
from pathlib import Path

import pytest
import requests
import yaml


@pytest.mark.device
def test_installed_administrator_can_sign_in_over_verified_https():
    from installation.vault import Vault, credentials
    root = Path(__file__).resolve().parent.parent
    inventory = yaml.safe_load((root / 'ansible/inventory.yml').read_text())
    hosts = inventory['all']['children']['photoframes']['hosts']
    name, host = next(iter(hosts.items()))
    options = yaml.safe_load((root / 'ansible/vars.yml').read_text())
    base = 'https://' + host['ansible_host']
    certificate = root / 'ansible/certificates' / (name + '.crt')
    stage = 'vault credentials'
    failure = None

    class LoginForm(HTMLParser):
        token = None

        def handle_starttag(self, tag, attributes):
            attributes = dict(attributes)
            if tag == 'input' and attributes.get('name') == 'csrfmiddlewaretoken':
                self.token = attributes.get('value')

    try:
        item = Vault(options['photoframe_account'], options['photoframe_vault'], options['photoframe_item_title']).load()
        if item is None:
            raise RuntimeError('Installation vault entry is absent')
        values = credentials(item, name, base + '/admin/')
        stage = 'certificate and login form'
        with requests.Session() as session:
            session.verify = str(certificate)
            session.trust_env = False
            login = session.get(base + '/admin/login/?next=/admin/', timeout=60)
            login.raise_for_status()
            form = LoginForm()
            form.feed(login.text)
            if not form.token:
                raise RuntimeError('Login form does not contain a CSRF token')
            login.close()
            stage = 'administrator authentication'
            response = session.post(base + '/admin/login/?next=/admin/',
                data={'username': values['username'], 'password': values['password'],
                    'csrfmiddlewaretoken': form.token, 'next': '/admin/'},
                headers={'Referer': base + '/admin/login/'}, allow_redirects=False, timeout=120)
            if response.status_code != 302:
                raise RuntimeError('Administrator login was not accepted')
            response.close()
            stage = 'authenticated administration and static assets'
            response = session.get(base + '/admin/', timeout=60)
            if response.status_code != 200 or response.url != base + '/admin/' or 'Log out' not in response.text:
                raise RuntimeError('Authenticated administration is unavailable')
            response.close()
            response = session.get(base + '/static/admin/css/base.css', timeout=60)
            response.raise_for_status()
            response.close()
    except Exception as error:
        failure = stage + ' failed (' + type(error).__name__ + '); inspect device service status without dumping credentials'
    assert failure is None, failure


@pytest.mark.device
def test_installed_signing_key_is_private():
    import json
    import shlex
    import subprocess
    from installation.vault import Vault, credentials
    root = Path(__file__).resolve().parent.parent
    inventory = yaml.safe_load((root / 'ansible/inventory.yml').read_text())
    name, host = next(iter(inventory['all']['children']['photoframes']['hosts'].items()))
    options = yaml.safe_load((root / 'ansible/vars.yml').read_text())
    item = Vault(options['photoframe_account'], options['photoframe_vault'], options['photoframe_item_title']).load()
    assert item is not None, 'Installation vault item is absent'
    values = credentials(item, name, 'https://' + host['ansible_host'] + '/admin/')
    script = '''import json, shlex, stat, subprocess, sys
from pathlib import Path
expected = json.load(sys.stdin)['secret_key']
path = Path('/etc/photoframe/environment')
key = shlex.split(next(line.split('=', 1)[1] for line in path.read_text().splitlines() if line.startswith('SECRET_KEY=')))[0]
logs = subprocess.run(['journalctl', '-t', 'sudo', '--since', '2 hours ago', '--no-pager', '--output=cat'], capture_output=True, text=True, check=True)
properties = subprocess.run(['/usr/sbin/runuser', '-u', 'www-data', '--', 'systemctl', 'show', 'photoframe', '--property=Environment', '--value'], capture_output=True, text=True, check=True)
permissions = path.stat()
print(json.dumps({'matches_vault': key == expected, 'key_in_sudo_log': key in logs.stdout,
    'key_in_public_unit_properties': key in properties.stdout,
    'private_environment_file': permissions.st_uid == 0 and stat.S_IMODE(permissions.st_mode) == 0o600}))
'''
    result = subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=30',
        host['ansible_user'] + '@' + host['ansible_host'], 'sudo -n /usr/bin/python3 -c ' + shlex.quote(script)],
        input=json.dumps({'secret_key': values['secret_key']}), capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, 'Signing-key privacy inspection failed; inspect service state without dumping credentials'
    assert result.stderr == ''
    assert json.loads(result.stdout) == {'matches_vault': True, 'key_in_sudo_log': False,
        'key_in_public_unit_properties': False, 'private_environment_file': True}
