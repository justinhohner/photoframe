from django.core.management.base import BaseCommand
from sites.services import GoogleDriveService
from sites.models import GoogleDriveConfig


class Command(BaseCommand):
    help = 'Test Google Drive connection and list folders'
    
    def handle(self, *args, **options):
        try:
            config = GoogleDriveConfig.objects.first()
            if not config:
                self.stdout.write(self.style.ERROR('No Google Drive configuration found'))
                return
            
            service = GoogleDriveService(config.credentials_file)
            folders = service.list_folders(config.folder_id)
            
            self.stdout.write(self.style.SUCCESS(f'Found {len(folders)} folders'))
            for folder in folders:
                self.stdout.write(f"  - {folder['name']} ({folder['id']})")
                
        except Exception as e:
            self.stdout.write(self.style.ERROR(f'Error: {str(e)}'))