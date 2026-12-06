# ABOUTME: Tests deployment admission against main and actual workflow-run record fields.
# ABOUTME: Rejects untrusted, stale, failed and incomplete validation results.
import copy

import pytest


REPOSITORY = 'justinhohner/photoframe'
REVISION = 'a' * 40


def successful_runs():
    run = {'id': 1, 'run_attempt': 1, 'head_sha': REVISION, 'head_branch': 'main',
        'event': 'push', 'head_repository': {'full_name': REPOSITORY},
        'status': 'completed', 'conclusion': 'success'}
    return {'ci.yml': [copy.deepcopy(run)], 'build.yml': [copy.deepcopy(run)]}


def test_only_current_main_with_both_gates_is_approved():
    from installation.release import approved_revision
    assert approved_revision(REPOSITORY, REVISION, successful_runs()) == REVISION


@pytest.mark.parametrize('field,value', [('head_sha', 'b' * 40), ('head_branch', 'feature'),
    ('event', 'pull_request'), ('head_repository', {'full_name': 'someone/photoframe'}),
    ('status', 'in_progress'), ('conclusion', 'failure'), ('conclusion', 'cancelled'),
    ('conclusion', 'skipped')])
@pytest.mark.parametrize('workflow', ['ci.yml', 'build.yml'])
def test_unapproved_workflow_record_blocks_deployment(field, value, workflow):
    from installation.release import approved_revision
    runs = successful_runs()
    runs[workflow][0][field] = value
    assert approved_revision(REPOSITORY, REVISION, runs) is None


def test_missing_workflow_result_blocks_deployment():
    from installation.release import approved_revision
    assert approved_revision(REPOSITORY, REVISION, {'ci.yml': successful_runs()['ci.yml']}) is None


def test_newer_failed_attempt_cannot_use_earlier_success():
    from installation.release import approved_revision
    runs = successful_runs()
    later = dict(runs['ci.yml'][0], run_attempt=2, conclusion='failure')
    runs['ci.yml'].append(later)
    assert approved_revision(REPOSITORY, REVISION, runs) is None


def test_newer_pending_run_cannot_use_earlier_success():
    from installation.release import approved_revision
    runs = successful_runs()
    runs['build.yml'].append(dict(runs['build.yml'][0], id=2, status='queued', conclusion=None))
    assert approved_revision(REPOSITORY, REVISION, runs) is None


@pytest.mark.parametrize('revision', ['', '--upload-pack=command', '../main', 'a' * 39])
def test_invalid_revision_cannot_reach_deployment_commands(revision):
    from installation.release import approved_revision
    with pytest.raises(ValueError, match='Invalid main revision'):
        approved_revision(REPOSITORY, revision, successful_runs())


@pytest.mark.parametrize('successful', [False, True])
def test_release_cli_reports_only_approved_revisions(tmp_path, monkeypatch, capsys, successful):
    import json
    import sys
    from installation.release import main
    runs = successful_runs()
    if not successful:
        runs['build.yml'][0]['conclusion'] = 'failure'
    paths = []
    for name in ['ci.yml', 'build.yml']:
        path = tmp_path / (name + '.json')
        path.write_text(json.dumps({'workflow_runs': runs[name]}))
        paths.append(str(path))
    monkeypatch.setattr(sys, 'argv', ['release', '--repository', REPOSITORY, '--revision', REVISION,
        '--ci-file', paths[0], '--build-file', paths[1]])
    main()
    output = capsys.readouterr()
    assert output.out == (REVISION + '\n' if successful else '')
    assert output.err == ''


def test_release_cli_invalid_input_fails_closed(tmp_path, monkeypatch, capsys):
    import sys
    from installation.release import main
    missing = str(tmp_path / 'absent.json')
    monkeypatch.setattr(sys, 'argv', ['release', '--repository', REPOSITORY, '--revision', REVISION,
        '--ci-file', missing, '--build-file', missing])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    output = capsys.readouterr()
    assert output.out == ''
    assert output.err == 'Release validation failed\n'
