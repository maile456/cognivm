"""Structured-memory benchmark contract. No tokenizer or network needed here."""
from collections import Counter

import pytest

from practical import trials as study


def test_mismatched_slot_is_an_error_and_repeats_still_cost_tokens():
    wrong = study.score([("tone", "clear")], {"language": "clear"})
    assert wrong == dict(exact=0, hit=0, required=1, contaminated=1)
    duplicate = [("tone", "clear")] * 2
    assert study.score(duplicate, {"tone": "clear"})["exact"] == 1
    assert study.block(duplicate) == "tone: clear\ntone: clear"
    assert study.score([], {}) == dict(exact=1, hit=0, required=0, contaminated=0)
    assert study.score(duplicate, {})["contaminated"] == 1


def test_fixture_inventory_separates_development_and_dependent_workflows():
    cases = list(study.cases())
    assert len({case["id"] for case in cases}) == len(cases)
    assert sum(row["split"] == "dev" for row in cases) == 20
    counts = Counter(row["task"] for row in cases if row["split"] == "workflow")
    assert len(counts) == 6 and set(counts.values()) == {8}
    for key in counts:
        task = [row for row in cases if row["task"] == key]
        times = [row["now"] for row in task]
        assert times == sorted(times)
        assert len({e["session_id"] for row in task for e in row["events"]}) > 1


@pytest.mark.parametrize("name", study.BASE)
def test_all_baselines_filter_scope_and_expired_leases(name):
    policy = study.Baseline(name)
    for extra in ({"entity": "other"}, {"domain": "other"}, {"hours": 1}):
        policy.update(study._event(dict(slot="tests", session="s", value="pytest", **extra), 0))
    assert policy.select("tests", "user:self", "general", 0) == [("tests", "pytest")]
    assert policy.select("tests", "user:self", "general", study.HOUR) == []


def test_last_write_and_summary_follow_different_evidence_rules():
    last, summary = study.Baseline("LastWrite"), study.Baseline("Summary")
    for p in (last, summary):
        for session, value in [("a", "Black"), ("b", "Black"), ("c", "Ruff"), ("c", "Ruff")]:
            p.update(study._event(dict(slot="formatter", session=session, value=value), 0))
        p.update(study._event(dict(slot="formatter", session="d", value="none", hours=1), 0))
        assert p.select("formatter", "user:self", "general", 0) == [("formatter", "none")]
    assert last.select("formatter", "user:self", "general", study.HOUR) == [("formatter", "Ruff")]
    assert summary.select("formatter", "user:self", "general", study.HOUR) == [("formatter", "Black")]


def test_offline_audit_replays_decisions_and_rejects_tampering(monkeypatch):
    rows = study.verify()
    by_id = {r["id"]: r["methods"] for r in rows}
    assert by_id["docs-30"]["Register"]["selected"] == [["language", "Chinese"]]
    assert by_id["docs-34"]["Register"]["selected"] == [["language", "English"]]
    assert by_id["docs-34"]["NoTTL"]["selected"] == [["language", "Japanese"]]
    assert by_id["mobile-0"]["Register"]["selected"] == []
    assert by_id["mobile-0"]["NoDedup"]["selected"] == [["framework", "Flutter"]]
    monkeypatch.setattr(study, "read_rows", lambda directory: rows)
    rows[0]["methods"]["Register"]["selected"] = [["formatter", "bad"]]
    with pytest.raises(ValueError, match="selection mismatch"):
        study.verify()


def test_clock_samples_are_required_for_each_event(monkeypatch):
    rows = study.read_rows()
    rows[0]["methods"]["LastWrite"]["update_ns"].pop()
    monkeypatch.setattr(study, "read_rows", lambda directory: rows)
    with pytest.raises(ValueError, match="sample count mismatch"):
        study.verify()
