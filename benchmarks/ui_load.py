"""Ankara haritasında görünmeyen bir Qt penceresiyle yük deneyi."""
import os
import sys
import time
from pathlib import Path
from statistics import median

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from python_app.control_panel import QApplication, ControlPanel


def main():
    app = QApplication([])
    panel = ControlPanel()
    panel.resize(1240, 700)
    panel.show()
    app.processEvents()
    print("Çağrı | İlk adım ms | Sonraki adımlar medyan ms | İşlemci sn | Harita kare/sn")
    for count in (100, 500, 1000, 5000):
        panel.reset_simulation()
        panel.engine.add_random_calls(count)
        cpu = time.process_time()
        timings = []
        for _ in range(4):
            start = time.perf_counter()
            panel._execute_tick()
            app.processEvents()
            timings.append(1000 * (time.perf_counter() - start))
            st = panel.engine.get_stats()
            assert st["aktif"] + st["bekleyen"] + st["tamamlanan"] == count
            assert st["tick"] == len(timings)
        start = time.perf_counter()
        for frame in range(15):
            panel.map_widget.tick_phase = frame / 15
            panel.map_widget.grab()
        fps = 15 / (time.perf_counter() - start)
        print(count, round(timings[0]), round(median(timings[1:])),
              round(time.process_time() - cpu, 2), round(fps, 1), sep=" | ", flush=True)
    panel.close()


if __name__ == "__main__":
    main()
