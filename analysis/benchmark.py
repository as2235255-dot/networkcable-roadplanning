"""Timing benchmarks for Prim and Kruskal."""

from __future__ import annotations

from dataclasses import dataclass

from core.generator import generate_random_graph
from core.kruskal import Kruskal
from core.prim import Prim


@dataclass(frozen=True, slots=True)
class BenchmarkRow:
    """One benchmark measurement for a graph size."""

    node_count: int
    prim_seconds: float
    kruskal_seconds: float


def benchmark_node_counts(node_counts: list[int], repeats: int = 3) -> list[BenchmarkRow]:
    """Benchmark both algorithms, repeating each size for a stable median."""
    if repeats < 1:
        raise ValueError("Repeats must be at least 1.")
    rows: list[BenchmarkRow] = []
    for node_count in node_counts:
        prim_times: list[float] = []
        kruskal_times: list[float] = []
        for seed in range(repeats):
            graph = generate_random_graph(
                node_count,
                0.35,
                weight_range=(1, 100),
                ensure_connected=True,
                seed=seed,
            )
            prim_times.append(Prim().run(graph, "N1").stats.runtime_seconds)
            kruskal_times.append(Kruskal().run(graph).stats.runtime_seconds)
        prim_times.sort()
        kruskal_times.sort()
        rows.append(
            BenchmarkRow(
                node_count,
                prim_times[len(prim_times) // 2],
                kruskal_times[len(kruskal_times) // 2],
            )
        )
    return rows
