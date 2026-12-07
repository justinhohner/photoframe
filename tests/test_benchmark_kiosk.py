# ABOUTME: Exercises the actual Django kiosk renderer against isolated image directories.
# ABOUTME: Verifies repeated page timings and playlist size without changing production data.
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parent.parent


def test_kiosk_benchmark_runs_installed_code_in_an_isolated_process(tmp_path):
    images = tmp_path / 'images'
    images.mkdir()
    (tmp_path / 'static').mkdir()
    for index in range(27):
        (images / (str(index) + '.jpg')).write_bytes(b'only directory metadata is inspected')
    result = subprocess.run([sys.executable, str(ROOT / 'benchmarks/kiosk.py'), '--release', str(ROOT),
        '--data', str(tmp_path), '--requests', '3'], capture_output=True, text=True, env=dict(os.environ))
    assert result.returncode == 0, result.stderr
    assert result.stderr == ''
    report = json.loads(result.stdout)
    assert report['image_elements'] == [2, 2, 2]
    assert report['playlist_photos'] == [20, 20, 20]
    assert len(report['render_seconds']) == 3
    assert all(value >= 0 for value in report['render_seconds'])
    assert all(value > 0 for value in report['html_bytes'])
    assert report['scope'] == 'Django page and first playlist page only; excludes network, TLS and browser decoding'


@pytest.mark.django_db(transaction=True)
def test_kiosk_measurement_main_uses_real_renderer(tmp_path, monkeypatch, capsys):
    from django.test import override_settings
    from benchmarks.kiosk import main
    (tmp_path / 'images').mkdir()
    (tmp_path / 'images/photo.jpg').write_bytes(b'rendered without image decoding')
    (tmp_path / 'static').mkdir()
    for key in ['DJANGO_SETTINGS_MODULE', 'SECRET_KEY', 'ALLOWED_HOSTS', 'PHOTOFRAME_HTTPS',
            'PHOTOFRAME_DATA_DIR', 'PHOTOFRAME_STATIC_ROOT', 'PYTHONDONTWRITEBYTECODE']:
        monkeypatch.setenv(key, os.environ.get(key, ''))
    monkeypatch.setattr(sys, 'path', list(sys.path))
    monkeypatch.setattr(sys, 'argv', ['kiosk', '--release', str(ROOT), '--data', str(tmp_path), '--requests', '2'])
    with override_settings(DATA_DIR=tmp_path, STATIC_ROOT=tmp_path / 'static'):
        main()
    captured = capsys.readouterr()
    assert captured.err == ''
    report = json.loads(captured.out)
    assert report['image_elements'] == [2, 2]
    assert report['playlist_photos'] == [1, 1]
    assert len(report['render_seconds']) == 2
