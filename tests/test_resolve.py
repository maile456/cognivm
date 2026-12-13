import pytest

from research.resolve import solve


def test_reject_bad_optimum():
    row = dict(goals=["Go"], sizes=[1], files=["a.go", "b.go", "c.go"],
               tests=[["TestB", 1, 1], ["TestC", 1, 1]], budget=3,
               results={name: {"score": [1, 1, -3]} for name in ("full", "Pair greedy", "HiGHS")},
               source="pkg", seed=1, block=1)
    assert solve([row])["full"] == 1
    row["results"]["HiGHS"]["score"] = [0, 1, -2]
    with pytest.raises(ValueError):
        solve([row])
