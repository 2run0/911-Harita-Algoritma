"""Üye 2 — Tick tabanlı 112 simülasyon motoru (arayüzden bağımsız, C rota/atama/sıralama bağlı).

1 tick = 1 sanal dakika. Arayüz yalnızca ``engine.tick()`` çağırıp
``engine.get_state()`` ile güncel durumu okur; bu modül PyQt6 içe aktarmaz.

Araç durum makinesi:
    MUSAIT -> YOLDA -> MUDAHALEDE -> DONUSTE -> MUSAIT

Her tick sırası:
    a) Sanal saat +1
    b) Meşgul araçların kalan_sure değeri -1; sıfıra inerse durum geçişi
    c) Bekleyen ihbarların puanı (C compute_scores) ve sıralaması (C merge/heap sort)
    d) Her tür için müsait ekip sayısıyla Greedy / Knapsack DP atama (C dispatch)
       ve Dijkstra / A* (C pathfinding) ile gerçek yol süresi ve rota düğümleri.
"""

from __future__ import annotations

import bisect
import gzip
import json
import math
import random
import sys
import time
from functools import wraps
from dataclasses import fields, dataclass, field
from pathlib import Path
from typing import Callable, Iterable, Mapping

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_app.c_bridge import (
    CSRGraph,
    astar_csr,
    compute_scores,
    dijkstra_all_csr,
    dijkstra_csr,
    greedy_assign,
    heap_sort,
    knapsack_assign,
    merge_sort,
)

MUSAIT = "MUSAIT"
YOLDA = "YOLDA"
MUDAHALEDE = "MUDAHALEDE"
DONUSTE = "DONUSTE"
DURUMLAR = (MUSAIT, YOLDA, MUDAHALEDE, DONUSTE)

# İzin verilen tek geçişler.
GECISLER = {MUSAIT: YOLDA, YOLDA: MUDAHALEDE, MUDAHALEDE: DONUSTE, DONUSTE: MUSAIT}

# Call.tur -> haritadaki merkez tipi (engine.h: 0=SAĞLIK, 1=YANGIN, 2=ASAYİŞ)
TUR_MERKEZ_TIPI = {0: "HASTANE", 1: "ITFAIYE", 2: "POLIS"}
TURLER = tuple(TUR_MERKEZ_TIPI)

MAX_CALL_COUNT = 50_000
SLA_THRESHOLD_MIN = 15
DEFAULT_MAP = ROOT / "data" / "ankara_merkez.json.gz"
DISPATCH_ALGORITHMS = {"greedy": greedy_assign, "knapsack": knapsack_assign}
SORT_ALGORITHMS = {"merge": merge_sort, "heap": heap_sort}
ROUTE_ALGORITHMS = {"dijkstra": dijkstra_csr, "astar": astar_csr}

EARTH_RADIUS_M = 6_371_000.0

TravelTimeFn = Callable[[int, int], int]
ServiceTimeFn = Callable[[Mapping], int]


@dataclass
class Vehicle:
    """Tek bir acil durum aracı."""

    id: int
    tur: int
    merkez_node_id: int
    mevcut_node_id: int
    durum: str = MUSAIT
    atanan_ihbar_id: int | None = None
    kalan_sure: int = 0
    hedef_node_id: int | None = None
    toplam_sure: int = 0
    tamamlanan_gorev: int = 0
    rota_bekliyor: bool = False
    start_phase: float = 0.0
    route_times: tuple[float, ...] = ()
    route_nodes: list[int] = field(default_factory=list)
    visited_nodes: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        data["route_nodes"] = list(self.route_nodes)
        data["visited_nodes"] = list(self.visited_nodes)
        return data


def exact_assignment(calls, options, assigned):
    """En fazla sekiz çağrıda tüm alt kümeleri Hall koşuluyla doğrula."""
    if not calls or len(calls) > 8:
        return None
    # Her çağrının özdeş ekip yuvaları aynı komşulara sahip olduğundan
    # Hall koşulunu tam çağrı alt kümeleri üzerinde sınamak yeterlidir.
    feasible = [True] * (1 << len(calls))
    best_mask = 0
    best = actual = (0, 0.0)
    for mask in range(1, len(feasible)):
        group = [c for i, c in enumerate(calls) if mask & (1 << i)]
        demand = sum(c["ekip_ihtiyaci"] for c in group)
        available = {v for c in group for _, v in options.get(c["id"], ())}
        feasible[mask] = len(available) >= demand and all(
            feasible[mask ^ (1 << i)] for i in range(len(calls)) if mask & (1 << i))
        if feasible[mask]:
            score = (sum(c["oncelik"] == 5 for c in group), sum(c["puan"] for c in group))
            if score > best:
                best, best_mask = score, mask
            if all(c["id"] in assigned for c in group):
                actual = max(actual, score)
    return {"selected": [c["id"] for i, c in enumerate(calls) if best_mask & (1 << i)],
            "best": best, "actual": actual,
            "gap": 100 * (best[1] - actual[1]) / best[1] if best[1] and best[0] == actual[0] else None}


def progress_ratio(total, remaining, start_phase=0.0, phase=0.0, blocked=False):
    if blocked or total <= start_phase:
        return 0.0
    return min(1.0, max(0.0, (total - remaining + phase - start_phase) / (total - start_phase)))


def route_position(times, ratio):
    """Süre payına göre son geçilen kavşak ve mevcut kenardaki ilerleme."""
    if len(times) < 2 or ratio >= 1:
        return max(0, len(times) - 1), 0.0
    target = max(0.0, ratio) * times[-1]
    i = min(len(times) - 2, max(0, bisect.bisect_right(times, target) - 1))
    duration = times[i + 1] - times[i]
    return i, (target - times[i]) / duration if duration else 0.0


def load_map(path: str | Path) -> dict:
    """Harita JSON veya JSON.GZ dosyasını okur: {"nodes": [...], "edges": [...]}."""
    path = Path(path)
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as handle:
        data = json.load(handle)
    if "nodes" not in data or not data["nodes"]:
        raise ValueError(f"Harita dosyasında düğüm bulunamadı: {path}")
    return data


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """İki koordinat arasındaki büyük çember mesafesi (metre)."""
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    d_phi = phi2 - phi1
    d_lambda = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def timed_input(fn):
    """Adım dışındaki motor çağrılarını yalnız en dış düzeyde ölç."""
    @wraps(fn)
    def measured(self, *args, **kwargs):
        if self._scope is not None:
            return fn(self, *args, **kwargs)
        self._scope = "input"
        start = time.perf_counter()
        try:
            return fn(self, *args, **kwargs)
        finally:
            self._stats["toplam_girdi_ms"] += (time.perf_counter() - start) * 1000
            self._scope = None
    return measured


class SimulationEngine:
    """Sanal saat, araç durum makinesi, C rota motoru ve ihbar kuyruğunu yöneten motor."""

    def __init__(
        self,
        map_path: str | Path | None = None,
        vehicles_per_station: int = 3,
        dispatch_algo: str | None = None,
        sort_algo: str | None = None,
        route_algo: str = "astar",
        algorithm: str = "greedy",
        sort_algorithm: str = "merge",
        travel_time_fn: TravelTimeFn | None = None,
        service_time_fn: ServiceTimeFn | None = None,
        budget_per_vehicle: int = 30,
        w_oncelik: float = 100.0,
        w_bekleme: float = 1.0,
        speed_kmh: float = 40.0,
        road_factor: float = 1.3,
        stations: Mapping[int, Iterable[int]] | None = None,
        seed: int = 42,
        map_data: Mapping | None = None,
        csr_graph: CSRGraph | None = None,
    ):
        if vehicles_per_station < 0:
            raise ValueError("vehicles_per_station negatif olamaz.")
        if budget_per_vehicle <= 0:
            raise ValueError("budget_per_vehicle pozitif olmalı.")
        if speed_kmh <= 0 or road_factor <= 0:
            raise ValueError("speed_kmh ve road_factor pozitif olmalı.")

        self.map_path = Path(map_path) if map_path is not None else DEFAULT_MAP
        data = dict(map_data) if map_data is not None else load_map(self.map_path)
        if "nodes" not in data or not data["nodes"]:
            raise ValueError(f"Harita verisinde düğüm bulunamadı: {self.map_path}")
        self.nodes: list[dict] = data["nodes"]
        self.edges: list[dict] = data.get("edges", [])
        self._coords: dict[int, tuple[float, float]] = {
            int(n["id"]): (float(n["lat"]), float(n["lon"])) for n in self.nodes
        }
        self._node_ids = list(self._coords)
        if csr_graph is not None:
            self.csr_graph: CSRGraph | None = csr_graph
        else:
            self.csr_graph = (
                CSRGraph(self.nodes, self.edges, weight_mode="time_min", undirected=not any("oneway" in e for e in self.edges))
                if self.edges
                else None
            )

        self._custom_travel_time_fn: TravelTimeFn | None = travel_time_fn
        self._route_cache: dict[tuple[str, int, int], tuple[int, list[int], list[int]]] = {}
        self._all_dist_cache: dict[int, list[float]] = {}
        self.road_modifiers: dict[tuple[int, int], float] = {}
        self.active_zones: list[dict] = []
        self.dynamic_traffic = False
        if self.csr_graph:
            self.csr_graph.set_peak_factor(1.0)

        self.set_dispatch_algo(dispatch_algo if dispatch_algo is not None else algorithm)
        self.set_sort_algo(sort_algo if sort_algo is not None else sort_algorithm)
        self.set_route_algo(route_algo)

        self.budget_per_vehicle = int(budget_per_vehicle)
        self.w_oncelik = float(w_oncelik)
        self.w_bekleme = float(w_bekleme)
        self.speed_kmh = float(speed_kmh)
        self.road_factor = float(road_factor)
        self.service_time_fn: ServiceTimeFn = service_time_fn or self.default_service_time
        self.rng = random.Random(seed)

        self.stations = self._resolve_stations(stations)
        self.vehicles: list[Vehicle] = []
        for tur in TURLER:
            for station in self.stations.get(tur, []):
                for _ in range(vehicles_per_station):
                    self.vehicles.append(Vehicle(len(self.vehicles), tur, station, station))

        self.now = 0
        self._next_call_id = 0
        self.pending: list[dict] = []                 # bekleyen ihbarlar (öncelik sırasında)
        self._active: dict[int, dict] = {}            # ihbar_id -> atama kaydı
        self.completed: list[dict] = []               # tamamlanan atama kayıtları
        self.events: list[dict] = []                  # durum geçiş günlüğü
        self._components: list[int] | None = None
        self._blocked_calls: dict[int, str] = {}
        self.last_decision = None
        self._dispatch_reasons: dict[int, str] = {}
        self._scope = None
        self._stats = {
            "toplam_girdi_ms": 0.0,
            "girdi_sort_ms": 0.0,
            "girdi_hazirlik_ms": 0.0,
            "girdi_rota_ms": 0.0,
            "toplam_ihbar": 0,
            "toplam_atanan_puan": 0.0,
            "dispatch_cagrisi": 0,
            "toplam_dispatch_ms": 0.0,
            "son_dispatch_ms": 0.0,
            "secilip_arac_bulamayan": 0,
            "rota_cagrisi": 0,
            "toplam_rota_ms": 0.0,
            "son_rota_ms": 0.0,
            "toplam_taranan_dugum": 0,
            "toplam_sort_ms": 0.0,
            "toplam_adim_ms": 0.0,
            "son_adim_ms": 0.0,
            "toplam_hazirlik_ms": 0.0,
            "toplam_yardimci_sort_ms": 0.0,
            "toplam_eslestirme_ms": 0.0,
            "yeniden_rotalama": 0,
        }
        self.route_metrics = {k: {"runs": 0, "nodes": 0, "ms": 0.0, "hits": 0}
                              for k in ("bulk", "candidate", "mission", "reroute")}
        self.method_metrics = {}
        self._wait_times: list[int] = []
        self._response_times: list[int] = []

    # ------------------------------------------------------------------ yapılandırma
    @property
    def node_count(self) -> int:
        return len(self.nodes)

    @property
    def algorithm(self) -> str:
        return self.dispatch_algo

    @property
    def sort_algorithm(self) -> str:
        return self.sort_algo

    def set_dispatch_algo(self, algorithm: str) -> None:
        key = algorithm.lower()
        if key != "exact" and key not in DISPATCH_ALGORITHMS:
            raise ValueError(f"Bilinmeyen atama algoritması: {algorithm} (greedy/knapsack/exact)")
        self.dispatch_algo = key

    def set_algorithm(self, algorithm: str) -> None:
        self.set_dispatch_algo(algorithm)

    def set_sort_algo(self, sort_algorithm: str) -> None:
        key = sort_algorithm.lower()
        if key not in SORT_ALGORITHMS:
            raise ValueError(f"Bilinmeyen sıralama algoritması: {sort_algorithm} (merge/heap)")
        self.sort_algo = key

    def set_sort_algorithm(self, sort_algorithm: str) -> None:
        self.set_sort_algo(sort_algorithm)

    def set_route_algo(self, route_algo: str) -> None:
        key = route_algo.lower()
        if key not in ROUTE_ALGORITHMS:
            raise ValueError(f"Bilinmeyen rota algoritması: {route_algo} (dijkstra/astar)")
        self.route_algo = key

    def set_travel_time_fn(self, fn: TravelTimeFn | None) -> None:
        """Özel süre fonksiyonu bağlar; None verilirse C CSR rota motoruna döner."""
        self._custom_travel_time_fn = fn
        self._invalidate_routes()

    # ------------------------------------------------------------------ dinamik trafik & canlı re-routing
    @property
    def clock_minute(self):
        return (450 + self.now) % 1440  # Senaryo 07.30'da başlar.

    @timed_input
    def set_dynamic_traffic(self, enabled, phase=0.0):
        if enabled and not self.dynamic_traffic and self.csr_graph:
            self.csr_graph.configure_traffic(self.edges)
        self.dynamic_traffic = enabled
        self._refresh_traffic(phase)

    def _refresh_traffic(self, phase=0.0):
        if not self.csr_graph:
            return
        # Sentetik sabah ve akşam pikleri, 10 dakikalık sabit dilimler.
        clock = self.clock_minute // 10 * 10
        delta = min(abs(clock - 480), abs(clock - 1080))
        factor = 1 + max(0, 4 - delta // 10) / 5 if self.dynamic_traffic else 1.0
        changed = self.csr_graph.set_peak_factor(factor)
        if changed:
            self._invalidate_routes()
            self.reroute_affected_vehicles(changed, phase)

    def _invalidate_routes(self):
        self._route_cache.clear()
        self._all_dist_cache.clear()
        self._components = None
        for cid in self._blocked_calls:
            self._dispatch_reasons[cid] = "Yol durumu değişti. Sonraki turda rota yeniden kontrol edilecek."
        self._blocked_calls.clear()

    @timed_input
    def set_road_state(
        self,
        u: int,
        v: int,
        multiplier: float,
        bidirectional: bool = True,
        reroute_active: bool = True,
    ) -> list[dict]:
        """Kenar ağırlığını O(1) günceller (0=kapalı, >1=yoğun trafik, 1=normal) ve yoldaki araçları yeniden rotalar."""
        if self.csr_graph is None:
            return []
        updated_pairs = self.csr_graph.set_edge_multiplier(u, v, multiplier, bidirectional=bidirectional)
        if not updated_pairs:
            return []
        mult = float(multiplier)
        for pair in updated_pairs:
            if abs(mult - 1.0) <= 1e-9:
                self.road_modifiers.pop(pair, None)
            else:
                self.road_modifiers[pair] = 0.0 if mult <= 0.0 else mult
        self._invalidate_routes()
        if reroute_active:
            return self.reroute_affected_vehicles(updated_pairs)
        return []

    @timed_input
    def apply_corridor_modifier(
        self,
        anchor_node_id: int,
        multiplier: float,
        max_segments: int = 4,
        phase: float = 0.0,
    ) -> tuple[list[tuple[int, int]], list[dict]]:
        """Tıklanan kavşaktan geçen ana yol koridorunu (en fazla max_segments parça) kapatır veya yoğunlaştırır."""
        self._check_node(anchor_node_id)
        if self.csr_graph is None:
            return [], []

        graph = self.csr_graph
        station_nodes = {nid for nids in self.stations.values() for nid in nids}
        street = (self.nodes[anchor_node_id].get("street") or "").strip()
        chosen_pairs: list[tuple[int, int]] = []
        visited_nodes = {anchor_node_id}
        curr = anchor_node_id

        for _ in range(int(max_segments)):
            # Önce gidiş yönünü izle. Tek yönlü yolun sonunda gerçek
            # kenar yönünü koruyarak gelen bağlantıyı da seçebil.
            candidates = [(curr, v, v) for v in graph.neighbors_of(curr)]
            candidates.extend((u, curr, u) for u in graph.incoming_to(curr))
            candidates = [(a, b, nxt) for a, b, nxt in candidates
                          if nxt not in visited_nodes and nxt not in station_nodes]
            if not candidates:
                break
            if not street:
                # Adresi olmayan kavşakta farklı caddelerden birini tahmin etme.
                names = {graph.edge_name(a, b) for a, b, _ in candidates}
                names.discard("")
                if len(names) > 1:
                    break
                street = next(iter(names), "")
            match = next(((a, b, nxt) for a, b, nxt in candidates
                          if graph.edge_name(a, b) == street), None)
            if match is None:
                break
            a, b, curr = match
            chosen_pairs.append((a, b))
            visited_nodes.add(curr)
            if not street:
                break  # İsimsiz iki parçanın aynı cadde olduğunu varsayma.

        all_updated: list[tuple[int, int]] = []
        for a, b in chosen_pairs:
            same_reverse = graph.has_edge(b, a) and graph.edge_name(b, a) == street
            updated = graph.set_edge_multiplier(a, b, multiplier, bidirectional=same_reverse)
            mult = float(multiplier)
            for pair in updated:
                if abs(mult - 1.0) <= 1e-9:
                    self.road_modifiers.pop(pair, None)
                else:
                    self.road_modifiers[pair] = 0.0 if mult <= 0.0 else mult
            all_updated.extend(updated)

        if not all_updated:
            return [], []
        self._invalidate_routes()
        rerouted = self.reroute_affected_vehicles(all_updated, phase)
        return chosen_pairs, rerouted

    @timed_input
    def clear_road_modifiers(self, phase=0.0) -> int:
        """Yol kısıtlarını temizler. Afet bölgesi senaryo değişene kadar korunur."""
        affected = list(self.road_modifiers)
        count = len(affected)
        if self.csr_graph is not None:
            self.csr_graph.reset_all_edges()
        self.road_modifiers.clear()
        self._invalidate_routes()
        self.reroute_affected_vehicles(affected, phase)
        return count

    @timed_input
    def reroute_affected_vehicles(self, affected_edges: Iterable[tuple[int, int]], phase=0.0) -> list[dict]:
        """Kalan rotası etkilenen kenarlardan geçen hareket halindeki araçlara C motoruyla canlı yeni rota çizer."""
        affected_set = {(int(a), int(b)) for a, b in affected_edges}
        if not affected_set:
            return []

        rerouted_records: list[dict] = []
        for vehicle in self.vehicles:
            if vehicle.durum not in (YOLDA, DONUSTE) or vehicle.hedef_node_id is None:
                continue
            if not vehicle.rota_bekliyor and len(vehicle.route_nodes) < 2:
                continue

            ratio = progress_ratio(vehicle.toplam_sure, vehicle.kalan_sure,
                                   vehicle.start_phase, phase, vehicle.rota_bekliyor)
            cur_idx, fraction = route_position(vehicle.route_times, ratio)
            remaining = vehicle.route_nodes[cur_idx:]
            touches_affected = any((a, b) in affected_set for a, b in zip(remaining, remaining[1:]))
            if not vehicle.rota_bekliyor and not touches_affected:
                continue

            old_remaining_min = vehicle.kalan_sure
            if remaining:
                vehicle.mevcut_node_id = remaining[0]
            source = vehicle.mevcut_node_id
            # Kenara girildiyse yalnız kalan kısmı ve sonraki kavşaktan başlayan yolu hesapla.
            in_edge = fraction > 1e-9 and len(remaining) >= 2
            next_node = remaining[1] if in_edge else source
            edge_cost = self.csr_graph.edge_weight(source, next_node) if in_edge else 0
            if edge_cost >= 1e8:
                new_duration, new_route, new_visited = -1, [], []
            else:
                new_duration, new_route, new_visited = self.compute_route(
                    next_node, vehicle.hedef_node_id, purpose="reroute"
                )
            if vehicle.rota_bekliyor and not new_route:
                continue
            vehicle.rota_bekliyor = not new_route
            if new_route and vehicle.durum == YOLDA:
                self._active[vehicle.atanan_ihbar_id]["rota_yontemi"] = self.route_algo
            if in_edge:
                # Negatif ilk zaman, halihazırda geçilmiş kısmı çizimde de korur.
                if new_route:
                    self._set_path(vehicle, [source, *new_route])
                    offset = fraction * edge_cost
                    vehicle.route_times = tuple(t - offset for t in vehicle.route_times)
                    new_duration = math.ceil(vehicle.route_times[-1] + phase - 1e-9)
                else:
                    vehicle.route_nodes = [source, next_node]
                    vehicle.route_times = (-fraction, 1 - fraction)
            else:
                self._set_path(vehicle, new_route)
            vehicle.start_phase = phase
            vehicle.visited_nodes = list(new_visited)
            vehicle.kalan_sure = vehicle.toplam_sure = max(1, new_duration)
            if new_route:
                self._stats["yeniden_rotalama"] += 1

            rec = {
                "tick": self.now,
                "arac_id": vehicle.id,
                "durum": vehicle.durum,
                "ihbar_id": vehicle.atanan_ihbar_id,
                "kaynak_node": vehicle.mevcut_node_id,
                "hedef_node": vehicle.hedef_node_id,
                "eski_kalan_dk": old_remaining_min,
                "yeni_kalan_dk": None if vehicle.rota_bekliyor else vehicle.kalan_sure,
            }
            rerouted_records.append(rec)
        return rerouted_records

    def _resolve_stations(self, stations) -> dict[int, list[int]]:
        if stations is not None:
            resolved = {int(t): [int(n) for n in nodes] for t, nodes in stations.items()}
        else:
            tip_to_tur = {tip: tur for tur, tip in TUR_MERKEZ_TIPI.items()}
            resolved = {tur: [] for tur in TURLER}
            for node in self.nodes:
                tur = tip_to_tur.get(str(node.get("tip", "")).upper())
                if tur is not None:
                    resolved[tur].append(int(node["id"]))
        for tur, node_ids in resolved.items():
            if tur not in TURLER:
                raise ValueError(f"Geçersiz merkez türü: {tur}")
            for node_id in node_ids:
                self._check_node(node_id)
        return resolved

    def _check_node(self, node_id: int) -> None:
        if node_id not in self._coords:
            raise ValueError(f"Haritada olmayan düğüm: {node_id}")

    # ------------------------------------------------------------------ rota ve süre modelleri
    def haversine_travel_time(self, src: int, dst: int) -> int:
        """Yedek tahmin: Haversine × yol katsayısı / hız, yukarı yuvarlanmış dakika (en az 1)."""
        lat1, lon1 = self._coords[src]
        lat2, lon2 = self._coords[dst]
        meters = haversine_m(lat1, lon1, lat2, lon2) * self.road_factor
        minutes = meters / (self.speed_kmh * 1000.0 / 60.0)
        return max(1, math.ceil(minutes))

    def _method_row(self, name, purpose):
        return self.method_metrics.setdefault((name, purpose, self._scope or "input"),
                    {"runs": 0, "nodes": 0, "ms": 0.0, "hits": 0})

    def _measure_route(self, purpose, visited, elapsed):
        method = "dijkstra" if purpose == "bulk" else self.route_algo
        measured = self._method_row(method, purpose)
        measured["runs"] += 1
        measured["nodes"] += visited
        measured["ms"] += elapsed
        row = self.route_metrics[purpose]
        row["runs"] += 1
        row["nodes"] += visited
        row["ms"] += elapsed
        self._stats["rota_cagrisi"] += 1
        self._stats["toplam_rota_ms"] += elapsed
        if self._scope == "input":
            self._stats["girdi_rota_ms"] += elapsed
        self._stats["son_rota_ms"] = elapsed
        self._stats["toplam_taranan_dugum"] += visited

    @timed_input
    def compute_route(self, src: int, dst: int, *, purpose="mission") -> tuple[int, list[int], list[int]]:
        """İki düğüm arası (dakika, rota_düğümleri, taranan_düğümler) hesaplar."""
        if self._custom_travel_time_fn is not None:
            cost = self._custom_travel_time_fn(src, dst)
            if cost < 0 or not math.isfinite(cost):
                return -1, [], [src]
            minutes = max(1, int(math.ceil(cost)))
            return minutes, ([src] if src == dst else [src, dst]), [src]

        if self.csr_graph is None:
            return (1, [src], [src]) if src == dst else (-1, [], [src])

        cache_key = (self.route_algo, src, dst)
        cached = self._route_cache.get(cache_key)
        if cached is not None:
            self._method_row(self.route_algo, purpose)["hits"] += 1
            self.route_metrics[purpose]["hits"] += 1
            return cached

        route_fn = ROUTE_ALGORITHMS[self.route_algo]
        start = time.perf_counter()
        cost_min, path, visited = route_fn(self.csr_graph, src, dst, return_visited_nodes=True)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        self._measure_route(purpose, len(visited), elapsed_ms)

        if cost_min < 0.0 or not path:
            result = (-1, [], visited)
        else:
            minutes = max(1, int(math.ceil(cost_min)))
            result = (minutes, path, visited)

        if len(self._route_cache) >= 128:
            self._route_cache.pop(next(iter(self._route_cache)))
        self._route_cache[cache_key] = result
        return result

    def travel_time(self, src: int, dst: int) -> int:
        """İki düğüm arasındaki tam sayı ulaşım süresi (yol yoksa -1)."""
        minutes, _, _ = self.compute_route(src, dst, purpose="candidate")
        return minutes

    @timed_input
    def _fast_travel_time_from_bulk(self, src: int, dst: int) -> int:
        """Çoklu kriz çağrılarında tek kaynaktan tümüne C Dijkstra önbelleğiyle O(1) maliyet okur."""
        if src == dst:
            return 1
        if self._custom_travel_time_fn is not None or self.csr_graph is None:
            return self.travel_time(src, dst)
        dist_arr = self._all_dist_cache.get(src)
        if dist_arr is None:
            start = time.perf_counter()
            dist_arr, visited_count = dijkstra_all_csr(self.csr_graph, src)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self._measure_route("bulk", visited_count, elapsed_ms)
            self._all_dist_cache[src] = dist_arr
        else:
            self.route_metrics["bulk"]["hits"] += 1
            self._method_row("dijkstra", "bulk")["hits"] += 1
        cost_min = dist_arr[dst]
        if cost_min < 0.0:
            return -1
        return max(1, int(math.ceil(cost_min)))

    @staticmethod
    def default_service_time(call: Mapping) -> int:
        """Olay yerinde müdahale süresi: 5 + 2 × öncelik dakika."""
        return 5 + 2 * int(call["oncelik"])

    # ------------------------------------------------------------------ ihbar girişi
    @timed_input
    def add_call(self, node_id: int, tur: int, oncelik: int, ekip_ihtiyaci: int = 1) -> dict:
        """Şu anki sanal dakikada yeni ihbar ekler ve kopyasını döndürür."""
        if len(self.pending) >= MAX_CALL_COUNT:
            raise ValueError("Bekleyen çağrı sınırına ulaşıldı.")
        node_id, tur, oncelik = int(node_id), int(tur), int(oncelik)
        self._check_node(node_id)
        if tur not in TURLER:
            raise ValueError("tur 0 (SAĞLIK), 1 (YANGIN) veya 2 (ASAYİŞ) olmalı.")
        if not 1 <= oncelik <= 5:
            raise ValueError("oncelik 1..5 aralığında olmalı.")
        if ekip_ihtiyaci not in (1, 2, 3):
            raise ValueError("Ekip ihtiyacı 1, 2 veya 3 olmalı.")
        call = {
            "ekip_ihtiyaci": int(ekip_ihtiyaci),
            "id": self._next_call_id,
            "node_id": node_id,
            "tur": tur,
            "oncelik": oncelik,
            "gelis_tick": self.now,
            "puan": oncelik * self.w_oncelik,
        }
        self._next_call_id += 1
        self._stats["toplam_ihbar"] += 1
        self.pending.append(call)
        return dict(call)

    @timed_input
    def add_random_calls(self, count: int) -> list[dict]:
        """Rastgele kavşaklarda, tekrarlanabilir (seed) ihbarlar üretir."""
        count = min(count, MAX_CALL_COUNT - len(self.pending))
        if count <= 0:
            return []
        groups = None
        if self.csr_graph is not None and self._custom_travel_time_fn is None:
            groups = self._station_components()
        types = [tur for tur in TURLER if self.stations.get(tur)]
        if not types:
            return []
        calls = []
        for _ in range(count):
            node = self.rng.choice(self._node_ids)
            tur = self.rng.choice(types)
            if groups is not None:
                valid = {groups[src] for src in self.stations[tur]}
                if groups[node] not in valid:
                    node = self.rng.choice([i for i in self._node_ids if groups[i] in valid])
            priority = self.rng.randint(1, 5)
            demand = min(max(1, sum(v.tur == tur for v in self.vehicles)), 1 + int(priority >= 4))
            calls.append(self.add_call(node, tur, priority, demand))
        return calls

    # ------------------------------------------------------------------ tick döngüsü
    def tick(self) -> list[dict]:
        """Simülasyonu 1 sanal dakika ilerletir; bu tick'te olan durum geçişlerini döndürür."""
        started = time.perf_counter()
        self._scope = "step"
        try:
            first_event = len(self.events)
            self.now += 1
            self._advance_vehicles()
            if self.dynamic_traffic:
                self._refresh_traffic()
            self._prioritize()
            self._dispatch()
            return self.events[first_event:]
        finally:
            self._stats["son_adim_ms"] = (time.perf_counter() - started) * 1000
            self._stats["toplam_adim_ms"] += self._stats["son_adim_ms"]
            self._scope = None

    def run(self, ticks: int) -> None:
        for _ in range(ticks):
            self.tick()

    def is_idle(self) -> bool:
        """Bekleyen/aktif ihbar yok ve tüm araçlar müsait."""
        return not self.pending and not self._active and all(v.durum == MUSAIT for v in self.vehicles)

    def _transition(self, vehicle: Vehicle, new_state: str, call_id: int | None) -> None:
        if GECISLER[vehicle.durum] != new_state:
            raise RuntimeError(f"Geçersiz durum geçişi: {vehicle.durum} -> {new_state}")
        self.events.append(
            {"tick": self.now, "arac_id": vehicle.id, "onceki": vehicle.durum, "yeni": new_state, "ihbar_id": call_id}
        )
        vehicle.durum = new_state

    def _set_path(self, vehicle, nodes):
        vehicle.start_phase = 0.0
        vehicle.route_nodes = list(nodes)
        times = [0.0]
        for a, b in zip(nodes, nodes[1:]):
            cost = self.csr_graph.edge_weight(a, b) if self.csr_graph and self._custom_travel_time_fn is None else 1
            times.append(times[-1] + cost)
        vehicle.route_times = tuple(times) if nodes else ()

    def _update_vehicle_position_on_route(self, vehicle: Vehicle) -> None:
        if not vehicle.route_nodes or vehicle.toplam_sure <= 0:
            return
        ratio = progress_ratio(vehicle.toplam_sure, vehicle.kalan_sure,
                               vehicle.start_phase, blocked=vehicle.rota_bekliyor)
        idx, _ = route_position(vehicle.route_times, ratio)
        vehicle.mevcut_node_id = vehicle.route_nodes[idx]

    def _advance_vehicles(self) -> None:
        for vehicle in self.vehicles:
            if vehicle.durum == MUSAIT:
                continue
            if vehicle.rota_bekliyor:
                if vehicle.route_times and vehicle.route_times[0] < 0:
                    # Konumu koru. Yol açıldığında reroute_affected_vehicles devam ettirir.
                    continue
                duration, path, visited = self.compute_route(vehicle.mevcut_node_id, vehicle.hedef_node_id, purpose="reroute")
                if not path:
                    continue
                if vehicle.durum == YOLDA:
                    self._active[vehicle.atanan_ihbar_id]["rota_yontemi"] = self.route_algo
                vehicle.rota_bekliyor = False
                self._set_path(vehicle, path)
                vehicle.visited_nodes = list(visited)
                vehicle.kalan_sure = vehicle.toplam_sure = duration
            # Müdahale süresi, son ekip ulaştıktan sonraki dakikada azalmaya başlar.
            if vehicle.durum == MUDAHALEDE:
                arrived = self._active[vehicle.atanan_ihbar_id]["varis_tick"]
                if arrived is None or arrived == self.now:
                    continue
            vehicle.kalan_sure -= 1
            if vehicle.kalan_sure > 0:
                if vehicle.durum in (YOLDA, DONUSTE):
                    self._update_vehicle_position_on_route(vehicle)
                continue
            if vehicle.durum == YOLDA:
                record = self._active[vehicle.atanan_ihbar_id]
                call = record["call"]
                vehicle.mevcut_node_id = call["node_id"]
                if "service_duration" not in record:
                    record["service_duration"] = max(1, int(self.service_time_fn(call)))
                duration = record["service_duration"]
                self._transition(vehicle, MUDAHALEDE, call["id"])
                vehicle.kalan_sure = vehicle.toplam_sure = duration
                self._set_path(vehicle, [call["node_id"]])
                vehicle.visited_nodes = []
                record["arrived"] += 1
                if record["arrived"] == len(record["arac_ids"]):
                    record["varis_tick"] = self.now
                    self._response_times.append(self.now - call["gelis_tick"])
            elif vehicle.durum == MUDAHALEDE:
                call_id = vehicle.atanan_ihbar_id
                record = self._active[call_id]
                record["finished"] += 1
                if record["finished"] == len(record["arac_ids"]):
                    record["tamamlanma_tick"] = self.now
                    self.completed.append(self._active.pop(call_id))
                vehicle.tamamlanan_gorev += 1
                duration, route_nodes, visited_nodes = self.compute_route(
                    vehicle.mevcut_node_id, vehicle.merkez_node_id
                )
                self._transition(vehicle, DONUSTE, call_id)
                vehicle.atanan_ihbar_id = None
                vehicle.hedef_node_id = vehicle.merkez_node_id
                vehicle.rota_bekliyor = not route_nodes
                vehicle.kalan_sure = vehicle.toplam_sure = max(1, duration)
                self._set_path(vehicle, route_nodes)
                vehicle.visited_nodes = list(visited_nodes)
            elif vehicle.durum == DONUSTE:
                self._transition(vehicle, MUSAIT, None)
                vehicle.mevcut_node_id = vehicle.merkez_node_id
                vehicle.hedef_node_id = None
                vehicle.kalan_sure = vehicle.toplam_sure = 0
                self._set_path(vehicle, [])
                vehicle.visited_nodes = []

    def _record_phase(self, method, purpose, counter, elapsed):
        row = self._method_row(method, purpose)
        row["runs"] += 1
        row["ms"] += elapsed
        if self._scope == "input":
            counter = counter.replace("toplam_", "girdi_", 1)
        self._stats[counter] += elapsed

    @timed_input
    def _prioritize(self) -> None:
        if not self.pending:
            return
        start = time.perf_counter()
        scored = compute_scores(self.pending, self.now, self.w_oncelik, self.w_bekleme)
        # C Call yapısı yalnız sıralama alanlarını taşır. Ek verileri kimlikle koru.
        original = {c["id"]: c for c in self.pending}
        sort_start = time.perf_counter()
        ordered = SORT_ALGORITHMS[self.sort_algo](scored)
        elapsed = (time.perf_counter() - sort_start) * 1000
        self.pending = [{**original[c["id"]], **c} for c in ordered]
        prep = (time.perf_counter() - start) * 1000 - elapsed
        self._record_phase("engine", "prep", "toplam_hazirlik_ms", prep)
        self._record_phase(self.sort_algo, "sort", "toplam_sort_ms", elapsed)

    def _station_components(self) -> list[int]:
        """Bir merkeze hem gidiş hem dönüşü olan kavşakları bir kez etiketle."""
        if self._components is not None:
            return self._components
        graph = self.csr_graph
        labels = [-1] * self.node_count
        forward = [[] for _ in labels]
        reverse = [[] for _ in labels]
        for u in range(graph.n):
            for i in range(graph.row_ptr[u], graph.row_ptr[u + 1]):
                if graph.weights[i] < 1e8:
                    v = graph.col_idx[i]
                    forward[u].append(v)
                    reverse[v].append(u)

        def reachable(adj, start):
            seen = {start}
            stack = [start]
            while stack:
                for v in adj[stack.pop()]:
                    if v not in seen:
                        seen.add(v)
                        stack.append(v)
            return seen

        for vehicle in self.vehicles:
            src = vehicle.merkez_node_id
            if labels[src] == -1:
                for node in reachable(forward, src) & reachable(reverse, src):
                    labels[node] = src
        self._components = labels
        return labels

    def _dispatch(self) -> None:
        """Ekip kapasitesine göre seç, her çağrıya gereken tüm araçları birlikte ata."""
        self._dispatch_reasons.clear()
        self._blocked_calls.clear()
        assigned = set()
        snapshot = [dict(c) for c in self.pending]
        method = self.dispatch_algo
        if method == "exact" and len(snapshot) > 8:
            method = "knapsack"
        candidates = {}
        choices = set()
        for tur in TURLER:
            calls = [c for c in self.pending if c["tur"] == tur]
            fleet = [v for v in self.vehicles if v.tur == tur and v.durum == MUSAIT]
            if not calls:
                continue
            if not fleet:
                for c in calls:
                    self._dispatch_reasons[c["id"]] = "Müsait ekip yok."
                continue
            prepare_start = time.perf_counter()
            route_before = self._stats["toplam_rota_ms"]
            sources = {v.mevcut_node_id for v in fleet}
            bulk = (self._custom_travel_time_fn is None and self.csr_graph is not None
                    and len(calls) * len(sources) >= 16)
            travel = self._fast_travel_time_from_bulk if bulk else self.travel_time
            options = {}
            items = []
            for c in calls:
                cid = c["id"]
                times = {src: travel(src, c["node_id"]) for src in sources}
                outbound = any(t > 0 for t in times.values())
                if outbound and self.csr_graph is not None and self._custom_travel_time_fn is None:
                    groups = self._station_components()
                    for src in sources:
                        if groups[src] != groups[c["node_id"]]:
                            times[src] = -1
                reachable = [t for t in times.values() if t > 0]
                if not reachable:
                    self._blocked_calls[cid] = "return" if outbound else "outbound"
                    self._dispatch_reasons[cid] = "Dönüş yolu yok." if outbound else "Gidiş yolu yok."
                    continue
                limit = self.budget_per_vehicle
                if c["oncelik"] == 5 or self.now - c["gelis_tick"] >= SLA_THRESHOLD_MIN:
                    limit = math.inf
                if min(reachable) > limit:
                    self._dispatch_reasons[cid] = f"Yol süresi bütçeyi aşıyor ({limit} dk)."
                    continue
                options[cid] = sorted(
                    (times[v.mevcut_node_id], v.id) for v in fleet
                    if 0 < times[v.mevcut_node_id] <= limit
                )
                demand = c["ekip_ihtiyaci"]
                candidates[cid] = options[cid]
                if len(options[cid]) < demand:
                    if sum(times[v.mevcut_node_id] > 0 for v in fleet) < demand:
                        self._blocked_calls[cid] = "partial"
                        self._dispatch_reasons[cid] = f"{demand} ekip için yeterli açık rota yok."
                    else:
                        self._dispatch_reasons[cid] = f"Süre sınırında {demand} ekip yok."
                    if len(fleet) < demand:
                        self._blocked_calls.pop(cid, None)
                        self._dispatch_reasons[cid] = f"{demand} ekip gerekli, {len(fleet)} müsait."
                    del options[cid]
                    continue
                items.append(dict(c))
            costs = [item["ekip_ihtiyaci"] for item in items]
            if method != "exact":
                bonus = sum(item["puan"] for item in items) + 1
                for item, cost in zip(items, costs):
                    if item["oncelik"] == 5:
                        item["puan"] += bonus * (cost if method == "greedy" else 1)
            prep = (time.perf_counter() - prepare_start) * 1000
            prep -= self._stats["toplam_rota_ms"] - route_before
            self._record_phase("engine", "eligibility", "toplam_hazirlik_ms", prep)
            if not items:
                continue
            start = time.perf_counter()
            if method == "exact":
                selected = set(exact_assignment(items, options, set())["selected"])
                flags = [item["id"] in selected for item in items]
            else:
                _, flags = DISPATCH_ALGORITHMS[method](items, costs, len(fleet))
            elapsed = (time.perf_counter() - start) * 1000
            self._record_phase(method, "dispatch", "toplam_dispatch_ms", elapsed)
            self._stats["dispatch_cagrisi"] += 1
            self._stats["son_dispatch_ms"] = elapsed
            chosen = [item for item, flag in zip(items, flags) if flag]
            reserve = [item for item, flag in zip(items, flags) if not flag and item["puan"] > 0]
            choices.update(item["id"] for item in chosen)
            matches = {}

            def match(cid, seen):
                # Önce boş bir ekip ara. Gerekirse önceki görevi kaybetmeden başka ekibe taşı.
                for occupied in (False, True):
                    for _, vid in options[cid]:
                        if vid in seen or (vid in matches) != occupied:
                            continue
                        seen.add(vid)
                        if not occupied or match(matches[vid], seen):
                            matches[vid] = cid
                            return True
                return False

            by_id = {c["id"]: c for c in calls}
            ordered_batches = []
            for batch in ((chosen,) if method == "exact" else (chosen, reserve)):
                if len(batch) > 1:
                    start = time.perf_counter()
                    batch = merge_sort(batch)
                    self._record_phase("merge", "aux_sort", "toplam_yardimci_sort_ms",
                                       (time.perf_counter() - start) * 1000)
                ordered_batches.append(batch)
            start = time.perf_counter()
            for batch in ordered_batches:
                for item in batch:
                    cid = item["id"]
                    need = by_id[cid]["ekip_ihtiyaci"]
                    if len(fleet) - len(matches) < need:
                        continue
                    previous = matches.copy()
                    if not all(match(cid, set()) for _ in range(need)):
                        matches = previous
                        self._stats["secilip_arac_bulamayan"] += 1

            teams = {}
            for v in fleet:
                if v.id in matches:
                    teams.setdefault(matches[v.id], []).append(v)
            self._record_phase("engine", "matching", "toplam_eslestirme_ms",
                               (time.perf_counter() - start) * 1000)
            for cid, team in teams.items():
                call = by_id[cid]
                routes = [self.compute_route(v.mevcut_node_id, call["node_id"]) for v in team]
                if len(team) == call["ekip_ihtiyaci"] and all(route[1] for route in routes):
                    self._assign(team, call, routes, method)
                    assigned.add(cid)
            for cid in options.keys() - assigned:
                self._dispatch_reasons[cid] = "Uygun ekipler diğer çağrılara ayrıldı."
        if snapshot:
            self.last_decision = {
                "tick": self.now, "sort": self.sort_algo, "dispatch": method,
                "route": self.route_algo, "calls": snapshot, "candidates": candidates,
                "reference": exact_assignment(snapshot, candidates, assigned),
                "chosen": choices, "reasons": dict(self._dispatch_reasons),
                "teams": {cid: list(self._active[cid]["arac_ids"]) for cid in assigned},
            }
        self.pending = [c for c in self.pending if c["id"] not in assigned]

    def _assign(self, team, call, routes, method):
        explanation = {"knapsack": "Knapsack DP · Çağrı puanı",
                       "greedy": "Greedy · Puan / ekip",
                       "exact": "Kesin çözüm · Uygun ekipler"}[method]
        if call["oncelik"] == 5:
            explanation = explanation.split(" · ")[0] + " · Kritik"
        for vehicle, (duration, route_nodes, visited_nodes) in zip(team, routes):
            self._transition(vehicle, YOLDA, call["id"])
            vehicle.atanan_ihbar_id = call["id"]
            vehicle.hedef_node_id = call["node_id"]
            vehicle.kalan_sure = vehicle.toplam_sure = duration
            self._set_path(vehicle, route_nodes)
            vehicle.visited_nodes = list(visited_nodes)
        self._active[call["id"]] = {
            "call": dict(call),
            "arac_id": team[0].id,
            "arac_ids": [v.id for v in team],
            "arrived": 0, "finished": 0,
            "atama_tick": self.now,
            "varis_tick": None,
            "tamamlanma_tick": None,
            "atama_aciklamasi": explanation,
            "rota_yontemi": self.route_algo,
        }
        self._wait_times.append(self.now - call["gelis_tick"])
        self._stats["toplam_atanan_puan"] += float(call["puan"])

    # ------------------------------------------------------------------ durum okuma
    def get_stats(self) -> dict:
        counts = {state: 0 for state in DURUMLAR}
        for vehicle in self.vehicles:
            counts[vehicle.durum] += 1
        total_vehicles = len(self.vehicles)
        busy = total_vehicles - counts[MUSAIT]
        blocked = sum(v.rota_bekliyor for v in self.vehicles)
        waiting = sum(r["arrived"] for r in self._active.values() if r["varis_tick"] is None)
        stalled = (busy == blocked + waiting and bool(blocked or self.pending)
                   and all(c["id"] in self._blocked_calls or
                           sum(v.tur == c["tur"] and v.durum == MUSAIT for v in self.vehicles) < c["ekip_ihtiyaci"]
                           for c in self.pending))
        route_calls = self._stats["rota_cagrisi"]
        return {
            **self._stats,
            "toplam_motor_ms": self._stats["toplam_adim_ms"] + self._stats["toplam_girdi_ms"],
            "adim_rota_ms": self._stats["toplam_rota_ms"] - self._stats["girdi_rota_ms"],
            "method_metrics": [dict(method=method, purpose=purpose, scope=scope, **row)
                               for (method, purpose, scope), row in self.method_metrics.items()],
            "route_metrics": {k: dict(v) for k, v in self.route_metrics.items()},
            "tick": self.now,
            "algoritma": self.dispatch_algo,
            "dispatch_algo": self.dispatch_algo,
            "sort_algo": self.sort_algo,
            "route_algo": self.route_algo,
            "bekleyen": len(self.pending),
            "aktif": len(self._active),
            "tamamlanan": len(self.completed),
            "atanan": len(self._wait_times),
            "varan": len(self._response_times),
            "arac_sayisi": total_vehicles,
            "musait_arac": counts[MUSAIT],
            "yolda": counts[YOLDA],
            "mudahalede": counts[MUDAHALEDE],
            "donuste": counts[DONUSTE],
            "ulasilamayan": len(self._blocked_calls),
            "donus_bekleyen": sum(v.rota_bekliyor and v.durum == DONUSTE for v in self.vehicles),
            "yol_bekleyen": blocked,
            "ilerleme_yok": stalled,
            "arac_kullanim_orani": busy / total_vehicles if total_vehicles else 0.0,
            "ortalama_bekleme_dk": sum(self._wait_times) / len(self._wait_times) if self._wait_times else 0.0,
            "ortalama_varis_dk": (
                sum(self._response_times) / len(self._response_times) if self._response_times else 0.0
            ),
            "ortalama_taranan_dugum": (
                self._stats["toplam_taranan_dugum"] / route_calls if route_calls else 0.0
            ),
        }

    def get_state(self) -> dict:
        """Arayüz için bağımsız (kopyalanmış) anlık durum sözlüğü."""
        vehicle_states = {v.id: v.durum for v in self.vehicles}
        return {
            "tick": self.now,
            "algoritma": self.dispatch_algo,
            "dispatch_algo": self.dispatch_algo,
            "siralama": self.sort_algo,
            "sort_algo": self.sort_algo,
            "route_algo": self.route_algo,
            "node_count": self.node_count,
            "merkezler": {tur: list(nodes) for tur, nodes in self.stations.items()},
            "araclar": [
                {**v.to_dict(), "ekip_bekliyor": v.durum == MUDAHALEDE and
                 self._active[v.atanan_ihbar_id]["varis_tick"] is None}
                for v in self.vehicles
            ],
            "bekleyen_ihbarlar": [
                {**c, "rota_engeli": self._blocked_calls.get(c["id"]),
                 "atama_aciklamasi": self._dispatch_reasons.get(
                    int(c["id"]), "İlk atama turu bekleniyor."
                )}
                for c in self.pending
            ],
            "aktif_ihbarlar": [
                {
                    **record["call"],
                    "arac_id": record["arac_id"],
                    "arac_ids": list(record["arac_ids"]),
                    "arac_durumu": vehicle_states[record["arac_id"]],
                    "atama_tick": record["atama_tick"],
                    "varis_tick": record["varis_tick"],
                    "rota_yontemi": record["rota_yontemi"],
                    "atama_aciklamasi": record.get("atama_aciklamasi", "Uygun müsait ekip çağrıya atandı."),
                }
                for record in self._active.values()
            ],
            "yol_durumlari": [
                {"u": u, "v": v, "carpan": mult}
                for (u, v), mult in self.road_modifiers.items()
                if u < v or (v, u) not in self.road_modifiers
            ],
            "afet_bolgeleri": [dict(z) for z in self.active_zones],
            "istatistikler": self.get_stats(),
        }
