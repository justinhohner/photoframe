# ABOUTME: Verifies persistent state can be separated from immutable application code.
# ABOUTME: Exercises installed paths through real settings, HTTP requests, and token files.
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import pytest
from google.oauth2.credentials import Credentials

from sites.credentials import save_token
from sites.services import GoogleDriveService


def test_installed_settings_use_persistent_directories(tmp_path):
    env = os.environ.copy()
    env.update(SECRET_KEY='test-only-installation-key', ALLOWED_HOSTS='localhost',
        PHOTOFRAME_DATA_DIR=str(tmp_path / 'state'), PHOTOFRAME_STATIC_ROOT=str(tmp_path / 'static'))
    result = subprocess.run([sys.executable, '-c',
        'import json; from photoframe import settings as s; '
        'print(json.dumps([str(s.DATABASES["default"]["NAME"]), str(s.STATIC_ROOT)]))'],
        env=env, capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == [str(tmp_path / 'state' / 'db.sqlite3'), str(tmp_path / 'static')]


def test_kiosk_reads_installed_photo_directory(client, settings, tmp_path, db):
    settings.BASE_DIR = tmp_path / 'code'
    settings.DATA_DIR = tmp_path / 'state'
    (settings.DATA_DIR / 'images').mkdir(parents=True)
    (settings.DATA_DIR / 'images' / 'photo.jpg').write_bytes(b'photo')
    assert client.get('/kiosk/').status_code == 200
    assert client.get('/playlist/').json()['photos'] == [{'url': '/photos/photo.jpg/'}]
    response = client.get('/photos/photo.jpg/')
    assert b''.join(response.streaming_content) == b'photo'


@pytest.mark.django_db
def test_service_reads_installed_token_directory(settings, tmp_path):
    from sites.credentials import token_path
    from sites.models import GoogleDriveConfig, SiteConnection
    connection = SiteConnection.objects.create(name='Frame', site_type='google_drive')
    config = GoogleDriveConfig.objects.create(site_connection=connection, folder_id='folder')
    settings.BASE_DIR = tmp_path / 'code'
    settings.DATA_DIR = tmp_path / 'state'
    credentials = Credentials(token='access', refresh_token='refresh', client_id='client',
        client_secret='secret', token_uri='https://oauth2.googleapis.com/token',
        expiry=datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=1))
    save_token(token_path(connection.id), credentials)
    assert token_path(connection.id).is_relative_to(settings.DATA_DIR)
    assert GoogleDriveService(config).service is not None


def test_download_uses_installed_cache(drive, settings, tmp_path):
    service, payload = drive
    settings.DATA_DIR = tmp_path / 'state'
    target = settings.DATA_DIR / 'images' / 'photo.jpg'
    service.download_file('photo', target)
    assert target.read_bytes() == payload
