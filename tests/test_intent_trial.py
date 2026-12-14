"""Protect the historical negative result, split integrity and analysis."""

import json
import shutil

import pytest

from graduation import intent_trial as trial


def test_frozen_inputs_and_controls_are_restored(tmp_path):
    original = trial.audit.pairs()
    for split in trial.FROZEN:
        with trial.dataset(split) as pairs:
            assert pairs == trial.audit.pairs()
            assert pairs != original
        assert trial.audit.pairs() == original
        path = tmp_path / f"intent_{split}.tsv"
        path.write_text("code\twanted\tunrelated\n", encoding="utf8")
        with pytest.raises(ValueError, match="frozen"):
            trial.holdout(split, tmp_path)


def test_initial_results_agree_with_replay_despite_interface_migration():
    for variant in ("baseline", "candidate"):
        initial = trial.trial(trial.RESULTS, variant, initial=True)
        replay = trial.trial(trial.RESULTS / "replay", variant)
        for split, detail in initial["splits"].items():
            assert detail["by_code"] == replay["splits"][split]["by_code"]
            path = f"{variant}/{split}/trial.jsonl"
            before, after = trial.RESULTS / path, trial.RESULTS / "replay" / path
            assert trial.same_decisions(before, after) > 0


def test_identical_totals_are_not_proof_of_reproducibility(tmp_path):
    first, second = tmp_path / "before", tmp_path / "after"
    first.write_text('{"ns": 1, "visible": ["quiet"]}\n', encoding="utf8")
    second.write_text('{"ns": 2, "visible": ["busy"]}\n', encoding="utf8")
    with pytest.raises(ValueError, match="decision"):
        trial.same_decisions(first, second)


def test_replay_detects_corruption_and_never_clobbers(tmp_path):
    folder = tmp_path / "final"
    shutil.copytree(trial.RESULTS / "replay/final", folder)
    trial.trial(tmp_path, "final")
    with pytest.raises(FileExistsError):
        trial.trial(tmp_path, "final", run=True)
    raw = folder / "challenge/trial.jsonl"
    lines = raw.read_text(encoding="utf8").splitlines()
    changed = json.loads(lines[-1])
    changed["ns"] += 1
    lines[-1] = json.dumps(changed)
    raw.write_text("\n".join(lines) + "\n", encoding="utf8")
    with pytest.raises(ValueError, match="summary mismatch"):
        trial.trial(tmp_path, "final")


def test_wanted_and_unrelated_errors_are_not_double_counted():
    pairs = {i: {"code": "busy"} for i in range(1, 5)}
    errors = {"missed_ids": [1, 2], "extra_ids": [2, 3], "unrelated_ids": [1]}
    result = {"methods": {"purpose": errors}}
    group = trial.breakdown(result, pairs)["busy"]
    assert group == {"both_correct": 1, "failed": [1, 2, 3]}
