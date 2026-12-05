# ABOUTME: Checks CI gates and public pull-request execution boundaries.
# ABOUTME: Requires immutable actions and real regression, audit and integration commands.
from pathlib import Path
import re

import yaml


ROOT = Path(__file__).resolve().parent.parent


def workflow():
    return yaml.load((ROOT / '.github/workflows/ci.yml').read_text(), Loader=yaml.BaseLoader)


def test_public_ci_uses_hosted_runners_and_read_only_permissions():
    configuration = workflow()
    assert {'pull_request', 'push', 'workflow_dispatch'} <= configuration['on'].keys()
    assert 'pull_request_target' not in configuration['on']
    assert configuration['on']['push']['branches'] == ['main']
    assert configuration['permissions'] == {'contents': 'read'}
    for job in configuration['jobs'].values():
        assert job['runs-on'] == 'ubuntu-24.04'
        assert 'permissions' not in job
        assert 'environment' not in job
        for step in job.get('steps', []):
            if 'uses' in step:
                assert re.fullmatch(r'actions/[a-z-]+@[0-9a-f]{40}', step['uses'])
            assert 'secrets.' not in str(step)
            assert 'continue-on-error' not in step


def test_ci_runs_real_tests_audits_and_integration():
    jobs = workflow()['jobs']
    commands = {name: '\n'.join(step.get('run', '') for step in job.get('steps', [])) for name, job in jobs.items()}
    assert 'python -m pytest -q --cov-fail-under=90' in commands['tests']
    for lock in ['requirements-dev.txt', 'ansible/requirements.txt', 'ansible/files/pip.txt', 'ansible/files/build.txt']:
        assert 'pip_audit -r ' + lock + ' --require-hashes --disable-pip' in commands['audit']
    assert 'playwright install --with-deps chrome' in commands['integration']
    assert 'tests/test_container.py tests/test_installer_proxy.py -m container --no-cov -q' in commands['integration']
    assert set(jobs['required']['needs']) == {'tests', 'audit', 'integration'}
    assert jobs['required']['if'] == '${{ always() }}'
    for name in ['TESTS', 'AUDIT', 'INTEGRATION']:
        assert 'test "$' + name + '" = success' in commands['required']
