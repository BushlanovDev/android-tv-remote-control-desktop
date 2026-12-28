import os
import plistlib
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

import autostart
from autostart import (
    AutostartError,
    EntryConflict,
    _command,
    _desktop_data,
    _desktop_enabled,
    _desktop_exec,
    _desktop_path,
    _plist_data,
    _plist_enabled,
    _plist_path,
    _read_file,
    _store_file,
    _validate,
)


@pytest.fixture
def script(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = tmp_path / 'Мой пульт' / 'main.py'
    path.parent.mkdir()
    path.touch()
    return path


@pytest.mark.parametrize('platform', ['linux', 'darwin'])
def test_venv_path(platform, script):
    python = script.parent / 'venv' / 'bin' / 'python'
    python.parent.mkdir(parents=True)
    if os.name == 'posix':
        target = script.with_name('system-python')
        target.touch()
        python.symlink_to(target)
    else:
        python.touch()
    command = _command(platform, python, script, frozen=False)
    assert command == (str(python), str(script))
    _validate(command)
    script.unlink()
    with pytest.raises(AutostartError):
        _validate(command)


@pytest.fixture
def windows_python(script):
    python = script.parent / 'venv' / 'Scripts' / 'python.exe'
    python.parent.mkdir(parents=True)
    python.touch()
    return python


def test_source_windows(windows_python, script):
    pythonw = windows_python.with_name('pythonw.exe')
    pythonw.touch()
    command = _command('win32', windows_python, script, frozen=False)
    assert command == (str(pythonw), str(script))
    _validate(command)


def test_missing_pythonw(windows_python, script):
    command = _command('win32', windows_python, script, frozen=False)
    with pytest.raises(AutostartError):
        _validate(command)


@pytest.mark.parametrize('platform', ['win32', 'linux', 'darwin'])
def test_frozen(platform, script):
    binary = script.with_name('remote')
    binary.touch()
    command = _command(platform, binary, script, frozen=True)
    assert command == (str(binary),)
    _validate(command)


def test_app_bundle(script):
    bundle = script.parent / 'Remote.app'
    binary = bundle / 'Contents' / 'MacOS' / 'main'
    assert _command('darwin', binary, script, frozen=True) == ('/usr/bin/open', str(bundle))
    standalone = bundle / 'main'
    assert _command('darwin', standalone, script, frozen=True) == (str(standalone),)


@pytest.mark.parametrize('argument', ['', 'Мой пульт/main.py', 'a\0b', 'a\nb', 'a\rb'])
def test_invalid_argument(script, argument):
    with pytest.raises(AutostartError):
        _validate((str(script), argument))


RUN_NAME = 'AndroidTVRemoteControl'
ORIGINAL = ('control.exe', 1)
WINDOWS_COMMAND = (r'C:\Мой пульт\pythonw.exe', r'C:\Мой пульт\main.py')
WINDOWS_LINE = r'"C:\Мой пульт\pythonw.exe" "C:\Мой пульт\main.py"'


@pytest.fixture
def registry(monkeypatch):
    fake = SimpleNamespace(
        HKEY_CURRENT_USER=object(),
        REG_SZ=1,
        KEY_QUERY_VALUE=1,
        KEY_SET_VALUE=2,
        values={'ControlTV': ORIGINAL},
        writes=[],
        exists=True,
    )

    def open_key(root, path, reserved, access, *, create=False):
        assert root is fake.HKEY_CURRENT_USER
        assert path == r'Software\Microsoft\Windows\CurrentVersion\Run'
        assert reserved == 0
        if create:
            fake.writes.append('create')
            fake.exists = True
        if not fake.exists:
            raise FileNotFoundError
        return nullcontext(access)

    def query(key, name):
        assert key & fake.KEY_QUERY_VALUE
        if name not in fake.values:
            raise FileNotFoundError
        return fake.values[name]

    def write(key, name, reserved, kind, value):
        assert key & fake.KEY_SET_VALUE
        assert reserved == 0
        fake.writes.append(('set', name))
        fake.values[name] = (value, kind)

    def delete(key, name):
        assert key & fake.KEY_SET_VALUE
        fake.writes.append(('delete', name))
        del fake.values[name]

    fake.OpenKey = open_key
    fake.CreateKeyEx = lambda *args: open_key(*args, create=True)
    fake.QueryValueEx = query
    fake.SetValueEx = write
    fake.DeleteValue = delete
    monkeypatch.setitem(sys.modules, 'winreg', fake)
    return fake


def test_windows_round_trip(registry):
    assert not autostart._windows_enabled(WINDOWS_COMMAND)
    assert registry.writes == []
    autostart._set_windows(WINDOWS_COMMAND, True)
    assert registry.values[RUN_NAME] == (WINDOWS_LINE, registry.REG_SZ)
    assert autostart._windows_enabled(WINDOWS_COMMAND)
    registry.writes.clear()
    autostart._set_windows(WINDOWS_COMMAND, True)
    assert registry.writes == []
    autostart._set_windows(WINDOWS_COMMAND, False)
    autostart._set_windows(WINDOWS_COMMAND, False)
    assert registry.writes == [('delete', RUN_NAME)]
    assert registry.values == {'ControlTV': ORIGINAL}


def test_windows_path_case(registry):
    registry.values[RUN_NAME] = (WINDOWS_LINE.swapcase(), registry.REG_SZ)
    assert autostart._windows_enabled(WINDOWS_COMMAND)
    autostart._set_windows(WINDOWS_COMMAND, False)
    assert RUN_NAME not in registry.values


def test_windows_missing_key(registry):
    registry.exists = False
    assert not autostart._windows_enabled(WINDOWS_COMMAND)
    autostart._set_windows(WINDOWS_COMMAND, False)
    assert registry.writes == []
    autostart._set_windows(WINDOWS_COMMAND, True)
    assert autostart._windows_enabled(WINDOWS_COMMAND)


@pytest.mark.parametrize('entry', [('other.exe', 1), (WINDOWS_LINE, 2)])
def test_windows_conflict(registry, entry):
    registry.values[RUN_NAME] = entry
    with pytest.raises(EntryConflict):
        autostart._windows_enabled(WINDOWS_COMMAND)
    for enabled in (True, False):
        with pytest.raises(EntryConflict):
            autostart._set_windows(WINDOWS_COMMAND, enabled)
    assert registry.writes == []


def test_windows_limit(registry):
    limit = 'C:\\A ' + 'a' * 253
    autostart._set_windows((limit,), True)
    assert registry.values[RUN_NAME] == (f'"{limit}"', registry.REG_SZ)
    autostart._set_windows((limit,), False)
    registry.exists = False
    registry.writes.clear()
    for path in (limit + 'a', limit[:-1] + '📺'):
        with pytest.raises(AutostartError):
            autostart._set_windows((path,), True)
    assert registry.writes == []


def test_windows_denied(registry):
    def denied(key, name):
        raise PermissionError

    registry.QueryValueEx = denied
    with pytest.raises(PermissionError):
        autostart._windows_enabled(WINDOWS_COMMAND)


@pytest.mark.parametrize('config', [None, '', 'relative', 'absolute'])
def test_desktop_path(tmp_path, monkeypatch, config):
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path))
    base = tmp_path / '.config'
    if config is None:
        monkeypatch.delenv('XDG_CONFIG_HOME', raising=False)
    else:
        if config == 'absolute':
            base = tmp_path / config
            config = str(base)
        monkeypatch.setenv('XDG_CONFIG_HOME', config)
    path = _desktop_path()
    assert path == base / 'autostart' / 'io.github.BushlanovDev.AndroidTVRemoteControl.desktop'
    assert _read_file(path) is None
    _store_file(path, None)
    assert not path.parent.exists()
    _store_file(path, b'data')
    assert _read_file(path) == b'data'
    _store_file(path, None)
    assert not path.exists()


def test_desktop_exec():
    assert _desktop_exec(('/opt/TV Remote', '/home/Я/100%')) == '"/opt/TV Remote" "/home/Я/100%%"'
    assert _desktop_exec(('/a$b"c\\d`',)) == r'"/a\\$b\\"c\\\\d\\`"'


@pytest.mark.parametrize('command', [('/opt/a=b',), ('/a', 'b\n'), ('/a\r',)])
def test_desktop_invalid_command(command):
    with pytest.raises(AutostartError):
        _desktop_exec(command)


@pytest.mark.parametrize('flag', [b'Hidden=true', b'X-GNOME-Autostart-enabled=false'])
def test_desktop_disabled(flag):
    command = ('/opt/Я%',)
    data = _desktop_data(command)
    assert (
        data
        == (
            '[Desktop Entry]\nType=Application\nName=Android TV Remote Control\nTerminal=false\nExec="/opt/Я%%"\n'
        ).encode()
    )
    assert _desktop_enabled(data, command)
    assert not _desktop_enabled(data + flag + b'\n', command)
    with pytest.raises(EntryConflict):
        _desktop_enabled(data, ('/other',))


@pytest.mark.parametrize(
    'data',
    [
        b'\xff',
        b'bad',
        b'[Desktop Entry]\nExec="/a"',
        _desktop_data(('/a',)).replace(b'Name=', b'name='),
        _desktop_data(('/a',)).replace(b'[Desktop Entry]', b'[Desktop Entry]garbage'),
    ],
)
def test_desktop_corrupt(data):
    with pytest.raises(AutostartError):
        _desktop_enabled(data, ('/a',))


def test_desktop_unknown_launch_method():
    command = ('/remote',)
    with pytest.raises(EntryConflict):
        _desktop_enabled(_desktop_data(command) + b'DBusActivatable=true\n', command)


@pytest.mark.skipif(os.name != 'posix', reason='Creating links may require elevation')
@pytest.mark.parametrize('broken', [True, False])
def test_link_target(tmp_path, broken):
    target = tmp_path / 'target'
    if not broken:
        target.write_bytes(b'original')
    path = tmp_path / 'link'
    path.symlink_to(target)
    with pytest.raises(AutostartError):
        _read_file(path)
    for data in (b'new', None):
        with pytest.raises(AutostartError):
            _store_file(path, data)
        assert path.is_symlink()
    if broken:
        assert not target.exists()
    else:
        assert target.read_bytes() == b'original'


def test_desktop_directory(tmp_path):
    with pytest.raises(AutostartError):
        _read_file(tmp_path)
    with pytest.raises(AutostartError):
        _store_file(tmp_path, b'new')


def test_failed_write_cleanup(tmp_path, monkeypatch):
    # Keep a reference so cleanup cannot rely on garbage collection.
    temp = autostart.tempfile.NamedTemporaryFile(dir=tmp_path, delete_on_close=False)
    monkeypatch.setattr(autostart.tempfile, 'NamedTemporaryFile', lambda **kwargs: temp)

    def fail_write(data):
        raise OSError('Disk full')

    monkeypatch.setattr(temp, 'write', fail_write)
    with pytest.raises(OSError, match='Disk full'):
        _store_file(tmp_path / 'entry', b'new')
    assert temp.closed
    assert not Path(temp.name).exists()


def test_failed_replace(tmp_path, monkeypatch):
    path = tmp_path / 'entry'
    path.write_bytes(b'original')

    def deny(source, dest):
        assert Path(source).parent == tmp_path
        assert dest == path
        raise PermissionError

    monkeypatch.setattr(os, 'replace', deny)
    with pytest.raises(PermissionError):
        _store_file(path, b'new')
    assert path.read_bytes() == b'original'
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    'command',
    [
        ('/usr/bin/open', '/Applications/Мой пульт.app'),
        ('/Applications/Мой пульт',),
        ('/Мой пульт/venv/bin/python', '/Мой пульт/main.py'),
    ],
)
def test_plist_round_trip(tmp_path, monkeypatch, command):
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    label = 'io.github.BushlanovDev.AndroidTVRemoteControl'
    assert _plist_path() == tmp_path / 'Library' / 'LaunchAgents' / f'{label}.plist'
    data = _plist_data(command)
    assert data.startswith(b'<?xml')
    assert plistlib.loads(data) == {'Label': label, 'ProgramArguments': list(command), 'RunAtLoad': True}
    assert _plist_enabled(data, command)


@pytest.mark.parametrize(
    'change',
    [
        {'Label': 'other'},
        {'ProgramArguments': ['/other']},
        {'KeepAlive': True},
        {'RunAtLoad': 1},
        {'RunAtLoad': False},
    ],
)
def test_plist_conflict(change):
    command = ('/remote',)
    changed = plistlib.loads(_plist_data(command)) | change
    with pytest.raises(EntryConflict):
        _plist_enabled(plistlib.dumps(changed), command)


@pytest.mark.parametrize('data', [b'not a plist', b'<plist><dict>', b'<plist><date>bad</date></plist>'])
def test_plist_corrupt(data):
    with pytest.raises(AutostartError):
        _plist_enabled(data, ('/remote',))


def test_plist_non_dictionary():
    with pytest.raises(AutostartError) as error:
        _plist_enabled(plistlib.dumps(['unexpected']), ('/remote',))
    assert not isinstance(error.value, EntryConflict)


def test_plist_duplicate_arguments():
    command = ('/remote',)
    key = b'<key>ProgramArguments</key>'
    data = _plist_data(command).replace(key, key + b'<array><string>/other</string></array>' + key)
    with pytest.raises(AutostartError):
        _plist_enabled(data, command)


@pytest.fixture(params=['win32', 'linux', 'darwin'])
def backend(request, tmp_path, monkeypatch, registry):
    binary = tmp_path / 'Remote App'
    binary.touch(mode=0o755)
    system = SimpleNamespace(platform=request.param, executable=str(binary), frozen=True)
    monkeypatch.setattr(autostart, 'sys', system)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: tmp_path))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'xdg'))

    def snapshot():
        if system.platform == 'win32':
            return registry.values.copy(), registry.writes.copy()
        path = autostart._desktop_path() if system.platform == 'linux' else autostart._plist_path()
        return path.read_bytes(), path.stat().st_ino

    def replace_with_other_command():
        other = (str(tmp_path / 'other'),)
        if system.platform == 'win32':
            registry.values['AndroidTVRemoteControl'] = (other[0], registry.REG_SZ)
        elif system.platform == 'linux':
            autostart._desktop_path().write_bytes(autostart._desktop_data(other))
        else:
            autostart._plist_path().write_bytes(autostart._plist_data(other))

    return SimpleNamespace(
        binary=binary,
        snapshot=snapshot,
        replace_with_other_command=replace_with_other_command,
    )


def test_public_round_trip(backend):
    assert not autostart.is_enabled()
    autostart.set_enabled(True)
    saved = backend.snapshot()
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    assert backend.snapshot() == saved
    autostart.set_enabled(False)
    autostart.set_enabled(False)
    assert not autostart.is_enabled()


def test_entry_changed_since_open(backend):
    autostart.set_enabled(True)
    assert autostart.is_enabled()
    backend.replace_with_other_command()
    before = backend.snapshot()
    for action in (autostart.is_enabled, lambda: autostart.set_enabled(True), lambda: autostart.set_enabled(False)):
        with pytest.raises(autostart.EntryConflict):
            action()
        assert backend.snapshot() == before


def test_remove_missing_target(backend):
    autostart.set_enabled(True)
    backend.binary.unlink()
    assert autostart.is_enabled()
    autostart.set_enabled(False)
    assert not autostart.is_enabled()
    with pytest.raises(autostart.AutostartError):
        autostart.set_enabled(True)


@pytest.mark.usefixtures('backend')
def test_unavailable(monkeypatch):
    def denied(_):
        raise PermissionError

    monkeypatch.setattr(autostart, '_read_file', denied)
    monkeypatch.setattr(autostart, '_windows_enabled', denied)
    for action in (autostart.is_enabled, lambda: autostart.set_enabled(True), lambda: autostart.set_enabled(False)):
        with pytest.raises(autostart.AutostartError) as error:
            action()
        assert isinstance(error.value.__cause__, PermissionError)


def test_public_unsupported(monkeypatch, tmp_path):
    system = SimpleNamespace(platform='unsupported', executable=str(tmp_path / 'app'), frozen=True)
    monkeypatch.setattr(autostart, 'sys', system)
    with pytest.raises(autostart.AutostartError):
        autostart.is_enabled()


@pytest.mark.usefixtures('backend')
def test_public_corrupt(registry):
    autostart.set_enabled(True)
    if autostart.sys.platform == 'win32':
        registry.values['AndroidTVRemoteControl'] = ('broken', 0)
    else:
        path = autostart._desktop_path() if autostart.sys.platform == 'linux' else autostart._plist_path()
        path.write_bytes(b'broken')
    with pytest.raises(autostart.AutostartError):
        autostart.is_enabled()
