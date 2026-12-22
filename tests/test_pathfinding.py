"""Üye 1 CSR graf, Binary Min-Heap, Dijkstra ve Haversine A* doğruluk testleri."""

from __future__ import annotations

import json
import math
import random
import unittest
from pathlib import Path

from python_app.c_bridge import (
    ASTAR,
    DIJKSTRA,
    CSRGraph,
    astar_csr,
    bench_pathfinding,
    dijkstra_csr,
    load_engine,
)

ROOT = Path(__file__).resolve().parents[1]
MAP_PATH = ROOT / "data" / "ankara_yenimahalle.json"


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


class PathfindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_engine()
        with MAP_PATH.open("r", encoding="utf-8") as f:
            cls.map_data = json.load(f)
        cls.map_dist_graph = CSRGraph(cls.map_data["nodes"], cls.map_data["edges"], weight_mode="distance_m", undirected=True)
        cls.map_time_graph = CSRGraph(cls.map_data["nodes"], cls.map_data["edges"], weight_mode="time_min", undirected=True)

    def test_hand_computed_small_graph(self):
        # 5 düğümlü küçük yönlü graf (enlem/boylam tutarlı, Haversine <= kenar ağırlığı)
        nodes = [
            {"id": 0, "lat": 39.900, "lon": 32.800},
            {"id": 1, "lat": 39.905, "lon": 32.800},
            {"id": 2, "lat": 39.900, "lon": 32.810},
            {"id": 3, "lat": 39.910, "lon": 32.810},
            {"id": 4, "lat": 39.915, "lon": 32.820},
        ]
        # Kenar ağırlıkları gerçek Haversine mesafesinin 1.2 katı veya daha büyük -> admissible
        raw_edges = [
            (0, 1, 1000.0),
            (0, 2, 1200.0),
            (1, 3, 1500.0),
            (2, 3, 1400.0),
            (1, 2, 1100.0),
            (3, 4, 1500.0),
            (2, 4, 4000.0),
        ]
        edges = [{"u": u, "v": v, "mesafe_m": w} for u, v, w in raw_edges]
        graph = CSRGraph(nodes, edges, weight_mode="distance_m")

        # En kısa yol: 0 -> 1 -> 3 -> 4 = 1000 + 1500 + 1500 = 4000
        d_cost, d_path, d_vis = dijkstra_csr(graph, 0, 4)
        a_cost, a_path, a_vis = astar_csr(graph, 0, 4)
        self.assertAlmostEqual(d_cost, 4000.0, places=6)
        self.assertAlmostEqual(a_cost, 4000.0, places=6)
        self.assertEqual(d_path, [0, 1, 3, 4])
        self.assertEqual(a_path, [0, 1, 3, 4])
        self.assertLessEqual(a_vis, d_vis)

    def test_same_source_and_destination(self):
        d_cost, d_path, d_vis = dijkstra_csr(self.map_dist_graph, 10, 10)
        a_cost, a_path, a_vis = astar_csr(self.map_dist_graph, 10, 10)
        self.assertEqual(d_cost, 0.0)
        self.assertEqual(a_cost, 0.0)
        self.assertEqual(d_path, [10])
        self.assertEqual(a_path, [10])
        self.assertEqual(d_vis, 1)
        self.assertEqual(a_vis, 1)

    def test_unreachable_node(self):
        nodes = [
            {"id": 0, "lat": 39.90, "lon": 32.80},
            {"id": 1, "lat": 39.91, "lon": 32.81},
            {"id": 2, "lat": 39.92, "lon": 32.82},
        ]
        edges = [{"u": 0, "v": 1, "mesafe_m": 2000.0}]
        graph = CSRGraph(nodes, edges, weight_mode="distance_m")
        for fn in (dijkstra_csr, astar_csr):
            cost, path, vis = fn(graph, 0, 2)
            self.assertEqual(cost, -1.0)
            self.assertEqual(path, [])
            self.assertEqual(vis, 2)

    def test_yenimahalle_dijkstra_equals_astar_and_fewer_visited(self):
        rng = random.Random(317)
        n = self.map_dist_graph.n
        stations = [node["id"] for node in self.map_data["nodes"] if node["tip"] != "KAVSAK"]
        pairs = [(stations[i % len(stations)], rng.randrange(n)) for i in range(25)]

        strictly_fewer = 0
        reachable_count = 0
        for src, dst in pairs:
            d_cost, d_path, d_vis = dijkstra_csr(self.map_dist_graph, src, dst, return_visited_nodes=True)
            a_cost, a_path, a_vis = astar_csr(self.map_dist_graph, src, dst, return_visited_nodes=True)
            if d_cost < 0:
                self.assertEqual(a_cost, -1.0)
                continue
            reachable_count += 1
            self.assertAlmostEqual(d_cost, a_cost, places=4)
            self.assertEqual(d_path[0], src)
            self.assertEqual(d_path[-1], dst)
            self.assertEqual(a_path[0], src)
            self.assertEqual(a_path[-1], dst)
            self.assertLessEqual(len(a_vis), len(d_vis))
            if len(a_vis) < len(d_vis):
                strictly_fewer += 1

        self.assertGreater(reachable_count, 15)
        self.assertGreater(strictly_fewer, 10, "A* gerçek haritada çoğu sorguda daha az düğüm taramalı.")

    def test_yenimahalle_time_mode_optimality(self):
        src, dst = 0, 1034  # HASTANE -> POLIS
        d_cost, d_path, d_vis = dijkstra_csr(self.map_time_graph, src, dst)
        a_cost, a_path, a_vis = astar_csr(self.map_time_graph, src, dst)
        self.assertGreater(d_cost, 0.0)
        self.assertAlmostEqual(d_cost, a_cost, places=5)
        self.assertEqual(d_path[0], src)
        self.assertEqual(a_path[-1], dst)
        self.assertLessEqual(a_vis, d_vis)

    def test_bench_pathfinding(self):
        for algo in (DIJKSTRA, ASTAR):
            avg_ms, peak_mem, vis_cnt = bench_pathfinding(algo, self.map_dist_graph, 0, 1034, repeats=3)
            self.assertGreaterEqual(avg_ms, 0.0)
            self.assertGreater(peak_mem, 0)
            self.assertGreater(vis_cnt, 0)


if __name__ == "__main__":
    unittest.main()
