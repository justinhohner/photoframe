# ABOUTME: Tests signing a Drive connection in to Google from admin by pasting the returned localhost address.
# ABOUTME: Exchanges codes with a real local HTTP token server; also checks nothing else ever starts a sign-in.
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import pytest
from django.contrib.messages import get_messages
from django.test import Client

from sites.credentials import client_path, load_token, save_private_file, token_path
from sites.models import CatalogueSync, GoogleDriveConfig, SiteConnection
from sites.polling import poll_once
from sites.services import GoogleDriveService, NotSignedIn

pytestmark = pytest.mark.django_db
CLIENT = {'installed': {'client_id': 'frame-client', 'client_secret': 'frame-secret',
                        'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                        'token_uri': 'https://oauth2.googleapis.com/token',
                        'redirect_uris': ['http://localhost']}}


class TokenServer:
    """A real HTTP token endpoint that records exchanges and answers like Google's."""

    def __init__(self):
        self.requests = []
        self.refresh_token = 'lasting-refresh'
        self.status = 200
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())
                server.requests.append({key: values[0] for key, values in body.items()})
                answer = {'access_token': 'access', 'token_type': 'Bearer', 'expires_in': 3600,
                          'scope': 'https://www.googleapis.com/auth/drive.readonly'}
                if server.refresh_token:
                    answer['refresh_token'] = server.refresh_token
                if server.status != 200:
                    answer = {'error': 'invalid_grant'}
                content = json.dumps(answer).encode()
                self.send_response(server.status)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(content)))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.httpd.server_address[1]}/token'
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def google(settings, monkeypatch):
    server = TokenServer()
    settings.PHOTOFRAME_GOOGLE_TOKEN_URI = server.url
    monkeypatch.setenv('OAUTHLIB_INSECURE_TRANSPORT', '1')  # The local fake speaks plain HTTP.
    yield server
    server.close()


@pytest.fixture
def config():
    connection = SiteConnection.objects.create(name='Family', site_type='google_drive')
    configuration = GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root')
    save_private_file(client_path(connection.id), json.dumps(CLIENT).encode())
    return configuration


def begin(admin_client, config):
    response = admin_client.post(f'/sites/sign-in/{config.pk}/')
    assert response.status_code == 200
    consent = urlparse(response.context['consent_url'])
    return response, parse_qs(consent.query)


def returned(query, **changes):
    values = {'state': query['state'][0], 'code': 'one-time-code',
              'scope': 'https://www.googleapis.com/auth/drive.readonly', **changes}
    return 'http://localhost/?' + urlencode({key: value for key, value in values.items() if value is not None})


def finish(admin_client, config, address):
    response = admin_client.post(f'/sites/sign-in/{config.pk}/finish/', {'address': address})
    assert response.status_code == 302
    return [str(message) for message in get_messages(response.wsgi_request)]


def test_consent_link_asks_for_read_only_drive_with_pkce(admin_client, config, google):
    response, query = begin(admin_client, config)
    assert query['client_id'] == ['frame-client']
    assert query['redirect_uri'] == ['http://localhost/']
    assert query['scope'] == ['https://www.googleapis.com/auth/drive.readonly']
    assert (query['access_type'], query['prompt'], query['code_challenge_method']) == (['offline'], ['consent'], ['S256'])
    html = response.content.decode()
    assert 'target="_blank"' in html and 'name="address"' in html
    assert google.requests == []


def test_pasting_the_returned_address_saves_the_sign_in(admin_client, config, google):
    _, query = begin(admin_client, config)
    assert finish(admin_client, config, '  ' + returned(query) + '\n') == [
        'Signed in to Google. Drive sync picks this up on its next check.']
    exchange = google.requests[0]
    assert (exchange['grant_type'], exchange['code'], exchange['redirect_uri']) == \
        ('authorization_code', 'one-time-code', 'http://localhost/')
    assert len(exchange['code_verifier']) >= 43
    saved = load_token(token_path(config.site_connection_id))
    assert (saved.refresh_token, saved.client_id) == ('lasting-refresh', 'frame-client')


@pytest.mark.parametrize('address, message', [
    ('https://example.com/?code=x', 'Paste the whole address that starts with http://localhost'),
    ('http://localhost/?error=access_denied', 'Google sign-in was cancelled or refused'),
    ('http://localhost/?state=x', 'That address does not contain a Google sign-in code'),
])
def test_wrong_addresses_are_refused_without_contacting_google(admin_client, config, google, address, message):
    begin(admin_client, config)
    assert finish(admin_client, config, address) == [f'Sign-in failed: {message}']
    assert google.requests == []
    assert not token_path(config.site_connection_id).exists()


def test_an_address_from_another_sign_in_is_refused(admin_client, config, google):
    _, query = begin(admin_client, config)
    assert finish(admin_client, config, returned(query, state='forged')) == [
        'Sign-in failed: That address belongs to a different sign-in; start again']
    assert google.requests == []


def test_missing_drive_permission_is_refused(admin_client, config, google):
    _, query = begin(admin_client, config)
    assert finish(admin_client, config, returned(query, scope='openid')) == [
        'Sign-in failed: Google did not grant read access to Drive; allow it and try again']


def test_each_sign_in_link_works_once(admin_client, config, google):
    _, query = begin(admin_client, config)
    finish(admin_client, config, returned(query))
    assert finish(admin_client, config, returned(query))[-1] == 'Sign-in failed: This sign-in has expired; start again'
    assert len(google.requests) == 1


def test_a_sign_in_link_expires(admin_client, config, google, monkeypatch):
    import time
    from sites import signin
    _, query = begin(admin_client, config)
    later = time.time() + signin.LIFETIME + 1
    monkeypatch.setattr(signin.time, 'time', lambda: later)
    assert finish(admin_client, config, returned(query)) == ['Sign-in failed: This sign-in has expired; start again']


def test_a_refused_code_or_missing_refresh_token_saves_nothing(admin_client, config, google):
    google.status = 400
    _, query = begin(admin_client, config)
    assert finish(admin_client, config, returned(query)) == [
        'Sign-in failed: Google did not accept the sign-in code; start again']
    google.status, google.refresh_token = 200, None
    _, query = begin(admin_client, config)
    assert finish(admin_client, config, returned(query))[-1] == \
        'Sign-in failed: Google did not return a lasting sign-in; start again'
    assert not token_path(config.site_connection_id).exists()


def test_an_invalid_client_file_is_reported(admin_client, config):
    save_private_file(client_path(config.site_connection_id), b'{}')
    response = admin_client.post(f'/sites/sign-in/{config.pk}/')
    assert response.status_code == 302
    assert [str(m) for m in get_messages(response.wsgi_request)] == ['The uploaded Google client file is not valid']


def test_sign_in_needs_staff_and_csrf(config, admin_user):
    client = Client(enforce_csrf_checks=True)
    assert client.post(f'/sites/sign-in/{config.pk}/').status_code in (302, 403)
    client.force_login(admin_user)
    assert client.post(f'/sites/sign-in/{config.pk}/').status_code == 403
    assert client.post(f'/sites/sign-in/{config.pk}/finish/', {'address': 'http://localhost/'}).status_code == 403


def test_the_drive_service_never_starts_a_sign_in(config):
    with pytest.raises(NotSignedIn, match="sign in from this connection's admin page"):
        GoogleDriveService(config)


def test_background_sync_reports_a_missing_sign_in(config):
    assert poll_once(lambda configuration: GoogleDriveService(configuration)) == {'Family': 'failed'}
    assert CatalogueSync.objects.get(connection=config.site_connection).last_error == \
        "Not signed in to Google; sign in from this connection's admin page"


def test_admin_page_offers_sign_in_and_explicit_test(admin_client, config):
    html = admin_client.get(f'/admin/sites/googledriveconfig/{config.pk}/change/').content.decode()
    assert 'Sign in with Google' in html and 'Sign out' in html
    assert '$.post("/sites/test-connection/' in html


def test_an_expired_sign_in_is_refreshed_without_interaction(config, google):
    from datetime import datetime, timedelta, timezone
    from google.oauth2.credentials import Credentials
    from sites.credentials import save_token
    stale = Credentials(token='old', refresh_token='lasting-refresh', client_id='frame-client',
                        client_secret='frame-secret', token_uri=google.url,
                        expiry=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1))
    save_token(token_path(config.site_connection_id), stale)
    GoogleDriveService(config)
    assert google.requests[0]['grant_type'] == 'refresh_token'
    assert load_token(token_path(config.site_connection_id)).token == 'access'


def test_a_sign_in_that_cannot_refresh_asks_for_a_new_one(config):
    from datetime import datetime, timedelta, timezone
    from google.oauth2.credentials import Credentials
    from sites.credentials import save_token
    save_token(token_path(config.site_connection_id), Credentials(
        token='old', client_id='frame-client', client_secret='frame-secret',
        token_uri='https://oauth2.googleapis.com/token', expiry=datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=1)))
    with pytest.raises(NotSignedIn, match='sign in again from the admin page'):
        GoogleDriveService(config)
