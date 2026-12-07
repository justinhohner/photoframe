# ABOUTME: Selects Google Drive connections explicitly for management commands.
# ABOUTME: Skips inactive connections and rejects unknown or inactive explicit selections.
from django.core.management.base import CommandError
from googleapiclient.errors import HttpError

from sites.models import GoogleDriveConfig


def selected_configurations(connection_id=None):
    configurations = GoogleDriveConfig.objects.select_related('site_connection').filter(
        site_connection__site_type='google_drive').order_by('site_connection_id')
    if connection_id is None:
        return list(configurations.filter(site_connection__is_active=True))
    configuration = configurations.filter(site_connection_id=connection_id).first()
    if configuration is None:
        raise CommandError(f'No Google Drive connection {connection_id}')
    if not configuration.site_connection.is_active:
        raise CommandError(f'Connection {connection_id} is inactive')
    return [configuration]


def describe(error):
    """A short failure description without URLs, tokens or remote error bodies."""
    if isinstance(error, HttpError):
        return f'Drive request failed with HTTP {error.resp.status}'
    if isinstance(error, ValueError):
        return str(error).splitlines()[0][:200]
    return f'{type(error).__name__} during synchronization'


def run_per_connection(command, options, operation):
    """Run operation(configuration) for each selected connection and fail visibly if any fail."""
    configurations = selected_configurations(options.get('connection'))
    if not configurations:
        command.stdout.write('No active Google Drive connections')
        return
    failures = 0
    for configuration in configurations:
        name = configuration.site_connection.name
        if len(configurations) > 1:
            command.stdout.write(f'{name}:')
        try:
            operation(configuration)
        except Exception as error:
            failures += 1
            command.stderr.write(f'{name}: {describe(error)}')
    if failures:
        raise CommandError(f'{command.failure_label} failed for {failures} connection(s)')
