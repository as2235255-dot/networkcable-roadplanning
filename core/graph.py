"""Small undirected, weighted graph model used by the planner."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable


@dataclass(frozen=True, slots=True)
class Node:
    """A named location with optional drawing coordinates."""

    name: str
    x: float = 0.0
    y: float = 0.0

    def __post_init__(self) -> None:
        clean_name = self.name.strip()
        if not clean_name:
            raise ValueError("Node name cannot be empty.")
        if not math.isfinite(self.x) or not math.isfinite(self.y):
            raise ValueError("Node coordinates must be finite numbers.")
        object.__setattr__(self, "name", clean_name)


@dataclass(frozen=True, slots=True)
class Edge:
    """An undirected connection; endpoint order is normalized."""

    source: str
    target: str
    weight: float
    blocked: bool = False
    penalty_multiplier: float = 1.0

    def __post_init__(self) -> None:
        source = self.source.strip()
        target = self.target.strip()
        if not source or not target:
            raise ValueError("Edge endpoints cannot be empty.")
        if source == target:
            raise ValueError("Self-loops are not allowed.")
        if not math.isfinite(self.weight) or self.weight <= 0:
            raise ValueError("Edge weight must be a finite number greater than zero.")
        if not math.isfinite(self.penalty_multiplier) or self.penalty_multiplier < 1:
            raise ValueError("Penalty multiplier must be finite and at least 1.")
        left, right = sorted((source, target))
        object.__setattr__(self, "source", left)
        object.__setattr__(self, "target", right)
        object.__setattr__(self, "weight", float(self.weight))
        object.__setattr__(self, "blocked", bool(self.blocked))
        object.__setattr__(self, "penalty_multiplier", float(self.penalty_multiplier))

    @property
    def effective_weight(self) -> float:
        """Return the planner cost, including the terrain penalty."""
        return self.weight * self.penalty_multiplier


class Graph:
    """Mutable simple graph that retains only the cheapest parallel edge."""

    def __init__(self, nodes: Iterable[Node] = ()) -> None:
        self._nodes: dict[str, Node] = {}
        self._edges: dict[tuple[str, str], Edge] = {}
        for node in nodes:
            self.add_node(node)

    @property
    def nodes(self) -> tuple[Node, ...]:
        """Return nodes in insertion order."""
        return tuple(self._nodes.values())

    @property
    def edges(self) -> tuple[Edge, ...]:
        """Return edges in deterministic endpoint order."""
        return tuple(
            self._edges[key]
            for key in sorted(self._edges)
        )

    @property
    def plannable_edges(self) -> tuple[Edge, ...]:
        """Return non-forbidden edges available to MST algorithms."""
        return tuple(edge for edge in self.edges if not edge.blocked)

    @property
    def node_count(self) -> int:
        return len(self._nodes)

    @property
    def edge_count(self) -> int:
        return len(self._edges)

    def add_node(self, node: Node) -> None:
        """Add a node, rejecting duplicate names."""
        if node.name in self._nodes:
            raise ValueError(f"Node {node.name!r} already exists.")
        self._nodes[node.name] = node

    def remove_node(self, name: str) -> None:
        """Remove a node and all of its incident edges."""
        if name not in self._nodes:
            raise KeyError(f"Unknown node: {name!r}.")
        del self._nodes[name]
        self._edges = {
            key: edge
            for key, edge in self._edges.items()
            if name not in key
        }

    def add_edge(
        self,
        source: str,
        target: str,
        weight: float,
        blocked: bool = False,
        penalty_multiplier: float = 1.0,
    ) -> Edge:
        """Add an edge or replace a parallel edge only when it is cheaper."""
        if source not in self._nodes:
            raise KeyError(f"Unknown node: {source!r}.")
        if target not in self._nodes:
            raise KeyError(f"Unknown node: {target!r}.")

        edge = Edge(source, target, weight, blocked, penalty_multiplier)
        key = (edge.source, edge.target)
        existing = self._edges.get(key)
        if existing is None:
            self._edges[key] = edge
            return edge
        existing_rank = 1 if existing.blocked else 0
        edge_rank = 1 if edge.blocked else 0
        if (edge_rank, edge.effective_weight) < (
            existing_rank,
            existing.effective_weight,
        ):
            self._edges[key] = edge
            return edge
        return existing

    def remove_edge(self, source: str, target: str) -> None:
        """Remove the edge between two nodes."""
        key = tuple(sorted((source, target)))
        try:
            del self._edges[key]
        except KeyError as error:
            raise KeyError(f"No edge connects {source!r} and {target!r}.") from error

    def neighbors(self, name: str) -> tuple[tuple[str, Edge], ...]:
        """Return adjacent node names and edges in deterministic order."""
        if name not in self._nodes:
            raise KeyError(f"Unknown node: {name!r}.")
        adjacent: list[tuple[str, Edge]] = []
        for edge in self.edges:
            if edge.blocked:
                continue
            if edge.source == name:
                adjacent.append((edge.target, edge))
            elif edge.target == name:
                adjacent.append((edge.source, edge))
        return tuple(sorted(adjacent, key=lambda item: item[0]))

    def get_node(self, name: str) -> Node:
        """Return a node by name."""
        if name not in self._nodes:
            raise KeyError(f"Unknown node: {name!r}.")
        return self._nodes[name]
