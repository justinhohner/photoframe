# ABOUTME: Tests scheduled Drive change polling: status, backoff, cursor recovery and overlap protection.
# ABOUTME: Uses the stateful Drive served over real HTTP, real SQLite and real lock files.
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from google.auth.exceptions import RefreshError

from sites.models import CatalogueEntry, CatalogueSync, GoogleDriveConfig, SiteConnection
from sites.polling import poll, poll_once, synchronization_lock
from sites.services import GoogleDriveService
from tests.fake_drive import FakeDrive, serve

pytestmark = pytest.mark.django_db


class Drive:
    """A fake Drive plus a factory that can be pointed at a fresh server or made unreachable."""

    def __init__(self):
        self.fake = FakeDrive()
        self.stops = []
        self.start()

    def start(self):
        client, stop = serve(self.fake)
        self.stops.append(stop)
        self.service = GoogleDriveService.__new__(GoogleDriveService)
        self.service.service = client

    def stop(self):
        self.stops.pop()()

    def factory(self, configuration):
        return self.service


@pytest.fixture
def drive():
    drive = Drive()
    yield drive
    while drive.stops:
        drive.stop()


def connect(name='Family', folder='root-folder'):
    connection = SiteConnection.objects.create(name=name, site_type='google_drive')
    return GoogleDriveConfig.objects.create(site_connection=connection, folder_id=folder)


def state(config):
    return CatalogueSync.objects.get(connection=config.site_connection)


def available(config):
    return set(CatalogueEntry.objects.filter(connection=config.site_connection, available=True)
               .values_list('drive_id', flat=True))


def test_poll_picks_up_changes_and_records_last_success(drive):
    config = connect()
    drive.fake.image('first', 'first.jpg', 'root-folder')
    now = timezone.now()
    assert poll_once(drive.factory, now=now) == {'Family': 'synchronized'}
    drive.fake.image('second', 'second.jpg', 'root-folder')
    later = now + timedelta(minutes=1)
    poll_once(drive.factory, now=later)
    assert available(config) == {'first', 'second'}
    sync = state(config)
    assert sync.last_success_at == later
    assert (sync.failure_count, sync.retry_after, sync.last_error) == (0, None, '')


def test_repeated_unchanged_polls_only_read_the_changes_feed(drive):
    connect()
    drive.fake.image('first', 'first.jpg', 'root-folder')
    poll_once(drive.factory)
    before = len(drive.fake.requests)
    for _ in range(3):
        poll_once(drive.factory)
    requests = drive.fake.requests[before:]
    assert len(requests) == 3
    assert all(path.endswith('/changes') for path, _ in requests)
    assert drive.fake.downloads == 0


def test_failure_mid_feed_keeps_the_saved_cursor_and_replays_idempotently(drive, settings):
    settings.PHOTOFRAME_DRIVE_PAGE_SIZE = 10
    config = connect()
    now = timezone.now()
    poll_once(drive.factory, now=now)
    start = state(config).change_token
    for number in range(25):
        drive.fake.image(f'photo{number:02}', f'photo {number}.jpg', 'root-folder')
    changes = sum(1 for path, _ in drive.fake.requests if path.endswith('/changes'))
    drive.fake.fail_changes_at = changes + 2
    assert poll_once(drive.factory, now=now) == {'Family': 'failed'}
    sync = state(config)
    assert sync.change_token == str(int(start) + 10)
    assert len(available(config)) == 10
    assert sync.last_error == 'Drive request failed with HTTP 500'
    poll_once(drive.factory, now=sync.retry_after)
    assert available(config) == {f'photo{number:02}' for number in range(25)}
    assert CatalogueEntry.objects.count() == 25
    assert state(config).failure_count == 0


def test_network_failure_backs_off_exponentially_and_recovers(drive, settings):
    settings.PHOTOFRAME_DRIVE_RETRY_SECONDS = 30
    settings.PHOTOFRAME_DRIVE_RETRY_LIMIT_SECONDS = 100
    config = connect()
    drive.stop()
    now = timezone.now()
    assert poll_once(drive.factory, now=now) == {'Family': 'failed'}
    sync = state(config)
    assert sync.last_error == 'Drive is unreachable; check the network connection'
    assert sync.retry_after == now + timedelta(seconds=30)
    assert poll_once(drive.factory, now=now + timedelta(seconds=29)) == {'Family': 'waiting'}
    assert state(config).failure_count == 1
    poll_once(drive.factory, now=now + timedelta(seconds=30))
    assert state(config).retry_after == now + timedelta(seconds=90)
    poll_once(drive.factory, now=now + timedelta(seconds=90))
    assert state(config).retry_after == now + timedelta(seconds=190)
    assert state(config).failure_count == 3
    drive.start()
    drive.fake.image('first', 'first.jpg', 'root-folder')
    assert poll_once(drive.factory, now=now + timedelta(seconds=190)) == {'Family': 'synchronized'}
    sync = state(config)
    assert (sync.failure_count, sync.retry_after, sync.last_error) == (0, None, '')
    assert sync.last_failure_at == now + timedelta(seconds=90)
    assert available(config) == {'first'}


def test_revoked_sign_in_is_reported_as_an_action(drive):
    config = connect()

    def revoked(configuration):
        raise RefreshError('invalid_grant: Token has been expired or revoked.', {'error': 'invalid_grant'})
    poll_once(revoked)
    assert state(config).last_error == 'Drive sign-in expired or was revoked; authenticate this connection again'


def test_lost_folder_access_is_reported_without_remote_details(drive):
    config = connect()
    drive.fake.missing_folders.add('root-folder')
    poll_once(drive.factory)
    assert state(config).last_error == 'Drive folder is missing or no longer shared (HTTP 404)'


def test_invalid_cursor_reconciles_with_a_fresh_inventory(drive):
    config = connect()
    drive.fake.image('kept', 'kept.jpg', 'root-folder')
    drive.fake.image('gone', 'gone.jpg', 'root-folder')
    poll_once(drive.factory)
    # The file disappears without a change the old cursor could replay, then that cursor expires.
    del drive.fake.files['gone']
    drive.fake.image('new', 'new.jpg', 'root-folder')
    drive.fake.reject_tokens_below = len(drive.fake.log)
    assert poll_once(drive.factory) == {'Family': 'synchronized'}
    assert available(config) == {'kept', 'new'}
    assert int(state(config).change_token) >= drive.fake.reject_tokens_below


def test_overlapping_runs_are_refused(drive):
    connect()
    with synchronization_lock() as acquired:
        assert acquired
        assert poll_once(drive.factory) is None
    assert drive.fake.requests == []
    assert poll_once(drive.factory) == {'Family': 'synchronized'}


def test_each_connection_backs_off_independently(drive):
    family, work = connect('Family'), connect('Work', folder='work-folder')
    drive.fake.missing_folders.add('work-folder')
    now = timezone.now()
    assert poll_once(drive.factory, now=now) == {'Family': 'synchronized', 'Work': 'failed'}
    assert poll_once(drive.factory, now=now) == {'Family': 'synchronized', 'Work': 'waiting'}
    assert state(family).failure_count == 0


def test_loop_polls_at_the_interval_for_the_requested_iterations(drive):
    connect()
    poll(drive.factory, interval=0.01, iterations=3)
    assert sum(1 for path, _ in drive.fake.requests if path.endswith('/changes')) == 3


def run(*args):
    output, errors = StringIO(), StringIO()
    try:
        call_command('poll_drive', *args, stdout=output, stderr=errors)
        failure = None
    except CommandError as error:
        failure = str(error)
    return output.getvalue(), errors.getvalue(), failure


def test_command_once_fails_visibly(settings):
    connect()
    output, errors, failure = run('--once')
    assert 'Family: Credentials file not found' in errors
    assert failure == 'Drive polling failed for 1 connection(s)'


def test_command_reports_the_interval(settings):
    settings.PHOTOFRAME_DRIVE_POLL_INTERVAL = 45
    output, _, failure = run('--iterations', '1')
    assert output.splitlines()[0] == 'Polling Drive every 45 seconds'
    assert failure is None


@pytest.mark.parametrize('value', ['0', '-5'])
def test_command_rejects_nonpositive_interval(value):
    _, _, failure = run('--interval', value)
    assert failure == 'Interval must be positive'


def test_command_skips_while_another_run_holds_the_lock(settings):
    connect()
    with synchronization_lock():
        output, _, failure = run('--once')
        assert failure is None
        assert output == 'Another Drive synchronization is running\n'
        with pytest.raises(CommandError, match='Another Drive synchronization is running'):
            call_command('synchronize_catalogue', stdout=StringIO(), stderr=StringIO())


def test_admin_shows_sync_status(admin_client, drive):
    config = connect()
    response = admin_client.get('/admin/sites/googledriveconfig/')
    assert 'Never synchronized' in response.content.decode()
    drive.fake.missing_folders.add('root-folder')
    poll_once(drive.factory)
    html = admin_client.get('/admin/sites/googledriveconfig/').content.decode()
    assert 'Failing: Drive folder is missing or no longer shared (HTTP 404)' in html
    drive.fake.missing_folders.clear()
    poll_once(drive.factory, now=state(config).retry_after)
    html = admin_client.get('/admin/sites/googledriveconfig/').content.decode()
    assert 'Synchronized' in html and 'Failing' not in html
