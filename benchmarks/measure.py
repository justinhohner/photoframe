# ABOUTME: Measures one actual command using kernel child-process resource accounting.
# ABOUTME: Captures private output logs and terminates overdue process groups.
import argparse
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import time


def rss_bytes(value, platform):
    return value if platform == 'darwin' else value * 1024


def read_host(directory):
    directory = Path(directory)
    try:
        memory = {line.split(':')[0]: int(line.split()[1]) * 1024 for line in (directory / 'meminfo').read_text().splitlines()}
        swap = dict(line.split() for line in (directory / 'vmstat').read_text().splitlines())
    except FileNotFoundError:
        return {}
    return {'available_bytes': memory['MemAvailable'],
        'swap_used_bytes': memory['SwapTotal'] - memory['SwapFree'],
        'swap_in_pages': int(swap['pswpin']), 'swap_out_pages': int(swap['pswpout'])}


def measure(command, directory, timeout, proc_directory=Path('/proc'), forward_stdin=False):
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('Measurement timeout must be finite and positive')
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (directory / 'stdout.txt').open('x') as output, (directory / 'stderr.txt').open('x') as errors:
        os.chmod(output.name, 0o600)
        os.chmod(errors.name, 0o600)
        started = time.monotonic()
        started_unix = time.time()
        observer_started = time.process_time()
        timed_out = False
        samples = [read_host(proc_directory)]
        sample_at = started + 0.25
        with subprocess.Popen(command, stdin=None if forward_stdin else subprocess.DEVNULL, stdout=output, stderr=errors, start_new_session=True) as process:
            try:
                while True:
                    pid, status, usage = os.wait4(process.pid, os.WNOHANG)
                    if pid:
                        process.returncode = os.waitstatus_to_exitcode(status)
                        break
                    now = time.monotonic()
                    if now >= sample_at:
                        samples.append(read_host(proc_directory))
                        sample_at = now + 0.25
                    if now - started >= timeout:
                        timed_out = True
                        break
                    time.sleep(0.02)
            finally:
                if process.returncode is None:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    _, status, usage = os.wait4(process.pid, 0)
                    process.returncode = os.waitstatus_to_exitcode(status)
        samples.append(read_host(proc_directory))
        host = {}
        if samples[0]:
            host = {'minimum_system_available_bytes': min(sample['available_bytes'] for sample in samples),
                'maximum_system_swap_used_bytes': max(sample['swap_used_bytes'] for sample in samples),
                'system_swap_in_pages': samples[-1]['swap_in_pages'] - samples[0]['swap_in_pages'],
                'system_swap_out_pages': samples[-1]['swap_out_pages'] - samples[0]['swap_out_pages'],
                'system_memory_sample_interval_seconds': 0.25}
        return dict(host, **{'started_unix_seconds': started_unix, 'started_monotonic_seconds': started,
            'observer_cpu_seconds': time.process_time() - observer_started, 'returncode': process.returncode, 'timed_out': timed_out,
            'wall_seconds': time.monotonic() - started,
            'user_cpu_seconds': usage.ru_utime, 'system_cpu_seconds': usage.ru_stime,
            'peak_child_rss_bytes': rss_bytes(usage.ru_maxrss, sys.platform),
            'major_page_faults': usage.ru_majflt,
            'input_blocks': usage.ru_inblock, 'output_blocks': usage.ru_oublock,
            'rss_scope': 'kernel child high-water mark; not simultaneous process-tree memory',
            'io_scope': 'kernel block operations; not logical application bytes or total SD writes'})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--timeout', type=float, default=600)
    parser.add_argument('--forward-stdin', action='store_true')
    parser.add_argument('command', nargs='+')
    args = parser.parse_args()
    result = measure(args.command, args.output, args.timeout, forward_stdin=args.forward_stdin)
    Path(args.output, 'resources.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result))
    return 124 if result['timed_out'] else result['returncode']


if __name__ == '__main__':
    sys.exit(main())
