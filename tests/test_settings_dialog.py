import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

import settings_dialog
from autostart import AutostartError, EntryConflict
from preferences import read_start_in_tray, write_start_in_tray
from settings_dialog import SettingsDialog


@pytest.fixture
def dialog(qtbot, startup, tmp_path):
    dialog = SettingsDialog(tmp_path / 'settings.ini')
    qtbot.addWidget(dialog)
    return dialog


def test_present_refreshes(dialog, startup):
    dialog.present()
    assert not dialog.isModal()
    assert not dialog.testAttribute(Qt.WA_QuitOnClose)
    assert dialog.toggle.accessibleName() == 'Start at login'
    assert dialog.hint.text() == 'Launch the app when I sign in.'
    assert dialog.tray_toggle.accessibleName() == 'Start in tray'
    assert dialog.tray_toggle.hint.text() == 'Hide the remote on startup.'
    assert not dialog.tray_toggle.isChecked()
    assert not dialog.toggle.isChecked()
    dialog.move(-10000, -10000)
    startup.read.return_value = True
    dialog.present()
    assert QApplication.screenAt(dialog.geometry().center())
    assert dialog.toggle.isChecked()
    startup.write.assert_not_called()


@pytest.mark.parametrize('action', ['space', 'caption'])
def test_apply_once(dialog, startup, qtbot, action):
    dialog.present()
    startup.read.side_effect = [False, True]
    dialog.present()
    if action == 'space':
        qtbot.keyClick(dialog.toggle, Qt.Key_Space)
    else:
        pos = dialog.hint.geometry().center()
        assert dialog.toggle.childAt(pos) is None
        qtbot.mouseClick(dialog.toggle, Qt.LeftButton, pos=pos)
    startup.write.assert_called_once_with(True)
    assert dialog.toggle.isChecked()
    assert startup.read.call_count == 3  # noqa: PLR2004


def test_write_not_confirmed(dialog, startup):
    dialog.present()
    dialog.toggle.click()
    assert not dialog.toggle.isChecked()
    assert dialog.hint.text() == 'Could not update startup settings. Try again.'


def test_write_denied(dialog, startup):
    startup.read.return_value = True
    startup.write.side_effect = AutostartError()
    dialog.present()
    dialog.toggle.click()
    startup.write.assert_called_once_with(False)
    assert dialog.toggle.isChecked()
    assert dialog.toggle.isEnabled()
    assert dialog.hint.text() == 'Could not update startup settings. Try again.'


def test_read_denied(dialog, startup):
    startup.read.side_effect = AutostartError()
    dialog.present()
    assert not dialog.toggle.isEnabled()
    assert dialog.hint.text() == 'Could not read startup settings. Reopen Settings to retry.'
    startup.write.assert_not_called()


def test_conflict_recovers(dialog, startup):
    startup.read.side_effect = [EntryConflict(), False]
    dialog.present()
    assert not dialog.toggle.isEnabled()
    assert dialog.hint.text() == 'Another startup entry exists. Check your login items.'
    dialog.present()
    assert dialog.toggle.isEnabled()
    assert not dialog.toggle.isChecked()
    assert dialog.hint.text() == 'Launch the app when I sign in.'
    startup.write.assert_not_called()


def test_conflict_after_write(dialog, startup):
    startup.read.side_effect = [False, EntryConflict()]
    startup.write.side_effect = EntryConflict()
    dialog.present()
    dialog.toggle.click()
    assert not dialog.toggle.isEnabled()
    assert dialog.hint.text() == 'Another startup entry exists. Check your login items.'
    assert dialog.hint.height() >= dialog.hint.heightForWidth(dialog.hint.width())


def test_dialog_keyboard(dialog, qtbot):
    dialog.present()
    dialog.toggle.setFocus()
    qtbot.waitUntil(dialog.toggle.hasFocus)
    qtbot.keyClick(dialog.toggle, Qt.Key_Tab)
    assert dialog.tray_toggle.hasFocus()
    qtbot.keyClick(dialog.tray_toggle, Qt.Key_Tab)
    assert dialog.auto_toggle.hasFocus()
    qtbot.keyClick(dialog.auto_toggle, Qt.Key_Tab)
    assert dialog.close_button.hasFocus()
    qtbot.keyClick(dialog.close_button, Qt.Key_Escape)
    assert not dialog.isVisible()


def test_close_button(dialog, startup):
    dialog.present()
    assert dialog.close_button.accessibleName() == 'Close settings'
    dialog.close_button.click()
    assert not dialog.isVisible()
    startup.write.assert_not_called()


@pytest.mark.parametrize('action', ['space', 'caption'])
def test_tray_apply(dialog, startup, tmp_path, qtbot, action):
    path = tmp_path / 'settings.ini'
    dialog.present()
    assert not path.exists()
    toggle = dialog.tray_toggle
    if action == 'space':
        qtbot.keyClick(toggle, Qt.Key_Space)
    else:
        qtbot.mouseClick(toggle, Qt.LeftButton, pos=toggle.hint.geometry().center())
    assert read_start_in_tray(path)
    dialog.close()
    dialog.present()
    assert toggle.isChecked()
    write_start_in_tray(path, False)
    dialog.present()
    assert not toggle.isChecked()
    startup.write.assert_not_called()


def test_tray_independent(dialog, startup):
    startup.read.side_effect = AutostartError()
    dialog.present()
    assert not dialog.toggle.isEnabled()
    assert dialog.tray_toggle.isEnabled()
    dialog.tray_toggle.click()
    assert dialog.tray_toggle.isChecked()
    startup.write.assert_not_called()


def test_tray_read_error(dialog, tmp_path):
    path = tmp_path / 'settings.ini'
    path.write_text('[General]\nmalformed\nstart_in_tray=true\n', encoding='utf-8')
    dialog.present()
    assert dialog.toggle.isEnabled()
    assert not dialog.tray_toggle.isEnabled()
    assert not dialog.auto_toggle.isEnabled()
    assert not dialog.tray_toggle.isChecked()
    assert 'Could not' in dialog.tray_toggle.hint.text()
    dialog.present()
    assert not dialog.tray_toggle.isEnabled()
    path.write_text('[General]\nstart_in_tray=true\n', encoding='utf-8')
    dialog.present()
    assert dialog.tray_toggle.isEnabled()
    assert dialog.tray_toggle.isChecked()


def test_auto_connect_toggle(dialog, qtbot, tmp_path):
    changes = []
    dialog.auto_connect_changed.connect(changes.append)
    dialog.present()
    toggle = dialog.auto_toggle
    assert toggle.accessibleName() == 'Auto connect'
    assert not toggle.isChecked()
    assert toggle.hint.height() >= toggle.hint.heightForWidth(toggle.hint.width())
    qtbot.keyClick(toggle, Qt.Key_Space)
    assert settings_dialog.read_auto_connect(tmp_path / 'settings.ini')
    dialog.close()
    dialog.present()
    assert toggle.isChecked()
    assert changes == [True]
    toggle.click()
    assert changes == [True, False]


def test_auto_connect_write_error(dialog, monkeypatch):
    def fail(path, enabled):
        raise OSError

    changes = []
    dialog.auto_connect_changed.connect(changes.append)
    dialog.present()
    monkeypatch.setattr(settings_dialog, 'write_auto_connect', fail)
    dialog.auto_toggle.click()
    assert not dialog.auto_toggle.isChecked()
    assert 'Could not' in dialog.auto_toggle.hint.text()
    assert changes == []


def test_tray_write_error(dialog, monkeypatch):
    def fail(path, enabled):
        raise OSError

    dialog.present()
    monkeypatch.setattr(settings_dialog, 'write_start_in_tray', fail)
    dialog.tray_toggle.click()
    assert not dialog.tray_toggle.isChecked()
    assert dialog.tray_toggle.isEnabled()
    assert 'Could not' in dialog.tray_toggle.hint.text()
    assert dialog.toggle.isEnabled()
