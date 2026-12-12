"""112 Acil Çağrı Simülatörü için C motoru ctypes köprüsü."""

from __future__ import annotations

import ctypes
import platform
from pathlib import Path
from typing import Iterable, Mapping


class Call(ctypes.Structure):
    """engine.h içindeki Call yapısının ctypes karşılığı."""

    _fields_ = [
        ("id", ctypes.c_int32),
        ("node_id", ctypes.c_int32),
        ("tur", ctypes.c_int32),
        ("oncelik", ctypes.c_int32),
        ("gelis_tick", ctypes.c_int32),
        ("puan", ctypes.c_double),
    ]


_ENGINE = None
_ROOT = Path(__file__).resolve().parents[1]
_TUR_TO_INT = {"SAĞLIK": 0, "SAGLIK": 0, "YANGIN": 1, "ASAYİŞ": 2, "ASAYIS": 2}


def _library_path() -> Path:
    system = platform.system()
    name = "engine.dll" if system == "Windows" else "libengine.dylib" if system == "Darwin" else "libengine.so"
    return _ROOT / "c_core" / name


def load_engine():
    """Motoru bir kez yükler; yoksa Türkçe derleme yönergesi verir."""
    global _ENGINE
    if _ENGINE is not None:
        return _ENGINE
    path = _library_path()
    if not path.exists():
        raise FileNotFoundError(
            f"C motoru bulunamadı: {path}. Önce `python python_app/build_engine.py` komutunu çalıştırın."
        )
    try:
        engine = ctypes.CDLL(str(path))
    except OSError as exc:
        raise OSError(f"C motoru yüklenemedi ({path}): {exc}") from exc

    engine.merge_sort_calls.argtypes = [ctypes.POINTER(Call), ctypes.c_int32]
    engine.merge_sort_calls.restype = None
    engine.heap_sort_calls.argtypes = [ctypes.POINTER(Call), ctypes.c_int32]
    engine.heap_sort_calls.restype = None
    engine.is_sorted_calls.argtypes = [ctypes.POINTER(Call), ctypes.c_int32]
    engine.is_sorted_calls.restype = ctypes.c_int32
    engine.compute_scores.argtypes = [
        ctypes.POINTER(Call), ctypes.c_int32, ctypes.c_int32, ctypes.c_double, ctypes.c_double
    ]
    engine.compute_scores.restype = None
    engine.bench_sort.argtypes = [ctypes.c_int32, ctypes.POINTER(Call), ctypes.c_int32, ctypes.c_int32]
    engine.bench_sort.restype = ctypes.c_double
    _ENGINE = engine
    return engine


def _value(record: Mapping, key: str, default):
    return record.get(key, default)


def calls_to_array(calls: Iterable[Mapping]) -> ctypes.Array:
    """Sözlük kayıtlarını C Call dizisine dönüştürür."""
    items = list(calls)
    array_type = Call * len(items)
    result = array_type()
    for index, item in enumerate(items):
        tur_value = _value(item, "tur", 0)
        tur = _TUR_TO_INT.get(str(tur_value).upper(), tur_value) if isinstance(tur_value, str) else tur_value
        result[index] = Call(
            int(_value(item, "id", index)),
            int(_value(item, "node_id", 0)),
            int(tur),
            int(_value(item, "oncelik", 1)),
            int(_value(item, "gelis_tick", 0)),
            float(_value(item, "puan", 0.0)),
        )
    return result


def array_to_calls(array) -> list[dict]:
    """C Call dizisini Türkçe alan adlarıyla sözlük listesine dönüştürür."""
    return [
        {
            "id": int(item.id),
            "node_id": int(item.node_id),
            "tur": int(item.tur),
            "oncelik": int(item.oncelik),
            "gelis_tick": int(item.gelis_tick),
            "puan": float(item.puan),
        }
        for item in array
    ]


def _sort(calls: Iterable[Mapping], function: str) -> list[dict]:
    items = list(calls)
    arr = calls_to_array(items)
    load_engine().__getattr__(function)(arr, len(items))
    return array_to_calls(arr)


def merge_sort(calls: Iterable[Mapping]) -> list[dict]:
    """Kayıtları puana göre azalan sırada kararlı sıralar."""
    return _sort(calls, "merge_sort_calls")


def heap_sort(calls: Iterable[Mapping]) -> list[dict]:
    """Kayıtları puana göre azalan sırada yerinde yığın sıralamasıyla dizer."""
    return _sort(calls, "heap_sort_calls")


def compute_scores(calls: Iterable[Mapping], now_tick: int, w1: float, w2: float) -> list[dict]:
    """Öncelik ve bekleme ağırlıklarından çağrı puanlarını hesaplar."""
    items = list(calls)
    arr = calls_to_array(items)
    load_engine().compute_scores(arr, len(items), now_tick, w1, w2)
    return array_to_calls(arr)


def bench_sort(algo: int, calls: Iterable[Mapping], repeats: int = 1) -> float:
    """C tarafındaki sıralama süresinin tekrarlar üzerinden ortalamasını döndürür (ms)."""
    items = list(calls)
    arr = calls_to_array(items)
    result = float(load_engine().bench_sort(algo, arr, len(items), repeats))
    if result < 0:
        raise ValueError("Benchmark parametreleri geçersiz veya C tarafında bellek ayrılamadı.")
    return result
