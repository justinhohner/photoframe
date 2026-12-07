# ABOUTME: Tests the configurable cache policy: which photos are prepared next and how fast the cache rotates.
# ABOUTME: Covers the daily download cap, the daily replacement pace, new uploads first, and each rotation rule.
import io
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image

from sites.models import CachePolicy, CatalogueEntry, CatalogueSync, DownloadDay, GoogleDriveConfig, SiteConnection
from sites.preparation import fingerprint, options, policy_day, prepare_next, prepared_file, render

pytestmark = pytest.mark.django_db
CENTRAL = ZoneInfo('America/Chicago')


def jpeg():
    buffer = io.BytesIO()
    Image.new('RGB', (32, 24), (10, 20, 30)).save(buffer, 'JPEG')
    return buffer.getvalue()


class FakeDrive:
    """Writes real JPEG bytes like a Drive download; optionally fails part way through."""

    def __init__(self, fail_after=None):
        self.downloads = []
        self.fail_after = fail_after

    def __call__(self, configuration):
        return self

    def stream_file(self, file_id, destination, limit, chunk):
        self.downloads.append(file_id)
        content = jpeg()
        if self.fail_after is not None:
            destination.write_bytes(content[:self.fail_after])
            raise OSError('connection reset')
        destination.write_bytes(content)


def copy_size(tmp_path):
    """The size of the display copy preparation makes from the fake download."""
    source, output = tmp_path / 'source.jpg', tmp_path / 'copy.jpg'
    source.write_bytes(jpeg())
    render(source, output, options())
    return output.stat().st_size


@pytest.fixture
def site(settings):
    settings.PHOTOFRAME_DISPLAY_SIZE = (32, 24)
    settings.PHOTOFRAME_CACHE_BYTES = 10_000_000
    settings.PHOTOFRAME_RESERVE_BYTES = 0
    connection = SiteConnection.objects.create(name='Family', site_type='google_drive')
    GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root')
    return connection


def pending(site, identity, size=None, discovered=None, favourite=False):
    entry = CatalogueEntry.objects.create(connection=site, drive_id=identity, name=identity, mime_type='image/jpeg',
                                          content_version='v1', size=size, favourite=favourite,
                                          content_changed_at=timezone.now())
    if discovered:
        CatalogueEntry.objects.filter(pk=entry.pk).update(discovered_at=discovered)
    return entry


def ready(site, identity, size=100, shown=None, favourite=False):
    entry = CatalogueEntry.objects.create(
        connection=site, drive_id=identity, name=identity, mime_type='image/jpeg', content_version='v1',
        state=CatalogueEntry.State.READY, prepared_key='e' * 16, prepared_settings=fingerprint(options()),
        prepared_bytes=size, last_shown_at=shown, favourite=favourite, content_changed_at=timezone.now())
    path = prepared_file(entry)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b'x' * size)
    return entry


def evicted(site, identity, shown=None, favourite=False):
    return CatalogueEntry.objects.create(connection=site, drive_id=identity, name=identity, mime_type='image/jpeg',
                                         content_version='v1', state=CatalogueEntry.State.EVICTED,
                                         last_shown_at=shown, favourite=favourite, content_changed_at=timezone.now())


def configure(**fields):
    policy = CachePolicy.current()
    for name, value in fields.items():
        setattr(policy, name, value)
    policy.full_clean()
    policy.save()
    return policy


def state(identity):
    return CatalogueEntry.objects.get(drive_id=identity).state


def full_cache(site, settings, tmp_path, count=10):
    """A full cache of photos that have all been shown, oldest first, each the size of a new copy."""
    now = timezone.now()
    size = copy_size(tmp_path)
    for number in range(count):
        ready(site, f'shown{number}', size=size, shown=now - timedelta(days=count - number))
    settings.PHOTOFRAME_CACHE_BYTES = count * size


def test_default_policy_is_rotate_all_with_the_approved_limits():
    policy = CachePolicy.current()
    assert (policy.rule, policy.daily_replacement_percent, policy.daily_download_bytes, policy.day_timezone,
            policy.new_uploads_first) == ('full', 10, 1_000_000_000, 'America/Chicago', True)
    assert CachePolicy.current().pk == policy.pk
    assert CachePolicy.objects.count() == 1


def test_the_download_day_starts_at_midnight_central():
    before = datetime(2026, 12, 7, 23, 59, tzinfo=CENTRAL)
    after = datetime(2026, 12, 8, 0, 1, tzinfo=CENTRAL)
    assert policy_day(before).isoformat() == '2026-12-07'
    assert policy_day(after).isoformat() == '2026-12-08'
    # 05:30 UTC is still the previous evening in Chicago.
    assert policy_day(datetime(2026, 12, 8, 5, 30, tzinfo=ZoneInfo('UTC'))).isoformat() == '2026-12-07'


def test_downloads_stop_at_the_daily_cap_and_resume_the_next_day(site):
    configure(daily_download_bytes=1000)
    size = len(jpeg())
    for number in range(3):
        pending(site, f'p{number}')
    drive = FakeDrive()
    today = datetime(2026, 12, 7, 12, tzinfo=CENTRAL)
    statuses = [prepare_next(drive, now=today).status for _ in range(4)]
    allowed = -(-1000 // size)
    assert statuses[:allowed] == ['prepared'] * allowed
    assert statuses[allowed] == 'download limit'
    assert DownloadDay.objects.get(day='2026-12-07').downloaded_bytes == allowed * size
    tomorrow = datetime(2026, 12, 8, 0, 5, tzinfo=CENTRAL)
    assert prepare_next(drive, now=tomorrow).status == 'prepared'


def test_a_known_size_over_the_remaining_allowance_waits(site):
    configure(daily_download_bytes=1000)
    pending(site, 'big', size=5000)
    drive = FakeDrive()
    assert prepare_next(drive).status == 'download limit'
    assert drive.downloads == []


def test_failed_downloads_still_count_against_the_cap(site):
    pending(site, 'flaky')
    now = timezone.now()
    outcome = prepare_next(FakeDrive(fail_after=400), now=now)
    assert outcome.status == 'retry'
    assert DownloadDay.objects.get(day=policy_day(now)).downloaded_bytes == 400


def test_new_uploads_are_prepared_first(site):
    finished = timezone.now() - timedelta(hours=1)
    CatalogueSync.objects.create(connection=site, inventory_completed_at=finished)
    pending(site, 'library', discovered=finished - timedelta(days=1))
    pending(site, 'upload', discovered=finished + timedelta(minutes=5))
    drive = FakeDrive()
    prepare_next(drive)
    assert drive.downloads == ['upload']


def test_new_uploads_first_can_be_turned_off(site):
    configure(new_uploads_first=False)
    finished = timezone.now() - timedelta(hours=1)
    CatalogueSync.objects.create(connection=site, inventory_completed_at=finished)
    pending(site, 'library', discovered=finished - timedelta(days=1))
    pending(site, 'upload', discovered=finished + timedelta(minutes=5))
    drive = FakeDrive()
    prepare_next(drive)
    assert drive.downloads == ['library']


def test_rotate_all_brings_back_evicted_photos_replacing_the_least_recently_shown(site, settings, tmp_path):
    full_cache(site, settings, tmp_path)
    evicted(site, 'returning')
    drive = FakeDrive()
    assert prepare_next(drive).status == 'prepared'
    assert drive.downloads == ['returning']
    assert state('returning') == CatalogueEntry.State.READY
    assert state('shown0') == CatalogueEntry.State.EVICTED
    assert DownloadDay.objects.get().replacements >= 1


def test_rotation_never_removes_a_photo_that_has_not_been_shown_yet(site, settings):
    ready(site, 'unseen', size=1000)
    settings.PHOTOFRAME_CACHE_BYTES = 1000
    evicted(site, 'returning')
    assert prepare_next(FakeDrive()).status == 'cache full'
    assert state('unseen') == CatalogueEntry.State.READY


def test_replacements_stop_at_the_daily_pace(site, settings, tmp_path):
    configure(daily_replacement_percent=10)
    full_cache(site, settings, tmp_path, count=10)
    for number in range(3):
        evicted(site, f'returning{number}')
    drive = FakeDrive()
    statuses = [prepare_next(drive).status for _ in range(3)]
    # 10% of ten ready photos is one replacement a day.
    assert statuses == ['prepared', 'replacement limit', 'replacement limit']
    assert drive.downloads == ['returning0']


def test_zero_percent_pace_never_replaces(site, settings, tmp_path):
    configure(daily_replacement_percent=0)
    full_cache(site, settings, tmp_path)
    evicted(site, 'returning')
    assert prepare_next(FakeDrive()).status == 'replacement limit'


def test_pace_does_not_limit_filling_free_space(site, settings):
    configure(daily_replacement_percent=0)
    for number in range(3):
        pending(site, f'p{number}')
    drive = FakeDrive()
    assert [prepare_next(drive).status for _ in range(3)] == ['prepared'] * 3


def test_gradual_only_adds_photos_never_prepared_before(site, settings, tmp_path):
    configure(rule='gradual')
    full_cache(site, settings, tmp_path)
    evicted(site, 'returning')
    drive = FakeDrive()
    assert prepare_next(drive).status == 'idle'
    pending(site, 'upload')
    assert prepare_next(drive).status == 'prepared'
    assert drive.downloads == ['upload']
    assert state('returning') == CatalogueEntry.State.EVICTED


def test_favourites_rule_prepares_only_favourites_and_replaces_others_first(site, settings, tmp_path):
    now, size = timezone.now(), copy_size(tmp_path)
    ready(site, 'kept favourite', size=size, shown=now - timedelta(days=9), favourite=True)
    ready(site, 'ordinary', size=size, shown=now - timedelta(days=1))
    settings.PHOTOFRAME_CACHE_BYTES = 2 * size
    pending(site, 'other')
    evicted(site, 'loved', favourite=True)
    configure(rule='favourites')
    drive = FakeDrive()
    assert prepare_next(drive).status == 'prepared'
    assert drive.downloads == ['loved']
    assert state('ordinary') == CatalogueEntry.State.EVICTED
    assert state('kept favourite') == CatalogueEntry.State.READY
    assert prepare_next(drive).status == 'idle'


def test_favourites_rule_plays_only_favourites(site, client):
    ready(site, 'ordinary')
    loved = ready(site, 'loved', favourite=True)
    configure(rule='favourites')
    urls = [photo['url'] for photo in client.get('/playlist/').json()['photos']]
    assert urls == [f'/prepared/{loved.id}/{loved.prepared_key}/']


def test_favourites_rule_needs_at_least_one_favourite(site):
    pending(site, 'ordinary')
    with pytest.raises(ValidationError, match='favourite'):
        configure(rule='favourites')


@pytest.mark.parametrize('fields', [{'daily_replacement_percent': 101}, {'day_timezone': 'Mars/Olympus'},
                                    {'daily_download_bytes': -1}])
def test_invalid_settings_are_rejected(fields):
    with pytest.raises(ValidationError):
        configure(**fields)


def test_waiting_on_a_limit_does_not_download_again(site, settings, tmp_path):
    configure(daily_replacement_percent=0)
    full_cache(site, settings, tmp_path)
    evicted(site, 'returning')
    drive = FakeDrive()
    for _ in range(5):
        prepare_next(drive)
    assert drive.downloads == []


def test_switching_rules_takes_effect_on_the_next_job(site, settings, tmp_path):
    full_cache(site, settings, tmp_path)
    evicted(site, 'returning')
    configure(rule='gradual')
    drive = FakeDrive()
    assert prepare_next(drive).status == 'idle'
    configure(rule='full')
    assert prepare_next(drive).status == 'prepared'


def test_policy_is_editable_in_admin(admin_client):
    response = admin_client.get('/admin/sites/cachepolicy/')
    assert response.status_code == 302
    page = admin_client.get(response['Location'])
    assert page.status_code == 200
    assert b'Daily download' in page.content
