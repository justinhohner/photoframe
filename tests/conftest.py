# ABOUTME: Supplies a local HTTP transport for Drive service unit tests.
# ABOUTME: Exercises request construction and file operations without a live OAuth account.
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import httplib2
import pytest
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
            query = parse_qs(urlparse(self.path).query)
            status = 200
            if '/missing' in self.path:
                status = 404
                content = json.dumps({'error': {'message': 'File not found'}}).encode()
            elif query.get('alt') == ['media']:
                content = payload
            else:
                selection = query.get('q', [''])[0]
                if 'application/vnd.google-apps.folder' in selection:
                    files = [] if "'nested'" in selection else [{'id': 'nested', 'name': 'Nested'}]
                else:
                    identity = 'nested-photo' if "'nested'" in selection else 'root-photo'
                    files = [{'id': identity, 'name': identity + '.jpg', 'mimeType': 'image/jpeg'}]
                content = json.dumps({'files': files}).encode()
            self.send_response(status)
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)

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




@pytest.fixture(autouse=True)
def isolate_persistent_storage(settings, tmp_path):
    settings.DATA_DIR = tmp_path / 'data'
