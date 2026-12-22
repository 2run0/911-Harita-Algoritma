"""Üye 1 — 112 Acil Çağrı Simülatörü Dijkstra vs. A* (Haversine) Benchmark'ı.

Hem gerçek Ankara/Yenimahalle yol ağı hem de 100–50.000 düğümlü sentetik
coğrafi yol grafları üzerinde süre (ms), tepe bellek (KB), taranan düğüm
sayısı, tarama azaltım (%) ve optimal yol maliyeti eşitliğini ölçer.
"""

from __future__ import annotations

import csv
import gzip
import json
import math
import random
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks" / "results"
MAP_PATH = ROOT / "data" / "ankara_yenimahalle.json"
MERKEZ_MAP_PATH = ROOT / "data" / "ankara_merkez.json.gz"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from python_app.experiment_inputs import measure, BATCHES
from python_app.c_bridge import (
    ASTAR,
    DIJKSTRA,
    CSRGraph,
    astar_csr,
    bench_pathfinding,
    dijkstra_csr,
    load_engine,
)

SENTETIK_BOYUTLAR = [100, 1_000, 5_000, 10_000, 50_000]
TOHUM = 317

# Feminen pastel renk paleti
PASTEL_DIJKSTRA = "#F29F8F"  # Şeftali Mercan
PASTEL_ROSE = "#D87A9E"      # Gül Kurusu
PASTEL_ASTAR = "#9B7EDE"     # Lavanta Moru
PASTEL_BAR = "#F2A7C2"       # Yumuşak Pudra Pembe
PASTEL_PLUM = "#8B5F8D"      # Mürdüm / Leylak
GRID_COLOR = "#EDE7F0"       # Hafif leylak-gri grid
TEXT_COLOR = "#3D2C3E"       # Koyu mürdüm-gri yazı
SPINE_COLOR = "#DDD3E4"


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2.0 * r * math.asin(min(1.0, math.sqrt(a)))


def build_synthetic_road_grid(n: int, seed: int = TOHUM) -> tuple[CSRGraph, int, int]:
    """Ankara merkezli, gerçekçi sapma katsayılı (admissible) 2D yol ızgarası üretir."""
    rng = random.Random(seed + n)
    cols = math.isqrt(n)
    rows = math.ceil(n / cols)
    base_lat, base_lon = 39.92, 32.78
    step_deg = 0.0012  # ~133 m düğüm aralığı

    nodes = []
    for idx in range(n):
        r, c = divmod(idx, cols)
        jitter_lat = rng.uniform(-0.00015, 0.00015)
        jitter_lon = rng.uniform(-0.00015, 0.00015)
        nodes.append({"id": idx, "lat": base_lat + r * step_deg + jitter_lat, "lon": base_lon + c * step_deg + jitter_lon})

    edges = []
    for idx in range(n):
        r, c = divmod(idx, cols)
        for nr, nc in ((r, c + 1), (r + 1, c)):
            if nr < rows and nc < cols:
                nxt = nr * cols + nc
                if nxt < n:
                    straight = haversine_m(nodes[idx]["lat"], nodes[idx]["lon"], nodes[nxt]["lat"], nodes[nxt]["lon"])
                    # Gerçek yol uzunluğu kuş uçuşundan >= 1.05 kat (admissible)
                    road_m = straight * rng.uniform(1.05, 1.35)
                    edges.append({"u": idx, "v": nxt, "mesafe_m": road_m})

    graph = CSRGraph(nodes, edges, weight_mode="distance_m", undirected=True)
    # Gerçek şehir içi acil durum rotasına benzer: merkez yakını (sol-orta) -> doğu/kuzeydoğu hedef
    src = (rows // 2) * cols + max(0, cols // 8)
    dst = min(n - 1, (rows // 2) * cols + min(cols - 1, (7 * cols) // 8))
    if src == dst:
        src, dst = 0, n - 1
    return graph, src, dst


def repeats_for(n: int) -> int:
    if n <= 100:
        return 100
    if n <= 1_000:
        return 30
    if n <= 5_000:
        return 15
    if n <= 10_000:
        return 10
    return 5


def evaluate_case(label: str, graph: CSRGraph, src: int, dst: int, reps: int) -> dict:
    d_cost, _, _ = dijkstra_csr(graph, src, dst)
    a_cost, _, _ = astar_csr(graph, src, dst)
    cost_equal = int(abs(d_cost - a_cost) <= 1e-4 and d_cost >= 0.0)

    d_ms, d_ms_sd, d_mem, d_vis = measure(bench_pathfinding, DIJKSTRA, graph, src, dst, repeats=reps)
    a_ms, a_ms_sd, a_mem, a_vis = measure(bench_pathfinding, ASTAR, graph, src, dst, repeats=reps)
    reduction_pct = ((d_vis - a_vis) / d_vis * 100.0) if d_vis > 0 else 0.0

    return {
        "graf": label,
        "kaynak": src,
        "hedef": dst,
        "astar_maliyet_m": f"{a_cost:.2f}",
        "ulasilabilir": int(d_cost >= 0),
        "n": graph.n,
        "kenar_sayisi": graph.m,
        "tekrar": reps,
        "paket": BATCHES,
        "d_ms_sd": f"{d_ms_sd:.6f}",
        "a_ms_sd": f"{a_ms_sd:.6f}",
        "dijkstra_ms": f"{d_ms:.6f}",
        "astar_ms": f"{a_ms:.6f}",
        "dijkstra_bellek_kb": f"{d_mem / 1024.0:.2f}",
        "astar_bellek_kb": f"{a_mem / 1024.0:.2f}",
        "dijkstra_taranan": d_vis,
        "astar_taranan": a_vis,
        "tarama_azaltim_yuzde": f"{reduction_pct:.2f}",
        "yol_maliyeti_m": f"{d_cost:.2f}",
        "maliyet_esit": cost_equal,
    }


def _style_axis(ax) -> None:
    ax.set_facecolor("#FFFFFF")
    ax.tick_params(colors=TEXT_COLOR, labelsize=9.5)
    ax.xaxis.label.set_color(TEXT_COLOR)
    ax.yaxis.label.set_color(TEXT_COLOR)
    ax.title.set_color(TEXT_COLOR)
    for spine in ax.spines.values():
        spine.set_color(SPINE_COLOR)


def plot_results(rows: list[dict]) -> None:
    synth = [r for r in rows if r["graf"].startswith("Sentetik")]
    ns = [int(r["n"]) for r in synth]
    d_ms = [float(r["dijkstra_ms"]) for r in synth]
    a_ms = [float(r["astar_ms"]) for r in synth]
    d_kb = [float(r["dijkstra_bellek_kb"]) for r in synth]
    a_kb = [float(r["astar_bellek_kb"]) for r in synth]

    # 1. Grafik: Süre ve Bellek
    fig, (ax_time, ax_mem) = plt.subplots(1, 2, figsize=(12.6, 5.3), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")

    _style_axis(ax_time)
    ax_time.loglog(ns, d_ms, marker="o", linewidth=2.3, color=PASTEL_ROSE, label="Dijkstra (CSR + Min-Heap)")
    ax_time.loglog(ns, a_ms, marker="s", linewidth=2.3, color=PASTEL_ASTAR, label="A* (Haversine Sezgisel)")
    ax_time.set_title("En Kısa Yol Arama Süresi (C Çekirdeği)", fontsize=11.5, fontweight="bold", pad=10)
    ax_time.set_xlabel("Düğüm Sayısı (n)", fontsize=10)
    ax_time.set_ylabel("Ortalama Süre (ms)", fontsize=10)
    ax_time.grid(True, which="both", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg1 = ax_time.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg1.get_texts():
        t.set_color(TEXT_COLOR)

    _style_axis(ax_mem)
    x = list(range(len(ns)))
    width = 0.36
    ax_mem.bar([p - width / 2 for p in x], d_kb, width, color=PASTEL_DIJKSTRA, edgecolor=PASTEL_ROSE, linewidth=1.2, label="Dijkstra Çalışma Belleği")
    ax_mem.bar([p + width / 2 for p in x], a_kb, width, color=PASTEL_ASTAR, edgecolor=PASTEL_PLUM, linewidth=1.2, alpha=0.88, label="A* Çalışma Belleği")
    ax_mem.set_title("Çalışma Belleği Kullanımı (O(V) Dizi + Heap)", fontsize=11.5, fontweight="bold", pad=10)
    ax_mem.set_xlabel("Düğüm Sayısı (n)", fontsize=10)
    ax_mem.set_ylabel("Tepe Bellek (KB)", fontsize=10)
    ax_mem.set_xticks(x, [f"{n:,}" for n in ns])
    ax_mem.grid(True, axis="y", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg2 = ax_mem.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg2.get_texts():
        t.set_color(TEXT_COLOR)

    fig.tight_layout(pad=2.0)
    fig.savefig(OUT / "pathfinding_time.png", dpi=200, facecolor="#FFFFFF")
    plt.close(fig)

    # 2. Grafik: Taranan Düğüm Sayısı ve Azaltım % (Gerçek Harita + Sentetik)
    labels = [r["graf"].replace("Sentetik ", "n=") for r in rows]
    d_vis = [int(r["dijkstra_taranan"]) for r in rows]
    a_vis = [int(r["astar_taranan"]) for r in rows]
    red = [float(r["tarama_azaltim_yuzde"]) for r in rows]

    fig, (ax_vis, ax_red) = plt.subplots(1, 2, figsize=(13.0, 5.3), dpi=200)
    fig.patch.set_facecolor("#FFFFFF")

    x2 = list(range(len(rows)))
    _style_axis(ax_vis)
    ax_vis.bar([p - width / 2 for p in x2], d_vis, width, color=PASTEL_DIJKSTRA, edgecolor=PASTEL_ROSE, linewidth=1.2, label="Dijkstra")
    ax_vis.bar([p + width / 2 for p in x2], a_vis, width, color=PASTEL_ASTAR, edgecolor=PASTEL_PLUM, linewidth=1.2, alpha=0.88, label="A* (Haversine)")
    ax_vis.set_yscale("log")
    ax_vis.set_title("Taranan Düğüm Sayısı Karşılaştırması", fontsize=11.5, fontweight="bold", pad=10)
    ax_vis.set_xlabel("Graf Ölçeği", fontsize=10)
    ax_vis.set_ylabel("Taranan Düğüm (log ölçek)", fontsize=10)
    ax_vis.set_xticks(x2, labels, rotation=18, ha="right")
    ax_vis.grid(True, axis="y", linestyle="--", alpha=0.9, color=GRID_COLOR)
    leg3 = ax_vis.legend(frameon=True, facecolor="#FFFFFF", edgecolor=SPINE_COLOR)
    for t in leg3.get_texts():
        t.set_color(TEXT_COLOR)

    _style_axis(ax_red)
    bars = ax_red.bar(x2, red, width=0.52, color=PASTEL_BAR, edgecolor=PASTEL_ROSE, linewidth=1.2)
    for bar, val in zip(bars, red):
        ax_red.text(bar.get_x() + bar.get_width() / 2, val + 1.3, f"%{val:.1f}", ha="center", va="bottom", fontsize=9, color=TEXT_COLOR, fontweight="bold")
    ax_red.set_title("A* Tarama Azaltım Oranı (%)", fontsize=11.5, fontweight="bold", pad=10)
    ax_red.set_xlabel("Graf Ölçeği", fontsize=10)
    ax_red.set_ylabel("Daha Az Taranan Düğüm (%)", fontsize=10)
    ax_red.set_ylim(0, max(100.0, max(red) + 12))
    ax_red.set_xticks(x2, labels, rotation=18, ha="right")
    ax_red.grid(True, axis="y", linestyle="--", alpha=0.9, color=GRID_COLOR)

    fig.tight_layout(pad=2.0)
    fig.savefig(OUT / "pathfinding_visited.png", dpi=200, facecolor="#FFFFFF")
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    load_engine()
    rows: list[dict] = []

    # 1. Gerçek Ankara / Yenimahalle haritası (HASTANE 0 -> POLIS 1034)
    with MAP_PATH.open("r", encoding="utf-8") as f:
        map_data = json.load(f)
    real_graph = CSRGraph(map_data["nodes"], map_data["edges"], weight_mode="distance_m", undirected=True)
    real_row = evaluate_case("Yenimahalle (1552)", real_graph, 0, 1034, reps=30)
    rows.append(real_row)
    print(
        f"[path] {real_row['graf']:18s} -> D:{float(real_row['dijkstra_ms']):.4f}ms ({real_row['dijkstra_taranan']}) "
        f"vs A*:{float(real_row['astar_ms']):.4f}ms ({real_row['astar_taranan']}) | -{real_row['tarama_azaltim_yuzde']}%"
    )

    # 1b. Gerçek Merkez Ankara haritası (42.325 düğüm: Gazi Üni. Hastanesi 4056 -> Altınpark İtfaiyesi 25233)
    if MERKEZ_MAP_PATH.exists():
        with gzip.open(MERKEZ_MAP_PATH, "rt", encoding="utf-8") as f:
            merkez_data = json.load(f)
        merkez_graph = CSRGraph(merkez_data["nodes"], merkez_data["edges"], weight_mode="distance_m", undirected=False)
        merkez_row = evaluate_case("Merkez Ankara (42.325)", merkez_graph, 4056, 25233, reps=10)
        rows.append(merkez_row)
        rng = random.Random(TOHUM)
        for index in range(10):
            u, v = rng.sample(range(merkez_graph.n), 2)
            rows.append(evaluate_case(f"Merkez örnek {index + 1}", merkez_graph, u, v, reps=10))
        print(
            f"[path] {merkez_row['graf']:22s} -> D:{float(merkez_row['dijkstra_ms']):.4f}ms ({merkez_row['dijkstra_taranan']}) "
            f"vs A*:{float(merkez_row['astar_ms']):.4f}ms ({merkez_row['astar_taranan']}) | -{merkez_row['tarama_azaltim_yuzde']}% | eq={merkez_row['maliyet_esit']}"
        )

    # 2. Sentetik 100 – 50.000 düğüm yol grafları
    for n in SENTETIK_BOYUTLAR:
        graph, src, dst = build_synthetic_road_grid(n)
        row = evaluate_case(f"Sentetik {n:,}", graph, src, dst, reps=repeats_for(n))
        rows.append(row)
        print(
            f"[path] {row['graf']:18s} -> D:{float(row['dijkstra_ms']):.4f}ms ({row['dijkstra_taranan']}) "
            f"vs A*:{float(row['astar_ms']):.4f}ms ({row['astar_taranan']}) | -{row['tarama_azaltim_yuzde']}% | eq={row['maliyet_esit']}"
        )

    csv_path = OUT / "pathfinding_results.csv"
    fieldnames = list(rows[0].keys())
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    plot_results(rows)
    print(f"Rota benchmark çıktıları yazıldı: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
