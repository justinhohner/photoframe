# ABOUTME: Displays Photo Frame images in a native fullscreen Wayland window.
# ABOUTME: Reads one photo at a time from the verified local HTTPS service.
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import re
from urllib.parse import urlencode
from urllib.request import urlopen


ORIGIN = 'https://127.0.0.1'
MAX_PHOTO_BYTES = 64 * 1024 * 1024
LOCAL_PHOTO = re.compile(r'/(prepared/[0-9]+/[A-Za-z0-9_-]+|photos/[^/?#]+)/')


def photo_urls(page):
    """Photo paths from one playlist page, limited to this frame's own photo endpoints."""
    return [photo['url'] for photo in page.get('photos', [])
            if isinstance(photo.get('url'), str) and LOCAL_PHOTO.fullmatch(photo['url'])]


class Playlist:
    """Walks the bounded local playlist one page at a time and starts again at the end."""

    def __init__(self, origin=ORIGIN, page_size=20):
        self.origin = origin
        self.page_size = page_size
        self.cursor = None
        self.queue = []
        self.requests = 0

    def fetch(self):
        query = {'limit': self.page_size}
        if self.cursor:
            query['after'] = self.cursor
        self.requests += 1
        with urlopen(f'{self.origin}/playlist/?{urlencode(query)}', timeout=15) as response:
            page = json.loads(response.read(1024 * 1024))
        self.cursor = page.get('next')
        self.queue.extend(photo_urls(page))
        return len(page.get('photos', []))

    def next_path(self):
        if not self.queue:
            listed = self.fetch()
            if not self.queue and listed and self.cursor is None:
                self.fetch()
        return self.queue.pop(0) if self.queue else None


def slideshow():
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import GdkPixbuf, GLib, Gtk

    window = Gtk.Window(title='Photo Frame')
    style = Gtk.CssProvider()
    style.load_from_data(b'window { background-color: black; } label { color: #888; font-size: 24px; }')
    Gtk.StyleContext.add_provider_for_screen(window.get_screen(), style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    stack = Gtk.Stack()
    image = Gtk.Image()
    waiting = Gtk.Label(label='Waiting for photos')
    stack.add_named(image, 'photo')
    stack.add_named(waiting, 'waiting')
    window.add(stack)
    window.connect('destroy', Gtk.main_quit)
    window.fullscreen()
    window.show_all()
    stack.set_visible_child(waiting)
    playlist = Playlist()
    worker = ThreadPoolExecutor(max_workers=1)
    pending = None

    def load_photo(width, height):
        """Fetch and decode the next photo in the background; only one is ever held in reserve."""
        for _ in range(5):
            path = playlist.next_path()
            if path is None:
                return None
            loader = GdkPixbuf.PixbufLoader.new()

            def set_size(stream, source_width, source_height):
                scale = min(width / source_width, height / source_height, 1)
                stream.set_size(max(1, int(source_width * scale)), max(1, int(source_height * scale)))

            loader.connect('size-prepared', set_size)
            try:
                with urlopen(ORIGIN + path, timeout=20) as response:
                    received = 0
                    while chunk := response.read(65536):
                        received += len(chunk)
                        if received > MAX_PHOTO_BYTES:
                            raise ValueError('Photo exceeds the kiosk download limit')
                        loader.write(chunk)
                loader.close()
                return loader.get_pixbuf().apply_embedded_orientation()
            except (OSError, ValueError, GLib.Error) as error:
                logging.warning('Skipping a photo that could not be displayed (%s)', type(error).__name__)
        return None

    def preload():
        nonlocal pending
        pending = worker.submit(load_photo, max(1, window.get_allocated_width()), max(1, window.get_allocated_height()))

    def advance():
        nonlocal pending
        if pending is None or not pending.done():
            GLib.timeout_add(250, advance)
            return False
        try:
            pixbuf = pending.result()
        except (OSError, ValueError, GLib.Error) as error:
            logging.warning('Playlist unavailable (%s)', type(error).__name__)
            pixbuf = None
        if pixbuf is not None:
            image.set_from_pixbuf(pixbuf)
            stack.set_visible_child(image)
            delay = 5
        else:
            if image.get_storage_type() == Gtk.ImageType.EMPTY:
                stack.set_visible_child(waiting)
            delay = 10
        preload()
        GLib.timeout_add_seconds(delay, advance)
        return False

    preload()
    GLib.timeout_add(500, advance)
    try:
        Gtk.main()
    finally:
        worker.shutdown(cancel_futures=True)


if __name__ == '__main__':
    slideshow()
