# ABOUTME: Prepares display-sized JPEG copies of catalogued Drive photos, one photo at a time.
# ABOUTME: Picks work by the cache policy, within the cache, disk, download and replacement limits.
import fcntl
import hashlib
import math
import os
import re
import shutil
import warnings
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.db.models import Avg, Case, F, OuterRef, Q, Subquery, Sum, Value, When
from django.utils import timezone
from googleapiclient.errors import HttpError
from PIL import Image, ImageOps, UnidentifiedImageError

from sites.connections import describe
from sites.models import CachePolicy, CatalogueEntry, CatalogueSync, DownloadDay, GoogleDriveConfig
from sites.services import SourceTooLarge

FORMATS = frozenset(['JPEG', 'PNG', 'WEBP', 'GIF', 'BMP', 'TIFF', 'MPO'])
SAFE_NAME = re.compile(r'[A-Za-z0-9_-]{1,255}')
RECIPE = 'v1'
DEFAULT_OUTPUT_BYTES = 300_000


class PermanentFailure(ValueError):
    """The photo itself cannot be prepared; retrying the same content will not help."""


@dataclass
class Outcome:
    status: str
    entry: CatalogueEntry | None = None
    error: str = ''


def defaults():
    """The installation's settings, used wherever the admin cache policy leaves a value blank."""
    width, height = getattr(settings, 'PHOTOFRAME_DISPLAY_SIZE', (1024, 768))
    return {
        'size': (int(width), int(height)),
        'mode': getattr(settings, 'PHOTOFRAME_FIT_MODE', 'fit'),
        'cache_bytes': int(getattr(settings, 'PHOTOFRAME_CACHE_BYTES', 2_000_000_000)),
        'reserve_bytes': int(getattr(settings, 'PHOTOFRAME_RESERVE_BYTES', 5_000_000_000)),
    }


def options(policy=None):
    policy = policy or CachePolicy.current()
    base = defaults()
    size = (policy.display_width, policy.display_height) if policy.display_width else base['size']
    mode = policy.fit_mode or base['mode']
    if mode not in ('fit', 'crop'):
        raise ValueError('PHOTOFRAME_FIT_MODE must be fit or crop')
    return {
        'size': size,
        'mode': mode,
        'quality': int(getattr(settings, 'PHOTOFRAME_JPEG_QUALITY', 85)),
        'max_pixels': int(getattr(settings, 'PHOTOFRAME_MAX_SOURCE_PIXELS', 50_000_000)),
        'max_bytes': int(getattr(settings, 'PHOTOFRAME_MAX_SOURCE_BYTES', 60_000_000)),
        'cache_bytes': base['cache_bytes'] if policy.cache_bytes is None else policy.cache_bytes,
        'reserve_bytes': base['reserve_bytes'] if policy.reserve_bytes is None else policy.reserve_bytes,
        'chunk': int(getattr(settings, 'PHOTOFRAME_DOWNLOAD_CHUNK_BYTES', 1024 * 1024)),
    }


def fingerprint(current):
    """Identifies the output recipe; changing any of these prepares every photo again."""
    width, height = current['size']
    return f"{RECIPE}-{width}x{height}-{current['mode']}-q{current['quality']}"


def prepared_root():
    return Path(settings.DATA_DIR) / 'prepared'


def working_directory():
    return Path(settings.DATA_DIR) / 'preparing'


def prepared_file(entry):
    """The published display copy for an entry, or None if it has none yet."""
    if not entry.prepared_key:
        return None
    return prepared_root() / str(entry.connection_id) / f'{entry.drive_id}-{entry.prepared_key}.jpg'


@contextmanager
def preparation_lock():
    path = Path(settings.DATA_DIR) / 'preparation.lock'
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, 'a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def cleanup():
    """Remove interrupted work and published files that no catalogue entry refers to."""
    _empty(working_directory())
    root = prepared_root()
    if not root.exists():
        return
    referenced = {prepared_file(entry) for entry in CatalogueEntry.objects.exclude(prepared_key='')}
    for path in root.glob('*/*'):
        if path not in referenced:
            path.unlink()


def _empty(directory):
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    for path in directory.iterdir():
        shutil.rmtree(path) if path.is_dir() and not path.is_symlink() else path.unlink()


def render(source, destination, current):
    """Decode one photo within the limits and write a display-sized JPEG."""
    width, height = current['size']
    with warnings.catch_warnings():
        warnings.simplefilter('error', Image.DecompressionBombWarning)
        try:
            with Image.open(source) as image:
                if image.format not in FORMATS:
                    raise PermanentFailure('Unsupported image format')
                if image.width * image.height > current['max_pixels']:
                    raise PermanentFailure(f"Photo has more than {current['max_pixels'] / 1_000_000:g} megapixels")
                rotated = image.getexif().get(0x0112) in (5, 6, 7, 8)
                if image.format in ('JPEG', 'MPO'):
                    # Reduced JPEG decoding: never smaller than the screen in either direction.
                    image.draft('RGB', (height, width) if rotated else (width, height))
                image.load()
                upright = ImageOps.exif_transpose(image)
                if upright.mode in ('RGBA', 'LA', 'P', 'PA'):
                    upright = upright.convert('RGBA')
                    background = Image.new('RGB', upright.size, (0, 0, 0))
                    background.paste(upright, mask=upright.getchannel('A'))
                    upright = background
                elif upright.mode != 'RGB':
                    upright = upright.convert('RGB')
                if current['mode'] == 'crop':
                    result = ImageOps.fit(upright, (width, height), Image.LANCZOS)
                else:
                    result = ImageOps.pad(upright, (width, height), Image.LANCZOS, color=(0, 0, 0))
        except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, SyntaxError):
            raise PermanentFailure('Not a readable image') from None
        except OSError as error:
            if 'truncated' in str(error) or 'cannot identify' in str(error) or 'broken' in str(error):
                raise PermanentFailure('Not a readable image') from None
            raise
    with open(destination, 'wb') as handle:
        result.save(handle, 'JPEG', quality=current['quality'])
        handle.flush()
        os.fsync(handle.fileno())


def policy_day(now, policy=None):
    """The date whose allowances apply at this moment; days start at midnight in the policy time zone."""
    policy = policy or CachePolicy.current()
    return timezone.localtime(now, ZoneInfo(policy.day_timezone)).date()


def _candidates(current, now, policy):
    """Photos waiting for a copy, in the order the policy prepares them."""
    active = GoogleDriveConfig.objects.filter(site_connection__is_active=True).values('site_connection_id')
    stale = Q(state=CatalogueEntry.State.READY) & ~Q(prepared_settings=fingerprint(current))
    wanted = Q(state=CatalogueEntry.State.PENDING) | stale
    if policy.rule != CachePolicy.Rule.GRADUAL:
        # Rotation brings back photos that were evicted to make room, least recently shown first.
        wanted |= Q(state=CatalogueEntry.State.EVICTED)
    waiting = Q(retry_after__isnull=False) & Q(retry_after__gt=now)
    entries = (CatalogueEntry.objects.filter(available=True, hidden=False, connection_id__in=active)
               .filter(wanted).exclude(waiting))
    if policy.rule == CachePolicy.Rule.FAVOURITES:
        entries = entries.filter(favourite=True)
    order = [Case(When(state=CatalogueEntry.State.EVICTED, then=Value(1)), default=Value(0))]
    if policy.new_uploads_first:
        finished = CatalogueSync.objects.filter(connection_id=OuterRef('connection_id')).values('inventory_completed_at')
        upload = Q(discovered_at__gt=Subquery(finished[:1])) & ~Q(state=CatalogueEntry.State.EVICTED)
        order.insert(0, Case(When(upload, then=Value(0)), default=Value(1)))
    return entries.order_by(*order, F('last_shown_at').asc(nulls_first=True), 'discovered_at', 'id')


def _eviction_order(policy):
    """Least valuable copies first: hidden photos, ordinary ones under favourites only, then the longest since shown."""
    order = [F('last_shown_at').asc(nulls_last=True), 'id']
    if policy.rule == CachePolicy.Rule.FAVOURITES:
        order.insert(0, 'favourite')
    return [F('hidden').desc()] + order


def _unprotected(now):
    return Q(protected_until__isnull=True) | Q(protected_until__lte=now)


def _remove(entry, now):
    """Evict one copy unless playback protected it meanwhile. Returns whether it was removed."""
    path = prepared_file(entry)
    changed = CatalogueEntry.objects.filter(pk=entry.pk, prepared_key=entry.prepared_key).filter(
        _unprotected(now)).update(prepared_key='', prepared_settings='', prepared_bytes=None,
                                  state=CatalogueEntry.State.EVICTED, updated_at=timezone.now())
    if changed:
        path.unlink(missing_ok=True)
    return bool(changed)


def _rotate(entry, current, policy, ledger, now):
    """Make room for entry by replacing shown photos, within the day's replacement pace."""
    published = CatalogueEntry.objects.exclude(prepared_key='')
    percent = policy.daily_replacement_percent
    allowance = max(1, math.ceil(published.count() * percent / 100)) if percent else 0
    # Only photos that have been on screen are replaced, so every new copy gets its turn first.
    victims = published.exclude(pk=entry.pk).filter(_unprotected(now), last_shown_at__isnull=False)
    while ledger.replacements < allowance:
        victim = victims.order_by(*_eviction_order(policy)).first()
        if victim is None:
            return 'cache full'
        if _remove(victim, now):
            DownloadDay.objects.filter(pk=ledger.pk).update(replacements=F('replacements') + 1)
            ledger.replacements += 1
        refusal = _admission(entry, current)
        if refusal != 'cache full':
            return refusal
    return 'replacement limit'


def _over_allowance(entry, policy, ledger):
    used, cap = ledger.downloaded_bytes, policy.daily_download_bytes
    return used >= cap or bool(entry.size and used + entry.size > cap)


def _admission(entry, current):
    """Why this job cannot start now, or '' when the cache budget and disk reserve allow it."""
    published = CatalogueEntry.objects.exclude(prepared_key='')
    used = published.aggregate(total=Sum('prepared_bytes'))['total'] or 0
    estimate = int(published.aggregate(size=Avg('prepared_bytes'))['size'] or DEFAULT_OUTPUT_BYTES)
    replacing = entry.prepared_bytes or 0
    if used - replacing + estimate > current['cache_bytes']:
        return 'cache full'
    source = entry.size if entry.size else current['max_bytes']
    root = Path(settings.DATA_DIR)
    root.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(root).free - source - 2 * estimate < current['reserve_bytes']:
        return 'low disk'
    return ''


def evict(now=None):
    """Remove the least recently shown copies until the cache is within budget.

    Copies that playback is showing or preloading stay. Returns how many copies were removed.
    """
    now = now or timezone.now()
    policy = CachePolicy.current()
    budget = options(policy)['cache_bytes']
    published = CatalogueEntry.objects.exclude(prepared_key='')
    used = published.aggregate(total=Sum('prepared_bytes'))['total'] or 0
    removed = 0
    if used <= budget:
        return 0
    # Photos never shown go last, so a copy prepared moments ago is not thrown away unseen.
    candidates = published.filter(_unprotected(now)).order_by(*_eviction_order(policy))
    for entry in candidates.iterator():
        if used <= budget:
            break
        if _remove(entry, now):
            used -= entry.prepared_bytes or 0
            removed += 1
    return removed


def _retry_delay(attempts):
    base = float(getattr(settings, 'PHOTOFRAME_PREPARATION_RETRY_SECONDS', 60))
    limit = float(getattr(settings, 'PHOTOFRAME_PREPARATION_RETRY_LIMIT_SECONDS', 6 * 3600))
    return timedelta(seconds=min(base * 2 ** (attempts - 1), limit))


def prepare_next(service_factory, now=None):
    """Prepare the next waiting photo, if the cache admits it. Only one job runs at a time."""
    with preparation_lock() as acquired:
        if not acquired:
            return Outcome('busy')
        now = now or timezone.now()
        policy = CachePolicy.current()
        current = options(policy)
        evict(now)
        entry = _candidates(current, now, policy).select_related('connection').first()
        if entry is None:
            return Outcome('idle')
        if entry.size and entry.size > current['max_bytes']:
            return _fail(entry, str(SourceTooLarge(current['max_bytes'])))
        if not SAFE_NAME.fullmatch(entry.drive_id):
            return _fail(entry, 'Unsupported Drive file identity')
        ledger, _ = DownloadDay.objects.get_or_create(day=policy_day(now, policy))
        if _over_allowance(entry, policy, ledger):
            return Outcome('download limit', entry)
        refusal = _admission(entry, current)
        if refusal == 'cache full' and entry.state != CatalogueEntry.State.READY:
            refusal = _rotate(entry, current, policy, ledger, now)
        if refusal:
            return Outcome(refusal, entry)
        work = working_directory()
        _empty(work)
        version, recipe = entry.content_version, fingerprint(current)
        source, output = work / 'source', work / 'output.jpg'
        try:
            configuration = GoogleDriveConfig.objects.get(site_connection_id=entry.connection_id)
            service = service_factory(configuration)
            service.stream_file(entry.drive_id, source, current['max_bytes'], current['chunk'])
            render(source, output, current)
            return _publish(entry, version, recipe, output)
        except (PermanentFailure, SourceTooLarge) as error:
            return _fail(entry, str(error))
        except Exception as error:
            return _retry(entry, now, error)
        finally:
            if source.exists():
                # Every byte fetched counts, including partial and failed transfers.
                DownloadDay.objects.filter(pk=ledger.pk).update(
                    downloaded_bytes=F('downloaded_bytes') + source.stat().st_size)
            _empty(work)


def _publish(entry, version, recipe, output):
    key = hashlib.sha256(f'{version}|{recipe}'.encode()).hexdigest()[:16]
    with transaction.atomic():
        latest = CatalogueEntry.objects.select_for_update().get(pk=entry.pk)
        if latest.content_version != version or not latest.available:
            return Outcome('stale', latest)
        previous = prepared_file(latest)
        latest.prepared_key = key
        destination = prepared_file(latest)
        destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        output.chmod(0o600)
        os.replace(output, destination)
        latest.prepared_settings = recipe
        latest.prepared_bytes = destination.stat().st_size
        latest.state = CatalogueEntry.State.READY
        latest.error, latest.attempts, latest.retry_after = '', 0, None
        latest.save(update_fields=['prepared_key', 'prepared_settings', 'prepared_bytes', 'state',
                                   'error', 'attempts', 'retry_after', 'updated_at'])
    if previous and previous != destination:
        previous.unlink(missing_ok=True)
    return Outcome('prepared', latest)


def _fail(entry, message):
    CatalogueEntry.objects.filter(pk=entry.pk, content_version=entry.content_version).update(
        state=CatalogueEntry.State.FAILED, error=message[:255], retry_after=None, updated_at=timezone.now())
    entry.refresh_from_db()
    return Outcome('failed', entry, message)


def _retry(entry, now, error):
    message = describe(error)
    if isinstance(error, HttpError) and error.resp.status in (403, 404):
        message = f'Drive refused the download (HTTP {error.resp.status})'
    attempts = entry.attempts + 1
    CatalogueEntry.objects.filter(pk=entry.pk).update(
        attempts=attempts, error=message[:255], retry_after=now + _retry_delay(attempts), updated_at=timezone.now())
    entry.refresh_from_db()
    return Outcome('retry', entry, message)
