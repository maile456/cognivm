"""The optional local encoder must never silently change existing consent."""

from contextlib import closing

import pytest

from cognivm import cli
from cognivm.desk import PRIVATE, PUBLIC, Desk, DeskInputError


class Encoder:
    identity = "test-only"

    def __init__(self):
        self.calls = []

    def encode(self, text):
        self.calls.append(text)
        return [1, 0, 0]


def learn(desk, **flags):
    p = desk.dispatch({"op": "inspect", "text": "我周末攀岩时常走的路线"})
    return desk.dispatch({"op": "correct", "nonce": p["nonce"], "level": "S3", **flags})


def test_unsupported_or_incomplete_semantic_consent():
    with closing(Desk()) as d:
        with pytest.raises(DeskInputError):
            learn(d, remember=True, semantic=True)
        assert not d.boundaries.list()
    encoder = Encoder()
    with closing(Desk(semantic=encoder)) as d:
        with pytest.raises(DeskInputError):
            learn(d, remember=False, semantic=True)
        assert not d.boundaries.list() and not encoder.calls


def test_explicit_consent_only_and_private_metadata():
    encoder = Encoder()
    with closing(Desk(semantic=encoder)) as d:
        state = learn(d, remember=True, semantic="true")
        assert not state["boundaries"][0].get("semantic") and not encoder.calls
        state = learn(d, remember=True, semantic=True)
        assert state["semantic_enabled"] and state["boundaries"][0]["semantic"]
        assert encoder.calls
        shared = d.dispatch({"op": "switch", "context": PUBLIC})
        assert not shared["boundaries"] and not shared.get("semantic_enabled")
        d.dispatch({"op": "switch", "context": PRIVATE})
        rev = d.dispatch({"op": "revoke_boundary", "id": state["boundaries"][0]["id"]})
        assert not rev["boundaries"]


def test_model_directory_is_checked_before_serving(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "make_server", lambda *_: pytest.fail("server started"))
    with pytest.raises(SystemExit) as exc:
        cli.main(["--semantic-model", str(tmp_path), "--demo"])
    assert exc.value.code == 2
    assert "tokenizer.json" in capsys.readouterr().err
