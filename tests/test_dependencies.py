# ABOUTME: Guards the supported dependency baseline and administrator rendering.
# ABOUTME: Checks installed distributions and real configuration pages.
from importlib.metadata import version

import django
import pytest
from packaging.version import Version

from sites.models import GoogleDriveConfig, SiteConnection


def test_supported_dependencies():
    assert django.VERSION[:2] == (5, 2)
    assert Version(version('Pillow')) >= Version('13.0.0')


@pytest.mark.django_db
def test_admin_configuration_page(admin_client, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    connection = SiteConnection.objects.create(name='Frame', site_type='google_drive')
    config = GoogleDriveConfig.objects.create(site_connection=connection, folder_id='folder')
    response = admin_client.get(f'/admin/sites/googledriveconfig/{config.pk}/change/')
    assert response.status_code == 200
    html = response.content.decode()
    assert 'Not authenticated' in html
    assert 'test-connection' in html
    assert 'innerHTML' not in html
