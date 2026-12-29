import os
import stat
from unittest.mock import Mock

import pytest

from preferences import (
    read_auto_connect,
    read_full_remote_on_startup,
    read_last_ip,
    read_start_in_tray,
    write_auto_connect,
    write_full_remote_on_startup,
    write_last_ip,
    write_start_in_tray,
)


def test_full_remote_preference(tmp_path):
    path = tmp_path / 'settings.ini'
    assert not read_full_remote_on_startup(path)
    assert not path.exists()
    write_auto_connect(path, True)
    write_start_in_tray(path, True)
    assert not read_full_remote_on_startup(path)
    write_full_remote_on_startup(path, True)
    write_last_ip(path, '192.0.2.1')
    assert read_full_remote_on_startup(path)
    write_full_remote_on_startup(path, False)
    assert not read_full_remote_on_startup(path)
    assert read_start_in_tray(path)
    assert read_auto_connect(path)
    assert read_last_ip(path) == '192.0.2.1'


@pytest.mark.parametrize('raw', ['true', 'false', '1', '', 'other'])
def test_full_remote_ini_values(tmp_path, raw):
    path = tmp_path / 'settings.ini'
    path.write_text(f'[General]\nfull_remote_on_startup={raw}\n', encoding='utf-8')
    assert read_full_remote_on_startup(path) == (raw == 'true')


def test_connect_preferences(tmp_path):
    path = tmp_path / 'settings.ini'
    assert not read_auto_connect(path)
    assert read_last_ip(path) is None
    write_auto_connect(path, True)
    write_last_ip(path, '192.0.2.1')
    write_start_in_tray(path, True)
    assert read_auto_connect(path)
    write_auto_connect(path, False)
    assert not read_auto_connect(path)
    assert read_start_in_tray(path)
    assert read_last_ip(path) == '192.0.2.1'


@pytest.mark.parametrize('address', ['bad', '::1', '192.0.2.999', 'tv.local'])
def test_invalid_saved_ip(tmp_path, address):
    path = tmp_path / 'settings.ini'
    path.write_text(f'[General]\nlast_ip={address}\n', encoding='utf-8')
    assert read_last_ip(path) is None


def test_tray_preference_round_trip(tmp_path):
    path = tmp_path / 'settings.ini'
    assert not read_start_in_tray(path)
    assert not path.exists()
    for enabled in (True, False):
        write_start_in_tray(path, enabled)
        assert read_start_in_tray(path) is enabled


@pytest.mark.parametrize(('raw', 'expected'), [('true', True), ('false', False), ('other', False)])
def test_tray_ini_values(tmp_path, raw, expected):
    path = tmp_path / 'settings.ini'
    path.write_text(f'[General]\nstart_in_tray={raw}\n', encoding='utf-8')
    assert read_start_in_tray(path) is expected


@pytest.mark.skipif(os.name != 'nt', reason='Windows read-only attribute prevents replacement')
def test_tray_write_not_retried(tmp_path):
    path = tmp_path / 'settings.ini'
    write_start_in_tray(path, False)
    path.chmod(stat.S_IREAD)
    try:
        with pytest.raises(OSError, match='Cannot write'):
            write_start_in_tray(path, True)
    finally:
        path.chmod(stat.S_IWRITE)
    assert not read_start_in_tray(path)


def test_tray_replace_error(tmp_path, monkeypatch):
    path = tmp_path / 'settings.ini'
    write_start_in_tray(path, False)
    monkeypatch.setattr(os, 'replace', Mock(side_effect=PermissionError))
    with pytest.raises(OSError, match='Cannot write'):
        write_start_in_tray(path, True)
    assert not read_start_in_tray(path)
    assert list(tmp_path.iterdir()) == [path]


def test_tray_format_error(tmp_path):
    path = tmp_path / 'settings.ini'
    path.write_text('[General]\nmalformed\nstart_in_tray=true\n', encoding='utf-8')
    with pytest.raises(OSError, match='Cannot read'):
        read_start_in_tray(path)
    with pytest.raises(OSError, match='Cannot read'):
        read_full_remote_on_startup(path)
