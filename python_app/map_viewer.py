import gzip
import json
import math
import os
import sys
from collections import deque
from PyQt6.QtCore import Qt, QPointF, QLineF, QRectF, QTimer
from PyQt6.QtGui import (
    QColor,
    QPainter,
    QPen,
    QBrush,
    QPolygonF,
    QRadialGradient,
    QFont,
    QPixmap,
)
from PyQt6.QtWidgets import QApplication, QMainWindow, QWidget


def load_map_json(path: str) -> dict:
    if path.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            return json.load(f)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class MapWidget(QWidget):
    GRID_N = 120        # O(1) kavşak yakalama ızgarası
    TILE_N = 16         # Görünür alan kırpma (Viewport Culling) karosu
    CACHE_MARGIN = 160  # Sürükleme anında kenar boşluğu oluşmaması için taşma tamponu (px)
    MIN_ZOOM = 1.0      # Haritanın ekrandan küçülüp dış boşluk göstermesini engeller
    MAX_ZOOM = 22.0

    def __init__(self, json_path: str, map_data: dict | None = None):
        super().__init__()
        self.setMinimumSize(640, 520)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

        self.json_path = json_path
        self.map_theme = "dark"
        data = map_data if map_data is not None else load_map_json(json_path)

        self.meta = data.get("meta", {})
        self.nodes = data["nodes"]
        self.edges = data["edges"]
        self.raw_polygons = data.get("polygons", [])

        self.active_calls = []  # [(node_id, addr_str), ...]
        self.hover_node = -1
        self.force_all_streets = False
        self._close_btn_rect = QRectF()
        self._hover_close_btn = False

        lats = [n["lat"] for n in self.nodes]
        lons = [n["lon"] for n in self.nodes]
        self.min_lat, self.max_lat = min(lats), max(lats)
        self.min_lon, self.max_lon = min(lons), max(lons)
        self.cos_lat = math.cos(math.radians((self.min_lat + self.max_lat) / 2.0))

        geo_w = max((self.max_lon - self.min_lon) * self.cos_lat, 1e-9)
        geo_h = max(self.max_lat - self.min_lat, 1e-9)
        self.world_scale = 1000.0 / max(geo_w, geo_h)
        self.world_w = geo_w * self.world_scale
        self.world_h = geo_h * self.world_scale
        self.world_units_per_meter = self.world_scale / 111132.0

        # Sınır kesimindeki pürüzleri gizlemek için %0.5 iç güvenli harita sınırı
        self.bound_min_x = self.world_w * 0.005
        self.bound_max_x = self.world_w * 0.995
        self.bound_min_y = self.world_h * 0.005
        self.bound_max_y = self.world_h * 0.995
        self.usable_w = self.bound_max_x - self.bound_min_x
        self.usable_h = self.bound_max_y - self.bound_min_y

        self.world_pts = [self._geo_to_world(n["lat"], n["lon"]) for n in self.nodes]

        self.zoom = 1.0
        self.show_graph = False
        self.pan_offset = QPointF(0.0, 0.0)
        self._last_drag_pos = None

        # HiDPI QPixmap katman önbelleği
        self._cache_pixmap = None
        self._cache_dirty = True
        self._cache_scale = 1.0
        self._cache_ox = 0.0
        self._cache_oy = 0.0
        self._cache_cw = 0
        self._cache_ch = 0

        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.timeout.connect(self._refresh_vector_cache)

        self._build_spatial_node_grid()
        self._resolve_missing_node_streets()
        self._build_geometry_cache()

    def _geo_to_world(self, lat: float, lon: float) -> QPointF:
        wx = (lon - self.min_lon) * self.cos_lat * self.world_scale
        wy = (self.max_lat - lat) * self.world_scale
        return QPointF(wx, wy)

    def _build_spatial_node_grid(self):
        gn = self.GRID_N
        self.node_grid = [[[] for _ in range(gn)] for _ in range(gn)]
        for idx, wp in enumerate(self.world_pts):
            gx = min(gn - 1, max(0, int(wp.x() / self.world_w * gn)))
            gy = min(gn - 1, max(0, int(wp.y() / self.world_h * gn)))
            self.node_grid[gx][gy].append(idx)

    def _resolve_missing_node_streets(self):
        n_count = len(self.nodes)
        adj = [[] for _ in range(n_count)]
        node_street = [n.get("street", "") for n in self.nodes]
        named_edges = 0

        for e in self.edges:
            u, v = e["u"], e["v"]
            name = e.get("name", "").strip()
            adj[u].append(v)
            adj[v].append(u)
            if name:
                named_edges += 1
                if not node_street[u]:
                    node_street[u] = name
                if not node_street[v]:
                    node_street[v] = name

        self.named_edge_count = named_edges

        if named_edges > 0:
            depth = [-1] * n_count
            q = deque()
            for i in range(n_count):
                if node_street[i]:
                    depth[i] = 0
                    q.append(i)

            while q:
                curr = q.popleft()
                if depth[curr] >= 3:
                    continue
                base = node_street[curr]
                near_label = base if base.endswith("yakını") else f"{base} yakını"
                for nxt in adj[curr]:
                    if depth[nxt] == -1:
                        depth[nxt] = depth[curr] + 1
                        node_street[nxt] = near_label
                        q.append(nxt)

        for i, n in enumerate(self.nodes):
            n["resolved_street"] = node_street[i]

    def _build_geometry_cache(self):
        self.poly_layers = {"campus": [], "park": [], "water": []}
        self.landmark_labels = []
        seen_landmarks = set()

        for p in self.raw_polygons:
            kind = p.get("kind", "")
            if kind not in self.poly_layers:
                continue
            pts = [self._geo_to_world(c[0], c[1]) for c in p["coords"]]
            qpoly = QPolygonF(pts)
            bbox = qpoly.boundingRect()
            self.poly_layers[kind].append((bbox, qpoly))

            pname = p.get("name", "").strip()
            if pname and pname not in seen_landmarks and kind in ("park", "campus"):
                span = math.hypot(bbox.width(), bbox.height())
                if span >= 28.0:
                    seen_landmarks.add(pname)
                    self.landmark_labels.append((bbox.center(), pname, kind, span))

        self.landmark_labels.sort(key=lambda x: -x[3])

        tier_rank = {"residential": 0, "tertiary": 1, "secondary": 2, "primary": 3, "trunk": 4}
        unique_segments = {}

        for e in self.edges:
            u, v = e["u"], e["v"]
            key = (u, v) if u < v else (v, u)
            tier = e.get("highway", "residential")
            if tier not in tier_rank:
                tier = "residential"
            name = e.get("name", "").strip()
            prev_seg = unique_segments.get(key)
            if prev_seg is None:
                unique_segments[key] = (tier, name)
            else:
                old_tier, old_name = prev_seg
                best_tier = tier if tier_rank[tier] > tier_rank[old_tier] else old_tier
                unique_segments[key] = (best_tier, name or old_name)

        self.global_roads = {"secondary": [], "primary": [], "trunk": []}
        tn = self.TILE_N
        self.res_tiles = [[[] for _ in range(tn)] for _ in range(tn)]
        self.tert_tiles = [[[] for _ in range(tn)] for _ in range(tn)]
        best_segment_per_street = {}

        # Çizilen parçaları uç noktalarıyla birlikte konuma göre dizinle.
        self.road_cells = {}
        self.road_cell_size = max(self.world_w, self.world_h) / 128
        for (u, v), (tier, name) in unique_segments.items():
            p1, p2 = self.world_pts[u], self.world_pts[v]
            line = QLineF(p1, p2)
            size = self.road_cell_size
            x0, x1 = sorted((int(p1.x() // size), int(p2.x() // size)))
            y0, y1 = sorted((int(p1.y() // size), int(p2.y() // size)))
            segment = (u, v, tier, name)
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    self.road_cells.setdefault((x, y), []).append(segment)

            if tier in ("residential", "tertiary"):
                mx = (p1.x() + p2.x()) * 0.5
                my = (p1.y() + p2.y()) * 0.5
                tx = min(tn - 1, max(0, int(mx / self.world_w * tn)))
                ty = min(tn - 1, max(0, int(my / self.world_h * tn)))
                if tier == "residential":
                    self.res_tiles[tx][ty].append(line)
                else:
                    self.tert_tiles[tx][ty].append(line)
            else:
                self.global_roads[tier].append(line)

            if name:
                seg_len = line.length()
                rank = tier_rank[tier]
                prev = best_segment_per_street.get(name)
                if prev is None or (rank, seg_len) > (prev[0], prev[1]):
                    best_segment_per_street[name] = (rank, seg_len, p1, p2, tier)

        self.street_labels = sorted(
            [
                (p1, p2, name, tier, rank, seg_len)
                for name, (rank, seg_len, p1, p2, tier) in best_segment_per_street.items()
            ],
            key=lambda x: (-x[4], -x[5]),
        )

        default_names = {
            "HASTANE": "Hastane Birimi",
            "ITFAIYE": "İtfaiye İstasyonu",
            "POLIS": "Emniyet Birimi",
        }
        self.centers = []
        for n in self.nodes:
            if n.get("tip") in default_names:
                label = n.get("name") or n.get("resolved_street") or default_names[n["tip"]]
                self.centers.append((n, label))

    def _compute_base_scale(self) -> tuple[float, float, float]:
        avail_w = max(float(self.width()), 10.0)
        avail_h = max(float(self.height()), 10.0)
        base_scale = max(avail_w / self.usable_w, avail_h / self.usable_h)
        return avail_w, avail_h, base_scale

    def _clamp_camera(self):
        """Yakın planda uç kavşaklar için ekran kenarlarında pay bırakır."""
        self.zoom = max(self.MIN_ZOOM, min(self.zoom, self.MAX_ZOOM))
        avail_w, avail_h, base_scale = self._compute_base_scale()
        eff_scale = base_scale * self.zoom

        base_ox = (avail_w - self.world_w * base_scale) / 2.0
        base_oy = (avail_h - self.world_h * base_scale) / 2.0

        if self.zoom > self.MIN_ZOOM:
            # En alttaki kavşaklar bilgi çubuğunun üstüne taşınabilsin.
            min_ox, max_ox = avail_w - self.world_w * eff_scale - 20, 20
            min_oy, max_oy = avail_h - self.world_h * eff_scale - 64, 76
        else:
            min_ox = avail_w - self.bound_max_x * eff_scale
            max_ox = -self.bound_min_x * eff_scale
            min_oy = avail_h - self.bound_max_y * eff_scale
            max_oy = -self.bound_min_y * eff_scale

        clamped_px = min(max_ox - base_ox, max(min_ox - base_ox, self.pan_offset.x()))
        clamped_py = min(max_oy - base_oy, max(min_oy - base_oy, self.pan_offset.y()))
        self.pan_offset = QPointF(clamped_px, clamped_py)

    def _base_transform_params(self):
        self._clamp_camera()
        avail_w, avail_h, base_scale = self._compute_base_scale()
        eff_scale = base_scale * self.zoom
        ox = (avail_w - self.world_w * base_scale) / 2.0 + self.pan_offset.x()
        oy = (avail_h - self.world_h * base_scale) / 2.0 + self.pan_offset.y()
        return eff_scale, ox, oy

    def world_to_screen(self, wp: QPointF) -> QPointF:
        s, ox, oy = self._base_transform_params()
        return QPointF(ox + wp.x() * s, oy + wp.y() * s)

    def screen_to_world(self, sp: QPointF) -> QPointF:
        s, ox, oy = self._base_transform_params()
        return QPointF((sp.x() - ox) / s, (sp.y() - oy) / s)

    def _find_nearest_node(self, screen_pos: QPointF) -> int:
        eff_scale, _, _ = self._base_transform_params()
        wp = self.screen_to_world(screen_pos)
        if not (0.0 <= wp.x() <= self.world_w and 0.0 <= wp.y() <= self.world_h):
            return -1

        gn = self.GRID_N
        cx = min(gn - 1, max(0, int(wp.x() / self.world_w * gn)))
        cy = min(gn - 1, max(0, int(wp.y() / self.world_h * gn)))

        max_world_dist_sq = (42.0 / max(eff_scale, 1e-6)) ** 2
        best_id = -1
        best_dist = max_world_dist_sq

        for radius in (1, 3):
            for gx in range(max(0, cx - radius), min(gn, cx + radius + 1)):
                for gy in range(max(0, cy - radius), min(gn, cy + radius + 1)):
                    for idx in self.node_grid[gx][gy]:
                        pt = self.world_pts[idx]
                        d = (pt.x() - wp.x()) ** 2 + (pt.y() - wp.y()) ** 2
                        if d < best_dist:
                            best_dist = d
                            best_id = idx
            if best_id != -1:
                return best_id
        return -1

    def _visible_tile_range(self, margin_px: float = 0.0):
        tn = self.TILE_N
        tl = self.screen_to_world(QPointF(-margin_px, -margin_px))
        br = self.screen_to_world(QPointF(self.width() + margin_px, self.height() + margin_px))
        tx1 = max(0, int(tl.x() / self.world_w * tn) - 1)
        ty1 = max(0, int(tl.y() / self.world_h * tn) - 1)
        tx2 = min(tn - 1, int(br.x() / self.world_w * tn) + 1)
        ty2 = min(tn - 1, int(br.y() / self.world_h * tn) + 1)
        return tx1, tx2, ty1, ty2, QRectF(tl, br).normalized()

    def _schedule_cache_refresh(self, delay_ms: int = 75):
        self._render_timer.start(delay_ms)

    def _refresh_vector_cache(self):
        self._cache_dirty = True
        self.update()

    def resizeEvent(self, event):
        self._clamp_camera()
        self._cache_dirty = True
        super().resizeEvent(event)

    MAP_PALETTES = {
        "dark": {
            "bg": "#0d1117",
            "campus_fill": "#151c28",
            "campus_border": "#243044",
            "park_fill": "#0e241d",
            "park_border": "#173d31",
            "water_fill": "#0d283d",
            "water_border": "#1a4f78",
            "res_rgb": (46, 61, 84),
            "tertiary": "#364a66",
            "secondary": "#4e6b94",
            "primary_casing": "#070a0f",
            "primary_core": "#7399cc",
            "trunk_casing": "#05070b",
            "trunk_core": "#a6cbfa",
            "label_halo": (5, 8, 15, 238),
            "park_text": "#34d399",
            "campus_text": "#93c5fd",
            "street_trunk": "#f1f5f9",
            "street_major": "#cbd5e1",
            "street_minor": "#94a3b8",
        },
        "light": {
            "bg": "#F3F1F7",
            "campus_fill": "#E8E2F2",
            "campus_border": "#D1C6E3",
            "park_fill": "#DCF0E4",
            "park_border": "#B7DEC7",
            "water_fill": "#D2E9FA",
            "water_border": "#96C5EC",
            "res_rgb": (175, 167, 191),
            "tertiary": "#BFB6D0",
            "secondary": "#A194B8",
            "primary_casing": "#8E7FAD",
            "primary_core": "#FAF8FD",
            "trunk_casing": "#76649B",
            "trunk_core": "#EDE7F8",
            "label_halo": (255, 255, 255, 238),
            "park_text": "#166534",
            "campus_text": "#553C9A",
            "street_trunk": "#2D1F3D",
            "street_major": "#463659",
            "street_minor": "#695A7B",
        },
    }

    def zoom_by(self, factor: float, anchor: QPointF | None = None):
        center = anchor if anchor is not None else QPointF(self.width() * 0.5, self.height() * 0.5)
        before = self.screen_to_world(center)
        new_zoom = max(self.MIN_ZOOM, min(self.zoom * factor, self.MAX_ZOOM))
        if abs(new_zoom - self.zoom) < 1e-6:
            return
        self.zoom = new_zoom
        avail_w, avail_h, base_scale = self._compute_base_scale()
        eff_scale = base_scale * self.zoom
        base_ox = (avail_w - self.world_w * base_scale) / 2.0
        base_oy = (avail_h - self.world_h * base_scale) / 2.0
        desired_ox = center.x() - before.x() * eff_scale
        desired_oy = center.y() - before.y() * eff_scale
        self.pan_offset = QPointF(desired_ox - base_ox, desired_oy - base_oy)
        self._clamp_camera()
        self.update()
        self._schedule_cache_refresh(80)

    def reset_camera(self):
        self.zoom = 1.0
        self.pan_offset = QPointF(0.0, 0.0)
        self._clamp_camera()
        self._refresh_vector_cache()

    def focus_world_point(self, wp: QPointF, min_zoom: float = 2.4):
        target_zoom = max(self.zoom, min(self.MAX_ZOOM, min_zoom))
        self.zoom = target_zoom
        avail_w, avail_h, base_scale = self._compute_base_scale()
        eff_scale = base_scale * self.zoom
        base_ox = (avail_w - self.world_w * base_scale) / 2.0
        base_oy = (avail_h - self.world_h * base_scale) / 2.0
        desired_ox = avail_w * 0.5 - wp.x() * eff_scale
        desired_oy = avail_h * 0.5 - wp.y() * eff_scale
        self.pan_offset = QPointF(desired_ox - base_ox, desired_oy - base_oy)
        self._clamp_camera()
        self._refresh_vector_cache()

    def _render_base_map_to_cache(self):
        pal = self.MAP_PALETTES.get(self.map_theme, self.MAP_PALETTES["dark"])
        m = self.CACHE_MARGIN
        cw = max(1, self.width() + 2 * m)
        ch = max(1, self.height() + 2 * m)
        dpr = self.devicePixelRatioF()
        pw = max(1, int(cw * dpr))
        ph = max(1, int(ch * dpr))

        pm = QPixmap(pw, ph)
        pm.setDevicePixelRatio(dpr)

        painter = QPainter(pm)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        painter.fillRect(0, 0, cw, ch, QColor(pal["bg"]))

        eff_scale, ox, oy = self._base_transform_params()
        tx1, tx2, ty1, ty2, view_world_rect = self._visible_tile_range(margin_px=m)

        painter.save()
        painter.translate(ox + m, oy + m)
        painter.scale(eff_scale, eff_scale)

        poly_styles = [
            ("campus", QColor(pal["campus_fill"]), QColor(pal["campus_border"]), 0.8),
            ("park", QColor(pal["park_fill"]), QColor(pal["park_border"]), 0.8),
            ("water", QColor(pal["water_fill"]), QColor(pal["water_border"]), 1.0),
        ]
        for kind, fill_col, border_col, width_px in poly_styles:
            layers = self.poly_layers[kind]
            if not layers:
                continue
            pen = QPen(border_col, width_px)
            pen.setCosmetic(True)
            painter.setPen(pen)
            painter.setBrush(QBrush(fill_col))
            for bbox, qpoly in layers:
                if view_world_rect.intersects(bbox):
                    painter.drawPolygon(qpoly)

        z_factor = min(math.sqrt(self.zoom), 2.5)

        if self.zoom >= 1.35 or self.force_all_streets:
            alpha = 205 if self.zoom >= 1.9 or self.force_all_streets else int(105 + (self.zoom - 1.35) * 180)
            rr, rg, rb = pal["res_rgb"]
            res_pen = QPen(QColor(rr, rg, rb, min(alpha, 220)), max(0.8, 0.85 * z_factor))
            res_pen.setCosmetic(True)
            res_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(res_pen)
            for tx in range(tx1, tx2 + 1):
                for ty in range(ty1, ty2 + 1):
                    t_lines = self.res_tiles[tx][ty]
                    if t_lines:
                        painter.drawLines(t_lines)

        tert_pen = QPen(QColor(pal["tertiary"]), 1.25 * z_factor)
        tert_pen.setCosmetic(True)
        tert_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
        painter.setPen(tert_pen)
        for tx in range(tx1, tx2 + 1):
            for ty in range(ty1, ty2 + 1):
                t_lines = self.tert_tiles[tx][ty]
                if t_lines:
                    painter.drawLines(t_lines)

        if self.global_roads["secondary"]:
            sec_pen = QPen(QColor(pal["secondary"]), 1.85 * z_factor)
            sec_pen.setCosmetic(True)
            sec_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(sec_pen)
            painter.drawLines(self.global_roads["secondary"])

        major_styles = [
            ("primary", pal["primary_casing"], 4.2, pal["primary_core"], 2.5),
            ("trunk", pal["trunk_casing"], 5.5, pal["trunk_core"], 3.3),
        ]
        for tier, casing_hex, casing_w, core_hex, core_w in major_styles:
            lines = self.global_roads[tier]
            if not lines:
                continue
            c_pen = QPen(QColor(casing_hex), casing_w * z_factor)
            c_pen.setCosmetic(True)
            c_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(c_pen)
            painter.drawLines(lines)

            i_pen = QPen(QColor(core_hex), core_w * z_factor)
            i_pen.setCosmetic(True)
            i_pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            painter.setPen(i_pen)
            painter.drawLines(lines)

        painter.restore()

        placed_centers = []
        min_dist_sq = 110.0 ** 2
        label_count = 0
        halo_col = QColor(*pal["label_halo"])

        if not self.show_graph and self.zoom >= 1.0:
            l_font = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
            l_font.setItalic(True)
            painter.setFont(l_font)
            fm_l = painter.fontMetrics()
            for wp, lname, lkind, span in self.landmark_labels:
                if span < 55.0 and self.zoom < 1.6:
                    continue
                sp = QPointF(ox + m + wp.x() * eff_scale, oy + m + wp.y() * eff_scale)
                if not (40 <= sp.x() <= cw - 40 and 40 <= sp.y() <= ch - 40):
                    continue
                if any((sp.x() - px) ** 2 + (sp.y() - py) ** 2 < min_dist_sq for px, py in placed_centers):
                    continue
                placed_centers.append((sp.x(), sp.y()))
                tw = fm_l.horizontalAdvance(lname)
                painter.setPen(halo_col)
                for dx, dy in ((-1.0, 0.0), (1.0, 0.0), (0.0, -1.0), (0.0, 1.0)):
                    painter.drawText(QPointF(sp.x() - tw / 2 + dx, sp.y() + dy), lname)
                painter.setPen(QColor(pal["park_text"]) if lkind == "park" else QColor(pal["campus_text"]))
                painter.drawText(QPointF(sp.x() - tw / 2, sp.y()), lname)

        font_major = QFont("Segoe UI", 9, QFont.Weight.Bold)
        font_minor = QFont("Segoe UI", 8, QFont.Weight.DemiBold)

        for p1_w, p2_w, name, tier, rank, _ in self.street_labels:
            if self.show_graph or label_count >= 24:
                break
            if tier == "secondary" and self.zoom < 1.25:
                continue
            if tier == "tertiary" and self.zoom < 1.95:
                continue
            if tier == "residential" and self.zoom < 3.1:
                continue

            s1 = QPointF(ox + m + p1_w.x() * eff_scale, oy + m + p1_w.y() * eff_scale)
            s2 = QPointF(ox + m + p2_w.x() * eff_scale, oy + m + p2_w.y() * eff_scale)
            mx = (s1.x() + s2.x()) * 0.5
            my = (s1.y() + s2.y()) * 0.5

            if not (40 <= mx <= cw - 40 and 35 <= my <= ch - 35):
                continue
            if any((mx - px) ** 2 + (my - py) ** 2 < min_dist_sq for px, py in placed_centers):
                continue
            placed_centers.append((mx, my))
            label_count += 1

            angle = math.degrees(math.atan2(s2.y() - s1.y(), s2.x() - s1.x()))
            if angle > 90:
                angle -= 180
            elif angle < -90:
                angle += 180

            painter.setFont(font_major if rank >= 3 else font_minor)
            tw = painter.fontMetrics().horizontalAdvance(name)

            painter.save()
            painter.translate(mx, my)
            painter.rotate(angle)
            painter.setPen(halo_col)
            for dx, dy in ((-1.1, -4.0), (1.1, -4.0), (0.0, -5.1), (0.0, -2.9)):
                painter.drawText(QPointF(-tw / 2 + dx, dy), name)
            col = pal["street_trunk"] if rank == 4 else (pal["street_major"] if rank >= 2 else pal["street_minor"])
            painter.setPen(QColor(col))
            painter.drawText(QPointF(-tw / 2, -4.0), name)
            painter.restore()

        if self.show_graph:
            # Önbellekte tüm kenarlar, düğümler yakınlaştıkça belirginleşir.
            if not hasattr(self, "_graph_lines"):
                self._graph_lines = [QLineF(self.world_pts[e["u"]], self.world_pts[e["v"]])
                                     for e in self.edges]
                self._graph_points = QPolygonF(self.world_pts)
            painter.fillRect(0, 0, cw, ch, QColor(pal["bg"]))
            painter.translate(ox + m, oy + m)
            painter.scale(eff_scale, eff_scale)
            dark = self.map_theme == "dark"
            links = QPen(QColor("#53657F" if dark else "#B1BDCF"), 1.0)
            links.setCosmetic(True)
            painter.setPen(links)
            painter.drawLines(self._graph_lines)
            nodes = QPen(QColor("#7DD3FC" if dark else "#155E86"), min(5.5, 0.9 * self.zoom))
            nodes.setCosmetic(True)
            nodes.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(nodes)
            painter.drawPoints(self._graph_points)
        painter.end()

        self._cache_pixmap = pm
        self._cache_scale = eff_scale
        self._cache_ox = ox
        self._cache_oy = oy
        self._cache_cw = cw
        self._cache_ch = ch
        self._cache_dirty = False

    def _draw_pill_tag(self, painter: QPainter, anchor: QPointF, text: str, border_col: QColor, bg_alpha: int = 225):
        font = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = painter.fontMetrics()
        tw = fm.horizontalAdvance(text)
        th = fm.height()

        rect = QRectF(anchor.x() + 10, anchor.y() - th / 2 - 3, tw + 14, th + 6)
        if rect.right() > self.width() - 10:
            rect.moveLeft(anchor.x() - rect.width() - 10)

        painter.setPen(QPen(border_col, 1.2))
        painter.setBrush(QBrush(QColor(13, 17, 23, bg_alpha)))
        painter.drawRoundedRect(rect, 5.0, 5.0)
        painter.setPen(QColor("#f1f5f9"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)

    def paintEvent(self, event):
        if self._cache_pixmap is None or self._cache_dirty:
            self._render_base_map_to_cache()

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        eff_scale, ox, oy = self._base_transform_params()
        m = self.CACHE_MARGIN
        ratio = eff_scale / self._cache_scale

        if abs(ratio - 1.0) < 1e-6 and abs(ox - self._cache_ox) < 0.5 and abs(oy - self._cache_oy) < 0.5:
            painter.drawPixmap(-m, -m, self._cache_pixmap)
        else:
            painter.fillRect(self.rect(), QColor("#0d1117"))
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

        if self.hover_node != -1:
            hp = self.world_to_screen(self.world_pts[self.hover_node])
            painter.setPen(QPen(QColor("#38bdf8"), 1.5, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(hp, 11.0, 11.0)

        center_colors = {
            "HASTANE": QColor("#10b981"),
            "ITFAIYE": QColor("#f97316"),
            "POLIS": QColor("#3b82f6"),
        }
        for n, label in self.centers:
            sp = self.world_to_screen(self.world_pts[n["id"]])
            if not (-20 <= sp.x() <= self.width() + 20 and -20 <= sp.y() <= self.height() + 20):
                continue
            base_col = center_colors[n["tip"]]

            grad = QRadialGradient(sp, 15.0)
            glow_col = QColor(base_col)
            glow_col.setAlpha(115)
            grad.setColorAt(0.0, glow_col)
            glow_col.setAlpha(0)
            grad.setColorAt(1.0, glow_col)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawEllipse(sp, 15.0, 15.0)

            painter.setPen(QPen(QColor("#0f172a"), 1.8))
            painter.setBrush(QBrush(base_col))
            painter.drawEllipse(sp, 6.0, 6.0)

            if getattr(self, "show_station_labels", False) or self.zoom >= 1.65 or n["id"] == self.hover_node or len(self.centers) <= 8:
                self._draw_pill_tag(painter, sp, label, base_col, bg_alpha=210)

        for idx, (node_id, addr_text) in enumerate(self.active_calls, start=1):
            sp = self.world_to_screen(self.world_pts[node_id])
            grad = QRadialGradient(sp, 17.0)
            grad.setColorAt(0.0, QColor(255, 23, 68, 160))
            grad.setColorAt(1.0, QColor(255, 23, 68, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawEllipse(sp, 17.0, 17.0)

            painter.setPen(QPen(QColor("#ffffff"), 1.5))
            painter.setBrush(QBrush(QColor("#ff1744")))
            painter.drawEllipse(sp, 5.5, 5.5)

            self._draw_pill_tag(painter, sp, f"#{idx} • {addr_text}", QColor("#ff1744"))

        if not getattr(self, "embedded", False):
            self._draw_top_left_hud(painter)
            self._draw_top_right_controls(painter)
            self._draw_bottom_hud(painter)
        self._draw_scale_bar(painter, eff_scale)

    def _draw_top_left_hud(self, painter: QPainter):
        rect = QRectF(16, 16, 300, 76)
        painter.setPen(QPen(QColor("#1e293b"), 1.2))
        painter.setBrush(QBrush(QColor(13, 17, 23, 215)))
        painter.drawRoundedRect(rect, 8.0, 8.0)

        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
        painter.setPen(QColor("#38bdf8"))
        painter.drawText(QPointF(28, 36), "911 ANKARA MERKEZ KOMUTA AĞI")

        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        painter.setPen(QColor("#cbd5e1"))
        painter.drawText(QPointF(28, 56), f"Graf: {len(self.nodes):,} Düğüm  •  {len(self.edges):,} Yönlü Kenar")
        painter.setPen(QColor("#94a3b8"))
        painter.drawText(
            QPointF(28, 74),
            f"Merkez: {len(self.centers)} Birim  •  Aktif İhbar: {len(self.active_calls)}  •  Zoom: {self.zoom:.1f}x",
        )

    def _draw_top_right_controls(self, painter: QPainter):
        hints = "Sol Tık: İhbar  |  Sağ Tık: Kaydır  |  S: Sokaklar  |  C: Temizle  |  R: Sıfırla  |  F11: Pencere"
        font = QFont("Segoe UI", 8, QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = painter.fontMetrics()

        close_w = 74.0
        hints_w = fm.horizontalAdvance(hints) + 24.0
        top_y = 16.0
        h = 30.0

        self._close_btn_rect = QRectF(self.width() - close_w - 16.0, top_y, close_w, h)
        hints_rect = QRectF(self._close_btn_rect.left() - hints_w - 8.0, top_y, hints_w, h)

        painter.setPen(QPen(QColor("#1e293b"), 1.2))
        painter.setBrush(QBrush(QColor(13, 17, 23, 210)))
        painter.drawRoundedRect(hints_rect, 6.0, 6.0)
        painter.setPen(QColor("#cbd5e1"))
        painter.drawText(hints_rect, Qt.AlignmentFlag.AlignCenter, hints)

        btn_bg = QColor(220, 38, 38, 235) if self._hover_close_btn else QColor(127, 29, 29, 210)
        painter.setPen(QPen(QColor("#ef4444"), 1.2))
        painter.setBrush(QBrush(btn_bg))
        painter.drawRoundedRect(self._close_btn_rect, 6.0, 6.0)
        painter.setPen(QColor("#ffffff"))
        painter.drawText(self._close_btn_rect, Qt.AlignmentFlag.AlignCenter, "✕ Kapat")

    def _draw_bottom_hud(self, painter: QPainter):
        if self.hover_node != -1:
            n = self.nodes[self.hover_node]
            street = n.get("resolved_street") or f"Kavşak #{n['id']}"
            tip_badge = f" [{n['tip']}]" if n.get("tip") in ("HASTANE", "ITFAIYE", "POLIS") else ""
            msg = f"📍 {street}{tip_badge}   |   Kavşak ID: {n['id']}   |   {n['lat']:.5f}, {n['lon']:.5f}"
        else:
            msg = "Harita üzerinde bir kavşağa yaklaşın..."

        font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
        painter.setFont(font)
        w = painter.fontMetrics().horizontalAdvance(msg) + 28
        rect = QRectF(16, self.height() - 44, w, 28)

        painter.setPen(QPen(QColor("#334155"), 1.2))
        painter.setBrush(QBrush(QColor(13, 17, 23, 220)))
        painter.drawRoundedRect(rect, 6.0, 6.0)
        painter.setPen(QColor("#f8fafc"))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, msg)

    def _draw_scale_bar(self, painter: QPainter, eff_scale: float):
        px_per_meter = eff_scale * self.world_units_per_meter
        if px_per_meter <= 0:
            return

        chosen_m = 1000
        for step_m in (50, 100, 200, 500, 1000, 2000, 5000):
            if 65 <= step_m * px_per_meter <= 170:
                chosen_m = step_m
                break

        bar_px = chosen_m * px_per_meter
        label = f"{chosen_m // 1000} km" if chosen_m >= 1000 else f"{chosen_m} m"

        box_w = bar_px + 28
        rect = QRectF(self.width() - box_w - 16, self.height() - 48, box_w, 32)
        painter.setPen(QPen(QColor("#334155"), 1.0))
        painter.setBrush(QBrush(QColor(13, 17, 23, 215)))
        painter.drawRoundedRect(rect, 6.0, 6.0)

        x1 = rect.left() + 14
        x2 = x1 + bar_px
        y = rect.bottom() - 9

        painter.setPen(QPen(QColor("#e2e8f0"), 2.0))
        painter.drawLine(QPointF(x1, y), QPointF(x2, y))
        painter.drawLine(QPointF(x1, y - 4), QPointF(x1, y))
        painter.drawLine(QPointF(x2, y - 4), QPointF(x2, y))

        painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
        painter.drawText(QRectF(x1, rect.top() + 3, bar_px, 14), Qt.AlignmentFlag.AlignCenter, label)

    def wheelEvent(self, event):
        mouse_pos = event.position()
        before = self.screen_to_world(mouse_pos)

        factor = 1.22 if event.angleDelta().y() > 0 else (1.0 / 1.22)
        new_zoom = max(self.MIN_ZOOM, min(self.zoom * factor, self.MAX_ZOOM))
        if abs(new_zoom - self.zoom) < 1e-6:
            return

        self.zoom = new_zoom
        # Ham kaydırmayı hesapla ve anında harita duvarlarına kilitle
        avail_w, avail_h, base_scale = self._compute_base_scale()
        eff_scale = base_scale * self.zoom
        base_ox = (avail_w - self.world_w * base_scale) / 2.0
        base_oy = (avail_h - self.world_h * base_scale) / 2.0
        desired_ox = mouse_pos.x() - before.x() * eff_scale
        desired_oy = mouse_pos.y() - before.y() * eff_scale
        self.pan_offset = QPointF(desired_ox - base_ox, desired_oy - base_oy)
        self._clamp_camera()

        self.update()
        self._schedule_cache_refresh(90)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._close_btn_rect.contains(event.position()):
            self.window().close()
            return

        if event.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            self._last_drag_pos = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        elif event.button() == Qt.MouseButton.LeftButton:
            best_id = self._find_nearest_node(event.position())
            if best_id != -1:
                n = self.nodes[best_id]
                addr = n.get("resolved_street") or f"{n['lat']:.4f}, {n['lon']:.4f}"
                self.active_calls.append((best_id, addr))
                print(f"Yeni 911 ihbari -> Kavsak ID: {best_id} | Adres: {addr}")
                self.update()

    def mouseMoveEvent(self, event):
        on_close = self._close_btn_rect.contains(event.position())
        if on_close != self._hover_close_btn:
            self._hover_close_btn = on_close
            self.setCursor(Qt.CursorShape.PointingHandCursor if on_close else Qt.CursorShape.ArrowCursor)
            self.update()
        if on_close:
            return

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
            self.zoom = 1.0
            self.pan_offset = QPointF(0.0, 0.0)
            self._clamp_camera()
            self._refresh_vector_cache()
        elif event.key() == Qt.Key.Key_C:
            self.active_calls.clear()
            self.update()
        elif event.key() == Qt.Key.Key_S:
            self.force_all_streets = not self.force_all_streets
            self._refresh_vector_cache()
        elif event.key() == Qt.Key.Key_F11:
            win = self.window()
            if win.isFullScreen():
                win.showNormal()
            else:
                win.showFullScreen()
        elif event.key() == Qt.Key.Key_Escape:
            self.window().close()


class MainWindow(QMainWindow):
    def __init__(self, json_path: str):
        super().__init__()
        self.setWindowTitle(f"911 Ankara Merkez Komuta Simülatörü — [{os.path.basename(json_path)}]")
        self.map_widget = MapWidget(json_path)
        self.setCentralWidget(self.map_widget)


def resolve_json_path() -> str:
    base_dir = os.path.dirname(os.path.abspath(__file__))
    candidates = [
        os.path.abspath(os.path.join(base_dir, "..", "data", "ankara_merkez.json.gz")),
        os.path.abspath(os.path.join(base_dir, "ankara_merkez.json.gz")),
        os.path.abspath(os.path.join(base_dir, "..", "data", "ankara_yenimahalle.json")),
        os.path.abspath(os.path.join(base_dir, "ankara_yenimahalle.json")),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return candidates[0]


if __name__ == "__main__":
    app = QApplication(sys.argv)
    chosen = resolve_json_path()
    print(f"Yuklenen harita verisi: {chosen}")
    window = MainWindow(chosen)
    window.showFullScreen()
    sys.exit(app.exec())
