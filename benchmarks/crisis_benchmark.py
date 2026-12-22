"""Aynı afet akışında tek algoritma değiştirerek saha sonuçlarını kaydet."""
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from python_app.scenarios import AB_MODES, SCENARIO_CATALOG, run_crisis_ab_comparison
from python_app.simulation import DEFAULT_MAP, load_map


def main():
    data = load_map(DEFAULT_MAP)
    rows = []
    for key in SCENARIO_CATALOG:
        for mode, (a, b, *_) in AB_MODES.items():
            if sum(x != y for x, y in zip(a, b)) != 1:
                continue
            result = run_crisis_ab_comparison(data, key, a, b, seed=2026)
            for group in ("run_a", "run_b"):
                run = result[group]
                rows.append({
                    "senaryo": key, "degisken": mode, "grup": run["tag"], "ayar": run["label"],
                    "ihbar": run["toplam_ihbar"], "atanan": run["atanan"], "varan": run["varan"],
                    "tamamlanan": run["tamamlanan"], "bekleyen": run["bekleyen"],
                    "kritik_bekleyen": run["kritik_bekleyen"], "atanan_puan": run["kurtarilan_saf_puan"],
                    "tamamlanan_puan": run["tamamlanan_saf_puan"],
                    "ort_varis_dk": round(run["ortalama_varis_dk"], 3) if run["varan"] else "",
                    **{k: round(v, 4) for k, v in run.items() if k.endswith("_ms") and k != "toplam_c_ms"},
                    "taranan": run["toplam_taranan_dugum"],
                    **{f"{kind}_{field}": round(value, 4) for kind, metrics in run["route_metrics"].items()
                       for field, value in metrics.items()},
                })
    out = ROOT / "benchmarks/results/crisis_results.csv"
    out.parent.mkdir(exist_ok=True)
    with out.open("w", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
