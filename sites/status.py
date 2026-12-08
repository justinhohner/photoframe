# ABOUTME: Reads the cache, catalogue, disk and sync state for the admin status panel.
# ABOUTME: Only queries the database and the filesystem; it never contacts Drive or prepares photos.
import math
import shutil
from pathlib import Path

from django.conf import settings
from django.db.models import Avg, Count, Q, Sum
from django.utils import timezone

from sites.models import CachePolicy, CatalogueEntry, CatalogueSync, DownloadDay, SiteConnection
from sites.preparation import DEFAULT_OUTPUT_BYTES, fingerprint, options, policy_day

State = CatalogueEntry.State


def cache_status(now=None):
    """Actual and estimated figures for the cache policy page, each labelled with how it was found."""
    now = now or timezone.now()
    policy = CachePolicy.current()
    current = options(policy)
    entries = CatalogueEntry.objects.filter(available=True)
    published = CatalogueEntry.objects.exclude(prepared_key='')
    copies = published.aggregate(used=Sum('prepared_bytes'), average=Avg('prepared_bytes'), count=Count('id'))
    used = copies['used'] or 0
    observed = copies['average'] is not None
    average = int(copies['average'] or DEFAULT_OUTPUT_BYTES)
    stale = Q(state=State.READY) & ~Q(prepared_settings=fingerprint(current))
    counts = entries.aggregate(
        known=Count('id'), pending=Count('id', filter=Q(state=State.PENDING)), stale=Count('id', filter=stale),
        failed=Count('id', filter=Q(state=State.FAILED)), evicted=Count('id', filter=Q(state=State.EVICTED)),
        retrying=Count('id', filter=Q(retry_after__gt=now)), favourites=Count('id', filter=Q(favourite=True)), hidden=Count('id', filter=Q(hidden=True)),
        sized=Count('id', filter=Q(size__isnull=False)), remote=Sum('size'))
    queued = counts['pending'] + counts['stale']
    root = Path(settings.DATA_DIR)
    free = shutil.disk_usage(root).free if root.exists() else None
    database = Path(settings.DATABASES['default']['NAME'])
    ledger = DownloadDay.objects.filter(day=policy_day(now, policy)).first()
    percent = policy.daily_replacement_percent
    allowance = max(1, math.ceil(copies['count'] * percent / 100)) if percent else 0
    return {
        'cache': {'used': used, 'budget': current['cache_bytes'], 'ready': copies['count'],
                  'average': average, 'average_observed': observed},
        'queue': {'waiting': queued, 'estimated_bytes': queued * average, 'failed': counts['failed'],
                  'evicted': counts['evicted'], 'retrying': counts['retrying']},
        'catalogue': {'known': counts['known'], 'favourites': counts['favourites'], 'hidden': counts['hidden'],
                      'remote_bytes': counts['remote'] or 0, 'sizes_known': counts['sized'],
                      'complete': _inventory_complete(), 'metadata_bytes': _size(database)},
        'disk': {'free': free, 'reserve': current['reserve_bytes'],
                 'headroom': None if free is None else free - current['reserve_bytes']},
        'today': {'downloaded': ledger.downloaded_bytes if ledger else 0, 'cap': policy.daily_download_bytes,
                  'replacements': ledger.replacements if ledger else 0, 'allowance': allowance},
        'connections': _connections(),
    }


def _inventory_complete():
    active = SiteConnection.objects.filter(is_active=True, site_type='google_drive')
    complete = CatalogueSync.objects.filter(connection__in=active, inventory_completed_at__isnull=False)
    return active.exists() and complete.count() == active.count()


def _size(path):
    """Bytes the SQLite database and its journal files use on disk, or None if it is not a local file."""
    files = [path, path.with_name(path.name + '-wal'), path.with_name(path.name + '-shm')]
    sizes = [file.stat().st_size for file in files if file.is_file()]
    return sum(sizes) if sizes else None


def _connections():
    rows = []
    for connection in SiteConnection.objects.filter(site_type='google_drive').order_by('name'):
        sync = CatalogueSync.objects.filter(connection=connection).first()
        rows.append({'name': connection.name, 'active': connection.is_active,
                     'last_success': sync.last_success_at if sync else None,
                     'error': sync.last_error if sync and sync.failure_count else '',
                     'inventory_complete': bool(sync and sync.inventory_completed_at)})
    return rows
