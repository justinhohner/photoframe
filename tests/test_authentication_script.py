# ABOUTME: Tests the standalone OAuth script's local input and credential validation.
# ABOUTME: Exercises actual parsing and file paths without opening an OAuth browser.
from io import StringIO

import pytest

import authenticate


def test_authentication_reports_missing_client_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(authenticate, '__file__', str(tmp_path / 'authenticate.py'))
    monkeypatch.setattr('sys.stdin', StringIO(str(tmp_path / 'missing.json') + '\n'))
    assert authenticate.authenticate(3) is None
    output = capsys.readouterr()
    assert output.out == f'Enter path to credentials.json file: Credentials file {tmp_path / "missing.json"} not found\n'
    assert output.err == ''


def test_authentication_validates_client_before_opening_browser(tmp_path, monkeypatch, capsys):
    path = tmp_path / 'credentials.json'
    path.write_text('{}')
    monkeypatch.setattr(authenticate, '__file__', str(tmp_path / 'authenticate.py'))
    monkeypatch.setattr('sys.stdin', StringIO(str(path) + '\n'))
    with pytest.raises(ValueError, match='installed-application OAuth client'):
        authenticate.authenticate(3)
    output = capsys.readouterr()
    assert output.out == 'Enter path to credentials.json file: '
    assert output.err == ''


def test_authentication_rejects_non_json_token(tmp_path, monkeypatch):
    (tmp_path / 'data' / 'connections' / '3').mkdir(parents=True)
    (tmp_path / 'data' / 'connections' / '3' / 'token.json').write_bytes(b'\x80\x04N.')
    (tmp_path / 'data' / 'token.json').write_bytes(b'{}')
    monkeypatch.setattr(authenticate, '__file__', str(tmp_path / 'authenticate.py'))
    with pytest.raises(ValueError, match='OAuth token'):
        authenticate.authenticate(3)
