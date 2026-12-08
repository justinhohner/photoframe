# ABOUTME: Tests the admin cache policy page, its status panel and marking favourites in the photo library.
# ABOUTME: Uses real admin requests, SQLite rows and prepared files; rendering must never download or prepare.
from datetime import timedelta

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from sites.management.commands.poll_drive import current_interval
from sites.models import CachePolicy, CatalogueEntry, CatalogueSync, DownloadDay, GoogleDriveConfig, SiteConnection
from sites.polling import poll
from sites.preparation import evict, options, prepared_file
from sites.status import cache_status

pytestmark = pytest.mark.django_db
POLICY = '/admin/sites/cachepolicy/1/change/'
LIBRARY = '/admin/sites/catalogueentry/'


@pytest.fixture
def site(settings):
    settings.PHOTOFRAME_CACHE_BYTES = 2_000_000_000
    settings.PHOTOFRAME_RESERVE_BYTES = 0
    connection = SiteConnection.objects.create(name='Family', site_type='google_drive')
    GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root')
    return connection


def entry(site, identity, prepared=0, favourite=False, state=None, shown=None, size=None):
    row = CatalogueEntry.objects.create(
        connection=site, drive_id=identity, name=f'{identity}.jpg', mime_type='image/jpeg', content_version='v1',
        favourite=favourite, size=size, last_shown_at=shown, content_changed_at=timezone.now(),
        state=state or (CatalogueEntry.State.READY if prepared else CatalogueEntry.State.PENDING))
    if prepared:
        row.prepared_key, row.prepared_bytes = 'f' * 16, prepared
        row.prepared_settings = 'v1-1024x768-fit-q85'
        row.save()
        path = prepared_file(row)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x' * prepared)
    return row


def form_data(**changes):
    data = {'rule': 'full', 'new_uploads_first': 'on', 'daily_replacement_percent': '10',
            'daily_download_bytes': '1000', 'day_timezone': 'America/Chicago', 'cache_bytes': '',
            'reserve_bytes': '', 'display_width': '', 'display_height': '', 'fit_mode': '',
            'sync_interval_seconds': ''}
    data.update(changes)
    return {name: value for name, value in data.items() if value is not None}


def test_admin_pages_need_staff(client, site):
    photo = entry(site, 'photo', prepared=10)
    User.objects.create_user('visitor', password='visitor-test-pass')
    urls = [POLICY, LIBRARY, f'{LIBRARY}{photo.pk}/copy/{photo.prepared_key}/']
    for url in urls:
        assert client.get(url).status_code == 302
    client.login(username='visitor', password='visitor-test-pass')
    for url in urls:
        response = client.get(url)
        assert response.status_code == 302 and '/admin/login/' in response['Location']


def test_saving_the_policy_needs_a_csrf_token(admin_user):
    client = Client(enforce_csrf_checks=True)
    client.force_login(admin_user)
    assert client.post(POLICY, form_data()).status_code == 403


def test_policy_page_shows_an_empty_partial_catalogue_without_side_effects(admin_client, site, settings):
    response = admin_client.get(POLICY)
    page = response.content.decode()
    assert response.status_code == 200
    assert '0 photos using 0' in page
    assert 'estimate, no copies yet' in page
    assert 'scan not finished' in page
    assert 'Never synchronized' in page
    assert 'Blank uses the installation default: 2000 MB' in page
    assert 'downloads photos again after they were removed' in page
    assert not DownloadDay.objects.exists()
    assert not (settings.DATA_DIR / 'preparing').exists()


def test_status_separates_actual_copies_from_estimates_and_remote_originals(site):
    for number in range(4):
        entry(site, f'ready{number}', prepared=200_000)
    for number in range(3):
        entry(site, f'waiting{number}', size=5_000_000)
    entry(site, 'broken', state=CatalogueEntry.State.FAILED)
    entry(site, 'gone', state=CatalogueEntry.State.EVICTED)
    CatalogueSync.objects.create(connection=site, inventory_completed_at=timezone.now(), last_success_at=timezone.now())
    status = cache_status()
    assert status['cache'] == {'used': 800_000, 'budget': 2_000_000_000, 'ready': 4, 'average': 200_000,
                               'average_observed': True}
    assert (status['queue']['waiting'], status['queue']['estimated_bytes']) == (3, 600_000)
    assert (status['queue']['failed'], status['queue']['evicted']) == (1, 1)
    catalogue = status['catalogue']
    assert (catalogue['known'], catalogue['remote_bytes'], catalogue['sizes_known'], catalogue['complete']) == \
        (9, 15_000_000, 3, True)
    assert catalogue['metadata_bytes'] is None or catalogue['metadata_bytes'] > 0
    assert status['disk']['free'] > 0


def test_queue_estimate_recalibrates_from_observed_copies(site):
    entry(site, 'waiting')
    assert cache_status()['queue']['estimated_bytes'] == 300_000
    entry(site, 'small', prepared=50_000)
    assert cache_status()['queue']['estimated_bytes'] == 50_000


def test_status_shows_a_sanitized_sync_failure(admin_client, site):
    CatalogueSync.objects.create(connection=site, failure_count=2, last_error='Google sign-in was revoked',
                                 retry_after=timezone.now() + timedelta(minutes=5))
    assert 'Failing: Google sign-in was revoked' in admin_client.get(POLICY).content.decode()


def test_saving_megabytes_stores_bytes_and_overrides_the_defaults(admin_client, site):
    response = admin_client.post(POLICY, form_data(cache_bytes='500', reserve_bytes='800', display_width='800',
                                                   display_height='480', fit_mode='crop', sync_interval_seconds='120',
                                                   daily_download_bytes='250'))
    assert response.status_code == 302
    policy = CachePolicy.current()
    assert (policy.cache_bytes, policy.reserve_bytes, policy.daily_download_bytes) == \
        (500_000_000, 800_000_000, 250_000_000)
    current = options()
    assert (current['size'], current['mode'], current['cache_bytes']) == ((800, 480), 'crop', 500_000_000)
    assert current_interval(60) == 120
    assert 'value="500"' in admin_client.get(POLICY).content.decode()


def test_blank_overrides_use_the_installation_settings(site, settings):
    settings.PHOTOFRAME_DISPLAY_SIZE = (1280, 800)
    assert options()['size'] == (1280, 800)
    assert current_interval(60) == 60


@pytest.mark.parametrize('changes, message', [
    ({'cache_bytes': '10'}, 'greater than or equal to 50'),
    ({'reserve_bytes': '100'}, 'greater than or equal to 500'),
    ({'display_width': '800'}, 'Set both screen width and height'),
    ({'display_width': '5000', 'display_height': '480'}, 'less than or equal to 3840'),
    ({'sync_interval_seconds': '5'}, 'greater than or equal to 15'),
    ({'daily_replacement_percent': '150'}, 'less than or equal to 100'),
    ({'day_timezone': 'Nowhere/City'}, 'Unknown time zone'),
    ({'rule': 'favourites'}, 'Mark at least one favourite'),
])
def test_invalid_settings_are_refused(admin_client, site, changes, message):
    response = admin_client.post(POLICY, form_data(**changes))
    assert response.status_code == 200
    assert message in response.content.decode()
    assert CachePolicy.current().cache_bytes is None


def test_shrinking_the_budget_evicts_later_never_while_saving(admin_client, site):
    old = entry(site, 'old', prepared=60_000_000, shown=timezone.now() - timedelta(days=2))
    entry(site, 'new', prepared=60_000_000, shown=timezone.now())
    assert admin_client.post(POLICY, form_data(cache_bytes='100')).status_code == 302
    assert prepared_file(old).exists()
    assert evict() == 1
    assert not prepared_file(old).exists()


def test_poll_reads_the_interval_before_every_wait():
    waits = []

    class Stop:
        def is_set(self):
            return False

        def wait(self, seconds):
            waits.append(seconds)
    intervals = iter([30, 90])
    poll(lambda configuration: None, lambda: next(intervals), iterations=3, stop=Stop())
    assert waits == [30, 90]


def test_library_lists_photos_with_previews_that_do_not_count_as_shown(admin_client, site):
    photo = entry(site, 'cached', prepared=10)
    entry(site, 'waiting')
    page = admin_client.get(LIBRARY).content.decode()
    assert 'cached.jpg' in page and 'waiting.jpg' in page and 'Not on the frame' in page
    copy = f'{LIBRARY}{photo.pk}/copy/{photo.prepared_key}/'
    assert copy in page
    response = admin_client.get(copy)
    assert response.status_code == 200
    assert b''.join(response.streaming_content) == b'x' * 10
    photo.refresh_from_db()
    assert (photo.last_shown_at, photo.protected_until) == (None, None)
    assert admin_client.get(f'{LIBRARY}{photo.pk}/copy/{"0" * 16}/').status_code == 404


def changelist_post(client, rows, **extra):
    data = {'form-TOTAL_FORMS': str(len(rows)), 'form-INITIAL_FORMS': str(len(rows)), 'form-MIN_NUM_FORMS': '0',
            'form-MAX_NUM_FORMS': '1000', '_save': 'Save'}
    for index, (row, favourite) in enumerate(rows):
        data[f'form-{index}-id'] = str(row.pk)
        if favourite:
            data[f'form-{index}-favourite'] = 'on'
    data.update(extra)
    return client.post(LIBRARY, data)


def test_marking_favourites_from_the_list_unlocks_favourites_only(admin_client, site):
    first, second = entry(site, 'first'), entry(site, 'second')
    assert changelist_post(admin_client, [(first, True), (second, False)]).status_code == 302
    assert list(CatalogueEntry.objects.filter(favourite=True)) == [first]
    assert admin_client.post(POLICY, form_data(rule='favourites')).status_code == 302
    assert CachePolicy.current().rule == 'favourites'


def test_the_last_favourite_stays_while_favourites_only_is_on(admin_client, site):
    first, second = entry(site, 'first', favourite=True), entry(site, 'second', favourite=True)
    policy = CachePolicy.current()
    policy.rule = 'favourites'
    policy.save()
    response = changelist_post(admin_client, [(first, False), (second, False)])
    assert response.status_code == 200
    assert 'at least one favourite must stay marked' in response.content.decode()
    response = admin_client.post(LIBRARY, {'action': 'unmark_favourite', '_selected_action': [first.pk, second.pk]},
                                 follow=True)
    assert 'at least one favourite must stay marked' in response.content.decode()
    assert CatalogueEntry.objects.filter(favourite=True).count() == 2
    response = admin_client.post(f'{LIBRARY}{first.pk}/change/', {})
    assert response.status_code == 302
    response = admin_client.post(f'{LIBRARY}{second.pk}/change/', {})
    assert 'at least one favourite must stay marked' in response.content.decode()


def test_bulk_actions_mark_and_unmark_favourites(admin_client, site):
    rows = [entry(site, f'p{number}') for number in range(3)]
    admin_client.post(LIBRARY, {'action': 'mark_favourite', '_selected_action': [row.pk for row in rows]})
    assert CatalogueEntry.objects.filter(favourite=True).count() == 3
    admin_client.post(LIBRARY, {'action': 'unmark_favourite', '_selected_action': [rows[0].pk]})
    assert CatalogueEntry.objects.filter(favourite=True).count() == 2


def test_library_cannot_add_or_delete_photos(admin_client, site):
    photo = entry(site, 'photo')
    assert admin_client.get(f'{LIBRARY}add/').status_code == 403
    assert admin_client.get(f'{LIBRARY}{photo.pk}/delete/').status_code == 403
    assert admin_client.get('/admin/sites/cachepolicy/1/delete/').status_code == 403
