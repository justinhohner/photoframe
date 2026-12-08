# ABOUTME: Tests Drive management workflows against real database and filesystem state.
# ABOUTME: Isolates OAuth setup while using the Google client over local HTTP for unit tests.
from datetime import datetime, timedelta, timezone
from io import StringIO

import pytest
from django.core.management import call_command
from google.oauth2.credentials import Credentials

from sites.credentials import save_token, token_path
from sites.models import GoogleDriveConfig, SiteConnection


@pytest.fixture
def configuration(db):
    connection = SiteConnection.objects.create(name='Frame', site_type='google_drive')
    return GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root')


@pytest.fixture
def token(tmp_path, settings, configuration):
    settings.BASE_DIR = tmp_path
    credentials = Credentials(token='access', refresh_token='refresh', client_id='client',
        client_secret='secret', token_uri='https://oauth2.googleapis.com/token',
        expiry=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1))
    save_token(token_path(configuration.site_connection_id), credentials)


def test_connection_command_lists_selected_folder(configuration, drive, monkeypatch):
    from sites.management.commands import test_drive
    service, _ = drive
    monkeypatch.setattr(test_drive, 'GoogleDriveService', lambda configuration: service)
    output = StringIO()
    call_command('test_drive', stdout=output)
    assert output.getvalue().splitlines() == ['Found 1 folders', '  - Nested (nested)']


def test_connection_endpoint_reports_folder_count(configuration, drive, admin_client, monkeypatch):
    from sites import views
    service, _ = drive
    monkeypatch.setattr(views, 'GoogleDriveService', lambda configuration: service)
    response = admin_client.get(f'/sites/test-connection/{configuration.pk}/')
    assert response.json() == {'success': True, 'folders': 1, 'message': 'Found 1 folders'}


def test_authentication_endpoint_accepts_valid_token(configuration, token, admin_client):
    from django.contrib.messages import get_messages
    response = admin_client.post(f'/sites/authenticate/{configuration.pk}/')
    assert response.status_code == 302
    assert [str(message) for message in get_messages(response.wsgi_request)] == [
        'Google Drive authentication successful!'
    ]


def test_admin_lists_authentication_status(configuration, token, admin_client):
    response = admin_client.get('/admin/sites/googledriveconfig/')
    assert response.status_code == 200
    assert '✓ Authenticated' in response.content.decode()


def test_admin_connection_forms(admin_client, configuration):
    response = admin_client.get('/admin/sites/siteconnection/add/')
    assert response.status_code == 200
    assert response.context['inline_admin_formsets'] == []
    response = admin_client.get(f'/admin/sites/siteconnection/{configuration.site_connection_id}/change/')
    assert response.status_code == 200
    assert len(response.context['inline_admin_formsets']) == 1


def test_admin_authentication_action(configuration, token, admin_client):
    response = admin_client.post('/admin/sites/siteconnection/', {
        'action': 'authenticate_drive', '_selected_action': [configuration.site_connection_id]
    }, follow=True)
    assert response.status_code == 200
    assert 'Authenticated Frame successfully!' in response.content.decode()


def test_admin_authentication_action_reports_failure(configuration, tmp_path, settings, admin_client):
    settings.BASE_DIR = tmp_path
    response = admin_client.post('/admin/sites/siteconnection/', {
        'action': 'authenticate_drive', '_selected_action': [configuration.site_connection_id]
    }, follow=True)
    assert response.status_code == 200
    assert 'Failed to authenticate Frame: Credentials file not found' in response.content.decode()


def test_application_entrypoints_load():
    from photoframe.asgi import application as asgi_application
    from photoframe.wsgi import application as wsgi_application
    assert callable(asgi_application)
    assert callable(wsgi_application)
