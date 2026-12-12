"""112 Acil Çağrı Simülatörü C sıralama çekirdeği doğruluk testleri."""

from __future__ import annotations

import random
import unittest

from python_app.c_bridge import (
    bench_sort,
    calls_to_array,
    compute_scores,
    heap_sort,
    load_engine,
    merge_sort,
)


def make_calls(scores: list[float]) -> list[dict]:
    return [
        {
            "id": index,
            "node_id": index,
            "tur": index % 3,
            "oncelik": index % 5 + 1,
            "gelis_tick": index,
            "puan": score,
        }
        for index, score in enumerate(scores)
    ]


class SortingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        load_engine()

    def assert_scores_descending(self, calls):
        self.assertEqual([item["puan"] for item in calls], sorted((item["puan"] for item in calls), reverse=True))

    def test_empty_and_single_call(self):
        self.assertEqual(merge_sort([]), [])
        self.assertEqual(heap_sort([]), [])
        one = make_calls([3.5])
        self.assertEqual(merge_sort(one)[0]["puan"], 3.5)
        self.assertEqual(heap_sort(one)[0]["puan"], 3.5)

    def test_all_scores_equal(self):
        calls = make_calls([7.0] * 50)
        self.assert_scores_descending(merge_sort(calls))
        self.assert_scores_descending(heap_sort(calls))

    def test_already_sorted_and_reverse_sorted(self):
        for scores in ([9, 7, 5, 3, 1], [1, 3, 5, 7, 9]):
            self.assert_scores_descending(merge_sort(make_calls(list(scores))))
            self.assert_scores_descending(heap_sort(make_calls(list(scores))))

    def test_random_10000_against_python_reference(self):
        rng = random.Random(317)
        calls = make_calls([rng.randrange(0, 100000) / 10.0 for _ in range(10_000)])
        expected = sorted(calls, key=lambda item: -item["puan"])
        self.assertEqual(merge_sort(calls), expected)
        self.assertEqual(
            [item["puan"] for item in heap_sort(calls)],
            [item["puan"] for item in expected],
        )

    def test_merge_sort_is_stable_and_heap_sort_need_not_be(self):
        calls = make_calls([float((index * 17) % 3) for index in range(1_000)])
        merged = merge_sort(calls)
        for score in {item["puan"] for item in merged}:
            ids = [item["id"] for item in merged if item["puan"] == score]
            self.assertEqual(ids, sorted(ids))

        heaped = heap_sort(calls)
        violations = sum(
            1
            for score in {item["puan"] for item in heaped}
            if (ids := [item["id"] for item in heaped if item["puan"] == score]) != sorted(ids)
        )
        self.assertGreater(violations, 0, "Bu sabit veri Heap Sort'un en az bir eşit puan grubunda kararlılığı bozmalı.")

    def test_compute_scores_and_benchmark(self):
        calls = make_calls([0, 0])
        scored = compute_scores(calls, now_tick=10, w1=100, w2=2)
        self.assertEqual(scored[0]["puan"], 120.0)
        self.assertEqual(scored[1]["puan"], 218.0)
        self.assertGreaterEqual(bench_sort(0, calls, repeats=2), 0.0)
        self.assertGreaterEqual(bench_sort(1, calls, repeats=2), 0.0)
        self.assertEqual(len(calls_to_array([])), 0)


if __name__ == "__main__":
    unittest.main()
