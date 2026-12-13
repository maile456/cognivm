from types import SimpleNamespace

import pytest

from memeval import reader


def test_pinned_cache_read_only(tmp_path, monkeypatch):
    monkeypatch.setattr(reader, "ROOT", tmp_path)
    assert reader.names() == ("minilm", "distilbert")
    with pytest.raises(ValueError):
        reader.ensure("unknown")
    with pytest.raises(FileNotFoundError):
        reader.ensure("distilbert", offline=True)
    folder = tmp_path / "minilm"
    folder.mkdir()
    (folder / "config.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="SHA-256"):
        reader.ensure("minilm", offline=True)


def test_span_respects_context_and_offsets():
    enc = SimpleNamespace(sequence_ids=[None, 0, None, 1, 1, 1, None, None],
                          offsets=[(0, 0), (0, 7), (0, 0), (0, 3), (4, 10), (11, 17), (0, 0), (0, 0)])
    starts = [90, 99, 99, 1, 8, 0, 99, 99]
    ends = [90, 99, 99, 2, 3, 7, 99, 99]
    assert reader._span("The yellow flower", enc, starts, ends) == "yellow flower"
    enc.sequence_ids = [None, 0, None]
    assert reader._span("", enc, starts, ends) == ""


def test_span_length_cap_and_tie():
    n = reader.MAX_SPAN + 1
    enc = SimpleNamespace(sequence_ids=[1] * n, offsets=[(i, i + 1) for i in range(n)])
    text = "a" * (n - 1) + "b"
    assert reader._span(text, enc, [1] + [0] * (n - 1), [0] * (n - 1) + [1]) == "a"
