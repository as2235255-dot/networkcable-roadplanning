"""Reusable Tkinter controls for graph editing and algorithm execution."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable


class ControlPanel(ttk.LabelFrame):
    """Contains beginner-friendly node, edge, run, and domain controls."""

    def __init__(self, parent: tk.Misc) -> None:
        super().__init__(parent, text="Controls", padding=8)

        ttk.Label(self, text="Node name").grid(row=0, column=0, sticky="w")
        self.node_name = tk.StringVar(value="A")
        ttk.Entry(self, textvariable=self.node_name, width=10).grid(
            row=0, column=1, padx=4
        )

        ttk.Label(self, text="Edge weight").grid(row=1, column=0, sticky="w")
        self.edge_weight = tk.StringVar(value="")
        ttk.Entry(self, textvariable=self.edge_weight, width=10).grid(
            row=1, column=1, padx=4
        )
        self.auto_distance = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            self,
            text="Use Euclidean distance",
            variable=self.auto_distance,
        ).grid(row=1, column=2, columnspan=2, sticky="w")

        ttk.Label(self, text="Start node").grid(row=2, column=0, sticky="w")
        self.start_node = tk.StringVar()
        ttk.Entry(self, textvariable=self.start_node, width=10).grid(
            row=2, column=1, padx=4
        )

        ttk.Label(self, text="Domain").grid(row=3, column=0, sticky="w")
        self.domain = tk.StringVar(value="Cable Planning")
        ttk.Combobox(
            self,
            textvariable=self.domain,
            values=("Cable Planning", "Road Planning"),
            state="readonly",
            width=18,
        ).grid(row=3, column=1, columnspan=2, sticky="w")

        ttk.Label(self, text="Cost per unit").grid(row=4, column=0, sticky="w")
        self.cost_per_unit = tk.StringVar(value="100")
        ttk.Entry(self, textvariable=self.cost_per_unit, width=10).grid(
            row=4, column=1, padx=4
        )
        ttk.Label(self, text="Fixed cost").grid(row=4, column=2, sticky="w")
        self.fixed_cost = tk.StringVar(value="500")
        ttk.Entry(self, textvariable=self.fixed_cost, width=10).grid(
            row=4, column=3, padx=4
        )
