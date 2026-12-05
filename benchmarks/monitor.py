# ABOUTME: Samples service cgroup CPU and proportional memory alongside host pressure.
# ABOUTME: Reports only numeric counters, without process arguments or personal photo data.
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import runpy
import time


read_host = runpy.run_path(str(Path(__file__).with_name('measure.py')))['read_host']


def read_group(directory, proc):
    directory, proc = Path(directory), Path(proc)
    cpu = dict(line.split() for line in (directory / 'cpu.stat').read_text().splitlines())
    pids = {int(pid) for path in directory.rglob('cgroup.procs') for pid in path.read_text().split()}
    result = {'cpu_usage_microseconds': int(cpu['usage_usec']), 'rss_bytes': 0,
        'pss_bytes': 0, 'pss_complete': True, 'process_count': 0}
    for pid in sorted(pids):
        try:
            lines = (proc / str(pid) / 'smaps_rollup').read_text().splitlines()
            values = {line.split(':')[0]: int(line.split()[1]) * 1024 for line in lines if line.startswith(('Rss:', 'Pss:'))}
            result['rss_bytes'] += values['Rss']
            result['pss_bytes'] += values['Pss']
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            try:
                status = (proc / str(pid) / 'status').read_text().splitlines()
            except (FileNotFoundError, ProcessLookupError):
                continue
            result['rss_bytes'] += next((int(line.split()[1]) * 1024 for line in status if line.startswith('VmRSS:')), 0)
            result['pss_complete'] = False
        result['process_count'] += 1
    if not result['pss_complete']:
        result['pss_bytes'] = None
    return result


def read_system(proc):
    proc = Path(proc)
    result = read_host(proc)
    cpu = [int(value) for value in (proc / 'stat').read_text().splitlines()[0].split()[1:9]]
    result.update(cpu_total_ticks=sum(cpu), cpu_busy_ticks=sum(cpu) - cpu[3] - cpu[4], cpu_iowait_ticks=cpu[4])
    for line in (proc / 'diskstats').read_text().splitlines():
        fields = line.split()
        if fields[2] == 'mmcblk0':
            result.update(sd_read_bytes=int(fields[5]) * 512, sd_written_bytes=int(fields[9]) * 512)
    result['network_bytes'] = {}
    for line in (proc / 'net/dev').read_text().splitlines():
        interface, separator, counters = line.partition(':')
        if separator and interface.strip() in ['lo', 'wlan0']:
            values = counters.split()
            result['network_bytes'][interface.strip()] = {'received': int(values[0]), 'transmitted': int(values[8])}
    return result


def collect(groups, proc, seconds, interval):
    if not math.isfinite(seconds) or not math.isfinite(interval) or seconds <= 0 or interval <= 0:
        raise ValueError('Sampling duration and interval must be finite and positive')
    started = time.monotonic()
    cpu_started = time.process_time()
    samples = []
    while True:
        samples.append({'monotonic_seconds': time.monotonic(), 'system': read_system(proc),
            'services': {name: read_group(directory, proc) for name, directory in groups.items()}})
        remaining = seconds - (time.monotonic() - started)
        if remaining <= 0:
            break
        time.sleep(min(interval, remaining))
    return {'collected_at_utc': datetime.now(timezone.utc).isoformat(), 'wall_seconds': time.monotonic() - started,
        'observer_cpu_seconds': time.process_time() - cpu_started, 'sample_interval_seconds': interval,
        'scope': 'sampled service PSS/RSS and cgroup CPU; host counters include all activity', 'samples': samples}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--application', required=True)
    parser.add_argument('--kiosk', required=True)
    parser.add_argument('--proc', default='/proc')
    parser.add_argument('--seconds', type=float, default=60)
    parser.add_argument('--interval', type=float, default=1)
    args = parser.parse_args()
    print(json.dumps(collect({'application': args.application, 'kiosk': args.kiosk}, args.proc, args.seconds, args.interval)))


if __name__ == '__main__':
    main()
