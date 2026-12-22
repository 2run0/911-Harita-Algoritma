"""Kriz ve performans ölçümlerinin arka plan görevleri."""
from __future__ import annotations

import ctypes
import random
import tracemalloc
from PyQt6.QtCore import QThread, pyqtSignal
from python_app import experiment_inputs as experiments
from python_app.analysis_charts import number
from python_app.c_bridge import (
    ASTAR, BINARY_SEARCH, CSRGraph, Call, DIJKSTRA, GREEDY, KNAPSACK_DP, LINEAR_SEARCH,
    SORT_AND_BINARY_SEARCH, bench_dispatch, bench_pathfinding, bench_search, bench_sort,
    dijkstra_csr, greedy_assign, heap_sort, knapsack_assign, load_engine, merge_sort,
)
from python_app.scenarios import AB_MODES, run_crisis_ab_comparison
from python_app.ui_theme import BOYUTLAR_BENCHMARK, BOYUTLAR_DISPATCH


class BenchmarkWorker(QThread):
    """4 C11 algoritma çiftinden seçileni arka planda ölçer (Sıralama, Rota, Atama, Arama)."""

    progress = pyqtSignal(int)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, suite_key: str, map_data: dict, parent=None, distribution="random"):
        self.distribution = distribution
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
        durations = [[], []]
        memory = [[], []]
        call_bytes = ctypes.sizeof(Call)
        algorithms = ((0, merge_sort), (1, heap_sort))
        total = len(BOYUTLAR_BENCHMARK) * 2
        done = 0
        for n in BOYUTLAR_BENCHMARK:
            source = experiments.ihbar_uret(n, distribution=self.distribution)
            for algo, sorter in algorithms:
                tracemalloc.start()
                try:
                    ordered = sorter(source)
                    _, peak = tracemalloc.get_traced_memory()
                    del ordered
                finally:
                    tracemalloc.stop()
                elapsed, _ = experiments.measure(bench_sort, algo, source, repeats=experiments.sort_repeats(n))
                durations[algo].append(elapsed)
                c_extra = n * call_bytes if algo == 0 else 0
                memory[algo].append((peak + c_extra) / (1024.0 * 1024.0))
                done += 1
                self.progress.emit(int(done * 100 / total))
        return {
            "suite": "sort",
            "distribution": experiments.DISTRIBUTIONS[self.distribution],
            "xs": list(BOYUTLAR_BENCHMARK),
            "series_a": durations[0],
            "series_b": durations[1],
            "memory_a": memory[0], "memory_b": memory[1],
            "memory_note": "Tahmini bellek · Python tepe tahsisi ve C tamponu",
            "bar_a": memory[0],
            "bar_b": memory[1],
            "label_a": "Merge Sort (Kararlı)",
            "label_b": "Heap Sort (Yerinde)",
            "summary": (
                f"{experiments.DISTRIBUTIONS[self.distribution]} · 50.000 çağrı · Merge Sort: {number(durations[0][-1], 3)} ms ({number(memory[0][-1], 2)} MiB)  │  "
                f"Heap Sort: {number(durations[1][-1], 3)} ms ({number(memory[1][-1], 2)} MiB)"
            ),
        }

    def _run_route_suite(self) -> dict:
        nodes = self.map_data["nodes"]
        edges = self.map_data["edges"]
        graph = CSRGraph(nodes, edges, weight_mode="distance_m", undirected=not any("oneway" in e for e in edges))
        rng = random.Random(317)
        n = graph.n
        if n < 2:
            raise ValueError("Rota karşılaştırması için en az iki kavşak gerekli.")
        pairs = []
        if n > 25233 and dijkstra_csr(graph, 4056, 25233)[0] >= 0:
            pairs.append((4056, 25233))
        for _ in range(10):
            u, v = rng.sample(range(n), 2)
            if (u, v) not in pairs and dijkstra_csr(graph, u, v)[0] >= 0:
                pairs.append((u, v))
        if not pairs:
            raise ValueError("Ulaşılabilir rota bulunamadı.")
        labels = []
        d_ms_list, a_ms_list = [], []
        d_vis_list, a_vis_list = [], []
        d_memory, a_memory = [], []
        for idx, (u, v) in enumerate(pairs, start=1):
            d_ms, _, d_bytes, d_vis = experiments.measure(bench_pathfinding, DIJKSTRA, graph, u, v, repeats=10)
            a_ms, _, a_bytes, a_vis = experiments.measure(bench_pathfinding, ASTAR, graph, u, v, repeats=10)
            d_memory.append(d_bytes / 1024)
            a_memory.append(a_bytes / 1024)
            labels.append(str(idx))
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
            "node_count": n,
            "memory_a": d_memory, "memory_b": a_memory,
            "memory_note": "C çalışma belleği · Grafın kendisi hariç",
            "labels": labels,
            "series_a": d_ms_list,
            "series_b": a_ms_list,
            "bar_a": d_vis_list,
            "bar_b": a_vis_list,
            "label_a": "Dijkstra (CSR + Min-Heap)",
            "label_b": "A* (Haversine Sezgisel)",
            "summary": (
                f"{number(n)} düğüm · {len(pairs)} rota ortalaması · Dijkstra: {number(avg_d, 2)} ms  │  "
                f"A*: {number(avg_a, 2)} ms (%{number(red, 1)} daha az taranan düğüm)"
            ),
        }

    def _run_dispatch_suite(self) -> dict:
        g_ms_list, d_ms_list = [], []
        gaps = []
        g_memory, dp_memory = [], []
        label, generate = {
            "random": ("Rastgele", experiments.generate_random_scenario),
            "trap": ("Greedy tuzağı", experiments.generate_greedy_trap_scenario),
        }[self.distribution]
        for idx, n in enumerate(BOYUTLAR_DISPATCH, start=1):
            calls, costs, cap = generate(n, 2026 + n)
            reps = experiments.dispatch_repeats(n)
            g_val, _ = greedy_assign(calls, costs, cap)
            d_val, _ = knapsack_assign(calls, costs, cap)
            gap = ((d_val - g_val) / d_val * 100.0) if d_val > 0 else 0.0
            g_ms_list.append(experiments.measure(bench_dispatch, GREEDY, calls, costs, cap, repeats=reps)[0])
            d_ms_list.append(experiments.measure(bench_dispatch, KNAPSACK_DP, calls, costs, cap, repeats=reps)[0])
            gaps.append(gap)
            g_memory.append(16 * n / 1024)
            dp_memory.append((cap + 1) * (8 + n) / 1024)
            self.progress.emit(int(idx * 100 / len(BOYUTLAR_DISPATCH)))
        peak = gaps.index(max(gaps))
        return {
            "suite": "dispatch",
            "distribution": label,
            "xs": list(BOYUTLAR_DISPATCH),
            "series_a": g_ms_list,
            "series_b": d_ms_list,
            "memory_a": g_memory, "memory_b": dp_memory,
            "memory_note": "Teorik ek bellek · Greedy dizileri ve Knapsack tablosu",
            "bar_a": gaps,
            "label_a": "Greedy — O(n log n)",
            "label_b": "0/1 Knapsack DP — O(n·W)",
            "summary": (
                f"{label} · 1.000 çağrı · Greedy {number(g_ms_list[-1], 3)} ms · DP {number(d_ms_list[-1], 3)} ms\n"
                f"1.000 çağrıda fark %{number(gaps[-1], 2)} · En yüksek fark %{number(gaps[peak], 2)} "
                f"({BOYUTLAR_DISPATCH[peak]} çağrı)"
            ),
        }

    def _run_search_suite(self) -> dict:
        lin_ms_list, bin_ms_list = [], []
        lin_steps_list, bin_steps_list = [], []
        full_ms = []
        q_count = experiments.QUERY_COUNT
        for idx, n in enumerate(BOYUTLAR_BENCHMARK, start=1):
            calls, queries = experiments.veri_uret(n, q_count, 2026 + n)
            reps = experiments.search_repeats(n)
            l_ms, _, l_st = experiments.measure(bench_search, LINEAR_SEARCH, calls, queries, repeats=reps)
            b_ms, _, b_st = experiments.measure(bench_search, BINARY_SEARCH, calls, queries, repeats=reps)
            combined, _, _ = experiments.measure(bench_search, SORT_AND_BINARY_SEARCH, calls, queries, repeats=reps)
            full_ms.append(max(1e-4, combined))
            lin_ms_list.append(max(1e-4, l_ms))
            bin_ms_list.append(max(1e-4, b_ms))
            lin_steps_list.append(l_st / float(q_count))
            bin_steps_list.append(b_st / float(q_count))
            self.progress.emit(int(idx * 100 / len(BOYUTLAR_BENCHMARK)))
        return {
            "suite": "search",
            "xs": list(BOYUTLAR_BENCHMARK),
            "series_a": lin_ms_list,
            "series_b": bin_ms_list,
            "series_full": full_ms,
            "memory_a": [0] * len(full_ms), "memory_b": [0] * len(full_ms),
            "copy_kib": [n * ctypes.sizeof(Call) / 1024 for n in BOYUTLAR_BENCHMARK],
            "memory_note": "Aramalar ek dizi ayırmaz. Sırala + ara için kopya ayrı gösterilir.",
            "bar_a": lin_steps_list,
            "bar_b": bin_steps_list,
            "label_a": "Linear Search — O(n)",
            "label_b": "Binary Search — O(log n)",
            "summary": (
                f"50.000 kayıt · Doğrusal {number(lin_ms_list[-1], 2)} ms · "
                f"İkili {number(bin_ms_list[-1], 3)} ms · Sıralama dahil {number(full_ms[-1], 2)} ms"
            ),
        }


class CrisisABWorker(QThread):
    """Aynı afet senaryosunu arka planda iki C algoritma kombinasyonuyla koşturur."""

    progress = pyqtSignal(int)
    completed = pyqtSignal(dict)
    failed = pyqtSignal(str)

    def __init__(self, map_data: dict, scenario_key: str, mode: str, parent=None):
        super().__init__(parent)
        self.map_data = map_data
        self.scenario_key = scenario_key
        self.mode = mode

    def run(self):
        try:
            load_engine()
            report = run_crisis_ab_comparison(
                map_data=self.map_data,
                scenario_key=self.scenario_key,
                config_a=AB_MODES[self.mode][0],
                config_b=AB_MODES[self.mode][1],
                max_ticks=60,
                vehicles_per_station=1,
                budget_per_vehicle=12,
                seed=2026,
                progress_cb=self.progress.emit,
            )
            report["mode"] = self.mode
            self.completed.emit(report)
        except Exception as exc:
            self.failed.emit(str(exc))
