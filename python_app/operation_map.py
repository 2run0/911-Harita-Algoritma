"""Operasyon haritası, katmanlar ve hareketli ekipler."""
from __future__ import annotations

import math
import time
from PyQt6.QtCore import QLineF, QPointF, QRectF, QThreadPool, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import (
    QAction, QActionGroup, QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap,
    QPolygonF, QRadialGradient,
)
from PyQt6.QtWidgets import (
    QApplication, QComboBox, QFrame, QHBoxLayout, QMenu, QPushButton, QToolButton,
)
from python_app.analysis_charts import number
from python_app.c_bridge import astar_csr, dijkstra_csr
from python_app.layer_worker import LayerJob, LayerSignals
from python_app.map_viewer import MapWidget
from python_app.simulation import (
    DONUSTE, MUDAHALEDE, MUSAIT, SLA_THRESHOLD_MIN, YOLDA, progress_ratio, route_position,
)
from python_app.ui_theme import (
    AREA_COLORS, CALL_COLORS_DARK, CALL_COLORS_LIGHT, PASTEL_ROSE, SERVICES, SERVICE_COLORS,
    THEMES, TRAFFIC_LABEL, VEHICLE_STATE_COLORS_DARK, VEHICLE_STATE_COLORS_LIGHT,
)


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
    road_selected = pyqtSignal(int, int)
    clear_roads_requested = pyqtSignal()

    def __init__(self, json_path: str, map_data: dict | None = None):
        super().__init__(json_path, map_data=map_data)
        self.theme = "light"
        self.map_theme = "light"
        self.now_tick: int = 0
        self._left_press = None
        self.interaction_mode: str = "call"  # 'call' | 'traffic' | 'close'
        self.call_records: list[dict] = []
        self.vehicles: list[dict] = []
        self.hover_road = None
        self.modified_segments = set()
        self.road_modifiers: list[dict] = []
        self.disaster_zones: list[dict] = []
        self.vehicle_codes: dict[int, str] = {}
        self.selected_call_id: int | None = None
        self.selected_vehicle_id: int | None = None
        self.last_assigned_vehicle_id: int | None = None

        # Görünürlük katmanları ("Katmanlar ▾" menüsünden açılıp kapatılabilir)
        self.show_calls: bool = True
        self.show_traffic_layer: bool = True
        self.show_disaster_zones: bool = True
        self.show_sla_rings: bool = True
        self.show_station_labels: bool = False
        self.show_local_roads: bool = False
        self.show_visited: bool = False
        self._scan_key = None
        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(33)
        self._scan_timer.timeout.connect(self.update)

        # 30 FPS akıcı ekip hareketi durumu
        self.tick_phase: float = 0.0
        self.step_glide_active: bool = False
        self.step_glide_alpha: float = 1.0
        self.step_start_phase = 0.0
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
        self.click_mode_combo.addItems(["📍 Tık: Çağrı Aç", f"🟠 Tık: Yoğun Trafik ({TRAFFIC_LABEL})", "⛔ Tık: Yolu Kapat"])
        self.click_mode_combo.setToolTip("Harita üzerinde sol tıklamanın yapacağı işlemi seçin")
        self.click_mode_combo.currentIndexChanged.connect(self._on_click_mode_changed)
        row.addWidget(self.click_mode_combo)

        self.clear_roads_btn = QPushButton("Yolları Aç")
        self.clear_roads_btn.setToolTip("Yol kısıtlarını kaldır. Dinamik trafik ayarı korunur.")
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
        self.comparison_graph = None
        self._comparison_key = None
        self._comparison_rows = []
        self.act_follow = QAction("Seçili ekibi takip et", self, checkable=True)
        self.act_follow.toggled.connect(self.follow_team)
        self._center_ids = {node["id"] for node, _ in self.centers}
        self.act_graph = QAction("Graf görünümü", self, checkable=True)
        self.act_graph.toggled.connect(self._toggle_graph)
        self.act_focus = QAction("Yalnız seçili ekip rotası", self, checkable=True)
        self.act_focus.toggled.connect(lambda _: self.update())
        self.act_compare = QAction("A* ve Dijkstra rotalarını karşılaştır", self, checkable=True)
        self.act_compare.toggled.connect(lambda _: self.update())
        self.act_visited = QAction("Rota taramasını canlandır", self, checkable=True, checked=False)

        self.act_calls.toggled.connect(self.set_calls_visible)
        self.act_traffic.toggled.connect(self.set_traffic_layer_visible)
        self.act_zones.toggled.connect(self.set_disaster_zones_visible)
        self.act_sla.toggled.connect(self.set_sla_rings_visible)
        self.act_stations.toggled.connect(self.set_station_labels_visible)
        self.act_streets.toggled.connect(self.set_local_roads_visible)
        self.act_visited.toggled.connect(self.set_visited_visible)

        self.act_heat = QAction("Çağrı yoğunluğu", self, checkable=True)
        self.act_coverage = QAction("Kapsama alanları", self, checkable=True)
        self.act_recommend = QAction("İstasyon önerisi", self, checkable=True)
        self.act_dynamic = QAction("Dinamik trafik · Simülasyon", self, checkable=True)
        self.act_vehicles = QAction("Araç simgeleri", self, checkable=True, checked=True)
        self.act_vehicles.toggled.connect(lambda _: self.update())
        self.act_stations.setText("Birim adları")
        self.act_sla.setText("15 dk bekleme uyarısı")
        self.act_zones.setText("Afet bölgeleri")
        self.act_compare.setText("A* ve Dijkstra karşılaştırması")
        self.center_actions = {}
        units = self.layers_menu.addMenu("Birimler")
        for kind, name in zip(("HASTANE", "ITFAIYE", "POLIS"), ("Hastaneler", "İtfaiyeler", "Polis merkezleri")):
            action = units.addAction(name)
            action.setCheckable(True)
            action.setChecked(True)
            action.toggled.connect(self._center_visibility)
            self.center_actions[kind] = action
        units.addAction(self.act_stations)
        for act in (self.act_calls, self.act_vehicles, self.act_streets, self.act_zones,
                    self.act_sla, self.act_traffic):
            self.layers_menu.addAction(act)
        self.layers_menu.addSeparator()
        self.layers_menu.addAction(self.act_heat)
        self.service_group = QActionGroup(self)
        self.service_menu = self.layers_menu.addMenu("Hizmet · Tümü")
        for i, name in enumerate(("Tümü", *SERVICES), start=-1):
            item = self.service_menu.addAction(name)
            self.service_group.addAction(item)
            item.setCheckable(True)
            item.setData(i)
            item.setChecked(i == -1)
        self.layers_menu.addAction(self.act_coverage)
        self.layers_menu.addAction(self.act_recommend)
        self.station_menu = self.layers_menu.addMenu("Öneriye git")
        self.station_menu.menuAction().setVisible(False)
        self.station_actions = []
        for kind, name in enumerate(SERVICES):
            action = self.station_menu.addAction(name)
            action.triggered.connect(lambda checked, k=kind: self._focus_suggestion(k))
            self.station_actions.append(action)
        routes = self.layers_menu.addMenu("Rota ve graf")
        for act in (self.act_graph, self.act_visited, self.act_compare, self.act_follow, self.act_focus):
            routes.addAction(act)
        self.layers_menu.addSeparator()
        self.layers_menu.addAction(self.act_dynamic)
        self.analysis_key = self.area_key = None
        self.planning_metrics = {}
        self.layer_revision = 0
        self.layer_pending = False
        self.layer_pool = QThreadPool(self)
        self.layer_pool.setMaxThreadCount(1)
        self.layer_signals = LayerSignals(self)
        self.layer_signals.finished.connect(self._layers_ready, Qt.ConnectionType.QueuedConnection)
        self.heat_cells = []
        self.areas = {}
        self.suggestions = {}
        self.visible_services = ()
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

    def _focus_suggestion(self, kind):
        if kind in self.suggestions:
            self.act_follow.setChecked(False)
            self.focus_node(self.suggestions[kind], min_zoom=1.08)

    def _center_visibility(self, _checked):
        self._cluster_key = None
        self.update()

    def cancel_layers(self):
        self.layer_revision += 1
        self.layer_pool.clear()
        self.layer_pending = False

    def refresh_layers(self, engine, calls):
        service = self.service_group.checkedAction()
        self.service_menu.setTitle("Hizmet · " + service.text())
        graph = engine.csr_graph
        kind = service.data()
        if self.area_key != self.road_signature:
            self.area_key = self.road_signature
            self.areas.clear()
        heat = self.act_heat.isChecked()
        coverage = self.act_coverage.isChecked()
        proposal = self.act_recommend.isChecked()
        key = (kind, self.road_signature if coverage or proposal else None,
               len(calls) if heat or proposal else 0, heat, coverage, proposal)
        self.traffic_text = ""
        if engine.dynamic_traffic and graph:
            hour, minute = divmod(engine.clock_minute, 60)
            self.traffic_text = f"{hour:02}:{minute:02} · Ana yollar ×{number(graph.traffic_factor, 1)}"
        if self.analysis_key != key:
            self.cancel_layers()
            self._layer_key = None
            self.analysis_key = key
            self.visible_services = tuple(range(len(SERVICES))) if kind == -1 else (kind,)
            self.heat_cells = []
            self.suggestions.clear()
            self.station_menu.menuAction().setVisible(False)
            self.layer_details = []
            if heat:
                self.layer_details.append(f"Yoğunluk · {number(len(calls))} çağrı · Tüm türler")
            if coverage:
                if kind == -1:
                    self.layer_details.extend(["Yeşil · Sağlık   Turuncu · İtfaiye   Mavi · Polis",
                                               "Koyudan açığa · 0–5, 5–10, 10–15 dk"])
                else:
                    self.layer_details.append(service.text() + " · Yeşil ≤5 dk · Mavi 5–10 dk · Mor 10–15 dk")
            if heat or coverage or proposal:
                self.layer_pending = True
                # Çağrı konumu ve hizmeti ömür boyu sabittir. Sözlük görünümünü paylaşma.
                snapshot = tuple(calls) if heat or proposal else ()
                job = LayerJob(self.layer_revision, self.layer_signals,
                               graph if coverage or proposal else None, engine.stations,
                               self._center_ids, snapshot, self.world_pts, self.visible_services,
                               {k: v[0] for k, v in self.areas.items()},
                               self.world_units_per_meter * 600 if heat else 0, coverage, proposal)
                self.layer_pool.start(job)
        self._layer_tooltip()
        self.update()

    def _layer_tooltip(self):
        lines = list(self.layer_details)
        if self.layer_pending:
            lines.append("Katmanlar hesaplanıyor…")
        if self.traffic_text:
            lines.append(self.traffic_text)
        self.layers_button.setToolTip("\n".join(lines) or "Harita katmanları")

    def _layers_ready(self, revision, result):
        if revision != self.layer_revision:
            return
        self.layer_pending = False
        if isinstance(result, str):
            self.layer_details = ["Katman hesaplanamadı · " + result]
            self.analysis_key = None
            self._layer_tooltip()
            return
        areas, proposals, self.heat_cells, metrics = result
        self.areas.update(areas)
        for purpose, row in metrics.items():
            total = self.planning_metrics.setdefault(purpose, dict(row, runs=0, ms=0.0))
            total["runs"] += row["runs"]
            total["ms"] += row["ms"]
        for k, (node, gain, has_calls) in proposals.items():
            if node is not None:
                self.suggestions[k] = node
                msg = f"#{node} · 5 dk içinde +{number(gain)} çağrı"
                self.station_actions[k].setText(f"{SERVICES[k]} · {msg}")
            else:
                msg = "5 dk dışında uygun aday yok" if has_calls else "Çağrı bekleniyor"
            self.layer_details.append(f"{SERVICES[k]} önerisi · {msg}")
        for k, action in enumerate(self.station_actions):
            action.setVisible(k in self.suggestions)
        self.station_menu.menuAction().setVisible(bool(self.suggestions))
        self._layer_key = None
        self._layer_tooltip()
        self.update()

    def _draw_analysis(self, painter, ox, oy, scale):
        painter.save()
        painter.translate(ox, oy)
        painter.scale(scale, scale)
        if self.act_coverage.isChecked():
            combined = len(self.visible_services) > 1
            width = min(4., 1.2 + self.zoom * .25) if combined else min(8., 1.9 + self.zoom * .4)
            for kind in self.visible_services:
                if kind not in self.areas:
                    continue
                painter.save()
                if combined:
                    # Aynı kavşakta üç hizmetin işaretleri yan yana durur.
                    painter.translate((kind - 1) * width / scale, 0)
                for i, band in enumerate(self.areas[kind][1]):
                    ink = QColor(SERVICE_COLORS[kind] if combined else AREA_COLORS[i])
                    ink.setAlpha((155, 92, 48)[i] if combined else 95)
                    pen = QPen(ink, width)
                    pen.setCosmetic(True)
                    painter.setPen(pen)
                    painter.drawPoints(band)
                painter.restore()
        painter.setPen(Qt.PenStyle.NoPen)
        for x, y, strength in self.heat_cells:
            radius = max(13 / scale, self.world_units_per_meter * 720) * (.7 + .6 * strength)
            if not (-radius <= x + ox / scale <= self.width() / scale + radius and
                    -radius <= y + oy / scale <= self.height() / scale + radius):
                continue
            gradient = QRadialGradient(QPointF(x, y), radius)
            gradient.setColorAt(0, QColor(244, 40, 61, int(75 + strength * 110)))
            gradient.setColorAt(.48, QColor(255, 132, 28, 75))
            gradient.setColorAt(1, QColor(255, 196, 39, 0))
            painter.setBrush(QBrush(gradient))
            painter.drawEllipse(QPointF(x, y), radius, radius)
        painter.restore()

    def _draw_suggestion(self, painter, to_screen):
        if not self.suggestions:
            return
        painter.save()
        painter.setFont(QFont("Segoe UI", 10, QFont.Weight.Bold))
        placed = []
        for kind, node in self.suggestions.items():
            origin = to_screen(node)
            pt = QPointF(origin)
            while any(QLineF(pt, other).length() < 25 for other in placed):
                pt.setX(pt.x() + (26 if origin.x() < self.width()/2 else -26))
            placed.append(pt)
            if origin != pt:
                painter.setPen(QPen(QColor(SERVICE_COLORS[kind]), 2))
                painter.drawLine(origin, pt)
        for kind, pt in zip(self.suggestions, placed):
            painter.setPen(QPen(QColor("white"), 2))
            painter.setBrush(QColor(SERVICE_COLORS[kind]))
            painter.drawEllipse(pt, 12, 12)
            painter.drawText(QRectF(pt.x()-12, pt.y()-12, 24, 24), Qt.AlignmentFlag.AlignCenter, "★")
        painter.restore()

    def _position_floating_bar(self):
        if hasattr(self, "floating_bar"):
            self.floating_bar.adjustSize()
            fw = self.floating_bar.sizeHint().width()
            self.floating_bar.setGeometry(max(12, self.width() - fw - 14), 12, fw, self.floating_bar.sizeHint().height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_floating_bar()

    def _on_click_mode_changed(self, idx: int):
        self.hover_road = None
        self.hover_node = -1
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

    def set_station_labels_visible(self, visible):
        self.show_station_labels = bool(visible)
        if self.act_stations.isChecked() != self.show_station_labels:
            self.act_stations.setChecked(self.show_station_labels)
        self.update()

    def set_calls_visible(self, visible):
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
        self._scan_key = None
        self._scan_timer.stop()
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
        """Aracın rota poligonunu, geçiş süresi tablosunu ve QLineF segmentlerini tick başına tek kez önbellekler."""
        route = vehicle.get("route_nodes", [])
        if len(route) < 2:
            return None
        key = (tuple(route), tuple(vehicle.get("route_times", ())))
        geom = self._route_geom_cache.get(key)
        if geom is not None:
            return geom

        n = len(self.world_pts)
        pts = [self.world_pts[nid] for nid in route if 0 <= nid < n]
        if len(pts) < 2:
            return None

        cum = vehicle["route_times"]
        angles: list[float] = []
        lines: list[QLineF] = []
        default_angle = -math.pi / 2.0
        for a, b in zip(pts, pts[1:]):
            dx = b.x() - a.x()
            dy = b.y() - a.y()
            seg = math.hypot(dx, dy)

            angles.append(math.atan2(dy, dx) if seg > 1e-9 else default_angle)
            lines.append(QLineF(a, b))

        if len(self._route_geom_cache) > 256:
            self._route_geom_cache.clear()
        geom = {"key": key, "pts": pts, "cum": cum, "angles": angles, "total": cum[-1], "lines": lines}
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
        if ratio >= 1.0:
            return pts[-1], angles[-1]

        cum = geom["cum"]
        idx, local_t = route_position(cum, ratio)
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
                elapsed = toplam - kalan
                if self.step_glide_active:
                    # Duraklatılmış dakikanın yalnızca kalan bölümünü oynat.
                    phase = (self.step_glide_alpha - 1) * (1 - self.step_start_phase) if elapsed else 0
                else:
                    phase = self.tick_phase
                ratio = progress_ratio(toplam, kalan, vehicle.get("start_phase", 0.0),
                                       phase, vehicle.get("rota_bekliyor", False))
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

    def follow_team(self):
        if self.act_follow.isChecked():
            for v in self.vehicles:
                if v["id"] == self.selected_vehicle_id:
                    pt, _ = self.compute_vehicle_world_state(v, self._base_transform_params()[0])
                    if self.zoom < 2.6 or not self.rect().adjusted(110, 110, -110, -110).contains(
                            self.world_to_screen(pt).toPoint()):
                        self.focus_world_point(pt, min_zoom=2.6)
                    break

    def _toggle_graph(self, enabled):
        self.show_graph = enabled
        self._refresh_vector_cache()

    def _draw_comparison(self, painter, ox, oy, scale):
        if not self.act_compare.isChecked() or self.comparison_graph is None:
            return
        moving = [v for v in self.vehicles if v["durum"] in (YOLDA, DONUSTE)
                  and not v["rota_bekliyor"] and len(v["route_nodes"]) > 1]
        if not moving:
            self._comparison_key = None
            self._comparison_rows = []
            return
        target = min(moving, key=lambda v: (v["id"] != self.selected_vehicle_id,
                                            v["id"] != self.last_assigned_vehicle_id))
        route = target["route_nodes"]
        key = (self.comparison_graph, route[0], route[-1], self.road_signature)
        if key != self._comparison_key:
            self._comparison_key = key
            self._comparison_rows = []
            for name, fn, color, width, style in (
                ("Dijkstra", dijkstra_csr, "#0284C7", 5.5, Qt.PenStyle.SolidLine),
                ("A*", astar_csr, "#F97316", 2.6, Qt.PenStyle.DashLine),
            ):
                cost, path, count = fn(self.comparison_graph, route[0], route[-1])
                pen = QPen(QColor(color), width, style)
                pen.setCosmetic(True)
                duration = f"{number(cost, 2)} dk" if path else "Yol yok"
                label = f"{name}   {duration}   ·   {count} kavşak"
                self._comparison_rows.append((pen, QPolygonF([self.world_pts[i] for i in path]), label))
        painter.save()
        painter.translate(ox, oy)
        painter.scale(scale, scale)
        for pen, points, _ in self._comparison_rows:
            painter.setPen(pen)
            if len(points) > 1:
                painter.drawPolyline(points)
        painter.restore()
        return self.vehicle_codes.get(target["id"], str(target["id"]))

    def _draw_comparison_key(self, painter, code):
        painter.save()
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        rows = self._comparison_rows if code else []
        heading = f"{code} · Rota karşılaştırması" if code else "Karşılaştırma için hareketli ekip bekleniyor"
        width = max([painter.fontMetrics().horizontalAdvance(heading) + 24] +
                    [painter.fontMetrics().horizontalAdvance(row[2]) + 62 for row in rows])
        height = 30 + 23 * len(rows)
        painter.translate(12, self.height() - 48 - height)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(22, 30, 48, 238))
        painter.drawRoundedRect(QRectF(0, 0, width, height), 7, 7)
        painter.setPen(QColor("white"))
        painter.drawText(12, 20, heading)
        for i, (pen, _, label) in enumerate(rows):
            y = 42 + i * 23
            painter.setPen(pen)
            painter.drawLine(12, y - 4, 39, y - 4)
            painter.setPen(QColor("white"))
            painter.drawText(48, y, label)
        painter.restore()

    def _draw_outgoing(self, painter, to_screen):
        """İşaretlenen kavşağın giden kenarları ve güncel dakika ağırlıkları."""
        u = self.hover_node
        graph = self.comparison_graph
        origin = to_screen(u)
        painter.save()
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        boxes = []
        for v in graph.neighbors_of(u):
            dest = to_screen(v)
            line = QLineF(origin, dest)
            if line.length() < 1:
                continue
            weight = graph.edge_weight(u, v)
            col = QColor("#BE123C" if weight >= 1e8 else "#0369A1")
            painter.setPen(QPen(col, 2.6))
            painter.drawLine(line)
            painter.save()
            painter.translate(line.pointAt(0.72))
            painter.rotate(-line.angle())
            painter.setBrush(col)
            painter.drawPolygon(QPolygonF([QPointF(4, 0), QPointF(-3, -4), QPointF(-3, 4)]))
            painter.restore()
            label = "Kapalı" if weight >= 1e8 else f"{number(weight*60, 1)} sn"
            width = painter.fontMetrics().horizontalAdvance(label) + 14
            anchor = line.pointAt(0.5)
            x = min(max(2, anchor.x() - width / 2), self.width() - width - 2)
            y = min(max(2, anchor.y() - 26), self.height() - 70)
            box = QRectF(x, y, width, 21)
            while any(box.intersects(other) for other in boxes):
                box.translate(0, 23)
            boxes.append(box)
            painter.setBrush(col)
            painter.drawRoundedRect(box, 4, 4)
            painter.setPen(QColor("white"))
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()

    def _draw_bottom_bar_and_scale(self, painter: QPainter, eff_scale: float):
        is_dark = self.theme == "dark"
        bg_col = QColor(15, 19, 29, 224) if is_dark else QColor(255, 255, 255, 234)
        border_col = QColor("#2D364D" if is_dark else "#DDD4E8")
        text_col = QColor("#EFEAF5" if is_dark else "#362738")

        # Sol Alt: Tek satırlık zarif adres veya sade birim özeti
        if self.interaction_mode != "call":
            msg = (self.hover_road[3] or "İsimsiz yol") if self.hover_road else "Bir yol çizgisi seçin"
        elif 0 <= self.hover_node < len(self.nodes):
            n = self.nodes[self.hover_node]
            street = n.get("name") or n.get("resolved_street") or f"Kavşak #{n['id']}"
            tip = n.get("tip", "")
            tip_badge = f" [{tip}]" if tip in ("HASTANE", "ITFAIYE", "POLIS") else ""
            msg = f"📍 {street}{tip_badge}  ·  Kavşak #{n['id']}  ·  Sol Tık: Çağrı Aç"
        else:
            road_note = f"  ·  Kapalı/Yoğun Yol: {len(self.road_modifiers)}" if self.road_modifiers else ""
            msg = (
                f"● H Hastane   ● İ İtfaiye   ● P Polis   │   "
                f"{number(len(self.nodes))} Kavşak · {len(self.centers)} Birim · {number(self.zoom, 1)}x{road_note}"
            )

        if self.show_graph and self.interaction_mode == "call":
            msg = (f"Kavşak #{self.hover_node} · Giden yollar ve geçiş süreleri" if self.hover_node >= 0
                   else "Yön ve süre için kavşağın üzerine gelin")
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

        if self.heat_cells or self.act_coverage.isChecked():
            layer_key = (self.analysis_key, ox, oy, eff_scale, self.size(), self.devicePixelRatioF())
            if layer_key != getattr(self, "_layer_key", None):
                self._layer_key = layer_key
                self._analysis_layer = QPixmap(self.size() * self.devicePixelRatioF())
                self._analysis_layer.setDevicePixelRatio(self.devicePixelRatioF())
                self._analysis_layer.fill(Qt.GlobalColor.transparent)
                layer = QPainter(self._analysis_layer)
                layer.setRenderHint(QPainter.RenderHint.Antialiasing)
                self._draw_analysis(layer, ox, oy, eff_scale)
                layer.end()
            painter.drawPixmap(0, 0, self._analysis_layer)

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

        scanning = None
        target = self._visited_target_vehicle() if self.show_visited else None
        if target and len(target["route_nodes"]) > 1:
            ids = target["visited_nodes"]
            key = (target["id"], target["durum"], tuple(target["route_nodes"]), len(ids))
            if key != self._scan_key:
                self._scan_key = key
                self._scan_points = QPolygonF([self.world_pts[i] for i in ids])
                self._scan_start = time.perf_counter()
                self._scan_timer.start()
            fraction = min(1.0, (time.perf_counter() - self._scan_start) / 1.6)
            points = self._scan_points
            if fraction < 1:
                scanning = target["id"]
                points = points[:max(1, int(len(ids) * fraction))]
            else:
                self._scan_timer.stop()
            painter.save()
            painter.translate(ox, oy)
            painter.scale(eff_scale, eff_scale)
            color = QColor(colors["visited"])
            color.setAlpha(145)
            pen = QPen(color, 4.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.drawPoints(points)
            painter.restore()
        else:
            self._scan_key = None
            self._scan_timer.stop()

        # 5. Aktif Ekip Rotaları (Dünya koordinatında önbellekli QLineF dizisi + tek C++ drawLines çağrısı)
        active_route_keys: list[tuple] = []
        active_geoms: list[tuple[int, str, dict]] = []
        for vehicle in self.vehicles:
            durum = vehicle.get("durum")
            if durum not in (YOLDA, DONUSTE) or vehicle["id"] == scanning:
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
            focused = self.selected_vehicle_id is not None and bool(self._selected_lines)
            dim_alpha = (0 if self.act_focus.isChecked() else 45) if focused else (120 if len(active_geoms) > 12 else 210)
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

        comparison_code = self._draw_comparison(painter, ox, oy, eff_scale)
        # 6. Fare Altındaki Kavşak Halkası
        if self.hover_road:
            u, v = self.hover_road[:2]
            color = QColor("#E11D48" if self.interaction_mode == "close" else "#F59E0B")
            color.setAlpha(145)
            painter.setPen(QPen(color, 6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawLine(to_screen(u), to_screen(v))
        elif 0 <= self.hover_node < n:
            hp = to_screen(self.hover_node)
            hover_hex = colors["accent"]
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
        occupied = {}

        def cells(rect):
            for x in range(math.floor(rect.left() / 36), math.floor(rect.right() / 36) + 1):
                for y in range(math.floor(rect.top() / 36), math.floor(rect.bottom() / 36) + 1):
                    yield x, y

        def reserve(rect):
            for key in cells(rect):
                occupied.setdefault(key, []).append(rect)

        def overlaps(rect):
            return any(rect.intersects(other) for key in cells(rect) for other in occupied.get(key, ()))

        reserve(QRectF(self.floating_bar.geometry()))
        reserve(QRectF(0, h_bound - 44, w_bound, 44))
        # Sabit ekran aralıkları yalnız çizimi etkiler, rota koordinatları değişmez.
        def place_marker(origin, radius):
            for distance, steps in ((0, 1), (19, 8), (36, 12)):
                for i in range(steps):
                    angle = math.tau * i / steps
                    pos = origin + QPointF(distance * math.cos(angle), distance * math.sin(angle))
                    box = QRectF(pos.x() - radius, pos.y() - radius, radius * 2, radius * 2)
                    if not (0 <= pos.x() <= w_bound and 0 <= pos.y() <= h_bound):
                        continue
                    if overlaps(box):
                        continue
                    reserve(box)
                    if distance:
                        painter.setPen(QPen(QColor(colors["text"]), 0.65))
                        painter.drawLine(origin, pos)
                    return pos
            reserve(QRectF(origin.x() - radius, origin.y() - radius, 2 * radius, 2 * radius))
            return origin

        dense = sum(v["durum"] != MUSAIT for v in self.vehicles) > 12

        for node, station_label in self.centers:
            if not self.center_actions[node["tip"]].isChecked():
                continue
            nid = int(node["id"])
            pt = to_screen(nid)
            if not (-30.0 <= pt.x() <= w_bound + 30.0 and -30.0 <= pt.y() <= h_bound + 30.0):
                continue
            reserve(QRectF(pt.x() - 10, pt.y() - 10, 20, 20))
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

            if self.show_station_labels or self.zoom >= 2.5 or nid == self.hover_node:
                painter.setFont(label_font)
                fm = painter.fontMetrics()
                short_name = station_label if len(station_label) <= 32 else station_label[:30] + "…"
                tw = fm.horizontalAdvance(short_name) + 14.0
                th = fm.height() + 4.0
                text_rect = QRectF(pt.x() + 11.0, pt.y() - th * 0.5, tw, th)
                if text_rect.right() > w_bound - 10.0:
                    text_rect.moveLeft(pt.x() - tw - 11.0)
                if not overlaps(text_rect.adjusted(-3, -2, 3, 2)):
                    reserve(text_rect)
                    bg = QColor(colors["label_bg"])
                    bg.setAlpha(232)
                    painter.setPen(QPen(base_col, 1.0))
                    painter.setBrush(QBrush(bg))
                    painter.drawRoundedRect(text_rect, 4.0, 4.0)
                    painter.setPen(QColor(colors["text"]))
                    painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, short_name)

        # 8. Acil Çağrı Noktaları + Zarif 15+ Dk SLA Gecikme Halkası
        # Çağrı katmanını kamera veya veriler değiştiğinde bir kez çiz.
        dpr = self.devicePixelRatioF()
        cluster_key = (id(self.call_records), eff_scale, ox, oy, w_bound, h_bound, self.show_calls,
                       self.selected_call_id, self.theme, self.show_sla_rings,
                       self.show_station_labels, self.hover_node if self.hover_node in self._center_ids else -1,
                       self.floating_bar.geometry(), dpr)
        if getattr(self, "_cluster_key", None) != cluster_key:
            self._call_layer = QPixmap(round(w_bound * dpr), round(h_bound * dpr))
            self._call_layer.setDevicePixelRatio(dpr)
            self._call_layer.fill(Qt.GlobalColor.transparent)
            screen_painter = painter
            painter = QPainter(self._call_layer)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self._sla_points = []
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
                    int(call["id"]) == self.selected_call_id
                    for call in calls
                )
                if not (-50 <= pt.x() <= w_bound + 50 and -50 <= pt.y() <= h_bound + 50):
                    continue
                spacing = 42 if len(self.call_records) > 500 else 26
                cell = (round(pt.x() / spacing), round(pt.y() / spacing))
                key = ("pinned", node_id) if pinned or (self.zoom >= 2.8 and len(self.call_records) <= 500) else ("cell", *cell)
                call_clusters.setdefault(key, []).extend((node_id, call) for call in calls)

            for cluster in call_clusters.values():
                node_ids = [item[0] for item in cluster]
                calls = [item[1] for item in cluster]
                pt = QPointF(
                    sum(to_screen(node_id).x() for node_id in node_ids) / len(node_ids),
                    sum(to_screen(node_id).y() for node_id in node_ids) / len(node_ids),
                )
                if not (-25.0 <= pt.x() <= w_bound + 25.0 and -25.0 <= pt.y() <= h_bound + 25.0):
                    continue
                # Aynı kavşakta farklı hizmetler varsa seçilen çağrının rengini göster.
                rep = max(calls, key=lambda c: (c["id"] == self.selected_call_id,
                                                float(c["puan"]), -int(c["id"])))
                c_color = QColor(call_palette.get(int(rep["tur"]), PASTEL_ROSE))
                is_selected = any(int(c["id"]) == self.selected_call_id for c in calls)

                # 15+ dk bekleyen atama bekleyen çağrılar için ince SLA uyarı halkası
                has_sla_breach = self.show_sla_rings and any(
                    ("arac_id" not in c) and (self.now_tick - int(c.get("gelis_tick", 0)) >= SLA_THRESHOLD_MIN)
                    for c in calls
                )
                critical = any(c["oncelik"] == 5 and "arac_id" not in c for c in calls)
                pt = place_marker(pt, 12 if has_sla_breach or is_selected or critical else 9)
                if critical:
                    painter.setPen(QPen(QColor("#E11D48"), 2.4))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(pt, 10.5, 10.5)
                if has_sla_breach:
                    self._sla_points.append(pt)

                if is_selected:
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

            painter.end()
            painter = screen_painter
            self._cluster_key = cluster_key
            self._call_occupied = occupied
        occupied = {k: list(items) for k, items in self._call_occupied.items()}
        painter.drawPixmap(0, 0, self._call_layer)
        if self._sla_points:
            pulse = 0.5 + 0.5 * math.sin(self.tick_phase * 2.0 * math.pi)
            sla_r = 12.0 + 2.6 * pulse
            sla_col = QColor("#E11D48" if self.theme == "light" else "#FB7185")
            sla_col.setAlpha(int(175 - 55 * pulse))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(sla_col, 1.45))
            for pt in self._sla_points:
                painter.drawEllipse(pt, sla_r, sla_r)

        # 9. 30 FPS Akıcı Süzülen Ekipler
        veh_font = QFont("Segoe UI", 7, QFont.Weight.Bold)
        stationary_slots: dict[int, int] = {}

        for vehicle in (self.vehicles if self.act_vehicles.isChecked() else ()):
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

            pt = place_marker(pt, 11 if vid == self.selected_vehicle_id else 8)
            self._last_rendered_pos[vid] = pt
            v_color = QColor(state_palette.get(durum, "#16A34A"))
            is_selected = vid == self.selected_vehicle_id

            if is_selected:
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(colors["text"]), 2.0))
                painter.drawEllipse(pt, 10.2, 10.2)

            painter.save()
            painter.translate(pt)
            painter.scale(1.18, 1.18)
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
            if is_selected or (durum != MUSAIT and (not dense or self.zoom >= 2.5)):
                painter.setFont(veh_font)
                width = painter.fontMetrics().horizontalAdvance(code) + 10
                height = painter.fontMetrics().height() + 4
                places = [(9, -height / 2), (-width - 9, -height / 2),
                          (-width / 2, -height - 9), (-width / 2, 9)]
                for dx, dy in places:
                    tag_rect = QRectF(pt.x() + dx, pt.y() + dy, width, height)
                    if not self.rect().contains(tag_rect.toAlignedRect()):
                        continue
                    if not overlaps(tag_rect):
                        break
                else:
                    if not is_selected:
                        continue
                    tag_rect = QRectF(pt.x() + 9, pt.y() - height / 2, width, height)
                reserve(tag_rect.adjusted(-2, -2, 2, 2))
                tag_bg = QColor(colors["label_bg"])
                tag_bg.setAlpha(232)
                painter.setPen(QPen(v_color, 1.0))
                painter.setBrush(QBrush(tag_bg))
                painter.drawRoundedRect(tag_rect, 3.5, 3.5)
                painter.setPen(QColor(colors["text"]))
                painter.drawText(tag_rect, Qt.AlignmentFlag.AlignCenter, code)

        if self.show_graph and self.comparison_graph and 0 <= self.hover_node < n:
            self._draw_outgoing(painter, to_screen)
        # 10. Alt Bilgi Çubuğu ve Ölçek
        if self.act_compare.isChecked():
            self._draw_comparison_key(painter, comparison_code)
        self._draw_bottom_bar_and_scale(painter, eff_scale)
        self._draw_suggestion(painter, to_screen)

    def _road_at(self, pos):
        """Görünür çizgilere uzaklığı ekran pikseli cinsinden sınırla."""
        scale, ox, oy = self._base_transform_params()
        x, y = (pos.x() - ox) / scale, (pos.y() - oy) / scale
        radius = 8 / scale
        size = self.road_cell_size
        best, dist = None, radius * radius
        local = self.zoom >= 1.35 or self.force_all_streets or self.show_graph
        for i in range(math.floor((x - radius) / size), math.floor((x + radius) / size) + 1):
            for j in range(math.floor((y - radius) / size), math.floor((y + radius) / size) + 1):
                for segment in self.road_cells.get((i, j), ()):
                    u, v, tier, _ = segment
                    if (tier == "residential" and not local
                            and not (self.show_traffic_layer and (u, v) in self.modified_segments)):
                        continue
                    a, b = self.world_pts[u], self.world_pts[v]
                    dx, dy = b.x() - a.x(), b.y() - a.y()
                    length2 = dx * dx + dy * dy
                    if not length2:
                        continue
                    ax, ay = x - a.x(), y - a.y()
                    t = min(1, max(0, (ax * dx + ay * dy) / length2))
                    d = (ax - t * dx) ** 2 + (ay - t * dy) ** 2
                    if d < dist:
                        best, dist = segment, d
        return best

    def leaveEvent(self, event):
        self.hover_road = None
        self.hover_node = -1
        self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event):
        super().wheelEvent(event)
        if self.interaction_mode != "call":
            self.hover_road = self._road_at(event.position())
            self.update()

    def mousePressEvent(self, event):
        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self.act_follow.setChecked(False)
            self._left_press = None
            self._last_drag_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif event.button() == Qt.MouseButton.LeftButton and self._last_drag_pos is None:
            self._left_press = event.position()

    def _pan_to(self, pos):
        delta = pos - self._last_drag_pos
        self._last_drag_pos = pos
        old_pan = QPointF(self.pan_offset)
        self.pan_offset += delta
        self._clamp_camera()
        if self.pan_offset != old_pan:
            self.update()
            self._schedule_cache_refresh(75)

    def mouseMoveEvent(self, event):
        if self._left_press is not None:
            if (event.position() - self._left_press).manhattanLength() < QApplication.startDragDistance():
                return
            self.act_follow.setChecked(False)
            self._last_drag_pos = self._left_press
            self._left_press = None
            self.hover_node = -1
            self.hover_road = None
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        if self._last_drag_pos is not None:
            self._pan_to(event.position())
        else:
            if self.interaction_mode != "call":
                road = self._road_at(event.position())
                if road != self.hover_road:
                    self.hover_road = road
                    self.update()
                return
            nearest = self._find_nearest_node(event.position())
            if nearest != self.hover_node:
                self.hover_node = nearest
                self.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._left_press is not None:
            origin = self._left_press
            self._left_press = None
            if (event.position() - origin).manhattanLength() < QApplication.startDragDistance():
                if self.interaction_mode != "call":
                    self.hover_road = self._road_at(origin)
                    self.road_selected.emit(*(self.hover_road[:2] if self.hover_road else (-1, -1)))
                    self.update()
                    return
                best_id = self._find_nearest_node(origin)
                if best_id != -1:
                    self.node_selected.emit(best_id)
                    self.update()
                return
            self._last_drag_pos = origin
        if self._last_drag_pos is not None and not event.buttons():
            self._pan_to(event.position())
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
