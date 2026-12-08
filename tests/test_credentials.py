# ABOUTME: Verifies authorization and CSRF boundaries for Drive configuration.
# ABOUTME: Exercises real requests, users, and credential files.
import json

import pytest
from django.contrib.auth.models import Permission, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client


ENDPOINTS = ['sign-in', 'test-connection', 'upload-credentials', 'clear-token']


@pytest.fixture
def config(db):
    from sites.models import GoogleDriveConfig, SiteConnection
    connection = SiteConnection.objects.create(name='Frame', site_type='google_drive')
    return GoogleDriveConfig.objects.create(site_connection=connection, folder_id='folder')


def client_file(config):
    from sites.credentials import client_path
    return client_path(config.site_connection_id)


def token_file(config):
    from sites.credentials import token_path
    return token_path(config.site_connection_id)


@pytest.mark.django_db
@pytest.mark.parametrize('endpoint', ENDPOINTS)
def test_anonymous_cannot_manage_credentials(config, client, endpoint, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    response = client.post(f'/sites/{endpoint}/{config.pk}/')
    assert response.status_code == 302
    assert '/admin/login/' in response.url
    assert not (tmp_path / 'data').exists()


@pytest.mark.django_db
@pytest.mark.parametrize('endpoint', ENDPOINTS)
@pytest.mark.parametrize('staff', [False, True])
def test_permission_required(config, client, endpoint, staff, caplog):
    user = User.objects.create_user('viewer', is_staff=staff)
    client.force_login(user)
    response = client.post(f'/sites/{endpoint}/{config.pk}/')
    assert response.status_code == 403
    assert any(record.status_code == 403 for record in caplog.records)


@pytest.fixture
def administrator(db):
    user = User.objects.create_user('operator', is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename='change_googledriveconfig'))
    return user


@pytest.mark.django_db
@pytest.mark.parametrize('endpoint', ['sign-in', 'test-connection', 'upload-credentials', 'clear-token'])
def test_mutations_reject_get(config, client, administrator, endpoint, caplog):
    client.force_login(administrator)
    response = client.get(f'/sites/{endpoint}/{config.pk}/')
    assert response.status_code == 405
    assert any(record.status_code == 405 for record in caplog.records)


@pytest.mark.django_db
@pytest.mark.parametrize('endpoint', ['sign-in', 'test-connection', 'upload-credentials', 'clear-token'])
def test_mutations_require_csrf(config, administrator, endpoint, caplog):
    client = Client(enforce_csrf_checks=True)
    client.force_login(administrator)
    response = client.post(f'/sites/{endpoint}/{config.pk}/')
    assert response.status_code == 403
    assert any(record.status_code == 403 for record in caplog.records)


@pytest.mark.django_db
def test_authorized_upload(config, client, administrator, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    client.force_login(administrator)
    payload = {'installed': {'client_id': 'client', 'client_secret': 'secret',
                             'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                             'token_uri': 'https://oauth2.googleapis.com/token',
                             'redirect_uris': ['http://localhost']}}
    response = client.post(f'/sites/upload-credentials/{config.pk}/', {
        'credentials_file': SimpleUploadedFile('credentials.json', json.dumps(payload).encode())
    })
    assert response.status_code == 200
    assert response.json()['success']
    path = client_file(config)
    assert json.loads(path.read_text()) == payload
    assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.django_db
def test_authorized_clear(config, client, administrator, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    token = token_file(config)
    token.parent.mkdir(parents=True)
    token.write_text('{}')
    client.force_login(administrator)
    response = client.post(f'/sites/clear-token/{config.pk}/')
    assert response.status_code == 302
    assert not token.exists()


@pytest.mark.django_db
def test_admin_renders_csrf_forms_and_upload_script(config, client, administrator, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    administrator.user_permissions.add(Permission.objects.get(codename='add_googledriveconfig'))
    client.force_login(administrator)
    response = client.get('/admin/sites/googledriveconfig/add/')
    assert response.status_code == 200
    assert 'Save this configuration first' in response.content.decode()
    assert 'function handleFileUpload' not in response.content.decode()
    response = client.get(f'/admin/sites/googledriveconfig/{config.pk}/change/')
    assert response.status_code == 200
    html = response.content.decode()
    assert f'action="/sites/sign-in/{config.pk}/" method="post"' in html
    assert f'action="/sites/clear-token/{config.pk}/" method="post"' in html
    assert f'/sites/upload-credentials/{config.pk}/' in html
    assert f'/sites/test-connection/{config.pk}/' in html
    assert 'csrfmiddlewaretoken' in html
    assert 'function handleFileUpload' in html
    assert "formData.append('csrfmiddlewaretoken'" in html
    assert 'https://code.jquery.com/' not in html
    assert ".text(message)" in html


@pytest.mark.django_db
@pytest.mark.parametrize('content', [b'not-json', b'{}', b'[]', b'{"installed": {}}'])
def test_upload_rejects_invalid_credentials(config, client, administrator, tmp_path, settings, content, caplog):
    settings.BASE_DIR = tmp_path
    client.force_login(administrator)
    response = client.post(f'/sites/upload-credentials/{config.pk}/', {
        'credentials_file': SimpleUploadedFile('credentials.json', content)
    })
    assert response.status_code == 400
    assert response.json()['success'] is False
    assert not client_file(config).exists()
    assert any(record.status_code == 400 for record in caplog.records)


@pytest.mark.django_db
def test_upload_does_not_disclose_filesystem_errors(config, client, administrator, tmp_path, settings, caplog):
    settings.BASE_DIR = tmp_path
    (tmp_path / 'data').write_text('not a directory')
    client.force_login(administrator)
    response = client.post(f'/sites/upload-credentials/{config.pk}/', {
        'credentials_file': SimpleUploadedFile('credentials.json', b'{}')
    })
    assert str(tmp_path) not in response.content.decode()
    assert response.status_code == 400
    assert any(record.status_code == 400 for record in caplog.records)


@pytest.mark.django_db
@pytest.mark.parametrize('endpoint', ['sign-in', 'test-connection'])
def test_authorized_request_with_missing_credentials(config, client, administrator, tmp_path, settings, endpoint):
    from django.contrib.messages import get_messages
    settings.BASE_DIR = tmp_path
    client.force_login(administrator)
    response = client.post(f'/sites/{endpoint}/{config.pk}/')
    if endpoint == 'sign-in':
        assert response.status_code == 302
        assert [str(message) for message in get_messages(response.wsgi_request)] == [
            "Upload this connection's Google client file first"
        ]
    else:
        assert response.json() == {'success': False, 'error': 'Credentials file not found'}


@pytest.mark.django_db
def test_upload_requires_file(config, client, administrator, caplog):
    client.force_login(administrator)
    response = client.post(f'/sites/upload-credentials/{config.pk}/')
    assert response.status_code == 400
    assert response.json() == {'success': False, 'error': 'No file uploaded'}
    assert any(record.status_code == 400 for record in caplog.records)


@pytest.mark.django_db
def test_upload_rejects_large_file(config, client, administrator, caplog):
    client.force_login(administrator)
    response = client.post(f'/sites/upload-credentials/{config.pk}/', {
        'credentials_file': SimpleUploadedFile('credentials.json', b'x' * 65537)
    })
    assert response.status_code == 400
    assert response.json()['success'] is False
    assert any(record.status_code == 400 for record in caplog.records)


@pytest.mark.django_db
def test_upload_storage_failure_is_generic(config, client, administrator, tmp_path, settings, caplog):
    settings.BASE_DIR = tmp_path
    (tmp_path / 'data').write_text('not a directory')
    client.force_login(administrator)
    payload = {'installed': {'client_id': 'client', 'client_secret': 'secret',
        'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
        'token_uri': 'https://oauth2.googleapis.com/token'}}
    response = client.post(f'/sites/upload-credentials/{config.pk}/', {
        'credentials_file': SimpleUploadedFile('credentials.json', json.dumps(payload).encode())
    })
    assert response.status_code == 500
    assert response.json() == {'success': False, 'error': 'Unable to save credentials'}
    assert any(record.status_code == 500 for record in caplog.records)


@pytest.mark.django_db
def test_clear_missing_token_succeeds(config, client, administrator, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    client.force_login(administrator)
    response = client.post(f'/sites/clear-token/{config.pk}/')
    assert response.status_code == 302


@pytest.mark.django_db
def test_clear_token_reports_filesystem_failure(config, client, administrator, tmp_path, settings):
    from django.contrib.messages import get_messages
    settings.BASE_DIR = tmp_path
    token_file(config).mkdir(parents=True)
    client.force_login(administrator)
    response = client.post(f'/sites/clear-token/{config.pk}/')
    assert response.status_code == 302
    messages = [str(message) for message in get_messages(response.wsgi_request)]
    assert len(messages) == 1
    assert messages[0].startswith('Failed to clear token:')
