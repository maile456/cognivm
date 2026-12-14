"""The published comparison must be derivable from the raw samples, not prose."""

import json
from pathlib import Path
from statistics import median

from scripts.bench_desk import benchmark

REPORT = Path(__file__).resolve().parents[1] / "graduation/results/desk_scale"


def test_saved_read_comparison():
    before, after = [
        json.loads((REPORT / name).read_bytes())
        for name in ("before.json", "after.json")
    ]
    for field in ("python", "platform", "sqlite", "journal_mode", "warmups", "repeats"):
        assert before[field] == after[field]
    driver = "scripts/bench_desk.py"
    assert before["sha256_lf"][driver] == after["sha256_lf"][driver]
    doc = (REPORT / "BENCHMARK.md").read_text(encoding="utf-8")

    def times(record):
        values = record["samples_ms"]
        assert len(values) == before["repeats"] and min(values) >= 0
        assert median(values) == record["median_ms"]
        return f"{median(values):.3f} [{min(values):.3f}–{max(values):.3f}]"

    for a, b in zip(before["results"], after["results"], strict=True):
        assert (a["sources"], a["events"]) == (b["sources"], b["events"])
        for key, label in (
            ("cards", "Private cards"),
            ("public_recall", "Public food recall"),
        ):
            row = (
                f"| {a['sources']} / {a['events']} | {label} | "
                f"{a[key]['sql']} → {b[key]['sql']} | {times(a[key])} | {times(b[key])} |"
            )
            assert row in doc
    assert [r["sources"] for r in after["results"]] == [10, 100, 1000]


def test_fresh_fixture_preserves_output_and_query_budget():
    sample = benchmark(10, 2)
    assert sample["events"] == 16
    for key, budget in (("cards", 5), ("public_recall", 4)):
        assert 0 < sample[key]["sql"] <= budget
        assert len(sample[key]["samples_ms"]) == 2
