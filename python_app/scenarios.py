"""112 Merkez Ankara Afet & Kriz Senaryoları ve A/B Algoritma Kıyaslama Motoru.

Tekrarlanabilir (seed) coğrafi afet senaryoları üretir:
  1. Merkez Deprem (6,2 Mw · Sıhhiye–Kızılay Hattı)
  2. Bulvar Zincirleme Kaza (Konya / Mevlana Bulvarı – Akköprü Aksı)
  3. Büyük Sanayi Yangını (İskitler – Siteler Bölgesi)
"""

from __future__ import annotations

import math
import random
from typing import Mapping

EARTH_RADIUS_M = 6_371_000.0

AB_MODES = {
    "Atama": (("merge", "greedy", "astar"), ("merge", "knapsack", "astar"), "Greedy", "Knapsack"),
    "Rota": (("merge", "knapsack", "dijkstra"), ("merge", "knapsack", "astar"), "Dijkstra", "A*"),
    "Sıralama": (("heap", "knapsack", "astar"), ("merge", "knapsack", "astar"), "Heap", "Merge"),
    "Tüm grup": (("heap", "greedy", "dijkstra"), ("merge", "knapsack", "astar"), "Grup A", "Grup B"),
}


SCENARIO_CATALOG: dict[str, dict] = {
    "deprem_merkez": {
        "key": "deprem_merkez",
        "title": "Merkez Deprem (6,2 Mw)",
        "subtitle": "Sıhhiye–Kızılay merkez üssü · 45 eşzamanlı çağrı · köprü/bulvar kapanmaları",
        "epicenter_lat": 39.9265,
        "epicenter_lon": 32.8545,
        "inner_radius_m": 1_250.0,
        "outer_radius_m": 2_850.0,
        "call_count": 45,
        "tur_weights": (0.48, 0.30, 0.22),       # SAĞLIK, YANGIN, ASAYİŞ
        "priority_weights": (0.05, 0.12, 0.25, 0.30, 0.28),
        "closed_roads": 7,
        "congested_roads": 18,
        "traffic_mult": 3.4,
        "color": "#E11D48",
    },
    "zincirleme_kaza": {
        "key": "zincirleme_kaza",
        "title": "Bulvar Zincirleme Kaza",
        "subtitle": "Konya Yolu – Beşevler/Akköprü aksı · 26 çağrı · ana arter tıkanması",
        "epicenter_lat": 39.9410,
        "epicenter_lon": 32.8285,
        "inner_radius_m": 720.0,
        "outer_radius_m": 1_850.0,
        "call_count": 26,
        "tur_weights": (0.56, 0.16, 0.28),
        "priority_weights": (0.08, 0.16, 0.26, 0.28, 0.22),
        "closed_roads": 5,
        "congested_roads": 14,
        "traffic_mult": 3.6,
        "color": "#D97706",
    },
    "sanayi_yangini": {
        "key": "sanayi_yangini",
        "title": "Sanayi Büyük Yangını",
        "subtitle": "İskitler–Siteler sanayi hattı · 30 çağrı · güvenlik çemberi yol kapatmaları",
        "epicenter_lat": 39.9560,
        "epicenter_lon": 32.8740,
        "inner_radius_m": 920.0,
        "outer_radius_m": 2_150.0,
        "call_count": 30,
        "tur_weights": (0.30, 0.54, 0.16),
        "priority_weights": (0.05, 0.10, 0.23, 0.32, 0.30),
        "closed_roads": 6,
        "congested_roads": 15,
        "traffic_mult": 3.0,
        "color": "#EA580C",
    },
}


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp * 0.5) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl * 0.5) ** 2
    return 2.0 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


def _weighted_choice(rng: random.Random, items: tuple[int, ...], weights: tuple[float, ...]) -> int:
    total = sum(weights)
    pick = rng.random() * total
    acc = 0.0
    for item, w in zip(items, weights):
        acc += w
        if pick <= acc:
            return item
    return items[-1]


def build_scenario_plan(
    nodes: list[dict],
    edges: list[dict],
    scenario_key: str,
    seed: int = 2026,
) -> dict:
    """Harita düğüm/kenarları üzerinde deterministik afet çağrı ve yol kapanma planı üretir."""
    if scenario_key not in SCENARIO_CATALOG:
        raise ValueError(f"Bilinmeyen afet senaryosu: {scenario_key}")
    spec = SCENARIO_CATALOG[scenario_key]
    rng = random.Random(seed)

    # Harita sınırları merkez üssünü kapsamıyorsa (ör. küçük test haritası) harita ortasını kullan
    lats = [float(n["lat"]) for n in nodes]
    lons = [float(n["lon"]) for n in nodes]
    ep_lat = float(spec["epicenter_lat"])
    ep_lon = float(spec["epicenter_lon"])
    if not (min(lats) <= ep_lat <= max(lats) and min(lons) <= ep_lon <= max(lons)):
        ep_lat = sum(lats) / len(lats)
        ep_lon = sum(lons) / len(lons)

    inner_r = float(spec["inner_radius_m"])
    outer_r = float(spec["outer_radius_m"])
    cos_ep = math.cos(math.radians(ep_lat))
    m_per_lon = 111_320.0 * cos_ep
    m_per_lat = 110_574.0
    outer_r_sq = outer_r * outer_r
    inner_r_sq = inner_r * inner_r

    inner_nodes: list[int] = []
    outer_nodes: list[int] = []
    node_dist_sq: dict[int, float] = {}
    station_ids = {
        int(n["id"]) for n in nodes if str(n.get("tip", "")).upper() in ("HASTANE", "ITFAIYE", "POLIS")
    }

    for n in nodes:
        nid = int(n["id"])
        dx = (float(n["lon"]) - ep_lon) * m_per_lon
        dy = (float(n["lat"]) - ep_lat) * m_per_lat
        d_sq = dx * dx + dy * dy
        node_dist_sq[nid] = d_sq
        if nid in station_ids:
            continue
        if d_sq <= inner_r_sq:
            inner_nodes.append(nid)
        elif d_sq <= outer_r_sq:
            outer_nodes.append(nid)

    all_non_station = [int(n["id"]) for n in nodes if int(n["id"]) not in station_ids] or [
        int(n["id"]) for n in nodes
    ]
    if not inner_nodes:
        sorted_by_d = sorted(all_non_station, key=lambda i: node_dist_sq.get(i, 0.0))
        cut1 = max(1, len(sorted_by_d) // 8)
        cut2 = max(cut1 + 1, len(sorted_by_d) // 3)
        inner_nodes = sorted_by_d[:cut1]
        outer_nodes = sorted_by_d[cut1:cut2] or sorted_by_d[:cut1]
    elif not outer_nodes:
        outer_nodes = list(inner_nodes)

    # Çağrı listesi: %65 iç hasar bölgesi, %35 dış etki halkası
    calls_plan: list[dict] = []
    tur_items = (0, 1, 2)
    prio_items = (1, 2, 3, 4, 5)
    for idx in range(int(spec["call_count"])):
        pool = inner_nodes if (rng.random() < 0.65) else outer_nodes
        nid = rng.choice(pool)
        tur = _weighted_choice(rng, tur_items, spec["tur_weights"])
        prio = _weighted_choice(rng, prio_items, spec["priority_weights"])
        if idx % 5 == 0:
            prio = 5
        elif idx % 5 == 2:
            prio = 1
        # Sabit örnek dağılımı, aynı tohumla iki yöntem de aynı talebi alır.
        demand = 3 if tur == 1 and prio == 5 else 2 if prio >= 4 and idx % 2 == 0 else 1
        calls_plan.append({"node_id": nid, "tur": tur, "oncelik": prio, "ekip_ihtiyaci": demand})

    # Merkez üssü çevresindeki ana yolları kapatma / yoğunlaştırma adayları
    tier_rank = {"trunk": 4, "primary": 3, "secondary": 2, "tertiary": 1, "residential": 0}
    inner_edge_candidates: list[tuple[int, int, int]] = []
    outer_edge_candidates: list[tuple[int, int, int]] = []
    seen_undirected: set[tuple[int, int]] = set()

    for e in edges:
        u, v = int(e["u"]), int(e["v"])
        du_sq = node_dist_sq.get(u, 1e18)
        if du_sq > outer_r_sq * 1.15:
            continue
        if u in station_ids or v in station_ids:
            continue
        key = (u, v) if u < v else (v, u)
        if key in seen_undirected:
            continue
        dv_sq = node_dist_sq.get(v, 1e18)
        mid_sq = 0.5 * (du_sq + dv_sq)
        if mid_sq > outer_r_sq:
            continue
        seen_undirected.add(key)
        hw = str(e.get("highway", "residential")).lower()
        rank = tier_rank.get(hw, 0)
        if mid_sq <= inner_r_sq and rank >= 2:
            inner_edge_candidates.append((rank, u, v))
        elif mid_sq <= outer_r_sq and rank >= 1:
            outer_edge_candidates.append((rank, u, v))

    # Küçük haritalarda highway etiketi yoksa iç bölgedeki herhangi kenarı aday al
    if not inner_edge_candidates:
        for e in edges:
            u, v = int(e["u"]), int(e["v"])
            if u in station_ids or v in station_ids:
                continue
            if node_dist_sq.get(u, 1e18) <= inner_r_sq:
                inner_edge_candidates.append((1, u, v))
    if not outer_edge_candidates:
        outer_edge_candidates = list(inner_edge_candidates)

    rng.shuffle(inner_edge_candidates)
    inner_edge_candidates.sort(key=lambda x: -x[0])
    rng.shuffle(outer_edge_candidates)
    outer_edge_candidates.sort(key=lambda x: -x[0])

    closed_edges: list[tuple[int, int]] = []
    used_pairs: set[tuple[int, int]] = set()
    for _, u, v in inner_edge_candidates:
        if len(closed_edges) >= int(spec["closed_roads"]):
            break
        key = (u, v) if u < v else (v, u)
        if key not in used_pairs:
            used_pairs.add(key)
            closed_edges.append((u, v))

    congested_edges: list[tuple[int, int, float]] = []
    mult = float(spec["traffic_mult"])
    for _, u, v in outer_edge_candidates + inner_edge_candidates:
        if len(congested_edges) >= int(spec["congested_roads"]):
            break
        key = (u, v) if u < v else (v, u)
        if key not in used_pairs:
            used_pairs.add(key)
            congested_edges.append((u, v, mult))

    zone = {
        "key": spec["key"],
        "title": spec["title"],
        "lat": ep_lat,
        "lon": ep_lon,
        "inner_radius_m": inner_r,
        "outer_radius_m": outer_r,
        "color": spec["color"],
    }
    return {
        "spec": dict(spec),
        "zone": zone,
        "calls": calls_plan,
        "closed_edges": closed_edges,
        "congested_edges": congested_edges,
    }


def apply_scenario_to_engine(engine, scenario_key: str, seed: int = 2026, *,
                             preserve_closures: bool = False) -> dict:
    """Verilen SimulationEngine üzerine afet senaryosunu (hasar bölgesi + yol kapanması + çağrılar) uygular."""
    plan = build_scenario_plan(engine.nodes, engine.edges, scenario_key, seed=seed)
    from python_app.simulation import MAX_CALL_COUNT
    if len(engine.pending) + len(plan["calls"]) > MAX_CALL_COUNT:
        raise ValueError("Afet senaryosu için çağrı kapasitesi yetersiz.")
    engine.active_zones = [plan["zone"]]

    # Canlı haritada kapanmaları operatör yönetir. A/B deneyinde afet planı geçerlidir.
    closed = plan["closed_edges"]
    congested = plan["congested_edges"]
    if preserve_closures:
        closed = []
        blocked = {tuple(sorted(pair)) for pair, value in engine.road_modifiers.items() if value == 0}
        congested = [(u, v, mult) for u, v, mult in congested if tuple(sorted((u, v))) not in blocked]
    affected: list[tuple[int, int]] = []
    for u, v in closed:
        engine.set_road_state(u, v, 0.0, bidirectional=True, reroute_active=False)
        affected.extend(((u, v), (v, u)))
    for u, v, mult in congested:
        engine.set_road_state(u, v, mult, bidirectional=True, reroute_active=False)
        affected.extend(((u, v), (v, u)))

    rerouted = engine.reroute_affected_vehicles(affected) if affected else []
    added_calls = [engine.add_call(**c) for c in plan["calls"]]
    engine._prioritize()
    return {
        "scenario": plan["spec"],
        "zone": plan["zone"],
        "added_calls": added_calls,
        "closed_count": len(blocked) if preserve_closures else len(closed),
        "congested_count": len(congested),
        "rerouted_vehicles": rerouted,
    }


def run_crisis_ab_comparison(
    map_data: Mapping,
    scenario_key: str = "deprem_merkez",
    config_a: tuple[str, str, str] = ("heap", "greedy", "dijkstra"),
    config_b: tuple[str, str, str] = ("merge", "knapsack", "astar"),
    max_ticks: int = 60,
    vehicles_per_station: int = 1,
    budget_per_vehicle: int = 12,
    seed: int = 2026,
    shared_csr=None,
    progress_cb=None,
) -> dict:
    """Aynı afet senaryosunu 'Altın Saat' (kısıtlı ekip/bütçe) penceresinde iki C kombinasyonuyla kıyaslar."""
    from python_app.c_bridge import CSRGraph
    from python_app.simulation import SimulationEngine, SLA_THRESHOLD_MIN

    nodes = list(map_data["nodes"])
    edges = list(map_data.get("edges", []))
    main_plan = build_scenario_plan(nodes, edges, scenario_key, seed=seed)
    wave2_plan = build_scenario_plan(nodes, edges, scenario_key, seed=seed + 77)

    csr = shared_csr if shared_csr is not None else (
        CSRGraph(nodes, edges, weight_mode="time_min", undirected=not any("oneway" in e for e in edges)) if edges else None
    )

    results: list[dict] = []
    configs = (("A", config_a), ("B", config_b))

    try:
        for idx, (tag, (sort_a, disp_a, route_a)) in enumerate(configs):
            if csr is not None:
                csr.reset_all_edges()
            eng = SimulationEngine(
                map_data=map_data,
                csr_graph=csr,
                vehicles_per_station=vehicles_per_station,
                sort_algo=sort_a,
                dispatch_algo=disp_a,
                route_algo=route_a,
                budget_per_vehicle=budget_per_vehicle,
                seed=seed,
            )
            for u, v in main_plan["closed_edges"]:
                eng.set_road_state(u, v, 0.0, bidirectional=True, reroute_active=False)
            for u, v, mult in main_plan["congested_edges"]:
                eng.set_road_state(u, v, mult, bidirectional=True, reroute_active=False)
            for c in main_plan["calls"]:
                eng.add_call(**c)

            order_breaks = 0
            for t in range(1, max_ticks + 1):
                if t in (12, 24):
                    offset = 0 if t == 12 else 12
                    for c in wave2_plan["calls"][offset : offset + 12]:
                        eng.add_call(**c)
                    if t == 12:
                        for u, v in wave2_plan["closed_edges"][:3]:
                            eng.set_road_state(u, v, 0.0, bidirectional=True, reroute_active=True)
                eng.tick()
                trace = eng.last_decision
                if trace and trace["tick"] == eng.now:
                    calls = trace["calls"]
                    order_breaks += sum(a["puan"] == b["puan"] and a["id"] > b["id"]
                                        for a, b in zip(calls, calls[1:]))
                if progress_cb is not None and t % 6 == 0:
                    base_pct = idx * 50
                    progress_cb(min(99, base_pct + int(t * 50 / max_ticks)))
                if t >= 35 and eng.is_idle():
                    break

            st = eng.get_stats()
            waits = eng._wait_times + [eng.now - c["gelis_tick"] for c in eng.pending]
            # Gecikme ödülünden bağımsız kurtarılan saf aciliyet puanı (oncelik * 100)
            pure_completed_score = sum(float(rec["call"]["oncelik"]) * 100.0 for rec in eng.completed)
            pure_assigned_score = pure_completed_score + sum(
                float(rec["call"]["oncelik"]) * 100.0 for rec in eng._active.values()
            )
            total_c_ms = (
                float(st["toplam_dispatch_ms"])
                + float(st["adim_rota_ms"])
                + float(st.get("toplam_sort_ms", 0.0))
            )
            results.append(
                {
                    "tag": tag,
                    "label": f"{disp_a.upper()} + {route_a.upper()} + {sort_a.upper()}",
                    "sort_algo": sort_a,
                    "dispatch_algo": disp_a,
                    "route_algo": route_a,
                    "ticks_elapsed": eng.now,
                    "toplam_ihbar": st["toplam_ihbar"],
                    "tamamlanan": st["tamamlanan"],
                    "atanan": st["atanan"],
                    "bekleyen": st["bekleyen"],
                    "kritik_bekleyen": sum(c["oncelik"] == 5 for c in eng.pending),
                    "varan": st["varan"],
                    "kurtarilan_saf_puan": pure_assigned_score,
                    "tamamlanan_saf_puan": pure_completed_score,
                    "toplam_atanan_puan": st["toplam_atanan_puan"],
                    "gozlenen_bekleme_dk": sum(waits) / len(waits) if waits else 0,
                    "en_uzun_bekleme_dk": max(waits, default=0),
                    "geciken": sum(w >= SLA_THRESHOLD_MIN for w in waits),
                    "sira_ihlali": order_breaks,
                    "ortalama_bekleme_dk": st["ortalama_bekleme_dk"],
                    "ortalama_varis_dk": st["ortalama_varis_dk"],
                    "toplam_taranan_dugum": st["toplam_taranan_dugum"],
                    "route_metrics": st["route_metrics"],
                    "ortalama_taranan_dugum": st["ortalama_taranan_dugum"],
                    "toplam_dispatch_ms": st["toplam_dispatch_ms"],
                    "toplam_rota_ms": st["toplam_rota_ms"],
                    "toplam_c_ms": total_c_ms,  # Eski istemciler için köprü dahil süre
                    **{k: st[k] for k in ("toplam_adim_ms", "toplam_hazirlik_ms", "toplam_girdi_ms",
                                           "adim_rota_ms", "girdi_rota_ms", "toplam_motor_ms",
                                           "toplam_yardimci_sort_ms", "toplam_eslestirme_ms",
                                           "toplam_sort_ms")},
                    "yeniden_rotalama": st.get("yeniden_rotalama", 0),
                }
            )
    finally:
        if csr is not None:
            csr.reset_all_edges()

    if progress_cb is not None:
        progress_cb(100)

    return {
        "scenario": main_plan["spec"],
        "seed": seed,
        "max_ticks": max_ticks,
        "run_a": results[0],
        "run_b": results[1],
    }
