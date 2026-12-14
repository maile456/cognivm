"""Cost and task-use metrics must be derivable from the actual paired reads."""

import json

import pytest

from graduation import purpose_trial as audit


def test_record_replay_and_detect_log_changes(tmp_path):
    result = audit.run(tmp_path)
    assert result == audit.verify(tmp_path)
    with pytest.raises(FileExistsError):
        audit.run(tmp_path)
    n = result["pairs"]
    domain, bigram, purpose = (
        result["methods"][key] for key in ("domain", "bigram", "purpose")
    )
    assert domain["target_hit"] == domain["unrelated_nonempty"] == n
    assert purpose["both_correct"] > bigram["both_correct"] > domain["both_correct"]
    assert purpose["timed"] == 4 * n
    assert purpose["restart_equal"] == purpose["revoked_silent"] == 2 * n

    raw = tmp_path / "trial.jsonl"
    entries = [json.loads(line) for line in raw.read_text(encoding="utf8").splitlines()]
    entries[-1]["ns"] += 1  # A revoked, untimed row still belongs in the record.
    raw.write_text("".join(json.dumps(r) + "\n" for r in entries), encoding="utf8")
    with pytest.raises(ValueError):
        audit.verify(tmp_path)
    with pytest.raises(ValueError):
        audit.summarize(entries[:-1], legacy=False)
    entries[-1]["visible"] = ["busy"]
    with pytest.raises(ValueError):
        audit.summarize(entries, legacy=False)
