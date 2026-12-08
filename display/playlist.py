# ABOUTME: Builds bounded pages of locally playable photos for the slideshow.
# ABOUTME: Lists prepared copies on active connections, ordered by catalogue ID.
import re

from django.urls import reverse

from sites.models import CachePolicy, CatalogueEntry, GoogleDriveConfig

CURSOR = re.compile(r'p:([0-9]{1,18})')


def playable():
    """Catalogue entries with a published display copy on an active connection."""
    active = GoogleDriveConfig.objects.filter(site_connection__is_active=True).values('site_connection_id')
    return CatalogueEntry.objects.filter(available=True, hidden=False, connection_id__in=active).exclude(prepared_key='')


def page(after=None, limit=20):
    """One page of playable photo URLs and an opaque cursor for the next page, or None at the end."""
    match = CURSOR.fullmatch(after) if after else None
    if after and match is None:
        raise ValueError('Invalid cursor')
    entries = playable()
    if CachePolicy.current().rule == CachePolicy.Rule.FAVOURITES:
        entries = entries.filter(favourite=True)
    ready = entries.count()
    if match:
        entries = entries.filter(id__gt=int(match.group(1)))
    rows = list(entries.order_by('id').values_list('id', 'prepared_key')[:limit + 1])
    photos = [{'url': reverse('prepared', args=[identity, key])} for identity, key in rows[:limit]]
    following = f'p:{rows[limit - 1][0]}' if len(rows) > limit else None
    return {'photos': photos, 'next': following, 'ready': ready}
