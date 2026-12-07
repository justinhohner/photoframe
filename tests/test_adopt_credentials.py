# ABOUTME: Tests the one-time move of the old shared Drive token and client into a connection.
# ABOUTME: Uses real files and database rows; refuses ambiguous or overwriting moves.
import json
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from sites.credentials import client_path, save_private_file, save_token, token_path
from sites.models import GoogleDriveConfig, SiteConnection
from tests.test_connections import CLIENT, valid_token

pytestmark = pytest.mark.django_db


def connect(name):
    connection = SiteConnection.objects.create(name=name, site_type='google_drive')
    return GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root')


def shared(settings):
    save_token(settings.DATA_DIR / 'token.json', valid_token('shared-access'))
    save_private_file(settings.DATA_DIR / 'credentials.json', json.dumps(CLIENT).encode())


def adopt():
    output = StringIO()
    call_command('adopt_shared_credentials', stdout=output)
    return output.getvalue()


def test_moves_shared_files_into_the_only_connection(settings):
    config = connect('Family')
    shared(settings)
    assert adopt() == 'Moved shared token.json and credentials.json to connection Family\n'
    identity = config.site_connection_id
    assert json.loads(token_path(identity).read_text())['token'] == 'shared-access'
    assert json.loads(client_path(identity).read_text()) == CLIENT
    assert token_path(identity).stat().st_mode & 0o777 == 0o600
    assert not (settings.DATA_DIR / 'token.json').exists()
    assert not (settings.DATA_DIR / 'credentials.json').exists()
    assert adopt() == 'No shared credentials to move\n'


def test_moves_token_alone(settings):
    config = connect('Family')
    save_token(settings.DATA_DIR / 'token.json', valid_token())
    assert adopt() == 'Moved shared token.json to connection Family\n'
    assert token_path(config.site_connection_id).exists()
    assert not client_path(config.site_connection_id).exists()


@pytest.mark.parametrize('count', [0, 2])
def test_refuses_unless_exactly_one_connection(settings, count):
    for number in range(count):
        connect(f'Connection {number}')
    shared(settings)
    with pytest.raises(CommandError, match=f'Expected exactly one Google Drive connection, found {count}'):
        adopt()
    assert (settings.DATA_DIR / 'token.json').exists()


def test_refuses_to_overwrite_connection_credentials(settings):
    config = connect('Family')
    save_token(token_path(config.site_connection_id), valid_token('existing'))
    shared(settings)
    with pytest.raises(CommandError, match='Connection Family already has token.json'):
        adopt()
    assert json.loads(token_path(config.site_connection_id).read_text())['token'] == 'existing'
    assert (settings.DATA_DIR / 'token.json').exists()
    assert not client_path(config.site_connection_id).exists()


@pytest.mark.parametrize('name, content, message', [
    ('token.json', b'not json', 'Invalid OAuth token'),
    ('credentials.json', b'{}', 'installed-application OAuth client'),
])
def test_refuses_invalid_shared_files(settings, name, content, message):
    config = connect('Family')
    shared(settings)
    (settings.DATA_DIR / name).write_bytes(content)
    with pytest.raises(CommandError, match=message):
        adopt()
    assert not token_path(config.site_connection_id).exists()
    assert (settings.DATA_DIR / name).exists()
