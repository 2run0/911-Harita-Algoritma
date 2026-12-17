import gzip
import json
import math
import os
import re
import shutil
import time
import urllib.parse
import urllib.request
from collections import deque

# "Goldilocks" Merkez Ankara Dikdörtgeni (~12.4 km x 9.5 km)
SOUTH_LAT, NORTH_LAT = 39.9000, 39.9850
WEST_LON, EAST_LON = 32.7600, 32.9050

# Birbirinden tamamen bağımsız Overpass altyapıları (eski lz4/z takma adları çıkarıldı)
OVERPASS_ENDPOINTS = [
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
]

FOSSGIS_STATUS_URL = "https://overpass-api.de/api/status"

SPEED_KMH = {
    "motorway": 90, "motorway_link": 60,
    "trunk": 80, "trunk_link": 50,
    "primary": 65, "primary_link": 45,
    "secondary": 50, "secondary_link": 40,
    "tertiary": 40, "tertiary_link": 30,
    "unclassified": 30, "residential": 30, "living_street": 20,
}


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def in_bbox(lat: float, lon: float, margin: float = 0.0) -> bool:
    return (SOUTH_LAT - margin <= lat <= NORTH_LAT + margin) and (
        WEST_LON - margin <= lon <= EAST_LON + margin
    )


def wait_for_overpass_slot():
    """overpass-api.de üzerinde boş slot yoksa gereken soğuma süresini otomatik bekler."""
    try:
        req = urllib.request.Request(
            FOSSGIS_STATUS_URL,
            headers={"User-Agent": "BMT317-GaziUni-911Sim/2.2"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            status_txt = resp.read().decode("utf-8", errors="ignore")
        if "slots available now" in status_txt and not status_txt.count("0 slots available now"):
            return
        waits = [int(x) for x in re.findall(r"in (\d+) seconds", status_txt)]
        if waits:
            wait_s = min(max(min(waits) + 2, 3), 35)
            print(f"\n     [Kota Beklemesi: {wait_s} sn]...", end=" ", flush=True)
            time.sleep(wait_s)
    except Exception:
        pass


def _fetch_single_tile(s: float, w: float, n: float, e: float) -> dict:
    bbox = f"{s:.6f},{w:.6f},{n:.6f},{e:.6f}"
    # Uzun otoyol/ormanların Ankara dışındaki düğümlerini çekmemek için kırpma kutusu
    cs, cw = SOUTH_LAT - 0.012, WEST_LON - 0.012
    cn, ce = NORTH_LAT + 0.012, EAST_LON + 0.012
    clip_bbox = f"{cs:.6f},{cw:.6f},{cn:.6f},{ce:.6f}"

    query = f"""
    [out:json][timeout:60];
    (
      way["highway"~"^(motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street)"]({bbox});
      way["leisure"~"^(park|garden|nature_reserve|stadium)$"]({bbox});
      way["landuse"~"^(forest|grass|recreation_ground|meadow)$"]({bbox});
      way["natural"~"^(water|wood)$"]({bbox});
      way["amenity"~"^(hospital|fire_station|police|university)$"]({bbox});
      node["amenity"~"^(hospital|fire_station|police)$"]({bbox});
    );
    out body qt;
    node(w)({clip_bbox});
    out skel qt;
    """
    payload = urllib.parse.urlencode({"data": query}).encode("utf-8")

    for round_no in range(3):
        for url in OVERPASS_ENDPOINTS:
            if "overpass-api.de" in url:
                wait_for_overpass_slot()
            try:
                req = urllib.request.Request(
                    url,
                    data=payload,
                    headers={
                        "User-Agent": "BMT317-GaziUni-911Sim/2.2",
                        "Accept-Encoding": "gzip",
                    },
                )
                with urllib.request.urlopen(req, timeout=65) as resp:
                    raw_bytes = resp.read()
                    if resp.headers.get("Content-Encoding") == "gzip":
                        raw_bytes = gzip.decompress(raw_bytes)
                    text = raw_bytes.decode("utf-8", errors="replace").lstrip()
                    if not text.startswith("{"):
                        raise ValueError("Sunucu JSON yerine HTML hata sayfasi dondurdu")
                    data = json.loads(text)
                    if "elements" in data:
                        return data
            except Exception as exc:
                wait_s = 4 * (round_no + 1)
                print(f"\n   ! Gecici hata ({url}): {exc} -> {wait_s} sn sonra yedek deneniyor...", end=" ", flush=True)
                time.sleep(wait_s)

    raise RuntimeError("Bu karo icin hicbir Overpass sunucusundan yanit alinamadi.")


def fetch_osm_tiled(cache_dir: str, rows: int = 2, cols: int = 2) -> dict:
    """Bölgeyi 2x2 = 4 optimize karoda indirir ve her karoyu diske önbellekler."""
    os.makedirs(cache_dir, exist_ok=True)
    lat_step = (NORTH_LAT - SOUTH_LAT) / rows
    lon_step = (EAST_LON - WEST_LON) / cols
    pad = 0.0008

    merged_nodes = {}
    merged_ways = {}
    total_tiles = rows * cols
    tile_no = 0

    print(f"Merkez Ankara {total_tiles} parca halinde indiriliyor (Disk onbellegi aktif)...")
    for r in range(rows):
        for c in range(cols):
            tile_no += 1
            s = max(SOUTH_LAT, SOUTH_LAT + r * lat_step - pad)
            n = min(NORTH_LAT, SOUTH_LAT + (r + 1) * lat_step + pad)
            w = max(WEST_LON, WEST_LON + c * lon_step - pad)
            e = min(EAST_LON, WEST_LON + (c + 1) * lon_step + pad)

            cache_file = os.path.join(cache_dir, f"tile_{rows}x{cols}_{r}_{c}.json.gz")
            if os.path.exists(cache_file):
                print(f"  [{tile_no}/{total_tiles}] Onbellekten okundu ({cache_file})")
                with gzip.open(cache_file, "rt", encoding="utf-8") as cf:
                    tile_data = json.load(cf)
            else:
                t0 = time.time()
                print(f"  [{tile_no}/{total_tiles}] Karo indiriliyor ({s:.3f},{w:.3f} -> {n:.3f},{e:.3f})...", end=" ", flush=True)
                tile_data = _fetch_single_tile(s, w, n, e)
                with gzip.open(cache_file, "wt", encoding="utf-8") as cf:
                    json.dump(tile_data, cf)
                print(f"Tamam ({time.time() - t0:.1f} sn)")
                if tile_no < total_tiles:
                    time.sleep(2.5)  # Kota aşımını önlemek için kısa bekleme

            for el in tile_data.get("elements", []):
                eid = el["id"]
                if el["type"] == "node":
                    prev = merged_nodes.get(eid)
                    if prev is None or ("tags" in el and "tags" not in prev):
                        merged_nodes[eid] = el
                elif el["type"] == "way":
                    merged_ways[eid] = el

    print(f"Birlestirildi -> Ham OSM Dugum: {len(merged_nodes):,} | Ham OSM Yol/Alan: {len(merged_ways):,}")
    return {"elements": list(merged_nodes.values()) + list(merged_ways.values())}


def normalize_highway(tag: str) -> str:
    if tag.startswith(("motorway", "trunk")):
        return "trunk"
    if tag.startswith("primary"):
        return "primary"
    if tag.startswith("secondary"):
        return "secondary"
    if tag.startswith("tertiary"):
        return "tertiary"
    return "residential"


def clamp_coord(lat: float, lon: float) -> list:
    c_lat = min(max(lat, SOUTH_LAT), NORTH_LAT)
    c_lon = min(max(lon, WEST_LON), EAST_LON)
    return [round(c_lat, 6), round(c_lon, 6)]


def build_dataset(raw: dict) -> dict:
    osm_nodes = {}
    road_ways = []
    polygons = []
    poi_candidates = []

    tip_map = {"hospital": "HASTANE", "fire_station": "ITFAIYE", "police": "POLIS"}
    allowed_hw = set(SPEED_KMH.keys())

    for el in raw.get("elements", []):
        if el["type"] == "node":
            osm_nodes[el["id"]] = (el["lat"], el["lon"])
            tags = el.get("tags")
            if tags:
                amenity = tags.get("amenity")
                if amenity in tip_map and in_bbox(el["lat"], el["lon"]):
                    poi_candidates.append((el["lat"], el["lon"], tip_map[amenity], tags.get("name", "")))

    for el in raw.get("elements", []):
        if el["type"] != "way":
            continue
        tags = el.get("tags")
        if not tags:
            continue
        raw_nids = el.get("nodes", [])
        is_closed = len(raw_nids) >= 4 and raw_nids[0] == raw_nids[-1]
        nids = [nid for nid in raw_nids if nid in osm_nodes]
        if len(nids) < 2:
            continue

        if "highway" in tags:
            if tags["highway"] in allowed_hw:
                road_ways.append((nids, tags))
            continue

        amenity = tags.get("amenity", "")
        if amenity in tip_map:
            lats = [osm_nodes[nid][0] for nid in nids]
            lons = [osm_nodes[nid][1] for nid in nids]
            c_lat, c_lon = sum(lats) / len(lats), sum(lons) / len(lons)
            if in_bbox(c_lat, c_lon):
                poi_candidates.append((c_lat, c_lon, tip_map[amenity], tags.get("name", "")))

        if is_closed and len(nids) >= 3:
            if nids[0] != nids[-1]:
                nids.append(nids[0])
            lats = [osm_nodes[nid][0] for nid in nids]
            lons = [osm_nodes[nid][1] for nid in nids]
            c_lat, c_lon = sum(lats) / len(lats), sum(lons) / len(lons)
            if not in_bbox(c_lat, c_lon, margin=0.005):
                continue

            if haversine_m(min(lats), min(lons), max(lats), max(lons)) < 45.0:
                continue

            kind = None
            if tags.get("natural") == "water":
                kind = "water"
            elif (
                "leisure" in tags
                or tags.get("landuse") in ("forest", "grass", "recreation_ground", "meadow")
                or tags.get("natural") == "wood"
            ):
                kind = "park"
            elif amenity in ("hospital", "university"):
                kind = "campus"

            if kind:
                coords = [clamp_coord(*osm_nodes[nid]) for nid in nids]
                polygons.append({
                    "kind": kind,
                    "name": tags.get("name", ""),
                    "coords": coords,
                })

    adj_undirected = {}
    raw_directed_edges = []

    for nids, tags in road_ways:
        hw_raw = tags.get("highway", "residential")
        hw_tier = normalize_highway(hw_raw)
        name = tags.get("name", "").strip()
        oneway_tag = tags.get("oneway", "no")
        is_oneway = oneway_tag in ("yes", "true", "1") or hw_raw in ("motorway", "motorway_link")
        is_reverse = oneway_tag == "-1"
        speed_mps = SPEED_KMH.get(hw_raw, 30) / 3.6

        for i in range(len(nids) - 1):
            u_osm, v_osm = nids[i], nids[i + 1]
            if u_osm == v_osm:
                continue
            lat1, lon1 = osm_nodes[u_osm]
            lat2, lon2 = osm_nodes[v_osm]
            if not (in_bbox(lat1, lon1) and in_bbox(lat2, lon2)):
                continue

            dist = round(haversine_m(lat1, lon1, lat2, lon2), 2)
            if dist <= 0:
                continue
            time_s = round(dist / speed_mps, 2)

            adj_undirected.setdefault(u_osm, []).append(v_osm)
            adj_undirected.setdefault(v_osm, []).append(u_osm)

            if is_reverse:
                raw_directed_edges.append((v_osm, u_osm, dist, time_s, hw_tier, name, True))
            elif is_oneway:
                raw_directed_edges.append((u_osm, v_osm, dist, time_s, hw_tier, name, True))
            else:
                raw_directed_edges.append((u_osm, v_osm, dist, time_s, hw_tier, name, False))
                raw_directed_edges.append((v_osm, u_osm, dist, time_s, hw_tier, name, False))

    visited = set()
    largest_cc = set()
    for start_node in adj_undirected:
        if start_node in visited:
            continue
        comp = set()
        q = deque([start_node])
        visited.add(start_node)
        while q:
            curr = q.popleft()
            comp.add(curr)
            for nxt in adj_undirected[curr]:
                if nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        if len(comp) > len(largest_cc):
            largest_cc = comp

    sorted_osm_ids = sorted(largest_cc)
    osm_to_idx = {osm_id: idx for idx, osm_id in enumerate(sorted_osm_ids)}

    nodes = []
    node_streets = [""] * len(sorted_osm_ids)

    for osm_id, idx in osm_to_idx.items():
        lat, lon = osm_nodes[osm_id]
        nodes.append({
            "id": idx,
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "tip": "NORMAL",
            "name": "",
        })

    edges = []
    seen_directed = set()
    for u_osm, v_osm, dist, time_s, hw_tier, name, is_oneway in raw_directed_edges:
        u = osm_to_idx.get(u_osm)
        v = osm_to_idx.get(v_osm)
        if u is None or v is None or (u, v) in seen_directed:
            continue
        seen_directed.add((u, v))
        edges.append({
            "u": u,
            "v": v,
            "weight": dist,
            "time_s": time_s,
            "highway": hw_tier,
            "name": name,
            "oneway": is_oneway,
        })
        if name:
            if not node_streets[u]:
                node_streets[u] = name
            if not node_streets[v]:
                node_streets[v] = name

    for i, n in enumerate(nodes):
        n["street"] = node_streets[i]

    fallback_centers = [
        (39.9634, 32.8095, "HASTANE", "Yenimahalle Devlet Hastanesi"),
        (39.9685, 32.8415, "HASTANE", "Etlik Şehir Hastanesi"),
        (39.9325, 32.8605, "HASTANE", "İbni Sina / Sıhhiye Hastanesi"),
        (39.9210, 32.8155, "HASTANE", "Gazi Üni. Hastanesi (Emek)"),
        (39.9515, 32.8520, "ITFAIYE", "Ankara Merkez İtfaiyesi (İskitler)"),
        (39.9698, 32.8215, "ITFAIYE", "Yenimahalle İtfaiye İstasyonu"),
        (39.9145, 32.8330, "ITFAIYE", "Çankaya / Bahçelievler İtfaiyesi"),
        (39.9652, 32.8158, "POLIS", "Yenimahalle İlçe Emniyet Md."),
        (39.9475, 32.8340, "POLIS", "Ankara İl Emniyet Md. (Akköprü)"),
        (39.9208, 32.8540, "POLIS", "Çankaya İlçe Emniyet Md. (Kızılay)"),
    ]

    poi_candidates.sort(key=lambda x: (0 if x[3] else 1))
    placed_coords = {"HASTANE": [], "ITFAIYE": [], "POLIS": []}
    used_nodes = set()
    max_per_type = 8

    def snap_center(lat: float, lon: float, tip: str, label: str):
        if len(placed_coords[tip]) >= max_per_type:
            return
        for plat, plon in placed_coords[tip]:
            if haversine_m(lat, lon, plat, plon) < 950.0:
                return

        best_id, best_d = -1, float("inf")
        for n in nodes:
            if n["id"] in used_nodes:
                continue
            d = (n["lat"] - lat) ** 2 + ((n["lon"] - lon) * 0.766) ** 2
            if d < best_d:
                best_d = d
                best_id = n["id"]

        if best_id != -1 and best_d < 0.00025:
            used_nodes.add(best_id)
            placed_coords[tip].append((nodes[best_id]["lat"], nodes[best_id]["lon"]))
            nodes[best_id]["tip"] = tip
            nodes[best_id]["name"] = label or f"Ankara {tip.capitalize()} Birimi"

    for lat, lon, tip, label in fallback_centers + poi_candidates:
        snap_center(lat, lon, tip, label)

    return {
        "meta": {
            "region": "Ankara Merkez (Yenimahalle - Ulus - Gazi - Kizilay)",
            "bbox": [SOUTH_LAT, WEST_LON, NORTH_LAT, EAST_LON],
            "num_nodes": len(nodes),
            "num_edges": len(edges),
            "num_polygons": len(polygons),
            "centers": {k: len(v) for k, v in placed_coords.items()},
        },
        "nodes": nodes,
        "edges": edges,
        "polygons": polygons,
    }


if __name__ == "__main__":
    out_dir = os.path.dirname(os.path.abspath(__file__))
    cache_folder = os.path.join(out_dir, ".tile_cache")

    raw_data = fetch_osm_tiled(cache_dir=cache_folder, rows=2, cols=2)
    dataset = build_dataset(raw_data)

    out_path = os.path.join(out_dir, "ankara_merkez.json.gz")
    with gzip.open(out_path, "wt", encoding="utf-8") as f:
        json.dump(dataset, f, ensure_ascii=False, separators=(",", ":"))

    # Başarıyla tamamlandığında geçici karo önbelleğini temizle
    shutil.rmtree(cache_folder, ignore_errors=True)

    size_mb = os.path.getsize(out_path) / (1024 * 1024)
    m = dataset["meta"]
    print(f"\nTamamlandi -> {out_path} ({size_mb:.2f} MB)")
    print(f"Dugum: {m['num_nodes']:,} | Yonlu Kenar: {m['num_edges']:,} | Poligon: {m['num_polygons']:,}")
    print(f"Merkezler: {m['centers']}")