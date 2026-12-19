"""Reproducible random graph generation for demonstrations and testing."""

from __future__ import annotations

import random

from .graph import Graph, Node


def generate_random_graph(
    node_count: int,
    density: float,
    weight_range: tuple[float, float] = (1.0, 100.0),
    ensure_connected: bool = False,
    seed: int | None = None,
) -> Graph:
    """Create a random simple graph.

    Density is the requested fraction of all possible edges. When connectivity
    is requested, a random spanning tree is created first, even if that means
    exceeding the requested density.
    """
    if node_count < 0:
        raise ValueError("Node count cannot be negative.")
    if not 0.0 <= density <= 1.0:
        raise ValueError("Density must be between 0 and 1.")
    low, high = weight_range
    if low <= 0 or high < low:
        raise ValueError("Weights must be positive and the range must be ordered.")

    rng = random.Random(seed)
    graph = Graph(
        Node(f"N{index + 1}", rng.uniform(0, 100), rng.uniform(0, 100))
        for index in range(node_count)
    )
    possible_edges = [
        (f"N{left + 1}", f"N{right + 1}")
        for left in range(node_count)
        for right in range(left + 1, node_count)
    ]
    target_edges = round(density * len(possible_edges))
    chosen: set[tuple[str, str]] = set()

    if ensure_connected and node_count > 1:
        connected_names = ["N1"]
        remaining_names = [f"N{index}" for index in range(2, node_count + 1)]
        rng.shuffle(remaining_names)
        for new_node in remaining_names:
            previous_node = rng.choice(connected_names)
            chosen.add(tuple(sorted((previous_node, new_node))))
            connected_names.append(new_node)

    target_edges = max(target_edges, len(chosen))
    remaining_edges = [pair for pair in possible_edges if pair not in chosen]
    rng.shuffle(remaining_edges)
    chosen.update(remaining_edges[: target_edges - len(chosen)])

    for source, target in sorted(chosen):
        graph.add_edge(source, target, rng.uniform(low, high))
    return graph
