from itertools import product
import random

from cognivm.recall import rank
from memeval.ceilings import examine


def test_capacity_ties_and_non_gold_counts():
    rows = [{} for _ in range(6)]
    assert examine(rows, [0,1,2], 2)["cause"] == "capacity"
    assert examine(rows, [1,3,4,5], 5)["cause"] == "recoverable"
    assert examine(rows, [0,1,2,3], 5)["ahead"] == [4,5]
    assert examine([{1: 1}, {1: 2}, {2: 2}], [1,2], 2)["cause"] == "recoverable"


def test_claims_against_small_concave_grid():
    rng = random.Random(811)
    for _ in range(125):
        rows = [{1: rng.randrange(4), 2: rng.randrange(4), 3: rng.randrange(4)} for i in range(6)]
        gold = rng.sample(range(6), 2)
        check = examine(rows, gold, 3)
        for a,b in product(range(4), repeat=2):
            if a < b:
                continue
            values = [0, 3, 3+a, 3+a+b]
            scores = [sum(values[r]*m for r,m in h.items()) for h in rows]
            top = rank(scores)[:3]
            if check["cause"] == "dominated":
                assert not set(gold) <= set(top)
            elif check["cause"] == "recoverable":
                cap = check["cap"]
                if all(x == 3*min(i,cap) for i,x in enumerate(values)):
                    assert set(gold) <= set(top)
