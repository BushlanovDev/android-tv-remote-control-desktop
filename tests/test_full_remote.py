import pytest
from PyQt5.QtCore import QPoint, Qt

from full_remote import FullButton, FullRemote


@pytest.fixture
def panel(qtbot) -> FullRemote:
    widget = FullRemote()
    qtbot.addWidget(widget)
    widget.resize(252, widget.height())
    widget.set_row_height(32)
    widget.show()
    return widget


def test_layout_and_signals(panel, expected_rows):
    sent = []
    panel.key_pressed.connect(lambda v: sent.append(('key', v)))
    panel.app_requested.connect(lambda v: sent.append(('app', v)))
    cells = {(r, c): v for r, row in enumerate(expected_rows, 1) for c, v in enumerate(row, 1) if v != '.'}
    assert panel.buttons.keys() == cells.keys()
    button_count = 49
    assert len(panel.findChildren(FullButton)) == len(cells) == button_count
    for pos, value in cells.items():
        button = panel.buttons[pos]
        assert button.accessibleName()
        assert button.toolTip()
        sent.clear()
        button.click()
        if value in {'SUBPAGE', 'REVEAL'}:
            assert button.text() == value
            assert not button.isEnabled()
            assert not sent
            assert button.accessibleName() == value.title()
            assert button.toolTip() == 'Unavailable on this remote'
        else:
            assert sent == [('app' if value.startswith('https://') else 'key', value)]


@pytest.mark.parametrize('height', [20, 32, 36])
def test_row_spacing(panel, height):
    panel.set_row_height(height)
    b = panel.buttons
    assert panel.height() == 16 * height + 75
    assert b[7, 1].y() - b[5, 1].y() == 2 * (height + 5)
    assert b[1, 3].geometry().right() == b[16, 4].geometry().right() == panel.width() - 1
    assert [b[16, i].width() for i in range(1, 5)] == [57] * 4
    assert [b[pos].spec.icon for pos in [(1, 1), (1, 3), (13, 2), (14, 2)]] == ['power', 'mute', 'rewind', 'previous']


def test_narrower_viewport(panel):
    panel.resize(239, panel.height())
    assert [panel.buttons[16, i].width() for i in range(1, 5)] == [54, 54, 54, 53]
    assert panel.buttons[16, 4].geometry().right() == panel.width() - 1


def test_cursor_after_reconnect(panel):
    panel.setEnabled(False)
    assert all(button.cursor().shape() == Qt.ArrowCursor for button in panel.buttons.values())
    panel.setEnabled(True)
    assert panel.buttons[1, 1].cursor().shape() == Qt.PointingHandCursor
    for pos in [(15, 1), (15, 3)]:
        assert not panel.buttons[pos].isEnabled()
        assert panel.buttons[pos].cursor().shape() == Qt.ArrowCursor


@pytest.mark.parametrize('height', [20, 32])
@pytest.mark.parametrize('pos', [(2, 1), (7, 2)])
def test_dark_key_rim_and_gradient(panel, height, pos):
    panel.set_row_height(height)
    button = panel.buttons[pos]
    image = button.grab().toImage()
    x, y = image.width() // 2, image.height() // 2
    bottom = image.height() - 1
    highlight, lowlight = 9, 4
    assert image.pixelColor(x, 0).red() > image.pixelColor(x, 2).red() + highlight
    assert image.pixelColor(x, bottom).red() < image.pixelColor(x, bottom - 2).red() - lowlight
    assert image.pixelColor(x // 2, y).red() > image.pixelColor(x + x // 2, y).red()


def test_key_shadow_fades_into_gap(panel):
    button = panel.buttons[2, 1]
    image = panel.grab().toImage()
    below = button.geometry().bottomLeft() + QPoint(button.width() // 2, 1)
    near, far = (image.pixelColor((below + QPoint(0, dy)) * image.devicePixelRatio()) for dy in (0, 4))
    assert near.value() < far.value()


@pytest.mark.parametrize('column', [1, 2, 3, 4])
def test_program_key_gradient(panel, column):
    image = panel.buttons[12, column].grab().toImage()
    x, y = image.width() // 2, image.height() // 2
    top, middle, bottom = (image.pixelColor(x, row) for row in (3, y, image.height() - 4))
    assert top.lightness() > middle.lightness() > bottom.lightness()


@pytest.mark.parametrize('pos', [(2, 1), (7, 2), (12, 1)])
def test_key_brightness_and_press_offset(panel, qtbot, pos):
    button = panel.buttons[pos]
    geometry = button.geometry()
    sample = QPoint(button.width() // 3, button.height() // 2)

    def background(offset):
        image = button.grab().toImage()
        return image.pixelColor((sample + QPoint(0, offset)) * image.devicePixelRatio()).red()

    button.setAttribute(Qt.WA_UnderMouse, False)
    resting = background(0)
    button.setAttribute(Qt.WA_UnderMouse)
    assert background(0) == pytest.approx(resting * 1.24, abs=2)
    qtbot.mousePress(button, Qt.LeftButton)
    assert button.geometry() == geometry
    assert background(1) == pytest.approx(resting * 0.77, abs=2)
    qtbot.mouseRelease(button, Qt.LeftButton)


def test_pressed_red_moves_down_one_pixel(panel, qtbot):
    button = panel.buttons[12, 1]
    scale = panel.devicePixelRatioF()
    x = int(button.geometry().center().x() * scale)
    y = int(button.y() * scale)

    def red_rows():
        image = panel.grab().toImage()
        colors = [image.pixelColor(x, y + i) for i in range(round(35 * scale))]
        return [c.red() > c.green() + 50 for c in colors]

    resting = red_rows()
    qtbot.mousePress(button, Qt.LeftButton)
    pressed = red_rows()
    assert pressed.index(True) - resting.index(True) == pytest.approx(scale, abs=0.5)
    assert sum(pressed) == pytest.approx(32 * scale, abs=0.5)
    qtbot.mouseRelease(button, Qt.LeftButton)


def test_media_icon_size(panel):
    image = panel.buttons[13, 2].grab().toImage()
    y = image.height() // 2
    threshold = 125
    margin = image.width() // 4
    edges = [x for x in range(margin, image.width() - margin) if image.pixelColor(x, y).red() > threshold]
    assert (edges[-1] - edges[0] + 1) / image.devicePixelRatio() == pytest.approx(17, abs=1)


@pytest.mark.parametrize('pos', [(15, 1), (15, 3), (2, 1), (12, 1)])
def test_disabled_key_feedback(panel, qtbot, pos):
    button = panel.buttons[pos]
    if button.isEnabled():
        panel.setEnabled(False)
    button.setAttribute(Qt.WA_UnderMouse, False)
    resting = button.grab().toImage()
    button.setAttribute(Qt.WA_UnderMouse)
    qtbot.mousePress(button, Qt.LeftButton)
    assert button.grab().toImage() == resting
    qtbot.mouseRelease(button, Qt.LeftButton)
    if button.spec.kind == 'disabled':
        assert resting.pixelColor(resting.width() // 2, 0).name() == '#26272d'
