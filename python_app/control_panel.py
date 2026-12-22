"""112 Acil Çağrı Simülatörü — Kurumsal Komuta Merkezi PyQt6 Arayüzü.

Özellikler:
  - Statik yol ağı QPixmap önbelleğine (cache) yalnızca açılışta, boyut değişiminde
    ve tema geçişinde çizilir.
  - ~30 FPS (33 ms) bağımsız animasyon zamanlayıcısı ile ekipler aktif rota
    segmentleri boyunca kesintisiz doğrusal enterpolasyonla (lerp) süzülerek ilerler;
    Duraklat'a basıldığında bulundukları noktada sabit kalırlar.
  - Sağ üstte Güneş/Ay sembollü minimal ikon anahtarıyla tek tıkta Açık <-> Koyu tema geçişi.
  - Ferah yerleşim, kurumsal 112 Komuta Merkezi terminolojisi ve feminen pastel grafik paleti.
"""

from __future__ import annotations

import math
import random
import sys
import time
import tracemalloc
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QFrame,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data.map_viewer import MapWidget
from python_app.c_bridge import Call, bench_sort, heap_sort, load_engine, merge_sort
from python_app.simulation import DONUSTE, MUDAHALEDE, MUSAIT, YOLDA, SimulationEngine

BOYUTLAR_BENCHMARK = [100, 1_000, 5_000, 10_000, 50_000]
BENCHMARK_REPEATS = 5
DEFAULT_SEED = 42
MAX_CALL_COUNT = 50_000
ANIM_INTERVAL_MS = 33  # ~30 FPS akıcı ekip hareketi
STEP_GLIDE_MS = 360    # Tek adım ilerlemede yumuşak geçiş süresi
DEFAULT_MAP_PATH = ROOT / "data" / "ankara_merkez.json.gz"

TUR_ADLARI = {0: "SAĞLIK", 1: "YANGIN", 2: "ASAYİŞ"}
TUR_EKIP_ONEK = {0: "AMB", 1: "ITF", 2: "POL"}
CALL_COLORS_LIGHT = {0: "#D85C84", 1: "#E58368", 2: "#7C6AE6"}
CALL_COLORS_DARK = {0: "#F2A7C2", 1: "#F29F8F", 2: "#B69DF8"}

VEHICLE_STATE_LABELS = {
    MUSAIT: "Müsait",
    YOLDA: "İntikalde",
    MUDAHALEDE: "Müdahalede",
    DONUSTE: "Merkeze Dönüş",
}
VEHICLE_STATE_COLORS_LIGHT = {
    MUSAIT: "#16A34A",
    YOLDA: "#0284C7",
    MUDAHALEDE: "#D97706",
    DONUSTE: "#8B5F8D",
}
VEHICLE_STATE_COLORS_DARK = {
    MUSAIT: "#4ADE80",
    YOLDA: "#38BDF8",
    MUDAHALEDE: "#FACC15",
    DONUSTE: "#D87A9E",
}

SPEED_OPTIONS = [
    ("Yavaş (2.0 sn/dk)", 2000),
    ("Normal (1.2 sn/dk)", 1200),
    ("Hızlı (0.45 sn/dk)", 450),
]

# Feminen pastel grafik renkleri
PASTEL_ROSE = "#D87A9E"     # Gül Kurusu
PASTEL_LAVENDER = "#9B7EDE" # Lavanta Moru
PASTEL_PLUM = "#8B5F8D"     # Mürdüm / Leylak
PASTEL_PINK = "#F2A7C2"     # Yumuşak Pudra Pembe
PASTEL_PEACH = "#F29F8F"    # Şeftali Mercan

THEMES = {
    "light": {
        "app": "#F7F5F9",
        "panel": "#FFFFFF",
        "card": "#FFFFFF",
        "subtle_card": "#FBF9FC",
        "field": "#FFFFFF",
        "header": "#F2EEF6",
        "alternate": "#FAF8FC",
        "grid": "#EDE7F0",
        "text": "#3D2C3E",
        "muted": "#7A6A7E",
        "border": "#E3DCE8",
        "selection": "#F3E8F7",
        "accent": "#9B7EDE",
        "accent_hover": "#8567CC",
        "map_bg": "#F8F7FA",
        "road": "#D4CDD9",
        "outline": "#FFFFFF",
        "label_bg": "#FFFFFF",
        "route_out": "#0284C7",
        "route_ret": "#9B7EDE",
        "visited": "#9B7EDE",
        "chart_fig": "#FFFFFF",
        "chart_ax": "#FFFFFF",
        "chart_grid": "#EDE7F0",
        "chart_text": "#3D2C3E",
        "merge": PASTEL_ROSE,
        "heap": PASTEL_LAVENDER,
    },
    "dark": {
        "app": "#131520",
        "panel": "#1B1E2E",
        "card": "#212538",
        "subtle_card": "#1E2233",
        "field": "#23283C",
        "header": "#282E45",
        "alternate": "#1E2234",
        "grid": "#2F354D",
        "text": "#EFEAF4",
        "muted": "#A39BB0",
        "border": "#353B54",
        "selection": "#382E52",
        "accent": "#9B7EDE",
        "accent_hover": "#B197EE",
        "map_bg": "#11131D",
        "road": "#2A3044",
        "outline": "#131520",
        "label_bg": "#212538",
        "route_out": "#38BDF8",
        "route_ret": "#D87A9E",
        "visited": "#B197EE",
        "chart_fig": "#1B1E2E",
        "chart_ax": "#212538",
        "chart_grid": "#323850",
        "chart_text": "#EFEAF4",
        "merge": PASTEL_PINK,
        "heap": PASTEL_LAVENDER,
    },
}


class SunMoonSwitch(QPushButton):
    """Güneş / Ay sembollü, tek tıkla sıfır gecikmeli çalışan minimal tema anahtarı."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setChecked(False)  # False = Açık tema (Güneş), True = Koyu tema (Ay)
        self.setFixedSize(62, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Görünümü değiştir (Açık / Koyu Tema)")
        self.setAccessibleName("Açık ve koyu tema geçiş anahtarı")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_dark = self.isChecked()

        track_rect = QRectF(2.0, 2.0, 58.0, 28.0)
        track_color = QColor("#2D2A42" if is_dark else "#EFE9F5")
        border_color = QColor("#494368" if is_dark else "#D8CEE3")
        painter.setPen(QPen(border_color, 1.2))
        painter.setBrush(QBrush(track_color))
        painter.drawRoundedRect(track_rect, 14.0, 14.0)

        # Arka plandaki pasif ikon ipuçları
        if is_dark:
            # Sol tarafta küçük yıldız noktaları
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#C8B8EA"))
            painter.drawEllipse(QPointF(14.0, 11.5), 1.3, 1.3)
            painter.drawEllipse(QPointF(21.0, 19.5), 1.0, 1.0)
            painter.drawEllipse(QPointF(12.0, 20.5), 0.9, 0.9)
        else:
            # Sağ tarafta ince hilal silüeti
            moon_hint = QPainterPath()
            moon_hint.addEllipse(QRectF(39.0, 10.0, 11.0, 11.0))
            cut_hint = QPainterPath()
            cut_hint.addEllipse(QRectF(42.5, 8.5, 10.5, 10.5))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#B8A9C9"))
            painter.drawPath(moon_hint.subtracted(cut_hint))

        # Kayan dairesel düğme
        thumb_x = 33.0 if is_dark else 5.0
        thumb_rect = QRectF(thumb_x, 4.0, 24.0, 24.0)
        painter.setPen(QPen(QColor("#3E3759" if is_dark else "#E2D9EC"), 1.0))
        painter.setBrush(QBrush(QColor("#1B1929" if is_dark else "#FFFFFF")))
        painter.drawEllipse(thumb_rect)

        cx, cy = thumb_rect.center().x(), thumb_rect.center().y()
        if not is_dark:
            # Güneş sembolü
            sun_color = QColor("#E5954B")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(sun_color)
            painter.drawEllipse(QPointF(cx, cy), 4.0, 4.0)
            painter.setPen(QPen(sun_color, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for i in range(8):
                ang = i * (math.pi / 4.0)
                r1, r2 = 5.8, 7.6
                painter.drawLine(
                    QPointF(cx + math.cos(ang) * r1, cy + math.sin(ang) * r1),
                    QPointF(cx + math.cos(ang) * r2, cy + math.sin(ang) * r2),
                )
        else:
            # Hilal (Ay) sembolü
            moon_path = QPainterPath()
            moon_path.addEllipse(QRectF(cx - 5.5, cy - 5.5, 11.0, 11.0))
            cut_path = QPainterPath()
            cut_path.addEllipse(QRectF(cx - 2.0, cy - 7.0, 10.5, 10.5))
            crescent = moon_path.subtracted(cut_path)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#F3D58D"))
            painter.drawPath(crescent)


class BenchmarkWorker(QThread):
    """Merge Sort ve Heap Sort'u aynı sabit veri kümelerinde kıyaslar."""

    progress = pyqtSignal(int)
    completed = pyqtSignal(list, list)
    failed = pyqtSignal(str)

    def __init__(self, node_count: int, parent=None):
        super().__init__(parent)
        self.node_count = max(1, int(node_count))

    def run(self):
        try:
            load_engine()
            durations = [[], []]
            memory = [[], []]
            call_bytes = __import__("ctypes").sizeof(Call)
            algorithms = ((0, merge_sort), (1, heap_sort))
            total_cases = len(BOYUTLAR_BENCHMARK) * len(algorithms)
            completed_cases = 0
            for n in BOYUTLAR_BENCHMARK:
                rng = random.Random(DEFAULT_SEED)
                source = [
                    {
                        "id": i,
                        "node_id": rng.randrange(self.node_count),
                        "tur": rng.randrange(3),
                        "oncelik": rng.randrange(1, 6),
                        "gelis_tick": rng.randrange(1_000),
                        "puan": float(rng.randrange(1_000)),
                    }
                    for i in range(n)
                ]
                for algo, sorter in algorithms:
                    python_peaks = []
                    for _ in range(BENCHMARK_REPEATS):
                        tracemalloc.start()
                        ordered = sorter(source)
                        _, peak = tracemalloc.get_traced_memory()
                        tracemalloc.stop()
                        python_peaks.append(peak)
                        del ordered
                    c_runs = [bench_sort(algo, source, repeats=1) for _ in range(BENCHMARK_REPEATS)]
                    durations[algo].append(sum(c_runs) / BENCHMARK_REPEATS)
                    c_extra = n * call_bytes if algo == 0 else 0
                    memory[algo].append((sum(python_peaks) / BENCHMARK_REPEATS + c_extra) / (1024 * 1024))
                    completed_cases += 1
                    self.progress.emit(int(completed_cases * 100 / total_cases))
            self.completed.emit(durations, memory)
        except Exception as exc:
            self.failed.emit(str(exc))


def _interpolate_polyline(points: list[QPointF], ratio: float) -> QPointF:
    """Ekran koordinatı poligon çizgisi üzerinde yay uzunluğuna göre doğrusal enterpolasyon (lerp)."""
    if not points:
        return QPointF(0.0, 0.0)
    if len(points) == 1 or ratio <= 0.0:
        return points[0]
    if ratio >= 1.0:
        return points[-1]

    seg_lengths: list[float] = []
    total_len = 0.0
    for a, b in zip(points, points[1:]):
        length = math.hypot(b.x() - a.x(), b.y() - a.y())
        seg_lengths.append(length)
        total_len += length

    if total_len <= 1e-6:
        return points[-1]

    target = ratio * total_len
    acc = 0.0
    for i, seg_len in enumerate(seg_lengths):
        if acc + seg_len >= target or i == len(seg_lengths) - 1:
            local_t = (target - acc) / seg_len if seg_len > 1e-6 else 1.0
            local_t = max(0.0, min(1.0, local_t))
            a, b = points[i], points[i + 1]
            return QPointF(
                a.x() + (b.x() - a.x()) * local_t,
                a.y() + (b.y() - a.y()) * local_t,
            )
        acc += seg_len
    return points[-1]


class CachedMapWidget(MapWidget):
    """QPixmap yol önbellekli ve 30 FPS akıcı ekip enterpolasyonlu 112 harita bileşeni."""

    node_selected = pyqtSignal(int)

    def __init__(self, json_path: str):
        super().__init__(json_path)
        self.theme = "light"
        self.call_records: list[dict] = []
        self.vehicles: list[dict] = []
        self.vehicle_codes: dict[int, str] = {}
        self.selected_call_id: int | None = None
        self.selected_vehicle_id: int | None = None
        self.last_assigned_vehicle_id: int | None = None
        self.last_clicked_node_id: int | None = None
        self.show_visited: bool = False
        self.show_local_roads: bool = False
        self.show_station_labels: bool = False
        self.show_calls: bool = True
        self._zoom = 1.0
        self._pan_offset = QPointF(0.0, 0.0)
        self._pan_start: QPointF | None = None

        # Akıcı hareket durumu: [0.0, 1.0] arası alt-tick fazı
        self.tick_phase: float = 0.0
        # Tek adım ilerlemede önceki ve yeni oranlar arası yumuşak geçiş
        self.step_glide_active: bool = False
        self.step_glide_alpha: float = 1.0
        self.prev_vehicle_screen_pos: dict[int, QPointF] = {}
        self._last_rendered_pos: dict[int, QPointF] = {}

        self._road_cache: QPixmap | None = None
        self._local_roads_cache: QPixmap | None = None
        self._screen_points: list[QPointF] = []
        self._cache_build_count = 0
        self._stations = [
            node for node in self.nodes if node.get("tip") in ("HASTANE", "ITFAIYE", "POLIS")
        ]

    def set_theme(self, theme: str):
        new_theme = "dark" if theme == "dark" else "light"
        if new_theme != self.theme or self._road_cache is None:
            self.theme = new_theme
            self._invalidate_cache()
            self.update()

    def _invalidate_cache(self):
        self._road_cache = None
        self._local_roads_cache = None

    def set_local_roads_visible(self, visible: bool):
        self.show_local_roads = bool(visible)
        self.update()

    def set_station_labels_visible(self, visible: bool):
        self.show_station_labels = bool(visible)
        self.update()

    def set_calls_visible(self, visible: bool):
        self.show_calls = bool(visible)
        self.update()

    def _transform_base_point(self, point: QPointF) -> QPointF:
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        return QPointF(
            center.x() + (point.x() - center.x()) * self._zoom + self._pan_offset.x(),
            center.y() + (point.y() - center.y()) * self._zoom + self._pan_offset.y(),
        )

    def _screen_point(self, node_id: int) -> QPointF:
        return self._transform_base_point(self._screen_points[node_id])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._invalidate_cache()

    def _ensure_road_cache(self):
        if (
            self._road_cache is not None
            and self._local_roads_cache is not None
            and self._road_cache.size() == self.size()
            and len(self._screen_points) == len(self.nodes)
        ):
            return
        w, h = max(1, self.width()), max(1, self.height())
        self._screen_points = [
            super(CachedMapWidget, self).geo_to_screen(node["lat"], node["lon"])
            for node in self.nodes
        ]
        pixmap = QPixmap(w, h)
        local_pixmap = QPixmap(w, h)
        local_pixmap.fill(Qt.GlobalColor.transparent)
        colors = THEMES[self.theme]
        pixmap.fill(QColor(colors["map_bg"]))

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        local_painter = QPainter(local_pixmap)
        local_painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pts = self._screen_points
        n = len(pts)
        road_styles = {
            "trunk": ("#7888A5" if self.theme == "dark" else "#64748B", 1.8),
            "primary": ("#64748B" if self.theme == "dark" else "#7C8799", 1.35),
            "secondary": ("#46536A" if self.theme == "dark" else "#A2AAB8", 1.0),
            "tertiary": ("#344055" if self.theme == "dark" else "#C2C8D1", 0.72),
            "local": ("#283247" if self.theme == "dark" else "#D7DBE2", 0.48),
        }
        grouped_paths = {key: QPainterPath() for key in road_styles if key != "local"}
        local_path = QPainterPath()
        for edge in self.edges:
            u, v = edge["u"], edge["v"]
            if not (0 <= u < n and 0 <= v < n):
                continue
            highway = str(edge.get("highway", "residential")).lower()
            if highway in {"motorway", "motorway_link", "trunk", "trunk_link"}:
                road_class = "trunk"
            elif highway in {"primary", "primary_link"}:
                road_class = "primary"
            elif highway in {"secondary", "secondary_link"}:
                road_class = "secondary"
            elif highway in {"tertiary", "tertiary_link"}:
                road_class = "tertiary"
            else:
                road_class = "local"
            path = local_path if road_class == "local" else grouped_paths[road_class]
            path.moveTo(pts[u])
            path.lineTo(pts[v])
        for road_class in ("tertiary", "secondary", "primary", "trunk"):
            color, width = road_styles[road_class]
            painter.setPen(QPen(QColor(color), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(grouped_paths[road_class])
        local_color, local_width = road_styles["local"]
        local_painter.setPen(QPen(QColor(local_color), local_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        local_painter.drawPath(local_path)
        painter.end()
        local_painter.end()

        self._road_cache = pixmap
        self._local_roads_cache = local_pixmap
        self._cache_build_count += 1

    def snapshot_vehicle_positions(self) -> dict[int, QPointF]:
        """Tek adım yumuşak geçişi için mevcut ekran konumlarını yakalar."""
        self._ensure_road_cache()
        return dict(self._last_rendered_pos)

    def compute_vehicle_screen_point(self, vehicle: dict, station_slot: int = 0) -> QPointF:
        """Ekibin rota poligonu üzerindeki kesintisiz (süzülen) ekran konumunu hesaplar."""
        n = len(self._screen_points)
        vid = int(vehicle["id"])
        durum = vehicle.get("durum")
        route = vehicle.get("route_nodes", [])
        toplam = int(vehicle.get("toplam_sure", 0))
        kalan = int(vehicle.get("kalan_sure", 0))

        if durum in (YOLDA, DONUSTE) and len(route) >= 2 and toplam > 0:
            route_pts = [self._screen_point(nid) for nid in route if 0 <= nid < n]
            if len(route_pts) >= 2:
                if self.step_glide_active and vid in self.prev_vehicle_screen_pos:
                    # Tek adım modunda: bir önceki konumdan yeni tick başı oranına yumuşak kayma
                    target_ratio = max(0.0, min(1.0, (toplam - kalan) / float(toplam)))
                    target_pt = _interpolate_polyline(route_pts, target_ratio)
                    start_pt = self.prev_vehicle_screen_pos[vid]
                    a = self.step_glide_alpha
                    return QPointF(
                        start_pt.x() + (target_pt.x() - start_pt.x()) * a,
                        start_pt.y() + (target_pt.y() - start_pt.y()) * a,
                    )
                # Canlı akış modunda: (elapsed + tick_phase) / toplam_sure ile kesintisiz ilerleme
                ratio = ((toplam - kalan) + self.tick_phase) / float(toplam)
                ratio = max(0.0, min(1.0, ratio))
                return _interpolate_polyline(route_pts, ratio)

        nid = int(vehicle.get("mevcut_node_id", 0))
        base = self._screen_point(nid) if 0 <= nid < n else QPointF(0.0, 0.0)
        if durum == MUSAIT:
            target_pt = QPointF(base.x() + (station_slot - 1) * 14.0, base.y() + 17.0)
        else:
            dx = ((station_slot % 3) - 1) * 9.0 if station_slot > 0 else 0.0
            dy = (station_slot // 3) * 9.0 if station_slot > 0 else 0.0
            target_pt = QPointF(base.x() + dx, base.y() + dy)

        if self.step_glide_active and vid in self.prev_vehicle_screen_pos:
            start_pt = self.prev_vehicle_screen_pos[vid]
            a = self.step_glide_alpha
            return QPointF(
                start_pt.x() + (target_pt.x() - start_pt.x()) * a,
                start_pt.y() + (target_pt.y() - start_pt.y()) * a,
            )
        return target_pt

    def _visited_target_vehicle(self) -> dict | None:
        if self.selected_vehicle_id is not None:
            for v in self.vehicles:
                if int(v["id"]) == self.selected_vehicle_id and v.get("visited_nodes"):
                    return v
        if self.last_assigned_vehicle_id is not None:
            for v in self.vehicles:
                if int(v["id"]) == self.last_assigned_vehicle_id and v.get("visited_nodes"):
                    return v
        for v in self.vehicles:
            if v.get("durum") in (YOLDA, DONUSTE) and v.get("visited_nodes"):
                return v
        return None

    def paintEvent(self, event):
        self._ensure_road_cache()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 1. Önbellekteki statik yol ağını tek hamlede çiz
        if self._road_cache is not None:
            center = QPointF(self.width() / 2.0, self.height() / 2.0)
            painter.save()
            painter.translate(
                center.x() * (1.0 - self._zoom) + self._pan_offset.x(),
                center.y() * (1.0 - self._zoom) + self._pan_offset.y(),
            )
            painter.scale(self._zoom, self._zoom)
            painter.drawPixmap(0, 0, self._road_cache)
            if self._local_roads_cache is not None and (self.show_local_roads or self._zoom >= 1.8):
                painter.drawPixmap(0, 0, self._local_roads_cache)
            painter.restore()

        colors = THEMES[self.theme]
        call_palette = CALL_COLORS_DARK if self.theme == "dark" else CALL_COLORS_LIGHT
        state_palette = VEHICLE_STATE_COLORS_DARK if self.theme == "dark" else VEHICLE_STATE_COLORS_LIGHT
        n = len(self._screen_points)

        # 2. Opsiyonel taranan düğümler
        if self.show_visited:
            vis_vehicle = self._visited_target_vehicle()
            if vis_vehicle is not None:
                vis_color = QColor(colors["visited"])
                vis_color.setAlpha(75 if self.theme == "light" else 90)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(vis_color))
                for nid in vis_vehicle.get("visited_nodes", []):
                    if 0 <= nid < n:
                        painter.drawEllipse(self._screen_point(nid), 2.2, 2.2)

        # 3. Aktif ekip rotaları (İntikal düz, Merkeze dönüş kesikli)
        for vehicle in self.vehicles:
            durum = vehicle.get("durum")
            route = vehicle.get("route_nodes", [])
            if durum not in (YOLDA, DONUSTE) or len(route) < 2:
                continue
            is_selected = int(vehicle["id"]) == self.selected_vehicle_id
            route_color = QColor(colors["route_out"] if durum == YOLDA else colors["route_ret"])
            if not is_selected and self.selected_vehicle_id is not None:
                route_color.setAlpha(115)
            pen_style = Qt.PenStyle.SolidLine if durum == YOLDA else Qt.PenStyle.DashLine
            width = 3.2 if is_selected else 2.3
            painter.setPen(QPen(route_color, width, pen_style, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            for a, b in zip(route, route[1:]):
                if 0 <= a < n and 0 <= b < n:
                    painter.drawLine(self._screen_point(a), self._screen_point(b))

        # 4. Merkez rozetleri (H / İ / P)
        station_meta = {
            "HASTANE": ("H", "Hastane", "#16A34A" if self.theme == "light" else "#22C55E"),
            "ITFAIYE": ("İ", "İtfaiye", "#EA580C" if self.theme == "light" else "#FB923C"),
            "POLIS": ("P", "Polis", "#2563EB" if self.theme == "light" else "#60A5FA"),
        }
        badge_font = QFont(painter.font())
        badge_font.setPointSize(8)
        badge_font.setBold(True)
        label_font = QFont(painter.font())
        label_font.setPointSize(8)
        label_font.setBold(True)

        label_visible = self.show_station_labels or self._zoom >= 2.0
        occupied_labels: list[QRectF] = []
        for node in self._stations:
            letter, title, hex_color = station_meta[node["tip"]]
            pt = self._screen_point(int(node["id"]))
            painter.setPen(QPen(QColor(colors["outline"]), 2.0))
            painter.setBrush(QBrush(QColor(hex_color)))
            painter.drawEllipse(pt, 10.5, 10.5)
            painter.setFont(badge_font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(QRectF(pt.x() - 10, pt.y() - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, letter)

            if label_visible:
                text_rect = QRectF(pt.x() + 13, pt.y() - 9, 60, 18)
                if not any(text_rect.adjusted(-3, -2, 3, 2).intersects(other) for other in occupied_labels):
                    occupied_labels.append(text_rect)
                    painter.setFont(label_font)
                    bg = QColor(colors["label_bg"])
                    bg.setAlpha(225)
                    painter.setPen(QPen(QColor(colors["border"]), 1.0))
                    painter.setBrush(QBrush(bg))
                    painter.drawRoundedRect(text_rect, 4, 4)
                    painter.setPen(QColor(colors["text"]))
                    painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, title)

        # 5. Çağrı noktaları
        calls_by_node: dict[int, list[dict]] = {}
        if self.show_calls:
            for call in self.call_records:
                nid = int(call["node_id"])
                if 0 <= nid < n:
                    calls_by_node.setdefault(nid, []).append(call)

        call_clusters: dict[tuple, list[tuple[int, dict]]] = {}
        for node_id, calls in calls_by_node.items():
            pt = self._screen_point(node_id)
            pinned = any(
                int(call["id"]) == self.selected_call_id or node_id == self.last_clicked_node_id
                for call in calls
            )
            cell = (round(pt.x() / 28), round(pt.y() / 28))
            key = ("pinned", node_id) if pinned else ("cell", *cell)
            call_clusters.setdefault(key, []).extend((node_id, call) for call in calls)

        for cluster in call_clusters.values():
            node_ids = [item[0] for item in cluster]
            calls = [item[1] for item in cluster]
            pt = QPointF(
                sum(self._screen_point(node_id).x() for node_id in node_ids) / len(node_ids),
                sum(self._screen_point(node_id).y() for node_id in node_ids) / len(node_ids),
            )
            rep = max(calls, key=lambda c: (float(c["puan"]), -int(c["id"])))
            c_color = QColor(call_palette.get(int(rep["tur"]), PASTEL_ROSE))
            is_selected = any(int(c["id"]) == self.selected_call_id for c in calls)
            is_clicked = any(node_id == self.last_clicked_node_id for node_id in node_ids)

            if is_selected or is_clicked:
                ring_color = QColor(c_color)
                ring_color.setAlpha(155)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(ring_color, 2.2))
                painter.drawEllipse(pt, 10.5, 10.5)

            radius = 9.0 if len(calls) > 1 else 5.5
            painter.setPen(QPen(QColor(colors["outline"]), 1.4))
            painter.setBrush(QBrush(c_color))
            painter.drawEllipse(pt, radius, radius)
            if len(calls) > 1:
                painter.setFont(label_font)
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(QRectF(pt.x() - radius, pt.y() - radius, radius * 2, radius * 2), Qt.AlignmentFlag.AlignCenter, str(len(calls)))

        # 6. Akıcı süzülen ekipler
        veh_font = QFont(painter.font())
        veh_font.setPointSize(7)
        veh_font.setBold(True)
        stationary_slots: dict[int, int] = {}

        for vehicle in self.vehicles:
            vid = int(vehicle["id"])
            durum = vehicle["durum"]
            if durum == MUSAIT and self._zoom < 1.8 and vid != self.selected_vehicle_id:
                continue
            slot = 0
            if durum in (MUSAIT, MUDAHALEDE):
                nid = int(vehicle["mevcut_node_id"])
                slot = stationary_slots.get(nid, 0)
                stationary_slots[nid] = slot + 1

            pt = self.compute_vehicle_screen_point(vehicle, slot)
            self._last_rendered_pos[vid] = pt

            v_color = QColor(state_palette.get(durum, "#16A34A"))
            is_selected = vid == self.selected_vehicle_id

            if is_selected:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(colors["text"]), 2.0))
                painter.drawEllipse(pt, 9.8, 9.8)

            painter.setPen(QPen(QColor(colors["outline"]), 1.3))
            painter.setBrush(QBrush(v_color))
            painter.drawPolygon(QPolygonF([
                QPointF(pt.x(), pt.y() - 6.0),
                QPointF(pt.x() + 5.5, pt.y() + 4.8),
                QPointF(pt.x() - 5.5, pt.y() + 4.8),
            ]))

            code = self.vehicle_codes.get(vid, f"EKP-{vid}")
            if durum != MUSAIT or is_selected:
                painter.setFont(veh_font)
                tag_rect = QRectF(pt.x() + 7, pt.y() - 8, 42, 14)
                tag_bg = QColor(colors["label_bg"])
                tag_bg.setAlpha(230)
                painter.setPen(QPen(v_color, 1.0))
                painter.setBrush(QBrush(tag_bg))
                painter.drawRoundedRect(tag_rect, 3, 3)
                painter.setPen(QColor(colors["text"]))
                painter.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, code)

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._pan_start = event.position()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._ensure_road_cache()
        click_pos = event.position()
        cx, cy = click_pos.x(), click_pos.y()
        best_id = -1
        best_dist = float("inf")
        for idx, base_pt in enumerate(self._screen_points):
            pt = self._transform_base_point(base_pt)
            dx = pt.x() - cx
            dy = pt.y() - cy
            d = dx * dx + dy * dy
            if d < best_dist:
                best_dist = d
                best_id = idx
        if best_id != -1:
            self.last_clicked_node_id = best_id
            self.node_selected.emit(best_id)

    def mouseMoveEvent(self, event):
        if self._pan_start is not None:
            delta = event.position() - self._pan_start
            self._pan_start = event.position()
            self._pan_offset += delta
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._pan_start = None

    def wheelEvent(self, event):
        delta = event.angleDelta().y()
        if not delta:
            event.ignore()
            return
        old_zoom = self._zoom
        new_zoom = max(1.0, min(8.0, old_zoom * (1.15 if delta > 0 else 1.0 / 1.15)))
        if new_zoom == old_zoom:
            event.accept()
            return
        cursor = event.position()
        center = QPointF(self.width() / 2.0, self.height() / 2.0)
        anchored = QPointF(
            (cursor.x() - center.x() - self._pan_offset.x()) / old_zoom,
            (cursor.y() - center.y() - self._pan_offset.y()) / old_zoom,
        )
        self._zoom = new_zoom
        self._pan_offset = QPointF(
            cursor.x() - center.x() - anchored.x() * new_zoom,
            cursor.y() - center.y() - anchored.y() * new_zoom,
        )
        self.update()
        event.accept()


class ScrollableFigureCanvas(FigureCanvasQTAgg):
    """Fare tekerleğini grafik alanının dikey kaydırmasına aktarır."""

    def wheelEvent(self, event):
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is None:
            super().wheelEvent(event)
            return

        pixel_delta = event.pixelDelta().y()
        wheel_delta = event.angleDelta().y()
        movement = -pixel_delta if pixel_delta else int(-wheel_delta * 0.5)
        if movement:
            scroll_bar = parent.verticalScrollBar()
            scroll_bar.setValue(scroll_bar.value() + movement)
        event.accept()


class MetricCard(QFrame):
    """Üst şeritte tek bir operasyon göstergesini sunan ferah özet kartı."""

    def __init__(self, title: str, value: str = "0", parent=None):
        super().__init__(parent)
        self.setObjectName("metricCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(3)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("metricTitle")
        self.value_label = QLabel(value)
        self.value_label.setObjectName("metricValue")
        layout.addWidget(self.title_label)
        layout.addWidget(self.value_label)

    def set_value(self, value: str):
        self.value_label.setText(value)


class ControlPanel(QWidget):
    """112 Acil Çağrı Komuta Merkezi — Operasyon, Ekip Yönetimi ve Performans Analizi."""

    calls_sorted = pyqtSignal(list)

    def __init__(self, map_path: str | Path | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("112 Acil Çağrı Komuta Merkezi")
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        window_width = min(1_700, available.width() - 32) if available is not None else 1_500
        window_height = min(950, available.height() - 48) if available is not None else 860
        self.resize(window_width, window_height)
        self.setMinimumSize(min(1_240, window_width), min(700, window_height))

        self.map_path = Path(map_path) if map_path is not None else DEFAULT_MAP_PATH
        self.theme = "light"  # Varsayılan Açık Tema
        self.worker: BenchmarkWorker | None = None
        self._last_benchmark_results: tuple[list, list] | None = None
        self.engine_error: str | None = None
        self._call_meta: dict[int, dict] = {}
        self._vehicle_codes: dict[int, str] = {}

        # Sürekli simülasyon ve 30 FPS enterpolasyon durumu
        self._is_running: bool = False
        self._tick_interval_ms: int = SPEED_OPTIONS[1][1]
        self._last_frame_ts: float = 0.0
        self._step_glide_start_ts: float = 0.0

        try:
            load_engine()
        except (OSError, FileNotFoundError) as exc:
            self.engine_error = str(exc)

        self.engine = self._create_engine("merge", "knapsack", "astar")
        self._build_vehicle_codes()

        # Simülasyon ve akıcı hareket için birleşik ~30 FPS çerçeve zamanlayıcısı
        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(ANIM_INTERVAL_MS)
        self.anim_timer.timeout.connect(self._on_animation_frame)

        self._build_ui(window_width)
        self._connect_signals()
        self._apply_theme()

        if self.engine_error:
            self._log(f"[Sistem Uyarısı] {self.engine_error}")
        else:
            self._log("[dk 0] 112 Komuta Merkezi hazır. Haritadan kavşak seçin veya örnek çağrı oluşturun.")
            self._sync_ui()

    def _create_engine(self, sort_algo: str, dispatch_algo: str, route_algo: str) -> SimulationEngine:
        return SimulationEngine(
            map_path=self.map_path,
            vehicles_per_station=3,
            dispatch_algo=dispatch_algo,
            sort_algo=sort_algo,
            route_algo=route_algo,
            seed=DEFAULT_SEED,
        )

    def _build_vehicle_codes(self):
        counters = {0: 0, 1: 0, 2: 0}
        self._vehicle_codes.clear()
        for v in self.engine.vehicles:
            counters[v.tur] += 1
            self._vehicle_codes[v.id] = f"{TUR_EKIP_ONEK[v.tur]}-{counters[v.tur]}"

    def _build_ui(self, window_width: int):
        outer = QHBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 14)
        outer.setSpacing(16)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(6)
        outer.addWidget(self.splitter)

        # ==================== SOL: HARİTA ====================
        map_container = QWidget()
        map_layout = QVBoxLayout(map_container)
        map_layout.setContentsMargins(0, 0, 0, 0)
        map_layout.setSpacing(8)

        map_top = QHBoxLayout()
        map_title = QLabel("ANKARA · MERKEZ OPERASYON HARİTASI")
        map_title.setObjectName("mapTitle")
        self.map_click_badge = QLabel("Haritada bir kavşağa tıklayarak yeni çağrı kaydı açabilirsiniz")
        self.map_click_badge.setObjectName("mutedHint")
        map_top.addWidget(map_title)
        map_top.addStretch(1)
        map_top.addWidget(self.map_click_badge)
        map_layout.addLayout(map_top)

        self.map_legend = QLabel(
            "<b>Birimler:</b> "
            '<span style="color:#16A34A">● H Hastane</span> &nbsp;'
            '<span style="color:#EA580C">● İ İtfaiye</span> &nbsp;'
            '<span style="color:#2563EB">● P Polis</span> &nbsp;│&nbsp; '
            "<b>Ekip Durumu:</b> "
            '<span style="color:#16A34A">▲ Müsait</span> &nbsp;'
            '<span style="color:#0284C7">▲ İntikalde</span> &nbsp;'
            '<span style="color:#D97706">▲ Müdahalede</span> &nbsp;'
            '<span style="color:#8B5F8D">▲ Merkeze Dönüş (kesikli)</span>'
        )
        self.map_legend.setTextFormat(Qt.TextFormat.RichText)
        self.map_legend.setObjectName("mapHint")
        map_layout.addWidget(self.map_legend)

        map_layers = QHBoxLayout()
        map_layers.setSpacing(10)
        self.local_roads_check = QCheckBox("Ara sokaklar")
        self.station_labels_check = QCheckBox("Merkez adları")
        self.calls_layer_check = QCheckBox("Çağrılar")
        self.calls_layer_check.setChecked(True)
        self.local_roads_check.setToolTip("Kapalıyken ara sokaklar yakınlaştırınca görünür.")
        self.station_labels_check.setToolTip("Sağlık, itfaiye ve polis merkezlerinin adlarını gösterir.")
        self.calls_layer_check.setToolTip("Çağrı işaretlerini gösterir veya gizler.")
        map_layers.addWidget(self.local_roads_check)
        map_layers.addWidget(self.station_labels_check)
        map_layers.addWidget(self.calls_layer_check)
        map_layers.addStretch(1)
        map_layers.addWidget(QLabel("Tekerlek: yakınlaştır · Sağ tuş: taşı"))
        map_layout.addLayout(map_layers)

        self.map_widget = CachedMapWidget(str(self.map_path))
        self.map_widget.vehicle_codes = self._vehicle_codes
        self.map_widget.setMinimumSize(560, 580)
        self.local_roads_check.toggled.connect(self.map_widget.set_local_roads_visible)
        self.station_labels_check.toggled.connect(self.map_widget.set_station_labels_visible)
        self.calls_layer_check.toggled.connect(self.map_widget.set_calls_visible)
        map_layout.addWidget(self.map_widget, 1)
        self.splitter.addWidget(map_container)

        # ==================== SAĞ: FERAH KOMUTA PANELİ ====================
        panel = QWidget()
        root = QVBoxLayout(panel)
        root.setContentsMargins(8, 0, 0, 0)
        root.setSpacing(12)

        # Üst Başlık + Minimal Güneş/Ay İkon Anahtarı
        header = QHBoxLayout()
        heading = QLabel("112 KOMUTA MERKEZİ")
        heading.setObjectName("panelHeading")
        self.theme_switch = SunMoonSwitch()
        header.addWidget(heading)
        header.addStretch(1)
        header.addWidget(self.theme_switch)
        root.addLayout(header)

        # Tek Satırlık Kurumsal Özet Kartları
        cards_row = QHBoxLayout()
        cards_row.setSpacing(8)
        total_teams = len(self.engine.vehicles)
        self.card_clock = MetricCard("Sanal Saat", "0 dk")
        self.card_pending = MetricCard("Bekleyen Çağrı", "0")
        self.card_active = MetricCard("Aktif Müdahale", "0")
        self.card_done = MetricCard("Tamamlanan", "0")
        self.card_teams = MetricCard("Müsait Ekip", f"{total_teams}/{total_teams}")
        for card in (self.card_clock, self.card_pending, self.card_active, self.card_done, self.card_teams):
            cards_row.addWidget(card, 1)
        root.addLayout(cards_row)

        # Sade Kontrol Çubuğu
        ctrl_card = QFrame()
        ctrl_card.setObjectName("subtleCard")
        ctrl_row = QHBoxLayout(ctrl_card)
        ctrl_row.setContentsMargins(10, 8, 10, 8)
        ctrl_row.setSpacing(8)
        self.play_pause_button = QPushButton("Başlat")
        self.play_pause_button.setObjectName("primaryButton")
        self.step_button = QPushButton("1 Dk İlerle")
        self.reset_button = QPushButton("Sıfırla")
        self.speed_combo = QComboBox()
        for label, _ in SPEED_OPTIONS:
            self.speed_combo.addItem(label)
        self.speed_combo.setCurrentIndex(1)
        ctrl_row.addWidget(self.play_pause_button, 2)
        ctrl_row.addWidget(self.step_button, 2)
        ctrl_row.addWidget(self.reset_button, 1)
        ctrl_row.addWidget(self.speed_combo, 2)
        root.addWidget(ctrl_card)

        # 3 Ana Sekme
        self.tabs = QTabWidget()

        # ---------- Sekme 1: Operasyon Merkezi ----------
        op_tab = QWidget()
        op_layout = QVBoxLayout(op_tab)
        op_layout.setContentsMargins(14, 14, 14, 14)
        op_layout.setSpacing(12)

        # Çağrı Kayıt Şeridi (iç içe kutu karmaşası olmadan sade kart)
        create_card = QFrame()
        create_card.setObjectName("subtleCard")
        create_v = QVBoxLayout(create_card)
        create_v.setContentsMargins(12, 10, 12, 10)
        create_v.setSpacing(8)

        create_row = QHBoxLayout()
        create_row.setSpacing(8)
        self.call_type_combo = QComboBox()
        self.call_type_combo.addItems(["SAĞLIK", "YANGIN", "ASAYİŞ"])
        self.priority_spin = QSpinBox()
        self.priority_spin.setRange(1, 5)
        self.priority_spin.setValue(4)
        self.priority_spin.setPrefix("Öncelik ")
        self.random_calls_button = QPushButton("Örnek Çağrı Oluştur (+3)")
        self.random_calls_button.setObjectName("primaryButton")
        create_row.addWidget(self.call_type_combo, 2)
        create_row.addWidget(self.priority_spin, 2)
        create_row.addWidget(self.random_calls_button, 3)
        create_v.addLayout(create_row)

        sub_opts = QHBoxLayout()
        self.show_visited_check = QCheckBox("Taranan düğümleri göster (Dijkstra vs A*)")
        self.show_visited_check.setChecked(False)
        sub_opts.addWidget(self.show_visited_check)
        sub_opts.addStretch(1)
        create_v.addLayout(sub_opts)
        op_layout.addWidget(create_card)

        # İki listeyi ferah alt sekmelere ayır: Aktif Müdahaleler | Atama Bekleyen Çağrılar
        self.call_subtabs = QTabWidget()
        self.call_subtabs.setObjectName("subTabs")

        active_page = QWidget()
        active_v = QVBoxLayout(active_page)
        active_v.setContentsMargins(6, 8, 6, 6)
        self.active_table = QTableWidget(0, 5)
        self.active_table.setHorizontalHeaderLabels(["Çağrı", "Tür", "Öncelik", "Görevli Ekip", "Kalan Süre"])
        self.active_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.active_table.verticalHeader().setVisible(False)
        self.active_table.verticalHeader().setDefaultSectionSize(32)
        self.active_table.setAlternatingRowColors(True)
        self.active_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.active_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        active_v.addWidget(self.active_table)
        self.call_subtabs.addTab(active_page, "Aktif Müdahaleler (0)")

        pending_page = QWidget()
        pending_v = QVBoxLayout(pending_page)
        pending_v.setContentsMargins(6, 8, 6, 6)
        self.pending_table = QTableWidget(0, 5)
        self.pending_table.setHorizontalHeaderLabels(["Çağrı", "Tür", "Öncelik", "Bekleme", "Öncelik Puanı"])
        self.pending_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.pending_table.verticalHeader().setVisible(False)
        self.pending_table.verticalHeader().setDefaultSectionSize(32)
        self.pending_table.setAlternatingRowColors(True)
        self.pending_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.pending_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        pending_v.addWidget(self.pending_table)
        self.call_subtabs.addTab(pending_page, "Atama Bekleyen Çağrılar (0)")

        op_layout.addWidget(self.call_subtabs, 3)

        # Operasyon Kayıtları
        log_title = QLabel("Operasyon Kayıtları")
        log_title.setObjectName("sectionTitle")
        op_layout.addWidget(log_title)
        self.event_log = QListWidget()
        self.event_log.setObjectName("eventLog")
        self.event_log.setAlternatingRowColors(True)
        op_layout.addWidget(self.event_log, 2)

        self.tabs.addTab(op_tab, "Operasyon Merkezi")

        # ---------- Sekme 2: Algoritma & Ekipler ----------
        teams_tab = QWidget()
        teams_layout = QVBoxLayout(teams_tab)
        teams_layout.setContentsMargins(14, 14, 14, 14)
        teams_layout.setSpacing(12)

        algo_title = QLabel("C Çekirdeği Algoritma Yapılandırması")
        algo_title.setObjectName("sectionTitle")
        teams_layout.addWidget(algo_title)

        algo_card = QFrame()
        algo_card.setObjectName("subtleCard")
        algo_form = QFormLayout(algo_card)
        algo_form.setContentsMargins(14, 12, 14, 12)
        algo_form.setVerticalSpacing(10)
        algo_form.setHorizontalSpacing(14)
        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["Merge Sort (Kararlı)", "Heap Sort (Yerinde)"])
        self.dispatch_combo = QComboBox()
        self.dispatch_combo.addItems(["0/1 Knapsack DP (Optimal)", "Greedy (Oran Sezgisel)"])
        self.route_combo = QComboBox()
        self.route_combo.addItems(["A* (Haversine Sezgisel)", "Dijkstra (CSR + Min-Heap)"])
        algo_form.addRow("Öncelik Sıralaması", self.sort_combo)
        algo_form.addRow("Kaynak Atama", self.dispatch_combo)
        algo_form.addRow("Rota Optimizasyonu", self.route_combo)
        teams_layout.addWidget(algo_card)

        team_header = QHBoxLayout()
        team_title = QLabel("Ekip Durum Listesi")
        team_title.setObjectName("sectionTitle")
        team_hint = QLabel("Haritada rotayı vurgulamak için ekibe tıklayın")
        team_hint.setObjectName("mutedHint")
        team_header.addWidget(team_title)
        team_header.addStretch(1)
        team_header.addWidget(team_hint)
        teams_layout.addLayout(team_header)

        self.vehicle_table = QTableWidget(0, 6)
        self.vehicle_table.setHorizontalHeaderLabels(["Ekip", "Birim", "Durum", "Kavşak", "Kalan Süre", "Görev Sayısı"])
        self.vehicle_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.vehicle_table.verticalHeader().setVisible(False)
        self.vehicle_table.verticalHeader().setDefaultSectionSize(34)
        self.vehicle_table.setAlternatingRowColors(True)
        self.vehicle_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.vehicle_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        teams_layout.addWidget(self.vehicle_table, 1)

        self.tabs.addTab(teams_tab, "Algoritma & Ekipler")

        # ---------- Sekme 3: Performans Analizi ----------
        bench_tab = QWidget()
        bench_layout = QVBoxLayout(bench_tab)
        bench_layout.setContentsMargins(14, 14, 14, 14)
        bench_layout.setSpacing(10)

        bench_title = QLabel("C Çekirdeği Sıralama Performans Analizi")
        bench_title.setObjectName("sectionTitle")
        bench_layout.addWidget(bench_title)
        self.benchmark_feedback = QLabel(
            "100–50.000 çağrı kaydı · 5 tekrar ortalaması · Merge Sort ve Heap Sort süre / bellek karşılaştırması."
        )
        self.benchmark_feedback.setObjectName("mutedHint")
        self.benchmark_feedback.setWordWrap(True)
        bench_layout.addWidget(self.benchmark_feedback)

        self.bench_button = QPushButton("Performans Analizini Çalıştır")
        self.bench_button.setObjectName("primaryButton")
        bench_layout.addWidget(self.bench_button)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        bench_layout.addWidget(self.progress)

        self.figure = Figure(figsize=(6.8, 6.8))
        self.canvas = ScrollableFigureCanvas(self.figure)
        self.canvas.setMinimumHeight(700)
        self.chart_scroll = QScrollArea()
        self.chart_scroll.setObjectName("chartScroll")
        self.chart_scroll.setWidgetResizable(True)
        self.chart_scroll.setWidget(self.canvas)
        bench_layout.addWidget(self.chart_scroll, 1)
        ax0 = self.figure.add_subplot(111)
        self._style_axis(ax0)
        ax0.axis("off")
        self.canvas.draw_idle()

        self.tabs.addTab(bench_tab, "Performans Analizi")

        root.addWidget(self.tabs, 1)
        self.splitter.addWidget(panel)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([int(window_width * 0.55), int(window_width * 0.45)])

    def _connect_signals(self):
        self.theme_switch.toggled.connect(self._on_theme_toggled)
        self.play_pause_button.clicked.connect(self.toggle_play_pause)
        self.step_button.clicked.connect(self.step_simulation)
        self.reset_button.clicked.connect(self.reset_simulation)
        self.speed_combo.currentIndexChanged.connect(self._on_speed_changed)
        self.random_calls_button.clicked.connect(self.add_random_batch)
        self.map_widget.node_selected.connect(self.add_map_call)
        self.show_visited_check.toggled.connect(self._on_visited_toggled)
        self.sort_combo.currentIndexChanged.connect(self._on_algo_changed)
        self.dispatch_combo.currentIndexChanged.connect(self._on_algo_changed)
        self.route_combo.currentIndexChanged.connect(self._on_algo_changed)
        self.active_table.itemSelectionChanged.connect(self._active_selection_changed)
        self.pending_table.itemSelectionChanged.connect(self._pending_selection_changed)
        self.vehicle_table.itemSelectionChanged.connect(self._vehicle_selection_changed)
        self.bench_button.clicked.connect(self.run_benchmark)

    # ==================== TEMA ====================
    def toggle_theme(self):
        self.theme_switch.setChecked(not self.theme_switch.isChecked())

    def _on_theme_toggled(self, dark_enabled: bool):
        self.theme = "dark" if dark_enabled else "light"
        self._apply_theme()

    def _apply_theme(self):
        c = THEMES[self.theme]
        self.setStyleSheet(f"""
            QWidget {{ background:{c['app']}; color:{c['text']}; font-size:12.5px; }}
            QSplitter::handle {{ background:{c['border']}; border-radius:3px; }}
            #mapTitle,#panelHeading {{ color:{c['text']}; font-size:16px; font-weight:700; letter-spacing:0.5px; }}
            #sectionTitle {{ color:{c['text']}; font-size:13px; font-weight:700; background:transparent; }}
            #mutedHint {{ color:{c['muted']}; font-size:12px; background:transparent; }}
            #mapHint {{ background:transparent; color:{c['text']}; font-size:12px; padding:2px 0; }}
            QFrame#metricCard {{ background:{c['card']}; border:1px solid {c['border']}; border-radius:10px; }}
            QFrame#subtleCard {{ background:{c['subtle_card']}; border:1px solid {c['border']}; border-radius:10px; }}
            #metricTitle {{ background:transparent; color:{c['muted']}; font-size:11px; font-weight:600; }}
            #metricValue {{ background:transparent; color:{c['text']}; font-size:15px; font-weight:700; }}
            QPushButton,QComboBox,QSpinBox {{ background:{c['field']}; color:{c['text']}; padding:6px 11px; border:1px solid {c['border']}; border-radius:7px; min-height:26px; }}
            QPushButton:hover {{ background:{c['header']}; }}
            QPushButton#primaryButton {{ background:{c['accent']}; border-color:{c['accent']}; color:#FFFFFF; font-weight:700; }}
            QPushButton#primaryButton:hover {{ background:{c['accent_hover']}; border-color:{c['accent_hover']}; }}
            QTableWidget,QListWidget {{ background:{c['panel']}; alternate-background-color:{c['alternate']}; gridline-color:{c['grid']}; border:1px solid {c['border']}; border-radius:8px; selection-background-color:{c['selection']}; selection-color:{c['text']}; }}
            QTableWidget::item {{ padding:5px; }}
            QListWidget#eventLog::item {{ padding:5px 8px; }}
            QHeaderView::section {{ background:{c['header']}; color:{c['text']}; padding:7px 6px; border:0; border-bottom:1px solid {c['border']}; font-weight:700; font-size:12px; }}
            QTabWidget::pane {{ border:1px solid {c['border']}; border-radius:10px; top:-1px; background:{c['panel']}; }}
            QTabBar::tab {{ background:{c['field']}; color:{c['muted']}; padding:8px 15px; margin-right:5px; border:1px solid {c['border']}; border-bottom:0; border-top-left-radius:8px; border-top-right-radius:8px; }}
            QTabBar::tab:selected {{ background:{c['panel']}; color:{c['text']}; font-weight:700; }}
            QTabWidget#subTabs::pane {{ border:1px solid {c['border']}; border-radius:8px; background:{c['panel']}; }}
            QTabWidget#subTabs QTabBar::tab {{ padding:6px 12px; font-size:12px; }}
            QProgressBar {{ border:1px solid {c['border']}; border-radius:6px; text-align:center; background:{c['field']}; color:{c['text']}; }}
            QProgressBar::chunk {{ background:{c['accent']}; border-radius:5px; }}
            QCheckBox {{ background:transparent; spacing:7px; color:{c['text']}; }}
            #chartScroll {{ background:{c['panel']}; border:0; }}
        """)
        self.map_widget.set_theme(self.theme)
        self.figure.set_facecolor(c["chart_fig"])
        if self._last_benchmark_results is not None:
            self._draw_benchmark(*self._last_benchmark_results)
        else:
            for axis in self.figure.axes:
                self._style_axis(axis)
            self.canvas.draw_idle()
        self._sync_ui()

    # ==================== AKICI ANİMASYON & SİMÜLASYON ====================
    def _log(self, message: str):
        self.event_log.insertItem(0, message)
        while self.event_log.count() > 120:
            self.event_log.takeItem(self.event_log.count() - 1)

    def _on_speed_changed(self, index: int):
        if 0 <= index < len(SPEED_OPTIONS):
            self._tick_interval_ms = SPEED_OPTIONS[index][1]

    def _on_visited_toggled(self, checked: bool):
        self.map_widget.show_visited = bool(checked)
        self.map_widget.update()

    def _on_algo_changed(self):
        sort_key = "merge" if self.sort_combo.currentIndex() == 0 else "heap"
        dispatch_key = "knapsack" if self.dispatch_combo.currentIndex() == 0 else "greedy"
        route_key = "astar" if self.route_combo.currentIndex() == 0 else "dijkstra"
        self.engine.set_sort_algo(sort_key)
        self.engine.set_dispatch_algo(dispatch_key)
        self.engine.set_route_algo(route_key)
        self._log(
            f"[dk {self.engine.now}] Algoritma seçimi güncellendi: "
            f"{sort_key.upper()} · {dispatch_key.upper()} · {route_key.upper()}"
        )

    def toggle_play_pause(self):
        if self.engine_error:
            return
        if self._is_running:
            self.pause_simulation()
        else:
            self.start_simulation()

    def start_simulation(self):
        if self.engine_error:
            return
        if not self.engine.pending and not self.engine._active:
            self.add_random_batch()
            if self.engine.now == 0:
                self._execute_tick()
        self.map_widget.step_glide_active = False
        self._is_running = True
        self._last_frame_ts = time.perf_counter()
        if not self.anim_timer.isActive():
            self.anim_timer.start()
        self.play_pause_button.setText("Duraklat")

    def pause_simulation(self):
        """Simülasyonu duraklatır; ekipler haritada bulundukları ara noktada sabit kalır."""
        self._is_running = False
        self.map_widget.step_glide_active = False
        self.anim_timer.stop()
        self.play_pause_button.setText("Başlat")
        self.map_widget.update()

    def _on_animation_frame(self):
        now = time.perf_counter()
        if self._is_running:
            dt_ms = max(0.0, (now - self._last_frame_ts) * 1000.0)
            self._last_frame_ts = now
            phase = self.map_widget.tick_phase + (dt_ms / float(self._tick_interval_ms))
            while phase >= 1.0:
                phase -= 1.0
                self._execute_tick()
            self.map_widget.tick_phase = phase
            self.map_widget.update()
        elif self.map_widget.step_glide_active:
            elapsed_ms = (now - self._step_glide_start_ts) * 1000.0
            alpha = min(1.0, elapsed_ms / float(STEP_GLIDE_MS))
            self.map_widget.step_glide_alpha = alpha
            self.map_widget.update()
            if alpha >= 1.0:
                self.map_widget.step_glide_active = False
                self.anim_timer.stop()

    def step_simulation(self):
        """Simülasyonu 1 sanal dakika ilerletir ve ekipleri yeni konumlarına yumuşakça kaydırır."""
        if self.engine_error:
            return
        if self._is_running:
            self.pause_simulation()
        prev_positions = self.map_widget.snapshot_vehicle_positions()
        self.map_widget.tick_phase = 0.0
        self._execute_tick()
        if prev_positions:
            self.map_widget.prev_vehicle_screen_pos = prev_positions
            self.map_widget.step_glide_active = True
            self.map_widget.step_glide_alpha = 0.0
            self._step_glide_start_ts = time.perf_counter()
            if not self.anim_timer.isActive():
                self.anim_timer.start()

    def _execute_tick(self):
        try:
            new_events = self.engine.tick()
            self._record_events(new_events)
            self._sync_ui()
            self.calls_sorted.emit(list(self.engine.pending))
        except Exception as exc:
            self.pause_simulation()
            self._log(f"[Sistem Hatası] Simülasyon adımı başarısız: {exc}")

    def reset_simulation(self):
        self.pause_simulation()
        sort_key = "merge" if self.sort_combo.currentIndex() == 0 else "heap"
        dispatch_key = "knapsack" if self.dispatch_combo.currentIndex() == 0 else "greedy"
        route_key = "astar" if self.route_combo.currentIndex() == 0 else "dijkstra"
        self.engine = self._create_engine(sort_key, dispatch_key, route_key)
        self._build_vehicle_codes()
        self._call_meta.clear()
        self.map_widget.vehicle_codes = self._vehicle_codes
        self.map_widget.selected_call_id = None
        self.map_widget.selected_vehicle_id = None
        self.map_widget.last_assigned_vehicle_id = None
        self.map_widget.last_clicked_node_id = None
        self.map_widget.tick_phase = 0.0
        self.map_widget.step_glide_active = False
        self.event_log.clear()
        self._log("[dk 0] Operasyon ekranı sıfırlandı. Tüm ekipler merkezlerinde müsait.")
        self._sync_ui()

    def add_random_batch(self):
        if len(self.engine.pending) >= MAX_CALL_COUNT:
            return
        added = self.engine.add_random_calls(3)
        for c in added:
            self._call_meta[c["id"]] = c
        self.engine._prioritize()
        self._log(f"[dk {self.engine.now}] 3 örnek acil çağrı oluşturuldu (bekleyen çağrı: {len(self.engine.pending)}).")
        self._sync_ui()

    def add_map_call(self, node_id: int):
        if len(self.engine.pending) >= MAX_CALL_COUNT:
            return
        tur = self.call_type_combo.currentIndex()
        prio = self.priority_spin.value()
        call = self.engine.add_call(node_id, tur, prio)
        self._call_meta[call["id"]] = call
        self.engine._prioritize()
        self.map_widget.selected_call_id = call["id"]
        self.map_click_badge.setText(f"Son kayıt: Çağrı #{call['id']} · {TUR_ADLARI[tur]} (Kavşak {node_id})")
        self._log(
            f"[dk {self.engine.now}] Çağrı #{call['id']} ({TUR_ADLARI[tur]}, Öncelik {prio}) "
            f"Kavşak {node_id} konumunda açıldı."
        )
        self._sync_ui()

    def _record_events(self, events: list[dict]):
        route_label = "A*" if self.engine.route_algo == "astar" else "Dijkstra"
        vehicles_by_id = {v.id: v for v in self.engine.vehicles}
        for ev in events:
            vid = ev["arac_id"]
            code = self._vehicle_codes.get(vid, f"EKP-{vid}")
            yeni = ev["yeni"]
            cid = ev["ihbar_id"]
            t = ev["tick"]
            v = vehicles_by_id.get(vid)
            call_tur = TUR_ADLARI.get(self._call_meta[cid]["tur"], "") if cid in self._call_meta else ""

            if yeni == YOLDA and cid is not None:
                self.map_widget.last_assigned_vehicle_id = vid
                eta = v.toplam_sure if v is not None else 0
                self._log(f"[dk {t}] Çağrı #{cid} ({call_tur}) için {code} ekibi yönlendirildi ({route_label}, {eta} dk).")
            elif yeni == MUDAHALEDE and cid is not None:
                dur = v.toplam_sure if v is not None else 0
                self._log(f"[dk {t}] {code} olay yerine ulaştı; Çağrı #{cid} müdahalesi başladı ({dur} dk).")
            elif yeni == DONUSTE and cid is not None:
                dur = v.toplam_sure if v is not None else 0
                self._log(f"[dk {t}] {code} Çağrı #{cid} müdahalesini tamamladı; merkeze dönüyor ({dur} dk).")
            elif yeni == MUSAIT:
                self._log(f"[dk {t}] {code} birimine döndü (Müsait).")

    # ==================== ARAYÜZ SENKRONİZASYON ====================
    def _sync_ui(self):
        state = self.engine.get_state()
        stats = state["istatistikler"]
        pending = state["bekleyen_ihbarlar"]
        active = state["aktif_ihbarlar"]
        vehicles = state["araclar"]
        now_tick = state["tick"]

        # Kurumsal özet kartları
        self.card_clock.set_value(f"{now_tick} dk")
        self.card_pending.set_value(str(stats["bekleyen"]))
        self.card_active.set_value(str(stats["aktif"]))
        self.card_done.set_value(str(stats["tamamlanan"]))
        self.card_teams.set_value(f"{stats['musait_arac']}/{stats['arac_sayisi']}")

        # Harita katmanları
        self.map_widget.call_records = pending + active
        self.map_widget.vehicles = vehicles
        self.map_widget.update()

        # Alt sekmeler: Aktif Müdahaleler & Atama Bekleyen Çağrılar
        self.call_subtabs.setTabText(0, f"Aktif Müdahaleler ({len(active)})")
        self.call_subtabs.setTabText(1, f"Atama Bekleyen Çağrılar ({len(pending)})")
        self._show_active_calls(active, vehicles)
        self._show_pending_calls(pending, now_tick)
        self._show_vehicles(vehicles)

    def _show_active_calls(self, active: list[dict], vehicles: list[dict]):
        v_map = {int(v["id"]): v for v in vehicles}
        call_palette = CALL_COLORS_DARK if self.theme == "dark" else CALL_COLORS_LIGHT
        state_palette = VEHICLE_STATE_COLORS_DARK if self.theme == "dark" else VEHICLE_STATE_COLORS_LIGHT

        self.active_table.setRowCount(len(active))
        for row, item in enumerate(active):
            vid = int(item["arac_id"])
            v = v_map.get(vid, {})
            code = self._vehicle_codes.get(vid, f"EKP-{vid}")
            v_durum = v.get("durum", YOLDA)
            kalan = v.get("kalan_sure", 0)
            values = [
                f"#{item['id']}",
                TUR_ADLARI[int(item["tur"])],
                str(item["oncelik"]),
                f"{code} · {VEHICLE_STATE_LABELS.get(v_durum, v_durum)}",
                f"{kalan} dk",
            ]
            for col, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setData(Qt.ItemDataRole.UserRole, (int(item["id"]), vid))
                if col in (0, 2, 4):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 1:
                    cell.setForeground(QColor(call_palette[int(item["tur"])]))
                elif col == 3:
                    cell.setForeground(QColor(state_palette.get(v_durum, "#0284C7")))
                self.active_table.setItem(row, col, cell)

    def _show_pending_calls(self, pending: list[dict], now_tick: int):
        call_palette = CALL_COLORS_DARK if self.theme == "dark" else CALL_COLORS_LIGHT
        self.pending_table.setRowCount(len(pending))
        for row, item in enumerate(pending):
            wait = max(0, now_tick - int(item["gelis_tick"]))
            values = [
                f"#{item['id']}",
                TUR_ADLARI[int(item["tur"])],
                str(item["oncelik"]),
                f"{wait} dk",
                f"{item['puan']:.0f}",
            ]
            for col, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setData(Qt.ItemDataRole.UserRole, int(item["id"]))
                if col in (0, 2, 3, 4):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 1:
                    cell.setForeground(QColor(call_palette[int(item["tur"])]))
                self.pending_table.setItem(row, col, cell)

    def _show_vehicles(self, vehicles: list[dict]):
        state_palette = VEHICLE_STATE_COLORS_DARK if self.theme == "dark" else VEHICLE_STATE_COLORS_LIGHT
        self.vehicle_table.setRowCount(len(vehicles))
        for row, v in enumerate(vehicles):
            vid = int(v["id"])
            code = self._vehicle_codes.get(vid, f"EKP-{vid}")
            call_text = f"Çağrı #{v['atanan_ihbar_id']}" if v["atanan_ihbar_id"] is not None else "—"
            values = [
                code,
                TUR_ADLARI[int(v["tur"])],
                VEHICLE_STATE_LABELS.get(v["durum"], v["durum"]),
                f"Kavşak {v['mevcut_node_id']}",
                f"{v['kalan_sure']} dk" if v["kalan_sure"] > 0 else "—",
                f"{call_text} ({v['tamamlanan_gorev']})",
            ]
            for col, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 2:
                    cell.setForeground(QColor(state_palette.get(v["durum"], "#16A34A")))
                self.vehicle_table.setItem(row, col, cell)

    def _active_selection_changed(self):
        row = self.active_table.currentRow()
        if row < 0 or row >= self.active_table.rowCount():
            return
        item = self.active_table.item(row, 0)
        if item is None:
            return
        meta = item.data(Qt.ItemDataRole.UserRole)
        if meta:
            self.map_widget.selected_call_id, self.map_widget.selected_vehicle_id = meta
            self.map_widget.update()

    def _pending_selection_changed(self):
        row = self.pending_table.currentRow()
        if row < 0 or row >= self.pending_table.rowCount():
            return
        item = self.pending_table.item(row, 0)
        if item is None:
            return
        cid = item.data(Qt.ItemDataRole.UserRole)
        if cid is not None:
            self.map_widget.selected_call_id = int(cid)
            self.map_widget.update()

    def _vehicle_selection_changed(self):
        row = self.vehicle_table.currentRow()
        if row < 0 or row >= len(self.engine.vehicles):
            return
        self.map_widget.selected_vehicle_id = int(self.engine.vehicles[row].id)
        self.map_widget.update()

    # ==================== PERFORMANS ANALİZİ SEKMESİ ====================
    def run_benchmark(self):
        if self.worker is not None and self.worker.isRunning():
            return
        self.worker = BenchmarkWorker(self.engine.node_count, self)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.completed.connect(self._benchmark_done)
        self.worker.failed.connect(self._benchmark_failed)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.bench_button.setEnabled(False)
        self.benchmark_feedback.setText("Performans analizi çalışıyor · ölçümler arka planda alınıyor…")
        self.worker.start()

    def _benchmark_done(self, durations: list, memory: list):
        self._last_benchmark_results = (durations, memory)
        self._draw_benchmark(durations, memory)
        self.chart_scroll.verticalScrollBar().setValue(0)
        self.benchmark_feedback.setText(
            f"5 tekrar ortalaması · 50.000 çağrı kaydı\n"
            f"Süre: Merge Sort {durations[0][-1]:.3f} ms  |  Heap Sort {durations[1][-1]:.3f} ms\n"
            f"Tepe bellek: Merge Sort {memory[0][-1]:.2f} MiB  |  Heap Sort {memory[1][-1]:.2f} MiB"
        )
        self.progress.setVisible(False)
        self.bench_button.setEnabled(True)

    def _draw_benchmark(self, durations: list, memory: list):
        c = THEMES[self.theme]
        self.figure.clear()
        self.figure.set_facecolor(c["chart_fig"])
        time_axis, memory_axis = self.figure.subplots(2, 1)
        self._style_axis(time_axis)
        self._style_axis(memory_axis)

        algorithms = (("Merge Sort", c["merge"]), ("Heap Sort", c["heap"]))
        for index, (name, color) in enumerate(algorithms):
            marker = "o" if index == 0 else "s"
            time_axis.plot(BOYUTLAR_BENCHMARK, durations[index], marker=marker, linewidth=2.2, color=color, label=name)
        time_axis.set_xscale("log")
        time_axis.set_yscale("log")
        time_axis.set_xlabel("Çağrı Kaydı Sayısı (n)")
        time_axis.set_ylabel("Çalışma Süresi (ms)")
        time_axis.set_title("Sıralama Çalışma Süresi (C Çekirdeği)", color=c["chart_text"], pad=9, fontsize=11, fontweight="bold")
        legend = time_axis.legend(facecolor=c["chart_ax"], edgecolor=c["border"])
        for t in legend.get_texts():
            t.set_color(c["chart_text"])

        memory_axis.bar(
            [n * 0.9 for n in BOYUTLAR_BENCHMARK], memory[0],
            color=PASTEL_PINK if self.theme == "light" else PASTEL_ROSE,
            edgecolor=PASTEL_ROSE,
            label=algorithms[0][0],
            width=[n * 0.16 for n in BOYUTLAR_BENCHMARK],
        )
        memory_axis.bar(
            [n * 1.1 for n in BOYUTLAR_BENCHMARK], memory[1],
            color=PASTEL_LAVENDER,
            edgecolor=PASTEL_PLUM,
            label=algorithms[1][0],
            width=[n * 0.16 for n in BOYUTLAR_BENCHMARK],
        )
        memory_axis.set_xscale("log")
        memory_axis.set_xlabel("Çağrı Kaydı Sayısı (n)")
        memory_axis.set_ylabel("Tepe Bellek (MiB)")
        memory_axis.set_title("Tepe Bellek Kullanımı", color=c["chart_text"], pad=9, fontsize=11, fontweight="bold")
        m_legend = memory_axis.legend(facecolor=c["chart_ax"], edgecolor=c["border"])
        for t in m_legend.get_texts():
            t.set_color(c["chart_text"])
        self.figure.subplots_adjust(left=0.13, right=0.97, top=0.93, bottom=0.1, hspace=0.42)
        self.canvas.draw_idle()

    def _style_axis(self, axis):
        c = THEMES[self.theme]
        axis.set_facecolor(c["chart_ax"])
        axis.tick_params(colors=c["chart_text"], labelsize=9)
        axis.xaxis.label.set_color(c["chart_text"])
        axis.yaxis.label.set_color(c["chart_text"])
        axis.grid(True, which="both", color=c["chart_grid"], linestyle="--", alpha=0.85)
        for spine in axis.spines.values():
            spine.set_color(c["border"])

    def _benchmark_failed(self, message: str):
        self.benchmark_feedback.setText(f"Performans analizi başarısız: {message}")
        self.progress.setVisible(False)
        self.bench_button.setEnabled(True)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    panel = ControlPanel()
    panel.show()
    sys.exit(app.exec())
