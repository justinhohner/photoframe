import os
import pickle
from pathlib import Path
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from django.conf import settings


class GoogleDriveService:
    SCOPES = ['https://www.googleapis.com/auth/drive.readonly']
    
    def __init__(self, credentials_file=None):
        self.credentials_file = credentials_file
        self.service = None
        self._authenticate()
    
    def _authenticate(self):
        creds = None
        token_path = Path(settings.BASE_DIR) / 'data' / 'token.pickle'
        
        if token_path.exists():
            with open(token_path, 'rb') as token:
                creds = pickle.load(token)
        
        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                if not self.credentials_file or not os.path.exists(self.credentials_file):
                    raise ValueError("Credentials file not found")
                
                # For container usage, try to use existing credentials or create from service account
                try:
                    flow = InstalledAppFlow.from_client_secrets_file(
                        self.credentials_file, self.SCOPES)
                    creds = flow.run_local_server(port=8080)
                except Exception as e:
                    raise ValueError(f"Authentication failed: {str(e)}. "
                                   "For container usage, you may need to authenticate first "
                                   "and copy the token.pickle file to /app/data/")
            
            with open(token_path, 'wb') as token:
                pickle.dump(creds, token)
        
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
    
    def download_file(self, file_id, local_path):
        request = self.service.files().get_media(fileId=file_id)
        
        local_path = Path(local_path)
        local_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(local_path, 'wb') as f:
            downloader = request.execute()
            f.write(downloader)
        
        return local_path