import asyncio
from unittest.mock import Mock

import pytest


@pytest.mark.asyncio
async def test_shutdown(window, monkeypatch, qapp):
    quit_app = Mock()
    monkeypatch.setattr(qapp, 'quit', quit_app)
    window.remote_control.find_android_tv = asyncio.Event().wait
    window._on_search()
    await asyncio.sleep(0)
    window._exit_app()
    window._exit_app()
    await window._shutdown_task
    assert window._pair_task.cancelled()
    quit_app.assert_called_once()
