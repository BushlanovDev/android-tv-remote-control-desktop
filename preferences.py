import configparser
import os
import tempfile
from pathlib import Path

_START_IN_TRAY = 'start_in_tray'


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
    settings = _read_settings(path)
    if not settings.has_section('General'):
        settings.add_section('General')
    settings.set('General', _START_IN_TRAY, 'true' if enabled else 'false')
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, delete_on_close=False) as temp:
            settings.write(temp, space_around_delimiters=False)
            temp.close()
            os.replace(temp.name, path)
    except OSError as exc:
        raise OSError(f'Cannot write {path}') from exc
