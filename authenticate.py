#!/usr/bin/env python
"""
Authentication script for Google Drive API
Run this locally to generate token.json file
"""
import os
import json
from pathlib import Path
from sites.credentials import load_token, save_token, validate_client_config
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SCOPES = ['https://www.googleapis.com/auth/drive.readonly']

def authenticate():
    creds = None
    token_path = Path(os.environ.get('PHOTOFRAME_DATA_DIR', Path(__file__).resolve().parent / 'data')) / 'token.json'
    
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
    print("Token saved to token.json - copy this file to your container's /app/data/ directory")
    
    return creds

if __name__ == '__main__':
    authenticate()