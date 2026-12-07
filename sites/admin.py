from django.contrib import admin, messages
from django.shortcuts import redirect
from django.urls import reverse
from django.contrib.humanize.templatetags.humanize import naturaltime
from django.utils.html import format_html
from .credentials import credential_status
from .models import CachePolicy, SiteConnection, GoogleDriveConfig


@admin.register(CachePolicy)
class CachePolicyAdmin(admin.ModelAdmin):
    """One policy row: the list page opens it directly, and it cannot be added or deleted."""

    def changelist_view(self, request, extra_context=None):
        return redirect(reverse('admin:sites_cachepolicy_change', args=[CachePolicy.current().pk]))

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class GoogleDriveConfigInline(admin.StackedInline):
    model = GoogleDriveConfig
    can_delete = False
    verbose_name_plural = 'Google Drive Configuration'


@admin.register(GoogleDriveConfig)
class GoogleDriveConfigAdmin(admin.ModelAdmin):
    change_form_template = 'admin/sites/googledriveconfig_change_form.html'
    list_display = ['site_connection', 'folder_id', 'include_subfolders', 'auth_status', 'sync_status']
    readonly_fields = ['auth_status', 'test_connection_button']
    
    def auth_status(self, obj):
        """Report the stored token's state without refreshing it or starting a sign-in"""
        status = credential_status(obj)
        if status.startswith('Authenticated'):
            return format_html('<span style="color: {};">✓ {}</span>', 'green', status)
        return format_html('<span style="color: {};">✗ {}</span>', 'red', status)
    auth_status.short_description = 'Authentication Status'

    def sync_status(self, obj):
        """Last successful catalogue synchronization, or the current sanitized failure"""
        from .models import CatalogueSync
        sync = CatalogueSync.objects.filter(connection_id=obj.site_connection_id).first()
        if sync and sync.failure_count:
            return format_html('<span style="color: {};">✗ Failing: {} (retry {})</span>', 'red',
                               sync.last_error, naturaltime(sync.retry_after))
        if sync and sync.last_success_at:
            return format_html('✓ Synchronized {}', naturaltime(sync.last_success_at))
        return 'Never synchronized'
    sync_status.short_description = 'Drive Sync'
    
    def test_connection_button(self, obj):
        """Add test connection button"""
        return format_html(
            '<button type="button" id="test-connection" class="button">{}</button>'
            '<div id="test-result" style="margin-top: 10px;"></div>',
            'Test Connection',
        )
    test_connection_button.short_description = 'Test Connection'
    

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
                GoogleDriveService(connection.googledriveconfig)
                messages.success(request, f'Authenticated {connection.name} successfully!')
            except Exception as e:
                messages.error(request, f'Failed to authenticate {connection.name}: {str(e)}')
    authenticate_drive.short_description = 'Authenticate selected Google Drive connections'
    
    def download_images(self, request, queryset):
        """Custom action to download images"""
        for connection in queryset.filter(site_type='google_drive'):
            try:
                from django.core.management import call_command
                call_command('download_images', connection=connection.id)
                messages.success(request, f'Images downloaded for {connection.name}!')
            except Exception as e:
                messages.error(request, f'Failed to download images for {connection.name}: {str(e)}')
    download_images.short_description = 'Download images for selected connections'
