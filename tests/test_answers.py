from memeval.answers import score, probe, PROBES


def test_token_f1():
    assert score("An orange!", "orange")["exact"]
    assert score("orange tree", "blue tree")["f1"] == .5
    assert score(25, "25")["exact"]
    assert score("abc", "def")["hits"] == 0


def test_prompt_blindness_and_reuse():
    class Mock:
        def answers(self, pairs):
            assert pairs == [("test", "user: hi\n\n")]
            return ["hi"]
    rec = {"id": "example", "results": {m: {"rank": [0]} for m in PROBES}}
    row = dict(question_id="example", question="test", answer="hi",
               haystack_sessions=[[dict(role="user", content="hi", has_answer=True)]])
    out = probe(Mock(), rec, row)
    assert out["distinct"] == 1
    assert all(r["exact"] for r in out["scores"].values())
