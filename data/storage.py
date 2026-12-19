"""JSON, CSV, and SQLite storage for the Network Planner."""

from __future__ import annotations

import csv
from io import StringIO
import json
import sqlite3
from pathlib import Path
from typing import Iterable

from core.graph import Edge, Graph, Node


def graph_to_dict(graph: Graph) -> dict[str, object]:
    """Return a JSON-ready graph representation."""
    return {
        "nodes": [
            {"name": node.name, "x": node.x, "y": node.y}
            for node in graph.nodes
        ],
        "edges": [
            {
                "source": edge.source,
                "target": edge.target,
                "weight": edge.weight,
                "blocked": edge.blocked,
                "penalty_multiplier": edge.penalty_multiplier,
            }
            for edge in graph.edges
        ],
    }


def graph_from_dict(payload: object) -> Graph:
    """Validate and construct a graph from a JSON-compatible object."""
    if not isinstance(payload, dict):
        raise ValueError("Graph JSON must contain one object.")
    nodes = payload.get("nodes", [])
    edges = payload.get("edges", [])
    if not isinstance(nodes, list) or not isinstance(edges, list):
        raise ValueError("Graph JSON nodes and edges must be arrays.")
    graph = Graph()
    try:
        for item in nodes:
            if not isinstance(item, dict):
                raise ValueError("Every node must be an object.")
            graph.add_node(
                Node(str(item["name"]), float(item.get("x", 0)), float(item.get("y", 0)))
            )
        for item in edges:
            if not isinstance(item, dict):
                raise ValueError("Every edge must be an object.")
            graph.add_edge(
                str(item["source"]),
                str(item["target"]),
                float(item["weight"]),
                bool(item.get("blocked", False)),
                float(item.get("penalty_multiplier", 1)),
            )
    except (KeyError, TypeError) as error:
        raise ValueError(f"Invalid graph data: missing or invalid field {error}.") from error
    return graph


def graph_to_csv(graph: Graph) -> str:
    """Return an edge-list CSV string."""
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["source", "target", "weight", "blocked", "penalty_multiplier"])
    for edge in graph.edges:
        writer.writerow(
            [edge.source, edge.target, edge.weight, edge.blocked, edge.penalty_multiplier]
        )
    return output.getvalue()


def graph_from_csv(text: str) -> Graph:
    """Build a graph from CSV edge-list content."""
    reader = csv.DictReader(StringIO(text, newline=""))
    required = {"source", "target", "weight"}
    if reader.fieldnames is None or not required.issubset(reader.fieldnames):
        raise ValueError("CSV must contain source, target, and weight columns.")
    parsed = list(reader)
    graph = Graph()
    names: set[str] = set()
    for row in parsed:
        source = (row.get("source") or "").strip()
        target = (row.get("target") or "").strip()
        if not source or not target:
            raise ValueError("CSV edge endpoints cannot be empty.")
        names.update((source, target))
    for name in sorted(names):
        graph.add_node(Node(name))
    try:
        for row in parsed:
            graph.add_edge(
                row["source"].strip(),
                row["target"].strip(),
                float(row["weight"]),
                str(row.get("blocked", "false")).strip().lower() in {"true", "1", "yes"},
                float(row.get("penalty_multiplier", 1)),
            )
    except (KeyError, TypeError) as error:
        raise ValueError(f"Invalid CSV edge: {error}.") from error
    return graph


def save_json(graph: Graph, path: str | Path) -> None:
    """Save nodes and edges as a readable JSON document."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(graph_to_dict(graph), indent=2), encoding="utf-8")


def load_json(path: str | Path) -> Graph:
    """Load a graph JSON document with clear validation errors."""
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ValueError(f"Graph file not found: {path}") from error
    except json.JSONDecodeError as error:
        raise ValueError(f"Invalid JSON graph file: {error}") from error

    return graph_from_dict(payload)


def save_csv(graph: Graph, path: str | Path) -> None:
    """Export a graph as an edge-list CSV."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(graph_to_csv(graph), encoding="utf-8")


def load_csv(path: str | Path) -> Graph:
    """Import an edge-list CSV; isolated nodes are not represented."""
    try:
        handle = Path(path).open("r", newline="", encoding="utf-8")
    except FileNotFoundError as error:
        raise ValueError(f"Graph file not found: {path}") from error
    with handle:
        return graph_from_csv(handle.read())


class RunHistory:
    """SQLite record store for algorithm runs."""

    def __init__(self, path: str | Path = "mst_history.db") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    algorithm TEXT NOT NULL,
                    node_count INTEGER NOT NULL,
                    edge_count INTEGER NOT NULL,
                    start_node TEXT,
                    total_cost REAL NOT NULL,
                    runtime_seconds REAL NOT NULL,
                    comparisons INTEGER NOT NULL,
                    heap_operations INTEGER NOT NULL,
                    union_operations INTEGER NOT NULL,
                    component_count INTEGER NOT NULL
                )
                """
            )

    def add_run(
        self,
        algorithm: str,
        node_count: int,
        edge_count: int,
        start_node: str | None,
        total_cost: float,
        runtime_seconds: float,
        comparisons: int,
        heap_operations: int,
        union_operations: int,
        component_count: int,
    ) -> int:
        """Insert a run and return its database ID."""
        with self._connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO runs (
                    algorithm, node_count, edge_count, start_node, total_cost,
                    runtime_seconds, comparisons, heap_operations,
                    union_operations, component_count
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    algorithm,
                    node_count,
                    edge_count,
                    start_node,
                    total_cost,
                    runtime_seconds,
                    comparisons,
                    heap_operations,
                    union_operations,
                    component_count,
                ),
            )
            return int(cursor.lastrowid)

    def recent(self, limit: int = 20) -> list[dict[str, object]]:
        """Return recent run records newest first."""
        with self._connect() as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute(
                "SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]
