import struct
from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QObject, pyqtSignal

import voice_audio
from voice_audio import Microphone, VoiceBuffer

EXPECTED_BLOCK_BYTES = 16 * 1024


def test_blocks():
    pcm = bytes(range(256)) * 64
    buffer = VoiceBuffer(8000, 1)
    assert len(pcm) == EXPECTED_BLOCK_BYTES
    assert buffer.feed(pcm[:-1]) == []
    assert buffer.feed(pcm[-1:] + b'tailx') == [pcm]
    assert buffer.finish() == b'tail'
    assert buffer.finish() == b''


@pytest.mark.parametrize('rate', [44100, 48000])
@pytest.mark.parametrize('channels', [1, 2])
def test_split_frames(rate, channels):
    data = b''.join(struct.pack('<h', i % 30000) * channels for i in range(rate))

    def convert(size):
        buffer = VoiceBuffer(rate, channels)
        blocks = [block for i in range(0, len(data), size) for block in buffer.feed(data[i : i + size])]
        return b''.join(blocks) + buffer.finish()

    output = convert(497)
    assert output == convert(len(data))
    assert len(output) == 2 * 8000
    assert output[:2] == struct.pack('<h', 2)


@pytest.mark.parametrize('rate', [8000, 44100, 48000])
def test_stereo_cancels(rate):
    buffer = VoiceBuffer(rate, 2)
    assert buffer.feed(struct.pack('<hh', -30000, 30000) * (rate // 100)) == []
    assert buffer.finish() == bytes(160)


def test_multimedia_unavailable(monkeypatch):
    monkeypatch.setattr(voice_audio, 'QAudioDeviceInfo', None)
    mic = Microphone()
    with pytest.raises(OSError, match='Audio unavailable'):
        mic.start()
    assert mic.stop(flush=False) == []


class AudioSource(QObject):
    readyRead = pyqtSignal()  # noqa: N815 - QIODevice
    stateChanged = pyqtSignal(int)  # noqa: N815 - QAudioInput

    def __init__(self):
        super().__init__()
        self.start = Mock(return_value=self)
        self.stop = Mock()
        self.readAll = Mock()
        self.state = Mock(return_value=voice_audio.QAudio.IdleState)


@pytest.fixture
def source(monkeypatch, qapp):
    if voice_audio.QAudioDeviceInfo is None:
        pytest.skip('Qt Multimedia is unavailable')
    device = Mock()
    device.isNull.return_value = False
    info = Mock()
    info.defaultInputDevice.return_value = device
    source = AudioSource()
    monkeypatch.setattr(voice_audio, 'QAudioDeviceInfo', info)
    monkeypatch.setattr(voice_audio, 'QAudioInput', Mock(return_value=source))
    return device, source


def test_audio_fallback_and_drain(source):
    device, audio = source
    device.isFormatSupported.side_effect = lambda fmt: (fmt.sampleRate(), fmt.channelCount()) == (48000, 2)
    mic = Microphone()
    blocks = []
    mic.block.connect(blocks.append)
    mic.start()
    fmt = voice_audio.QAudioInput.call_args.args[1]
    assert (fmt.sampleRate(), fmt.channelCount(), fmt.sampleSize()) == (48000, 2, 16)
    assert fmt.byteOrder() == voice_audio.QAudioFormat.LittleEndian
    assert fmt.sampleType() == voice_audio.QAudioFormat.SignedInt
    # Six stereo frames at 48 kHz yield one mono sample at 8 kHz.
    audio.readAll.side_effect = [bytes(8192 * 6 * 4), bytes(24)]
    audio.readyRead.emit()
    assert blocks == [bytes(EXPECTED_BLOCK_BYTES)]
    assert mic.stop(flush=True) == [bytes(2)]
    audio.stop.assert_called_once()


def test_cancel_discards_unread_input(source):
    _, audio = source
    mic = Microphone()
    mic.start()
    audio.readAll.return_value = b'partial'
    audio.readyRead.emit()
    assert mic.stop(flush=False) == []
    audio.readAll.assert_called_once()
    audio.stop.assert_called_once()


@pytest.mark.parametrize('case', ['missing', 'unsupported', 'denied'])
def test_no_input(source, case):
    device, audio = source
    device.isNull.return_value = case == 'missing'
    device.isFormatSupported.return_value = case != 'unsupported'
    audio.start.return_value = None
    mic = Microphone()
    with pytest.raises(OSError, match='mic'):
        mic.start()
    mic.stop(flush=False)
    if case == 'denied':
        audio.stop.assert_called_once()
    else:
        audio.start.assert_not_called()
