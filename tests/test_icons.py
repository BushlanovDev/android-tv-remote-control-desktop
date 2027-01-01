from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QRect, QRectF, Qt
from PyQt5.QtGui import QColor, QImage, QPainter

import icons

NAMES = set(
    """
power mute back menu home refresh plus minus close check microphone
chevron-up chevron-down chevron-left chevron-right
show-full show-compact info last-channel favorite input captions audio-track
play-pause rewind fast-forward stop previous next record
""".split()
)
HALF_ALPHA = 128


@pytest.mark.parametrize('size', [16, 21, 32])
def test_svg_pack(qapp, tmp_path, monkeypatch, size):
    monkeypatch.chdir(tmp_path)
    assert {p.stem for p in icons.ICON_DIR.glob('*.svg')} == NAMES
    for name in NAMES:
        red = icons.renderer_for(name, '#ff7767')
        assert red is not None
        assert red.isValid()
        assert red.viewBox() == QRect(0, 0, 24, 24)
        assert icons.renderer_for(name, '#ff7767') is red
        green = icons.renderer_for(name, '#61dda0')
        assert green is not None
        assert green.isValid()
        assert green is not red
        for rgb in ('#ff7767', '#61dda0'):
            image = QImage(size, size, QImage.Format_ARGB32)
            image.fill(Qt.transparent)
            with QPainter(image) as painter:
                icons.draw_icon(painter, name, QRectF(0, 0, size, size), QColor(rgb))
            pixels = [image.pixelColor(x, y) for x in range(size) for y in range(size)]
            pixel = max(pixels, key=QColor.alpha)
            assert pixel.alpha() > HALF_ALPHA, name
            assert pixel.getRgb()[:3] == pytest.approx(QColor(rgb).getRgb()[:3], abs=1), name
            assert image.pixelColor(0, 0).alpha() == 0


def test_icon_opacity(qapp):
    image = QImage(24, 24, QImage.Format_ARGB32)
    image.fill(Qt.transparent)
    with QPainter(image) as painter:
        painter.setOpacity(0.5)
        icons.draw_icon(painter, 'record', QRectF(0, 0, 24, 24), QColor(255, 0, 0, HALF_ALPHA))
        assert painter.opacity() == pytest.approx(0.5)
    assert image.pixelColor(12, 12).alpha() == pytest.approx(64, abs=1)


@pytest.mark.parametrize('name', ['missing', 'broken'])
def test_bad_icon(qapp, monkeypatch, tmp_path, caplog, name):
    monkeypatch.setattr(icons, 'ICON_DIR', tmp_path)
    (tmp_path / 'broken.svg').write_text('<svg', encoding='utf-8')
    painter = Mock(spec=QPainter)
    colors = ('#ff7767', '#61dda0')
    for color in colors:
        icons.draw_icon(painter, name, QRectF(0, 0, 20, 20), QColor(color))
    assert painter.drawText.call_count == len(colors)
    assert painter.drawText.call_args.args[-1] == '?'
    assert sum(name in r.getMessage() for r in caplog.records if r.name == 'icons') == 1
