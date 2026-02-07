from django.contrib import admin, messages
from django.urls import reverse
from django.utils.html import format_html
from django.http import HttpResponseRedirect
from .models import SiteConnection, GoogleDriveConfig


class GoogleDriveConfigInline(admin.StackedInline):
    model = GoogleDriveConfig
    can_delete = False
    verbose_name_plural = 'Google Drive Configuration'


@admin.register(GoogleDriveConfig)
class GoogleDriveConfigAdmin(admin.ModelAdmin):
    list_display = ['site_connection', 'folder_id', 'include_subfolders', 'auth_status']
    readonly_fields = ['auth_status', 'test_connection_button']
    
    def auth_status(self, obj):
        """Check if authentication is working"""
        try:
            from .services import GoogleDriveService
            service = GoogleDriveService(obj.credentials_file)
            return format_html('<span style="color: green;">✓ Authenticated</span>')
        except Exception:
            return format_html('<span style="color: red;">✗ Not Authenticated</span>')
    auth_status.short_description = 'Authentication Status'
    
    def test_connection_button(self, obj):
        """Add test connection button"""
        return format_html(
            '<button type="button" onclick="testConnection()" class="button">Test Connection</button>'
            '<div id="test-result" style="margin-top: 10px;"></div>'
            '<script>'
            'function testConnection() {'
            '  fetch("/sites/test-connection/")'
            '    .then(response => response.json())'
            '    .then(data => {'
            '      const result = document.getElementById("test-result");'
            '      if (data.success) {'
            '        result.innerHTML = "<span style=\\"color: green;\\">✓ " + data.message + "</span>";'
            '      } else {'
            '        result.innerHTML = "<span style=\\"color: red;\\">✗ " + data.error + "</span>";'
            '      }'
            '    })'
            '    .catch(error => {'
            '      document.getElementById("test-result").innerHTML = "<span style=\\"color: red;\\">✗ Error: " + error + "</span>";'
            '    });'
            '}'
            '</script>'
        )
    test_connection_button.short_description = 'Test Connection'
    
    def changelist_view(self, request, extra_context=None):
        """Add custom buttons to changelist"""
        extra_context = extra_context or {}
        extra_context['custom_buttons'] = [
            {
                'url': reverse('authenticate_google_drive'),
                'label': 'Authenticate Google Drive',
                'class': 'addlink'
            },
            {
                'url': reverse('clear_token'),
                'label': 'Clear Token',
                'class': 'deletelink'
            }
        ]
        return super().changelist_view(request, extra_context)


@admin.register(SiteConnection)
class SiteConnectionAdmin(admin.ModelAdmin):
    list_display = ['name', 'site_type', 'is_active', 'created_at', 'updated_at']
    list_filter = ['site_type', 'is_active']
    search_fields = ['name']
    inlines = [GoogleDriveConfigInline]
    actions = ['authenticate_drive', 'download_images']

    def get_inline_instances(self, request, obj=None):
        if obj and obj.site_type == 'google_drive':
            return super().get_inline_instances(request, obj)
        return []
    
    def authenticate_drive(self, request, queryset):
        """Custom action to authenticate Google Drive"""
        for connection in queryset.filter(site_type='google_drive'):
            try:
                from .services import GoogleDriveService
                config = connection.googledriveconfig
                service = GoogleDriveService(config.credentials_file)
                messages.success(request, f'Authenticated {connection.name} successfully!')
            except Exception as e:
                messages.error(request, f'Failed to authenticate {connection.name}: {str(e)}')
    authenticate_drive.short_description = 'Authenticate selected Google Drive connections'
    
    def download_images(self, request, queryset):
        """Custom action to download images"""
        for connection in queryset.filter(site_type='google_drive'):
            try:
                from django.core.management import call_command
                call_command('download_images')
                messages.success(request, f'Images downloaded for {connection.name}!')
            except Exception as e:
                messages.error(request, f'Failed to download images for {connection.name}: {str(e)}')
    download_images.short_description = 'Download images for selected connections'
