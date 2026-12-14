"""A single coffee slot: compare every operation with a Python reference model.

Only owner-facing actions and SDK reads are used. The oracle does not inspect
SQLite, version tags, the task classifier or the policy implementation.
"""

import random
import time
from contextlib import ExitStack, closing

import pytest

from cognivm import CogniVM
from cognivm.desk import Desk
from cognivm.privacy import EffectiveScopePolicy


class Coffee:
    """Permanent choices replace the base; live leases form a stack above it."""

    def __init__(self):
        self.base = None
        self.leases = []
        self.history = {}
        self.deadlines = {}

    @property
    def current(self):
        return self.leases[-1] if self.leases else self.base

    def add(self, key, text, *, deadline=0):
        assert key not in self.history
        self.history[key] = text
        if deadline:
            self.deadlines[key] = deadline
            self.leases.append(key)
        else:
            self.base = key
            self.leases.clear()

    def delete(self, key):
        del self.history[key]
        self.deadlines.pop(key, None)
        if key == self.base:
            self.base = None
        if key in self.leases:
            self.leases.remove(key)

    def expire(self, now):
        for key, until in list(self.deadlines.items()):
            if until <= now:
                self.delete(key)

    def check(self, desk, reader, trace):
        expected = [self.history[self.current]] if self.current else []
        assert desk.recall("咖啡", "food") == expected, trace
        cards = desk.cards()
        assert {c["id"]: c["text"] for c in cards} == self.history, trace
        active = [c["id"] for c in cards if not c.get("inactive")]
        assert active == ([self.current] if expected else []), trace
        for vm in (desk.vm, reader):
            bundle = vm.recall("咖啡", domain_override="food")
            assert bundle.desk_memories == expected, trace
            assert not bundle.exact_facts and not bundle.procedure_records, trace
            assert not bundle.l1_core_page and not bundle.l2_paged_blocks, trace
            assert bool(bundle.render_system_prefix()) == bool(expected), trace


def test_desk_operations_match_independent_coffee_slot(tmp_path):
    rng = random.Random(811)
    db = tmp_path / "slot.db"
    model = Coffee()
    # Force nested leases, permanent replacement while covered, explicit
    # restoration both with and without a current choice and two cold restarts.
    plan = "P T T D R E P T P D S R T S E D S".split()
    with closing(CogniVM(db_path=str(db))) as reader, ExitStack() as stack:
        desk = stack.enter_context(closing(Desk(db)))
        trace = ""
        model.check(desk, reader, trace)
        for number in range(len(plan) + 36):
            archived = [
                k for k in model.history
                if k != model.current and k not in model.deadlines
            ]
            choices = "PPTTR" + ("E" if model.deadlines else "")
            choices += ("D" if model.current else "") + ("S" if archived else "")
            op = plan[number] if number < len(plan) else rng.choice(choices)
            trace += op
            if op == "R":
                stack.close()
                desk = stack.enter_context(closing(Desk(db)))
            elif op == "E":
                deadline = min(model.deadlines.values())
                desk.vm.purge_expired(deadline - 1)
                model.check(desk, reader, trace + "-1ms")
                desk.vm.purge_expired(deadline)
                model.expire(deadline)
            elif op == "D":
                key = model.current
                desk.dispatch({"op": "delete", "id": key})
                model.delete(key)
            else:
                if op == "S":
                    key = rng.choice(archived)
                    text = model.history[key]
                    draft = desk.dispatch({"op": "restore", "id": key})
                    model.check(desk, reader, trace + "-preview")
                else:
                    text = "这次改喝拿铁咖啡" if op == "T" else "以后改喝美式咖啡"
                    text += f"（第{number}版）"
                    draft = desk.dispatch({"op": "inspect", "text": text})
                result = desk.dispatch({
                    "op": "consent", "nonce": draft["nonce"], "temporary": op == "T",
                })
                card = result["cards"][0]
                assert bool(card["expires"]) == (op == "T"), trace
                model.add(card["id"], text, deadline=card["expires"])
            model.check(desk, reader, trace)


@pytest.mark.parametrize("end", ["expire", "delete"])
@pytest.mark.parametrize("explicit", [True, False], ids=["changed", "other-domain-change"])
def test_sdk_temporary_change_restores_base_on_open_connections(tmp_path, end, explicit):
    db = str(tmp_path / "sdk.db")
    base = "平时喝美式咖啡"
    temp = "这次改喝拿铁咖啡" if explicit else "这次喝拿铁咖啡"
    deadline = int(time.time() * 1000) + 86_400_000

    def check(vm, expected):
        prefix = vm.recall("咖啡", domain_override="food").render_system_prefix()
        assert [text for text in (base, temp) if text in prefix] == [expected]

    with closing(CogniVM(db_path=db)) as owner, closing(CogniVM(db_path=db)) as reader:
        owner.ingest(base, immediate_confirm=True, domain="food")
        check(reader, base)
        result = owner.ingest(
            temp, immediate_confirm=True, domain="food",
            impact_tags=["temporary", "beverages"],
            policy=EffectiveScopePolicy(expires_at_ms=deadline),
        )
        check(owner, temp)
        check(reader, temp)
        if not explicit:
            owner.ingest("旅行改喝浓缩咖啡", immediate_confirm=True, domain="travel")
            check(owner, temp)
            check(reader, temp)
        if end == "expire":
            owner.purge_expired(deadline)
        else:
            owner.forget_events([result["event"].event_id])
        check(reader, base)
        check(owner, base)
    with closing(CogniVM(db_path=db)) as restarted:
        check(restarted, base)
