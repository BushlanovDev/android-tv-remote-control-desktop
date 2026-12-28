from itertools import pairwise
from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QEvent, QPoint, QRect, Qt
from PyQt5.QtGui import QColor, QFont, QImage, QMouseEvent, QPainter
from PyQt5.QtWidgets import QApplication, QWidget

from full_remote import ROWS, FullButton
from ui_widgets import DPadWidget, NeuCircleButton


def test_button_halo_fades_close_to_the_rim(qtbot):
    button = NeuCircleButton()
    qtbot.addWidget(button)
    image = QImage(button.size(), QImage.Format_RGB32)
    background = QColor('#282828')
    image.fill(background)
    button.render(image, QPoint(), flags=QWidget.DrawChildren)

    def contrast(offset):
        point = button.rect().center() + QPoint(offset, offset)
        return image.pixelColor(point).green() - background.green()

    # Sample the highlight and shadow about 2 and 15 pixels beyond the circular face.
    assert contrast(-16) > 0 > contrast(17)
    assert abs(contrast(-25)) <= 1
    assert abs(contrast(26)) <= 1


def test_card_gradient_blends_neighboring_shades(window):
    # Follow the clear strip between the left edge of the card and its controls.
    strip = QRect(32, 100, 1, 500)
    image = window.grab(strip).toImage()
    column = [image.pixelColor(0, y).red() for y in range(image.height())]
    steps = [abs(a - b) for a, b in pairwise(column)]
    assert column[0] > column[-1]
    max_step = 2
    assert max(steps) <= max_step
    assert sum(step > 0 for step in steps) > len(steps) // 6
    assert window.grab(strip).toImage() == image


@pytest.mark.parametrize('mode', ['compact', 'full'])
def test_tab_focus_is_visible_until_mouse_click(qtbot, mode):
    host = QWidget()
    qtbot.addWidget(host)
    start = QWidget(host)
    start.setFocusPolicy(Qt.StrongFocus)
    button = FullButton(ROWS[0][0], host) if mode == 'full' else NeuCircleButton(icon='power', parent=host)
    if mode == 'full':
        button.resize(79, 32)
    button.move(10, 40)
    host.resize(120, 140)
    host.show()
    start.setFocus()
    QApplication.processEvents()
    qtbot.waitUntil(start.hasFocus)
    initial = host.grab().toImage()

    qtbot.keyClick(start, Qt.Key_Tab)
    assert button.hasFocus()
    focused = host.grab().toImage()
    left = button.x() if mode == 'full' else button.x() + (button.width() - button._diameter) // 2
    scale = focused.devicePixelRatio()
    y = int((button.y() + button.height() / 2) * scale)
    # Sample the middle of the stroke, away from antialiased edges at fractional scales.
    assert focused.pixelColor(int((left - 2) * scale), y).name() == '#f1805d'
    with qtbot.waitSignal(button.clicked):
        qtbot.keyClick(button, Qt.Key_Space)

    qtbot.keyClick(button, Qt.Key_Tab)
    assert host.grab().toImage() == initial
    qtbot.keyClick(start, Qt.Key_Tab, Qt.ShiftModifier)
    assert host.grab().toImage() == focused
    qtbot.mouseClick(button, Qt.LeftButton)
    assert host.grab().toImage() == initial
    start.setFocus()
    button.setFocus(Qt.TabFocusReason)
    assert host.grab().toImage() == initial
    start.setFocus()
    qtbot.keyClick(start, Qt.Key_Backtab)
    assert host.grab().toImage() == focused


def test_compact_icons(window):
    button = window.search_button
    original = button.size()
    button.set_icon_name('show-full')
    assert button._icon_name == 'show-full'
    assert button.size() == original
    assert window.dpad.accessibleName() == 'Directional pad'
    assert all(b.accessibleName() and b.toolTip() for b in window.findChildren(NeuCircleButton))


def _move_mouse(widget, pos):
    QApplication.sendEvent(widget, QMouseEvent(QEvent.MouseMove, pos, Qt.NoButton, Qt.NoButton, Qt.NoModifier))


def _icon_brightness(image):
    # A thin horizontal stroke can be antialiased across two pixel rows.
    return max(image.pixelColor(x, y).value() for x in range(image.width()) for y in range(image.height()))


@pytest.mark.parametrize('expanded', [False, True])
def test_header_hover(window, expanded):
    if expanded:
        window.mode_button.click()
    window.show()
    for button in (window.search_button, window.mode_button, window.hide_button):
        center = button.rect().center()
        _move_mouse(button, QPoint())
        resting = _icon_brightness(button.grab().toImage())
        _move_mouse(button, center)
        image = button.grab().toImage()
        sample = (center + QPoint(0, 13)) * image.devicePixelRatio()
        assert image.pixelColor(sample).name() == '#383941'
        assert _icon_brightness(image) >= resting


@pytest.mark.parametrize('kind', ['normal', 'accent', 'flat', 'up', 'ok'])
def test_compact_hover(qtbot, kind):
    if kind in {'up', 'ok'}:
        widget = DPadWidget()
    else:
        widget = NeuCircleButton(38 if kind == 'flat' else 47, icon='power' if kind == 'accent' else 'plus', kind=kind)
    qtbot.addWidget(widget)
    widget.show()
    center = widget.rect().center() + QPoint(0, -54 if kind == 'up' else 0)
    sample = center + QPoint(14, 0)
    _move_mouse(widget, center)
    hovered = widget.grab().toImage()
    assert hovered.pixelColor(sample * hovered.devicePixelRatio()).name() == '#323339'
    if kind == 'accent':
        accent_red = 240
        assert hovered.pixelColor((center + QPoint(0, -4)) * hovered.devicePixelRatio()).red() > accent_red

    widget.setEnabled(False)
    _move_mouse(widget, QPoint())
    disabled = widget.grab().toImage()
    _move_mouse(widget, center)
    assert widget.grab().toImage() == disabled
    assert disabled.pixelColor(sample * disabled.devicePixelRatio()).name() != '#323339'


def test_direction_zones(qtbot):
    pad = DPadWidget()
    qtbot.addWidget(pad)
    sent = []
    pad.activated.connect(sent.append)
    for x, y in [(0, -54), (54, 0), (0, 54), (-54, 0), (0, 0), (80, 0)]:
        qtbot.mouseClick(pad, Qt.LeftButton, pos=pad.rect().center() + QPoint(x, y))
    assert sent == ['DPAD_UP', 'DPAD_RIGHT', 'DPAD_DOWN', 'DPAD_LEFT', 'DPAD_CENTER']


def test_direction_tooltips(qtbot):
    pad = DPadWidget()
    qtbot.addWidget(pad)
    for zone, tooltip in [
        ('up', 'Up'),
        ('right', 'Right'),
        ('down', 'Down'),
        ('left', 'Left'),
        ('ok', 'OK'),
        (None, ''),
    ]:
        pad._set_hover_zone(zone)
        assert pad.toolTip() == tooltip


def test_button_labels(window):
    buttons = {button.text(): button for button in window.findChildren(NeuCircleButton) if button.text()}
    assert set(buttons) == {'123', *'0123456789'}
    for label, button in buttons.items():
        painter = Mock(spec=QPainter)
        button._paint_content(painter)
        assert painter.drawText.call_args.args[-1] == label
        assert painter.setFont.call_args.args[0].weight() == (QFont.DemiBold if label == '123' else QFont.Normal)
        button.setText('')
        painter.reset_mock()
        button._paint_content(painter)
        painter.drawText.assert_not_called()


def test_mouse(qtbot):
    pad = DPadWidget()
    qtbot.addWidget(pad)
    sent = []
    pad.activated.connect(sent.append)
    for button in (Qt.RightButton, Qt.MiddleButton, Qt.LeftButton):
        qtbot.mouseClick(pad, button)
    assert sent == ['DPAD_CENTER']
    qtbot.mousePress(pad, Qt.LeftButton)
    pad.setEnabled(False)
    assert pad._zone is None
