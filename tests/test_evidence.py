import random

import pytest

from cognivm.evidence import Example, Query, Selection, measure, pack


def test_edited_file_is_one_domain():
    q = Query((1, 1), (Example("x", 1, 1), Example("x", 1, 2), Example("y", 2, 3)), 6)
    assert measure(q, Selection(3, 3)) == (0, 2, -4)
    assert measure(q, pack(q)) == (2, 2, -6)
    assert measure(q, pack(q, variant="nominal")) == (0, 2, -4)
    assert measure(q, pack(q, variant="single")) == (0, 2, -4)


def test_empty_and_invalid():
    assert pack(Query((), (), 0)) == Selection()
    for cost, size, mask, budget in [(1, 0, 0, 4), (1, 1, 2, 2), (-1, 1, 0, 2), (1, 1, 0, -1)]:
        with pytest.raises(ValueError):
            Query((cost,), (Example("x", size, mask),), budget)
    q = Query((1,), (Example("y", 2, 1),), 2)
    assert pack(q) == Selection()
    for s in [Selection(1, 1), Selection(2), Selection(0, -1)]:
        with pytest.raises(ValueError):
            measure(q, s)
    with pytest.raises(ValueError):
        pack(q, variant="typo")


def test_random_against_exhaustive_search():
    rng = random.Random(451)
    for _ in range(140):
        m = rng.randrange(1, 6)
        defs = tuple(rng.randrange(1, 7) for _ in range(m))
        tests = tuple(Example(rng.choice("abc"), rng.randrange(1, 7), rng.randrange(1 << m))
                      for _ in range(rng.randrange(1, 7)))
        q = Query(defs, tests, rng.randrange(0, 36))
        best = (0, 0, 0)
        nominal = (0, 0)
        for t in range(1 << len(tests)):
            for d in range(1 << m):
                try:
                    score = measure(q, Selection(d, t))
                except ValueError:
                    continue
                best = max(best, score)
                nominal = max(nominal, score[1:])
        for mode in ("full", "enumerate", "named"):
            assert measure(q, pack(q, variant=mode)) == best
        assert measure(q, pack(q, variant="nominal"))[1:] == nominal
        assert measure(q, pack(q, variant="single")) <= best
