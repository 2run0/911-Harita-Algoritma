"""Aynı afet akışında tek algoritma değiştirerek saha sonuçlarını kaydet."""
import csv
from collections import defaultdict
from statistics import mean, stdev

import psutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from python_app.c_bridge import CSRGraph
from python_app.scenarios import AB_MODES, SCENARIO_CATALOG, run_crisis_ab_comparison
from python_app.simulation import DEFAULT_MAP, load_map


OUT = ROOT / "benchmarks/results"
SEEDS = range(2026, 2036)


def write_rows(name, rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / name).open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows):
    groups = defaultdict(list)
    keys = ("senaryo", "degisken", "grup", "ayar")
    for row in rows:
        groups[tuple(row[k] for k in keys)].append(row)
    result = []
    for group, samples in groups.items():
        summary = dict(zip(keys, group))
        summary["tekrar"] = len(samples)
        for k in samples[0]:
            if k in keys or k == "tohum":
                continue
            values = [r[k] for r in samples if r[k] != ""]
            summary[k + "_ort"] = round(mean(values), 5) if values else ""
            summary[k + "_sd"] = round(stdev(values), 5) if len(values) > 1 else ""
        summary["varis_ornek"] = sum(bool(r["varan"]) for r in samples)
        result.append(summary)
    return result


def main():
    data = load_map(DEFAULT_MAP)
    csr = CSRGraph(data["nodes"], data["edges"], weight_mode="time_min",
                   undirected=not any("oneway" in e for e in data["edges"]))
    process = psutil.Process()
    rows = []
    memory = []
    for seed in SEEDS:
        print(f"Kriz deneyi {seed}", flush=True)
        for key in SCENARIO_CATALOG:
            for mode, (a, b, *_) in AB_MODES.items():
                if sum(x != y for x, y in zip(a, b)) != 1:
                    continue
                before = process.memory_info().rss
                result = run_crisis_ab_comparison(data, key, a, b, seed=seed, shared_csr=csr)
                after = process.memory_info().rss
                memory.append({"tohum": seed, "senaryo": key, "degisken": mode,
                               "once_rss_mib": round(before / 2**20, 3),
                               "sonra_rss_mib": round(after / 2**20, 3)})
                for group in ("run_a", "run_b"):
                    run = result[group]
                    rows.append({
                        "tohum": seed, "senaryo": key, "degisken": mode, "grup": run["tag"], "ayar": run["label"],
                        "ihbar": run["toplam_ihbar"], "atanan": run["atanan"], "varan": run["varan"],
                        "tamamlanan": run["tamamlanan"], "bekleyen": run["bekleyen"],
                        "kritik_bekleyen": run["kritik_bekleyen"], "atanan_puan": run["kurtarilan_saf_puan"],
                        "tamamlanan_puan": run["tamamlanan_saf_puan"],
                        **{k: run[k] for k in ("gozlenen_bekleme_dk", "en_uzun_bekleme_dk",
                                               "geciken", "sira_ihlali")},
                        "ort_varis_dk": round(run["ortalama_varis_dk"], 3) if run["varan"] else "",
                        **{k: round(v, 4) for k, v in run.items() if k.endswith("_ms") and k != "toplam_c_ms"},
                        "taranan": run["toplam_taranan_dugum"],
                        **{f"{kind}_{field}": round(value, 4) for kind, metrics in run["route_metrics"].items()
                           for field, value in metrics.items()},
                    })
    write_rows("crisis_results.csv", rows)
    write_rows("crisis_summary.csv", summarize(rows))
    write_rows("memory_results.csv", memory)


if __name__ == "__main__":
    main()
