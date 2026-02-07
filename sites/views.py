from django.shortcuts import render, redirect
from django.contrib import messages
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from sites.services import GoogleDriveService
from sites.models import GoogleDriveConfig
import json
import pickle
from pathlib import Path
from django.conf import settings


def authenticate_google_drive(request):
    """Initiate Google Drive OAuth flow"""
    try:
        config = GoogleDriveConfig.objects.first()
        if not config:
            messages.error(request, 'Please create a Google Drive configuration first.')
            return redirect('admin:sites_googledriveconfig_changelist')
        
        service = GoogleDriveService(config.credentials_file)
        messages.success(request, 'Google Drive authentication successful!')
        
    except Exception as e:
        messages.error(request, f'Authentication failed: {str(e)}')
    
    return redirect('admin:sites_googledriveconfig_changelist')


def test_connection(request):
    """Test Google Drive connection via AJAX"""
    try:
        config = GoogleDriveConfig.objects.first()
        if not config:
            return JsonResponse({'success': False, 'error': 'No configuration found'})
        
        service = GoogleDriveService(config.credentials_file)
        folders = service.list_folders(config.folder_id)
        
        return JsonResponse({
            'success': True,
            'folders': len(folders),
            'message': f'Found {len(folders)} folders'
        })
        
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})


@csrf_exempt
def upload_credentials(request):
    """Handle credentials file upload"""
    if request.method == 'POST' and request.FILES.get('credentials_file'):
        try:
            uploaded_file = request.FILES['credentials_file']
            
            # Save to data directory
            data_dir = Path(settings.BASE_DIR) / 'data'
            data_dir.mkdir(exist_ok=True)
            
            credentials_path = data_dir / 'credentials.json'
            with open(credentials_path, 'wb') as f:
                f.write(uploaded_file.read())
            
            return JsonResponse({
                'success': True,
                'message': 'Credentials uploaded successfully',
                'path': str(credentials_path)
            })
            
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
    
    return JsonResponse({'success': False, 'error': 'No file uploaded'})


def clear_token(request):
    """Clear stored OAuth token"""
    try:
        token_path = Path(settings.BASE_DIR) / 'data' / 'token.pickle'
        if token_path.exists():
            token_path.unlink()
        
        messages.success(request, 'Token cleared successfully. Please re-authenticate.')
        
    except Exception as e:
        messages.error(request, f'Failed to clear token: {str(e)}')
    
    return redirect('admin:sites_googledriveconfig_changelist')
