# ABOUTME: Keeps the Drive catalogue current by polling each connection's changes feed on an interval.
# ABOUTME: Never downloads images, refuses to overlap another run, and stops cleanly on SIGTERM.
import signal
import threading

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from sites.connections import selected_configurations
from sites.models import CachePolicy, CatalogueSync
from sites.polling import poll, poll_once
from sites.services import GoogleDriveService


class Command(BaseCommand):
    help = 'Poll the Drive changes feed for each active connection and update the catalogue'

    def add_arguments(self, parser):
        parser.add_argument('--interval', type=float, help='Seconds between polls (default PHOTOFRAME_DRIVE_POLL_INTERVAL)')
        parser.add_argument('--once', action='store_true', help='Poll once and exit nonzero if any connection fails')
        parser.add_argument('--iterations', type=int, help='Stop after this many polls')
        parser.add_argument('--connection', type=int, help='Poll only this connection ID')

    def handle(self, *args, **options):
        interval = options['interval']
        if interval is None:
            interval = float(getattr(settings, 'PHOTOFRAME_DRIVE_POLL_INTERVAL', 60))
        if interval <= 0:
            raise CommandError('Interval must be positive')
        connection_id = options['connection']
        selected_configurations(connection_id)
        if options['once']:
            results = poll_once(GoogleDriveService, connection_id=connection_id, report=self.report)
            if results is None:
                self.stdout.write('Another Drive synchronization is running')
                return
            failures = sum(1 for status in results.values() if status == 'failed')
            if failures:
                raise CommandError(f'Drive polling failed for {failures} connection(s)')
            return
        self.stdout.write(f'Polling Drive every {current_interval(interval):g} seconds')
        stop = threading.Event()
        previous = signal.signal(signal.SIGTERM, lambda *_: stop.set())
        try:
            poll(GoogleDriveService, lambda: current_interval(interval), options['iterations'], stop, connection_id, self.report)
        finally:
            signal.signal(signal.SIGTERM, previous)

    def report(self, connection, status):
        if status == 'failed':
            error = CatalogueSync.objects.get(connection=connection).last_error
            self.stderr.write(f'{connection.name}: {error}')
        elif status == 'synchronized':
            self.stdout.write(f'{connection.name}: synchronized')


def current_interval(fallback):
    """The admin's sync interval when set, otherwise the interval the service was started with."""
    return float(CachePolicy.current().sync_interval_seconds or fallback)
