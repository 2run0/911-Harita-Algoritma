"""Harita analizlerini sabit bir yol ağı görüntüsü üzerinde çalıştırır."""
from collections import Counter
from time import perf_counter
from types import SimpleNamespace

from PyQt6.QtCore import QObject, QRunnable, pyqtSignal
from PyQt6.QtGui import QPolygonF

from python_app.planning import heat_cells, recommend, service_area


class LayerSignals(QObject):
    finished = pyqtSignal(int, object)


class LayerJob(QRunnable):
    def __init__(self, revision, signals, graph, stations, centers, calls, points,
                 services, cached, cell_size, coverage, proposal):
        super().__init__()
        self.revision = revision
        self.signals = signals
        # Topoloji sabittir. Simülasyon yalnız kenar ağırlıklarını değiştirir.
        self.graph = SimpleNamespace(row_ptr=graph.row_ptr, col_idx=graph.col_idx,
                                     weights=type(graph.weights).from_buffer_copy(graph.weights)) if graph else None
        self.stations = stations
        self.centers = centers
        self.calls = calls
        self.points = points
        self.services = services
        self.cached = cached
        self.cell_size = cell_size
        self.coverage = coverage
        self.proposal = proposal
        self.metrics = {}

    def measure(self, method, purpose, function, *args):
        start = perf_counter()
        result = function(*args)
        elapsed = (perf_counter() - start) * 1000
        row = self.metrics.setdefault(purpose, dict(method=method, purpose=purpose,
                                                   scope="map", runs=0, ms=0.0))
        row["runs"] += 1
        row["ms"] += elapsed
        return result

    def calculate(self):
        heat = heat_cells(self.points, self.calls, self.cell_size) if self.cell_size else []
        areas, proposals = {}, {}
        if self.graph and (self.coverage or self.proposal):
            for k in self.services:
                if k in self.cached:
                    times = self.cached[k]
                else:
                    times = self.measure("multi_source", "coverage", service_area,
                                         self.graph, self.stations.get(k, []))
                    bands = [[], [], []]
                    for node, value in times.items():
                        bands[0 if value <= 5 else 1 if value <= 10 else 2].append(self.points[node])
                    areas[k] = times, [QPolygonF(b) for b in bands]
                if self.proposal:
                    counts = Counter(c["node_id"] for c in self.calls if c["tur"] == k)
                    node, gain = self.measure("greedy", "station", recommend,
                                              self.graph, times, counts, self.centers)
                    proposals[k] = node, gain, bool(counts)
        return areas, proposals, heat, self.metrics

    def run(self):
        try:
            result = self.calculate()
        except Exception as exc:
            result = str(exc)
        self.signals.finished.emit(self.revision, result)
