"""Disjoint-set data structure with path compression and union by rank."""

from __future__ import annotations

from typing import Hashable, Iterable, TypeVar

T = TypeVar("T", bound=Hashable)


class UnionFind:
    """Track disjoint sets in near-constant amortized time per operation."""

    def __init__(self, items: Iterable[T]) -> None:
        self._parent: dict[T, T] = {item: item for item in items}
        self._rank: dict[T, int] = {item: 0 for item in self._parent}
        self._components = len(self._parent)

    @property
    def components(self) -> int:
        """Number of disjoint sets currently tracked."""
        return self._components

    def find(self, item: T) -> T:
        """Return the representative of an item, compressing its path."""
        if item not in self._parent:
            raise KeyError(f"Unknown item in UnionFind: {item!r}.")
        if self._parent[item] != item:
            self._parent[item] = self.find(self._parent[item])
        return self._parent[item]

    def union(self, first: T, second: T) -> bool:
        """Join two sets; return False when they were already connected."""
        root_first = self.find(first)
        root_second = self.find(second)
        if root_first == root_second:
            return False

        if self._rank[root_first] < self._rank[root_second]:
            root_first, root_second = root_second, root_first
        self._parent[root_second] = root_first
        if self._rank[root_first] == self._rank[root_second]:
            self._rank[root_first] += 1
        self._components -= 1
        return True
