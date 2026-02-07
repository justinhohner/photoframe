from django.core.management.base import BaseCommand
from sites.services import GoogleDriveService
from sites.models import GoogleDriveConfig
from pathlib import Path
from django.conf import settings


class Command(BaseCommand):
    help = 'Download images from Google Drive'
    
    def handle(self, *args, **options):
        try:
            config = GoogleDriveConfig.objects.first()
            if not config:
                self.stdout.write(self.style.ERROR('No Google Drive configuration found'))
                return
            
            service = GoogleDriveService(config.credentials_file)
            images = service.list_images(config.folder_id, config.include_subfolders)
            
            cache_dir = Path(settings.BASE_DIR) / 'data' / 'images'
            cache_dir.mkdir(parents=True, exist_ok=True)
            
            self.stdout.write(self.style.SUCCESS(f'Found {len(images)} images'))
            
            for image in images:
                local_path = cache_dir / image['name']
                if not local_path.exists():
                    self.stdout.write(f"Downloading {image['name']}...")
                    service.download_file(image['id'], local_path)
                else:
                    self.stdout.write(f"Skipping {image['name']} (already cached)")
                
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error: {str(e)}'))