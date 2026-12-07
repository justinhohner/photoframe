# ABOUTME: Serves a stateful Drive v3 subset over real HTTP for catalogue tests.
# ABOUTME: Supports paginated listings, the changes feed, injected failures and request accounting.
import itertools
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import httplib2
from googleapiclient.discovery import build_from_document
from googleapiclient.discovery_cache import get_static_doc

FOLDER = 'application/vnd.google-apps.folder'


class FakeDrive:
    def __init__(self):
        self.files = {}
        self.log = []
        self.requests = []
        self.downloads = 0
        self.page_sizes = []
        self.fail_listing_at = None
        self.fail_changes_at = None
        self.missing_folders = set()
        self.reject_tokens_below = 0
        self.contents = {}
        self.media_bytes = 0
        self.fail_media = None
        self.on_listing = None
        self.lock = threading.RLock()
        self._checksums = itertools.count(1)

    # Library mutations recorded in the changes feed.
    def folder(self, identity, name, parent):
        return self._put(identity, {'name': name, 'mimeType': FOLDER, 'parents': [parent]})

    def image(self, identity, name, parent, mime='image/jpeg', size=1000, width=4000, height=3000, rotation=0,
              content=None):
        if content is not None:
            self.contents[identity] = content
            size = len(content)
        return self._put(identity, {'name': name, 'mimeType': mime, 'parents': [parent], 'size': str(size),
                                    'md5Checksum': self._checksum(),
                                    'imageMediaMetadata': {'width': width, 'height': height, 'rotation': rotation}})

    def rename(self, identity, name):
        return self._put(identity, dict(self.files[identity], name=name))

    def replace_content(self, identity, size=2000, content=None):
        if content is not None:
            self.contents[identity] = content
            size = len(content)
        return self._put(identity, dict(self.files[identity], md5Checksum=self._checksum(), size=str(size)))

    def move(self, identity, parent):
        return self._put(identity, dict(self.files[identity], parents=[parent]))

    def trash(self, identity):
        return self._put(identity, dict(self.files[identity], trashed=True))

    def delete(self, identity):
        with self.lock:
            del self.files[identity]
            self.log.append({'kind': 'drive#change', 'fileId': identity, 'removed': True})

    def _checksum(self):
        return f'{next(self._checksums):032x}'

    def _put(self, identity, metadata):
        with self.lock:
            record = dict(metadata, id=identity, trashed=metadata.get('trashed', False))
            self.files[identity] = record
            self.log.append({'kind': 'drive#change', 'fileId': identity, 'removed': False, 'file': dict(record)})
            return record

    # HTTP handling.
    def handle(self, path, query, headers=None):
        with self.lock:
            self.requests.append((path, query))
            if query.get('alt') == ['media']:
                return self._media(path, {k.lower(): v for k, v in (headers or {}).items()}.get('range'))
            if path.endswith('/changes/startPageToken'):
                return 200, {'startPageToken': str(len(self.log))}
            if path.endswith('/changes'):
                number = sum(1 for path, _ in self.requests if path.endswith('/changes'))
                if number == self.fail_changes_at:
                    return 500, {'error': {'code': 500, 'message': 'Backend error'}}
                if int(query['pageToken'][0]) < self.reject_tokens_below:
                    return 400, {'error': {'code': 400, 'message': 'Invalid Value'}}
                return 200, self._changes(query)
            if path.endswith('/files'):
                return self._list(query)
            return 404, {'error': {'message': 'Not found'}}

    def _list(self, query):
        number = sum(1 for path, _ in self.requests if path.endswith('/files'))
        if self.fail_listing_at is not None and number == self.fail_listing_at:
            return 500, {'error': {'code': 500, 'message': 'Backend error'}}
        if self.on_listing:
            self.on_listing(number, query)
        match = re.fullmatch(r"'([A-Za-z0-9_-]+)' in parents and trashed = false", query['q'][0])
        parent = match.group(1)
        if parent in self.missing_folders:
            return 404, {'error': {'code': 404, 'message': 'File not found: ' + parent}}
        size = int(query.get('pageSize', ['100'])[0])
        self.page_sizes.append(size)
        start = int(query.get('pageToken', ['0'])[0])
        children = sorted((f for f in self.files.values() if parent in f['parents'] and not f['trashed']),
                          key=lambda f: f['id'])
        page = children[start:start + size]
        result = {'files': [dict(f) for f in page]}
        if start + size < len(children):
            result['nextPageToken'] = str(start + size)
        return 200, result

    def _changes(self, query):
        start = int(query['pageToken'][0])
        size = int(query.get('pageSize', ['100'])[0])
        self.page_sizes.append(size)
        page = self.log[start:start + size]
        result = {'changes': page}
        if start + size < len(self.log):
            result['nextPageToken'] = str(start + size)
        else:
            result['newStartPageToken'] = str(len(self.log))
        return result

    def _media(self, path, requested):
        identity = path.rsplit('/', 1)[-1]
        if self.fail_media is not None:
            return self.fail_media, {'error': {'code': self.fail_media, 'message': 'Media error'}}
        if identity not in self.files:
            return 404, {'error': {'code': 404, 'message': 'File not found'}}
        content = self.contents.get(identity, b'image')
        start, end = 0, len(content) - 1
        match = re.fullmatch(r'bytes=(\d+)-(\d*)', requested or '')
        if match:
            start = int(match.group(1))
            end = min(int(match.group(2)) if match.group(2) else end, len(content) - 1)
        if start == 0:
            self.downloads += 1
        chunk = content[start:end + 1]
        self.media_bytes += len(chunk)
        if not match:
            return 200, chunk, {}
        return 206, chunk, {'Content-Range': f'bytes {start}-{end}/{len(content)}'}

    def listing_tokens(self):
        return [(q['q'][0], q.get('pageToken', [None])[0]) for p, q in self.requests if p.endswith('/files')]


def serve(drive):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            parsed = urlparse(self.path)
            status, body, *extra = drive.handle(parsed.path, parse_qs(parsed.query), dict(self.headers))
            headers = extra[0] if extra else {}
            binary = isinstance(body, bytes)
            content = body if binary else json.dumps(body).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/octet-stream' if binary else 'application/json')
            for name, value in headers.items():
                self.send_header(name, value)
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, format, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    document = json.loads(get_static_doc('drive', 'v3'))
    document['rootUrl'] = f'http://127.0.0.1:{server.server_port}/'
    document['servicePath'] = 'drive/v3/'
    client = build_from_document(json.dumps(document), http=httplib2.Http(proxy_info=None))

    def stop():
        server.shutdown()
        thread.join()
        server.server_close()
    return client, stop
