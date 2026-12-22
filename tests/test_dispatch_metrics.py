import unittest

from python_app.experiment_inputs import DISTRIBUTIONS, ihbar_uret
from python_app.simulation import SimulationEngine


def engine(method="exact"):
    data = {
        "nodes": [dict(id=i, lat=39.9, lon=32.8 + i * .001) for i in range(6)],
        "edges": [dict(u=u, v=v, time_s=60, weight=100)
                  for u, v in [(0, 3), (1, 3), (0, 4), (1, 5)]],
    }
    return SimulationEngine(map_data=data, stations={0: [0, 1, 2]}, vehicles_per_station=1,
                            dispatch_algo=method, sort_algo="heap")


class DispatchMetricsTests(unittest.TestCase):
    def test_capacity_edges(self):
        from python_app.simulation import MAX_CALL_COUNT
        for count in (49_998, 49_999, 50_000):
            with self.subTest(count=count):
                e = engine()
                for _ in range(count):
                    e.add_call(3, 0, 4)
                added = e.add_random_calls(3)
                self.assertEqual(len(added), MAX_CALL_COUNT - count)
                self.assertEqual(len(e.pending), MAX_CALL_COUNT)
                with self.assertRaises(ValueError):
                    e.add_call(3, 0, 4)
                self.assertEqual(e.get_stats()["toplam_ihbar"], MAX_CALL_COUNT)

    def test_input_and_step_scopes(self):
        e = engine()
        e.add_call(4, 0, 4)
        e._prioritize()
        e.compute_route(0, 4)
        before = e.get_stats()
        for key in ("toplam_adim_ms", "adim_rota_ms", "toplam_sort_ms", "toplam_hazirlik_ms"):
            self.assertEqual(before[key], 0)
        for key in ("girdi_hazirlik_ms", "girdi_sort_ms", "girdi_rota_ms"):
            self.assertGreater(before[key], 0)
        e.tick()
        after = e.get_stats()
        self.assertEqual(before["toplam_girdi_ms"], after["toplam_girdi_ms"])
        self.assertEqual(after["toplam_motor_ms"], before["toplam_girdi_ms"] + after["toplam_adim_ms"])
        for scope, key in [("input", "toplam_girdi_ms"), ("step", "toplam_adim_ms")]:
            rows = [r for r in after["method_metrics"] if r["scope"] == scope]
            self.assertTrue(rows)
            self.assertLessEqual(sum(r["ms"] for r in rows), after[key])

    def test_exact_directed_disconnected_and_multiple_services(self):
        for per_station in (1, 2, 3):
            with self.subTest(teams=2 * per_station):
                nodes = [dict(id=i, lat=39.9, lon=32.8 + i * .001) for i in range(7)]
                # İki kapalı çevrim, yalnız gidişi olan 5 ve bağlantısız 6.
                edges = [dict(u=u, v=v, time_s=60, weight=100, oneway=True)
                         for u, v in [(0, 2), (2, 3), (3, 0), (1, 4), (4, 1), (0, 5)]]
                e = SimulationEngine(map_data=dict(nodes=nodes, edges=edges),
                                     stations={0: [0], 1: [1]}, vehicles_per_station=per_station,
                                     dispatch_algo="exact")
                for args in [(2, 0, 5, per_station), (3, 0, 4, 1), (4, 1, 3, 1),
                             (4, 0, 5, 1), (5, 0, 5, 1), (6, 1, 5, 1)]:
                    e.add_call(*args)
                e.tick()
                trace = e.last_decision
                self.assertEqual(set(trace["teams"]), {0, 2})
                self.assertEqual(len(trace["teams"][0]), per_station)
                self.assertEqual(trace["reference"]["actual"], (1, 802))
                self.assertEqual(trace["reference"]["gap"], 0)
                self.assertEqual(e.get_stats()["toplam_atanan_puan"], 802)

    def test_shared_teams(self):
        for method, expected in (("exact", 602), ("knapsack", 401), ("greedy", 602)):
            with self.subTest(method=method):
                e = engine(method)
                for node, priority, demand in [(3, 4, 2), (4, 3, 1), (5, 3, 1)]:
                    e.add_call(node, 0, priority, demand)
                e.tick()
                ref = e.last_decision["reference"]
                self.assertEqual(ref["best"], (0, 602))
                self.assertEqual(ref["actual"], (0, expected))
                self.assertEqual(e.get_stats()["toplam_atanan_puan"], expected)

    def test_limit_and_critical_priority(self):
        for n, method in [(8, "exact"), (9, "knapsack")]:
            e = engine()
            e.add_call(3, 0, 5, 2)
            for i in range(n - 1):
                e.add_call(4 + i % 2, 0, 4)
            e.tick()
            self.assertEqual(e.last_decision["dispatch"], method)
            if n == 8:
                self.assertEqual(e.last_decision["reference"]["actual"], (1, 501))
            else:
                self.assertIsNone(e.last_decision["reference"])
                e.tick()
                self.assertEqual(e.last_decision["dispatch"], "exact")

    def test_timings(self):
        e = engine()
        for node in (4, 5):
            e.add_call(node, 0, 2)
        e.tick()
        stats = e.get_stats()
        rows = {(r["method"], r["purpose"]): r for r in stats["method_metrics"]}
        self.assertEqual(rows["heap", "sort"]["ms"], stats["toplam_sort_ms"])
        self.assertEqual(rows["merge", "aux_sort"]["ms"], stats["toplam_yardimci_sort_ms"])
        self.assertEqual(rows["exact", "dispatch"]["runs"], 1)
        self.assertEqual(stats["toplam_adim_ms"], stats["son_adim_ms"])
        self.assertGreaterEqual(stats["son_adim_ms"], sum(r["ms"] for r in rows.values()))

    def test_bulk_hits(self):
        e = engine()
        for _ in range(6):
            self.assertEqual(e._fast_travel_time_from_bulk(0, 3), 1)
        st = e.get_stats()
        for row in (st["route_metrics"]["bulk"], st["method_metrics"][0]):
            self.assertEqual((row["runs"], row["hits"]), (1, 5))
            self.assertEqual(row["nodes"], st["toplam_taranan_dugum"])

    def test_inputs(self):
        for key in DISTRIBUTIONS:
            data = ihbar_uret(100, distribution=key)
            self.assertEqual(data, ihbar_uret(100, distribution=key))
            scores = [c["puan"] for c in data]
            if key in ("sorted", "reverse"):
                self.assertEqual(scores, sorted(scores, reverse=key == "sorted"))
            elif key == "critical":
                self.assertEqual(sum(c["oncelik"] == 5 for c in data), 80)
            elif key == "equal":
                self.assertEqual(len(set(scores)), 1)
