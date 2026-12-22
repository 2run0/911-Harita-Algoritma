"""Üye 2 — Tick tabanlı 112 simülasyon motoru (arayüzden bağımsız, C rota/atama/sıralama bağlı).

1 tick = 1 sanal dakika. Arayüz yalnızca ``engine.tick()`` çağırıp
``engine.get_state()`` ile güncel durumu okur; bu modül PyQt6 içe aktarmaz.

Araç durum makinesi:
    MUSAIT -> YOLDA -> MUDAHALEDE -> DONUSTE -> MUSAIT

Her tick sırası:
    a) Sanal saat +1
    b) Meşgul araçların kalan_sure değeri -1; sıfıra inerse durum geçişi
    c) Bekleyen ihbarların puanı (C compute_scores) ve sıralaması (C merge/heap sort)
    d) Her tür için müsait araç bütçesiyle Greedy / Knapsack DP atama (C dispatch)
       ve Dijkstra / A* (C pathfinding) ile gerçek yol süresi ve rota düğümleri.
"""

from __future__ import annotations

import gzip
import json
import math
import random
import sys
import time
from dataclasses import asdict, dataclass, field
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
    route_nodes: list[int] = field(default_factory=list)
    visited_nodes: list[int] = field(default_factory=list)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["route_nodes"] = list(self.route_nodes)
        data["visited_nodes"] = list(self.visited_nodes)
        return data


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
                CSRGraph(self.nodes, self.edges, weight_mode="time_min", undirected=True)
                if self.edges
                else None
            )

        self._custom_travel_time_fn: TravelTimeFn | None = travel_time_fn
        self._route_cache: dict[tuple[str, int, int], tuple[int, list[int], list[int]]] = {}
        self._all_dist_cache: dict[int, list[float]] = {}
        self.road_modifiers: dict[tuple[int, int], float] = {}
        self.active_zones: list[dict] = []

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
        self._stats = {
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
            "yeniden_rotalama": 0,
        }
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
        if key not in DISPATCH_ALGORITHMS:
            raise ValueError(f"Bilinmeyen atama algoritması: {algorithm} (greedy/knapsack)")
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
        self._route_cache.clear()
        self._all_dist_cache.clear()

    # ------------------------------------------------------------------ dinamik trafik & canlı re-routing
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
        self._route_cache.clear()
        self._all_dist_cache.clear()
        if reroute_active:
            return self.reroute_affected_vehicles(updated_pairs)
        return []

    def apply_corridor_modifier(
        self,
        anchor_node_id: int,
        multiplier: float,
        max_segments: int = 4,
    ) -> tuple[list[tuple[int, int]], list[dict]]:
        """Tıklanan kavşaktan geçen ana yol koridorunu (en fazla max_segments parça) kapatır veya yoğunlaştırır."""
        self._check_node(anchor_node_id)
        if self.csr_graph is None:
            return [], []

        # İstasyon düğümünün tam üstünü tamamen kilitlememek için komşuları seç
        station_nodes = {nid for nids in self.stations.values() for nid in nids}
        anchor_street = str(self.nodes[anchor_node_id].get("street", "")).strip()

        chosen_pairs: list[tuple[int, int]] = []
        visited_nodes = {anchor_node_id}
        curr = anchor_node_id

        for _ in range(max(1, int(max_segments))):
            neighbors = [
                nb for nb in self.csr_graph.neighbors_of(curr)
                if nb not in visited_nodes and nb not in station_nodes
            ]
            if not neighbors:
                break
            # Varsa aynı cadde adını taşıyan komşuyu tercih et
            best_nb = neighbors[0]
            if anchor_street:
                for nb in neighbors:
                    if str(self.nodes[nb].get("street", "")).strip() == anchor_street:
                        best_nb = nb
                        break
            chosen_pairs.append((curr, best_nb))
            visited_nodes.add(best_nb)
            curr = best_nb

        all_updated: list[tuple[int, int]] = []
        for a, b in chosen_pairs:
            updated = self.csr_graph.set_edge_multiplier(a, b, multiplier, bidirectional=True)
            mult = float(multiplier)
            for pair in updated:
                if abs(mult - 1.0) <= 1e-9:
                    self.road_modifiers.pop(pair, None)
                else:
                    self.road_modifiers[pair] = 0.0 if mult <= 0.0 else mult
            all_updated.extend(updated)

        if not all_updated:
            return [], []
        self._route_cache.clear()
        self._all_dist_cache.clear()
        rerouted = self.reroute_affected_vehicles(all_updated)
        return chosen_pairs, rerouted

    def clear_road_modifiers(self) -> int:
        """Tüm trafik yoğunluklarını, yol kapanmalarını ve afet bölgelerini temizler."""
        count = len(self.road_modifiers)
        if self.csr_graph is not None:
            self.csr_graph.reset_all_edges()
        self.road_modifiers.clear()
        self.active_zones.clear()
        self._route_cache.clear()
        self._all_dist_cache.clear()
        return count

    def reroute_affected_vehicles(self, affected_edges: Iterable[tuple[int, int]]) -> list[dict]:
        """Kalan rotası etkilenen kenarlardan geçen hareket halindeki araçlara C motoruyla canlı yeni rota çizer."""
        affected_set = {(int(a), int(b)) for a, b in affected_edges}
        if not affected_set:
            return []

        rerouted_records: list[dict] = []
        for vehicle in self.vehicles:
            if vehicle.durum not in (YOLDA, DONUSTE) or vehicle.hedef_node_id is None:
                continue
            if len(vehicle.route_nodes) < 2:
                continue

            self._update_vehicle_position_on_route(vehicle)
            try:
                cur_idx = vehicle.route_nodes.index(vehicle.mevcut_node_id)
            except ValueError:
                cur_idx = 0

            remaining = vehicle.route_nodes[cur_idx:]
            if len(remaining) < 2:
                continue
            touches_affected = any((a, b) in affected_set for a, b in zip(remaining, remaining[1:]))
            if not touches_affected:
                continue

            old_remaining_min = vehicle.kalan_sure
            new_duration, new_route, new_visited = self.compute_route(
                vehicle.mevcut_node_id, vehicle.hedef_node_id
            )
            vehicle.route_nodes = list(new_route)
            vehicle.visited_nodes = list(new_visited)
            vehicle.kalan_sure = vehicle.toplam_sure = max(1, int(new_duration))
            self._stats["yeniden_rotalama"] += 1

            rec = {
                "tick": self.now,
                "arac_id": vehicle.id,
                "durum": vehicle.durum,
                "ihbar_id": vehicle.atanan_ihbar_id,
                "kaynak_node": vehicle.mevcut_node_id,
                "hedef_node": vehicle.hedef_node_id,
                "eski_kalan_dk": old_remaining_min,
                "yeni_kalan_dk": vehicle.kalan_sure,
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

    def compute_route(self, src: int, dst: int) -> tuple[int, list[int], list[int]]:
        """İki düğüm arası (dakika, rota_düğümleri, taranan_düğümler) hesaplar."""
        if self._custom_travel_time_fn is not None:
            minutes = max(1, int(math.ceil(self._custom_travel_time_fn(src, dst))))
            return minutes, ([src] if src == dst else [src, dst]), [src]

        if self.csr_graph is None:
            return self.haversine_travel_time(src, dst), ([src] if src == dst else [src, dst]), [src]

        cache_key = (self.route_algo, src, dst)
        cached = self._route_cache.get(cache_key)
        if cached is not None:
            return cached

        route_fn = ROUTE_ALGORITHMS[self.route_algo]
        start = time.perf_counter()
        cost_min, path, visited = route_fn(self.csr_graph, src, dst, return_visited_nodes=True)
        elapsed_ms = (time.perf_counter() - start) * 1000.0

        self._stats["rota_cagrisi"] += 1
        self._stats["toplam_rota_ms"] += elapsed_ms
        self._stats["son_rota_ms"] = elapsed_ms
        self._stats["toplam_taranan_dugum"] += len(visited)

        if cost_min < 0.0 or not path:
            minutes = self.haversine_travel_time(src, dst)
            result = (minutes, [src, dst], visited)
        else:
            minutes = max(1, int(math.ceil(cost_min)))
            result = (minutes, path, visited)

        self._route_cache[cache_key] = result
        return result

    def travel_time(self, src: int, dst: int) -> int:
        """İki düğüm arasındaki tam sayı ulaşım süresi (en az 1 dakika)."""
        minutes, _, _ = self.compute_route(src, dst)
        return minutes

    def _fast_travel_time_from_bulk(self, src: int, dst: int) -> int:
        """Çoklu kriz çağrılarında tek kaynaktan tümüne C Dijkstra önbelleğiyle O(1) maliyet okur."""
        if src == dst:
            return 1
        if self._custom_travel_time_fn is not None or self.csr_graph is None:
            return self.travel_time(src, dst)
        dist_arr = self._all_dist_cache.get(src)
        if dist_arr is None:
            start = time.perf_counter()
            dist_arr, _ = dijkstra_all_csr(self.csr_graph, src)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self._stats["toplam_rota_ms"] += elapsed_ms
            self._all_dist_cache[src] = dist_arr
        cost_min = dist_arr[dst]
        if cost_min < 0.0:
            return self.haversine_travel_time(src, dst)
        return max(1, int(math.ceil(cost_min)))

    @staticmethod
    def default_service_time(call: Mapping) -> int:
        """Olay yerinde müdahale süresi: 5 + 2 × öncelik dakika."""
        return 5 + 2 * int(call["oncelik"])

    # ------------------------------------------------------------------ ihbar girişi
    def add_call(self, node_id: int, tur: int, oncelik: int) -> dict:
        """Şu anki sanal dakikada yeni ihbar ekler ve kopyasını döndürür."""
        node_id, tur, oncelik = int(node_id), int(tur), int(oncelik)
        self._check_node(node_id)
        if tur not in TURLER:
            raise ValueError("tur 0 (SAĞLIK), 1 (YANGIN) veya 2 (ASAYİŞ) olmalı.")
        if not 1 <= oncelik <= 5:
            raise ValueError("oncelik 1..5 aralığında olmalı.")
        call = {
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

    def add_random_calls(self, count: int) -> list[dict]:
        """Rastgele kavşaklarda, tekrarlanabilir (seed) ihbarlar üretir."""
        return [
            self.add_call(self.rng.choice(self._node_ids), self.rng.choice(TURLER), self.rng.randint(1, 5))
            for _ in range(count)
        ]

    # ------------------------------------------------------------------ tick döngüsü
    def tick(self) -> list[dict]:
        """Simülasyonu 1 sanal dakika ilerletir; bu tick'te olan durum geçişlerini döndürür."""
        first_event = len(self.events)
        self.now += 1
        self._advance_vehicles()
        self._prioritize()
        self._dispatch()
        return self.events[first_event:]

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

    def _update_vehicle_position_on_route(self, vehicle: Vehicle) -> None:
        if not vehicle.route_nodes or vehicle.toplam_sure <= 0:
            return
        elapsed = max(0, vehicle.toplam_sure - vehicle.kalan_sure)
        ratio = min(1.0, elapsed / vehicle.toplam_sure)
        idx = min(len(vehicle.route_nodes) - 1, int(round(ratio * (len(vehicle.route_nodes) - 1))))
        vehicle.mevcut_node_id = vehicle.route_nodes[idx]

    def _advance_vehicles(self) -> None:
        for vehicle in self.vehicles:
            if vehicle.durum == MUSAIT:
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
                duration = max(1, int(self.service_time_fn(call)))
                self._transition(vehicle, MUDAHALEDE, call["id"])
                vehicle.kalan_sure = vehicle.toplam_sure = duration
                vehicle.route_nodes = [call["node_id"]]
                vehicle.visited_nodes = []
                record["varis_tick"] = self.now
                self._response_times.append(self.now - call["gelis_tick"])
            elif vehicle.durum == MUDAHALEDE:
                call_id = vehicle.atanan_ihbar_id
                record = self._active.pop(call_id)
                record["tamamlanma_tick"] = self.now
                self.completed.append(record)
                vehicle.tamamlanan_gorev += 1
                duration, route_nodes, visited_nodes = self.compute_route(
                    vehicle.mevcut_node_id, vehicle.merkez_node_id
                )
                self._transition(vehicle, DONUSTE, call_id)
                vehicle.atanan_ihbar_id = None
                vehicle.hedef_node_id = vehicle.merkez_node_id
                vehicle.kalan_sure = vehicle.toplam_sure = duration
                vehicle.route_nodes = list(route_nodes)
                vehicle.visited_nodes = list(visited_nodes)
            elif vehicle.durum == DONUSTE:
                self._transition(vehicle, MUSAIT, None)
                vehicle.mevcut_node_id = vehicle.merkez_node_id
                vehicle.hedef_node_id = None
                vehicle.kalan_sure = vehicle.toplam_sure = 0
                vehicle.route_nodes = []
                vehicle.visited_nodes = []

    def _prioritize(self) -> None:
        if not self.pending:
            return
        start = time.perf_counter()
        scored = compute_scores(self.pending, self.now, self.w_oncelik, self.w_bekleme)
        self.pending = SORT_ALGORITHMS[self.sort_algo](scored)
        self._stats["toplam_sort_ms"] += (time.perf_counter() - start) * 1000.0

    def _dispatch(self) -> None:
        """Her tür için müsait araç bütçesiyle seçim yapar ve araç atar."""
        assign = DISPATCH_ALGORITHMS[self.dispatch_algo]
        assigned_ids: set[int] = set()
        for tur in TURLER:
            available = [v for v in self.vehicles if v.tur == tur and v.durum == MUSAIT]
            candidates = [c for c in self.pending if c["tur"] == tur]
            if not available or not candidates:
                continue
            unique_srcs = {v.mevcut_node_id for v in available}
            use_bulk = (
                self._custom_travel_time_fn is None
                and self.csr_graph is not None
                and len(candidates) * len(unique_srcs) >= 16
            )
            cost_fn = self._fast_travel_time_from_bulk if use_bulk else self.travel_time
            costs = [min(cost_fn(src, c["node_id"]) for src in unique_srcs) for c in candidates]
            capacity = len(available) * self.budget_per_vehicle

            start = time.perf_counter()
            _, selected = assign(candidates, costs, capacity)
            elapsed_ms = (time.perf_counter() - start) * 1000.0
            self._stats["dispatch_cagrisi"] += 1
            self._stats["toplam_dispatch_ms"] += elapsed_ms
            self._stats["son_dispatch_ms"] = elapsed_ms

            chosen = [c for c, flag in zip(candidates, selected) if flag]
            self._stats["secilip_arac_bulamayan"] += max(0, len(chosen) - len(available))
            for call in chosen[: len(available)]:
                vehicle = min(available, key=lambda v: (cost_fn(v.mevcut_node_id, call["node_id"]), v.id))
                available.remove(vehicle)
                self._assign(vehicle, call)
                assigned_ids.add(call["id"])
        if assigned_ids:
            self.pending = [c for c in self.pending if c["id"] not in assigned_ids]

    def _assign(self, vehicle: Vehicle, call: dict) -> None:
        duration, route_nodes, visited_nodes = self.compute_route(vehicle.mevcut_node_id, call["node_id"])
        self._transition(vehicle, YOLDA, call["id"])
        vehicle.atanan_ihbar_id = call["id"]
        vehicle.hedef_node_id = call["node_id"]
        vehicle.kalan_sure = vehicle.toplam_sure = duration
        vehicle.route_nodes = list(route_nodes)
        vehicle.visited_nodes = list(visited_nodes)
        self._active[call["id"]] = {
            "call": dict(call),
            "arac_id": vehicle.id,
            "atama_tick": self.now,
            "varis_tick": None,
            "tamamlanma_tick": None,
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
        route_calls = self._stats["rota_cagrisi"]
        return {
            **self._stats,
            "tick": self.now,
            "algoritma": self.dispatch_algo,
            "dispatch_algo": self.dispatch_algo,
            "sort_algo": self.sort_algo,
            "route_algo": self.route_algo,
            "bekleyen": len(self.pending),
            "aktif": len(self._active),
            "tamamlanan": len(self.completed),
            "atanan": len(self._wait_times),
            "arac_sayisi": total_vehicles,
            "musait_arac": counts[MUSAIT],
            "yolda": counts[YOLDA],
            "mudahalede": counts[MUDAHALEDE],
            "donuste": counts[DONUSTE],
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
            "araclar": [v.to_dict() for v in self.vehicles],
            "bekleyen_ihbarlar": [dict(c) for c in self.pending],
            "aktif_ihbarlar": [
                {
                    **record["call"],
                    "arac_id": record["arac_id"],
                    "arac_durumu": vehicle_states[record["arac_id"]],
                    "atama_tick": record["atama_tick"],
                    "varis_tick": record["varis_tick"],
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
