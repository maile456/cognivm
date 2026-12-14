"""Cross-check the new receipts without downloading private data or model weights."""

import json
from pathlib import Path
from statistics import median

from graduation import reproduce


ARCHIVE = Path(__file__).resolve().parents[1] / "graduation" / "results"
RUN = ARCHIVE / "refactor"


def test_new_inference_matches_independent_cold_start_not_original_process():
    current = reproduce.verify(RUN)
    reference = reproduce.verify(ARCHIVE)
    cold = reproduce.verify_trials(ARCHIVE / "cold")
    assert reproduce.compare((cold, []), (current[0], []))["identical_except_timings"]
    delta = reproduce.compare(reference, current)
    manifest = json.loads((RUN / "reproduction.json").read_bytes())
    for key, result in delta.items():
        assert result == manifest[key]
    assert not delta["changed_workflow_rows"]
    assert len(delta["changed_model_ids"]["cascade"]) == 14


def test_scale_receipts_compare_identical_workloads():
    a, b = [json.loads((RUN / f"desk-{name}.json").read_bytes())
            for name in ("baseline", "release")]
    for field in ("python", "platform", "sqlite", "journal_mode", "warmups", "repeats"):
        assert a[field] == b[field]
    path = "scripts/bench_desk.py"
    assert a["sha256_lf"][path] == b["sha256_lf"][path]
    for first, second in zip(a["results"], b["results"], strict=True):
        assert first["events"] == second["events"]
        assert first["sources"] == second["sources"]
        for phase in (first, second):
            for key, budget in (("cards", 5), ("public_recall", 4)):
                result = phase[key]
                assert len(result["samples_ms"]) == b["repeats"]
                assert result["sql"] == budget
                assert median(result["samples_ms"]) == result["median_ms"]
