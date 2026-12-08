# ABOUTME: Reads one Google Drive connection's folders, catalogue metadata and file contents.
# ABOUTME: Uses the connection's saved sign-in only; interactive sign-in happens in admin (sites/signin.py).
import os

from django.conf import settings
from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from sites.credentials import client_path, load_token, save_token, token_path


class NotSignedIn(ValueError):
    """The connection has no usable Google sign-in; staff must sign in from admin."""


class SourceTooLarge(ValueError):
    def __init__(self, limit):
        super().__init__(f'Photo is larger than the {limit / 1_000_000:g} MB limit')


class GoogleDriveService:
    SCOPES = ['https://www.googleapis.com/auth/drive.readonly']
    CATALOGUE_FIELDS = ('id,name,mimeType,md5Checksum,headRevisionId,size,parents,trashed,'
                        'imageMediaMetadata(width,height,rotation)')
    
    def __init__(self, config):
        if not config.site_connection.is_active:
            raise ValueError('Connection is inactive')
        self.config = config
        self.service = None
        self._authenticate()

    def _authenticate(self):
        """Load this connection's saved sign-in, refreshing it if needed. Never starts an interactive sign-in."""
        connection_id = self.config.site_connection_id
        token = token_path(connection_id)
        if not token.exists():
            if not client_path(connection_id).exists():
                raise ValueError('Credentials file not found')
            raise NotSignedIn('Not signed in to Google; sign in from this connection\'s admin page')
        try:
            creds = load_token(token)
        except ValueError:
            raise NotSignedIn('The saved Google sign-in is unreadable; sign in again from the admin page') from None
        override = getattr(settings, 'PHOTOFRAME_GOOGLE_TOKEN_URI', None)
        if override:
            creds._token_uri = override  # Tests only: refresh against a local fake instead of Google.
        if not creds.valid:
            if not (creds.expired and creds.refresh_token):
                raise NotSignedIn('Google sign-in is no longer valid; sign in again from the admin page')
            creds.refresh(Request())
            save_token(token, creds)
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

    def stream_file(self, file_id, destination, limit, chunk=1024 * 1024):
        """Download a file in chunks to destination, stopping once it exceeds limit bytes."""
        from googleapiclient.http import MediaIoBaseDownload
        request = self.service.files().get_media(fileId=file_id, supportsAllDrives=True)
        with open(destination, 'wb') as handle:
            downloader = MediaIoBaseDownload(handle, request, chunksize=chunk)
            done = False
            while not done:
                status, done = downloader.next_chunk()
                if handle.tell() > limit or (status and status.total_size and status.total_size > limit):
                    raise SourceTooLarge(limit)
            handle.flush()
            os.fsync(handle.fileno())
