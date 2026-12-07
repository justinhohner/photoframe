# ABOUTME: Builds bounded pages of locally playable photos for the slideshow.
# ABOUTME: Lists prepared copies, or the legacy download folder until any prepared copy exists.
import heapq
import os
import re
from pathlib import Path

from django.conf import settings
from django.urls import reverse

from sites.models import CachePolicy, CatalogueEntry, GoogleDriveConfig

LEGACY_SUFFIXES = frozenset(['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'])
CURSOR = re.compile(r'(p):([0-9]{1,18})|(l):([^/\x00]{1,255})')


def playable():
    """Catalogue entries with a published display copy on an active connection."""
    active = GoogleDriveConfig.objects.filter(site_connection__is_active=True).values('site_connection_id')
    return CatalogueEntry.objects.filter(available=True, connection_id__in=active).exclude(prepared_key='')


def page(after=None, limit=20):
    """One page of playable photo URLs and an opaque cursor for the next page, or None at the end."""
    match = CURSOR.fullmatch(after) if after else None
    if after and match is None:
        raise ValueError('Invalid cursor')
    entries = playable()
    if CachePolicy.current().rule == CachePolicy.Rule.FAVOURITES:
        entries = entries.filter(favourite=True)
    ready = entries.count()
    if ready or (match and match.group(1)):
        if match and match.group(1):
            entries = entries.filter(id__gt=int(match.group(2)))
        rows = list(entries.order_by('id').values_list('id', 'prepared_key')[:limit + 1])
        photos = [{'url': reverse('prepared', args=[identity, key])} for identity, key in rows[:limit]]
        following = f'p:{rows[limit - 1][0]}' if len(rows) > limit else None
        return {'photos': photos, 'next': following, 'ready': ready}
    names = _legacy_names(match.group(4) if match else None, limit + 1)
    photos = [{'url': reverse('photo', args=[name])} for name in names[:limit]]
    following = f'l:{names[limit - 1]}' if len(names) > limit else None
    return {'photos': photos, 'next': following, 'ready': 0}


def _legacy_names(after, count):
    folder = Path(settings.DATA_DIR) / 'images'
    if not folder.is_dir():
        return []
    with os.scandir(folder) as entries:
        names = (entry.name for entry in entries
                 if entry.is_file(follow_symlinks=False) and Path(entry.name).suffix.lower() in LEGACY_SUFFIXES
                 and (after is None or entry.name > after))
        return heapq.nsmallest(count, names)
