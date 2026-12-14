"""The trial must cross a real stdio boundary and be independently checkable."""

import json

import pytest


def test_agent_trial_record_and_verify(tmp_path):
    from graduation.agent_trial import run, verify

    out = tmp_path / "records"
    result = run(out)
    assert result == verify(out)
    assert result["sessions"] >= 3
    assert result["raw_markers"] == 0
    assert result["passed"] == result["calls"]
    path = out / "stdio.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
    trace = {row["step"]: row for row in rows if "answer" in row}
    assert trace["public_only"]["answer"] != trace["agent_granted"]["answer"]
    assert trace["temporary_restart"]["answer"] == trace["public_only"]["answer"]
    assert trace["after_expiry"]["answer"] == trace["agent_granted"]["answer"]
    for step in ("agent_revoked", "after_delete", "after_correction"):
        assert trace[step]["answer"] == trace["public_only"]["answer"]

    def reject(step):
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf8")
        with pytest.raises(ValueError, match=step):
            verify(out)

    trace["agent_revoked"]["response"]["metadata"] = {"source": "internal"}
    reject("agent_revoked")
    trace["agent_revoked"]["response"].pop("metadata")
    trace["agent_granted"]["response"]["result"]["content"][0]["text"] = '{"suggestions":[]}'
    reject("agent_granted")
