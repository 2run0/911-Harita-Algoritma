"""Üye 3 — 112 Acil Çağrı Simülatörü Merge Sort vs. Heap Sort Benchmark'ı."""

from __future__ import annotations

import csv
import ctypes
import random
import sys
import tracemalloc
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks" / "results"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_app.c_bridge import (
    Call,
    bench_sort,
    calls_to_array,
    heap_sort,
    load_engine,
    merge_sort,
)

BOYUTLAR = [100, 1_000, 5_000, 10_000, 50_000]
TOHUM = 42

# Feminen pastel renk paleti
PASTEL_MERGE = "#D87A9E"     # Gül Kurusu
PASTEL_MERGE_BAR = "#F2A7C2" # Yumuşak Pudra Pembe
PASTEL_HEAP = "#9B7EDE"      # Lavanta Moru
PASTEL_REF = "#8B5F8D"       # Mürdüm / Leylak
GRID_COLOR = "#EDE7F0"       # Hafif leylak-gri grid
TEXT_COLOR = "#3D2C3E"       # Koyu mürdüm-gri yazı
SPINE_COLOR = "#DDD3E4"


def repeats_for(n: int) -> int:
    if n <= 100:
        return 300
    if n <= 1_000:
        return 60
    if n <= 5_000:
        return 20
    if n <= 10_000:
        return 10
    return 5


def ihbar_uret(n: int, seed: int = TOHUM) -> list[dict]:
    rng = random.Random(seed)
    return [
        {
            "id": i,
            "node_id": rng.randrange(42_325),
            "tur": rng.randrange(3),
            "oncelik": rng.randrange(1, 6),
            "gelis_tick": rng.randrange(0, 1_000),
            "puan": float(rng.randrange(0, 1_000)),
        }
        for i in range(n)
    ]


def kararlilik_ihlali(kaynak: list[dict], sirali: list[dict]) -> int:
    input_rank = {item["id"]: i for i, item in enumerate(kaynak)}
    prev_rank: dict[float, int] = {}
    violations = 0
    for item in sirali:
        score = item["puan"]
        rank = input_rank[item["id"]]
        if score in prev_rank and rank < prev_rank[score]:
            violations += 1
        prev_rank[score] = rank
    return violations


def _style_axis(ax) -> None:
    ax.set_facecolor("#FFFFFF")
    ax.tick_params(colors=TEXT_COLOR, labelsize=9.5)
    ax.xaxis.label.set_color(TEXT_COLOR)
    ax.yaxis.label.set_color(TEXT_COLOR)
    ax.title.set_color(TEXT_COLOR)
    for spine in ax.spines.values():
        spine.set_color(SPINE_COLOR)


def plot_results(rows: list[dict]) -> None:
    ns = BOYUTLAR
    merge_rows = [r for r in rows if r["algoritma"] == "Merge Sort"]
    heap_rows = [r for r in rows if r["algoritma"] == "Heap Sort"]

    merge_ms = [float(r["sure_ms"]) for r in merge_rows]
    heap_ms = [float(r["sure_ms"]) for r in heap_rows]
    merge_kb = [float(r["tepe_bellek_kb"]) for r in merge_rows]
    heap_kb = [float(r["tepe_bellek_kb"]) for r in heap_rows]

    fig, (ax_time, ax_mem) = plt.subplots(1, 2, figsize=(12.6, 5.3), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")

    # Sol panel: Çalışma süresi (log-log)
    _style_axis(ax_time)
    ax_time.loglog(ns, merge_ms, marker="o", linewidth=2.3, color=PASTEL_MERGE, label="Merge Sort (Kararlı)")
    ax_time.loglog(ns, heap_ms, marker="s", linewidth=2.3, color=PASTEL_HEAP, label="Heap Sort (Yerinde)")
    ref = [n * (n.bit_length() - 1) for n in ns]
    scale = merge_ms[0] / ref[0] if ref[0] > 0 else 1.0
    ax_time.loglog(ns, [v * scale for v in ref], "--", linewidth=1.5, color=PASTEL_REF, alpha=0.85, label="Normalize n·log₂(n)")
    ax_time.set_title("Sıralama Çalışma Süresi (C Çekirdeği)", fontsize=11.5, fontweight="bold", pad=10)
    ax_time.set_xlabel("Çağrı Sayısı (n)", fontsize=10)
    ax_time.set_ylabel("Ortalama Süre (ms)", fontsize=10)
    ax_time.grid(True, which="both", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg1 = ax_time.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg1.get_texts():
        t.set_color(TEXT_COLOR)

    # Sağ panel: Tepe bellek kullanımı (KB)
    _style_axis(ax_mem)
    x = list(range(len(ns)))
    width = 0.36
    ax_mem.bar([p - width / 2 for p in x], merge_kb, width, color=PASTEL_MERGE_BAR, edgecolor=PASTEL_MERGE, linewidth=1.2, label="Merge Sort (O(n) C tamponu)")
    ax_mem.bar([p + width / 2 for p in x], heap_kb, width, color=PASTEL_HEAP, edgecolor=PASTEL_REF, linewidth=1.2, alpha=0.88, label="Heap Sort (O(1) C ek bellek)")
    ax_mem.set_title("Tepe Bellek Kullanımı (Python + C Ek Bellek)", fontsize=11.5, fontweight="bold", pad=10)
    ax_mem.set_xlabel("Çağrı Sayısı (n)", fontsize=10)
    ax_mem.set_ylabel("Tepe Bellek (KB)", fontsize=10)
    ax_mem.set_xticks(x, [f"{n:,}" for n in ns])
    ax_mem.grid(True, axis="y", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg2 = ax_mem.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg2.get_texts():
        t.set_color(TEXT_COLOR)

    fig.tight_layout(pad=2.0)
    fig.savefig(OUT / "sort_benchmark.png", dpi=200, facecolor="#FFFFFF")
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    engine = load_engine()
    call_bytes = ctypes.sizeof(Call)
    rows: list[dict] = []

    for n in BOYUTLAR:
        source = ihbar_uret(n)
        reps = repeats_for(n)
        for name, code, sorter in (("Merge Sort", 0, merge_sort), ("Heap Sort", 1, heap_sort)):
            c_ms = bench_sort(code, source, repeats=reps)

            tracemalloc.start()
            ordered = sorter(source)
            _, py_peak = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            arr_check = calls_to_array(ordered)
            is_sorted = int(engine.is_sorted_calls(arr_check, len(ordered)))
            c_extra_bytes = n * call_bytes if code == 0 else 0
            total_kb = (py_peak + c_extra_bytes) / 1024.0

            rows.append(
                {
                    "algoritma": name,
                    "n": n,
                    "tekrar": reps,
                    "sure_ms": f"{c_ms:.6f}",
                    "c_ek_bellek_kb": f"{c_extra_bytes / 1024.0:.2f}",
                    "tepe_bellek_kb": f"{total_kb:.2f}",
                    "sirali_dogru": is_sorted,
                    "kararlilik_ihlali": kararlilik_ihlali(source, ordered),
                }
            )
            print(f"[sort] {name:10s} n={n:6d} reps={reps:3d} -> {c_ms:.5f} ms | {total_kb:.1f} KB | ok={is_sorted}")

    csv_path = OUT / "sort_results.csv"
    fieldnames = [
        "algoritma",
        "n",
        "tekrar",
        "sure_ms",
        "c_ek_bellek_kb",
        "tepe_bellek_kb",
        "sirali_dogru",
        "kararlilik_ihlali",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    plot_results(rows)
    print(f"Sıralama benchmark çıktıları yazıldı: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
