# ABOUTME: Tests production settings and administrator provisioning contracts.
# ABOUTME: Exercises settings in fresh processes and real database users.
import json
import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command, CommandError


ROOT = Path(__file__).resolve().parent.parent


def settings_process(**values):
    env = os.environ.copy()
    for key in ['SECRET_KEY', 'ALLOWED_HOSTS', 'DEBUG', 'PHOTOFRAME_HTTPS']:
        env.pop(key, None)
    env.update(values)
    return subprocess.run([sys.executable, '-c',
        'import json; from photoframe import settings as s; '
        'print(json.dumps({k: getattr(s, k) for k in '
        '["DEBUG", "ALLOWED_HOSTS", "SESSION_COOKIE_SECURE", "CSRF_COOKIE_SECURE", '
        '"SECURE_SSL_REDIRECT", "SECURE_HSTS_SECONDS"]}))'],
        cwd=ROOT, env=env, text=True, capture_output=True)


@pytest.mark.parametrize('values', [{}, {'SECRET_KEY': 'test-only-secret'}])
def test_production_requires_configuration(values):
    result = settings_process(**values)
    assert result.returncode != 0
    assert 'must be configured' in result.stderr


def test_production_secure_defaults():
    result = settings_process(SECRET_KEY='test-only-secret', ALLOWED_HOSTS='frame.local,localhost')
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert config['DEBUG'] is False
    assert config['ALLOWED_HOSTS'] == ['frame.local', 'localhost']
    assert config['SESSION_COOKIE_SECURE'] is True
    assert config['CSRF_COOKIE_SECURE'] is True
    assert config['SECURE_SSL_REDIRECT'] is True
    assert config['SECURE_HSTS_SECONDS'] >= 31536000


def test_explicit_loopback_http():
    result = settings_process(SECRET_KEY='test-only-secret', ALLOWED_HOSTS='localhost', PHOTOFRAME_HTTPS='0')
    assert result.returncode == 0, result.stderr
    config = json.loads(result.stdout)
    assert config['SECURE_SSL_REDIRECT'] is False
    assert config['SESSION_COOKIE_SECURE'] is False
    assert config['SECURE_HSTS_SECONDS'] == 0


@pytest.mark.django_db
def test_provision_admin_reads_password_from_stdin():
    output = StringIO()
    password = 'a-cryptographically-generated-password-for-install'
    call_command('provision_admin', stdin=StringIO(password), stdout=output)
    user = User.objects.get(username='admin')
    assert user.is_superuser and user.is_staff and user.is_active
    assert user.check_password(password)
    assert password not in output.getvalue()


@pytest.mark.django_db
def test_provision_admin_preserves_existing_password():
    user = User.objects.create_superuser('admin', password='existing-password')
    call_command('provision_admin', stdin=StringIO('different-install-password'), stdout=StringIO())
    user.refresh_from_db()
    assert user.check_password('existing-password')


@pytest.mark.django_db
@pytest.mark.parametrize('password', ['', 'short', 'x' * 15])
def test_provision_admin_rejects_missing_or_short_password(password):
    with pytest.raises(CommandError, match='password'):
        call_command('provision_admin', stdin=StringIO(password), stdout=StringIO())
    assert not User.objects.exists()


@pytest.mark.django_db
def test_provision_admin_does_not_elevate_existing_user():
    User.objects.create_user('admin', password='existing-password')
    with pytest.raises(CommandError, match='administrator'):
        call_command('provision_admin', stdin=StringIO('random-install-password'), stdout=StringIO())
    assert not User.objects.get(username='admin').is_superuser


@pytest.mark.django_db
def test_provision_admin_applies_password_validation():
    with pytest.raises(CommandError, match='password requirements'):
        call_command('provision_admin', stdin=StringIO('12345678901234567890'), stdout=StringIO())
    assert not User.objects.exists()


@pytest.mark.parametrize('name', ['download_images', 'test_drive'])
@pytest.mark.django_db
def test_commands_report_missing_configuration(name):
    output = StringIO()
    call_command(name, stdout=output)
    assert output.getvalue().strip() == 'No active Google Drive connections'


@pytest.mark.parametrize('name', ['download_images', 'test_drive'])
@pytest.mark.django_db
def test_commands_report_missing_credentials(name, tmp_path, settings):
    from sites.models import GoogleDriveConfig, SiteConnection
    settings.BASE_DIR = tmp_path
    connection = SiteConnection.objects.create(name='Frame', site_type='google_drive')
    GoogleDriveConfig.objects.create(site_connection=connection, folder_id='folder')
    errors = StringIO()
    with pytest.raises(CommandError, match='failed for 1 connection'):
        call_command(name, stderr=errors)
    assert errors.getvalue().strip() == 'Frame: Credentials file not found'


@pytest.mark.parametrize('value', ['true', 'false', '', 'disabled', 'typo'])
def test_https_can_only_be_disabled_explicitly(value):
    result = settings_process(SECRET_KEY='test-only-secret', ALLOWED_HOSTS='localhost', PHOTOFRAME_HTTPS=value)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)['SECURE_SSL_REDIRECT'] is True


@pytest.mark.django_db
def test_provision_admin_refuses_predictable_existing_password():
    User.objects.create_superuser('admin', password='admin123')
    with pytest.raises(CommandError, match='reset-password'):
        call_command('provision_admin', stdin=StringIO('random-install-password'), stdout=StringIO())


@pytest.mark.django_db
def test_provision_admin_resets_password_explicitly():
    user = User.objects.create_superuser('admin', password='admin123')
    password = 'random-install-password-with-sufficient-length'
    output = StringIO()
    call_command('provision_admin', reset_password=True, stdin=StringIO(password), stdout=output)
    user.refresh_from_db()
    assert user.check_password(password)
    assert password not in output.getvalue()


@pytest.mark.django_db
def test_repeated_password_provisioning_keeps_matching_hash():
    password = 'random-installation-password-kept-in-the-vault'
    user = User.objects.create_superuser('admin', password=password)
    password_hash = user.password
    output = StringIO()
    call_command('provision_admin', reset_password=True, stdin=StringIO(password), stdout=output)
    user.refresh_from_db()
    assert user.password == password_hash
    assert output.getvalue().strip() == 'Administrator already exists; password preserved'
