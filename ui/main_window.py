"""Main Tkinter application window."""

from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import sqlite3

from analysis.benchmark import benchmark_node_counts
from analysis.metrics import (
    calculate_domain_cost,
    euclidean_distance,
    savings_report,
)
from core.generator import generate_random_graph
from core.graph import Graph, Node
from core.kruskal import Kruskal
from core.prim import Prim
from data.storage import (
    RunHistory,
    load_csv,
    load_json,
    save_csv,
    save_json,
)
from ui.animation import AnimationController
from ui.canvas import GraphCanvas
from ui.controls import ControlPanel


class MainWindow(tk.Tk):
    """Desktop presentation, controller, and action coordinator."""

    def __init__(self) -> None:
        super().__init__()
        self.title("Network Cable / Road Planner")
        self.geometry("1180x760")

        self.graph = Graph()
        self.result = None
        self.animation = AnimationController()
        self.selected_nodes: list[str] = []
        self.history = RunHistory()
        self.playing = False

        left = ttk.Frame(self)
        left.pack(side="left", fill="both", expand=True)
        right = ttk.Frame(self, width=360)
        right.pack(side="right", fill="y")

        self.canvas = GraphCanvas(left, on_click=self.on_canvas_click)
        self.canvas.pack(fill="both", expand=True)

        toolbar = ttk.Frame(left)
        toolbar.pack(fill="x")
        for label, command in (
            ("Add Node", self.add_node),
            ("Add Edge", self.add_edge),
            ("Delete Node", self.delete_node),
            ("Clear Selection", self.clear_selection),
            ("Run Kruskal", self.run_kruskal),
            ("Run Prim", self.run_prim),
            ("Compare", self.compare),
        ):
            ttk.Button(toolbar, text=label, command=command).pack(
                side="left", padx=2, pady=3
            )

        self.controls = ControlPanel(right)
        self.controls.pack(fill="x", padx=5, pady=5)

        action_frame = ttk.LabelFrame(right, text="File / Tools", padding=6)
        action_frame.pack(fill="x", padx=5, pady=5)
        for label, command in (
            ("Save JSON", self.save_json),
            ("Load JSON", self.load_json),
            ("Save CSV", self.save_csv),
            ("Load CSV", self.load_csv),
            ("Random Graph", self.random_graph),
            ("Export PNG", self.export_png),
            ("Export PDF", self.export_pdf),
            ("Benchmark", self.run_benchmark),
        ):
            ttk.Button(action_frame, text=label, command=command).pack(
                side="left", padx=2, pady=2
            )

        animation_frame = ttk.LabelFrame(right, text="Animation", padding=6)
        animation_frame.pack(fill="x", padx=5, pady=5)
        for label, command in (
            ("Previous", self.animation_previous),
            ("Next", self.animation_next),
            ("Play", self.animation_play),
            ("Pause", self.animation_pause),
        ):
            ttk.Button(animation_frame, text=label, command=command).pack(
                side="left", padx=2
            )
        ttk.Label(animation_frame, text="Speed").pack(side="left", padx=(8, 2))
        self.speed = tk.DoubleVar(value=500)
        ttk.Scale(
            animation_frame,
            from_=100,
            to=1500,
            variable=self.speed,
            orient="horizontal",
        ).pack(side="left", fill="x", expand=True)

        ttk.Label(right, text="Selected-edge table").pack(anchor="w", padx=5)
        columns = ("edge", "weight")
        self.table = ttk.Treeview(right, columns=columns, show="headings", height=8)
        self.table.heading("edge", text="Edge")
        self.table.heading("weight", text="Cost")
        self.table.column("edge", width=190)
        self.table.column("weight", width=100)
        self.table.pack(fill="x", padx=5)

        ttk.Label(right, text="Result / step log").pack(anchor="w", padx=5)
        self.log = tk.Text(right, height=18, width=44, wrap="word")
        self.log.pack(fill="both", expand=True, padx=5, pady=(0, 5))

        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.redraw()

    def _error(self, message: str) -> None:
        messagebox.showerror("Cannot complete action", message)

    def on_canvas_click(self, x: float, y: float) -> None:
        name = self.controls.node_name.get().strip()
        if not name:
            self._error("Enter a node name before clicking the canvas.")
            return
        if name not in [node.name for node in self.graph.nodes]:
            try:
                self.graph.add_node(Node(name, x, y))
            except ValueError as error:
                self._error(str(error))
                return
        self.redraw()

    def add_node(self) -> None:
        name = self.controls.node_name.get().strip()
        if not name:
            self._error("Node name cannot be empty.")
            return
        if any(node.name == name for node in self.graph.nodes):
            self._error(f"Node {name!r} already exists.")
            return
        offset = len(self.graph.nodes) * 12
        try:
            self.graph.add_node(Node(name, 50 + offset, 50 + offset))
        except ValueError as error:
            self._error(str(error))
            return
        self.redraw()

    def delete_node(self) -> None:
        name = self.controls.node_name.get().strip()
        try:
            self.graph.remove_node(name)
        except KeyError as error:
            self._error(str(error))
            return
        self.selected_nodes = []
        self.redraw()

    def clear_selection(self) -> None:
        self.selected_nodes = []
        self.redraw()

    def add_edge(self) -> None:
        name = self.controls.node_name.get().strip()
        if not self.selected_nodes:
            self.selected_nodes = [name]
            self.redraw()
            return
        if name not in [node.name for node in self.graph.nodes]:
            self._error("Select or add the first and second endpoint nodes.")
            return
        if name not in self.selected_nodes:
            self.selected_nodes.append(name)
        if len(self.selected_nodes) < 2:
            self.redraw()
            return

        first, second = self.selected_nodes[-2:]
        if first == second:
            self._error("Self-loops are not allowed.")
            return
        try:
            if self.controls.auto_distance.get():
                left = self.graph.get_node(first)
                right = self.graph.get_node(second)
                weight = euclidean_distance(left.x, left.y, right.x, right.y)
            else:
                weight = float(self.controls.edge_weight.get())
            self.graph.add_edge(first, second, weight)
        except (ValueError, KeyError) as error:
            self._error(str(error))
            return
        self.selected_nodes = []
        self.redraw()

    def redraw(self) -> None:
        mst_edges = getattr(self.result, "mst_edges", ()) if self.result else ()
        self.canvas.draw(self.graph, mst_edges, tuple(self.selected_nodes))

    def run_kruskal(self) -> None:
        try:
            self.result = Kruskal().run(self.graph)
        except (KeyError, ValueError) as error:
            self._error(str(error))
            return
        self.finish_result("Kruskal")

    def run_prim(self) -> None:
        start = self.controls.start_node.get().strip() or None
        try:
            self.result = Prim().run(self.graph, start)
        except (KeyError, ValueError) as error:
            self._error(str(error))
            return
        self.finish_result("Prim")

    def finish_result(self, algorithm: str) -> None:
        if not self.result:
            return
        result = self.result
        for item in self.table.get_children():
            self.table.delete(item)
        for edge in result.mst_edges:
            self.table.insert(
                "", "end", values=(f"{edge.source} -- {edge.target}", f"{edge.effective_weight:g}")
            )
        lines = [
            f"{algorithm} result",
            f"Total cost: {result.total_cost:g}",
            f"Components: {result.component_count}",
            f"Runtime: {result.stats.runtime_seconds:.6f} s",
        ]
        try:
            domain = self.controls.domain.get()
            cost_per_unit = float(self.controls.cost_per_unit.get())
            fixed_cost = float(self.controls.fixed_cost.get())
            domain_cost = calculate_domain_cost(
                result.total_cost,
                "cable" if domain == "Cable Planning" else "road",
                cost_per_unit,
                fixed_cost,
            )
            lines.append(
                f"{domain}: {domain_cost.total:g} Rs "
                f"({domain_cost.distance:g} {domain_cost.unit})"
            )
            absolute, percent = savings_report(self.graph, result.total_cost)
            lines.append(
                f"Full-mesh savings: {absolute:g} ({percent:.1f}%)"
            )
        except ValueError as error:
            lines.append(f"Cost settings warning: {error}")
        if result.is_disconnected:
            lines.append("Warning: disconnected graph; this is a minimum spanning forest.")
        lines.append("")
        lines.extend(
            f"{step.action.upper()}: {step.edge.source}--{step.edge.target} "
            f"({step.edge.effective_weight:g}) - {step.reason}"
            for step in result.steps
        )
        self.log.delete("1.0", "end")
        self.log.insert("1.0", "\n".join(lines))
        self.animation.reset(result.steps)
        try:
            self.history.add_run(
                algorithm,
                self.graph.node_count,
                self.graph.edge_count,
                self.controls.start_node.get().strip() or None,
                result.total_cost,
                result.stats.runtime_seconds,
                result.stats.comparisons,
                result.stats.heap_operations,
                result.stats.union_operations,
                result.component_count,
            )
        except sqlite3.Error as error:
            self.log.insert("end", f"\nWarning: run history could not be saved: {error}")
        self.redraw()

    def compare(self) -> None:
        try:
            kruskal = Kruskal().run(self.graph)
            prim = Prim().run(
                self.graph,
                self.controls.start_node.get().strip() or None,
            )
        except (KeyError, ValueError) as error:
            self._error(str(error))
            return
        self.log.delete("1.0", "end")
        self.log.insert(
            "1.0",
            "\n".join(
                (
                    "Side-by-side comparison",
                    f"Kruskal  cost={kruskal.total_cost:g} edges={len(kruskal.mst_edges)} "
                    f"time={kruskal.stats.runtime_seconds:.6f}s unions={kruskal.stats.union_operations}",
                    f"Prim     cost={prim.total_cost:g} edges={len(prim.mst_edges)} "
                    f"time={prim.stats.runtime_seconds:.6f}s heap={prim.stats.heap_operations}",
                    f"Cost agreement: {'yes' if abs(kruskal.total_cost - prim.total_cost) < 1e-9 else 'no'}",
                )
            ),
        )

    def animation_next(self) -> None:
        step = self.animation.next()
        if step:
            self.log.insert("end", f"\nNext: {step.action} {step.edge.source}--{step.edge.target}")

    def animation_previous(self) -> None:
        step = self.animation.previous()
        if step:
            self.log.insert("end", f"\nPrevious: {step.action} {step.edge.source}--{step.edge.target}")

    def animation_play(self) -> None:
        self.playing = True
        self._play_step()

    def _play_step(self) -> None:
        if not self.playing:
            return
        step = self.animation.next()
        if step is None:
            self.playing = False
            return
        self.log.insert(
            "end",
            f"\nPlaying: {step.action} {step.edge.source}--{step.edge.target}",
        )
        self.log.see("end")
        delay = int(self.speed.get())
        self.after(delay, self._play_step)

    def animation_pause(self) -> None:
        self.playing = False

    def save_json(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if path:
            try:
                save_json(self.graph, path)
            except Exception as error:
                self._error(str(error))

    def load_json(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("JSON", "*.json")])
        if path:
            try:
                self.graph = load_json(path)
                self.result = None
                self.redraw()
            except (OSError, ValueError) as error:
                self._error(str(error))

    def save_csv(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".csv", filetypes=[("CSV", "*.csv")])
        if path:
            try:
                save_csv(self.graph, path)
            except Exception as error:
                self._error(str(error))

    def load_csv(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("CSV", "*.csv")])
        if path:
            try:
                self.graph = load_csv(path)
                self.result = None
                self.redraw()
            except (OSError, ValueError) as error:
                self._error(str(error))

    def random_graph(self) -> None:
        if not messagebox.askyesno("Random graph", "Replace the current graph with 12 random nodes?"):
            return
        self.graph = generate_random_graph(12, 0.28, (1, 100), True, seed=42)
        self.result = None
        self.redraw()

    def export_png(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".png", filetypes=[("PNG", "*.png")])
        if path:
            self.canvas.figure.savefig(path, dpi=150, bbox_inches="tight")

    def export_pdf(self) -> None:
        path = filedialog.asksaveasfilename(defaultextension=".pdf", filetypes=[("PDF", "*.pdf")])
        if path:
            self.canvas.figure.savefig(path, bbox_inches="tight")

    def run_benchmark(self) -> None:
        rows = benchmark_node_counts([10, 25, 50], repeats=2)
        text = "\n".join(
            f"{row.node_count:>4} nodes | Prim {row.prim_seconds:.6f}s "
            f"| Kruskal {row.kruskal_seconds:.6f}s"
            for row in rows
        )
        self.log.delete("1.0", "end")
        self.log.insert("1.0", "Benchmark results\n" + text)
        try:
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
            from matplotlib.figure import Figure

            window = tk.Toplevel(self)
            window.title("Algorithm Runtime Benchmark")
            figure = Figure(figsize=(6, 4), dpi=100)
            axes = figure.subplots()
            sizes = [row.node_count for row in rows]
            axes.plot(sizes, [row.prim_seconds for row in rows], marker="o", label="Prim")
            axes.plot(
                sizes,
                [row.kruskal_seconds for row in rows],
                marker="s",
                label="Kruskal",
            )
            axes.set_xlabel("Nodes")
            axes.set_ylabel("Runtime (seconds)")
            axes.set_title("Runtime vs. number of nodes")
            axes.legend()
            axes.grid(True, alpha=0.3)
            FigureCanvasTkAgg(figure, master=window).get_tk_widget().pack(
                fill="both",
                expand=True,
            )
        except (ImportError, RuntimeError) as error:
            self._error(f"The benchmark chart could not be drawn: {error}")
