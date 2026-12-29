import asyncio
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from PyQt5.QtCore import QEvent, QRect, QSize, Qt
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon

import main
from main import MainWindow
from preferences import (
    read_full_remote_on_startup,
    read_start_in_tray,
    write_auto_connect,
    write_full_remote_on_startup,
    write_start_in_tray,
)
from remote_control import PairingCancelledError
from ui_widgets import NeuCircleButton


@pytest.fixture
def remote_app(qapp, monkeypatch):
    monkeypatch.setattr(main, 'configure_logging', Mock())
    monkeypatch.setattr(main.asyncio, 'set_event_loop', Mock())
    monkeypatch.setattr(qapp, 'setFont', Mock())
    monkeypatch.setattr(qapp, 'setWindowIcon', Mock())
    previous = qapp.quitOnLastWindowClosed()
    qapp.setQuitOnLastWindowClosed(True)
    yield qapp
    qapp.setQuitOnLastWindowClosed(previous)


@pytest.mark.parametrize('accept', [True, False])
def test_hidden_pairing_keeps_running(remote_app, tmp_path, monkeypatch, qtbot, accept):
    write_start_in_tray(tmp_path / 'settings.ini', True)
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: True)
    monkeypatch.setattr(QSystemTrayIcon, 'show', lambda self: None)
    monkeypatch.setattr(QSystemTrayIcon, 'isVisible', lambda self: True)
    original = MainWindow.show_on_startup
    resumed = []

    async def pair(window):
        def finish():
            if accept:
                window._dialog.setTextValue('abc123')
                window._dialog.accept()
            else:
                window._dialog.reject()

        asyncio.get_running_loop().call_soon(finish)
        try:
            code = await window._request_pairing_code()
        except PairingCancelledError:
            code = None
        await asyncio.sleep(0.01)
        resumed.append(code)
        window._exit_app()

    def start(window):
        original(window)
        assert not window.isVisible()
        qtbot.addWidget(window, before_close_func=lambda w: setattr(w, '_is_shutting_down', True))
        loop.create_task(pair(window))
        loop.call_later(2, remote_app.quit)

    loop = main.QEventLoop(remote_app)
    monkeypatch.setattr(main, 'QEventLoop', lambda app: loop)
    monkeypatch.setattr(MainWindow, 'show_on_startup', start)
    main.run_remote(remote_app, tmp_path)
    assert resumed == ['abc123' if accept else None]


@pytest.fixture
def launch_remote(qtbot, remote_app, tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'QEventLoop', MagicMock())
    windows = []

    def create_window(data_dir):
        remote = MainWindow(data_dir)
        qtbot.addWidget(remote, before_close_func=lambda w: setattr(w, '_is_shutting_down', True))
        windows.append(remote)
        return remote

    def launch(tray):
        if tray == 'bad_icon':
            monkeypatch.setattr(main, 'ICON_PATH', tmp_path / 'missing.ico')
        monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: tray != 'missing')
        monkeypatch.setattr(QSystemTrayIcon, 'show', lambda self: None)
        monkeypatch.setattr(QSystemTrayIcon, 'isVisible', lambda self: not self.icon().isNull())
        shows = Mock(return_value=None)
        monkeypatch.setattr(MainWindow, 'showEvent', shows)
        monkeypatch.setattr(main, 'MainWindow', create_window)
        main.run_remote(remote_app, tmp_path)
        return windows[0], shows.call_count

    return launch


@pytest.mark.parametrize('hidden', [True, False])
@pytest.mark.parametrize('mode', ['enabled', 'default', 'broken_keys', 'broken_settings'])
@pytest.mark.usefixtures('client')
def test_auto_connect_startup(remote_app, tmp_path, monkeypatch, hidden, mode):
    path = tmp_path / 'settings.ini'
    write_start_in_tray(path, hidden)
    if mode != 'default':
        write_auto_connect(path, True)
    if mode == 'broken_keys':
        (tmp_path / 'keys').mkdir()
        (tmp_path / 'keys' / 'cert.pem').touch()
    if mode == 'broken_settings':
        path.write_text('broken', encoding='utf-8')
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: True)
    monkeypatch.setattr(QSystemTrayIcon, 'show', lambda self: None)
    monkeypatch.setattr(QSystemTrayIcon, 'isVisible', lambda self: True)
    find = AsyncMock(return_value=['192.0.2.1'])
    monkeypatch.setattr(main.RemoteControl, 'find_android_tv', find)
    original = MainWindow.show_on_startup
    states = []

    def finish(window):
        states.append((window.isVisible(), window.dpad.isEnabled()))
        window._exit_app()

    def start(window):
        original(window)
        loop.call_later(0.05, finish, window)

    loop = main.QEventLoop(remote_app)
    monkeypatch.setattr(main, 'QEventLoop', lambda app: loop)
    monkeypatch.setattr(MainWindow, 'show_on_startup', start)
    main.run_remote(remote_app, tmp_path)
    assert states == [(not hidden or mode == 'broken_settings', mode == 'enabled')]
    assert find.await_count == int(mode == 'enabled')


@pytest.mark.parametrize(
    ('setting', 'tray', 'visible'),
    [
        (None, 'ready', True),
        (False, 'ready', True),
        (True, 'ready', False),
        (True, 'missing', True),
        (True, 'bad_icon', True),
        ('error', 'ready', True),
    ],
)
def test_initial_visibility(launch_remote, tmp_path, setting, tray, visible):
    path = tmp_path / 'settings.ini'
    if setting == 'error':
        path.write_text('[General]\nmalformed\nstart_in_tray=true\n', encoding='utf-8')
    elif setting is not None:
        write_start_in_tray(path, setting)
    window, shows = launch_remote(tray)
    assert not window._expanded
    assert window.isVisible() is visible
    assert shows == int(visible)
    assert window.remote_control.keys == tmp_path / 'keys'
    if not visible:
        action = window.tray_icon.contextMenu().actions()[0]
        assert action.text() == 'Open'
        action.trigger()
        assert window.isVisible()
    if setting is True:
        assert read_start_in_tray(path)


@pytest.mark.parametrize('tray', ['ready', 'missing', 'bad_icon'])
@pytest.mark.parametrize('hidden', [True, False])
@pytest.mark.parametrize('expanded', [True, False])
def test_remote_mode_at_launch(launch_remote, tmp_path, tray, hidden, expanded):
    path = tmp_path / 'settings.ini'
    write_start_in_tray(path, hidden)
    write_full_remote_on_startup(path, expanded)
    window, shows = launch_remote(tray)
    visible = not hidden or tray != 'ready'
    assert shows == int(visible)
    assert window._expanded is expanded
    if not visible:
        window.tray_icon.contextMenu().actions()[0].trigger()
    assert window.full.isVisible() is expanded
    assert window.compact.isVisible() is not expanded


def test_mode_read_failure_keeps_tray(launch_remote, tmp_path, monkeypatch):
    write_start_in_tray(tmp_path / 'settings.ini', True)
    monkeypatch.setattr(main, 'read_full_remote_on_startup', Mock(side_effect=OSError))
    window, shows = launch_remote('ready')
    assert not shows
    assert not window._expanded


@pytest.mark.parametrize('expanded', [True, False])
def test_manual_mode_is_session_only(launch_remote, tmp_path, expanded):
    path = tmp_path / 'settings.ini'
    write_full_remote_on_startup(path, expanded)
    window, _ = launch_remote('ready')
    window.mode_button.click()
    window.hide_button.click()
    window._toggle_window()
    assert window.compact.isVisible() is expanded
    assert window.full.isVisible() is not expanded
    assert read_full_remote_on_startup(path) is expanded


@pytest.fixture
def tray_window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: True)
    monkeypatch.setattr(QSystemTrayIcon, 'show', lambda self: None)
    monkeypatch.setattr(QSystemTrayIcon, 'isVisible', lambda self: True)
    window = MainWindow(tmp_path)
    qtbot.addWidget(window)
    window.show()
    return window


def test_full_tray(tray_window, monkeypatch):
    tray_window.mode_button.click()
    assert tray_window.hide_button.toolTip() == 'Hide to tray'
    tray_window.hide_button.click()
    assert not tray_window.isVisible()
    monkeypatch.setattr(tray_window, '_available_area', lambda: QRect(0, 0, 1280, 537))
    tray_window._toggle_window()
    assert tray_window.full.isVisible()
    assert not tray_window.isMinimized()
    assert tray_window.size() == QSize(349, 537)


def test_hide_action_tracks_tray(tray_window, monkeypatch):
    button = tray_window.hide_button
    with monkeypatch.context() as patch:
        patch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: False)
        QApplication.sendEvent(button, QEvent(QEvent.Enter))
        assert button.toolTip() == button.accessibleName() == 'Minimize'
        tray_window.hide()
    tray_window._toggle_window()
    assert button.toolTip() == button.accessibleName() == 'Hide to tray'


def test_full_minimize(window):
    window.show()
    window.mode_button.click()
    assert window.hide_button.toolTip() == 'Minimize'
    window.hide_button.click()
    assert window.isMinimized()


def test_tray_menu(tray_window):
    menu = tray_window.tray_icon.contextMenu()
    menu.aboutToShow.emit()
    toggle, settings, separator, quit_action = menu.actions()
    assert settings.text() == 'Settings'
    assert not settings.isCheckable()
    assert toggle.text() == 'Hide'
    assert separator.isSeparator()
    assert quit_action.text() == 'Exit'
    toggle.trigger()
    assert not tray_window.isVisible()
    menu.aboutToShow.emit()
    assert toggle.text() == 'Open'
    toggle.trigger()
    assert tray_window.isVisible()
    tray_window.showMinimized()
    menu.aboutToShow.emit()
    assert toggle.text() == 'Open'
    toggle.trigger()
    assert tray_window.isVisible()
    assert not tray_window.isMinimized()


@pytest.mark.parametrize('expanded', [True, False])
@pytest.mark.parametrize('hidden', [True, False])
@pytest.mark.usefixtures('startup')
def test_full_remote_next_launch(launch_remote, tmp_path, qtbot, expanded, hidden):
    path = tmp_path / 'settings.ini'
    write_start_in_tray(path, hidden)
    write_full_remote_on_startup(path, expanded)
    window, _ = launch_remote('ready')
    window._show_settings()
    dialog = window._settings_dialog
    qtbot.addWidget(dialog)
    dialog.full_toggle.click()
    dialog.close()
    assert window.isVisible() is not hidden
    if hidden:
        window._toggle_window()
    assert window.full.isVisible() is expanded
    window.hide()
    second = MainWindow(tmp_path)
    qtbot.addWidget(second)
    second.show_on_startup()
    assert second.isVisible() is not hidden
    if hidden:
        second._toggle_window()
    assert second.full.isVisible() is not expanded
    assert second.compact.isVisible() is expanded


def test_settings_while_hidden(qtbot, tray_window, startup, tmp_path):
    settings = tray_window.tray_icon.contextMenu().actions()[1]
    assert tray_window._settings_dialog is None
    tray_window.hide()
    settings.trigger()
    dialog = tray_window._settings_dialog
    qtbot.addWidget(dialog)
    assert dialog.isVisible()
    dialog.tray_toggle.click()
    assert read_start_in_tray(tmp_path / 'settings.ini')
    assert not tray_window.isVisible()
    dialog.close_button.click()
    assert not dialog.isVisible()
    assert not tray_window._is_shutting_down
    settings.trigger()
    assert tray_window._settings_dialog is dialog
    assert dialog.isVisible()
    assert not tray_window.isVisible()
    settings.trigger()
    assert tray_window._settings_dialog is dialog
    expected_reads = 3
    assert startup.read.call_count == expected_reads
    startup.write.assert_not_called()


def test_settings_minimized(qtbot, tray_window, startup):
    tray_window.showMinimized()
    tray_window.tray_icon.contextMenu().actions()[1].trigger()
    qtbot.addWidget(tray_window._settings_dialog)
    assert tray_window.isMinimized()
    assert tray_window._settings_dialog.isVisible()
    startup.write.assert_not_called()


def test_tray_click_and_close(tray_window):
    activated = tray_window.tray_icon.activated
    activated.emit(QSystemTrayIcon.Context)
    assert tray_window.isVisible()
    activated.emit(QSystemTrayIcon.Trigger)
    assert not tray_window.isVisible()
    activated.emit(QSystemTrayIcon.Trigger)
    assert tray_window.isVisible()
    tray_window.close()
    assert not tray_window.isVisible()
    assert not tray_window._is_shutting_down


def test_escape(qtbot, tray_window):
    tray_window._toggle_digit_pad()
    qtbot.keyClick(tray_window.digit_pad, Qt.Key_Escape)
    assert not tray_window.digit_pad.isVisible()
    assert tray_window.isVisible()
    qtbot.keyClick(tray_window.search_button, Qt.Key_Escape)
    assert not tray_window.isVisible()
    assert not tray_window._is_shutting_down


@pytest.mark.parametrize('expanded', [False, True])
def test_without_tray(qtbot, window, monkeypatch, expanded):
    exit_app = Mock()
    monkeypatch.setattr(window, '_exit_app', exit_app)
    window.show()
    if expanded:
        window.mode_button.click()
    assert window.tray_icon.contextMenu() is None
    assert window._settings_dialog is None
    buttons = window.header.findChildren(NeuCircleButton)
    assert buttons == [window.search_button, window.mode_button, window.hide_button]
    qtbot.keyClick(window, Qt.Key_Escape)
    assert window.isMinimized()
    exit_app.assert_not_called()
    window.close()
    exit_app.assert_called_once()


@pytest.mark.asyncio
async def test_tray_exit(tray_window, qapp, monkeypatch):
    quit_app = Mock()
    monkeypatch.setattr(qapp, 'quit', quit_app)
    tray_window.hide()
    actions = tray_window.tray_icon.contextMenu().actions()
    actions[-1].trigger()
    actions[0].trigger()
    assert not tray_window.isVisible()
    tray_window.tray_icon.activated.emit(QSystemTrayIcon.Trigger)
    assert not tray_window.isVisible()
    await tray_window._shutdown_task
    quit_app.assert_called_once()
