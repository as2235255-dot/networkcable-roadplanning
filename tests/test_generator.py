import pytest

from core.generator import generate_random_graph
from core.prim import Prim


def test_seeded_generation_is_reproducible_and_connected_on_request() -> None:
    first = generate_random_graph(10, 0.2, ensure_connected=True, seed=7)
    second = generate_random_graph(10, 0.2, ensure_connected=True, seed=7)

    assert first.nodes == second.nodes
    assert first.edges == second.edges
    assert Prim().run(first).component_count == 1


@pytest.mark.parametrize(
    ("node_count", "density", "weight_range"),
    [
        (-1, 0.5, (1, 2)),
        (3, 1.1, (1, 2)),
        (3, 0.5, (0, 2)),
        (3, 0.5, (3, 2)),
    ],
)
def test_generator_validates_input(
    node_count: int, density: float, weight_range: tuple[float, float]
) -> None:
    with pytest.raises(ValueError):
        generate_random_graph(node_count, density, weight_range)
