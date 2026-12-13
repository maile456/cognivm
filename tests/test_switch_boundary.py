from fractions import Fraction
import random

from cognivm.recall import rank
from cognivm.stability import certify_histograms, switch_boundary


def test_exact_boundaries_and_ties():
    # f0 rewards 1.5 at support 2, caps reward 1 or 2.
    assert switch_boundary([{1: 7}, {2: 4}], 1).fraction == Fraction(1, 2)
    assert switch_boundary([{1: 7}, {2: 4}], 1).attained
    assert not switch_boundary([{2: 4}, {1: 7}], 1).attained
    assert switch_boundary([{1: 8}, {2: 4}], 1).fraction == 1
    assert switch_boundary([{2: 4}, {1: 8}], 1) is None
    b = switch_boundary([{2: 2}, {1: 3}], 1)
    assert b.fraction == 0 and not b.attained
    assert switch_boundary([{}, {}, {}], 2) is None
    assert switch_boundary([{1: 1}], 5) is None


def test_every_grid_point_and_endpoints():
    rng = random.Random(811)
    for _ in range(100):
        rows = [{r: rng.randrange(10) for r in range(1, 5)} for _ in range(6)]
        cert = certify_histograms(rows, 3)
        boundary = switch_boundary(rows, 3)
        assert (boundary is None) == cert.stable
        if boundary is None:
            continue
        threshold = boundary.fraction
        points = {Fraction(i, 8) for i in range(9)} | {threshold}
        for a in points:
            changed = []
            for cap in range(1, 5):
                values = {r: (1-a)*2*(1-Fraction(1, 2**r)) + a*min(r, cap) for r in range(1, 5)}
                scores = [sum(values[r]*v for r, v in h.items()) for h in rows]
                if set(rank(scores)[:3]) != set(cert.ranking[:3]):
                    changed.append(cap)
            expected = a > threshold or (a == threshold and boundary.attained)
            assert bool(changed) == expected
            if expected:
                assert boundary.cap in changed
