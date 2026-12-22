import unittest
from matplotlib.figure import Figure
from python_app.analysis_charts import crisis_chart, difference, number, performance_rows


class ChartTests(unittest.TestCase):
    def test_relative_change(self):
        self.assertEqual(difference(2918758, 2920479), "+%0,06")
        self.assertEqual(difference(4, 3), "−%25,00")
        self.assertEqual(difference(0, 3), "—")
        self.assertEqual(difference(0, 0), "%0,00")
        self.assertEqual(number(50000), "50.000")

    def test_crisis_labels_use_unscaled_counts(self):
        fig = Figure()
        a = dict(kurtarilan_saf_puan=16600, toplam_taranan_dugum=2918758)
        b = dict(a, toplam_taranan_dugum=2920479)
        crisis_chart(fig, ["Greedy", "Knapsack"], a, b,
                     dict(chart_fig="white", chart_ax="white", chart_text="black", border="grey"))
        self.assertEqual([t.get_text() for t in fig.axes[1].texts], ["2.918.758", "2.920.479"])
        self.assertEqual(fig.axes[1].get_title(loc="right"), "+%0,06")

    def test_search_memory_displays_copy_separately(self):
        headers, rows = performance_rows(dict(suite="search", xs=[50000],
            series_a=[2], series_b=[1], series_full=[4], memory_a=[0], memory_b=[0], copy_kib=[1562.5]))
        self.assertEqual(len(rows[0]), len(headers))
        self.assertEqual(rows[0][3:], ["−%50,00","0,00","0,00","4,00000","1.562,50"])
