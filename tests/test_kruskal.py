from core.graph import Graph, Node
from core.kruskal import Kruskal
from main import build_clrs_graph


def test_clrs_graph_has_expected_minimum_cost() -> None:
    result = Kruskal().run(build_clrs_graph())

    assert result.total_cost == 37
    assert len(result.mst_edges) == 8
    assert result.component_count == 1
    assert result.steps[0].action == "consider"
    assert result.steps[1].action in {"accept", "reject"}


def test_disconnected_graph_returns_a_minimum_spanning_forest() -> None:
    graph = Graph([Node("A"), Node("B"), Node("C"), Node("D")])
    graph.add_edge("A", "B", 2)
    graph.add_edge("C", "D", 3)

    result = Kruskal().run(graph)

    assert result.total_cost == 5
    assert len(result.mst_edges) == 2
    assert result.component_count == 2
    assert result.is_disconnected


def test_singleton_and_empty_graphs_need_no_edges() -> None:
    assert Kruskal().run(Graph()).total_cost == 0
    singleton = Kruskal().run(Graph([Node("A")]))
    assert singleton.mst_edges == ()
    assert singleton.component_count == 1
