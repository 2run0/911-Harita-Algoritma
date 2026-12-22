"""C çekirdeğini platforma uygun engine kitaplığı olarak derler."""

from __future__ import annotations

import platform
import tempfile
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
C_CORE = ROOT / "c_core"


def output_path() -> Path:
    system = platform.system()
    if system == "Windows":
        return C_CORE / "engine.dll"
    if system == "Darwin":
        return C_CORE / "libengine.dylib"
    return C_CORE / "libengine.so"


def main() -> int:
    sources = sorted(C_CORE.glob("*.c"))
    if not sources:
        print(f"Derlenecek C dosyası bulunamadı: {C_CORE}", file=sys.stderr)
        return 1

    output = output_path()
    inputs = [*sources, *C_CORE.glob("*.h"), Path(__file__)]
    if "--if-needed" in sys.argv and output.exists():
        if all(f.stat().st_mtime_ns <= output.stat().st_mtime_ns for f in inputs):
            return 0

    compiler = shutil.which("gcc")
    if compiler is None:
        print("gcc bulunamadı. MinGW-w64 (Windows) veya GCC (Linux/macOS) kurup PATH'e ekleyin.", file=sys.stderr)
        return 1

    command = [compiler, "-O2", "-Wall", "-Wextra", "-std=c11", "-shared"]
    if platform.system() != "Windows":
        command.append("-fPIC")
    print("Derleniyor:", ", ".join(source.name for source in sources))
    try:
        with tempfile.TemporaryDirectory(dir=C_CORE) as folder:
            new_engine = Path(folder) / output.name
            command.extend(["-o", str(new_engine), *(str(source) for source in sources), "-lm"])
            subprocess.run(command, cwd=ROOT, check=True)
            new_engine.replace(output)
    except PermissionError:
        print("Motor kullanımda. Açık simülasyonu kapatıp tekrar deneyin.", file=sys.stderr)
        return 1
    except subprocess.CalledProcessError as exc:
        print(f"C motoru derlenemedi (çıkış kodu {exc.returncode}).", file=sys.stderr)
        return exc.returncode or 1
    print(f"112 Acil Çağrı Simülatörü motoru hazır: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
