# ABOUTME: Signs a Drive connection in to Google from the admin page with the uploaded desktop OAuth client.
# ABOUTME: Staff approve in Google, then paste the localhost address Google returns; nothing listens locally.
import json
import secrets
import time
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from google_auth_oauthlib.flow import Flow

from sites.credentials import client_path, save_token, token_path, validate_client_config

SCOPES = ['https://www.googleapis.com/auth/drive.readonly']
REDIRECT = 'http://localhost/'
LIFETIME = 15 * 60


class SignInError(ValueError):
    """The pasted address or the exchange failed; the message is safe to show staff."""


def _flow(connection_id, verifier=None):
    path = client_path(connection_id)
    if not path.exists():
        raise SignInError('Upload this connection\'s Google client file first')
    try:
        config = validate_client_config(json.loads(path.read_text()))
    except (ValueError, OSError):
        raise SignInError('The uploaded Google client file is not valid') from None
    # Tests point the exchange at a local fake; production always uses Google's endpoint.
    override = getattr(settings, 'PHOTOFRAME_GOOGLE_TOKEN_URI', None)
    if override:
        config = {'installed': {**config['installed'], 'token_uri': override}}
    return Flow.from_client_config(config, SCOPES, redirect_uri=REDIRECT, code_verifier=verifier,
                                   autogenerate_code_verifier=verifier is None)


def start(session, connection_id):
    """The Google consent address for this connection; remembers what finish() must check."""
    flow = _flow(connection_id)
    state = secrets.token_urlsafe(24)
    url, _ = flow.authorization_url(access_type='offline', prompt='consent', state=state)
    session[_key(connection_id)] = {'state': state, 'verifier': flow.code_verifier, 'started': time.time()}
    return url


def finish(session, connection_id, pasted):
    """Exchange the code in the pasted localhost address and save the connection's sign-in."""
    pending = session.pop(_key(connection_id), None)
    if not pending or time.time() - pending['started'] > LIFETIME:
        raise SignInError('This sign-in has expired; start again')
    address = urlparse(pasted.strip())
    if address.scheme != 'http' or address.hostname != 'localhost':
        raise SignInError('Paste the whole address that starts with http://localhost')
    query = parse_qs(address.query)
    if query.get('error'):
        raise SignInError('Google sign-in was cancelled or refused')
    codes, states = query.get('code', []), query.get('state', [])
    if len(codes) != 1 or len(states) != 1:
        raise SignInError('That address does not contain a Google sign-in code')
    if not secrets.compare_digest(states[0], pending['state']):
        raise SignInError('That address belongs to a different sign-in; start again')
    granted = set(' '.join(query.get('scope', [])).split())
    if granted and not set(SCOPES) <= granted:
        raise SignInError('Google did not grant read access to Drive; allow it and try again')
    flow = _flow(connection_id, pending['verifier'])
    try:
        flow.fetch_token(code=codes[0])
    except Exception:
        raise SignInError('Google did not accept the sign-in code; start again') from None
    credentials = flow.credentials
    if not credentials.refresh_token:
        raise SignInError('Google did not return a lasting sign-in; start again')
    save_token(token_path(connection_id), credentials)
    return credentials


def _key(connection_id):
    return f'google_signin_{int(connection_id)}'
