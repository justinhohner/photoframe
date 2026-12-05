# ABOUTME: Admits only the current main revision with successful CI and build runs.
# ABOUTME: Rejects fork, pull-request, stale, pending and failed workflow results.
import argparse
import json
from pathlib import Path
import re


def approved_revision(repository, revision, workflows):
    if not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('Invalid main revision')
    for workflow in ['ci.yml', 'build.yml']:
        matching = [run for run in workflows.get(workflow, []) if
            run.get('head_sha') == revision and run.get('head_branch') == 'main'
            and run.get('event') == 'push'
            and (run.get('head_repository') or {}).get('full_name') == repository]
        if not matching:
            return None
        latest = max(matching, key=lambda run: (run['id'], run.get('run_attempt', 1)))
        if latest.get('status') != 'completed' or latest.get('conclusion') != 'success':
            return None
    return revision


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repository', required=True)
    parser.add_argument('--revision', required=True)
    parser.add_argument('--ci-file', required=True)
    parser.add_argument('--build-file', required=True)
    args = parser.parse_args()
    try:
        workflows = {name: json.loads(Path(path).read_text()).get('workflow_runs', [])
            for name, path in [('ci.yml', args.ci_file), ('build.yml', args.build_file)]}
        revision = approved_revision(args.repository, args.revision, workflows)
    except (OSError, ValueError, TypeError, KeyError):
        parser.exit(1, 'Release validation failed\n')
    if revision:
        print(revision)


if __name__ == '__main__':
    main()
