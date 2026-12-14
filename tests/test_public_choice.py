"""A one-turn user choice must not widen consent or publish raw text."""

from contextlib import closing

import pytest

from cognivm.desk import PRIVATE, PUBLIC, Desk, DeskInputError
from graduation.workflow import save


def test_explicit_choice_is_separate_from_automatic_query(tmp_path):
    path = tmp_path / "shared.db"
    with closing(Desk(path)) as d, closing(Desk(path)) as owner:
        source = save(owner, "请保密，我需要少糖。", "food", True)
        approved = owner.cards()[0]["hint"]
        save(owner, "请保密，我需要低盐。", "food", True)
        d.dispatch({"op": "switch", "context": PUBLIC})
        query = {"op": "query", "text": "这次还是照旧吧", "domain": "food"}
        assert not d.dispatch(query)["visible"]
        explicit = dict(query, public_task="less_sugar")
        state = d.dispatch(explicit)
        assert state["visible"] == [approved] and not state["cards"]
        assert not d.dispatch(query)["visible"]
        drink = dict(query, text="喝什么")
        assert not d.dispatch(dict(drink, public_task="off"))["visible"]
        assert d.dispatch(drink)["visible"] == [approved]
        owner.dispatch({"op": "revoke", "id": source})
        assert not d.dispatch(explicit)["visible"]


def test_public_choice_never_returns_raw_or_agent_only():
    with closing(Desk()) as d:
        p = d.dispatch({"op": "inspect", "text": "我喜欢少糖饮料"})
        c = d.dispatch({"op": "consent", "nonce": p["nonce"], "public": True})["cards"][
            0
        ]
        d.dispatch({"op": "grant_agent", "id": c["id"], "preview": c["hint"]})
        query = {"op": "query", "text": "今天喝什么", "public_task": "less_sugar"}
        for context in (PRIVATE, "proactive_push"):
            d.dispatch({"op": "switch", "context": context})
            with pytest.raises(DeskInputError):
                d.dispatch(query)
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert d.recall("今天喝什么", "food") == [c["text"]]
        assert not d.dispatch(query)["visible"]
        for invalid in ("quiet", False, [], "", "any", "all", None):
            with pytest.raises(DeskInputError):
                d.dispatch(dict(query, public_task=invalid))


def test_next_direct_recall_drops_stale_private_projection(tmp_path):
    path = tmp_path / "shared.db"
    with closing(Desk(path)) as a, closing(Desk(path)) as b:
        key = save(b, "请保密，我需要少糖。", "food", True)
        assert a.cards()
        b.remove(key)
        assert not a.recall("今天喝什么", "food")
        assert a._snapshot is None
