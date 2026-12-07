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


def test_kiosk_plays_downloaded_photos_through_the_playlist(client, tmp_path, settings, db):
    settings.BASE_DIR = tmp_path
    images = settings.DATA_DIR / 'images'
    images.mkdir(parents=True)
    (images / 'photo.jpg').write_bytes(b'photo data')
    assert client.get('/kiosk/').status_code == 200
    assert client.get('/playlist/').json()['photos'] == [{'url': '/photos/photo.jpg/'}]


def test_kiosk_page_starts_without_any_photo_requests(client, settings):
    images = settings.DATA_DIR / 'images'
    images.mkdir(parents=True)
    for name in ['first.jpg', 'second.jpg', 'third.jpg']:
        (images / name).write_bytes(b'photo')
    html = client.get('/kiosk/').content.decode()
    assert html.count('class="photo-frame') == 2
    assert 'src="/photos/' not in html
