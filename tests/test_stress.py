from memeval.stress import order, repeat, probe


def test_repeating_and_punctuation():
    sessions = [["same"], ["same"], ["other"]]
    for method in ("Witness", "DistinctBM25"):
        assert order(sessions, "same", method) == order(repeat(sessions,0,0,"duplicate"), "same", method)
    assert order(repeat(sessions,0,0,"punctuation"), "same", "Witness")[0] == 0
    assert sessions[0] == ["same"]


def test_target_is_label_independent():
    record = dict(id="a", results={"TurnBM25": dict(rank=list(range(7)))})
    row = dict(question_id="a", question="piano jazz",
               haystack_sessions=[[dict(role="user", content=t) for t in ("piano", "jazz piano")]]*7)
    assert probe(record, row)["turn"] == 1
    assert probe(record, row)["target"] == 5
