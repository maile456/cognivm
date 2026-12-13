from memeval.certificates import contested


def test_competition_requires_sixth_candidate_and_repeated_support():
    sample = {"masses": {str(i): {"1": 10} for i in range(5)}}
    sample["masses"]["4"] = {"3": 10}
    assert not contested(sample)
    sample["masses"]["5"] = {"1": 9}
    assert contested(sample)
    sample["masses"]["4"] = {"1": 10}
    assert not contested(sample)
