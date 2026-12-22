"""Üye 2 — 112 Acil Çağrı Simülatörü Greedy vs. 0/1 Knapsack DP Benchmark'ı.

20–1.000 eşzamanlı ihbar için hem Rastgele hem de Greedy Tuzağı senaryolarında
çalışma süresi (ms), C çalışma belleği (KB), toplam puan ve Optimal Çözüme
Uzaklık Yüzdesi = ((V_DP - V_Greedy) / V_DP) * 100 metriklerini ölçer.
"""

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
    GREEDY,
    KNAPSACK_DP,
    bench_dispatch,
    greedy_assign,
    knapsack_assign,
    load_engine,
)

BOYUTLAR = [20, 50, 100, 250, 500, 1_000]
TOHUM = 2026

# Feminen pastel renk paleti
PASTEL_GREEDY = "#F29F8F"    # Şeftali Mercan
PASTEL_DP = "#9B7EDE"        # Lavanta Moru
PASTEL_RANDOM = "#F2A7C2"    # Yumuşak Pudra Pembe
PASTEL_TRAP = "#D87A9E"      # Gül Kurusu
PASTEL_PLUM = "#8B5F8D"      # Mürdüm / Leylak
GRID_COLOR = "#EDE7F0"       # Hafif leylak-gri grid
TEXT_COLOR = "#3D2C3E"       # Koyu mürdüm-gri yazı
SPINE_COLOR = "#DDD3E4"


def repeats_for(n: int) -> int:
    if n <= 50:
        return 80
    if n <= 100:
        return 40
    if n <= 250:
        return 20
    if n <= 500:
        return 10
    return 5


def generate_random_scenario(n: int, seed: int) -> tuple[list[dict], list[int], int]:
    """Gerçekçi 112 acil çağrı dağılımı; sıkı kapasite bütçesiyle."""
    rng = random.Random(seed)
    calls = []
    costs = []
    for i in range(n):
        priority = rng.randint(1, 5)
        wait = rng.randint(0, 45)
        cost = rng.randint(2, 20)
        score = float(priority * 100 + wait)
        calls.append({"id": i, "node_id": i, "tur": i % 3, "oncelik": priority, "gelis_tick": 0, "puan": score})
        costs.append(cost)
    # Kapasite: toplam maliyetin ~%20'si, DP belleğini makul tutmak için W <= 2500
    capacity = min(2_500, max(25, int(sum(costs) * 0.20)))
    return calls, costs, capacity


def generate_greedy_trap_scenario(n: int, seed: int) -> tuple[list[dict], list[int], int]:
    """Greedy oran sezgiselini yanıltan korelasyonlu zorlu 0/1 Knapsack senaryosu.

    Her ölçekte kapasite (W) bloklara bölünür; az sayıda yüksek oranlı 'yem' ihbar
    bütçenin kritik kısmını tüketerek yüksek değerli büyük ihbarları dışarıda bırakır.
    DP tam paketleme yaparak kesin optimuma ulaşır.
    """
    rng = random.Random(seed + 999)
    calls = []
    costs = []

    # Kapasiteyi n ile makul ölçeklendir (W <= 2000 -> DP belleği <= ~2 MB)
    blocks = max(2, min(20, n // 5))
    block_cap = 100
    capacity = blocks * block_cap

    # Her blok için 1 yem (maliyet=51, oran hafif yüksek) + 2 büyük parça (50+50=100 tam oturur)
    # Kalan ihbarlar daha düşük oranlı dolgu ihbarlarıdır.
    bait_count = blocks
    pair_count = blocks * 2
    for i in range(n):
        if i < bait_count:
            cost = 51
            score = float(51 * 10 + 18)        # oran = 10.35 (Greedy bunları ilk seçer!)
        elif i < bait_count + pair_count:
            cost = 50
            score = float(50 * 10 + 10)        # oran = 10.20 (50+50=100 -> 1020 puan vs 51 -> 528!)
        else:
            cost = rng.randint(52, 75)
            score = float(cost * 8 + rng.randint(0, 15))  # oran ~8.1
        calls.append({"id": i, "node_id": i, "tur": i % 3, "oncelik": (i % 5) + 1, "gelis_tick": 0, "puan": score})
        costs.append(cost)

    # Karıştır (sıraya bağımlı olmasın)
    paired = list(zip(calls, costs))
    rng.shuffle(paired)
    calls = [c for c, _ in paired]
    costs = [w for _, w in paired]
    for idx, call in enumerate(calls):
        call["id"] = idx
    return calls, costs, capacity


def c_memory_kb(n: int, capacity: int) -> tuple[float, float]:
    """dispatch.c içindeki kesin C çalışma belleği (KB).

    Greedy: idx[n] (4B) + buffer[n] (4B) + ratio[n] (8B) = 16*n bayt.
    DP    : dp[W+1] (8B) + keep[n*(W+1)] (1B) = (W+1)*(8 + n) bayt.
    """
    greedy_bytes = 16 * n
    dp_bytes = (capacity + 1) * (8 + n)
    return greedy_bytes / 1024.0, dp_bytes / 1024.0


def _style_axis(ax) -> None:
    ax.set_facecolor("#FFFFFF")
    ax.tick_params(colors=TEXT_COLOR, labelsize=9.5)
    ax.xaxis.label.set_color(TEXT_COLOR)
    ax.yaxis.label.set_color(TEXT_COLOR)
    ax.title.set_color(TEXT_COLOR)
    for spine in ax.spines.values():
        spine.set_color(SPINE_COLOR)


def plot_results(rows: list[dict]) -> None:
    trap_rows = [r for r in rows if r["senaryo"] == "Greedy Tuzağı"]
    rand_rows = [r for r in rows if r["senaryo"] == "Rastgele"]
    ns = [int(r["n"]) for r in rand_rows]

    # 1. Grafik: Süre (ms) ve C Bellek (KB) — Rastgele senaryo üzerinden ölçeklenme
    g_ms = [float(r["greedy_ms"]) for r in rand_rows]
    d_ms = [float(r["dp_ms"]) for r in rand_rows]
    g_kb = [float(r["greedy_bellek_kb"]) for r in rand_rows]
    d_kb = [float(r["dp_bellek_kb"]) for r in rand_rows]

    fig, (ax_time, ax_mem) = plt.subplots(1, 2, figsize=(12.6, 5.3), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")

    _style_axis(ax_time)
    ax_time.plot(ns, g_ms, marker="o", linewidth=2.3, color=PASTEL_TRAP, label="Greedy — O(n log n)")
    ax_time.plot(ns, d_ms, marker="s", linewidth=2.3, color=PASTEL_DP, label="0/1 Knapsack DP — O(n·W)")
    ax_time.set_yscale("log")
    ax_time.set_title("Kaynak Atama Çalışma Süresi (C Çekirdeği)", fontsize=11.5, fontweight="bold", pad=10)
    ax_time.set_xlabel("Eşzamanlı Çağrı Sayısı (n)", fontsize=10)
    ax_time.set_ylabel("Ortalama Süre (ms, log ölçek)", fontsize=10)
    ax_time.grid(True, which="both", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg1 = ax_time.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg1.get_texts():
        t.set_color(TEXT_COLOR)

    _style_axis(ax_mem)
    x = list(range(len(ns)))
    width = 0.36
    ax_mem.bar([p - width / 2 for p in x], g_kb, width, color=PASTEL_GREEDY, edgecolor=PASTEL_TRAP, linewidth=1.2, label="Greedy — O(n)")
    ax_mem.bar([p + width / 2 for p in x], d_kb, width, color=PASTEL_DP, edgecolor=PASTEL_PLUM, linewidth=1.2, alpha=0.88, label="0/1 Knapsack DP — O(n·W)")
    ax_mem.set_yscale("log")
    ax_mem.set_title("C Çalışma Belleği Kullanımı", fontsize=11.5, fontweight="bold", pad=10)
    ax_mem.set_xlabel("Eşzamanlı Çağrı Sayısı (n)", fontsize=10)
    ax_mem.set_ylabel("Bellek (KB, log ölçek)", fontsize=10)
    ax_mem.set_xticks(x, [str(n) for n in ns])
    ax_mem.grid(True, axis="y", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg2 = ax_mem.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg2.get_texts():
        t.set_color(TEXT_COLOR)

    fig.tight_layout(pad=2.0)
    fig.savefig(OUT / "dispatch_time.png", dpi=200, facecolor="#FFFFFF")
    plt.close(fig)

    # 2. Grafik: Optimal Çözüme Uzaklık Yüzdesi (%)
    rand_gap = [float(r["optimal_uzaklik_yuzde"]) for r in rand_rows]
    trap_gap = [float(r["optimal_uzaklik_yuzde"]) for r in trap_rows]

    fig, ax = plt.subplots(figsize=(9.4, 5.3), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")
    _style_axis(ax)
    bars1 = ax.bar([p - width / 2 for p in x], rand_gap, width, color=PASTEL_RANDOM, edgecolor=PASTEL_TRAP, linewidth=1.2, label="Rastgele Çağrı Senaryosu")
    bars2 = ax.bar([p + width / 2 for p in x], trap_gap, width, color=PASTEL_TRAP, edgecolor=PASTEL_PLUM, linewidth=1.2, label="Greedy Tuzağı Senaryosu")

    for bars in (bars1, bars2):
        for bar in bars:
            val = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, val + 0.25, f"%{val:.2f}", ha="center", va="bottom", fontsize=8.5, color=TEXT_COLOR, fontweight="bold")

    ax.set_title("Greedy Yönteminin Optimal Çözüme (DP) Uzaklık Yüzdesi", fontsize=12, fontweight="bold", pad=10)
    ax.set_xlabel("Eşzamanlı Çağrı Sayısı (n)", fontsize=10)
    ax.set_ylabel("Optimal Çözüme Uzaklık (%)", fontsize=10)
    ax.set_xticks(x, [str(n) for n in ns])
    ax.set_ylim(0, max(12.5, max(rand_gap + trap_gap) * 1.22))
    ax.grid(True, axis="y", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg3 = ax.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg3.get_texts():
        t.set_color(TEXT_COLOR)

    fig.tight_layout(pad=1.8)
    fig.savefig(OUT / "dispatch_gap.png", dpi=200, facecolor="#FFFFFF")
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    load_engine()
    rows: list[dict] = []

    scenarios = (
        ("Rastgele", generate_random_scenario),
        ("Greedy Tuzağı", generate_greedy_trap_scenario),
    )

    for scenario_name, gen_fn in scenarios:
        for n in BOYUTLAR:
            calls, costs, capacity = gen_fn(n, TOHUM + n)
            reps = repeats_for(n)

            g_val, _ = greedy_assign(calls, costs, capacity)
            d_val, _ = knapsack_assign(calls, costs, capacity)
            gap_pct = ((d_val - g_val) / d_val * 100.0) if d_val > 0 else 0.0

            g_ms = bench_dispatch(GREEDY, calls, costs, capacity, repeats=reps)
            d_ms = bench_dispatch(KNAPSACK_DP, calls, costs, capacity, repeats=reps)
            g_kb, d_kb = c_memory_kb(n, capacity)

            rows.append(
                {
                    "senaryo": scenario_name,
                    "n": n,
                    "kapasite_W": capacity,
                    "tekrar": reps,
                    "greedy_ms": f"{g_ms:.6f}",
                    "dp_ms": f"{d_ms:.6f}",
                    "greedy_bellek_kb": f"{g_kb:.2f}",
                    "dp_bellek_kb": f"{d_kb:.2f}",
                    "greedy_puan": f"{g_val:.2f}",
                    "dp_puan": f"{d_val:.2f}",
                    "optimal_uzaklik_yuzde": f"{gap_pct:.3f}",
                    "dp_optimal_dogru": int(d_val + 1e-9 >= g_val),
                }
            )
            print(
                f"[disp] {scenario_name:14s} n={n:4d} W={capacity:4d} -> "
                f"G:{g_ms:.4f}ms DP:{d_ms:.4f}ms | G={g_val:.0f} DP={d_val:.0f} | uzaklık=%{gap_pct:.2f}"
            )

    csv_path = OUT / "dispatch_results.csv"
    fieldnames = list(rows[0].keys())
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    plot_results(rows)
    print(f"Kaynak atama benchmark çıktıları yazıldı: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
