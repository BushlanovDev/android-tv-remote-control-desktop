from unittest.mock import AsyncMock

import pytest


@pytest.mark.asyncio
async def test_rescan(window, client):
    window._on_search()
    window._on_search()
    await window._pair_task
    assert window.search_label.text() == '192.0.2.1'
    await window._pair()
    window.remote_control.find_android_tv.return_value = []
    await window._pair()
    assert window.dpad.isEnabled()
    client.async_connect.assert_awaited_once()
    client.disconnect.assert_not_called()


@pytest.mark.asyncio
async def test_reconnect(window, client):
    await window._pair()
    available = client.add_is_available_updated_callback.call_args.args[0]
    available(False)
    assert not window.dpad.isEnabled()

    async def scan():
        available(True)
        assert not window.dpad.isEnabled()
        return []

    window.remote_control.find_android_tv = AsyncMock(side_effect=scan)
    await window._pair()
    assert window.dpad.isEnabled()
    client.keep_reconnecting.call_args.kwargs['invalid_auth_callback']()
    await window._pair_task
    window.remote_control.find_android_tv.assert_awaited_once()
    available(False)
    assert window.dpad.isEnabled()
