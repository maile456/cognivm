import pytest
from memeval.artifacts import PUBLISHED, check_manifest, compare, strip


def test_times_only_and_manifest():
    check_manifest(PUBLISHED)
    assert strip({"started": "time", "v": [{"ns": 1, "p": .5}]}) == {"v": [{"p": .5}]}
    assert strip({"logit": 0}) != strip({"logit": .000001})
    assert compare(PUBLISHED)["main.jsonl"] == 470


def test_missing_trace_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        compare(tmp_path)
