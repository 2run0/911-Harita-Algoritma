import json
import os
import osmnx as ox

# Yenimahalle merkezli 2 km yarıçaplı araç yol ağı
CENTER = (39.9639, 32.8153)
G = ox.graph_from_point(CENTER, dist=2000, network_type="drive")

nodes = []
node_id_map = {}

for idx, (osm_id, data) in enumerate(G.nodes(data=True)):
    node_id_map[osm_id] = idx
    nodes.append({
        "id": idx,
        "lat": float(data["y"]),
        "lon": float(data["x"]),
        "tip": "KAVSAK"
    })

# Örnek acil durum merkezleri
n = len(nodes)
if n >= 3:
    nodes[0]["tip"] = "HASTANE"
    nodes[n // 3]["tip"] = "ITFAIYE"
    nodes[(2 * n) // 3]["tip"] = "POLIS"

edges = []
for u, v, data in G.edges(data=True):
    length_m = round(float(data.get("length", 50.0)), 2)
    edges.append({
        "u": node_id_map[u],
        "v": node_id_map[v],
        "mesafe_m": length_m,
        "hiz_kmh": 50.0,
        "trafik": 1.0
    })

base_dir = os.path.dirname(os.path.abspath(__file__))
out_path = os.path.join(base_dir, "ankara_yenimahalle.json")
with open(out_path, "w", encoding="utf-8") as f:
    json.dump({"nodes": nodes, "edges": edges}, f, ensure_ascii=False)

print(f"Kaydedildi: {out_path} ({len(nodes)} kavsak, {len(edges)} yol)")