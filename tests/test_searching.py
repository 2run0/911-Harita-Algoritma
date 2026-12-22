"""C11 Arama Algoritması Çifti (Linear Search vs. Binary Search) doğruluk testleri."""

from __future__ import annotations

import math
import random
import unittest

from python_app.c_bridge import (
    BINARY_SEARCH,
    LINEAR_SEARCH,
    SORT_AND_BINARY_SEARCH,
    bench_search,
    binary_search_call,
    compare_search_call,
    is_sorted_calls_by_id,
    linear_search_call,
    load_engine,
    sort_calls_by_id,
)


def make_shuffled_calls(n: int, seed: int = 317) -> list[dict]:
    rng = random.Random(seed)
    ids = [i * 3 + rng.randint(0, 2) for i in range(n)]
    rng.shuffle(ids)
    return [
        {
            "id": cid,
            "node_id": idx % 500,
            "tur": idx % 3,
            "oncelik": (idx % 5) + 1,
            "gelis_tick": idx,
            "puan": float(((idx * 37) % 500) + 100),
        }
        for idx, cid in enumerate(ids)
    ]


class SearchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_engine()

    def test_empty_and_single_element(self):
        self.assertEqual(linear_search_call([], 10), (-1, None, 0))
        self.assertEqual(binary_search_call([], 10), (-1, None, 0))
        single = [{"id": 42, "node_id": 7, "tur": 1, "oncelik": 5, "gelis_tick": 0, "puan": 500.0}]
        idx_l, item_l, steps_l = linear_search_call(single, 42)
        idx_b, item_b, steps_b = binary_search_call(single, 42)
        self.assertEqual((idx_l, steps_l), (0, 1))
        self.assertEqual((idx_b, steps_b), (0, 1))
        self.assertEqual(item_l["id"], 42)
        self.assertEqual(item_b["id"], 42)
        self.assertEqual(linear_search_call(single, 99)[0], -1)
        self.assertEqual(binary_search_call(single, 99)[0], -1)

    def test_sort_calls_by_id_ascending(self):
        calls = make_shuffled_calls(2_500)
        ordered = sort_calls_by_id(calls)
        self.assertTrue(is_sorted_calls_by_id(ordered))
        self.assertEqual([c["id"] for c in ordered], sorted(c["id"] for c in calls))

    def test_linear_vs_binary_exact_match_and_logarithmic_steps(self):
        n = 10_000
        calls = make_shuffled_calls(n, seed=2026)
        ordered = sort_calls_by_id(calls)
        max_bin_bound = math.ceil(math.log2(n)) + 1

        rng = random.Random(99)
        sample_hits = [calls[rng.randrange(n)]["id"] for _ in range(120)]
        sample_misses = [-5, 999_999, 2, 5]  # bazı mevcut olmayan veya sınır ID'ler

        total_lin_steps = 0
        total_bin_steps = 0
        for qid in sample_hits + sample_misses:
            _, rec_l, st_l = linear_search_call(calls, qid)
            _, rec_b, st_b = binary_search_call(ordered, qid)
            self.assertEqual(rec_l, rec_b)
            self.assertGreaterEqual(st_l, 1)
            self.assertGreaterEqual(st_b, 1)
            self.assertLessEqual(st_b, max_bin_bound)
            total_lin_steps += st_l
            total_bin_steps += st_b

        self.assertLess(total_bin_steps * 50, total_lin_steps)

    def test_compare_search_and_benchmark(self):
        calls = make_shuffled_calls(1_000, seed=7)
        target = calls[-1]["id"]
        cmp_res = compare_search_call(calls, target)
        self.assertTrue(cmp_res["found"])
        self.assertEqual(cmp_res["call"]["id"], target)
        self.assertEqual(cmp_res["linear_steps"], 1_000)
        self.assertLessEqual(cmp_res["binary_steps"], 11)

        queries = [c["id"] for c in calls[:50]]
        for algo in (LINEAR_SEARCH, BINARY_SEARCH, SORT_AND_BINARY_SEARCH):
            avg_ms, steps = bench_search(algo, calls, queries, repeats=3)
            self.assertGreaterEqual(avg_ms, 0.0)
            self.assertGreater(steps, 0)

        with self.assertRaises(ValueError):
            bench_search(9, calls, queries)


if __name__ == "__main__":
    unittest.main()
