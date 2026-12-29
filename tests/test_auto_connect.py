import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest
from androidtvremote2 import CannotConnect, ConnectionClosed, InvalidAuth

import main
import remote_control
from preferences import read_last_ip, write_last_ip

pytestmark = pytest.mark.asyncio


@pytest.fixture
def remote(window):
    remote = window.remote_control
    remote.keys.mkdir()
    for name in ('cert.pem', 'key.pem'):
        (remote.keys / name).touch()
    return remote


async def test_saved_connection(remote, client):
    assert await remote.try_saved('192.0.2.1')
    assert remote.available
    assert remote.host == '192.0.2.1'
    client.async_generate_cert_if_missing.assert_not_awaited()
    client.async_start_pairing.assert_not_awaited()
    client.keep_reconnecting.assert_called_once()


async def test_saved_without_keys(window, client):
    assert not await window.remote_control.try_saved('192.0.2.1')
    client.async_generate_cert_if_missing.assert_not_awaited()
    client.async_connect.assert_not_awaited()


async def test_saved_certificate_probe_denied(window, remote, tmp_path, monkeypatch):
    write_last_ip(tmp_path / 'settings.ini', '192.0.2.1')
    stat = Path.stat

    def denied(path, **kwargs):
        if path.parent == remote.keys:
            raise PermissionError
        return stat(path, **kwargs)

    monkeypatch.setattr(Path, 'stat', denied)
    window._set_auto_connect(True)
    await window._pair_task
    assert not window._retry_timer.isActive()
    assert window.search_label.text() == 'Check certificate files'
    remote.find_android_tv.assert_not_awaited()


@pytest.mark.parametrize('error', [CannotConnect, ConnectionClosed, InvalidAuth, TimeoutError, ConnectionResetError])
async def test_saved_unavailable(remote, client, error):
    client.async_connect.side_effect = error
    assert not await remote.try_saved('192.0.2.1')
    assert remote.host is None
    assert not remote.available
    client.async_start_pairing.assert_not_awaited()
    client.disconnect.assert_called_once()


async def test_saved_timeout(remote, client, monkeypatch):
    assert remote_control.DIRECT_TIMEOUT == 3  # noqa: PLR2004
    monkeypatch.setattr(remote_control, 'DIRECT_TIMEOUT', 0.01)
    client.async_connect.side_effect = asyncio.Event().wait
    async with asyncio.timeout(1):
        assert not await remote.try_saved('192.0.2.1')
    assert remote.host is None
    client.disconnect.assert_called_once()


async def test_certificate_error(remote, client):
    client.async_generate_cert_if_missing.side_effect = OSError('disk full')
    with pytest.raises(remote_control.CertificateError):
        await remote.pair('192.0.2.1', lambda: asyncio.sleep(0, 'ABC123'))
    assert remote.host is None


async def test_manual_then_auto(window, remote, tmp_path, qtbot, startup):
    window.search_button.click()
    await window._pair_task
    assert read_last_ip(tmp_path / 'settings.ini') == '192.0.2.1'
    remote.disconnect()
    remote.find_android_tv.reset_mock()
    window._show_settings()
    qtbot.addWidget(window._settings_dialog)
    window._settings_dialog.auto_toggle.click()
    await window._pair_task
    assert window.dpad.isEnabled()
    assert remote.host == '192.0.2.1'
    remote.find_android_tv.assert_not_awaited()
    window._settings_dialog.auto_toggle.click()
    assert window.dpad.isEnabled()
    assert remote.available


@pytest.mark.parametrize('error', [CannotConnect, InvalidAuth, TimeoutError])
async def test_address_change(window, remote, tmp_path, client, error):
    path = tmp_path / 'settings.ini'
    write_last_ip(path, '192.0.2.2')
    client.async_connect.side_effect = [error, None]
    window._set_auto_connect(True)
    await window._pair_task
    assert read_last_ip(path) == remote.host == '192.0.2.1'
    assert window.dpad.isEnabled()
    assert not window._retry_timer.isActive()
    client.async_start_pairing.assert_not_awaited()


@pytest.mark.parametrize(
    'error', [CannotConnect, ConnectionClosed, TimeoutError, remote_control.DiscoveryError, OSError]
)
async def test_retry_after_network_error(window, remote, client, error):
    if error in (remote_control.DiscoveryError, OSError):
        remote.find_android_tv.side_effect = [error, ['192.0.2.1']]
    else:
        client.async_connect.side_effect = [error, None]
    window._set_auto_connect(True)
    await window._pair_task
    timer = window._retry_timer
    assert timer.isActive()
    assert timer.isSingleShot()
    assert timer.interval() == 20_000  # noqa: PLR2004
    timer.timeout.emit()
    await window._pair_task
    assert window.dpad.isEnabled()
    assert not timer.isActive()


async def test_manual_during_wait(window, remote, client, tmp_path):
    path = tmp_path / 'settings.ini'
    write_last_ip(path, '192.0.2.2')
    client.async_connect.side_effect = [CannotConnect(), None]
    remote.find_android_tv.side_effect = [[], [], ['192.0.2.1']]
    window._set_auto_connect(True)
    await window._pair_task
    assert read_last_ip(path) == '192.0.2.2'
    assert window._retry_timer.isActive()
    window.search_button.click()
    assert not window._retry_timer.isActive()
    await window._pair_task
    assert window._retry_timer.isActive()
    window.search_button.click()
    await window._pair_task
    assert not window._retry_timer.isActive()
    assert window.dpad.isEnabled()
    last_task = window._pair_task
    window._retry_timer.timeout.emit()
    assert window._pair_task is last_task
    client.add_is_available_updated_callback.call_args.args[0](False)
    window._retry_timer.timeout.emit()
    assert window._pair_task is last_task
    assert window._state is main.ConnectionState.RECONNECTING


async def test_write_ip_failure(window, monkeypatch):
    monkeypatch.setattr(main, 'write_last_ip', Mock(side_effect=PermissionError))
    window._set_auto_connect(True)
    await window._pair_task
    assert window.dpad.isEnabled()
    assert not window._retry_timer.isActive()


@pytest.mark.parametrize('phase', ['queued', 'discovery', 'direct'])
async def test_disable_automatic_attempt(window, remote, client, tmp_path, phase):
    if phase == 'direct':
        write_last_ip(tmp_path / 'settings.ini', '192.0.2.2')
        client.async_connect.side_effect = asyncio.Event().wait
    remote.find_android_tv.side_effect = asyncio.Event().wait
    window._set_auto_connect(True)
    if phase != 'queued':
        await asyncio.sleep(0)
    window._set_auto_connect(False)
    async with asyncio.timeout(1):
        await asyncio.gather(window._pair_task, return_exceptions=True)
    assert window.search_button.isEnabled()
    assert not window._retry_timer.isActive()
    assert window._state is main.ConnectionState.DISCONNECTED
    assert remote.host is None


async def test_disable_during_manual_search(window, remote):
    done = asyncio.Event()

    async def find():
        await done.wait()
        return ['192.0.2.1']

    remote.find_android_tv.side_effect = find
    window._on_search()
    await asyncio.sleep(0)
    window._set_auto_connect(True)
    window._set_auto_connect(False)
    done.set()
    await window._pair_task
    assert window.dpad.isEnabled()
    remote.find_android_tv.assert_awaited_once()


@pytest.mark.parametrize('automatic', [True, False])
async def test_disable_before_prompt(window, client, automatic):
    pending = asyncio.Event()
    client.async_generate_cert_if_missing.return_value = True
    client.async_start_pairing.side_effect = pending.wait
    window._request_pairing_code = AsyncMock(return_value='ABC123')
    if not automatic:
        window._on_search()
    window._set_auto_connect(True)
    await asyncio.sleep(0)
    client.async_start_pairing.assert_awaited_once()
    window._set_auto_connect(False)
    pending.set()
    await window._pair_task
    assert window._request_pairing_code.await_count == int(not automatic)
    assert window.dpad.isEnabled() is not automatic
    assert window.search_button.isEnabled()
    assert not window._retry_timer.isActive()


@pytest.mark.parametrize('step', ['async_start_pairing', 'async_connect'])
@pytest.mark.parametrize('automatic', [True, False])
async def test_discovered_tv_timeout(window, client, monkeypatch, step, automatic):
    monkeypatch.setattr(remote_control, 'CONNECT_TIMEOUT', 0.01)
    client.async_generate_cert_if_missing.return_value = step == 'async_start_pairing'
    getattr(client, step).side_effect = asyncio.Event().wait
    if automatic:
        window._set_auto_connect(True)
    else:
        window._on_search()
    async with asyncio.timeout(0.5):
        await window._pair_task
    assert window.search_label.text() == 'Timed out'
    assert window.search_button.isEnabled()
    assert window._retry_timer.isActive() is automatic
    assert window.remote_control.host is None


async def test_code_entry_has_no_connection_deadline(window, client, monkeypatch):
    monkeypatch.setattr(remote_control, 'CONNECT_TIMEOUT', 0.01)
    client.async_generate_cert_if_missing.return_value = True
    window._set_auto_connect(True)
    await asyncio.sleep(0.05)
    assert window._dialog.isVisible()
    window._set_auto_connect(False)
    window._dialog.setTextValue('ABC123')
    window._dialog.accept()
    await window._pair_task
    assert window.dpad.isEnabled()


@pytest.mark.parametrize('disable', [True, False])
async def test_code_cancel_stops_retry(window, client, disable):
    client.async_generate_cert_if_missing.return_value = True
    window._set_auto_connect(True)
    await asyncio.sleep(0)
    if disable:
        window._set_auto_connect(False)
    assert window._dialog.isVisible()
    window._dialog.reject()
    await window._pair_task
    assert not window._retry_timer.isActive()
    assert window.search_button.isEnabled()


async def test_bad_certificate_stops_retry(window, client):
    client.async_generate_cert_if_missing.side_effect = PermissionError
    window._set_auto_connect(True)
    await window._pair_task
    assert not window._retry_timer.isActive()
    assert window.search_label.text() == 'Check certificate files'


@pytest.mark.parametrize('step', ['async_start_pairing', 'async_finish_pairing'])
async def test_certificate_lost_during_pairing(window, client, step):
    client.async_generate_cert_if_missing.return_value = True
    getattr(client, step).side_effect = PermissionError
    window._request_pairing_code = lambda: asyncio.sleep(0, 'ABC123')
    window._set_auto_connect(True)
    await window._pair_task
    assert not window._retry_timer.isActive()
    assert window.search_label.text() == 'Check certificate files'


async def test_start_before_network_ready(window, monkeypatch):
    del window.remote_control.find_android_tv
    error = RuntimeError('No interfaces to listen on, check that any interfaces have IP version IPVersion.V4Only')
    monkeypatch.setattr(remote_control, 'AsyncZeroconf', Mock(side_effect=error))
    window._set_auto_connect(True)
    await window._pair_task
    assert window._retry_timer.isActive()
    assert window.search_button.isEnabled()


@pytest.mark.parametrize('exit_app', [True, False])
async def test_stop_retry(window, remote, exit_app, qapp, monkeypatch):
    remote.find_android_tv.return_value = []
    window._set_auto_connect(True)
    await window._pair_task
    assert window._retry_timer.isActive()
    if exit_app:
        monkeypatch.setattr(qapp, 'quit', Mock())
        window._exit_app()
        await window._shutdown_task
    else:
        window._set_auto_connect(False)
    assert not window._retry_timer.isActive()
    window._retry_timer.timeout.emit()
    await asyncio.sleep(0)
    remote.find_android_tv.assert_awaited_once()
