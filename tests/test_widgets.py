from unittest.mock import Mock

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QFont, QPainter

from ui_widgets import DPadWidget, NeuCircleButton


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
