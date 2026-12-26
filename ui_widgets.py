"""Custom-painted neumorphic widgets for the remote control UI.

Everything is drawn with QPainter instead of QSS, so the appearance is
identical on Windows, Linux and macOS and does not depend on system
themes, fonts or emoji glyphs.
"""

import math

from PyQt5.QtCore import QEvent, QPoint, QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import (
    QColor,
    QCursor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PyQt5.QtWidgets import (
    QAbstractButton,
    QGridLayout,
    QLabel,
    QWidget,
)

CARD_TOP = '#2C2D33'
CARD_BOTTOM = '#19191C'
BUTTON_TOP = '#2D2E34'
BUTTON_BOTTOM = '#232429'
BUTTON_PRESSED_TOP = '#1A1B20'
BUTTON_PRESSED_BOTTOM = '#25262B'
HOVER_COLOR = '#303137'
TEXT_COLOR = '#CAD1E0'
TEXT_BRIGHT_COLOR = '#E6E6EB'
TEXT_DIM_COLOR = '#949AA6'
ICON_COLOR = '#A1A2A9'
ACCENT_COLOR = '#F1805D'

SCALE = 0.9  # every control is the design mockup uniformly shrunk by this factor


def s(v: float) -> int:
    """Scale a design-space pixel value by SCALE (round half up)."""
    return int(v * SCALE + 0.5)


# D-pad look (matched to the mockup): the disk fades into the card towards the
# bottom-right, and the OK centre is a recessed well outlined by a light ring.
DPAD_DISK_BOTTOM = '#1C1C21'
DPAD_WELL_TOP = '#242429'
DPAD_WELL_BOTTOM = '#1B1B20'
DPAD_RING_COLOR = '#313238'
CAPTION_COLOR = '#BCCBDD'
# Painted arrow dimensions as fractions of the disk diameter.
_ARROW_HEIGHT = 0.091
_ARROW_HALF_WIDTH = 0.050
_ARROW_ROUNDING = s(2.2)  # arrow corner radius in design px
# Hover/press circles sit halfway between the OK well and the disk edge.
_ZONE_CENTER_RADIUS = 0.365
_ZONE_DIAMETER = 0.23

SHADOW_PAD = s(24)  # transparent margin around each control, room for the painted halo
GHOST_PAD = s(8)
FONT_FAMILIES = ['Segoe UI', 'SF Pro Text', 'Ubuntu', 'Roboto', 'Noto Sans', 'DejaVu Sans']

_SECTOR_DEGREES = 45.0  # d-pad direction zones are 90-degree sectors around the center


def _ui_font(pixel_size: int, weight: QFont.Weight = QFont.Normal) -> QFont:
    font = QFont()
    font.setFamilies(FONT_FAMILIES)
    font.setPixelSize(pixel_size)
    font.setWeight(weight)
    return font


def _pt(rect: QRectF, fx: float, fy: float) -> QPointF:
    return QPointF(rect.left() + rect.width() * fx, rect.top() + rect.height() * fy)


def _paint_circle_halo(painter: QPainter, rect: QRectF, pressed: bool, enabled: bool) -> None:
    """Pair a cool upper highlight with a soft lower shadow inside the widget padding."""
    if pressed:
        return
    radius = rect.width() / 2
    pad = min(rect.left(), rect.top())
    offset = pad * 0.26
    outer = radius + pad - offset
    painter.setPen(Qt.NoPen)
    for delta, color in ((-offset, QColor(157, 162, 187, 22)), (offset, QColor(0, 0, 0, 72))):
        if not enabled:
            color.setAlpha(color.alpha() // 2)
        center = rect.center() + QPointF(delta, delta)
        gradient = QRadialGradient(center, outer)
        gradient.setColorAt((radius - offset) / outer, color)
        color.setAlpha(0)
        gradient.setColorAt(1, color)
        painter.setBrush(gradient)
        painter.drawEllipse(center, outer, outer)


def paint_panel_shadow(painter: QPainter, rect: QRectF, radius: float) -> None:
    """Fade the shadow smoothly up to the transparent margin."""
    painter.setPen(Qt.NoPen)
    for i in range(1, SHADOW_PAD - s(4)):
        shadow = rect.adjusted(-i, -i + s(4), i, i + s(4))
        painter.setBrush(QColor(0, 0, 0, max(1, 10 - i // 2)))
        painter.drawRoundedRect(shadow, radius + i, radius + i)


def _paint_body(painter: QPainter, rect: QRectF, pressed: bool, hovered: bool = False) -> None:
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    if pressed:
        gradient.setColorAt(0.0, QColor(BUTTON_PRESSED_TOP))
        gradient.setColorAt(1.0, QColor(BUTTON_PRESSED_BOTTOM))
    else:
        gradient.setColorAt(0.0, QColor(HOVER_COLOR if hovered else BUTTON_TOP))
        gradient.setColorAt(1.0, QColor(BUTTON_BOTTOM))
    painter.setBrush(gradient)
    painter.setPen(Qt.NoPen)
    painter.drawEllipse(rect)


def _paint_rim(painter: QPainter, rect: QRectF, pressed: bool) -> None:
    edge = QLinearGradient(rect.topLeft(), rect.bottomRight())
    edge.setColorAt(0, QColor(0, 0, 0, 95) if pressed else QColor(190, 197, 220, 34))
    edge.setColorAt(1, QColor(255, 255, 255, 18) if pressed else QColor(0, 0, 0, 18))
    painter.setBrush(Qt.NoBrush)
    painter.setPen(QPen(edge, 1))
    painter.drawEllipse(rect.adjusted(0.5, 0.5, -0.5, -0.5))
    painter.setPen(Qt.NoPen)


def _draw_power(painter: QPainter, rect: QRectF, color: QColor) -> None:
    center = rect.center()
    radius = rect.width() * 0.34
    arc_rect = QRectF(
        center.x() - radius,
        center.y() - radius + rect.height() * 0.03,
        2 * radius,
        2 * radius,
    )
    painter.drawArc(arc_rect, 125 * 16, 290 * 16)
    painter.drawLine(_pt(rect, 0.5, 0.14), QPointF(center.x(), center.y() - radius * 0.15))


def _draw_back(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.drawLine(_pt(rect, 0.84, 0.5), _pt(rect, 0.16, 0.5))
    painter.drawPolyline(QPolygonF([_pt(rect, 0.46, 0.20), _pt(rect, 0.16, 0.5), _pt(rect, 0.46, 0.80)]))


def _draw_menu(painter: QPainter, rect: QRectF, color: QColor) -> None:
    pen = painter.pen()
    for fy in (0.24, 0.5, 0.76):
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        dot_center = _pt(rect, 0.18, fy)
        painter.drawEllipse(dot_center, pen.widthF() * 0.74, pen.widthF() * 0.74)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(pen)
        painter.drawLine(_pt(rect, 0.36, fy), _pt(rect, 0.84, fy))


def _draw_mute(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.setBrush(color)
    painter.drawPolygon(
        QPolygonF(
            [
                _pt(rect, 0.20, 0.38),
                _pt(rect, 0.36, 0.38),
                _pt(rect, 0.54, 0.22),
                _pt(rect, 0.54, 0.78),
                _pt(rect, 0.36, 0.62),
                _pt(rect, 0.20, 0.62),
            ]
        )
    )
    painter.setBrush(Qt.NoBrush)
    painter.drawArc(QRectF(_pt(rect, 0.26, 0.12), _pt(rect, 0.88, 0.88)), -18 * 16, 82 * 16)
    painter.drawArc(QRectF(_pt(rect, 0.44, 0.30), _pt(rect, 0.72, 0.70)), 0, 54 * 16)
    painter.drawLine(_pt(rect, 0.16, 0.16), _pt(rect, 0.84, 0.84))


def _draw_home(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.setBrush(color)
    painter.drawPolygon(
        QPolygonF(
            [
                _pt(rect, 0.50, 0.16),
                _pt(rect, 0.80, 0.42),
                _pt(rect, 0.72, 0.42),
                _pt(rect, 0.72, 0.80),
                _pt(rect, 0.58, 0.80),
                _pt(rect, 0.58, 0.58),
                _pt(rect, 0.42, 0.58),
                _pt(rect, 0.42, 0.80),
                _pt(rect, 0.28, 0.80),
                _pt(rect, 0.28, 0.42),
                _pt(rect, 0.20, 0.42),
            ]
        )
    )
    painter.setBrush(Qt.NoBrush)


def _draw_refresh(painter: QPainter, rect: QRectF, color: QColor) -> None:
    arc_rect = QRectF(_pt(rect, 0.15, 0.15), _pt(rect, 0.85, 0.85))
    painter.drawArc(arc_rect, 0, 278 * 16)
    painter.setPen(Qt.NoPen)
    painter.setBrush(color)
    painter.drawPolygon(QPolygonF([_pt(rect, 0.67, 0.40), _pt(rect, 0.85, 0.65), _pt(rect, 1.03, 0.40)]))


def _draw_chevron_up(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.drawPolyline(QPolygonF([_pt(rect, 0.28, 0.60), _pt(rect, 0.50, 0.38), _pt(rect, 0.72, 0.60)]))


def _draw_chevron_down(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.drawPolyline(QPolygonF([_pt(rect, 0.28, 0.40), _pt(rect, 0.50, 0.62), _pt(rect, 0.72, 0.40)]))


def _draw_plus(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.drawLine(_pt(rect, 0.5, 0.20), _pt(rect, 0.5, 0.80))
    painter.drawLine(_pt(rect, 0.20, 0.5), _pt(rect, 0.80, 0.5))


def _draw_minus(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.drawLine(_pt(rect, 0.20, 0.5), _pt(rect, 0.80, 0.5))


def _draw_close(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.drawLine(_pt(rect, 0.24, 0.24), _pt(rect, 0.76, 0.76))
    painter.drawLine(_pt(rect, 0.76, 0.24), _pt(rect, 0.24, 0.76))


def _draw_check(painter: QPainter, rect: QRectF, color: QColor) -> None:
    painter.drawPolyline(QPolygonF([_pt(rect, 0.20, 0.52), _pt(rect, 0.42, 0.74), _pt(rect, 0.82, 0.28)]))


_ICON_PAINTERS = {
    'power': _draw_power,
    'back': _draw_back,
    'menu': _draw_menu,
    'mute': _draw_mute,
    'home': _draw_home,
    'refresh': _draw_refresh,
    'chevron-up': _draw_chevron_up,
    'chevron-down': _draw_chevron_down,
    'plus': _draw_plus,
    'minus': _draw_minus,
    'close': _draw_close,
    'check': _draw_check,
}


def _draw_icon(painter: QPainter, name: str, rect: QRectF, color: QColor) -> None:
    stroke = 0.13 if name.startswith('chevron') else 0.105 if name in ('plus', 'minus') else 0.08
    pen = QPen(color, max(1.5, rect.width() * stroke))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    painter_fn = _ICON_PAINTERS.get(name)
    if painter_fn:
        painter_fn(painter, rect, color)


def _circle_offset(widget: QWidget, pos: QPoint) -> QPointF:
    """Measure from the painted centre to the centre of the mouse pixel."""
    return QPointF(pos.x() + 0.5 - widget.width() / 2, pos.y() + 0.5 - widget.height() / 2)


class NeuCircleButton(QAbstractButton):
    """Round neumorphic button with a painter-drawn icon or text label.

    kind='normal' renders the raised body, 'accent' is the same body with a
    colored icon, 'ghost' is a transparent button that only shows a body on
    hover, 'flat' has no body of its own (for embedding in NeuPill).
    """

    def __init__(  # noqa: PLR0913
        self,
        diameter: int = 47,
        icon: str | None = None,
        text: str | None = None,
        kind: str = 'normal',
        parent: QWidget | None = None,
        pad: int | None = None,
    ) -> None:
        super().__init__(parent)
        self._diameter = s(diameter)
        self._icon_name = icon
        self._text = text
        self._kind = kind
        if pad is None:
            pad = 0 if kind == 'flat' else (GHOST_PAD if kind == 'ghost' else SHADOW_PAD)
        else:
            pad = s(pad)
        if text:
            self.setText(text)
        self.setFixedSize(self._diameter + 2 * pad, self._diameter + 2 * pad)
        self._hovered = False
        self.setMouseTracking(True)
        weight = QFont.DemiBold if text and len(text) > 1 else QFont.Normal
        self.setFont(_ui_font(max(s(11), s(diameter * 0.30)), weight))

    def hitButton(self, pos: QPoint) -> bool:  # noqa: N802
        offset = _circle_offset(self, pos)
        return math.hypot(offset.x(), offset.y()) <= self._diameter / 2

    def _set_hovered(self, hovered: bool) -> None:
        hovered = hovered and self.isEnabled()
        if hovered != self._hovered:
            self._hovered = hovered
            self.setCursor(Qt.PointingHandCursor if hovered else Qt.ArrowCursor)
            self.update()

    def _content_color(self, pressed: bool) -> QColor:
        if not self.isEnabled():
            return QColor('#56575E')
        if self._kind == 'accent':
            return QColor(ACCENT_COLOR)
        if pressed:
            return QColor(TEXT_BRIGHT_COLOR)
        if self._hovered:
            return QColor(TEXT_COLOR)
        return QColor(TEXT_BRIGHT_COLOR if self._kind == 'ghost' else ICON_COLOR)

    def _paint_content(self, painter: QPainter) -> None:
        d = float(self._diameter)
        pad = (self.width() - d) / 2
        rect = QRectF(pad, pad, d, d)
        pressed = self.isDown()
        shift = 1.0 if pressed else 0.0
        color = self._content_color(pressed)
        if self._text:
            painter.setPen(QPen(color, 1))
            painter.setFont(self.font())
            painter.drawText(rect.adjusted(0, shift, 0, shift), Qt.AlignCenter, self._text)
        if self._icon_name:
            size = d * (0.76 if self._kind == 'flat' else 0.52)
            icon_rect = QRectF(0, 0, size, size)
            icon_rect.moveCenter(rect.center() + QPointF(0, shift))
            if self._kind == 'accent' and self.isEnabled():
                glow = QRadialGradient(icon_rect.center(), size * 0.65)
                highlight = QColor(ACCENT_COLOR)
                highlight.setAlpha(70 if self._hovered else 48)
                glow.setColorAt(0.5, highlight)
                highlight.setAlpha(0)
                glow.setColorAt(1, highlight)
                painter.setBrush(glow)
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(rect)
            _draw_icon(painter, self._icon_name, icon_rect, color)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        d = float(self._diameter)
        pad = (self.width() - d) / 2
        rect = QRectF(pad, pad, d, d)
        pressed = self.isDown()
        hovered = self._hovered

        if self._kind == 'flat':
            if pressed:
                _paint_body(painter, rect, pressed=True)
                _paint_rim(painter, rect, pressed=True)
            elif hovered and self.isEnabled():
                painter.setBrush(QColor(HOVER_COLOR))
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(rect)
        elif self._kind == 'ghost':
            if pressed or (hovered and self.isEnabled()):
                _paint_body(painter, rect, pressed)
                _paint_rim(painter, rect, pressed)
        else:
            _paint_circle_halo(painter, rect, pressed=pressed, enabled=self.isEnabled())
            _paint_body(painter, rect, pressed, hovered and self.isEnabled())
            _paint_rim(painter, rect, pressed)
        self._paint_content(painter)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            self._set_hovered(self.underMouse() and self.hitButton(self.mapFromGlobal(QCursor.pos())))
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._set_hovered(self.hitButton(self.mapFromGlobal(QCursor.pos())))
        super().enterEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._set_hovered(self.hitButton(event.pos()))
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hovered(False)
        super().leaveEvent(event)


class NeuPill(QWidget):
    """Vertical pill with two flat buttons and a centered caption (CH/VOL)."""

    def __init__(
        self,
        label: str,
        top_icon: str,
        bottom_icon: str,
        width: int = 60,
        height: int = 150,
    ) -> None:
        super().__init__()
        self._width = s(width)
        self._height = s(height)
        self.setFixedSize(self._width + 2 * SHADOW_PAD, self._height + 2 * SHADOW_PAD)

        self.top_button = NeuCircleButton(38, icon=top_icon, kind='flat', parent=self)
        self.bottom_button = NeuCircleButton(38, icon=bottom_icon, kind='flat', parent=self)
        center_x = self.width() // 2
        self.top_button.move(center_x - self.top_button.width() // 2, SHADOW_PAD + s(8))
        self.bottom_button.move(
            center_x - self.bottom_button.width() // 2,
            SHADOW_PAD + self._height - s(8) - self.bottom_button.height(),
        )

        self.caption = QLabel(label, self)
        self.caption.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.caption.setAlignment(Qt.AlignCenter)
        self.caption.setFont(_ui_font(s(12)))
        self.caption.setStyleSheet(f'color: {CAPTION_COLOR}; background: transparent;')
        self.caption.setGeometry(0, 0, self.width(), self.height())

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(SHADOW_PAD, SHADOW_PAD, self._width, self._height)
        radius = rect.width() / 2
        painter.setBrush(QColor('#24252A'))
        painter.setPen(QPen(QColor(0, 0, 0, 26), 1))
        painter.drawRoundedRect(rect, radius, radius)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor('#2B2C31'), 3))
        painter.drawRoundedRect(rect.adjusted(2, 2, -2, -2), radius - 2, radius - 2)


class DPadWidget(QWidget):
    """Large circular d-pad: four arrow zones around a recessed OK center."""

    activated = pyqtSignal(str)

    KEY_BY_ZONE = {
        'up': 'DPAD_UP',
        'down': 'DPAD_DOWN',
        'left': 'DPAD_LEFT',
        'right': 'DPAD_RIGHT',
        'ok': 'DPAD_CENTER',
    }

    def __init__(self, diameter: int = 164, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._diameter = s(diameter)
        self._inner_diameter = self._diameter * 0.46
        self._zone: str | None = None
        self._hover_zone: str | None = None
        self.setFixedSize(self._diameter + 2 * SHADOW_PAD, self._diameter + 2 * SHADOW_PAD)
        self.setMouseTracking(True)

    def _arrow_polygon(self, zone: str) -> QPolygonF:
        # Account for the rounded stroke before centring the triangle.
        d = float(self._diameter)
        height = d * _ARROW_HEIGHT - 2 * _ARROW_ROUNDING
        half = d * _ARROW_HALF_WIDTH - _ARROW_ROUNDING
        # Put the circumcentre at the hover centre so all three rounded
        # corners have the same clearance: r² = (height - r)² + half².
        radius = (height**2 + half**2) / (2 * height) if height > 0 else 0
        tip = d * _ZONE_CENTER_RADIUS + radius
        base = tip - height
        offsets = {
            'up': (QPointF(0, -tip), QPointF(-half, -base), QPointF(half, -base)),
            'down': (QPointF(0, tip), QPointF(-half, base), QPointF(half, base)),
            'left': (QPointF(-tip, 0), QPointF(-base, -half), QPointF(-base, half)),
            'right': (QPointF(tip, 0), QPointF(base, -half), QPointF(base, half)),
        }
        # Use the same floating-point centre as the disk and hover circles.
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        return QPolygonF([center + offset for offset in offsets[zone]])

    def _arrow_shape(self, zone: str) -> QPainterPath:
        """Filled rounded triangle: the polygon dilated by _ARROW_ROUNDING with rounded corners.

        Built as a stroked outline and filled without a pen — stroking a closed
        polygon with a pen lands a pixel off in the Qt raster engine.
        """
        path = QPainterPath()
        path.addPolygon(self._arrow_polygon(zone))
        path.closeSubpath()
        stroker = QPainterPathStroker()
        stroker.setWidth(2 * _ARROW_ROUNDING)
        stroker.setJoinStyle(Qt.RoundJoin)
        stroker.setCapStyle(Qt.RoundCap)
        return stroker.createStroke(path)

    def _paint_zone_feedback(  # noqa: PLR0913
        self,
        painter: QPainter,
        rect: QRectF,
        pressed_zone: str | None,
        hover_zone: str | None,
    ) -> None:
        """Hover/press circle behind an arrow, in the style of the pill's flat buttons."""
        zone_d = self._diameter * _ZONE_DIAMETER
        zone_radius = self._diameter * _ZONE_CENTER_RADIUS
        zone_offsets = {
            'up': QPointF(0, -zone_radius),
            'down': QPointF(0, zone_radius),
            'left': QPointF(-zone_radius, 0),
            'right': QPointF(zone_radius, 0),
        }
        for zone, offset in zone_offsets.items():
            zone_pressed = zone == pressed_zone
            zone_hovered = zone == hover_zone
            if not (zone_pressed or zone_hovered):
                continue
            zone_center = rect.center() + offset
            zone_rect = QRectF(zone_center.x() - zone_d / 2, zone_center.y() - zone_d / 2, zone_d, zone_d)
            if zone_pressed:
                _paint_body(painter, zone_rect, pressed=True)
                _paint_rim(painter, zone_rect, pressed=True)
            else:
                painter.setBrush(QColor(HOVER_COLOR))
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(zone_rect)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(Qt.NoPen)

    def _paint_inner_well(self, painter: QPainter, inner: QRectF, pressed_ok: bool) -> None:
        """Recessed OK centre: dark well with a light ring along its edge."""
        well = QLinearGradient(inner.topLeft(), inner.bottomRight())
        if pressed_ok:
            well.setColorAt(0.0, QColor(BUTTON_PRESSED_TOP))
            well.setColorAt(1.0, QColor(BUTTON_PRESSED_BOTTOM))
        else:
            hovered = self.isEnabled() and self._hover_zone == 'ok'
            well.setColorAt(0.0, QColor(HOVER_COLOR if hovered else DPAD_WELL_TOP))
            well.setColorAt(1.0, QColor(DPAD_WELL_BOTTOM))
        painter.setBrush(well)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(inner)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(DPAD_RING_COLOR), 3))
        painter.drawEllipse(inner)
        painter.setPen(Qt.NoPen)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        d = float(self._diameter)
        pad = (self.width() - d) / 2
        rect = QRectF(pad, pad, d, d)
        enabled = self.isEnabled()
        pressed_zone = self._zone if enabled else None
        hover_zone = self._hover_zone if enabled else None

        _paint_circle_halo(painter, rect, pressed=False, enabled=enabled)

        body = QLinearGradient(rect.topLeft(), rect.bottomRight())
        body.setColorAt(0.0, QColor('#2A2B31'))
        body.setColorAt(0.70, QColor(DPAD_DISK_BOTTOM))
        body.setColorAt(1.0, QColor(DPAD_DISK_BOTTOM))
        painter.setBrush(body)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(rect)
        _paint_rim(painter, rect, pressed=False)
        self._paint_zone_feedback(painter, rect, pressed_zone, hover_zone)

        inner = QRectF(
            rect.center().x() - self._inner_diameter / 2,
            rect.center().y() - self._inner_diameter / 2,
            self._inner_diameter,
            self._inner_diameter,
        )
        self._paint_inner_well(painter, inner, pressed_zone == 'ok')

        for zone in ('up', 'down', 'left', 'right'):
            color = QColor(TEXT_BRIGHT_COLOR if zone == pressed_zone else ICON_COLOR)
            if not enabled:
                color = QColor('#484950')
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            shape = self._arrow_shape(zone)
            painter.drawPath(shape)
            painter.drawPolygon(self._arrow_polygon(zone))

        ok_color = QColor(TEXT_BRIGHT_COLOR if pressed_zone == 'ok' else CAPTION_COLOR)
        if not enabled:
            ok_color.setAlpha(60)
        ok_font = _ui_font(s(12))
        painter.setFont(ok_font)
        painter.setPen(QPen(ok_color, 1))
        painter.drawText(inner, Qt.AlignCenter, 'OK')

    def _zone_at(self, pos: QPoint) -> str | None:
        offset = _circle_offset(self, pos)
        dx, dy = offset.x(), offset.y()
        distance = math.hypot(dx, dy)
        if distance > self._diameter / 2:
            return None
        if distance <= self._inner_diameter / 2 + s(6):
            return 'ok'
        angle = math.degrees(math.atan2(-dy, dx))
        sector = _SECTOR_DEGREES
        if sector <= angle < 3 * sector:
            return 'up'
        if -sector <= angle < sector:
            return 'right'
        if -3 * sector <= angle < -sector:
            return 'down'
        return 'left'

    def _set_hover_zone(self, zone: str | None) -> None:
        if not self.isEnabled():
            zone = None
        if zone != self._hover_zone:
            self._hover_zone = zone
            self.setCursor(Qt.PointingHandCursor if zone else Qt.ArrowCursor)
            self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._set_hover_zone(self._zone_at(self.mapFromGlobal(QCursor.pos())))
        super().enterEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        zone = self._zone_at(event.pos())
        if zone and self.isEnabled():
            self._zone = zone
            self.activated.emit(self.KEY_BY_ZONE[zone])
            self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        zone = self._zone_at(event.pos())
        if self._zone:
            self._zone = zone
            self.update()
        self._set_hover_zone(zone)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        self._zone = None
        self._set_hover_zone(self._zone_at(event.pos()))
        self.update()
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._set_hover_zone(None)
        super().leaveEvent(event)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            if not self.isEnabled():
                self._zone = None
            self._set_hover_zone(self._zone_at(self.mapFromGlobal(QCursor.pos())) if self.underMouse() else None)
            self.update()


class DigitPad(QWidget):
    """Overlay panel with channel number buttons."""

    digit = pyqtSignal(str)
    closed = pyqtSignal()

    def __init__(self, width: int = 292, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        button_size = 45
        cell = s(button_size) + 2 * s(16)  # lighter halo inside the panel: smaller shadow pad
        margin = s(12)
        spacing = s(10)
        panel_width = 3 * cell + 2 * spacing + 2 * margin
        panel_height = 4 * cell + 3 * spacing + 2 * margin
        self.setFixedSize(panel_width + 2 * SHADOW_PAD, panel_height + 2 * SHADOW_PAD)

        layout = QGridLayout(self)
        layout.setContentsMargins(SHADOW_PAD + margin, SHADOW_PAD + margin, SHADOW_PAD + margin, SHADOW_PAD + margin)
        layout.setSpacing(spacing)

        for number in range(1, 10):
            button = NeuCircleButton(button_size, text=str(number), parent=self, pad=16)
            button.clicked.connect(lambda _checked=False, n=str(number): self.digit.emit(n))
            layout.addWidget(button, (number - 1) // 3, (number - 1) % 3)

        zero_button = NeuCircleButton(button_size, text='0', parent=self, pad=16)
        zero_button.clicked.connect(lambda _checked=False: self.digit.emit('0'))
        layout.addWidget(zero_button, 3, 1)

        close_button = NeuCircleButton(button_size, icon='close', kind='ghost', parent=self, pad=16)
        close_button.clicked.connect(self.closed.emit)
        layout.addWidget(close_button, 3, 0)

        done_button = NeuCircleButton(button_size, icon='check', parent=self, pad=16)
        done_button.clicked.connect(self.closed.emit)
        layout.addWidget(done_button, 3, 2)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(
            SHADOW_PAD,
            SHADOW_PAD,
            self.width() - 2 * SHADOW_PAD,
            self.height() - 2 * SHADOW_PAD,
        )
        paint_panel_shadow(painter, rect, s(26))
        panel = QLinearGradient(rect.topLeft(), rect.bottomRight())
        panel.setColorAt(0, QColor(CARD_TOP))
        panel.setColorAt(1, QColor('#202126'))
        painter.setBrush(panel)
        painter.setPen(QPen(QColor(255, 255, 255, 14), 1))
        painter.drawRoundedRect(rect, s(26), s(26))
