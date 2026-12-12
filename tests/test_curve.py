from dataclasses import replace
import random

import pytest

from cognivm.evidence import Example, Query, measure, pack
from cognivm.curve import compile_curve


def test_budget_breakpoints():
    rng = random.Random(921)
    for _ in range(60):
        m = rng.randrange(1, 7)
        q = Query(tuple(rng.randrange(1, 8) for _ in range(m)),
                  tuple(Example(rng.choice("abc"), rng.randrange(1, 9), rng.randrange(1 << m))
                        for _ in range(7)), 30)
        curve = compile_curve(q)
        assert curve.thresholds[0] == 0
        assert len(curve.thresholds) <= (m + 1) * (m + 2) // 2
        for b in range(31):
            sub = replace(q, budget=b)
            assert measure(sub, curve.at(b)) == measure(sub, pack(sub))
        with pytest.raises(ValueError):
            curve.at(31)
