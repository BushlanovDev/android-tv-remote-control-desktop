from unittest.mock import AsyncMock

import pytest
from androidtvremote2 import ConnectionClosed

from main import ConnectionState

send_cases = pytest.mark.parametrize(
    ('handler', 'method', 'value'),
    [
        ('_send_key', 'send_key_command', 'VOLUME_MUTE'),
        ('_launch_app', 'send_launch_app_command', 'https://www.youtube.com'),
    ],
)


@pytest.mark.asyncio
@send_cases
async def test_lost_send(window, client, handler, method, value):
    await window._pair()
    send = getattr(client, method)
    send.side_effect = ConnectionClosed()
    getattr(window, handler)(value)
    assert not window.remote_control.available
    assert window._state is ConnectionState.RECONNECTING
    getattr(window, handler)(value)
    client.add_is_available_updated_callback.call_args.args[0](True)
    assert window._state is ConnectionState.CONNECTED
    send.assert_called_once_with(value)


@pytest.mark.asyncio
@send_cases
async def test_search_after_lost_send(window, client, handler, method, value):
    await window._pair()
    available = client.add_is_available_updated_callback.call_args.args[0]
    send = getattr(client, method)
    send.side_effect = ConnectionClosed()
    getattr(window, handler)(value)

    window.remote_control.find_android_tv.return_value = []
    window.search_button.click()
    await window._pair_task
    assert not window.remote_control.available
    assert window._state is ConnectionState.RECONNECTING
    assert not window.dpad.isEnabled()
    assert not window.full.isEnabled()
    client.disconnect.assert_not_called()

    available(True)
    assert window._state is ConnectionState.CONNECTED
    assert window.dpad.isEnabled()
    assert window.full.isEnabled()
    send.assert_called_once_with(value)


@pytest.mark.asyncio
async def test_search_finds_new_address_after_lost_send(window, client):
    await window._pair()
    client.send_key_command.side_effect = ConnectionClosed()
    window._send_key('HOME')

    window.remote_control.find_android_tv.return_value = ['192.0.2.2']
    window.search_button.click()
    await window._pair_task
    assert window.remote_control.host == '192.0.2.2'
    assert window._state is ConnectionState.CONNECTED
    assert window.dpad.isEnabled()
    assert window.full.isEnabled()
    client.send_key_command.assert_called_once_with('HOME')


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


@pytest.mark.asyncio
async def test_both_panels_recover(window, client):
    await window._pair()
    available = client.add_is_available_updated_callback.call_args.args[0]
    client.send_launch_app_command.side_effect = ConnectionClosed()
    window.mode_button.click()
    window.full.buttons[16, 1].click()
    assert not window.dpad.isEnabled()
    assert not window.full.isEnabled()
    available(True)
    assert window.dpad.isEnabled()
    assert window.full.isEnabled()
    assert not window.full.buttons[15, 1].isEnabled()
    assert not window.full.buttons[15, 3].isEnabled()
    active_actions = 47
    assert sum(b.isEnabled() for b in window.full.buttons.values()) == active_actions
    client.send_launch_app_command.assert_called_once_with('https://www.netflix.com/title')
