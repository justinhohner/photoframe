# ABOUTME: Tests download confinement and nonexecutable OAuth token storage.
# ABOUTME: Uses real filesystem operations and a local HTTP transport.
import json
from datetime import datetime, timedelta, timezone
from googleapiclient.errors import HttpError

import pytest
from google.oauth2.credentials import Credentials

from sites.services import GoogleDriveService


@pytest.mark.parametrize('filename', ['../token.pickle', '../outside.jpg', 'absolute', 'nested/photo.jpg'])
def test_download_confined_to_image_cache(drive, tmp_path, filename):
    service, _ = drive
    target = tmp_path / 'outside.jpg' if filename == 'absolute' else tmp_path / 'data' / 'images' / filename
    with pytest.raises(ValueError, match='image cache'):
        service.download_file('photo', target)
    assert not target.exists()


def test_download_rejects_symlink(drive, tmp_path):
    service, _ = drive
    cache = tmp_path / 'data' / 'images'
    cache.mkdir(parents=True)
    outside = tmp_path / 'outside.jpg'
    outside.write_bytes(b'private')
    target = cache / 'photo.jpg'
    target.symlink_to(outside)
    with pytest.raises(ValueError, match='image cache'):
        service.download_file('photo', target)
    assert outside.read_bytes() == b'private'


def test_download_image(drive, tmp_path):
    service, payload = drive
    target = tmp_path / 'data' / 'images' / 'photo.jpg'
    assert service.download_file('photo', target) == target
    assert target.read_bytes() == payload
    assert target.stat().st_mode & 0o777 == 0o600
    assert list(target.parent.iterdir()) == [target]


def test_token_round_trip(tmp_path):
    from sites.credentials import load_token, save_token
    path = tmp_path / 'token.json'
    creds = Credentials(token='access', refresh_token='refresh', client_id='client',
                        client_secret='secret', token_uri='https://oauth2.googleapis.com/token',
                        expiry=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1))
    save_token(path, creds)
    loaded = load_token(path)
    assert loaded.token == 'access'
    assert loaded.refresh_token == 'refresh'
    assert loaded.valid
    assert path.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize('content', [b'\x80\x04N.', b'{}', b'[]', b'not-json'])
def test_token_rejects_invalid_data(tmp_path, content):
    from sites.credentials import load_token
    path = tmp_path / 'token.json'
    path.write_bytes(content)
    with pytest.raises(ValueError, match='token'):
        load_token(path)


@pytest.fixture
def config(db):
    from sites.models import GoogleDriveConfig, SiteConnection
    connection = SiteConnection.objects.create(name='Frame', site_type='google_drive')
    return GoogleDriveConfig.objects.create(site_connection=connection, folder_id='folder')


def test_pickle_token_is_never_loaded(config, settings):
    from sites.credentials import connection_directory
    directory = connection_directory(config.site_connection_id)
    directory.mkdir(parents=True)
    (directory / 'token.pickle').write_bytes(b'not a trusted pickle')
    (settings.DATA_DIR / 'token.pickle').write_bytes(b'not a trusted pickle')
    with pytest.raises(ValueError, match='Credentials file not found'):
        GoogleDriveService(config)


def test_service_loads_json_token_without_network(config, tmp_path, settings):
    from sites.credentials import save_token, token_path
    settings.BASE_DIR = tmp_path
    token = Credentials(token='access', refresh_token='refresh', client_id='client',
        client_secret='secret', token_uri='https://oauth2.googleapis.com/token',
        expiry=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1))
    save_token(token_path(config.site_connection_id), token)
    service = GoogleDriveService(config)
    assert service.service is not None


def test_service_rejects_invalid_client_configuration(config, tmp_path, settings):
    from sites.credentials import client_path, save_private_file
    settings.BASE_DIR = tmp_path
    save_private_file(client_path(config.site_connection_id), b'{}')
    with pytest.raises(ValueError, match='installed-application OAuth client'):
        GoogleDriveService(config)


@pytest.mark.parametrize('field', ['auth_uri', 'token_uri'])
def test_client_configuration_rejects_untrusted_endpoint(field):
    from sites.credentials import validate_client_config
    config = {'installed': {'client_id': 'client', 'client_secret': 'secret',
        'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
        'token_uri': 'https://oauth2.googleapis.com/token'}}
    config['installed'][field] = 'https://untrusted.invalid/'
    with pytest.raises(ValueError, match='endpoint'):
        validate_client_config(config)


def test_private_file_does_not_follow_existing_symlink(tmp_path):
    from sites.credentials import save_private_file
    private = tmp_path / 'private'
    private.write_bytes(b'private')
    destination = tmp_path / 'credentials.json'
    destination.symlink_to(private)
    save_private_file(destination, b'credentials')
    assert destination.read_bytes() == b'credentials'
    assert private.read_bytes() == b'private'
    assert not destination.is_symlink()


def test_list_folders_uses_root_and_selected_folder(drive):
    service, _ = drive
    assert service.list_folders() == [{'id': 'nested', 'name': 'Nested'}]
    assert service.list_folders('nested') == []


def test_list_images_includes_nested_folders(drive):
    service, _ = drive
    images = service.list_images('root', include_subfolders=True)
    assert [image['id'] for image in images] == ['root-photo', 'nested-photo']
    assert [image['id'] for image in service.list_images('root')] == ['root-photo']


def test_download_failure_preserves_cached_file(drive, tmp_path):
    service, _ = drive
    path = tmp_path / 'data' / 'images' / 'photo.jpg'
    path.parent.mkdir(parents=True)
    path.write_bytes(b'complete photo')
    with pytest.raises(HttpError) as error:
        service.download_file('missing', path)
    assert error.value.resp.status == 404
    assert path.read_bytes() == b'complete photo'
    assert list(path.parent.iterdir()) == [path]
