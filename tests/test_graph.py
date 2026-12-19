import math

import pytest

from core.graph import Edge, Graph, Node


def test_graph_rejects_bad_nodes_and_edges() -> None:
    with pytest.raises(ValueError, match="cannot be empty"):
        Node(" ")

    graph = Graph([Node("A"), Node("B")])
    with pytest.raises(ValueError, match="already exists"):
        graph.add_node(Node("A"))
    with pytest.raises(ValueError, match="Self-loops"):
        graph.add_edge("A", "A", 1)
    for weight in (0, -1, math.inf, math.nan):
        with pytest.raises(ValueError, match="greater than zero"):
            graph.add_edge("A", "B", weight)
    with pytest.raises(KeyError, match="Unknown node"):
        graph.add_edge("A", "C", 1)


def test_parallel_edges_keep_the_cheapest_and_endpoint_order_is_stable() -> None:
    graph = Graph([Node("A"), Node("B")])
    graph.add_edge("B", "A", 8)
    graph.add_edge("A", "B", 3)
    graph.add_edge("B", "A", 5)

    assert graph.edges == (Edge("A", "B", 3),)


def test_removing_node_also_removes_incident_edges() -> None:
    graph = Graph([Node("A"), Node("B"), Node("C")])
    graph.add_edge("A", "B", 1)
    graph.add_edge("B", "C", 2)

    graph.remove_node("B")

    assert [node.name for node in graph.nodes] == ["A", "C"]
    assert graph.edges == ()


def test_empty_graph_and_single_node_are_supported() -> None:
    assert Graph().node_count == 0
    assert Graph([Node("solo")]).neighbors("solo") == ()


def test_blocked_edges_are_forbidden_and_penalties_affect_available_cost() -> None:
    graph = Graph([Node("A"), Node("B"), Node("C")])
    graph.add_edge("A", "B", 10, blocked=True)
    graph.add_edge("A", "C", 10, penalty_multiplier=2)

    assert graph.plannable_edges == (Edge("A", "C", 10, penalty_multiplier=2),)
