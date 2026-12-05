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
    for lock in ['requirements-dev.txt', 'ansible/requirements.txt', 'ansible/files/pip.txt']:
        assert 'pip_audit -r ' + lock + ' --require-hashes --disable-pip' in commands['audit']
    for line in commands['audit'].splitlines():
        if 'pip_audit -r ' in line:
            assert (ROOT / line.split(' -r ', 1)[1].split()[0]).is_file()
    assert 'playwright install --with-deps chrome' in commands['integration']
    assert "python -m pytest -q -m 'not vault and not device'" in commands['integration']
    assert set(jobs['required']['needs']) == {'tests', 'audit', 'integration'}
    assert jobs['required']['if'] == '${{ always() }}'
    for name in ['TESTS', 'AUDIT', 'INTEGRATION']:
        assert 'test "$' + name + '" = success' in commands['required']


def test_local_build_has_no_deployment_credentials_and_packages_committed_sources():
    configuration = yaml.load((ROOT / '.github/workflows/build.yml').read_text(), Loader=yaml.BaseLoader)
    assert 'push' in configuration['on']
    assert 'pull_request_target' not in configuration['on']
    assert configuration['permissions'] == {'contents': 'read'}
    job = configuration['jobs']['build']
    assert job['runs-on'] == ['self-hosted', 'Linux', 'X64', 'photoframe-build']
    assert 'environment' not in job
    assert 'secrets.' not in str(job)
    commands = '\n'.join(step.get('run', '') for step in job['steps'])
    assert 'python -m pytest -q --cov-fail-under=90' in commands
    assert 'git archive --format=tar' in commands
    assert 'sha256sum' in commands
    for step in job['steps']:
        if 'uses' in step:
            assert re.fullmatch(r'actions/[a-z-]+@[0-9a-f]{40}', step['uses'])


def test_workflow_linter_knows_the_registered_runner_label():
    configuration = yaml.safe_load((ROOT / '.github/actionlint.yaml').read_text())
    assert configuration['self-hosted-runner']['labels'] == ['photoframe-build']


def test_integration_requires_real_activation_and_its_combined_coverage():
    steps = workflow()['jobs']['integration']['steps']
    commands = '\n'.join(step.get('run', '') for step in steps)
    assert "python -m pytest -q -m 'not vault and not device'" in commands
    assert "coverage report --include='*/installation/activation.py' --fail-under=90" in commands
