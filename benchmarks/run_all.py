"""Altı deney grubunu aynı makinede sırasıyla çalıştırır."""
import hashlib
import psutil
import json
import platform
from pathlib import Path
import subprocess
import sys
from datetime import datetime

ROOT = Path(__file__).resolve().parents[1]


def main():
    target = ROOT / "benchmarks" / "results"
    target.mkdir(exist_ok=True)
    subprocess.run([sys.executable, "-X", "utf8", "python_app/build_engine.py", "--if-needed"], cwd=ROOT, check=True)
    files = [*sorted((ROOT / "c_core").glob("*.[ch]")), *sorted((ROOT / "benchmarks").glob("*.py")),
             ROOT / "python_app/experiment_inputs.py", ROOT / "python_app/simulation.py", ROOT / "python_app/scenarios.py",
             ROOT / "python_app/c_bridge.py", ROOT / "data/ankara_merkez.json.gz",
             ROOT / "data/ankara_yenimahalle.json", ROOT / "python_app/build_engine.py"]
    metadata = {
        "psutil": psutil.__version__, "started": datetime.now().astimezone().isoformat(),
        "os": platform.platform(), "cpu": platform.processor(), "python": platform.python_version(),
        "compiler": subprocess.check_output(["gcc", "--version"], text=True).splitlines()[0],
        "sha256": {f.relative_to(ROOT).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in files},
    }
    for suite in ("sort", "search", "pathfinding", "dispatch", "small_dispatch", "crisis"):
        script = f"benchmarks/{suite}_benchmark.py"
        subprocess.run([sys.executable, "-X", "utf8", script], cwd=ROOT, check=True)
        result = target / f"{suite}_results.csv"
        metadata["sha256"][result.name] = hashlib.sha256(result.read_bytes()).hexdigest()
    for name in ("crisis_summary.csv", "small_dispatch_summary.csv", "memory_results.csv"):
        metadata["sha256"][name] = hashlib.sha256((target / name).read_bytes()).hexdigest()
    (target / "environment.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf8")


if __name__ == "__main__":
    main()
