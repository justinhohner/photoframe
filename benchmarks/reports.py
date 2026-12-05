# ABOUTME: Publishes numeric measurement summaries without exposing Drive names or IDs.
# ABOUTME: Distinguishes successful metadata requests from management-command errors.
import argparse
import json
import math
from pathlib import Path
import re
import sys


COUNTERS = {'started_unix_seconds', 'started_monotonic_seconds', 'observer_cpu_seconds', 'returncode', 'timed_out', 'wall_seconds', 'user_cpu_seconds', 'system_cpu_seconds',
    'peak_child_rss_bytes', 'major_page_faults', 'input_blocks', 'output_blocks',
    'minimum_system_available_bytes', 'maximum_system_swap_used_bytes', 'system_swap_in_pages',
    'system_swap_out_pages', 'system_memory_sample_interval_seconds'}


def drive_report(directory):
    directory = Path(directory)
    resources = {key: value for key, value in json.loads((directory / 'resources.json').read_text()).items() if key in COUNTERS}
    for value in resources.values():
        if type(value) not in [int, float, bool] or not math.isfinite(value):
            raise ValueError('Unexpected resource counter type')
    match = re.match(r'^Found (\d+) folders\n', (directory / 'stdout.txt').read_text())
    return {'scope': 'authenticated folder metadata listing; excludes image-content downloads',
        'metadata_success': bool(match) and resources['returncode'] == 0 and not resources.get('timed_out', False),
        'folder_count': int(match[1]) if match else None, 'resources': resources}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('directory')
    args = parser.parse_args()
    result = drive_report(args.directory)
    print(json.dumps(result))
    return 0 if result['metadata_success'] else 1


if __name__ == '__main__':
    sys.exit(main())
