from pathlib import Path

from core.graph import Graph, Node
from data.storage import (
    RunHistory,
    graph_from_csv,
    graph_from_dict,
    graph_to_csv,
    graph_to_dict,
    load_csv,
    load_json,
    save_csv,
    save_json,
)


def test_json_round_trip(tmp_path: Path) -> None:
    graph = Graph([Node("A", 1, 2), Node("B", 3, 4)])
    graph.add_edge("A", "B", 5)
    path = tmp_path / "graph.json"

    save_json(graph, path)
    loaded = load_json(path)

    assert loaded.nodes == graph.nodes
    assert loaded.edges == graph.edges


def test_csv_round_trip(tmp_path: Path) -> None:
    graph = Graph([Node("A"), Node("B")])
    graph.add_edge("A", "B", 7)
    path = tmp_path / "graph.csv"

    save_csv(graph, path)
    loaded = load_csv(path)

    assert loaded.edges == graph.edges


def test_graph_dictionary_round_trip_preserves_isolated_nodes_and_edge_flags() -> None:
    graph = Graph([Node("A", 2, 3), Node("B", 4, 5), Node("alone")])
    graph.add_edge("A", "B", 7, blocked=True, penalty_multiplier=2)

    loaded = graph_from_dict(graph_to_dict(graph))

    assert loaded.nodes == graph.nodes
    assert loaded.edges == graph.edges


def test_csv_text_round_trip_preserves_edge_flags() -> None:
    graph = Graph([Node("A"), Node("B")])
    graph.add_edge("A", "B", 7, blocked=True, penalty_multiplier=1.5)

    loaded = graph_from_csv(graph_to_csv(graph))

    assert loaded.edges == graph.edges


def test_run_history_records_and_reads_recent(tmp_path: Path) -> None:
    history = RunHistory(tmp_path / "runs.db")
    run_id = history.add_run("Prim", 3, 3, "A", 10, 0.01, 3, 4, 0, 1)

    assert run_id == 1
    recent = history.recent()
    assert recent[0]["algorithm"] == "Prim"
    assert recent[0]["total_cost"] == 10
