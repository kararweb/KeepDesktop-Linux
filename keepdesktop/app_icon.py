"""Application icon for KeepDesktop (Linux)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPen, QPixmap


def make_icon(size: int = 128) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)

    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    margin = max(4, size // 10)
    rect_w = size - margin * 2
    rect_h = int(rect_w * 1.05)
    x = margin
    y = (size - rect_h) // 2

    # Note shadow
    shadow = QColor(0, 0, 0, 35)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(shadow)
    p.drawRoundedRect(x + 2, y + 3, rect_w, rect_h, size * 0.08, size * 0.08)

    # Note body
    p.setBrush(QColor("#FFF475"))
    p.setPen(QPen(QColor("#E6D84A"), max(1, size // 64)))
    p.drawRoundedRect(x, y, rect_w, rect_h, size * 0.08, size * 0.08)

    # Fold
    fold = int(rect_w * 0.28)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#F2E85C"))
    p.drawPath(_fold_path(x + rect_w - fold, y, fold))

    # Lines
    p.setPen(QPen(QColor(0, 0, 0, 35), max(1, size // 40)))
    line_left = x + int(rect_w * 0.18)
    line_right = x + int(rect_w * 0.75)
    top = y + int(rect_h * 0.35)
    gap = int(rect_h * 0.16)
    for i in range(3):
        yy = top + i * gap
        rr = line_right - (int(rect_w * 0.15) if i == 2 else 0)
        p.drawLine(line_left, yy, rr, yy)

    p.end()
    return QIcon(pm)


def _fold_path(x: int, y: int, fold: int):
    from PySide6.QtGui import QPainterPath
    path = QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x + fold, y)
    path.lineTo(x + fold, y + fold)
    path.closeSubpath()
    return path
