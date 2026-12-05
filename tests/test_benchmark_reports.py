# ABOUTME: Verifies measurement reports expose counters without private Drive output.
# ABOUTME: Exercises successful metadata listings and captured command failures.
import json


def test_drive_report_excludes_folder_names_ids_and_unrecognized_fields(tmp_path):
    from benchmarks.reports import drive_report
    (tmp_path / 'resources.json').write_text(json.dumps({'returncode': 0, 'timed_out': False,
        'wall_seconds': 1.2, 'peak_child_rss_bytes': 1234, 'private_value': 'must not publish'}))
    (tmp_path / 'stdout.txt').write_text('Found 2 folders\n  - Personal folder (private-id)\n  - Another (another-id)\n')
    report = drive_report(tmp_path)
    assert report['metadata_success'] is True
    assert report['folder_count'] == 2
    assert report['resources'] == {'returncode': 0, 'timed_out': False, 'wall_seconds': 1.2, 'peak_child_rss_bytes': 1234}
    assert 'private' not in json.dumps(report)
    assert 'Personal' not in json.dumps(report)


def test_drive_report_does_not_treat_handled_errors_as_success(tmp_path):
    from benchmarks.reports import drive_report
    (tmp_path / 'resources.json').write_text('{"returncode": 0, "timed_out": false}')
    (tmp_path / 'stdout.txt').write_text('Error: private-account-and-path\n')
    report = drive_report(tmp_path)
    assert report['metadata_success'] is False
    assert report['folder_count'] is None
    assert 'private' not in json.dumps(report)


def test_drive_report_rejects_text_in_resource_counters(tmp_path):
    import pytest
    from benchmarks.reports import drive_report
    (tmp_path / 'resources.json').write_text('{"returncode": 0, "wall_seconds": "private-value"}')
    (tmp_path / 'stdout.txt').write_text('Found 0 folders\n')
    with pytest.raises(ValueError, match='counter type'):
        drive_report(tmp_path)


def test_drive_report_command_uses_real_files(tmp_path, monkeypatch, capsys):
    import sys
    from benchmarks.reports import main
    (tmp_path / 'resources.json').write_text('{"returncode": 0, "timed_out": false}')
    (tmp_path / 'stdout.txt').write_text('Found 0 folders\n')
    monkeypatch.setattr(sys, 'argv', ['reports', str(tmp_path)])
    assert main() == 0
    captured = capsys.readouterr()
    assert captured.err == ''
    assert json.loads(captured.out)['folder_count'] == 0
