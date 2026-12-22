"""Üye 2 kaynak atama çekirdeği (Greedy / 0/1 Knapsack DP) doğruluk testleri."""

from __future__ import annotations

import itertools
import random
import unittest

from python_app.dispatch_bridge import (
    GREEDY,
    KNAPSACK_DP,
    bench_dispatch,
    greedy_assign,
    knapsack_assign,
)


def make_calls(scores: list[float]) -> list[dict]:
    return [
        {"id": i, "node_id": i, "tur": i % 3, "oncelik": i % 5 + 1, "gelis_tick": 0, "puan": float(s)}
        for i, s in enumerate(scores)
    ]


def brute_force(scores: list[float], costs: list[int], capacity: int) -> float:
    best = 0.0
    n = len(scores)
    for mask in itertools.product((0, 1), repeat=n):
        weight = sum(c for c, m in zip(costs, mask) if m)
        if weight <= capacity:
            best = max(best, sum(s for s, m in zip(scores, mask) if m))
    return best


class DispatchTests(unittest.TestCase):
    def assert_consistent(self, scores, costs, capacity, total, selected):
        """Seçim bütçeyi aşmamalı ve dönen toplam seçilen puanların toplamı olmalı."""
        self.assertEqual(len(selected), len(scores))
        self.assertTrue(all(x in (0, 1) for x in selected))
        self.assertLessEqual(sum(c for c, s in zip(costs, selected) if s), capacity)
        self.assertAlmostEqual(total, sum(p for p, s in zip(scores, selected) if s), places=9)

    def test_classic_greedy_fails(self):
        # Oranlar 6, 5, 4: Greedy 10+20 alır (160), DP 20+30 alır (220).
        scores, costs, cap = [60, 100, 120], [10, 20, 30], 50
        g_total, g_sel = greedy_assign(make_calls(scores), costs, cap)
        d_total, d_sel = knapsack_assign(make_calls(scores), costs, cap)
        self.assertEqual(g_sel, [1, 1, 0])
        self.assertAlmostEqual(g_total, 160.0)
        self.assertEqual(d_sel, [0, 1, 1])
        self.assertAlmostEqual(d_total, 220.0)
        self.assertGreater(d_total, g_total)

    def test_second_greedy_trap(self):
        # Greedy oranı en yüksek küçük ihbarı alıp büyük ihbarı kaçırır.
        scores, costs, cap = [10, 90], [1, 10], 10
        g_total, _ = greedy_assign(make_calls(scores), costs, cap)
        d_total, d_sel = knapsack_assign(make_calls(scores), costs, cap)
        self.assertAlmostEqual(g_total, 10.0)
        self.assertAlmostEqual(d_total, 90.0)
        self.assertEqual(d_sel, [0, 1])

    def test_hand_computed_small(self):
        scores, costs, cap = [3, 4, 5, 6], [2, 3, 4, 5], 5
        # Optimum: 2+3 -> 7.
        d_total, d_sel = knapsack_assign(make_calls(scores), costs, cap)
        self.assertAlmostEqual(d_total, 7.0)
        self.assertEqual(d_sel, [1, 1, 0, 0])
        g_total, g_sel = greedy_assign(make_calls(scores), costs, cap)
        self.assertAlmostEqual(g_total, 7.0)
        self.assertEqual(g_sel, [1, 1, 0, 0])

    def test_capacity_zero(self):
        scores, costs = [5, 7, 9], [1, 2, 3]
        for fn in (greedy_assign, knapsack_assign):
            total, sel = fn(make_calls(scores), costs, 0)
            self.assertEqual(total, 0.0)
            self.assertEqual(sel, [0, 0, 0])

    def test_capacity_zero_with_free_call(self):
        scores, costs = [5, 7], [0, 2]
        for fn in (greedy_assign, knapsack_assign):
            total, sel = fn(make_calls(scores), costs, 0)
            self.assertAlmostEqual(total, 5.0)
            self.assertEqual(sel, [1, 0])

    def test_all_fit(self):
        scores, costs = [4, 8, 15, 16, 23, 42], [1, 2, 3, 4, 5, 6]
        cap = sum(costs)
        for fn in (greedy_assign, knapsack_assign):
            total, sel = fn(make_calls(scores), costs, cap)
            self.assertEqual(sel, [1] * len(scores))
            self.assertAlmostEqual(total, float(sum(scores)))

    def test_empty_input(self):
        for fn in (greedy_assign, knapsack_assign):
            self.assertEqual(fn([], [], 10), (0.0, []))

    def test_oversized_and_nonpositive_never_selected(self):
        scores, costs, cap = [100, 0, -5, 10], [50, 1, 1, 3], 10
        for fn in (greedy_assign, knapsack_assign):
            total, sel = fn(make_calls(scores), costs, cap)
            self.assertEqual(sel, [0, 0, 0, 1])
            self.assertAlmostEqual(total, 10.0)

    def test_invalid_inputs(self):
        calls = make_calls([1, 2])
        for fn in (greedy_assign, knapsack_assign):
            with self.assertRaises(ValueError):
                fn(calls, [1, 2], -1)
            with self.assertRaises(ValueError):
                fn(calls, [1, -2], 5)
            with self.assertRaises(ValueError):
                fn(calls, [1], 5)

    def test_random_dp_optimal_and_dominates_greedy(self):
        rng = random.Random(2026)
        greedy_misses = 0
        for _ in range(300):
            n = rng.randint(1, 12)
            scores = [round(rng.uniform(1, 500), 2) for _ in range(n)]
            costs = [rng.randint(0, 30) for _ in range(n)]
            cap = rng.randint(0, 80)
            calls = make_calls(scores)
            g_total, g_sel = greedy_assign(calls, costs, cap)
            d_total, d_sel = knapsack_assign(calls, costs, cap)
            self.assert_consistent(scores, costs, cap, g_total, g_sel)
            self.assert_consistent(scores, costs, cap, d_total, d_sel)
            self.assertAlmostEqual(d_total, brute_force(scores, costs, cap), places=6)
            self.assertGreaterEqual(d_total + 1e-9, g_total)
            if d_total - g_total > 1e-9:
                greedy_misses += 1
        self.assertGreater(greedy_misses, 0, "Rastgele örneklerde Greedy en az bir kez yanılmalı.")

    def test_large_scale_runs(self):
        rng = random.Random(7)
        n = 1_000
        scores = [rng.randint(1, 5) * 100 + rng.randint(0, 500) for _ in range(n)]
        costs = [rng.randint(1, 60) for _ in range(n)]
        cap = 5_000
        calls = make_calls(scores)
        g_total, g_sel = greedy_assign(calls, costs, cap)
        d_total, d_sel = knapsack_assign(calls, costs, cap)
        self.assert_consistent(scores, costs, cap, g_total, g_sel)
        self.assert_consistent(scores, costs, cap, d_total, d_sel)
        self.assertGreaterEqual(d_total + 1e-6, g_total)

    def test_bench_dispatch(self):
        rng = random.Random(1)
        scores = [rng.randint(1, 500) for _ in range(200)]
        costs = [rng.randint(1, 40) for _ in range(200)]
        calls = make_calls(scores)
        for algo in (GREEDY, KNAPSACK_DP):
            self.assertGreaterEqual(bench_dispatch(algo, calls, costs, 1_000, repeats=3), 0.0)
        with self.assertRaises(ValueError):
            bench_dispatch(2, calls, costs, 1_000)
        with self.assertRaises(ValueError):
            bench_dispatch(GREEDY, calls, costs, 1_000, repeats=0)


if __name__ == "__main__":
    unittest.main()
