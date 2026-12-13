import json
import pytest

from memeval import locomo


def example():
    conversation = {
        "session_10": [{"text": "green", "dia_id": "D10:1", "speaker": "hidden"}],
        "session_2_date_time": "yesterday",
        "session_2": [{"text": "blue", "dia_id": "D2:1", "speaker": "hidden",
                       "blip_caption": "green"}, {"text": "sky", "dia_id": "D2:2"}],
    }
    return dict(conversation=conversation, qa=[
        dict(category=4, question="green", evidence=["D10:1"], answer="hidden"),
        dict(category=2, question="when", evidence=["D2:2", "D2:1", "D10:1"]),
        dict(category=5, evidence=["D2:1"]),
        dict(category=1, evidence=[]),
        dict(category=1, evidence=["D2:1", "invalid"])])


def test_turn_projection_and_strict_eligibility():
    data = example()
    text, loc = locomo.project(data["conversation"])
    assert text == [["blue", "sky"], ["green"]]
    assert locomo.label(data["qa"][1], loc) == ([0, 1], None)
    loc["D10:1"].append(1)
    assert locomo.label(data["qa"][0], loc) == ([], "ambiguous")
    rows = list(locomo.records([data]))
    assert [r["excluded"] for r in rows] == [None, None, "category_5", "empty", "unresolved"]
    assert not any(r["results"] for r in rows[2:])
    assert "green" not in json.dumps(rows)
    assert list(rows[0]["results"]) == list(locomo.METHODS)
    assert rows[0]["results"]["Witness"]["rank"] == [1, 0]
    stats = locomo.report(rows)
    assert stats["all"]["n"] == 2
    assert stats["by_category"][4]["Witness"]["all5"] == 1
    assert stats["by_dialogue"][0]["Witness"]["all5"] == 2


def test_rankers_never_see_metadata_or_labels(monkeypatch):
    queries = []
    def fake(sessions, method):
        assert sessions == [["blue", "sky"], ["green"]]
        def rank(q):
            queries.append(q)
            return [1, 0]
        return rank
    monkeypatch.setattr(locomo, "build", fake)
    list(locomo.records([example()]))
    assert queries == ["green"] * len(locomo.METHODS) + ["when"] * len(locomo.METHODS)


def test_incomplete_trace_and_bad_cache(tmp_path):
    path = tmp_path / "broken"
    path.write_bytes(b"")
    with pytest.raises(ValueError):
        locomo.verify(path)
    with pytest.raises(ValueError, match="snapshot"):
        locomo.corpus(path)
    assert path.read_bytes() == b""
