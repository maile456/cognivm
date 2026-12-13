import pytest

from memeval import dense


def test_max_over_turns_and_latest_tie():
    assert dense.order([0.4, 0.7, 0.65, 0.7], [0, 0, 1, 3], 5) == [3, 0, 1, 4, 2]
    assert dense.order([], [], 2) == [1, 0]
    with pytest.raises(ValueError):
        dense.order([1], [], 1)


def test_only_user_text_visible():
    sessions = [[dict(role="assistant", content="ignored", has_answer=True)],
                [dict(role="user", content="visible", has_answer=False),
                 dict(role="user", content="same", has_answer=True)]]
    assert dense.user_texts(sessions) == [(1, "visible"), (1, "same")]


def test_bad_weights_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(dense, "ROOT", tmp_path)
    (tmp_path / "config.json").write_bytes(b"unverified")
    with pytest.raises(ValueError, match="checksum"):
        dense.ensure_weights()
