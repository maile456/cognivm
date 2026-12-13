import itertools
import math
import random
import pytest
from cognivm.recall import RecallIndex, union_mass


def test_against_powerset():
    rng = random.Random(811)
    for _ in range(350):
        bits = {i: rng.randrange(64) for i in range(7)}
        odds = {i: rng.uniform(.05, 8) for i in bits}
        brute = 0
        for r in range(1, len(bits)+1):
            for cues in itertools.combinations(bits, r):
                support = 63
                for cue in cues:
                    support &= bits[cue]
                if support:
                    brute += math.prod(odds[t] for t in cues)
        assert union_mass(bits, odds) == pytest.approx(brute)


def test_repetition_and_complementarity():
    q = "summer plane tickets"
    data = [["summer plane", "plane tickets"], ["summer plane"], ["plane", "summer"]]
    index = RecallIndex(data)
    assert index.scores(q)[0] > index.scores(q)[1] > index.scores(q)[2]
    assert index.scores(q, "pooled")[1] == index.scores(q, "pooled")[2]
    data[2] *= 4
    assert index.scores(q) == RecallIndex(data).scores(q)
    assert index.scores(q, "sum") != RecallIndex(data).scores(q, "sum")
    assert index.retrieve("unseen", 2) == [2, 1]
    assert RecallIndex([]).retrieve(q) == []
