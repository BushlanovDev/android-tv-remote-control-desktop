import asyncio

import pytest
from androidtvremote2 import ConnectionClosed, InvalidAuth
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDialogButtonBox
from qasync import QEventLoop

from remote_control import PAIR_ATTEMPTS


def test_dialog(window, qapp):
    async def enter():
        await asyncio.sleep(0.01)
        window._dialog.setTextValue('12')
        ok = window._dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok)
        assert not ok.isEnabled()
        window._dialog.setTextValue('abc123')
        assert ok.isEnabled()
        ok.click()

    async def run():
        task = asyncio.create_task(enter())
        assert await window._request_pairing_code() == 'abc123'
        await task

    with QEventLoop(qapp) as loop:
        loop.run_until_complete(asyncio.wait_for(run(), 2))


@pytest.mark.asyncio
async def test_retries(window, client):
    client.async_generate_cert_if_missing.return_value = True
    client.async_finish_pairing.side_effect = [InvalidAuth(), None]

    async def code():
        return 'ABC123'

    window._request_pairing_code = code
    await window._pair()
    assert window.dpad.isEnabled()
    client.async_start_pairing.assert_awaited_once()
    window.remote_control.disconnect()
    client.async_start_pairing.side_effect = ConnectionClosed()
    client.async_start_pairing.reset_mock()
    await window._pair()
    assert client.async_start_pairing.await_count == PAIR_ATTEMPTS
    assert not window.dpad.isEnabled()


@pytest.mark.asyncio
async def test_cancel_code(window, client, qtbot):
    window.show()
    client.async_generate_cert_if_missing.return_value = True
    window._on_search()
    await asyncio.sleep(0)
    qtbot.keyClick(window._dialog, Qt.Key_Escape)
    await window._pair_task
    assert window.isVisible()
    assert not window.isMinimized()
    assert window._dialog is None
    assert window.remote_control.remote is None
    assert window.search_button.isEnabled()
    client.async_finish_pairing.assert_not_awaited()
