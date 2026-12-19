"""Cost and comparison calculations independent of Tkinter."""

from __future__ import annotations

from dataclasses import dataclass
import math

from core.graph import Graph


@dataclass(frozen=True, slots=True)
class DomainCost:
    """Calculated cost for Cable or Road Planning mode."""

    distance: float
    unit: str
    cost_per_unit: float
    fixed_laying_cost: float
    total: float


def euclidean_distance(first_x: float, first_y: float, second_x: float, second_y: float) -> float:
    """Return the straight-line distance between two locations."""
    return math.hypot(second_x - first_x, second_y - first_y)


def calculate_domain_cost(
    mst_distance: float,
    domain: str,
    cost_per_unit: float,
    fixed_laying_cost: float,
) -> DomainCost:
    """Convert MST distance to a domain-specific project cost."""
    normalized = domain.strip().lower()
    if cost_per_unit < 0 or fixed_laying_cost < 0:
        raise ValueError("Costs cannot be negative.")
    if normalized == "cable":
        unit = "m"
    elif normalized == "road":
        unit = "km"
        mst_distance /= 1000.0
    else:
        raise ValueError("Domain must be Cable Planning or Road Planning.")
    total = mst_distance * cost_per_unit + fixed_laying_cost
    return DomainCost(mst_distance, unit, cost_per_unit, fixed_laying_cost, total)


def full_mesh_cost(graph: Graph) -> float:
    """Return the cost of connecting every pair directly."""
    return sum(edge.effective_weight for edge in graph.plannable_edges)


def savings_report(graph: Graph, mst_cost: float) -> tuple[float, float]:
    """Return absolute and percentage savings versus a full mesh."""
    mesh = full_mesh_cost(graph)
    savings = mesh - mst_cost
    percent = 100.0 * savings / mesh if mesh else 0.0
    return savings, percent
