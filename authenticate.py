#!/usr/bin/env python
"""
Authentication script for Google Drive API
Run this locally to generate token.pickle file
"""
import os
import pickle
from pathlib import Path
from googleapiclient.discovery import build
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SCOPES = ['https://www.googleapis.com/auth/drive.readonly']

def authenticate():
    creds = None
    token_path = 'token.pickle'
    
    if os.path.exists(token_path):
        with open(token_path, 'rb') as token:
            creds = pickle.load(token)
    
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            credentials_file = input("Enter path to credentials.json file: ")
            if not os.path.exists(credentials_file):
                print(f"Credentials file {credentials_file} not found")
                return None
            
            flow = InstalledAppFlow.from_client_secrets_file(
                credentials_file, SCOPES)
            creds = flow.run_local_server(port=8080)
        
        with open(token_path, 'wb') as token:
            pickle.dump(creds, token)
    
    # Test the connection
    service = build('drive', 'v3', credentials=creds)
    results = service.files().list(
        pageSize=10,
        fields="files(id, name)"
    ).execute()
    
    print(f"Authentication successful! Found {len(results.get('files', []))} files")
    print("Token saved to token.pickle - copy this file to your container's /app/data/ directory")
    
    return creds

if __name__ == '__main__':
    authenticate()