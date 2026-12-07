# ABOUTME: Measures the installed kiosk page and its first bounded playlist page.
# ABOUTME: Uses isolated data and reports startup separately from repeated renders.
import argparse
import json
import os
from pathlib import Path
import secrets
import sys
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--release', required=True)
    parser.add_argument('--data', required=True)
    parser.add_argument('--requests', type=int, default=10)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(args.release).resolve()))
    os.environ.update(DJANGO_SETTINGS_MODULE='photoframe.settings', SECRET_KEY=secrets.token_urlsafe(48),
        ALLOWED_HOSTS='localhost', PHOTOFRAME_HTTPS='0', PHOTOFRAME_DATA_DIR=str(Path(args.data).resolve()),
        PHOTOFRAME_STATIC_ROOT=str(Path(args.data).resolve() / 'static'), PYTHONDONTWRITEBYTECODE='1')
    started = time.monotonic()
    import django
    django.setup()
    from django.core.management import call_command
    from django.test import RequestFactory
    from display.views import kiosk_view, playlist_view
    call_command('migrate', verbosity=0)
    result = {'startup_seconds': time.monotonic() - started, 'render_seconds': [], 'html_bytes': [],
        'image_elements': [], 'playlist_photos': [],
        'scope': 'Django page and first playlist page only; excludes network, TLS and browser decoding'}
    for _ in range(args.requests):
        request = RequestFactory().get('/')
        started = time.monotonic()
        response = kiosk_view(request)
        playlist = playlist_view(RequestFactory().get('/playlist/'))
        result['render_seconds'].append(time.monotonic() - started)
        result['html_bytes'].append(len(response.content))
        result['image_elements'].append(response.content.count(b'<img '))
        result['playlist_photos'].append(len(json.loads(playlist.content)['photos']))
        response.close()
        playlist.close()
    print(json.dumps(result))


if __name__ == '__main__':
    main()
