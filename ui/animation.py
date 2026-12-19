"""Stateful animation controller for algorithm step logs."""

from __future__ import annotations

from core.algorithms import AlgorithmStep


class AnimationController:
    """Maintain the current step and expose previous/next/play operations."""

    def __init__(self, steps: tuple[AlgorithmStep, ...] = ()) -> None:
        self.steps = steps
        self.index = -1

    @property
    def current(self) -> AlgorithmStep | None:
        if 0 <= self.index < len(self.steps):
            return self.steps[self.index]
        return None

    def reset(self, steps: tuple[AlgorithmStep, ...]) -> None:
        self.steps = steps
        self.index = -1

    def next(self) -> AlgorithmStep | None:
        if self.index + 1 < len(self.steps):
            self.index += 1
        return self.current

    def previous(self) -> AlgorithmStep | None:
        if self.index >= 0:
            self.index -= 1
        return self.current
