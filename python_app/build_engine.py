"""C çekirdeğini platforma uygun engine kitaplığı olarak derler."""

from __future__ import annotations

import platform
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
    compiler = shutil.which("gcc")
    if compiler is None:
        print("gcc bulunamadı. MinGW-w64 (Windows) veya GCC (Linux/macOS) kurup PATH'e ekleyin.", file=sys.stderr)
        return 1

    sources = sorted(C_CORE.glob("*.c"))
    if not sources:
        print(f"Derlenecek C dosyası bulunamadı: {C_CORE}", file=sys.stderr)
        return 1

    output = output_path()
    # Windows'ta açık bir uygulama engine.dll'i tutuyorsa doğrudan üzerine yazmak yerine yeniden adlandır
    for stale in C_CORE.glob("*.bak*"):
        try:
            stale.unlink()
        except OSError:
            pass
    if output.exists():
        try:
            output.unlink()
        except PermissionError:
            for idx in range(1, 10):
                backup = C_CORE / f"{output.name}.bak{idx}"
                try:
                    if backup.exists():
                        backup.unlink()
                    output.rename(backup)
                    break
                except OSError:
                    continue

    command = [compiler, "-O2", "-Wall", "-Wextra", "-std=c11", "-shared"]
    if platform.system() != "Windows":
        command.append("-fPIC")
    command.extend(["-o", str(output), *(str(source) for source in sources), "-lm"])
    print("Derleniyor:", ", ".join(source.name for source in sources))
    try:
        subprocess.run(command, cwd=ROOT, check=True)
    except subprocess.CalledProcessError as exc:
        print(f"C motoru derlenemedi (çıkış kodu {exc.returncode}).", file=sys.stderr)
        return exc.returncode or 1
    print(f"112 Acil Çağrı Simülatörü motoru hazır: {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
