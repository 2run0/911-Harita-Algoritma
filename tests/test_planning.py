import os
import unittest
from python_app.simulation import SimulationEngine
from python_app.planning import service_area, recommend


class PlanningTest(unittest.TestCase):
    def setUp(self):
        data = {"nodes": [dict(id=i, lat=39, lon=32+i/1000) for i in range(5)],
                "edges": [dict(u=i, v=i+1, time_s=300, oneway=True,
                               highway="primary" if i == 0 else "residential") for i in range(4)]}
        self.e = SimulationEngine(map_data=data, stations={0:[0], 1:[1], 2:[2]})
        self.g = self.e.csr_graph

    def test_directed_bands(self):
        self.assertEqual(service_area(self.g, [0]), {0:0, 1:5, 2:10, 3:15})
        self.assertEqual(service_area(self.g, [2, 4]), {2:0, 3:5, 4:0})
        self.e.set_road_state(1, 2, 0)
        self.assertEqual(service_area(self.g, [0]), {0:0, 1:5})

    def test_weighted_gain(self):
        area = service_area(self.g, [0])
        self.assertEqual(recommend(self.g, area, {1:9, 2:1, 3:3, 4:4}, {0}), (3,7))
        self.assertEqual(recommend(self.g, area, {1:9}, {0}), (None,0))

    def test_hour_and_closures(self):
        self.assertEqual(self.e.travel_time(0,1), 5)
        self.e.set_dynamic_traffic(True)
        self.assertEqual(self.e.travel_time(0,1), 6)
        self.e.set_road_state(0,1,0)
        self.e.run(10)
        self.assertEqual(self.e.travel_time(0,1), -1)
        self.e.clear_road_modifiers()
        self.assertEqual(self.e.travel_time(0,1), 7)
        self.e.set_road_state(0,1,2)
        self.e.run(20)
        self.assertEqual(self.g.edge_weight(0,1), 18)
        self.assertEqual(self.g.edge_weight(1,2), 5)
        self.e.set_dynamic_traffic(False)
        self.assertEqual(self.g.edge_weight(0,1), 10)

    def wait_for_layers(self, m):
        from PyQt6.QtWidgets import QApplication
        self.assertTrue(m.layer_pool.waitForDone(15000))
        QApplication.processEvents()
        self.assertFalse(m.layer_pending)
        self.assertNotIn("hesaplanamadı", m.layers_button.toolTip())

    def test_panel_layers_replay_and_reset(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from python_app.control_panel import QApplication, ControlPanel
        app = QApplication.instance() or QApplication([])
        p = ControlPanel()
        self.addCleanup(p.close)
        m = p.map_widget
        for _ in range(6):
            p.add_random_batch()
        m.act_heat.trigger()
        m.act_coverage.trigger()
        m.act_recommend.trigger()
        m.act_dynamic.trigger()
        self.wait_for_layers(m)
        self.assertTrue(m.heat_cells)
        self.assertTrue(m.traffic_text)
        self.assertEqual(m.service_group.checkedAction().text(), "Tümü")
        self.assertEqual(set(m.areas), {0, 1, 2})
        self.assertTrue(m.suggestions)
        for kind, (times, bands) in m.areas.items():
            self.assertEqual(len(bands), 3)
            self.assertEqual(sum(len(b) for b in bands), len(times))
            for src in p.engine.stations[kind]:
                self.assertEqual(times[src], 0)
        for kind, node in m.suggestions.items():
            self.assertTrue(m.station_actions[kind].isVisible())
            m.station_actions[kind].trigger()
            self.assertTrue(m.rect().contains(m.world_to_screen(m.world_pts[node]).toPoint()))
        original = m.suggestions.copy()
        runs = m.planning_metrics["coverage"]["runs"]
        for kind, action in enumerate(m.service_group.actions()[1:]):
            action.trigger()
            self.wait_for_layers(m)
            self.assertEqual(m.visible_services, (kind,))
            self.assertEqual(m.suggestions, {k:v for k,v in original.items() if k == kind})
            self.assertFalse(m.grab().isNull())
        m.service_group.actions()[0].trigger()
        self.wait_for_layers(m)
        self.assertEqual(m.suggestions, original)
        self.assertEqual(m.planning_metrics["coverage"]["runs"], runs)
        self.assertFalse(m.grab().isNull())
        p.replay_run()
        self.assertTrue(p.engine.dynamic_traffic)
        self.assertEqual(len(p.engine.pending),18)
        p.reset_simulation()
        self.wait_for_layers(m)
        self.assertFalse(m.heat_cells)
        self.assertFalse(m.suggestions)
        self.assertFalse(m.station_menu.menuAction().isVisible())
        self.assertFalse(m.traffic_text)
        self.assertEqual(p.engine.csr_graph.traffic_factor,1)

    def test_shared_station_location(self):
        os.environ.setdefault("QT_QPA_PLATFORM","offscreen")
        from python_app.control_panel import QApplication, ControlPanel
        app = QApplication.instance() or QApplication([])
        p = ControlPanel()
        self.addCleanup(p.close)
        m = p.map_widget
        m.act_coverage.trigger()
        self.wait_for_layers(m)
        node = next(n for n in range(len(m.nodes)) if n not in m._center_ids
                    and all(times.get(n, 16) > 5 for times, _ in m.areas.values()))
        for kind in range(3):
            p.call_type_combo.setCurrentIndex(kind)
            p.add_map_call(node)
        m.act_recommend.trigger()
        self.wait_for_layers(m)
        self.assertEqual(m.suggestions, dict.fromkeys(range(3), node))
        self.assertTrue(all(a.isVisible() for a in m.station_actions))
        m.station_actions[0].trigger()
        self.assertFalse(m.grab().isNull())
        m.act_recommend.trigger()
        self.assertFalse(m.suggestions)

    def test_outdated_layer_result_is_ignored(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from python_app.control_panel import QApplication, ControlPanel
        app = QApplication.instance() or QApplication([])
        p = ControlPanel()
        self.addCleanup(p.close)
        m = p.map_widget
        m.act_coverage.trigger()
        old_revision = m.layer_revision
        self.assertTrue(m.layer_pending)
        m.act_coverage.trigger()
        m._layers_ready(old_revision, ({0: ({}, [])}, {}, [(0, 0, 1)], {}))
        self.wait_for_layers(m)
        self.assertFalse(m.areas)
        self.assertFalse(m.heat_cells)
        self.assertFalse(m.planning_metrics)
