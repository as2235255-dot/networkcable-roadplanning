from core.generator import generate_random_graph
from analysis.metrics import euclidean_distance, full_mesh_cost, savings_report


def test_euclidean_distance() -> None:
    assert euclidean_distance(0, 0, 3, 4) == 5


def test_full_mesh_and_savings() -> None:
    graph = generate_random_graph(5, 0.5, ensure_connected=True, seed=3)
    mesh = full_mesh_cost(graph)
    absolute, percent = savings_report(graph, 100)

    assert mesh >= 100
    assert absolute == mesh - 100
    assert percent == 100 * (mesh - 100) / mesh
