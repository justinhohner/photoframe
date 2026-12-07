# ABOUTME: Updates the Drive image catalogue for each active connection without downloading images.
# ABOUTME: Reports sanitized per-connection failures and exits nonzero when any connection fails.
from django.core.management.base import BaseCommand, CommandError

from sites.catalogue import catalogue_statistics, synchronize_catalogue
from sites.connections import run_per_connection
from sites.polling import synchronization_lock
from sites.services import GoogleDriveService


class Command(BaseCommand):
    help = 'Record Drive image metadata in the catalogue for each active connection'
    failure_label = 'Catalogue synchronization'

    def add_arguments(self, parser):
        parser.add_argument('--connection', type=int, help='Synchronize only this connection ID')

    def handle(self, *args, **options):
        def synchronize(configuration):
            connection = configuration.site_connection
            synchronize_catalogue(connection, GoogleDriveService(configuration))
            statistics = catalogue_statistics(connection)
            self.stdout.write(f"{connection.name}: {statistics['entries']} photos catalogued, "
                              f"{statistics['pending']} pending preparation")
        with synchronization_lock() as acquired:
            if not acquired:
                raise CommandError('Another Drive synchronization is running')
            run_per_connection(self, options, synchronize)
