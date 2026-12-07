# ABOUTME: Drives the admin in real Chrome: sign in, mark a favourite, and switch the cache policy to favourites only.
# ABOUTME: Runs against the live application with real SQLite rows and prepared files; no mocks.
import pytest
from django.contrib.auth.models import User
from django.utils import timezone

from sites.models import CachePolicy, CatalogueEntry, GoogleDriveConfig, SiteConnection
from sites.preparation import prepared_file

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True)]
PASSWORD = 'admin-browser-test-pass'


def ready(site, identity):
    entry = CatalogueEntry.objects.create(
        connection=site, drive_id=identity, name=f'{identity}.jpg', mime_type='image/jpeg', content_version='v1',
        state=CatalogueEntry.State.READY, prepared_key='b' * 16, prepared_settings='s', prepared_bytes=4,
        content_changed_at=timezone.now())
    path = prepared_file(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'jpeg')
    return entry


@pytest.fixture
def page(monkeypatch):
    from playwright.sync_api import sync_playwright
    monkeypatch.setenv('DJANGO_ALLOW_ASYNC_UNSAFE', 'true')
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=True)
        yield browser.new_page()
        browser.close()


def test_mark_a_favourite_then_play_favourites_only(live_server, page):
    from playwright.sync_api import expect
    User.objects.create_superuser('keeper', password=PASSWORD)
    site = SiteConnection.objects.create(name='Family', site_type='google_drive')
    GoogleDriveConfig.objects.create(site_connection=site, folder_id='root')
    loved, ordinary = ready(site, 'loved'), ready(site, 'ordinary')

    # Previews are covered by test_admin_policy; skipping them here keeps requests one at a time.
    page.route('**/copy/**', lambda route: route.abort())
    page.goto(live_server.url + '/admin/sites/catalogueentry/')
    page.fill('#id_username', 'keeper')
    page.fill('#id_password', PASSWORD)
    page.click('input[type=submit]')
    # The test server shares one in-memory SQLite connection across threads, so let preview
    # requests finish before the next navigation starts another request.
    page.wait_for_load_state('networkidle')
    row = page.locator('tr', has_text='loved.jpg')
    row.locator('input[name$="-favourite"]').check()
    page.click('input[name="_save"]')
    expect(page.locator('.messagelist')).to_contain_text('changed successfully')
    page.wait_for_load_state('networkidle')

    page.goto(live_server.url + '/admin/sites/cachepolicy/')
    expect(page.locator('.cache-status')).to_contain_text('1 marked')
    page.select_option('#id_rule', 'favourites')
    page.click('input[name="_save"]')
    expect(page.locator('.messagelist')).to_contain_text('changed successfully')
    assert CachePolicy.current().rule == 'favourites'

    playlist = page.request.get(live_server.url + '/playlist/').json()
    assert [photo['url'] for photo in playlist['photos']] == [f'/prepared/{loved.id}/{loved.prepared_key}/']
    assert ordinary.prepared_key in prepared_file(ordinary).name
