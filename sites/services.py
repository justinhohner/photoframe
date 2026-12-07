import os
import json
from pathlib import Path
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from django.conf import settings
from sites.credentials import load_token, save_token, save_private_file, validate_client_config


class GoogleDriveService:
    SCOPES = ['https://www.googleapis.com/auth/drive.readonly']
    CATALOGUE_FIELDS = ('id,name,mimeType,md5Checksum,headRevisionId,size,parents,trashed,'
                        'imageMediaMetadata(width,height,rotation)')
    
    def __init__(self, credentials_file=None):
        self.credentials_file = credentials_file
        self.service = None
        self._authenticate()
    
    def _authenticate(self):
        creds = None
        token_path = Path(settings.DATA_DIR) / 'token.json'
        
        if token_path.exists():
            creds = load_token(token_path)
        
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not self.credentials_file or not os.path.exists(self.credentials_file):
                    raise ValueError("Credentials file not found")
                
                # For container usage, try to use existing credentials or create from service account
                try:
                    with open(self.credentials_file) as source:
                        config = validate_client_config(json.load(source))
                    flow = InstalledAppFlow.from_client_config(config, self.SCOPES)
                    creds = flow.run_local_server(port=8080)
                except Exception as e:
                    raise ValueError(f"Authentication failed: {str(e)}. "
                                   "For container usage, you may need to authenticate first "
                                   "and copy the token.json file to /app/data/")
            
            save_token(token_path, creds)
        
        self.service = build('drive', 'v3', credentials=creds)
    
    def list_folders(self, folder_id=None):
        query = f"'{folder_id}' in parents" if folder_id else "'root' in parents"
        query += " and mimeType = 'application/vnd.google-apps.folder'"
        
        results = self.service.files().list(
            q=query,
            fields="files(id, name, mimeType)",
            pageSize=100
        ).execute()
        
        return results.get('files', [])
    
    def list_images(self, folder_id, include_subfolders=False):
        image_mime_types = [
            'image/jpeg', 'image/png', 'image/gif', 'image/bmp',
            'image/webp', 'image/tiff'
        ]
        
        mime_query = " or ".join([f"mimeType = '{mime}'" for mime in image_mime_types])
        query = f"'{folder_id}' in parents and ({mime_query})"
        
        results = self.service.files().list(
            q=query,
            fields="files(id, name, mimeType, size, createdTime)",
            pageSize=1000
        ).execute()
        
        files = results.get('files', [])
        
        if include_subfolders:
            subfolders = self.list_folders(folder_id)
            for subfolder in subfolders:
                subfolder_files = self.list_images(subfolder['id'], True)
                files.extend(subfolder_files)
        
        return files
    
    def start_page_token(self):
        response = self.service.changes().getStartPageToken(supportsAllDrives=True).execute()
        return response['startPageToken']

    def list_children(self, folder_id, page_token=None, page_size=100):
        """One page of a folder's non-trashed children, metadata only."""
        return self.service.files().list(
            q=f"'{folder_id}' in parents and trashed = false",
            fields=f'nextPageToken,files({self.CATALOGUE_FIELDS})',
            pageSize=page_size, pageToken=page_token,
            supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute()

    def list_changes(self, page_token, page_size=100):
        """One page of the Drive changes feed, metadata only."""
        return self.service.changes().list(
            pageToken=page_token, pageSize=page_size,
            fields=f'nextPageToken,newStartPageToken,changes(fileId,removed,file({self.CATALOGUE_FIELDS}))',
            supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute()

    def download_file(self, file_id, local_path):
        local_path = Path(local_path)
        cache_dir = Path(settings.DATA_DIR) / 'images'
        if (cache_dir.is_symlink() or local_path.is_symlink()
                or local_path.parent.resolve() != cache_dir.resolve()
                or local_path.suffix.lower() not in ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tiff']):
            raise ValueError('Download destination must be a file in the image cache')
        request = self.service.files().get_media(fileId=file_id)
        save_private_file(local_path, request.execute())
        
        return local_path