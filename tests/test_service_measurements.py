# ABOUTME: Tests service resource accounting with real cgroup and proc-format files.
# ABOUTME: Keeps summed RSS, proportional memory and system counters distinct.
import json
from pathlib import Path


def make_group(directory, proc):
    directory.mkdir()
    (directory / 'cgroup.procs').write_text('1\n2\n3\n')
    (directory / 'cpu.stat').write_text('usage_usec 123456\n')
    for pid, rss, pss in [(1,100,60),(2,80,50)]:
        process = proc / str(pid)
        process.mkdir(parents=True)
        (process / 'smaps_rollup').write_text(f'Rss: {rss} kB\nPss: {pss} kB\n')


def test_group_measurement_sums_proportional_memory_and_skips_exited_pids(tmp_path):
    from benchmarks.monitor import read_group
    proc = tmp_path / 'proc'
    group = tmp_path / 'group'
    make_group(group, proc)
    assert read_group(group, proc) == {'cpu_usage_microseconds':123456,'rss_bytes':180*1024,
        'pss_bytes':110*1024,'pss_complete':True,'process_count':2}


def test_group_measurement_labels_unavailable_proportional_memory(tmp_path):
    from benchmarks.monitor import read_group
    proc = tmp_path / 'proc'
    group = tmp_path / 'group'
    make_group(group, proc)
    (proc / '2/smaps_rollup').unlink()
    (proc / '2/status').write_text('VmRSS: 80 kB\n')
    result = read_group(group, proc)
    assert result['rss_bytes'] == 180*1024
    assert result['pss_bytes'] is None
    assert result['pss_complete'] is False


def test_system_measurement_reads_global_cpu_disk_and_interface_counters(tmp_path):
    from benchmarks.monitor import read_system
    (tmp_path / 'meminfo').write_text('MemAvailable: 100 kB\nSwapTotal: 80 kB\nSwapFree: 20 kB\n')
    (tmp_path / 'vmstat').write_text('pswpin 3\npswpout 5\n')
    (tmp_path / 'stat').write_text('cpu 12 3 5 80 1 2 3 0 0 0\n')
    (tmp_path / 'diskstats').write_text('179 0 mmcblk0 100 0 20 0 30 0 40 0 0 0 0\n')
    (tmp_path / 'net').mkdir()
    (tmp_path / 'net/dev').write_text('lo: 10 0 0 0 0 0 0 0 30 0 0 0 0 0 0 0\n')
    result = read_system(tmp_path)
    assert result['cpu_total_ticks'] == 106 and result['cpu_busy_ticks'] == 25
    assert result['sd_read_bytes'] == 10240 and result['sd_written_bytes'] == 20480
    assert result['network_bytes']['lo'] == {'received':10,'transmitted':30}


def make_system(proc):
    proc.mkdir(exist_ok=True)
    (proc / 'meminfo').write_text('MemAvailable: 100 kB\nSwapTotal: 80 kB\nSwapFree: 20 kB\n')
    (proc / 'vmstat').write_text('pswpin 3\npswpout 5\n')
    (proc / 'stat').write_text('cpu 12 3 5 80 1 2 3 0 0 0\n')
    (proc / 'diskstats').write_text('179 0 mmcblk0 100 0 20 0 30 0 40 0 0 0 0\n')
    (proc / 'net').mkdir()
    (proc / 'net/dev').write_text('lo: 10 0 0 0 0 0 0 0 30 0 0 0 0 0 0 0\n')


def test_monitor_command_samples_real_counter_files(tmp_path, monkeypatch, capsys):
    import sys
    from benchmarks.monitor import main
    proc, group = tmp_path / 'proc', tmp_path / 'group'
    make_group(group, proc)
    make_system(proc)
    monkeypatch.setattr(sys, 'argv', ['monitor', '--application', str(group), '--kiosk', str(group),
        '--proc', str(proc), '--seconds', '0.02', '--interval', '0.01'])
    main()
    captured = capsys.readouterr()
    assert captured.err == ''
    report = json.loads(captured.out)
    assert report['observer_cpu_seconds'] >= 0
    assert report['samples'][0]['services']['application']['process_count'] == 2
    assert report['samples'][-1]['services']['kiosk']['pss_bytes'] == 110*1024


def test_monitor_rejects_unbounded_sampling_inputs(tmp_path):
    import pytest
    from benchmarks.monitor import collect
    for seconds, interval in [(0,1), (1,0), (float('nan'),1), (1,float('inf'))]:
        with pytest.raises(ValueError, match='positive'):
            collect({}, tmp_path, seconds, interval)
