"""The public projection receives only text. Cost and outcome use complete sessions."""
from copy import deepcopy
from random import Random

import pytest

from memeval import public_study as study


def test_repeated_session_is_one_vote_and_scopes_are_separate():
    same = [["I like green tea.", "I like green tea."]]
    assert study.sources(same, "Register") == {}
    repeated = same + [["I like green tea."], ["Actually switch to black coffee."]]
    register = study.sources(repeated, "Register")
    latest = study.sources(repeated, "LatestCue")
    assert register["tea"] == 1
    assert "tea" not in latest
    assert register["coffee"] == latest["coffee"] == 2


def test_duplicate_question_words_do_not_amplify_the_bonus():
    query = study.build([["Actually, switch to the tea blend."], ["Tea."]], "Register")
    assert query("tea tea tea") == query("tea")
    assert query("tea")[1] == {"0": 1}


def test_cueless_projection_preserves_tie_order():
    sessions = [["books"], ["books"], []]
    for name in ("StemBM25", "Register", "LatestCue"):
        assert study.build(sessions, name)("tea") == ([2, 1, 0], {})


def test_ranks_ignore_annotations_and_implementation_order():
    row = {"question": "What kind of tea?", "haystack_sessions": [
        [{"role": "user", "content": "Actually, switch to tea."}],
        [{"role": "user", "content": "Juice."}]]}

    def predict(item, seed):
        rng = Random(seed)
        text, sessions = study.protocol.inputs(item)
        models = study.indexes(sessions, rng)
        blocks = [study.serialize(session) for session in item["haystack_sessions"]]
        return study.without_clocks(dict(results=study.retrieve(models, text, blocks, rng)))

    noisy = deepcopy(row)
    noisy.update(answer="Juice", answer_session_ids=["answer_1"], question_type="test")
    noisy["haystack_sessions"][1][0].update(has_answer=True)
    assert predict(row, 9) == predict(noisy, 10)


def test_audit_rejects_negative_time_and_inconsistent_permutation():
    rng = Random(1)
    sessions = [["tea"], ["coffee"]]
    results = study.retrieve(study.indexes(sessions, rng), "tea", ["tea", "coffee"], rng)
    row = dict(id="0/1", group=1, gold=[1], sizes=[1, 1], results=results)
    ref = dict(sample=0, question=1, category=1, sessions=2, gold=[1], results=deepcopy(results))
    study.check_row(row, ref, False)
    assert study.stats([row], "Full")[2:6] == ["—", "—", "—", "2.0"]
    results["Register"]["rank"] = [1, 0]
    with pytest.raises(ValueError, match="zero projection"):
        study.check_row(row, ref, False)
    results["Register"]["rank"] = [0, 0]
    with pytest.raises(ValueError, match="invalid ranks"):
        study.check_row(row, ref, False)
    results["Register"]["rank"] = [0, 1]
    results["Full"]["join_ns"] = -1
    with pytest.raises(ValueError, match="negative join"):
        study.check_row(row, ref, False)
