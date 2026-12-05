# ABOUTME: Creates the installation administrator from a password on standard input.
# ABOUTME: Preserves existing administrator credentials on repeated installation.
import sys

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


class Command(BaseCommand):
    help = 'Provision the administrator using an installation password on standard input'
    stealth_options = ('stdin',)

    def add_arguments(self, parser):
        parser.add_argument('--reset-password', action='store_true',
                            help='Set the administrator password from standard input')

    @transaction.atomic
    def handle(self, *args, **options):
        users = get_user_model().objects
        existing = users.filter(username='admin').first()
        if existing:
            if not (existing.is_superuser and existing.is_staff and existing.is_active):
                raise CommandError('Existing admin account is not an active administrator')
            if not options['reset_password']:
                if existing.check_password('admin123'):
                    raise CommandError('Administrator password requires --reset-password')
                self.stdout.write('Administrator already exists; password preserved')
                return

        source = options.get('stdin') or sys.stdin
        password = source.read(4097).rstrip('\r\n')
        if not 16 <= len(password) <= 4096:
            raise CommandError('Installation password must contain 16 to 4096 characters')
        try:
            validate_password(password)
        except ValidationError:
            raise CommandError('Installation password does not meet password requirements') from None
        if existing:
            if existing.check_password(password):
                self.stdout.write('Administrator already exists; password preserved')
                return
            existing.set_password(password)
            existing.save(update_fields=['password'])
        else:
            users.create_superuser(username='admin', password=password)
        self.stdout.write('Administrator provisioned')
