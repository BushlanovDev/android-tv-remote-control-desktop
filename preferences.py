import configparser
import os
import tempfile
from ipaddress import IPv4Address
from pathlib import Path

_START_IN_TRAY = 'start_in_tray'
_AUTO_CONNECT = 'auto_connect'
_FULL_REMOTE_ON_STARTUP = 'full_remote_on_startup'
_LAST_IP = 'last_ip'


def _read_settings(path: Path) -> configparser.ConfigParser:
    # QSettings can retain a failed write and retry it during a later read.
    settings = configparser.ConfigParser(interpolation=None)
    try:
        with path.open(encoding='utf-8-sig') as source:
            settings.read_file(source)
    except FileNotFoundError:
        pass
    except (configparser.Error, UnicodeError) as exc:
        raise OSError(f'Cannot read {path}') from exc
    return settings


def read_start_in_tray(path: Path) -> bool:
    return _read_settings(path).get('General', _START_IN_TRAY, fallback='false') == 'true'


def write_start_in_tray(path: Path, enabled: bool) -> None:
    _write_setting(path, _START_IN_TRAY, 'true' if enabled else 'false')


def read_auto_connect(path: Path) -> bool:
    return _read_settings(path).get('General', _AUTO_CONNECT, fallback='false') == 'true'


def write_auto_connect(path: Path, enabled: bool) -> None:
    _write_setting(path, _AUTO_CONNECT, 'true' if enabled else 'false')


def read_full_remote_on_startup(path: Path) -> bool:
    return _read_settings(path).get('General', _FULL_REMOTE_ON_STARTUP, fallback='false') == 'true'


def write_full_remote_on_startup(path: Path, enabled: bool) -> None:
    _write_setting(path, _FULL_REMOTE_ON_STARTUP, 'true' if enabled else 'false')


def read_last_ip(path: Path) -> str | None:
    value = _read_settings(path).get('General', _LAST_IP, fallback='')
    try:
        return str(IPv4Address(value))
    except ValueError:
        return None


def write_last_ip(path: Path, host: str) -> None:
    _write_setting(path, _LAST_IP, str(IPv4Address(host)))


def _write_setting(path: Path, key: str, value: str) -> None:
    settings = _read_settings(path)
    if not settings.has_section('General'):
        settings.add_section('General')
    if settings.get('General', key, fallback=None) == value:
        return
    settings.set('General', key, value)
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete_on_close=False) as temp:
            settings.write(temp, space_around_delimiters=False)
            temp.close()
            os.replace(temp.name, path)
    except OSError as exc:
        raise OSError(f'Cannot write {path}') from exc
