"""112 Acil Çağrı Simülatörü — Sadeleştirilmiş Kurumsal Komuta Merkezi PyQt6 Arayüzü.

Özellikler:
  - Tek İnce Üst Komuta Şeridi (~48 px): Senaryo seçici, oynatma kontrolleri, canlı durum hapları,
    Güneş/Ay Açık-Koyu tema anahtarı ve tek tıkla sağ panel gizle/göster.
  - Maksimum Harita Alanı (%68): 42.325 düğümlü Merkez Ankara HiDPI QPixmap önbellekli vektör harita,
    harita içi sağ üst yüzer kontrol hapı (Tık Modu: Çağrı / Trafik / Yol Kapat, Katmanlar ▾ menüsü, Zoom),
    ince sismik hasar halkası, 15+ dk SLA gecikme halkası ve 30 FPS süzülen ekipler.
  - Ferah, İç İçe Çerçevesiz 3 Sekmeli Sağ Panel (%32):
      1) Operasyon (Hızlı çağrı, C11 Linear vs Binary #ID Arama, Aktif/Bekleyen geçişi, katlanabilir kayıtlar)
      2) Ekipler & Algoritma (C11 algoritma seçimi + birim filtreli 69 ekip listesi)
      3) Analiz & A/B Kriz (Kriz A/B Kıyaslama Karnesi + 4'lü C11 Feminen Pastel Benchmark Grafikleri)
"""

from __future__ import annotations

import bisect
import ctypes
import math
import random
import sys
import time
import tracemalloc
from pathlib import Path

from PyQt6.QtCore import QLineF, QPointF, QRectF, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QFont,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMenu,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_app.c_bridge import (
    ASTAR,
    BINARY_SEARCH,
    CSRGraph,
    Call,
    DIJKSTRA,
    GREEDY,
    KNAPSACK_DP,
    LINEAR_SEARCH,
    bench_dispatch,
    bench_pathfinding,
    bench_search,
    bench_sort,
    compare_search_call,
    greedy_assign,
    heap_sort,
    knapsack_assign,
    load_engine,
    merge_sort,
)
from python_app.map_viewer import MapWidget, load_map_json
from python_app.scenarios import SCENARIO_CATALOG, apply_scenario_to_engine, run_crisis_ab_comparison
from python_app.simulation import DONUSTE, MUDAHALEDE, MUSAIT, YOLDA, SimulationEngine

BOYUTLAR_BENCHMARK = [100, 1_000, 5_000, 10_000, 50_000]
BOYUTLAR_DISPATCH = [20, 50, 100, 250, 500, 1_000]
BENCHMARK_REPEATS = 5
DEFAULT_SEED = 42
MAX_CALL_COUNT = 50_000
SLA_THRESHOLD_MIN = 15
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
PASTEL_ROSE = "#D87A9E"      # Gül Kurusu
PASTEL_LAVENDER = "#9B7EDE"  # Lavanta Moru
PASTEL_PLUM = "#8B5F8D"      # Mürdüm / Leylak
PASTEL_PINK = "#F2A7C2"      # Yumuşak Pudra Pembe
PASTEL_PEACH = "#F29F8F"     # Şeftali Mercan

THEMES = {
    "light": {
        "app": "#F6F4F9",
        "topbar": "#FFFFFF",
        "panel": "#FFFFFF",
        "card": "#FFFFFF",
        "subtle_card": "#FAF8FC",
        "pill": "#F3EFF8",
        "field": "#FFFFFF",
        "header": "#F2EEF6",
        "alternate": "#FAF8FC",
        "grid": "#EDE7F0",
        "text": "#362738",
        "muted": "#7A6A7E",
        "border": "#E2DBE8",
        "selection": "#F2E8F8",
        "accent": "#9B7EDE",
        "accent_hover": "#8567CC",
        "float_bg": "rgba(255, 255, 255, 232)",
        "outline": "#FFFFFF",
        "label_bg": "#FFFFFF",
        "route_out": "#0284C7",
        "route_ret": "#9B7EDE",
        "visited": "#9B7EDE",
        "chart_fig": "#FFFFFF",
        "chart_ax": "#FFFFFF",
        "chart_grid": "#EDE7F0",
        "chart_text": "#362738",
        "merge": PASTEL_ROSE,
        "heap": PASTEL_LAVENDER,
    },
    "dark": {
        "app": "#11141E",
        "topbar": "#181C2A",
        "panel": "#181C2A",
        "card": "#202537",
        "subtle_card": "#1C2030",
        "pill": "#23283D",
        "field": "#22273B",
        "header": "#262C42",
        "alternate": "#1B2030",
        "grid": "#2D334A",
        "text": "#EFEAF5",
        "muted": "#A098AE",
        "border": "#313850",
        "selection": "#352C4F",
        "accent": "#9B7EDE",
        "accent_hover": "#B197EE",
        "float_bg": "rgba(18, 22, 34, 228)",
        "outline": "#11141E",
        "label_bg": "#202537",
        "route_out": "#38BDF8",
        "route_ret": "#D87A9E",
        "visited": "#B197EE",
        "chart_fig": "#181C2A",
        "chart_ax": "#202537",
        "chart_grid": "#30364E",
        "chart_text": "#EFEAF5",
        "merge": PASTEL_PINK,
        "heap": PASTEL_LAVENDER,
    },
}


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
        row.setContentsMargins(10, 4, 10, 4)
        row.setSpacing(6)
        self.title_label = QLabel(title)
        self.title_label.setObjectName("pillTitle")
        self.value_label = QLabel(value)
        self.value_label.setObjectName("pillValue")
        row.addWidget(self.title_label)
        row.addWidget(self.value_label)

    def set_value(self, value: str):
        self.value_label.setText(value)


class BenchmarkWorker(QThread):
    """4 C11 algoritma çiftinden seçileni arka planda ölçer (Sıralama, Rota, Atama, Arama)."""

    progress = pyqtSignal(int)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, suite_key: str, map_data: dict, parent=None):
        super().__init__(parent)
        self.suite_key = suite_key
        self.map_data = map_data

    def run(self):
        try:
            load_engine()
            if self.suite_key == "sort":
                payload = self._run_sort_suite()
            elif self.suite_key == "route":
                payload = self._run_route_suite()
            elif self.suite_key == "dispatch":
                payload = self._run_dispatch_suite()
            elif self.suite_key == "search":
                payload = self._run_search_suite()
            else:
                raise ValueError(f"Bilinmeyen analiz paketi: {self.suite_key}")
            self.completed.emit(payload)
        except Exception as exc:
            self.failed.emit(str(exc))

    def _run_sort_suite(self) -> dict:
        node_count = max(1, len(self.map_data.get("nodes", [])))
        durations = [[], []]
        memory = [[], []]
        call_bytes = ctypes.sizeof(Call)
        algorithms = ((0, merge_sort), (1, heap_sort))
        total = len(BOYUTLAR_BENCHMARK) * 2
        done = 0
        for n in BOYUTLAR_BENCHMARK:
            rng = random.Random(DEFAULT_SEED)
            source = [
                {
                    "id": i,
                    "node_id": rng.randrange(node_count),
                    "tur": rng.randrange(3),
                    "oncelik": rng.randrange(1, 6),
                    "gelis_tick": rng.randrange(1_000),
                    "puan": float(rng.randrange(1_000)),
                }
                for i in range(n)
            ]
            for algo, sorter in algorithms:
                py_peaks = []
                for _ in range(BENCHMARK_REPEATS):
                    tracemalloc.start()
                    ordered = sorter(source)
                    _, peak = tracemalloc.get_traced_memory()
                    tracemalloc.stop()
                    py_peaks.append(peak)
                    del ordered
                c_runs = [bench_sort(algo, source, repeats=1) for _ in range(BENCHMARK_REPEATS)]
                durations[algo].append(sum(c_runs) / BENCHMARK_REPEATS)
                c_extra = n * call_bytes if algo == 0 else 0
                memory[algo].append((sum(py_peaks) / BENCHMARK_REPEATS + c_extra) / (1024.0 * 1024.0))
                done += 1
                self.progress.emit(int(done * 100 / total))
        return {
            "suite": "sort",
            "xs": list(BOYUTLAR_BENCHMARK),
            "series_a": durations[0],
            "series_b": durations[1],
            "bar_a": memory[0],
            "bar_b": memory[1],
            "label_a": "Merge Sort (Kararlı)",
            "label_b": "Heap Sort (Yerinde)",
            "summary": (
                f"50.000 çağrı · Merge Sort: {durations[0][-1]:.3f} ms ({memory[0][-1]:.2f} MiB)  │  "
                f"Heap Sort: {durations[1][-1]:.3f} ms ({memory[1][-1]:.2f} MiB)"
            ),
        }

    def _run_route_suite(self) -> dict:
        nodes = self.map_data["nodes"]
        edges = self.map_data["edges"]
        graph = CSRGraph(nodes, edges, weight_mode="distance_m", undirected=True)
        rng = random.Random(317)
        n = graph.n
        pairs = []
        while len(pairs) < 6:
            u, v = rng.randrange(n), rng.randrange(n)
            if u != v:
                pairs.append((u, v))
        labels = []
        d_ms_list, a_ms_list = [], []
        d_vis_list, a_vis_list = [], []
        for idx, (u, v) in enumerate(pairs, start=1):
            d_ms, _, d_vis = bench_pathfinding(DIJKSTRA, graph, u, v, repeats=3)
            a_ms, _, a_vis = bench_pathfinding(ASTAR, graph, u, v, repeats=3)
            labels.append(f"Rota-{idx}")
            d_ms_list.append(d_ms)
            a_ms_list.append(a_ms)
            d_vis_list.append(d_vis)
            a_vis_list.append(a_vis)
            self.progress.emit(int(idx * 100 / len(pairs)))
        avg_d = sum(d_ms_list) / len(d_ms_list)
        avg_a = sum(a_ms_list) / len(a_ms_list)
        red = (1.0 - sum(a_vis_list) / max(1, sum(d_vis_list))) * 100.0
        return {
            "suite": "route",
            "labels": labels,
            "series_a": d_ms_list,
            "series_b": a_ms_list,
            "bar_a": d_vis_list,
            "bar_b": a_vis_list,
            "label_a": "Dijkstra (CSR + Min-Heap)",
            "label_b": "A* (Haversine Sezgisel)",
            "summary": (
                f"Merkez Ankara (42.325 düğüm) ortalaması · Dijkstra: {avg_d:.2f} ms  │  "
                f"A*: {avg_a:.2f} ms (%{red:.1f} daha az taranan düğüm)"
            ),
        }

    def _run_dispatch_suite(self) -> dict:
        g_ms_list, d_ms_list = [], []
        gaps = []
        for idx, n in enumerate(BOYUTLAR_DISPATCH, start=1):
            rng = random.Random(2026 + n)
            blocks = max(2, min(20, n // 5))
            cap = blocks * 100
            calls, costs = [], []
            for i in range(n):
                if i < blocks:
                    cost, score = 51, float(51 * 10 + 18)
                elif i < blocks * 3:
                    cost, score = 50, float(50 * 10 + 10)
                else:
                    cost = rng.randint(52, 75)
                    score = float(cost * 8 + rng.randint(0, 15))
                calls.append({"id": i, "node_id": i, "tur": i % 3, "oncelik": (i % 5) + 1, "gelis_tick": 0, "puan": score})
                costs.append(cost)
            reps = 15 if n <= 250 else 6
            g_val, _ = greedy_assign(calls, costs, cap)
            d_val, _ = knapsack_assign(calls, costs, cap)
            gap = ((d_val - g_val) / d_val * 100.0) if d_val > 0 else 0.0
            g_ms_list.append(bench_dispatch(GREEDY, calls, costs, cap, repeats=reps))
            d_ms_list.append(bench_dispatch(KNAPSACK_DP, calls, costs, cap, repeats=reps))
            gaps.append(gap)
            self.progress.emit(int(idx * 100 / len(BOYUTLAR_DISPATCH)))
        return {
            "suite": "dispatch",
            "xs": list(BOYUTLAR_DISPATCH),
            "series_a": g_ms_list,
            "series_b": d_ms_list,
            "bar_a": gaps,
            "label_a": "Greedy — O(n log n)",
            "label_b": "0/1 Knapsack DP — O(n·W)",
            "summary": (
                f"n=1.000 eşzamanlı çağrı · Greedy: {g_ms_list[-1]:.3f} ms  │  "
                f"0/1 Knapsack DP: {d_ms_list[-1]:.3f} ms (Optimal kazanç farkı: %{max(gaps):.1f}'e kadar)"
            ),
        }

    def _run_search_suite(self) -> dict:
        lin_ms_list, bin_ms_list = [], []
        lin_steps_list, bin_steps_list = [], []
        q_count = 200
        for idx, n in enumerate(BOYUTLAR_BENCHMARK, start=1):
            rng = random.Random(DEFAULT_SEED + n)
            calls = [
                {"id": i * 3 + 1, "node_id": i % 1000, "tur": i % 3, "oncelik": (i % 5) + 1, "gelis_tick": 0, "puan": 100.0}
                for i in range(n)
            ]
            rng.shuffle(calls)
            queries = [rng.randrange(n) * 3 + 1 for _ in range(q_count)]
            reps = 15 if n <= 5_000 else 5
            l_ms, l_st = bench_search(LINEAR_SEARCH, calls, queries, repeats=reps)
            b_ms, b_st = bench_search(BINARY_SEARCH, calls, queries, repeats=reps)
            lin_ms_list.append(max(1e-4, l_ms))
            bin_ms_list.append(max(1e-4, b_ms))
            lin_steps_list.append(l_st / float(q_count))
            bin_steps_list.append(b_st / float(q_count))
            self.progress.emit(int(idx * 100 / len(BOYUTLAR_BENCHMARK)))
        speedup = lin_ms_list[-1] / max(bin_ms_list[-1], 1e-6)
        return {
            "suite": "search",
            "xs": list(BOYUTLAR_BENCHMARK),
            "series_a": lin_ms_list,
            "series_b": bin_ms_list,
            "bar_a": lin_steps_list,
            "bar_b": bin_steps_list,
            "label_a": "Linear Search — O(n)",
            "label_b": "Binary Search — O(log n)",
            "summary": (
                f"50.000 kayıt (200 sorgu) · Linear: {lin_ms_list[-1]:.3f} ms ({lin_steps_list[-1]:.0f} adım/sorgu)  │  "
                f"Binary: {bin_ms_list[-1]:.4f} ms ({bin_steps_list[-1]:.1f} adım/sorgu · {speedup:.0f}x hızlı)"
            ),
        }


class CrisisABWorker(QThread):
    """Aynı afet senaryosunu arka planda iki C algoritma kombinasyonuyla koşturur."""

    progress = pyqtSignal(int)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, map_data: dict, scenario_key: str, parent=None):
        super().__init__(parent)
        self.map_data = map_data
        self.scenario_key = scenario_key

    def run(self):
        try:
            load_engine()
            report = run_crisis_ab_comparison(
                map_data=self.map_data,
                scenario_key=self.scenario_key,
                config_a=("heap", "greedy", "dijkstra"),
                config_b=("merge", "knapsack", "astar"),
                max_ticks=60,
                vehicles_per_station=1,
                budget_per_vehicle=12,
                seed=2026,
                progress_cb=self.progress.emit,
            )
            self.completed.emit(report)
        except Exception as exc:
            self.failed.emit(str(exc))


def _interpolate_polyline_with_angle(points: list[QPointF], ratio: float) -> tuple[QPointF, float]:
    """Poligon çizgisi üzerinde yay uzunluğuna göre doğrusal enterpolasyon (lerp) ve yön açısı."""
    default_angle = -math.pi / 2.0
    if not points:
        return QPointF(0.0, 0.0), default_angle
    if len(points) == 1:
        return points[0], default_angle

    seg_lengths: list[float] = []
    total_len = 0.0
    for a, b in zip(points, points[1:]):
        length = math.hypot(b.x() - a.x(), b.y() - a.y())
        seg_lengths.append(length)
        total_len += length

    if total_len <= 1e-9:
        return points[-1], default_angle

    if ratio <= 0.0:
        for a, b, seg_len in zip(points, points[1:], seg_lengths):
            if seg_len > 1e-9:
                return points[0], math.atan2(b.y() - a.y(), b.x() - a.x())
        return points[0], default_angle

    if ratio >= 1.0:
        for a, b, seg_len in reversed(list(zip(points, points[1:], seg_lengths))):
            if seg_len > 1e-9:
                return points[-1], math.atan2(b.y() - a.y(), b.x() - a.x())
        return points[-1], default_angle

    target = ratio * total_len
    acc = 0.0
    for i, seg_len in enumerate(seg_lengths):
        if acc + seg_len >= target or i == len(seg_lengths) - 1:
            local_t = (target - acc) / seg_len if seg_len > 1e-9 else 1.0
            local_t = max(0.0, min(1.0, local_t))
            a, b = points[i], points[i + 1]
            angle = math.atan2(b.y() - a.y(), b.x() - a.x()) if seg_len > 1e-9 else default_angle
            return (
                QPointF(
                    a.x() + (b.x() - a.x()) * local_t,
                    a.y() + (b.y() - a.y()) * local_t,
                ),
                angle,
            )
        acc += seg_len
    return points[-1], default_angle


def _interpolate_polyline(points: list[QPointF], ratio: float) -> QPointF:
    pt, _ = _interpolate_polyline_with_angle(points, ratio)
    return pt


class CachedMapWidget(MapWidget):
    """HiDPI QPixmap önbellekli Merkez Ankara vektör haritası, yüzer minimal kontroller ve 30 FPS 112 katmanı."""

    node_selected = pyqtSignal(int)
    clear_roads_requested = pyqtSignal()

    def __init__(self, json_path: str, map_data: dict | None = None):
        super().__init__(json_path, map_data=map_data)
        self.theme = "light"
        self.map_theme = "light"
        self.now_tick: int = 0
        self.interaction_mode: str = "call"  # 'call' | 'traffic' | 'close'
        self.call_records: list[dict] = []
        self.vehicles: list[dict] = []
        self.road_modifiers: list[dict] = []
        self.disaster_zones: list[dict] = []
        self.vehicle_codes: dict[int, str] = {}
        self.selected_call_id: int | None = None
        self.selected_vehicle_id: int | None = None
        self.last_assigned_vehicle_id: int | None = None
        self.last_clicked_node_id: int | None = None

        # Görünürlük katmanları ("Katmanlar ▾" menüsünden açılıp kapatılabilir)
        self.show_calls: bool = True
        self.show_traffic_layer: bool = True
        self.show_disaster_zones: bool = True
        self.show_sla_rings: bool = True
        self.show_station_labels: bool = False
        self.show_local_roads: bool = False
        self.show_visited: bool = False

        # 30 FPS akıcı ekip hareketi durumu
        self.tick_phase: float = 0.0
        self.step_glide_active: bool = False
        self.step_glide_alpha: float = 1.0
        self.prev_vehicle_world_pos: dict[int, QPointF] = {}
        self.prev_vehicle_screen_pos: dict[int, QPointF] = {}
        self._last_rendered_world_pos: dict[int, QPointF] = {}
        self._last_rendered_pos: dict[int, QPointF] = {}
        self._route_geom_cache: dict[tuple, dict] = {}
        self._batch_lines_cache_key: tuple | None = None
        self._batch_out_lines: list[QLineF] = []
        self._batch_ret_lines: list[QLineF] = []
        self._selected_lines: list[QLineF] = []
        self._selected_durum: str = YOLDA

        self._build_floating_controls()

    def _build_floating_controls(self):
        """Haritanın sağ üst köşesinde asılı duran ince, şeffaf yüzer kontrol hapı."""
        self.floating_bar = QFrame(self)
        self.floating_bar.setObjectName("floatingMapBar")
        row = QHBoxLayout(self.floating_bar)
        row.setContentsMargins(8, 5, 8, 5)
        row.setSpacing(6)

        self.click_mode_combo = QComboBox()
        self.click_mode_combo.addItems(["📍 Tık: Çağrı Aç", "🟠 Tık: Yoğun Trafik (3x)", "⛔ Tık: Yolu Kapat"])
        self.click_mode_combo.setToolTip("Harita üzerinde sol tıklamanın yapacağı işlemi seçin")
        self.click_mode_combo.currentIndexChanged.connect(self._on_click_mode_changed)
        row.addWidget(self.click_mode_combo)

        self.clear_roads_btn = QPushButton("Yolları Aç")
        self.clear_roads_btn.setToolTip("Tüm kapalı yolları ve trafik yoğunluklarını temizle")
        self.clear_roads_btn.setVisible(False)
        self.clear_roads_btn.clicked.connect(self.clear_roads_requested.emit)
        row.addWidget(self.clear_roads_btn)

        # Katmanlar ▾ açılır menüsü
        self.layers_button = QToolButton()
        self.layers_button.setText("Katmanlar ▾")
        self.layers_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.layers_menu = QMenu(self.layers_button)

        self.act_calls = QAction("Acil Çağrılar", self, checkable=True, checked=True)
        self.act_traffic = QAction("Trafik ve Kapalı Yollar", self, checkable=True, checked=True)
        self.act_zones = QAction("Afet Hasar Halkası", self, checkable=True, checked=True)
        self.act_sla = QAction("15+ Dk SLA Uyarı Halkası", self, checkable=True, checked=True)
        self.act_stations = QAction("23 Birim Adı Etiketi", self, checkable=True, checked=False)
        self.act_streets = QAction("Tüm Ara Sokaklar", self, checkable=True, checked=False)
        self.act_visited = QAction("Taranan Düğümler (Dijkstra vs A*)", self, checkable=True, checked=False)

        self.act_calls.toggled.connect(self.set_calls_visible)
        self.act_traffic.toggled.connect(self.set_traffic_layer_visible)
        self.act_zones.toggled.connect(self.set_disaster_zones_visible)
        self.act_sla.toggled.connect(self.set_sla_rings_visible)
        self.act_stations.toggled.connect(self.set_station_labels_visible)
        self.act_streets.toggled.connect(self.set_local_roads_visible)
        self.act_visited.toggled.connect(self.set_visited_visible)

        for act in (
            self.act_calls,
            self.act_traffic,
            self.act_zones,
            self.act_sla,
            self.layers_menu.addSeparator(),
            self.act_stations,
            self.act_streets,
            self.act_visited,
        ):
            if act is not None and not act.isSeparator():
                self.layers_menu.addAction(act)
        self.layers_button.setMenu(self.layers_menu)
        row.addWidget(self.layers_button)

        self.zoom_out_btn = QPushButton("−")
        self.zoom_out_btn.setFixedWidth(28)
        self.zoom_out_btn.setToolTip("Uzaklaştır")
        self.zoom_in_btn = QPushButton("+")
        self.zoom_in_btn.setFixedWidth(28)
        self.zoom_in_btn.setToolTip("Yakınlaştır")
        self.zoom_reset_btn = QPushButton("1:1")
        self.zoom_reset_btn.setToolTip("Görünümü sıfırla (R)")

        self.zoom_in_btn.clicked.connect(lambda: self.zoom_by(1.28))
        self.zoom_out_btn.clicked.connect(lambda: self.zoom_by(1.0 / 1.28))
        self.zoom_reset_btn.clicked.connect(self.reset_camera)

        row.addWidget(self.zoom_out_btn)
        row.addWidget(self.zoom_in_btn)
        row.addWidget(self.zoom_reset_btn)
        self._position_floating_bar()

    def _position_floating_bar(self):
        if hasattr(self, "floating_bar"):
            self.floating_bar.adjustSize()
            fw = self.floating_bar.sizeHint().width()
            self.floating_bar.setGeometry(max(12, self.width() - fw - 14), 12, fw, self.floating_bar.sizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_floating_bar()

    def _on_click_mode_changed(self, idx: int):
        self.interaction_mode = ("call", "traffic", "close")[idx] if 0 <= idx < 3 else "call"
        self.update()

    def set_theme(self, theme: str):
        new_theme = "dark" if theme == "dark" else "light"
        if new_theme != self.theme or self.map_theme != new_theme or self._cache_pixmap is None:
            self.theme = new_theme
            self.map_theme = new_theme
            self._invalidate_cache()
            self.update()

    def _invalidate_cache(self):
        self._cache_dirty = True

    def set_local_roads_visible(self, visible: bool):
        flag = bool(visible)
        if self.show_local_roads != flag or self.force_all_streets != flag:
            self.show_local_roads = flag
            self.force_all_streets = flag
            if self.act_streets.isChecked() != flag:
                self.act_streets.setChecked(flag)
            self._cache_dirty = True
            self.update()

    def set_station_labels_visible(self, visible: bool):
        self.show_station_labels = bool(visible)
        if self.act_stations.isChecked() != self.show_station_labels:
            self.act_stations.setChecked(self.show_station_labels)
        self.update()

    def set_calls_visible(self, visible: bool):
        self.show_calls = bool(visible)
        if self.act_calls.isChecked() != self.show_calls:
            self.act_calls.setChecked(self.show_calls)
        self.update()

    def set_traffic_layer_visible(self, visible: bool):
        self.show_traffic_layer = bool(visible)
        self.update()

    def set_disaster_zones_visible(self, visible: bool):
        self.show_disaster_zones = bool(visible)
        self.update()

    def set_sla_rings_visible(self, visible: bool):
        self.show_sla_rings = bool(visible)
        self.update()

    def set_visited_visible(self, visible: bool):
        self.show_visited = bool(visible)
        if self.act_visited.isChecked() != self.show_visited:
            self.act_visited.setChecked(self.show_visited)
        self.update()

    def focus_node(self, node_id: int, min_zoom: float = 2.6):
        if 0 <= node_id < len(self.world_pts):
            self.focus_world_point(self.world_pts[node_id], min_zoom=min_zoom)

    def snapshot_vehicle_positions(self) -> dict[int, QPointF]:
        self.prev_vehicle_world_pos = dict(self._last_rendered_world_pos)
        return dict(self._last_rendered_pos)

    def _get_cached_route_geom(self, vehicle: dict) -> dict | None:
        """Aracın rota poligonunu, yay uzunluğu tablosunu ve QLineF segmentlerini tick başına tek kez önbellekler."""
        route = vehicle.get("route_nodes", [])
        if len(route) < 2:
            return None
        key = (int(vehicle["id"]), len(route), int(route[0]), int(route[-1]), int(route[len(route) // 2]))
        geom = self._route_geom_cache.get(key)
        if geom is not None:
            return geom

        n = len(self.world_pts)
        pts = [self.world_pts[nid] for nid in route if 0 <= nid < n]
        if len(pts) < 2:
            return None

        cum: list[float] = [0.0]
        angles: list[float] = []
        lines: list[QLineF] = []
        total = 0.0
        default_angle = -math.pi / 2.0
        for a, b in zip(pts, pts[1:]):
            dx = b.x() - a.x()
            dy = b.y() - a.y()
            seg = math.hypot(dx, dy)
            total += seg
            cum.append(total)
            angles.append(math.atan2(dy, dx) if seg > 1e-9 else default_angle)
            lines.append(QLineF(a, b))

        if len(self._route_geom_cache) > 256:
            self._route_geom_cache.clear()
        geom = {"key": key, "pts": pts, "cum": cum, "angles": angles, "total": total, "lines": lines}
        self._route_geom_cache[key] = geom
        return geom

    @staticmethod
    def _eval_route_geom(geom: dict, ratio: float) -> tuple[QPointF, float]:
        """Önbellekli rota üzerinde O(log L) ikili aramayla konum ve yön açısı hesaplar."""
        pts = geom["pts"]
        angles = geom["angles"]
        total = geom["total"]
        if total <= 1e-9:
            return pts[-1], -math.pi / 2.0
        if ratio <= 0.0:
            return pts[0], angles[0]
        if ratio >= 1.0:
            return pts[-1], angles[-1]

        cum = geom["cum"]
        target = ratio * total
        idx = max(0, min(len(angles) - 1, bisect.bisect_right(cum, target) - 1))
        seg_start = cum[idx]
        seg_len = cum[idx + 1] - seg_start
        local_t = (target - seg_start) / seg_len if seg_len > 1e-9 else 1.0
        a, b = pts[idx], pts[idx + 1]
        return (
            QPointF(a.x() + (b.x() - a.x()) * local_t, a.y() + (b.y() - a.y()) * local_t),
            angles[idx],
        )

    def compute_vehicle_world_state(
        self, vehicle: dict, eff_scale: float, station_slot: int = 0
    ) -> tuple[QPointF, float]:
        n = len(self.world_pts)
        vid = int(vehicle["id"])
        durum = vehicle.get("durum")
        toplam = int(vehicle.get("toplam_sure", 0))
        kalan = int(vehicle.get("kalan_sure", 0))
        up_angle = -math.pi / 2.0

        if durum in (YOLDA, DONUSTE) and toplam > 0:
            geom = self._get_cached_route_geom(vehicle)
            if geom is not None:
                if self.step_glide_active and vid in self.prev_vehicle_world_pos:
                    target_ratio = max(0.0, min(1.0, (toplam - kalan) / float(toplam)))
                    target_pt, angle = self._eval_route_geom(geom, target_ratio)
                    start_pt = self.prev_vehicle_world_pos[vid]
                    a = self.step_glide_alpha
                    blended = QPointF(
                        start_pt.x() + (target_pt.x() - start_pt.x()) * a,
                        start_pt.y() + (target_pt.y() - start_pt.y()) * a,
                    )
                    if math.hypot(target_pt.x() - start_pt.x(), target_pt.y() - start_pt.y()) > 1e-6:
                        angle = math.atan2(target_pt.y() - start_pt.y(), target_pt.x() - start_pt.x())
                    return blended, angle
                ratio = max(0.0, min(1.0, ((toplam - kalan) + self.tick_phase) / float(toplam)))
                return self._eval_route_geom(geom, ratio)

        nid = int(vehicle.get("mevcut_node_id", 0))
        base = self.world_pts[nid] if 0 <= nid < n else QPointF(0.0, 0.0)
        inv_s = 1.0 / max(eff_scale, 1e-6)
        if durum == MUSAIT:
            dx_px = (station_slot - 1) * 14.0
            dy_px = 17.0
        else:
            dx_px = ((station_slot % 3) - 1) * 9.0 if station_slot > 0 else 0.0
            dy_px = (station_slot // 3) * 9.0 if station_slot > 0 else 0.0
        target_pt = QPointF(base.x() + dx_px * inv_s, base.y() + dy_px * inv_s)

        if self.step_glide_active and vid in self.prev_vehicle_world_pos:
            start_pt = self.prev_vehicle_world_pos[vid]
            a = self.step_glide_alpha
            return (
                QPointF(
                    start_pt.x() + (target_pt.x() - start_pt.x()) * a,
                    start_pt.y() + (target_pt.y() - start_pt.y()) * a,
                ),
                up_angle,
            )
        return target_pt, up_angle

    def compute_vehicle_screen_point(self, vehicle: dict, station_slot: int = 0) -> QPointF:
        eff_scale, ox, oy = self._base_transform_params()
        wp, _ = self.compute_vehicle_world_state(vehicle, eff_scale, station_slot)
        return QPointF(ox + wp.x() * eff_scale, oy + wp.y() * eff_scale)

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

    def _draw_bottom_bar_and_scale(self, painter: QPainter, eff_scale: float):
        is_dark = self.theme == "dark"
        bg_col = QColor(15, 19, 29, 224) if is_dark else QColor(255, 255, 255, 234)
        border_col = QColor("#2D364D" if is_dark else "#DDD4E8")
        text_col = QColor("#EFEAF5" if is_dark else "#362738")

        # Sol Alt: Tek satırlık zarif adres veya sade birim özeti
        if 0 <= self.hover_node < len(self.nodes):
            n = self.nodes[self.hover_node]
            street = n.get("name") or n.get("resolved_street") or f"Kavşak #{n['id']}"
            tip = n.get("tip", "")
            tip_badge = f" [{tip}]" if tip in ("HASTANE", "ITFAIYE", "POLIS") else ""
            mode_hint = (
                "Çağrı Aç"
                if self.interaction_mode == "call"
                else ("3x Yoğun Trafik" if self.interaction_mode == "traffic" else "Yolu Kapat")
            )
            msg = f"📍 {street}{tip_badge}  ·  Kavşak #{n['id']}  ·  Sol Tık: {mode_hint}"
        else:
            road_note = f"  ·  Kapalı/Yoğun Yol: {len(self.road_modifiers)}" if self.road_modifiers else ""
            msg = (
                f"● H Hastane   ● İ İtfaiye   ● P Polis   │   "
                f"42.325 Kavşak · {len(self.centers)} Birim · {self.zoom:.1f}x{road_note}"
            )

        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        msg_w = min(self.width() - 175.0, painter.fontMetrics().horizontalAdvance(msg) + 24.0)
        if msg_w > 90.0:
            bot_rect = QRectF(12.0, self.height() - 38.0, msg_w, 26.0)
            painter.setPen(QPen(border_col, 1.0))
            painter.setBrush(QBrush(bg_col))
            painter.drawRoundedRect(bot_rect, 6.0, 6.0)
            painter.setPen(text_col)
            painter.drawText(bot_rect, Qt.AlignmentFlag.AlignCenter, msg)

        # Sağ Alt: Dinamik Ölçek Çubuğu
        px_per_meter = eff_scale * self.world_units_per_meter
        if px_per_meter > 0:
            chosen_m = 1000
            for step_m in (50, 100, 200, 500, 1000, 2000, 5000):
                if 55 <= step_m * px_per_meter <= 155:
                    chosen_m = step_m
                    break
            bar_px = chosen_m * px_per_meter
            label = f"{chosen_m // 1000} km" if chosen_m >= 1000 else f"{chosen_m} m"
            box_w = bar_px + 24.0
            s_rect = QRectF(self.width() - box_w - 12.0, self.height() - 40.0, box_w, 28.0)
            painter.setPen(QPen(border_col, 1.0))
            painter.setBrush(QBrush(bg_col))
            painter.drawRoundedRect(s_rect, 6.0, 6.0)

            x1 = s_rect.left() + 12.0
            x2 = x1 + bar_px
            y = s_rect.bottom() - 7.0
            painter.setPen(QPen(text_col, 1.8))
            painter.drawLine(QPointF(x1, y), QPointF(x2, y))
            painter.drawLine(QPointF(x1, y - 4.0), QPointF(x1, y))
            painter.drawLine(QPointF(x2, y - 4.0), QPointF(x2, y))
            painter.setFont(QFont("Segoe UI", 7, QFont.Weight.Bold))
            painter.drawText(QRectF(x1, s_rect.top() + 2.0, bar_px, 13.0), Qt.AlignmentFlag.AlignCenter, label)

    def paintEvent(self, event):
        if self._cache_pixmap is None or self._cache_dirty:
            self._render_base_map_to_cache()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        eff_scale, ox, oy = self._base_transform_params()
        m = self.CACHE_MARGIN
        ratio = eff_scale / max(self._cache_scale, 1e-9)
        pal = self.MAP_PALETTES.get(self.map_theme, self.MAP_PALETTES["light"])

        # 1. HiDPI Vektör Harita Önbelleği
        if abs(ratio - 1.0) < 1e-6 and abs(ox - self._cache_ox) < 0.5 and abs(oy - self._cache_oy) < 0.5:
            painter.drawPixmap(-m, -m, self._cache_pixmap)
        else:
            painter.fillRect(self.rect(), QColor(pal["bg"]))
            target_rect = QRectF(
                ox - (self._cache_ox + m) * ratio,
                oy - (self._cache_oy + m) * ratio,
                self._cache_cw * ratio,
                self._cache_ch * ratio,
            )
            painter.drawPixmap(
                target_rect,
                self._cache_pixmap,
                QRectF(0, 0, self._cache_pixmap.width(), self._cache_pixmap.height()),
            )

        colors = THEMES[self.theme]
        call_palette = CALL_COLORS_DARK if self.theme == "dark" else CALL_COLORS_LIGHT
        state_palette = VEHICLE_STATE_COLORS_DARK if self.theme == "dark" else VEHICLE_STATE_COLORS_LIGHT
        n = len(self.world_pts)
        w_bound, h_bound = float(self.width()), float(self.height())
        px_per_meter = eff_scale * self.world_units_per_meter

        def to_screen(nid: int) -> QPointF:
            wp = self.world_pts[nid]
            return QPointF(ox + wp.x() * eff_scale, oy + wp.y() * eff_scale)

        # 2. İnce ve Göz Yormayan Sismik / Afet Hasar Halkası (zoom=3x+'ta bile <0.3 ms)
        if self.show_disaster_zones and self.disaster_zones and px_per_meter > 0:
            view_rect = QRectF(self.rect())
            for zone in self.disaster_zones:
                z_wp = self._geo_to_world(float(zone["lat"]), float(zone["lon"]))
                z_sp = QPointF(ox + z_wp.x() * eff_scale, oy + z_wp.y() * eff_scale)
                r_in = float(zone["inner_radius_m"]) * px_per_meter
                r_out = float(zone["outer_radius_m"]) * px_per_meter
                if not QRectF(z_sp.x() - r_out, z_sp.y() - r_out, 2 * r_out, 2 * r_out).intersects(view_rect):
                    continue
                z_col = QColor(zone.get("color", "#E11D48"))

                outer_fill = QColor(z_col.red(), z_col.green(), z_col.blue(), 14 if self.theme == "light" else 20)
                inner_fill = QColor(z_col.red(), z_col.green(), z_col.blue(), 22 if self.theme == "light" else 30)
                outer_pen = QPen(QColor(z_col.red(), z_col.green(), z_col.blue(), 75), 1.0, Qt.PenStyle.DotLine)
                inner_pen = QPen(QColor(z_col.red(), z_col.green(), z_col.blue(), 125), 1.2, Qt.PenStyle.DashLine)

                painter.setPen(outer_pen)
                painter.setBrush(QBrush(outer_fill))
                painter.drawEllipse(z_sp, r_out, r_out)

                painter.setPen(inner_pen)
                painter.setBrush(QBrush(inner_fill))
                painter.drawEllipse(z_sp, r_in, r_in)

        # 3. Dinamik Trafik (Turuncu) ve Kapalı Yollar (Kırmızı Kesikli) Katmanı
        if self.show_traffic_layer and self.road_modifiers:
            congested_path = QPainterPath()
            closed_path = QPainterPath()
            closed_midpoints: list[QPointF] = []
            for item in self.road_modifiers:
                u, v = int(item["u"]), int(item["v"])
                if not (0 <= u < n and 0 <= v < n):
                    continue
                p1, p2 = to_screen(u), to_screen(v)
                mult = float(item["carpan"])
                if mult <= 0.0:
                    closed_path.moveTo(p1)
                    closed_path.lineTo(p2)
                    closed_midpoints.append(QPointF((p1.x() + p2.x()) * 0.5, (p1.y() + p2.y()) * 0.5))
                else:
                    congested_path.moveTo(p1)
                    congested_path.lineTo(p2)

            painter.setBrush(Qt.BrushStyle.NoBrush)
            if not congested_path.isEmpty():
                painter.setPen(QPen(QColor(245, 158, 11, 200), 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                painter.drawPath(congested_path)
            if not closed_path.isEmpty():
                painter.setPen(QPen(QColor(225, 29, 72, 225), 3.2, Qt.PenStyle.DashLine, Qt.PenCapStyle.RoundCap))
                painter.drawPath(closed_path)
                if self.zoom >= 1.5:
                    painter.setPen(QPen(QColor("#FFFFFF"), 1.2))
                    painter.setBrush(QBrush(QColor("#E11D48")))
                    for mp in closed_midpoints[:40]:
                        painter.drawEllipse(mp, 4.0, 4.0)

        # 4. Opsiyonel Taranan Düğümler (Tek C++ drawPoints çağrısıyla sıfır kasma)
        if self.show_visited:
            vis_vehicle = self._visited_target_vehicle()
            if vis_vehicle is not None:
                vis_ids = vis_vehicle.get("visited_nodes", [])
                if vis_ids:
                    vis_color = QColor(colors["visited"])
                    vis_color.setAlpha(115 if self.theme == "light" else 135)
                    painter.setPen(QPen(vis_color, 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
                    painter.drawPoints(QPolygonF([to_screen(nid) for nid in vis_ids if 0 <= nid < n]))

        # 5. Aktif Ekip Rotaları (Dünya koordinatında önbellekli QLineF dizisi + tek C++ drawLines çağrısı)
        active_route_keys: list[tuple] = []
        active_geoms: list[tuple[int, str, dict]] = []
        for vehicle in self.vehicles:
            durum = vehicle.get("durum")
            if durum not in (YOLDA, DONUSTE):
                continue
            geom = self._get_cached_route_geom(vehicle)
            if geom is not None:
                vid = int(vehicle["id"])
                active_route_keys.append((vid, durum, geom["key"]))
                active_geoms.append((vid, durum, geom))

        batch_sig = (self.selected_vehicle_id, tuple(active_route_keys))
        if batch_sig != self._batch_lines_cache_key:
            self._batch_lines_cache_key = batch_sig
            out_lines: list[QLineF] = []
            ret_lines: list[QLineF] = []
            sel_lines: list[QLineF] = []
            sel_durum = YOLDA
            for vid, durum, geom in active_geoms:
                if vid == self.selected_vehicle_id:
                    sel_lines = geom["lines"]
                    sel_durum = durum
                elif durum == YOLDA:
                    out_lines.extend(geom["lines"])
                else:
                    ret_lines.extend(geom["lines"])
            self._batch_out_lines = out_lines
            self._batch_ret_lines = ret_lines
            self._selected_lines = sel_lines
            self._selected_durum = sel_durum

        if self._batch_out_lines or self._batch_ret_lines or self._selected_lines:
            painter.save()
            painter.translate(ox, oy)
            painter.scale(eff_scale, eff_scale)
            dim_alpha = 115 if self.selected_vehicle_id is not None else 215
            if self._batch_out_lines:
                out_col = QColor(colors["route_out"])
                out_col.setAlpha(dim_alpha)
                p_out = QPen(out_col, 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
                p_out.setCosmetic(True)
                painter.setPen(p_out)
                painter.drawLines(self._batch_out_lines)
            if self._batch_ret_lines:
                ret_col = QColor(colors["route_ret"])
                ret_col.setAlpha(dim_alpha)
                p_ret = QPen(ret_col, 2.0, Qt.PenStyle.DashLine, Qt.PenCapStyle.FlatCap)
                p_ret.setCosmetic(True)
                painter.setPen(p_ret)
                painter.drawLines(self._batch_ret_lines)
            if self._selected_lines:
                casing_col = QColor(colors["outline"])
                casing_col.setAlpha(205)
                p_cas = QPen(casing_col, 5.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                p_cas.setCosmetic(True)
                painter.setPen(p_cas)
                painter.drawLines(self._selected_lines)

                sel_col = QColor(colors["route_out"] if self._selected_durum == YOLDA else colors["route_ret"])
                sel_style = Qt.PenStyle.SolidLine if self._selected_durum == YOLDA else Qt.PenStyle.DashLine
                p_sel = QPen(sel_col, 3.3, sel_style, Qt.PenCapStyle.RoundCap)
                p_sel.setCosmetic(True)
                painter.setPen(p_sel)
                painter.drawLines(self._selected_lines)
            painter.restore()

        # 6. Fare Altındaki Kavşak Halkası
        if 0 <= self.hover_node < n:
            hp = to_screen(self.hover_node)
            hover_hex = (
                colors["accent"]
                if self.interaction_mode == "call"
                else ("#F59E0B" if self.interaction_mode == "traffic" else "#E11D48")
            )
            painter.setPen(QPen(QColor(hover_hex), 1.6, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(hp, 10.0, 10.0)

        # 7. 23 Gerçek Merkez Ankara Birimi (H / İ / P)
        station_meta = {
            "HASTANE": ("H", "#16A34A" if self.theme == "light" else "#10B981"),
            "ITFAIYE": ("İ", "#EA580C" if self.theme == "light" else "#F97316"),
            "POLIS": ("P", "#2563EB" if self.theme == "light" else "#3B82F6"),
        }
        badge_font = QFont("Segoe UI", 8, QFont.Weight.Bold)
        label_font = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
        occupied_labels: list[QRectF] = []

        for node, station_label in self.centers:
            nid = int(node["id"])
            pt = to_screen(nid)
            if not (-30.0 <= pt.x() <= w_bound + 30.0 and -30.0 <= pt.y() <= h_bound + 30.0):
                continue
            letter, hex_color = station_meta[node["tip"]]
            base_col = QColor(hex_color)

            grad = QRadialGradient(pt, 15.0)
            glow_col = QColor(base_col)
            glow_col.setAlpha(85 if self.theme == "light" else 110)
            grad.setColorAt(0.0, glow_col)
            glow_end = QColor(base_col)
            glow_end.setAlpha(0)
            grad.setColorAt(1.0, glow_end)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawEllipse(pt, 15.0, 15.0)

            painter.setPen(QPen(QColor(colors["outline"]), 1.8))
            painter.setBrush(QBrush(base_col))
            painter.drawEllipse(pt, 8.8, 8.8)
            painter.setFont(badge_font)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(QRectF(pt.x() - 8.8, pt.y() - 8.8, 17.6, 17.6), Qt.AlignmentFlag.AlignCenter, letter)

            if self.show_station_labels or self.zoom >= 1.65 or nid == self.hover_node:
                painter.setFont(label_font)
                fm = painter.fontMetrics()
                short_name = station_label if len(station_label) <= 32 else station_label[:30] + "…"
                tw = fm.horizontalAdvance(short_name) + 14.0
                th = fm.height() + 4.0
                text_rect = QRectF(pt.x() + 11.0, pt.y() - th * 0.5, tw, th)
                if text_rect.right() > w_bound - 10.0:
                    text_rect.moveLeft(pt.x() - tw - 11.0)
                if not any(text_rect.adjusted(-3, -2, 3, 2).intersects(other) for other in occupied_labels):
                    occupied_labels.append(text_rect)
                    bg = QColor(colors["label_bg"])
                    bg.setAlpha(232)
                    painter.setPen(QPen(base_col, 1.0))
                    painter.setBrush(QBrush(bg))
                    painter.drawRoundedRect(text_rect, 4.0, 4.0)
                    painter.setPen(QColor(colors["text"]))
                    painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, short_name)

        # 8. Acil Çağrı Noktaları + Zarif 15+ Dk SLA Gecikme Halkası
        calls_by_node: dict[int, list[dict]] = {}
        if self.show_calls:
            for call in self.call_records:
                nid = int(call["node_id"])
                if 0 <= nid < n:
                    calls_by_node.setdefault(nid, []).append(call)

        call_clusters: dict[tuple, list[tuple[int, dict]]] = {}
        for node_id, calls in calls_by_node.items():
            pt = to_screen(node_id)
            pinned = any(
                int(call["id"]) == self.selected_call_id or node_id == self.last_clicked_node_id
                for call in calls
            )
            cell = (round(pt.x() / 26.0), round(pt.y() / 26.0))
            key = ("pinned", node_id) if pinned or self.zoom >= 2.8 else ("cell", *cell)
            call_clusters.setdefault(key, []).extend((node_id, call) for call in calls)

        pulse = 0.5 + 0.5 * math.sin(self.tick_phase * 2.0 * math.pi)
        for cluster in call_clusters.values():
            node_ids = [item[0] for item in cluster]
            calls = [item[1] for item in cluster]
            pt = QPointF(
                sum(to_screen(node_id).x() for node_id in node_ids) / len(node_ids),
                sum(to_screen(node_id).y() for node_id in node_ids) / len(node_ids),
            )
            if not (-25.0 <= pt.x() <= w_bound + 25.0 and -25.0 <= pt.y() <= h_bound + 25.0):
                continue
            rep = max(calls, key=lambda c: (float(c["puan"]), -int(c["id"])))
            c_color = QColor(call_palette.get(int(rep["tur"]), PASTEL_ROSE))
            is_selected = any(int(c["id"]) == self.selected_call_id for c in calls)
            is_clicked = any(node_id == self.last_clicked_node_id for node_id in node_ids)

            # 15+ dk bekleyen atama bekleyen çağrılar için ince SLA uyarı halkası
            has_sla_breach = self.show_sla_rings and any(
                ("arac_id" not in c) and (self.now_tick - int(c.get("gelis_tick", 0)) >= SLA_THRESHOLD_MIN)
                for c in calls
            )
            if has_sla_breach:
                sla_r = 12.0 + 2.6 * pulse
                sla_col = QColor("#E11D48" if self.theme == "light" else "#FB7185")
                sla_col.setAlpha(int(175 - 55 * pulse))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(sla_col, 1.45))
                painter.drawEllipse(pt, sla_r, sla_r)

            if is_selected or is_clicked:
                ring_color = QColor(c_color)
                ring_color.setAlpha(205)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(ring_color, 2.1))
                painter.drawEllipse(pt, 10.8, 10.8)

            radius = 8.4 if len(calls) > 1 else 5.5
            painter.setPen(QPen(QColor(colors["outline"]), 1.5))
            painter.setBrush(QBrush(c_color))
            painter.drawEllipse(pt, radius, radius)
            if len(calls) > 1:
                painter.setFont(badge_font)
                painter.setPen(QColor("#FFFFFF"))
                painter.drawText(
                    QRectF(pt.x() - radius, pt.y() - radius, radius * 2, radius * 2),
                    Qt.AlignmentFlag.AlignCenter,
                    str(len(calls)),
                )

        # 9. 30 FPS Akıcı Süzülen Ekipler
        veh_font = QFont("Segoe UI", 7, QFont.Weight.Bold)
        stationary_slots: dict[int, int] = {}

        for vehicle in self.vehicles:
            vid = int(vehicle["id"])
            durum = vehicle["durum"]
            slot = 0
            if durum in (MUSAIT, MUDAHALEDE):
                nid = int(vehicle["mevcut_node_id"])
                slot = stationary_slots.get(nid, 0)
                stationary_slots[nid] = slot + 1

            wp, angle_rad = self.compute_vehicle_world_state(vehicle, eff_scale, slot)
            pt = QPointF(ox + wp.x() * eff_scale, oy + wp.y() * eff_scale)
            self._last_rendered_world_pos[vid] = wp
            self._last_rendered_pos[vid] = pt

            if durum == MUSAIT and self.zoom < 1.8 and vid != self.selected_vehicle_id:
                continue
            if not (-30.0 <= pt.x() <= w_bound + 30.0 and -30.0 <= pt.y() <= h_bound + 30.0):
                continue

            v_color = QColor(state_palette.get(durum, "#16A34A"))
            is_selected = vid == self.selected_vehicle_id

            if is_selected:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(colors["text"]), 2.0))
                painter.drawEllipse(pt, 10.2, 10.2)

            painter.save()
            painter.translate(pt)
            painter.rotate(math.degrees(angle_rad) + 90.0)
            painter.setPen(QPen(QColor(colors["outline"]), 1.3))
            painter.setBrush(QBrush(v_color))
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(0.0, -6.6),
                        QPointF(5.2, 5.0),
                        QPointF(0.0, 2.7),
                        QPointF(-5.2, 5.0),
                    ]
                )
            )
            painter.restore()

            code = self.vehicle_codes.get(vid, f"EKP-{vid}")
            if durum != MUSAIT or is_selected:
                painter.setFont(veh_font)
                tag_rect = QRectF(pt.x() + 7.5, pt.y() - 7.5, 43.0, 14.5)
                tag_bg = QColor(colors["label_bg"])
                tag_bg.setAlpha(232)
                painter.setPen(QPen(v_color, 1.0))
                painter.setBrush(QBrush(tag_bg))
                painter.drawRoundedRect(tag_rect, 3.5, 3.5)
                painter.setPen(QColor(colors["text"]))
                painter.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, code)

        # 10. Alt Bilgi Çubuğu ve Ölçek
        self._draw_bottom_bar_and_scale(painter, eff_scale)

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._last_drag_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        best_id = self._find_nearest_node(event.position())
        if best_id != -1:
            self.last_clicked_node_id = best_id
            self.node_selected.emit(best_id)
            self.update()

    def mouseMoveEvent(self, event):
        if self._last_drag_pos is not None:
            delta = event.position() - self._last_drag_pos
            self._last_drag_pos = event.position()
            old_pan = QPointF(self.pan_offset)
            self.pan_offset += delta
            self._clamp_camera()
            if self.pan_offset != old_pan:
                self.update()
                self._schedule_cache_refresh(75)
        else:
            nearest = self._find_nearest_node(event.position())
            if nearest != self.hover_node:
                self.hover_node = nearest
                self.update()

    def mouseReleaseEvent(self, event):
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._last_drag_pos = None
            self.unsetCursor()
            self._refresh_vector_cache()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_R:
            self.reset_camera()
        elif event.key() == Qt.Key.Key_S:
            self.set_local_roads_visible(not self.show_local_roads)
        elif event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(1.25)
        elif event.key() == Qt.Key.Key_Minus:
            self.zoom_by(1.0 / 1.25)
        else:
            super().keyPressEvent(event)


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


class ControlPanel(QWidget):
    """112 Ankara Komuta Merkezi — Tek Üst Bar, Geniş Harita ve Sade 3 Sekmeli Sağ Panel."""

    calls_sorted = pyqtSignal(list)

    def __init__(self, map_path: str | Path | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("112 Ankara Acil Çağrı Komuta Merkezi")
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        window_width = min(1_800, available.width() - 24) if available is not None else 1_580
        window_height = min(980, available.height() - 40) if available is not None else 880
        self.resize(window_width, window_height)
        self.setMinimumSize(min(1_240, window_width), min(700, window_height))

        self.map_path = Path(map_path) if map_path is not None else DEFAULT_MAP_PATH
        self._map_data = load_map_json(str(self.map_path))
        self._shared_csr = None
        self.theme = "light"
        self.worker: BenchmarkWorker | None = None
        self.ab_worker: CrisisABWorker | None = None
        self._last_benchmark_payload: dict | None = None
        self._last_ab_report: dict | None = None
        self.engine_error: str | None = None
        self._call_meta: dict[int, dict] = {}
        self._vehicle_codes: dict[int, str] = {}
        self._team_filter_tur: int | None = None
        self._saved_panel_width: int = max(460, int(window_width * 0.32))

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

        self.anim_timer = QTimer(self)
        self.anim_timer.setInterval(ANIM_INTERVAL_MS)
        self.anim_timer.timeout.connect(self._on_animation_frame)

        self._build_ui(window_width)
        self._connect_signals()
        self._apply_theme()

        if self.engine_error:
            self._log(f"[Sistem Uyarısı] {self.engine_error}")
        else:
            self._log(
                f"[dk 0] Komuta merkezi hazır ({len(self.engine.nodes):,} kavşak, "
                f"{len(self.engine.edges):,} kenar, {len(self.map_widget.centers)} birim)."
            )
            self._sync_ui()

    def _create_engine(self, sort_algo: str, dispatch_algo: str, route_algo: str) -> SimulationEngine:
        if self._shared_csr is not None:
            self._shared_csr.reset_all_edges()
        eng = SimulationEngine(
            map_path=self.map_path,
            vehicles_per_station=3,
            dispatch_algo=dispatch_algo,
            sort_algo=sort_algo,
            route_algo=route_algo,
            seed=DEFAULT_SEED,
            map_data=self._map_data,
            csr_graph=self._shared_csr,
        )
        if self._shared_csr is None:
            self._shared_csr = eng.csr_graph
        return eng

    def _build_vehicle_codes(self):
        counters = {0: 0, 1: 0, 2: 0}
        self._vehicle_codes.clear()
        for v in self.engine.vehicles:
            counters[v.tur] += 1
            self._vehicle_codes[v.id] = f"{TUR_EKIP_ONEK[v.tur]}-{counters[v.tur]}"

    def _build_ui(self, window_width: int):
        root_v = QVBoxLayout(self)
        root_v.setContentsMargins(10, 8, 10, 10)
        root_v.setSpacing(8)

        # ==================== 1. TEK İNCE ÜST KOMUTA ŞERİDİ (~48 px) ====================
        self.top_bar = QFrame()
        self.top_bar.setObjectName("topCommandBar")
        self.top_bar.setFixedHeight(50)
        top_row = QHBoxLayout(self.top_bar)
        top_row.setContentsMargins(14, 6, 14, 6)
        top_row.setSpacing(10)

        brand = QLabel("112 ANKARA KOMUTA MERKEZİ")
        brand.setObjectName("brandHeading")
        top_row.addWidget(brand)

        self.scenario_combo = QComboBox()
        self.scenario_combo.addItem("Senaryo: Normal Akış", "normal")
        for key, spec in SCENARIO_CATALOG.items():
            self.scenario_combo.addItem(f"Afet: {spec['title']}", key)
        self.scenario_combo.setMinimumWidth(210)
        top_row.addWidget(self.scenario_combo)

        top_row.addSpacing(4)
        self.play_pause_button = QPushButton("▶ Başlat")
        self.play_pause_button.setObjectName("primaryButton")
        self.step_button = QPushButton("+1 Dk")
        self.reset_button = QPushButton("Sıfırla")
        self.speed_combo = QComboBox()
        for label, _ in SPEED_OPTIONS:
            self.speed_combo.addItem(label)
        self.speed_combo.setCurrentIndex(1)

        top_row.addWidget(self.play_pause_button)
        top_row.addWidget(self.step_button)
        top_row.addWidget(self.reset_button)
        top_row.addWidget(self.speed_combo)

        top_row.addStretch(1)

        total_teams = len(self.engine.vehicles)
        self.card_clock = StatPill("Saat", "0 dk")
        self.card_pending = StatPill("Bekleyen", "0")
        self.card_active = StatPill("Müdahale", "0")
        self.card_done = StatPill("Tamamlanan", "0")
        self.card_teams = StatPill("Müsait Ekip", f"{total_teams}/{total_teams}")
        for pill in (self.card_clock, self.card_pending, self.card_active, self.card_done, self.card_teams):
            top_row.addWidget(pill)

        top_row.addSpacing(4)
        self.theme_switch = SunMoonSwitch()
        self.toggle_panel_button = QPushButton("◫ Panel")
        self.toggle_panel_button.setToolTip("Sağ komuta panelini gizle veya göster")
        self.toggle_panel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        top_row.addWidget(self.theme_switch)
        top_row.addWidget(self.toggle_panel_button)

        root_v.addWidget(self.top_bar)

        # ==================== 2. ANA GÖVDE: %68 HARİTA + %32 SADE SAĞ PANEL ====================
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(7)
        self.splitter.setChildrenCollapsible(True)
        root_v.addWidget(self.splitter, 1)

        # Sol: Tam Odaklı Merkez Ankara Haritası (üstünde kalabalık başlık/şerit yok)
        self.map_widget = CachedMapWidget(str(self.map_path), map_data=self._map_data)
        self.map_widget.vehicle_codes = self._vehicle_codes
        self.map_widget.setMinimumSize(640, 560)
        self.splitter.addWidget(self.map_widget)

        # Sağ: İç İçe Çerçevesiz 3 Sekmeli Ferah Panel
        self.right_panel = QWidget()
        self.right_panel.setMinimumWidth(440)
        panel_layout = QVBoxLayout(self.right_panel)
        panel_layout.setContentsMargins(2, 0, 0, 0)
        panel_layout.setSpacing(0)

        self.tabs = QTabWidget()
        panel_layout.addWidget(self.tabs, 1)

        # ---------- Sekme 1: Operasyon ----------
        op_tab = QWidget()
        op_layout = QVBoxLayout(op_tab)
        op_layout.setContentsMargins(12, 12, 12, 12)
        op_layout.setSpacing(9)

        # Satır 1: Hızlı Çağrı Oluşturma
        create_row = QHBoxLayout()
        create_row.setSpacing(7)
        self.call_type_combo = QComboBox()
        self.call_type_combo.addItems(["SAĞLIK", "YANGIN", "ASAYİŞ"])
        self.priority_spin = QSpinBox()
        self.priority_spin.setRange(1, 5)
        self.priority_spin.setValue(4)
        self.priority_spin.setPrefix("Öncelik ")
        self.random_calls_button = QPushButton("+3 Örnek Çağrı")
        self.random_calls_button.setObjectName("primaryButton")
        create_row.addWidget(self.call_type_combo, 2)
        create_row.addWidget(self.priority_spin, 2)
        create_row.addWidget(self.random_calls_button, 3)
        op_layout.addLayout(create_row)

        # Satır 2: C11 Linear vs Binary #ID Arama
        search_row = QHBoxLayout()
        search_row.setSpacing(7)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Çağrı #ID ara (C11 Linear vs Binary Search)…")
        self.search_button = QPushButton("Ara")
        search_row.addWidget(self.search_input, 1)
        search_row.addWidget(self.search_button)
        op_layout.addLayout(search_row)

        self.search_feedback = QLabel("")
        self.search_feedback.setObjectName("mutedHint")
        self.search_feedback.setVisible(False)
        self.search_feedback.setWordWrap(True)
        op_layout.addWidget(self.search_feedback)

        # Satır 3: Düz Segment Geçişi (İç içe QTabWidget çerçevesi olmadan!)
        seg_row = QHBoxLayout()
        seg_row.setSpacing(6)
        self.btn_view_active = QPushButton("Aktif Müdahaleler (0)")
        self.btn_view_active.setCheckable(True)
        self.btn_view_active.setChecked(True)
        self.btn_view_active.setObjectName("segmentButton")
        self.btn_view_pending = QPushButton("Atama Bekleyen Çağrılar (0)")
        self.btn_view_pending.setCheckable(True)
        self.btn_view_pending.setObjectName("segmentButton")
        seg_row.addWidget(self.btn_view_active, 1)
        seg_row.addWidget(self.btn_view_pending, 1)
        op_layout.addLayout(seg_row)

        self.call_stack = QStackedWidget()
        self.active_table = QTableWidget(0, 5)
        self.active_table.setHorizontalHeaderLabels(["Çağrı", "Tür", "Öncelik", "Görevli Ekip", "Kalan"])
        self.active_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.active_table.verticalHeader().setVisible(False)
        self.active_table.verticalHeader().setDefaultSectionSize(31)
        self.active_table.setAlternatingRowColors(True)
        self.active_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.active_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self.pending_table = QTableWidget(0, 5)
        self.pending_table.setHorizontalHeaderLabels(["Çağrı", "Tür", "Öncelik", "Bekleme", "Puan"])
        self.pending_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.pending_table.verticalHeader().setVisible(False)
        self.pending_table.verticalHeader().setDefaultSectionSize(31)
        self.pending_table.setAlternatingRowColors(True)
        self.pending_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.pending_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self.call_stack.addWidget(self.active_table)
        self.call_stack.addWidget(self.pending_table)
        op_layout.addWidget(self.call_stack, 4)

        # Alt: Katlanabilir Operasyon Kayıtları
        self.log_toggle_btn = QPushButton("▾ Operasyon Kayıtları")
        self.log_toggle_btn.setObjectName("flatToggle")
        self.log_toggle_btn.setCheckable(True)
        self.log_toggle_btn.setChecked(True)
        op_layout.addWidget(self.log_toggle_btn)

        self.event_log = QListWidget()
        self.event_log.setObjectName("eventLog")
        self.event_log.setAlternatingRowColors(True)
        self.event_log.setMaximumHeight(165)
        op_layout.addWidget(self.event_log, 2)

        self.tabs.addTab(op_tab, "Operasyon")

        # ---------- Sekme 2: Ekipler & Algoritma ----------
        teams_tab = QWidget()
        teams_layout = QVBoxLayout(teams_tab)
        teams_layout.setContentsMargins(12, 12, 12, 12)
        teams_layout.setSpacing(10)

        algo_card = QFrame()
        algo_card.setObjectName("subtleCard")
        algo_form = QFormLayout(algo_card)
        algo_form.setContentsMargins(12, 10, 12, 10)
        algo_form.setVerticalSpacing(8)
        algo_form.setHorizontalSpacing(12)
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

        filter_row = QHBoxLayout()
        filter_row.setSpacing(6)
        filter_lbl = QLabel("Ekip Durum Listesi")
        filter_lbl.setObjectName("sectionTitle")
        self.team_filter_combo = QComboBox()
        self.team_filter_combo.addItems(["Tüm Birimler", "Sağlık (AMB)", "İtfaiye (ITF)", "Polis (POL)"])
        filter_row.addWidget(filter_lbl)
        filter_row.addStretch(1)
        filter_row.addWidget(self.team_filter_combo)
        teams_layout.addLayout(filter_row)

        self.vehicle_table = QTableWidget(0, 5)
        self.vehicle_table.setHorizontalHeaderLabels(["Ekip", "Birim", "Durum", "Kalan", "Görev"])
        self.vehicle_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.vehicle_table.verticalHeader().setVisible(False)
        self.vehicle_table.verticalHeader().setDefaultSectionSize(31)
        self.vehicle_table.setAlternatingRowColors(True)
        self.vehicle_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.vehicle_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        teams_layout.addWidget(self.vehicle_table, 1)

        self.tabs.addTab(teams_tab, "Ekipler & Algoritma")

        # ---------- Sekme 3: Analiz & A/B Kriz ----------
        analiz_tab = QWidget()
        analiz_layout = QVBoxLayout(analiz_tab)
        analiz_layout.setContentsMargins(12, 12, 12, 12)
        analiz_layout.setSpacing(9)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self.btn_mode_ab = QPushButton("Kriz A/B Kıyaslama")
        self.btn_mode_ab.setCheckable(True)
        self.btn_mode_ab.setChecked(True)
        self.btn_mode_ab.setObjectName("segmentButton")
        self.btn_mode_bench = QPushButton("C11 Benchmark Grafikleri")
        self.btn_mode_bench.setCheckable(True)
        self.btn_mode_bench.setObjectName("segmentButton")
        mode_row.addWidget(self.btn_mode_ab, 1)
        mode_row.addWidget(self.btn_mode_bench, 1)
        analiz_layout.addLayout(mode_row)

        self.analysis_stack = QStackedWidget()

        # --- Sayfa 3A: Kriz A/B Kıyaslama Karnesi ---
        ab_page = QWidget()
        ab_v = QVBoxLayout(ab_page)
        ab_v.setContentsMargins(0, 4, 0, 0)
        ab_v.setSpacing(8)

        ab_ctrl = QHBoxLayout()
        ab_ctrl.setSpacing(7)
        self.ab_scenario_combo = QComboBox()
        for key, spec in SCENARIO_CATALOG.items():
            self.ab_scenario_combo.addItem(spec["title"], key)
        self.ab_run_button = QPushButton("A/B Kıyaslamayı Çalıştır")
        self.ab_run_button.setObjectName("primaryButton")
        ab_ctrl.addWidget(self.ab_scenario_combo, 3)
        ab_ctrl.addWidget(self.ab_run_button, 2)
        ab_v.addLayout(ab_ctrl)

        self.ab_feedback = QLabel(
            "Aynı afet tohumunda (seed=2026) Grup A (Greedy + Dijkstra + Heap) ile "
            "Grup B (Knapsack DP + A* + Merge) performansını yan yana karşılaştırır."
        )
        self.ab_feedback.setObjectName("mutedHint")
        self.ab_feedback.setWordWrap(True)
        ab_v.addWidget(self.ab_feedback)

        self.ab_progress = QProgressBar()
        self.ab_progress.setRange(0, 100)
        self.ab_progress.setVisible(False)
        ab_v.addWidget(self.ab_progress)

        self.ab_table = QTableWidget(5, 4)
        self.ab_table.setHorizontalHeaderLabels(["Ölçüt", "Grup A (Sezgisel)", "Grup B (Optimal)", "Fark"])
        self.ab_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.ab_table.verticalHeader().setVisible(False)
        self.ab_table.verticalHeader().setDefaultSectionSize(30)
        self.ab_table.setAlternatingRowColors(True)
        self.ab_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.ab_table.setFixedHeight(185)
        ab_v.addWidget(self.ab_table)

        self.ab_figure = Figure(figsize=(5.6, 3.2))
        self.ab_canvas = FigureCanvasQTAgg(self.ab_figure)
        self.ab_canvas.setMinimumHeight(210)
        ab_v.addWidget(self.ab_canvas, 1)
        ax_ab0 = self.ab_figure.add_subplot(111)
        ax_ab0.axis("off")

        self.analysis_stack.addWidget(ab_page)

        # --- Sayfa 3B: 4'lü C11 Feminen Pastel Benchmark ---
        bench_page = QWidget()
        bench_v = QVBoxLayout(bench_page)
        bench_v.setContentsMargins(0, 4, 0, 0)
        bench_v.setSpacing(8)

        b_ctrl = QHBoxLayout()
        b_ctrl.setSpacing(7)
        self.bench_suite_combo = QComboBox()
        self.bench_suite_combo.addItem("1. Sıralama: Merge Sort vs. Heap Sort", "sort")
        self.bench_suite_combo.addItem("2. Rota: Dijkstra vs. A* (Merkez Ankara)", "route")
        self.bench_suite_combo.addItem("3. Atama: Greedy vs. 0/1 Knapsack DP", "dispatch")
        self.bench_suite_combo.addItem("4. Arama: Linear Search vs. Binary Search", "search")
        self.bench_button = QPushButton("Analizi Çalıştır")
        self.bench_button.setObjectName("primaryButton")
        b_ctrl.addWidget(self.bench_suite_combo, 3)
        b_ctrl.addWidget(self.bench_button, 2)
        bench_v.addLayout(b_ctrl)

        self.benchmark_feedback = QLabel("C11 çekirdeğindeki 4 algoritma çiftinin süre, bellek ve adım analizleri.")
        self.benchmark_feedback.setObjectName("mutedHint")
        self.benchmark_feedback.setWordWrap(True)
        bench_v.addWidget(self.benchmark_feedback)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setVisible(False)
        bench_v.addWidget(self.progress)

        self.figure = Figure(figsize=(6.2, 6.2))
        self.canvas = ScrollableFigureCanvas(self.figure)
        self.canvas.setMinimumHeight(540)
        self.chart_scroll = QScrollArea()
        self.chart_scroll.setObjectName("chartScroll")
        self.chart_scroll.setWidgetResizable(True)
        self.chart_scroll.setWidget(self.canvas)
        bench_v.addWidget(self.chart_scroll, 1)
        ax0 = self.figure.add_subplot(111)
        ax0.axis("off")

        self.analysis_stack.addWidget(bench_page)
        analiz_layout.addWidget(self.analysis_stack, 1)
        self.tabs.addTab(analiz_tab, "Analiz & A/B Kriz")

        self.splitter.addWidget(self.right_panel)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, True)
        self.splitter.setStretchFactor(0, 68)
        self.splitter.setStretchFactor(1, 32)
        self.splitter.setSizes([int(window_width * 0.68), int(window_width * 0.32)])

    def _connect_signals(self):
        self.theme_switch.toggled.connect(self._on_theme_toggled)
        self.toggle_panel_button.clicked.connect(self.toggle_right_panel)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        self.scenario_combo.currentIndexChanged.connect(self._on_scenario_selected)
        self.play_pause_button.clicked.connect(self.toggle_play_pause)
        self.step_button.clicked.connect(self.step_simulation)
        self.reset_button.clicked.connect(self.reset_simulation)
        self.speed_combo.currentIndexChanged.connect(self._on_speed_changed)

        self.random_calls_button.clicked.connect(self.add_random_batch)
        self.search_button.clicked.connect(self.search_call_by_id)
        self.search_input.returnPressed.connect(self.search_call_by_id)
        self.btn_view_active.clicked.connect(lambda: self._switch_call_view(0))
        self.btn_view_pending.clicked.connect(lambda: self._switch_call_view(1))
        self.log_toggle_btn.toggled.connect(self._toggle_event_log)

        self.map_widget.node_selected.connect(self.on_map_node_clicked)
        self.map_widget.clear_roads_requested.connect(self.clear_all_road_modifiers)

        self.sort_combo.currentIndexChanged.connect(self._on_algo_changed)
        self.dispatch_combo.currentIndexChanged.connect(self._on_algo_changed)
        self.route_combo.currentIndexChanged.connect(self._on_algo_changed)
        self.team_filter_combo.currentIndexChanged.connect(self._on_team_filter_changed)

        self.active_table.itemSelectionChanged.connect(self._active_selection_changed)
        self.pending_table.itemSelectionChanged.connect(self._pending_selection_changed)
        self.vehicle_table.itemSelectionChanged.connect(self._vehicle_selection_changed)
        self.active_table.cellDoubleClicked.connect(self._focus_active_row)
        self.pending_table.cellDoubleClicked.connect(self._focus_pending_row)
        self.vehicle_table.cellDoubleClicked.connect(self._focus_vehicle_row)

        self.btn_mode_ab.clicked.connect(lambda: self._switch_analysis_mode(0))
        self.btn_mode_bench.clicked.connect(lambda: self._switch_analysis_mode(1))
        self.ab_run_button.clicked.connect(self.run_ab_comparison)
        self.bench_button.clicked.connect(self.run_benchmark)

    # ==================== YERLEŞİM & TEMA ====================
    def _switch_call_view(self, index: int):
        self.call_stack.setCurrentIndex(index)
        self.btn_view_active.setChecked(index == 0)
        self.btn_view_pending.setChecked(index == 1)

    def _switch_analysis_mode(self, index: int):
        self.analysis_stack.setCurrentIndex(index)
        self.btn_mode_ab.setChecked(index == 0)
        self.btn_mode_bench.setChecked(index == 1)

    def _toggle_event_log(self, expanded: bool):
        self.event_log.setVisible(expanded)
        self.log_toggle_btn.setText("▾ Operasyon Kayıtları" if expanded else "▸ Operasyon Kayıtları (Göster)")

    def toggle_right_panel(self):
        sizes = self.splitter.sizes()
        panel_visible = self.right_panel.isVisible() and len(sizes) > 1 and sizes[1] > 40
        if panel_visible:
            self._saved_panel_width = max(440, sizes[1])
            self.right_panel.setVisible(False)
            self.toggle_panel_button.setText("◫ Paneli Aç")
        else:
            self.right_panel.setVisible(True)
            total = max(self.width() - 20, 1000)
            pw = min(max(440, self._saved_panel_width), int(total * 0.46))
            self.splitter.setSizes([total - pw, pw])
            self.toggle_panel_button.setText("◫ Panel")

    def _on_splitter_moved(self, _pos: int, _index: int):
        sizes = self.splitter.sizes()
        if len(sizes) > 1:
            if sizes[1] <= 20:
                self.toggle_panel_button.setText("◫ Paneli Aç")
            else:
                self._saved_panel_width = sizes[1]
                self.toggle_panel_button.setText("◫ Panel")

    def toggle_theme(self):
        self.theme_switch.setChecked(not self.theme_switch.isChecked())

    def _on_theme_toggled(self, dark_enabled: bool):
        self.theme = "dark" if dark_enabled else "light"
        self._apply_theme()

    def _apply_theme(self):
        c = THEMES[self.theme]
        self.setStyleSheet(f"""
            QWidget {{ background:{c['app']}; color:{c['text']}; font-size:12px; }}
            QFrame#topCommandBar {{ background:{c['topbar']}; border:1px solid {c['border']}; border-radius:10px; }}
            QFrame#floatingMapBar {{ background:{c['float_bg']}; border:1px solid {c['border']}; border-radius:9px; }}
            QFrame#statPill {{ background:{c['pill']}; border:1px solid {c['border']}; border-radius:8px; }}
            #pillTitle {{ background:transparent; color:{c['muted']}; font-size:11px; font-weight:600; }}
            #pillValue {{ background:transparent; color:{c['text']}; font-size:12.5px; font-weight:700; }}
            #brandHeading {{ background:transparent; color:{c['text']}; font-size:14px; font-weight:800; letter-spacing:0.4px; }}
            #sectionTitle {{ color:{c['text']}; font-size:12.5px; font-weight:700; background:transparent; }}
            #mutedHint {{ color:{c['muted']}; font-size:11.5px; background:transparent; }}
            QFrame#subtleCard {{ background:{c['subtle_card']}; border:1px solid {c['border']}; border-radius:9px; }}
            QSplitter::handle {{ background:{c['border']}; border-radius:3px; }}
            QPushButton,QToolButton,QComboBox,QSpinBox,QLineEdit {{
                background:{c['field']}; color:{c['text']}; padding:5px 10px;
                border:1px solid {c['border']}; border-radius:7px; min-height:24px;
            }}
            QPushButton:hover,QToolButton:hover {{ background:{c['header']}; }}
            QPushButton#primaryButton {{ background:{c['accent']}; border-color:{c['accent']}; color:#FFFFFF; font-weight:700; }}
            QPushButton#primaryButton:hover {{ background:{c['accent_hover']}; border-color:{c['accent_hover']}; }}
            QPushButton#segmentButton {{ background:{c['subtle_card']}; color:{c['muted']}; font-weight:600; }}
            QPushButton#segmentButton:checked {{ background:{c['selection']}; color:{c['text']}; border-color:{c['accent']}; font-weight:700; }}
            QPushButton#flatToggle {{ background:transparent; border:0; text-align:left; font-weight:700; color:{c['muted']}; padding:2px 4px; min-height:18px; }}
            QMenu {{ background:{c['panel']}; color:{c['text']}; border:1px solid {c['border']}; padding:4px; }}
            QMenu::item {{ padding:6px 18px; border-radius:4px; }}
            QMenu::item:selected {{ background:{c['selection']}; }}
            QTableWidget,QListWidget {{
                background:{c['panel']}; alternate-background-color:{c['alternate']};
                gridline-color:{c['grid']}; border:1px solid {c['border']}; border-radius:8px;
                selection-background-color:{c['selection']}; selection-color:{c['text']};
            }}
            QTableWidget::item {{ padding:4px; }}
            QListWidget#eventLog::item {{ padding:4px 7px; font-size:11.5px; }}
            QHeaderView::section {{
                background:{c['header']}; color:{c['text']}; padding:6px 5px;
                border:0; border-bottom:1px solid {c['border']}; font-weight:700; font-size:11.5px;
            }}
            QTabWidget::pane {{ border:1px solid {c['border']}; border-radius:10px; top:-1px; background:{c['panel']}; }}
            QTabBar::tab {{
                background:{c['field']}; color:{c['muted']}; padding:7px 13px; margin-right:4px;
                border:1px solid {c['border']}; border-bottom:0; border-top-left-radius:8px; border-top-right-radius:8px;
            }}
            QTabBar::tab:selected {{ background:{c['panel']}; color:{c['text']}; font-weight:700; }}
            QProgressBar {{ border:1px solid {c['border']}; border-radius:6px; text-align:center; background:{c['field']}; color:{c['text']}; max-height:16px; }}
            QProgressBar::chunk {{ background:{c['accent']}; border-radius:5px; }}
            #chartScroll {{ background:{c['panel']}; border:0; }}
        """)
        self.map_widget.set_theme(self.theme)
        self.map_widget._position_floating_bar()
        self.figure.set_facecolor(c["chart_fig"])
        self.ab_figure.set_facecolor(c["chart_fig"])
        if self._last_benchmark_payload is not None:
            self._draw_benchmark_payload(self._last_benchmark_payload)
        else:
            self.canvas.draw_idle()
        if self._last_ab_report is not None:
            self._draw_ab_chart(self._last_ab_report)
        else:
            self.ab_canvas.draw_idle()
        self._sync_ui()

    # ==================== AFET SENARYOLARI & DİNAMİK TRAFİK ====================
    def _on_scenario_selected(self, index: int):
        if self.engine_error or index < 0:
            return
        key = self.scenario_combo.itemData(index)
        if key == "normal":
            self.clear_all_road_modifiers()
            return
        self.load_disaster_scenario(str(key))

    def load_disaster_scenario(self, scenario_key: str):
        self.pause_simulation()
        self.engine.clear_road_modifiers()
        outcome = apply_scenario_to_engine(self.engine, scenario_key, seed=2026)
        for c in outcome["added_calls"]:
            self._call_meta[c["id"]] = c
        zone = outcome["zone"]
        wp = self.map_widget._geo_to_world(float(zone["lat"]), float(zone["lon"]))
        self.map_widget.focus_world_point(wp, min_zoom=1.9)
        self._switch_call_view(1)
        self._log(
            f"[dk {self.engine.now}] AFET SENARYOSU: {outcome['scenario']['title']} — "
            f"{len(outcome['added_calls'])} çağrı, {outcome['closed_count']} kapalı yol, "
            f"{outcome['congested_count']} yoğun arter."
        )
        self._sync_ui()

    def clear_all_road_modifiers(self):
        cleared = self.engine.clear_road_modifiers()
        if cleared:
            self._log(f"[dk {self.engine.now}] Tüm kapalı yollar ve trafik kısıtları kaldırıldı.")
        self._sync_ui()

    def on_map_node_clicked(self, node_id: int):
        mode = self.map_widget.interaction_mode
        if mode == "call":
            self.add_map_call(node_id)
            return

        mult = 3.2 if mode == "traffic" else 0.0
        pairs, rerouted = self.engine.apply_corridor_modifier(node_id, multiplier=mult, max_segments=4)
        street = self.map_widget.nodes[node_id].get("resolved_street") or f"Kavşak {node_id}"
        action_txt = "3.2x yoğun trafik" if mult > 0 else "trafiğe kapatıldı (⛔)"
        if pairs:
            self._log(f"[dk {self.engine.now}] {street}: {len(pairs)} yol parçası {action_txt}.")
        for rr in rerouted:
            code = self._vehicle_codes.get(rr["arac_id"], f"EKP-{rr['arac_id']}")
            self._log(
                f"[dk {self.engine.now}] CANLI RE-ROUTING: {code} kapalı/yoğun yol nedeniyle "
                f"yeni rotaya saptı ({rr['eski_kalan_dk']} dk -> {rr['yeni_kalan_dk']} dk)."
            )
        self._sync_ui()

    # ==================== C11 #ID ARAMA (LINEAR VS BINARY) ====================
    def search_call_by_id(self):
        raw = self.search_input.text().strip().lstrip("#")
        if not raw:
            self.search_feedback.setVisible(False)
            return
        if not raw.isdigit():
            self.search_feedback.setText("Lütfen geçerli bir tam sayı Çağrı #ID girin (ör. 5).")
            self.search_feedback.setVisible(True)
            return

        target_id = int(raw)
        state = self.engine.get_state()
        pool = state["bekleyen_ihbarlar"] + state["aktif_ihbarlar"] + [
            dict(r["call"]) for r in self.engine.completed
        ]
        res = compare_search_call(pool, target_id)
        self.search_feedback.setVisible(True)

        if not res["found"] or res["call"] is None:
            self.search_feedback.setText(
                f"Çağrı #{target_id} bulunamadı ({res['n']} kayıt tarandı · "
                f"C Linear: {res['linear_steps']} adım vs Binary: {res['binary_steps']} adım)."
            )
            return

        call = res["call"]
        nid = int(call["node_id"])
        tur_name = TUR_ADLARI.get(int(call["tur"]), "")
        self.map_widget.selected_call_id = target_id
        self.map_widget.focus_node(nid, min_zoom=3.0)
        self.search_feedback.setText(
            f"✓ Çağrı #{target_id} ({tur_name}, Öncelik {call['oncelik']}) odaklandı  │  "
            f"C Linear: {res['linear_steps']} adım vs Binary: {res['binary_steps']} adım ({res['n']} kayıt)"
        )
        # İlgili tabloda seç
        active_ids = {int(c["id"]) for c in state["aktif_ihbarlar"]}
        if target_id in active_ids:
            self._switch_call_view(0)
        else:
            self._switch_call_view(1)
        self.map_widget.update()

    # ==================== AKICI ANİMASYON & SİMÜLASYON ====================
    def _log(self, message: str):
        self.event_log.insertItem(0, message)
        while self.event_log.count() > 140:
            self.event_log.takeItem(self.event_log.count() - 1)

    def _on_speed_changed(self, index: int):
        if 0 <= index < len(SPEED_OPTIONS):
            self._tick_interval_ms = SPEED_OPTIONS[index][1]

    def _on_team_filter_changed(self, index: int):
        self._team_filter_tur = None if index <= 0 else (index - 1)
        self._sync_ui()

    def _on_algo_changed(self):
        sort_key = "merge" if self.sort_combo.currentIndex() == 0 else "heap"
        dispatch_key = "knapsack" if self.dispatch_combo.currentIndex() == 0 else "greedy"
        route_key = "astar" if self.route_combo.currentIndex() == 0 else "dijkstra"
        self.engine.set_sort_algo(sort_key)
        self.engine.set_dispatch_algo(dispatch_key)
        self.engine.set_route_algo(route_key)
        self._log(
            f"[dk {self.engine.now}] C11 algoritmaları: {sort_key.upper()} · {dispatch_key.upper()} · {route_key.upper()}"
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
        self.play_pause_button.setText("⏸ Duraklat")

    def pause_simulation(self):
        self._is_running = False
        self.map_widget.step_glide_active = False
        self.anim_timer.stop()
        self.play_pause_button.setText("▶ Başlat")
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
        self.scenario_combo.blockSignals(True)
        self.scenario_combo.setCurrentIndex(0)
        self.scenario_combo.blockSignals(False)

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
        self.map_widget.reset_camera()
        self.search_feedback.setVisible(False)
        self.event_log.clear()
        self._log("[dk 0] Operasyon sıfırlandı. Tüm ekipler merkezlerinde müsait.")
        self._sync_ui()

    def add_random_batch(self):
        if len(self.engine.pending) >= MAX_CALL_COUNT:
            return
        added = self.engine.add_random_calls(3)
        for c in added:
            self._call_meta[c["id"]] = c
        self.engine._prioritize()
        self._log(f"[dk {self.engine.now}] 3 örnek acil çağrı eklendi (bekleyen: {len(self.engine.pending)}).")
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
        street = ""
        if 0 <= node_id < len(self.map_widget.nodes):
            street = self.map_widget.nodes[node_id].get("resolved_street", "")
        loc_text = f"{street} · Kavşak {node_id}" if street else f"Kavşak {node_id}"
        self._log(f"[dk {self.engine.now}] Çağrı #{call['id']} ({TUR_ADLARI[tur]}, Öncelik {prio}) — {loc_text}.")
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
                self._log(f"[dk {t}] Çağrı #{cid} ({call_tur}) -> {code} yönlendirildi ({route_label}, {eta} dk).")
            elif yeni == MUDAHALEDE and cid is not None:
                dur = v.toplam_sure if v is not None else 0
                self._log(f"[dk {t}] {code} olay yerinde; Çağrı #{cid} müdahalesi başladı ({dur} dk).")
            elif yeni == DONUSTE and cid is not None:
                dur = v.toplam_sure if v is not None else 0
                self._log(f"[dk {t}] {code} Çağrı #{cid} görevini tamamladı; merkeze dönüyor ({dur} dk).")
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

        self.card_clock.set_value(f"{now_tick} dk")
        self.card_pending.set_value(str(stats["bekleyen"]))
        self.card_active.set_value(str(stats["aktif"]))
        self.card_done.set_value(str(stats["tamamlanan"]))
        self.card_teams.set_value(f"{stats['musait_arac']}/{stats['arac_sayisi']}")

        self.map_widget.now_tick = now_tick
        self.map_widget.call_records = pending + active
        self.map_widget.vehicles = vehicles
        self.map_widget.road_modifiers = state.get("yol_durumlari", [])
        self.map_widget.disaster_zones = state.get("afet_bolgeleri", [])
        has_roads = bool(self.map_widget.road_modifiers)
        if self.map_widget.clear_roads_btn.isVisible() != has_roads:
            self.map_widget.clear_roads_btn.setVisible(has_roads)
            self.map_widget._position_floating_bar()
        self.map_widget.update()

        self.btn_view_active.setText(f"Aktif Müdahaleler ({len(active)})")
        self.btn_view_pending.setText(f"Atama Bekleyen ({len(pending)})")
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
        sla_col = QColor("#E11D48" if self.theme == "light" else "#FB7185")
        self.pending_table.setRowCount(len(pending))
        for row, item in enumerate(pending):
            wait = max(0, now_tick - int(item["gelis_tick"]))
            wait_txt = f"⚠ {wait} dk" if wait >= SLA_THRESHOLD_MIN else f"{wait} dk"
            values = [
                f"#{item['id']}",
                TUR_ADLARI[int(item["tur"])],
                str(item["oncelik"]),
                wait_txt,
                f"{item['puan']:.0f}",
            ]
            for col, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setData(Qt.ItemDataRole.UserRole, int(item["id"]))
                if col in (0, 2, 3, 4):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 1:
                    cell.setForeground(QColor(call_palette[int(item["tur"])]))
                elif col == 3 and wait >= SLA_THRESHOLD_MIN:
                    cell.setForeground(sla_col)
                self.pending_table.setItem(row, col, cell)

    def _show_vehicles(self, vehicles: list[dict]):
        state_palette = VEHICLE_STATE_COLORS_DARK if self.theme == "dark" else VEHICLE_STATE_COLORS_LIGHT
        filtered = [
            v for v in vehicles if self._team_filter_tur is None or int(v["tur"]) == self._team_filter_tur
        ]
        self.vehicle_table.setRowCount(len(filtered))
        for row, v in enumerate(filtered):
            vid = int(v["id"])
            code = self._vehicle_codes.get(vid, f"EKP-{vid}")
            call_text = f"#{v['atanan_ihbar_id']}" if v["atanan_ihbar_id"] is not None else "—"
            values = [
                code,
                TUR_ADLARI[int(v["tur"])],
                VEHICLE_STATE_LABELS.get(v["durum"], v["durum"]),
                f"{v['kalan_sure']} dk" if v["kalan_sure"] > 0 else "—",
                f"{call_text} ({v['tamamlanan_gorev']})",
            ]
            for col, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setData(Qt.ItemDataRole.UserRole, vid)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 2:
                    cell.setForeground(QColor(state_palette.get(v["durum"], "#16A34A")))
                self.vehicle_table.setItem(row, col, cell)

    def _active_selection_changed(self):
        row = self.active_table.currentRow()
        if row < 0 or row >= self.active_table.rowCount():
            return
        item = self.active_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole):
            self.map_widget.selected_call_id, self.map_widget.selected_vehicle_id = item.data(Qt.ItemDataRole.UserRole)
            self.map_widget.update()

    def _pending_selection_changed(self):
        row = self.pending_table.currentRow()
        if row < 0 or row >= self.pending_table.rowCount():
            return
        item = self.pending_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) is not None:
            self.map_widget.selected_call_id = int(item.data(Qt.ItemDataRole.UserRole))
            self.map_widget.update()

    def _vehicle_selection_changed(self):
        row = self.vehicle_table.currentRow()
        if row < 0 or row >= self.vehicle_table.rowCount():
            return
        item = self.vehicle_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) is not None:
            self.map_widget.selected_vehicle_id = int(item.data(Qt.ItemDataRole.UserRole))
            self.map_widget.update()

    def _focus_active_row(self, row: int, _col: int):
        item = self.active_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole):
            cid, _ = item.data(Qt.ItemDataRole.UserRole)
            call = self._call_meta.get(int(cid))
            if call is not None:
                self.map_widget.focus_node(int(call["node_id"]))

    def _focus_pending_row(self, row: int, _col: int):
        item = self.pending_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) is not None:
            cid = int(item.data(Qt.ItemDataRole.UserRole))
            if cid in self._call_meta:
                self.map_widget.focus_node(int(self._call_meta[cid]["node_id"]))

    def _focus_vehicle_row(self, row: int, _col: int):
        item = self.vehicle_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) is not None:
            vid = int(item.data(Qt.ItemDataRole.UserRole))
            for v in self.engine.vehicles:
                if v.id == vid:
                    self.map_widget.focus_node(int(v.mevcut_node_id))
                    break

    # ==================== KRİZ A/B KIYASLAMA KARNESİ ====================
    def run_ab_comparison(self):
        if self.ab_worker is not None and self.ab_worker.isRunning():
            return
        scen_key = str(self.ab_scenario_combo.currentData())
        self.ab_worker = CrisisABWorker(self._map_data, scen_key, self)
        self.ab_worker.progress.connect(self.ab_progress.setValue)
        self.ab_worker.completed.connect(self._on_ab_completed)
        self.ab_worker.failed.connect(self._on_ab_failed)
        self.ab_progress.setValue(0)
        self.ab_progress.setVisible(True)
        self.ab_run_button.setEnabled(False)
        self.ab_feedback.setText("Afet senaryosu A ve B algoritma gruplarıyla arka planda koşturuluyor…")
        self.ab_worker.start()

    def _on_ab_completed(self, report: dict):
        self._last_ab_report = report
        ra, rb = report["run_a"], report["run_b"]
        puan_diff = rb["kurtarilan_saf_puan"] - ra["kurtarilan_saf_puan"]
        vis_save = (
            (1.0 - rb["toplam_taranan_dugum"] / max(1, ra["toplam_taranan_dugum"])) * 100.0
            if ra["toplam_taranan_dugum"]
            else 0.0
        )
        rows = [
            (
                "Kurtarılan Aciliyet Puanı",
                f"{ra['kurtarilan_saf_puan']:.0f}",
                f"{rb['kurtarilan_saf_puan']:.0f}",
                f"{puan_diff:+.0f} puan",
            ),
            (
                "Atanan / Tamamlanan Çağrı",
                f"{ra['atanan']} / {ra['tamamlanan']}",
                f"{rb['atanan']} / {rb['tamamlanan']}",
                f"{rb['tamamlanan'] - ra['tamamlanan']:+d} görev",
            ),
            (
                "Ort. Müdahale Varış Süresi",
                f"{ra['ortalama_varis_dk']:.1f} dk",
                f"{rb['ortalama_varis_dk']:.1f} dk",
                f"{rb['ortalama_varis_dk'] - ra['ortalama_varis_dk']:+.1f} dk",
            ),
            (
                "Taranan Graf Düğümü",
                f"{ra['toplam_taranan_dugum']:,}",
                f"{rb['toplam_taranan_dugum']:,}",
                f"-%{vis_save:.1f} tarama",
            ),
            (
                "Toplam C11 Motor Süresi",
                f"{ra['toplam_c_ms']:.1f} ms",
                f"{rb['toplam_c_ms']:.1f} ms",
                f"{rb['toplam_c_ms'] - ra['toplam_c_ms']:+.1f} ms",
            ),
        ]
        for r_idx, vals in enumerate(rows):
            for c_idx, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                if c_idx > 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.ab_table.setItem(r_idx, c_idx, item)

        self._draw_ab_chart(report)
        self.ab_feedback.setText(
            f"{report['scenario']['title']} (60 dk Altın Saat · {ra['toplam_ihbar']} çağrı) — "
            f"Grup B (DP + A* + Merge), %{vis_save:.1f} daha az düğüm taradı."
        )
        self.ab_progress.setVisible(False)
        self.ab_run_button.setEnabled(True)

    def _on_ab_failed(self, msg: str):
        self.ab_feedback.setText(f"Kriz A/B kıyaslaması başarısız: {msg}")
        self.ab_progress.setVisible(False)
        self.ab_run_button.setEnabled(True)

    def _draw_ab_chart(self, report: dict):
        c = THEMES[self.theme]
        ra, rb = report["run_a"], report["run_b"]
        self.ab_figure.clear()
        self.ab_figure.set_facecolor(c["chart_fig"])
        ax1, ax2 = self.ab_figure.subplots(1, 2)
        self._style_axis(ax1)
        self._style_axis(ax2)

        ax1.bar(
            ["Grup A\n(Greedy)", "Grup B\n(Knapsack DP)"],
            [ra["kurtarilan_saf_puan"], rb["kurtarilan_saf_puan"]],
            color=[PASTEL_PEACH, PASTEL_LAVENDER],
            edgecolor=[PASTEL_ROSE, PASTEL_PLUM],
            width=0.52,
        )
        ax1.set_title("Kurtarılan Aciliyet Puanı", color=c["chart_text"], fontsize=9.5, fontweight="bold")

        ax2.bar(
            ["Grup A\n(Dijkstra)", "Grup B\n(A*)"],
            [ra["toplam_taranan_dugum"] / 1000.0, rb["toplam_taranan_dugum"] / 1000.0],
            color=[PASTEL_PINK, PASTEL_LAVENDER],
            edgecolor=[PASTEL_ROSE, PASTEL_PLUM],
            width=0.52,
        )
        ax2.set_title("Taranan Düğüm (×1.000)", color=c["chart_text"], fontsize=9.5, fontweight="bold")
        self.ab_figure.tight_layout(pad=1.3)
        self.ab_canvas.draw_idle()

    # ==================== 4'LÜ C11 BENCHMARK GRAFİKLERİ ====================
    def run_benchmark(self):
        if self.worker is not None and self.worker.isRunning():
            return
        suite_key = str(self.bench_suite_combo.currentData())
        self.worker = BenchmarkWorker(suite_key, self._map_data, self)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.completed.connect(self._benchmark_done)
        self.worker.failed.connect(self._benchmark_failed)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.bench_button.setEnabled(False)
        self.benchmark_feedback.setText("C11 çekirdeği performans ölçümleri arka planda alınıyor…")
        self.worker.start()

    def _benchmark_done(self, payload: dict):
        self._last_benchmark_payload = payload
        self._draw_benchmark_payload(payload)
        self.chart_scroll.verticalScrollBar().setValue(0)
        self.benchmark_feedback.setText(payload["summary"])
        self.progress.setVisible(False)
        self.bench_button.setEnabled(True)

    def _draw_benchmark_payload(self, p: dict):
        c = THEMES[self.theme]
        self.figure.clear()
        self.figure.set_facecolor(c["chart_fig"])
        ax_top, ax_bot = self.figure.subplots(2, 1)
        self._style_axis(ax_top)
        self._style_axis(ax_bot)

        suite = p["suite"]
        if suite in ("sort", "search"):
            xs = p["xs"]
            ax_top.plot(xs, p["series_a"], marker="o", linewidth=2.2, color=c["merge"], label=p["label_a"])
            ax_top.plot(xs, p["series_b"], marker="s", linewidth=2.2, color=c["heap"], label=p["label_b"])
            ax_top.set_xscale("log")
            ax_top.set_yscale("log")
            ax_top.set_xlabel("Kayıt Sayısı (n)")
            ax_top.set_ylabel("Süre (ms)")
            ax_top.set_title(
                "Sıralama Çalışma Süresi (C11)" if suite == "sort" else "Toplu Sorgu Süresi (200 Sorgu, C11)",
                color=c["chart_text"],
                fontsize=10.5,
                fontweight="bold",
            )

            idx_x = list(range(len(xs)))
            w = 0.36
            ax_bot.bar(
                [i - w / 2 for i in idx_x],
                p["bar_a"],
                width=w,
                color=PASTEL_PINK if self.theme == "light" else PASTEL_ROSE,
                edgecolor=PASTEL_ROSE,
                label=p["label_a"],
            )
            ax_bot.bar(
                [i + w / 2 for i in idx_x],
                p["bar_b"],
                width=w,
                color=PASTEL_LAVENDER,
                edgecolor=PASTEL_PLUM,
                label=p["label_b"],
            )
            if suite == "search":
                ax_bot.set_yscale("log")
                ax_bot.set_ylabel("Ortalama Adım / Sorgu")
                ax_bot.set_title("Karşılaştırma Adım Sayısı (O(n) vs O(log n))", color=c["chart_text"], fontsize=10.5, fontweight="bold")
            else:
                ax_bot.set_ylabel("Tepe Bellek (MiB)")
                ax_bot.set_title("Tepe Bellek Kullanımı", color=c["chart_text"], fontsize=10.5, fontweight="bold")
            ax_bot.set_xticks(idx_x, [f"{n:,}" for n in xs])
            ax_bot.set_xlabel("Kayıt Sayısı (n)")

        elif suite == "route":
            labels = p["labels"]
            idx_x = list(range(len(labels)))
            w = 0.36
            ax_top.bar([i - w / 2 for i in idx_x], p["series_a"], width=w, color=PASTEL_PEACH, edgecolor=PASTEL_ROSE, label=p["label_a"])
            ax_top.bar([i + w / 2 for i in idx_x], p["series_b"], width=w, color=PASTEL_LAVENDER, edgecolor=PASTEL_PLUM, label=p["label_b"])
            ax_top.set_xticks(idx_x, labels)
            ax_top.set_ylabel("Süre (ms)")
            ax_top.set_title("Merkez Ankara (42.325 Düğüm) Rota Arama Süresi", color=c["chart_text"], fontsize=10.5, fontweight="bold")

            ax_bot.bar([i - w / 2 for i in idx_x], p["bar_a"], width=w, color=PASTEL_PINK, edgecolor=PASTEL_ROSE, label=p["label_a"])
            ax_bot.bar([i + w / 2 for i in idx_x], p["bar_b"], width=w, color=PASTEL_LAVENDER, edgecolor=PASTEL_PLUM, label=p["label_b"])
            ax_bot.set_xticks(idx_x, labels)
            ax_bot.set_ylabel("Taranan Düğüm")
            ax_bot.set_title("Taranan Graf Düğümü Karşılaştırması", color=c["chart_text"], fontsize=10.5, fontweight="bold")

        elif suite == "dispatch":
            xs = p["xs"]
            ax_top.plot(xs, p["series_a"], marker="o", linewidth=2.2, color=PASTEL_ROSE, label=p["label_a"])
            ax_top.plot(xs, p["series_b"], marker="s", linewidth=2.2, color=PASTEL_LAVENDER, label=p["label_b"])
            ax_top.set_yscale("log")
            ax_top.set_xlabel("Eşzamanlı Çağrı Sayısı (n)")
            ax_top.set_ylabel("Süre (ms)")
            ax_top.set_title("Kaynak Atama Çalışma Süresi (C11)", color=c["chart_text"], fontsize=10.5, fontweight="bold")

            idx_x = list(range(len(xs)))
            ax_bot.bar(idx_x, p["bar_a"], width=0.48, color=PASTEL_PINK, edgecolor=PASTEL_ROSE, label="Greedy Optimalden Uzaklık (%)")
            ax_bot.set_xticks(idx_x, [str(n) for n in xs])
            ax_bot.set_xlabel("Eşzamanlı Çağrı Sayısı (n)")
            ax_bot.set_ylabel("Optimalden Fark (%)")
            ax_bot.set_title("0/1 Knapsack DP Optimal Kazanç Farkı (%)", color=c["chart_text"], fontsize=10.5, fontweight="bold")

        for ax in (ax_top, ax_bot):
            leg = ax.legend(facecolor=c["chart_ax"], edgecolor=c["border"], fontsize=8.5)
            for t in leg.get_texts():
                t.set_color(c["chart_text"])

        self.figure.subplots_adjust(left=0.14, right=0.96, top=0.93, bottom=0.09, hspace=0.42)
        self.canvas.draw_idle()

    def _style_axis(self, axis):
        c = THEMES[self.theme]
        axis.set_facecolor(c["chart_ax"])
        axis.tick_params(colors=c["chart_text"], labelsize=8.5)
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
