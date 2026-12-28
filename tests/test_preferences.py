import os
import stat
from unittest.mock import Mock

import pytest

from preferences import read_start_in_tray, write_start_in_tray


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
