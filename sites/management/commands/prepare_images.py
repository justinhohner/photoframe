# ABOUTME: Prepares display-sized copies of catalogued photos one at a time in the background.
# ABOUTME: Waits when there is no admitted work, stops cleanly on SIGTERM, and reports failures.
import signal
import threading

from django.core.management.base import BaseCommand, CommandError

from sites.preparation import cleanup, prepare_next, preparation_lock
from sites.services import GoogleDriveService

WORKING = ('prepared', 'failed', 'retry', 'stale')


class Command(BaseCommand):
    help = 'Prepare display-sized copies of catalogued Drive photos, one at a time'

    def add_arguments(self, parser):
        parser.add_argument('--interval', type=float, default=30.0,
                            help='Seconds to wait when nothing can be prepared (default 30)')
        parser.add_argument('--once', action='store_true', help='Prepare at most one photo and exit')
        parser.add_argument('--iterations', type=int, help='Stop after this many attempts')

    def handle(self, *args, **options):
        if options['interval'] <= 0:
            raise CommandError('Interval must be positive')
        if options['once']:
            outcome = self.step()
            if outcome.status in ('failed', 'retry'):
                raise CommandError('Photo preparation failed')
            return
        self.stdout.write('Preparing photos one at a time')
        with preparation_lock() as acquired:
            if acquired:
                cleanup()
        stop = threading.Event()
        previous = signal.signal(signal.SIGTERM, lambda *_: stop.set())
        try:
            count = 0
            while not stop.is_set():
                outcome = self.step()
                count += 1
                if options['iterations'] is not None and count >= options['iterations']:
                    return
                if outcome.status not in WORKING:
                    stop.wait(options['interval'])
        finally:
            signal.signal(signal.SIGTERM, previous)

    last = None

    def step(self):
        outcome = prepare_next(GoogleDriveService)
        repeated, self.last = outcome.status == self.last, outcome.status
        entry = outcome.entry
        label = f'{entry.connection.name}: {entry.name}' if entry is not None else ''
        if outcome.status == 'prepared':
            self.stdout.write(f'{label}: prepared ({entry.prepared_bytes} bytes)')
        elif outcome.status in ('failed', 'retry'):
            self.stderr.write(f'{label}: {outcome.error}')
        elif repeated:
            pass
        elif outcome.status in ('cache full', 'low disk', 'download limit', 'replacement limit'):
            self.stdout.write(f'Waiting: {outcome.status}')
        elif outcome.status == 'idle':
            self.stdout.write('Nothing to prepare')
        return outcome
