# ABOUTME: Polls each active Drive connection's changes feed on an interval, one run at a time.
# ABOUTME: Records last success and sanitized failures, and backs off per connection after errors.
import fcntl
import threading
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.utils import timezone

from sites.catalogue import synchronize_catalogue
from sites.connections import describe, selected_configurations
from sites.models import CatalogueSync


@contextmanager
def synchronization_lock():
    """Yield True if this process holds the Drive synchronization lock, False if another run does."""
    path = Path(settings.DATA_DIR) / 'drive-sync.lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def retry_delay(failures):
    base = float(getattr(settings, 'PHOTOFRAME_DRIVE_RETRY_SECONDS', 60))
    limit = float(getattr(settings, 'PHOTOFRAME_DRIVE_RETRY_LIMIT_SECONDS', 3600))
    return timedelta(seconds=min(base * 2 ** (failures - 1), limit))


def poll_once(service_factory, now=None, connection_id=None, report=None):
    """Synchronize each selected connection that is not backing off.

    Returns {connection name: 'synchronized' | 'failed' | 'waiting'}, or None if another run holds the lock.
    """
    with synchronization_lock() as acquired:
        if not acquired:
            return None
        results = {}
        for configuration in selected_configurations(connection_id):
            connection = configuration.site_connection
            current = now or timezone.now()
            sync, _ = CatalogueSync.objects.get_or_create(connection=connection)
            if sync.retry_after and current < sync.retry_after:
                results[connection.name] = 'waiting'
                continue
            try:
                synchronize_catalogue(connection, service_factory(configuration))
            except Exception as error:
                sync.refresh_from_db()
                sync.failure_count += 1
                sync.last_failure_at = current
                sync.last_error = describe(error)
                sync.retry_after = current + retry_delay(sync.failure_count)
                sync.save(update_fields=['failure_count', 'last_failure_at', 'last_error', 'retry_after'])
                results[connection.name] = 'failed'
            else:
                CatalogueSync.objects.filter(pk=sync.pk).update(
                    last_success_at=current, failure_count=0, last_error='', retry_after=None)
                results[connection.name] = 'synchronized'
            if report:
                report(connection, results[connection.name])
        return results


def poll(service_factory, interval, iterations=None, stop=None, connection_id=None, report=None):
    """Poll repeatedly, waiting interval seconds between runs, until stop is set or iterations run out.

    interval may be a callable, read again before each wait, so an admin change applies without a restart.
    """
    stop = stop or threading.Event()
    count = 0
    while not stop.is_set():
        poll_once(service_factory, connection_id=connection_id, report=report)
        count += 1
        if iterations is not None and count >= iterations:
            return
        stop.wait(interval() if callable(interval) else interval)
