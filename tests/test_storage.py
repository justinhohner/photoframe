# ABOUTME: Tests download confinement and nonexecutable OAuth token storage.
# ABOUTME: Uses real filesystem operations and a local HTTP transport.
import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httplib2
import pytest
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build_from_document
from googleapiclient.discovery_cache import get_static_doc

from sites.services import GoogleDriveService


@pytest.fixture
def drive(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    service = GoogleDriveService.__new__(GoogleDriveService)
    document = json.loads(get_static_doc('drive', 'v3'))
    payload = b'photo content'

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Length', str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    document['rootUrl'] = f'http://127.0.0.1:{server.server_port}/'
    document['servicePath'] = ''
    service.service = build_from_document(json.dumps(document), http=httplib2.Http(proxy_info=None))
    yield service, payload
    server.shutdown()
    thread.join()
    server.server_close()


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


def test_pickle_token_is_never_loaded(tmp_path, settings):
    settings.BASE_DIR = tmp_path
    data = tmp_path / 'data'
    data.mkdir()
    (data / 'token.pickle').write_bytes(b'not a trusted pickle')
    with pytest.raises(ValueError, match='Credentials file not found'):
        GoogleDriveService()
