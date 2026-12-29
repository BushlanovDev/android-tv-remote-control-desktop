import logging
from collections.abc import Callable
from pathlib import Path
from typing import override

from PyQt5 import sip
from PyQt5.QtCore import QMetaObject, QPoint, QRect, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QPainter, QScreen
from PyQt5.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

import autostart
from full_remote import RemoteViewport
from preferences import (
    read_auto_connect,
    read_full_remote_on_startup,
    read_start_in_tray,
    write_auto_connect,
    write_full_remote_on_startup,
    write_start_in_tray,
)
from remote_geometry import window_rect
from ui_widgets import (
    ACCENT_COLOR,
    BUTTON_BOTTOM,
    BUTTON_TOP,
    SHADOW_PAD,
    TEXT_COLOR,
    TEXT_DIM_COLOR,
    NeuCircleButton,
    RemoteButton,
    _ui_font,
    paint_panel_shadow,
    popup_background,
    s,
    surface_gradient,
)

logger = logging.getLogger(__name__)
_HINT = 'Launch the app when I sign in.'
_TRAY_HINT = 'Hide the remote on startup.'
_AUTO_HINT = 'Connect on startup and retry after 20 seconds if needed.'
_FULL_HINT = 'Show the number pad and extra controls by default.'
_CONFLICT = 'Another startup entry exists. Check your login items.'
_READ_ERROR = 'Could not read startup settings. Reopen Settings to retry.'
_WRITE_ERROR = 'Could not update startup settings. Try again.'


def _label(text: str, size: int, color: str = TEXT_COLOR) -> QLabel:
    label = QLabel(text)
    label.setFont(_ui_font(size))
    label.setStyleSheet(f'color: {color}; background: transparent;')
    label.setAttribute(Qt.WA_TransparentForMouseEvents)
    label.setWordWrap(True)
    return label


class SettingsToggle(RemoteButton):
    def __init__(self, title: str, hint: str) -> None:
        super().__init__()
        self.setCheckable(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(title)
        self.default_hint = hint
        self.hint = _label(hint, s(13), TEXT_DIM_COLOR)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 68, 14)
        layout.setSpacing(4)
        layout.addWidget(_label(self.accessibleName(), s(16)))
        layout.addWidget(self.hint)

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        panel = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QColor(255, 255, 255, 12))
        painter.setBrush(surface_gradient(painter, panel, (0, BUTTON_TOP), (1, BUTTON_BOTTOM)))
        painter.drawRoundedRect(panel, 17, 17)

        if not self.isEnabled():
            painter.setOpacity(0.45)
        track = QRectF(self.width() - 57, self.height() / 2 - 12, 43, 24)
        painter.setPen(QColor('#44454E'))
        painter.setBrush(QColor(ACCENT_COLOR if self.isChecked() else '#16171C'))
        painter.drawRoundedRect(track, 12, 12)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(TEXT_COLOR))
        painter.drawEllipse(QRectF(track.x() + (23 if self.isChecked() else 4), track.y() + 4, 16, 16))


class SettingsDialog(QDialog):
    auto_connect_changed = pyqtSignal(bool)

    def __init__(self, settings_path: Path) -> None:
        super().__init__(None, Qt.FramelessWindowHint)
        self._settings_path = settings_path
        self.setWindowTitle('Settings')
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_QuitOnClose, False)
        self._drag_offset: QPoint | None = None
        self._screen_connection: QMetaObject.Connection | None = None
        self._watched_screen: QScreen | None = None
        self.setFixedWidth(305 + 2 * SHADOW_PAD)

        self.close_button = NeuCircleButton(38, icon='close', kind='ghost', pad=0)
        self.close_button.set_action_name('Close settings')
        self.close_button.setFocusPolicy(Qt.StrongFocus)
        self.close_button.clicked.connect(self.reject)
        self.toggle = SettingsToggle('Start at login', _HINT)
        self.toggle.clicked.connect(self._apply)
        self.hint = self.toggle.hint
        self.tray_toggle = SettingsToggle('Start in tray', _TRAY_HINT)
        self.tray_toggle.clicked.connect(lambda enabled: self._save(self.tray_toggle, write_start_in_tray, enabled))
        self.auto_toggle = SettingsToggle('Auto connect', _AUTO_HINT)
        self.auto_toggle.clicked.connect(self._apply_auto_connect)
        self.full_toggle = SettingsToggle('Full remote on startup', _FULL_HINT)
        self.full_toggle.clicked.connect(
            lambda enabled: self._save(self.full_toggle, write_full_remote_on_startup, enabled)
        )

        header = QHBoxLayout()
        header.addWidget(_label(self.windowTitle(), s(16)))
        header.addWidget(self.close_button)
        # Reserve space in the right margin for the scrollbar so hints never rewrap.
        header.setContentsMargins(8, 0, 12, 0)
        self.rows = QWidget()
        self.rows.setFixedWidth(self.width() - 2 * (SHADOW_PAD + 16))
        rows = QVBoxLayout(self.rows)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(12)
        for toggle in (self.toggle, self.tray_toggle, self.auto_toggle, self.full_toggle):
            rows.addWidget(toggle)
        self.view = RemoteViewport(self.rows)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SHADOW_PAD + 16, SHADOW_PAD + 18, SHADOW_PAD + 4, SHADOW_PAD + 21)
        layout.setSpacing(12)
        layout.addLayout(header)
        layout.addWidget(self.view, 1)
        self.setTabOrder(self.toggle, self.tray_toggle)
        self.setTabOrder(self.tray_toggle, self.auto_toggle)
        self.setTabOrder(self.auto_toggle, self.full_toggle)
        self.setTabOrder(self.full_toggle, self.close_button)

    def present(self) -> None:
        self._refresh()
        self._load(self.tray_toggle, read_start_in_tray)
        self._load(self.auto_toggle, read_auto_connect)
        self._load(self.full_toggle, read_full_remote_on_startup)
        screen = QApplication.screenAt(self.geometry().center()) if self.testAttribute(Qt.WA_WState_Created) else None
        area = (screen or QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()).availableGeometry()
        self._fit_area(area, center=screen is None)
        self.showNormal()
        self.raise_()
        self.activateWindow()

    @override
    def showEvent(self, event) -> None:
        super().showEvent(event)
        handle = self.windowHandle()
        if self._screen_connection is None:
            self._screen_connection = handle.screenChanged.connect(self._watch_screen)
        self._watch_screen(handle.screen())

    @override
    def hideEvent(self, event) -> None:
        if self._screen_connection is not None:
            self.disconnect(self._screen_connection)
            self._screen_connection = None
        self._watch_screen(None)
        super().hideEvent(event)

    def _watch_screen(self, screen: QScreen | None) -> None:
        previous = self._watched_screen
        if previous is not None and not sip.isdeleted(previous):
            previous.availableGeometryChanged.disconnect(self._fit_area)
        self._watched_screen = screen
        if screen is not None:
            screen.availableGeometryChanged.connect(self._fit_area)
            self._fit_area(screen.availableGeometry())

    def _show_status(self, toggle: SettingsToggle, message: str, *, enabled: bool = True) -> None:
        toggle.setEnabled(enabled)
        toggle.setAccessibleDescription(message)
        toggle.hint.setText(message)
        toggle.setFixedHeight(max(72, toggle.layout().totalHeightForWidth(self.rows.width())))
        if self.isVisible():
            self._fit_area(self.screen().availableGeometry())
            if toggle.hasFocus():
                self.view.ensureWidgetVisible(toggle, 0, 0)

    def _fit_area(self, area: QRect, *, center: bool = False) -> None:
        self.rows.setFixedHeight(self.rows.layout().sizeHint().height())
        layout = self.layout()
        margins = layout.contentsMargins()
        header = layout.itemAt(0).sizeHint().height()
        height = margins.top() + header + layout.spacing() + self.rows.height() + margins.bottom()
        self.setFixedHeight(min(height, area.height()))
        origin = area.center() - self.rect().center() if center else self.pos()
        self.setGeometry(window_rect(area, origin, self.size()))
        layout.activate()
        self.rows.layout().activate()

    def _load(self, toggle: SettingsToggle, read: Callable[[Path], bool]) -> None:
        try:
            checked = read(self._settings_path)
        except OSError:
            logger.exception('Could not read %s', toggle.accessibleName())
            toggle.setChecked(False)
            self._show_status(toggle, 'Could not read setting. Reopen Settings to retry.', enabled=False)
            return
        toggle.setChecked(checked)
        self._show_status(toggle, toggle.default_hint)

    def _save(self, toggle: SettingsToggle, write: Callable[[Path, bool], None], enabled: bool) -> bool:
        try:
            write(self._settings_path, enabled)
        except OSError:
            logger.exception('Could not update %s', toggle.accessibleName())
            toggle.setChecked(not enabled)
            self._show_status(toggle, 'Could not update setting. Try again.')
            return False
        self._show_status(toggle, toggle.default_hint)
        return True

    def _apply_auto_connect(self, enabled: bool) -> None:
        if self._save(self.auto_toggle, write_auto_connect, enabled):
            self.auto_connect_changed.emit(enabled)

    def _refresh(self) -> bool | None:
        try:
            checked = autostart.is_enabled()
        except autostart.AutostartError as exc:
            logger.exception('Could not read startup settings')
            self.toggle.setChecked(False)
            message = _CONFLICT if isinstance(exc, autostart.EntryConflict) else _READ_ERROR
            self._show_status(self.toggle, message, enabled=False)
            return None
        self.toggle.setChecked(checked)
        self._show_status(self.toggle, _HINT)
        return checked

    def _apply(self, enabled: bool) -> None:
        failed = False
        try:
            autostart.set_enabled(enabled)
        except autostart.AutostartError:
            logger.exception('Could not update startup settings')
            failed = True
        actual = self._refresh()
        if actual is not None and (failed or actual != enabled):
            if not failed:
                logger.warning('Startup setting did not match requested value %s', enabled)
            self._show_status(self.toggle, _WRITE_ERROR)

    @override
    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        panel = QRectF(self.rect()).adjusted(SHADOW_PAD, SHADOW_PAD, -SHADOW_PAD, -SHADOW_PAD)
        paint_panel_shadow(painter, panel, 27)
        painter.setBrush(popup_background(painter, panel))
        painter.drawRoundedRect(panel, 27, 27)

    @override
    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and SHADOW_PAD <= event.y() < self.view.y():
            handle = self.windowHandle()
            if handle is None or not handle.startSystemMove():
                self._drag_offset = event.globalPos() - self.pos()
        super().mousePressEvent(event)

    @override
    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_offset)
        super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
        super().mouseReleaseEvent(event)
