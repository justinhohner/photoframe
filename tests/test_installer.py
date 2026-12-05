# ABOUTME: Tests platform decisions and installation credential safety.
# ABOUTME: Uses real input data, random generation, and structured vault records.
import copy

import pytest


@pytest.fixture
def platform_facts():
    return {'model': 'Raspberry Pi Zero W Rev 1.1', 'revision': '9000c1',
        'os_id': 'raspbian', 'os_version': '13', 'os_codename': 'trixie',
        'architecture': 'armv6l', 'python': [3, 13, 5], 'memory_mb': 426,
        'free_bytes': 2 * 1024**3, 'cores': 1}


def test_zero_w_is_supported(platform_facts):
    from installation.device import evaluate
    result = evaluate(platform_facts)
    assert result['supported'] is True
    assert result['errors'] == []
    assert result['workers'] == 1


@pytest.mark.parametrize(('key', 'value', 'message'), [
    ('model', 'Generic PC', 'Raspberry Pi'),
    ('os_id', 'ubuntu', 'Raspberry Pi OS'),
    ('os_version', '11', 'Trixie'),
    ('os_codename', 'bookworm', 'Trixie'),
    ('architecture', 'x86_64', 'architecture'),
    ('python', [3, 11, 0], 'Python 3.13'),
    ('memory_mb', 128, 'memory'),
    ('free_bytes', 1024, 'disk'),
])
def test_unsupported_platform_explains_failure(platform_facts, key, value, message):
    from installation.device import evaluate
    platform_facts[key] = value
    result = evaluate(platform_facts)
    assert result['supported'] is False
    assert message in ' '.join(result['errors'])


def test_worker_count_is_bounded(platform_facts):
    from installation.device import evaluate
    platform_facts.update(memory_mb=4096, cores=8, architecture='aarch64', os_id='debian')
    assert evaluate(platform_facts)['workers'] == 2


def test_os_release_is_parsed_without_executing_shell(tmp_path):
    from installation.device import parse_os_release
    path = tmp_path / 'must-not-exist'
    result = parse_os_release('ID=raspbian\nVERSION_ID="13"\nNAME="$(touch ' + str(path) + ')"\n')
    assert result['VERSION_ID'] == '13'
    assert result['NAME'].startswith('$(touch ')
    assert not path.exists()


def test_cpu_report_does_not_include_serial():
    from installation.device import parse_cpu_info
    result = parse_cpu_info('Model : Raspberry Pi Zero W Rev 1.1\nRevision : 9000c1\nSerial : private\n')
    assert result == {'model': 'Raspberry Pi Zero W Rev 1.1', 'revision': '9000c1'}


def test_installation_generates_independent_secrets():
    from installation.vault import credentials
    first = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    second = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    assert first['username'] == 'admin'
    assert len(first['password']) >= 32
    assert len(first['secret_key']) >= 64
    assert first['password'] != first['secret_key']
    assert first['password'] != second['password']


def test_vault_item_round_trip_preserves_password():
    from installation.vault import credentials, item_payload
    expected = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    item = item_payload(expected, 'photoframe admin')
    actual = credentials(item, 'piframe', 'https://192.168.1.52/admin/')
    assert actual == expected
    assert item['title'] == 'photoframe admin'
    assert item['category'] == 'LOGIN'
    fields = {field['label']: field for field in item['fields']}
    assert fields['password']['type'] == 'CONCEALED'
    assert fields['Django secret key']['type'] == 'CONCEALED'


@pytest.mark.parametrize('field', ['username', 'password', 'Django secret key', 'Photo frame host'])
def test_incomplete_vault_item_is_rejected(field):
    from installation.vault import credentials, item_payload
    item = item_payload(credentials(None, 'piframe', 'https://192.168.1.52/admin/'), 'photoframe admin')
    item['fields'] = [entry for entry in item['fields'] if entry['label'] != field]
    with pytest.raises(ValueError, match='vault item'):
        credentials(item, 'piframe', 'https://192.168.1.52/admin/')


def test_vault_item_cannot_be_reused_for_another_host():
    from installation.vault import credentials, item_payload
    item = item_payload(credentials(None, 'another-pi', 'https://another-pi/admin/'), 'photoframe admin')
    with pytest.raises(ValueError, match='host'):
        credentials(item, 'piframe', 'https://192.168.1.52/admin/')


def test_duplicate_vault_titles_are_rejected():
    from installation.vault import item_id
    with pytest.raises(ValueError, match='Multiple'):
        item_id([{'id': 'one', 'title': 'photoframe admin'}, {'id': 'two', 'title': 'photoframe admin'}], 'photoframe admin')


def test_exact_vault_title_is_selected():
    from installation.vault import item_id
    assert item_id([{'id': 'other', 'title': 'other'}], 'photoframe admin') is None
    assert item_id([{'id': 'selected', 'title': 'photoframe admin'}], 'photoframe admin') == 'selected'


def test_device_report_reads_linux_files_without_serial(tmp_path):
    from installation.device import inspect
    (tmp_path / 'etc').mkdir()
    (tmp_path / 'proc/device-tree').mkdir(parents=True)
    (tmp_path / 'etc/os-release').write_text('ID=raspbian\nVERSION_ID="13"\nVERSION_CODENAME=trixie\n')
    (tmp_path / 'proc/cpuinfo').write_text('Revision : 9000c1\nSerial : private\n')
    (tmp_path / 'proc/device-tree/model').write_bytes(b'Raspberry Pi Zero W Rev 1.1\x00')
    (tmp_path / 'proc/meminfo').write_text('MemTotal: 436224 kB\n')
    result = inspect(tmp_path)
    assert result['model'] == 'Raspberry Pi Zero W Rev 1.1'
    assert result['revision'] == '9000c1'
    assert result['memory_mb'] == 426
    assert 'serial' not in result


def test_repeated_vault_save_preserves_credentials(monkeypatch):
    from installation.vault import Vault, credentials, item_payload
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    item = dict(item_payload(values, 'photoframe admin'), id='selected')
    vault = Vault('my.1password.com', 'Private', 'photoframe admin')
    monkeypatch.setattr(vault, 'load', lambda: item)
    assert vault.save(values) == {'changed': False, 'item_id': 'selected'}


def test_vault_save_rejects_changed_credentials(monkeypatch):
    from installation.vault import Vault, credentials, item_payload
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    item = dict(item_payload(values, 'photoframe admin'), id='selected')
    vault = Vault('my.1password.com', 'Private', 'photoframe admin')
    monkeypatch.setattr(vault, 'load', lambda: item)
    values = dict(values, password=values['password'] + 'different')
    with pytest.raises(ValueError, match='changed during installation'):
        vault.save(values)


@pytest.mark.parametrize(('program', 'message'), [('false', 'operation failed'), ('true', 'invalid response')])
def test_vault_process_errors_do_not_expose_input(tmp_path, monkeypatch, program, message):
    import shutil
    from installation.vault import Vault
    (tmp_path / 'op').symlink_to(shutil.which(program))
    monkeypatch.setenv('PATH', str(tmp_path))
    secret = 'test-secret-that-must-not-appear-in-errors'
    with pytest.raises(RuntimeError, match=message) as error:
        Vault('my.1password.com', 'Private', 'photoframe admin').request(['item', 'create'], {'password': secret})
    assert secret not in str(error.value)


def test_missing_vault_cli_reports_controller_requirement(tmp_path, monkeypatch):
    from installation.vault import Vault
    monkeypatch.setenv('PATH', str(tmp_path))
    with pytest.raises(RuntimeError, match='Unable to run 1Password CLI'):
        Vault('my.1password.com', 'Private', 'photoframe admin').request(['item', 'list'])


@pytest.mark.parametrize('field', ['host', 'url'])
def test_prepared_credentials_must_match_the_installation(field):
    from installation.vault import credentials, validate_credentials
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    values[field] = 'other-host' if field == 'host' else 'https://other-host/admin/'
    with pytest.raises(ValueError):
        validate_credentials(values, 'piframe', 'https://192.168.1.52/admin/')


@pytest.fixture
def vault_records(monkeypatch):
    from installation.vault import Vault
    records = {'items': [], 'tamper': False, 'account': 'https://my.1password.com/'}

    def request(vault, arguments, payload=None):
        if arguments == ['whoami']:
            return {'url': records['account']}
        if arguments[:2] == ['item', 'list']:
            return [{'id': item['id'], 'title': item['title']} for item in records['items']]
        if arguments[:2] == ['item', 'create']:
            item = dict(copy.deepcopy(payload), id='installation')
            if records['tamper']:
                next(field for field in item['fields'] if field.get('purpose') == 'PASSWORD')['value'] += 'changed'
            records['items'].append(item)
            return copy.deepcopy(item)
        if arguments[:2] == ['item', 'edit']:
            item = copy.deepcopy(payload)
            if records['tamper']:
                next(field for field in item['fields'] if field.get('label') == 'Django secret key')['value'] += 'changed'
            index = next(index for index, stored in enumerate(records['items']) if stored['id'] == arguments[2])
            records['items'][index] = item
            return copy.deepcopy(item)
        if arguments[:2] == ['item', 'get']:
            return copy.deepcopy(next(item for item in records['items'] if item['id'] == arguments[2]))
        raise AssertionError('Unexpected vault operation')

    monkeypatch.setattr(Vault, 'request', request)
    return records


def test_vault_persistence_is_verified_and_idempotent(vault_records):
    from installation.vault import Vault, credentials
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    vault = Vault('my.1password.com', 'Private', 'photoframe admin')
    assert vault.save(values) == {'changed': True, 'item_id': 'installation'}
    assert vault.save(values) == {'changed': False, 'item_id': 'installation'}
    assert len(vault_records['items']) == 1
    assert credentials(vault_records['items'][0], values['host'], values['url']) == values


def test_vault_readback_must_match_before_activation(vault_records):
    from installation.vault import Vault, credentials
    vault_records['tamper'] = True
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    with pytest.raises(ValueError, match='verify persisted'):
        Vault('my.1password.com', 'Private', 'photoframe admin').save(values)


def test_vault_requires_selected_personal_account(vault_records):
    from installation.vault import Vault
    vault_records['account'] = 'https://another-account.1password.com/'
    with pytest.raises(ValueError, match='account does not match'):
        Vault('my.1password.com', 'Private', 'photoframe admin').load()


@pytest.mark.parametrize('operation', ['inspect', 'prepare', 'save'])
def test_vault_command_handles_structured_input(operation, vault_records, monkeypatch, capsys):
    import json
    import sys
    from io import StringIO
    from installation.vault import credentials, main
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    monkeypatch.setattr(sys, 'argv', ['vault.py', operation, '--account', 'my.1password.com',
        '--vault', 'Private', '--title', 'photoframe admin', '--host', 'piframe', '--url', values['url']])
    monkeypatch.setattr(sys, 'stdin', StringIO(json.dumps(values)))
    assert main() == 0
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert output.err == ''
    if operation == 'inspect':
        assert result == {'exists': False}
        assert vault_records['items'] == []
    elif operation == 'prepare':
        assert len(result['password']) >= 32
        assert len(result['secret_key']) >= 64
        assert vault_records['items'] == []
    else:
        assert result == {'changed': True, 'item_id': 'installation'}
        assert values['password'] not in output.out


@pytest.mark.parametrize('content', ['not-json-private-input', '{}'])
def test_vault_command_rejects_bad_input_without_disclosing_it(content, monkeypatch, capsys):
    import sys
    from io import StringIO
    from installation.vault import main
    monkeypatch.setattr(sys, 'argv', ['vault.py', 'save', '--account', 'my.1password.com',
        '--vault', 'Private', '--title', 'photoframe admin', '--host', 'piframe', '--url', 'https://192.168.1.52/admin/'])
    monkeypatch.setattr(sys, 'stdin', StringIO(content))
    assert main() == 1
    output = capsys.readouterr()
    assert output.out == ''
    assert content not in output.err
    assert 'Invalid installation credential data' in output.err or 'Expecting value' in output.err


@pytest.mark.parametrize(('host', 'url'), [('bad host', 'https://piframe/admin/'), ('piframe', 'http://piframe/admin/')])
def test_installation_identity_rejects_unsafe_input(host, url):
    from installation.vault import credentials
    with pytest.raises(ValueError):
        credentials(None, host, url)


def test_prepared_credentials_cannot_change_username():
    from installation.vault import credentials, validate_credentials
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    values['username'] = 'someone-else'
    with pytest.raises(ValueError, match='vault item'):
        validate_credentials(values, 'piframe', 'https://192.168.1.52/admin/')


def test_vault_fields_are_read_independently_of_server_assigned_ids():
    from installation.vault import credentials, item_payload
    expected = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    item = item_payload(expected, 'photoframe admin')
    for index, field in enumerate(item['fields']):
        field['id'] = 'server-assigned-' + str(index)
    assert credentials(item, expected['host'], expected['url']) == expected


def test_vault_payload_has_readable_field_labels():
    from installation.vault import credentials, item_payload
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    labels = {field['label'] for field in item_payload(values, 'photoframe admin')['fields']}
    assert labels == {'username', 'password', 'Django secret key', 'Photo frame host'}


def test_signing_key_rotation_preserves_login_and_custom_fields(vault_records):
    from installation.vault import Vault, credentials
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    vault = Vault('my.1password.com', 'Private', 'photoframe admin')
    vault.save(values)
    item = vault_records['items'][0]
    item['fields'].append({'id': 'note', 'label': 'Installation note', 'type': 'STRING', 'value': 'keep'})
    previous = copy.deepcopy(item)
    assert vault.rotate_key(values['host'], values['url']) == {'changed': True, 'item_id': item['id']}
    rotated = credentials(vault_records['items'][0], values['host'], values['url'])
    assert rotated['secret_key'] != values['secret_key']
    assert dict(rotated, secret_key=values['secret_key']) == values
    for before, after in zip(previous['fields'], vault_records['items'][0]['fields'], strict=True):
        if before['label'] != 'Django secret key':
            assert before == after


def test_signing_key_rotation_requires_existing_credentials(vault_records):
    from installation.vault import Vault
    with pytest.raises(ValueError, match='absent'):
        Vault('my.1password.com', 'Private', 'photoframe admin').rotate_key('piframe', 'https://192.168.1.52/admin/')
    assert vault_records['items'] == []


def test_signing_key_rotation_verifies_readback(vault_records):
    from installation.vault import Vault, credentials
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    vault = Vault('my.1password.com', 'Private', 'photoframe admin')
    vault.save(values)
    vault_records['tamper'] = True
    with pytest.raises(ValueError, match='verify rotated'):
        vault.rotate_key(values['host'], values['url'])


def test_signing_key_rotation_command_does_not_print_credentials(vault_records, monkeypatch, capsys):
    import json
    import sys
    from installation.vault import Vault, credentials, main
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    Vault('my.1password.com', 'Private', 'photoframe admin').save(values)
    monkeypatch.setattr(sys, 'argv', ['vault.py', 'rotate-key', '--account', 'my.1password.com',
        '--vault', 'Private', '--title', 'photoframe admin', '--host', 'piframe', '--url', values['url']])
    assert main() == 0
    output = capsys.readouterr()
    assert json.loads(output.out) == {'changed': True, 'item_id': 'installation'}
    assert output.err == ''
    rotated = credentials(vault_records['items'][0], values['host'], values['url'])
    for value in [values['password'], values['secret_key'], rotated['secret_key']]:
        assert value not in output.out
