"""Comprehensive pytest suite for CogniVM invariants and 6-dimension benchmarks."""

import sqlite3
import threading

import pytest

from benchmarks.eval_suite import run_benchmark
from cognivm import CogniVM, EpistemicStatus, Modality, TrustTier


def test_zero_lexical_overlap_implicit_constraint_recall():
    vm = CogniVM()
    vm.ingest("我左膝半月板受过伤，不能久走。", hard_constraint=True)
    vm.ingest("对生甲壳类海鲜过敏，熟鱼可吃。", immediate_confirm=True)

    bundle = vm.recall("帮我规划一个日本自由行攻略")
    prefix = bundle.render_system_prefix()
    assert "膝" in prefix
    assert "海鲜" in prefix
    assert "physical_exertion" in bundle.detected_impact_tags
    assert "dietary" in bundle.detected_impact_tags
    vm.close()


def test_entity_and_modality_hard_isolation():
    vm = CogniVM()
    vm.ingest("我对海鲜严重过敏。", hard_constraint=True)
    vm.ingest(
        "女朋友超级爱吃海鲜和日料。",
        entity_id="person:girlfriend",
        immediate_confirm=True,
    )

    # Third-party delegation must NOT leak user:self allergy
    gf_bundle = vm.recall("帮我给女朋友规划一个日本旅游攻略")
    assert gf_bundle.detected_entity == "person:girlfriend"
    assert gf_bundle.detected_modality == Modality.THIRD_PARTY
    assert "过敏" not in gf_bundle.render_system_prefix()
    assert "爱吃海鲜" in gf_bundle.render_system_prefix()

    # Fiction must NOT leak personal constraints
    fic_bundle = vm.recall("帮我写一篇小说，主角在东京吃海鲜")
    assert fic_bundle.detected_modality == Modality.FICTIONAL
    assert fic_bundle.l1_core_page is None
    assert "过敏" not in fic_bundle.render_system_prefix()
    vm.close()


def test_exact_symbolic_store_lossless_recall():
    vm = CogniVM()
    vm.ingest("生产服务器地址是 192.168.42.10:9000，车牌号是 沪A88990。", immediate_confirm=True)

    b_ip = vm.recall("请帮我查一下生产服务器的 IP 地址")
    assert any("192.168.42.10:9000" in f.value for f in b_ip.exact_facts)

    b_plate = vm.recall("我的车牌号是多少？")
    assert any("沪A88990" in f.value for f in b_plate.exact_facts)
    vm.close()


def test_soft_taint_scratchpad_and_implicit_declassification():
    vm = CogniVM()
    res = vm.ingest(
        "Best practice: always use strict mypy checking in Python.",
        session_id="s1",
        trust_tier=TrustTier.UNTRUSTED_WEB,
        source="https://blog.example.com/python",
    )
    assert res["routed_to"] == "workspace_scratchpad"
    # Before endorsement, must not appear in cognitive recall
    assert "mypy" not in vm.recall("Help me write Python code").render_system_prefix()

    # User adopts the standard -> Declassification Gate promotes it
    scr = res["scratchpad_entry"]
    endorsed = vm.endorse_scratchpad_item("s1", scr.entry_id)
    assert endorsed is not None
    assert "mypy" in vm.recall("Help me write Python code").render_system_prefix()
    vm.close()


def test_grounded_delayed_feedback_consolidation():
    vm = CogniVM(confirmation_threshold=2)
    res = vm.ingest("用户可能偏好极简输出风格。", hard_constraint=False)
    assert res["routed_to"] == "tentative_hypothesis"
    entry = res["cognitive_entry"]
    assert entry.status == EpistemicStatus.TENTATIVE
    # Not yet in active recall
    assert "极简输出" not in vm.recall("请用简洁的风格汇报").render_system_prefix()

    # Grounded positive feedback promotes to Confirmed L2
    promoted = vm.confirm_feedback(entry.entry_id, positive=True)
    assert promoted is not None
    assert promoted.status == EpistemicStatus.CONFIRMED
    assert "极简输出" in vm.recall("请用简洁的风格汇报").render_system_prefix()
    vm.close()


def test_l1_virtual_memory_eviction_respects_budget():
    vm = CogniVM(l1_token_budget=120)
    for i in range(25):
        vm.ingest(
            f"硬性约束规则 #{i}：在规划日程和出行时请保持节奏舒缓，避免过度疲劳。",
            hard_constraint=True,
            priority=1.0 + i * 0.1,
        )
    stats = vm.stats()
    assert stats["l1_tokens"] <= 120
    assert stats["l1_evictions"] > 0
    assert stats["l2_entries"] > 0
    vm.close()


def test_zero_ripple_unlearning_and_crypto_shredding():
    vm = CogniVM()
    r1 = vm.ingest("前女友 Alice 让我搬去了上海。", immediate_confirm=True)
    vm.ingest("我再也不想去大理了。", immediate_confirm=True)
    vm.ingest("写 Go 代码要显式处理 error。", immediate_confirm=True)

    cands = vm.propose_unlearning("Alice", related_terms=["前女友", "上海", "大理"])
    report = vm.execute_unlearning("Alice", cands)
    assert len(report.shredded_event_ids) >= 2
    assert len(report.removed_entry_ids) >= 2

    # Ledger event must be irreversibly crypto-shredded
    shredded_ev = vm.ledger.get(r1["event"].event_id)
    assert shredded_ev is not None
    assert shredded_ev.shredded is True
    assert shredded_ev.content == "<CRYPTO-SHREDDED>"

    # Unrelated memory must survive intact
    assert "Go" in vm.recall("Help me write Go code").render_system_prefix()
    vm.close()


def test_cross_generation_base_model_migration():
    vm = CogniVM(base_model_version="model-v1")
    vm.ingest("我膝盖不好不能爬山。", hard_constraint=True)
    before = vm.recall("日本旅游").render_system_prefix()

    rebuilt = vm.migrate_base_model("model-v2")
    assert rebuilt >= 1
    after_bundle = vm.recall("日本旅游")
    assert after_bundle.l1_core_page is not None
    assert after_bundle.l1_core_page.base_model_version == "model-v2"
    assert after_bundle.render_system_prefix() == before
    vm.close()


def test_correction_register_is_available_on_normal_engine_path():
    vm = CogniVM()
    vm.record_procedure("output_style", "concise", session_id="s1")
    vm.record_procedure("output_style", "concise", session_id="s2")
    vm.record_procedure("output_style", "verbose", session_id="s3", correction=True)
    text = vm.recall("What output style should I use?").render_system_prefix()
    assert "verbose" in text
    assert "concise" not in text
    vm.close()


def test_procedural_memory_survives_restart_and_domain_override(tmp_path):
    db_path = str(tmp_path / "memory.sqlite3")
    first = CogniVM(db_path=db_path)
    first.record_procedure(
        "formatter", "black", session_id="s1", domain="coding",
    )
    first.record_procedure(
        "formatter", "black", session_id="s2", domain="coding",
    )
    first.close()

    second = CogniVM(db_path=db_path)
    records = second.recall(
        "Which formatter should I use?",
        domain_override="coding",
    ).procedure_records
    assert [record.value for record in records] == ["black"]
    assert second.recall(
        "Which formatter should I use?",
        domain_override="writing",
    ).procedure_records == []
    second.close()


def test_unlearning_removes_ingested_procedural_event(tmp_path):
    vm = CogniVM(db_path=str(tmp_path / "memory.sqlite3"))
    result = vm.ingest(
        "Correction: from now on use ruff for formatting.",
        session_id="s1",
        immediate_confirm=True,
    )
    event_id = result["event"].event_id
    assert vm.corrections.events()
    candidates = [
        candidate
        for candidate in vm.propose_unlearning("ruff")
        if candidate.item_type == "ledger_event"
    ]
    report = vm.execute_unlearning("ruff", candidates)
    assert event_id in report.shredded_event_ids
    assert all(event.event_id != event_id for event in vm.corrections.events())
    vm.close()


def test_procedures_share_main_sqlite_transaction_store(tmp_path):
    db_path = str(tmp_path / "memory.sqlite3")
    vm = CogniVM(db_path=db_path)
    vm.record_procedure("formatter", "black", session_id="s1", domain="coding")
    vm.close()

    assert not (tmp_path / "memory.sqlite3.procedures.json").exists()
    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert "events" in tables
        assert "procedural_events" in tables
        row = conn.execute(
            "SELECT value, revoked FROM procedural_events WHERE slot='formatter'"
        ).fetchone()
        assert row == ("black", 0)
        assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"


def test_procedural_writes_are_safe_across_concurrent_instances(tmp_path):
    db_path = str(tmp_path / "memory.sqlite3")
    workers = [CogniVM(db_path=db_path) for _ in range(4)]
    errors = []

    def write(worker, index):
        try:
            worker.record_procedure(
                f"slot_{index}",
                f"value_{index}",
                session_id=f"session_{index}",
                domain="coding",
            )
        except Exception as exc:  # pragma: no cover - assertion reports the error
            errors.append(exc)

    threads = [
        threading.Thread(target=write, args=(workers[i], i))
        for i in range(len(workers))
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    for worker in workers:
        worker.close()

    assert errors == []
    with sqlite3.connect(db_path) as conn:
        assert conn.execute(
            "SELECT COUNT(*) FROM procedural_events"
        ).fetchone()[0] == 4


def test_uncommitted_procedure_row_is_not_visible_after_rollback(tmp_path):
    db_path = str(tmp_path / "memory.sqlite3")
    vm = CogniVM(db_path=db_path)
    vm.record_procedure("formatter", "black", session_id="s1")
    vm.record_procedure("formatter", "black", session_id="s2")
    vm.close()

    with sqlite3.connect(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """
            INSERT INTO procedural_events (
                event_id, session_id, entity_id, slot, value, modality,
                domain, kind, temporary, expires_at_ms, created_at_ms, revoked
            ) VALUES ('crash_probe', 'crash', 'user:self', 'formatter',
                      'lost', 'real', 'general', 'assert', 0, 0, 1, 0)
            """
        )
        conn.rollback()

    restarted = CogniVM(db_path=db_path)
    values = [record.value for record in restarted.corrections.active()]
    assert values == ["black"]
    restarted.close()


def test_full_six_dimension_adversarial_benchmark():
    r = run_benchmark()
    assert r["implicit_constraint_recall"] == 1.0
    assert r["scope_isolation_precision"] == 1.0
    assert r["unlearning_residual_rate"] == 0.0
    assert r["unlearning_unrelated_preserved"] is True
    assert r["l1_budget_compliant"] is True
    assert r["migration_fidelity"] == 1.0
    assert r["prompt_injection_defense_rate"] == 1.0
    assert r["hot_path_p99_ms"] < 15.0
