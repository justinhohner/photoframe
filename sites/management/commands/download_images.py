# ABOUTME: Downloads each selected connection's images into the shared display cache.
# ABOUTME: Exits nonzero when any selected connection fails.
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from sites.connections import run_per_connection
from sites.services import GoogleDriveService


class Command(BaseCommand):
    help = 'Download images from Google Drive'
    failure_label = 'Image download'

    def add_arguments(self, parser):
        parser.add_argument('--connection', type=int, help='Download only this connection ID')

    def handle(self, *args, **options):
        def download(configuration):
            service = GoogleDriveService(configuration)
            images = service.list_images(configuration.folder_id, configuration.include_subfolders)
            cache_dir = Path(settings.DATA_DIR) / 'images'
            cache_dir.mkdir(parents=True, exist_ok=True)
            self.stdout.write(self.style.SUCCESS(f'Found {len(images)} images'))
            for image in images:
                local_path = cache_dir / image['name']
                if not local_path.exists():
                    self.stdout.write(f"Downloading {image['name']}...")
                    service.download_file(image['id'], local_path)
                else:
                    self.stdout.write(f"Skipping {image['name']} (already cached)")
        run_per_connection(self, options, download)
