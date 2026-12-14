"""Check actual work, cache invalidation and the opt-in wire contract, not timing."""

from contextlib import closing

from cognivm import selection
from cognivm.desk import PRIVATE, PUBLIC, Desk
from scripts.bench_desk import populate


def test_private_projection_is_disposable_and_copied(monkeypatch):
    with closing(Desk()) as d:
        expected = populate(d, 6)
        ledger = d.vm.ledger
        seen = []
        decode = ledger._row_to_event

        def observe(row):
            seen.append(row[0])
            return decode(row)

        monkeypatch.setattr(ledger, "_row_to_event", observe)
        cards = d.cards()
        assert cards == expected and seen
        cards[0]["children"].append("fiction")
        cards[1].clear()
        seen.clear()
        assert d.cards() == expected
        assert not seen, "unchanged desk decrypted again"
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert not d.cards()
        d.dispatch({"op": "switch", "context": PRIVATE})
        assert seen, "private text retained across display contexts"


def test_card_revision_is_optional_private_and_invalidated(tmp_path):
    path = tmp_path / "desk.db"
    with closing(Desk(path)) as a, closing(Desk(path)) as b:
        original = populate(a, 2)
        state = a.dispatch({"cards_revision": ""})
        version = state["cards_revision"]
        assert version and state["cards"] == original
        assert a.dispatch({"cards_revision": version})["cards"] is None
        assert a.dispatch({})["cards"] == original
        b.remove(original[0]["id"])
        new = a.dispatch({"cards_revision": version})
        assert new["cards_revision"] != version and new["cards"] == original[1:]
        shared = a.dispatch(
            {"op": "switch", "context": PUBLIC, "cards_revision": version}
        )
        assert shared["cards"] == [] and "cards_revision" not in shared


def test_uncommitted_projection_never_survives_rollback():
    with closing(Desk()) as d:
        original = populate(d, 1)
        conn = d.vm.ledger._conn
        assert d.cards() == original
        assert d.recall("少糖", "food")
        try:
            conn.execute("UPDATE events SET shredded=1")
            assert not d.cards() and not d.recall("少糖", "food")
        finally:
            conn.rollback()
        assert d.cards() == original
        assert d.recall("少糖", "food")


def test_public_reuses_metadata_not_answers_or_content(tmp_path, monkeypatch):
    db = tmp_path / "shared.db"
    with closing(Desk(db)) as d, closing(Desk(db)) as owner:
        populate(d, 20)
        d.dispatch({"op": "switch", "context": PUBLIC})
        calls, decodes = [], []
        ledger = d.vm.ledger
        decode = ledger._row_to_event

        def match(code, query, domain):
            calls.append((code, query))
            return query == "yes"

        def observe(row):
            decodes.append(row[0])
            return decode(row)

        monkeypatch.setattr(selection, "applicable", match)
        monkeypatch.setattr(ledger, "_row_to_event", observe)
        assert d.recall("yes", "food")
        assert len(decodes) == 5
        decodes.clear()
        statements = []
        ledger._conn.set_trace_callback(statements.append)
        try:
            assert not d.recall("no", "food")
        finally:
            ledger._conn.set_trace_callback(None)
        assert len(decodes) == 5
        assert calls == [("less_sugar", "yes"), ("less_sugar", "no")]
        assert len(statements) <= 3
        for c in owner.cards():
            if c["granted"]:
                owner.dispatch({"op": "revoke", "id": c["id"]})
        assert not d.recall("yes", "food")


def test_stamp_is_taken_before_read(monkeypatch, tmp_path):
    db = tmp_path / "writers.db"
    with closing(Desk(db)) as a, closing(Desk(db)) as b:
        populate(a, 2)
        original = a.vm.ledger.descendants_by_root

        def interleave(sources):
            children = original(sources)
            b.remove(sources[0])
            return children

        monkeypatch.setattr(a.vm.ledger, "descendants_by_root", interleave)
        a.cards()
        monkeypatch.setattr(a.vm.ledger, "descendants_by_root", original)
        assert a.cards() == b.cards()


def test_distinct_raw_sources_parse_request_once(monkeypatch):
    from cognivm import purpose

    with closing(Desk()) as d:
        populate(d, 30)
        original = purpose._task
        calls = []

        def task(query, domain):
            calls.append((query, domain))
            return original(query, domain)

        monkeypatch.setattr(purpose, "_task", task)
        assert len(d.recall("喝什么", "food")) == 3
        assert calls == [("喝什么", "food")]
        assert not d.recall("几点开门", "food")
        assert calls[-1] == ("几点开门", "food")
