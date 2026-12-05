# ABOUTME: Generates installation credentials and persists them in a selected 1Password vault.
# ABOUTME: Reuses matching credentials and keeps secret values out of command arguments.
import argparse
import copy
import json
import re
import secrets
import subprocess
import sys
from urllib.parse import urlparse


def item_id(items, title):
    matches = [item['id'] for item in items if item.get('title') == title]
    if len(matches) > 1:
        raise ValueError('Multiple matching vault items exist; choose a unique installation title')
    return matches[0] if matches else None


def field_value(fields, key, value):
    matches = [field.get('value') for field in fields if field.get(key) == value]
    return matches[0] if len(matches) == 1 else None


def credentials(item, host, url):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.-]{0,252}', host):
        raise ValueError('Invalid installation host')
    address = urlparse(url)
    if address.scheme != 'https' or not address.hostname or address.username or address.password:
        raise ValueError('An HTTPS installation URL is required')
    if item is None:
        return {'username': 'admin', 'password': secrets.token_urlsafe(32),
            'secret_key': secrets.token_urlsafe(64), 'host': host, 'url': url}
    fields = item.get('fields', [])
    password = field_value(fields, 'purpose', 'PASSWORD')
    secret_key = field_value(fields, 'label', 'Django secret key')
    stored_host = field_value(fields, 'label', 'Photo frame host')
    if (item.get('category') != 'LOGIN' or field_value(fields, 'purpose', 'USERNAME') != 'admin'
            or not isinstance(password, str) or len(password) < 32 or any(character in password for character in '\r\n\x00')
            or not isinstance(secret_key, str) or not re.fullmatch(r'[A-Za-z0-9_-]{64,}', secret_key)
            or not stored_host):
        raise ValueError('The vault item is incomplete or has invalid installation credentials')
    if stored_host != host:
        raise ValueError('The vault item belongs to another host')
    return {'username': 'admin', 'password': password, 'secret_key': secret_key, 'host': host, 'url': url}


def item_payload(values, title):
    return {'title': title, 'category': 'LOGIN', 'urls': [{'href': values['url'], 'primary': True}],
        'fields': [
            {'id': 'username', 'label': 'username', 'type': 'STRING', 'purpose': 'USERNAME', 'value': values['username']},
            {'id': 'password', 'label': 'password', 'type': 'CONCEALED', 'purpose': 'PASSWORD', 'value': values['password']},
            {'label': 'Django secret key', 'type': 'CONCEALED', 'value': values['secret_key']},
            {'label': 'Photo frame host', 'type': 'STRING', 'value': values['host']},
        ]}


def validate_credentials(values, host, url):
    validated = credentials(item_payload(values, ''), host, url)
    if validated != values:
        raise ValueError('Prepared credentials do not match the installation')
    return validated


class Vault:
    def __init__(self, account, vault, title):
        self.account = account
        self.vault = vault
        self.title = title

    def request(self, arguments, payload=None):
        try:
            result = subprocess.run(['op', *arguments, '--account', self.account, '--format=json'],
                input=json.dumps(payload) if payload is not None else None,
                capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired):
            raise RuntimeError('Unable to run 1Password CLI; unlock the personal account on the controller') from None
        if result.returncode:
            raise RuntimeError('1Password operation failed; verify account access on the controller')
        try:
            return json.loads(result.stdout)
        except ValueError:
            raise RuntimeError('1Password returned an invalid response') from None

    def load(self):
        items = self.request(['item', 'list', '--vault', self.vault])
        identity = self.request(['whoami'])
        if identity.get('url', '').removeprefix('https://').rstrip('/') != self.account:
            raise ValueError('The authenticated 1Password account does not match the selected account')
        identifier = item_id(items, self.title)
        return self.request(['item', 'get', identifier, '--vault', self.vault]) if identifier else None

    def save(self, values):
        previous = self.load()
        if previous is not None:
            stored = credentials(previous, values['host'], values['url'])
            if stored != values:
                raise ValueError('Vault credentials changed during installation; installation stopped')
            return {'changed': False, 'item_id': previous['id']}
        payload = item_payload(values, self.title)
        if credentials(payload, values['host'], values['url']) != values:
            raise ValueError('Invalid prepared installation credentials')
        saved = self.request(['item', 'create', '-', '--vault', self.vault], payload)
        verified = self.request(['item', 'get', saved['id'], '--vault', self.vault])
        if credentials(verified, values['host'], values['url']) != values:
            raise ValueError('Unable to verify persisted installation credentials')
        return {'changed': True, 'item_id': saved['id']}

    def rotate_key(self, host, url):
        previous = self.load()
        if previous is None:
            raise ValueError('Installation vault item is absent; signing key cannot be rotated')
        expected = dict(credentials(previous, host, url), secret_key=secrets.token_urlsafe(64))
        updated = copy.deepcopy(previous)
        field = next(field for field in updated['fields'] if field.get('label') == 'Django secret key')
        field['value'] = expected['secret_key']
        self.request(['item', 'edit', previous['id'], '--vault', self.vault], updated)
        verified = self.request(['item', 'get', previous['id'], '--vault', self.vault])
        if credentials(verified, host, url) != expected:
            raise ValueError('Unable to verify rotated signing key')
        return {'changed': True, 'item_id': previous['id']}


def main():
    parser = argparse.ArgumentParser(description='Handle installation credentials through 1Password')
    parser.add_argument('operation', choices=['inspect', 'prepare', 'save', 'rotate-key'])
    for name in ['account', 'vault', 'title', 'host', 'url']:
        parser.add_argument('--' + name, required=True)
    args = parser.parse_args()
    vault = Vault(args.account, args.vault, args.title)
    try:
        if args.operation == 'rotate-key':
            result = vault.rotate_key(args.host, args.url)
        elif args.operation == 'save':
            result = vault.save(validate_credentials(json.load(sys.stdin), args.host, args.url))
        else:
            item = vault.load()
            values = credentials(item, args.host, args.url)
            result = values if args.operation == 'prepare' else {'exists': item is not None}
        print(json.dumps(result))
    except (ValueError, RuntimeError, KeyError, TypeError) as error:
        print(str(error) if isinstance(error, (ValueError, RuntimeError)) else 'Invalid installation credential data', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
