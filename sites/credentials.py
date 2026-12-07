# ABOUTME: Validates Google OAuth client configuration and stores private per-connection files.
# ABOUTME: Replaces credential files atomically with owner-only permissions.
import json
import os
import shutil
import tempfile
from pathlib import Path
from django.conf import settings
from google.oauth2.credentials import Credentials


def connection_directory(connection_id):
    """Private directory holding one connection's OAuth client and token."""
    return Path(settings.DATA_DIR) / 'connections' / str(int(connection_id))


def client_path(connection_id):
    return connection_directory(connection_id) / 'client_secret.json'


def token_path(connection_id):
    return connection_directory(connection_id) / 'token.json'


def remove_connection_credentials(connection_id):
    directory = connection_directory(connection_id)
    if directory.is_symlink():
        directory.unlink()
    elif directory.exists():
        shutil.rmtree(directory)


def credential_status(config):
    """Describe a connection's stored token without refreshing it or starting a sign-in."""
    if config.site_connection_id is None:
        return 'Not authenticated'
    path = token_path(config.site_connection_id)
    if not path.exists():
        return 'Not authenticated'
    try:
        credentials = load_token(path)
    except ValueError:
        return 'Invalid token'
    if credentials.valid:
        return 'Authenticated'
    if credentials.refresh_token:
        return 'Authenticated (refreshes on next use)'
    return 'Expired'


def validate_client_config(config):
    if not isinstance(config, dict):
        raise ValueError('Invalid OAuth client configuration')
    client = config.get('installed')
    if not isinstance(client, dict):
        raise ValueError('An installed-application OAuth client is required')
    if not all(isinstance(client.get(key), str) and client[key] for key in ['client_id', 'client_secret']):
        raise ValueError('OAuth client ID and secret are required')
    if client.get('auth_uri') != 'https://accounts.google.com/o/oauth2/auth':
        raise ValueError('Invalid Google authorization endpoint')
    if client.get('token_uri') != 'https://oauth2.googleapis.com/token':
        raise ValueError('Invalid Google token endpoint')
    return config


def save_private_file(path, content):
    path = Path(path)
    _private_directories(path.parent)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _private_directories(directory):
    """Create missing directories owner-only; Path.mkdir applies its mode to the leaf alone."""
    missing = []
    while not directory.exists():
        missing.append(directory)
        directory = directory.parent
    for directory in reversed(missing):
        directory.mkdir(mode=0o700)


def load_token(path):
    try:
        content = json.loads(Path(path).read_text())
        if not isinstance(content, dict):
            raise ValueError('Invalid OAuth token')
        return Credentials.from_authorized_user_info(content)
    except (ValueError, UnicodeDecodeError) as error:
        raise ValueError('Invalid OAuth token; reauthenticate Google Drive') from error


def save_token(path, credentials):
    save_private_file(path, credentials.to_json().encode())
