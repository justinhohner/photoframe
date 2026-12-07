# ABOUTME: Verifies production startup inside the actual application container.
# ABOUTME: Checks nonroot execution, static assets, photo serving, and administrator absence.
import json
import os
import secrets
import subprocess
import time
from urllib.error import URLError
from urllib.request import urlopen

import pytest


@pytest.mark.container
def test_production_container(tmp_path):
    tag = 'photoframe-security-test:' + secrets.token_hex(4)
    log = tmp_path / 'docker-build.log'
    with log.open('w') as output:
        result = subprocess.run(['docker', 'build', '-t', tag, '.'], stdout=output, stderr=subprocess.STDOUT)
    assert result.returncode == 0, log.read_text()
    container = None
    try:
        container = subprocess.check_output([
            'docker', 'run', '-d', '-p', '127.0.0.1::8000',
            '-e', 'SECRET_KEY=' + secrets.token_urlsafe(64),
            '-e', 'ALLOWED_HOSTS=127.0.0.1,localhost', '-e', 'PHOTOFRAME_HTTPS=0', tag,
        ], text=True).strip()
        metadata = json.loads(subprocess.check_output(['docker', 'inspect', container], text=True))[0]
        port = metadata['NetworkSettings']['Ports']['8000/tcp'][0]['HostPort']
        base = f'http://127.0.0.1:{port}'
        for _ in range(120):
            try:
                with urlopen(base + '/admin/login/', timeout=1) as response:
                    assert response.status == 200
                break
            except (URLError, TimeoutError, ConnectionError):
                time.sleep(0.25)
        else:
            pytest.fail(subprocess.check_output(['docker', 'logs', container], text=True, stderr=subprocess.STDOUT))
        uid = subprocess.check_output(['docker', 'exec', container, 'id', '-u'], text=True).strip()
        assert uid != '0'
        with urlopen(base + '/static/admin/css/base.css') as response:
            assert response.status == 200
        count = subprocess.check_output(['docker', 'exec', container, 'python', '-c',
            'import os; os.environ["DJANGO_SETTINGS_MODULE"]="photoframe.settings"; '
            'import django; django.setup(); from django.contrib.auth import get_user_model; '
            'print(get_user_model().objects.count())'], text=True).strip()
        assert count == '0'
        subprocess.run(['docker', 'exec', container, 'python', '-c',
            'from pathlib import Path; Path("data/images/after-startup.jpg").write_bytes(b"photo data")'], check=True)
        with urlopen(base + '/photos/after-startup.jpg/') as response:
            assert response.read() == b'photo data'
        from playwright.sync_api import sync_playwright, expect
        password = secrets.token_urlsafe(32)
        provision = subprocess.run(['docker', 'exec', '-i', container, 'python', 'manage.py',
            'provision_admin'], input=password, text=True, capture_output=True)
        assert provision.returncode == 0, provision.stderr
        assert password not in provision.stdout
        created = subprocess.run(['docker', 'exec', container, 'python', 'manage.py', 'shell', '-c',
            'from sites.models import GoogleDriveConfig, SiteConnection; '
            'c = SiteConnection.objects.create(name="Frame", site_type="google_drive"); '
            'print(GoogleDriveConfig.objects.create(site_connection=c, folder_id="folder").pk)'],
            text=True, capture_output=True)
        assert created.returncode == 0, created.stderr
        config_id = created.stdout.strip().splitlines()[-1]
        browser_errors = []
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel='chrome', headless=True)
            page = browser.new_page()
            page.on('pageerror', lambda error: browser_errors.append(str(error)))
            page.goto(base + '/admin/login/')
            page.get_by_label('Username:').fill('admin')
            page.get_by_label('Password:').fill(password)
            page.get_by_role('button', name='Log in').click()
            page.wait_for_url(base + '/admin/')
            page.goto(base + f'/admin/sites/googledriveconfig/{config_id}/change/')
            assert browser_errors == []
            with page.expect_file_chooser(timeout=5000) as chooser:
                page.locator('#fileUpload').click()
                assert browser_errors == [], browser_errors
            assert browser_errors == []
            config = {'installed': {'client_id': 'test-client', 'client_secret': 'test-secret',
                'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
                'token_uri': 'https://oauth2.googleapis.com/token'}}
            with page.expect_response(f'**/sites/upload-credentials/{config_id}/') as upload:
                chooser.value.set_files({'name': 'credentials.json', 'mimeType': 'application/json',
                    'buffer': json.dumps(config).encode()})
            assert upload.value.status == 200
            expect(page.locator('#uploadResult')).to_contain_text('Credentials uploaded successfully')
            assert browser_errors == []
            page.get_by_role('button', name='Clear Token', exact=True).click()
            expect(page.get_by_text('Token cleared successfully. Please re-authenticate.')).to_be_visible()
            assert browser_errors == []
            browser.close()
        output = subprocess.check_output(['docker', 'logs', container], text=True, stderr=subprocess.STDOUT)
        assert 'Starting development server' not in output
        assert 'admin123' not in output
    finally:
        if container:
            subprocess.run(['docker', 'rm', '-f', container], check=True, capture_output=True)
        subprocess.run(['docker', 'image', 'rm', tag], check=True, capture_output=True)
