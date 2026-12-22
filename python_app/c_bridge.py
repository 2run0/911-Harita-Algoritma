"""112 Acil Çağrı Simülatörü için birleşik C motoru ctypes köprüsü.

Üç C modülünü tek noktadan sunar:
  - Üye 3 (sorting.c)    : merge_sort, heap_sort, compute_scores, bench_sort
  - Üye 2 (dispatch.c)   : greedy_assign, knapsack_assign, bench_dispatch
  - Üye 1 (pathfinding.c): CSRGraph, dijkstra_csr, astar_csr, bench_pathfinding
"""

from __future__ import annotations

import ctypes
import platform
from pathlib import Path
from typing import Iterable, Mapping, Sequence

GREEDY = 0
KNAPSACK_DP = 1
DIJKSTRA = 0
ASTAR = 1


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

        adj: list[list[tuple[int, float]]] = [[] for _ in range(self.n)]
        max_speed_kmh = 50.0
        for edge in edges:
            u = int(edge["u"])
            v = int(edge["v"])
            if not (0 <= u < self.n and 0 <= v < self.n):
                continue
            dist_m = float(edge.get("mesafe_m", edge.get("weight", 1.0)))
            speed_kmh = float(edge.get("hiz_kmh", 50.0))
            traffic = float(edge.get("trafik", 1.0))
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
            adj[u].append((v, weight))
            if undirected or edge.get("oneway") is False:
                adj[v].append((u, weight))

        row_ptr = [0] * (self.n + 1)
        col_idx: list[int] = []
        weights: list[float] = []
        for u in range(self.n):
            row_ptr[u] = len(col_idx)
            for v, weight in adj[u]:
                col_idx.append(v)
                weights.append(weight)
        row_ptr[self.n] = len(col_idx)

        self.m = len(col_idx)
        self.heuristic_scale = 1.0 if weight_mode == "distance_m" else 60.0 / (max_speed_kmh * 1000.0)
        self.row_ptr = (ctypes.c_int32 * (self.n + 1))(*row_ptr)
        self.col_idx = (ctypes.c_int32 * self.m)(*col_idx)
        self.weights = (ctypes.c_double * self.m)(*weights)
        self.lat = (ctypes.c_double * self.n)(*lat_list)
        self.lon = (ctypes.c_double * self.n)(*lon_list)


def dijkstra_csr(
    graph: CSRGraph,
    src: int,
    dst: int,
    return_visited_nodes: bool = False,
) -> tuple[float, list[int], int | list[int]]:
    """CSR graf üzerinde C Dijkstra. (maliyet, yol, taranan_sayisi_veya_listesi) döner."""
    n = graph.n
    path_buf = (ctypes.c_int32 * n)()
    path_len = ctypes.c_int32(0)
    visited_buf = (ctypes.c_int32 * n)() if return_visited_nodes else None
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
    path = [int(path_buf[i]) for i in range(path_len.value)]
    if return_visited_nodes:
        visited = [int(visited_buf[i]) for i in range(visited_count.value)]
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
    path_buf = (ctypes.c_int32 * n)()
    path_len = ctypes.c_int32(0)
    visited_buf = (ctypes.c_int32 * n)() if return_visited_nodes else None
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
    path = [int(path_buf[i]) for i in range(path_len.value)]
    if return_visited_nodes:
        visited = [int(visited_buf[i]) for i in range(visited_count.value)]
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
