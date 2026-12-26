import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from zeroconf import ServiceStateChange as State

import remote_control as rc


@pytest.fixture
def discovery(monkeypatch):
    zc, browser = MagicMock(), MagicMock()
    monkeypatch.setattr(rc, 'AsyncZeroconf', lambda: zc)
    monkeypatch.setattr(rc, 'AsyncServiceBrowser', browser)
    for name, value in [('SEARCH_TIMEOUT', 0.15), ('SETTLE_TIME', 0.02), ('RETRY_DELAY', 0.001)]:
        monkeypatch.setattr(rc, name, value, raising=False)
    info = MagicMock()
    info.async_request = AsyncMock(return_value=True)
    info.parsed_scoped_addresses.return_value = ['192.0.2.1'] * 2
    monkeypatch.setattr(rc, 'AsyncServiceInfo', lambda *_: info)

    def emit(event):
        browser.call_args.kwargs['handlers'][0](zc, 'service', 'TV', event)

    return zc, browser, info, emit


@pytest.mark.asyncio
async def test_update(discovery):
    _, _, info, emit = discovery
    info.async_request.side_effect = [False, False, True]
    task = asyncio.create_task(rc.RemoteControl(None).find_android_tv())
    await asyncio.sleep(0)
    emit(State.Added)
    await asyncio.sleep(0.025)
    emit(State.Updated)
    assert await task == ['192.0.2.1']


@pytest.mark.asyncio
async def test_removed(discovery):
    _, _, _, emit = discovery
    task = asyncio.create_task(rc.RemoteControl(None).find_android_tv())
    await asyncio.sleep(0)
    emit(State.Added)
    await asyncio.sleep(0.005)
    emit(State.Removed)
    assert await task == []


@pytest.mark.asyncio
async def test_cancel(discovery):
    zc, browser, _, _ = discovery
    task = asyncio.create_task(rc.RemoteControl(None).find_android_tv())
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    browser.return_value.__aexit__.assert_awaited_once()
    zc.__aexit__.assert_awaited_once()


@pytest.mark.asyncio
async def test_lost_address(discovery):
    _, _, info, emit = discovery
    info.parsed_scoped_addresses.side_effect = [['192.0.2.1'], []]
    task = asyncio.create_task(rc.RemoteControl(None).find_android_tv())
    await asyncio.sleep(0)
    emit(State.Added)
    await asyncio.sleep(0.005)
    emit(State.Updated)
    assert await task == []


@pytest.mark.asyncio
async def test_failure(discovery):
    _, _, info, emit = discovery
    info.async_request.side_effect = OSError('test')
    task = asyncio.create_task(rc.RemoteControl(None).find_android_tv())
    await asyncio.sleep(0)
    emit(State.Added)
    with pytest.raises(rc.DiscoveryError):
        await task
