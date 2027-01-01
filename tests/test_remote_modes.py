from unittest.mock import call

import pytest
from PyQt5.QtCore import QPoint, QRect, QSize, Qt
from PyQt5.QtGui import QPalette
from PyQt5.QtWidgets import QApplication, QWidget

from main import ConnectionState
from preferences import write_full_remote_on_startup
from remote_geometry import row_height
from ui_widgets import RemoteButton


@pytest.mark.parametrize('expanded', [True, False])
def test_full_remote_first_show(window, tmp_path, monkeypatch, expanded):
    write_full_remote_on_startup(tmp_path / 'settings.ini', expanded)
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, 537))
    shows = []
    original = window.showEvent

    def record(event):
        shows.append((window.full.isVisible(), window.compact.isVisible()))
        original(event)

    monkeypatch.setattr(window, 'showEvent', record)
    window.show_on_startup()
    assert shows == [(expanded, not expanded)]
    assert window.size() == (QSize(349, 537))
    button = window.mode_button
    target = 'compact' if expanded else 'full'
    assert button._icon_name == f'show-{target}'
    assert button.toolTip() == button.accessibleName() == f'Show {target} remote'


def _assert_no_focus_ring(window):
    assert not any(b._keyboard_focus for b in window.findChildren(RemoteButton))


def _focus(qtbot, widget):
    widget.setFocus()
    # After qasync exits, waitUntil alone may not dispatch pending window activation.
    QApplication.processEvents()
    qtbot.waitUntil(widget.hasFocus)


@pytest.mark.asyncio
async def test_digit_pad_focus(window, client, qtbot):
    await window._pair()
    window.show()
    toggle = next(b for b in window.compact.findChildren(RemoteButton) if b.text() == '123')
    _focus(qtbot, toggle)
    qtbot.keyClick(toggle, Qt.Key_Space)
    assert window.digit_pad.isVisible()
    qtbot.keyClick(toggle, Qt.Key_Tab)
    qtbot.keyClick(window.focusWidget(), Qt.Key_Tab)
    selected = window.focusWidget()
    assert selected._keyboard_focus
    assert window.childAt(selected.mapTo(window, selected.rect().center())) is selected
    qtbot.keyClick(selected, Qt.Key_Space)
    client.send_key_command.assert_called_once_with('2')
    qtbot.keyClick(selected, Qt.Key_Escape)
    assert not window.digit_pad.isVisible()
    client.send_key_command.assert_called_once_with('2')
    toggle.setFocus()
    qtbot.keyClick(toggle, Qt.Key_Tab)
    assert window.focusWidget().accessibleName() == 'Channel up'


@pytest.mark.asyncio
@pytest.mark.parametrize('digits', ['', '20'])
@pytest.mark.parametrize('confirm', [False, True])
async def test_digit_pad_close_and_confirm(window, client, qtbot, digits, confirm):
    await window._pair()
    window.show()
    window._toggle_digit_pad()
    pad = window.digit_pad
    buttons = {button.text(): button for button in pad.findChildren(RemoteButton)}
    for digit in digits:
        qtbot.mouseClick(buttons[digit], Qt.LeftButton)
    expected = [call(digit) for digit in digits]
    assert client.send_key_command.call_args_list == expected
    button = pad.layout().itemAtPosition(3, 2 if confirm else 0).widget()
    qtbot.mouseClick(button, Qt.LeftButton)
    assert not pad.isVisible()
    if confirm:
        expected.append(call('DPAD_CENTER'))
    assert client.send_key_command.call_args_list == expected
    assert button.accessibleName() == ('OK' if confirm else 'Close number pad')


def test_restore_keyboard_focus(window, qtbot):
    other = QWidget()
    qtbot.addWidget(other)
    other.show()
    window.show()
    _focus(qtbot, window.search_button)
    qtbot.keyClick(window.search_button, Qt.Key_Tab)
    mode = window.mode_button
    assert mode._keyboard_focus
    QApplication.setActiveWindow(other)
    assert not mode.hasFocus()
    QApplication.setActiveWindow(window)
    assert mode.hasFocus()
    assert mode._keyboard_focus
    qtbot.mouseClick(mode, Qt.LeftButton)
    QApplication.setActiveWindow(other)
    QApplication.setActiveWindow(window)
    _assert_no_focus_ring(window)


@pytest.mark.asyncio
@pytest.mark.parametrize('tray', [True, False])
async def test_keyboard_focus_after_reopening(window, client, qtbot, monkeypatch, tray):
    monkeypatch.setattr(window, '_tray_available', lambda: tray)
    await window._pair()
    window.mode_button.click()
    window.show()
    _focus(qtbot, window.hide_button)
    qtbot.keyClick(window.hide_button, Qt.Key_Tab)
    power = window.full.buttons[1, 1]
    assert power.hasFocus()
    assert power._keyboard_focus
    qtbot.keyClick(power, Qt.Key_Escape)
    assert not window._window_shown()
    QApplication.processEvents()
    window._toggle_window()
    QApplication.setActiveWindow(window)
    QApplication.processEvents()
    assert power.hasFocus()
    assert power._keyboard_focus
    assert power._focus_ring.isVisible()
    qtbot.keyClick(window.focusWidget(), Qt.Key_Space)
    client.send_key_command.assert_called_once_with('POWER')


@pytest.mark.asyncio
@pytest.mark.parametrize('backward', [False, True])
async def test_focus_enters_scrolled_grid(window, qtbot, monkeypatch, backward):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, 420))
    await window._pair()
    window.mode_button.click()
    window.show()
    start = window if backward else window.hide_button
    _focus(qtbot, start)
    bar = window.full_view.verticalScrollBar()
    bar.setValue(0 if backward else bar.maximum())
    target = window.full.buttons[16, 4] if backward else window.full.buttons[1, 1]
    assert target.visibleRegion().isEmpty()
    qtbot.keyClick(start, Qt.Key_Tab, Qt.ShiftModifier if backward else Qt.NoModifier)
    assert target.hasFocus()
    assert target._keyboard_focus
    assert target.visibleRegion().boundingRect() == target.rect()


@pytest.mark.asyncio
@pytest.mark.parametrize('height', [420, 513])
async def test_focus_after_screen_shrinks(window, qtbot, monkeypatch, height):
    area = QRect(0, 0, 1280, 730)
    monkeypatch.setattr(window, '_available_area', lambda: area)
    await window._pair()
    window.mode_button.click()
    window.show()
    home = window.full.buttons[16, 4]
    _focus(qtbot, window)
    qtbot.keyClick(window, Qt.Key_Tab, Qt.ShiftModifier)
    assert home.hasFocus()
    assert home._keyboard_focus
    area.setHeight(height)
    window.windowHandle().screen().availableGeometryChanged.emit(area)
    assert home.hasFocus()
    assert home.visibleRegion().boundingRect() == home.rect()


@pytest.mark.asyncio
@pytest.mark.parametrize('hidden', [False, True])
async def test_focus_after_manual_scroll(window, client, qtbot, monkeypatch, hidden):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, 420))
    other = QWidget()
    qtbot.addWidget(other)
    other.show()
    await window._pair()
    window.mode_button.click()
    window.show()
    _focus(qtbot, window.hide_button)
    qtbot.keyClick(window.hide_button, Qt.Key_Tab)
    power = window.full.buttons[1, 1]
    assert power._keyboard_focus
    bar = window.full_view.verticalScrollBar()
    position = bar.maximum() if hidden else 8
    bar.setValue(position)
    home = window.full.buttons[16, 4]
    point = home.mapTo(window, home.rect().center())
    QApplication.setActiveWindow(other)
    QApplication.setActiveWindow(window)
    assert bar.value() == position
    if hidden:
        qtbot.keyClick(window.focusWidget() or window, Qt.Key_Space)
        client.send_key_command.assert_not_called()
        qtbot.mouseClick(window.windowHandle(), Qt.LeftButton, pos=point)
        client.send_key_command.assert_called_once_with('HOME')
    else:
        assert power.hasFocus()
        assert power._keyboard_focus


@pytest.mark.asyncio
@pytest.mark.parametrize('expanded', [False, True])
async def test_search_focus(window, qtbot, expanded):
    if expanded:
        window.mode_button.click()
    window.show()
    _focus(qtbot, window.search_button)
    qtbot.mouseClick(window.search_button, Qt.LeftButton)
    await window._pair_task
    assert window._state is ConnectionState.CONNECTED
    _assert_no_focus_ring(window)


async def _select_last_button(window, qtbot, expanded):
    await window._pair()
    if expanded:
        window.mode_button.click()
    window.show()
    _focus(qtbot, window)
    qtbot.keyClick(window, Qt.Key_Tab, Qt.ShiftModifier)
    selected = window.focusWidget()
    assert isinstance(selected, RemoteButton)
    assert selected._keyboard_focus
    assert selected.accessibleName() == ('Home' if expanded else 'Volume down')


@pytest.mark.asyncio
@pytest.mark.parametrize('expanded', [False, True])
async def test_background_focus(window, client, qtbot, expanded, monkeypatch):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, 730))
    await _select_last_button(window, qtbot, expanded)
    if expanded:
        panel = window.full
        qtbot.keyClick(panel.buttons[16, 4], Qt.Key_Backtab)
        assert panel.buttons[16, 3].hasFocus()
        point = QPoint(panel.width() // 2, (panel.buttons[5, 1].y() + panel.buttons[7, 1].y()) // 2)
    else:
        panel = window.compact
        # The microphone now occupies the centre. Click the gap above it.
        point = QPoint(panel.rect().center().x(), window._rockers[0].y() + 5)
    assert panel.childAt(point) is None
    qtbot.mouseClick(panel, Qt.LeftButton, pos=point)
    qtbot.keyClick(window.focusWidget() or window, Qt.Key_Space)
    client.send_key_command.assert_not_called()
    client.send_launch_app_command.assert_not_called()
    _assert_no_focus_ring(window)
    qtbot.keyClick(window.focusWidget() or window, Qt.Key_Tab)
    assert window.search_button.hasFocus()
    assert window.search_button._keyboard_focus


@pytest.mark.asyncio
@pytest.mark.parametrize('expanded', [False, True])
@pytest.mark.parametrize('transition', ['switch', 'reconnect'])
async def test_automatic_focus_transfer(window, client, qtbot, expanded, transition):
    await _select_last_button(window, qtbot, expanded)
    if transition == 'switch':
        window.mode_button.click()
        _assert_no_focus_ring(window)
        window.mode_button.click()
    else:
        available = client.add_is_available_updated_callback.call_args.args[0]
        available(False)
        _assert_no_focus_ring(window)
        available(True)
    _assert_no_focus_ring(window)


@pytest.mark.asyncio
async def test_tab_between_header_and_grid(window, qtbot):
    await window._pair()
    window.mode_button.click()
    window.show()
    _focus(qtbot, window.hide_button)
    qtbot.keyClick(window.hide_button, Qt.Key_Tab)
    power = window.full.buttons[1, 1]
    assert power.hasFocus()
    assert power._keyboard_focus
    qtbot.keyClick(power, Qt.Key_Backtab)
    assert window.hide_button.hasFocus()
    assert window.hide_button._keyboard_focus


@pytest.mark.asyncio
async def test_focus_scroll(window, qtbot, monkeypatch):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, 420))
    await window._pair()
    window.mode_button.click()
    window.show()
    start = window.full.buttons[1, 3]
    _focus(qtbot, start)
    qtbot.keyClick(start, Qt.Key_Tab)
    button = window.full.buttons[2, 1]
    assert button.hasFocus()

    def ring_visible():
        image = window.grab().toImage()
        point = button.mapTo(window, QPoint(button.width() // 2, -2))
        return image.pixelColor(point * image.devicePixelRatio()).name() == '#f1805d'

    bar = window.full_view.verticalScrollBar()
    assert ring_visible()
    bar.setValue(8)
    assert ring_visible()
    bar.setValue(65)
    assert not ring_visible()


@pytest.mark.parametrize('origin', [(0, 40), (48, 0), (-1280, 0)])
def test_initial_placement_left_to_qt(window, monkeypatch, origin):
    area = QRect(*origin, 1280, 900)
    monkeypatch.setattr(window, '_available_area', lambda: area)
    window._apply_geometry()
    assert not window.testAttribute(Qt.WA_Moved)


@pytest.mark.parametrize('height', [1080, 730, 720, 640, 595, 538, 537, 420])
def test_shared_geometry(window, monkeypatch, height):
    area = QRect(0, 0, 1280, height)
    monkeypatch.setattr(window, '_available_area', lambda: area)
    window.show()
    QApplication.processEvents()
    window.move(area.bottomRight() - window.rect().bottomRight())
    original = window.geometry()
    assert original.size() == QSize(349, min(height, 730))

    def header_positions():
        return [
            widget.mapToGlobal(QPoint())
            for widget in (
                window.title_label,
                window.search_label,
                window.search_button,
                window.mode_button,
                window.hide_button,
            )
        ]

    positions = header_positions()
    for view in (window.compact_view, window.full_view, window.compact_view):
        QApplication.processEvents()
        assert view.isVisible()
        assert window.geometry() == original
        assert header_positions() == positions
        assert view.verticalScrollBar().maximum() == max(0, 538 - height)
        assert not view.horizontalScrollBar().maximum()
        window.mode_button.click()


def test_compact_resizes_with_open_digits(window, monkeypatch):
    area = QRect(0, 0, 1280, 900)
    monkeypatch.setattr(window, '_available_area', lambda: area)
    window.show()
    window._toggle_digit_pad()
    for height in (730, 720, 640, 538, 420, 730):
        area.setHeight(height)
        window._refresh_screen()
        QApplication.processEvents()
        assert window.height() == min(730, height)
        assert window.compact.rect().contains(window.dpad.geometry())
        assert window._rockers[0].geometry().bottom() < window.dpad.y()
        assert window._compact_keys[-1].geometry().bottom() < window.digit_pad.y()
        assert window.compact_panel.rect().contains(window.digit_pad.geometry())
        assert window.digit_pad.height() >= window.digit_pad.layout().minimumSize().height()
        assert window.digit_pad.visibleRegion().boundingRect() == window.digit_pad.rect()
        if height in (720, 730):
            assert window.dpad.mapTo(window, QPoint()) == QPoint(78, 483)
            assert window.digit_pad.mapTo(window, QPoint()) == QPoint(29, 328)


def test_screen_change(window, monkeypatch):
    window.show()
    window.mode_button.click()
    for available in (1000, 760, 538, 537, 500, 730):
        area = QRect(-1280, -40, 1280, available)
        monkeypatch.setattr(window, '_available_area', lambda a=area: a)
        window._refresh_screen()
        height = min(available, 730)
        assert window.size() == QSize(349, height)
        assert area.contains(window.geometry())
        assert window.full.contentsRect().height() == 16 * row_height(height) + 75
        assert window.hide_button.isVisible()


@pytest.mark.asyncio
@pytest.mark.parametrize('height', [730, 538, 537, 420])
async def test_last_row_shadow_and_press(window, qtbot, monkeypatch, height):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, height))
    await window._pair()
    window.mode_button.click()
    # A light backing separates the dark rim from its translucent shadow at every scale.
    palette = window.full.palette()
    palette.setColor(QPalette.Window, Qt.white)
    window.full.setPalette(palette)
    window.full.setAutoFillBackground(True)
    window.show()
    QApplication.processEvents()
    assert window.full.buttons[1, 1].mapTo(window, QPoint()) == QPoint(48, 97)
    bar = window.full_view.verticalScrollBar()
    assert bar.maximum() == max(0, 538 - height)
    bar.setValue(bar.maximum())
    button = window.full.buttons[16, 1]
    below = button.mapTo(window, QPoint(button.width() // 2, button.height()))
    assert below.y() == height - 46
    assert window.childAt(below) is not button

    def value_at(image, offset):
        return image.pixelColor((below + QPoint(0, offset)) * image.devicePixelRatio()).value()

    resting = window.grab().toImage()
    assert value_at(resting, 0) < value_at(resting, 5)
    qtbot.mousePress(button, Qt.LeftButton)
    pressed = window.grab().toImage()
    assert value_at(pressed, 0) < value_at(pressed, 1)
    assert window.childAt(below) is not button
    qtbot.mouseRelease(button, Qt.LeftButton)


def test_narrow_scrollbar(window, monkeypatch):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, 500))
    window.show()
    window.mode_button.click()
    QApplication.processEvents()
    bar = window.full_view.verticalScrollBar()
    assert bar.isVisible()
    max_width = 8
    assert bar.width() <= max_width


def test_screen_subscription(window, monkeypatch):
    window.show()
    handle = window.windowHandle()
    screen = handle.screen()
    area = QRect(0, 0, 1280, 730)
    monkeypatch.setattr(window, '_available_area', lambda: area)
    original = window.geometry()
    screen.availableGeometryChanged.emit(area)
    assert window.geometry() == original
    window.mode_button.click()
    area.setHeight(500)
    screen.availableGeometryChanged.emit(area)
    assert window.size() == QSize(349, 500)
    window._watch_screen(None)
    area.setHeight(730)
    screen.availableGeometryChanged.emit(area)
    assert window.size() == QSize(349, 500)
    handle.screenChanged.emit(screen)
    assert window.size() == QSize(349, 730)


@pytest.mark.parametrize('state', [s for s in ConnectionState if s is not ConnectionState.CONNECTED])
def test_offline_switch(window, client, state):
    window.remote_control.remote = client
    window._set_connection_state(state, 'Offline')
    window.mode_button.click()
    assert window._expanded
    assert window.hide_button.isEnabled()
    assert not window.full.isEnabled()
    assert not window.dpad.isEnabled()
    window._send_key('POWER')
    window._launch_app('https://www.youtube.com')
    client.send_key_command.assert_not_called()
    client.send_launch_app_command.assert_not_called()


@pytest.mark.asyncio
async def test_switch_cycles(window, client):
    window.show()
    assert window.compact.isVisible()
    assert window.size() == QSize(349, 730)
    assert window.mode_button.toolTip() == 'Show full remote'
    await window._pair()
    original = window.full
    full_width = 349
    pad_position = window.digit_pad.pos()
    window._toggle_digit_pad()
    assert window.digit_pad.isVisible()
    for _ in range(3):
        window.mode_button.click()
        assert window.full.isVisible()
        assert not window.digit_pad.isVisible()
        assert not window.compact.isVisible()
        assert window.width() == full_width
        assert window.mode_button.toolTip() == 'Show compact remote'
        window.mode_button.click()
        assert window.compact.isVisible()
        assert not window.full.isVisible()
        assert not window.digit_pad.isVisible()
        assert window.digit_pad.pos() == pad_position
    window.mode_button.click()
    assert window.full is original
    window.remote_control.find_android_tv.assert_awaited_once()
    client.async_connect.assert_awaited_once()
    client.disconnect.assert_not_called()
    client.send_launch_app_command.assert_not_called()
    original.buttons[1, 3].click()
    client.send_key_command.assert_called_once_with('VOLUME_MUTE')


@pytest.mark.asyncio
async def test_every_action(window, client, expected_rows):
    await window._pair()
    window.show()
    window.mode_button.click()
    for (r, c), button in window.full.buttons.items():
        value = expected_rows[r - 1][c - 1]
        client.reset_mock()
        button.click()
        if value in {'SUBPAGE', 'REVEAL'}:
            assert not client.method_calls
        elif value.startswith('https://'):
            assert client.method_calls == [call.send_launch_app_command(value)]
        else:
            assert client.method_calls == [call.send_key_command(value)]


def test_header_elision(window):
    window.show()
    name = 'Manufacturer ' + 'Series 4242 ' * 30
    for _ in range(2):
        window._set_connection_state(ConnectionState.CONNECTED, name)
        QApplication.processEvents()
        label = window.search_label
        assert label.text() == label.toolTip() == name
        assert label.display_text().endswith('…')
        assert label.fontMetrics().horizontalAdvance(label.display_text()) <= label.width()
        assert label.mapTo(window, label.rect().topRight()).x() < window.search_button.mapTo(window, QPoint()).x()
        window.mode_button.click()


@pytest.mark.asyncio
async def test_scroll_past_power_face(window, client, qtbot, monkeypatch):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, 478))
    await window._pair()
    window.show()
    power = window._compact_keys[0]
    _focus(qtbot, power)
    bar = window.compact_view.verticalScrollBar()
    bar.setValue(bar.maximum())
    assert not power.visibleRegion().isEmpty()
    assert not power.visibleRegion().intersects(power.focus_rect())
    qtbot.keyClick(window.focusWidget(), Qt.Key_Space)
    client.send_key_command.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize('action', ['close', 'ok', 'escape', 'mode', 'toggle'])
async def test_return_from_scrolled_digits(window, qtbot, monkeypatch, action):
    monkeypatch.setattr(window, '_available_area', lambda: QRect(0, 0, 1280, 420))
    await window._pair()
    window.show()
    window._toggle_digit_pad()
    bar = window.compact_view.verticalScrollBar()
    assert bar.value() > 0
    if action == 'escape':
        qtbot.keyClick(window, Qt.Key_Escape)
    elif action == 'mode':
        window.mode_button.click()
        window.mode_button.click()
    elif action == 'toggle':
        window._toggle_digit_pad()
    else:
        window.digit_pad.layout().itemAtPosition(3, 2 if action == 'ok' else 0).widget().click()
    QApplication.processEvents()
    assert not window.digit_pad.isVisible()
    assert bar.value() == 0
