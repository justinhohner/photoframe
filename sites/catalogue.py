# ABOUTME: Keeps a SQLite catalogue of Drive image metadata without downloading image content.
# ABOUTME: Runs resumable paginated inventories and replays the Drive changes feed.
import re

from django.conf import settings
from django.db import DatabaseError, connection as database, transaction
from django.db.models import Count, Sum
from django.utils import timezone
from googleapiclient.errors import HttpError

from sites.models import CatalogueEntry, CatalogueFolder, CatalogueSync

FOLDER_TYPE = 'application/vnd.google-apps.folder'
IMAGE_TYPES = frozenset(['image/jpeg', 'image/png', 'image/gif', 'image/bmp', 'image/webp', 'image/tiff'])
FOLDER_ID = re.compile(r'[A-Za-z0-9_-]{1,255}')
ENTRY_FIELDS = ['name', 'mime_type', 'content_version', 'size', 'width', 'height', 'rotation', 'parent_id']


def synchronize_catalogue(connection, service):
    """Bring a connection's catalogue up to date: finish any inventory, then replay changes."""
    config = connection.googledriveconfig
    if not FOLDER_ID.fullmatch(config.folder_id):
        raise ValueError('Invalid Drive folder ID')
    sync, _ = CatalogueSync.objects.get_or_create(connection=connection)
    if sync.inventory_state == CatalogueSync.Inventory.NONE:
        _begin_full_inventory(sync, service, config)
    while True:
        _run_inventory(sync, service, config)
        _apply_changes(sync, service, config)
        if not sync.folder_queue:
            return sync


def _begin_full_inventory(sync, service, config):
    # Take the change cursor before listing, so changes made during the inventory are replayed.
    token = service.start_page_token()
    with transaction.atomic():
        sync.change_token = token
        CatalogueFolder.objects.update_or_create(
            connection=sync.connection, drive_id=config.folder_id,
            defaults={'name': '', 'parent_id': '', 'available': True})
        _begin_inventory(sync, [config.folder_id], full=True)


def catalogue_statistics(connection=None):
    """Catalogue counts and bytes, kept separate from cached image bytes."""
    entries = CatalogueEntry.objects.all()
    if connection is not None:
        entries = entries.filter(connection=connection)
    available = entries.filter(available=True)
    states = dict(available.values_list('state').annotate(total=Count('id')))
    return {
        'entries': available.count(),
        'pending': states.get(CatalogueEntry.State.PENDING, 0),
        'ready': states.get(CatalogueEntry.State.READY, 0),
        'failed': states.get(CatalogueEntry.State.FAILED, 0),
        'unavailable': entries.filter(available=False).count(),
        'remote_bytes': available.aggregate(total=Sum('size'))['total'] or 0,
        'metadata_bytes': metadata_bytes(),
    }


def metadata_bytes():
    """Bytes the catalogue tables and their indexes occupy in SQLite, or None if unknown."""
    if database.vendor != 'sqlite':
        return None
    tables = [model._meta.db_table for model in (CatalogueEntry, CatalogueFolder, CatalogueSync)]
    placeholders = ', '.join(['%s'] * len(tables))
    try:
        with database.cursor() as cursor:
            cursor.execute('SELECT COALESCE(SUM(pgsize), 0) FROM dbstat WHERE name IN '
                           f'(SELECT name FROM sqlite_master WHERE tbl_name IN ({placeholders}))', tables)
            return cursor.fetchone()[0]
    except DatabaseError:
        return None


def _page_size():
    return int(getattr(settings, 'PHOTOFRAME_DRIVE_PAGE_SIZE', 100))


def _begin_inventory(sync, folders, full):
    if full:
        sync.inventory_generation += 1
    sync.full_inventory = full
    sync.folder_queue = list(folders)
    sync.page_token = ''
    sync.inventory_state = CatalogueSync.Inventory.RUNNING
    sync.save()


def _run_inventory(sync, service, config):
    connection = sync.connection
    while sync.folder_queue:
        folder = sync.folder_queue[0]
        try:
            response = service.list_children(folder, sync.page_token or None, _page_size())
        except HttpError as error:
            if error.resp.status == 400 and sync.page_token:
                # An expired page token restarts this folder; storing pages again is idempotent.
                sync.page_token = ''
                sync.save(update_fields=['page_token'])
                continue
            raise
        with transaction.atomic():
            files = response.get('files', [])
            folders = [f for f in files if f.get('mimeType') == FOLDER_TYPE]
            if config.include_subfolders:
                _store_folders(connection, folders, sync.inventory_generation)
                sync.folder_queue.extend(f['id'] for f in folders if f['id'] not in sync.folder_queue)
            _store_entries(connection, [f for f in files if f.get('mimeType') in IMAGE_TYPES],
                           sync.inventory_generation)
            if response.get('nextPageToken'):
                sync.page_token = response['nextPageToken']
            else:
                sync.folder_queue = sync.folder_queue[1:]
                sync.page_token = ''
            sync.save()
    if sync.inventory_state == CatalogueSync.Inventory.RUNNING:
        with transaction.atomic():
            if sync.full_inventory:
                stale = {'inventory_generation__lt': sync.inventory_generation}
                CatalogueEntry.objects.filter(connection=connection, available=True, **stale).update(
                    available=False, updated_at=timezone.now())
                CatalogueFolder.objects.filter(connection=connection, **stale).exclude(
                    drive_id=config.folder_id).delete()
            _reconcile_folders(connection, config)
            sync.inventory_state = CatalogueSync.Inventory.COMPLETE
            sync.inventory_completed_at = timezone.now()
            sync.save()


def _apply_changes(sync, service, config):
    connection = sync.connection
    while True:
        try:
            response = service.list_changes(sync.change_token, _page_size())
        except HttpError as error:
            if error.resp.status not in (400, 410):
                raise
            # The saved cursor is no longer valid: a fresh full inventory reconciles what was missed.
            _begin_full_inventory(sync, service, config)
            return
        with transaction.atomic():
            reachable = _reachable(connection, config)
            moved_in = set()
            for change in response.get('changes', []):
                file = change.get('file')
                identity = change['fileId']
                if change.get('removed') or file is None or file.get('trashed'):
                    _remove(connection, identity)
                    if CatalogueFolder.objects.filter(connection=connection, drive_id=identity).delete()[0]:
                        reachable, newly = _reconcile_folders(connection, config, reachable)
                        moved_in |= newly
                elif file.get('mimeType') == FOLDER_TYPE:
                    if config.include_subfolders and _tracks_folder(connection, file):
                        _store_folders(connection, [file], sync.inventory_generation)
                        reachable, newly = _reconcile_folders(connection, config, reachable)
                        moved_in |= newly
                elif file.get('mimeType') in IMAGE_TYPES and _parent(file) in reachable:
                    _store_entries(connection, [file], sync.inventory_generation)
                else:
                    _remove(connection, identity, file if file.get('mimeType') in IMAGE_TYPES else None)
            folders = dict(CatalogueFolder.objects.filter(connection=connection).values_list('drive_id', 'parent_id'))
            # Only the top of each newly reachable subtree needs listing; inventory descends from there.
            tops = [f for f in moved_in if f in reachable and folders.get(f) not in moved_in]
            if tops:
                queue = sync.folder_queue + [f for f in sorted(tops) if f not in sync.folder_queue]
                _begin_inventory(sync, queue, full=False)
            sync.change_token = response.get('nextPageToken') or response['newStartPageToken']
            sync.changes_applied_at = timezone.now()
            sync.save()
        if 'newStartPageToken' in response:
            return


def _parent(file):
    return (file.get('parents') or [''])[0]


def _tracks_folder(connection, file):
    known = CatalogueFolder.objects.filter(connection=connection)
    return known.filter(drive_id=file['id']).exists() or known.filter(drive_id=_parent(file)).exists()


def _reachable(connection, config):
    folders = dict(CatalogueFolder.objects.filter(connection=connection).values_list('drive_id', 'parent_id'))
    if config.folder_id not in folders:
        return set()
    if not config.include_subfolders:
        return {config.folder_id}
    children = {}
    for folder, parent in folders.items():
        children.setdefault(parent, []).append(folder)
    reachable, pending = set(), [config.folder_id]
    while pending:
        folder = pending.pop()
        if folder not in reachable:
            reachable.add(folder)
            pending.extend(children.get(folder, []))
    return reachable


def _reconcile_folders(connection, config, before=None):
    """Recompute which folders lie in the selection; entries outside it become unavailable."""
    reachable = _reachable(connection, config)
    folders = CatalogueFolder.objects.filter(connection=connection)
    folders.filter(drive_id__in=reachable).exclude(available=True).update(available=True)
    folders.exclude(drive_id__in=reachable).exclude(available=False).update(available=False)
    CatalogueEntry.objects.filter(connection=connection, available=True).exclude(parent_id__in=reachable).update(
        available=False, updated_at=timezone.now())
    return reachable, (reachable - before if before is not None else set())


def _remove(connection, identity, file=None):
    entry = CatalogueEntry.objects.filter(connection=connection, drive_id=identity)
    if file is not None:
        values = _entry_values(file)
        entry.filter(available=True).update(available=False, parent_id=values['parent_id'],
                                            name=values['name'], updated_at=timezone.now())
    else:
        entry.filter(available=True).update(available=False, updated_at=timezone.now())


def _store_folders(connection, files, generation):
    for file in files:
        CatalogueFolder.objects.update_or_create(
            connection=connection, drive_id=file['id'],
            defaults={'name': file.get('name', ''), 'parent_id': _parent(file), 'inventory_generation': generation})


def _entry_values(file):
    metadata = file.get('imageMediaMetadata') or {}
    return {
        'name': file.get('name', ''),
        'mime_type': file.get('mimeType', ''),
        'content_version': file.get('md5Checksum') or file.get('headRevisionId') or '',
        'size': int(file['size']) if file.get('size') else None,
        'width': metadata.get('width'),
        'height': metadata.get('height'),
        'rotation': metadata.get('rotation'),
        'parent_id': _parent(file),
    }


def _store_entries(connection, files, generation):
    """Upsert one page of image metadata. A content change invalidates prepared output; a rename does not."""
    if not files:
        return
    now = timezone.now()
    existing = {e.drive_id: e for e in CatalogueEntry.objects.filter(
        connection=connection, drive_id__in=[f['id'] for f in files])}
    created, updated = [], []
    for file in files:
        values = _entry_values(file)
        entry = existing.get(file['id'])
        if entry is None:
            created.append(CatalogueEntry(connection=connection, drive_id=file['id'], available=True,
                                          inventory_generation=generation, content_changed_at=now, **values))
            continue
        changed = False
        if values['content_version'] != entry.content_version:
            if entry.state != CatalogueEntry.State.EVICTED:
                entry.state = CatalogueEntry.State.PENDING
            entry.content_changed_at = now
            entry.error, entry.attempts, entry.retry_after = '', 0, None
            changed = True
        for field, value in values.items():
            if getattr(entry, field) != value:
                setattr(entry, field, value)
                changed = True
        if not entry.available or entry.inventory_generation != generation:
            entry.available = True
            entry.inventory_generation = generation
            changed = True
        if changed:
            entry.updated_at = now
            updated.append(entry)
    CatalogueEntry.objects.bulk_create(created)
    CatalogueEntry.objects.bulk_update(updated, ENTRY_FIELDS + [
        'state', 'content_changed_at', 'available', 'inventory_generation', 'updated_at',
        'error', 'attempts', 'retry_after'])
