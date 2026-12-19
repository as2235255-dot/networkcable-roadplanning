import pytest
import networkx as nx

from core.generator import generate_random_graph
from core.graph import Graph, Node
from core.prim import Prim
from main import build_clrs_graph
from core.kruskal import Kruskal


def test_prim_clrs_cost_and_requested_start_node() -> None:
    result = Prim().run(build_clrs_graph(), start="e")

    assert result.total_cost == 37
    assert len(result.mst_edges) == 8
    assert result.component_count == 1


def test_prim_returns_a_forest_for_disconnected_graph() -> None:
    graph = Graph([Node("A"), Node("B"), Node("C")])
    graph.add_edge("A", "B", 2)

    result = Prim().run(graph)

    assert result.total_cost == 2
    assert result.component_count == 2
    assert result.is_disconnected


def test_prim_rejects_an_unknown_start_node() -> None:
    with pytest.raises(ValueError, match="Unknown start node"):
        Prim().run(Graph([Node("A")]), start="missing")


def test_prim_handles_empty_and_single_node_graphs() -> None:
    assert Prim().run(Graph()).component_count == 0
    singleton = Prim().run(Graph([Node("A")]))
    assert singleton.total_cost == 0
    assert singleton.component_count == 1


def test_algorithms_agree_on_many_seeded_connected_graphs() -> None:
    for seed in range(100):
        graph = generate_random_graph(
            node_count=12,
            density=0.25,
            weight_range=(1, 50),
            ensure_connected=True,
            seed=seed,
        )
        prim_cost = Prim().run(graph, start="N1").total_cost
        kruskal_cost = Kruskal().run(graph).total_cost
        reference = nx.Graph()
        reference.add_nodes_from(node.name for node in graph.nodes)
        reference.add_weighted_edges_from(
            (edge.source, edge.target, edge.weight) for edge in graph.edges
        )
        networkx_cost = sum(
            data["weight"]
            for _, _, data in nx.minimum_spanning_tree(reference).edges(data=True)
        )

        assert prim_cost == pytest.approx(kruskal_cost)
        assert prim_cost == pytest.approx(networkx_cost)
