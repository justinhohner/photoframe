# ABOUTME: Lists the selected folder's subfolders to confirm each connection can reach Drive.
# ABOUTME: Exits nonzero when any selected connection fails.
from django.core.management.base import BaseCommand

from sites.connections import run_per_connection
from sites.services import GoogleDriveService


class Command(BaseCommand):
    help = 'Test Google Drive connections and list folders'
    failure_label = 'Drive connection test'

    def add_arguments(self, parser):
        parser.add_argument('--connection', type=int, help='Test only this connection ID')

    def handle(self, *args, **options):
        def test(configuration):
            folders = GoogleDriveService(configuration).list_folders(configuration.folder_id)
            self.stdout.write(self.style.SUCCESS(f'Found {len(folders)} folders'))
            for folder in folders:
                self.stdout.write(f"  - {folder['name']} ({folder['id']})")
        run_per_connection(self, options, test)
