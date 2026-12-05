# ABOUTME: Displays Photo Frame images in a native fullscreen Wayland window.
# ABOUTME: Reads one photo at a time from the verified local HTTPS service.
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
import logging
from urllib.request import urlopen


ORIGIN = 'https://127.0.0.1'
MAX_PHOTO_BYTES = 64 * 1024 * 1024


def photo_paths(html):
    class Catalogue(HTMLParser):
        def __init__(self):
            super().__init__()
            self.paths = {}

        def handle_starttag(self, tag, attributes):
            attrs = dict(attributes)
            path = attrs.get('data-src', '')
            if (tag == 'img' and 'photo-frame' in attrs.get('class', '').split()
                    and path.startswith('/photos/') and path.endswith('/')):
                self.paths[path] = None

    catalogue = Catalogue()
    catalogue.feed(html)
    return list(catalogue.paths)


def slideshow():
    import gi
    gi.require_version('Gtk', '3.0')
    from gi.repository import GdkPixbuf, GLib, Gtk

    window = Gtk.Window(title='Photo Frame')
    style = Gtk.CssProvider()
    style.load_from_data(b'window { background-color: black; }')
    window.get_style_context().add_provider(style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    image = Gtk.Image()
    window.add(image)
    window.connect('destroy', Gtk.main_quit)
    window.fullscreen()
    window.show_all()
    photos = iter(())
    worker = ThreadPoolExecutor(max_workers=1)

    def load_photo(width, height):
        nonlocal photos
        path = next(photos, None)
        if path is None:
            with urlopen(ORIGIN + '/kiosk/', timeout=15) as response:
                photos = iter(photo_paths(response.read().decode()))
            path = next(photos, None)
        if path is None:
            return None

        loader = GdkPixbuf.PixbufLoader.new()

        def set_size(stream, source_width, source_height):
            scale = min(width / source_width, height / source_height, 1)
            stream.set_size(max(1, int(source_width * scale)), max(1, int(source_height * scale)))

        loader.connect('size-prepared', set_size)
        with urlopen(ORIGIN + path, timeout=20) as response:
            received = 0
            while chunk := response.read(65536):
                received += len(chunk)
                if received > MAX_PHOTO_BYTES:
                    raise ValueError('Photo exceeds the kiosk download limit')
                loader.write(chunk)
        loader.close()
        return loader.get_pixbuf().apply_embedded_orientation()

    def request_photo():
        future = worker.submit(load_photo, max(1, window.get_allocated_width()), max(1, window.get_allocated_height()))
        future.add_done_callback(lambda result: GLib.idle_add(show_photo, result))
        return False

    def show_photo(result):
        try:
            pixbuf = result.result()
            if pixbuf is not None:
                image.set_from_pixbuf(pixbuf)
        except (OSError, ValueError, GLib.Error) as error:
            logging.warning('Photo could not be displayed (%s)', type(error).__name__)
        GLib.timeout_add_seconds(5, request_photo)
        return False

    GLib.timeout_add(500, request_photo)
    try:
        Gtk.main()
    finally:
        worker.shutdown(cancel_futures=True)


if __name__ == '__main__':
    slideshow()
