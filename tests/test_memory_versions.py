"""Observable decisions from the technical review, not just the number of rows."""

from contextlib import closing

import pytest

from cognivm import CogniVM
from cognivm.desk import Desk, PUBLIC

OLD = "早上喝美式咖啡"
NEW = "现在改喝拿铁咖啡"


def save(desk, text, **opts):
    p = desk.dispatch({"op": "inspect", "text": text})
    return desk.dispatch({"op": "consent", "nonce": p["nonce"], **opts})["cards"][0]


def coffee(vm):
    return vm.recall("咖啡", domain_override="food").render_system_prefix()


def test_deleted_replacement_does_not_resurrect_an_obsolete_fact(tmp_path):
    db = str(tmp_path / "sdk.db")
    with closing(CogniVM(db_path=db)) as vm:
        vm.ingest(OLD, immediate_confirm=True, domain="food")
        change = vm.ingest(NEW, immediate_confirm=True, domain="food")
        assert NEW in coffee(vm) and OLD not in coffee(vm)
        vm.forget_events([change["event"].event_id])
        assert not coffee(vm)
    with closing(CogniVM(db_path=db)) as vm:
        assert not coffee(vm)


def test_desk_and_sdk_choose_same_version_even_after_reopen(tmp_path):
    db = tmp_path / "owner.db"
    with closing(Desk(db)) as d:
        save(d, OLD)
        save(d, NEW)
        assert d.recall("咖啡", "food") == [NEW]
        assert len(d.cards()) == 2  # management history is not the current answer
        assert NEW in coffee(d.vm) and OLD not in coffee(d.vm)
    with closing(Desk(db)) as d:
        assert d.recall("咖啡", "food") == [NEW]
        assert NEW in coffee(d.vm) and OLD not in coffee(d.vm)
        d.dispatch({"op": "delete", "id": d.cards()[0]["id"]})
        assert d.recall("咖啡", "food") == []


def test_change_must_hide_previous_public_hint_without_inheriting_it(tmp_path):
    db = tmp_path / "v.db"
    with closing(Desk(db)) as d:
        card = save(d, "饮料我习惯少糖")
        d.dispatch({"op": "grant", "id": card["id"], "preview": card["hint"]})
        save(d, "以后饮料改成全糖")
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert d.recall("饮料怎么选", "food") == []
        assert not d.vm.recall(
            "饮料怎么选", domain_override="food", exposure_context=PUBLIC
        ).render_system_prefix()
    with closing(Desk(db)) as d:
        assert d.recall("饮料怎么选", "food") == ["以后饮料改成全糖"]


def test_public_authorized_hint_is_the_same_in_sdk_and_desk():
    with closing(Desk()) as d:
        card = save(d, "请保密，我需要少糖")
        d.dispatch({"op": "grant", "id": card["id"], "preview": card["hint"]})
        d.dispatch({"op": "switch", "context": PUBLIC})

        def prefix():
            return d.vm.recall(
                "饮料", domain_override="food", exposure_context=PUBLIC
            ).render_system_prefix()

        assert d.recall("饮料", "food") == [card["hint"]]
        assert card["hint"] in prefix() and card["text"] not in prefix()
        assert "less_sugar" not in prefix()


def test_previously_open_connection_and_permanent_change(tmp_path):
    db = str(tmp_path / "observer.db")
    with closing(CogniVM(db_path=db)) as owner:
        owner.ingest(OLD, immediate_confirm=True, domain="food")
        with closing(CogniVM(db_path=db)) as reader:
            assert OLD in coffee(reader)
            owner.ingest(NEW, immediate_confirm=True, domain="food")
            assert OLD not in coffee(reader)
            assert NEW in coffee(reader)


def test_explicit_temporary_choice_expires_and_restores_base(tmp_path):
    db = tmp_path / "overlay.db"
    with closing(Desk(db)) as d:
        save(d, OLD)
        card = save(d, "这次喝拿铁咖啡", temporary=True)
        assert card["expires"] > 0
        assert d.recall("咖啡", "food") == [card["text"]]
    with closing(Desk(db)) as d:
        assert d.recall("咖啡", "food") == [card["text"]]
        d.vm.purge_expired(card["expires"])
        assert d.recall("咖啡", "food") == [OLD]


def test_temporary_choice_never_leaks_to_someone_else():
    with closing(Desk()) as d:
        save(d, "以后饮料少糖")
        save(d, "今天给同事点一杯正常糖", temporary=True, subject="other")
        assert d.recall("我喝什么饮料", "food") == ["以后饮料少糖"]


def test_combined_draft_requires_explicit_preview_and_confirmation():
    with closing(Desk()) as d:
        d.dispatch({"op": "observe", "text": "饮料甜度我选少"})
        draft = d.dispatch({"op": "inspect", "text": "糖。"})
        assert draft["combined"] == "饮料甜度我选少糖。"
        assert not d.cards()
        with pytest.raises(ValueError):
            d.dispatch(
                {"op": "consent", "nonce": draft["nonce"], "draft": draft["combined"]}
            )
        assert not d.cards()
        checked = d.dispatch(
            {"op": "inspect", "text": draft["combined"], "fresh_input": True}
        )
        card = d.dispatch({"op": "consent", "nonce": checked["nonce"]})["cards"][0]
        assert card["hint"] and card["text"] == draft["combined"]


def test_manual_reconfirmation_is_a_new_version_without_old_grants(tmp_path):
    with closing(Desk(tmp_path / "restore.db")) as d:
        old = save(d, "饮料少糖")
        d.dispatch({"op": "grant", "id": old["id"], "preview": old["hint"]})
        save(d, "以后饮料改成全糖")
        assert d.cards()[-1]["inactive"]
        preview = d.dispatch({"op": "restore", "id": old["id"]})
        assert d.recall("饮料", "food") == ["以后饮料改成全糖"]
        new = d.dispatch({"op": "consent", "nonce": preview["nonce"]})["cards"][0]
        assert new["id"] != old["id"] and not new["granted"]
        assert d.recall("饮料", "food") == ["饮料少糖"]
        d.dispatch({"op": "switch", "context": PUBLIC})
        assert d.recall("饮料", "food") == []


def test_temporary_edit_must_not_destroy_the_base():
    with closing(Desk()) as d:
        old = save(d, OLD)
        p = d.dispatch({"op": "inspect", "id": old["id"], "text": "这次喝拿铁咖啡"})
        with pytest.raises(ValueError):
            d.dispatch({"op": "consent", "nonce": p["nonce"], "temporary": True})
        assert d.recall("咖啡", "food") == [OLD]


def test_old_file_with_no_version_evidence_needs_owner_review(tmp_path):
    db = tmp_path / "legacy.db"
    with closing(Desk(db)) as d:
        old = save(d, OLD)
        with d.vm.ledger._conn as sql:
            sql.execute("DROP VIEW inactive_versions")
            sql.execute("DROP TABLE memory_versions")
    with closing(Desk(db)) as d:
        assert d.cards()[0]["id"] == old["id"]
        assert d.cards()[0]["inactive"] and not d.recall("咖啡", "food")
        preview = d.dispatch({"op": "restore", "id": old["id"]})
        d.dispatch({"op": "consent", "nonce": preview["nonce"]})
        assert d.recall("咖啡", "food") == [OLD]


def test_interrupted_edit_hides_old_grant_before_desk_restarts(tmp_path, monkeypatch):
    db = tmp_path / "interrupt.db"
    with closing(Desk(db)) as desk:
        original = save(desk, "饮料少糖")
        desk.dispatch({"op":"grant", "id":original["id"], "preview":original["hint"]})
        def stop(_):
            raise RuntimeError("after commit")
        monkeypatch.setattr(desk, "remove", stop)
        edit = desk.dispatch({"op":"inspect", "text":"晚饭少盐", "id":original["id"]})
        with pytest.raises(RuntimeError):
            desk.dispatch({"op":"consent","nonce":edit["nonce"]})
        desk.dispatch({"op":"switch","context":PUBLIC})
        assert not desk.recall("饮料","food")


def test_confirming_non_desk_observation_never_mounts_a_desk_source():
    with closing(CogniVM()) as vm:
        with pytest.raises(ValueError):
            vm.ingest("我喝美式咖啡", session_id="desk-incomplete")
        assert not vm.consolidator.list_tentative()


def test_clock_at_lease_boundary_does_not_hide_the_base():
    with closing(Desk()) as d:
        save(d, OLD)
        temp = save(d, "这次改喝拿铁咖啡", temporary=True)
        assert d.recall("咖啡","food",clock=temp["expires"]-1)==[temp["text"]]
        assert d.recall("咖啡","food",clock=temp["expires"])==[OLD]
        assert len(d.cards()) == 2
