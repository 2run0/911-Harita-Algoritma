"""112 Ankara komuta merkezi. Uygulama giriş noktası."""
from __future__ import annotations

import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import math
import time
from PyQt6.QtCore import QLineF, QSignalBlocker, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QApplication, QBoxLayout, QComboBox, QDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QProgressBar, QPushButton,
    QScrollArea, QSizePolicy, QSpinBox, QSplitter, QStackedWidget, QTabWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)
from collections import Counter
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from python_app import experiment_inputs as experiments
from python_app.analysis_charts import number, performance_rows
from python_app.analysis_panel import AnalysisPanelMixin, ScrollableFigureCanvas
from python_app.analysis_workers import BenchmarkWorker, CrisisABWorker
from python_app.c_bridge import compare_search_call, load_engine
from python_app.map_viewer import load_map_json
from python_app.operation_map import CachedMapWidget
from python_app.scenarios import AB_MODES, SCENARIO_CATALOG, apply_scenario_to_engine
from python_app.simulation import (
    DONUSTE, MAX_CALL_COUNT, MUDAHALEDE, MUSAIT, SLA_THRESHOLD_MIN, SimulationEngine, YOLDA,
)
from python_app.ui_theme import (
    ANIM_INTERVAL_MS, CALL_COLORS_DARK, DEFAULT_MAP_PATH, DEFAULT_SEED, SPEED_OPTIONS,
    STEP_GLIDE_MS, THEMES, TRAFFIC_MULTIPLIER, TUR_ADLARI, TUR_EKIP_ONEK,
    VEHICLE_STATE_COLORS_DARK, VEHICLE_STATE_LABELS,
)
from python_app.ui_widgets import CriticalFilter, StatPill, SunMoonSwitch


class TickWorker(QThread):
    """Yoğun turda motoru tek iş parçacığında ilerletir. Qt nesnelerine dokunmaz."""

    def __init__(self, engine, parent):
        super().__init__(parent)
        self.engine = engine
        self.events = []
        self.error = None

    def run(self):
        try:
            self.events = self.engine.tick()
        except Exception as exc:
            self.error = exc


class ControlPanel(AnalysisPanelMixin, QWidget):
    """112 Ankara Komuta Merkezi — Simülasyon ve dört sekmeli komuta paneli."""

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
        self._tick_worker = None
        self._pending_roads = []
        self.worker: BenchmarkWorker | None = None
        self.ab_worker: CrisisABWorker | None = None
        self._last_benchmark_payload: dict | None = None
        self._last_ab_report: dict | None = None
        self.engine_error: str | None = None
        self._call_meta: dict[int, dict] = {}
        self._vehicle_codes: dict[int, str] = {}
        self._team_filter_tur: int | None = None
        self._saved_panel_width: int = max(460, int(window_width * 0.32))

        self._baseline = None
        self._timeline = {}
        self._replay_until = None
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
                f"[dk 0] Komuta merkezi hazır ({number(len(self.engine.nodes))} kavşak, "
                f"{number(len(self.engine.edges))} kenar, {len(self.map_widget.centers)} birim)."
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

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_header()

    def _fit_header(self):
        if hasattr(self, "theme_switch"):
            self.stats_row.invalidate()
            required = (self.command_row.sizeHint().width() + self.stats_row.sizeHint().width()
                        + self.theme_switch.width() + 36)
            compact = self.layout().contentsRect().width() < required
            self.bar_layout.setDirection(QBoxLayout.Direction.TopToBottom if compact
                                         else QBoxLayout.Direction.LeftToRight)
            self.top_bar.layout().setAlignment(self.theme_switch, Qt.AlignmentFlag.AlignTop if compact
                                               else Qt.AlignmentFlag.AlignVCenter)

    def _build_ui(self, window_width: int):
        root_v = QVBoxLayout(self)
        root_v.setContentsMargins(10, 8, 10, 10)
        root_v.setSpacing(8)

        # ==================== 1. TEK İNCE ÜST KOMUTA ŞERİDİ (~48 px) ====================
        self.top_bar = QFrame()
        self.top_bar.setObjectName("topCommandBar")
        header = QHBoxLayout(self.top_bar)
        header.setContentsMargins(9, 5, 9, 5)
        header.setSpacing(7)
        self.bar_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        header.addLayout(self.bar_layout, 1)
        self.bar_layout.setSpacing(7)
        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.command_row = top_row
        self.bar_layout.addLayout(top_row)

        brand = QLabel("112 KOMUTA MERKEZİ")
        brand.setObjectName("brandHeading")
        brand.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        top_row.addWidget(brand)

        self.scenario_combo = QComboBox()
        self.scenario_combo.addItem("Senaryo: Normal Akış", "normal")
        for key, spec in SCENARIO_CATALOG.items():
            self.scenario_combo.addItem(f"Afet: {spec['title']}", key)
        self.scenario_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        top_row.addWidget(self.scenario_combo)

        top_row.addSpacing(4)
        self.play_pause_button = QPushButton("▶ Başlat")
        self.play_pause_button.setObjectName("primaryButton")
        self.step_button = QPushButton("+1 Dk")
        self.reset_button = QPushButton("Sıfırla")
        self.speed_combo = QComboBox()
        for label, _ in SPEED_OPTIONS:
            self.speed_combo.addItem("Hız: " + label.split()[0])
            self.speed_combo.setItemData(self.speed_combo.count()-1, label, Qt.ItemDataRole.ToolTipRole)
        self.speed_combo.setCurrentIndex(1)
        self._on_speed_changed(1)

        top_row.addWidget(self.play_pause_button)
        top_row.addWidget(self.step_button)
        self.trace_button = QPushButton("Karar adımları")
        self.trace_button.setToolTip("Son atama turunu incele")
        self.trace_button.clicked.connect(self._open_trace)
        top_row.addWidget(self.trace_button)
        top_row.addWidget(self.reset_button)
        top_row.addWidget(self.speed_combo)

        top_row.addStretch(1)
        top_row = QHBoxLayout()
        top_row.setSpacing(7)
        self.stats_row = top_row
        self.bar_layout.addLayout(top_row)

        total_teams = len(self.engine.vehicles)
        self.card_clock = StatPill("Saat", "0 dk")
        self.card_pending = StatPill("Bekleyen", "0")
        self.card_critical = StatPill("Kritik bekleyen", "0")
        self.card_critical.setToolTip("Atama bekleyen, önceliği 5 olan çağrı sayısı. Filtre bu sayıyı değiştirmez.")
        self.card_active = StatPill("Müdahale", "0")
        self.card_done = StatPill("Tamamlanan", "0")
        self.card_teams = StatPill("Müsait", f"{total_teams}/{total_teams}")
        for pill in (self.card_clock, self.card_pending, self.card_critical, self.card_active, self.card_done, self.card_teams):
            top_row.addWidget(pill)

        top_row.addSpacing(4)
        self.theme_switch = SunMoonSwitch()
        self.toggle_panel_button = QPushButton("◫ Panel")
        self.toggle_panel_button.setToolTip("Sağ komuta panelini gizle veya göster")
        self.toggle_panel_button.setCursor(Qt.CursorShape.PointingHandCursor)
        top_row.addWidget(self.toggle_panel_button)
        header.addWidget(self.theme_switch, 0, Qt.AlignmentFlag.AlignTop)

        root_v.addWidget(self.top_bar)

        # ==================== 2. ANA GÖVDE: %68 HARİTA + %32 SADE SAĞ PANEL ====================
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(7)
        self.splitter.setChildrenCollapsible(True)
        root_v.addWidget(self.splitter, 1)

        # Sol: Tam Odaklı Merkez Ankara Haritası (üstünde kalabalık başlık/şerit yok)
        self.map_widget = CachedMapWidget(str(self.map_path), map_data=self._map_data)
        self.map_widget.vehicle_codes = self._vehicle_codes
        self.map_widget.setMinimumSize(580, 480)
        self.splitter.addWidget(self.map_widget)

        # Sağ: İç İçe Çerçevesiz 3 Sekmeli Ferah Panel
        self.right_panel = QWidget()
        self.right_panel.setMinimumWidth(470)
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
        self.demand_spin = QSpinBox()
        self.demand_spin.setRange(1, 3)
        self.demand_spin.setSuffix(" ekip")
        self.demand_spin.setToolTip("Haritadan açılan çağrı için gerekli ekip sayısı")
        self.random_calls_button = QPushButton("+3 Örnek")
        self.random_calls_button.setObjectName("primaryButton")
        create_row.addWidget(self.call_type_combo, 2)
        create_row.addWidget(self.priority_spin, 2)
        create_row.addWidget(self.demand_spin, 2)
        create_row.addWidget(self.random_calls_button, 3)
        op_layout.addLayout(create_row)

        # Satır 2: C11 Linear vs Binary #ID Arama
        search_row = QHBoxLayout()
        search_row.setSpacing(7)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Çağrı numarası ara…")
        self.search_button = QPushButton("Ara")
        search_row.addWidget(self.search_input, 1)
        search_row.addWidget(self.search_button)
        self.critical_filter = CriticalFilter("Yalnız kritik")
        self.critical_filter.setObjectName("criticalFilter")
        self.critical_filter.setToolTip("Listelerde ve haritada yalnızca önceliği 5 olan çağrıları göster.")
        self.critical_filter.toggled.connect(self._filter_critical)
        search_row.addWidget(self.critical_filter)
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
        self.history_button = QPushButton("Geçmiş")
        self.history_button.setCheckable(True)
        self.history_button.setObjectName("segmentButton")
        self.history_button.clicked.connect(lambda: self._switch_call_view(2))
        seg_row.addWidget(self.history_button, 1)
        op_layout.addLayout(seg_row)

        self.call_stack = QStackedWidget()
        self.active_table = QTableWidget(0, 5)
        self.active_table.setHorizontalHeaderLabels(["Çağrı", "Tür", "Öncelik", "Görevli Ekip", "Kalan"])
        self.active_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.active_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        self.active_table.verticalHeader().setVisible(False)
        self.active_table.verticalHeader().setDefaultSectionSize(47)
        self.active_table.setAlternatingRowColors(True)
        self.active_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.active_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self.pending_table = QTableWidget(0, 7)
        self.pending_table.setHorizontalHeaderLabels(["Çağrı", "Tür", "Öncelik", "Ekip", "Bekleme", "Puan", "Rota"])
        self.pending_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column in (2, 3, 4, 6):
            self.pending_table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        self.pending_table.setColumnHidden(6, True)
        self.pending_table.verticalHeader().setVisible(False)
        self.pending_table.verticalHeader().setDefaultSectionSize(31)
        self.pending_table.setAlternatingRowColors(True)
        self.pending_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.pending_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self.call_stack.addWidget(self.active_table)
        self.call_stack.addWidget(self.pending_table)
        self.history_table = QTableWidget(0, 5)
        self.history_table.setHorizontalHeaderLabels(["Çağrı", "Tür", "Öncelik", "Ekip", "Bitiş"])
        self.history_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.history_table.verticalHeader().hide()
        self.history_table.setAlternatingRowColors(True)
        self.history_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.history_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.history_table.itemSelectionChanged.connect(self._history_selected)
        self.call_stack.addWidget(self.history_table)
        self._history_key = None
        self._history_rows = {}
        op_layout.addWidget(self.call_stack, 4)
        self.page_box = QWidget()
        pages = QHBoxLayout(self.page_box)
        pages.setContentsMargins(0, 0, 0, 0)
        self.prev_page = QPushButton("Önceki")
        self.next_page = QPushButton("Sonraki")
        self.page_text = QLabel()
        self.page_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pages.addWidget(self.prev_page)
        pages.addWidget(self.page_text, 1)
        pages.addWidget(self.next_page)
        self.pending_page = 0
        self.pending_pages = 1
        self.page_size = 100
        self.prev_page.clicked.connect(lambda: self._change_page(-1))
        self.next_page.clicked.connect(lambda: self._change_page(1))
        self.page_box.hide()
        op_layout.addWidget(self.page_box)

        self.call_detail = QLabel()
        self.call_detail.setWordWrap(True)
        self.call_detail.setObjectName("mutedHint")
        op_layout.addWidget(self.call_detail)
        # Alt: Katlanabilir Operasyon Kayıtları
        self.log_toggle_btn = QPushButton("▾ Operasyon Kayıtları")
        self.log_toggle_btn.setObjectName("flatToggle")
        self.log_toggle_btn.setCheckable(True)
        self.log_toggle_btn.setChecked(True)
        op_layout.addWidget(self.log_toggle_btn)

        self.event_log = QListWidget()
        self.event_log.setObjectName("eventLog")
        self.event_log.setAlternatingRowColors(True)
        self.event_log.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.event_log.setWordWrap(True)
        self.event_log.setMaximumHeight(105)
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
        self.dispatch_combo.addItems(["Knapsack DP · Puan", "Greedy · Puan / ekip",
                                      "Kesin (≤8) · Üzeri DP"])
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
        self.vehicle_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.vehicle_table.verticalHeader().setVisible(False)
        self.vehicle_table.verticalHeader().setDefaultSectionSize(31)
        self.vehicle_table.setAlternatingRowColors(True)
        self.vehicle_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.vehicle_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        teams_layout.addWidget(self.vehicle_table, 1)

        decision_card = QFrame()
        decision_card.setObjectName("subtleCard")
        decision_layout = QVBoxLayout(decision_card)
        decision_layout.setContentsMargins(12, 9, 12, 9)
        decision_layout.setSpacing(4)
        decision_title = QLabel("Atama Kararı")
        decision_title.setObjectName("sectionTitle")
        self.assignment_feedback = QLabel("Bir çağrı veya ekip seçin.")
        self.assignment_feedback.setObjectName("mutedHint")
        self.assignment_feedback.setWordWrap(True)
        self.assignment_feedback.setMinimumHeight(38)
        decision_layout.addWidget(decision_title)
        decision_layout.addWidget(self.assignment_feedback)
        teams_layout.addWidget(decision_card)

        self.tabs.addTab(teams_tab, "Ekipler ve algoritmalar")

        # ---------- Sekme 3: Analiz ----------
        analiz_tab = QWidget()
        analiz_layout = QVBoxLayout(analiz_tab)
        analiz_layout.setContentsMargins(12, 12, 12, 12)
        analiz_layout.setSpacing(9)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self.btn_mode_ab = QPushButton("Kriz karşılaştırması")
        self.btn_mode_ab.setCheckable(True)
        self.btn_mode_ab.setChecked(True)
        self.btn_mode_ab.setObjectName("segmentButton")
        self.btn_mode_bench = QPushButton("Performans")
        self.btn_mode_bench.setCheckable(True)
        self.btn_mode_bench.setObjectName("segmentButton")
        mode_row.addWidget(self.btn_mode_ab, 1)
        mode_row.addWidget(self.btn_mode_bench, 1)
        self.study_button = QPushButton("Deney özeti")
        self.study_button.clicked.connect(self._study_results)
        mode_row.addWidget(self.study_button)
        analiz_layout.addLayout(mode_row)

        self.analysis_stack = QStackedWidget()

        # --- Sayfa 3A: Kriz karşılaştırması Karnesi ---
        ab_page = QWidget()
        ab_v = QVBoxLayout(ab_page)
        ab_v.setContentsMargins(0, 4, 0, 0)
        ab_v.setSpacing(8)

        ab_ctrl = QHBoxLayout()
        ab_ctrl.setSpacing(7)
        self.ab_scenario_combo = QComboBox()
        for key, spec in SCENARIO_CATALOG.items():
            self.ab_scenario_combo.addItem(spec["title"], key)
        self.ab_mode = QComboBox()
        self.ab_mode.addItems(list(AB_MODES))
        self.ab_mode.setMinimumContentsLength(9)
        self.ab_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.ab_mode.setToolTip("Tüm grup: Greedy / Dijkstra / Heap ile Knapsack / A* / Merge")
        ab_ctrl.addWidget(self.ab_mode)
        self.ab_run_button = QPushButton("Karşılaştır")
        self.ab_run_button.setObjectName("primaryButton")
        ab_ctrl.addWidget(self.ab_scenario_combo, 3)
        ab_ctrl.addWidget(self.ab_run_button)
        ab_v.addLayout(ab_ctrl)

        self.ab_feedback = QLabel("60 dakikalık senaryoyu iki yöntemle karşılaştırın.")
        self.ab_feedback.setObjectName("mutedHint")
        self.ab_feedback.setWordWrap(True)
        ab_v.addWidget(self.ab_feedback)

        self.ab_preview = QLabel()
        self.ab_preview.setObjectName("summaryMethods")
        self.ab_preview.setWordWrap(True)
        ab_v.addWidget(self.ab_preview)
        self.ab_mode.currentTextChanged.connect(self._preview_ab)
        self.ab_scenario_combo.currentIndexChanged.connect(self._preview_ab)
        self.ab_progress = QProgressBar()
        self.ab_progress.setRange(0, 100)
        self.ab_progress.setVisible(False)
        ab_v.addWidget(self.ab_progress)

        self.ab_table = QTableWidget(0, 4)
        self.ab_table.setHorizontalHeaderLabels(["Ölçüt", "A", "B", "Fark"])
        self.ab_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.ab_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.ab_table.verticalHeader().setVisible(False)
        self.ab_table.verticalHeader().setDefaultSectionSize(30)
        self.ab_table.setAlternatingRowColors(True)
        self.ab_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.ab_table.setMinimumHeight(120)
        self.ab_table.setMaximumHeight(228)
        self.ab_table.hide()
        ab_v.addWidget(self.ab_table, 2)

        self.ab_figure = Figure(figsize=(5.6, 3.2))
        self.ab_canvas = FigureCanvasQTAgg(self.ab_figure)
        self.ab_canvas.setMinimumHeight(260)
        self.ab_canvas.setToolTip("Puan = atanan çağrıların öncelik toplamı × 100.\n"
                                  "Kavşak sayısı tekrar ziyaretleri içerir.\n"
                                  "Yüzde farkı ilk yönteme göredir.")
        self.ab_canvas.hide()
        ab_v.addWidget(self.ab_canvas, 3)
        ab_v.addStretch(0)
        ax_ab0 = self.ab_figure.add_subplot(111)
        ax_ab0.axis("off")

        self.analysis_stack.addWidget(ab_page)
        self._preview_ab()

        # --- Sayfa 3B: 4'lü C11 Feminen Pastel Benchmark ---
        bench_page = QWidget()
        bench_v = QVBoxLayout(bench_page)
        bench_v.setContentsMargins(0, 4, 0, 0)
        bench_v.setSpacing(8)

        b_ctrl = QHBoxLayout()
        b_ctrl.setSpacing(7)
        self.bench_suite_combo = QComboBox()
        self.bench_suite_combo.addItem("Sıralama · Merge / Heap", "sort")
        self.bench_suite_combo.addItem("Rota · Dijkstra / A*", "route")
        self.bench_suite_combo.addItem("Atama · Greedy / Knapsack", "dispatch")
        self.bench_suite_combo.addItem("Arama · Doğrusal / İkili", "search")
        self.bench_button = QPushButton("Analizi Çalıştır")
        self.bench_button.setObjectName("primaryButton")
        b_ctrl.addWidget(self.bench_suite_combo, 3)
        self.distribution_combo = QComboBox()
        for key, label in experiments.DISTRIBUTIONS.items():
            self.distribution_combo.addItem(label, key)
        self.bench_suite_combo.currentIndexChanged.connect(
            lambda _: self.distribution_combo.setVisible(self.bench_suite_combo.currentData() == "sort"))
        b_ctrl.addWidget(self.distribution_combo, 2)
        self.dispatch_data = QComboBox()
        self.dispatch_data.addItem("Greedy tuzağı", "trap")
        self.dispatch_data.addItem("Rastgele", "random")
        self.dispatch_data.hide()
        self.bench_suite_combo.currentIndexChanged.connect(
            lambda _: self.dispatch_data.setVisible(self.bench_suite_combo.currentData() == "dispatch"))
        b_ctrl.addWidget(self.dispatch_data, 2)
        b_ctrl.addWidget(self.bench_button, 2)
        bench_v.addLayout(b_ctrl)

        self.size_hint = QLabel()
        self.size_hint.setObjectName("summaryMethods")
        self.size_hint.setWordWrap(True)
        bench_v.addWidget(self.size_hint)
        self._update_sizes()
        self.bench_suite_combo.currentIndexChanged.connect(self._update_sizes)
        self.benchmark_feedback = QLabel("")
        self.benchmark_feedback.setObjectName("mutedHint")
        self.benchmark_feedback.setWordWrap(True)
        self.benchmark_feedback.hide()
        bench_v.addWidget(self.benchmark_feedback)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setVisible(False)
        bench_v.addWidget(self.progress)

        self.figure = Figure(figsize=(6.2, 6.2))
        self.canvas = ScrollableFigureCanvas(self.figure)
        self.canvas.setMinimumHeight(730)
        self.chart_scroll = QScrollArea()
        self.chart_scroll.setObjectName("chartScroll")
        self.chart_scroll.setWidgetResizable(True)
        self.chart_scroll.setWidget(self.canvas)
        bench_v.addWidget(self.chart_scroll, 1)
        ax0 = self.figure.add_subplot(111)
        ax0.axis("off")

        self.analysis_stack.addWidget(bench_page)
        analiz_layout.addWidget(self.analysis_stack, 1)
        self.tabs.addTab(analiz_tab, "Analiz")

        self.results_tab = QWidget()
        summary = QVBoxLayout(self.results_tab)
        summary.setContentsMargins(16, 16, 16, 14)
        summary.setSpacing(12)
        self.results_title = QLabel()
        self.results_title.setObjectName("summaryTitle")
        self.results_title.setWordWrap(True)
        summary.addWidget(self.results_title)
        overview = QFrame()
        overview.setObjectName("subtleCard")
        block = QVBoxLayout(overview)
        block.setContentsMargins(14, 12, 14, 12)
        self.completion_label = QLabel()
        self.completion_label.setObjectName("summaryValue")
        block.addWidget(self.completion_label)
        self.completion_bar = QProgressBar()
        self.completion_bar.setTextVisible(False)
        self.completion_bar.setFixedHeight(8)
        block.addWidget(self.completion_bar)
        summary.addWidget(overview)
        cards = QGridLayout()
        cards.setSpacing(8)
        self.result_values = {}
        for i, (key, title) in enumerate([
            ("aktif", "Aktif çağrı"), ("bekleyen", "Bekleyen çağrı"),
            ("kritik", "Kritik bekleyen"), ("musait", "Müsait ekip"),
            ("bekleme", "Ort. atama süresi"), ("varis", "Ort. varış süresi"),
        ]):
            card = QFrame()
            card.setObjectName("subtleCard")
            column = QVBoxLayout(card)
            column.setContentsMargins(12, 8, 12, 8)
            column.setSpacing(3)
            caption = QLabel(title)
            caption.setObjectName("mutedHint")
            column.addWidget(caption)
            value = QLabel()
            value.setObjectName("summaryValue")
            column.addWidget(value)
            self.result_values[key] = value
            cards.addWidget(card, i // 2, i % 2)
        summary.addLayout(cards)
        self.result_methods = QLabel()
        self.result_methods.setWordWrap(True)
        self.result_methods.setObjectName("summaryMethods")
        summary.addWidget(self.result_methods)
        self.blocked_info = QLabel()
        self.blocked_info.setWordWrap(True)
        self.blocked_info.setObjectName("mutedHint")
        summary.addWidget(self.blocked_info)
        self.resume_roads = QPushButton("Yolları aç ve sürdür")
        self.resume_roads.clicked.connect(self._resume_with_open_roads)
        summary.addWidget(self.resume_roads)
        summary.addStretch()
        self.replay_button = QPushButton("Tekrar oynat")
        self.replay_button.setToolTip("Aynı olayları seçili algoritmalarla baştan yürüt")
        self.replay_button.clicked.connect(self.replay_run)
        self.replay_button.setObjectName("primaryButton")
        result_actions = QHBoxLayout()
        self.metric_button = QPushButton("Algoritma ölçümleri")
        self.metric_button.clicked.connect(self._route_details)
        result_actions.addWidget(self.metric_button)
        result_actions.addWidget(self.replay_button)
        summary.addLayout(result_actions)
        self.tabs.addTab(self.results_tab, "Sonuç")
        self.export_plot = QPushButton("Grafiği kaydet")
        self.export_plot.clicked.connect(self.export_chart)
        self.export_plot.hide()
        self.expand_plot = QPushButton("Büyük görünüm")
        self.expand_plot.clicked.connect(self._expand_chart)
        self.expand_plot.hide()
        chart_actions = QHBoxLayout()
        chart_actions.addWidget(self.expand_plot)
        chart_actions.addWidget(self.export_plot)
        analiz_layout.addLayout(chart_actions)
        self.splitter.addWidget(self.right_panel)
        self.splitter.setCollapsible(0, False)
        self.splitter.setCollapsible(1, True)
        self.splitter.setStretchFactor(0, 68)
        self.splitter.setStretchFactor(1, 32)
        self.splitter.setSizes([int(window_width * 0.68), int(window_width * 0.32)])

    def _refresh_layers(self):
        if self._tick_worker is None:
            self.map_widget.refresh_layers(self.engine, self._call_meta.values())

    def _toggle_traffic(self, enabled):
        phase = self.map_widget.tick_phase
        self._record_input("traffic", enabled, phase)
        self.engine.set_dynamic_traffic(enabled, phase)
        self._sync_ui()

    def _connect_signals(self):
        m = self.map_widget
        for act in (m.act_coverage, m.act_heat, m.act_recommend):
            act.toggled.connect(self._refresh_layers)
        m.service_group.triggered.connect(self._refresh_layers)
        m.act_dynamic.triggered.connect(self._toggle_traffic)
        self.theme_switch.toggled.connect(self._on_theme_toggled)
        self.toggle_panel_button.clicked.connect(self.toggle_right_panel)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        self.scenario_combo.currentIndexChanged.connect(self._on_scenario_selected)
        self.play_pause_button.clicked.connect(self.toggle_play_pause)
        self.step_button.clicked.connect(self.step_simulation)
        self.reset_button.clicked.connect(self.reset_simulation)
        self.speed_combo.currentIndexChanged.connect(self._on_speed_changed)

        self.random_calls_button.clicked.connect(lambda: self.add_random_batch())
        self.search_button.clicked.connect(self.search_call_by_id)
        self.search_input.returnPressed.connect(self.search_call_by_id)
        self.btn_view_active.clicked.connect(lambda: self._switch_call_view(0))
        self.btn_view_pending.clicked.connect(lambda: self._switch_call_view(1))
        self.log_toggle_btn.toggled.connect(self._toggle_event_log)

        self.map_widget.node_selected.connect(self.on_map_node_clicked)
        self.map_widget.road_selected.connect(self._select_road)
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
        for selector in (self.bench_suite_combo, self.distribution_combo, self.dispatch_data):
            selector.currentIndexChanged.connect(self._clear_benchmark)

    # ==================== YERLEŞİM & TEMA ====================
    def _change_page(self, delta):
        self.map_widget.selected_call_id = None
        self.map_widget.selected_vehicle_id = None
        self.pending_page += delta
        self._sync_ui()
        self.pending_table.scrollToTop()

    def _filter_critical(self, enabled):
        self.pending_page = 0
        self.map_widget.selected_call_id = None
        self.map_widget.selected_vehicle_id = None
        # Seçimi _sync_ui sinyaller kapalıyken temizler.
        self._last_location = None
        self.search_feedback.hide()
        if enabled and any(c["oncelik"] == 5 for c in self.engine.pending):
            self._switch_call_view(1)
        self._sync_ui()

    def _switch_call_view(self, index: int):
        self.call_stack.setCurrentIndex(index)
        self.page_box.setVisible(index == 1 and self.pending_pages > 1)
        self.btn_view_active.setChecked(index == 0)
        self.btn_view_pending.setChecked(index == 1)
        self.history_button.setChecked(index == 2)
        self._update_assignment_explanation()

    def _history_selected(self):
        item = self.history_table.item(self.history_table.currentRow(), 0)
        if item:
            record = self.engine.completed[item.data(Qt.ItemDataRole.UserRole)]
            self.map_widget.selected_call_id = record["call"]["id"]
            self.map_widget.selected_vehicle_id = None
            self.map_widget.focus_node(record["call"]["node_id"])
            self._update_assignment_explanation()

    def _update_history(self):
        critical = self.critical_filter.isChecked()
        key = (len(self.engine.completed), critical)
        if self._history_key == key:
            return
        append = (self._history_key is not None and critical == self._history_key[1]
                  and self._history_key[0] <= key[0])
        start = self._history_key[0] if append else 0
        self._history_key = key
        records = [(i, r) for i, r in enumerate(self.engine.completed[start:], start)
                   if not critical or r["call"]["oncelik"] == 5]
        table = self.history_table
        if not append:
            self._history_rows.clear()
        offset = table.rowCount() if append else 0
        self.history_button.setText(f"Geçmiş ({number(offset + len(records))})")
        table.blockSignals(True)
        table.setRowCount(offset + len(records))
        for row, (i, record) in enumerate(records, offset):
            c = record["call"]
            self._history_rows[c["id"]] = row
            for col, text in enumerate([f"#{c['id']}", TUR_ADLARI[c["tur"]], str(c["oncelik"]),
                                        str(len(record["arac_ids"])), f"{record['tamamlanma_tick']} dk"]):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, i)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(row, col, item)
        table.blockSignals(False)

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
        self._fit_header()

    def _on_splitter_moved(self, _pos: int, _index: int):
        sizes = self.splitter.sizes()
        if len(sizes) > 1:
            if sizes[1] <= 20:
                self.toggle_panel_button.setText("◫ Paneli Aç")
            else:
                self._saved_panel_width = sizes[1]
                self.toggle_panel_button.setText("◫ Panel")
            self._fit_header()

    def toggle_theme(self):
        self.theme_switch.setChecked(not self.theme_switch.isChecked())

    def _on_theme_toggled(self, dark_enabled: bool):
        self.theme = "dark" if dark_enabled else "light"
        self._apply_theme()

    def _apply_theme(self):
        c = THEMES[self.theme]
        critical_bg, critical_text = (("#472331", "#FFB4C3") if self.theme == "dark"
                                      else ("#FDE7EC", "#9F1239"))
        icons = (Path(__file__).resolve().parent / "icons").as_posix()
        self.setStyleSheet(f"""
            QWidget {{ background:{c['app']}; color:{c['text']}; font-size:12px; }}
            QFrame#topCommandBar {{ background:{c['topbar']}; border:1px solid {c['border']}; border-radius:10px; }}
            QFrame#floatingMapBar {{ background:{c['float_bg']}; border:1px solid {c['border']}; border-radius:9px; }}
            QFrame#statPill {{ background:{c['pill']}; border:1px solid {c['border']}; border-radius:8px; }}
            #pillTitle {{ background:transparent; color:{c['muted']}; font-size:11px; font-weight:600; }}
            #pillValue {{ background:transparent; color:{c['text']}; font-size:12.5px; font-weight:700; }}
            #brandHeading {{ background:transparent; color:{c['text']}; font-size:14px; font-weight:800; letter-spacing:0.4px; }}
            #sectionTitle {{ color:{c['text']}; font-size:12.5px; font-weight:700; background:transparent; }}
            #summaryTitle {{ background:transparent; color:{c['text']}; font-size:16px; font-weight:700; }}
            #summaryValue {{ background:transparent; color:{c['text']}; font-size:18px; font-weight:700; }}
            #summaryMethods {{ background:transparent; color:{c['text']}; font-size:13px; }}
            #mutedHint {{ color:{c['muted']}; font-size:12px; background:transparent; }}
            QFrame#subtleCard {{ background:{c['subtle_card']}; border:1px solid {c['border']}; border-radius:9px; }}
            QSplitter::handle {{ background:{c['border']}; border-radius:3px; }}
            QPushButton,QToolButton,QComboBox,QSpinBox,QLineEdit {{
                background:{c['field']}; color:{c['text']}; padding:5px 10px;
                border:1px solid {c['border']}; border-radius:7px; min-height:24px;
            }}
            #topCommandBar QPushButton, #topCommandBar QComboBox {{ padding:5px 6px; }}
            QComboBox, #topCommandBar QComboBox, QSpinBox {{ padding-right:26px; }}
            QComboBox:hover, QSpinBox:hover, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
                border-color:{c['accent']};
            }}
            QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button {{
                subcontrol-origin:padding; width:24px; background:transparent; border:none;
            }}
            QComboBox::drop-down {{ subcontrol-position:center right; }}
            QSpinBox::up-button {{ subcontrol-position:top right; border-top-right-radius:6px; }}
            QSpinBox::down-button {{ subcontrol-position:bottom right; border-bottom-right-radius:6px; }}
            QSpinBox::up-button:hover, QSpinBox::down-button:hover {{ background:{c['selection']}; }}
            QComboBox::down-arrow, QSpinBox::down-arrow {{
                image:url("{icons}/down.svg"); width:12px; height:12px;
            }}
            QSpinBox::up-arrow {{ image:url("{icons}/up.svg"); width:12px; height:12px; }}
            QComboBox QAbstractItemView {{
                background:{c['panel']}; color:{c['text']}; border:1px solid {c['border']};
                selection-background-color:{c['selection']}; selection-color:{c['text']}; outline:0;
            }}
            QToolButton::menu-indicator {{ image:none; width:0; }}
            QScrollBar {{ background:{c['subtle_card']}; border:none; margin:0; }}
            QScrollBar:vertical {{ width:12px; }}
            QScrollBar:horizontal {{ height:12px; }}
            QScrollBar::handle {{
                background:{"#B9ACC9" if self.theme == "light" else "#646A86"};
                border-radius:4px; margin:2px;
            }}
            QScrollBar::handle:vertical {{ min-height:28px; }}
            QScrollBar::handle:horizontal {{ min-width:28px; }}
            QScrollBar::handle:hover, QScrollBar::handle:pressed {{ background:{c['accent_hover']}; }}
            QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; border:none; }}
            QScrollBar::add-page, QScrollBar::sub-page {{ background:transparent; }}
            QPushButton:hover,QToolButton:hover {{ background:{c['header']}; }}
            QPushButton#primaryButton {{ background:#7051B5; border-color:#7051B5; color:#FFFFFF; font-weight:700; }}
            QPushButton#primaryButton:hover {{ background:#5B409B; border-color:#5B409B; }}
            QPushButton#segmentButton {{ background:{c['subtle_card']}; color:{c['muted']}; font-weight:600; }}
            QPushButton#segmentButton:checked {{ background:{c['selection']}; color:{c['text']}; border-color:{c['accent']}; font-weight:700; }}
            QCheckBox#criticalFilter {{
                background:transparent; color:{c['text']}; border:1px solid transparent;
                border-radius:7px; padding:5px 7px; min-height:24px; spacing:6px;
            }}
            QCheckBox#criticalFilter:checked {{
                background:{critical_bg}; color:{critical_text}; font-weight:700;
            }}
            QCheckBox#criticalFilter::indicator {{
                width:14px; height:14px; background:{c['field']}; border:1px solid {c['muted']}; border-radius:4px;
            }}
            QCheckBox#criticalFilter::indicator:checked {{ background:#B42342; border-color:#B42342; }}
            QCheckBox#criticalFilter:focus {{ border-color:{c['accent']}; }}
            QPushButton#flatToggle {{ background:transparent; border:0; text-align:left; font-weight:700; color:{c['muted']}; padding:2px 4px; min-height:18px; }}
            QMenu {{ background:{c['panel']}; color:{c['text']}; border:1px solid {c['border']}; padding:4px; }}
            QMenu::item {{ padding:6px 18px; border-radius:4px; }}
            QMenu::item:selected {{ background:{c['selection']}; }}
            QTableWidget,QListWidget {{
                background:{c['panel']}; alternate-background-color:{c['alternate']};
                gridline-color:{c['grid']}; border:1px solid {c['border']}; border-radius:8px;
                selection-background-color:{c['selection']}; selection-color:{c['text']};
            }}
            QTableWidget {{ font-size:13px; }}
            QTableWidget::item {{ padding:3px; }}
            QListWidget#eventLog::item {{ padding:4px 7px; font-size:12px; }}
            QHeaderView::section {{
                background:{c['header']}; color:{c['text']}; padding:6px 5px;
                border:0; border-bottom:1px solid {c['border']}; font-weight:700; font-size:12px;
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
    def _update_summary(self, st, pending):
        total, done = st["toplam_ihbar"], st["tamamlanan"]
        title = "Operasyon tamamlandı" if done and self.engine.is_idle() else "Operasyon özeti"
        if st["ilerleme_yok"]:
            title = "İlerleme durdu"
        self.resume_roads.setVisible(bool(st["ilerleme_yok"] and self.engine.road_modifiers
                                           and self._replay_until is None))
        blocked = Counter(c["rota_engeli"] for c in pending if c.get("rota_engeli"))
        reasons = [f"{label} {blocked[key]}" for key, label in (
            ("outbound", "Gidiş yolu yok"), ("return", "Dönüş yolu yok"),
            ("partial", "Yeterli ekip rotası yok")) if blocked[key]]
        if st["yol_bekleyen"]:
            reasons.append(f"Yolda bekleyen ekip {st['yol_bekleyen'] - st['donus_bekleyen']}"
                           f" · Dönüşte bekleyen ekip {st['donus_bekleyen']}")
        self.blocked_info.setText("   ·   ".join(reasons))
        self.blocked_info.setVisible(bool(reasons))
        self.results_title.setText(f"{title}  ·  {st['tick']} dk")
        percent = 100 * done / total if total else 0
        ratio = number(percent, 1)
        self.completion_label.setText(f"{number(done)} / {number(total)} çağrı tamamlandı   ·   %{ratio}"
                                      if total else "Henüz çağrı yok")
        self.completion_bar.setValue(int(percent))
        values = self.result_values
        values["aktif"].setText(str(st["aktif"]))
        values["bekleyen"].setText(str(st["bekleyen"]))
        values["musait"].setText(f"{st['musait_arac']} / {st['arac_sayisi']}")
        critical = sum(c["oncelik"] == 5 for c in pending)
        values["kritik"].setText(str(critical))
        warning = "#B42342" if self.theme == "light" else "#FF92A2"
        values["kritik"].setStyleSheet(f"color:{warning}" if critical else "")
        for key, count, metric in (("bekleme", "atanan", "ortalama_bekleme_dk"),
                                   ("varis", "varan", "ortalama_varis_dk")):
            values[key].setText(number(st[metric], 1) + " dk" if st[count] else "—")
        names = {"merge": "Merge Sort", "heap": "Heap Sort", "knapsack": "Knapsack DP", "exact": "Kesin",
                 "greedy": "Greedy", "astar": "A*", "dijkstra": "Dijkstra"}
        def measured_methods(stats):
            used = list(dict.fromkeys(row["method"] for row in stats["method_metrics"]
                                      if row["purpose"] in ("sort", "dispatch", "mission", "candidate", "reroute") and row["runs"]))
            return " · ".join(names[k] for k in used) or "Henüz ölçüm yok"

        methods = measured_methods(st)
        visited = number(st["toplam_taranan_dugum"])
        comparison = ""
        if self._baseline and self._baseline["tick"] == st["tick"]:
            old = self._baseline
            diff = st["tamamlanan"] - old["tamamlanan"]
            before = measured_methods(old)
            comparison = f"\nÖnceki tur ({before})   ·   Biten farkı {diff:+d}"
        metrics = st["route_metrics"]
        main = metrics["mission"]["nodes"]
        self.result_methods.setText(f"{methods}\nGörev taraması {number(main)}   ·   Toplam {visited}{comparison}")
        self.metric_button.setToolTip(f"Tüm rota hesapları · {visited} kavşak")

    def _record_input(self, action, *args):
        self._baseline = None
        if self._replay_until is not None:
            self._timeline = {t: events for t, events in self._timeline.items() if t <= self.engine.now}
            self._replay_until = None
        self._timeline.setdefault(self.engine.now, []).append((action, args))

    def _play_inputs(self):
        for action, args in self._timeline.get(self.engine.now, []):
            if action == "call":
                if len(self.engine.pending) >= MAX_CALL_COUNT:
                    continue
                call = self.engine.add_call(*args)
                self._call_meta[call["id"]] = call
                self.engine._prioritize()
            elif action == "batch":
                count = args[0] if args else 3
                for c in self.engine.add_random_calls(count):
                    self._call_meta[c["id"]] = c
                self.engine._prioritize()
            elif action == "traffic":
                self.engine.set_dynamic_traffic(*args)
                self.map_widget.act_dynamic.setChecked(args[0])
            elif action == "closures":
                self._restore_closures(args[0])
            elif action == "road":
                self._apply_road_change(*args)
            elif action == "clear_roads":
                self.engine.clear_road_modifiers(args[0])
            elif action == "scenario":
                key = args[0]
                self.scenario_combo.blockSignals(True)
                self.scenario_combo.setCurrentIndex(self.scenario_combo.findData(key))
                self.scenario_combo.blockSignals(False)
                if key != "normal":
                    outcome = apply_scenario_to_engine(self.engine, key, preserve_closures=True)
                    for c in outcome["added_calls"]:
                        self._call_meta[c["id"]] = c

    def replay_run(self):
        timeline = self._timeline
        until = self._replay_until or self.engine.now
        # Son adımdan sonra eklenen çağrılar da karşılaştırmaya dahil olmalı.
        previous = self._baseline if self._replay_until is not None else self.engine.get_stats()
        self.reset_simulation()
        self._baseline = previous
        self._timeline = timeline
        self._replay_until = until or None
        self._play_inputs()
        self._sync_ui()
        self.tabs.setCurrentIndex(0)
        # Sıfırıncı dakika kaydına Başlat düğmesinin otomatik çağrılarını ekleme.
        if until:
            self.start_simulation()

    def _on_scenario_selected(self, index: int):
        if self.engine_error or index < 0:
            return
        key = self.scenario_combo.itemData(index)
        if key == "normal":
            self.reset_simulation(keep_traffic=True)
            self.tabs.setCurrentIndex(0)
            return
        self.load_disaster_scenario(str(key))

    def load_disaster_scenario(self, scenario_key: str):
        self.reset_simulation(scenario_key=scenario_key, keep_traffic=True)
        self.tabs.setCurrentIndex(0)
        self._record_input("scenario", scenario_key)
        outcome = apply_scenario_to_engine(self.engine, scenario_key, preserve_closures=True)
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

    def _resume_with_open_roads(self):
        self.clear_all_road_modifiers()
        self.tabs.setCurrentIndex(0)
        self.start_simulation()

    def clear_all_road_modifiers(self):
        if not self.engine.road_modifiers:
            return
        phase = self.map_widget.tick_phase
        self._record_input("clear_roads", phase)
        cleared = self.engine.clear_road_modifiers(phase)
        if cleared:
            self._log(f"[dk {self.engine.now}] Tüm kapalı yollar ve trafik kısıtları kaldırıldı.")
        self._sync_ui()

    def _restore_closures(self, pairs):
        for u, v in pairs:
            self.engine.set_road_state(u, v, 0, bidirectional=False, reroute_active=False)

    def _select_road(self, u, v):
        if u < 0:
            self._log("Yol seçilemedi. Çizgiye yaklaşıp tekrar tıklayın.")
            return
        mult = TRAFFIC_MULTIPLIER if self.map_widget.interaction_mode == "traffic" else 0.0
        if self._tick_worker is not None:
            # İşçi C grafını kullanırken değişikliği adım sonuna bırak.
            self._pending_roads.append((u, mult, 0.0, v))
            return
        self._commit_road(u, mult, self.map_widget.tick_phase, v)

    def _commit_road(self, *args):
        self.map_widget.act_traffic.setChecked(True)
        if self._apply_road_change(*args):
            self._record_input("road", *args)
            self._sync_ui()

    def on_map_node_clicked(self, node_id: int):
        if self._tick_worker is not None:
            self._log("Bu adım hesaplanıyor. Harita işlemi için adımın bitmesini bekleyin.")
            return
        mode = self.map_widget.interaction_mode
        if mode == "call":
            self.add_map_call(node_id)
            return

        mult = TRAFFIC_MULTIPLIER if mode == "traffic" else 0.0
        self._commit_road(node_id, mult, self.map_widget.tick_phase)

    def _apply_road_change(self, node_id, mult, phase, endpoint=None):
        if endpoint is None:
            pairs, rerouted = self.engine.apply_corridor_modifier(
                node_id, multiplier=mult, max_segments=4, phase=phase)
        else:
            graph = self.engine.csr_graph
            u, v = node_id, endpoint
            pairs = [pair for pair in ((u, v), (v, u)) if graph.has_edge(*pair)]
            if pairs:
                current = [self.engine.road_modifiers.get(pair, 1) for pair in pairs]
                if mult > 0 and 0 in current:
                    self._log("Yol kapalı. Yoğun trafik ayarı kapalı yolu açmaz.")
                    return False
                if all(value == mult for value in current):
                    self._log("Yol zaten kapalı." if mult == 0 else "Yol zaten yoğun.")
                    return False
                self.engine.set_road_state(u, v, mult, reroute_active=False)
                rerouted = self.engine.reroute_affected_vehicles(pairs, phase)
                pairs = pairs[:1]  # İki yön haritada tek parça olarak gösterilir.
        if not pairs:
            self._log(f"[dk {self.engine.now}] Kavşak {node_id} · Yol seçilemedi. "
                      "Aynı cadde üzerindeki başka bir kavşağı seçin.")
            return False
        u, v = pairs[0]
        street = self.engine.csr_graph.edge_name(u, v) or f"İsimsiz yol ({u} → {v})"
        action_txt = (f"yoğun trafik ({mult:g}×)".replace(".", ",")
                      if mult > 0 else "trafiğe kapatıldı")
        self._log(f"[dk {self.engine.now}] {street} · {len(pairs)} yol parçası · {action_txt}.")
        for rr in rerouted:
            code = self._vehicle_codes.get(rr["arac_id"], f"EKP-{rr['arac_id']}")
            remaining = rr["yeni_kalan_dk"]
            status = "Açık yol bekliyor" if remaining is None else f"Yeni rota · {remaining} dk"
            self._log(f"[dk {self.engine.now}] {code} · {status}")
        return True

    # ==================== C11 #ID ARAMA (LINEAR VS BINARY) ====================
    def search_call_by_id(self):
        raw = self.search_input.text().strip().lstrip("#")
        if not raw:
            self.search_feedback.setVisible(False)
            return
        if not raw.isascii() or not raw.isdecimal() or len(raw) > 10 or int(raw) > 2147483647:
            self.search_feedback.setText("0 ile 2147483647 arasında bir çağrı numarası girin.")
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
        if call["oncelik"] != 5:
            self.critical_filter.setChecked(False)
        self.search_feedback.show()
        nid = int(call["node_id"])
        tur_name = TUR_ADLARI.get(int(call["tur"]), "")
        self.map_widget.act_follow.setChecked(False)
        self.map_widget.selected_vehicle_id = None
        self.map_widget.selected_call_id = target_id
        self._sync_ui()
        self.map_widget.focus_node(nid, min_zoom=3.0)
        self.search_feedback.setText(
            f"✓ Çağrı #{target_id} ({tur_name}, Öncelik {call['oncelik']}) odaklandı  │  "
            f"C Linear: {res['linear_steps']} adım vs Binary: {res['binary_steps']} adım ({res['n']} kayıt)"
        )
        for index, table in enumerate((self.active_table, self.pending_table, self.history_table)):
            if table.selectedItems():
                self._switch_call_view(index)
                table.scrollToItem(table.currentItem())
                break
        self._update_assignment_explanation(state)
        self.map_widget.update()

    # ==================== AKICI ANİMASYON & SİMÜLASYON ====================
    def _log(self, message: str):
        self.event_log.insertItem(0, message)
        while self.event_log.count() > 140:
            self.event_log.takeItem(self.event_log.count() - 1)

    def _on_speed_changed(self, index: int):
        if 0 <= index < len(SPEED_OPTIONS):
            self._tick_interval_ms = SPEED_OPTIONS[index][1]
            seconds = str(self._tick_interval_ms / 1000).replace(".", ",")
            self.speed_combo.setToolTip(f"1 simülasyon dakikası ≈ {seconds} saniye")

    def _on_team_filter_changed(self, index: int):
        self._team_filter_tur = None if index <= 0 else (index - 1)
        m = self.map_widget
        if m.selected_call_id is None and self._team_filter_tur is not None:
            if not any(v["id"] == m.selected_vehicle_id and v["tur"] == self._team_filter_tur
                       for v in m.vehicles):
                m.selected_vehicle_id = None
                m.act_follow.setChecked(False)
        self._sync_ui()

    def _on_algo_changed(self):
        sort_key = "merge" if self.sort_combo.currentIndex() == 0 else "heap"
        dispatch_key = ("knapsack", "greedy", "exact")[self.dispatch_combo.currentIndex()]
        route_key = "astar" if self.route_combo.currentIndex() == 0 else "dijkstra"
        self.engine.set_sort_algo(sort_key)
        self.engine.set_dispatch_algo(dispatch_key)
        self.engine.set_route_algo(route_key)
        state = self.engine.get_state()
        self._update_summary(state["istatistikler"], state["bekleyen_ihbarlar"])
        self._log(
            f"[dk {self.engine.now}] Algoritmalar: {sort_key.upper()} · {dispatch_key.upper()} · {route_key.upper()}"
        )

    def toggle_play_pause(self):
        if self._tick_worker is not None and not self._is_running:
            return
        if self.engine_error:
            return
        if self._is_running:
            self.pause_simulation()
        else:
            self.start_simulation()

    def start_simulation(self):
        if self.engine_error:
            return
        if self.engine.is_idle() and self._replay_until is None:
            self.add_random_batch(show_pending=False)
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
        if self._tick_worker is not None:
            return
        if self._is_running:
            dt_ms = max(0.0, (now - self._last_frame_ts) * 1000.0)
            self._last_frame_ts = now
            phase = self.map_widget.tick_phase + (dt_ms / float(self._tick_interval_ms))
            # Uzun hesaplamalardan sonra adımlar birikip arayüzü kilitlemesin.
            if phase >= 1.0 and self._is_running:
                phase %= 1.0
                if len(self.engine.pending) > 100:
                    self._start_background_tick()
                    return
                self._execute_tick()
            self.map_widget.tick_phase = phase if self._is_running else 0.0
            self.map_widget.update()
        elif self.map_widget.step_glide_active:
            elapsed_ms = (now - self._step_glide_start_ts) * 1000.0
            alpha = min(1.0, elapsed_ms / float(STEP_GLIDE_MS))
            self.map_widget.step_glide_alpha = alpha
            self.map_widget.update()
            if alpha >= 1.0:
                self.map_widget.step_glide_active = False
                self.anim_timer.stop()

    def _open_trace(self):
        trace = self.engine.last_decision
        if not trace:
            return
        self.pause_simulation()
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Karar adımları · {trace['tick']}. dakika")
        dialog.resize(790, 480)
        layout = QVBoxLayout(dialog)
        heading = QLabel()
        heading.setObjectName("summaryTitle")
        layout.addWidget(heading)
        ref = trace["reference"]
        if ref:
            gap = f"Fark %{number(ref['gap'], 2)}" if ref["gap"] is not None else f"Kritik {ref['actual'][0]} / {ref['best'][0]}"
            layout.addWidget(QLabel(f"Bu turda atanan puan {number(ref['actual'][1], 0)}   ·   "
                                    f"Ulaşılabilir en iyi puan {number(ref['best'][1], 0)}   ·   {gap}"))
        table = QTableWidget(len(trace["calls"]), 5)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(table)
        footer = QHBoxLayout()
        back, forward, close = QPushButton("Geri"), QPushButton("İleri"), QPushButton("Kapat")
        footer.addWidget(back)
        footer.addWidget(forward)
        footer.addStretch()
        footer.addWidget(close)
        layout.addLayout(footer)
        names = {"merge": "Merge Sort", "heap": "Heap Sort", "knapsack": "Knapsack DP", "exact": "Kesin",
                 "greedy": "Greedy", "astar": "A*", "dijkstra": "Dijkstra"}
        titles = ["Sıralama", "Kaynak seçimi", "Ekip ve rota"]
        headers = [("Öncelik", "Bekleme", "Puan"), ("Puan", "Ekip ihtiyacı", "İlk seçim"),
                   ("Atanan ekip", "Yol", "Diğer uygun ekipler")]
        step = 0

        def render(index):
            nonlocal step
            step = index
            algo = names[trace[("sort", "dispatch", "route")[step]]]
            heading.setText(f"{step + 1}/3   {titles[step]} · {algo}   ·   {trace['tick']}. dakika")
            table.setHorizontalHeaderLabels(["Çağrı", "Tür", *headers[step]])
            for row, call in enumerate(trace["calls"]):
                cid = call["id"]
                selected = trace["teams"].get(cid, [])
                options = trace["candidates"].get(cid, [])
                reason = trace["reasons"].get(cid, "Yedekten atandı")
                if step == 0:
                    fields = [call["oncelik"], f"{trace['tick'] - call['gelis_tick']} dk", f"{number(call['puan'], 0)}"]
                elif step == 1:
                    fields = [f"{number(call['puan'], 0)}", call["ekip_ihtiyaci"],
                              "Seçildi" if cid in trace["chosen"] else reason]
                else:
                    alternatives = [f"{self._vehicle_codes[v]} ({t} dk)" for t, v in options if v not in selected]
                    times = {v: t for t, v in options}
                    fields = [", ".join(self._vehicle_codes[v] for v in selected) or "—",
                              ", ".join(f"{times[vid]} dk" for vid in selected) or "—",
                              ", ".join(alternatives[:2]) if selected else reason]
                for col, value in enumerate([f"#{cid}", TUR_ADLARI[call["tur"]], *fields]):
                    cell = QTableWidgetItem(str(value) or "—")
                    cell.setToolTip(cell.text())
                    table.setItem(row, col, cell)
            back.setEnabled(step > 0)
            forward.setEnabled(step < 2)

        back.clicked.connect(lambda: render(step - 1))
        forward.clicked.connect(lambda: render(step + 1))
        close.clicked.connect(dialog.accept)
        render(0)
        dialog.exec()

    def step_simulation(self):
        if self.engine_error:
            return
        if self._is_running:
            self.pause_simulation()
        if len(self.engine.pending) > 100:
            self._start_background_tick()
            return
        prev_positions = self.map_widget.snapshot_vehicle_positions()
        self.map_widget.step_start_phase = self.map_widget.tick_phase
        self.map_widget.tick_phase = 0.0
        self._execute_tick()
        if prev_positions:
            self.map_widget.prev_vehicle_screen_pos = prev_positions
            self.map_widget.step_glide_active = True
            self.map_widget.step_glide_alpha = 0.0
            self._step_glide_start_ts = time.perf_counter()
            if not self.anim_timer.isActive():
                self.anim_timer.start()

    def _start_background_tick(self):
        if self._tick_worker is not None:
            return
        self._tick_worker = TickWorker(self.engine, self)
        self._tick_worker.finished.connect(self._finish_background_tick)
        self._tick_inputs = (self.scenario_combo, self.reset_button, self.step_button,
                             self.trace_button, self.tabs, self.map_widget.clear_roads_btn, self.map_widget.layers_button,
                             self.theme_switch)
        for widget in self._tick_inputs:
            widget.setEnabled(False)
        self.step_button.setText("Hesaplanıyor…")
        # Harita son kopyayı gösterir. C rota tamponları yalnız işçiye aittir.
        self.map_widget.comparison_graph = None
        self._tick_worker.start()

    def _finish_background_tick(self):
        worker = self._tick_worker
        self._tick_worker = None
        self.map_widget.comparison_graph = self.engine.csr_graph
        self.map_widget.tick_phase = 0.0
        for widget in self._tick_inputs:
            widget.setEnabled(True)
        self.step_button.setText("+1 Dk")
        worker.deleteLater()
        if worker.error:
            self.pause_simulation()
            self._log(f"Simülasyon adımı başarısız · {worker.error}")
        else:
            self._execute_tick(worker.events)
        pending, self._pending_roads = self._pending_roads, []
        for args in pending:
            self._commit_road(*args)
        self._last_frame_ts = time.perf_counter()

    def closeEvent(self, event):
        self.map_widget.cancel_layers()
        self.map_widget.layer_pool.waitForDone()
        for worker in (self._tick_worker, self.worker, self.ab_worker):
            if worker and worker.isRunning():
                worker.wait()
        super().closeEvent(event)

    def _execute_tick(self, new_events=None):
        try:
            if new_events is None:
                new_events = self.engine.tick()
            self._record_events(new_events)
            if self._replay_until is not None:
                self._play_inputs()
                finished = self.engine.now >= self._replay_until
            else:
                finished = self.engine.get_stats()["ilerleme_yok"] or (
                    bool(self.engine.completed) and self.engine.is_idle()
                )
            if finished:
                self._replay_until = None
                self.pause_simulation()
                self.tabs.setCurrentWidget(self.results_tab)
            self._sync_ui()
            self.calls_sorted.emit(list(self.engine.pending))
        except Exception as exc:
            self.pause_simulation()
            self._log(f"[Sistem Hatası] Simülasyon adımı başarısız: {exc}")

    def reset_simulation(self, *, scenario_key="normal", keep_traffic=False):
        traffic = keep_traffic and self.engine.dynamic_traffic
        closures = tuple(pair for pair, value in self.engine.road_modifiers.items()
                         if value == 0) if keep_traffic else ()
        self.pause_simulation()
        self.critical_filter.setChecked(False)
        self.pending_page = 0
        self._baseline = None
        self._timeline = {}
        self._replay_until = None
        self.scenario_combo.blockSignals(True)
        self.scenario_combo.setCurrentIndex(self.scenario_combo.findData(scenario_key))
        self.scenario_combo.blockSignals(False)

        sort_key = "merge" if self.sort_combo.currentIndex() == 0 else "heap"
        dispatch_key = ("knapsack", "greedy", "exact")[self.dispatch_combo.currentIndex()]
        route_key = "astar" if self.route_combo.currentIndex() == 0 else "dijkstra"
        self.engine = self._create_engine(sort_key, dispatch_key, route_key)
        self._build_vehicle_codes()
        self._call_meta.clear()
        self.map_widget.planning_metrics.clear()
        self.map_widget.analysis_key = self.map_widget.area_key = None
        self.map_widget.act_dynamic.setChecked(traffic)
        if traffic:
            self.engine.set_dynamic_traffic(True)
            self._record_input("traffic", True, 0.0)
        if closures:
            self._restore_closures(closures)
            self._record_input("closures", closures)
        self.map_widget.hover_road = None
        self._history_key = None
        self._last_location = None
        self.map_widget.act_follow.setChecked(False)
        self._switch_call_view(0)
        self.search_input.clear()
        self.map_widget.vehicle_codes = self._vehicle_codes
        self.map_widget.selected_call_id = None
        self.map_widget.selected_vehicle_id = None
        self.map_widget.last_assigned_vehicle_id = None
        self.map_widget.tick_phase = 0.0
        self.map_widget.step_glide_active = False
        self.map_widget._scan_key = None
        self.map_widget.prev_vehicle_world_pos.clear()
        self.map_widget._last_rendered_world_pos.clear()
        self.map_widget._last_rendered_pos.clear()
        self.map_widget.reset_camera()
        self.search_feedback.setVisible(False)
        self.event_log.clear()
        self._log("[dk 0] Operasyon sıfırlandı. Tüm ekipler merkezlerinde müsait.")
        self._sync_ui()

    def add_random_batch(self, *, show_pending=True):
        if len(self.engine.pending) >= MAX_CALL_COUNT:
            return
        added = self.engine.add_random_calls(3)
        if not added:
            return
        if show_pending:
            self.critical_filter.setChecked(False)
            self.pending_page = 0
            self.map_widget.selected_vehicle_id = None
            self.map_widget.selected_call_id = added[0]["id"]
            self._switch_call_view(1)
        self._record_input("batch", len(added))
        for c in added:
            self._call_meta[c["id"]] = c
        self.engine._prioritize()
        self._log(f"[dk {self.engine.now}] {len(added)} örnek acil çağrı eklendi (bekleyen: {len(self.engine.pending)}).")
        self._sync_ui()

    def add_map_call(self, node_id: int):
        if len(self.engine.pending) >= MAX_CALL_COUNT:
            return
        tur = self.call_type_combo.currentIndex()
        prio = self.priority_spin.value()
        if prio < 5:
            self.critical_filter.setChecked(False)
        demand = self.demand_spin.value()
        self._record_input("call", node_id, tur, prio, demand)
        call = self.engine.add_call(node_id, tur, prio, demand)
        self._call_meta[call["id"]] = call
        self.engine._prioritize()
        self.map_widget.selected_vehicle_id = None
        self.map_widget.selected_call_id = call["id"]
        self._switch_call_view(1)
        street = ""
        if 0 <= node_id < len(self.map_widget.nodes):
            street = self.map_widget.nodes[node_id].get("resolved_street", "")
        loc_text = f"{street} · Kavşak {node_id}" if street else f"Kavşak {node_id}"
        self._log(f"[dk {self.engine.now}] Çağrı #{call['id']} ({TUR_ADLARI[tur]}, Öncelik {prio}) — {loc_text}.")
        self._sync_ui()

    def _record_events(self, events: list[dict]):
        route_label = "A*" if self.engine.route_algo == "astar" else "Dijkstra"
        vehicles_by_id = {v.id: v for v in self.engine.vehicles}
        arrivals = {}
        for ev in events:
            if ev["yeni"] == MUDAHALEDE:
                arrivals[ev["ihbar_id"]] = ev["arac_id"]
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
                record = self.engine._active.get(cid)
                if record and record["varis_tick"] is None:
                    self._log(f"[dk {t}] {code} olay yerinde · Çağrı #{cid} · Diğer ekipler bekleniyor.")
                elif arrivals[cid] == vid:
                    team = ", ".join(self._vehicle_codes[i] for i in record["arac_ids"]) if record else code
                    self._log(f"[dk {t}] Çağrı #{cid} · {team} · Müdahale başladı ({dur} dk).")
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

        remaining = max(0, MAX_CALL_COUNT - len(pending))
        self.random_calls_button.setEnabled(remaining > 0)
        self.random_calls_button.setText(f"+{min(3, remaining)} Örnek" if remaining else "Kuyruk dolu")
        self.trace_button.setEnabled(self.engine.last_decision is not None)
        self.replay_button.setEnabled(bool(self._timeline))
        self._update_summary(stats, pending)
        self.card_clock.set_value(f"{number(now_tick)} dk")
        self.card_pending.set_value(number(stats["bekleyen"]))
        critical = sum(c["oncelik"] == 5 for c in pending)
        self.card_critical.set_value(number(critical))
        self.card_critical.value_label.setStyleSheet(
            ("color:#FB7185" if self.theme == "dark" else "color:#BE123C") if critical else "")
        if self.critical_filter.isChecked():
            pending = [c for c in pending if c["oncelik"] == 5]
            active = [c for c in active if c["oncelik"] == 5]
        self._update_history()
        hidden = (stats["bekleyen"] + stats["aktif"] + stats["tamamlanan"]
                  - len(active) - len(pending) - self.history_table.rowCount())
        self.critical_filter.setText(f"Yalnız kritik · {number(hidden)} gizli" if hidden else "Yalnız kritik")
        self.card_active.set_value(number(stats["aktif"]))
        self.card_done.set_value(number(stats["tamamlanan"]))
        self.card_teams.set_value(f"{stats['musait_arac']}/{stats['arac_sayisi']}")

        self._fit_header()
        self.map_widget.now_tick = now_tick
        self.map_widget._cluster_key = None
        self.map_widget.call_records = pending + active
        self.map_widget.vehicles = vehicles
        self.map_widget.comparison_graph = self.engine.csr_graph
        self.map_widget.road_modifiers = state.get("yol_durumlari", [])
        self.map_widget.modified_segments = {tuple(sorted(pair)) for pair in self.engine.road_modifiers}
        factor = self.engine.csr_graph.traffic_factor if self.engine.csr_graph else 1
        self.map_widget.road_signature = (factor, tuple(self.engine.road_modifiers.items()))
        self._refresh_layers()
        self.map_widget.disaster_zones = state.get("afet_bolgeleri", [])
        has_roads = bool(self.map_widget.road_modifiers)
        if self.map_widget.clear_roads_btn.isVisible() != has_roads:
            self.map_widget.clear_roads_btn.setVisible(has_roads)
            self.map_widget._position_floating_bar()
        self.map_widget.update()

        self.btn_view_active.setText(f"Aktif ({number(len(active))})")
        self.btn_view_pending.setText(f"Bekleyen ({number(len(pending))})")
        cid = self.map_widget.selected_call_id
        pending_row = next((i for i, c in enumerate(pending) if c["id"] == cid), None) if cid is not None else None
        self.pending_pages = max(1, math.ceil(len(pending) / self.page_size))
        if pending_row is not None:
            self.pending_page = pending_row // self.page_size
        self.pending_page = max(0, min(self.pending_page, self.pending_pages - 1))
        start = self.pending_page * self.page_size
        self.page_text.setText(f"{self.pending_page + 1} / {self.pending_pages}")
        self.prev_page.setEnabled(self.pending_page > 0)
        self.next_page.setEnabled(self.pending_page + 1 < self.pending_pages)
        self.page_box.setVisible(self.call_stack.currentIndex() == 1 and self.pending_pages > 1)
        tables = (self.active_table, self.pending_table, self.history_table)
        for table in tables:
            table.blockSignals(True)
        try:
            self._show_active_calls(active, vehicles)
            self._show_pending_calls(pending[start:start + self.page_size], now_tick)
            for index, table in enumerate(tables):
                row = None
                if cid is not None:
                    if index == 0:
                        row = next((i for i, c in enumerate(active) if c["id"] == cid), None)
                    elif index == 1 and pending_row is not None:
                        row = pending_row - start
                    elif index == 2:
                        row = self._history_rows.get(cid)
                if row is not None:
                    if self.call_stack.currentIndex() != index and getattr(self, "_last_location", None) != (cid, index):
                        self._switch_call_view(index)
                    self._last_location = (cid, index)
                    table.setCurrentCell(row, 0)
                    table.selectRow(row)
                    if index == 0:
                        self.map_widget.selected_vehicle_id = table.item(row, 0).data(Qt.ItemDataRole.UserRole)[1]
                    elif index == 2:
                        self.map_widget.selected_vehicle_id = None
                else:
                    table.clearSelection()
        finally:
            for table in tables:
                table.blockSignals(False)
        self.map_widget.follow_team()
        with QSignalBlocker(self.vehicle_table):
            self._show_vehicles(vehicles)
        self._update_assignment_explanation(state)

    def _decision_text(self, message):
        self.assignment_feedback.setText(message)
        self.call_detail.setText(message)
        self.call_detail.setVisible(message != "Bir çağrı veya ekip seçin.")

    def _update_assignment_explanation(self, state: dict | None = None):
        state = state or self.engine.get_state()
        call_id = self.map_widget.selected_call_id
        vehicle_id = self.map_widget.selected_vehicle_id
        active = state["aktif_ihbarlar"]
        pending = state["bekleyen_ihbarlar"]
        vehicles = {int(v["id"]): v for v in state["araclar"]}

        if call_id is None and vehicle_id in vehicles:
            call_id = vehicles[vehicle_id].get("atanan_ihbar_id")
        if call_id is not None:
            active_call = next((c for c in active if int(c["id"]) == int(call_id)), None)
            if active_call is not None:
                vid = vehicle_id if vehicle_id in active_call["arac_ids"] else int(active_call["arac_id"])
                vehicle = vehicles.get(vid, {})
                team = ", ".join(self._vehicle_codes[i] for i in active_call["arac_ids"])
                eta = int(vehicle.get("kalan_sure", 0))
                route = "A*" if active_call["rota_yontemi"] == "astar" else "Dijkstra"
                stage = "Müdahale" if vehicle.get("durum") == MUDAHALEDE else "Varış"
                status = "Yol kapalı" if vehicle.get("rota_bekliyor") else f"{stage} · {eta} dk"
                if active_call["varis_tick"] is None and len(active_call["arac_ids"]) > 1:
                    group = [vehicles[i] for i in active_call["arac_ids"]]
                    remaining = max((v["kalan_sure"] for v in group if v["durum"] == YOLDA), default=0)
                    status = "Yol kapalı" if any(v["rota_bekliyor"] for v in group) else f"Son ekip · {remaining} dk"
                self._decision_text(
                    f"#{call_id} → {team}   |   {status}\n"
                    f"{active_call['atama_aciklamasi']}   |   {route}"
                )
                return
            waiting = next((c for c in pending if int(c["id"]) == int(call_id)), None)
            if waiting is not None:
                wait = max(0, int(state["tick"]) - int(waiting["gelis_tick"]))
                self._decision_text(
                    f"Çağrı #{call_id} bekliyor · {TUR_ADLARI[int(waiting['tur'])]} · "
                    f"Öncelik {waiting['oncelik']} · {wait} dk.\n"
                    f"{waiting.get('atama_aciklamasi', 'Uygun ekip bekleniyor.')}"
                )
                return

            done = next((r for r in reversed(self.engine.completed) if r["call"]["id"] == call_id), None)
            if done:
                codes = ", ".join(self._vehicle_codes[i] for i in done["arac_ids"])
                self._decision_text(f"#{call_id} · {codes} · {done['tamamlanma_tick']}. dakikada tamamlandı")
                return

        if vehicle_id is not None and int(vehicle_id) in vehicles:
            vehicle = vehicles[int(vehicle_id)]
            team = self._vehicle_codes.get(int(vehicle_id), f"EKP-{int(vehicle_id) + 1}")
            status = "Yol kapalı" if vehicle.get("rota_bekliyor") else VEHICLE_STATE_LABELS[vehicle["durum"]]
            self._decision_text(f"{team} · {status}")
            return

        critical = next((c for c in pending if c["oncelik"] == 5), None)
        if critical and self.call_stack.currentIndex() == 1:
            self._decision_text(f"Kritik #{critical['id']} · {critical['atama_aciklamasi']}")
        else:
            self._decision_text("Bir çağrı veya ekip seçin.")

    def _show_active_calls(self, active: list[dict], vehicles: list[dict]):
        v_map = {int(v["id"]): v for v in vehicles}
        call_palette = CALL_COLORS_DARK if self.theme == "dark" else {0: "#A52D5B", 1: "#A1451B", 2: "#5541B8"}
        state_palette = VEHICLE_STATE_COLORS_DARK if self.theme == "dark" else {MUSAIT: "#137441", YOLDA: "#006B9D", MUDAHALEDE: "#954900", DONUSTE: "#784A79"}

        self.active_table.setRowCount(len(active))
        for row, item in enumerate(active):
            group = [v_map[i] for i in item["arac_ids"]]
            v = max(group, key=lambda v: (v["rota_bekliyor"], v["durum"] == YOLDA, v["kalan_sure"]))
            vid = v["id"]
            code = self._vehicle_codes.get(vid, f"EKP-{vid}")
            if len(group) > 1:
                code = f"{len(group)} ekip"
            v_durum = v.get("durum", YOLDA)
            kalan = v.get("kalan_sure", 0)
            values = [
                f"#{item['id']}",
                TUR_ADLARI[int(item["tur"])],
                str(item["oncelik"]),
                f"{code}\n{VEHICLE_STATE_LABELS.get(v_durum, v_durum)}",
                "Yol kapalı" if v.get("rota_bekliyor") else f"{kalan} dk",
            ]
            for col, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setData(Qt.ItemDataRole.UserRole, (int(item["id"]), vid))
                cell.setToolTip(", ".join(self._vehicle_codes[i] for i in item["arac_ids"]))
                if col in (0, 2, 3, 4):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 1:
                    cell.setForeground(QColor(call_palette[int(item["tur"])]))
                elif col == 3:
                    cell.setForeground(QColor(state_palette.get(v_durum, "#0284C7")))
                self.active_table.setItem(row, col, cell)

    def _show_pending_calls(self, pending: list[dict], now_tick: int):
        call_palette = CALL_COLORS_DARK if self.theme == "dark" else {0: "#A52D5B", 1: "#A1451B", 2: "#5541B8"}
        sla_col = QColor("#E11D48" if self.theme == "light" else "#FB7185")
        self.pending_table.setColumnHidden(6, not any(c.get("rota_engeli") for c in pending))
        self.pending_table.setRowCount(len(pending))
        for row, item in enumerate(pending):
            wait = max(0, now_tick - int(item["gelis_tick"]))
            wait_txt = f"{number(wait)} dk"
            values = [
                f"#{item['id']}",
                TUR_ADLARI[int(item["tur"])],
                str(item["oncelik"]),
                str(item["ekip_ihtiyaci"]),
                wait_txt,
                number(item["puan"]),
                {"outbound": "Gidiş yok", "return": "Dönüş yok",
                 "partial": "Yetersiz"}.get(item.get("rota_engeli"), "—"),
            ]
            for col, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setData(Qt.ItemDataRole.UserRole, int(item["id"]))
                if col in (0, 2, 3, 4):
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 1:
                    cell.setForeground(QColor(call_palette[int(item["tur"])]))
                elif (col == 6 and item.get("rota_engeli")) or (col == 4 and wait >= SLA_THRESHOLD_MIN) or (col == 2 and item["oncelik"] == 5):
                    cell.setForeground(sla_col)
                cell.setToolTip(item.get("atama_aciklamasi", ""))
                self.pending_table.setItem(row, col, cell)

    def _show_vehicles(self, vehicles: list[dict]):
        state_palette = VEHICLE_STATE_COLORS_DARK if self.theme == "dark" else {MUSAIT: "#137441", YOLDA: "#006B9D", MUDAHALEDE: "#954900", DONUSTE: "#784A79"}
        filtered = [
            v for v in vehicles if self._team_filter_tur is None or int(v["tur"]) == self._team_filter_tur
        ]
        self.vehicle_table.setRowCount(len(filtered))
        selected_row = None
        for row, v in enumerate(filtered):
            vid = int(v["id"])
            if vid == self.map_widget.selected_vehicle_id:
                selected_row = row
            code = self._vehicle_codes.get(vid, f"EKP-{vid}")
            call_text = f"#{v['atanan_ihbar_id']}" if v["atanan_ihbar_id"] is not None else "—"
            values = [
                code,
                TUR_ADLARI[int(v["tur"])],
                "Ekip bekliyor" if v.get("ekip_bekliyor") else VEHICLE_STATE_LABELS.get(v["durum"], v["durum"]),
                "Yol kapalı" if v.get("rota_bekliyor") else f"{v['kalan_sure']} dk" if v["kalan_sure"] > 0 and not v.get("ekip_bekliyor") else "—",
                f"{call_text} ({v['tamamlanan_gorev']})",
            ]
            for col, val in enumerate(values):
                cell = QTableWidgetItem(val)
                cell.setData(Qt.ItemDataRole.UserRole, vid)
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if col == 2:
                    cell.setForeground(QColor(state_palette.get(v["durum"], "#16A34A")))
                self.vehicle_table.setItem(row, col, cell)
        if selected_row is None:
            self.vehicle_table.setCurrentCell(-1, -1)
            self.vehicle_table.clearSelection()
        elif self.vehicle_table.currentRow() != selected_row:
            self.vehicle_table.setCurrentCell(selected_row, 0)
            self.vehicle_table.selectRow(selected_row)

    def _active_selection_changed(self):
        row = self.active_table.currentRow()
        if row < 0 or row >= self.active_table.rowCount():
            return
        item = self.active_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole):
            self.map_widget.selected_call_id, self.map_widget.selected_vehicle_id = item.data(Qt.ItemDataRole.UserRole)
            self.map_widget.follow_team()
            self.map_widget.update()
            self._update_assignment_explanation()

    def _pending_selection_changed(self):
        row = self.pending_table.currentRow()
        if row < 0 or row >= self.pending_table.rowCount():
            return
        item = self.pending_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) is not None:
            self.map_widget.selected_vehicle_id = None
            self.map_widget.selected_call_id = int(item.data(Qt.ItemDataRole.UserRole))
            self.map_widget.follow_team()
            self.map_widget.update()
            self._update_assignment_explanation()

    def _vehicle_selection_changed(self):
        row = self.vehicle_table.currentRow()
        if row < 0 or row >= self.vehicle_table.rowCount():
            return
        item = self.vehicle_table.item(row, 0)
        if item is not None and item.data(Qt.ItemDataRole.UserRole) is not None:
            self.map_widget.selected_call_id = None
            self.map_widget.selected_vehicle_id = int(item.data(Qt.ItemDataRole.UserRole))
            self.map_widget.follow_team()
            self.map_widget.update()
            self._update_assignment_explanation()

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

if __name__ == "__main__":
    app = QApplication(sys.argv)
    panel = ControlPanel()
    panel.show()
    sys.exit(app.exec())
