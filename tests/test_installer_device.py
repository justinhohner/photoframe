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
