import pytest
from PyQt5.QtCore import QPoint, QRect, QSize
from PyQt5.QtWidgets import QApplication

from full_remote import FullRemote, FullViewport
from remote_geometry import remote_size, row_height, window_rect


@pytest.mark.parametrize(
    ('available', 'height', 'row'),
    [
        (1000, 730, 32),
        (760, 730, 32),
        (730, 730, 32),
        (640, 640, 26),
        (538, 538, 20),
        (537, 537, 20),
        (500, 500, 20),
    ],
)
def test_viewport(qtbot, available, height, row):
    area = QRect(-1280, -40, 1280, available)
    assert remote_size(area) == QSize(349, height)
    assert row_height(height) == row
    panel = FullRemote()
    view = FullViewport(panel)
    qtbot.addWidget(view)
    view.resize(252, height - 143)
    view.fit_height(height)
    view.show()
    QApplication.processEvents()
    assert panel.pos() == QPoint(0, 0)
    assert panel.height() == 16 * row + 75
    assert panel.width() == view.viewport().width()
    bar = view.verticalScrollBar()
    assert bar.maximum() == max(0, 538 - available)
    bar.setValue(bar.maximum())
    last = panel.buttons[16, 4]
    assert view.viewport().rect().contains(last.mapTo(view.viewport(), last.rect().bottomRight()))
    assert view.horizontalScrollBar().maximum() == 0


def test_clamp():
    area = QRect(-1280, -40, 1280, 640)
    assert window_rect(area, QPoint(-80, 90), QSize(349, 640)) == QRect(-349, -40, 349, 640)
    assert window_rect(area, QPoint(-1500, 0), QSize(349, 730)).topLeft() == area.topLeft()
    assert window_rect(area, QPoint(-700, 10), QSize(349, 500)).topLeft() == QPoint(-700, 10)
