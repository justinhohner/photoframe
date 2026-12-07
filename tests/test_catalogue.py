# ABOUTME: Tests the SQLite Drive catalogue against a stateful Drive served over HTTP.
# ABOUTME: Covers pagination, identity, folder moves, restart recovery and zero downloads.
import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from sites.catalogue import catalogue_statistics, synchronize_catalogue
from sites.models import CatalogueEntry, CatalogueSync, GoogleDriveConfig, SiteConnection
from sites.services import GoogleDriveService
from tests.fake_drive import FakeDrive, serve

pytestmark = pytest.mark.django_db


@pytest.fixture
def drive():
    fake = FakeDrive()
    client, stop = serve(fake)
    service = GoogleDriveService.__new__(GoogleDriveService)
    service.service = client
    yield fake, service
    stop()


@pytest.fixture
def page_size(settings):
    settings.PHOTOFRAME_DRIVE_PAGE_SIZE = 10
    return 10


def connect(folder='root-folder', name='Family', subfolders=True):
    connection = SiteConnection.objects.create(name=name, site_type='google_drive')
    GoogleDriveConfig.objects.create(site_connection=connection, folder_id=folder, include_subfolders=subfolders)
    return connection


def entries(connection, **filters):
    return {e.drive_id: e for e in CatalogueEntry.objects.filter(connection=connection, **filters)}


def test_inventory_paginates_and_records_metadata_without_downloads(drive, page_size):
    fake, service = drive
    fake.folder('nested', 'Nested', 'root-folder')
    for number in range(25):
        fake.image(f'photo{number:02}', f'photo {number}.jpg', 'root-folder', size=1000 + number)
    fake.image('deep', 'deep.webp', 'nested', mime='image/webp', width=3000, height=4000, rotation=90)
    fake.image('other-folder', 'outside.jpg', 'elsewhere')
    fake._put('notes', {'name': 'notes.txt', 'mimeType': 'text/plain', 'parents': ['root-folder']})
    connection = connect()

    synchronize_catalogue(connection, service)

    catalogue = entries(connection, available=True)
    assert set(catalogue) == {f'photo{n:02}' for n in range(25)} | {'deep'}
    deep = catalogue['deep']
    assert (deep.name, deep.mime_type, deep.width, deep.height, deep.rotation) == ('deep.webp', 'image/webp', 3000, 4000, 90)
    assert deep.parent_id == 'nested'
    assert deep.content_version == fake.files['deep']['md5Checksum']
    assert deep.size == 1000
    assert deep.state == CatalogueEntry.State.PENDING
    assert catalogue['photo07'].size == 1007
    assert fake.downloads == 0
    assert max(fake.page_sizes) == page_size
    root_pages = [token for query, token in fake.listing_tokens() if "'root-folder'" in query]
    assert root_pages == [None, '10', '20']


def test_duplicate_names_keep_separate_identities(drive):
    fake, service = drive
    fake.image('first', 'beach.jpg', 'root-folder')
    fake.image('second', 'beach.jpg', 'root-folder')
    connection = connect()
    synchronize_catalogue(connection, service)
    catalogue = entries(connection)
    assert set(catalogue) == {'first', 'second'}
    assert catalogue['first'].content_version != catalogue['second'].content_version


def test_connections_have_independent_catalogues(drive):
    fake, service = drive
    fake.folder('shared', 'Shared', 'root-folder')
    fake.image('family-photo', 'a.jpg', 'root-folder')
    fake.image('shared-photo', 'b.jpg', 'shared')
    family = connect('root-folder', 'Family')
    shared = connect('shared', 'Shared only')
    synchronize_catalogue(family, service)
    synchronize_catalogue(shared, service)
    assert set(entries(family)) == {'family-photo', 'shared-photo'}
    assert set(entries(shared)) == {'shared-photo'}
    entries(shared)['shared-photo'].delete()
    assert set(entries(family)) == {'family-photo', 'shared-photo'}


def test_subfolders_excluded_when_not_selected(drive):
    fake, service = drive
    fake.folder('nested', 'Nested', 'root-folder')
    fake.image('top', 'top.jpg', 'root-folder')
    fake.image('below', 'below.jpg', 'nested')
    connection = connect(subfolders=False)
    synchronize_catalogue(connection, service)
    assert set(entries(connection)) == {'top'}


def test_upload_during_inventory_is_not_missed(drive, page_size):
    fake, service = drive
    for number in range(15):
        fake.image(f'photo{number:02}', 'p.jpg', 'root-folder')

    def upload_into_listed_page(number, query):
        if number == 2:
            fake.image('aaa-late', 'late.jpg', 'root-folder')
            fake.trash('photo00')
    fake.on_listing = upload_into_listed_page
    connection = connect()

    synchronize_catalogue(connection, service)

    assert 'aaa-late' in entries(connection, available=True)
    assert 'photo00' in entries(connection, available=False)
    sync = CatalogueSync.objects.get(connection=connection)
    assert sync.change_token == str(len(fake.log))
    assert sync.inventory_state == CatalogueSync.Inventory.COMPLETE


def test_interrupted_inventory_resumes_from_saved_page(drive, page_size):
    fake, service = drive
    for number in range(35):
        fake.image(f'photo{number:02}', 'p.jpg', 'root-folder')
    connection = connect()
    fake.fail_listing_at = 3

    with pytest.raises(Exception):
        synchronize_catalogue(connection, service)
    assert len(entries(connection)) == 20
    assert CatalogueSync.objects.get(connection=connection).inventory_state == CatalogueSync.Inventory.RUNNING

    fake.fail_listing_at = None
    synchronize_catalogue(connection, service)

    assert len(entries(connection, available=True)) == 35
    root_pages = [token for query, token in fake.listing_tokens()]
    assert root_pages == [None, '10', '20', '20', '30']
    assert fake.downloads == 0


def test_rename_keeps_prepared_state_but_content_change_invalidates(drive):
    fake, service = drive
    fake.image('photo', 'old.jpg', 'root-folder')
    fake.image('edited', 'edited.jpg', 'root-folder')
    connection = connect()
    synchronize_catalogue(connection, service)
    CatalogueEntry.objects.filter(connection=connection).update(state=CatalogueEntry.State.READY)
    before = entries(connection)

    fake.rename('photo', 'new name.jpg')
    fake.replace_content('edited', size=5000)
    synchronize_catalogue(connection, service)

    after = entries(connection)
    assert after['photo'].name == 'new name.jpg'
    assert after['photo'].state == CatalogueEntry.State.READY
    assert after['photo'].content_version == before['photo'].content_version
    assert after['edited'].state == CatalogueEntry.State.PENDING
    assert after['edited'].content_version != before['edited'].content_version
    assert after['edited'].size == 5000
    assert after['edited'].content_changed_at > before['edited'].content_changed_at


def test_removed_trashed_and_retyped_files_become_unavailable(drive):
    fake, service = drive
    for identity in ['deleted', 'trashed', 'kept', 'moved-away']:
        fake.image(identity, identity + '.jpg', 'root-folder')
    connection = connect()
    synchronize_catalogue(connection, service)

    fake.delete('deleted')
    fake.trash('trashed')
    fake.move('moved-away', 'elsewhere')
    synchronize_catalogue(connection, service)

    assert set(entries(connection, available=True)) == {'kept'}
    assert set(entries(connection, available=False)) == {'deleted', 'trashed', 'moved-away'}


def test_folder_moves_reconcile_descendants(drive):
    fake, service = drive
    fake.folder('album', 'Album', 'root-folder')
    fake.folder('inner', 'Inner', 'album')
    fake.image('album-photo', 'a.jpg', 'album')
    fake.image('inner-photo', 'b.jpg', 'inner')
    fake.folder('outside', 'Outside', 'elsewhere')
    fake.image('outside-photo', 'c.jpg', 'outside')
    connection = connect()
    synchronize_catalogue(connection, service)
    assert set(entries(connection, available=True)) == {'album-photo', 'inner-photo'}

    fake.move('album', 'elsewhere')
    fake.move('outside', 'root-folder')
    synchronize_catalogue(connection, service)
    assert set(entries(connection, available=True)) == {'outside-photo'}

    fake.image('added-while-out', 'd.jpg', 'inner')
    fake.move('album', 'root-folder')
    synchronize_catalogue(connection, service)
    assert set(entries(connection, available=True)) == {'outside-photo', 'album-photo', 'inner-photo', 'added-while-out'}
    assert fake.downloads == 0


def test_unchanged_poll_changes_nothing(drive):
    fake, service = drive
    fake.image('photo', 'p.jpg', 'root-folder')
    connection = connect()
    synchronize_catalogue(connection, service)
    first = entries(connection)['photo']
    listings = len(fake.listing_tokens())
    synchronize_catalogue(connection, service)
    again = entries(connection)['photo']
    assert len(fake.listing_tokens()) == listings
    assert again.updated_at == first.updated_at


def test_large_catalogue_without_content_downloads(drive, settings):
    fake, service = drive
    settings.PHOTOFRAME_DRIVE_PAGE_SIZE = 500
    for folder in range(4):
        fake.folder(f'folder{folder}', f'F{folder}', 'root-folder')
        for number in range(1000):
            fake.image(f'f{folder}-{number:04}', f'IMG_{number:04}.jpg', f'folder{folder}', size=3_000_000)
    connection = connect()

    synchronize_catalogue(connection, service)

    statistics = catalogue_statistics(connection)
    assert statistics['entries'] == 4000
    assert statistics['remote_bytes'] == 4000 * 3_000_000
    assert statistics['metadata_bytes'] > 0
    assert statistics['pending'] == 4000
    assert fake.downloads == 0
    assert max(fake.page_sizes) == 500


def test_statistics_separate_metadata_from_remote_bytes(drive):
    fake, service = drive
    fake.image('photo', 'p.jpg', 'root-folder', size=1234)
    fake.image('gone', 'g.jpg', 'root-folder', size=99)
    connection = connect()
    synchronize_catalogue(connection, service)
    fake.trash('gone')
    synchronize_catalogue(connection, service)
    statistics = catalogue_statistics(connection)
    assert statistics == {'entries': 1, 'pending': 1, 'ready': 0, 'failed': 0, 'unavailable': 1,
                          'remote_bytes': 1234, 'metadata_bytes': statistics['metadata_bytes']}
    assert statistics['metadata_bytes'] > 0
    assert catalogue_statistics()['entries'] == 1


def test_invalid_folder_identity_is_rejected(drive):
    fake, service = drive
    connection = connect("x' or name contains '")
    with pytest.raises(ValueError, match='Invalid Drive folder ID'):
        synchronize_catalogue(connection, service)
    assert fake.requests == []


def test_command_reports_failure_with_nonzero_status(drive, capsys):
    connect()
    with pytest.raises(CommandError, match='Catalogue synchronization failed for 1 connection'):
        call_command('synchronize_catalogue')
    assert 'Family: Credentials file not found' in capsys.readouterr().err


def test_command_skips_inactive_connections(drive, capsys):
    connection = connect()
    connection.is_active = False
    connection.save()
    call_command('synchronize_catalogue')
    assert 'No active Google Drive connections' in capsys.readouterr().out
