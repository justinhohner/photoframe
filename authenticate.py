#!/usr/bin/env python
"""
Authentication script for one Google Drive connection.
Run this locally to create that connection's token.json.
"""
import argparse
import os
import json
from pathlib import Path
from sites.credentials import load_token, save_token, validate_client_config
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SCOPES = ['https://www.googleapis.com/auth/drive.readonly']

def authenticate(connection_id):
    creds = None
    data = Path(os.environ.get('PHOTOFRAME_DATA_DIR', Path(__file__).resolve().parent / 'data'))
    token_path = data / 'connections' / str(int(connection_id)) / 'token.json'
    
    if os.path.exists(token_path):
        creds = load_token(token_path)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            credentials_file = input("Enter path to credentials.json file: ")
            if not os.path.exists(credentials_file):
                print(f"Credentials file {credentials_file} not found")
                return None
            
            with open(credentials_file) as source:
                config = validate_client_config(json.load(source))
            flow = InstalledAppFlow.from_client_config(config, SCOPES)
            creds = flow.run_local_server(port=8080)
        
        save_token(token_path, creds)
    
    # Test the connection
    service = build('drive', 'v3', credentials=creds)
    results = service.files().list(
        pageSize=10,
        fields="files(id, name)"
    ).execute()
    
    print(f"Authentication successful! Found {len(results.get('files', []))} files")
    print(f"Token saved to {token_path} - copy it to the same connections/{int(connection_id)}/ path on the device")
    
    return creds

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('connection', type=int, help='Site connection ID shown in the admin')
    authenticate(parser.parse_args().connection)