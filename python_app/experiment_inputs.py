"""Arayüz ve toplu deneyler için ortak senaryolar ve süre ölçümü."""
import random
from statistics import mean, stdev

BATCHES = 3
QUERY_COUNT = 250


def measure(fn, *args, **kwargs):
    """Eşit tekrarlı paket ortalamalarının ortalaması ve örnek standart sapması."""
    values = []
    for _ in range(BATCHES):
        result = fn(*args, **kwargs)
        elapsed, *rest = result if isinstance(result, tuple) else (result,)
        values.append(elapsed)
    return mean(values), stdev(values), *rest


def sort_repeats(n: int) -> int:
    if n <= 100:
        return 300
    if n <= 1_000:
        return 60
    if n <= 5_000:
        return 20
    if n <= 10_000:
        return 10
    return 5


DISTRIBUTIONS = {"random": "Rastgele", "sorted": "Sıralı", "reverse": "Ters sıralı",
                 "equal": "Eşit puan", "almost": "Neredeyse sıralı", "critical": "Kritik ağırlıklı"}


def ihbar_uret(n: int, seed: int = 42, distribution: str = "random") -> list[dict]:
    rng = random.Random(seed)
    calls = [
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
    if distribution not in DISTRIBUTIONS:
        raise ValueError(distribution)
    if distribution in ("sorted", "reverse", "almost"):
        calls.sort(key=lambda c: c["puan"], reverse=distribution != "reverse")
        if distribution == "almost" and n > 1:
            for _ in range(max(1, n // 100)):
                i, j = rng.sample(range(n), 2)
                calls[i], calls[j] = calls[j], calls[i]
    elif distribution == "equal":
        for c in calls:
            c["puan"] = 500.0
    elif distribution == "critical":
        for i, c in enumerate(calls):
            c["oncelik"] = 5 if i % 5 else rng.randint(1, 4)
            c["puan"] = 100.0 * c["oncelik"] + rng.randrange(100)
    return calls


def search_repeats(n: int) -> int:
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


def dispatch_repeats(n: int) -> int:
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
