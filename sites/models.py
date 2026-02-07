from django.db import models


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
    credentials_file = models.CharField(max_length=255, blank=True, help_text="Path to credentials JSON file")

    def __str__(self):
        return f"Google Drive config for {self.site_connection.name}"
