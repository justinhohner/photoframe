# ABOUTME: Tests photo discovery for the native HDMI slideshow.
# ABOUTME: Restricts the feed to local Photo Frame image URLs.
import importlib.util
from pathlib import Path


def test_feed_only_uses_local_photo_frame_images():
    path = Path(__file__).resolve().parents[1] / 'ansible/files/photoframe-slideshow.py'
    spec = importlib.util.spec_from_file_location('slideshow', path)
    slideshow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(slideshow)
    html = """
    <img class="photo-frame visible" data-src="/photos/IMG%2001.jpg/">
    <img class="photo-frame" data-src="/photos/IMG%2002.jpg/">
    <img class="photo-frame" data-src="//example.org/photos/external.jpg/">
    <img class="photo-frame" data-src="/admin/">
    <img class="photo-frame" data-src="/photos/IMG%2001.jpg/">
    """
    assert slideshow.photo_paths(html) == ['/photos/IMG%2001.jpg/', '/photos/IMG%2002.jpg/']
