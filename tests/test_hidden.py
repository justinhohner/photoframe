# ABOUTME: Tests hiding a photo on every screen: the kiosk endpoint, playlist, serving, preparation and admin.
# ABOUTME: Uses real requests with CSRF enforcement, SQLite rows and prepared files.
from datetime import timedelta

import pytest
from django.test import Client
from django.utils import timezone

from sites.models import CatalogueEntry, GoogleDriveConfig, SiteConnection
from sites.preparation import evict, prepare_next, prepared_file
from sites.status import cache_status

pytestmark = pytest.mark.django_db
LIBRARY = '/admin/sites/catalogueentry/'


@pytest.fixture
def site(settings):
    settings.PHOTOFRAME_RESERVE_BYTES = 0
    connection = SiteConnection.objects.create(name='Family', site_type='google_drive')
    GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root')
    return connection


def ready(site, identity, size=100, hidden=False, shown=None):
    entry = CatalogueEntry.objects.create(
        connection=site, drive_id=identity, name=f'{identity}.jpg', mime_type='image/jpeg', content_version='v1',
        state=CatalogueEntry.State.READY, prepared_key='a' * 16, prepared_settings='v1-1024x768-fit-q85',
        prepared_bytes=size, hidden=hidden, last_shown_at=shown, content_changed_at=timezone.now())
    path = prepared_file(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'x' * size)
    return entry


def hide_url(entry, key=None):
    return f'/prepared/{entry.id}/{key or entry.prepared_key}/hide/'


def kiosk_client():
    """A browser-like client: loads the kiosk page for its CSRF cookie and token, as the kiosk script does."""
    client = Client(enforce_csrf_checks=True)
    client.get('/kiosk/')
    return client, client.cookies['csrftoken'].value


def test_hiding_removes_a_photo_from_every_screen(client, site):
    entry, other = ready(site, 'hide me'), ready(site, 'keep')
    browser, token = kiosk_client()
    assert browser.post(hide_url(entry), HTTP_X_CSRFTOKEN=token).status_code == 204
    entry.refresh_from_db()
    assert entry.hidden
    assert [photo['url'] for photo in client.get('/playlist/').json()['photos']] == \
        [f'/prepared/{other.id}/{other.prepared_key}/']
    assert client.get(f'/prepared/{entry.id}/{entry.prepared_key}/').status_code == 404


def test_hiding_needs_post_and_a_csrf_token(site):
    entry = ready(site, 'photo')
    browser, token = kiosk_client()
    assert browser.get(hide_url(entry)).status_code == 405
    assert browser.post(hide_url(entry)).status_code == 403
    entry.refresh_from_db()
    assert not entry.hidden


def test_hiding_an_unknown_or_replaced_copy_is_refused(site):
    entry = ready(site, 'photo')
    browser, token = kiosk_client()
    assert browser.post(hide_url(entry, 'b' * 16), HTTP_X_CSRFTOKEN=token).status_code == 404
    assert browser.post(f'/prepared/{entry.id + 50}/{entry.prepared_key}/hide/',
                        HTTP_X_CSRFTOKEN=token).status_code == 404
    assert not CatalogueEntry.objects.filter(hidden=True).exists()


def test_kiosk_page_carries_the_csrf_token(client):
    html = client.get('/kiosk/').content.decode()
    assert 'data-csrf="' in html and 'data-csrf=""' not in html


def test_hidden_photos_are_not_downloaded(site):
    CatalogueEntry.objects.create(connection=site, drive_id='skip', name='skip.jpg', mime_type='image/jpeg',
                                  content_version='v1', hidden=True, content_changed_at=timezone.now())

    def no_drive(configuration):
        raise AssertionError('Drive must not be contacted')
    assert prepare_next(no_drive).status == 'idle'


def test_hidden_copies_are_evicted_first(site, settings):
    now = timezone.now()
    ready(site, 'old', shown=now - timedelta(days=30))
    ready(site, 'hidden', hidden=True, shown=now)
    settings.PHOTOFRAME_CACHE_BYTES = 100
    assert evict() == 1
    assert CatalogueEntry.objects.get(drive_id='hidden').prepared_key == ''
    assert CatalogueEntry.objects.get(drive_id='old').prepared_key != ''


def test_staff_can_hide_and_show_photos_again(admin_client, site):
    first, second = ready(site, 'first'), ready(site, 'second', hidden=True)
    admin_client.post(LIBRARY, {'action': 'hide_photos', '_selected_action': [first.pk]})
    assert CatalogueEntry.objects.get(pk=first.pk).hidden
    response = admin_client.post(LIBRARY, {'action': 'show_photos', '_selected_action': [first.pk, second.pk]},
                                 follow=True)
    assert 'Showing 2 photo(s) again' in response.content.decode()
    assert not CatalogueEntry.objects.filter(hidden=True).exists()
    page = admin_client.get(f'{LIBRARY}?hidden__exact=0').content.decode()
    assert 'first.jpg' in page and 'name="form-0-hidden"' in page


def test_status_counts_hidden_photos(admin_client, site):
    ready(site, 'gone', hidden=True)
    assert cache_status()['catalogue']['hidden'] == 1
    assert '1 photos never shown' in admin_client.get('/admin/sites/cachepolicy/1/change/').content.decode()
