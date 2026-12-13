from memeval.protocol import inputs, labels, all_at
from memeval.methods import build, VARIANTS, LEXICAL


def test_no_label_features():
    row = dict(question_id="a", question="piano jazz", question_type="type",
               haystack_session_ids=["foo", "answer_bar"], answer_session_ids=["answer_bar"],
               haystack_sessions=[[dict(role="user", content="guitar")],
                                  [dict(role="user", content="jazz piano", has_answer=True)]])
    q, sessions = inputs(row)
    assert labels(row)["gold"] == labels(row)["tagged"] == [1]
    row["haystack_session_ids"].reverse()
    row["haystack_sessions"][1][0].pop("has_answer")
    assert (q, sessions) == inputs(row)
    for name in (*LEXICAL, *VARIANTS):
        assert build(sessions, name)(q) == [1, 0]
    assert not all_at([1, 0], [0, 1], 1)
