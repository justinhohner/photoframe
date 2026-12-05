from django.shortcuts import render, redirect
from django.contrib import messages
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.views.decorators.http import require_POST
from functools import wraps
from sites.services import GoogleDriveService
from sites.models import GoogleDriveConfig
from sites.credentials import save_private_file, validate_client_config
import json
from pathlib import Path
from django.conf import settings


def configuration_access(view):
    @login_required(login_url='admin:login')
    @wraps(view)
    def authorized(request, *args, **kwargs):
        user = request.user
        if not user.is_active or not user.is_staff or not user.has_perm('sites.change_googledriveconfig'):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return authorized


@configuration_access
@require_POST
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


@configuration_access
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


@configuration_access
@require_POST
def upload_credentials(request):
    """Handle credentials file upload"""
    if request.method == 'POST' and request.FILES.get('credentials_file'):
        try:
            uploaded_file = request.FILES['credentials_file']
            if uploaded_file.size > 65536:
                raise ValueError('Credential file is too large')
            content = uploaded_file.read(65537)
            validate_client_config(json.loads(content))

            # Save to data directory
            data_dir = Path(settings.BASE_DIR) / 'data'
            data_dir.mkdir(exist_ok=True, mode=0o700)
            
            credentials_path = data_dir / 'credentials.json'
            save_private_file(credentials_path, content)
            
            return JsonResponse({
                'success': True,
                'message': 'Credentials uploaded successfully',
                'path': str(credentials_path)
            })
            
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({'success': False, 'error': 'Invalid Google OAuth credentials'}, status=400)
        except OSError:
            return JsonResponse({'success': False, 'error': 'Unable to save credentials'}, status=500)

    return JsonResponse({'success': False, 'error': 'No file uploaded'}, status=400)


@configuration_access
@require_POST
def clear_token(request):
    """Clear stored OAuth token"""
    try:
        token_path = Path(settings.BASE_DIR) / 'data' / 'token.json'
        if token_path.exists():
            token_path.unlink()
        
        messages.success(request, 'Token cleared successfully. Please re-authenticate.')
        
    except Exception as e:
        messages.error(request, f'Failed to clear token: {str(e)}')
    
    return redirect('admin:sites_googledriveconfig_changelist')
