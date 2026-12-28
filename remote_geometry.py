from PyQt5.QtCore import QPoint, QRect, QSize


def full_size(area: QRect) -> QSize:
    return QSize(340, min(730, area.height()))


def row_height(window_height: int) -> int:
    # Margins, header and spacing above the grid take 143 px, the 15 row gaps another 75.
    return max(20, min(32, (window_height - 218) // 16))


def window_rect(area: QRect, origin: QPoint, size: QSize) -> QRect:
    max_x = area.x() + max(0, area.width() - size.width())
    max_y = area.y() + max(0, area.height() - size.height())
    x = max(area.x(), min(origin.x(), max_x))
    y = max(area.y(), min(origin.y(), max_y))
    return QRect(QPoint(x, y), size)
