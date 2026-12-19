"""Shared result and step records returned by MST algorithms."""

from __future__ import annotations

from dataclasses import dataclass

from .graph import Edge


@dataclass(frozen=True, slots=True)
class AlgorithmStep:
    """One edge decision, suitable for a later animation or text log."""

    action: str
    edge: Edge
    reason: str

    def as_dict(self) -> dict[str, object]:
        """Convert the step to the stable shape used by UI and export layers."""
        return {
            "action": self.action,
            "edge": {
                "source": self.edge.source,
                "target": self.edge.target,
                "weight": self.edge.weight,
            },
            "reason": self.reason,
        }


@dataclass(frozen=True, slots=True)
class AlgorithmStats:
    """Comparable operation counts and elapsed wall-clock time."""

    comparisons: int
    heap_operations: int
    union_operations: int
    runtime_seconds: float


@dataclass(frozen=True, slots=True)
class AlgorithmResult:
    """Minimum spanning forest, including decisions and run statistics."""

    mst_edges: tuple[Edge, ...]
    total_cost: float
    steps: tuple[AlgorithmStep, ...]
    stats: AlgorithmStats
    component_count: int

    @property
    def is_disconnected(self) -> bool:
        """Whether the input graph had more than one component."""
        return self.component_count > 1
