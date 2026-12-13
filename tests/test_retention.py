from itertools import product
import pytest
from cognivm.recall import RecallIndex, union_mass


def test_exact_witness_retention():
    post = {"a": 0b011, "b": 0b110, "c": 0b101}
    odds = dict(a=1, b=2, c=4)
    for p in (.1, .5, 1.):
        exact = 0
        for active in product((0, 1), repeat=3):
            mask = sum(x << i for i, x in enumerate(active))
            kept = {k: v & mask for k, v in post.items()}
            exact += p**sum(active) * (1-p)**(3-sum(active)) * union_mass(kept, odds)
        assert union_mass(post, odds, p) == pytest.approx(exact)


def test_echo_stable_after_distinct():
    idx = RecallIndex([["bike", "bike"], ["bike"]], distinct=True)
    x, y = idx.scores("bike", retention=.1)
    assert x == y
