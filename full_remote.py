import math
from dataclasses import dataclass
from typing import Literal, override

from PyQt5.QtCore import QEvent, QMargins, QPointF, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen
from PyQt5.QtWidgets import QFrame, QScrollArea, QWidget

from icons import draw_icon
from remote_control import RemoteControl
from remote_geometry import MIN_UNSCROLLED_HEIGHT, row_height
from ui_widgets import FONT_FAMILIES, RemoteButton


@dataclass(frozen=True)
class ButtonSpec:
    kind: Literal['key', 'app', 'disabled']
    value: str
    label: str
    icon: str | None
    hint: str
    style: str = 'normal'


def _key(value: str, hint: str, icon: str | None = None, label: str = '', style: str = 'normal') -> ButtonSpec:
    return ButtonSpec('key', value, label, icon, hint, style)


def _digit(value: str) -> ButtonSpec:
    return _key(value, value, label=value)


ROWS = (
    (
        _key(RemoteControl.POWER, 'Power', 'power', style='power'),
        None,
        _key(RemoteControl.VOLUME_MUTE, 'Mute', 'mute', style='mute'),
    ),
    (_digit(RemoteControl.DIGIT_1), _digit(RemoteControl.DIGIT_2), _digit(RemoteControl.DIGIT_3)),
    (_digit(RemoteControl.DIGIT_4), _digit(RemoteControl.DIGIT_5), _digit(RemoteControl.DIGIT_6)),
    (_digit(RemoteControl.DIGIT_7), _digit(RemoteControl.DIGIT_8), _digit(RemoteControl.DIGIT_9)),
    (
        _key(RemoteControl.INFO, 'Info', 'info'),
        _digit(RemoteControl.DIGIT_0),
        _key(RemoteControl.LAST_CHANNEL, 'Last channel', 'last-channel'),
    ),
    (),
    (
        _key(RemoteControl.MENU, 'Menu', 'menu'),
        _key(RemoteControl.DPAD_UP, 'Up', 'chevron-up', style='focus'),
        _key(RemoteControl.BACK, 'Back', 'back'),
    ),
    (
        _key(RemoteControl.DPAD_LEFT, 'Left', 'chevron-left', style='focus'),
        _key(RemoteControl.DPAD_CENTER, 'OK', label='OK', style='focus'),
        _key(RemoteControl.DPAD_RIGHT, 'Right', 'chevron-right', style='focus'),
    ),
    (
        _key(RemoteControl.TV_TELETEXT, 'Teletext', label='TEXT'),
        _key(RemoteControl.DPAD_DOWN, 'Down', 'chevron-down', style='focus'),
        _key(RemoteControl.BOOKMARK, 'Favorite', 'favorite'),
    ),
    (
        _key(RemoteControl.VOLUME_UP, 'Volume up', label='VOL +', style='focus'),
        _key(RemoteControl.TV_INPUT, 'Input', 'input'),
        _key(RemoteControl.CHANNEL_UP, 'Channel up', label='CH +', style='focus'),
    ),
    (
        _key(RemoteControl.VOLUME_DOWN, 'Volume down', label='VOL −', style='focus'),
        _key(RemoteControl.GUIDE, 'Program guide', label='EPG'),
        _key(RemoteControl.CHANNEL_DOWN, 'Channel down', label='CH −', style='focus'),
    ),
    (
        _key(RemoteControl.PROG_RED, 'Red', style='red'),
        _key(RemoteControl.PROG_GREEN, 'Green', style='green'),
        _key(RemoteControl.PROG_YELLOW, 'Yellow', style='yellow'),
        _key(RemoteControl.PROG_BLUE, 'Blue', style='blue'),
    ),
    (
        _key(RemoteControl.MEDIA_PLAY_PAUSE, 'Play / pause', 'play-pause'),
        _key(RemoteControl.MEDIA_REWIND, 'Rewind', 'rewind'),
        _key(RemoteControl.MEDIA_FAST_FORWARD, 'Fast forward', 'fast-forward'),
        _key(RemoteControl.MEDIA_RECORD, 'Record', 'record', label='REC'),
    ),
    (
        _key(RemoteControl.MEDIA_STOP, 'Stop', 'stop'),
        _key(RemoteControl.MEDIA_PREVIOUS, 'Previous track', 'previous'),
        _key(RemoteControl.MEDIA_NEXT, 'Next track', 'next'),
        _key(RemoteControl.TV_RADIO_SERVICE, 'TV / radio', label='TV/RAD'),
    ),
    (
        ButtonSpec('disabled', 'SUBPAGE', 'SUBPAGE', None, 'Subpage'),
        _key(RemoteControl.CAPTIONS, 'Captions', 'captions'),
        ButtonSpec('disabled', 'REVEAL', 'REVEAL', None, 'Reveal'),
        _key(RemoteControl.MEDIA_AUDIO_TRACK, 'Audio track', 'audio-track'),
    ),
    (
        ButtonSpec('app', 'https://www.netflix.com/title', 'Netflix', None, 'Open Netflix'),
        ButtonSpec('app', 'https://www.disneyplus.com', 'Disney+', None, 'Open Disney+'),
        ButtonSpec('app', 'https://www.youtube.com', 'YouTube', None, 'Open YouTube'),
        _key(RemoteControl.HOME, 'Home', 'home'),
    ),
)

_PROGRAM_COLORS = {'red': '#C13E35', 'green': '#1C8752', 'yellow': '#D3AB17', 'blue': '#2575AC'}
_ICON_COLORS = {'power': '#FF7767', 'mute': '#61DDA0'}
_SMALL_ICONS = {'back', 'last-channel', 'favorite', 'menu', 'home', 'info'}
_FOREGROUND = '#DCE1EA'
_PRESSED_BRIGHTNESS = 0.77
KEY_SHADOW_MARGINS = QMargins(3, 1, 3, 6)  # 3 px spread, 2 px lower shadow, 1 px press.
_ROW_GAP = 5
_COLUMN_GAP = 8


def _gradient(rect: QRectF, degrees: int) -> QLinearGradient:
    # CSS angles start at twelve o'clock. Project the box onto that axis.
    angle = math.radians(degrees)
    dx, dy = math.sin(angle), -math.cos(angle)
    length = abs(dx) * rect.width() + abs(dy) * rect.height()
    half = QPointF(dx, dy) * (length / 2)
    return QLinearGradient(rect.center() - half, rect.center() + half)


def _color(rgb: str, brightness: float, *, white: int = 0, black: int = 0) -> QColor:
    # Composite the program keys' translucent gradient stops before applying brightness.
    channels = QColor(rgb).getRgb()[:3]
    opacity = (255 - white - black) / 255
    return QColor(*(min(255, round((c * opacity + white) * brightness)) for c in channels))


def _icon_size(icon: str, height: float) -> float:
    if icon in _ICON_COLORS:
        return max(17, min(height * 0.72, 21))
    if icon.startswith('chevron-'):
        return 16
    if icon in _SMALL_ICONS:
        return 17
    return max(16, min(height * 0.68, 20))


class FullButton(RemoteButton):
    def __init__(self, spec: ButtonSpec, parent: QWidget):
        super().__init__(parent)
        self.spec = spec
        self.setText(spec.label)
        self.setAccessibleName(spec.hint)
        self.setToolTip('Unavailable on this remote' if spec.kind == 'disabled' else spec.hint)
        self.setEnabled(spec.kind != 'disabled')
        self.setCursor(Qt.PointingHandCursor if self.isEnabled() else Qt.ArrowCursor)
        self.setAttribute(Qt.WA_Hover)
        self.pressed.connect(self._update_shadow)
        self.released.connect(self._update_shadow)
        font = QFont()
        font.setFamilies(FONT_FAMILIES)
        font.setPixelSize(12 if spec.label.isdigit() else 11)
        if spec.kind == 'app' or spec.label.isdigit():
            font.setWeight(QFont.DemiBold)
        self.setFont(font)

    @override
    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.EnabledChange:
            self.setCursor(Qt.PointingHandCursor if self.isEnabled() else Qt.ArrowCursor)

    def _update_shadow(self) -> None:
        self.parentWidget().update(self.geometry().marginsAdded(KEY_SHADOW_MARGINS))

    def paint_shadow(self, painter: QPainter) -> None:
        """Paint into the panel's gaps without enlarging the button's hit area."""
        rect = QRectF(self.geometry()).translated(0, int(self.isDown()))
        radius = rect.height() / 2
        painter.setPen(Qt.NoPen)
        if self.spec.style in _PROGRAM_COLORS:
            painter.setBrush(QColor(0, 0, 0, 14))
            painter.drawRoundedRect(rect.translated(0, 1), radius, radius)
        else:
            for spread, alpha in enumerate((38, 17, 10, 5)):
                shadow = rect.adjusted(-spread, 2 - spread, spread, 2 + spread)
                painter.setBrush(QColor(19, 20, 26, alpha))
                painter.drawRoundedRect(shadow, radius + spread, radius + spread)
        if self.isDown():
            # The translated bottom edge lies one pixel outside the button.
            painter.setClipRect(QRectF(rect.x(), rect.bottom() - 1, rect.width(), 1))
            self._draw_body(painter, rect, _PRESSED_BRIGHTNESS)
            painter.setClipping(False)

    def _draw_body(self, painter: QPainter, rect: QRectF, brightness: float) -> None:
        style = self.spec.style
        radius = rect.height() / 2
        program = _PROGRAM_COLORS.get(style)
        if program:
            gradient = _gradient(rect, 175)
            gradient.setColorAt(0, _color(program, brightness, white=17))
            gradient.setColorAt(0.5, _color(program, brightness))
            gradient.setColorAt(1, _color(program, brightness, black=34))
        else:
            top, bottom = ('#404149', '#34353D') if style == 'focus' else ('#313239', '#28292F')
            gradient = _gradient(rect, 160)
            gradient.setColorAt(0, _color(top, brightness))
            gradient.setColorAt(1, _color(bottom, brightness))
        painter.setBrush(gradient)
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(rect, radius, radius)
        rim = QLinearGradient(rect.topLeft(), rect.bottomLeft())
        rim.setColorAt(0, QColor(255, 255, 255, round((8 if program else 18) * brightness)))
        rim.setColorAt(0.5, Qt.transparent)
        rim.setColorAt(1, Qt.transparent if program else QColor(15, 16, 20, 61))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(rim, 1))
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5, radius - 0.5)

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect())
        if self.isEnabled():
            if self.isDown():
                rect.translate(0, 1)
            brightness = _PRESSED_BRIGHTNESS if self.isDown() else (1.24 if self.underMouse() else 1.0)
            self._draw_body(painter, rect, brightness)
            foreground = _color(_ICON_COLORS.get(self.spec.style, _FOREGROUND), brightness)
            dot = _color('#FD7565', brightness)
        else:
            offline = not self.parentWidget().isEnabled()
            if self.spec.style in _PROGRAM_COLORS:
                painter.setOpacity(0.42)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor('#292A2F' if offline else '#26272D'))
            radius = rect.height() / 2
            painter.drawRoundedRect(rect, radius, radius)
            foreground = QColor('#63656F' if offline else '#686972')
            dot = QColor('#774941')
        self._draw_content(painter, rect, foreground, dot)

    def _draw_content(self, painter: QPainter, rect: QRectF, foreground: QColor, dot: QColor) -> None:
        icon = self.spec.icon
        if icon == 'record':
            left = (rect.width() - self.fontMetrics().horizontalAdvance(self.text()) - 13) / 2
            draw_icon(painter, icon, QRectF(left, rect.center().y() - 4.5, 9, 9), dot)
            rect.adjust(13, 0, 0, 0)
        elif icon:
            size = _icon_size(icon, rect.height())
            target = QRectF(0, 0, size, size)
            target.moveCenter(rect.center())
            draw_icon(painter, icon, target, foreground)
        if self.text():
            painter.setPen(foreground)
            painter.drawText(rect, Qt.AlignCenter, self.text())


class FullRemote(QWidget):
    key_pressed = pyqtSignal(str)
    app_requested = pyqtSignal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.buttons: dict[tuple[int, int], FullButton] = {}
        for r, row in enumerate(ROWS, 1):
            for c, spec in enumerate(row, 1):
                if spec is None:
                    continue
                button = FullButton(spec, self)
                self.buttons[r, c] = button
                if spec.kind != 'disabled':
                    signal = self.app_requested if spec.kind == 'app' else self.key_pressed
                    button.clicked.connect(lambda checked, emit=signal.emit, value=spec.value: emit(value))
        self.set_row_height(32)

    def set_row_height(self, height: int) -> None:
        self._row_height = height
        margins = self.contentsMargins()
        self.setFixedHeight(len(ROWS) * (height + _ROW_GAP) - _ROW_GAP + margins.top() + margins.bottom())
        self._layout_buttons()

    @override
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_buttons()

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        area = event.rect()
        for button in self.buttons.values():
            if button.isEnabled() and area.intersects(button.geometry().marginsAdded(KEY_SHADOW_MARGINS)):
                button.paint_shadow(painter)

    def _layout_buttons(self) -> None:
        grid = self.contentsRect()
        for r, row in enumerate(ROWS, 1):
            if not row:
                continue
            width, extra = divmod(grid.width() - _COLUMN_GAP * (len(row) - 1), len(row))
            x = grid.left()
            y = grid.top() + (r - 1) * (self._row_height + _ROW_GAP)
            for c, spec in enumerate(row, 1):
                cell_width = width + (c <= extra)
                if spec is not None:
                    self.buttons[r, c].setGeometry(x, y, cell_width, self._row_height)
                x += cell_width + _COLUMN_GAP


class RemoteViewport(QScrollArea):
    def __init__(self, panel: QWidget):
        super().__init__()
        self.setFocusPolicy(Qt.ClickFocus)  # Keep Tab on the buttons, including at the grid boundary.
        self.setFrameShape(QFrame.NoFrame)
        self.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.verticalScrollBar().setStyleSheet("""
            QScrollBar:vertical { width: 8px; background: #202126; border-radius: 4px; }
            QScrollBar::handle:vertical { background: #555762; min-height: 24px; border-radius: 4px; }
            QScrollBar::handle:vertical:hover { background: #737681; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
        """)
        self.setWidget(panel)
        self.viewport().setAutoFillBackground(False)
        panel.setAutoFillBackground(False)

    def _focus_button(self) -> RemoteButton | None:
        button = self.window().focusWidget()
        if isinstance(button, RemoteButton) and self.isAncestorOf(button):
            return button
        return None

    @override
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        button = self._focus_button()
        if button is not None and button.visibleRegion().boundingRect() != button.rect():
            self.ensureWidgetVisible(button)

    @override
    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        button = self._focus_button()
        if button is not None and not button.visibleRegion().intersects(button.focus_rect()):
            self.setFocus()

    def fit_height(self, window_height: int) -> None:
        scroll = window_height < MIN_UNSCROLLED_HEIGHT
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOn if scroll else Qt.ScrollBarAlwaysOff)


class FullViewport(RemoteViewport):
    def __init__(self, panel: FullRemote):
        super().__init__(panel)
        self.panel = panel

    def fit_height(self, window_height: int) -> None:
        self.panel.set_row_height(row_height(window_height))
        super().fit_height(window_height)
