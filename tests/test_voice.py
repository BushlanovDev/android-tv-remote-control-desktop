import asyncio
from unittest.mock import AsyncMock, Mock, call

import pytest
from androidtvremote2 import ConnectionClosed, VoiceSessionInProgress
from PyQt5.QtCore import QObject, pyqtSignal

import voice
from voice import VoiceController, VoiceState


class FakeMic(QObject):
    block = pyqtSignal(bytes)
    failed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.start = Mock()
        self.stop = Mock(side_effect=lambda *, flush: [b'tail'] if flush else [])


@pytest.fixture
def mic(monkeypatch):
    device = FakeMic()
    monkeypatch.setattr(voice, 'Microphone', lambda: device)
    return device


@pytest.fixture
def remote(client):
    client.start_voice = AsyncMock(return_value=Mock())
    return client


@pytest.fixture
def controller(qapp):
    return VoiceController()


@pytest.mark.asyncio
async def test_release(controller, mic, remote):
    controller.start(remote)
    controller.start(remote)
    assert controller.state == VoiceState.STARTING
    mic.start.assert_not_called()
    await asyncio.sleep(0)
    remote.start_voice.assert_awaited_once()
    assert controller.state == VoiceState.LISTENING
    mic.block.emit(b'pcm')
    controller.stop(flush=True)
    controller.stop()
    mic.stop.assert_called_once_with(flush=True)
    session = remote.start_voice.return_value
    assert session.mock_calls == [call.send_chunk(b'pcm'), call.send_chunk(b'tail'), call.end()]
    assert controller.state == VoiceState.IDLE
    mic.block.emit(b'old')
    session.end.assert_called_once()
    controller.start(remote)
    await asyncio.sleep(0)
    assert controller.state == VoiceState.LISTENING
    controller.stop()


@pytest.mark.asyncio
async def test_late_start(controller, mic, remote):
    session = Mock()
    ready = asyncio.Event()

    async def delayed():
        await ready.wait()
        return session

    remote.start_voice.side_effect = delayed
    controller.start(remote)
    await asyncio.sleep(0)
    controller.stop(flush=True)
    ready.set()
    await asyncio.sleep(0)
    mic.start.assert_not_called()
    session.end.assert_called_once()
    assert controller.state == VoiceState.IDLE


@pytest.mark.asyncio
async def test_two_quick_holds(controller, mic, remote):
    # Android TV replies to whichever request is waiting when the packet arrives.
    first, second = Mock(), Mock()
    replies = asyncio.Queue()
    remote.start_voice.side_effect = replies.get
    controller.start(remote)
    await asyncio.sleep(0)
    controller.stop(flush=True)
    controller.start(remote)
    await asyncio.sleep(0)
    try:
        remote.start_voice.assert_awaited_once()
        replies.put_nowait(first)
        await asyncio.sleep(0)
        first.end.assert_called_once()
        mic.start.assert_not_called()
        replies.put_nowait(second)
        await asyncio.sleep(0)
        mic.start.assert_called_once()
        mic.block.emit(b'new')
        second.send_chunk.assert_called_once_with(b'new')
    finally:
        controller.stop()


@pytest.mark.asyncio
async def test_release_before_first_event(controller, mic, remote):
    controller.start(remote)
    controller.stop(flush=True)
    await asyncio.sleep(0)
    remote.start_voice.assert_not_awaited()
    mic.start.assert_not_called()


@pytest.mark.asyncio
async def test_shutdown_while_waiting(controller, mic, remote):
    cancelled = asyncio.Event()

    async def delayed():
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    remote.start_voice.side_effect = delayed
    controller.start(remote)
    await asyncio.sleep(0)
    controller.stop()
    await controller.shutdown()
    assert cancelled.is_set()
    mic.start.assert_not_called()


@pytest.mark.asyncio
async def test_cancel(controller, mic, remote):
    controller.start(remote)
    await asyncio.sleep(0)
    controller.stop()
    mic.stop.assert_called_once_with(flush=False)
    session = remote.start_voice.return_value
    session.send_chunk.assert_not_called()
    session.end.assert_called_once()


@pytest.mark.asyncio
async def test_timeout_limit(controller, mic, remote):
    controller.start(remote)
    await asyncio.sleep(0)
    expected_limit_ms = 10_000
    assert controller.timer.interval() == expected_limit_ms
    assert controller.timer.isActive()
    controller.timer.timeout.emit()
    assert not controller.timer.isActive()
    mic.stop.assert_called_once_with(flush=True)
    remote.start_voice.return_value.end.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize('error', [TimeoutError, VoiceSessionInProgress, ConnectionClosed])
async def test_session_error(controller, mic, remote, error):
    errors = []
    controller.error.connect(errors.append)
    remote.start_voice.side_effect = error()
    controller.start(remote)
    await asyncio.sleep(0)
    assert errors
    assert controller.state == VoiceState.IDLE
    mic.start.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['open', 'device', 'send', 'tail', 'end'])
async def test_stream_error(controller, mic, remote, failure):
    session = remote.start_voice.return_value
    errors = []
    controller.error.connect(errors.append)
    if failure == 'open':
        mic.start.side_effect = OSError('No microphone')
    controller.start(remote)
    await asyncio.sleep(0)
    if failure == 'device':
        mic.failed.emit()
    if failure in ('send', 'tail'):
        session.send_chunk.side_effect = ConnectionClosed()
    if failure == 'send':
        mic.block.emit(b'pcm')
    if failure == 'end':
        session.end.side_effect = ConnectionClosed()
    if failure in ('tail', 'end'):
        controller.stop(flush=True)
    assert controller.state == VoiceState.IDLE
    assert errors
    session.end.assert_called_once()
    mic.stop.assert_called_once()
