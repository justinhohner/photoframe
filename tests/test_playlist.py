# ABOUTME: Tests the bounded local playlist of prepared photos and the files it points to.
# ABOUTME: Uses real SQLite rows, real prepared files and real HTTP requests to the application.
import importlib.util
import json
from pathlib import Path

import pytest
from django.utils import timezone

from sites.models import CatalogueEntry, GoogleDriveConfig, SiteConnection
from sites.preparation import prepared_file

pytestmark = pytest.mark.django_db
ROOT = Path(__file__).resolve().parent.parent


def connection(name='Family', active=True):
    site = SiteConnection.objects.create(name=name, site_type='google_drive', is_active=active)
    GoogleDriveConfig.objects.create(site_connection=site, folder_id='root')
    return site


def ready(site, identity, key='a' * 16, available=True, content=None):
    entry = CatalogueEntry.objects.create(
        connection=site, drive_id=identity, name=f'{identity}.jpg', mime_type='image/jpeg',
        content_version='v1', available=available, state=CatalogueEntry.State.READY,
        prepared_key=key, prepared_settings='s', prepared_bytes=5, content_changed_at=timezone.now())
    path = prepared_file(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content or identity.encode())
    return entry


def playlist(client, **query):
    response = client.get('/playlist/', query)
    assert response.status_code == 200
    assert response['Cache-Control'] == 'no-store'
    return response.json()


def test_empty_cache_reports_waiting(client):
    assert playlist(client) == {'photos': [], 'next': None, 'ready': 0}


def test_pages_are_bounded_and_cover_every_ready_photo_once(client):
    site = connection()
    entries = [ready(site, f'photo{number:02}') for number in range(25)]
    seen, cursor, pages = [], None, 0
    while True:
        page = playlist(client, limit=10, **({'after': cursor} if cursor else {}))
        assert len(page['photos']) <= 10
        assert page['ready'] == 25
        seen += [photo['url'] for photo in page['photos']]
        pages += 1
        cursor = page['next']
        if cursor is None:
            break
    assert pages == 3
    assert seen == [f'/prepared/{e.id}/{e.prepared_key}/' for e in entries]


def test_only_playable_photos_are_listed(client):
    site, paused = connection(), connection('Paused', active=False)
    shown = ready(site, 'shown')
    ready(site, 'gone', available=False)
    ready(paused, 'paused')
    CatalogueEntry.objects.create(connection=site, drive_id='waiting', name='w.jpg', mime_type='image/jpeg',
                                  content_changed_at=timezone.now())
    replaced = ready(site, 'replaced')
    replaced.state = CatalogueEntry.State.PENDING
    replaced.save()
    urls = [photo['url'] for photo in playlist(client)['photos']]
    # A photo whose replacement is still being prepared keeps playing its previous copy.
    assert urls == [f'/prepared/{shown.id}/{shown.prepared_key}/', f'/prepared/{replaced.id}/{replaced.prepared_key}/']


@pytest.mark.parametrize('query', [{'limit': '0'}, {'limit': '101'}, {'limit': 'x'}, {'after': 'nope'}])
def test_invalid_page_requests_are_rejected(client, query):
    response = client.get('/playlist/', query)
    assert response.status_code == 400
    assert response.json() == {'error': 'Invalid playlist request'}


def test_legacy_downloads_play_until_prepared_copies_exist(client, settings):
    images = settings.DATA_DIR / 'images'
    images.mkdir(parents=True)
    for name in ['b.jpg', 'a.jpg', 'notes.txt', 'c.png']:
        (images / name).write_bytes(b'legacy')
    first = playlist(client, limit=2)
    assert [photo['url'] for photo in first['photos']] == ['/photos/a.jpg/', '/photos/b.jpg/']
    second = playlist(client, limit=2, after=first['next'])
    assert ([photo['url'] for photo in second['photos']], second['next']) == (['/photos/c.png/'], None)
    ready(connection(), 'prepared')
    assert [photo['url'] for photo in playlist(client)['photos']][0].startswith('/prepared/')


def test_prepared_photo_is_served_and_cacheable(client):
    entry = ready(connection(), 'photo', content=b'jpeg bytes')
    response = client.get(f'/prepared/{entry.id}/{entry.prepared_key}/')
    assert response.status_code == 200
    assert b''.join(response.streaming_content) == b'jpeg bytes'
    assert response['Content-Type'] == 'image/jpeg'
    assert response['Cache-Control'] == 'max-age=31536000, immutable'


def test_replaced_unavailable_or_inactive_copies_are_not_served(client):
    site = connection()
    entry = ready(site, 'photo')
    assert client.get(f'/prepared/{entry.id}/{"b" * 16}/').status_code == 404
    assert client.get(f'/prepared/{entry.id + 99}/{entry.prepared_key}/').status_code == 404
    site.is_active = False
    site.save()
    assert client.get(f'/prepared/{entry.id}/{entry.prepared_key}/').status_code == 404
    site.is_active = True
    site.save()
    prepared_file(entry).unlink()
    assert client.get(f'/prepared/{entry.id}/{entry.prepared_key}/').status_code == 404


def test_kiosk_page_does_not_list_the_library(client):
    site = connection()
    for number in range(30):
        ready(site, f'photo{number:02}')
    html = client.get('/kiosk/').content.decode()
    assert '/prepared/' not in html
    assert html.count('class="photo-frame') == 2
    assert 'data-playlist="/playlist/"' in html


def slideshow_module():
    spec = importlib.util.spec_from_file_location('slideshow', ROOT / 'ansible/files/photoframe-slideshow.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.django_db(transaction=True)
def test_native_slideshow_walks_pages_and_wraps(live_server, settings):
    site = connection()
    entries = [ready(site, f'photo{number}') for number in range(5)]
    feed = slideshow_module().Playlist(live_server.url, page_size=2)
    paths = [feed.next_path() for _ in range(7)]
    expected = [f'/prepared/{e.id}/{e.prepared_key}/' for e in entries]
    assert sorted(paths[:5]) == sorted(expected)
    assert set(paths[5:]) <= set(expected)
    assert feed.requests <= 4


@pytest.mark.django_db(transaction=True)
def test_native_slideshow_waits_on_an_empty_cache_then_finds_the_first_photo(live_server):
    feed = slideshow_module().Playlist(live_server.url)
    assert feed.next_path() is None
    entry = ready(connection(), 'first')
    assert feed.next_path() == f'/prepared/{entry.id}/{entry.prepared_key}/'


def test_native_slideshow_rejects_foreign_urls():
    module = slideshow_module()
    page = {'photos': [{'url': '/prepared/1/abcdef0123456789/'}, {'url': '//example.org/x/'},
                       {'url': '/admin/'}, {'url': '/photos/a.jpg/'}], 'next': None}
    assert module.photo_urls(page) == ['/prepared/1/abcdef0123456789/', '/photos/a.jpg/']
