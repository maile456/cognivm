import pytest

from memeval import locomo_dense as mod


def test_one_build_per_dialogue_and_text_only(monkeypatch):
    sample = dict(conversation={
        "session_12": [dict(text="turn B", dia_id="b", speaker="hidden")],
        "session_1": [dict(text="turn A", dia_id="a", blip_caption="hidden")],
    }, qa=[dict(category=5, evidence=["a"]), dict(category=2, evidence=["unknown"]),
           dict(category=1, evidence=["a", "b"], question="Q1", answer="hidden"),
           dict(category=4, evidence=["b"], question="Q2")])
    calls = []
    def mock_build(encoder, sessions):
        calls.append(sessions)
        def rank(question):
            calls.append(question)
            return [1, 0]
        return rank
    monkeypatch.setattr(mod, "build", mock_build)
    rows = list(mod.records(None, [sample, sample]))
    assert calls == [[["turn A"], ["turn B"]], "Q1", "Q2"] * 2
    assert [r["question"] for r in rows] == [2, 3, 2, 3]
    assert [bool(r["build_ns"]) for r in rows] == [True, False] * 2
    assert mod.report(rows)["all"] == dict(n=4, all3=4, all5=4, all10=4)


def test_verifier_rejects_misaligned_or_invalid_results():
    row = dict(sample=0, question=2, sessions=4, category=3, gold=[0, 3], rank=[0, 1, 2, 3],
               build_ns=2, query_ns=8)
    reference = [dict(excluded="empty"), dict(row, excluded=None)]
    mod.check([row], reference)
    assert mod.summary([row]) == dict(n=1, all3=0, all5=1, all10=1)
    for bad in [dict(rank=[0, 1, 2, 2]), dict(gold=[3]), dict(build_ns=0),
                dict(query_ns=-1), dict(question=0)]:
        with pytest.raises(ValueError):
            mod.check([dict(row, **bad)], reference)
    with pytest.raises(ValueError):
        mod.check([], reference)
