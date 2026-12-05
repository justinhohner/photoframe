# ABOUTME: Runs the benchmark suite against actual small photographic files.
# ABOUTME: Rejects changed fixture content and preserves each measurement result.
import json
from pathlib import Path
import sys

from PIL import Image
import pytest


def test_suite_verifies_fixtures_and_runs_each_mode(tmp_path):
    from benchmarks.images import make_fixtures
    from benchmarks.suite import run_suite
    source = tmp_path / 'source.jpg'
    Image.new('RGB', (80, 60), 'orange').save(source)
    fixtures = tmp_path / 'fixtures'
    manifest = {'target': [16, 12], 'fixtures': make_fixtures(source, fixtures, (40, 30), (16, 12))}
    (fixtures / 'manifest.json').write_text(json.dumps(manifest))
    result = run_suite(fixtures, tmp_path / 'results', sys.executable, repeats=1)
    assert len(result) == 15
    assert {item['mode'] for item in result} == {'decode', 'fit', 'crop'}
    assert all(item['resources']['returncode'] == 0 for item in result)
    assert all(item['resources']['peak_child_rss_bytes'] > 0 for item in result)
    assert json.loads((tmp_path / 'results/results.json').read_text()) == result


def test_suite_rejects_changed_fixtures_before_workloads(tmp_path):
    from benchmarks.suite import run_suite
    import hashlib
    fixtures = tmp_path / 'fixtures'
    fixtures.mkdir()
    (fixtures / 'file.jpg').write_bytes(b'changed')
    (fixtures / 'manifest.json').write_text(json.dumps({'target': [16, 12], 'fixtures': [
        {'name': 'file.jpg', 'bytes': 7, 'sha256': hashlib.sha256(b'initial').hexdigest()}]}))
    with pytest.raises(ValueError, match='Fixture'):
        run_suite(fixtures, tmp_path / 'results', sys.executable, repeats=1)


def test_suite_preserves_actual_decoder_failure_evidence(tmp_path):
    import hashlib
    from benchmarks.suite import run_suite
    fixtures = tmp_path / 'fixtures'
    fixtures.mkdir()
    content = b'not an image'
    (fixtures / 'broken.jpg').write_bytes(content)
    (fixtures / 'manifest.json').write_text(json.dumps({'target': [16, 12], 'fixtures': [
        {'name': 'broken.jpg', 'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest()}]}))
    with pytest.raises(RuntimeError, match='Benchmark failed'):
        run_suite(fixtures, tmp_path / 'results', sys.executable, repeats=1)
    run = tmp_path / 'results/broken.jpg-decode-0'
    assert json.loads((run / 'resources.json').read_text())['returncode'] == 1
    assert (run / 'stdout.txt').read_text() == ''
    assert 'PIL.UnidentifiedImageError: cannot identify image file' in (run / 'stderr.txt').read_text()


def test_suite_command_runs_real_fixture_workloads(tmp_path, monkeypatch, capsys):
    import hashlib
    from benchmarks.suite import main
    fixtures = tmp_path / 'fixtures'
    fixtures.mkdir()
    path = fixtures / 'small.jpg'
    Image.new('RGB', (16, 12), 'orange').save(path)
    (fixtures / 'manifest.json').write_text(json.dumps({'target': [16, 12], 'fixtures': [
        {'name': path.name, 'bytes': path.stat().st_size, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}]}))
    monkeypatch.setattr(sys, 'argv', ['suite', '--fixtures', str(fixtures), '--output', str(tmp_path / 'results'), '--repeats', '1'])
    main()
    captured = capsys.readouterr()
    assert captured.err == ''
    assert json.loads(captured.out) == {'completed_runs': 3}
