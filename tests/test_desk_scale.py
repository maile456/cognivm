"""Regression checks for batched reads. Count SQL, not machine-specific timings."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from threading import Barrier
from time import time

import pytest

from cognivm.privacy import EffectiveScopePolicy
from cognivm.types import EpistemicStatus, ScopeHeader, TrustTier
from graduation.desk import PRIVATE, PUBLIC, Desk


@contextmanager
def sql_budget(ledger, limit):
    count = 0

    def increment(_):
        nonlocal count
        count += 1

    ledger._conn.set_trace_callback(increment)
    try:
        yield
    finally:
        ledger._conn.set_trace_callback(None)
    assert count <= limit


def append(
    ledger,
    *parents,
    session="desk-example",
    domain="food",
    view=False,
    expires=0,
    public=False,
    content="",
):
    event = ledger.append(
        session_id=session,
        trust_tier=TrustTier.USER_DIRECT,
        scope=ScopeHeader(domain=domain),
        status=EpistemicStatus.CONFIRMED,
        policy=EffectiveScopePolicy(
            allow_contexts=[PRIVATE, PUBLIC] if public else [PRIVATE],
            allow_proactive=False,
            allowed_domains=[domain],
            expires_at_ms=expires,
        ),
        content=content or ("less_sugar" if view else "请保密，饮料少糖"),
        impact_tags=["view"] if view else ["desk", "grade:S3"],
        parent_event_ids=parents,
    )
    return event.event_id


def test_read_budget_does_not_grow_with_cards_or_grants():
    with closing(Desk()) as desk:
        ledger = desk.vm.ledger
        sources = [append(ledger) for _ in range(40)]
        children = {key: append(ledger, key, view=True) for key in sources}
        # Python 3.10 lacks setlimit; later versions can simulate a very small
        # SQLite variable limit without relying on the build's default.
        if hasattr(ledger._conn, "setlimit"):
            ledger._conn.setlimit(sqlite3.SQLITE_LIMIT_VARIABLE_NUMBER, 8)
        with sql_budget(ledger, 5):
            cards = desk.cards()
        assert [c["id"] for c in cards] == sources[::-1]
        assert all(c["granted"] and c["children"] == [children[c["id"]]] for c in cards)
        desk.dispatch({"op": "switch", "context": PUBLIC})
        with sql_budget(ledger, 4):
            assert desk.recall("饮料", "food") == ["优先提供少糖或无糖选项。"]
        with sql_budget(ledger, 0):
            assert desk.cards() == []


def test_commit_order_is_shared_across_connections_and_restart(tmp_path):
    path = tmp_path / "order.db"
    with closing(Desk(path)) as a, closing(Desk(path)) as b:
        # The second writer was opened before the first two commits.
        ids = [append(d.vm.ledger, content=t) for d, t in [(a, "A"), (a, "B"), (b, "C")]]
        assert [card["id"] for card in a.cards()] == ids[::-1]
        b.remove(ids[-1])
        start = Barrier(2, timeout=10)

        def write(d):
            start.wait()
            return [append(d.vm.ledger) for _ in range(8)]

        with ThreadPoolExecutor(max_workers=2) as pool:
            writes = list(pool.map(write, (a, b)))

    with closing(Desk(path)) as d:
        events = d.vm.ledger.list_events(include_shredded=True)
        assert events[2].shredded
        assert [e.lamport_ts for e in events] == list(range(1, 20))
        assert {e.event_id for e in events} == set(ids + writes[0] + writes[1])
        assert [c["id"] for c in d.cards()] == [
            e.event_id for e in reversed(events) if not e.shredded
        ]


def test_card_closures_and_direct_grants_remain_distinct():
    with closing(Desk()) as desk:
        ledger = desk.vm.ledger
        top = append(ledger)
        left, right = append(ledger, top), append(ledger, top)
        shared = append(ledger, left, right, view=True)
        # Reachable through a non-workbench event: include only the desk leaf.
        middle = append(ledger, top, session="other")
        leaf = append(ledger, middle)
        unrelated = append(ledger)
        cards = {c["id"]: c for c in desk.cards()}
        assert set(cards) == {top, left, right, leaf, unrelated}
        assert cards[top]["children"] == sorted([left, right, shared, leaf])
        assert not cards[top]["granted"]
        assert cards[left]["granted"] and cards[right]["granted"]
        assert {k: c["children"] for k, c in cards.items()} == {
            key: [x for x in ledger.descendants([key]) if x != middle] for key in cards
        }
        assert ledger.parents_by_child([shared, shared]) == {
            shared: sorted([left, right])
        }
        assert ledger.descendants_by_root([]) == ledger.parents_by_child([]) == {}


def test_public_read_sees_expiry_and_other_connection_revoke(tmp_path):
    db = tmp_path / "shared.db"
    with closing(Desk(db)) as viewer, closing(Desk(db)) as owner:
        ledger = owner.vm.ledger
        deadline = int(time() * 1000) + 3_600_000
        source = append(ledger)
        grant = append(ledger, source, view=True, expires=deadline)
        viewer.dispatch({"op": "switch", "context": PUBLIC})
        assert viewer.recall("饮料", "food", clock=deadline - 1)
        assert not viewer.recall("饮料", "food", clock=deadline)
        assert not viewer.recall("饮料", "food", abstract=False)
        assert not viewer.recall("饮料", "travel")
        assert viewer.recall("饮料", "food")
        owner.dispatch({"op": "revoke", "id": source})
        assert not viewer.recall("饮料", "food")
        assert viewer.vm.ledger.get(grant).shredded
        viewer.dispatch({"op": "switch", "context": PRIVATE})
        assert [c["id"] for c in viewer.cards()] == [source]
        assert not viewer.cards()[0]["granted"]


def test_sql_filter_skips_decoding_unrelated_events(monkeypatch):
    with closing(Desk()) as desk:
        ledger = desk.vm.ledger
        food = append(ledger)
        grant = append(ledger, food, view=True)
        append(ledger, domain="travel")
        append(ledger, session="Desk-example", public=True)
        append(ledger, session="external")
        raw = append(ledger, content="我喜欢红茶", public=True)
        append(ledger, raw, view=True)
        seen = []
        decode = ledger._row_to_event

        def record(row):
            event = decode(row)
            seen.append(event.event_id)
            return event

        monkeypatch.setattr(ledger, "_row_to_event", record)
        assert desk.recall("饮料", "food") == ["请保密，饮料少糖", "我喜欢红茶"]
        assert seen == [food, raw]
        desk.dispatch({"op": "switch", "context": PUBLIC})
        seen.clear()
        assert desk.recall("无糖", "food") == ["优先提供少糖或无糖选项。", "我喜欢红茶"]
        assert seen == [grant, raw]
        seen.clear()
        assert desk.recall("无糖", "food", abstract=False) == ["我喜欢红茶"]
        assert seen == [raw]
        desk.dispatch({"op": "switch", "context": "proactive_push"})
        seen.clear()
        assert not desk.recall("饮料", "food") and not seen
        assert not ledger.list_events(session_prefix="desk-%")
        assert len(ledger.list_events()) == 7


def test_revoke_between_policy_and_content_read_is_respected(monkeypatch):
    with closing(Desk()) as desk:
        ledger = desk.vm.ledger
        source = append(ledger)
        grant = append(ledger, source, view=True)
        desk.dispatch({"op": "switch", "context": PUBLIC})
        fetch = ledger.list_events

        def revoke_then_read(**kwargs):
            assert kwargs["event_ids"] == [grant]
            ledger.crypto_shred(grant)
            return fetch(**kwargs)

        monkeypatch.setattr(ledger, "list_events", revoke_then_read)
        assert desk.recall("饮料", "food") == []


def test_card_hint_reports_saved_view_not_new_proposal():
    with closing(Desk()) as desk:
        ledger = desk.vm.ledger
        source = append(ledger)
        proposal = desk.cards()[0]["hint"]
        grant = append(ledger, source, view=True, content="less_salt")
        card = desk.cards()[0]
        assert card["granted"] and card["hint"] == "优先提供清淡少盐选项。"
        ledger.crypto_shred(grant)
        card = desk.cards()[0]
        assert not card["granted"] and card["hint"] == proposal


def test_bulk_read_keeps_tombstones_and_event_validation():
    with closing(Desk()) as desk:
        ledger = desk.vm.ledger
        deleted, kept = append(ledger), append(ledger)
        ledger.crypto_shred(deleted)
        tombstone, active = ledger.list_events(include_shredded=True)
        assert tombstone.shredded and tombstone == ledger.get(deleted)
        assert active == ledger.get(kept) and ledger.list_events() == [active]
        with ledger._conn:
            ledger._conn.execute(
                "UPDATE events SET mac = zeroblob(32) WHERE event_id=?", (kept,)
            )
        with pytest.raises(ValueError, match="Integrity check failed"):
            ledger.list_events()
