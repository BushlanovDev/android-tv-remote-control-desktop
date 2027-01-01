import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import PyQt5
import pytest
from PyQt5.QtCore import QRect

import autostart
import main
import remote_control

# Use the plugins shipped with the active PyQt5 wheel before pytest-qt creates qapp.
plugins = Path(PyQt5.__file__).parent / 'Qt5' / 'plugins'
if plugins.is_dir():
    os.environ.setdefault('QT_PLUGIN_PATH', str(plugins))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen' if sys.platform == 'darwin' else 'minimal')


@pytest.fixture
def startup(monkeypatch):
    api = SimpleNamespace(read=Mock(return_value=False), write=Mock())
    monkeypatch.setattr(autostart, 'is_enabled', api.read)
    monkeypatch.setattr(autostart, 'set_enabled', api.write)
    return api


@pytest.fixture
def client(monkeypatch):
    client = MagicMock()
    client.async_generate_cert_if_missing = AsyncMock(return_value=False)
    client.async_connect = AsyncMock()
    client.async_start_pairing = AsyncMock()
    client.async_finish_pairing = AsyncMock()
    client.device_info = None
    client.is_voice_enabled = True
    monkeypatch.setattr(remote_control, 'AndroidTVRemote', Mock(return_value=client))
    return client


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch, client):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main.QSystemTrayIcon, 'isSystemTrayAvailable', lambda: False)
    monkeypatch.setattr(main.MainWindow, '_available_area', lambda self: QRect(0, 0, 1280, 900))
    window = main.MainWindow(tmp_path)
    qtbot.addWidget(window, before_close_func=lambda w: setattr(w, '_is_shutting_down', True))
    window.remote_control.find_android_tv = AsyncMock(return_value=['192.0.2.1'])
    return window


@pytest.fixture
def expected_rows() -> tuple[tuple[str, ...], ...]:
    text = """
    POWER . VOLUME_MUTE
    1 2 3
    4 5 6
    7 8 9
    INFO 0 LAST_CHANNEL

    MENU DPAD_UP BACK
    DPAD_LEFT DPAD_CENTER DPAD_RIGHT
    TV_TELETEXT DPAD_DOWN BOOKMARK
    VOLUME_UP TV_INPUT CHANNEL_UP
    VOLUME_DOWN GUIDE CHANNEL_DOWN
    PROG_RED PROG_GREEN PROG_YELLOW PROG_BLUE
    MEDIA_PLAY_PAUSE MEDIA_REWIND MEDIA_FAST_FORWARD MEDIA_RECORD
    MEDIA_STOP MEDIA_PREVIOUS MEDIA_NEXT TV_RADIO_SERVICE
    SUBPAGE CAPTIONS REVEAL MEDIA_AUDIO_TRACK
    https://www.netflix.com/title https://www.disneyplus.com https://www.youtube.com HOME
    """
    return tuple(tuple(row.split()) for row in text.strip().splitlines())
