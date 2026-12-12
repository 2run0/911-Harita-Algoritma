"""112 Acil Çağrı Simülatörü Merge Sort / Heap Sort deneyleri."""

from __future__ import annotations

import csv
import platform
import random
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "benchmarks" / "out"
sys.path.insert(0, str(ROOT))

from python_app.c_bridge import Call, bench_sort, heap_sort, load_engine, merge_sort

BOYUTLAR = [100, 1_000, 5_000, 10_000, 50_000]
TEKRAR = 5
TOHUM = 42
NODE_COUNT = 1_552
ALGORITMALAR = (("Merge Sort", 0, merge_sort), ("Heap Sort", 1, heap_sort))


def ihbar_uret(n: int, seed: int = TOHUM) -> list[dict]:
    """Sabit tohumla karşılaştırılabilir sentetik 112 ihbarları üretir."""
    rng = random.Random(seed)
    return [
        {
            "id": index,
            "node_id": rng.randrange(NODE_COUNT),
            "tur": rng.randrange(3),
            "oncelik": rng.randrange(1, 6),
            "gelis_tick": rng.randrange(0, 1_000),
            "puan": float(rng.randrange(0, 1_000)),
        }
        for index in range(n)
    ]


def kararlilik_ihlali(kaynak: list[dict], sirali: list[dict]) -> int:
    """Eşit puanlı kayıtların giriş sırasından kaç kez saptığını sayar."""
    input_rank = {item["id"]: index for index, item in enumerate(kaynak)}
    previous_rank: dict[float, int] = {}
    violations = 0
    for item in sirali:
        score = item["puan"]
        rank = input_rank[item["id"]]
        if score in previous_rank and rank < previous_rank[score]:
            violations += 1
        previous_rank[score] = rank
    return violations


def gcc_surumu() -> str:
    try:
        result = subprocess.run(["gcc", "--version"], capture_output=True, text=True, check=True)
        return result.stdout.splitlines()[0]
    except (OSError, subprocess.CalledProcessError, IndexError):
        return "gcc bulunamadı"


def ortam_yaz() -> None:
    cpu = platform.processor() or platform.machine() or "bilinmiyor"
    lines = [
        "Deney: 112 Acil Çağrı Simülatörü sıralama karşılaştırması",
        f"CPU: {cpu}",
        f"OS: {platform.platform()}",
        f"Python: {platform.python_version()}",
        f"Derleyici: {gcc_surumu()}",
        "Derleme optimizasyonu: -O2",
        f"Tekrar sayısı: {TEKRAR}",
        f"Tohum: {TOHUM}",
        "Pik Python belleği tracemalloc ile ölçülür; C ek belleği sizeof(Call) teorik hesabıdır.",
    ]
    (OUT / "env.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")


def grafikler(rows: list[dict]) -> None:
    means = {}
    for algorithm, _, _ in ALGORITMALAR:
        means[algorithm] = {
            n: [row for row in rows if row["algoritma"] == algorithm and row["n"] == n]
            for n in BOYUTLAR
        }

    fig, ax = plt.subplots(figsize=(8, 5))
    for algorithm in means:
        ys = [sum(float(row["sure_ms"]) for row in means[algorithm][n]) / TEKRAR for n in BOYUTLAR]
        ax.loglog(BOYUTLAR, ys, marker="o", label=algorithm)
    reference = [n * (n.bit_length() - 1) for n in BOYUTLAR]
    scale = sum(float(row["sure_ms"]) for row in rows if row["algoritma"] == "Merge Sort" and row["n"] == BOYUTLAR[0]) / (TEKRAR * reference[0])
    ax.loglog(BOYUTLAR, [value * scale for value in reference], "--", label="Normalize n log₂ n")
    ax.set(title="112 İhbarlarını Sıralama Süresi", xlabel="İhbar sayısı (n)", ylabel="Süre (ms)")
    ax.grid(True, which="both", alpha=0.25)
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "sort_time.png", dpi=160)
    plt.close(fig)

    labels = [f"{n:,}" for n in BOYUTLAR]
    positions = list(range(len(BOYUTLAR)))
    width = 0.36
    fig, ax = plt.subplots(figsize=(8, 5))
    for offset, algorithm in enumerate(means):
        ys = [
            sum(row["ek_bellek_byte"] for row in means[algorithm][n]) / TEKRAR / (1024 * 1024)
            for n in BOYUTLAR
        ]
        ax.bar([position + (offset - 0.5) * width for position in positions], ys, width, label=algorithm)
    ax.set(title="112 İhbarlarını Sıralarken Ek Bellek", xlabel="İhbar sayısı (n)", ylabel="Ek bellek (MiB)")
    ax.set_xticks(positions, labels)
    ax.legend()
    ax.grid(True, axis="y", alpha=0.25)
    fig.tight_layout()
    fig.savefig(OUT / "sort_memory.png", dpi=160)
    plt.close(fig)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    try:
        load_engine()
    except (OSError, FileNotFoundError) as exc:
        print(exc, file=sys.stderr)
        return 1

    rows = []
    call_bytes = __import__("ctypes").sizeof(Call)
    for n in BOYUTLAR:
        source = ihbar_uret(n)
        for algorithm, algo_code, sorter in ALGORITMALAR:
            for repeat in range(1, TEKRAR + 1):
                tracemalloc.start()
                start = time.perf_counter()
                ordered = sorter(source)
                python_elapsed_ms = (time.perf_counter() - start) * 1_000.0
                _, python_peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                c_elapsed_ms = bench_sort(algo_code, source, repeats=1)
                theoretical_c_bytes = n * call_bytes if algo_code == 0 else 0
                rows.append(
                    {
                        "algoritma": algorithm,
                        "n": n,
                        "tekrar": repeat,
                        "sure_ms": f"{c_elapsed_ms:.6f}",
                        "ek_bellek_byte": int(python_peak + theoretical_c_bytes),
                        "kararlilik_ihlali": kararlilik_ihlali(source, ordered),
                    }
                )
            print(f"{algorithm}: n={n} tamamlandı")

    csv_path = OUT / "sort_results.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["algoritma", "n", "tekrar", "sure_ms", "ek_bellek_byte", "kararlilik_ihlali"],
        )
        writer.writeheader()
        writer.writerows(rows)
    ortam_yaz()
    grafikler(rows)
    print(f"Sonuçlar yazıldı: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
