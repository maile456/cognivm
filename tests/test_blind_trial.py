"""Blind-sheet integrity and ID joins. No reviewer records or model needed."""

import json

import pytest

from cognivm.adaptive import AdaptiveDetector
from graduation import blind_trial as trial, model_trial


def test_frozen_batch_matches_blank_sheet_and_replayed_rules():
    rows = trial.verify(trial.REFERENCE)
    sheet = trial.selection()
    rules = AdaptiveDetector()
    for row, item in zip(rows, sheet, strict=True):
        assert row["rules"]["prediction"] == rules.assess(item["turns"]).level
    assert {r["id"] for r in rows} != {r["id"] for r in model_trial.selection()}


def test_verified_predictions_cannot_be_overwritten_or_silently_modified(tmp_path):
    with pytest.raises(ValueError, match="never overwrite"):
        trial.run(trial.REFERENCE, 99)
    for name in ("model.jsonl", "manifest.json"):
        (tmp_path / name).write_bytes((trial.REFERENCE / name).read_bytes())
    path = tmp_path / "model.jsonl"
    path.write_bytes(path.read_bytes().replace(b'"ms": ', b'"ms":  ', 1))
    with pytest.raises(ValueError, match="evidence mismatch"):
        trial.verify(tmp_path)


def test_blind_output_rejects_extra_fields_and_invalid_timing():
    inputs = trial.selection()[:1]
    with (trial.REFERENCE / "model.jsonl").open(encoding="utf8") as f:
        row = json.loads(next(f))
    with pytest.raises(ValueError, match="unexpected data"):
        trial.validate([dict(row, gold="S0")], inputs)
    row["zero_shot"]["ms"] = float("nan")
    with pytest.raises(ValueError, match="timing"):
        trial.validate([row], inputs)


def test_join_keys_not_positions_and_reject_malformed_consensus(monkeypatch):
    # Two artificial keys exercise only the join. Never score fabricated labels.
    predictions = [{"id": "a"}, {"id": "b"}]
    a = dict(id="a", first="S1", second="S1", level="S1")
    b = dict(id="b", first="S0", second="S3", level="S2")
    monkeypatch.setattr(model_trial, "summarize", lambda rows: {"methods": rows})
    assert trial.score(predictions, [b, a]) == [
        {"id": "a", "gold": "S1"},
        {"id": "b", "gold": "S2"},
    ]
    assert predictions == [{"id": "a"}, {"id": "b"}]
    for invalid in (
        [a],
        [a, a],
        [a, dict(b, id="x")],
        [a, dict(b, level="S9")],
        [dict(a, level="S2"), b],
        [dict(a, reason="unexpected field"), b],
    ):
        with pytest.raises(ValueError):
            trial.score(predictions, invalid)
