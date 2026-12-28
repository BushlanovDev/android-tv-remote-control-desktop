import asyncio
from unittest.mock import Mock

import pytest

from main import ConnectionState


@pytest.mark.asyncio
async def test_shutdown(window, monkeypatch, qapp):
    quit_app = Mock()
    monkeypatch.setattr(qapp, 'quit', quit_app)
    window.remote_control.find_android_tv = asyncio.Event().wait
    window._on_search()
    await asyncio.sleep(0)
    window._toggle_remote()
    assert window._expanded
    window._exit_app()
    assert not any(b.isEnabled() for b in (window.mode_button, window.hide_button, window.full))
    window._set_connection_state(ConnectionState.CONNECTED, 'Late signal')
    apply_geometry = Mock()
    monkeypatch.setattr(window, '_apply_geometry', apply_geometry)
    window._refresh_screen()
    apply_geometry.assert_not_called()
    assert not any(b.isEnabled() for b in (window.search_button, window.dpad, window.full))
    window._exit_app()
    await window._shutdown_task
    assert window._pair_task.cancelled()
    quit_app.assert_called_once()


@pytest.mark.asyncio
async def test_shutdown_with_settings_and_pairing(window, client, startup, qapp, monkeypatch):
    quit_app = Mock()
    monkeypatch.setattr(qapp, 'quit', quit_app)
    window._show_settings()
    dialog = window._settings_dialog
    client.async_generate_cert_if_missing.return_value = True
    window._on_search()
    async with asyncio.timeout(2):
        while window._dialog is None:
            await asyncio.sleep(0)
    assert window._dialog is not dialog
    assert dialog.isVisible()
    window._exit_app()
    assert not dialog.isEnabled()
    await window._shutdown_task
    window._show_settings()
    assert window._settings_dialog is dialog
    assert not dialog.isVisible()
    assert window._dialog is None
    assert window._pair_task.done()
    quit_app.assert_called_once()
    startup.write.assert_not_called()
