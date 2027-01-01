import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from androidtvremote2 import ConnectionClosed
from PyQt5.QtCore import QEvent, QPoint, QRect, Qt
from PyQt5.QtWidgets import QApplication

import remote_control
import voice
from main import ConnectionState
from ui_widgets import ACCENT_COLOR, TEXT_BRIGHT_COLOR


@pytest.fixture
def mic(monkeypatch, client):
    client.start_voice = AsyncMock(return_value=Mock())
    mic = Mock()
    mic.stop.return_value = []
    monkeypatch.setattr(voice, 'Microphone', lambda: mic)
    return mic


@pytest.mark.parametrize('height', [538, 640, 730])
def test_alignment(window, monkeypatch, height):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, height))
    window.show()
    QApplication.processEvents()
    left, right = window._rockers
    button = window.voice_button
    assert button._icon_name == 'microphone'
    assert button.focus_rect().size() == window._compact_keys[4].focus_rect().size()
    assert button.accessibleName() == button.toolTip() == 'Hold to speak'
    for widget, above in zip((left, button, right), window._compact_keys[3:], strict=True):
        assert abs(widget.geometry().center().x() - above.geometry().center().x()) <= 1
        assert abs(widget.geometry().center().y() - left.geometry().center().y()) <= 1
    assert left.geometry().right() < button.x()
    assert button.geometry().right() < right.x()
    window._toggle_remote()
    assert not button.isVisible()
    assert (1, 2) not in window.full.buttons


@pytest.mark.asyncio
async def test_capability(window, client):
    assert not window.voice_button.isEnabled()
    client.is_voice_enabled = False
    await window._pair()
    assert remote_control.AndroidTVRemote.call_args.kwargs['enable_voice'] is True
    assert not window.voice_button.isEnabled()
    assert window.dpad.isEnabled()
    available = client.add_is_available_updated_callback.call_args.args[0]
    available(False)
    client.is_voice_enabled = True
    available(True)
    assert window.voice_button.isEnabled()
    available(False)
    assert not window.voice_button.isEnabled()


@pytest.mark.asyncio
async def test_hold(window, client, mic, qtbot):
    await window._pair()
    window.show()
    button = window.voice_button
    original = window.search_label.text()
    qtbot.mousePress(button, Qt.LeftButton)
    assert button._content_color(button.isDown()).name() == TEXT_BRIGHT_COLOR.lower()
    assert window.search_label.text() == 'Starting voice...'
    mic.start.assert_not_called()
    await asyncio.sleep(0)
    mic.start.assert_called_once()
    assert window.search_label.text() == 'Listening...'
    assert button._content_color(button.isDown()).name() == ACCENT_COLOR.lower()
    qtbot.mouseRelease(button, Qt.LeftButton, pos=QPoint(2, 2))
    mic.stop.assert_called_once_with(flush=True)
    client.start_voice.return_value.end.assert_called_once()
    assert window.search_label.text() == original


@pytest.mark.asyncio
async def test_digit_pad(window, qtbot, mic):
    await window._pair()
    window.show()
    button = window.voice_button
    button.setFocus()
    qtbot.keyPress(button, Qt.Key_Space)
    await asyncio.sleep(0)
    window._toggle_digit_pad()
    mic.stop.assert_called_once_with(flush=False)
    assert button.focusPolicy() == Qt.NoFocus
    assert not button.hasFocus()
    window._close_digit_pad()
    assert button.focusPolicy() == Qt.StrongFocus


@pytest.mark.asyncio
@pytest.mark.parametrize('action', ['full', 'hide', 'deactivate', 'disconnect'])
async def test_interrupt(window, client, mic, qtbot, action):
    await window._pair()
    window.show()
    qtbot.mousePress(window.voice_button, Qt.LeftButton)
    await asyncio.sleep(0)
    if action == 'full':
        window._toggle_remote()
    elif action == 'hide':
        window.hide()
    elif action == 'deactivate':
        QApplication.sendEvent(window, QEvent(QEvent.WindowDeactivate))
    elif action == 'disconnect':
        available = client.add_is_available_updated_callback.call_args.args[0]
        available(False)
        assert window.search_label.text() == 'Reconnecting...'
        available(True)
    mic.stop.assert_called_once_with(flush=False)
    client.start_voice.return_value.end.assert_called_once()
    assert not window.voice_button.isDown()


@pytest.mark.asyncio
async def test_shutdown(window, mic, qtbot, qapp, monkeypatch):
    monkeypatch.setattr(qapp, 'quit', Mock())
    await window._pair()
    window.show()
    qtbot.mousePress(window.voice_button, Qt.LeftButton)
    await asyncio.sleep(0)
    window._exit_app()
    await window._shutdown_task
    mic.stop.assert_called_once_with(flush=False)
    assert not window.voice_button.isDown()


@pytest.mark.asyncio
async def test_error_status(window, client, mic, qtbot):
    await window._pair()
    window.show()
    mic.start.side_effect = OSError('No microphone')
    qtbot.mousePress(window.voice_button, Qt.LeftButton)
    await asyncio.sleep(0)
    assert window.search_label.text() == 'No microphone'
    assert window.dpad.isEnabled()
    qtbot.mouseRelease(window.voice_button, Qt.LeftButton)
    window._voice_error_timer.timeout.emit()
    assert window.search_label.text() == '192.0.2.1'
    client.start_voice.side_effect = ConnectionClosed()
    qtbot.mousePress(window.voice_button, Qt.LeftButton)
    await asyncio.sleep(0)
    assert window._state == ConnectionState.RECONNECTING
    assert window.search_label.text() == 'Reconnecting...'
