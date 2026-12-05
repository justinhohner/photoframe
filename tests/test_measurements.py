# ABOUTME: Verifies resource measurements against actual child processes and files.
# ABOUTME: Checks units, exit status and bounded execution without timing performance gates.
import sys

import pytest


def test_measurement_reports_real_child_cpu_memory_and_output(tmp_path):
    from benchmarks.measure import measure
    result = measure([sys.executable, '-c', 'data=bytearray(8*1024*1024); print(len(data))'], tmp_path, timeout=10)
    assert result['returncode'] == 0
    assert result['wall_seconds'] >= 0
    assert result['user_cpu_seconds'] >= 0
    assert result['system_cpu_seconds'] >= 0
    assert result['peak_child_rss_bytes'] >= 8 * 1024 * 1024
    assert (tmp_path / 'stdout.txt').read_text() == '8388608\n'
    assert (tmp_path / 'stderr.txt').read_text() == ''
    assert result['timed_out'] is False


def test_measurement_preserves_failure_output(tmp_path):
    from benchmarks.measure import measure
    result = measure([sys.executable, '-c', 'import sys; print("expected failure", file=sys.stderr); sys.exit(7)'], tmp_path, timeout=10)
    assert result['returncode'] == 7
    assert (tmp_path / 'stdout.txt').read_text() == ''
    assert (tmp_path / 'stderr.txt').read_text() == 'expected failure\n'


def test_measurement_stops_an_overdue_process(tmp_path):
    from benchmarks.measure import measure
    result = measure([sys.executable, '-c', 'import time; time.sleep(60)'], tmp_path, timeout=0.05)
    assert result['timed_out'] is True
    assert result['returncode'] < 0
    assert (tmp_path / 'stdout.txt').read_text() == (tmp_path / 'stderr.txt').read_text() == ''


@pytest.mark.parametrize('timeout', [0, -1, float('nan'), float('inf')])
def test_measurement_rejects_invalid_timeout_without_starting_process(tmp_path, timeout):
    from benchmarks.measure import measure
    with pytest.raises(ValueError, match='positive'):
        measure([sys.executable, '-c', 'raise RuntimeError("must not run")'], tmp_path, timeout=timeout)


def test_process_memory_units_match_the_platform():
    from benchmarks.measure import rss_bytes
    assert rss_bytes(1024, 'darwin') == 1024
    assert rss_bytes(1024, 'linux') == 1024 * 1024


def test_measurement_records_missing_command_as_a_failure(tmp_path):
    from benchmarks.measure import measure
    with pytest.raises(FileNotFoundError):
        measure(['/nonexistent/photoframe-benchmark-command'], tmp_path, timeout=1)


@pytest.mark.parametrize('code,expected', [('print("measured")', 0), ('raise SystemExit(4)', 4)])
def test_measurement_command_writes_a_machine_readable_report(tmp_path, monkeypatch, capsys, code, expected):
    import json
    from benchmarks.measure import main
    monkeypatch.setattr(sys, 'argv', ['measure', '--output', str(tmp_path), '--timeout', '10', '--', sys.executable, '-c', code])
    assert main() == expected
    output = capsys.readouterr()
    assert output.err == ''
    assert json.loads(output.out) == json.loads((tmp_path / 'resources.json').read_text())
    assert json.loads(output.out)['returncode'] == expected
    assert (tmp_path / 'stderr.txt').read_text() == ''


def test_host_sample_reads_kernel_units_from_real_files(tmp_path):
    from benchmarks.measure import read_host
    (tmp_path / 'meminfo').write_text('MemAvailable: 100 kB\nSwapTotal: 80 kB\nSwapFree: 20 kB\n')
    (tmp_path / 'vmstat').write_text('pswpin 3\npswpout 5\n')
    assert read_host(tmp_path) == {'available_bytes': 102400, 'swap_used_bytes': 61440, 'swap_in_pages': 3, 'swap_out_pages': 5}
    assert read_host(tmp_path / 'missing') == {}


def test_measurement_records_system_memory_and_swap_separately(tmp_path):
    from benchmarks.measure import measure
    proc = tmp_path / 'proc'
    proc.mkdir()
    (proc / 'meminfo').write_text('MemAvailable: 100 kB\nSwapTotal: 80 kB\nSwapFree: 20 kB\n')
    (proc / 'vmstat').write_text('pswpin 3\npswpout 5\n')
    result = measure([sys.executable, '-c', 'print("sampled")'], tmp_path / 'run', timeout=10, proc_directory=proc)
    assert result['minimum_system_available_bytes'] == 102400
    assert result['maximum_system_swap_used_bytes'] == 61440
    assert result['system_swap_in_pages'] == result['system_swap_out_pages'] == 0


def test_measurement_cli_can_forward_private_input_without_recording_it(tmp_path):
    import json
    from pathlib import Path
    script = Path(__file__).resolve().parent.parent / 'benchmarks/measure.py'
    import subprocess
    result = subprocess.run([sys.executable, str(script), '--output', str(tmp_path), '--forward-stdin', '--',
        sys.executable, '-c', 'import sys; data=sys.stdin.read(); print(len(data))'],
        input='private-test-input', capture_output=True, text=True)
    assert result.returncode == 0 and result.stderr == ''
    assert (tmp_path / 'stdout.txt').read_text() == '18\n'
    assert 'private-test-input' not in (tmp_path / 'resources.json').read_text()
    assert json.loads(result.stdout)['returncode'] == 0


def test_measurement_exposes_timeline_and_observer_cost_for_comparison(tmp_path):
    from benchmarks.measure import measure
    result = measure([sys.executable, '-c', 'pass'], tmp_path, timeout=10)
    assert result['started_unix_seconds'] > 0
    assert result['started_monotonic_seconds'] > 0
    assert result['observer_cpu_seconds'] >= 0
