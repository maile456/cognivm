from fractions import Fraction

import pytest

from memeval.clusters import DEFAULT, report, sign_flip
from memeval.locomo import verify


def test_exact_ties_and_two_sided():
    assert sign_flip([1, 1, 0]) == dict(extreme=4, permutations=8, p_two_sided=.5)
    assert sign_flip([Fraction(1, 3), Fraction(-1, 3)])["p_two_sided"] == 1
    assert sign_flip([0] * 10)["extreme"] == 1024
    with pytest.raises(ValueError):
        sign_flip([])


def test_unequal_clusters_and_exclusion():
    hit, miss = [1, 2, 3, 4, 0, 5], [1, 2, 3, 4, 5, 0]
    def question(sample, a, b):
        return dict(sample=sample, excluded=None, gold=[0, 1],
                    results={"Witness": {"rank": a}, "StemBM25": {"rank": b}})
    data = [question(0, hit, miss), question(1, miss, hit),
            question(1, hit, hit), question(1, miss, miss), dict(excluded="empty")]
    result = report(data)
    assert result["macro_pp"] == pytest.approx(100/3)
    assert result["micro_pp"] == 0
    assert result["loo_macro_pp"] == pytest.approx([-100/3, 100])
    assert result["loo_micro_pp"] == pytest.approx([-100/3, 100])
    assert result["by_dialogue"][1]["ties"] == 2
    with pytest.raises(ValueError):
        report(data[:1])


def test_saved_trace_by_dialogue():
    result = report(verify(DEFAULT))
    assert (result["dialogues"], result["n"]) == (10, 1527)
    assert sum(r["witness"] for r in result["by_dialogue"]) == 1195
    assert sum(r["stem"] for r in result["by_dialogue"]) == 1188
    assert result["macro_flip"]["permutations"] == 1024
