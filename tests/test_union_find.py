import pytest

from core.union_find import UnionFind


def test_union_find_combines_sets_and_counts_components() -> None:
    sets = UnionFind(["A", "B", "C"])

    assert sets.union("A", "B") is True
    assert sets.union("B", "A") is False
    assert sets.find("A") == sets.find("B")
    assert sets.components == 2


def test_union_find_rejects_unknown_items() -> None:
    with pytest.raises(KeyError, match="Unknown item"):
        UnionFind(["A"]).find("B")
