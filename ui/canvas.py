"""Matplotlib graph canvas embedded in Tkinter."""

from __future__ import annotations

import tkinter as tk
from typing import Callable

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from core.graph import Graph


class GraphCanvas(tk.Frame):
    """Draw nodes and edges and report canvas click coordinates."""

    def __init__(
        self,
        parent: tk.Misc,
        on_click: Callable[[float, float], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.on_click = on_click
        self.figure = Figure(figsize=(7, 5), dpi=100)
        self.axes = self.figure.subplots()
        self.axes.set_facecolor("#fafafa")
        self.canvas = FigureCanvasTkAgg(self.figure, master=self)
        self.canvas.get_tk_widget().pack(fill="both", expand=True)
        self.canvas.mpl_connect("button_press_event", self._clicked)

    def _clicked(self, event: object) -> None:
        if getattr(event, "inaxes", None) is not self.axes:
            return
        x = getattr(event, "xdata", None)
        y = getattr(event, "ydata", None)
        if x is not None and y is not None and self.on_click is not None:
            self.on_click(float(x), float(y))

    def draw(
        self,
        graph: Graph,
        mst_edges: tuple[object, ...] = (),
        selected_nodes: tuple[str, ...] = (),
    ) -> None:
        """Redraw the complete graph and highlight accepted MST edges."""
        self.axes.clear()
        mst_keys = {
            tuple(sorted((edge.source, edge.target)))
            for edge in mst_edges
        }
        selected = set(selected_nodes)

        for edge in graph.edges:
            source = graph.get_node(edge.source)
            target = graph.get_node(edge.target)
            key = tuple(sorted((edge.source, edge.target)))
            if edge.blocked:
                color, width, style = "#777777", 1.5, ":"
                label = "forbidden"
            elif key in mst_keys:
                color, width, style = "#1976d2", 3.5, "-"
                label = f"{edge.effective_weight:g}"
            else:
                color, width, style = "#9e9e9e", 1.2, "-"
                label = f"{edge.effective_weight:g}"
            self.axes.plot(
                [source.x, target.x],
                [source.y, target.y],
                color=color,
                linewidth=width,
                linestyle=style,
            )
            middle_x = (source.x + target.x) / 2
            middle_y = (source.y + target.y) / 2
            self.axes.annotate(label, (middle_x, middle_y), fontsize=8)

        if graph.nodes:
            xs = [node.x for node in graph.nodes]
            ys = [node.y for node in graph.nodes]
            for node in graph.nodes:
                color = "#ffb300" if node.name in selected else "#263238"
                self.axes.scatter([node.x], [node.y], s=280, c=color, zorder=3)
                self.axes.annotate(
                    node.name,
                    (node.x, node.y),
                    ha="center",
                    va="center",
                    color="white",
                    fontsize=9,
                    weight="bold",
                )
            margin = max(5, (max(xs) - min(xs)) * 0.12)
            self.axes.set_xlim(min(xs) - margin, max(xs) + margin)
            self.axes.set_ylim(min(ys) - margin, max(ys) + margin)
        self.axes.set_xticks([])
        self.axes.set_yticks([])
        self.axes.set_aspect("equal")
        self.figure.tight_layout()
        self.canvas.draw_idle()
