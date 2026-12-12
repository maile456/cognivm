from cognivm.evidence import Example, Query, Selection, measure, pack


def test_counts_alone_lose_joint_failure_information():
    q = Query((1, 1), (Example("x", 1, 1), Example("x", 1, 2), Example("y", 1, 2)), 4)
    # Both options show each requested symbol exactly once.
    assert measure(q, Selection(3, 3)) == (0, 2, -4)
    assert measure(q, Selection(3, 5)) == (1, 2, -4)
    assert measure(q, pack(q)) == (1, 2, -4)


def test_domain_must_be_file_not_chunk():
    q = Query((1,), (Example("x", 1, 1), Example("x", 1, 1)), 3)
    assert measure(q, pack(q)) == (0, 1, -2)
    mislabeled = Query((1,), (Example("x", 1, 1), Example("y", 1, 1)), 3)
    assert measure(mislabeled, pack(mislabeled)) == (1, 1, -3)


def test_adaptive_two_file_counterexample():
    q = Query((1,), (Example("a", 1, 1), Example("b", 1, 1)), 3)
    s = pack(q)
    assert measure(q, s) == (1, 1, -3)
    assert measure(q, Selection(s.definitions, 0))[1] == 0
