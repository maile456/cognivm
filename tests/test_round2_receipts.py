"""Recompute results from the published samples, never assert wall-time targets."""

import json
from hashlib import sha256
from pathlib import Path
from statistics import median

from graduation import reproduce
from scripts.bench_refresh import measure

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "graduation/results/round2"


def load(path):
    return json.loads(path.read_bytes())


def test_desk_read_replicates_and_cost_table():
    folder = DATA / "reads"
    table = (ROOT / "graduation/READS.md").read_text("utf8")
    versions = {}
    for side in ("before", "after"):
        for index in (1, 2, 3):
            key = f"{side}{index}"
            desk = load(folder / f"{key}-desk.json")
            refresh = load(folder / f"{key}-refresh.json")
            for record in (desk, refresh):
                for name, value in record["sha256_lf"].items():
                    if name.startswith("scripts/"):
                        assert (
                            sha256(
                                (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
                            ).hexdigest()
                            == value
                        )
                    assert versions.setdefault((side, name), value) == value
            assert desk["repeats"] == refresh["rounds"] == 15
            assert desk["warmups"] == 2 and desk["journal_mode"] == "wal"
            assert len(refresh["state_bytes"]) == 15
            row = [key]
            for sample in desk["results"]:
                for field, budget in (("cards", 5), ("public_recall", 4)):
                    entry = sample[field]
                    assert 0 < entry["sql"] <= budget
                    assert (
                        min(entry["samples_ms"]) >= 0 and len(entry["samples_ms"]) == 15
                    )
                    assert median(entry["samples_ms"]) == entry["median_ms"]
            large = desk["results"][-1]
            assert large["sources"] == refresh["sources"] == 1000
            for field in ("cards", "public_recall"):
                row.append(f"{large[field]['median_ms']:.3f}")
            for field in (
                "state_json",
                "private_query",
                "cards_after_commit",
                "public_after_commit",
            ):
                values = refresh["samples_ms"][field]
                assert min(values) >= 0 and len(values) == 15
                assert median(values) == refresh["median_ms"][field]
                row.append(f"{median(values):.3f}")
            row.append(str(median(refresh["state_bytes"])))
            assert "| " + " | ".join(row) + " |" in table


def test_refresh_actually_handles_added_and_removed_sources():
    sample = measure(12, 2)
    assert len(sample["state_bytes"]) == 2
    assert all(len(times) == 2 for times in sample["samples_ms"].values())


def test_replay_receipts_match_reference_bytes_and_fresh_inference():
    results = load(DATA / "replays.json")
    paths = list((ROOT / "practical/study").glob("*.jsonl"))
    paths.extend((ROOT / "privacy_study/results").glob("*.jsonl"))
    assert {p.stem for p in paths} == set(results)
    for path in paths:
        source = path.read_bytes().replace(b"\r\n", b"\n")
        receipt = results[path.stem]
        assert receipt["reference_sha256_lf"] == sha256(source).hexdigest()
        assert receipt["rows"] == len(source.splitlines())
        assert not receipt["differences"] and not receipt["first_indices"]
    fresh = reproduce.verify(DATA)
    prior = reproduce.verify(DATA.parent / "refactor")
    assert reproduce.compare(prior, fresh)["identical_except_timings"]
    for key, value in reproduce.compare(reproduce.verify(DATA.parent), fresh).items():
        assert value == load(DATA / "reproduction.json")[key]
