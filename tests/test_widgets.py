from PyQt5.QtCore import Qt

from ui_widgets import DPadWidget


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
