import pytest
from memeval.case import explain


def test_examples():
    failure = explain("dd2973ad")
    assert failure["failure"]["ahead"] == [2,10,13,14]
    assert all(not row["hit"] for row in failure["caps"])
    repaired = explain("3ba21379")
    assert repaired["caps"][2]["top"] == [6,17,8,7,24]
    assert [r["hit"] for r in repaired["caps"]] == [False,False,True,True,True]
    example = explain("77eafa52")
    assert not example["stable"] and all(row["hit"] for row in example["caps"])
    assert explain("3-70","LoCoMo")["failure"]["cause"] == "joint"


def test_missing_case():
    with pytest.raises(ValueError):
        explain("excluded")
