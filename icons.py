import logging
from functools import cache
from pathlib import Path

from PyQt5.QtCore import QByteArray, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QPainter
from PyQt5.QtSvg import QSvgRenderer

ICON_DIR = Path(__file__).resolve().parent / 'resources' / 'icons'
_LOG = logging.getLogger(__name__)
_LABELS = {
    'power': 'PWR',
    'mute': 'VOL',
    'microphone': 'MIC',
    'back': 'BK',
    'menu': 'M',
    'home': 'HM',
    'refresh': 'TV',
    'plus': '+',
    'minus': '-',
    'close': 'X',
    'check': 'OK',
    'chevron-up': 'UP',
    'chevron-down': 'DN',
    'chevron-left': 'L',
    'chevron-right': 'R',
    'show-full': 'EXT',
    'show-compact': 'MIN',
    'info': 'i',
    'last-channel': 'CH',
    'favorite': 'FAV',
    'input': 'IN',
    'captions': 'CC',
    'audio-track': 'AUD',
    'play-pause': '>II',
    'rewind': 'RW',
    'fast-forward': 'FF',
    'stop': 'STP',
    'previous': '|<',
    'next': '>|',
    'record': '*',
}


@cache
def _source(name: str) -> bytes | None:
    try:
        data = (ICON_DIR / f'{name}.svg').read_bytes()
    except OSError as exc:
        _LOG.warning('Cannot read icon %s: %s', name, exc)
        return None
    if not QSvgRenderer(QByteArray(data)).isValid():
        _LOG.warning('Invalid SVG icon %s', name)
        return None
    return data


@cache
def renderer_for(name: str, rgb: str) -> QSvgRenderer | None:
    data = _source(name)
    if data is None:
        return None
    return QSvgRenderer(QByteArray(data.replace(b'#000000', rgb.encode('ascii'))))


def draw_icon(painter: QPainter, name: str, rect: QRectF, color: QColor) -> None:
    renderer = renderer_for(name, color.name())
    painter.save()
    try:
        if renderer is not None:
            if color.alphaF() < 1:
                painter.setOpacity(painter.opacity() * color.alphaF())
            renderer.render(painter, rect)
        else:
            label = _LABELS.get(name, '?')
            font = QFont()
            font.setPixelSize(max(1, int(min(rect.height() * 0.75, rect.width() / len(label)))))
            painter.setFont(font)
            painter.setPen(color)
            painter.drawText(rect, Qt.AlignCenter, label)
    finally:
        painter.restore()
