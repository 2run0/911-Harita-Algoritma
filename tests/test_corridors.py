"""Cadde seçimi, tek yön ve yol adları için küçük yönlü graf kontrolleri."""
import unittest

from python_app.simulation import SimulationEngine


def model(edges, street="Meydan"):
    nodes = [dict(id=i, lat=39.9, lon=32.8 + .001*i, street=street if i == 0 else "Yan yol")
             for i in range(6)]
    links = [dict(u=u, v=v, name=name, oneway=True, weight=100, time_s=seconds)
             for u, v, name, seconds in edges]
    return SimulationEngine(map_data=dict(nodes=nodes, edges=links), stations={0: [5]})


class CorridorTests(unittest.TestCase):
    def test_ankara_all_junctions(self):
        e = SimulationEngine()
        graph = e.csr_graph
        # Grafın ad tablosundan bağımsız olarak kaynak haritayla karşılaştır.
        names = {(edge["u"], edge["v"]): edge.get("name", "").strip() for edge in e.edges}
        stations = {node for group in e.stations.values() for node in group}
        for node in e.nodes:
            anchor = node["id"]
            street = node.get("street", "").strip()
            pairs, _ = e.apply_corridor_modifier(anchor, 0)
            if not pairs:
                self.assertFalse(e.road_modifiers, anchor)
                adjacent = [(anchor, v) for v in graph.neighbors_of(anchor) if v not in stations]
                adjacent.extend((u, anchor) for u in graph.incoming_to(anchor) if u not in stations)
                self.assertFalse(any(names.get(edge) == street for edge in adjacent), anchor)
                continue
            self.assertLessEqual(len(pairs), 4)
            self.assertIn(anchor, pairs[0])
            changed = set(e.road_modifiers)
            self.assertTrue(set(pairs) <= changed)
            self.assertEqual({names[pair] for pair in changed}, {street}, anchor)
            self.assertTrue(all(graph.edge_weight(*pair) >= 1e8 for pair in changed))
            e.clear_road_modifiers()
            base = {pair: graph.edge_weight(*pair) for pair in changed}
            traffic, _ = e.apply_corridor_modifier(anchor, 3.2)
            self.assertEqual(traffic, pairs)
            self.assertEqual(set(e.road_modifiers), changed)
            for pair in changed:
                self.assertAlmostEqual(graph.edge_weight(*pair), base[pair] * 3.2, places=4)
            e.clear_road_modifiers()
            for pair in changed:
                self.assertEqual(graph.edge_weight(*pair), base[pair])

    def test_branch_stops_at_street_change(self):
        e = model([(0, 1, "Yan yol", 60), (0, 2, "Meydan", 60), (2, 3, "Meydan", 60),
                   (3, 4, "Yan yol", 60), (2, 0, "Meydan", 60)])
        self.assertEqual(e.travel_time(0, 4), 3)
        pairs, _ = e.apply_corridor_modifier(0, 0)
        self.assertEqual(pairs, [(0, 2), (2, 3)])
        self.assertEqual(set(e.road_modifiers), {(0, 2), (2, 0), (2, 3)})
        self.assertEqual(e.travel_time(0, 4), -1)
        e.clear_road_modifiers()
        self.assertEqual(e.travel_time(0, 4), 3)

    def test_incoming_only_preserves_direction(self):
        e = model([(0, 1, "Yan yol", 60), (1, 0, "Meydan", 60), (2, 1, "Meydan", 60)])
        pairs, _ = e.apply_corridor_modifier(0, 3.2, max_segments=1)
        self.assertEqual(pairs, [(1, 0)])
        self.assertEqual(e.road_modifiers, {(1, 0): 3.2})
        self.assertEqual(e.travel_time(0, 1), 1)
        self.assertEqual(e.travel_time(1, 0), 4)
        self.assertEqual(e.travel_time(1, 2), -1)

    def test_unknown_or_ambiguous_street(self):
        for name in ("", "Başka cadde"):
            e = model([(0, 1, "A", 60), (0, 2, "B", 60)], name)
            self.assertEqual(e.apply_corridor_modifier(0, 0), ([], []))
            self.assertFalse(e.road_modifiers)

    def test_unnamed_road_stops_after_one_segment(self):
        e = model([(0, 1, "", 60), (1, 2, "", 60)], "")
        self.assertEqual(e.apply_corridor_modifier(0, 0)[0], [(0, 1)])

    def test_parallel_edges_follow_minimum_cost(self):
        e = model([(0, 1, "Yan yol", 120), (0, 1, "Meydan", 60), (0, 1, "Diğer", 90)])
        self.assertEqual(e.csr_graph.edge_name(0, 1), "Meydan")
        self.assertEqual(e.apply_corridor_modifier(0, 0, max_segments=0), ([], []))
        self.assertEqual(e.apply_corridor_modifier(0, 3.2)[0], [(0, 1)])
        self.assertAlmostEqual(e.csr_graph.edge_weight(0, 1), 3.2)
