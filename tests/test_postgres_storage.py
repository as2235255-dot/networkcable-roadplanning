import os
from uuid import uuid4

import pytest

from core.graph import Graph, Node
from core.kruskal import Kruskal
from data.postgres_storage import PostgresStore


@pytest.mark.skipif(
    not os.getenv("PLANNER_TEST_DATABASE_URL"),
    reason="Set PLANNER_TEST_DATABASE_URL to run PostgreSQL integration tests.",
)
def test_postgres_graph_and_run_history_round_trip() -> None:
    store = PostgresStore(os.environ["PLANNER_TEST_DATABASE_URL"])
    store.initialize()
    original = store.load_graph()
    test_run_id: int | None = None
    unique = uuid4().hex[:8]
    graph = Graph([Node(f"A-{unique}", 1, 2), Node(f"B-{unique}", 3, 4)])
    graph.add_edge(f"A-{unique}", f"B-{unique}", 5)

    try:
        store.save_graph(graph)
        loaded = store.load_graph()
        assert loaded.nodes == graph.nodes
        assert loaded.edges == graph.edges
        assert store.seed_graph_if_uninitialized(original) is False
        assert store.load_graph().nodes == graph.nodes

        result = Kruskal().run(loaded)
        test_run_id = store.record_run("Kruskal", loaded, result)
        row = next(
            item for item in store.recent_runs() if item["id"] == test_run_id
        )
        assert row["total_cost"] == 5
        assert row["algorithm"] == "Kruskal"
        assert len(row["selected_edges"]) == 1
    finally:
        store.save_graph(original)
        if test_run_id is not None:
            import psycopg

            with psycopg.connect(store.database_url) as connection:
                connection.execute(
                    "DELETE FROM planner_runs WHERE id = %s",
                    (test_run_id,),
                )
