"""Bağımsız 112 Acil Çağrı Simülatörü sıralama ve kıyas paneli."""

from __future__ import annotations

import random
import sys
import tracemalloc
from pathlib import Path

from PyQt6.QtCore import QPointF, QRectF, QThread, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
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
from python_app.c_bridge import Call, bench_sort, compute_scores, heap_sort, load_engine, merge_sort

BOYUTLAR_BENCHMARK = [100, 1_000, 5_000, 10_000, 50_000]
BENCHMARK_REPEATS = 5
TUR_ADLARI = ["SAĞLIK", "YANGIN", "ASAYİŞ"]
NODE_COUNT = 1_552
DEFAULT_SEED = 42
SIMULATION_NOW = 500
PRIORITY_SCORE_WEIGHT = 100
MAX_CALL_COUNT = 50_000
CALL_COLORS = {0: "#ff4057", 1: "#ff9f1c", 2: "#55a7ff"}
CALL_TYPE_LABELS = {0: "SAĞLIK", 1: "YANGIN", 2: "ASAYİŞ"}


class ThemeSwitch(QCheckBox):
    """Koyu ve açık görünüm arasında kayan anahtar kontrolü."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(64, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Temayı değiştir")
        self.setAccessibleName("Tema görünümünü değiştir")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        is_light = self.isChecked()
        track = QRectF(3, 4, 54, 28)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#bfdbfe" if is_light else "#334155"))
        painter.drawRoundedRect(track, 14, 14)
        thumb_x = 32 if is_light else 6
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(QRectF(thumb_x, 7, 22, 22))
        if is_light:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#f59e0b"))
            painter.drawEllipse(QRectF(thumb_x + 7.5, 12.5, 7, 7))
            painter.setPen(QPen(QColor("#f59e0b"), 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            center_x, center_y = thumb_x + 11, 18
            for dx, dy in ((0, -7), (0, 7), (-7, 0), (7, 0), (-5, -5), (5, -5), (-5, 5), (5, 5)):
                painter.drawLine(QPointF(center_x + dx * 0.72, center_y + dy * 0.72), QPointF(center_x + dx, center_y + dy))
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#f8d477"))
            painter.drawEllipse(QRectF(thumb_x + 7, 12, 10, 10))
            painter.setBrush(QColor("#ffffff"))
            painter.drawEllipse(QRectF(thumb_x + 11, 10, 9, 9))
            painter.setPen(QPen(QColor("#cbd5e1"), 1.2))
            painter.drawPoint(QPointF(46, 12))
            painter.drawPoint(QPointF(51, 22))


class BenchmarkWorker(QThread):
    """Merge Sort ve Heap Sort'u aynı sabit veri kümelerinde kıyaslar."""

    progress = pyqtSignal(int)
    completed = pyqtSignal(list, list)
    failed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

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
                        "node_id": rng.randrange(NODE_COUNT),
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
        except Exception as exc:  # Arayüzde iş parçacığı hatasını görünür kıl.
            self.failed.emit(str(exc))


class IntegratedMapWidget(MapWidget):
    """Üye 1'in başlangıçtaki koyu yol grafiğini ihbarlarla birlikte gösterir."""

    node_selected = pyqtSignal(int)

    def __init__(self, json_path: str):
        super().__init__(json_path)
        self.call_records: list[dict] = []
        self.selected_call_id: int | None = None
        self.theme = "dark"

    def set_theme(self, theme: str):
        self.theme = "light" if theme == "light" else "dark"
        self.update()

    def paintEvent(self, event):
        """Başlangıç görünümü: koyu zemin, ince yollar ve sade merkez/ihbar işaretleri."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dark = self.theme == "dark"
        background_color = "#12161f" if dark else "#edf2f7"
        road_color = "#2c3545" if dark else "#bdc9d6"
        outline_color = "#10151f" if dark else "#ffffff"
        selection_color = "#f8fafc" if dark else "#142236"
        painter.fillRect(self.rect(), QColor(background_color))
        points = [super(IntegratedMapWidget, self).geo_to_screen(node["lat"], node["lon"]) for node in self.nodes]

        painter.setPen(QPen(QColor(road_color), 1.2))
        for edge in self.edges:
            painter.drawLine(points[edge["u"]], points[edge["v"]])

        facility_colors = {
            "HASTANE": QColor("#00e676"),
            "ITFAIYE": QColor("#ff9100"),
            "POLIS": QColor("#2979ff"),
        }
        facility_shapes = {"HASTANE": "circle", "ITFAIYE": "diamond", "POLIS": "square"}
        for node in self.nodes:
            color = facility_colors.get(node["tip"])
            if color is not None:
                point = points[node["id"]]
                painter.setPen(QPen(QColor(outline_color), 1.5))
                painter.setBrush(QBrush(color))
                shape = facility_shapes[node["tip"]]
                if shape == "square":
                    painter.drawRect(int(point.x() - 6), int(point.y() - 6), 12, 12)
                elif shape == "diamond":
                    painter.drawPolygon(QPolygonF([
                        QPointF(point.x(), point.y() - 8),
                        QPointF(point.x() + 8, point.y()),
                        QPointF(point.x(), point.y() + 8),
                        QPointF(point.x() - 8, point.y()),
                    ]))
                else:
                    painter.drawEllipse(point, 7, 7)

        calls_by_node: dict[int, list[dict]] = {}
        for call in self.call_records:
            calls_by_node.setdefault(int(call["node_id"]), []).append(call)
        for node_id, calls in calls_by_node.items():
            point = points[node_id]
            representative = max(calls, key=lambda call: (float(call["puan"]), -int(call["id"])))
            marker_color = QColor(CALL_COLORS.get(int(representative["tur"]), "#ff4057"))
            if any(int(call["id"]) == self.selected_call_id for call in calls):
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(selection_color), 1.5))
                painter.drawEllipse(point, 9, 9)
            painter.setPen(QPen(QColor(outline_color), 1.0))
            painter.setBrush(QBrush(marker_color))
            painter.drawEllipse(point, 5, 5)
            if len(calls) > 1:
                painter.setPen(QColor(selection_color))
                painter.drawText(QPointF(point.x() + 7, point.y() - 6), f"+{len(calls) - 1}")

    def mousePressEvent(self, event):
        previous_count = len(self.active_calls)
        super().mousePressEvent(event)
        if len(self.active_calls) > previous_count:
            self.node_selected.emit(self.active_calls[-1])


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
    """Haritayı, 112 ihbar önceliklendirmesini ve benchmark'ı tek pencerede sunar."""

    calls_sorted = pyqtSignal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("112 Acil Çağrı Simülatörü — Harita ve Önceliklendirme")
        screen = QApplication.primaryScreen()
        available = screen.availableGeometry() if screen is not None else None
        window_width = min(1_700, available.width() - 32) if available is not None else 1_500
        window_height = min(950, available.height() - 48) if available is not None else 850
        self.resize(window_width, window_height)
        self.setMinimumSize(min(1_250, window_width), min(700, window_height))
        self.calls: list[dict] = []
        self.generation_index = 0
        self.worker: BenchmarkWorker | None = None
        self.theme = "dark"
        self._last_benchmark_results: tuple[list, list] | None = None

        outer = QHBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(12)
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(5)
        outer.addWidget(self.splitter)

        map_container = QWidget()
        map_layout = QVBoxLayout(map_container)
        map_layout.setContentsMargins(0, 0, 0, 0)
        map_layout.setSpacing(8)
        map_title = QLabel("ANKARA · YENİMAHALLE")
        map_title.setObjectName("mapTitle")
        map_info = QLabel(
            '<span style="color:#ff4057">●</span> Sağlık&nbsp;&nbsp;'
            '<span style="color:#ff9f1c">●</span> Yangın&nbsp;&nbsp;'
            '<span style="color:#55a7ff">●</span> Asayiş&nbsp;&nbsp;'
            '<span style="color:#64748b">│</span>&nbsp;&nbsp;'
            '<span style="color:#2979ff">■</span> Polis&nbsp;&nbsp;'
            '<span style="color:#ff9100">◆</span> İtfaiye&nbsp;&nbsp;'
            '<span style="color:#00e676">●</span> Hastane'
        )
        map_info.setTextFormat(Qt.TextFormat.RichText)
        map_info.setObjectName("mapHint")
        self.map_widget = IntegratedMapWidget(str(ROOT / "data" / "ankara_yenimahalle.json"))
        self.map_widget.setMinimumSize(560, 600)
        self.map_widget.setObjectName("mapCanvas")
        self.map_widget.node_selected.connect(self.add_map_call)
        map_layout.addWidget(map_title)
        map_layout.addWidget(map_info)
        map_layout.addWidget(self.map_widget, 1)
        self.splitter.addWidget(map_container)

        panel_container = QWidget()
        root = QVBoxLayout(panel_container)
        root.setContentsMargins(6, 0, 0, 0)
        root.setSpacing(10)
        panel_top = QHBoxLayout()
        panel_heading = QLabel("112 KOMUTA MERKEZİ")
        panel_heading.setObjectName("panelHeading")
        panel_top.addWidget(panel_heading)
        panel_top.addStretch(1)
        self.theme_switch = ThemeSwitch()
        panel_top.addWidget(self.theme_switch)
        root.addLayout(panel_top)
        self.status = QLabel("Kuyruk boş · ihbar eklemek için haritadan kavşak seçin veya kayıt üretin.")
        self.status.setObjectName("statusCard")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.tabs = QTabWidget()
        queue_tab = QWidget()
        queue_layout = QVBoxLayout(queue_tab)
        queue_layout.setContentsMargins(12, 14, 12, 10)
        queue_layout.setSpacing(12)

        create_group = QGroupBox("İhbar oluştur")
        create_form = QFormLayout(create_group)
        create_form.setContentsMargins(12, 18, 12, 12)
        create_form.setVerticalSpacing(10)
        create_form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        generate_row = QHBoxLayout()
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, MAX_CALL_COUNT)
        self.count_spin.setValue(BOYUTLAR_BENCHMARK[0])
        self.count_spin.setMinimumWidth(110)
        self.generate_button = QPushButton("Rastgele ekle")
        self.generate_button.setObjectName("primaryButton")
        self.generate_button.setToolTip("Seçilen adet kadar yeni kayıt ekler; mevcut ihbarları korur.")
        generate_row.addWidget(self.count_spin)
        generate_row.addWidget(self.generate_button, 1)
        create_form.addRow("Yeni kayıt sayısı", generate_row)

        map_hint = QLabel("Haritadan kayıt eklemek için tür ve önceliği seçip bir kavşağa tıklayın.")
        map_hint.setWordWrap(True)
        map_hint.setObjectName("mutedHint")
        create_form.addRow(map_hint)
        self.sort_combo = QComboBox()
        self.sort_combo.addItems(["Merge Sort", "Heap Sort"])
        self.call_type_combo = QComboBox()
        self.call_type_combo.addItems(["SAĞLIK", "YANGIN", "ASAYİŞ"])
        self.priority_spin = QSpinBox()
        self.priority_spin.setRange(1, 5)
        self.priority_spin.setValue(3)
        self.priority_spin.setFixedWidth(120)
        create_form.addRow("İhbar türü", self.call_type_combo)
        create_form.addRow("Öncelik", self.priority_spin)
        queue_layout.addWidget(create_group)

        sort_group = QGroupBox("Öncelik sıralaması")
        sort_row = QHBoxLayout(sort_group)
        sort_row.setContentsMargins(12, 18, 12, 12)
        sort_row.addWidget(self.sort_combo, 1)
        self.sort_button = QPushButton("Sırala")
        self.sort_button.setObjectName("primaryButton")
        sort_row.addWidget(self.sort_button)
        queue_layout.addWidget(sort_group)
        self.queue_feedback = QLabel("İhbar üretin veya haritadan bir kavşak seçin.")
        self.queue_feedback.setObjectName("inlineFeedback")
        self.queue_feedback.setWordWrap(True)
        queue_layout.addWidget(self.queue_feedback)

        table_header = QHBoxLayout()
        table_title = QLabel("İhbar kuyruğu")
        table_title.setObjectName("sectionTitle")
        self.queue_count = QLabel("0 kayıt")
        self.queue_count.setObjectName("countBadge")
        table_header.addWidget(table_title)
        table_header.addStretch(1)
        table_header.addWidget(self.queue_count)
        queue_layout.addLayout(table_header)

        self.table = QTableWidget(0, 5)
        self.table.setObjectName("callsTable")
        self.table.setHorizontalHeaderLabels(["ID", "Tür", "Öncelik", "Bekleme (dk)", "Puan"])
        self.table.setSortingEnabled(False)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(38)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._table_selection_changed)
        queue_layout.addWidget(self.table, 1)
        self.tabs.addTab(queue_tab, "İhbarlar")

        benchmark_tab = QWidget()
        benchmark_layout = QVBoxLayout(benchmark_tab)
        benchmark_layout.setContentsMargins(14, 14, 14, 14)
        comparison_label = QLabel("Aynı veride iki yöntemi karşılaştır")
        comparison_label.setObjectName("sectionTitle")
        benchmark_layout.addWidget(comparison_label)
        self.benchmark_feedback = QLabel(
            "100–50.000 kayıt · her boyutta 5 tekrar · bellek: Python ölçümü + C ek alan tahmini."
        )
        self.benchmark_feedback.setObjectName("inlineFeedback")
        self.benchmark_feedback.setWordWrap(True)
        benchmark_layout.addWidget(self.benchmark_feedback)
        self.bench_button = QPushButton("Benchmark çalıştır")
        self.bench_button.setObjectName("primaryButton")
        benchmark_layout.addWidget(self.bench_button)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        benchmark_layout.addWidget(self.progress)

        self.figure = Figure(figsize=(7, 7))
        self.canvas = ScrollableFigureCanvas(self.figure)
        self.canvas.setMinimumHeight(760)
        self.chart_scroll = QScrollArea()
        self.chart_scroll.setObjectName("chartScroll")
        self.chart_scroll.setWidgetResizable(True)
        self.chart_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.chart_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.chart_scroll.setWidget(self.canvas)
        benchmark_layout.addWidget(self.chart_scroll, 1)
        initial_axis = self.figure.add_subplot(111)
        self._style_axis(initial_axis)
        initial_axis.axis("off")
        self.canvas.draw_idle()
        self.tabs.addTab(benchmark_tab, "Performans")
        root.addWidget(self.tabs, 1)

        self.splitter.addWidget(panel_container)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([int(window_width * 0.57), int(window_width * 0.43)])

        self.generate_button.clicked.connect(self.generate_calls)
        self.sort_button.clicked.connect(self.sort_calls)
        self.bench_button.clicked.connect(self.run_benchmark)
        self.theme_switch.toggled.connect(self._set_theme_from_switch)
        self._apply_theme()
        try:
            load_engine()
        except (OSError, FileNotFoundError) as exc:
            self.status.setText(str(exc))
            self.status.setProperty("error", True)
            self._apply_theme()

    def _theme_colors(self) -> dict[str, str]:
        if self.theme == "light":
            return {
                "app": "#f1f5f9", "panel": "#ffffff", "field": "#ffffff",
                "header": "#e5edf5", "alternate": "#f4f7fb", "grid": "#d5dee8",
                "text": "#1e293b", "muted": "#64748b", "border": "#cbd5e1",
                "status": "#eaf3fc", "selection": "#c9e1f5", "accent": "#1976b2",
                "accent_hover": "#146493", "merge": "#1976b2", "heap": "#d97706",
            }
        return {
            "app": "#10151f", "panel": "#121a26", "field": "#1a2432",
            "header": "#202d3e", "alternate": "#1a2432", "grid": "#263447",
            "text": "#e5edf7", "muted": "#9aa9bd", "border": "#35455b",
            "status": "#172435", "selection": "#244b70", "accent": "#1769aa",
            "accent_hover": "#2183cb", "merge": "#55a7ff", "heap": "#ff9f1c",
        }

    def _apply_theme(self):
        colors = self._theme_colors()
        self.setStyleSheet(f"""
            QWidget {{ background:{colors['app']}; color:{colors['text']}; font-size:13px; }}
            QSplitter::handle {{ background:{colors['border']}; border-radius:2px; }}
            #mapTitle,#panelHeading {{ color:{colors['text']}; font-size:18px; font-weight:700; letter-spacing:1px; }}
            #mutedHint {{ color:{colors['muted']}; }}
            #mapHint {{ background:transparent; color:{colors['text']}; border:0; padding:0 0 2px 0; }}
            #statusCard {{ background:transparent; color:{colors['muted']}; border:0; padding:2px 0; }}
            #statusCard[error="true"] {{ background:transparent; color:{'#9f1239' if self.theme == 'light' else '#ffd6dc'}; border:0; }}
            #inlineFeedback {{ background:{colors['panel']}; color:{colors['muted']}; border-radius:6px; padding:8px 10px; }}
            #chartScroll {{ background:{colors['app']}; border:0; }}
            #chartScroll QWidget {{ background:{colors['app']}; }}
            #chartScroll QScrollBar:vertical {{ background:{colors['field']}; width:15px; margin:2px; border-radius:7px; }}
            #chartScroll QScrollBar::handle:vertical {{ background:{'#94a3b8' if self.theme == 'light' else '#64748b'}; min-height:46px; border-radius:6px; }}
            #chartScroll QScrollBar::handle:vertical:hover {{ background:{'#64748b' if self.theme == 'light' else '#a8b7ca'}; }}
            #chartScroll QScrollBar::add-line:vertical,#chartScroll QScrollBar::sub-line:vertical {{ height:0; border:0; background:transparent; }}
            #chartScroll QScrollBar::add-page:vertical,#chartScroll QScrollBar::sub-page:vertical {{ background:transparent; }}
            QGroupBox {{ border:1px solid {colors['border']}; border-radius:9px; margin-top:10px; padding-top:7px; font-weight:600; color:{colors['text']}; }}
            QGroupBox::title {{ subcontrol-origin:margin; left:12px; padding:0 5px; color:{colors['muted']}; }}
            QPushButton,QComboBox,QSpinBox {{ background:{colors['field']}; color:{colors['text']}; padding:7px 9px; border:1px solid {colors['border']}; border-radius:6px; min-height:26px; }}
            QPushButton:hover {{ background:{colors['header']}; }}
            QPushButton:pressed {{ background:{colors['selection']}; }}
            QPushButton#primaryButton {{ background:{colors['accent']}; border-color:{colors['accent']}; color:white; font-weight:700; }}
            QPushButton#primaryButton:hover {{ background:{colors['accent_hover']}; }}
            QComboBox::drop-down {{ border:0; width:22px; }}
            QSpinBox::up-button,QSpinBox::down-button {{ width:18px; background:{colors['header']}; border:0; }}
            QTableWidget {{ background:{colors['panel']}; alternate-background-color:{colors['alternate']}; gridline-color:{colors['grid']}; border:1px solid {colors['border']}; border-radius:7px; selection-background-color:{colors['selection']}; selection-color:{colors['text']}; }}
            QTableWidget::item {{ padding:5px; }}
            QHeaderView::section {{ background:{colors['header']}; color:{colors['text']}; padding:9px 6px; border:0; border-bottom:1px solid {colors['border']}; font-weight:700; }}
            QTabWidget::pane {{ border:1px solid {colors['border']}; border-radius:8px; top:-1px; background:{colors['panel']}; }}
            QTabBar::tab {{ background:{colors['field']}; color:{colors['muted']}; padding:10px 17px; margin-right:4px; border-top-left-radius:6px; border-top-right-radius:6px; }}
            QTabBar::tab:selected {{ background:{colors['header']}; color:{colors['text']}; font-weight:700; }}
            QProgressBar {{ border:1px solid {colors['border']}; border-radius:5px; text-align:center; background:{colors['field']}; color:{colors['text']}; }}
            QProgressBar::chunk {{ background:{colors['accent']}; border-radius:4px; }}
            QToolTip {{ background:{colors['header']}; color:{colors['text']}; border:1px solid {colors['border']}; }}
        """)
        self.map_widget.set_theme(self.theme)
        self.figure.set_facecolor(colors["app"])
        if self._last_benchmark_results is not None:
            self._draw_benchmark(*self._last_benchmark_results)
        else:
            for axis in self.figure.axes:
                self._style_axis(axis)
                for label in axis.texts:
                    label.set_color(colors["muted"])
            self.canvas.draw_idle()

    def _set_theme_from_switch(self, light_enabled: bool):
        self.theme = "light" if light_enabled else "dark"
        self._apply_theme()

    def generate_calls(self):
        """Tekrarlanabilir ama her üretimde farklı yeni ihbarlar ekler."""
        remaining = MAX_CALL_COUNT - len(self.calls)
        if remaining <= 0:
            self.queue_feedback.setText("İhbar sınırına ulaşıldı; önce listedeki kayıt sayısını azaltın.")
            return
        batch_size = min(self.count_spin.value(), remaining)
        rng = random.Random(DEFAULT_SEED + self.generation_index)
        self.generation_index += 1
        first_id = max((int(item["id"]) for item in self.calls), default=-1) + 1
        new_calls = []
        for offset in range(batch_size):
            tick = rng.randrange(0, 500)
            priority = rng.randrange(1, 6)
            waiting = max(0, SIMULATION_NOW - tick)
            new_calls.append(
                {
                    "id": first_id + offset,
                    "node_id": rng.randrange(NODE_COUNT),
                    "tur": rng.randrange(3),
                    "oncelik": priority,
                    "gelis_tick": tick,
                    "puan": float(priority * PRIORITY_SCORE_WEIGHT + waiting),
                }
            )
        self.calls.extend(new_calls)
        self.calls = compute_scores(self.calls, SIMULATION_NOW, PRIORITY_SCORE_WEIGHT, 1.0)
        self._show_calls(self.calls)
        self._update_map_calls(self.calls)
        note = " · proje sınırı nedeniyle adet azaltıldı" if batch_size < self.count_spin.value() else ""
        self.queue_feedback.setText(f"{batch_size:,} yeni kayıt eklendi · kuyrukta toplam {len(self.calls):,} ihbar var{note}.")

    def add_map_call(self, node_id: int):
        """Haritada seçilen kavşağı yeni ve puanlanmış bir ihbara dönüştürür."""
        if len(self.calls) >= MAX_CALL_COUNT:
            self.queue_feedback.setText("En fazla 50.000 ihbar tutulabilir; yeni harita ihbarı eklenemedi.")
            return
        call_id = max((item["id"] for item in self.calls), default=-1) + 1
        wait = (call_id * 23 + node_id) % SIMULATION_NOW
        call_type = self.call_type_combo.currentIndex()
        self.calls.append(
            {
                "id": call_id,
                "node_id": node_id,
                "tur": call_type,
                "oncelik": self.priority_spin.value(),
                "gelis_tick": SIMULATION_NOW - wait,
                "puan": 0.0,
            }
        )
        self.calls = compute_scores(self.calls, SIMULATION_NOW, PRIORITY_SCORE_WEIGHT, 1.0)
        self.sort_calls()
        self.queue_feedback.setText(
            f"Haritaya {CALL_TYPE_LABELS[call_type]} ihbarı eklendi · kavşak {node_id} · öncelik {self.priority_spin.value()}"
        )

    def _update_map_calls(self, calls: list[dict]):
        """Sıralama panelindeki tür ve konum bilgisini harita katmanına aktarır."""
        self.map_widget.call_records = list(calls)
        self.map_widget.active_calls = list(dict.fromkeys(int(item["node_id"]) for item in calls))
        self.map_widget.update()
        if calls:
            self.status.setText(f"Kuyrukta {len(calls):,} ihbar · {len(self.map_widget.active_calls):,} farklı kavşak.")
        else:
            self.status.setText("Kuyruk boş · ihbar eklemek için haritadan kavşak seçin veya kayıt üretin.")

    def sort_calls(self):
        """İhbarları seçili C algoritmasıyla sıralayıp ana arayüze sinyal verir."""
        try:
            if not self.calls:
                self.generate_calls()
            algo = self.sort_combo.currentIndex()
            selected = merge_sort if algo == 0 else heap_sort
            duration_ms = bench_sort(algo, self.calls, repeats=1)
            tracemalloc.start()
            result = selected(self.calls)
            _, peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()
            self._show_calls(result)
            self._update_map_calls(result)
            self.calls_sorted.emit(result)
            stability = "kararlı" if algo == 0 else "kararlı değil"
            self.queue_feedback.setText(
                f"{len(result):,} ihbar sıralandı · C süresi {duration_ms:.3f} ms · "
                f"Python pik belleği {peak:,} byte · {stability}"
            )
        except Exception as exc:
            self.queue_feedback.setText(f"Sıralama yapılamadı: {exc}")

    def _show_calls(self, calls: list[dict]):
        self.queue_count.setText(f"{len(calls):,} kayıt")
        self.table.setRowCount(len(calls))
        now_tick = SIMULATION_NOW
        for row, item in enumerate(calls):
            values = [
                item["id"],
                TUR_ADLARI[int(item["tur"])],
                item["oncelik"],
                max(0, now_tick - item["gelis_tick"]),
                f"{item['puan']:.2f}",
            ]
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                if column in (0, 2, 3, 4):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if column == 1:
                    cell.setForeground(QColor(CALL_COLORS[int(item["tur"])]))
                self.table.setItem(row, column, cell)

    def _table_selection_changed(self):
        """Seçili kuyruk kaydını haritada halka ile vurgular."""
        row = self.table.currentRow()
        if row < 0 or row >= self.table.rowCount():
            return
        id_item = self.table.item(row, 0)
        if id_item is None:
            return
        selected_id = int(id_item.text())
        call = next((item for item in self.calls if int(item["id"]) == selected_id), None)
        if call is None:
            return
        self.map_widget.selected_call_id = selected_id
        self.map_widget.update()
        self.queue_feedback.setText(
            f"Seçili ihbar #{selected_id} · {CALL_TYPE_LABELS[int(call['tur'])]} · "
            f"öncelik {call['oncelik']} · kavşak {call['node_id']} · puan {call['puan']:.2f}"
        )

    def run_benchmark(self):
        """Beş ölçekli benchmark işini QThread üzerinde başlatır."""
        if self.worker is not None and self.worker.isRunning():
            return
        self.worker = BenchmarkWorker(self)
        self.worker.progress.connect(self.progress.setValue)
        self.worker.completed.connect(self._benchmark_done)
        self.worker.failed.connect(self._benchmark_failed)
        self.progress.setValue(0)
        self.progress.setVisible(True)
        self.bench_button.setEnabled(False)
        self.benchmark_feedback.setText("Benchmark çalışıyor · ölçümler arayüzü dondurmadan alınıyor…")
        self.worker.start()

    def _benchmark_done(self, durations: list, memory: list):
        self._last_benchmark_results = (durations, memory)
        self._draw_benchmark(durations, memory)
        self.chart_scroll.verticalScrollBar().setValue(0)
        self.benchmark_feedback.setText(
            f"5 tekrar ortalaması · 50.000 kayıt\n"
            f"Süre: Merge {durations[0][-1]:.3f} ms  |  Heap {durations[1][-1]:.3f} ms\n"
            f"Ek bellek tahmini: Merge {memory[0][-1]:.2f} MiB  |  Heap {memory[1][-1]:.2f} MiB"
        )
        self.progress.setVisible(False)
        self.bench_button.setEnabled(True)

    def _draw_benchmark(self, durations: list, memory: list):
        colors = self._theme_colors()
        self.figure.clear()
        time_axis, memory_axis = self.figure.subplots(2, 1)
        self._style_axis(time_axis)
        self._style_axis(memory_axis)
        algorithms = (("Merge Sort", colors["merge"]), ("Heap Sort", colors["heap"]))
        for index, (name, color) in enumerate(algorithms):
            time_axis.plot(BOYUTLAR_BENCHMARK, durations[index], marker="o", color=color, label=name)
        time_axis.set_xscale("log")
        time_axis.set_yscale("log")
        time_axis.set_xlabel("İhbar sayısı")
        time_axis.set_ylabel("Süre (ms)")
        time_axis.set_title("Çalışma süresi", color=colors["text"], pad=8, fontsize=11)
        time_axis.xaxis.labelpad = 3
        legend = time_axis.legend(facecolor=colors["panel"], edgecolor=colors["border"])
        for legend_text in legend.get_texts():
            legend_text.set_color(colors["text"])
        memory_axis.bar(
            [n * 0.9 for n in BOYUTLAR_BENCHMARK], memory[0],
            color=algorithms[0][1], label=algorithms[0][0],
            width=[n * 0.16 for n in BOYUTLAR_BENCHMARK],
        )
        memory_axis.bar(
            [n * 1.1 for n in BOYUTLAR_BENCHMARK], memory[1],
            color=algorithms[1][1], label=algorithms[1][0],
            width=[n * 0.16 for n in BOYUTLAR_BENCHMARK],
        )
        memory_axis.set_xscale("log")
        memory_axis.set_xlabel("İhbar sayısı")
        memory_axis.set_ylabel("Ek bellek (MiB)")
        memory_axis.set_title("Ek bellek tahmini", color=colors["text"], pad=8, fontsize=11)
        memory_axis.xaxis.labelpad = 3
        memory_legend = memory_axis.legend(facecolor=colors["panel"], edgecolor=colors["border"])
        for legend_text in memory_legend.get_texts():
            legend_text.set_color(colors["text"])
        self.figure.subplots_adjust(left=0.11, right=0.98, top=0.94, bottom=0.1, hspace=0.38)
        self.canvas.draw_idle()

    def _style_axis(self, axis):
        """Grafik alanını etkin açık veya koyu temaya uyarlar."""
        colors = self._theme_colors()
        axis.set_facecolor(colors["panel"])
        axis.tick_params(colors=colors["text"], labelsize=9)
        axis.xaxis.label.set_color(colors["text"])
        axis.yaxis.label.set_color(colors["text"])
        axis.grid(True, which="both", color=colors["grid"], alpha=0.7)
        for spine in axis.spines.values():
            spine.set_color(colors["border"])

    def _benchmark_failed(self, message: str):
        self.benchmark_feedback.setText(f"Benchmark başarısız: {message}")
        self.progress.setVisible(False)
        self.bench_button.setEnabled(True)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    panel = ControlPanel()
    panel.show()
    sys.exit(app.exec())
