"""112 Acil Çağrı Simülatörü için birleşik C motoru ctypes köprüsü.

Üç C modülünü tek noktadan sunar:
  - Üye 3 (sorting.c)    : merge_sort, heap_sort, compute_scores, bench_sort
  - Üye 2 (dispatch.c)   : greedy_assign, knapsack_assign, bench_dispatch
  - Üye 1 (pathfinding.c): CSRGraph, dijkstra_csr, astar_csr, bench_pathfinding
"""

from __future__ import annotations

import ctypes
import math
import platform
from pathlib import Path
from typing import Iterable, Mapping, Sequence

GREEDY = 0
KNAPSACK_DP = 1
DIJKSTRA = 0
ASTAR = 1
LINEAR_SEARCH = 0
BINARY_SEARCH = 1
SORT_AND_BINARY_SEARCH = 2
CLOSED_EDGE_WEIGHT = 1e9


class Call(ctypes.Structure):
    """engine.h içindeki Call yapısının ctypes karşılığı."""

    _fields_ = [
        ("id", ctypes.c_int32),
        ("node_id", ctypes.c_int32),
        ("tur", ctypes.c_int32),
        ("oncelik", ctypes.c_int32),
        ("gelis_tick", ctypes.c_int32),
        ("puan", ctypes.c_double),
    ]


_ENGINE = None
_ROOT = Path(__file__).resolve().parents[1]
_TUR_TO_INT = {"SAĞLIK": 0, "SAGLIK": 0, "YANGIN": 1, "ASAYİŞ": 2, "ASAYIS": 2}


def _library_path() -> Path:
    system = platform.system()
    name = "engine.dll" if system == "Windows" else "libengine.dylib" if system == "Darwin" else "libengine.so"
    return _ROOT / "c_core" / name


def load_engine():
    """Motoru bir kez yükler ve tüm C imzalarını (sorting, dispatch, pathfinding) tanımlar."""
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    path = _library_path()
    if not path.exists():
        raise FileNotFoundError(
            f"C motoru bulunamadı: {path}. Önce `python python_app/build_engine.py` komutunu çalıştırın."
        )
    try:
        engine = ctypes.CDLL(str(path))
    except OSError as exc:
        raise OSError(f"C motoru yüklenemedi ({path}): {exc}") from exc

    # --- Üye 3: sorting.c ---
    engine.merge_sort_calls.argtypes = [ctypes.POINTER(Call), ctypes.c_int32]
    engine.merge_sort_calls.restype = None
    engine.heap_sort_calls.argtypes = [ctypes.POINTER(Call), ctypes.c_int32]
    engine.heap_sort_calls.restype = None
    engine.is_sorted_calls.argtypes = [ctypes.POINTER(Call), ctypes.c_int32]
    engine.is_sorted_calls.restype = ctypes.c_int32
    engine.compute_scores.argtypes = [
        ctypes.POINTER(Call), ctypes.c_int32, ctypes.c_int32, ctypes.c_double, ctypes.c_double
    ]
    engine.compute_scores.restype = None
    engine.bench_sort.argtypes = [ctypes.c_int32, ctypes.POINTER(Call), ctypes.c_int32, ctypes.c_int32]
    engine.bench_sort.restype = ctypes.c_double

    # --- Üye 2: dispatch.c ---
    assign_args = [
        ctypes.POINTER(Call),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_int32),
    ]
    engine.greedy_assign.argtypes = assign_args
    engine.greedy_assign.restype = ctypes.c_double
    engine.knapsack_assign.argtypes = assign_args
    engine.knapsack_assign.restype = ctypes.c_double
    engine.bench_dispatch.argtypes = [
        ctypes.c_int32,
        ctypes.POINTER(Call),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
    ]
    engine.bench_dispatch.restype = ctypes.c_double

    # --- Üye 1: pathfinding.c ---
    engine.dijkstra_csr.argtypes = [
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
    ]
    engine.dijkstra_csr.restype = ctypes.c_double

    engine.astar_csr.argtypes = [
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_double,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
    ]
    engine.astar_csr.restype = ctypes.c_double

    engine.bench_pathfinding.argtypes = [
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_double,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_uint64),
        ctypes.POINTER(ctypes.c_int32),
    ]
    engine.bench_pathfinding.restype = ctypes.c_double

    engine.dijkstra_all_csr.argtypes = [
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int32),
    ]
    engine.dijkstra_all_csr.restype = ctypes.c_int32

    # --- Arama: searching.c ---
    engine.linear_search_call_by_id.argtypes = [
        ctypes.POINTER(Call),
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_int32),
    ]
    engine.linear_search_call_by_id.restype = ctypes.c_int32

    engine.sort_calls_by_id.argtypes = [ctypes.POINTER(Call), ctypes.c_int32]
    engine.sort_calls_by_id.restype = None

    engine.is_sorted_calls_by_id.argtypes = [ctypes.POINTER(Call), ctypes.c_int32]
    engine.is_sorted_calls_by_id.restype = ctypes.c_int32

    engine.binary_search_call_by_id.argtypes = [
        ctypes.POINTER(Call),
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_int32),
    ]
    engine.binary_search_call_by_id.restype = ctypes.c_int32

    engine.bench_search.argtypes = [
        ctypes.c_int32,
        ctypes.POINTER(Call),
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_int32),
        ctypes.c_int32,
        ctypes.c_int32,
        ctypes.POINTER(ctypes.c_uint64),
    ]
    engine.bench_search.restype = ctypes.c_double

    _ENGINE = engine
    return engine


# ------------------------------------------------------------------ Üye 3: Sıralama
def _value(record: Mapping, key: str, default):
    return record.get(key, default)


def calls_to_array(calls: Iterable[Mapping]) -> ctypes.Array:
    """Sözlük kayıtlarını C Call dizisine dönüştürür."""
    items = list(calls)
    array_type = Call * len(items)
    result = array_type()
    for index, item in enumerate(items):
        tur_value = _value(item, "tur", 0)
        tur = _TUR_TO_INT.get(str(tur_value).upper(), tur_value) if isinstance(tur_value, str) else tur_value
        result[index] = Call(
            int(_value(item, "id", index)),
            int(_value(item, "node_id", 0)),
            int(tur),
            int(_value(item, "oncelik", 1)),
            int(_value(item, "gelis_tick", 0)),
            float(_value(item, "puan", 0.0)),
        )
    return result


def array_to_calls(array) -> list[dict]:
    """C Call dizisini Türkçe alan adlarıyla sözlük listesine dönüştürür."""
    return [
        {
            "id": int(item.id),
            "node_id": int(item.node_id),
            "tur": int(item.tur),
            "oncelik": int(item.oncelik),
            "gelis_tick": int(item.gelis_tick),
            "puan": float(item.puan),
        }
        for item in array
    ]


def _sort(calls: Iterable[Mapping], function: str) -> list[dict]:
    items = list(calls)
    arr = calls_to_array(items)
    getattr(load_engine(), function)(arr, len(items))
    return array_to_calls(arr)


def merge_sort(calls: Iterable[Mapping]) -> list[dict]:
    """Kayıtları puana göre azalan sırada kararlı sıralar."""
    return _sort(calls, "merge_sort_calls")


def heap_sort(calls: Iterable[Mapping]) -> list[dict]:
    """Kayıtları puana göre azalan sırada yerinde yığın sıralamasıyla dizer."""
    return _sort(calls, "heap_sort_calls")


def compute_scores(calls: Iterable[Mapping], now_tick: int, w1: float, w2: float) -> list[dict]:
    """Öncelik ve bekleme ağırlıklarından çağrı puanlarını hesaplar."""
    items = list(calls)
    arr = calls_to_array(items)
    load_engine().compute_scores(arr, len(items), now_tick, w1, w2)
    return array_to_calls(arr)


def bench_sort(algo: int, calls: Iterable[Mapping], repeats: int = 1) -> float:
    """C tarafındaki sıralama süresinin tekrarlar üzerinden ortalamasını döndürür (ms)."""
    items = list(calls)
    arr = calls_to_array(items)
    result = float(load_engine().bench_sort(algo, arr, len(items), repeats))
    if result < 0:
        raise ValueError("Benchmark parametreleri geçersiz veya C tarafında bellek ayrılamadı.")
    return result


# ------------------------------------------------------------------ Üye 2: Kaynak Atama
def _prepare_dispatch(calls: Sequence[Mapping], costs: Sequence[int], capacity: int):
    items = list(calls)
    cost_list = [int(c) for c in costs]
    if len(items) != len(cost_list):
        raise ValueError(f"İhbar sayısı ({len(items)}) ile maliyet sayısı ({len(cost_list)}) eşit olmalı.")
    if capacity < 0:
        raise ValueError("Kapasite negatif olamaz.")
    if any(c < 0 for c in cost_list):
        raise ValueError("Maliyetler negatif olamaz.")
    n = len(items)
    return n, calls_to_array(items), (ctypes.c_int32 * n)(*cost_list)


def _assign(function_name: str, calls: Sequence[Mapping], costs: Sequence[int], capacity: int) -> tuple[float, list[int]]:
    n, call_arr, cost_arr = _prepare_dispatch(calls, costs, capacity)
    selected = (ctypes.c_int32 * n)()
    total = float(getattr(load_engine(), function_name)(call_arr, cost_arr, n, int(capacity), selected))
    if total < 0:
        raise ValueError("Atama başarısız: geçersiz girdi veya C tarafında bellek ayrılamadı.")
    return total, [int(x) for x in selected]


def greedy_assign(calls: Sequence[Mapping], costs: Sequence[int], capacity: int) -> tuple[float, list[int]]:
    """Puan/maliyet oranına göre Greedy atama. (toplam_puan, seçim_listesi) döner."""
    return _assign("greedy_assign", calls, costs, capacity)


def knapsack_assign(calls: Sequence[Mapping], costs: Sequence[int], capacity: int) -> tuple[float, list[int]]:
    """0/1 Knapsack DP ile optimal atama. (toplam_puan, seçim_listesi) döner."""
    return _assign("knapsack_assign", calls, costs, capacity)


def bench_dispatch(algo: int, calls: Sequence[Mapping], costs: Sequence[int],
                   capacity: int, repeats: int = 1) -> float:
    """C içinde ölçülen ortalama atama süresi (ms). algo: 0=Greedy, 1=DP."""
    if algo not in (GREEDY, KNAPSACK_DP):
        raise ValueError("algo 0 (Greedy) veya 1 (DP) olmalı.")
    if repeats <= 0:
        raise ValueError("repeats pozitif olmalı.")
    n, call_arr, cost_arr = _prepare_dispatch(calls, costs, capacity)
    result = float(load_engine().bench_dispatch(algo, call_arr, cost_arr, n, int(capacity), int(repeats)))
    if result < 0:
        raise ValueError("Benchmark başarısız: geçersiz girdi veya C tarafında bellek ayrılamadı.")
    return result


# ------------------------------------------------------------------ Üye 1: Rota ve Graf
class CSRGraph:
    """Harita düğüm/kenar listelerinden C uyumlu CSR dizilerini oluşturur ve önbellekte tutar."""

    def __init__(
        self,
        nodes: Sequence[Mapping],
        edges: Sequence[Mapping],
        weight_mode: str = "distance_m",
        undirected: bool = False,
    ):
        self.n = len(nodes)
        self.weight_mode = weight_mode
        lat_list = [0.0] * self.n
        lon_list = [0.0] * self.n
        for node in nodes:
            idx = int(node["id"])
            if 0 <= idx < self.n:
                lat_list[idx] = float(node.get("lat", 0.0))
                lon_list[idx] = float(node.get("lon", 0.0))

        adj_maps: list[dict[int, float]] = [{} for _ in range(self.n)]
        # Paralel bağlantılarda isim de en düşük maliyetli kenara ait olmalı.
        names = [{} for _ in range(self.n)]
        max_speed_kmh = 50.0
        for edge in edges:
            u = int(edge["u"])
            v = int(edge["v"])
            if not (0 <= u < self.n and 0 <= v < self.n):
                continue
            dist_m = float(edge.get("mesafe_m", edge.get("weight", 1.0)))
            speed_kmh = float(edge.get("hiz_kmh", 50.0))
            traffic = float(edge.get("trafik", 1.0))
            if "time_s" in edge and "mesafe_m" not in edge:
                time_s = float(edge["time_s"])
                if time_s > 1e-6 and dist_m > 0.0:
                    implied_kmh = (dist_m / time_s) * 3.6
                    if implied_kmh > speed_kmh:
                        speed_kmh = implied_kmh
            if speed_kmh > max_speed_kmh:
                max_speed_kmh = speed_kmh
            if weight_mode == "time_min":
                if "time_s" in edge and "mesafe_m" not in edge:
                    weight = max(1e-6, float(edge["time_s"]) / 60.0)
                else:
                    weight = max(1e-6, (dist_m / (speed_kmh * 1000.0 / 60.0)) * traffic)
            elif weight_mode == "distance_m":
                weight = max(0.0, dist_m)
            else:
                raise ValueError(f"Bilinmeyen weight_mode: {weight_mode}")
            name = (edge.get("name") or "").strip()
            prev_uv = adj_maps[u].get(v)
            if prev_uv is None or weight < prev_uv:
                adj_maps[u][v] = weight
                names[u][v] = name
            if undirected or edge.get("oneway") is False:
                prev_vu = adj_maps[v].get(u)
                if prev_vu is None or weight < prev_vu:
                    adj_maps[v][u] = weight
                    names[v][u] = name

        row_ptr = [0] * (self.n + 1)
        col_idx: list[int] = []
        weights: list[float] = []
        edge_index: dict[tuple[int, int], int] = {}
        for u in range(self.n):
            row_ptr[u] = len(col_idx)
            for v, weight in adj_maps[u].items():
                edge_index[(u, v)] = len(col_idx)
                col_idx.append(v)
                weights.append(weight)
        row_ptr[self.n] = len(col_idx)

        self.m = len(col_idx)
        # Her kenar için h(u,v) <= w(u,v). Yuvarlanmış mesafeleri de kapsar.
        scale = 1.0 if weight_mode == "distance_m" else 60.0 / (max_speed_kmh * 1000.0)
        for (u, v), idx in edge_index.items():
            a, b = math.radians(lat_list[u]), math.radians(lat_list[v])
            dlon = math.radians(lon_list[v] - lon_list[u])
            h = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(dlon / 2) ** 2
            meters = 12742000.0 * math.asin(min(1.0, math.sqrt(h)))
            if meters > 0:
                scale = min(scale, weights[idx] / meters)
        self._base_scale = self.heuristic_scale = scale * (1 - 1e-8)
        self._base_weights = list(weights)
        self.traffic_factor = 1.0
        self._peak_edges = {}
        self._edge_index = edge_index
        self._edge_names = [names[u][v] for u, v in edge_index]
        self._incoming = None
        self._modified_edges: dict[tuple[int, int], float] = {}
        self.row_ptr = (ctypes.c_int32 * (self.n + 1))(*row_ptr)
        self.col_idx = (ctypes.c_int32 * self.m)(*col_idx)
        self.weights = (ctypes.c_double * self.m)(*weights)
        self.lat = (ctypes.c_double * self.n)(*lat_list)
        self.lon = (ctypes.c_double * self.n)(*lon_list)
        self._path_buf = (ctypes.c_int32 * max(1, self.n))()
        self._visited_buf = (ctypes.c_int32 * max(1, self.n))()
        self._dist_all_buf = (ctypes.c_double * max(1, self.n))()

    def edge_name(self, u, v):
        return self._edge_names[self._edge_index[u, v]]

    def incoming_to(self, v):
        # Yalnız haritada koridor seçildiğinde ters komşuluk gerekir.
        if self._incoming is None:
            incoming = [[] for _ in range(self.n)]
            for a, b in self._edge_index:
                incoming[b].append(a)
            self._incoming = incoming
        return self._incoming[v]

    def edge_weight(self, u, v):
        return self.weights[self._edge_index[u, v]]

    def has_edge(self, u: int, v: int) -> bool:
        return (int(u), int(v)) in self._edge_index

    def neighbors_of(self, u: int) -> list[int]:
        u = int(u)
        if not (0 <= u < self.n):
            return []
        start = self.row_ptr[u]
        end = self.row_ptr[u + 1]
        return self.col_idx[start:end]

    def configure_traffic(self, edges):
        main = {"primary", "secondary", "trunk", "motorway", "tertiary"}
        self._peak_edges = {}
        for edge in edges:
            if str(edge.get("highway", "")).split("_")[0] not in main:
                continue
            u, v = int(edge["u"]), int(edge["v"])
            for pair in ((u, v), (v, u)):
                if pair in self._edge_index:
                    self._peak_edges[pair] = self._edge_index[pair]

    def set_peak_factor(self, factor):
        if factor == self.traffic_factor:
            return ()
        self.traffic_factor = factor
        for pair, idx in self._peak_edges.items():
            manual = self._modified_edges.get(pair, 1.0)
            if manual > 0:
                self.weights[idx] = self._base_weights[idx] * factor * manual
        return self._peak_edges.keys()

    def _current_base(self, pair, idx):
        return self._base_weights[idx] * (self.traffic_factor if pair in self._peak_edges else 1.0)

    def set_edge_multiplier(
        self, u: int, v: int, multiplier: float, bidirectional: bool = True
    ) -> list[tuple[int, int]]:
        """Kenar ağırlığını sıfır kopyayla O(1) sürede yerinde günceller.

        multiplier <= 0 -> kapalı yol (CLOSED_EDGE_WEIGHT)
        multiplier == 1 -> orijinal ağırlığa döner
        multiplier > 1  -> trafik çarpanı (ör. 3.0x yoğun trafik)
        """
        u, v = int(u), int(v)
        mult = float(multiplier)
        pairs = [(u, v), (v, u)] if bidirectional and u != v else [(u, v)]
        updated: list[tuple[int, int]] = []
        for a, b in pairs:
            idx = self._edge_index.get((a, b))
            if idx is None:
                continue
            if mult <= 0.0:
                self.weights[idx] = CLOSED_EDGE_WEIGHT
                self._modified_edges[(a, b)] = 0.0
            elif abs(mult - 1.0) <= 1e-9:
                self.weights[idx] = self._current_base((a, b), idx)
                self._modified_edges.pop((a, b), None)
            else:
                self.weights[idx] = self._current_base((a, b), idx) * mult
                self._modified_edges[(a, b)] = mult
            if 0 < mult < 1:
                self.heuristic_scale = min(self.heuristic_scale, self._base_scale * mult)
            updated.append((a, b))
        return updated

    def reset_all_edges(self) -> int:
        """Değiştirilmiş tüm kenar ağırlıklarını O(|değişen|) sürede sıfırlar."""
        count = len(self._modified_edges)
        for (a, b) in list(self._modified_edges):
            idx = self._edge_index.get((a, b))
            if idx is not None:
                self.weights[idx] = self._current_base((a, b), idx)
        self._modified_edges.clear()
        self.heuristic_scale = self._base_scale
        return count


def dijkstra_csr(
    graph: CSRGraph,
    src: int,
    dst: int,
    return_visited_nodes: bool = False,
) -> tuple[float, list[int], int | list[int]]:
    """CSR graf üzerinde C Dijkstra. (maliyet, yol, taranan_sayisi_veya_listesi) döner."""
    n = graph.n
    path_buf = graph._path_buf
    path_len = ctypes.c_int32(0)
    visited_buf = graph._visited_buf if return_visited_nodes else None
    visited_count = ctypes.c_int32(0)
    cost = float(
        load_engine().dijkstra_csr(
            graph.row_ptr,
            graph.col_idx,
            graph.weights,
            n,
            int(src),
            int(dst),
            path_buf,
            ctypes.byref(path_len),
            visited_buf,
            ctypes.byref(visited_count),
        )
    )
    path = path_buf[: path_len.value]
    if return_visited_nodes:
        visited = visited_buf[: visited_count.value]
        return cost, path, visited
    return cost, path, int(visited_count.value)


def astar_csr(
    graph: CSRGraph,
    src: int,
    dst: int,
    return_visited_nodes: bool = False,
    heuristic_scale: float | None = None,
) -> tuple[float, list[int], int | list[int]]:
    """CSR graf üzerinde C Haversine A*. (maliyet, yol, taranan_sayisi_veya_listesi) döner."""
    n = graph.n
    scale = graph.heuristic_scale if heuristic_scale is None else float(heuristic_scale)
    path_buf = graph._path_buf
    path_len = ctypes.c_int32(0)
    visited_buf = graph._visited_buf if return_visited_nodes else None
    visited_count = ctypes.c_int32(0)
    cost = float(
        load_engine().astar_csr(
            graph.row_ptr,
            graph.col_idx,
            graph.weights,
            graph.lat,
            graph.lon,
            scale,
            n,
            int(src),
            int(dst),
            path_buf,
            ctypes.byref(path_len),
            visited_buf,
            ctypes.byref(visited_count),
        )
    )
    path = path_buf[: path_len.value]
    if return_visited_nodes:
        visited = visited_buf[: visited_count.value]
        return cost, path, visited
    return cost, path, int(visited_count.value)


def bench_pathfinding(
    algo: int,
    graph: CSRGraph,
    src: int,
    dst: int,
    repeats: int = 1,
    heuristic_scale: float | None = None,
) -> tuple[float, int, int]:
    """C içinde ölçülen ortalama süre (ms), tepe çalışma belleği (byte) ve taranan düğüm sayısı."""
    if algo not in (DIJKSTRA, ASTAR):
        raise ValueError("algo 0 (Dijkstra) veya 1 (A*) olmalı.")
    if repeats <= 0:
        raise ValueError("repeats pozitif olmalı.")
    scale = graph.heuristic_scale if heuristic_scale is None else float(heuristic_scale)
    peak_mem = ctypes.c_uint64(0)
    visited_count = ctypes.c_int32(0)
    avg_ms = float(
        load_engine().bench_pathfinding(
            algo,
            graph.row_ptr,
            graph.col_idx,
            graph.weights,
            graph.lat,
            graph.lon,
            scale,
            graph.n,
            int(src),
            int(dst),
            int(repeats),
            ctypes.byref(peak_mem),
            ctypes.byref(visited_count),
        )
    )
    if avg_ms < 0:
        raise ValueError("Pathfinding benchmark başarısız: geçersiz parametre veya bellek hatası.")
    return avg_ms, int(peak_mem.value), int(visited_count.value)


def dijkstra_all_csr(graph: CSRGraph, src: int) -> tuple[list[float], int]:
    """Tek kaynaktan tüm düğümlere C Dijkstra uzaklık dizisini ve taranan düğüm sayısını döndürür."""
    visited_count = ctypes.c_int32(0)
    rc = int(
        load_engine().dijkstra_all_csr(
            graph.row_ptr,
            graph.col_idx,
            graph.weights,
            graph.n,
            int(src),
            graph._dist_all_buf,
            ctypes.byref(visited_count),
        )
    )
    if rc < 0:
        raise ValueError(f"dijkstra_all_csr başarısız (src={src}, n={graph.n}).")
    return graph._dist_all_buf[: graph.n], int(visited_count.value)


# ------------------------------------------------------------------ Çağrı Arama (Linear vs Binary Search)
def sort_calls_by_id(calls: Iterable[Mapping]) -> list[dict]:
    """Kayıtları C çekirdeğinde ID alanına göre artan sırada yerinde sıralar."""
    items = list(calls)
    arr = calls_to_array(items)
    load_engine().sort_calls_by_id(arr, len(items))
    return array_to_calls(arr)


def is_sorted_calls_by_id(calls: Iterable[Mapping]) -> bool:
    items = list(calls)
    arr = calls_to_array(items)
    return bool(load_engine().is_sorted_calls_by_id(arr, len(items)))


def _checked_id(value):
    value = int(value)
    if not -(2**31) <= value < 2**31:
        raise ValueError("Çağrı numarası 32 bit sınırını aşıyor.")
    return value


def linear_search_call(calls: Sequence[Mapping], target_id: int) -> tuple[int, dict | None, int]:
    """Sırasız çağrı listesinde C Linear Search ile ID arar. (indeks, kayıt, adım_sayısı) döner."""
    items = list(calls)
    arr = calls_to_array(items)
    steps = ctypes.c_int32(0)
    idx = int(load_engine().linear_search_call_by_id(arr, len(items), _checked_id(target_id), ctypes.byref(steps)))
    matched = dict(items[idx]) if 0 <= idx < len(items) else None
    return idx, matched, int(steps.value)


def binary_search_call(sorted_calls: Sequence[Mapping], target_id: int) -> tuple[int, dict | None, int]:
    """ID'ye göre artan sıralı çağrı listesinde C Binary Search ile ID arar. (indeks, kayıt, adım_sayısı) döner."""
    items = list(sorted_calls)
    arr = calls_to_array(items)
    steps = ctypes.c_int32(0)
    idx = int(load_engine().binary_search_call_by_id(arr, len(items), _checked_id(target_id), ctypes.byref(steps)))
    matched = dict(items[idx]) if 0 <= idx < len(items) else None
    return idx, matched, int(steps.value)


def compare_search_call(calls: Sequence[Mapping], target_id: int) -> dict:
    """Aynı çağrı kümesinde C Linear Search ve C Binary Search adım/süre karşılaştırması yapar."""
    items = list(calls)
    n = len(items)
    if n == 0:
        return {
            "found": False,
            "call": None,
            "n": 0,
            "linear_steps": 0,
            "binary_steps": 0,
            "linear_ms": 0.0,
            "binary_ms": 0.0,
        }
    engine = load_engine()
    raw_arr = calls_to_array(items)
    sorted_arr = calls_to_array(items)
    engine.sort_calls_by_id(sorted_arr, n)

    q_arr = (ctypes.c_int32 * 1)(_checked_id(target_id))
    lin_steps = ctypes.c_int32(0)
    bin_steps = ctypes.c_int32(0)

    lin_idx = int(engine.linear_search_call_by_id(raw_arr, n, _checked_id(target_id), ctypes.byref(lin_steps)))
    bin_idx = int(engine.binary_search_call_by_id(sorted_arr, n, _checked_id(target_id), ctypes.byref(bin_steps)))

    lin_ms = float(engine.bench_search(LINEAR_SEARCH, raw_arr, n, q_arr, 1, 25, None))
    bin_ms = float(engine.bench_search(BINARY_SEARCH, sorted_arr, n, q_arr, 1, 25, None))

    matched = None
    if 0 <= lin_idx < n:
        matched = dict(items[lin_idx])
    elif 0 <= bin_idx < n:
        matched = array_to_calls(sorted_arr)[bin_idx]

    return {
        "found": matched is not None,
        "call": matched,
        "n": n,
        "linear_steps": int(lin_steps.value),
        "binary_steps": int(bin_steps.value),
        "linear_ms": max(0.0, lin_ms),
        "binary_ms": max(0.0, bin_ms),
    }


def bench_search(
    algo: int,
    calls: Sequence[Mapping],
    query_ids: Sequence[int],
    repeats: int = 1,
) -> tuple[float, int]:
    """C çekirdeğinde toplu arama süresini (ms) ve tek tur toplam karşılaştırma adımını döndürür."""
    if algo not in (LINEAR_SEARCH, BINARY_SEARCH, SORT_AND_BINARY_SEARCH):
        raise ValueError("algo 0 (Linear), 1 (Binary) veya 2 (Sort+Binary) olmalı.")
    if repeats <= 0:
        raise ValueError("repeats pozitif olmalı.")
    items = list(calls)
    queries = [int(q) for q in query_ids]
    n = len(items)
    qn = len(queries)
    call_arr = calls_to_array(items)
    if algo == BINARY_SEARCH and n > 1:
        load_engine().sort_calls_by_id(call_arr, n)
    q_arr = (ctypes.c_int32 * max(1, qn))(*queries) if qn > 0 else (ctypes.c_int32 * 1)(0)
    total_steps = ctypes.c_uint64(0)
    avg_ms = float(
        load_engine().bench_search(
            int(algo),
            call_arr,
            n,
            q_arr,
            qn,
            int(repeats),
            ctypes.byref(total_steps),
        )
    )
    if avg_ms < 0:
        raise ValueError("Arama benchmark başarısız: geçersiz parametre veya bellek hatası.")
    return avg_ms, int(total_steps.value)
