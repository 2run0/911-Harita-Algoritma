"""Analiz ekranları ve grafikler."""
from __future__ import annotations

import csv
from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QHeaderView, QLabel, QMessageBox, QScrollArea, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from matplotlib.figure import Figure
from python_app.analysis_charts import (
    annotate_bars, crisis_chart, difference, number, performance_rows,
)
from python_app.analysis_workers import BenchmarkWorker, CrisisABWorker
from python_app.scenarios import AB_MODES, SCENARIO_CATALOG
from python_app.ui_theme import (
    BOYUTLAR_BENCHMARK, BOYUTLAR_DISPATCH, PASTEL_LAVENDER, PASTEL_PEACH, PASTEL_PINK,
    PASTEL_PLUM, PASTEL_ROSE, ROOT, THEMES,
)


class ScrollableFigureCanvas(FigureCanvasQTAgg):
    """Fare tekerleğini grafik alanının dikey kaydırmasına aktarır."""

    def wheelEvent(self, event):
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is None:
            super().wheelEvent(event)
            return
        pixel_delta = event.pixelDelta().y()
        wheel_delta = event.angleDelta().y()
        movement = -pixel_delta if pixel_delta else int(-wheel_delta * 0.5)
        if movement:
            scroll_bar = parent.verticalScrollBar()
            scroll_bar.setValue(scroll_bar.value() + movement)
        event.accept()


class AnalysisPanelMixin:
    """Kriz ve performans sekmeleri ile ölçüm pencereleri."""

    def _switch_analysis_mode(self, index: int):
        self.analysis_stack.setCurrentIndex(index)
        self.expand_plot.setText("Büyük görünüm" if index == 0 else "Süre, bellek ve grafikler")
        available = bool(self._last_ab_report if index == 0 else self._last_benchmark_payload)
        self.export_plot.setVisible(available)
        self.expand_plot.setVisible(available)
        self.btn_mode_ab.setChecked(index == 0)
        self.btn_mode_bench.setChecked(index == 1)

    def _study_results(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Deney özeti")
        layout = QVBoxLayout(dialog)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        path = ROOT / "benchmarks" / "results"

        def read(name):
            with (path / name).open(encoding="utf8", newline="") as f:
                return list(csv.DictReader(f))

        def page(title, caption, headers, rows):
            box = QWidget()
            body = QVBoxLayout(box)
            note = QLabel(caption)
            note.setWordWrap(True)
            body.addWidget(note)
            table = QTableWidget(len(rows), len(headers))
            table.setHorizontalHeaderLabels(headers)
            table.setAlternatingRowColors(True)
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            table.verticalHeader().hide()
            for i, row in enumerate(rows):
                for j, value in enumerate(row):
                    item = QTableWidgetItem(str(value))
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    table.setItem(i, j, item)
            body.addWidget(table)
            tabs.addTab(box, title)
            table.ensurePolished()
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            table.horizontalHeader().setStretchLastSection(True)
            table.horizontalHeader().setMinimumSectionSize(88)
            return body

        def spread(row, key, decimals=1):
            avg, sd = row[key + "_ort"], row[key + "_sd"]
            if not avg or not sd:
                return "—"
            return f"{number(float(avg), decimals)} ± {number(float(sd), decimals)}"

        try:
            short_names = {"deprem_merkez": "Deprem", "zincirleme_kaza": "Zincirleme kaza",
                           "sanayi_yangini": "Sanayi yangını"}
            crisis = read("crisis_summary.csv")
            small = read("small_dispatch_summary.csv")
            memory = read("memory_results.csv")
            rows = []
            for r in crisis:
                label = AB_MODES[r["degisken"]][2 if r["grup"] == "A" else 3]
                rows.append([short_names[r["senaryo"]], r["degisken"], label,
                             spread(r, "tamamlanan"), spread(r, "tamamlanan_puan", 0),
                             spread(r, "kritik_bekleyen"), spread(r, "ort_varis_dk"),
                             spread(r, "toplam_adim_ms", 0)])
            page("Kriz", "Kayıtlı sonuçlar · 10 tohum × 60 sanal dakika · Ortalama ± standart sapma",
                 ["Senaryo", "Deney", "Yöntem", "Biten", "Biten puan", "Kritik bekleyen",
                  "Varış (dk)", "Süre (ms)"], rows)
            waits = [[short_names[r["senaryo"]], "Heap" if r["grup"] == "A" else "Merge",
                      spread(r, "gozlenen_bekleme_dk"), spread(r, "en_uzun_bekleme_dk"),
                      spread(r, "geciken"), spread(r, "sira_ihlali")]
                     for r in crisis if r["degisken"] == "Sıralama"]
            page("Bekleme", "10 koşu · Atanmayanlar son dakikaya kadar sayılır. "
                 "İhlal, eşit puanda daha yeni çağrının öne geçtiği komşu çifttir. Her adımda sayılır.",
                 ["Senaryo", "Yöntem", "Ortalama (dk)", "En uzun (dk)", "≥15 dk (çağrı)",
                  "Sıra ihlali"], waits)
            names = {"greedy": "Greedy", "knapsack": "Knapsack", "exact": "Kesin"}
            rows = [[r["n"], names[r["yontem"]], f'{r["optimum"]}/{r["tekrar"]}',
                     r["kritik_kayip"], spread(r, "puan", 0),
                     f'{number(float(r["fark_yuzde"]), 2)}%' if r["fark_yuzde"] else "—",
                     spread(r, "toplam_ms", 3)] for r in small]
            page("Küçük atamalar", "Kayıtlı sonuçlar · 4 ekip, her boyutta 30 örnek. "
                 "Puan farkı eşit kritik sayısında hesaplanır. Süre seçim, yardımcı sıra ve eşleştirmeyi kapsar.",
                 ["Çağrı", "Yöntem", "Optimum", "Kritik kayıplı tur", "Puan", "Ort. fark",
                  "Süre (ms)"], rows)
            graphs = [r for r in read("pathfinding_results.csv") if r["graf"].startswith("Sentetik")]
            page("Graf", "Kayıtlı sentetik ızgara deneyleri · Her boyutta aynı rota iki yöntemle ölçüldü.",
                 ["Düğüm", "Dijkstra (ms)", "A* (ms)", "Süre farkı", "Dijkstra (KiB)", "A* (KiB)"],
                 [[number(int(r["n"])), number(float(r["dijkstra_ms"]), 5),
                   number(float(r["astar_ms"]), 5), difference(float(r["dijkstra_ms"]), float(r["astar_ms"])),
                   number(float(r["dijkstra_bellek_kb"]), 2), number(float(r["astar_bellek_kb"]), 2)]
                  for r in graphs])
            samples = [float(r[k]) for r in memory for k in ("once_rss_mib", "sonra_rss_mib")]
            if not samples:
                raise ValueError("Bellek örnekleri boş")
            box = page("Bellek", "Kayıtlı kriz deneylerinde işlem belleği (RSS) · "
                       f"{len(samples)} ölçüm · {number(min(samples), 1)} – {number(max(samples), 1)} MiB",
                       ["Tohum", "Senaryo", "Deney", "Önce (MiB)", "Sonra (MiB)"],
                       [[r["tohum"], short_names[r["senaryo"]], r["degisken"],
                         number(float(r["once_rss_mib"]), 3), number(float(r["sonra_rss_mib"]), 3)] for r in memory])
        except (OSError, ValueError, KeyError, csv.Error) as exc:
            dialog.deleteLater()
            QMessageBox.warning(self, "Deney özeti", f"Deney sonuçları okunamadı. {exc}")
            return
        live = QLabel()
        box.insertWidget(0, live)
        try:
            import psutil
            process = psutil.Process()

            def refresh():
                info = process.memory_info()
                peak = getattr(info, "peak_wset", None)
                text = f"Canlı uygulama · RAM {number(info.rss / 2**20, 1)} MiB"
                if peak:
                    text += f"   ·   Açılıştan beri en yüksek {number(peak / 2**20, 1)} MiB"
                live.setText(text)

            timer = QTimer(dialog)
            timer.timeout.connect(refresh)
            timer.start(1000)
            refresh()
        except (ImportError, OSError):
            live.setText("Canlı bellek ölçümü için psutil gerekli.")
        dialog.resize(1020, 620)
        dialog.exec()
        dialog.deleteLater()

    def _route_details(self):
        dialog = QDialog(self)
        stats = self.engine.get_stats()
        plans = list(self.map_widget.planning_metrics.values())
        rows = stats["method_metrics"] + plans
        dialog.setWindowTitle("Algoritma ölçümleri · Mevcut operasyon")
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"Motor toplamı {number(stats['toplam_motor_ms'], 3)} ms"
                                f"   ·   Girdiler {number(stats['toplam_girdi_ms'], 3)} ms"
                                f"   ·   Adımlar {number(stats['toplam_adim_ms'], 3)} ms"
                                f"   ·   Son adım {number(stats['son_adim_ms'], 3)} ms"))
        if plans:
            layout.addWidget(QLabel(f"Harita planlaması · {number(sum(row['ms'] for row in plans), 3)} ms"
                                    "  (motor sürelerinden ayrı)"))
        table = QTableWidget(len(rows), 7)
        table.verticalHeader().hide()
        table.setHorizontalHeaderLabels(["Kapsam", "Yöntem", "İşlem", "Hesap", "Önbellek", "Kavşak", "Süre (ms)"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        methods = {"astar": "A*", "dijkstra": "Dijkstra", "knapsack": "Knapsack DP", "exact": "Kesin",
                   "greedy": "Greedy", "merge": "Merge Sort", "heap": "Heap Sort"}
        methods["engine"] = "Simülasyon"
        methods["multi_source"] = "Çok kaynaklı Dijkstra"
        purposes = {"coverage": "Kapsama alanları", "station": "İstasyon önerisi",
                    "prep": "Puan ve hazırlık", "eligibility": "Ekip uygunluğu",
                    "matching": "Eşleştirme", "aux_sort": "Yardımcı sıra",
                    "bulk": "Toplu uygunluk", "candidate": "Aday ekip", "mission": "Görev ve dönüş",
                    "reroute": "Yeniden rota", "sort": "Sıralama", "dispatch": "Seçim"}
        for i, row in enumerate(rows):
            route = row["purpose"] in self.engine.route_metrics
            scope = {"step": "Adım", "map": "Harita", "input": "Girdi"}[row["scope"]]
            values = [scope, methods[row["method"]], purposes[row["purpose"]], number(row["runs"]),
                      number(row["hits"]) if route else "—", number(row["nodes"]) if route else "—", f"{number(row['ms'], 3)}"]
            for j, val in enumerate(values):
                table.setItem(i, j, QTableWidgetItem(str(val)))
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        for column in (1, 2):
            table.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(table)
        dialog.resize(980, 520)
        dialog.exec()

    def _expand_chart(self):
        crisis = self.analysis_stack.currentIndex() == 0
        data = self._last_ab_report if crisis else self._last_benchmark_payload
        if not data:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Kriz karşılaştırması" if crisis else "Performans · Süre ve bellek")
        layout = QVBoxLayout(dialog)
        figure = Figure(figsize=(10, 6))
        canvas = FigureCanvasQTAgg(figure)
        if crisis:
            names = AB_MODES[data["mode"]][2:]
            layout.addWidget(QLabel(f"{data['scenario']['title']} · 60 dk · Fark {names[0]} yöntemine göre"))
            crisis_chart(figure, names, data["run_a"], data["run_b"], THEMES[self.theme])
            layout.addWidget(canvas, 1)
            note = QLabel("Puan, atanan çağrıların öncelik toplamının 100 katıdır. "
                          "Kavşak sayısına aynı kavşağın farklı aramalarda incelenmesi de dahildir.")
            note.setWordWrap(True)
            layout.addWidget(note)
        else:
            views = QTabWidget()
            layout.addWidget(views)
            details = QWidget()
            body = QVBoxLayout(details)
            headers, rows = performance_rows(data)
            table = QTableWidget(len(rows), len(headers))
            table.setHorizontalHeaderLabels(headers)
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            table.verticalHeader().hide()
            table.setAlternatingRowColors(True)
            for i, row in enumerate(rows):
                for j, value in enumerate(row):
                    item = QTableWidgetItem(value)
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    table.setItem(i, j, item)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            table.horizontalHeader().setMinimumSectionSize(105)
            note = QLabel(data["memory_note"] + "\nSüre farkı ilk yönteme göre hesaplanır. Eksi değer daha kısa süreyi gösterir.")
            note.setWordWrap(True)
            body.addWidget(note)
            body.addWidget(table)
            views.addTab(details, "Süre ve bellek")
            views.addTab(canvas, "Grafikler")
            self._draw_benchmark_payload(data, figure)
        dialog.resize(min(1060, self.width() - 60), min(770, self.height() - 50))
        dialog.exec()
        dialog.deleteLater()

    def export_chart(self):
        ab = self.analysis_stack.currentIndex() == 0
        if not (self._last_ab_report if ab else self._last_benchmark_payload):
            if ab:
                self.ab_feedback.setText("Önce karşılaştırmayı çalıştırın.")
            else:
                self.benchmark_feedback.show()
                self.benchmark_feedback.setText("Önce analizi çalıştırın.")
            return
        figure = self.ab_figure if ab else self.figure
        path, _ = QFileDialog.getSaveFileName(self, "Grafiği kaydet", "grafik.png", "PNG (*.png)")
        if path:
            try:
                figure.savefig(path, dpi=200, bbox_inches="tight", format="png")
            except (ValueError, OSError) as exc:
                QMessageBox.warning(self, "Kaydedilemedi", str(exc))

    # ==================== KRİZ A/B KIYASLAMA KARNESİ ====================
    def _preview_ab(self):
        a, b = AB_MODES[self.ab_mode.currentText()][2:]
        spec = SCENARIO_CATALOG[self.ab_scenario_combo.currentData()]
        self.ab_preview.setText(f"A   {a}     ·     B   {b}\n\n"
                                f"{spec['call_count']} ilk çağrı   ·   2 ek dalga   ·   1 ekip / merkez\n"
                                "Tamamlanan çağrılar, kritik bekleme ve varış süresi")
        self.ab_preview.show()
        self.ab_table.setRowCount(0)
        self.ab_table.hide()
        self.ab_canvas.hide()
        self.ab_figure.clear()
        self.ab_canvas.draw_idle()
        self.ab_feedback.setText("60 dakikalık senaryoyu iki yöntemle karşılaştırın.")
        self._last_ab_report = None
        if hasattr(self, "export_plot") and self.analysis_stack.currentIndex() == 0:
            self.export_plot.hide()
            self.expand_plot.hide()

    def run_ab_comparison(self):
        if self.ab_worker is not None and self.ab_worker.isRunning():
            return
        self._preview_ab()
        scen_key = str(self.ab_scenario_combo.currentData())
        self.ab_worker = CrisisABWorker(self._map_data, scen_key, self.ab_mode.currentText(), self)
        self.ab_worker.progress.connect(self.ab_progress.setValue)
        self.ab_worker.completed.connect(self._on_ab_completed)
        self.ab_worker.failed.connect(self._on_ab_failed)
        self.ab_progress.setValue(0)
        self.ab_progress.setVisible(True)
        self.ab_mode.setEnabled(False)
        self.ab_scenario_combo.setEnabled(False)
        self.ab_run_button.setEnabled(False)
        self.ab_feedback.setText("Karşılaştırılıyor…")
        self.ab_worker.start()

    def _on_ab_completed(self, report: dict):
        self.ab_preview.hide()
        self.ab_table.show()
        self.ab_canvas.show()
        self._last_ab_report = report
        self.export_plot.setVisible(self.analysis_stack.currentIndex() == 0)
        self.expand_plot.setVisible(self.analysis_stack.currentIndex() == 0)
        ra, rb = report["run_a"], report["run_b"]
        puan_diff = rb["kurtarilan_saf_puan"] - ra["kurtarilan_saf_puan"]
        labels = AB_MODES[report["mode"]][2:]
        self.ab_table.setHorizontalHeaderLabels(["Ölçüt", *labels, "Fark"])
        self.ab_table.horizontalHeader().setMinimumSectionSize(90)
        delta = rb["toplam_taranan_dugum"] - ra["toplam_taranan_dugum"]
        rows = [
            (
                "Toplam öncelik puanı",
                f"{ra['kurtarilan_saf_puan']:,.0f}",
                f"{rb['kurtarilan_saf_puan']:,.0f}",
                f"{puan_diff:+,.0f} puan",
            ),
            (
                "Biten çağrı puanı",
                f"{ra['tamamlanan_saf_puan']:,.0f}",
                f"{rb['tamamlanan_saf_puan']:,.0f}",
                f"{rb['tamamlanan_saf_puan'] - ra['tamamlanan_saf_puan']:+,.0f}",
            ),
            (
                "Atama / Biten",
                f"{ra['atanan']} / {ra['tamamlanan']}",
                f"{rb['atanan']} / {rb['tamamlanan']}",
                f"{rb['atanan'] - ra['atanan']:+d} / {rb['tamamlanan'] - ra['tamamlanan']:+d}",
            ),
            (
                "Kritik bekleyen",
                str(ra["kritik_bekleyen"]),
                str(rb["kritik_bekleyen"]),
                f"{rb['kritik_bekleyen'] - ra['kritik_bekleyen']:+d}",
            ),
            (
                "Ort. varış",
                f"{ra['ortalama_varis_dk']:,.1f} dk" if ra["varan"] else "—",
                f"{rb['ortalama_varis_dk']:,.1f} dk" if rb["varan"] else "—",
                f"{rb['ortalama_varis_dk'] - ra['ortalama_varis_dk']:+,.1f} dk" if ra["varan"] and rb["varan"] else "—",
            ),
            (
                "İncelenen kavşak sayısı",
                f"{ra['toplam_taranan_dugum']:,}",
                f"{rb['toplam_taranan_dugum']:,}",
                f"{delta:+,}",
            ),
            (
                "Sıra + seçim + rota",
                f"{ra['toplam_c_ms']:,.1f} ms",
                f"{rb['toplam_c_ms']:,.1f} ms",
                f"{rb['toplam_c_ms'] - ra['toplam_c_ms']:+,.1f} ms",
            ),
        ]
        for key, label, unit in (("gozlenen_bekleme_dk", "Ort. bekleme", " dk"),
                                 ("en_uzun_bekleme_dk", "En uzun bekleme", " dk"),
                                 ("geciken", "≥15 dk bekleyen", ""),
                                 ("sira_ihlali", "Sıra ihlali", "")):
            left, right = ra[key], rb[key]
            decimals = 1 if key == "gozlenen_bekleme_dk" else 0
            rows.append((label, f"{left:.{decimals}f}{unit}", f"{right:.{decimals}f}{unit}",
                         f"{right-left:+.{decimals}f}{unit}"))
        for key, label in (("toplam_hazirlik_ms", "Hazırlık"), ("toplam_yardimci_sort_ms", "Yardımcı sıra"),
                           ("toplam_eslestirme_ms", "Eşleştirme"), ("toplam_adim_ms", "Adımlar toplamı"),
                           ("toplam_girdi_ms", "Girdiler"), ("toplam_motor_ms", "Motor toplamı")):
            left, right = ra[key], rb[key]
            rows.append((label, f"{left:,.2f} ms", f"{right:,.2f} ms", f"{right-left:+,.2f} ms"))
        for key, label in (("bulk", "Toplu Dijkstra"), ("candidate", "Aday taraması"),
                           ("mission", "Görev taraması"), ("reroute", "Yeniden rota")):
            left, right = (r["route_metrics"][key]["nodes"] for r in (ra, rb))
            rows.append((label, f"{left:,}", f"{right:,}", f"{right-left:+,}"))
        self.ab_table.setRowCount(len(rows))
        for r_idx, vals in enumerate(rows):
            for c_idx, txt in enumerate(vals):
                if c_idx:
                    txt = txt.translate(str.maketrans(",.", ".,"))
                item = QTableWidgetItem(txt)
                if c_idx > 0:
                    item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.ab_table.setItem(r_idx, c_idx, item)

        self._draw_ab_chart(report)
        self.ab_feedback.setText(
            f"{report['scenario']['title']} · {ra['toplam_ihbar']} çağrı · Fark {labels[0]} yöntemine göre"
        )
        self.ab_progress.setVisible(False)
        self.ab_mode.setEnabled(True)
        self.ab_scenario_combo.setEnabled(True)
        self.ab_run_button.setEnabled(True)

    def _on_ab_failed(self, msg: str):
        self._preview_ab()
        self.ab_feedback.setText(f"Kriz A/B kıyaslaması başarısız: {msg}")
        self.ab_progress.setVisible(False)
        self.ab_mode.setEnabled(True)
        self.ab_scenario_combo.setEnabled(True)
        self.ab_run_button.setEnabled(True)

    def _draw_ab_chart(self, report: dict):
        crisis_chart(self.ab_figure, AB_MODES[report["mode"]][2:], report["run_a"],
                     report["run_b"], THEMES[self.theme])
        self.ab_canvas.draw_idle()

    def _update_sizes(self):
        suite = self.bench_suite_combo.currentData()
        if suite == "route":
            self.size_hint.setText(f"Ankara · {number(len(self._map_data['nodes']))} kavşak"
                                   "   ·   100–50.000 düğüm için Deney özeti → Graf")
        else:
            sizes = BOYUTLAR_DISPATCH if suite == "dispatch" else BOYUTLAR_BENCHMARK
            self.size_hint.setText("Kayıt sayısı   " + "   ·   ".join(number(n) for n in sizes))

    # ==================== 4'LÜ C11 BENCHMARK GRAFİKLERİ ====================
    def _clear_benchmark(self):
        self._last_benchmark_payload = None
        self.benchmark_feedback.clear()
        self.benchmark_feedback.hide()
        self.figure.clear()
        self.canvas.draw_idle()
        if self.analysis_stack.currentIndex() == 1:
            self.export_plot.hide()
            self.expand_plot.hide()

    def _set_benchmark_busy(self, busy):
        for widget in (self.bench_suite_combo, self.distribution_combo, self.dispatch_data, self.bench_button):
            widget.setEnabled(not busy)
        self.progress.setVisible(busy)

    def run_benchmark(self):
        if self.worker is not None and self.worker.isRunning():
            return
        suite_key = str(self.bench_suite_combo.currentData())
        selector = self.dispatch_data if suite_key == "dispatch" else self.distribution_combo
        self.worker = BenchmarkWorker(suite_key, self._map_data, self, selector.currentData())
        self.worker.progress.connect(self.progress.setValue)
        self.worker.completed.connect(self._benchmark_done)
        self.worker.failed.connect(self._benchmark_failed)
        self.progress.setValue(0)
        self._clear_benchmark()
        self._set_benchmark_busy(True)
        self.benchmark_feedback.show()
        self.benchmark_feedback.setText("Ölçülüyor…")
        self.worker.start()

    def _benchmark_done(self, payload: dict):
        self._last_benchmark_payload = payload
        self.export_plot.setVisible(self.analysis_stack.currentIndex() == 1)
        self.expand_plot.setVisible(self.analysis_stack.currentIndex() == 1)
        self._draw_benchmark_payload(payload)
        self.chart_scroll.verticalScrollBar().setValue(0)
        self.benchmark_feedback.show()
        self.benchmark_feedback.setText(payload["summary"])
        self._set_benchmark_busy(False)

    def _draw_benchmark_payload(self, p: dict, figure=None):
        figure = self.figure if figure is None else figure
        c = THEMES[self.theme]
        figure.clear()
        figure.set_facecolor(c["chart_fig"])
        ax_top, ax_bot = figure.subplots(2, 1)
        self._style_axis(ax_top)
        self._style_axis(ax_bot)

        suite = p["suite"]
        if suite in ("sort", "search"):
            xs = p["xs"]
            idx_x = list(range(len(xs)))
            ax_top.plot(idx_x, p["series_a"], marker="o", linewidth=2.2, color=c["merge"], label=p["label_a"])
            ax_top.plot(idx_x, p["series_b"], marker="s", linewidth=2.2, color=c["heap"], label=p["label_b"])
            if suite == "search":
                ax_top.plot(idx_x, p["series_full"], "--^", color="#D97706", label="Sırala + ara")
            ax_top.set_xticks(idx_x, [number(n) for n in xs])
            ax_top.set_yscale("log")
            ax_top.set_xlabel("Kayıt Sayısı (n)")
            ax_top.set_ylabel("Süre (ms)")
            ax_top.set_title(
                f"Sıralama · {p['distribution']} (C11)" if suite == "sort" else "Toplu Sorgu Süresi (250 Sorgu, C11)",
                color=c["chart_text"],
                fontsize=10.5,
                fontweight="bold",
            )

            idx_x = list(range(len(xs)))
            w = 0.36
            ax_bot.bar(
                [i - w / 2 for i in idx_x],
                p["bar_a"],
                width=w,
                color=PASTEL_PINK if self.theme == "light" else PASTEL_ROSE,
                edgecolor=PASTEL_ROSE,
                label=p["label_a"],
            )
            ax_bot.bar(
                [i + w / 2 for i in idx_x],
                p["bar_b"],
                width=w,
                color=PASTEL_LAVENDER,
                edgecolor=PASTEL_PLUM,
                label=p["label_b"],
            )
            if suite == "search":
                ax_bot.set_yscale("log")
                ax_bot.set_ylabel("Ortalama Adım / Sorgu")
                ax_bot.set_title("Sorgu başına karşılaştırma", color=c["chart_text"], fontsize=10.5, fontweight="bold")
            else:
                ax_bot.set_ylabel("Tahmini bellek (MiB)")
                ax_bot.set_title("Tahmini bellek kullanımı", color=c["chart_text"], fontsize=10.5, fontweight="bold")
            ax_bot.set_xticks(idx_x, [number(n) for n in xs])
            ax_bot.set_xlabel("Kayıt Sayısı (n)")

        elif suite == "route":
            labels = p["labels"]
            idx_x = list(range(len(labels)))
            w = 0.36
            ax_top.bar([i - w / 2 for i in idx_x], p["series_a"], width=w, color=PASTEL_PEACH, edgecolor=PASTEL_ROSE, label=p["label_a"])
            ax_top.bar([i + w / 2 for i in idx_x], p["series_b"], width=w, color=PASTEL_LAVENDER, edgecolor=PASTEL_PLUM, label=p["label_b"])
            ax_top.set_xticks(idx_x, labels)
            ax_top.set_ylabel("Süre (ms)")
            ax_top.set_xlabel("Rota numarası")
            ax_bot.set_xlabel("Rota numarası")
            ax_top.set_title(f"Rota arama süresi · {number(p['node_count'])} düğüm", color=c["chart_text"], fontsize=10.5, fontweight="bold")

            ax_bot.bar([i - w / 2 for i in idx_x], p["bar_a"], width=w, color=PASTEL_PINK, edgecolor=PASTEL_ROSE, label=p["label_a"])
            ax_bot.bar([i + w / 2 for i in idx_x], p["bar_b"], width=w, color=PASTEL_LAVENDER, edgecolor=PASTEL_PLUM, label=p["label_b"])
            ax_bot.set_xticks(idx_x, labels)
            ax_bot.set_ylabel("Kavşak")
            ax_bot.set_title("İncelenen Kavşak Sayısı", color=c["chart_text"], fontsize=10.5, fontweight="bold")

        elif suite == "dispatch":
            xs = p["xs"]
            idx_x = list(range(len(xs)))
            ax_top.set_xticks(idx_x, [number(n) for n in xs])
            ax_top.plot(idx_x, p["series_a"], marker="o", linewidth=2.2, color=PASTEL_ROSE, label=p["label_a"])
            ax_top.plot(idx_x, p["series_b"], marker="s", linewidth=2.2, color=PASTEL_LAVENDER, label=p["label_b"])
            ax_top.set_yscale("log")
            ax_top.set_xlabel("Eşzamanlı Çağrı Sayısı (n)")
            ax_top.set_ylabel("Süre (ms)")
            ax_top.set_title(f"Kaynak atama · {p['distribution']} (C11)", color=c["chart_text"], fontsize=10.5, fontweight="bold")

            idx_x = list(range(len(xs)))
            ax_bot.bar(idx_x, p["bar_a"], width=0.48, color=PASTEL_PINK, edgecolor=PASTEL_ROSE, label="Greedy Optimalden Uzaklık (%)")
            ax_bot.set_xticks(idx_x, [number(n) for n in xs])
            ax_bot.set_xlabel("Eşzamanlı Çağrı Sayısı (n)")
            ax_bot.set_ylabel("Optimalden Fark (%)")
            ax_bot.set_title("Greedy puanının optimumdan farkı (%)", color=c["chart_text"], fontsize=10.5, fontweight="bold")

        if suite == "route":
            annotate_bars(ax_top, 2, c["chart_text"], rotate=True)
        annotate_bars(ax_bot, {"route": 0, "sort": 2, "dispatch": 2, "search": 1}[suite],
                      c["chart_text"], rotate=suite != "dispatch")
        for ax in (ax_top, ax_bot):
            leg = ax.legend(facecolor=c["chart_ax"], edgecolor=c["border"], fontsize=8,
                            loc="upper center", bbox_to_anchor=(.5, -.21), ncol=2)
            for t in leg.get_texts():
                t.set_color(c["chart_text"])

        figure.subplots_adjust(left=0.18, right=0.96, top=0.93, bottom=0.15, hspace=0.70)
        figure.canvas.draw_idle()

    def _style_axis(self, axis):
        c = THEMES[self.theme]
        axis.set_facecolor(c["chart_ax"])
        axis.tick_params(colors=c["chart_text"], labelsize=8.5)
        axis.xaxis.label.set_color(c["chart_text"])
        axis.yaxis.label.set_color(c["chart_text"])
        axis.set_axisbelow(True)
        axis.grid(True, axis="y", which="major", color=c["chart_grid"], linestyle="--", alpha=0.85)
        for spine in axis.spines.values():
            spine.set_color(c["border"])

    def _benchmark_failed(self, message: str):
        self._clear_benchmark()
        self.benchmark_feedback.show()
        self.benchmark_feedback.setText(f"Performans analizi başarısız: {message}")
        self._set_benchmark_busy(False)
