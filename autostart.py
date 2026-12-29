import configparser
import ntpath
import os
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from xml.parsers.expat import ExpatError

Command = tuple[str, ...]


class AutostartError(RuntimeError):
    """The login entry could not be read or changed."""


class EntryConflict(AutostartError):  # noqa: N818
    """The existing login entry belongs to another application or copy."""


def _command(platform: str, executable: Path, script: Path, *, frozen: bool) -> Command:
    # Resolving symlinks would bypass the virtual environment on POSIX.
    executable = executable.absolute()
    if not frozen:
        if platform == 'win32':
            executable = executable.with_name('pythonw.exe')
        return str(executable), str(script.absolute())

    if platform == 'darwin' and executable.parent.parts[-2:] == ('Contents', 'MacOS'):
        bundle = executable.parent.parent.parent
        if bundle.suffix == '.app':
            return '/usr/bin/open', str(bundle)
    return (str(executable),)


def _validate(command: Command) -> None:
    if not command:
        raise AutostartError('Empty startup command')
    for index, argument in enumerate(command):
        path = Path(argument)
        if any(c in argument for c in '\0\r\n') or not path.is_absolute():
            raise AutostartError(f'Invalid startup path: {argument!r}')
        bundle = index == 1 and command[0] == '/usr/bin/open'
        exists = path.is_dir() if bundle else path.is_file()
        if not exists:
            raise AutostartError(f'Missing startup path: {path}')


_RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
_RUN_NAME = 'AndroidTVRemoteControl'
_RUN_LIMIT = 260


def _windows_enabled(command: Command) -> bool:
    import winreg  # noqa: PLC0415 - Windows only

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_QUERY_VALUE) as key:
            value, kind = winreg.QueryValueEx(key, _RUN_NAME)
    except FileNotFoundError:
        return False
    if kind != winreg.REG_SZ or ntpath.normcase(value) != ntpath.normcase(subprocess.list2cmdline(command)):
        raise EntryConflict('Different Windows startup entry')
    return True


def _set_windows(command: Command, enabled: bool) -> None:
    import winreg  # noqa: PLC0415 - Windows only

    if _windows_enabled(command) == enabled:
        return
    if enabled:
        value = subprocess.list2cmdline(command)
        if len(value.encode('utf-16-le')) // 2 > _RUN_LIMIT:
            raise AutostartError('Windows startup command is too long')
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, _RUN_NAME, 0, winreg.REG_SZ, value)
    else:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            winreg.DeleteValue(key, _RUN_NAME)


def _regular_file_exists(path: Path) -> bool:
    try:
        mode = path.lstat().st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode):
        raise AutostartError('Expected a regular startup file')
    return True


def _read_file(path: Path) -> bytes | None:
    return path.read_bytes() if _regular_file_exists(path) else None


def _store_file(path: Path, data: bytes | None) -> None:
    exists = _regular_file_exists(path)
    if data is None:
        if exists:
            path.unlink()
        return

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete_on_close=False) as temp:
        temp.write(data)
        temp.close()
        os.replace(temp.name, path)


def _desktop_path() -> Path:
    base = Path(os.getenv('XDG_CONFIG_HOME', ''))
    if not base.is_absolute():
        base = Path.home() / '.config'
    return base / 'autostart' / 'io.github.BushlanovDev.AndroidTVRemoteControl.desktop'


def _desktop_exec(command: Command) -> str:
    if not command or '=' in command[0] or any(c in arg for arg in command for c in '\r\n\0'):
        raise AutostartError('Unsupported desktop command')

    def quote(arg: str) -> str:
        escaped = ''.join('\\' + c if c in '\\"$`' else c for c in arg)
        return '"' + escaped.replace('\\', '\\\\').replace('%', '%%') + '"'

    return ' '.join(map(quote, command))


def _desktop_fields(command: Command) -> dict[str, str]:
    return {
        'Type': 'Application',
        'Name': 'Android TV Remote Control',
        'Terminal': 'false',
        'Exec': _desktop_exec(command),
    }


def _desktop_data(command: Command) -> bytes:
    fields = ''.join(f'{key}={value}\n' for key, value in _desktop_fields(command).items())
    return f'[Desktop Entry]\n{fields}'.encode()


def _desktop_enabled(data: bytes, command: Command) -> bool:
    parser = configparser.ConfigParser(interpolation=None, delimiters=('=',))
    parser.SECTCRE = re.compile(r'\[(?P<header>Desktop Entry)\]$')
    parser.optionxform = str
    try:
        parser.read_string(data.decode())
    except (UnicodeDecodeError, configparser.Error) as exc:
        raise AutostartError('Invalid desktop entry') from exc

    expected = _desktop_fields(command)
    if parser.defaults() or parser.sections() != ['Desktop Entry']:
        raise AutostartError('Unexpected desktop entry sections')
    entry = parser['Desktop Entry']
    if not expected.keys() <= entry.keys():
        raise AutostartError('Incomplete desktop entry')
    if entry.keys() - expected.keys() - {'Hidden', 'X-GNOME-Autostart-enabled'}:
        raise EntryConflict('Unexpected desktop entry fields')
    if any(entry[key] != value for key, value in expected.items()):
        raise EntryConflict('Different desktop entry')
    hidden = entry.get('Hidden', 'false')
    enabled = entry.get('X-GNOME-Autostart-enabled', 'true')
    if hidden not in ('true', 'false') or enabled not in ('true', 'false'):
        raise AutostartError('Invalid desktop autostart flags')
    return hidden == 'false' and enabled == 'true'


_PLIST_LABEL = 'io.github.BushlanovDev.AndroidTVRemoteControl'


def _plist_path() -> Path:
    return Path.home() / 'Library' / 'LaunchAgents' / f'{_PLIST_LABEL}.plist'


def _plist_entry(command: Command) -> dict[str, object]:
    return {'Label': _PLIST_LABEL, 'ProgramArguments': list(command), 'RunAtLoad': True}


def _plist_data(command: Command) -> bytes:
    return plistlib.dumps(_plist_entry(command))


class _PlistDict(dict):
    def __setitem__(self, key, value):
        if key in self:
            raise ValueError('Duplicate plist key')
        super().__setitem__(key, value)


def _plist_enabled(data: bytes, command: Command) -> bool:
    try:
        entry = plistlib.loads(data, dict_type=_PlistDict)
    except (
        plistlib.InvalidFileException,
        ExpatError,
        ValueError,
        TypeError,
        LookupError,
        OverflowError,
        AttributeError,
    ) as exc:
        raise AutostartError('Invalid LaunchAgent plist') from exc
    if not isinstance(entry, dict):
        raise AutostartError('Invalid LaunchAgent plist')
    if entry != _plist_entry(command) or entry['RunAtLoad'] is not True:
        raise EntryConflict('Unexpected LaunchAgent configuration')
    return True


def _current_command() -> Command:
    return _command(
        sys.platform,
        Path(sys.executable),
        Path(__file__).absolute().with_name('main.py'),
        frozen=getattr(sys, 'frozen', False),
    )


@contextmanager
def _autostart_errors() -> Iterator[None]:
    try:
        yield
    except AutostartError:
        raise
    except (OSError, ValueError, RuntimeError) as exc:
        raise AutostartError(str(exc)) from exc


def _file_backend():
    if sys.platform == 'linux':
        return _desktop_path(), _desktop_enabled, _desktop_data
    if sys.platform == 'darwin':
        return _plist_path(), _plist_enabled, _plist_data
    raise AutostartError(f'Unsupported platform: {sys.platform}')


def is_enabled() -> bool:
    with _autostart_errors():
        command = _current_command()
        if sys.platform == 'win32':
            return _windows_enabled(command)
        path, check, _ = _file_backend()
        data = _read_file(path)
        return data is not None and check(data, command)


def set_enabled(enabled: bool) -> None:
    with _autostart_errors():
        if is_enabled() == enabled:
            return
        command = _current_command()
        if enabled:
            _validate(command)
        if sys.platform == 'win32':
            _set_windows(command, enabled)
        else:
            path, _, encode = _file_backend()
            _store_file(path, encode(command) if enabled else None)
