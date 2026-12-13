from collections import Counter

import pytest

from research import corpus


def test_observations_offline(monkeypatch):
    def reject_network(*args, **kwargs):
        raise AssertionError("unexpected network access")

    monkeypatch.setattr(corpus, "urlopen", reject_network)
    events = corpus.events()
    assert len(events) == len({source for source, _, _ in events}) == 993
    assert Counter(key for _, key, _ in events) == {
        "black.requires-python": 68,
        "flake8.requires-python": 36,
        "mypy.requires-python": 64,
        "pip.requires-python": 92,
        "pytest.requires-python": 126,
        "ruff.requires-python": 382,
        "setuptools.requires-python": 225,
    }
    assert all(source.split("@")[0] + ".requires-python" == key and value
               for source, key, value in events)
    assert corpus.encode(corpus.read_rows()) == corpus.SNAPSHOT.read_bytes().replace(b"\r\n", b"\n")


def test_source_selection_and_utc_cutoff():
    keep = dict(filename="pip-1.2rc1.tar.gz", hashes={"sha256": "4" * 64},
                **{"upload-time": "2026-01-01T00:15:00+01:00", "requires-python": ">=3.9"})
    candidates = [keep, dict(keep, **{"upload-time": "2026-01-01T00:00:00Z"}),
                  dict(keep, **{"requires-python": None}), dict(keep, filename="pip-1.whl"),
                  dict(keep, filename="pip-other-1.tar.gz"), dict(keep, filename="abc-1.tar.gz")]
    assert corpus.extract("pip", candidates) == [
        ("2025-12-31T23:15:00.000000Z", "pip", "1.2rc1", ">=3.9", "4" * 64)]


def test_declared_snapshot_digest(monkeypatch, tmp_path):
    changed = tmp_path / "pypi.jsonl"
    changed.write_bytes(corpus.SNAPSHOT.read_bytes() + b"\n")
    monkeypatch.setattr(corpus, "SNAPSHOT", changed)
    with pytest.raises(ValueError, match="digest"):
        corpus.events()
