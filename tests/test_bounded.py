import pytest
from research.bounded import check, patterns


def test_partition_cardinality_and_resume(tmp_path):
    assert [len(patterns(n)) for n in range(1, 9)] == [1, 2, 5, 15, 52, 203, 877, 4140]
    path = tmp_path / "bounded.jsonl"
    assert check(path, 4, True, 1)["completed"] == 1
    report = check(path, 4, True)
    assert report["histories"] == 225
    assert report == check(path, 4)
    assert report["created_q2"] > 0
    path.write_bytes(path.read_bytes() * 2)
    with pytest.raises(ValueError, match="duplicate"):
        check(path, 4)
