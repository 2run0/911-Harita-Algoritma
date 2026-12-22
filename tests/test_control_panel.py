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

    def test_team_selection_tracks_identity_not_row(self):
        p, m = self.panel, self.panel.map_widget
        p.team_filter_combo.setCurrentIndex(0)
        self.addCleanup(p.team_filter_combo.setCurrentIndex, 0)
        p.vehicle_table.setCurrentCell(0, 0)
        self.assertEqual(m.selected_vehicle_id, 0)
        m.act_follow.setChecked(True)
        p.team_filter_combo.setCurrentIndex(3)
        self.assertIsNone(m.selected_vehicle_id)
        self.assertFalse(p.vehicle_table.selectedItems())
        self.assertFalse(m.act_follow.isChecked())
        p.vehicle_table.setCurrentCell(0, 0)
        code = p.vehicle_table.currentItem().text()
        p.team_filter_combo.setCurrentIndex(0)
        self.assertEqual(p.vehicle_table.currentItem().text(), code)
        p.reset_simulation()
        self.assertFalse(p.vehicle_table.selectedItems())

    def test_history_filter_count_and_index(self):
        p = self.panel
        for priority in (3, 5):
            p.priority_spin.setValue(priority)
            p.add_map_call(p.engine.stations[0][0])
        p.engine.run(40)
        p._sync_ui()
        self.assertEqual(p.history_table.rowCount(), 2)
        p.critical_filter.setChecked(True)
        self.assertIn("1 gizli", p.critical_filter.text())
        self.assertEqual(p._history_rows, {1: 0})
        p.search_input.setText("0")
        p.search_call_by_id()
        self.assertEqual(p.history_table.currentItem().text(), "#0")
        p.reset_simulation()
        self.assertFalse(p._history_rows)

    def test_open_roads_preserves_zone_and_skips_empty_replay(self):
        p = self.panel
        p.clear_all_road_modifiers()
        self.assertFalse(p._timeline)
        p.load_disaster_scenario("deprem_merkez")
        zones = list(p.engine.active_zones)
        self.assertTrue(zones)
        p._commit_road(861, 0, 0, 839)
        p.clear_all_road_modifiers()
        for replay in (False, True):
            if replay:
                p.replay_run()
            self.assertEqual(p.map_widget.disaster_zones, zones)
            self.assertFalse(p.engine.road_modifiers)
        p.reset_simulation()
        self.assertFalse(p.engine.active_zones)

    def test_manual_step_keeps_partial_progress(self):
        p, m = self.panel, self.panel.map_widget
        p.add_random_batch()
        p._execute_tick()
        m.tick_phase = 0.65
        v = next(v for v in m.vehicles if v["durum"] == YOLDA and v["kalan_sure"] > 1)
        before = m.compute_vehicle_screen_point(v)
        m._last_rendered_pos[v["id"]] = before
        p.step_simulation()
        self.assertTrue(m.step_glide_active)
        after = next(w for w in m.vehicles if w["id"] == v["id"])
        self.assertLess(QLineF(before, m.compute_vehicle_screen_point(after)).length(), 0.001)
        p.pause_simulation()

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
        for key, last, highest in [("trap", "0,74", "10,74"), ("random", "0,02", "3,42")]:
            data = BenchmarkWorker("dispatch", {}, distribution=key)._run_dispatch_suite()
            self.assertIn(f"1.000 çağrıda fark %{last}", data["summary"])
            self.assertIn(f"En yüksek fark %{highest} (20 çağrı)", data["summary"])
        p.bench_suite_combo.setCurrentIndex(0)

    def test_critical_checkbox_and_pending_counter(self):
        from PyQt6.QtWidgets import QCheckBox
        p = self.panel
        self.assertIsInstance(p.critical_filter, QCheckBox)
        self.assertEqual(p.card_critical.title_label.text(), "Kritik bekleyen")
        self.assertIn("önceliği 5", p.card_critical.toolTip())
        for priority in (4, 5):
            p.priority_spin.setValue(priority)
            p.add_map_call(p.engine.stations[0][0])
        p.critical_filter.click()
        self.assertTrue(p.critical_filter.isChecked())
        self.assertIn("1 gizli", p.critical_filter.text())
        self.assertEqual(p.pending_table.rowCount(), 1)
        self.assertEqual(p.card_critical.value_label.text(), "1")
        p._execute_tick()
        self.assertEqual(p.card_critical.value_label.text(), "0")
        self.assertEqual(p.active_table.rowCount(), 1)
        self.assertEqual(p.active_table.item(0, 2).text(), "5")
        p.critical_filter.click()
        self.assertEqual(p.active_table.rowCount(), 2)
        p.reset_simulation()
        p.critical_filter.click()
        self.assertTrue(p.critical_filter.isChecked())
        self.assertEqual(p.critical_filter.text(), "Yalnız kritik")

    def test_critical_filter_clears_hidden_call(self):
        p = self.panel
        p.priority_spin.setValue(2)
        p.add_map_call(p.engine.stations[0][0])
        p.search_input.setText("0")
        p.search_call_by_id()
        for index in (1, 0):
            self.assertEqual(p.call_stack.currentIndex(), index)
            p.critical_filter.setChecked(True)
            self.assertIsNone(p.map_widget.selected_call_id)
            self.assertIsNone(p.map_widget.selected_vehicle_id)
            self.assertNotIn("#0", p.call_detail.text())
            self.assertTrue(p.search_feedback.isHidden())
            p.search_call_by_id()
            self.assertFalse(p.search_feedback.isHidden())
            self.assertEqual(p.map_widget.selected_call_id, 0)
            p._execute_tick()

    def test_protected_road_does_not_modify_cross_street_or_replay(self):
        p = self.panel
        p.map_widget.click_mode_combo.setCurrentIndex(2)
        try:
            # Boncuk Sokağı'ndaki tek parça istasyona bağlı. Umut Sokağı açık kalmalı.
            p.on_map_node_clicked(3565)
            self.assertIn("Yol seçilemedi", p.event_log.item(0).text())
            self.assertFalse(p.engine.road_modifiers)
            self.assertFalse(p._timeline)
            self.assertFalse(p.replay_button.isEnabled())
        finally:
            p.map_widget.click_mode_combo.setCurrentIndex(0)

    def test_click_actual_road_and_preserve_across_scenarios(self):
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        p = self.panel
        m = p.map_widget
        m.click_mode_combo.setCurrentIndex(2)
        self.addCleanup(m.click_mode_combo.setCurrentIndex, 0)
        m.act_traffic.setChecked(False)
        for v in (23257, 839):
            midpoint = QLineF(m.world_pts[861], m.world_pts[v]).center()
            m.focus_world_point(midpoint, min_zoom=12)
            pos = m.world_to_screen(midpoint).toPoint()
            self.assertEqual(m._road_at(pos)[:2], tuple(sorted((861, v))))
            QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=pos)
            self.assertIn((861, v), p.engine.road_modifiers)
            self.assertTrue(m.show_traffic_layer)
        closed = set(p.engine.road_modifiers)
        self.assertEqual({tuple(sorted(edge)) for edge in closed}, {(861, 23257), (839, 861)})
        m.click_mode_combo.setCurrentIndex(1)
        QTest.mouseClick(m, Qt.MouseButton.LeftButton, pos=pos)
        self.assertEqual(set(p.engine.road_modifiers.values()), {0})
        self.assertEqual(len(p._timeline[0]), 2)
        p.replay_run()
        self.assertEqual(set(p.engine.road_modifiers), closed)
        for i in [*range(1, p.scenario_combo.count()), 0]:
            p.scenario_combo.setCurrentIndex(i)
            for replay in (False, True):
                if replay:
                    p.replay_run()
                self.assertEqual({k for k, value in p.engine.road_modifiers.items() if not value}, closed)
                self.assertTrue(all(p.engine.csr_graph.edge_weight(*edge) >= 1e8 for edge in closed))
                self.assertEqual(len([r for r in m.road_modifiers if not r["carpan"]]), 2)
        p.clear_all_road_modifiers()
        p.scenario_combo.setCurrentIndex(1)
        self.assertNotIn(0, p.engine.road_modifiers.values())
        p.reset_simulation()
        self.assertFalse(p.engine.road_modifiers)

    def test_kizilay_road_log_and_replay(self):
        p = self.panel
        graph = p.engine.csr_graph
        original = graph.edge_weight(861, 839)
        other = graph.edge_weight(861, 23257)
        self.assertEqual(graph.edge_name(861, 23257), "Gazi Mustafa Kemal Bulvarı")
        try:
            for mode, text in [(2, "trafiğe kapatıldı"), (1, "3,2×")]:
                p.reset_simulation()
                p.map_widget.click_mode_combo.setCurrentIndex(mode)
                p.on_map_node_clicked(861)
                changes = p.engine.road_modifiers.copy()
                self.assertIn((861, 839), changes)
                self.assertNotIn((861, 23257), changes)
                self.assertEqual(graph.edge_weight(861, 23257), other)
                if mode == 1:
                    self.assertAlmostEqual(graph.edge_weight(861, 839), original * 3.2)
                else:
                    self.assertGreaterEqual(graph.edge_weight(861, 839), 1e8)
                self.assertEqual({graph.edge_name(*pair) for pair in changes},
                                 {"15 Temmuz Milli İrade Meydanı"})
                log = p.event_log.item(0).text()
                self.assertIn("15 Temmuz Milli İrade Meydanı", log)
                self.assertIn(text, log)
                self.assertIn(f"{len(changes)} yol parçası", log)
                p.replay_run()
                self.assertEqual(p.engine.road_modifiers, changes)
                self.assertEqual(p.event_log.item(0).text(), log)
                p.clear_all_road_modifiers()
                self.assertEqual(graph.edge_weight(861, 839), original)
                self.assertFalse(p.engine.road_modifiers)
        finally:
            p.map_widget.click_mode_combo.setCurrentIndex(0)

    def test_replay_road_only_at_zero(self):
        p = self.panel
        p.map_widget.click_mode_combo.setCurrentIndex(1)
        self.assertIn("3,2×", p.map_widget.click_mode_combo.currentText())
        try:
            p.on_map_node_clicked(p.engine.stations[0][0])
            roads = dict(p.engine.road_modifiers)
            self.assertTrue(roads)
            self.assertEqual(set(roads.values()), {3.2})
            p.replay_run()
            self.assertFalse(p._is_running)
            self.assertEqual(p.engine.now, 0)
            self.assertEqual(p.engine.road_modifiers, roads)
            self.assertEqual(p.engine.get_stats()["toplam_ihbar"], 0)
            self.assertEqual(len(p._timeline[0]), 1)
        finally:
            p.map_widget.click_mode_combo.setCurrentIndex(0)

    def test_replay_includes_latest_input(self):
        p = self.panel
        p.add_random_batch()
        p._execute_tick()
        p.add_random_batch()
        expected = list(p.engine.pending)
        p.replay_run()
        p.pause_simulation()
        self.assertEqual(p._baseline["toplam_ihbar"], 6)
        p.replay_run()
        p.pause_simulation()
        self.assertEqual(p._baseline["tick"], 1)
        p._execute_tick()
        self.assertEqual(p.engine.pending, expected)
        self.assertEqual(p.engine.get_stats()["toplam_ihbar"], 6)
        self.assertIsNone(p._replay_until)

    def test_benchmark_invalidated_on_selection_and_error(self):
        from python_app.control_panel import BenchmarkWorker
        p = self.panel
        p._switch_analysis_mode(1)
        p.bench_suite_combo.setCurrentIndex(2)
        payload = BenchmarkWorker("dispatch", {}, distribution="trap")._run_dispatch_suite()
        p._benchmark_done(payload)
        self.assertFalse(p.export_plot.isHidden())
        p.dispatch_data.setCurrentIndex(1)
        self.assertIsNone(p._last_benchmark_payload)
        self.assertFalse(p.figure.axes)
        self.assertTrue(p.export_plot.isHidden())
        p._set_benchmark_busy(True)
        self.assertFalse(p.dispatch_data.isEnabled())
        p._benchmark_failed("Test")
        self.assertTrue(p.dispatch_data.isEnabled())
        self.assertIn("Test", p.benchmark_feedback.text())
        p.bench_suite_combo.setCurrentIndex(0)
        self.assertTrue(p.benchmark_feedback.isHidden())
        p.dispatch_data.setCurrentIndex(0)
        p._switch_analysis_mode(0)

    def test_route_chart_uses_loaded_map(self):
        from python_app.control_panel import BenchmarkWorker
        data = {"nodes": [dict(id=i, lat=39.9, lon=32.8 + .001 * i) for i in range(2)],
                "edges": [dict(u=0, v=1, time_s=60, weight=100)]}
        result = BenchmarkWorker("route", data)._run_route_suite()
        self.assertEqual(result["node_count"], 2)
        self.assertIn("2 düğüm", result["summary"])
        self.assertEqual(len(result["labels"]), 2)

    def test_blocked_edge_is_not_a_comparison_destination(self):
        m = self.panel.map_widget
        m.act_compare.setChecked(True)
        try:
            m.vehicles = [dict(id=0, durum=YOLDA, route_nodes=[0, 1], rota_bekliyor=True)]
            self.assertIsNone(m._draw_comparison(None, 0, 0, 1))
            self.assertFalse(m._comparison_rows)
        finally:
            m.act_compare.setChecked(False)
            self.panel._sync_ui()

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
                                     for i in range(tabs.count()) if tabs.tabText(i) == "Bellek"
                                     for label in tabs.widget(i).findChildren(QLabel)))
            dialog.accept()

        QTimer.singleShot(100, inspect)
        self.panel.study_button.click()
        self.assertEqual(snapshots, [("Kriz", 18), ("Bekleme", 6), ("Küçük atamalar", 21), ("Graf", 5), ("Bellek", 90), True])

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
        p.map_widget.click_mode_combo.setCurrentIndex(2)
        self.addCleanup(p.map_widget.click_mode_combo.setCurrentIndex, 0)
        p._select_road(839, 861)
        self.assertTrue(p._pending_roads)
        self.assertTrue(p._tick_worker.wait(15000))
        self.app.processEvents()
        self.assertIsNone(p._tick_worker)
        self.assertEqual(p.engine.road_modifiers[(861, 839)], 0)
        self.assertFalse(p._pending_roads)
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

    def test_speed_without_load_badge(self):
        p = self.panel
        self.assertFalse(hasattr(p, "status_badge"))
        for i, ms in enumerate((2000, 1200, 450)):
            p.speed_combo.setCurrentIndex(i)
            self.assertTrue(p.speed_combo.currentText().startswith("Hız: "))
            self.assertEqual(p._tick_interval_ms, ms)
            self.assertIn("simülasyon dakikası", p.speed_combo.toolTip())
        p.speed_combo.setCurrentIndex(1)

    def test_batch_opens_pending_then_follows_assignment(self):
        p = self.panel
        p.random_calls_button.click()
        self.assertEqual(p.call_stack.currentWidget(), p.pending_table)
        self.assertEqual(p.pending_table.rowCount(), 3)
        p._execute_tick()
        self.assertEqual(p.call_stack.currentWidget(), p.active_table)

    def test_scenario_preserves_traffic_and_replay(self):
        p = self.panel
        p.map_widget.act_dynamic.trigger()
        p.scenario_combo.setCurrentIndex(p.scenario_combo.findData("deprem_merkez"))
        self.assertTrue(p.engine.dynamic_traffic)
        self.assertGreater(int(p.card_critical.value_label.text()), 0)
        roads = dict(p.engine.road_modifiers)
        p.replay_run()
        self.assertTrue(p.engine.dynamic_traffic)
        self.assertEqual(p.engine.road_modifiers, roads)
        p.scenario_combo.setCurrentIndex(p.scenario_combo.findData("normal"))
        self.assertTrue(p.map_widget.act_dynamic.isChecked())
        self.assertEqual(p.engine.csr_graph.traffic_factor, 1.2)
        p.reset_simulation()
        self.assertFalse(p.engine.dynamic_traffic)

    def test_layer_measurements(self):
        p = self.panel
        m = p.map_widget
        try:
            p.add_random_batch()
            m.act_coverage.setChecked(True)
            m.act_recommend.setChecked(True)
            p._sync_ui()
            self.assertTrue(m.layer_pool.waitForDone(15000))
            self.app.processEvents()
            for name in ("coverage", "station"):
                row = m.planning_metrics[name]
                self.assertEqual(row["runs"], 3)
                self.assertGreater(row["ms"], 0)
        finally:
            m.act_coverage.setChecked(False)
            m.act_recommend.setChecked(False)
        p.reset_simulation()
        self.assertFalse(m.planning_metrics)

    def test_shared_call_starts_once_when_everyone_arrives(self):
        p = self.panel
        for _ in range(3):
            p.add_random_batch()
        for _ in range(20):
            p._execute_tick()
        logs = [p.event_log.item(i).text() for i in range(p.event_log.count())]
        waiting = [line for line in logs if "Diğer ekipler bekleniyor" in line]
        self.assertTrue(waiting)
        for line in waiting:
            cid = line.split("Çağrı #")[1].split()[0]
            starts = [s for s in logs if f"Çağrı #{cid} ·" in s and "Müdahale başladı" in s]
            self.assertEqual(len(starts), 1)
            self.assertGreater(int(starts[0].split("]")[0][4:]), int(line.split("]")[0][4:]))

    def test_header_fits_double_digit_counters(self):
        p = self.panel
        old_size = p.size()
        p.load_disaster_scenario("deprem_merkez")
        try:
            for width in (1240, 1512):
                p.resize(width, 750)
                p.grab()
                for pill in (p.card_clock, p.card_pending, p.card_critical,
                             p.card_active, p.card_done, p.card_teams):
                    for label in (pill.title_label, pill.value_label):
                        self.assertGreaterEqual(label.width(), label.sizeHint().width())
        finally:
            p.resize(old_size)

    def test_failed_comparison_clears_previous_result(self):
        p = self.panel
        p._switch_analysis_mode(0)
        p._last_ab_report = {"mode": "Atama"}
        p.ab_table.setRowCount(1)
        p.ab_table.show()
        p.ab_canvas.show()
        p.expand_plot.show()
        p.export_plot.show()
        p._on_ab_failed("test")
        self.assertFalse(p.ab_figure.axes)
        self.assertEqual(p.ab_table.rowCount(), 0)
        self.assertIsNone(p._last_ab_report)
        for widget in (p.ab_canvas, p.ab_table, p.expand_plot, p.export_plot):
            self.assertTrue(widget.isHidden())
        self.assertIn("test", p.ab_feedback.text())

    def test_blocked_calls_visible_in_queue_and_results(self):
        p = self.panel
        # Canlı senaryo artık kendiliğinden yol kapatmaz. Engelleri önceden oluştur.
        from python_app.scenarios import build_scenario_plan
        plan = build_scenario_plan(p.engine.nodes, p.engine.edges, "zincirleme_kaza", seed=2026)
        for u, v in plan["closed_edges"]:
            p.engine.set_road_state(u, v, 0, reroute_active=False)
        p.load_disaster_scenario("zincirleme_kaza")
        p.engine.run(60)
        p._sync_ui()
        self.assertFalse(p.pending_table.isColumnHidden(6))
        labels = {p.pending_table.item(i, 6).text() for i in range(p.pending_table.rowCount())}
        self.assertIn("Gidiş yok", labels)
        self.assertIn("Dönüş yok", labels)
        self.assertIn("Gidiş yolu yok", p.blocked_info.text())
        self.assertIn("Dönüş yolu yok", p.blocked_info.text())
        reasons = p.blocked_info.text()
        initial = p.route_combo.currentIndex()
        self.addCleanup(p.route_combo.setCurrentIndex, initial)
        p.route_combo.setCurrentIndex(1 - initial)
        self.assertEqual(p.blocked_info.text(), reasons)
        blocked = {c["id"] for c in p.engine.get_state()["bekleyen_ihbarlar"] if c["rota_engeli"]}
        p.clear_all_road_modifiers()
        self.assertTrue(p.pending_table.isColumnHidden(6))
        self.assertFalse(p.blocked_info.text())
        for call in p.engine.get_state()["bekleyen_ihbarlar"]:
            if call["id"] in blocked:
                self.assertIn("Sonraki turda", call["atama_aciklamasi"])
        p._execute_tick()
        self.assertFalse(any("Sonraki turda" in call["atama_aciklamasi"]
                             for call in p.engine.get_state()["bekleyen_ihbarlar"]))
