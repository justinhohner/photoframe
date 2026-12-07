from django.shortcuts import get_object_or_404, redirect
from django.contrib import messages
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.views.decorators.http import require_POST
from functools import wraps
from sites.services import GoogleDriveService
from sites.models import GoogleDriveConfig
from sites.credentials import client_path, save_private_file, token_path, validate_client_config
import json


def configuration_access(view):
    @login_required(login_url='admin:login')
    @wraps(view)
    def authorized(request, *args, **kwargs):
        user = request.user
        if not user.is_active or not user.is_staff or not user.has_perm('sites.change_googledriveconfig'):
            raise PermissionDenied
        return view(request, *args, **kwargs)
    return authorized


def configuration(config_id):
    return get_object_or_404(GoogleDriveConfig.objects.select_related('site_connection'), pk=config_id)


@configuration_access
@require_POST
def authenticate_google_drive(request, config_id):
    """Authenticate one connection with its own OAuth client and token"""
    config = configuration(config_id)
    try:
        GoogleDriveService(config)
        messages.success(request, 'Google Drive authentication successful!')
    except Exception as e:
        messages.error(request, f'Authentication failed: {str(e)}')
    return redirect('admin:sites_googledriveconfig_change', config.pk)


@configuration_access
def test_connection(request, config_id):
    """Test one connection's Google Drive access via AJAX"""
    config = configuration(config_id)
    try:
        folders = GoogleDriveService(config).list_folders(config.folder_id)
        return JsonResponse({
            'success': True,
            'folders': len(folders),
            'message': f'Found {len(folders)} folders'
        })
    except Exception as e:
        return JsonResponse({'success': False, 'error': str(e)})


@configuration_access
@require_POST
def upload_credentials(request, config_id):
    """Store an OAuth client file for one connection"""
    config = configuration(config_id)
    if request.FILES.get('credentials_file'):
        try:
            uploaded_file = request.FILES['credentials_file']
            if uploaded_file.size > 65536:
                raise ValueError('Credential file is too large')
            content = uploaded_file.read(65537)
            validate_client_config(json.loads(content))
            save_private_file(client_path(config.site_connection_id), content)
            return JsonResponse({'success': True, 'message': 'Credentials uploaded successfully'})
        except (ValueError, UnicodeDecodeError):
            return JsonResponse({'success': False, 'error': 'Invalid Google OAuth credentials'}, status=400)
        except OSError:
            return JsonResponse({'success': False, 'error': 'Unable to save credentials'}, status=500)

    return JsonResponse({'success': False, 'error': 'No file uploaded'}, status=400)


@configuration_access
@require_POST
def clear_token(request, config_id):
    """Clear one connection's stored OAuth token"""
    config = configuration(config_id)
    try:
        token_path(config.site_connection_id).unlink(missing_ok=True)
        messages.success(request, 'Token cleared successfully. Please re-authenticate.')
    except Exception as e:
        messages.error(request, f'Failed to clear token: {str(e)}')
    return redirect('admin:sites_googledriveconfig_change', config.pk)
