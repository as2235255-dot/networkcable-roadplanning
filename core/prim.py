"""Prim's minimum spanning forest algorithm using a binary min-heap."""

from __future__ import annotations

import heapq
from itertools import count
from time import perf_counter

from .algorithms import AlgorithmResult, AlgorithmStats, AlgorithmStep
from .graph import Edge, Graph


class Prim:
    """Grow a minimum spanning forest by repeatedly taking a light cut edge.

    The heap-based lazy implementation runs in O(E log E), commonly expressed
    as O(E log V) for simple connected graphs. The cut property guarantees a
    lightest edge crossing the visited/unvisited cut is safe to accept.
    """

    def run(self, graph: Graph, start: str | None = None) -> AlgorithmResult:
        """Return a forest, beginning at ``start`` when that node exists."""
        started = perf_counter()
        node_names = sorted(node.name for node in graph.nodes)
        if start is not None and start not in node_names:
            raise ValueError(f"Unknown start node: {start!r}.")

        roots = ([start] if start is not None else []) + [
            name for name in node_names if name != start
        ]
        visited: set[str] = set()
        selected: list[Edge] = []
        steps: list[AlgorithmStep] = []
        heap: list[tuple[float, str, str, int, str, Edge]] = []
        sequence = count()
        heap_operations = 0
        comparisons = 0
        component_count = 0

        def add_frontier_edges(node_name: str) -> None:
            nonlocal heap_operations
            for neighbor, edge in graph.neighbors(node_name):
                if neighbor not in visited:
                    heapq.heappush(
                        heap,
                        (
                            edge.effective_weight,
                            edge.source,
                            edge.target,
                            next(sequence),
                            neighbor,
                            edge,
                        ),
                    )
                    heap_operations += 1

        for root in roots:
            if root in visited:
                continue
            component_count += 1
            visited.add(root)
            add_frontier_edges(root)

            while heap:
                _, _, _, _, next_node, edge = heapq.heappop(heap)
                heap_operations += 1
                comparisons += 1
                steps.append(
                    AlgorithmStep("consider", edge, "Checking the lightest frontier edge.")
                )
                if next_node in visited:
                    steps.append(
                        AlgorithmStep(
                            "reject",
                            edge,
                            "Both endpoints are already connected.",
                        )
                    )
                    continue

                selected.append(edge)
                steps.append(
                    AlgorithmStep("accept", edge, "Lightest edge across the cut.")
                )
                visited.add(next_node)
                add_frontier_edges(next_node)

        runtime = perf_counter() - started
        return AlgorithmResult(
            mst_edges=tuple(selected),
            total_cost=sum(edge.effective_weight for edge in selected),
            steps=tuple(steps),
            stats=AlgorithmStats(
                comparisons=comparisons,
                heap_operations=heap_operations,
                union_operations=0,
                runtime_seconds=runtime,
            ),
            component_count=component_count,
        )
