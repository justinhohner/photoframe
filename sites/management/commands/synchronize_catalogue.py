# ABOUTME: Updates the Drive image catalogue for each active connection without downloading images.
# ABOUTME: Reports sanitized per-connection failures and exits nonzero when any connection fails.
from django.core.management.base import BaseCommand, CommandError
from googleapiclient.errors import HttpError

from sites.catalogue import catalogue_statistics, synchronize_catalogue
from sites.models import SiteConnection
from sites.services import GoogleDriveService


def describe(error):
    if isinstance(error, HttpError):
        return f'Drive request failed with HTTP {error.resp.status}'
    if isinstance(error, ValueError):
        return str(error).splitlines()[0][:200]
    return f'{type(error).__name__} during synchronization'


class Command(BaseCommand):
    help = 'Record Drive image metadata in the catalogue for each active connection'

    def add_arguments(self, parser):
        parser.add_argument('--connection', type=int, help='Synchronize only this connection ID')

    def handle(self, *args, **options):
        connections = SiteConnection.objects.filter(
            is_active=True, site_type='google_drive', googledriveconfig__isnull=False).order_by('id')
        if options['connection'] is not None:
            connections = connections.filter(id=options['connection'])
        if not connections.exists():
            self.stdout.write('No active Google Drive connections')
            return
        failures = 0
        for connection in connections:
            try:
                service = GoogleDriveService(connection.googledriveconfig.credentials_file)
                synchronize_catalogue(connection, service)
            except Exception as error:
                failures += 1
                self.stderr.write(f'{connection.name}: {describe(error)}')
                continue
            statistics = catalogue_statistics(connection)
            self.stdout.write(f"{connection.name}: {statistics['entries']} photos catalogued, "
                              f"{statistics['pending']} pending preparation")
        if failures:
            raise CommandError(f'Catalogue synchronization failed for {failures} connection(s)')
