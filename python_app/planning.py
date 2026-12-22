"""Operasyonun yol sürelerini değiştirmeyen, isteğe bağlı harita analizleri."""
from collections import Counter
from heapq import heappop, heappush


def service_area(graph, sources, limit=15):
    """Çok kaynaklı Dijkstra. Sadece süre sınırı içindeki kavşakları döndürür."""
    times = {}
    queue = []
    for node in sources:
        times[node] = 0.0
        heappush(queue, (0.0, node))
    while queue:
        cost, u = heappop(queue)
        if cost != times[u]:
            continue
        for i in range(graph.row_ptr[u], graph.row_ptr[u + 1]):
            v = graph.col_idx[i]
            arrival = cost + graph.weights[i]
            if arrival <= limit and arrival < times.get(v, float("inf")):
                times[v] = arrival
                heappush(queue, (arrival, v))
    return times


def recommend(graph, times, demand, excluded):
    """Bir istasyonluk açgözlü kapsama. Eşitlikte toplam erişim süresi kullanılır."""
    unmet = {n: count for n, count in demand.items() if times.get(n, 16) > 5}
    candidates = sorted((n for n in unmet if n not in excluded),
                        key=lambda n: (-unmet[n], n))[:24]
    best = None
    for node in candidates:
        reached = service_area(graph, [node], 5)
        gain = sum(unmet.get(v, 0) for v in reached)
        cost = sum(t * unmet[v] for v, t in reached.items() if v in unmet)
        score = (-gain, cost, node)
        if best is None or score < best:
            best = score
    return (best[2], -best[0]) if best else (None, 0)


def heat_cells(points, calls, size):
    counts = Counter()
    for call in calls:
        p = points[call["node_id"]]
        counts[int(p.x() // size), int(p.y() // size)] += 1
    peak = max(counts.values(), default=1)
    return [((x + .5) * size, (y + .5) * size, n / peak) for (x, y), n in counts.items()]
