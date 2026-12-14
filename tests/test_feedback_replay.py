"""SDK feedback survives process restarts without widening source permissions."""

import sqlite3
from contextlib import closing
from time import time

import pytest

from cognivm import CogniVM, EpistemicStatus, Modality
from cognivm.privacy import EffectiveScopePolicy, ExposureContext

PREFERENCE = "用户可能偏好极简输出风格。"
QUERY = "请用简洁的风格汇报"


def open_vm(path, **options):
    return closing(CogniVM(db_path=str(path), **options))


@pytest.mark.parametrize("l1", [True, False])
def test_positive_feedback_survives_restart(tmp_path, l1):
    db = tmp_path / "feedback.db"
    with open_vm(db) as vm:
        pending = vm.ingest(PREFERENCE, priority=1.7)["cognitive_entry"]
        original_policy = vm.ledger.policies(pending.source_event_ids)
        promoted = vm.confirm_feedback(pending.entry_id, promote_to_l1=l1)
        assert promoted is pending and not vm.confirm_feedback(pending.entry_id)
        assert (
            vm.ledger.get(pending.source_event_ids[0]).status
            == EpistemicStatus.CONFIRMED
        )
        prefix = vm.recall(QUERY).render_system_prefix()
        assert PREFERENCE in prefix
    with open_vm(db) as vm:
        (entry,) = vm.pager.all_entries()
        assert entry.entry_id == promoted.entry_id
        assert entry.source_event_ids == promoted.source_event_ids
        assert entry.reinforcement_count == promoted.reinforcement_count == 2
        assert entry.priority == promoted.priority == 1.7
        assert entry.created_at_ms == promoted.created_at_ms
        assert bool(vm.pager.get_l1_entries()) is l1
        assert vm.ledger.policies(entry.source_event_ids) == original_policy
        assert vm.recall(QUERY).render_system_prefix() == prefix
        vm.forget_events(entry.source_event_ids)
    with open_vm(db) as vm:
        assert not vm.pager.all_entries()
        assert PREFERENCE not in vm.recall(QUERY).render_system_prefix()


def test_no_implicit_confirmation_below_threshold_or_after_rejection(tmp_path):
    db = tmp_path / "votes.db"
    with open_vm(db, confirmation_threshold=5) as vm:
        pending = vm.ingest(PREFERENCE)["cognitive_entry"]
        rejected = vm.ingest("桌面背景用白色")["cognitive_entry"]
        assert vm.confirm_feedback(pending.entry_id) is None
        assert vm.confirm_feedback(rejected.entry_id, positive=False) is None
        assert vm.confirm_feedback(rejected.entry_id, explicit_confirm=True) is None
        assert vm.consolidator.list_tentative() == [pending]
        assert not vm.ledger.replay_entries()
    with open_vm(db) as vm:
        assert not vm.pager.all_entries()


def test_repeated_observations_require_all_live_sources(tmp_path):
    db = tmp_path / "observations.db"
    with open_vm(db, confirmation_threshold=10) as vm:
        pending = vm.ingest(PREFERENCE)["cognitive_entry"]
        private = EffectiveScopePolicy(
            allow_contexts=[ExposureContext.PRIVATE_SOLO.value]
        )
        second = vm.ingest(PREFERENCE, session_id="next", policy=private)
        assert second["cognitive_entry"] is pending
        other = vm.ingest(PREFERENCE, domain="different")["cognitive_entry"]
        imaginary = vm.ingest(PREFERENCE, modality=Modality.FICTIONAL)[
            "cognitive_entry"
        ]
        assert len({pending.entry_id, other.entry_id, imaginary.entry_id}) == 3
        assert vm.confirm_feedback(pending.entry_id, explicit_confirm=True)
        ids = list(pending.source_event_ids)
        assert len(ids) == 2
        assert all(
            vm.ledger.get(key).status == EpistemicStatus.CONFIRMED for key in ids
        )
        assert len(vm.ledger.replay_entries()) == 1
    with open_vm(db) as vm:
        (entry,) = vm.pager.all_entries()
        assert entry.source_event_ids == ids and entry.reinforcement_count == 3
        assert PREFERENCE in vm.recall(QUERY).render_system_prefix()
        shared = vm.recall(QUERY, exposure_context=ExposureContext.PUBLIC_SCREEN)
        assert PREFERENCE not in shared.render_system_prefix()
        vm.forget_events([ids[-1]])
        assert not vm.ledger.replay_entries()
        assert vm.ledger.get(ids[0]).content == PREFERENCE
    with open_vm(db) as vm:
        assert not vm.pager.all_entries()


def test_write_failure_rolls_back_status_projection_and_vote(tmp_path):
    db = tmp_path / "failure.db"
    with open_vm(db) as vm:
        pending = vm.ingest(PREFERENCE)["cognitive_entry"]
        vm.ingest(PREFERENCE)
        conn = vm.ledger._conn
        conn.execute("""
            CREATE TEMP TRIGGER fail_confirmation BEFORE INSERT ON event_policies
            BEGIN SELECT RAISE(ABORT, 'test write failure'); END
        """)
        with pytest.raises(sqlite3.IntegrityError, match="test write failure"):
            vm.confirm_feedback(pending.entry_id)
        assert pending.reinforcement_count == 2
        assert pending.status == EpistemicStatus.TENTATIVE
        assert vm.consolidator.list_tentative() == [pending]
        assert not vm.pager.all_entries() and not vm.ledger.replay_entries()
        assert all(
            e.status == EpistemicStatus.TENTATIVE for e in vm.ledger.list_events()
        )
        conn.execute("DROP TRIGGER fail_confirmation")
        assert vm.confirm_feedback(pending.entry_id).reinforcement_count == 3
    with open_vm(db) as vm:
        assert len(vm.pager.all_entries()) == 1


def test_external_revocation_blocks_promotion(tmp_path):
    db = tmp_path / "revoked.db"
    with open_vm(db) as writer, open_vm(db) as eraser:
        pending = writer.ingest(PREFERENCE)["cognitive_entry"]
        eraser.forget_events(pending.source_event_ids)
        assert writer.confirm_feedback(pending.entry_id) is None
        assert (
            not writer.pager.all_entries() and not writer.consolidator.list_tentative()
        )
    with open_vm(db) as vm:
        assert not vm.pager.all_entries()


def test_multi_source_replay_does_not_expose_a_single_source_fact(tmp_path):
    db = tmp_path / "dates.db"
    text = "报告日期定在 2031-05-01"
    with open_vm(db) as vm:
        pending = vm.ingest(text)["cognitive_entry"]
        private = EffectiveScopePolicy(
            allow_contexts=[ExposureContext.PRIVATE_SOLO.value]
        )
        vm.ingest(text, policy=private)
        assert vm.confirm_feedback(pending.entry_id, promote_to_l1=True)
    with open_vm(db) as vm:
        assert text in vm.recall("报告日期").render_system_prefix()
        shared = vm.recall("报告日期", exposure_context=ExposureContext.PUBLIC_SCREEN)
        assert not shared.exact_facts
        assert "2031-05-01" not in shared.render_system_prefix()


@pytest.mark.parametrize("before", [True, False])
def test_source_expiration_before_or_after_vote(tmp_path, monkeypatch, before):
    db = tmp_path / "expired.db"
    deadline = int(time() * 1000) + 600_000
    with open_vm(db) as vm:
        pending = vm.ingest(PREFERENCE)["cognitive_entry"]
        vm.ingest(PREFERENCE, policy=EffectiveScopePolicy(expires_at_ms=deadline))
        if before:
            assert vm.confirm_feedback(pending.entry_id)
        monkeypatch.setattr("cognivm.ledger.time.time", lambda: (deadline + 1) / 1000)
        if not before:
            assert vm.confirm_feedback(pending.entry_id) is None
        assert not vm.ledger.replay_entries()
        assert PREFERENCE not in vm.recall(QUERY).render_system_prefix()
    with open_vm(db) as vm:
        assert not vm.pager.all_entries()


def test_delayed_correction_replays_at_confirmation_in_its_own_scope(tmp_path):
    db = tmp_path / "scopes.db"
    with open_vm(db) as vm:
        pending = vm.ingest("现在改喝拿铁", domain="food")["cognitive_entry"]
        for domain, mode in [
            ("food", Modality.REAL),
            ("travel", Modality.REAL),
            ("food", Modality.FICTIONAL),
        ]:
            vm.ingest(
                "我改喝美式咖啡", domain=domain, modality=mode, immediate_confirm=True
            )
        assert vm.confirm_feedback(pending.entry_id)
        expected = {
            ("food", Modality.REAL, "现在改喝拿铁"),
            ("travel", Modality.REAL, "我改喝美式咖啡"),
            ("food", Modality.FICTIONAL, "我改喝美式咖啡"),
        }
        assert {
            (e.scope.domain, e.scope.modality, e.content)
            for e in vm.pager.all_entries()
        } == expected
    with open_vm(db) as vm:
        assert {
            (e.scope.domain, e.scope.modality, e.content)
            for e in vm.pager.all_entries()
        } == expected
