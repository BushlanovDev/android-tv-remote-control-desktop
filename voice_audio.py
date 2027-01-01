"""Streaming PCM conversion for the Android TV remote microphone."""

import logging
import struct

from PyQt5.QtCore import QObject, pyqtSignal

try:
    from PyQt5.QtMultimedia import QAudio, QAudioDeviceInfo, QAudioFormat, QAudioInput
except ImportError:  # Qt Multimedia can be unavailable on systems without audio libraries.
    QAudioDeviceInfo = None

VOICE_RATE = 8000
BLOCK_BYTES = 16384
_LOGGER = logging.getLogger(__name__)


class VoiceBuffer:
    """Average PCM16 LE channels and resample without rounding packet boundaries."""

    def __init__(self, rate: int, channels: int):
        self._rate = rate
        self._passthrough = rate == VOICE_RATE and channels == 1
        self._frame = struct.Struct('<' + 'h' * channels)
        self._weight = rate * channels
        self._partial = b''
        self._remaining = rate
        self._total = 0
        self._pcm = bytearray()

    def feed(self, data: bytes) -> list[bytes]:
        data = self._partial + data
        end = len(data) - len(data) % self._frame.size
        self._partial = data[end:]
        if self._passthrough:
            self._pcm.extend(data[:end])
        else:
            for frame in self._frame.iter_unpack(data[:end]):
                self._add_frame(sum(frame))

        blocks = []
        while len(self._pcm) >= BLOCK_BYTES:
            blocks.append(bytes(self._pcm[:BLOCK_BYTES]))
            del self._pcm[:BLOCK_BYTES]
        return blocks

    def _add_frame(self, sample: int) -> None:
        # One input frame spans 8000 ticks, one output sample spans input_rate
        # ticks. Split the frame's weight when it straddles two output samples.
        used = min(VOICE_RATE, self._remaining)
        self._total += sample * used
        self._remaining -= used
        if not self._remaining:
            self._pcm.extend(struct.pack('<h', round(self._total / self._weight)))
            leftover = VOICE_RATE - used
            self._remaining = self._rate - leftover
            self._total = sample * leftover

    def finish(self) -> bytes:
        tail = bytes(self._pcm)
        self._pcm.clear()
        return tail


def _input_format(device):
    fmt = QAudioFormat()
    fmt.setCodec('audio/pcm')
    fmt.setSampleType(QAudioFormat.SignedInt)
    fmt.setSampleSize(16)
    fmt.setByteOrder(QAudioFormat.LittleEndian)
    for rate in (VOICE_RATE, 16000, 48000, 44100):
        fmt.setSampleRate(rate)
        for channels in (1, 2):
            fmt.setChannelCount(channels)
            if device.isFormatSupported(fmt):
                return fmt
    _LOGGER.warning('Voice microphone has no supported PCM16 input format')
    raise OSError('Unsupported mic format')


class Microphone(QObject):
    """One capture from the default Qt audio input."""

    block = pyqtSignal(bytes)
    failed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self._input = None
        self._stream = None

    def start(self) -> None:
        if QAudioDeviceInfo is None:
            _LOGGER.warning('Voice Qt Multimedia unavailable')
            raise OSError('Audio unavailable')
        device = QAudioDeviceInfo.defaultInputDevice()
        if device.isNull():
            _LOGGER.warning('Voice default microphone unavailable')
            raise OSError('No microphone')
        fmt = _input_format(device)
        self._buffer = VoiceBuffer(fmt.sampleRate(), fmt.channelCount())
        self._input = QAudioInput(device, fmt, self)
        self._stream = self._input.start()
        if self._stream is None or self._input.state() == QAudio.StoppedState:
            _LOGGER.warning('Voice microphone open failed, Qt state=%s', self._input.state())
            raise OSError('Cannot open mic')
        self._input.stateChanged.connect(self._state_changed)
        self._stream.readyRead.connect(self._read)

    def _state_changed(self, state) -> None:
        if self._input and state == QAudio.StoppedState:
            _LOGGER.warning('Voice microphone stopped unexpectedly, Qt error=%s', self._input.error())
            self.failed.emit()

    def _read(self) -> None:
        if self._stream is None:
            return
        try:
            for block in self._buffer.feed(bytes(self._stream.readAll())):
                self.block.emit(block)
        except (OSError, RuntimeError) as exc:
            _LOGGER.warning('Voice microphone read failed (%s)', type(exc).__name__)
            self.failed.emit()

    def stop(self, *, flush: bool) -> list[bytes]:
        source, self._input = self._input, None
        stream, self._stream = self._stream, None
        if source is None:
            return []
        try:
            if not flush or stream is None:
                return []
            blocks = self._buffer.feed(bytes(stream.readAll()))
            if tail := self._buffer.finish():
                blocks.append(tail)
            return blocks
        finally:
            source.stop()
