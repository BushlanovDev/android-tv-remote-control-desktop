"""One push-to-talk session, including the asynchronous TV handshake."""

import asyncio
import logging
from enum import Enum, auto

from androidtvremote2 import AndroidTVRemote, ConnectionClosed, VoiceSessionInProgress, VoiceStream
from PyQt5.QtCore import QObject, Qt, QTimer, pyqtSignal

from voice_audio import Microphone

_LOGGER = logging.getLogger(__name__)


class VoiceState(Enum):
    IDLE = auto()
    STARTING = auto()
    LISTENING = auto()


class VoiceController(QObject):
    changed = pyqtSignal(object)
    error = pyqtSignal(str)
    disconnected = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state = VoiceState.IDLE
        self._pending: asyncio.Task | None = None
        self._handshake = asyncio.Lock()
        self._requests: set[asyncio.Task] = set()
        self._session: VoiceStream | None = None
        self._mic: Microphone | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(10_000)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(lambda: self.stop(flush=True))

    def _set_state(self, state: VoiceState) -> None:
        self.state = state
        self.changed.emit(state)

    def start(self, remote: AndroidTVRemote) -> None:
        if self.state != VoiceState.IDLE or not remote.is_voice_enabled:
            return
        self._pending = asyncio.create_task(self._begin(remote))
        self._requests.add(self._pending)
        self._pending.add_done_callback(self._requests.discard)
        self._set_state(VoiceState.STARTING)

    async def _begin(self, remote: AndroidTVRemote) -> None:
        task = asyncio.current_task()
        try:
            # TV replies carry no client request ID. Drain a released hold's reply
            # (or the library timeout) before issuing the next SEARCH.
            async with self._handshake:
                if self._pending is not task:
                    return
                session = await remote.start_voice()
                if self._pending is not task:
                    session.end()
                    return
            self._session = session
            self._mic = Microphone()
            self._mic.block.connect(self._send)
            self._mic.failed.connect(self._mic_failed)
            self._mic.start()
        except Exception as exc:
            if self._pending is task:
                self._pending = None
                self.stop()
                self._report(exc)
            return
        self._pending = None
        self.timer.start()
        self._set_state(VoiceState.LISTENING)

    def _mic_failed(self) -> None:
        self.stop()
        self.error.emit('Mic stopped')

    def _send(self, data: bytes) -> None:
        if self._session is None:
            return
        try:
            self._send_chunk(self._session, data)
        except Exception as exc:
            self.stop()
            self._report(exc)

    @staticmethod
    def _send_chunk(session: VoiceStream, data: bytes) -> None:
        if not session.send_chunk(data):
            _LOGGER.warning('Voice stream rejected an audio block')

    def stop(self, *, flush: bool = False) -> None:
        if self.state == VoiceState.IDLE:
            return
        self.timer.stop()
        self._pending = None
        mic, self._mic = self._mic, None
        session, self._session = self._session, None
        self._set_state(VoiceState.IDLE)
        if mic is None or session is None:
            return
        mic.block.disconnect(self._send)
        mic.failed.disconnect(self._mic_failed)
        try:
            try:
                for block in mic.stop(flush=flush):
                    self._send_chunk(session, block)
            finally:
                session.end()
        except Exception as exc:
            self._report(exc)
        finally:
            mic.deleteLater()

    async def shutdown(self) -> None:
        self.stop()
        requests = tuple(self._requests)
        for task in requests:
            task.cancel()
        if requests:
            await asyncio.gather(*requests, return_exceptions=True)

    def _report(self, exc: Exception) -> None:
        _LOGGER.warning('Voice command failed (%s)', type(exc).__name__)
        if isinstance(exc, ConnectionClosed):
            self.disconnected.emit()
            self.error.emit('TV disconnected')
        elif isinstance(exc, TimeoutError):
            self.error.emit('Voice timed out')
        elif isinstance(exc, VoiceSessionInProgress):
            self.error.emit('Voice busy')
        elif isinstance(exc, OSError):
            self.error.emit(str(exc))
        else:
            self.error.emit('Voice failed')
