# ABOUTME: Tests safe eviction of prepared copies when the cache is over budget.
# ABOUTME: Covers playback protection of the current and next photo, expiry, and no redownload cycle.
from datetime import timedelta

import pytest
from django.utils import timezone

from sites.models import CatalogueEntry, GoogleDriveConfig, SiteConnection
from sites.preparation import evict, prepare_next, prepared_file

pytestmark = pytest.mark.django_db


@pytest.fixture
def site(settings):
    settings.PHOTOFRAME_CACHE_BYTES = 1000
    settings.PHOTOFRAME_RESERVE_BYTES = 0
    connection = SiteConnection.objects.create(name='Family', site_type='google_drive')
    GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root')
    return connection


def ready(site, identity, size=100, shown=None):
    entry = CatalogueEntry.objects.create(
        connection=site, drive_id=identity, name=identity, mime_type='image/jpeg', content_version='v1',
        state=CatalogueEntry.State.READY, prepared_key='d' * 16, prepared_settings='v1-1024x768-fit-q85',
        prepared_bytes=size, last_shown_at=shown, content_changed_at=timezone.now())
    path = prepared_file(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'x' * size)
    return entry


def show(client, entry):
    response = client.get(f'/prepared/{entry.id}/{entry.prepared_key}/')
    response.close()
    return response.status_code


def kept(identity):
    entry = CatalogueEntry.objects.get(drive_id=identity)
    return entry.prepared_key != ''


def test_within_budget_nothing_is_evicted(site):
    for number in range(5):
        ready(site, f'p{number}')
    assert evict() == 0


def test_shrinking_the_budget_evicts_least_recently_shown_first_and_unseen_last(site, settings):
    now = timezone.now()
    old = ready(site, 'old', shown=now - timedelta(days=3))
    never = ready(site, 'never')
    recent = ready(site, 'recent', shown=now - timedelta(hours=1))
    settings.PHOTOFRAME_CACHE_BYTES = 150
    path = prepared_file(recent)
    assert evict(now=now) == 2
    assert (kept('old'), kept('recent'), kept('never')) == (False, False, True)
    assert not path.exists() and not prepared_file(old).exists()
    evicted = CatalogueEntry.objects.get(drive_id='recent')
    assert (evicted.state, evicted.prepared_bytes, evicted.prepared_settings) == (CatalogueEntry.State.EVICTED, None, '')
    assert prepared_file(never).exists()


def test_evicted_photos_are_not_downloaded_again_without_room(site, settings):
    ready(site, 'a')
    ready(site, 'b')
    settings.PHOTOFRAME_CACHE_BYTES = 100
    evict()

    def no_drive(configuration):
        raise AssertionError('Drive must not be contacted')
    # The remaining copy has never been shown, so rotation may not replace it yet.
    assert prepare_next(no_drive).status == 'cache full'


def test_the_photo_on_screen_and_the_next_one_are_protected(site, settings, client):
    now = timezone.now()
    current = ready(site, 'current', shown=now - timedelta(days=9))
    upcoming = ready(site, 'upcoming')
    other = ready(site, 'other', shown=now - timedelta(minutes=5))
    for entry in (current, upcoming):
        assert show(client, entry) == 200
    settings.PHOTOFRAME_CACHE_BYTES = 100
    assert evict() == 1
    assert (kept('current'), kept('upcoming'), kept('other')) == (True, True, False)


def test_all_protected_defers_and_deletes_nothing(site, settings, client):
    entries = [ready(site, f'p{number}') for number in range(2)]
    for entry in entries:
        show(client, entry)
    settings.PHOTOFRAME_CACHE_BYTES = 10
    assert evict() == 0
    assert all(prepared_file(entry).exists() for entry in entries)


def test_expired_protection_no_longer_counts(site, settings, client):
    settings.PHOTOFRAME_PLAYBACK_LEASE_SECONDS = 600
    entry = ready(site, 'stale')
    show(client, entry)
    settings.PHOTOFRAME_CACHE_BYTES = 10
    assert evict(now=timezone.now() + timedelta(seconds=601)) == 1
    assert not kept('stale')


def test_serving_records_when_a_photo_was_shown(site, client):
    entry = ready(site, 'photo')
    before = timezone.now()
    show(client, entry)
    entry.refresh_from_db()
    assert entry.last_shown_at >= before
    assert entry.protected_until > entry.last_shown_at


def test_evicted_copy_is_no_longer_served_or_listed(site, settings, client):
    entry = ready(site, 'photo')
    settings.PHOTOFRAME_CACHE_BYTES = 10
    evict()
    assert client.get(f'/prepared/{entry.id}/{"d" * 16}/').status_code == 404
    assert client.get('/playlist/').json()['photos'] == []


def test_content_change_does_not_bring_back_an_evicted_photo(site, settings):
    from sites.catalogue import _store_entries
    ready(site, 'photo')
    settings.PHOTOFRAME_CACHE_BYTES = 10
    evict()
    _store_entries(site, [{'id': 'photo', 'name': 'photo', 'mimeType': 'image/jpeg', 'md5Checksum': 'v2',
                           'parents': ['root']}], 0)
    entry = CatalogueEntry.objects.get(drive_id='photo')
    assert (entry.state, entry.content_version) == (CatalogueEntry.State.EVICTED, 'v2')


def test_preparation_evicts_before_admitting_new_work(site, settings):
    ready(site, 'old')
    settings.PHOTOFRAME_CACHE_BYTES = 50
    CatalogueEntry.objects.create(connection=site, drive_id='new', name='new', mime_type='image/jpeg',
                                  content_version='v1', content_changed_at=timezone.now())

    def offline(configuration):
        raise OSError('offline')
    outcome = prepare_next(offline)
    assert not kept('old')
    assert outcome.status in ('cache full', 'retry')
