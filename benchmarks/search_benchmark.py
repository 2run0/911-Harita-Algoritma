"""112 Acil Çağrı Simülatörü — C11 Linear Search vs. Binary Search Benchmark'ı."""

from __future__ import annotations

import csv
import random
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks" / "results"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_app.c_bridge import (
    BINARY_SEARCH,
    LINEAR_SEARCH,
    SORT_AND_BINARY_SEARCH,
    bench_search,
    load_engine,
)

BOYUTLAR = [100, 1_000, 5_000, 10_000, 50_000]
SORGU_SAYISI = 250
TOHUM = 2026

# Feminen pastel renk paleti
PASTEL_LINEAR = "#D87A9E"    # Gül Kurusu
PASTEL_LINEAR_BAR = "#F2A7C2"  # Yumuşak Pudra Pembe
PASTEL_BINARY = "#9B7EDE"    # Lavanta Moru
PASTEL_AMORT = "#F29F8F"     # Şeftali Mercan
PASTEL_PLUM = "#8B5F8D"      # Mürdüm / Leylak
GRID_COLOR = "#EDE7F0"
TEXT_COLOR = "#3D2C3E"
SPINE_COLOR = "#DDD3E4"


def repeats_for(n: int) -> int:
    if n <= 1_000:
        return 80
    if n <= 10_000:
        return 25
    return 8


def veri_uret(n: int, q_count: int, seed: int) -> tuple[list[dict], list[int]]:
    rng = random.Random(seed)
    ids = [i * 2 + 1 for i in range(n)]
    rng.shuffle(ids)
    calls = [
        {
            "id": cid,
            "node_id": i % 42_325,
            "tur": i % 3,
            "oncelik": (i % 5) + 1,
            "gelis_tick": i % 600,
            "puan": float(100 * ((i % 5) + 1)),
        }
        for i, cid in enumerate(ids)
    ]
    # %85 mevcut çağrı ID'si, %15 mevcut olmayan çift ID
    queries = [
        (ids[rng.randrange(n)] if rng.random() < 0.85 else rng.randrange(n) * 2)
        for _ in range(q_count)
    ]
    return calls, queries


def _style_axis(ax) -> None:
    ax.set_facecolor("#FFFFFF")
    ax.tick_params(colors=TEXT_COLOR, labelsize=9.5)
    ax.xaxis.label.set_color(TEXT_COLOR)
    ax.yaxis.label.set_color(TEXT_COLOR)
    ax.title.set_color(TEXT_COLOR)
    for spine in ax.spines.values():
        spine.set_color(SPINE_COLOR)


def plot_results(rows: list[dict]) -> None:
    ns = [int(r["n"]) for r in rows]
    lin_ms = [max(1e-5, float(r["linear_ms"])) for r in rows]
    bin_ms = [max(1e-5, float(r["binary_ms"])) for r in rows]
    amort_ms = [max(1e-5, float(r["sort_plus_binary_ms"])) for r in rows]
    lin_st = [float(r["linear_ort_adim"]) for r in rows]
    bin_st = [float(r["binary_ort_adim"]) for r in rows]

    fig, (ax_time, ax_steps) = plt.subplots(1, 2, figsize=(12.8, 5.3), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")

    _style_axis(ax_time)
    ax_time.loglog(ns, lin_ms, marker="o", linewidth=2.3, color=PASTEL_LINEAR, label="Linear Search — O(Q·n)")
    ax_time.loglog(ns, bin_ms, marker="s", linewidth=2.3, color=PASTEL_BINARY, label="Binary Search (Sıralı) — O(Q·log n)")
    ax_time.loglog(ns, amort_ms, "--", marker="^", linewidth=1.8, color=PASTEL_AMORT, label="Sort + Binary Search — O(n log n + Q log n)")
    ax_time.set_title(f"Toplu Çağrı #ID Sorgu Süresi ({SORGU_SAYISI} Sorgu, C11)", fontsize=11.5, fontweight="bold", pad=10)
    ax_time.set_xlabel("Kayıt Sayısı (n)", fontsize=10)
    ax_time.set_ylabel("Ortalama Süre (ms, log ölçek)", fontsize=10)
    ax_time.grid(True, which="both", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg1 = ax_time.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR, fontsize=8.8)
    for t in leg1.get_texts():
        t.set_color(TEXT_COLOR)

    _style_axis(ax_steps)
    x = list(range(len(ns)))
    width = 0.36
    ax_steps.bar([p - width / 2 for p in x], lin_st, width, color=PASTEL_LINEAR_BAR, edgecolor=PASTEL_LINEAR, linewidth=1.2, label="Linear Search — O(n)")
    ax_steps.bar([p + width / 2 for p in x], bin_st, width, color=PASTEL_BINARY, edgecolor=PASTEL_PLUM, linewidth=1.2, alpha=0.9, label="Binary Search — O(log n)")
    ax_steps.set_yscale("log")
    ax_steps.set_title("Sorgu Başına Ortalama Karşılaştırma Adımı", fontsize=11.5, fontweight="bold", pad=10)
    ax_steps.set_xlabel("Kayıt Sayısı (n)", fontsize=10)
    ax_steps.set_ylabel("Ortalama Adım Sayısı (log ölçek)", fontsize=10)
    ax_steps.set_xticks(x, [f"{n:,}" for n in ns])
    ax_steps.grid(True, axis="y", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg2 = ax_steps.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg2.get_texts():
        t.set_color(TEXT_COLOR)

    fig.tight_layout(pad=2.0)
    fig.savefig(OUT / "search_benchmark.png", dpi=200, facecolor="#FFFFFF")
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    load_engine()
    rows: list[dict] = []

    for n in BOYUTLAR:
        calls, queries = veri_uret(n, SORGU_SAYISI, TOHUM + n)
        reps = repeats_for(n)
        lin_ms, lin_steps = bench_search(LINEAR_SEARCH, calls, queries, repeats=reps)
        bin_ms, bin_steps = bench_search(BINARY_SEARCH, calls, queries, repeats=reps)
        amort_ms, _ = bench_search(SORT_AND_BINARY_SEARCH, calls, queries, repeats=max(3, reps // 2))
        speedup = lin_ms / max(bin_ms, 1e-6)

        rows.append(
            {
                "n": n,
                "sorgu_sayisi": SORGU_SAYISI,
                "tekrar": reps,
                "linear_ms": f"{lin_ms:.6f}",
                "binary_ms": f"{bin_ms:.6f}",
                "sort_plus_binary_ms": f"{amort_ms:.6f}",
                "hizlanma_kati": f"{speedup:.1f}",
                "linear_ort_adim": f"{lin_steps / SORGU_SAYISI:.2f}",
                "binary_ort_adim": f"{bin_steps / SORGU_SAYISI:.2f}",
            }
        )
        print(
            f"[search] n={n:6d} -> Linear:{lin_ms:.4f}ms ({lin_steps / SORGU_SAYISI:.1f} adım) | "
            f"Binary:{bin_ms:.5f}ms ({bin_steps / SORGU_SAYISI:.1f} adım) | {speedup:.0f}x"
        )

    csv_path = OUT / "search_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    plot_results(rows)
    print(f"Arama benchmark çıktıları yazıldı: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
