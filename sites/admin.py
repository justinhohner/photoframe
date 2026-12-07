# ABOUTME: Admin pages for Drive connections, the cache policy with its status panel, and the photo library.
# ABOUTME: Rendering reads only the database and local files; nothing here downloads or prepares photos.
from django import forms
from django.contrib import admin, messages
from django.contrib.humanize.templatetags.humanize import naturaltime
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.template.defaultfilters import filesizeformat
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join
from .credentials import credential_status
from .models import CachePolicy, CatalogueEntry, SiteConnection, GoogleDriveConfig

MB = 1_000_000


class Megabytes(forms.IntegerField):
    """Shows and accepts a byte count in megabytes (1 MB = 1,000,000 bytes)."""

    def prepare_value(self, value):
        return value // MB if isinstance(value, int) else value

    def clean(self, value):
        number = super().clean(value)
        return None if number is None else number * MB


class CachePolicyForm(forms.ModelForm):
    daily_download_bytes = Megabytes(label='Daily download allowance (MB)', min_value=0,
                                     help_text='Failed and partial downloads count too')
    cache_bytes = Megabytes(label='Prepared photo space (MB)', min_value=50, required=False)
    reserve_bytes = Megabytes(label='Free disk space to keep (MB)', min_value=500, required=False)

    class Meta:
        model = CachePolicy
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from .preparation import defaults
        base = defaults()
        width, height = base['size']
        installed = {'cache_bytes': f"{base['cache_bytes'] // MB} MB", 'reserve_bytes': f"{base['reserve_bytes'] // MB} MB",
                     'display_width': f'{width}', 'display_height': f'{height}', 'fit_mode': base['mode'],
                     'sync_interval_seconds': 'the interval the sync service was started with'}
        for name, value in installed.items():
            field = self.fields[name]
            hint = f'Blank uses the installation default: {value}.'
            field.help_text = f'{field.help_text}. {hint}' if field.help_text else hint
        self.fields['display_width'].label, self.fields['display_height'].label = 'Screen width', 'Screen height'
        self.fields['fit_mode'].help_text += ' Changing the screen size or fit prepares every photo again, within the daily limits.'


@admin.register(CachePolicy)
class CachePolicyAdmin(admin.ModelAdmin):
    """One policy row: the list page opens it directly, and it cannot be added or deleted."""
    form = CachePolicyForm
    readonly_fields = ['status']
    fieldsets = [
        ('Status', {'fields': ['status']}),
        ('Which photos', {'fields': ['rule', 'new_uploads_first']}),
        ('Daily limits', {'fields': ['daily_replacement_percent', 'daily_download_bytes', 'day_timezone']}),
        ('Storage', {'fields': ['cache_bytes', 'reserve_bytes']}),
        ('Screen', {'fields': ['display_width', 'display_height', 'fit_mode']}),
        ('Drive', {'fields': ['sync_interval_seconds']}),
    ]

    def changelist_view(self, request, extra_context=None):
        return redirect(reverse('admin:sites_cachepolicy_change', args=[CachePolicy.current().pk]))

    def change_view(self, request, object_id, form_url='', extra_context=None):
        CachePolicy.current()  # The single row exists from first use, with the approved defaults.
        return super().change_view(request, object_id, form_url, extra_context)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def status(self, obj):
        from .status import cache_status
        return status_table(cache_status())
    status.short_description = 'Current state'


def _size(value):
    return 'unknown' if value is None else filesizeformat(value)


def status_table(status):
    cache, queue, catalogue = status['cache'], status['queue'], status['catalogue']
    disk, today = status['disk'], status['today']
    average = _size(cache['average']) + ('' if cache['average_observed'] else ' (estimate, no copies yet)')
    library = reverse('admin:sites_catalogueentry_changelist')
    rows = [
        ('Prepared photos', f"{cache['ready']} photos using {_size(cache['used'])} of {_size(cache['budget'])}"),
        ('Average copy', average),
        ('Waiting to prepare', f"{queue['waiting']} photos, about {_size(queue['estimated_bytes'])} (estimate)"),
        ('Failed / retrying / evicted', f"{queue['failed']} / {queue['retrying']} / {queue['evicted']}"),
        ('Known in Drive', f"{catalogue['known']} photos" + ('' if catalogue['complete'] else
                                                              ' (scan not finished, so this count is partial)')),
        ('Originals in Drive', f"{_size(catalogue['remote_bytes'])} for the {catalogue['sizes_known']} photos with a "
                               'known size; these stay in Drive and are not all on the frame'),
        ('Local catalogue database', _size(catalogue['metadata_bytes'])),
        ('Favourites', f"{catalogue['favourites']} marked"),
        ('Free disk space', f"{_size(disk['free'])}, keeping {_size(disk['reserve'])} free, "
                            f"{_size(disk['headroom'])} headroom"),
        ('Downloaded today', f"{_size(today['downloaded'])} of {_size(today['cap'])}"),
        ('Replaced today', f"{today['replacements']} of {today['allowance']}"),
    ]
    for connection in status['connections']:
        if connection['error']:
            state = f"Failing: {connection['error']}"
        elif connection['last_success']:
            state = f"Synchronized {naturaltime(connection['last_success'])}"
        else:
            state = 'Never synchronized'
        rows.append((f"Drive: {connection['name']}", state if connection['active'] else 'Paused'))
    body = format_html_join('', '<tr><th scope="row">{}</th><td>{}</td></tr>', rows)
    return format_html('<table class="cache-status">{}</table><p><a href="{}?favourite__exact=1">Favourites</a> · '
                       '<a href="{}">Photo library</a></p>', body, library, library)


class CatalogueEntryForm(forms.ModelForm):
    class Meta:
        model = CatalogueEntry
        fields = ['favourite']

    def clean_favourite(self):
        favourite = self.cleaned_data['favourite']
        if self.instance.favourite and not favourite and _last_favourites({self.instance.pk}):
            raise ValidationError('Favourites only is on, so at least one favourite must stay marked')
        return favourite


class FavouritesFormSet(forms.BaseModelFormSet):
    """Checks a whole page of favourite changes together, so one save cannot unmark every favourite."""

    def clean(self):
        super().clean()
        unmarking = {form.instance.pk for form in self.forms
                     if form.cleaned_data and 'favourite' in form.changed_data and not form.cleaned_data['favourite']}
        marking = any(form.cleaned_data.get('favourite') for form in self.forms if 'favourite' in form.changed_data)
        if unmarking and not marking and _last_favourites(unmarking):
            raise ValidationError('Favourites only is on, so at least one favourite must stay marked')


def _last_favourites(unmarking):
    """Whether unmarking these entries would leave no favourite while the policy plays favourites only."""
    if CachePolicy.current().rule != CachePolicy.Rule.FAVOURITES:
        return False
    return not CatalogueEntry.objects.filter(favourite=True).exclude(pk__in=unmarking).exists()


@admin.register(CatalogueEntry)
class CatalogueEntryAdmin(admin.ModelAdmin):
    """The photo library as catalogued from Drive. Only the favourite mark can be changed here."""
    form = CatalogueEntryForm
    list_display = ['preview', 'name', 'connection', 'state', 'favourite', 'last_shown_at']
    list_display_links = ['name']
    list_editable = ['favourite']
    list_filter = ['favourite', 'state', 'connection']
    search_fields = ['name']
    list_per_page = 50
    list_select_related = ['connection']
    actions = ['mark_favourite', 'unmark_favourite']
    fields = ['preview', 'name', 'connection', 'state', 'favourite', 'error', 'last_shown_at', 'content_changed_at']
    readonly_fields = ['preview', 'name', 'connection', 'state', 'error', 'last_shown_at', 'content_changed_at']

    def get_queryset(self, request):
        return super().get_queryset(request).filter(available=True)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_changelist_form(self, request, **kwargs):
        return super().get_changelist_form(request, form=CatalogueEntryForm, **kwargs)

    def get_changelist_formset(self, request, **kwargs):
        return super().get_changelist_formset(request, formset=FavouritesFormSet, **kwargs)

    def get_urls(self):
        return [path('<int:identity>/copy/<slug:key>/', self.admin_site.admin_view(self.copy_view),
                     name='sites_catalogueentry_copy')] + super().get_urls()

    def copy_view(self, request, identity, key):
        """The prepared copy for staff, without counting as shown or protecting it from eviction."""
        from .preparation import prepared_file
        entry = CatalogueEntry.objects.filter(pk=identity, prepared_key=key).exclude(prepared_key='').first()
        path = prepared_file(entry) if entry else None
        if path is None or not path.is_file():
            raise Http404
        response = FileResponse(open(path, 'rb'), content_type='image/jpeg')
        response['Cache-Control'] = 'private, max-age=86400'
        return response

    def preview(self, obj):
        if not obj.prepared_key:
            return 'Not on the frame'
        url = reverse('admin:sites_catalogueentry_copy', args=[obj.pk, obj.prepared_key])
        return format_html('<img src="{}" alt="" loading="lazy" style="max-width: 120px; max-height: 90px;">', url)
    preview.short_description = 'Preview'

    @admin.action(description='Mark selected photos as favourites')
    def mark_favourite(self, request, queryset):
        count = queryset.update(favourite=True)
        messages.success(request, f'Marked {count} favourite(s)')

    @admin.action(description='Remove selected photos from favourites')
    def unmark_favourite(self, request, queryset):
        if _last_favourites(set(queryset.values_list('pk', flat=True))):
            messages.error(request, 'Favourites only is on, so at least one favourite must stay marked')
            return
        count = queryset.update(favourite=False)
        messages.success(request, f'Removed {count} favourite(s)')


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
