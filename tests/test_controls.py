import random

import pytest

from cognivm.evidence import Example, Query, Selection, measure, pack
from research.controls import greedy, highs


@pytest.mark.parametrize("solve", [greedy, highs])
def test_edges_and_backup(solve):
    if solve is highs:
        pytest.importorskip("scipy", minversion="1.9")
    pair = Example("a", 2, 1)
    for q in (
        Query((), (), 4),
        Query((1,), (), 3),
        Query((1,), (pair,), 0),
        Query((1,), (pair,), 2),
        Query((1,), (Example("a", 1, 0),), 4),
    ):
        assert solve(q) == Selection()
    # Duplicate same-file tests don't improve survival.
    q = Query((1,), (pair, pair), 6)
    assert measure(q, solve(q)) == (0, 1, -3)
    # Partial backups cannot raise the minimum until both domains are covered.
    tests = (Example("a", 1, 1), Example("b", 1, 2),
             Example("c", 2, 1), Example("d", 2, 2))
    assert solve(Query((1, 1), tests, 8)) == Selection(3, 15)
    # Do not pay for a partial backup when the worst case remains unchanged.
    assert solve(Query((1, 1), tests, 6)) == Selection(3, 3)


def test_highs_matches_enumeration():
    pytest.importorskip("scipy", minversion="1.9")
    rng = random.Random(723)
    for _ in range(50):
        m, n = rng.randint(1, 4), rng.randint(1, 6)
        tests = tuple(Example(rng.choice("abc"), rng.randint(1, 9), rng.randrange(1 << m))
                      for _ in range(n))
        q = Query(tuple(rng.randint(1, 7) for _ in range(m)), tests, rng.randint(1, 39))
        best = (0, 0, 0)
        for d in range(1 << m):
            for t in range(1 << n):
                try:
                    best = max(best, measure(q, Selection(d, t)))
                except ValueError:
                    continue  # over budget
        assert measure(q, highs(q)) == measure(q, pack(q)) == best
        assert measure(q, greedy(q)) <= best
        assert greedy(q) == greedy(q)
