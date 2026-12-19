"""Kruskal's minimum spanning forest algorithm."""

from __future__ import annotations

from time import perf_counter

from .algorithms import AlgorithmResult, AlgorithmStats, AlgorithmStep
from .graph import Edge, Graph
from .union_find import UnionFind


class Kruskal:
    """Build a minimum spanning forest by accepting the lightest safe edges.

    Sorting costs O(E log E). Union-Find operations take near-constant
    amortized time. The cycle property ensures a lightest edge is safe unless
    it would close a cycle, in which case it must be rejected.
    """

    def run(self, graph: Graph) -> AlgorithmResult:
        """Return a minimum spanning forest and a decision log."""
        started = perf_counter()
        sets = UnionFind(node.name for node in graph.nodes)
        selected: list[Edge] = []
        steps: list[AlgorithmStep] = []
        comparisons = 0
        union_operations = 0

        ordered_edges = sorted(
            graph.plannable_edges,
            key=lambda edge: (edge.effective_weight, edge.source, edge.target),
        )
        for edge in ordered_edges:
            comparisons += 1
            steps.append(
                AlgorithmStep("consider", edge, "Checking the next lightest edge.")
            )
            union_operations += 1
            if sets.union(edge.source, edge.target):
                selected.append(edge)
                steps.append(
                    AlgorithmStep("accept", edge, "Joins two separate components.")
                )
            else:
                steps.append(
                    AlgorithmStep(
                        "reject",
                        edge,
                        "Would create a cycle (cycle property).",
                    )
                )

        runtime = perf_counter() - started
        return AlgorithmResult(
            mst_edges=tuple(selected),
            total_cost=sum(edge.effective_weight for edge in selected),
            steps=tuple(steps),
            stats=AlgorithmStats(
                comparisons=comparisons,
                heap_operations=0,
                union_operations=union_operations,
                runtime_seconds=runtime,
            ),
            component_count=sets.components,
        )
