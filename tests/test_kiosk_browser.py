# ABOUTME: Drives the web kiosk in real Chrome against the running application and real JPEG files.
# ABOUTME: Covers the waiting state, the first ready photo, bounded DOM and requests, and bad images.
import io
import time

import pytest
from django.utils import timezone
from PIL import Image

from sites.models import CatalogueEntry, GoogleDriveConfig, SiteConnection
from sites.preparation import prepared_file

pytestmark = [pytest.mark.browser, pytest.mark.django_db(transaction=True)]


def jpeg(color):
    buffer = io.BytesIO()
    Image.new('RGB', (64, 48), color).save(buffer, 'JPEG')
    return buffer.getvalue()


def ready(site, identity, content):
    entry = CatalogueEntry.objects.create(
        connection=site, drive_id=identity, name=identity, mime_type='image/jpeg', content_version='v1',
        state=CatalogueEntry.State.READY, prepared_key='c' * 16, prepared_settings='s', prepared_bytes=len(content),
        content_changed_at=timezone.now())
    path = prepared_file(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return entry


@pytest.fixture
def site(db):
    connection = SiteConnection.objects.create(name='Family', site_type='google_drive')
    GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root')
    return connection


@pytest.fixture
def page(settings, monkeypatch):
    from playwright.sync_api import sync_playwright
    # Playwright's sync API runs an event loop in this thread; the test's own ORM calls stay synchronous.
    monkeypatch.setenv('DJANGO_ALLOW_ASYNC_UNSAFE', 'true')
    settings.PHOTOFRAME_SLIDE_SECONDS = 1
    settings.PHOTOFRAME_PLAYLIST_POLL_SECONDS = 1
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel='chrome', headless=True)
        tab = browser.new_page()
        tab.errors = []
        tab.photo_requests = []
        tab.on('pageerror', lambda error: tab.errors.append(str(error)))
        tab.on('request', lambda request: tab.photo_requests.append(request.url) if '/prepared/' in request.url else None)
        yield tab
        browser.close()


def visible_source(page):
    return page.evaluate("document.querySelector('img.photo-frame.visible')?.getAttribute('src') || ''")


def test_waits_on_an_empty_cache_then_shows_the_first_ready_photo(live_server, site, page):
    from playwright.sync_api import expect
    page.goto(live_server.url + '/kiosk/')
    expect(page.get_by_text('Waiting for photos')).to_be_visible()
    entry = ready(site, 'first', jpeg((200, 0, 0)))
    expect(page.locator('img.photo-frame.visible')).to_have_attribute('src', f'/prepared/{entry.id}/{entry.prepared_key}/', timeout=10000)
    expect(page.get_by_text('Waiting for photos')).to_be_hidden()
    assert page.errors == []


def test_large_library_keeps_two_images_and_bounded_requests(live_server, site, page):
    for number in range(60):
        ready(site, f'photo{number:02}', jpeg((number * 4, 100, 100)))
    page.goto(live_server.url + '/kiosk/')
    page.wait_for_function("document.querySelector('img.photo-frame.visible')?.complete")
    shown = set()
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and len(shown) < 4:
        shown.add(visible_source(page))
        assert page.locator('img.photo-frame').count() == 2
        time.sleep(0.2)
    assert len(shown) >= 4
    # Only the current and next photos are ever fetched, never the library.
    assert len(set(page.photo_requests)) <= len(shown) + 2
    assert page.errors == []


def test_a_bad_image_is_skipped(live_server, site, page):
    bad = ready(site, 'bad', b'not a jpeg')
    good = ready(site, 'good', jpeg((0, 0, 200)))
    page.goto(live_server.url + '/kiosk/')
    sources = set()
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        sources.add(visible_source(page))
        time.sleep(0.2)
    assert f'/prepared/{good.id}/{good.prepared_key}/' in sources
    assert f'/prepared/{bad.id}/{bad.prepared_key}/' not in sources
    assert page.errors == []
