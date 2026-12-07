# ABOUTME: Serves the kiosk page, the bounded playlist and the photo files it points to.
# ABOUTME: Playback reads only local files; it never contacts Drive or waits for background work.
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe

from display.playlist import page, playable
from sites.preparation import prepared_file, prepared_root


@require_safe
def kiosk_view(request):
    context = {
        'playlist_url': reverse('playlist'),
        'slide_seconds': int(getattr(settings, 'PHOTOFRAME_SLIDE_SECONDS', 5)),
        'poll_seconds': int(getattr(settings, 'PHOTOFRAME_PLAYLIST_POLL_SECONDS', 10)),
    }
    return render(request, 'display/kiosk.html', context)


@require_safe
def playlist_view(request):
    try:
        limit = int(request.GET.get('limit', '20'))
        if not 1 <= limit <= 100:
            raise ValueError
        result = page(request.GET.get('after') or None, limit)
    except ValueError:
        response = JsonResponse({'error': 'Invalid playlist request'}, status=400)
    else:
        response = JsonResponse(result)
    response['Cache-Control'] = 'no-store'
    return response


@require_safe
def prepared_view(request, identity, key):
    now = timezone.now()
    lease = timedelta(seconds=int(getattr(settings, 'PHOTOFRAME_PLAYBACK_LEASE_SECONDS', 600)))
    # Protect the photo before reading it, so eviction either skips it or has already removed it.
    playable().filter(id=identity, prepared_key=key).update(last_shown_at=now, protected_until=now + lease)
    entry = playable().filter(id=identity, prepared_key=key).first()
    if entry is None:
        raise Http404
    path = prepared_file(entry)
    root = prepared_root()
    if path.is_symlink() or root.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
        raise Http404
    try:
        response = FileResponse(path.open('rb'), content_type='image/jpeg')
    except (FileNotFoundError, IsADirectoryError):
        raise Http404 from None
    response['Cache-Control'] = 'max-age=31536000, immutable'
    return response


@require_safe
def photo_view(request, name):
    cache = Path(settings.DATA_DIR) / 'images'
    path = cache / name
    if (cache.is_symlink() or path.is_symlink() or path.parent.resolve() != cache.resolve()
            or path.suffix.lower() not in ['.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp', '.tiff']):
        raise Http404
    try:
        return FileResponse(path.open('rb'))
    except (FileNotFoundError, IsADirectoryError):
        raise Http404 from None
