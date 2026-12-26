from unittest.mock import Mock

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QSystemTrayIcon

from main import MainWindow


@pytest.fixture
def tray_window(qtbot, tmp_path, monkeypatch):
    monkeypatch.setattr(QSystemTrayIcon, 'isSystemTrayAvailable', lambda: True)
    monkeypatch.setattr(QSystemTrayIcon, 'show', lambda self: None)
    monkeypatch.setattr(QSystemTrayIcon, 'isVisible', lambda self: True)
    window = MainWindow(tmp_path)
    qtbot.addWidget(window)
    window.show()
    return window


def test_tray_menu(tray_window):
    menu = tray_window.tray_icon.contextMenu()
    menu.aboutToShow.emit()
    toggle, separator, quit_action = menu.actions()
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


def test_without_tray(qtbot, window, monkeypatch):
    exit_app = Mock()
    monkeypatch.setattr(window, '_exit_app', exit_app)
    window.show()
    qtbot.keyClick(window, Qt.Key_Escape)
    assert window.isMinimized()
    exit_app.assert_not_called()
    window.close()
    exit_app.assert_called_once()


@pytest.mark.asyncio
async def test_tray_exit(tray_window, qapp, monkeypatch):
    quit_app = Mock()
    monkeypatch.setattr(qapp, 'quit', quit_app)
    tray_window.tray_icon.contextMenu().actions()[-1].trigger()
    await tray_window._shutdown_task
    quit_app.assert_called_once()
