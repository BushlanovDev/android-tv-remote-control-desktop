import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from autostart import AutostartError, EntryConflict
from settings_dialog import SettingsDialog


@pytest.fixture
def dialog(qtbot, startup):
    dialog = SettingsDialog()
    qtbot.addWidget(dialog)
    return dialog


def test_present_refreshes(dialog, startup):
    dialog.present()
    assert not dialog.isModal()
    assert not dialog.testAttribute(Qt.WA_QuitOnClose)
    assert dialog.toggle.accessibleName() == 'Start at login'
    assert dialog.hint.text() == 'Show the remote when I sign in.'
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
    assert dialog.hint.text() == 'Show the remote when I sign in.'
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
    assert dialog.close_button.hasFocus()
    qtbot.keyClick(dialog.close_button, Qt.Key_Escape)
    assert not dialog.isVisible()


def test_close_button(dialog, startup):
    dialog.present()
    assert dialog.close_button.accessibleName() == 'Close settings'
    dialog.close_button.click()
    assert not dialog.isVisible()
    startup.write.assert_not_called()
