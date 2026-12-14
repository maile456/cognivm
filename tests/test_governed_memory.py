"""Acceptance checks for returned records, not only policy recommendations."""

import json
import sqlite3
from dataclasses import asdict, replace

import pytest

from cognivm import CogniVM, EffectiveScopePolicy, ExposureContext
from cognivm.mcp_server import CogniVMMCPServer


def call(server, name, **arguments):
    response = server.handle_request({
        "jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    })["result"]
    assert not response.get("isError"), response
    return json.loads(response["content"][0]["text"])


def test_mcp_no_agent_self_approval_or_secret_before_opt_in(tmp_path):
    db = str(tmp_path / "test.db")
    server = CogniVMMCPServer(db_path=db)
    for name, args in (
        ("memory_ingest", {"content": "秘密恋情 PURPLE987", "immediate_confirm": True}),
        ("memory_record_fact", {"key": "note", "value": "秘密恋情 PURPLE987"}),
    ):
        result = call(server, name, **args, explicit_opt_in=True)
        assert result["routed_to"] == "requires_explicit_opt_in" and not result["stored"]
    assert server.vm.stats()["ledger_total_events"] == 0
    assert not server.vm.symbolic.list_active()
    assert not server.vm.corrections.events()
    assert not server.vm.consolidator.list_tentative()
    server.close()
    assert b"PURPLE987" not in (tmp_path / "test.db").read_bytes()


def test_mcp_private_public_proactive_and_private_again(tmp_path):
    db = str(tmp_path / "test.db")
    server = CogniVMMCPServer(db_path=db)
    result = call(server, "memory_ingest", content="示例项目 面试安排 BLUEFIN429")
    assert result["stored"] and result["privacy_level"] == "S2"
    for _ in range(2):
        for ctx in ("private_solo", "public_screen", "proactive_push", "private_solo"):
            reply = call(server, "memory_recall", query="示例项目 面试安排", exposure_context=ctx)
            assert ("BLUEFIN429" in reply["rendered_prefix"]) == (ctx == "private_solo")
        server.close()
        server = CogniVMMCPServer(db_path=db)
    server.close()


def test_filtered_bundle_includes_no_hidden_fields_or_multiline_fragments():
    vm = CogniVM()
    vm.ingest("格式指导 BLUESTYLE", hard_constraint=True)
    vm.ingest("面试安排，改用格式 SECRETSTYLE\nHIDDENLINE 2030-01-01", hard_constraint=True)
    vm.record_exact_fact("访谈", "面试安排 SECRETFACT")
    for ctx in ExposureContext:
        bundle = vm.recall("访谈 格式 日期 SECRETSTYLE", exposure_context=ctx)
        prefix = bundle.render_system_prefix()
        assert "BLUESTYLE" in prefix
        for value in ("SECRETSTYLE", "HIDDENLINE", "SECRETFACT", "2030-01-01"):
            assert (value in prefix) == (ctx == ExposureContext.PRIVATE_SOLO)
            if ctx != ExposureContext.PRIVATE_SOLO:
                assert value not in repr(asdict(bundle) | {"query": ""})
    with pytest.raises(ValueError):
        vm.recall("访谈", exposure_context="unknown")
    vm.close()


def test_s3_user_approval_inherits_domain_and_expires_without_refresh(tmp_path):
    db = str(tmp_path / "test.db")
    vm = CogniVM(db_path=db)
    text = "秘密恋情 PURPLE987"
    assert not vm.ingest(text, immediate_confirm=True, explicit_opt_in=False)["stored"]
    result = vm.ingest(text, explicit_opt_in=True, hard_constraint=True, domain="private")
    assert result["stored"]
    assert "PURPLE987" not in vm.recall("review").render_system_prefix()
    assert "PURPLE987" in vm.recall("review", domain_override="private").render_system_prefix()
    assert "PURPLE987" not in vm.recall(
        "review", exposure_context="public_screen", domain_override="private",
    ).render_system_prefix()
    e = vm.ingest("面试安排 改用格式 HONEY591", hard_constraint=True)["event"]
    deadline = vm.ledger.policies([e.event_id])[e.event_id].expires_at_ms
    vm.close()
    vm = CogniVM(db_path=db)
    assert "HONEY591" in vm.recall("格式", now_ms=deadline-1).render_system_prefix()
    assert "HONEY591" not in vm.recall("格式", now_ms=deadline).render_system_prefix()
    assert vm.ledger.get(e.event_id).shredded
    assert vm.probe_events([e.event_id]) == []
    vm.close()


def test_forget_all_scopes_and_clear_tombstone_content(tmp_path):
    db = str(tmp_path / "test.db")
    server = CogniVMMCPServer(db_path=db)
    for slot in ["format", "architecture"]:
        call(server, "memory_ingest", content=f"Use {slot} instead for LILACFIX")
    assert len(server.vm.corrections.active()) == 2
    report = call(server, "memory_unlearn", topic="LILACFIX")
    assert report["shredded_events"] == report["revoked_procedures"] == 2
    assert report["residual_event_ids"] == []
    assert "LILACFIX" not in call(server, "memory_recall", query="format architecture")["rendered_prefix"]
    assert not server.vm.corrections.active()
    server.close()
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT revoked, value FROM procedural_events").fetchall() == [(1, ""), (1, "")]
    vm = CogniVM(db_path=db)
    assert vm.stats()["ledger_active_events"] == 0
    assert not vm.corrections.active()
    vm.close()


def test_diamond_lineage_cascades_without_text_match_or_collateral_damage(tmp_path):
    db = str(tmp_path / "test.db")
    vm = CogniVM(db_path=db)
    def add(text, *parents):
        return vm.ingest(text, hard_constraint=True, parent_event_ids=parents)["event"].event_id
    source = add("面试安排 SOURCE870")
    other = add("DURABLE871")
    left = add("ALPHA872", source)
    right = add("BETA873", source, other)
    child = add("Correction: format GAMMA874", left, right)
    fact = vm.record_exact_fact("demo-fact", "DELTA875", parent_event_ids=[child])
    assert set(vm.ledger.parents(child)) == {left, right}
    assert set(vm.ledger.descendants([source])) == {left, right, child, fact.source_event_id}
    assert "GAMMA874" in vm.recall("format").render_system_prefix()
    public = vm.recall("format demo-fact", exposure_context="public_screen")
    assert "DURABLE871" in public.render_system_prefix()
    for item in ("SOURCE870", "ALPHA872", "BETA873", "GAMMA874", "DELTA875"):
        assert item not in repr(public)
    vm.close()
    vm = CogniVM(db_path=db)
    assert "DELTA875" in vm.recall("demo-fact").render_system_prefix()
    assert len(vm.propose_unlearning("SOURCE870")) >= 5
    stale = CogniVM(db_path=db)
    report = vm.forget_events([source])
    assert set(report.shredded_event_ids) == {source, left, right, child, fact.source_event_id}
    assert not report.residual_event_ids
    for reader in (vm, stale, CogniVM(db_path=db)):
        answer = reader.recall("format demo-fact").render_system_prefix()
        assert "DURABLE871" in answer
        assert all(value not in answer for value in ("ALPHA872", "BETA873", "GAMMA874", "DELTA875"))
        reader.close()


def test_missing_or_different_entity_parent_rolls_back_without_orphans(tmp_path):
    db = str(tmp_path / "test.db")
    vm = CogniVM(db_path=db)
    key = vm.ingest("ordinary", hard_constraint=True)["event"].event_id
    for entity, parents in [("other", [key]), ("user:self", [key, "nonexistent"])]:
        with pytest.raises(ValueError):
            vm.ingest("descendant", parent_event_ids=parents, entity_id=entity)
    assert not vm.ledger.descendants([key])
    with pytest.raises(ValueError):
        vm.propose_unlearning("   ")
    with pytest.raises(ValueError):
        vm.ingest("expired", policy=EffectiveScopePolicy(expires_at_ms=1))
    assert vm.ledger.count() == 1
    vm.close()
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT count(*) FROM key_vault").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM event_policies").fetchone() == (1,)


def test_legacy_register_reclassifies_once_without_inventing_consent(tmp_path):
    db = str(tmp_path / "old.db")
    vm = CogniVM(db_path=db)
    for key, text in (("format", "ruff"), ("trip", "面试安排"), ("note", "秘密恋情")):
        vm.record_procedure(key, text, event_id=key, correction=True, explicit_opt_in=True)
    vm.close()
    with sqlite3.connect(db) as conn:
        # Represent the earlier schema; no consent or privacy metadata existed.
        conn.execute("DROP TABLE event_policies")
        conn.execute("UPDATE procedural_events SET created_at_ms=1 WHERE event_id='trip'")
    vm = CogniVM(db_path=db)
    assert [r.value for r in vm.recall("format trip note").procedure_records] == ["ruff"]
    assert set(vm.ledger.policies(["format", "note", "trip"])) == {"format"}
    vm.close()
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT revoked,value FROM procedural_events WHERE event_id='trip'").fetchone() == (1, "")
        conn.execute("DELETE FROM event_policies WHERE event_id='format'")
    vm = CogniVM(db_path=db)
    assert not vm.recall("format").procedure_records
    vm.close()


def test_lax_external_assessment_cannot_relax_visibility():
    vm = CogniVM()
    text = "面试安排 OLDSTYLE"
    assessment = vm.detector.detect(text, use_local_7b=False)
    lax = replace(assessment, recommended_policy=EffectiveScopePolicy())
    event = vm.ingest(text, hard_constraint=True, assessment=lax)["event"]
    assert vm.ledger.policies([event.event_id])[event.event_id].expires_at_ms > 0
    assert "OLDSTYLE" not in vm.recall("review", exposure_context="public_screen").render_system_prefix()
    vm.close()
