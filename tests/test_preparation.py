# ABOUTME: Tests one-at-a-time preparation of display-sized photos from the Drive catalogue.
# ABOUTME: Uses real images decoded by Pillow, the fake Drive over HTTP, real files and SQLite.
import io
from datetime import timedelta
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone
from PIL import Image

from sites.catalogue import synchronize_catalogue
from sites.models import CatalogueEntry, GoogleDriveConfig, SiteConnection
from sites.preparation import cleanup, prepare_next, preparation_lock, prepared_file
from sites.services import GoogleDriveService
from tests.fake_drive import FakeDrive, serve

pytestmark = pytest.mark.django_db

RED, BLUE = (220, 20, 20), (20, 20, 220)


def picture(width, height, color=RED, kind='JPEG', orientation=None, alpha=False):
    image = Image.new('RGBA' if alpha else 'RGB', (width, height), color + ((128,) if alpha else ()))
    buffer = io.BytesIO()
    options = {}
    if orientation:
        exif = Image.Exif()
        exif[0x0112] = orientation
        options['exif'] = exif
    image.save(buffer, kind, **options)
    return buffer.getvalue()


@pytest.fixture
def drive(settings):
    settings.PHOTOFRAME_DISPLAY_SIZE = (64, 48)
    settings.PHOTOFRAME_FIT_MODE = 'fit'
    settings.PHOTOFRAME_JPEG_QUALITY = 90
    settings.PHOTOFRAME_CACHE_BYTES = 10_000_000
    settings.PHOTOFRAME_RESERVE_BYTES = 0
    settings.PHOTOFRAME_DOWNLOAD_CHUNK_BYTES = 1024
    fake = FakeDrive()
    client, stop = serve(fake)
    service = GoogleDriveService.__new__(GoogleDriveService)
    service.service = client
    yield fake, service
    stop()


def connect(fake, service, active=True):
    connection = SiteConnection.objects.create(name='Family', site_type='google_drive', is_active=active)
    GoogleDriveConfig.objects.create(site_connection=connection, folder_id='root-folder')
    return connection


def catalogue(connection, service):
    synchronize_catalogue(connection, service)


def entry(identity):
    return CatalogueEntry.objects.get(drive_id=identity)


def output(identity):
    path = prepared_file(entry(identity))
    with Image.open(path) as image:
        return image.format, image.size, image.convert('RGB')


def close(pixel, color, tolerance=40):
    return all(abs(a - b) <= tolerance for a, b in zip(pixel, color))


def test_fit_pads_without_distortion_and_publishes_once(drive, settings):
    fake, service = drive
    fake.image('wide', 'wide.jpg', 'root-folder', content=picture(400, 200))
    connection = connect(fake, service)
    catalogue(connection, service)

    outcome = prepare_next(lambda configuration: service)

    assert outcome.status == 'prepared'
    prepared = entry('wide')
    assert prepared.state == CatalogueEntry.State.READY
    form, size, image = output('wide')
    assert (form, size) == ('JPEG', (64, 48))
    assert close(image.getpixel((32, 2)), (0, 0, 0))
    assert close(image.getpixel((32, 24)), RED)
    path = prepared_file(prepared)
    assert path.parent.parent == settings.DATA_DIR / 'prepared'
    assert prepared.prepared_bytes == path.stat().st_size
    assert path.stat().st_mode & 0o777 == 0o600
    assert list((settings.DATA_DIR / 'preparing').iterdir()) == []
    assert prepare_next(lambda configuration: service).status == 'idle'
    assert fake.downloads == 1


def test_crop_fills_the_screen(drive, settings):
    settings.PHOTOFRAME_FIT_MODE = 'crop'
    fake, service = drive
    fake.image('tall', 'tall.jpg', 'root-folder', content=picture(200, 400))
    catalogue(connect(fake, service), service)
    prepare_next(lambda configuration: service)
    _, size, image = output('tall')
    assert size == (64, 48)
    for corner in [(1, 1), (62, 1), (1, 46), (62, 46)]:
        assert close(image.getpixel(corner), RED)


@pytest.mark.parametrize('orientation', [6, 8])
def test_exif_rotation_is_applied(drive, orientation):
    fake, service = drive
    fake.image('rotated', 'rotated.jpg', 'root-folder', content=picture(400, 200, orientation=orientation))
    catalogue(connect(fake, service), service)
    prepare_next(lambda configuration: service)
    _, size, image = output('rotated')
    # Displayed portrait: 24 pixels wide inside a 64x48 screen, so the sides are padding.
    assert size == (64, 48)
    assert close(image.getpixel((2, 24)), (0, 0, 0))
    assert close(image.getpixel((32, 24)), RED)


@pytest.mark.parametrize('kind, mime', [('PNG', 'image/png'), ('WEBP', 'image/webp'), ('GIF', 'image/gif')])
def test_other_formats_become_jpeg(drive, kind, mime):
    fake, service = drive
    fake.image('other', 'other', 'root-folder', mime=mime, content=picture(128, 96, kind=kind, alpha=kind == 'PNG'))
    catalogue(connect(fake, service), service)
    assert prepare_next(lambda configuration: service).status == 'prepared'
    form, size, _ = output('other')
    assert (form, size) == ('JPEG', (64, 48))


def test_rename_and_replay_do_not_reprocess(drive):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    connection = connect(fake, service)
    catalogue(connection, service)
    prepare_next(lambda configuration: service)
    fake.rename('photo', 'renamed.jpg')
    catalogue(connection, service)
    catalogue(connection, service)
    assert prepare_next(lambda configuration: service).status == 'idle'
    assert fake.downloads == 1


def test_content_change_keeps_the_old_copy_until_the_new_one_is_ready(drive):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96, RED))
    connection = connect(fake, service)
    catalogue(connection, service)
    prepare_next(lambda configuration: service)
    old = prepared_file(entry('photo'))
    fake.replace_content('photo', content=picture(128, 96, BLUE))
    catalogue(connection, service)
    assert entry('photo').state == CatalogueEntry.State.PENDING
    assert prepared_file(entry('photo')) == old and old.exists()
    prepare_next(lambda configuration: service)
    new = prepared_file(entry('photo'))
    assert new != old and not old.exists()
    assert close(output('photo')[2].getpixel((32, 24)), BLUE)


def test_settings_change_prepares_again(drive, settings):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    catalogue(connect(fake, service), service)
    prepare_next(lambda configuration: service)
    first = prepared_file(entry('photo'))
    settings.PHOTOFRAME_FIT_MODE = 'crop'
    assert prepare_next(lambda configuration: service).status == 'prepared'
    assert prepared_file(entry('photo')) != first
    assert not first.exists()
    assert fake.downloads == 2


class ChangingService(GoogleDriveService):
    """A real Drive client whose source changes in the catalogue while it downloads."""

    def stream_file(self, file_id, destination, limit, chunk):
        super().stream_file(file_id, destination, limit, chunk)
        CatalogueEntry.objects.filter(drive_id=file_id).update(content_version='newer', state='pending')


def test_obsolete_job_does_not_publish(drive, settings):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    catalogue(connect(fake, service), service)
    changing = ChangingService.__new__(ChangingService)
    changing.service = service.service
    assert prepare_next(lambda configuration: changing).status == 'stale'
    current = entry('photo')
    assert current.state == CatalogueEntry.State.PENDING and current.prepared_key == ''
    assert list((settings.DATA_DIR / 'prepared').rglob('*.jpg')) == []


def test_unreadable_file_fails_permanently_until_it_changes(drive):
    fake, service = drive
    fake.image('broken', 'broken.jpg', 'root-folder', content=b'not an image at all')
    connection = connect(fake, service)
    catalogue(connection, service)
    outcome = prepare_next(lambda configuration: service)
    assert outcome.status == 'failed'
    broken = entry('broken')
    assert (broken.state, broken.error) == (CatalogueEntry.State.FAILED, 'Not a readable image')
    assert prepare_next(lambda configuration: service).status == 'idle'
    fake.replace_content('broken', content=picture(128, 96))
    catalogue(connection, service)
    assert (entry('broken').state, entry('broken').error) == (CatalogueEntry.State.PENDING, '')
    assert prepare_next(lambda configuration: service).status == 'prepared'


def test_failed_replacement_keeps_the_previous_good_copy(drive):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    connection = connect(fake, service)
    catalogue(connection, service)
    prepare_next(lambda configuration: service)
    good = prepared_file(entry('photo'))
    fake.replace_content('photo', content=b'corrupt')
    catalogue(connection, service)
    assert prepare_next(lambda configuration: service).status == 'failed'
    assert prepared_file(entry('photo')) == good and good.exists()


def test_oversized_source_is_rejected_before_download(drive, settings):
    settings.PHOTOFRAME_MAX_SOURCE_BYTES = 1000
    fake, service = drive
    fake.image('huge', 'huge.jpg', 'root-folder', content=picture(128, 96) + b'\0' * 2000)
    catalogue(connect(fake, service), service)
    assert prepare_next(lambda configuration: service).status == 'failed'
    assert entry('huge').error == 'Photo is larger than the 0.001 MB limit'
    assert fake.downloads == 0


def test_transfer_stops_when_actual_size_exceeds_the_limit(drive, settings):
    settings.PHOTOFRAME_MAX_SOURCE_BYTES = 3000
    fake, service = drive
    fake.image('liar', 'liar.jpg', 'root-folder', content=b'\xff' * 50_000)
    fake.files['liar']['size'] = '10'
    catalogue(connect(fake, service), service)
    assert prepare_next(lambda configuration: service).status == 'failed'
    assert entry('liar').error == 'Photo is larger than the 0.003 MB limit'
    assert fake.media_bytes <= 3000 + 1024
    assert list((settings.DATA_DIR / 'preparing').iterdir()) == []


def test_too_many_pixels_is_rejected(drive, settings):
    settings.PHOTOFRAME_MAX_SOURCE_PIXELS = 10_000
    fake, service = drive
    fake.image('big', 'big.png', 'root-folder', mime='image/png', content=picture(200, 100, kind='PNG'))
    catalogue(connect(fake, service), service)
    assert prepare_next(lambda configuration: service).status == 'failed'
    assert entry('big').error == 'Photo has more than 0.01 megapixels'


def test_network_failure_is_retried_later(drive):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    catalogue(connect(fake, service), service)
    fake.fail_media = 500
    now = timezone.now()
    assert prepare_next(lambda configuration: service, now=now).status == 'retry'
    waiting = entry('photo')
    assert (waiting.state, waiting.attempts, waiting.error) == (CatalogueEntry.State.PENDING, 1,
                                                               'Drive request failed with HTTP 500')
    assert waiting.retry_after == now + timedelta(seconds=60)
    fake.fail_media = None
    assert prepare_next(lambda configuration: service, now=now).status == 'idle'
    assert prepare_next(lambda configuration: service, now=waiting.retry_after).status == 'prepared'
    assert (entry('photo').attempts, entry('photo').error, entry('photo').retry_after) == (0, '', None)


def test_cache_budget_defers_admission(drive, settings):
    fake, service = drive
    fake.image('first', 'first.jpg', 'root-folder', content=picture(128, 96))
    fake.image('second', 'second.jpg', 'root-folder', content=picture(128, 96, BLUE))
    catalogue(connect(fake, service), service)
    prepare_next(lambda configuration: service)
    settings.PHOTOFRAME_CACHE_BYTES = entry('first').prepared_bytes + 10
    assert prepare_next(lambda configuration: service).status == 'cache full'
    assert entry('second').state == CatalogueEntry.State.PENDING
    assert fake.downloads == 1


def test_free_space_reserve_defers_admission(drive, settings):
    settings.PHOTOFRAME_RESERVE_BYTES = 10 ** 18
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    catalogue(connect(fake, service), service)
    assert prepare_next(lambda configuration: service).status == 'low disk'
    assert fake.downloads == 0


def test_cleanup_removes_interrupted_work_and_orphans_only(drive, settings):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    catalogue(connect(fake, service), service)
    prepare_next(lambda configuration: service)
    kept = prepared_file(entry('photo'))
    (settings.DATA_DIR / 'preparing' / 'source').write_bytes(b'partial')
    orphan = kept.with_name('orphan-0000.jpg')
    orphan.write_bytes(b'left by a crash after publishing')
    cleanup()
    assert kept.exists() and not orphan.exists()
    assert list((settings.DATA_DIR / 'preparing').iterdir()) == []


def test_only_one_job_runs_at_a_time(drive):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    catalogue(connect(fake, service), service)
    with preparation_lock() as acquired:
        assert acquired
        assert prepare_next(lambda configuration: service).status == 'busy'
    assert fake.downloads == 0


def test_inactive_connections_are_skipped(drive):
    fake, service = drive
    fake.image('photo', 'photo.jpg', 'root-folder', content=picture(128, 96))
    connection = connect(fake, service)
    catalogue(connection, service)
    connection.is_active = False
    connection.save()
    assert prepare_next(lambda configuration: service).status == 'idle'


def run(*args):
    output, errors = StringIO(), StringIO()
    try:
        call_command('prepare_images', *args, stdout=output, stderr=errors)
        failure = None
    except CommandError as error:
        failure = str(error)
    return output.getvalue(), errors.getvalue(), failure


def test_command_reports_work_and_rejects_bad_interval(settings):
    output, _, failure = run('--once')
    assert (output, failure) == ('Nothing to prepare\n', None)
    assert run('--interval', '0')[2] == 'Interval must be positive'
    output, _, failure = run('--iterations', '1', '--interval', '0.01')
    assert output.splitlines()[0] == 'Preparing photos one at a time'


def test_command_names_the_photo_that_failed(drive):
    fake, service = drive
    fake.image('broken', 'broken.jpg', 'root-folder', content=b'nope')
    connection = connect(fake, service)
    catalogue(connection, service)
    output, errors, failure = run('--once')
    assert 'Family: broken.jpg: Credentials file not found' in errors
    assert failure == 'Photo preparation failed'


def test_loop_reports_idle_once(settings):
    output, _, failure = run('--iterations', '3', '--interval', '0.01')
    assert output == 'Preparing photos one at a time\nNothing to prepare\n'
    assert failure is None
