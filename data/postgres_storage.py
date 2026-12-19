"""PostgreSQL persistence for the browser planner."""

from __future__ import annotations

import json
import os
from typing import Any

import psycopg
from psycopg.rows import dict_row

from core.algorithms import AlgorithmResult
from core.graph import Graph, Node

DEFAULT_DATABASE_URL = "postgresql://planner:planner_dev_only@127.0.0.1:5433/planner"


class PostgresStore:
    """Persist the active graph and algorithm history in PostgreSQL."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or os.getenv(
            "DATABASE_URL", DEFAULT_DATABASE_URL
        )

    def _connect(self) -> psycopg.Connection[dict[str, Any]]:
        return psycopg.connect(self.database_url, row_factory=dict_row)

    def initialize(self) -> None:
        """Create the small normalized schema if it does not exist."""
        statements = (
            """
            CREATE TABLE IF NOT EXISTS planner_nodes (
                name TEXT PRIMARY KEY CHECK (length(trim(name)) > 0),
                x DOUBLE PRECISION NOT NULL,
                y DOUBLE PRECISION NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS planner_edges (
                source TEXT NOT NULL REFERENCES planner_nodes(name) ON DELETE CASCADE,
                target TEXT NOT NULL REFERENCES planner_nodes(name) ON DELETE CASCADE,
                weight DOUBLE PRECISION NOT NULL CHECK (weight > 0),
                blocked BOOLEAN NOT NULL DEFAULT FALSE,
                penalty_multiplier DOUBLE PRECISION NOT NULL DEFAULT 1
                    CHECK (penalty_multiplier >= 1),
                PRIMARY KEY (source, target),
                CHECK (source < target)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS planner_runs (
                id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
                algorithm TEXT NOT NULL CHECK (algorithm IN ('Prim', 'Kruskal')),
                start_node TEXT,
                node_count INTEGER NOT NULL,
                edge_count INTEGER NOT NULL,
                total_cost DOUBLE PRECISION NOT NULL,
                runtime_seconds DOUBLE PRECISION NOT NULL,
                comparisons INTEGER NOT NULL,
                heap_operations INTEGER NOT NULL,
                union_operations INTEGER NOT NULL,
                component_count INTEGER NOT NULL,
                selected_edges JSONB NOT NULL,
                steps JSONB NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS planner_runs_created_at_idx ON planner_runs (created_at DESC)",
            """
            CREATE TABLE IF NOT EXISTS planner_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """,
        )
        with self._connect() as connection:
            for statement in statements:
                connection.execute(statement)

    def seed_graph_if_uninitialized(self, graph: Graph) -> bool:
        """Insert the first sample graph once, without reseeding later empties."""
        with self._connect() as connection:
            connection.execute("SELECT pg_advisory_xact_lock(%s)", (7391042,))
            initialized = connection.execute(
                "SELECT value FROM planner_metadata WHERE key = 'graph_initialized'"
            ).fetchone()
            if initialized is not None:
                return False

            existing_nodes = connection.execute(
                "SELECT EXISTS (SELECT 1 FROM planner_nodes)"
            ).fetchone()["exists"]
            if not existing_nodes:
                with connection.cursor() as cursor:
                    cursor.executemany(
                        "INSERT INTO planner_nodes (name, x, y) VALUES (%s, %s, %s)",
                        [(node.name, node.x, node.y) for node in graph.nodes],
                    )
                    cursor.executemany(
                        """
                        INSERT INTO planner_edges
                            (source, target, weight, blocked, penalty_multiplier)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        [
                            (
                                edge.source,
                                edge.target,
                                edge.weight,
                                edge.blocked,
                                edge.penalty_multiplier,
                            )
                            for edge in graph.edges
                        ],
                    )
            connection.execute(
                """
                INSERT INTO planner_metadata (key, value)
                VALUES ('graph_initialized', 'true')
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                """
            )
            return not existing_nodes

    def load_graph(self) -> Graph:
        """Read the entire active graph from the database."""
        graph = Graph()
        with self._connect() as connection:
            nodes = connection.execute(
                "SELECT name, x, y FROM planner_nodes ORDER BY name"
            ).fetchall()
            edges = connection.execute(
                """
                SELECT source, target, weight, blocked, penalty_multiplier
                FROM planner_edges ORDER BY source, target
                """
            ).fetchall()
        for node in nodes:
            graph.add_node(Node(node["name"], node["x"], node["y"]))
        for edge in edges:
            graph.add_edge(
                edge["source"],
                edge["target"],
                edge["weight"],
                edge["blocked"],
                edge["penalty_multiplier"],
            )
        return graph

    def save_graph(self, graph: Graph) -> None:
        """Atomically replace the active graph."""
        with self._connect() as connection:
            connection.execute("DELETE FROM planner_edges")
            connection.execute("DELETE FROM planner_nodes")
            with connection.cursor() as cursor:
                if graph.nodes:
                    cursor.executemany(
                        "INSERT INTO planner_nodes (name, x, y) VALUES (%s, %s, %s)",
                        [(node.name, node.x, node.y) for node in graph.nodes],
                    )
                if graph.edges:
                    cursor.executemany(
                        """
                        INSERT INTO planner_edges
                            (source, target, weight, blocked, penalty_multiplier)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        [
                            (
                                edge.source,
                                edge.target,
                                edge.weight,
                                edge.blocked,
                                edge.penalty_multiplier,
                            )
                            for edge in graph.edges
                        ],
                    )
            connection.execute(
                    """
                    INSERT INTO planner_metadata (key, value)
                    VALUES ('graph_initialized', 'true')
                    ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
                    """
            )

    def record_run(
        self,
        algorithm: str,
        graph: Graph,
        result: AlgorithmResult,
        start_node: str | None = None,
    ) -> int:
        """Store metrics, chosen edges, and step log for one algorithm run."""
        selected_edges = [
            {
                "source": edge.source,
                "target": edge.target,
                "weight": edge.weight,
                "effective_weight": edge.effective_weight,
            }
            for edge in result.mst_edges
        ]
        steps = [step.as_dict() for step in result.steps]
        with self._connect() as connection:
            row = connection.execute(
                """
                INSERT INTO planner_runs (
                    algorithm, start_node, node_count, edge_count, total_cost,
                    runtime_seconds, comparisons, heap_operations,
                    union_operations, component_count, selected_edges, steps
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s::jsonb
                )
                RETURNING id
                """,
                (
                    algorithm,
                    start_node,
                    graph.node_count,
                    graph.edge_count,
                    result.total_cost,
                    result.stats.runtime_seconds,
                    result.stats.comparisons,
                    result.stats.heap_operations,
                    result.stats.union_operations,
                    result.component_count,
                    json.dumps(selected_edges),
                    json.dumps(steps),
                ),
            ).fetchone()
        return int(row["id"])

    def recent_runs(self, limit: int = 20) -> list[dict[str, object]]:
        """Return the newest persisted runs."""
        if not 1 <= limit <= 100:
            raise ValueError("History limit must be between 1 and 100.")
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT id, created_at, algorithm, start_node, node_count,
                       edge_count, total_cost, runtime_seconds, comparisons,
                       heap_operations, union_operations, component_count,
                       selected_edges, steps
                FROM planner_runs
                ORDER BY id DESC
                LIMIT %s
                """,
                (limit,),
            ).fetchall()
        return [
            {
                **row,
                "created_at": row["created_at"].isoformat(),
            }
            for row in rows
        ]

    def ping(self) -> bool:
        """Check database connectivity."""
        with self._connect() as connection:
            connection.execute("SELECT 1")
        return True
