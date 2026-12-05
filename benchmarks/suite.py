# ABOUTME: Runs sequential hash-verified image workloads and preserves per-run evidence.
# ABOUTME: Records process-cold repeats without claiming a cold filesystem or browser workload.
import argparse
import hashlib
import json
from pathlib import Path
import sys

from benchmarks.measure import measure


def run_suite(fixtures, directory, python, repeats=3):
    fixtures = Path(fixtures)
    directory = Path(directory)
    manifest = json.loads((fixtures / 'manifest.json').read_text())
    for record in manifest['fixtures']:
        path = fixtures / record['name']
        if Path(record['name']).name != record['name'] or path.stat().st_size != record['bytes'] or hashlib.sha256(path.read_bytes()).hexdigest() != record['sha256']:
            raise ValueError('Fixture content does not match its manifest')
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    width, height = manifest['target']
    results = []
    for record in manifest['fixtures']:
        for mode in ['decode', 'fit', 'crop']:
            for repetition in range(repeats):
                run = directory / (record['name'] + '-' + mode + '-' + str(repetition))
                command = [python, str(Path(__file__).with_name('images.py')), str(fixtures / record['name']),
                    '--output', str(run / 'prepared.jpg'), '--mode', mode, '--width', str(width), '--height', str(height)]
                resources = measure(command, run, timeout=180)
                (run / 'resources.json').write_text(json.dumps(resources, indent=2) + '\n')
                row = {'fixture': record['name'], 'mode': mode, 'repetition': repetition, 'resources': resources}
                if resources['returncode'] == 0:
                    row['operation'] = json.loads((run / 'stdout.txt').read_text())
                results.append(row)
                (directory / 'results.json').write_text(json.dumps(results, indent=2) + '\n')
                if resources['returncode'] != 0:
                    raise RuntimeError('Benchmark failed; inspect ' + str(run))
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--fixtures', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--python', default=sys.executable)
    parser.add_argument('--repeats', type=int, default=3)
    args = parser.parse_args()
    print(json.dumps({'completed_runs': len(run_suite(args.fixtures, args.output, args.python, args.repeats))}))


if __name__ == '__main__':
    main()
