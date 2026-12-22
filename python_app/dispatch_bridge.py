"""Üye 2 kaynak atama (Greedy / 0/1 Knapsack DP) için uyumluluk köprüsü.

Tüm C köprü işlevleri artık birleşik python_app/c_bridge.py içindedir.
"""

from __future__ import annotations

from python_app.c_bridge import (
    GREEDY,
    KNAPSACK_DP,
    bench_dispatch,
    greedy_assign,
    knapsack_assign,
)

__all__ = [
    "GREEDY",
    "KNAPSACK_DP",
    "greedy_assign",
    "knapsack_assign",
    "bench_dispatch",
]
