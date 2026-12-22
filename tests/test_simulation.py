"""Üye 2 tick tabanlı simülasyon motoru ve tüm algoritma kombinasyonları testleri."""

from __future__ import annotations

import gzip
import itertools
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from python_app.simulation import (
    DEFAULT_MAP,
    DONUSTE,
    GECISLER,
    MUDAHALEDE,
    MUSAIT,
    YOLDA,
    SimulationEngine,
    load_map,
)

ROOT = Path(__file__).resolve().parents[1]
MAP_PATH = ROOT / "data" / "ankara_yenimahalle.json"
FULL_CYCLE = [YOLDA, MUDAHALEDE, DONUSTE, MUSAIT]
MAX_TICKS = 600


def run_scenario(dispatch_algo: str = "greedy", sort_algo: str = "merge", route_algo: str = "astar"):
    """Yoğun başlangıç + periyodik yeni ihbarlar; kuyruk eriyene kadar (en az 60 tick) koşar."""
    engine = SimulationEngine(
        map_path=MAP_PATH,
        dispatch_algo=dispatch_algo,
        sort_algo=sort_algo,
        route_algo=route_algo,
        vehicles_per_station=3,
        seed=2026,
    )
    for tur in (0, 1, 2):
        for _ in range(6):
            engine.add_call(engine.rng.choice(engine._node_ids), tur, engine.rng.randint(1, 5))
    pending_history = [len(engine.pending)]
    invariant_errors = []
    saw_route_nodes = False
    saw_visited_nodes = False
    while engine.now < MAX_TICKS:
        if engine.now in (10, 20, 30, 40):
            engine.add_random_calls(4)
        engine.tick()
        pending_history.append(len(engine.pending))
        invariant_errors.extend(check_invariants(engine))
        for v in engine.vehicles:
            if v.durum == YOLDA and len(v.route_nodes) >= 2:
                saw_route_nodes = True
            if v.durum == YOLDA and len(v.visited_nodes) >= 1:
                saw_visited_nodes = True
        if engine.now >= 60 and engine.is_idle():
            break
    return engine, pending_history, invariant_errors, saw_route_nodes, saw_visited_nodes


def check_invariants(engine: SimulationEngine) -> list[str]:
    errors = []
    active_ids = {c["id"] for c in engine.get_state()["aktif_ihbarlar"]}
    for v in engine.vehicles:
        if v.durum == MUSAIT:
            if v.atanan_ihbar_id is not None or v.kalan_sure != 0 or v.mevcut_node_id != v.merkez_node_id:
                errors.append(f"t={engine.now} araç {v.id}: MUSAIT tutarsız {v}")
        else:
            if v.kalan_sure < 1:
                errors.append(f"t={engine.now} araç {v.id}: {v.durum} ama kalan_sure={v.kalan_sure}")
            if v.durum in (YOLDA, MUDAHALEDE) and v.atanan_ihbar_id not in active_ids:
                errors.append(f"t={engine.now} araç {v.id}: aktif ihbar kaydı yok")
            if v.durum == DONUSTE and v.atanan_ihbar_id is not None:
                errors.append(f"t={engine.now} araç {v.id}: dönüşte ihbar tutuyor")
    return errors


class SimulationSetupTests(unittest.TestCase):
    def test_default_map_is_ankara_merkez(self):
        self.assertEqual(DEFAULT_MAP.name, "ankara_merkez.json.gz")
        engine = SimulationEngine(vehicles_per_station=3)
        self.assertEqual(engine.map_path.resolve(), DEFAULT_MAP.resolve())
        self.assertEqual(engine.node_count, 42_325)
        self.assertEqual(len(engine.edges), 75_324)
        self.assertEqual(len(engine.stations[0]), 8)
        self.assertEqual(len(engine.stations[1]), 7)
        self.assertEqual(len(engine.stations[2]), 8)
        self.assertEqual(len(engine.vehicles), 23 * 3)

    def test_map_and_fleet_loaded_dynamically(self):
        data = load_map(MAP_PATH)
        engine = SimulationEngine(map_path=MAP_PATH, vehicles_per_station=3)
        self.assertEqual(engine.node_count, len(data["nodes"]))
        expected = {0: "HASTANE", 1: "ITFAIYE", 2: "POLIS"}
        for tur, tip in expected.items():
            station_ids = [n["id"] for n in data["nodes"] if n["tip"] == tip]
            self.assertEqual(engine.stations[tur], station_ids)
            fleet = [v for v in engine.vehicles if v.tur == tur]
            self.assertEqual(len(fleet), 3 * len(station_ids))
            for v in fleet:
                self.assertIn(v.merkez_node_id, station_ids)
                self.assertEqual(v.mevcut_node_id, v.merkez_node_id)
                self.assertEqual(v.durum, MUSAIT)
                self.assertIsNone(v.atanan_ihbar_id)
                self.assertEqual(v.kalan_sure, 0)
        self.assertEqual(len({v.id for v in engine.vehicles}), len(engine.vehicles))

    def test_gz_map_supported(self):
        small = {
            "nodes": [
                {"id": 0, "lat": 39.95, "lon": 32.80, "tip": "HASTANE"},
                {"id": 1, "lat": 39.96, "lon": 32.81, "tip": "KAVSAK"},
                {"id": 2, "lat": 39.97, "lon": 32.82, "tip": "ITFAIYE"},
                {"id": 3, "lat": 39.98, "lon": 32.83, "tip": "POLIS"},
            ],
            "edges": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "mini.json.gz"
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                json.dump(small, handle)
            engine = SimulationEngine(map_path=path, vehicles_per_station=2)
        self.assertEqual(engine.node_count, 4)
        self.assertEqual(engine.stations, {0: [0], 1: [2], 2: [3]})
        self.assertEqual(len(engine.vehicles), 6)

    def test_csr_routing_connected_and_exposes_route_nodes(self):
        engine = SimulationEngine(vehicles_per_station=1, route_algo="astar")
        target = 1034
        engine.add_call(target, 0, 5)
        engine.tick()
        state = engine.get_state()
        assigned = next(v for v in state["araclar"] if v["durum"] == YOLDA)
        self.assertEqual(assigned["route_nodes"][0], assigned["merkez_node_id"])
        self.assertEqual(assigned["route_nodes"][-1], target)
        self.assertGreater(len(assigned["route_nodes"]), 2)
        self.assertGreater(len(assigned["visited_nodes"]), 0)

    def test_pluggable_travel_time_fn(self):
        engine = SimulationEngine(vehicles_per_station=1)
        engine.set_travel_time_fn(lambda src, dst: 4)
        call = engine.add_call(engine.stations[0][0], 0, 3)
        engine.tick()
        vehicle = next(v for v in engine.vehicles if v.atanan_ihbar_id == call["id"])
        self.assertEqual((vehicle.durum, vehicle.kalan_sure), (YOLDA, 4))
        engine.run(4)
        self.assertEqual(vehicle.durum, MUDAHALEDE)
        engine.run(vehicle.kalan_sure)
        self.assertEqual((vehicle.durum, vehicle.kalan_sure), (DONUSTE, 4))
        engine.run(4)
        self.assertEqual(vehicle.durum, MUSAIT)
        self.assertTrue(engine.is_idle())

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            SimulationEngine(dispatch_algo="unknown")
        with self.assertRaises(ValueError):
            SimulationEngine(route_algo="bellman")
        engine = SimulationEngine()
        with self.assertRaises(ValueError):
            engine.add_call(engine.node_count + 10_000, 0, 3)

    def test_get_state_is_a_copy_and_json_serializable(self):
        engine = SimulationEngine()
        engine.add_call(100, 0, 3)
        engine.tick()
        state = engine.get_state()
        state["araclar"][0]["durum"] = "BOZUK"
        state["araclar"][0]["route_nodes"].clear()
        self.assertNotEqual(engine.vehicles[0].durum, "BOZUK")
        json.dumps(engine.get_state())

    def test_module_does_not_import_pyqt(self):
        code = "import sys, python_app.simulation; print('PyQt6' in sys.modules)"
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
        self.assertEqual(result.stdout.strip(), "False")

    def test_dynamic_road_closure_triggers_live_rerouting(self):
        engine = SimulationEngine(map_path=MAP_PATH, vehicles_per_station=1, route_algo="astar")
        target = 1034
        engine.add_call(target, 0, 5)
        engine.tick()
        vehicle = next(v for v in engine.vehicles if v.durum == YOLDA)
        self.assertGreaterEqual(len(vehicle.route_nodes), 4)

        # Aracın önündeki kenarı kapat -> canlı re-routing tetiklenmeli ve kapalı kenardan kaçınmalı
        blocked_u, blocked_v = vehicle.route_nodes[1], vehicle.route_nodes[2]
        rerouted = engine.set_road_state(blocked_u, blocked_v, 0.0, bidirectional=True, reroute_active=True)
        self.assertEqual(len(rerouted), 1)
        self.assertEqual(rerouted[0]["arac_id"], vehicle.id)
        new_segments = set(zip(vehicle.route_nodes, vehicle.route_nodes[1:]))
        self.assertNotIn((blocked_u, blocked_v), new_segments)
        self.assertNotIn((blocked_v, blocked_u), new_segments)

        # Simülasyon tam döngüyü hatasız tamamlamalı
        for _ in range(120):
            engine.tick()
            self.assertEqual(check_invariants(engine), [])
            if engine.is_idle():
                break
        self.assertTrue(engine.is_idle())
        self.assertEqual(len(engine.completed), 1)

    def test_disaster_scenarios_and_ab_comparison(self):
        from python_app.scenarios import apply_scenario_to_engine, run_crisis_ab_comparison

        data = load_map(MAP_PATH)
        engine = SimulationEngine(map_data=data, vehicles_per_station=2)
        outcome = apply_scenario_to_engine(engine, "deprem_merkez", seed=2026)
        self.assertGreater(len(outcome["added_calls"]), 20)
        self.assertEqual(len(engine.active_zones), 1)
        self.assertGreater(len(engine.road_modifiers), 0)
        engine.tick()
        self.assertEqual(check_invariants(engine), [])

        report = run_crisis_ab_comparison(
            map_data=data,
            scenario_key="zincirleme_kaza",
            max_ticks=35,
            vehicles_per_station=1,
            budget_per_vehicle=12,
            seed=2026,
        )
        ra, rb = report["run_a"], report["run_b"]
        self.assertGreater(ra["atanan"], 0)
        self.assertGreater(rb["atanan"], 0)
        self.assertLessEqual(rb["toplam_taranan_dugum"], ra["toplam_taranan_dugum"])


class SimulationScenarioTests(unittest.TestCase):
    def test_all_eight_algorithm_combinations(self):
        """(merge/heap) x (greedy/knapsack) x (dijkstra/astar) tüm 8 kombinasyon."""
        for sort_algo, dispatch_algo, route_algo in itertools.product(
            ("merge", "heap"), ("greedy", "knapsack"), ("dijkstra", "astar")
        ):
            with self.subTest(sort=sort_algo, dispatch=dispatch_algo, route=route_algo):
                engine, pending_history, errors, saw_route, saw_vis = run_scenario(
                    dispatch_algo=dispatch_algo,
                    sort_algo=sort_algo,
                    route_algo=route_algo,
                )
                self.assertEqual(errors, [])
                self.assertGreaterEqual(engine.now, 60)
                self.assertTrue(engine.is_idle())
                self.assertTrue(saw_route)
                self.assertTrue(saw_vis)
                self.assertGreater(max(pending_history), 0)
                self.assertEqual(pending_history[-1], 0)

                for vehicle in engine.vehicles:
                    events = [e for e in engine.events if e["arac_id"] == vehicle.id]
                    state = MUSAIT
                    for event in events:
                        self.assertEqual(event["onceki"], state)
                        self.assertEqual(GECISLER[state], event["yeni"])
                        state = event["yeni"]
                    sequence = [e["yeni"] for e in events]
                    self.assertGreaterEqual(len(sequence), 4)
                    self.assertEqual(len(sequence) % 4, 0)
                    for index in range(0, len(sequence), 4):
                        self.assertEqual(sequence[index:index + 4], FULL_CYCLE)
                    self.assertEqual(vehicle.tamamlanan_gorev, len(sequence) // 4)

                stats = engine.get_state()["istatistikler"]
                self.assertEqual(stats["sort_algo"], sort_algo)
                self.assertEqual(stats["dispatch_algo"], dispatch_algo)
                self.assertEqual(stats["route_algo"], route_algo)
                self.assertEqual(stats["tamamlanan"], 34)
                self.assertGreater(stats["rota_cagrisi"], 0)
                self.assertGreater(stats["ortalama_taranan_dugum"], 0)


if __name__ == "__main__":
    unittest.main()
