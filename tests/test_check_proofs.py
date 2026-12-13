from pathlib import Path

import pytest

from memeval.check_proofs import check_failure, validate_certificate, verify


def test_frozen_proofs():
    result = verify(Path(__file__).resolve().parents[1] / "memeval/results")
    assert result["LongMemEval"] == dict(success=396, capacity=3, dominated=64, recoverable=7)
    assert result["LoCoMo"] == dict(success=1195, capacity=12, dominated=286,
                                    recoverable=30, joint=4)
    assert result["held"] == dict(success=315, capacity=3, dominated=56, recoverable=5)


def test_capacity_and_recoverability():
    caps = [[10, 10], [9, 18]]
    check_failure({"cause": "capacity"}, caps, [0, 1], k=1)
    with pytest.raises(ValueError, match="capacity"):
        check_failure({"cause": "capacity"}, caps, [0], k=1)
    proof = {"cause": "recoverable", "cap": 2}
    check_failure(proof, caps, [1], k=1)
    for c in (0, 1, 3):
        with pytest.raises(ValueError, match="cap"):
            check_failure(dict(proof, cap=c), caps, [1], k=1)


def test_forced_distractors_are_distinct_and_win_ties():
    caps = [[9, 11], [9, 10], [10, 10], [9, 10]]
    proof = dict(cause="dominated", gold=1, ahead=[2, 3])
    check_failure(proof, caps, [1], k=2)
    for ahead in ([2], [2, 2], [1, 2], [0, 2]):
        with pytest.raises(ValueError):
            check_failure(dict(proof, ahead=ahead), caps, [1], k=2)


def test_joint_positive_weights_and_strictness():
    # A midpoint equality certifies impossibility when one distractor is
    # newer than gold. If both are older, the gold item wins the triple tie.
    a, b, g = [12, 14], [8, 16], [10, 15]
    proof = dict(cause="joint", fixed=[], pairs=[[0, 1], [2, 1]], ratio=[1, 2])
    check_failure(proof, [a, g, b], [1], k=1)
    for ratio in ([1, 3], [2, 3], [0, 1], [1, 1], [1, 0], [-1, -2], [1.0, 2]):
        with pytest.raises(ValueError):
            check_failure(dict(proof, ratio=ratio), [a, g, b], [1], k=1)
    older = dict(proof, pairs=[[0, 2], [1, 2]])
    with pytest.raises(ValueError, match="separation"):
        check_failure(older, [a, b, g], [2], k=1)
    check_failure(older, [a, [9, 17], g], [2], k=1)
    with pytest.raises(ValueError, match="additional"):
        check_failure(proof, [a, g, b], [1], k=2)


def test_extra_pair_cannot_reuse_fixed_distractor():
    caps = [[10, 15], [12, 14], [8, 16], [13, 17]]
    proof = dict(cause="joint", fixed=[[3, 0]], pairs=[[1, 0], [2, 0]], ratio=[1, 2])
    check_failure(proof, caps, [0], k=2)
    with pytest.raises(ValueError, match="additional"):
        check_failure(dict(proof, pairs=[[1, 0], [3, 0]]), caps, [0], k=2)


def test_mass_and_top_corruption():
    cert = dict(masses={"0": {"1": 5}, "1": {"2": 3}}, stable=False, empty=False,
                top=[0], success=True, float_change=False, positive_k=True,
                cap=2, alternative=[1])
    assert validate_certificate(cert, [0, 1], [0], k=1) == [[5, 5], [3, 6]]
    for change in (dict(masses={"0": {"1": 0}}), dict(stable=True),
                   dict(top=[1]), dict(cap=1), dict(alternative=[0]), dict(success=False)):
        with pytest.raises(ValueError):
            validate_certificate(dict(cert, **change), [0, 1], [0], k=1)
