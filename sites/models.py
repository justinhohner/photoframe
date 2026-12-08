from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver


class SiteConnection(models.Model):
    name = models.CharField(max_length=100)
    site_type = models.CharField(max_length=50, choices=[
        ('google_drive', 'Google Drive'),
    ])
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.name} ({self.get_site_type_display()})"


class GoogleDriveConfig(models.Model):
    site_connection = models.OneToOneField(SiteConnection, on_delete=models.CASCADE)
    folder_id = models.CharField(max_length=255, help_text="Google Drive folder ID")
    include_subfolders = models.BooleanField(default=True)

    def __str__(self):
        return f"Google Drive config for {self.site_connection.name}"


class CatalogueSync(models.Model):
    """Per-connection Drive change cursor and resumable inventory progress."""

    class Inventory(models.TextChoices):
        NONE = 'none', 'Not started'
        RUNNING = 'running', 'Running'
        COMPLETE = 'complete', 'Complete'

    connection = models.OneToOneField(SiteConnection, on_delete=models.CASCADE, related_name='catalogue_sync')
    change_token = models.CharField(max_length=255, blank=True)
    inventory_state = models.CharField(max_length=16, choices=Inventory.choices, default=Inventory.NONE)
    inventory_generation = models.PositiveIntegerField(default=0)
    full_inventory = models.BooleanField(default=False)
    folder_queue = models.JSONField(default=list)
    page_token = models.CharField(max_length=1024, blank=True)
    inventory_completed_at = models.DateTimeField(null=True, blank=True)
    changes_applied_at = models.DateTimeField(null=True, blank=True)
    last_success_at = models.DateTimeField(null=True, blank=True)
    last_failure_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=255, blank=True)
    failure_count = models.PositiveIntegerField(default=0)
    retry_after = models.DateTimeField(null=True, blank=True)


class CatalogueFolder(models.Model):
    """A Drive folder seen inside or near a connection's selected folder tree."""

    connection = models.ForeignKey(SiteConnection, on_delete=models.CASCADE, related_name='catalogue_folders')
    drive_id = models.CharField(max_length=255)
    name = models.TextField()
    parent_id = models.CharField(max_length=255, blank=True)
    available = models.BooleanField(default=True)
    inventory_generation = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['connection', 'drive_id'], name='unique_catalogue_folder')]


class CatalogueEntry(models.Model):
    """Remote image metadata, identified by connection and Drive file ID rather than filename."""

    class State(models.TextChoices):
        PENDING = 'pending', 'Pending preparation'
        READY = 'ready', 'Ready'
        FAILED = 'failed', 'Failed'
        EVICTED = 'evicted', 'Evicted from the cache'

    connection = models.ForeignKey(SiteConnection, on_delete=models.CASCADE, related_name='catalogue_entries')
    drive_id = models.CharField(max_length=255)
    name = models.TextField()
    mime_type = models.CharField(max_length=100)
    content_version = models.CharField(max_length=255, blank=True)
    size = models.BigIntegerField(null=True, blank=True)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    rotation = models.SmallIntegerField(null=True, blank=True)
    parent_id = models.CharField(max_length=255, blank=True)
    available = models.BooleanField(default=True)
    state = models.CharField(max_length=16, choices=State.choices, default=State.PENDING)
    # The prepared copy currently on disk, kept until a replacement is ready.
    prepared_key = models.CharField(max_length=64, blank=True)
    prepared_settings = models.CharField(max_length=64, blank=True)
    prepared_bytes = models.BigIntegerField(null=True, blank=True)
    error = models.CharField(max_length=255, blank=True)
    attempts = models.PositiveIntegerField(default=0)
    retry_after = models.DateTimeField(null=True, blank=True)
    # Playback marks the photo it shows and the one it preloads; eviction skips them until this passes.
    last_shown_at = models.DateTimeField(null=True, blank=True)
    protected_until = models.DateTimeField(null=True, blank=True)
    favourite = models.BooleanField(default=False)
    hidden = models.BooleanField(default=False, help_text='Never shown on any screen, and not downloaded')
    inventory_generation = models.PositiveIntegerField(default=0)
    discovered_at = models.DateTimeField(auto_now_add=True)
    content_changed_at = models.DateTimeField()
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['connection', 'drive_id'], name='unique_catalogue_entry')]
        indexes = [models.Index(fields=['connection', 'available', 'state'], name='catalogue_work'),
                   models.Index(fields=['connection', 'parent_id'], name='catalogue_parent')]



class CachePolicy(models.Model):
    """The single, admin-editable policy for which photos the cache holds and how fast it changes."""

    class Rule(models.TextChoices):
        FULL = 'full', 'Rotate through the whole library'
        GRADUAL = 'gradual', 'Keep the current photos and add new ones'
        FAVOURITES = 'favourites', 'Favourites only'

    rule = models.CharField(
        max_length=16, choices=Rule.choices, default=Rule.FULL,
        help_text='Rotating through the whole library downloads photos again after they were removed to make room, '
                  'within the daily download and replacement limits. Gradual never downloads a removed photo again.')
    daily_replacement_percent = models.PositiveSmallIntegerField(
        default=10, validators=[MaxValueValidator(100)],
        help_text='Share of the cached photos that may be swapped for others each day (0 turns rotation off)')
    daily_download_bytes = models.BigIntegerField(
        default=1_000_000_000, validators=[MinValueValidator(0)],
        help_text='Daily download allowance in bytes, failed and partial downloads included')
    day_timezone = models.CharField(max_length=64, default='America/Chicago',
                                    help_text='The download and replacement allowances reset at midnight here')
    new_uploads_first = models.BooleanField(default=True,
                                            help_text='Prepare photos added since the first full scan before others')
    # Blank means the installation default from settings, which the admin form shows.
    cache_bytes = models.BigIntegerField(null=True, blank=True, validators=[MinValueValidator(50_000_000)],
                                         help_text='Space for prepared photo copies (at least 50 MB)')
    reserve_bytes = models.BigIntegerField(null=True, blank=True, validators=[MinValueValidator(500_000_000)],
                                           help_text='Free disk space always left untouched (at least 500 MB)')
    display_width = models.PositiveIntegerField(null=True, blank=True,
                                                validators=[MinValueValidator(320), MaxValueValidator(3840)])
    display_height = models.PositiveIntegerField(null=True, blank=True,
                                                 validators=[MinValueValidator(240), MaxValueValidator(2160)])
    fit_mode = models.CharField(max_length=8, blank=True, choices=[('fit', 'Fit with black bars'),
                                                                   ('crop', 'Crop to fill the screen')])
    sync_interval_seconds = models.PositiveIntegerField(
        null=True, blank=True, validators=[MinValueValidator(15), MaxValueValidator(86400)],
        help_text='Seconds between Drive change checks (15 seconds to 1 day)')

    class Meta:
        verbose_name = verbose_name_plural = 'Cache policy'

    def __str__(self):
        return 'Cache policy'

    @classmethod
    def current(cls):
        policy, _ = cls.objects.get_or_create(pk=1)
        return policy

    def clean(self):
        try:
            ZoneInfo(self.day_timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValidationError({'day_timezone': 'Unknown time zone'})
        if (self.display_width is None) != (self.display_height is None):
            raise ValidationError({'display_height': 'Set both screen width and height, or neither'})
        if self.rule == self.Rule.FAVOURITES and not CatalogueEntry.objects.filter(favourite=True).exists():
            raise ValidationError({'rule': 'Mark at least one favourite photo before choosing favourites only'})

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)


class DownloadDay(models.Model):
    """What preparation downloaded and replaced on one day, counted in the policy time zone."""
    day = models.DateField(unique=True)
    downloaded_bytes = models.BigIntegerField(default=0)
    replacements = models.PositiveIntegerField(default=0)


@receiver(post_delete, sender=SiteConnection)
def remove_deleted_connection_credentials(sender, instance, **kwargs):
    from sites.credentials import remove_connection_credentials
    remove_connection_credentials(instance.pk)
