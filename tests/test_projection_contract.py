"""A derived memory must obey the confirmation and scope of its source."""

import sqlite3
from contextlib import closing

import pytest

from cognivm import CogniVM, EpistemicStatus, Modality


STYLE = "以后都用 Markdown 格式"
DATE = "活动日期 2031-05-01"


@pytest.mark.parametrize("vote", ["pending", "negative"])
def test_unconfirmed_style_never_becomes_an_instruction(tmp_path, vote):
    db = str(tmp_path / "style.db")
    with closing(CogniVM(db_path=db)) as vm:
        result = vm.ingest(STYLE)
        assert result["event"].status == EpistemicStatus.TENTATIVE
        if vote == "negative":
            vm.confirm_feedback(result["cognitive_entry"].entry_id, positive=False)
            assert vm.stats()["tentative_hypotheses"] == 0
        assert not vm.recall("Markdown").procedure_records
        assert STYLE not in vm.recall("Markdown").render_system_prefix()
        assert not vm.ledger.list_procedural_events()
    with closing(CogniVM(db_path=db)) as vm:
        assert not vm.recall("Markdown").procedure_records
        assert not vm.corrections.active()


def test_pending_date_cannot_displace_a_confirmed_date(tmp_path):
    db = str(tmp_path / "date.db")
    with closing(CogniVM(db_path=db)) as vm:
        vm.ingest(DATE, immediate_confirm=True)
        rejected = vm.ingest("活动日期 2031-05-02")
        vm.confirm_feedback(rejected["cognitive_entry"].entry_id, positive=False)
        assert [f.value for f in vm.recall("活动日期").exact_facts] == ["2031-05-01"]
        assert not rejected["exact_facts"]
    with closing(CogniVM(db_path=db)) as vm:
        assert [f.value for f in vm.recall("活动日期").exact_facts] == ["2031-05-01"]


def test_promote_projections_once_only_when_confirmation_succeeds(tmp_path):
    db = str(tmp_path / "confirm.db")
    with closing(CogniVM(db_path=db, confirmation_threshold=4)) as vm:
        pending = vm.ingest(f"{STYLE} {DATE}")["cognitive_entry"]
        assert vm.confirm_feedback(pending.entry_id) is None
        assert not vm.corrections.active() and not vm.symbolic.list_active()
        assert vm.confirm_feedback(pending.entry_id, explicit_confirm=True)
        assert not vm.confirm_feedback(pending.entry_id, explicit_confirm=True)
        result = vm.recall("Markdown 活动日期")
        assert [p.value for p in result.procedure_records] == [pending.content]
        assert [f.value for f in result.exact_facts] == ["2031-05-01"]
        assert len(vm.ledger.list_procedural_events()) == 1
    with closing(CogniVM(db_path=db)) as vm:
        assert vm.recall("Markdown 活动日期").render_system_prefix() == result.render_system_prefix()
        assert len(vm.ledger.list_procedural_events()) == 1


@pytest.mark.parametrize("hard", [True, False], ids=["resident", "paged"])
@pytest.mark.parametrize(
    ("other", "scope"),
    [
        ("在小说中我喜欢咖啡", {"modality": Modality.FICTIONAL}),
        ("假设我喜欢咖啡", {"modality": Modality.HYPOTHETICAL}),
        ("同事喜欢咖啡", {"entity_id": "person:colleague"}),
        ("旅行带咖啡", {"domain": "travel"}),
    ],
)
def test_only_compatible_entries_survive_page_reuse(tmp_path, hard, other, scope):
    db = str(tmp_path / "scope.db")
    with closing(CogniVM(db_path=db)) as vm:
        vm.ingest("早上喜欢咖啡", immediate_confirm=True, hard_constraint=hard)
        vm.ingest(other, immediate_confirm=True, hard_constraint=hard, **scope)

    with closing(CogniVM(db_path=db)) as vm:
        for _ in range(2):
            prefix = vm.recall("咖啡", modality_override=Modality.REAL).render_system_prefix()
            assert "早上喜欢咖啡" in prefix
            assert other not in prefix
            if "domain" in scope:
                assert other in vm.recall("咖啡", domain_override="travel").render_system_prefix()


def test_fictional_date_cannot_overwrite_real_exact_fact(tmp_path):
    db = str(tmp_path / "facts.db")
    with closing(CogniVM(db_path=db)) as vm:
        vm.ingest(DATE, immediate_confirm=True)
        vm.ingest("故事日期 2032-09-03", immediate_confirm=True, modality=Modality.FICTIONAL)
    with closing(CogniVM(db_path=db)) as vm:
        bundle = vm.recall("活动日期", modality_override=Modality.REAL)
        assert [f.value for f in bundle.exact_facts] == ["2031-05-01"]
        assert "2032-09-03" not in bundle.render_system_prefix()


def test_natural_chinese_request_matches_the_explicit_slot():
    with closing(CogniVM()) as vm:
        vm.record_procedure("格式", "Markdown", correction=True)
        for query in ["格式", "请按格式回复", "Markdown"]:
            assert [r.value for r in vm.recall(query).procedure_records] == ["Markdown"]
        assert not vm.recall("请按时回复").procedure_records
        assert not vm.recall("请按格式回复", domain_override="travel").procedure_records


@pytest.mark.parametrize("delayed", [False, True])
def test_failed_automatic_procedure_rolls_back_confirmation(tmp_path, delayed):
    db = str(tmp_path / "rollback.db")
    with closing(CogniVM(db_path=db)) as vm:
        sql = vm.ledger._conn
        sql.execute("""
            CREATE TEMP TRIGGER fail_projection BEFORE INSERT ON procedural_events
            BEGIN SELECT RAISE(ABORT, 'procedure projection failed'); END
        """)
        if delayed:
            pending = vm.ingest(STYLE)["cognitive_entry"]
        with pytest.raises(sqlite3.IntegrityError, match="procedure projection failed"):
            if delayed:
                vm.confirm_feedback(pending.entry_id)
            else:
                vm.ingest(STYLE, immediate_confirm=True)
        assert not vm.ledger.replay_entries() and not vm.pager.all_entries()
        assert not vm.corrections.active() and not vm.ledger.list_procedural_events()
        if delayed:
            assert pending.status == EpistemicStatus.TENTATIVE
            assert pending.reinforcement_count == 1
            assert vm.ledger.get(pending.source_event_ids[0]).status == EpistemicStatus.TENTATIVE
            sql.execute("DROP TRIGGER fail_projection")
            assert vm.confirm_feedback(pending.entry_id)
            assert [r.value for r in vm.recall("Markdown").procedure_records] == [STYLE]
        else:
            assert not vm.ledger.list_events()
    with closing(CogniVM(db_path=db)) as vm:
        assert bool(vm.recall("Markdown").procedure_records) == delayed


def test_legacy_unconfirmed_projection_is_ignored(tmp_path):
    db = str(tmp_path / "legacy.db")
    with closing(CogniVM(db_path=db)) as vm:
        vm.ingest(STYLE)
        with vm.ledger._conn as sql:
            sql.execute("""
                INSERT OR REPLACE INTO procedural_events
                SELECT event_id,session_id,entity_id,'output_style','',modality,
                       domain,'correct',0,0,created_at_ms,0 FROM events
            """)
    with closing(CogniVM(db_path=db)) as vm:
        assert not vm.ledger.list_procedural_events()
        assert not vm.corrections.active()
        assert not vm.recall("Markdown").procedure_records


def test_multi_source_promotion_does_not_create_single_source_projections(tmp_path):
    db = str(tmp_path / "consensus.db")
    text = f"{STYLE} {DATE}"
    with closing(CogniVM(db_path=db)) as vm:
        pending = vm.ingest(text)["cognitive_entry"]
        assert vm.ingest(text, session_id="next")["cognitive_entry"] is pending
        assert vm.confirm_feedback(pending.entry_id)
        assert text in vm.recall("Markdown 活动日期").render_system_prefix()
        assert not vm.corrections.active() and not vm.symbolic.list_active()
    with closing(CogniVM(db_path=db)) as vm:
        assert not vm.corrections.active() and not vm.symbolic.list_active()
        vm.forget_events([pending.source_event_ids[-1]])
        assert text not in vm.recall("Markdown 活动日期").render_system_prefix()


def test_workbench_records_are_not_sdk_procedure_or_fact_sources(tmp_path):
    db = str(tmp_path / "workspace.db")
    with closing(CogniVM(db_path=db)) as vm:
        vm.ingest(f"{STYLE} {DATE}", session_id="desk-demo", immediate_confirm=True)
        assert not vm.corrections.active() and not vm.symbolic.list_active()
    with closing(CogniVM(db_path=db)) as vm:
        assert not vm.corrections.active() and not vm.symbolic.list_active()
