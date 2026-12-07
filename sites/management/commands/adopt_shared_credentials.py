# ABOUTME: One-time move of the old shared Drive token and client file into the only connection.
# ABOUTME: Validates both files first and never overwrites a connection's own credentials.
import json
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from sites.credentials import client_path, load_token, save_private_file, token_path, validate_client_config
from sites.models import GoogleDriveConfig


class Command(BaseCommand):
    help = 'Move the pre-#5 shared token.json and credentials.json into the single Drive connection'

    def handle(self, *args, **options):
        data = Path(settings.DATA_DIR)
        shared = [(data / 'token.json', token_path), (data / 'credentials.json', client_path)]
        shared = [(source, target) for source, target in shared if source.exists()]
        if not shared:
            self.stdout.write('No shared credentials to move')
            return
        configurations = list(GoogleDriveConfig.objects.select_related('site_connection'))
        if len(configurations) != 1:
            raise CommandError(f'Expected exactly one Google Drive connection, found {len(configurations)}')
        connection = configurations[0].site_connection
        moves = [(source, target(connection.id)) for source, target in shared]
        for source, destination in moves:
            if destination.exists():
                raise CommandError(f'Connection {connection.name} already has {source.name}')
            try:
                if source.name == 'token.json':
                    load_token(source)
                else:
                    validate_client_config(json.loads(source.read_bytes()))
            except (ValueError, UnicodeDecodeError) as error:
                raise CommandError(f'{source.name}: {error}') from None
        for source, destination in moves:
            save_private_file(destination, source.read_bytes())
            source.unlink()
        names = ' and '.join(source.name for source, _ in moves)
        self.stdout.write(f'Moved shared {names} to connection {connection.name}')
