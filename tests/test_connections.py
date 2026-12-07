# ABOUTME: Tests per-connection Drive credentials, explicit connection selection and inactive handling.
# ABOUTME: Uses real files, database rows, requests and management commands.
import json
from datetime import datetime, timedelta, timezone
from io import StringIO

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from google.oauth2.credentials import Credentials

from sites.credentials import client_path, connection_directory, credential_status, save_token, token_path
from sites.models import GoogleDriveConfig, SiteConnection
from sites.services import GoogleDriveService

pytestmark = pytest.mark.django_db

CLIENT = {'installed': {'client_id': 'client', 'client_secret': 'secret',
                        'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                        'token_uri': 'https://oauth2.googleapis.com/token'}}


def connect(name, active=True, folder='root'):
    connection = SiteConnection.objects.create(name=name, site_type='google_drive', is_active=active)
    return GoogleDriveConfig.objects.create(site_connection=connection, folder_id=folder)


def valid_token(access='access'):
    return Credentials(token=access, refresh_token='refresh', client_id='client', client_secret='secret',
                       token_uri='https://oauth2.googleapis.com/token',
                       expiry=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1))


def test_each_connection_uses_only_its_own_token(settings):
    family, work = connect('Family'), connect('Work')
    save_token(token_path(family.site_connection_id), valid_token('family-access'))

    assert GoogleDriveService(family).service is not None
    with pytest.raises(ValueError, match='Credentials file not found'):
        GoogleDriveService(work)
    assert not token_path(work.site_connection_id).exists()


def test_credentials_are_private_per_connection(settings):
    family, work = connect('Family'), connect('Work')
    save_token(token_path(family.site_connection_id), valid_token())
    directory = connection_directory(family.site_connection_id)
    assert directory.parent == settings.DATA_DIR / 'connections'
    assert directory.parent.stat().st_mode & 0o777 == 0o700
    assert directory.stat().st_mode & 0o777 == 0o700
    assert token_path(family.site_connection_id).stat().st_mode & 0o777 == 0o600
    assert connection_directory(work.site_connection_id) != directory


def test_inactive_connection_refuses_drive_access(settings):
    paused = connect('Paused', active=False)
    save_token(token_path(paused.site_connection_id), valid_token())
    with pytest.raises(ValueError, match='Connection is inactive'):
        GoogleDriveService(paused)


def test_deleting_a_connection_removes_only_its_credentials(settings):
    family, work = connect('Family'), connect('Work')
    for config in (family, work):
        save_token(token_path(config.site_connection_id), valid_token())
    family_directory = connection_directory(family.site_connection_id)
    family.site_connection.delete()
    assert not family_directory.exists()
    assert token_path(work.site_connection_id).exists()


def test_credential_status_reads_files_without_signing_in(settings):
    config = connect('Family')
    identity = config.site_connection_id
    assert credential_status(config) == 'Not authenticated'
    save_token(token_path(identity), valid_token())
    assert credential_status(config) == 'Authenticated'
    expired = valid_token()
    expired.expiry = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)
    save_token(token_path(identity), expired)
    assert credential_status(config) == 'Authenticated (refreshes on next use)'
    token_path(identity).write_text('[]')
    assert credential_status(config) == 'Invalid token'


def test_upload_stores_client_for_selected_connection(admin_client, settings):
    family, work = connect('Family'), connect('Work')
    response = admin_client.post(f'/sites/upload-credentials/{work.pk}/', {
        'credentials_file': SimpleUploadedFile('client.json', json.dumps(CLIENT).encode())})
    assert response.status_code == 200
    assert response.json() == {'success': True, 'message': 'Credentials uploaded successfully'}
    assert json.loads(client_path(work.site_connection_id).read_text()) == CLIENT
    assert not client_path(family.site_connection_id).exists()


def test_clear_token_affects_only_selected_connection(admin_client, settings):
    family, work = connect('Family'), connect('Work')
    for config in (family, work):
        save_token(token_path(config.site_connection_id), valid_token())
    response = admin_client.post(f'/sites/clear-token/{family.pk}/')
    assert response.status_code == 302
    assert not token_path(family.site_connection_id).exists()
    assert token_path(work.site_connection_id).exists()


@pytest.mark.parametrize('endpoint', ['authenticate', 'test-connection', 'upload-credentials', 'clear-token'])
def test_unknown_configuration_is_not_found(admin_client, endpoint):
    assert admin_client.post(f'/sites/{endpoint}/999/').status_code == 404


def test_inactive_connection_endpoints_report_inactive(admin_client, settings):
    from django.contrib.messages import get_messages
    paused = connect('Paused', active=False)
    response = admin_client.post(f'/sites/authenticate/{paused.pk}/')
    assert [str(m) for m in get_messages(response.wsgi_request)] == ['Authentication failed: Connection is inactive']
    response = admin_client.get(f'/sites/test-connection/{paused.pk}/')
    assert response.json() == {'success': False, 'error': 'Connection is inactive'}


def run(command, *args):
    output, errors = StringIO(), StringIO()
    try:
        call_command(command, *args, stdout=output, stderr=errors)
        failure = None
    except CommandError as error:
        failure = str(error)
    return output.getvalue(), errors.getvalue(), failure


@pytest.mark.parametrize('command', ['test_drive', 'download_images', 'synchronize_catalogue'])
def test_commands_skip_inactive_and_fail_visibly(command, settings):
    connect('Family')
    connect('Paused', active=False)
    output, errors, failure = run(command)
    assert 'Paused' not in output + errors
    assert 'Family: Credentials file not found' in errors
    assert failure is not None and 'failed for 1 connection' in failure


@pytest.mark.parametrize('command', ['test_drive', 'download_images', 'synchronize_catalogue'])
def test_commands_select_one_connection(command, settings):
    family = connect('Family')
    work = connect('Work')
    output, errors, failure = run(command, '--connection', str(work.site_connection_id))
    assert 'Work: Credentials file not found' in errors
    assert 'Family' not in output + errors
    _, _, failure = run(command, '--connection', '999')
    assert failure == 'No Google Drive connection 999'
    paused = connect('Paused', active=False)
    _, _, failure = run(command, '--connection', str(paused.site_connection_id))
    assert failure == f'Connection {paused.site_connection_id} is inactive'
    assert family.site_connection.is_active


@pytest.mark.parametrize('command', ['test_drive', 'download_images', 'synchronize_catalogue'])
def test_commands_report_no_active_connections(command):
    connect('Paused', active=False)
    output, _, failure = run(command)
    assert failure is None
    assert output == 'No active Google Drive connections\n'
