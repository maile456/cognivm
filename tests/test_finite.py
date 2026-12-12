from pathlib import Path
import pytest

from research.finite import check, chunks, verify_curve
from research.certify import batch


def test_all_splits_differential():
    for m in range(1, 7):
        shape, _, end = next(chunks(m))
        end = min(end, 4)
        assert verify_curve(m, shape, 0, end)[0] == batch(m, shape, 0, end)["sha256"]


def test_resume_and_reject_duplicate(tmp_path: Path):
    first = check(tmp_path, 1, run=True, limit=2)
    assert first["checked"] == first["curve"] == 2
    done = check(tmp_path, 1, run=True, complete=True)
    assert done["shards"] == 22
    assert done == check(tmp_path, 1, complete=True)
    raw = tmp_path / "finite-1x8.jsonl"
    raw.write_bytes(raw.read_bytes() * 2)
    with pytest.raises(ValueError, match="duplicate"):
        check(tmp_path, 1)
