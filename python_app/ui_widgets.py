"""Tema anahtarı ve sayaçlar."""
from __future__ import annotations

import math
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QStyle, QStyleOptionButton,
)


class CriticalFilter(QCheckBox):
    """İşaretin kontrastını Windows temasından bağımsız tutar."""

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.isChecked():
            return
        option = QStyleOptionButton()
        self.initStyleOption(option)
        box = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(box.topLeft())
        painter.scale(box.width() / 16, box.height() / 16)
        painter.setPen(QPen(QColor("white"), 2, Qt.PenStyle.SolidLine,
                            Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        path = QPainterPath(QPointF(3.5, 8))
        path.lineTo(6.5, 11)
        path.lineTo(12.5, 5)
        painter.drawPath(path)
        painter.end()


class SunMoonSwitch(QPushButton):
    """Güneş / Ay sembollü, tek tıkla sıfır gecikmeli çalışan minimal tema anahtarı."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(False)
        self.setFixedSize(58, 30)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Görünümü değiştir (Açık / Koyu Tema)")
        self.setAccessibleName("Açık ve koyu tema geçiş anahtarı")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_dark = self.isChecked()

        track_rect = QRectF(2.0, 2.0, 54.0, 26.0)
        track_color = QColor("#2D2A42" if is_dark else "#EFE9F5")
        border_color = QColor("#494368" if is_dark else "#D8CEE3")
        painter.setPen(QPen(border_color, 1.2))
        painter.setBrush(QBrush(track_color))
        painter.drawRoundedRect(track_rect, 13.0, 13.0)

        if is_dark:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#C8B8EA"))
            painter.drawEllipse(QPointF(13.0, 10.5), 1.2, 1.2)
            painter.drawEllipse(QPointF(19.5, 18.5), 1.0, 1.0)
            painter.drawEllipse(QPointF(11.5, 19.5), 0.9, 0.9)
        else:
            moon_hint = QPainterPath()
            moon_hint.addEllipse(QRectF(36.5, 9.5, 10.5, 10.5))
            cut_hint = QPainterPath()
            cut_hint.addEllipse(QRectF(40.0, 8.0, 10.0, 10.0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#B8A9C9"))
            painter.drawPath(moon_hint.subtracted(cut_hint))

        thumb_x = 31.0 if is_dark else 5.0
        thumb_rect = QRectF(thumb_x, 4.0, 22.0, 22.0)
        painter.setPen(QPen(QColor("#3E3759" if is_dark else "#E2D9EC"), 1.0))
        painter.setBrush(QBrush(QColor("#1B1929" if is_dark else "#FFFFFF")))
        painter.drawEllipse(thumb_rect)

        cx, cy = thumb_rect.center().x(), thumb_rect.center().y()
        if not is_dark:
            sun_color = QColor("#E5954B")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sun_color)
            painter.drawEllipse(QPointF(cx, cy), 3.7, 3.7)
            painter.setPen(QPen(sun_color, 1.4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for i in range(8):
                ang = i * (math.pi / 4.0)
                r1, r2 = 5.3, 7.0
                painter.drawLine(
                    QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
                    QPointF(cx + math.cos(ang) * r2, cy + math.sin(ang) * r2),
                )
        else:
            moon_path = QPainterPath()
            moon_path.addEllipse(QRectF(cx - 5.0, cy - 5.0, 10.0, 10.0))
            cut_path = QPainterPath()
            cut_path.addEllipse(QRectF(cx - 1.8, cy - 6.4, 9.6, 9.6))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#F3D58D"))
            painter.drawPath(moon_path.subtracted(cut_path))


class StatPill(QFrame):
    """Üst komuta şeridinde tek satırlık zarif canlı gösterge hapı."""

    def __init__(self, title: str, value: str = "0", parent=None):
        super().__init__(parent)
        self.setObjectName("statPill")
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(4)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("pillTitle")
        self.value_label = QLabel(value)
        self.value_label.setObjectName("pillValue")
        for label in (self.title_label, self.value_label):
            label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
            row.addWidget(label)
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)

    def set_value(self, value: str):
        if self.value_label.text() != value:
            self.value_label.setText(value)
            self.layout().invalidate()
            self.updateGeometry()
