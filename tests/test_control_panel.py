"""Komuta panelinin arama, geçmiş ve canlı konum kontrolleri."""
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from python_app.control_panel import QApplication, ControlPanel, QLineF, YOLDA


class PanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.panel = ControlPanel()
        cls.panel.resize(1240, 700)

    @classmethod
    def tearDownClass(cls):
        cls.panel.close()

    def setUp(self):
        self.panel.reset_simulation()

    def test_partial_batch_replay(self):
        from unittest.mock import patch
        p = self.panel
        with patch("python_app.simulation.MAX_CALL_COUNT", 4), patch("python_app.control_panel.MAX_CALL_COUNT", 4):
            p.add_random_batch()
            self.assertEqual(p.random_calls_button.text(), "+1 Örnek")
            p.add_random_batch()
            self.assertIn("1 örnek", p.event_log.item(0).text())
            self.assertFalse(p.random_calls_button.isEnabled())
            p.add_random_batch()
            expected = list(p.engine.pending)
            timeline = p._timeline
            self.assertEqual(timeline[0], [("batch", (3,)), ("batch", (1,))])
            p.reset_simulation()
            p._timeline = timeline
            p._play_inputs()
            self.assertEqual(p.engine.pending, expected)

    def test_dispatch_summary(self):
        from python_app.control_panel import BenchmarkWorker
        p = self.panel
        p.bench_suite_combo.setCurrentIndex(p.bench_suite_combo.findData("dispatch"))
        self.assertFalse(p.dispatch_data.isHidden())
        self.assertTrue(p.distribution_combo.isHidden())
        for key, last, highest in [("trap", "0.74", "10.74"), ("random", "0.02", "3.42")]:
            data = BenchmarkWorker("dispatch", {}, distribution=key)._run_dispatch_suite()
            self.assertIn(f"1.000 çağrıda fark %{last}", data["summary"])
            self.assertIn(f"En yüksek fark %{highest} (20 çağrı)", data["summary"])
        p.bench_suite_combo.setCurrentIndex(0)

    def test_study_dialog(self):
        from PyQt6.QtCore import QTimer
        from PyQt6.QtWidgets import QLabel, QTableWidget, QTabWidget
        snapshots = []

        def inspect():
            dialog = self.app.activeModalWidget()
            tabs = dialog.findChild(QTabWidget)
            if tabs:
                for i in range(tabs.count()):
                    tabs.setCurrentIndex(i)
                    table = tabs.widget(i).findChild(QTableWidget)
                    snapshots.append((tabs.tabText(i), table.rowCount()))
                snapshots.append(any("Canlı uygulama" in label.text()
                                     for label in tabs.widget(3).findChildren(QLabel)))
            dialog.accept()

        QTimer.singleShot(100, inspect)
        self.panel.study_button.click()
        self.assertEqual(snapshots, [("Kriz", 18), ("Bekleme", 6), ("Küçük atamalar", 21), ("Bellek", 90), True])

    def test_search_filters_and_history(self):
        p = self.panel
        p.priority_spin.setValue(3)
        p.add_map_call(p.engine.stations[0][0])
        for invalid in ("4294967296", "²", "9" * 5000):
            p.search_input.setText(invalid)
            p.search_call_by_id()
            self.assertIn("2147483647", p.search_feedback.text())
        p.search_input.setText("#0")
        for index in (1, 0, 2):
            p.critical_filter.setChecked(True)
            p.search_call_by_id()
            self.assertFalse(p.critical_filter.isChecked())
            self.assertEqual(p.call_stack.currentIndex(), index)
            self.assertEqual(p.call_stack.currentWidget().currentRow(), 0)
            for _ in range({1: 1, 0: 14, 2: 0}[index]):
                p._execute_tick()
        self.assertEqual(p.history_table.rowCount(), 1)
        p.reset_simulation()
        self.assertEqual(p.history_table.rowCount(), 0)

    def test_selection_follows_call_and_preserves_measured_label(self):
        p = self.panel
        p.route_combo.setCurrentIndex(0)
        p.add_map_call(p.engine.stations[0][0])
        p.search_input.setText("0")
        p.search_call_by_id()
        p._execute_tick()
        self.assertEqual(p.call_stack.currentIndex(), 0)
        before = p.result_methods.text()
        p.route_combo.setCurrentIndex(1)
        self.assertEqual(before, p.result_methods.text())
        for _ in range(18):
            p._execute_tick()
        self.assertEqual(p.call_stack.currentIndex(), 2)
        self.assertEqual(p.history_table.currentRow(), 0)
        self.assertIn("Dijkstra", p.result_methods.text())
        self.assertIn("A*", p.result_methods.text())
        p.route_combo.setCurrentIndex(0)

    def test_pending_pages_filter_and_thread(self):
        p = self.panel
        for i in range(125):
            p.engine.add_call(p.engine.stations[0][0], 0, 5 if i < 5 else 1)
        p._sync_ui()
        p.critical_filter.setChecked(True)
        self.assertIn("120 gizli", p.critical_filter.text())
        p.search_input.setText("124")
        p.search_call_by_id()
        self.assertEqual(p.pending_page, 1)
        self.assertEqual(p.pending_table.currentRow(), 24)
        p.step_simulation()
        self.assertTrue(p._tick_worker.wait(15000))
        self.app.processEvents()
        self.assertIsNone(p._tick_worker)
        self.assertEqual(p.engine.now, 1)
        self.assertTrue(p.tabs.isEnabled())
        self.assertLessEqual(p.pending_table.rowCount(), 100)

    def test_map_and_engine_agree_on_current_edge(self):
        p = self.panel
        p.scenario_combo.setCurrentIndex(1)
        m = p.map_widget
        m.act_graph.setChecked(True)
        checked = 0
        for _ in range(15):
            p._execute_tick()
            for vehicle in m.vehicles:
                nodes = vehicle["route_nodes"]
                if vehicle["durum"] != YOLDA or len(nodes) < 2:
                    continue
                point, _ = m.compute_vehicle_world_state(vehicle, 1, 0)
                i = nodes.index(vehicle["mevcut_node_id"])
                a, b = [m.world_pts[j] for j in nodes[i:i+2]]
                self.assertAlmostEqual(QLineF(a, point).length() + QLineF(point, b).length(),
                                       QLineF(a, b).length())
                checked += 1
        self.assertGreater(checked, 100)
        m.hover_node = 3009
        m.focus_node(3009)
        self.assertFalse(m.grab().isNull())
        m.act_graph.setChecked(False)
