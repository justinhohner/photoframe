# ABOUTME: Validates Google OAuth client configuration and stores private files.
# ABOUTME: Replaces credential files atomically with owner-only permissions.
import json
import os
import tempfile
from pathlib import Path
from google.oauth2.credentials import Credentials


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
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            output.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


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
