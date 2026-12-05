# ABOUTME: Exercises actual encoded image formats used by installer readiness checks.
# ABOUTME: Requires both lossy and lossless WebP decoding rather than an import-only check.

def test_native_readiness_decodes_all_required_formats():
    from installation.native import verify_images
    assert verify_images() == ['JPEG', 'PNG', 'WEBP-lossy', 'WEBP-lossless']


def test_native_readiness_rejects_wrong_dimensions(monkeypatch):
    import base64
    from io import BytesIO
    import pytest
    from PIL import Image
    from installation import native
    image = BytesIO()
    Image.new('RGB', (3, 3), 'orange').save(image, format='PNG')
    monkeypatch.setattr(native, 'SAMPLES', [('PNG', base64.b64encode(image.getvalue()).decode())])
    with pytest.raises(ValueError, match='dimensions'):
        native.verify_images()


def test_native_readiness_script_prints_verified_formats(capsys, monkeypatch):
    import sys
    monkeypatch.setattr(sys, 'argv', ['native'])
    from pathlib import Path
    import runpy
    runpy.run_path(str(Path(__file__).resolve().parent.parent / 'installation/native.py'), run_name='__main__')
    captured = capsys.readouterr()
    assert captured.err == ''
    assert captured.out == 'JPEG, PNG, WEBP-lossy, WEBP-lossless\n'


def test_native_readiness_can_probe_only_the_affected_webp_formats():
    from installation.native import verify_images
    assert verify_images(webp_only=True) == ['WEBP-lossy', 'WEBP-lossless']
