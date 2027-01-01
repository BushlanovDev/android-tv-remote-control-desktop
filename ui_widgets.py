"""Custom-painted neumorphic widgets for the remote control UI.

Everything is drawn with QPainter instead of QSS, so the appearance is
identical on Windows, Linux and macOS and does not depend on system
themes, fonts or emoji glyphs.
"""

import math
import random
from functools import cache, lru_cache
from typing import override

from PyQt5.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import (
    QBrush,
    QColor,
    QCursor,
    QFont,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
    QTransform,
)
from PyQt5.QtWidgets import (
    QAbstractButton,
    QGridLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from icons import draw_icon

CARD_TOP = '#2D2E34'
CARD_BOTTOM = '#18181B'
BUTTON_TOP = '#2D2E34'
BUTTON_BOTTOM = '#222328'
BUTTON_PRESSED_TOP = '#1A1B20'
BUTTON_PRESSED_BOTTOM = '#25262B'
HOVER_COLOR = '#323339'
HOVER_FOREGROUND = '#E5E8F1'
HEADER_HOVER = '#383941'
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
DPAD_WELL_TOP = '#25252B'
DPAD_WELL_BOTTOM = '#1A1A1F'
DPAD_RING_COLOR = '#313238'
CAPTION_COLOR = '#BCCBDD'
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


@cache
def _dither_tile() -> QBrush:
    """Fixed monochrome noise, one 8-bit step wide in a 16-bit channel."""
    size = 64
    tile = QImage(size, size, QImage.Format_RGBX64)
    for i, value in enumerate(random.Random(0).randbytes(size * size)):
        tile.setPixelColor(i % size, i // size, QColor.fromRgba64(value, value, value, 65535))
    return QBrush(tile)


@lru_cache(maxsize=16)
def _gradient_image(width: int, height: int, stops: tuple[tuple[float, str], ...]) -> QImage:
    # Keep fractional shades until the final conversion to the screen's 8-bit channels.
    image = QImage(width, height, QImage.Format_RGBX64)
    gradient = QLinearGradient(0, 0, width, height)
    for position, color in stops:
        # Offset by half a step so the additive dither preserves the mean brightness.
        channels = (max(0, channel - 0.5 / 255) for channel in QColor(color).getRgbF()[:3])
        gradient.setColorAt(position, QColor.fromRgbF(*channels))
    painter = QPainter(image)
    painter.fillRect(image.rect(), gradient)
    painter.setCompositionMode(QPainter.CompositionMode_Plus)
    painter.fillRect(image.rect(), _dither_tile())
    painter.end()
    return image.convertToFormat(QImage.Format_RGB32)


def surface_gradient(painter: QPainter, rect: QRectF, *stops: tuple[float, str]) -> QBrush:
    """Anchor a dithered diagonal gradient to the surface at the display's pixel density."""
    scale = painter.device().devicePixelRatioF()
    image = _gradient_image(math.ceil(rect.width() * scale), math.ceil(rect.height() * scale), stops)
    brush = QBrush(image)
    brush.setTransform(QTransform.fromTranslate(rect.x(), rect.y()).scale(1 / scale, 1 / scale))
    return brush


def popup_background(painter: QPainter, rect: QRectF) -> QBrush:
    return surface_gradient(painter, rect, (0, CARD_TOP), (1, '#202126'))


def _paint_circle_halo(painter: QPainter, rect: QRectF, pressed: bool, enabled: bool) -> None:
    """Pair a cool upper highlight with a soft lower shadow inside the widget padding."""
    if pressed:
        return
    radius = rect.width() / 2
    spread = min(rect.left(), rect.top(), radius * 0.8)
    offset = spread * 0.28
    inner = radius - math.sqrt(2) * offset
    outer = radius + spread - offset
    painter.setPen(Qt.NoPen)
    for delta, color in ((-offset, QColor(157, 162, 187, 14)), (offset, QColor(0, 0, 0, 45))):
        opacity = color.alphaF() if enabled else color.alphaF() / 2
        center = rect.center() + QPointF(delta, delta)
        gradient = QRadialGradient(center, outer)
        # Start at the nearest point on the rim and taper smoothly to transparent.
        steps = 12
        for step in range(steps + 1):
            t = step / steps
            color.setAlphaF(opacity * (1 - t * t) ** 4)
            gradient.setColorAt((inner + t * (outer - inner)) / outer, color)
        painter.setBrush(gradient)
        painter.drawEllipse(center, outer, outer)


def paint_panel_shadow(painter: QPainter, rect: QRectF, radius: float) -> None:
    """Fade the shadow smoothly up to the transparent margin."""
    painter.setPen(Qt.NoPen)
    for i in range(1, SHADOW_PAD - s(4)):
        shadow = rect.adjusted(-i, -i + s(4), i, i + s(4))
        painter.setBrush(QColor(0, 0, 0, max(1, 10 - i // 2)))
        painter.drawRoundedRect(shadow, radius + i, radius + i)


def _paint_body(
    painter: QPainter,
    rect: QRectF,
    pressed: bool,
    hovered: bool = False,
    colors: tuple[str, str] = (BUTTON_TOP, BUTTON_BOTTOM),
) -> None:
    if hovered and not pressed:
        painter.setBrush(QColor(HOVER_COLOR))
    else:
        top, bottom = (BUTTON_PRESSED_TOP, BUTTON_PRESSED_BOTTOM) if pressed else colors
        painter.setBrush(surface_gradient(painter, rect, (0, top), (1, bottom)))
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


def _circle_offset(widget: QWidget, pos: QPoint) -> QPointF:
    """Measure from the painted centre to the centre of the mouse pixel."""
    return QPointF(pos.x() + 0.5 - widget.width() / 2, pos.y() + 0.5 - widget.height() / 2)


class StatusLabel(QLabel):
    def __init__(self, text: str):
        super().__init__()
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setText(text)

    @override
    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)

    def display_text(self) -> str:
        return self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.contentsRect().width())

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(self.contentsRect(), self.alignment() | Qt.TextSingleLine, self.display_text())


class _FocusRing(QWidget):
    """Draw outside the button without enlarging its hit area or its layout cell."""

    def __init__(self, button: 'RemoteButton', *, scroll_into_view: bool) -> None:
        super().__init__(button.window())
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self._button = button
        # A scroll area moves the panel, not the individual buttons.
        widget = button
        while widget is not self.parentWidget():
            if scroll_into_view and isinstance(widget, QScrollArea):
                widget.ensureWidgetVisible(button)
            widget.installEventFilter(self)
            widget = widget.parentWidget()
        self._follow_button()
        self.show()

    def _follow_button(self) -> None:
        offset = self._button.mapTo(self.parentWidget(), QPoint())
        self.setGeometry(self._button.focus_rect().translated(offset).adjusted(-3, -3, 3, 3))

    @override
    def eventFilter(self, watched, event) -> bool:
        if event.type() in (QEvent.Move, QEvent.Resize) and not self.isHidden():
            self._follow_button()
        return False

    @override
    def paintEvent(self, event) -> None:
        visible = self._button.visibleRegion().boundingRect()
        if visible.isEmpty():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        offset = self._button.mapTo(self.parentWidget(), QPoint()) - self.pos()
        painter.setClipRect(visible.translated(offset).adjusted(-3, -3, 3, 3))
        painter.setPen(QPen(QColor(ACCENT_COLOR), 2))
        outline = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        radius = outline.height() / 2
        painter.drawRoundedRect(outline, radius, radius)


class RemoteButton(QAbstractButton):
    _focus_ring: _FocusRing | None = None
    _resume_keyboard_focus = False
    _temporary_focus_reasons = (Qt.ActiveWindowFocusReason, Qt.PopupFocusReason)

    @property
    def _keyboard_focus(self) -> bool:
        return self._focus_ring is not None

    def focus_rect(self) -> QRect:
        return self.rect()

    def _clear_keyboard_focus(self, *, temporary: bool = False) -> None:
        self._resume_keyboard_focus = temporary and self._keyboard_focus
        if self._focus_ring:
            self._focus_ring.hide()
            self._focus_ring.deleteLater()
            self._focus_ring = None

    @override
    def event(self, event) -> bool:
        # Whole-window hiding retains Qt's focus target. Let focusOutEvent
        # remember its keyboard indication just as it does on deactivation.
        hidden_in_window = event.type() == QEvent.Hide and not self.isVisibleTo(self.window())
        if event.type() == QEvent.EnabledChange or hidden_in_window:
            self._clear_keyboard_focus()
        return super().event(event)

    @override
    def focusInEvent(self, event) -> None:
        super().focusInEvent(event)
        # Qt also reports TabFocusReason on automatic transfers from hidden or
        # disabled buttons. Only a keyboard transition sets this window flag.
        keyboard = self.window().testAttribute(Qt.WA_KeyboardFocusChange)
        self.window().setAttribute(Qt.WA_KeyboardFocusChange, False)
        returning = self._resume_keyboard_focus and event.reason() in self._temporary_focus_reasons
        self._resume_keyboard_focus = False
        if returning or (keyboard and event.reason() in (Qt.TabFocusReason, Qt.BacktabFocusReason)):
            self._focus_ring = _FocusRing(self, scroll_into_view=not returning)

    @override
    def focusOutEvent(self, event) -> None:
        self._clear_keyboard_focus(temporary=event.reason() in self._temporary_focus_reasons)
        super().focusOutEvent(event)

    @override
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._clear_keyboard_focus()
        super().mousePressEvent(event)


class NeuCircleButton(RemoteButton):
    """Round neumorphic button with a SVG icon or text label.

    kind='normal' renders the raised body, 'accent' is the same body with a
    colored icon, 'ghost' is a transparent button that only shows a body on
    hover, 'flat' has no body of its own (for embedding in NeuPill).
    """

    def __init__(
        self,
        diameter: int = 47,
        icon: str | None = None,
        kind: str = 'normal',
        parent: QWidget | None = None,
        pad: int | None = None,
    ) -> None:
        super().__init__(parent)
        self._diameter = s(diameter)
        self._icon_name = icon
        self._kind = kind
        self._highlight: str | None = None
        if pad is None:
            pad = 0 if kind == 'flat' else (GHOST_PAD if kind == 'ghost' else SHADOW_PAD)
        else:
            pad = s(pad)
        self.setFixedSize(self._diameter + 2 * pad, self._diameter + 2 * pad)
        self._hovered = False
        self.setMouseTracking(True)
        self.setFont(_ui_font(max(s(11), s(diameter * 0.30))))

    def set_padding(self, padding: int) -> None:
        side = self._diameter + 2 * padding
        self.setFixedSize(side, side)

    def set_action_name(self, action: str) -> None:
        self.setToolTip(action)
        self.setAccessibleName(action)

    def set_icon_name(self, name: str) -> None:
        self._icon_name = name
        self.update()

    def set_highlight(self, color: str | None) -> None:
        self._highlight = color
        self.update()

    @override
    def focus_rect(self) -> QRect:
        pad = (self.width() - self._diameter) // 2
        return QRect(pad, pad, self._diameter, self._diameter)

    @override
    def hitButton(self, pos: QPoint) -> bool:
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
        if self._highlight:
            return QColor(self._highlight)
        if self._kind == 'accent':
            return QColor('#FF906C' if self._hovered and not pressed else ACCENT_COLOR)
        if pressed or self._kind == 'ghost':
            return QColor(TEXT_BRIGHT_COLOR)
        return QColor(HOVER_FOREGROUND if self._hovered else ICON_COLOR)

    def _paint_content(self, painter: QPainter) -> None:
        d = float(self._diameter)
        pad = (self.width() - d) / 2
        rect = QRectF(pad, pad, d, d)
        pressed = self.isDown()
        shift = 1.0 if pressed else 0.0
        color = self._content_color(pressed)
        if text := self.text():
            painter.setPen(QPen(color, 1))
            font = self.font()
            if len(text) > 1:
                font.setWeight(QFont.DemiBold)
            painter.setFont(font)
            painter.drawText(rect.adjusted(0, shift, 0, shift), Qt.AlignCenter, text)
        if self._icon_name:
            size = d * (0.76 if self._kind == 'flat' else 0.52)
            icon_rect = QRectF(0, 0, size, size)
            icon_rect.moveCenter(rect.center() + QPointF(0, shift))
            if self.isEnabled() and (self._highlight or (self._kind == 'accent' and not self._hovered)):
                glow = QRadialGradient(icon_rect.center(), size * 0.65)
                highlight = QColor(color)
                highlight.setAlpha(48)
                glow.setColorAt(0.5, highlight)
                highlight.setAlpha(0)
                glow.setColorAt(1, highlight)
                painter.setBrush(glow)
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(rect)
            draw_icon(painter, self._icon_name, icon_rect, color)

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        d = float(self._diameter)
        pad = (self.width() - d) / 2
        rect = QRectF(pad, pad, d, d)
        pressed = self.isDown()
        hovered = self._hovered and self.isEnabled()

        if self._kind == 'ghost':
            if pressed or hovered:
                painter.setBrush(QColor('#19191E' if pressed else HEADER_HOVER))
                painter.setPen(Qt.NoPen)
                painter.drawEllipse(rect)
        elif self._kind == 'flat':
            if pressed or hovered:
                _paint_body(painter, rect, pressed, hovered)
            if pressed:
                _paint_rim(painter, rect, pressed=True)
        else:
            _paint_circle_halo(painter, rect, pressed=pressed, enabled=self.isEnabled())
            _paint_body(painter, rect, pressed, hovered)
            _paint_rim(painter, rect, pressed)
        self._paint_content(painter)

    @override
    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            self._set_hovered(self.underMouse() and self.hitButton(self.mapFromGlobal(QCursor.pos())))
            self.update()

    @override
    def enterEvent(self, event) -> None:
        self._set_hovered(self.hitButton(self.mapFromGlobal(QCursor.pos())))
        super().enterEvent(event)

    @override
    def mouseMoveEvent(self, event) -> None:
        self._set_hovered(self.hitButton(event.pos()))
        super().mouseMoveEvent(event)

    @override
    def leaveEvent(self, event) -> None:
        self._set_hovered(False)
        super().leaveEvent(event)


class VoiceButton(NeuCircleButton):
    """Keep a single press active while the pointer moves outside the circle."""

    def __init__(self):
        super().__init__(icon='microphone')
        self.set_action_name('Hold to speak')

    @override
    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.LeftButton:
            self._set_hovered(self.hitButton(event.pos()))
            return
        super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.isDown() and not self.hitButton(event.pos()):
            self.setDown(False)
            self.released.emit()
            return
        super().mouseReleaseEvent(event)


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
        # Match the width of the round buttons above, keeping the visible pill intact.
        self.setFixedSize(s(47) + 2 * SHADOW_PAD, self._height + 2 * SHADOW_PAD)

        action = 'Channel' if label == 'CH' else 'Volume'
        self.top_button = NeuCircleButton(38, icon=top_icon, kind='flat', parent=self)
        self.top_button.set_action_name(f'{action} up')
        self.bottom_button = NeuCircleButton(38, icon=bottom_icon, kind='flat', parent=self)
        self.bottom_button.set_action_name(f'{action} down')
        self.caption = QLabel(label, self)
        self.caption.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.caption.setAlignment(Qt.AlignCenter)
        self.caption.setFont(_ui_font(s(12)))
        self.caption.setStyleSheet(f'color: {CAPTION_COLOR}; background: transparent;')
        self.fit_height(self._height, SHADOW_PAD)

    def fit_height(self, height: int, padding: int) -> None:
        self._height = height
        self.setFixedHeight(height + 2 * padding)
        center_x = self.width() // 2
        self.top_button.move(center_x - self.top_button.width() // 2, padding + s(8))
        self.bottom_button.move(
            center_x - self.bottom_button.width() // 2,
            padding + self._height - s(8) - self.bottom_button.height(),
        )

        self.caption.setGeometry(0, 0, self.width(), self.height())

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF((self.width() - self._width) / 2, (self.height() - self._height) / 2, self._width, self._height)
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
        self.setAccessibleName('Directional pad')

    def fit_diameter(self, diameter: int, padding: int) -> None:
        self._diameter = diameter
        self._inner_diameter = diameter * 0.46
        side = diameter + 2 * padding
        self.setFixedSize(side, side)

    def _paint_directions(
        self,
        painter: QPainter,
        rect: QRectF,
        pressed_zone: str | None,
        hover_zone: str | None,
        enabled: bool,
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
            zone_center = rect.center() + offset
            zone_rect = QRectF(0, 0, zone_d, zone_d)
            zone_rect.moveCenter(zone_center)
            if zone_pressed or zone_hovered:
                _paint_body(painter, zone_rect, zone_pressed, zone_hovered)
            if zone_pressed:
                _paint_rim(painter, zone_rect, pressed=True)
            color = QColor(HOVER_FOREGROUND if zone_hovered else ICON_COLOR)
            if zone_pressed:
                color = QColor(TEXT_BRIGHT_COLOR)
            if not enabled:
                color = QColor('#484950')
            size = self._diameter * 0.14
            icon_rect = QRectF(0, 0, size, size)
            icon_rect.moveCenter(zone_center)
            draw_icon(painter, f'chevron-{zone}', icon_rect, color)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(Qt.NoPen)

    def _paint_inner_well(self, painter: QPainter, inner: QRectF, pressed_ok: bool) -> None:
        """Recessed OK centre: dark well with a light ring along its edge."""
        hovered = self.isEnabled() and self._hover_zone == 'ok'
        _paint_body(painter, inner, pressed_ok, hovered, (DPAD_WELL_TOP, DPAD_WELL_BOTTOM))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(DPAD_RING_COLOR), 3))
        painter.drawEllipse(inner)
        painter.setPen(Qt.NoPen)

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        d = float(self._diameter)
        pad = (self.width() - d) / 2
        rect = QRectF(pad, pad, d, d)
        enabled = self.isEnabled()
        pressed_zone = self._zone if enabled else None
        hover_zone = self._hover_zone if enabled else None

        _paint_circle_halo(painter, rect, pressed=False, enabled=enabled)

        painter.setBrush(surface_gradient(painter, rect, (0, '#2D2D34'), (0.64, DPAD_DISK_BOTTOM)))
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(rect)
        _paint_rim(painter, rect, pressed=False)
        self._paint_directions(painter, rect, pressed_zone, hover_zone, enabled)

        inner = QRectF(
            rect.center().x() - self._inner_diameter / 2,
            rect.center().y() - self._inner_diameter / 2,
            self._inner_diameter,
            self._inner_diameter,
        )
        self._paint_inner_well(painter, inner, pressed_zone == 'ok')

        ok_color = QColor(HOVER_FOREGROUND if hover_zone == 'ok' else CAPTION_COLOR)
        if pressed_zone == 'ok':
            ok_color = QColor(TEXT_BRIGHT_COLOR)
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
            self.setToolTip('OK' if zone == 'ok' else (zone or '').capitalize())
            self.setCursor(Qt.PointingHandCursor if zone else Qt.ArrowCursor)
            self.update()

    @override
    def enterEvent(self, event) -> None:
        self._set_hover_zone(self._zone_at(self.mapFromGlobal(QCursor.pos())))
        super().enterEvent(event)

    @override
    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        zone = self._zone_at(event.pos())
        if zone and self.isEnabled():
            self._zone = zone
            self.activated.emit(self.KEY_BY_ZONE[zone])
            self.update()
        super().mousePressEvent(event)

    @override
    def mouseMoveEvent(self, event) -> None:
        zone = self._zone_at(event.pos())
        if self._zone:
            self._zone = zone
            self.update()
        self._set_hover_zone(zone)
        super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            event.ignore()
            return
        self._zone = None
        self._set_hover_zone(self._zone_at(event.pos()))
        self.update()
        super().mouseReleaseEvent(event)

    @override
    def leaveEvent(self, event) -> None:
        self._set_hover_zone(None)
        super().leaveEvent(event)

    @override
    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            if not self.isEnabled():
                self._zone = None
            self._set_hover_zone(self._zone_at(self.mapFromGlobal(QCursor.pos())) if self.underMouse() else None)
            self.update()


class DigitPad(QWidget):
    """Overlay panel with channel number buttons."""

    digit = pyqtSignal(str)
    confirmed = pyqtSignal()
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

        self._natural_height = self.height()
        layout = QGridLayout(self)
        layout.setContentsMargins(SHADOW_PAD + margin, SHADOW_PAD + margin, SHADOW_PAD + margin, SHADOW_PAD + margin)
        layout.setSpacing(spacing)

        for number in range(1, 10):
            button = NeuCircleButton(button_size, parent=self, pad=16)
            button.set_action_name(str(number))
            button.setText(str(number))
            button.clicked.connect(lambda _checked=False, n=str(number): self.digit.emit(n))
            layout.addWidget(button, (number - 1) // 3, (number - 1) % 3, Qt.AlignCenter)

        zero_button = NeuCircleButton(button_size, parent=self, pad=16)
        zero_button.set_action_name('0')
        zero_button.setText('0')
        zero_button.clicked.connect(lambda _checked=False: self.digit.emit('0'))
        layout.addWidget(zero_button, 3, 1, Qt.AlignCenter)

        close_button = NeuCircleButton(button_size, icon='close', parent=self, pad=16)
        close_button.set_action_name('Close number pad')
        close_button.clicked.connect(self.closed.emit)
        layout.addWidget(close_button, 3, 0, Qt.AlignCenter)

        done_button = NeuCircleButton(button_size, icon='check', parent=self, pad=16)
        done_button.set_action_name('OK')
        done_button.clicked.connect(self.confirmed.emit)
        layout.addWidget(done_button, 3, 2, Qt.AlignCenter)

    def fit_height(self, available: int) -> None:
        # Keep the digit faces and column centres fixed while tightening the four rows.
        height = min(self._natural_height, available)
        padding = max(4, s(16) - (self._natural_height - height + 7) // 8)
        for button in self.findChildren(NeuCircleButton):
            button.set_padding(padding)
        self.layout().setVerticalSpacing(min(s(10), (height - 2 * SHADOW_PAD - 4 * (s(45) + 2 * padding) - 20) // 3))
        margin = SHADOW_PAD + s(12)
        vertical = margin - int(height < self._natural_height)
        self.layout().setContentsMargins(margin, vertical, margin, vertical)
        self.setFixedHeight(height)

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(
            SHADOW_PAD,
            SHADOW_PAD,
            self.width() - 2 * SHADOW_PAD,
            self.height() - 2 * SHADOW_PAD,
        )
        paint_panel_shadow(painter, rect, s(26))
        painter.setBrush(popup_background(painter, rect))
        painter.setPen(QPen(QColor(255, 255, 255, 14), 1))
        painter.drawRoundedRect(rect, s(26), s(26))
