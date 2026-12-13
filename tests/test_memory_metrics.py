from memeval.metrics import admit
from memeval.metrics import test_pair as compare


def test_exact_tail_and_budget():
    row = dict(gold=[1], results={"a": dict(rank=[1,0]), "b": dict(rank=[0,1])})
    assert compare([row]*6, "b", name="a", k=1)["p"] == 2/64
    assert compare([row], "b", name="a", k=2)["p"] == 1
    assert admit([0,1,2,3], [5,10,3,2], 7) == [0,3]
