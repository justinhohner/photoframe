# ABOUTME: Exercises real image-fixture generation and reference decoding workloads.
# ABOUTME: Verifies reproducible hashes, orientation and output geometry without speed assertions.
import hashlib
from pathlib import Path

from PIL import Image
import pytest


def test_fixture_variants_record_actual_bytes_and_dimensions(tmp_path):
    from benchmarks.images import make_fixtures
    source = tmp_path / 'source.jpg'
    Image.new('RGB', (80, 60), 'orange').save(source)
    first = make_fixtures(source, tmp_path / 'first', (40, 30), (16, 12))
    second = make_fixtures(source, tmp_path / 'second', (40, 30), (16, 12))
    assert first == second
    assert len(first) == 5
    for record in first:
        path = tmp_path / 'first' / record['name']
        assert record['sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert record['bytes'] == path.stat().st_size
        with Image.open(path) as image:
            assert list(image.size) == record['stored_dimensions']
    rotated = next(item for item in first if item['name'] == 'orientation-6.jpg')
    assert rotated['display_dimensions'] == [30, 40]


@pytest.mark.parametrize('mode', ['decode', 'fit', 'crop'])
def test_reference_workloads_decode_real_exif_images(tmp_path, mode):
    from benchmarks.images import run_image
    source = tmp_path / 'image.jpg'
    exif = Image.Exif()
    exif[274] = 6
    Image.new('RGB', (40, 20), 'orange').save(source, exif=exif)
    output = tmp_path / 'output.jpg'
    result = run_image(source, output, mode, (16, 12))
    assert result['oriented_dimensions'] == [20, 40]
    assert result['mode'] == mode
    if mode == 'decode':
        assert not output.exists()
        assert result['output_bytes'] == 0
    else:
        with Image.open(output) as image:
            assert image.size == (16, 12)
        assert result['output_bytes'] == output.stat().st_size


def test_reference_workload_rejects_unknown_modes(tmp_path):
    from benchmarks.images import run_image
    with pytest.raises(ValueError, match='mode'):
        run_image(tmp_path / 'missing', tmp_path / 'output', 'unknown', (16, 12))


def test_reference_workload_rejects_invalid_image(tmp_path):
    from benchmarks.images import run_image
    source = tmp_path / 'broken.jpg'
    source.write_bytes(b'not an image')
    with pytest.raises(Image.UnidentifiedImageError):
        run_image(source, tmp_path / 'output', 'decode', (16, 12))


def test_reference_image_command_reports_actual_result(tmp_path, monkeypatch, capsys):
    import json
    import sys
    from benchmarks.images import main
    source = tmp_path / 'source.png'
    Image.new('RGB', (40, 20), 'orange').save(source)
    monkeypatch.setattr(sys, 'argv', ['images', str(source), '--output', str(tmp_path / 'out.jpg'), '--mode', 'fit', '--width', '16', '--height', '12'])
    main()
    captured = capsys.readouterr()
    assert captured.err == ''
    assert json.loads(captured.out)['output_bytes'] == (tmp_path / 'out.jpg').stat().st_size
