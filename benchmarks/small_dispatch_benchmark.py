"""Aynı küçük ekip havuzunda tek adımlık seçim ve eşleştirme karşılaştırması."""
import csv
import random
import sys
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from python_app.simulation import SimulationEngine

OUT = ROOT / "benchmarks/results"
METHODS = ("greedy", "knapsack", "exact")


def trial(n, seed):
    rng = random.Random(seed)
    # Dört istasyon. Üçü ortak bölgeye, dördüncüsü yalnız uzak bölgeye ulaşabilir.
    nodes = [dict(id=i, lat=39.9, lon=32.8 + .001 * i) for i in range(8)]
    edges = [dict(u=u, v=v, time_s=60, weight=100)
             for u, v in [(0, 4), (1, 4), (2, 4), (1, 5), (2, 6), (3, 7)]]
    calls = []
    for _ in range(n):
        target = rng.choice([4, 4, 5, 6, 7])
        calls.append((target, 0, rng.randint(1, 5), 1 if target == 7 else rng.randint(1, 3)))
    rows = []
    for i in range(3):
        method = METHODS[(seed + i) % 3]
        engine = SimulationEngine(map_data={"nodes": nodes, "edges": edges},
                                  stations={0: [0, 1, 2, 3]}, vehicles_per_station=1,
                                  dispatch_algo=method)
        for args in calls:
            engine.add_call(*args)
        engine.tick()
        st = engine.get_stats()
        ref = engine.last_decision["reference"]
        critical, score = ref["actual"]
        if score != st["toplam_atanan_puan"] or (method == "exact" and ref["actual"] != ref["best"]):
            raise RuntimeError((n, seed, method, ref))
        rows.append(dict(n=n, tohum=seed, yontem=method, kritik=critical, puan=score,
                         en_iyi_kritik=ref["best"][0], en_iyi_puan=ref["best"][1],
                         optimum=int(ref["actual"] == ref["best"]),
                         fark_yuzde=ref["gap"] if ref["gap"] is not None else "",
                         secim_ms=st["toplam_dispatch_ms"],
                         toplam_ms=sum(st[k] for k in ("toplam_dispatch_ms", "toplam_eslestirme_ms",
                                                       "toplam_yardimci_sort_ms"))))
    return rows


def main():
    trial(3, 0)
    rows = []
    summaries = []
    for n in range(2, 9):
        cases = [r for seed in range(2026, 2056) for r in trial(n, seed)]
        rows.extend(cases)
        for method in METHODS:
            group = [r for r in cases if r["yontem"] == method]
            gaps = [r["fark_yuzde"] for r in group if r["fark_yuzde"] != ""]
            summary = dict(n=n, yontem=method, tekrar=len(group), optimum=sum(r["optimum"] for r in group),
                           kritik_kayip=sum(r["kritik"] < r["en_iyi_kritik"] for r in group),
                           fark_ornek=len(gaps), fark_yuzde=round(mean(gaps), 4) if gaps else "")
            for key in ("puan", "secim_ms", "toplam_ms"):
                values = [r[key] for r in group]
                summary[key + "_ort"] = round(mean(values), 6)
                summary[key + "_sd"] = round(stdev(values), 6)
            summaries.append(summary)
    OUT.mkdir(exist_ok=True)
    for suffix, data in (("results", rows), ("summary", summaries)):
        with (OUT / f"small_dispatch_{suffix}.csv").open("w", encoding="utf8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)


if __name__ == "__main__":
    main()
