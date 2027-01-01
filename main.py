import asyncio
import logging
import sys
from collections.abc import Callable
from enum import Enum, auto
from functools import partial
from pathlib import Path
from typing import override

import PyQt5
from androidtvremote2 import CannotConnect, ConnectionClosed
from PyQt5 import sip
from PyQt5.QtCore import (
    QEvent,
    QLockFile,
    QRect,
    QRectF,
    QRegularExpression,
    QStandardPaths,
    Qt,
    QTimer,
    pyqtSignal,
)
from PyQt5.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QRegularExpressionValidator, QScreen, QWindow
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QSizePolicy,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from qasync import QEventLoop

from full_remote import KEY_SHADOW_MARGINS, FullRemote, FullViewport, RemoteViewport
from preferences import read_auto_connect, read_full_remote_on_startup, read_last_ip, read_start_in_tray, write_last_ip
from remote_control import CertificateError, DiscoveryError, PairingCancelledError, RemoteControl
from remote_geometry import MAX_HEIGHT, MIN_UNSCROLLED_HEIGHT, WINDOW_WIDTH, remote_size, window_rect
from settings_dialog import SettingsDialog
from ui_widgets import (
    ACCENT_COLOR,
    CARD_BOTTOM,
    CARD_TOP,
    FONT_FAMILIES,
    SHADOW_PAD,
    TEXT_COLOR,
    TEXT_DIM_COLOR,
    DigitPad,
    DPadWidget,
    NeuCircleButton,
    NeuPill,
    StatusLabel,
    VoiceButton,
    paint_panel_shadow,
    s,
    surface_gradient,
)
from voice import VoiceController, VoiceState

_LOGGER = logging.getLogger(__name__)

RETRY_MS = 20_000
LOCK_RECOVERY_SECONDS = 30
WINDOW_MARGIN = s(24)  # transparent frame around the card, room for the painted shadow
CARD_RADIUS = s(30)
DRAG_ZONE_HEIGHT = s(140)  # window area (from the top) that can be used to drag the frameless window


ICON_PATH = Path(__file__).resolve().parent / 'resources' / 'icon32.ico'


def acquire_instance_lock(data_dir: Path) -> QLockFile | None:
    data_dir.mkdir(parents=True, exist_ok=True)
    path = data_dir / 'control-tv.lock'
    lock = QLockFile(str(path))
    # A running remote can hold the lock indefinitely. Only let Qt expire a lock
    # without readable owner information, allowing time for a concurrent startup.
    for stale_ms in (0, LOCK_RECOVERY_SECONDS * 1000):
        lock.setStaleLockTime(stale_ms)
        if lock.tryLock(100):
            lock.setStaleLockTime(0)
            return lock
        if lock.error() != QLockFile.LockFailedError:
            raise OSError(f'Cannot lock {path} (Qt error {lock.error()})')
        has_owner, pid, _, _ = lock.getLockInfo()
        if has_owner:
            _LOGGER.info('Another instance holds %s (PID %s)', path, pid)
            return None
    raise OSError(f'Cannot verify the owner of {path}.\nTry again in {LOCK_RECOVERY_SECONDS} seconds.')


def prepare_keys(keys: Path) -> None:
    keys.mkdir(parents=True, exist_ok=True, mode=0o700)
    names = ('cert.pem', 'key.pem')
    if all((keys / name).is_file() for name in names):
        return
    if any((keys / name).exists() for name in names):
        raise OSError('Incomplete certificate pair in data directory')


def configure_logging(data_dir: Path):
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)] if sys.stdout else []
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(data_dir / 'app.log', encoding='utf-8'))
    except OSError:
        if not handlers:
            handlers.append(logging.NullHandler())
    logging.basicConfig(
        format='%(asctime)s,%(msecs)d %(levelname)s %(name)s %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S',
        level=logging.INFO,
        handlers=handlers,
    )


class ConnectionState(Enum):
    DISCONNECTED = auto()
    SEARCHING = auto()
    PAIRING = auto()
    CONNECTED = auto()
    RECONNECTING = auto()
    ERROR = auto()


class MainWindow(QWidget):
    availability_changed = pyqtSignal(bool)
    invalid_auth = pyqtSignal()

    def __init__(self, data_dir: Path):
        super().__init__()

        self._state = ConnectionState.DISCONNECTED
        self._expanded = False
        self._watched_handle: QWindow | None = None
        self._watched_screen: QScreen | None = None
        self._shutdown_task = None
        self._is_shutting_down = False
        self._dialog = None
        self._settings_path = data_dir / 'settings.ini'
        self._settings_dialog: SettingsDialog | None = None
        self._reauth = None
        self._retry_code = False
        self._device_name: str | None = None
        self._pair_task: asyncio.Task | None = None
        self._auto_connect = False
        self._auto_searching = False
        self._retry_timer = QTimer(self)
        self._retry_timer.setSingleShot(True)
        self._retry_timer.setInterval(RETRY_MS)
        self._retry_timer.setTimerType(Qt.PreciseTimer)
        self._retry_timer.timeout.connect(self._start_auto_connect)
        self._remote_buttons: list[QWidget] = []
        self._drag_offset = None
        self.remote_control = RemoteControl(data_dir / 'keys')
        self.remote_control.set_callbacks(
            on_availability=self.availability_changed.emit,
            on_invalid_auth=self.invalid_auth.emit,
        )
        self.availability_changed.connect(self._on_availability)
        self.invalid_auth.connect(self._on_invalid_auth)
        self.voice = VoiceController(self)
        self.voice.changed.connect(self._voice_changed)
        self.voice.error.connect(self._voice_error)
        self.voice.disconnected.connect(self._connection_lost)
        self._voice_error_timer = QTimer(self)
        self._voice_error_timer.setSingleShot(True)
        self._voice_error_timer.timeout.connect(self._restore_state)

        self._main_window_configure()
        self._create_tray()
        self._build_ui()
        self.installEventFilter(self)
        self._set_remote_buttons_enabled(False)

    def _build_ui(self) -> None:
        content = QVBoxLayout(self)
        self.header = self._build_header()
        content.addWidget(self.header)
        self.header.setFixedHeight(39)
        self.compact_panel = QWidget()
        self.compact = QWidget(self.compact_panel)
        compact_layout = QVBoxLayout(self.compact)
        compact_layout.setContentsMargins(0, 0, 0, 0)
        compact_layout.setSpacing(2)
        compact_layout.addLayout(self._build_button_rows())
        compact_layout.addLayout(self._build_middle_row(), stretch=1)

        dpad_row = QHBoxLayout()
        self.dpad = DPadWidget()
        self.dpad.activated.connect(self._send_key)
        dpad_row.addWidget(self.dpad, alignment=Qt.AlignHCenter)
        self._remote_buttons.append(self.dpad)
        compact_layout.addLayout(dpad_row)
        self.compact_view = RemoteViewport(self.compact_panel)
        self.compact_view.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        content.addWidget(self.compact_view)

        self.full = FullRemote()
        self.full.setContentsMargins(KEY_SHADOW_MARGINS)
        self.full.key_pressed.connect(self._send_key)
        self.full.app_requested.connect(self._launch_app)
        self._remote_buttons.append(self.full)
        self.full_view = FullViewport(self.full)
        content.addWidget(self.full_view)
        self.full_view.hide()

        self.digit_pad = DigitPad(parent=self.compact_panel)
        self.digit_pad.digit.connect(self._send_key)
        self.digit_pad.confirmed.connect(self._confirm_digit_pad)
        self.digit_pad.closed.connect(self._close_digit_pad)
        self.digit_pad.installEventFilter(self)
        self.digit_pad.hide()
        self._remote_buttons.append(self.digit_pad)
        self._layout_mode()
        self._apply_geometry()

    def _build_header(self) -> QWidget:
        bar = QWidget()
        header = QHBoxLayout(bar)
        header.setSpacing(0)

        titles = QVBoxLayout()
        titles.setSpacing(s(3))
        self.title_label = QLabel('TV Remote Control')
        self.title_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.title_label.setStyleSheet(
            f'color: {TEXT_COLOR}; font-size: {s(16)}px; background: transparent; font-family: "{FONT_FAMILIES[0]}";'
        )
        self.search_label = StatusLabel('Not connected')
        self.search_label.setStyleSheet(f'color: {TEXT_DIM_COLOR}; font-size: {s(11)}px; background: transparent;')
        titles.addWidget(self.title_label)
        titles.addWidget(self.search_label)
        header.addLayout(titles, stretch=1)

        self.search_button = NeuCircleButton(38, icon='refresh', kind='ghost', pad=0)
        self.search_button.set_action_name('Search for TV')
        self.search_button.clicked.connect(self._on_search)
        self.mode_button = NeuCircleButton(38, icon='show-full', kind='ghost', pad=0)
        self.mode_button.set_action_name('Show full remote')
        self.mode_button.clicked.connect(self._toggle_remote)
        self.hide_button = NeuCircleButton(38, icon='minus', kind='ghost', pad=0)
        self._update_hide_action()
        self.hide_button.installEventFilter(self)
        self.hide_button.clicked.connect(self._hide_or_minimize)
        for button in (self.search_button, self.mode_button, self.hide_button):
            header.addWidget(button)
        return bar

    def _toggle_remote(self) -> None:
        self._set_remote_mode(not self._expanded)

    def _set_remote_mode(self, expanded: bool) -> None:
        self.voice.stop()
        self._close_digit_pad()
        self._expanded = expanded
        self.compact_view.setVisible(not self._expanded)
        self.full_view.setVisible(self._expanded)
        self.mode_button.set_icon_name('show-compact' if self._expanded else 'show-full')
        self.mode_button.set_action_name('Show compact remote' if self._expanded else 'Show full remote')
        self._layout_mode()

    def _update_hide_action(self) -> None:
        self.hide_button.set_action_name('Hide to tray' if self._tray_available() else 'Minimize')

    @override
    def eventFilter(self, watched, event) -> bool:
        if watched is self and event.type() in (QEvent.WindowDeactivate, QEvent.Hide):
            self.voice.stop()
        if watched is self.hide_button and event.type() in (QEvent.Enter, QEvent.ToolTip):
            self._update_hide_action()
        if isinstance(watched, DigitPad) and event.type() in (QEvent.Show, QEvent.Hide):
            covered = event.type() == QEvent.Show
            if covered:
                self.voice.stop()
                if self.focusWidget() in self._middle_buttons:
                    self.setFocus()
            for button in self._middle_buttons:
                button.setFocusPolicy(Qt.NoFocus if covered else Qt.StrongFocus)
        return super().eventFilter(watched, event)

    @override
    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._update_hide_action()
        handle = self.windowHandle()
        if handle is not None:
            if handle is not self._watched_handle:
                self._watched_handle = handle
                handle.screenChanged.connect(self._watch_screen)
            self._watch_screen(handle.screen())

    def _watch_screen(self, screen: QScreen | None) -> None:
        previous = self._watched_screen
        if screen is not previous:
            if previous is not None and not sip.isdeleted(previous):
                previous.availableGeometryChanged.disconnect(self._refresh_screen)
            self._watched_screen = screen
            if screen is not None:
                screen.availableGeometryChanged.connect(self._refresh_screen)
        if screen is not None:
            self._refresh_screen()

    def _refresh_screen(self) -> None:
        if not self._is_shutting_down:
            self._apply_geometry()

    def _available_area(self) -> QRect:
        handle = self.windowHandle()
        screen = handle.screen() if handle else QApplication.screenAt(self.frameGeometry().center())
        screen = screen or QApplication.primaryScreen()
        return screen.availableGeometry() if screen else self.geometry()

    def _layout_mode(self) -> None:
        # Keep the header at x=48..299 while allowing space for each panel's shadows.
        if self._expanded:
            pad = self.full.contentsMargins()
            left, right = 48 - pad.left(), 49 - pad.right()
            spacing, bottom = 14 - pad.top(), 46 - pad.bottom()
        else:
            left, right = 25, 25
            spacing, bottom = 23, 23
        self.layout().setContentsMargins(left, 44, right, bottom)
        self.layout().setSpacing(spacing)
        self.header.layout().setContentsMargins(48 - left, 0, 49 - right, 0)

    def _fit_compact(self, height: int) -> None:
        # Leave the extra 10 px below the original 720 px composition.
        height = max(MIN_UNSCROLLED_HEIGHT, min(height, 720))
        body_height = height - 106 - 45
        # Two key rows, rockers and disk each have two shadow margins.
        faces = 2 * s(47) + s(150) + s(164)
        free = body_height - faces - s(8) - s(2) - 2 * self.compact.layout().spacing()
        padding = max(8, min(SHADOW_PAD, free // 8))
        deficit = max(0, 8 * padding - free)
        rocker_cut = round(deficit * s(150) / (s(150) + s(164)))
        for button in self._compact_keys:
            button.set_padding(padding)
        for rocker in self._rockers:
            rocker.fit_height(s(150) - rocker_cut, padding)
        self.dpad.fit_diameter(s(164) - deficit + rocker_cut, padding)
        width = self.digit_pad.width()
        self.compact_panel.setFixedSize(width, body_height + SHADOW_PAD)
        self.compact.setGeometry((width - 263) // 2, 0, 263, body_height)
        self.compact.layout().activate()
        rows_bottom = self.compact.layout().itemAt(0).geometry().bottom() + 1
        self.digit_pad.fit_height(self.compact_panel.height() - rows_bottom)
        self.digit_pad.move(0, self.compact_panel.height() - self.digit_pad.height())

    def _apply_geometry(self) -> None:
        area = self._available_area()
        size = remote_size(area)
        self.full_view.fit_height(size.height())
        self.compact_view.fit_height(size.height())
        self._fit_compact(size.height())
        rect = window_rect(area, self.pos(), size)
        self.setFixedSize(rect.size())
        if self.digit_pad.isVisible():
            self.compact_view.ensureWidgetVisible(self.digit_pad, 0, 0)
        # Moving before the first show overrides Qt's initial window placement.
        if self.windowHandle() is not None and self.pos() != rect.topLeft():
            self.move(rect.topLeft())

    def _build_button_rows(self) -> QVBoxLayout:
        rows = QVBoxLayout()
        rows.setSpacing(s(2))
        rows.setContentsMargins(0, s(8), 0, 0)

        first_row = QHBoxLayout()
        first_row.setSpacing(0)
        power = NeuCircleButton(icon='power', kind='accent')
        power.set_action_name('Power')
        power.clicked.connect(partial(self._send_key, RemoteControl.POWER))
        back = NeuCircleButton(icon='back')
        back.set_action_name('Back')
        back.clicked.connect(partial(self._send_key, RemoteControl.BACK))
        menu = NeuCircleButton(icon='menu')
        menu.set_action_name('Menu')
        menu.clicked.connect(partial(self._send_key, RemoteControl.MENU))
        for button in (power, back, menu):
            first_row.addWidget(button, alignment=Qt.AlignHCenter)
            self._remote_buttons.append(button)
        rows.addLayout(first_row)

        second_row = QHBoxLayout()
        second_row.setSpacing(0)
        mute = NeuCircleButton(icon='mute')
        mute.set_action_name('Mute')
        mute.clicked.connect(partial(self._send_key, RemoteControl.VOLUME_MUTE))
        home = NeuCircleButton(icon='home')
        home.set_action_name('Home')
        home.clicked.connect(partial(self._send_key, RemoteControl.HOME))
        pad_button = NeuCircleButton()
        pad_button.set_action_name('Toggle number pad')
        pad_button.setText('123')
        pad_button.clicked.connect(self._toggle_digit_pad)
        second_row.addWidget(mute, alignment=Qt.AlignHCenter)
        second_row.addWidget(home, alignment=Qt.AlignHCenter)
        second_row.addWidget(pad_button, alignment=Qt.AlignHCenter)
        self._remote_buttons.extend((mute, home, pad_button))
        self._compact_keys = (power, back, menu, mute, home, pad_button)
        rows.addLayout(second_row)

        return rows

    def _build_middle_row(self) -> QHBoxLayout:
        middle = QHBoxLayout()
        middle.setSpacing(0)

        pill_ch = NeuPill('CH', 'chevron-up', 'chevron-down')
        pill_ch.top_button.clicked.connect(partial(self._send_key, RemoteControl.CHANNEL_UP))
        pill_ch.bottom_button.clicked.connect(partial(self._send_key, RemoteControl.CHANNEL_DOWN))
        self._remote_buttons.append(pill_ch)

        self.voice_button = VoiceButton()
        self.voice_button.pressed.connect(self._start_voice)
        self.voice_button.released.connect(partial(self.voice.stop, flush=True))

        pill_vol = NeuPill('VOL', 'plus', 'minus')
        pill_vol.top_button.clicked.connect(partial(self._send_key, RemoteControl.VOLUME_UP))
        pill_vol.bottom_button.clicked.connect(partial(self._send_key, RemoteControl.VOLUME_DOWN))
        self._remote_buttons.append(pill_vol)
        self._rockers = (pill_ch, pill_vol)
        self._middle_buttons = (
            pill_ch.top_button,
            pill_ch.bottom_button,
            self.voice_button,
            pill_vol.top_button,
            pill_vol.bottom_button,
        )
        for widget in (pill_ch, self.voice_button, pill_vol):
            middle.addWidget(widget, alignment=Qt.AlignCenter)
        return middle

    def _start_voice(self) -> None:
        client = self.remote_control.remote
        if client and self.voice_button.isEnabled() and not self._expanded and not self.digit_pad.isVisible():
            self.voice.start(client)

    def _voice_changed(self, state: VoiceState) -> None:
        self._voice_error_timer.stop()
        if state is VoiceState.STARTING:
            self.search_label.setText('Starting voice...')
            self.voice_button.set_highlight(None)
        elif state is VoiceState.LISTENING:
            self.search_label.setText('Listening...')
            self.voice_button.set_highlight(ACCENT_COLOR)
        else:
            self.voice_button.setDown(False)
            self.voice_button.set_highlight(None)
            if self._state is ConnectionState.CONNECTED:
                self.search_label.setText(self._device_name or self.remote_control.host)

    def _voice_error(self, message: str) -> None:
        if self._state is ConnectionState.CONNECTED and not self._is_shutting_down:
            self.search_label.setText(message)
            self._voice_error_timer.start(3000)

    def _toggle_digit_pad(self) -> None:
        if self.digit_pad.isVisible():
            self._close_digit_pad()
        else:
            self.digit_pad.show()
            self.digit_pad.raise_()
            self.compact_view.ensureWidgetVisible(self.digit_pad, 0, 0)

    def _close_digit_pad(self) -> None:
        if not self.digit_pad.isHidden():
            self.digit_pad.hide()
            self.compact_view.verticalScrollBar().setValue(0)

    def _confirm_digit_pad(self) -> None:
        self._send_key(RemoteControl.DPAD_CENTER)
        self._close_digit_pad()

    def _tray_available(self) -> bool:
        return self.tray_icon.isVisible() and QSystemTrayIcon.isSystemTrayAvailable()

    def show_on_startup(self) -> None:
        try:
            if read_full_remote_on_startup(self._settings_path):
                self._set_remote_mode(True)
        except OSError:
            _LOGGER.exception('Cannot read full remote on startup setting')

        try:
            if self._tray_available() and read_start_in_tray(self._settings_path):
                return
        except OSError:
            _LOGGER.exception('Cannot read start in tray setting')
        self.show()

    @override
    def keyPressEvent(self, event):
        if event.key() != Qt.Key_Escape or event.modifiers() != Qt.NoModifier:
            super().keyPressEvent(event)
            return
        if event.isAutoRepeat():
            return
        if self.digit_pad.isVisible():
            self._close_digit_pad()
        else:
            self._hide_or_minimize()

    def _hide_or_minimize(self) -> None:
        if self._tray_available():
            self.hide()
        else:
            self.showMinimized()

    @override
    def closeEvent(self, event):
        event.ignore()
        if self._tray_available():
            self.hide()
        else:
            self._exit_app()

    @override
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        margin = float(WINDOW_MARGIN)
        card = QRectF(margin, margin, self.width() - 2 * margin, self.height() - 2 * margin)

        paint_panel_shadow(painter, card, CARD_RADIUS)
        painter.setBrush(surface_gradient(painter, card, (0, CARD_TOP), (0.5, '#232429'), (1, CARD_BOTTOM)))
        painter.drawRoundedRect(card, CARD_RADIUS, CARD_RADIUS)

        edge = QLinearGradient(card.topLeft(), card.bottomLeft())
        edge.setColorAt(0, QColor('#43454F'))
        edge.setColorAt(1, QColor('#202126'))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(edge, 1))
        painter.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), CARD_RADIUS, CARD_RADIUS)

    @override
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.setFocus(Qt.MouseFocusReason)
            if event.pos().y() <= DRAG_ZONE_HEIGHT:
                handle = self.windowHandle()
                if handle is None or not handle.startSystemMove():
                    self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    @override
    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPos() - self._drag_offset)
        super().mouseMoveEvent(event)

    @override
    def mouseReleaseEvent(self, event):
        self._drag_offset = None
        super().mouseReleaseEvent(event)

    def _main_window_configure(self) -> None:
        self.setWindowTitle('TV Remote Control')
        self.setWindowFlags(Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(WINDOW_WIDTH, MAX_HEIGHT)
        self.setStyleSheet("""
            QLabel {
                color: #DCDCE2;
                background: transparent;
            }
            QInputDialog, QDialog {
                background-color: #242429;
            }
            QInputDialog QLabel {
                color: #CACAD0;
                font-size: 13px;
            }
            QDialog QPushButton {
                background-color: #2B2B31;
                color: #E6E6EB;
                font-size: 13px;
                padding: 8px 18px;
                border: none;
                border-radius: 17px;
            }
            QDialog QPushButton:hover {
                background-color: #33333A;
            }
            QDialog QPushButton:pressed {
                background-color: #1D1D22;
            }
            QDialog QLineEdit {
                font-size: 16px;
                padding: 8px 12px;
                border: 1px solid #3A3A42;
                border-radius: 12px;
                color: #E6E6EB;
                background-color: #1C1D22;
                selection-background-color: #FF6B3B;
            }
        """)

    def _on_tray_icon_activated(self, reason: int) -> None:
        if reason == QSystemTrayIcon.Trigger:
            self._toggle_window()

    def _window_shown(self) -> bool:
        return self.isVisible() and not self.isMinimized()

    def _toggle_window(self) -> None:
        if self._is_shutting_down:
            return
        if self._window_shown():
            self.hide()
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _show_settings(self) -> None:
        if self._is_shutting_down:
            return
        if self._settings_dialog is None:
            self._settings_dialog = SettingsDialog(self._settings_path)
            self._settings_dialog.auto_connect_changed.connect(self._set_auto_connect)
        self._settings_dialog.present()

    def _exit_app(self) -> None:
        if self._is_shutting_down:
            return
        self._is_shutting_down = True
        self._voice_error_timer.stop()
        self.voice.stop()
        self._retry_timer.stop()
        if self._settings_dialog is not None:
            self._settings_dialog.setEnabled(False)
        self.header.setEnabled(False)
        self.compact.setEnabled(False)
        self.full_view.setEnabled(False)
        self._set_remote_buttons_enabled(False)
        self._shutdown_task = asyncio.create_task(self._shutdown())

    async def _shutdown(self):
        try:
            if self._settings_dialog is not None:
                self._settings_dialog.close()
            if self._dialog:
                self._dialog.reject()
            if self._pair_task and not self._pair_task.done():
                self._pair_task.cancel()
                await asyncio.gather(self._pair_task, return_exceptions=True)
            await self.voice.shutdown()
            self.remote_control.disconnect()
            await asyncio.sleep(0)
        except Exception:
            _LOGGER.exception('Shutdown failed')
        finally:
            self.tray_icon.hide()
            QApplication.instance().quit()

    def _create_tray(self) -> None:
        self.tray_icon = QSystemTrayIcon(self)
        icon = QIcon(str(ICON_PATH))
        if not QSystemTrayIcon.isSystemTrayAvailable() or icon.pixmap(32, 32).isNull():
            return
        self.tray_icon.setIcon(icon)
        tray_menu = QMenu(self)
        toggle_action = tray_menu.addAction('Open')
        toggle_action.triggered.connect(self._toggle_window)
        tray_menu.aboutToShow.connect(lambda: toggle_action.setText('Hide' if self._window_shown() else 'Open'))
        settings_action = tray_menu.addAction('Settings')
        settings_action.triggered.connect(self._show_settings)
        tray_menu.addSeparator()

        exit_action = QAction('Exit', self)
        exit_action.triggered.connect(self._exit_app)
        tray_menu.addAction(exit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()

        self.tray_icon.activated.connect(self._on_tray_icon_activated)

    def _set_connection_state(self, state: ConnectionState, label: str):
        self._voice_error_timer.stop()
        self._state = state
        self.search_label.setText(label)
        self._set_remote_buttons_enabled(state is ConnectionState.CONNECTED and not self._is_shutting_down)
        if self.voice.state is not VoiceState.IDLE:
            self._voice_changed(self.voice.state)

    def _set_remote_buttons_enabled(self, enabled: bool):
        client = self.remote_control.remote
        voice_enabled = enabled and client is not None and bool(client.is_voice_enabled)
        if not voice_enabled:
            self.voice.stop()
        self.voice_button.setEnabled(voice_enabled)
        for button in self._remote_buttons:
            button.setEnabled(enabled)

    def _restore_state(self, state=ConnectionState.DISCONNECTED, label='Not connected'):
        client = self.remote_control
        if client.available:
            self._set_connection_state(ConnectionState.CONNECTED, self._device_name or client.host)
        elif client.host:
            self._set_connection_state(ConnectionState.RECONNECTING, 'Reconnecting...')
        else:
            self._set_connection_state(state, label)

    def _on_availability(self, _available: bool):
        if not self._is_shutting_down and self._state not in (ConnectionState.SEARCHING, ConnectionState.PAIRING):
            self._restore_state()

    def _on_invalid_auth(self):
        if not self._is_shutting_down:
            self._reauth = self.remote_control.host
            self._on_search()

    def _send_key(self, key_code: str) -> None:
        self._send_remote(self.remote_control.send_key, key_code)

    def _launch_app(self, url: str) -> None:
        self._send_remote(self.remote_control.launch_app, url)

    def _send_remote(self, send: Callable[[str], None], value: str) -> None:
        if self._state is not ConnectionState.CONNECTED or self._is_shutting_down:
            return
        try:
            send(value)
        except ConnectionClosed:
            self._connection_lost()
        except Exception:
            _LOGGER.exception('Failed to send remote command %s', value)

    def _connection_lost(self) -> None:
        self.remote_control.mark_unavailable()
        self._set_connection_state(ConnectionState.RECONNECTING, 'Reconnecting...')

    def load_auto_connect(self) -> None:
        try:
            self._set_auto_connect(read_auto_connect(self._settings_path))
        except OSError:
            _LOGGER.exception('Cannot read auto connect setting')

    def _set_auto_connect(self, enabled: bool) -> None:
        self._auto_connect = enabled
        if enabled:
            self._start_auto_connect()
        else:
            self._retry_timer.stop()
            if self._auto_searching and self._pair_task:
                self._pair_task.cancel()

    def _start_auto_connect(self) -> None:
        if self._auto_connect and self.search_button.isEnabled() and not self.remote_control.host:
            self._start_pair(automatic=True)

    def _schedule_retry(self) -> None:
        if self._auto_connect and not self._is_shutting_down and not self.remote_control.host:
            _LOGGER.info('Retrying auto connect in %d seconds', RETRY_MS // 1000)
            self._retry_timer.start()

    def _on_search(self):
        self._start_pair(automatic=False)

    def _start_pair(self, *, automatic: bool) -> None:
        if self._is_shutting_down or (self._pair_task and not self._pair_task.done()):
            return
        self._retry_timer.stop()
        self.search_button.setEnabled(False)
        self._pair_task = asyncio.create_task(self._pair(automatic))

    async def _request_auto_pairing_code(self) -> str:
        if not self._auto_connect:
            raise PairingCancelledError
        return await self._request_pairing_code()

    async def _request_pairing_code(self) -> str:
        dialog = QInputDialog(self)
        self._dialog = dialog
        dialog.setWindowTitle('TV Remote Control')
        dialog.setLabelText('Invalid code. Try again:' if self._retry_code else 'Enter the code:')
        dialog.setTextValue('')
        edit = dialog.findChild(QLineEdit)
        edit.setMaxLength(6)
        edit.setValidator(QRegularExpressionValidator(QRegularExpression('[a-fA-F0-9]{6}'), edit))
        result = asyncio.get_running_loop().create_future()

        def finished(status):
            if not result.done():
                result.set_result(status)

        dialog.finished.connect(finished)
        try:
            dialog.open()
            ok = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Ok)
            ok.setEnabled(False)
            edit.textChanged.connect(lambda: ok.setEnabled(edit.hasAcceptableInput()))
            if not await result or not edit.hasAcceptableInput():
                raise PairingCancelledError
            self._retry_code = True
            return dialog.textValue()
        finally:
            dialog.finished.disconnect(finished)
            dialog.close()
            dialog.deleteLater()
            self._dialog = None

    async def _target(self):
        if self._reauth:
            return self._reauth
        self._set_connection_state(ConnectionState.SEARCHING, 'Searching...')
        addresses = await self.remote_control.find_android_tv()
        if self._reauth:
            return self._reauth
        if self.remote_control.available or not addresses:
            self._restore_state(ConnectionState.DISCONNECTED, 'Android TV not found')
            return None
        return addresses[0]

    async def _try_saved(self) -> bool:
        try:
            host = read_last_ip(self._settings_path)
        except OSError:
            _LOGGER.exception('Cannot read saved TV address')
            return False
        if not host:
            return False
        self._set_connection_state(ConnectionState.PAIRING, 'Connecting...')
        return await self.remote_control.try_saved(host)

    async def _connect_tv(self, automatic: bool) -> None:
        if automatic and not self._auto_connect:
            return
        self._auto_searching = automatic
        if not (automatic and await self._try_saved()):
            host = await self._target()
            if not host:
                self._schedule_retry()
                return
            # From here on pairing may write certificates or wait for the user.
            self._auto_searching = False
            self._reauth = None
            self._device_name = None
            self._retry_code = False
            self._set_connection_state(ConnectionState.PAIRING, f'Pair to {host}')
            request_code = self._request_auto_pairing_code if automatic else self._request_pairing_code
            await self.remote_control.pair(host, request_code)
        host = self.remote_control.host
        info = self.remote_control.device_info() or {}
        self._device_name = ' '.join(filter(None, [info.get('manufacturer'), info.get('model')])) or host
        self._restore_state()
        try:
            write_last_ip(self._settings_path, host)
        except (OSError, ValueError):
            _LOGGER.exception('Cannot save TV address')

    async def _pair(self, automatic: bool = False):
        self.search_button.setEnabled(False)
        try:
            await self._connect_tv(automatic)
        except asyncio.CancelledError:
            self._restore_state()
            if automatic and self._auto_connect and not self._is_shutting_down:
                asyncio.get_running_loop().call_soon(self._start_auto_connect)
            raise
        except CertificateError:
            _LOGGER.exception('Cannot use certificate files')
            self._restore_state(ConnectionState.ERROR, 'Check certificate files')
        except PairingCancelledError:
            self._restore_state()
        except (CannotConnect, ConnectionClosed, DiscoveryError, OSError) as exc:
            _LOGGER.warning('Connection error: %s', exc)
            labels = {CannotConnect: 'Cannot connect', ConnectionClosed: 'Connection closed', TimeoutError: 'Timed out'}
            self._restore_state(ConnectionState.ERROR, labels.get(type(exc), 'Network error'))
            self._schedule_retry()
        except Exception:
            _LOGGER.exception('Unexpected connection error')
            self._restore_state(ConnectionState.ERROR, 'Error')
        finally:
            self._auto_searching = False
            if not self._is_shutting_down:
                self.search_button.setEnabled(True)
                if self._reauth:
                    asyncio.get_running_loop().call_soon(self._on_search)


def run_remote(app: QApplication, data_dir: Path) -> int:
    # A pairing dialog can be the last visible window while the remote is in the tray.
    app.setQuitOnLastWindowClosed(False)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    font = app.font()
    font.setFamilies(FONT_FAMILIES)
    app.setFont(font)

    app.setWindowIcon(QIcon(str(ICON_PATH)))

    window = MainWindow(data_dir)
    try:
        prepare_keys(window.remote_control.keys)
    except OSError:
        _LOGGER.exception('Cannot initialize certificates')
        window._set_connection_state(ConnectionState.ERROR, 'Check certificate files')
        window.search_button.setEnabled(False)
    else:
        loop.call_soon(window.load_auto_connect)
    window.show_on_startup()

    with loop:
        return loop.run_forever()


if __name__ == '__main__':
    if sys.platform == 'win32':
        # PyQt5 5.15.12 can look for platform plugins outside the installed Qt bundle.
        QApplication.addLibraryPath(str(Path(PyQt5.__file__).parent / 'Qt5' / 'plugins'))

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName('AndroidTVRemoteControl')
    data_dir = Path(QStandardPaths.writableLocation(QStandardPaths.AppLocalDataLocation))
    configure_logging(data_dir)
    try:
        instance_lock = acquire_instance_lock(data_dir)
    except OSError as exc:
        _LOGGER.exception('Cannot initialize instance lock')
        # Headless Qt plugins have no desktop on which to dismiss a modal error.
        if app.platformName() not in ('minimal', 'offscreen'):
            QMessageBox.critical(None, 'TV Remote Control', f'Could not start the remote.\n\n{exc}')
        sys.exit(1)
    if instance_lock is None:
        sys.exit(0)

    try:
        sys.exit(run_remote(app, data_dir))
    finally:
        instance_lock.unlock()
