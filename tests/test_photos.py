# ABOUTME: Tests safe serving of synchronized photos under production settings.
# ABOUTME: Verifies cache boundaries and photos added after application startup.
import pytest


@pytest.mark.parametrize('name', ['photo.jpg', 'space # photo.png'])
def test_photo_added_after_startup(client, tmp_path, settings, name):
    from django.urls import reverse
    settings.BASE_DIR = tmp_path
    images = tmp_path / 'data' / 'images'
    images.mkdir(parents=True)
    (images / name).write_bytes(b'photo data')
    response = client.get(reverse('photo', args=[name]))
    assert response.status_code == 200
    assert b''.join(response.streaming_content) == b'photo data'
    assert response.headers['X-Content-Type-Options'] == 'nosniff'


@pytest.mark.parametrize('name', ['token.json', 'missing.jpg', 'link.jpg', '..'])
def test_photo_rejects_non_images_and_symlinks(client, tmp_path, settings, name, caplog):
    settings.BASE_DIR = tmp_path
    images = tmp_path / 'data' / 'images'
    images.mkdir(parents=True)
    private = tmp_path / 'private'
    private.write_bytes(b'secret')
    (images / 'link.jpg').symlink_to(private)
    (images / 'token.json').write_bytes(b'secret')
    response = client.get(f'/photos/{name}/')
    assert response.status_code == 404
    assert any(record.status_code == 404 for record in caplog.records)


def test_kiosk_uses_photo_endpoint(client, tmp_path, settings):
    settings.BASE_DIR = tmp_path
    images = tmp_path / 'data' / 'images'
    images.mkdir(parents=True)
    (images / 'photo.jpg').write_bytes(b'photo data')
    response = client.get('/kiosk/')
    assert response.status_code == 200
    assert '/photos/photo.jpg/' in response.content.decode()


def test_kiosk_requests_only_the_first_photo_on_page_load(client, settings):
    from html.parser import HTMLParser

    class FrameImages(HTMLParser):
        def __init__(self):
            super().__init__()
            self.images = []

        def handle_starttag(self, tag, attrs):
            attributes = dict(attrs)
            if tag == 'img' and 'photo-frame' in attributes.get('class', '').split():
                self.images.append(attributes)

    images = settings.DATA_DIR / 'images'
    images.mkdir(parents=True)
    for name in ['first.jpg', 'second.jpg', 'third.jpg']:
        (images / name).write_bytes(b'photo')
    parser = FrameImages()
    parser.feed(client.get('/kiosk/').content.decode())
    assert len(parser.images) == 3
    assert [image.get('src') for image in parser.images] == [parser.images[0]['data-src'], None, None]
