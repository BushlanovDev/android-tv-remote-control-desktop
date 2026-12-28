from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QEvent, QRect, QSize, Qt
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon

from main import MainWindow
from ui_widgets import NeuCircleButton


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
    assert tray_window.size() == QSize(340, 537)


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


def test_settings_while_hidden(qtbot, tray_window, startup):
    settings = tray_window.tray_icon.contextMenu().actions()[1]
    assert tray_window._settings_dialog is None
    tray_window.hide()
    settings.trigger()
    dialog = tray_window._settings_dialog
    qtbot.addWidget(dialog)
    assert dialog.isVisible()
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
