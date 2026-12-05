# ABOUTME: Exercises App authentication with real signatures and local HTTP requests.
# ABOUTME: Validates runner registration scope and prevents credential disclosure on errors.
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa


@pytest.fixture
def app_key(tmp_path):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / 'app.pem'
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))
    path.chmod(0o600)
    return key, path


def test_app_token_has_valid_signature_and_short_lifetime(app_key):
    from installation.github import app_token
    key, path = app_key
    token = app_token('123', path, now=1000)
    header, payload, signature = token.split('.')
    decode = lambda value: base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))
    assert json.loads(decode(header)) == {'alg': 'RS256', 'typ': 'JWT'}
    assert json.loads(decode(payload)) == {'iat': 940, 'exp': 1540, 'iss': '123'}
    key.public_key().verify(decode(signature), (header + '.' + payload).encode(), padding.PKCS1v15(), hashes.SHA256())


@pytest.fixture
def github_endpoint(app_key):
    key, _ = app_key
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            requests.append((self.path, body))
            if self.path == '/app/installations/456/access_tokens':
                token = self.headers['Authorization'].removeprefix('Bearer ')
                header, payload, signature = token.split('.')
                signature = base64.urlsafe_b64decode(signature + '=' * (-len(signature) % 4))
                key.public_key().verify(signature, (header + '.' + payload).encode(), padding.PKCS1v15(), hashes.SHA256())
                result = {'token': 'installation-token'}
            else:
                assert self.headers['Authorization'] == 'Bearer installation-token'
                result = {'runner': {'id': 789}, 'encoded_jit_config': 'one-job-configuration'}
            self.send_response(201)
            self.end_headers()
            self.wfile.write(json.dumps(result).encode())

        def do_DELETE(self):
            requests.append((self.path, None))
            self.send_response(404 if self.path.endswith('/789') else 403)
            self.end_headers()
            self.wfile.write(b'private credential details')

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield 'http://127.0.0.1:' + str(server.server_port), requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_runner_registration_uses_scoped_installation_token(app_key, github_endpoint):
    from installation.github import GitHubApp
    endpoint, requests = github_endpoint
    app = GitHubApp('123', '456', 'justinhohner/photoframe', app_key[1], endpoint)
    registration = app.register_runner('photoframe-test')
    assert registration == {'runner': {'id': 789}, 'encoded_jit_config': 'one-job-configuration'}
    assert requests[0] == ('/app/installations/456/access_tokens', {
        'repositories': ['photoframe'], 'permissions': {'administration': 'write', 'actions': 'read'}})
    assert requests[1] == ('/repos/justinhohner/photoframe/actions/runners/generate-jitconfig', {
        'name': 'photoframe-test', 'runner_group_id': 1,
        'labels': ['self-hosted', 'Linux', 'X64', 'photoframe-build'], 'work_folder': '_work'})
    app.remove_runner(789)
    assert requests[-1] == ('/repos/justinhohner/photoframe/actions/runners/789', None)


def test_github_errors_do_not_include_response_credentials(app_key, github_endpoint):
    from installation.github import GitHubApp
    app = GitHubApp('123', '456', 'justinhohner/photoframe', app_key[1], github_endpoint[0])
    with pytest.raises(RuntimeError, match='GitHub request failed with HTTP 403') as error:
        app.remove_runner(999)
    assert 'private credential details' not in str(error.value)
