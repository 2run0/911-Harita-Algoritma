"""Kayıtlı deneylerin tutarlılığı ve küçük atamalar için bağımsız denetim."""
import csv
from itertools import combinations
from pathlib import Path
import random
from statistics import mean, stdev
import unittest

from benchmarks.crisis_benchmark import SEEDS, summarize
from benchmarks.small_dispatch_benchmark import METHODS, trial

RESULTS = Path(__file__).resolve().parents[1] / "benchmarks/results"


def read(name):
    with (RESULTS / name).open(encoding="utf8", newline="") as f:
        return list(csv.DictReader(f))


def best_by_team_sets(n, seed):
    """Her yeni çağrıyı boş ekiplerin tüm uygun kombinasyonlarıyla dene."""
    rng = random.Random(seed)
    states = {frozenset(): (0, 0)}
    for _ in range(n):
        remote = rng.choice([4, 4, 5, 6, 7]) == 7
        priority = rng.randint(1, 5)
        demand = 1 if remote else rng.randint(1, 3)
        candidates = {3} if remote else {0, 1, 2}
        for occupied, (critical, score) in states.copy().items():
            for team in combinations(candidates - occupied, demand):
                key = occupied.union(team)
                value = (critical + (priority == 5), score + priority * 100 + 1)
                states[key] = max(states.get(key, (0, 0)), value)
    return max(states.values())


class ReportTests(unittest.TestCase):
    def test_small_optima(self):
        rows = read("small_dispatch_results.csv")
        self.assertEqual(len(rows), 630)
        index = {(int(r["n"]), int(r["tohum"]), r["yontem"]): r for r in rows}
        for n in range(2, 9):
            for seed in range(2026, 2056):
                expected = best_by_team_sets(n, seed)
                for method in METHODS:
                    row = index[n, seed, method]
                    self.assertEqual((int(row["en_iyi_kritik"]), float(row["en_iyi_puan"])), expected)
                    actual = (int(row["kritik"]), float(row["puan"]))
                    self.assertLessEqual(actual, expected)
                    self.assertEqual(int(row["optimum"]), int(actual == expected))
                    if method == "exact":
                        self.assertEqual(actual, expected)

    def test_small_summary(self):
        rows = read("small_dispatch_results.csv")
        summary = read("small_dispatch_summary.csv")
        self.assertEqual(len(summary), 21)
        for r in summary:
            group = [x for x in rows if (x["n"], x["yontem"]) == (r["n"], r["yontem"])]
            self.assertEqual(len(group), 30)
            self.assertEqual(int(r["optimum"]), sum(int(x["optimum"]) for x in group))
            for metric in ("puan", "secim_ms", "toplam_ms"):
                values = [float(x[metric]) for x in group]
                self.assertAlmostEqual(float(r[metric + "_ort"]), mean(values), delta=0.000001)
                self.assertAlmostEqual(float(r[metric + "_sd"]), stdev(values), delta=0.000001)

    def test_small_live(self):
        for n in (2, 5, 8):
            rows = trial(n, 2026)
            self.assertEqual({r["yontem"] for r in rows}, set(METHODS))
            for r in rows:
                self.assertEqual((r["en_iyi_kritik"], r["en_iyi_puan"]), best_by_team_sets(n, 2026))
                self.assertGreaterEqual(r["toplam_ms"], r["secim_ms"])

    def test_summary_missing_arrival(self):
        base = dict(senaryo="s", degisken="a", grup="A", ayar="x")
        result, = summarize([dict(base, tohum=1, varan=0, ort_varis_dk=""),
                             dict(base, tohum=2, varan=2, ort_varis_dk=3.0)])
        self.assertEqual(result["varis_ornek"], 1)
        self.assertEqual(result["ort_varis_dk_ort"], 3.0)
        self.assertEqual(result["ort_varis_dk_sd"], "")

    def test_crisis_pairs_and_stats(self):
        rows = read("crisis_results.csv")
        summary = read("crisis_summary.csv")
        memory = read("memory_results.csv")
        self.assertEqual((len(rows), len(summary), len(memory)), (180, 18, 90))
        for r in summary:
            group = [x for x in rows if all(x[k] == r[k] for k in ("senaryo", "degisken", "grup", "ayar"))]
            self.assertEqual(sorted(int(x["tohum"]) for x in group), list(SEEDS))
            for metric in ("tamamlanan", "toplam_adim_ms", "kritik_bekleyen",
                           "gozlenen_bekleme_dk", "en_uzun_bekleme_dk", "geciken", "sira_ihlali"):
                values = [float(x[metric]) for x in group]
                self.assertAlmostEqual(float(r[metric + "_ort"]), mean(values), delta=0.00001)
                self.assertAlmostEqual(float(r[metric + "_sd"]), stdev(values), delta=0.00001)
        for m in memory:
            pair = [x for x in rows if all(x[k] == m[k] for k in ("senaryo", "degisken", "tohum"))]
            self.assertEqual([x["grup"] for x in pair], ["A", "B"])
            self.assertEqual(pair[0]["ihbar"], pair[1]["ihbar"])
            self.assertGreater(min(float(m[k]) for k in ("once_rss_mib", "sonra_rss_mib")), 0)
        for x in rows:
            self.assertLessEqual(float(x["gozlenen_bekleme_dk"]), int(x["en_uzun_bekleme_dk"]))
            self.assertLessEqual(int(x["en_uzun_bekleme_dk"]), 60)
            self.assertLessEqual(int(x["geciken"]), int(x["ihbar"]))
            self.assertAlmostEqual(float(x["toplam_motor_ms"]),
                                   float(x["toplam_adim_ms"]) + float(x["toplam_girdi_ms"]),
                                   delta=0.0002)
            self.assertAlmostEqual(float(x["toplam_rota_ms"]),
                                   float(x["adim_rota_ms"]) + float(x["girdi_rota_ms"]),
                                   delta=0.0002)
            if x["ayar"].endswith("MERGE"):
                self.assertEqual(int(x["sira_ihlali"]), 0)
            self.assertEqual(int(x["atanan"]) + int(x["bekleyen"]), int(x["ihbar"]))
            self.assertLessEqual(int(x["tamamlanan"]), int(x["varan"]))
            self.assertLessEqual(int(x["varan"]), int(x["atanan"]))
