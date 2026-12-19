"""Application entry point with GUI default and console CLRS demo."""

from __future__ import annotations

import sys

from core.graph import Graph, Node
from core.algorithms import AlgorithmResult
from core.kruskal import Kruskal
from core.prim import Prim


def build_clrs_graph() -> Graph:
    """Return the standard nine-vertex CLRS weighted graph (MST cost 37)."""
    graph = Graph(Node(name) for name in "abcdefghi")
    edges = (
        ("a", "b", 4),
        ("a", "h", 8),
        ("b", "c", 8),
        ("b", "h", 11),
        ("c", "d", 7),
        ("c", "f", 4),
        ("c", "i", 2),
        ("d", "e", 9),
        ("d", "f", 14),
        ("e", "f", 10),
        ("f", "g", 2),
        ("g", "h", 1),
        ("g", "i", 6),
        ("h", "i", 7),
    )
    for source, target, weight in edges:
        graph.add_edge(source, target, weight)
    return graph


def print_result(name: str, result: AlgorithmResult) -> None:
    """Print an algorithm result in a readable, beginner-friendly format."""
    print(f"\n{name}")
    print("-" * len(name))
    for edge in result.mst_edges:
        print(f"{edge.source} -- {edge.target}: {edge.effective_weight:g}")
    print(f"Total cost: {result.total_cost:g}")
    print(f"Components: {result.component_count}")
    print(f"Runtime: {result.stats.runtime_seconds:.6f} seconds")
    if result.is_disconnected:
        print("Warning: graph is disconnected; this is a minimum spanning forest.")


def main() -> None:
    """Start the console demo or the Tkinter application."""
    if "--console" in sys.argv:
        graph = build_clrs_graph()
        print("Network Cable / Road Planner — console demo")
        print(f"Graph: {graph.node_count} nodes, {graph.edge_count} edges")
        print_result("Kruskal", Kruskal().run(graph))
        print_result("Prim (start: a)", Prim().run(graph, start="a"))
        return

    try:
        from ui.main_window import MainWindow

        app = MainWindow()
        app.mainloop()
    except (ImportError, RuntimeError) as error:
        print(f"Unable to start the Tkinter application: {error}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
