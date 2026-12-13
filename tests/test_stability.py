from itertools import combinations, product
from math import prod
import random

from cognivm.recall import rank
from cognivm.stability import histogram, certify_histograms, CertifiedMemory


def test_integer_histogram():
    rng = random.Random(315)
    for _ in range(90):
        post = {i: rng.randrange(16) for i in range(6)}
        weights = {i: (1 + rng.randrange(8), 1 + rng.randrange(8)) for i in post}
        slow = {}
        for size in range(1, 7):
            for cues in combinations(post, size):
                bits = 15
                for t in cues:
                    bits &= post[t]
                if bits:
                    count = bits.bit_count()
                    mass = prod(w[0] if t in cues else w[1] for t, w in weights.items())
                    slow[count] = slow.get(count, 0) + mass
        assert slow == histogram(post, weights)


def test_diminishing_returns():
    rng = random.Random(24)
    for _ in range(80):
        rows = [{i: rng.randrange(30) for i in range(1,5)} for _ in range(6)]
        cert = certify_histograms(rows, 3)
        unanimous = True
        for diffs in product(range(4), repeat=4):
            if not diffs[0] or sorted(diffs, reverse=True) != list(diffs):
                continue
            scores = [sum(sum(diffs[:i])*n for i,n in h.items()) for h in rows]
            unanimous &= set(rank(scores)[:3]) == set(cert.ranking[:3])
        assert unanimous == cert.stable


def test_exact_and_empty():
    m = CertifiedMemory([["blue lake"], ["blue", "lake"], ["park"]])
    assert m.certify("blue lake", 1).ranking == m.retrieve("blue lake", 3)
    assert m.certify("unseen").empty
    cert = certify_histograms([{1:4}, {4:2}], 1)
    assert not cert.stable and cert.alternative != cert.ranking[:1]
