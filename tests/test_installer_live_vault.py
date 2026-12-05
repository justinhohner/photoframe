# ABOUTME: Validates generated login payloads with the real 1Password CLI preview operation.
# ABOUTME: Uses dry-run mode so the personal vault is never modified by this contract test.
import pytest


@pytest.mark.vault
def test_live_vault_creation_preview(monkeypatch):
    from installation.vault import Vault, credentials

    class PreviewComplete(Exception):
        pass

    vault = Vault('my.1password.com', 'Private', 'photoframe admin installer preview')
    values = credentials(None, 'piframe', 'https://192.168.1.52/admin/')
    request = vault.request

    def preview(arguments, payload=None):
        if arguments[:2] == ['item', 'create']:
            result = request(arguments + ['--dry-run'], payload)
            raise PreviewComplete(result)
        return request(arguments, payload)

    monkeypatch.setattr(vault, 'request', preview)
    with pytest.raises(PreviewComplete) as result:
        vault.save(values)
    item = result.value.args[0]
    assert item['title'] == 'photoframe admin installer preview'
    assert credentials(item, values['host'], values['url']) == values
    assert vault.load() is None
