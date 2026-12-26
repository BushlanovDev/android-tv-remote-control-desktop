import os
import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import PyQt5
import pytest

import main
import remote_control

if sys.platform == 'win32':
    os.environ.setdefault('QT_PLUGIN_PATH', str(Path(PyQt5.__file__).parent / 'Qt5' / 'plugins'))
    os.environ.setdefault('QT_QPA_PLATFORM', 'minimal')
else:
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


@pytest.fixture
def client(monkeypatch):
    client = MagicMock()
    client.async_generate_cert_if_missing = AsyncMock(return_value=False)
    client.async_connect = AsyncMock()
    client.async_start_pairing = AsyncMock()
    client.async_finish_pairing = AsyncMock()
    client.device_info = None
    monkeypatch.setattr(remote_control, 'AndroidTVRemote', lambda *args: client)
    return client


@pytest.fixture
def window(qtbot, tmp_path, monkeypatch, client):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main.QSystemTrayIcon, 'isSystemTrayAvailable', lambda: False)
    window = main.MainWindow(tmp_path)
    qtbot.addWidget(window, before_close_func=lambda w: setattr(w, '_is_shutting_down', True))
    window.remote_control.find_android_tv = AsyncMock(return_value=['192.0.2.1'])
    return window
