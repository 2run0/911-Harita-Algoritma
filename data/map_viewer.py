import gzip
import json
import math
import os
import sys
from PyQt6.QtCore import Qt, QPointF
from PyQt6.QtGui import QColor, QPainter, QPen, QBrush
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget, QVBoxLayout, QLabel


class MapWidget(QWidget):
    def __init__(self, json_path: str):
        super().__init__()
        self.setMinimumSize(900, 650)

        opener = gzip.open if json_path.endswith(".gz") else open
        with opener(json_path, "rt", encoding="utf-8") as f:
            data = json.load(f)

        self.nodes = data["nodes"]
        self.edges = data["edges"]
        self.active_calls = []  # Tıklanan kavşak ID'leri

        # Harita sınırları
        lats = [n["lat"] for n in self.nodes]
        lons = [n["lon"] for n in self.nodes]
        self.min_lat, self.max_lat = min(lats), max(lats)
        self.min_lon, self.max_lon = min(lons), max(lons)

        # Ankara enleminde boylam daralmasını düzeltmek için cos(lat) çarpanı
        self.cos_lat = math.cos(math.radians((self.min_lat + self.max_lat) / 2.0))
        self.padding = 30

    def geo_to_screen(self, lat: float, lon: float) -> QPointF:
        w = self.width() - 2 * self.padding
        h = self.height() - 2 * self.padding

        geo_w = (self.max_lon - self.min_lon) * self.cos_lat
        geo_h = self.max_lat - self.min_lat
        scale = min(w / geo_w, h / geo_h) if geo_w > 0 and geo_h > 0 else 1.0

        offset_x = (self.width() - geo_w * scale) / 2.0
        offset_y = (self.height() - geo_h * scale) / 2.0

        x = offset_x + (lon - self.min_lon) * self.cos_lat * scale
        y = self.height() - (offset_y + (lat - self.min_lat) * scale)
        return QPointF(x, y)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Arka plan (koyu komuta merkezi teması)
        painter.fillRect(self.rect(), QColor("#12161f"))

        # Ekran koordinatlarını önbelleğe al
        pts = [self.geo_to_screen(n["lat"], n["lon"]) for n in self.nodes]

        # 1. Yollar
        road_pen = QPen(QColor("#2c3545"), 1.2)
        painter.setPen(road_pen)
        for e in self.edges:
            painter.drawLine(pts[e["u"]], pts[e["v"]])

        # 2. Acil Durum Merkezleri
        colors = {
            "HASTANE": QColor("#00e676"),
            "ITFAIYE": QColor("#ff9100"),
            "POLIS": QColor("#2979ff"),
        }
        painter.setPen(Qt.PenStyle.NoPen)
        for n in self.nodes:
            if n["tip"] in colors:
                painter.setBrush(QBrush(colors[n["tip"]]))
                painter.drawEllipse(pts[n["id"]], 6, 6)

        # 3. Tıklanan 911 İhbarları
        painter.setBrush(QBrush(QColor("#ff1744")))
        for node_id in self.active_calls:
            painter.drawEllipse(pts[node_id], 5, 5)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            click_pos = event.position()
            # En yakın kavşağı bul
            best_id = -1
            best_dist = float("inf")
            for n in self.nodes:
                p = self.geo_to_screen(n["lat"], n["lon"])
                d = (p.x() - click_pos.x()) ** 2 + (p.y() - click_pos.y()) ** 2
                if d < best_dist:
                    best_dist = d
                    best_id = n["id"]

            if best_id != -1:
                self.active_calls.append(best_id)
                print(f"Yeni 911 ihbari -> Kavsak ID: {best_id}")
                self.update()


class MainWindow(QMainWindow):
    def __init__(self, json_path: str):
        super().__init__()
        self.setWindowTitle("911 Ankara Acil Durum Harita Simülatörü")

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        info = QLabel("  Sol Tik: Yeni 911 Ihbari Ekle  |  Yesil: Hastane  |  Turuncu: Itfaiye  |  Mavi: Polis")
        info.setStyleSheet("background:#1a202c; color:#e2e8f0; padding:6px; font-weight:bold;")
        layout.addWidget(info)

        self.map_widget = MapWidget(json_path)
        layout.addWidget(self.map_widget)
        self.setCentralWidget(central)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    base_dir = os.path.dirname(os.path.abspath(__file__))
    json_file = os.path.join(base_dir, "ankara_merkez.json.gz")
    window = MainWindow(json_file)
    window.show()
    sys.exit(app.exec())
