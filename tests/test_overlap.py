from memeval.overlap import summary
from memeval.protocol import split


def test_ignores_annotation_fields_and_checks_against_distractors():
    def item(qid, q, text, evidence):
        return dict(question_id=qid, question=q, answer_session_ids=[evidence],
                    haystack_session_ids=["one","two"], haystack_sessions=[
                        [dict(role="user", content=text, has_answer=evidence=="one")],
                        [dict(role="user", content=qid)]])
    dev,held = (next(str(k) for k in range(50) if split(str(k))==part) for part in ("dev","held"))
    result = summary([item(dev," WHERE NOW?","same","two"), item(held,"where now?","same","one")])
    assert result["question"]["shared"] == 1
    assert result["gold_session"]["held_questions"] == 1
    assert result["gold_user_session"]["shared"] == 1
    assert result["user_session"]["held_unique"] == 2
