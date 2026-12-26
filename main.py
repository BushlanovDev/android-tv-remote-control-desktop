import asyncio
import logging
import os
import sys
from enum import Enum, auto
from functools import partial
from pathlib import Path
from typing import override

import PyQt5
from androidtvremote2 import CannotConnect, ConnectionClosed
from PyQt5.QtCore import QRectF, QRegularExpression, QStandardPaths, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPen, QRegularExpressionValidator
from PyQt5.QtWidgets import (
    QAction,
    QApplication,
    QDialogButtonBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)
from qasync import QEventLoop

from remote_control import DiscoveryError, PairingCancelledError, RemoteControl
from ui_widgets import (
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
    paint_panel_shadow,
    s,
)

_LOGGER = logging.getLogger(__name__)

WINDOW_MARGIN = s(24)  # transparent frame around the card, room for the painted shadow
CARD_RADIUS = s(30)
WINDOW_WIDTH = s(388)
WINDOW_HEIGHT = s(800)
DRAG_ZONE_HEIGHT = s(140)  # window area (from the top) that can be used to drag the frameless window


ICON_PATH = Path(__file__).resolve().parent / 'resources' / 'icon32.ico'


def prepare_keys(keys: Path, legacy: Path) -> None:
    keys.mkdir(parents=True, exist_ok=True, mode=0o700)
    names = ('cert.pem', 'key.pem')
    if all((keys / name).is_file() for name in names):
        return
    if any((keys / name).exists() for name in names):
        raise OSError('Incomplete certificate pair in data directory')
    if not any((legacy / name).exists() for name in names):
        return
    contents = {name: (legacy / name).read_bytes() for name in names}
    for name, data in contents.items():
        with os.fdopen(
            os.open(keys / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600), 'wb'
        ) as stream:
            stream.write(data)
        if (keys / name).read_bytes() != data:
            raise OSError('Certificate copy failed')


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

    def __init__(self, keys: Path):
        super().__init__()

        self._state = ConnectionState.DISCONNECTED
        self._shutdown_task = None
        self._is_shutting_down = False
        self._dialog = None
        self._reauth = None
        self._retry_code = False
        self._device_name: str | None = None
        self._pair_task: asyncio.Task | None = None
        self._remote_buttons: list[QWidget] = []
        self._drag_offset = None
        self.remote_control = RemoteControl(keys)
        self.remote_control.set_callbacks(
            on_availability=self.availability_changed.emit,
            on_invalid_auth=self.invalid_auth.emit,
        )
        self.availability_changed.connect(self._on_availability)
        self.invalid_auth.connect(self._on_invalid_auth)

        self._main_window_configure()
        self._create_tray()
        self._build_ui()
        self._set_remote_buttons_enabled(False)

    def _build_ui(self) -> None:
        content = QVBoxLayout()
        content.setContentsMargins(s(24 + 24), s(24 + 40), s(24 + 24), s(24 + 26))
        content.setSpacing(s(2))

        content.addLayout(self._build_header())
        content.addLayout(self._build_button_rows())
        content.addLayout(self._build_middle_row(), stretch=1)

        dpad_row = QHBoxLayout()
        self.dpad = DPadWidget()
        self.dpad.activated.connect(self._send_key)
        dpad_row.addWidget(self.dpad, alignment=Qt.AlignHCenter)
        self._remote_buttons.append(self.dpad)
        content.addLayout(dpad_row)
        self.setLayout(content)

        self.digit_pad = DigitPad(292, parent=self)
        self.digit_pad.move(
            (self.width() - self.digit_pad.width()) // 2,
            WINDOW_HEIGHT - WINDOW_MARGIN - s(26) - self.digit_pad.height() + SHADOW_PAD,
        )
        self.digit_pad.digit.connect(self._send_key)
        self.digit_pad.closed.connect(self.digit_pad.hide)
        self.digit_pad.hide()
        self._remote_buttons.append(self.digit_pad)

    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        header.setSpacing(0)
        # Align the title block with the visible left circle of the button rows
        # and the ghost search button with their right circle. The rows are
        # 42px circles in 22px-padded widgets, the ghost pad is 7, cells are
        # 263/3 wide: circle edges land at 22.8 and 240.2 -> margins 23 / 16.
        header.setContentsMargins(23, 0, 16, 0)

        titles = QVBoxLayout()
        titles.setSpacing(s(3))
        self.title_label = QLabel('TV Remote Control')
        self.title_label.setStyleSheet(
            f'color: {TEXT_COLOR}; font-size: {s(16)}px; background: transparent; font-family: "{FONT_FAMILIES[0]}";'
        )
        self.search_label = QLabel('Not connected')
        self.search_label.setStyleSheet(f'color: {TEXT_DIM_COLOR}; font-size: {s(11)}px; background: transparent;')
        titles.addWidget(self.title_label)
        titles.addWidget(self.search_label)
        header.addLayout(titles)

        header.addStretch()
        self.search_button = NeuCircleButton(36, icon='refresh', kind='ghost')
        self.search_button.clicked.connect(self._on_search)
        header.addWidget(self.search_button, alignment=Qt.AlignTop)
        return header

    def _build_button_rows(self) -> QVBoxLayout:
        rows = QVBoxLayout()
        rows.setSpacing(s(2))
        rows.setContentsMargins(0, s(8), 0, 0)

        first_row = QHBoxLayout()
        first_row.setSpacing(0)
        power = NeuCircleButton(icon='power', kind='accent')
        power.clicked.connect(partial(self._send_key, RemoteControl.POWER))
        back = NeuCircleButton(icon='back')
        back.clicked.connect(partial(self._send_key, RemoteControl.BACK))
        menu = NeuCircleButton(icon='menu')
        menu.clicked.connect(partial(self._send_key, RemoteControl.MENU))
        for button in (power, back, menu):
            first_row.addWidget(button, alignment=Qt.AlignHCenter)
            self._remote_buttons.append(button)
        rows.addLayout(first_row)

        second_row = QHBoxLayout()
        second_row.setSpacing(0)
        mute = NeuCircleButton(icon='mute')
        mute.clicked.connect(partial(self._send_key, RemoteControl.VOLUME_MUTE))
        home = NeuCircleButton(icon='home')
        home.clicked.connect(partial(self._send_key, RemoteControl.HOME))
        pad_button = NeuCircleButton()
        pad_button.setText('123')
        pad_button.clicked.connect(self._toggle_digit_pad)
        second_row.addWidget(mute, alignment=Qt.AlignHCenter)
        second_row.addWidget(home, alignment=Qt.AlignHCenter)
        second_row.addWidget(pad_button, alignment=Qt.AlignHCenter)
        self._remote_buttons.extend((mute, home, pad_button))
        rows.addLayout(second_row)

        return rows

    def _build_middle_row(self) -> QHBoxLayout:
        middle = QHBoxLayout()

        pill_ch = NeuPill('CH', 'chevron-up', 'chevron-down')
        pill_ch.top_button.clicked.connect(partial(self._send_key, RemoteControl.CHANNEL_UP))
        pill_ch.bottom_button.clicked.connect(partial(self._send_key, RemoteControl.CHANNEL_DOWN))
        self._remote_buttons.append(pill_ch)

        pill_vol = NeuPill('VOL', 'plus', 'minus')
        pill_vol.top_button.clicked.connect(partial(self._send_key, RemoteControl.VOLUME_UP))
        pill_vol.bottom_button.clicked.connect(partial(self._send_key, RemoteControl.VOLUME_DOWN))
        self._remote_buttons.append(pill_vol)

        middle.addStretch(1)
        middle.addWidget(pill_ch, alignment=Qt.AlignVCenter)
        middle.addStretch(1)
        middle.addWidget(pill_vol, alignment=Qt.AlignVCenter)
        middle.addStretch(1)
        return middle

    def _toggle_digit_pad(self) -> None:
        if self.digit_pad.isVisible():
            self.digit_pad.hide()
        else:
            self.digit_pad.show()
            self.digit_pad.raise_()

    def _tray_available(self) -> bool:
        return self.tray_icon.isVisible() and QSystemTrayIcon.isSystemTrayAvailable()

    @override
    def keyPressEvent(self, event):
        if event.key() != Qt.Key_Escape or event.modifiers() != Qt.NoModifier:
            super().keyPressEvent(event)
            return
        if event.isAutoRepeat():
            return
        if self.digit_pad.isVisible():
            self.digit_pad.hide()
        elif self._tray_available():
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
        body = QLinearGradient(card.topLeft(), card.bottomRight())
        body.setColorAt(0, QColor(CARD_TOP))
        body.setColorAt(0.55, QColor('#232429'))
        body.setColorAt(1, QColor(CARD_BOTTOM))
        painter.setBrush(body)
        painter.drawRoundedRect(card, CARD_RADIUS, CARD_RADIUS)

        edge = QLinearGradient(card.topLeft(), card.bottomLeft())
        edge.setColorAt(0, QColor('#43454F'))
        edge.setColorAt(1, QColor('#202126'))
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(edge, 1))
        painter.drawRoundedRect(card.adjusted(0.5, 0.5, -0.5, -0.5), CARD_RADIUS, CARD_RADIUS)

    @override
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and event.pos().y() <= DRAG_ZONE_HEIGHT:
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
        self.setFixedSize(WINDOW_WIDTH, WINDOW_HEIGHT)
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
        if self._window_shown():
            self.hide()
            return
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _exit_app(self) -> None:
        if self._is_shutting_down:
            return
        self._is_shutting_down = True
        self.search_button.setEnabled(False)
        self._set_remote_buttons_enabled(False)
        self._shutdown_task = asyncio.create_task(self._shutdown())

    async def _shutdown(self):
        try:
            if self._dialog:
                self._dialog.reject()
            if self._pair_task and not self._pair_task.done():
                self._pair_task.cancel()
                await asyncio.gather(self._pair_task, return_exceptions=True)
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
        tray_menu.addSeparator()

        exit_action = QAction('Exit', self)
        exit_action.triggered.connect(self._exit_app)
        tray_menu.addAction(exit_action)

        self.tray_icon.setContextMenu(tray_menu)
        self.tray_icon.show()

        self.tray_icon.activated.connect(self._on_tray_icon_activated)

    def _set_connection_state(self, state: ConnectionState, label: str):
        self._state = state
        self.search_label.setText(label)
        self._set_remote_buttons_enabled(state is ConnectionState.CONNECTED and not self._is_shutting_down)

    def _set_remote_buttons_enabled(self, enabled: bool):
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

    def _send_key(self, key_code: str):
        if self._state is not ConnectionState.CONNECTED or self._is_shutting_down:
            return
        try:
            self.remote_control.send_key(key_code)
        except ConnectionClosed:
            self._set_connection_state(ConnectionState.RECONNECTING, 'Reconnecting...')
        except Exception:
            _LOGGER.exception('Send key error')

    def _on_search(self):
        if self._is_shutting_down or (self._pair_task and not self._pair_task.done()):
            return
        self.search_button.setEnabled(False)
        self._pair_task = asyncio.create_task(self._pair())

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

    async def _pair(self):
        self.search_button.setEnabled(False)
        try:
            host = await self._target()
            if not host:
                return
            self._reauth = None
            self._device_name = None
            self._retry_code = False
            self._set_connection_state(ConnectionState.PAIRING, f'Pair to {host}')
            await self.remote_control.pair(host, self._request_pairing_code)
            info = self.remote_control.device_info() or {}
            self._device_name = ' '.join(filter(None, [info.get('manufacturer'), info.get('model')])) or host
            self._restore_state()
        except PairingCancelledError:
            self._restore_state()
        except (CannotConnect, ConnectionClosed, TimeoutError, DiscoveryError, OSError) as exc:
            _LOGGER.warning('Connection error: %s', exc)
            labels = {CannotConnect: 'Cannot connect', ConnectionClosed: 'Connection closed', TimeoutError: 'Timed out'}
            self._restore_state(ConnectionState.ERROR, labels.get(type(exc), 'Network error'))
        except Exception:
            _LOGGER.exception('Unexpected connection error')
            self._restore_state(ConnectionState.ERROR, 'Error')
        finally:
            if not self._is_shutting_down:
                self.search_button.setEnabled(True)
                if self._reauth:
                    asyncio.get_running_loop().call_soon(self._on_search)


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
    keys = data_dir / 'keys'
    legacy = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent / 'keys'
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)

    font = app.font()
    font.setFamilies(FONT_FAMILIES)
    app.setFont(font)

    app.setWindowIcon(QIcon(str(ICON_PATH)))

    window = MainWindow(keys)
    try:
        prepare_keys(keys, legacy)
    except OSError:
        _LOGGER.exception('Cannot initialize certificates')
        window._set_connection_state(ConnectionState.ERROR, 'Check certificate files')
        window.search_button.setEnabled(False)
    window.show()

    with loop:
        sys.exit(loop.run_forever())
