import io
import json
import hashlib

import pytest

from memeval import data


def test_chunked_json_and_preserved_fields(tmp_path):
    path = tmp_path / "questions.json"
    rows = [{"field": "雪" * (2**20 + 1)}, {"escaped": ["}, {", 42, None, False]}]
    path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8-sig")
    assert list(data.iter_rows(path)) == rows


@pytest.mark.parametrize("malformed", ["", "{}", "[5]", "[{},]", "[{}", "[{}{}]", "[{}]x", "[{"])
def test_bad_arrays(tmp_path, malformed):
    path = tmp_path / "broken"
    path.write_text(malformed, encoding="utf-8")
    with pytest.raises(ValueError):
        list(data.iter_rows(path))


def test_cache_download_and_corruption(tmp_path, monkeypatch):
    path = tmp_path / data.FILENAME
    payload = b"[{}]"
    monkeypatch.setattr(data, "SIZE", len(payload))
    monkeypatch.setattr(data, "SHA256", hashlib.sha256(payload).hexdigest())
    monkeypatch.setattr(data.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(b"junk"))
    with pytest.raises(ValueError, match="digest"):
        data.ensure(path)
    assert not path.exists()
    monkeypatch.setattr(data.urllib.request, "urlopen", lambda *a, **kw: io.BytesIO(payload))
    assert data.ensure(path) == path
    monkeypatch.setattr(data.urllib.request, "urlopen", None)
    assert data.ensure(path) == path
    path.write_bytes(b"damaged")
    with pytest.raises(ValueError, match="size"):
        data.ensure(path)
    assert path.read_bytes() == b"damaged"
