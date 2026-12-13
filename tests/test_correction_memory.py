from cognivm import CorrectionRegister, Modality


def test_repeated_correction_supersedes_old_value():
    memory = CorrectionRegister(support_threshold=2)
    memory.observe(session_id="s1", slot="formatter", value="black")
    memory.observe(session_id="s2", slot="formatter", value="black")
    assert [r.value for r in memory.active()] == ["black"]
    memory.observe(session_id="s3", slot="formatter", value="ruff", correction=True)
    assert [r.value for r in memory.active()] == ["ruff"]


def test_duplicate_session_does_not_inflate_support():
    memory = CorrectionRegister(support_threshold=2)
    memory.observe(session_id="s1", slot="formatter", value="black")
    memory.observe(session_id="s1", slot="formatter", value="black")
    assert memory.active() == []
    memory.observe(session_id="s2", slot="formatter", value="black")
    assert [r.value for r in memory.active()] == ["black"]


def test_a_b_a_and_event_revoke_restore_previous_value():
    memory = CorrectionRegister(support_threshold=1)
    memory.observe(session_id="s1", slot="plan", value="A")
    correction = memory.observe(session_id="s2", slot="plan", value="B", correction=True)
    assert [r.value for r in memory.active()] == ["B"]
    memory.revoke(correction.source_event_ids[-1])
    assert [r.value for r in memory.active()] == ["A"]


def test_temporary_instruction_expires_without_llm_call():
    memory = CorrectionRegister(support_threshold=1)
    memory.observe(
        session_id="s1", slot="output", value="verbose", temporary=True,
        ttl_ms=100, created_at_ms=1000,
    )
    assert [r.value for r in memory.active(now_ms=1050)] == ["verbose"]
    assert memory.active(now_ms=1100) == []


def test_scope_and_modality_isolation():
    memory = CorrectionRegister(support_threshold=1)
    memory.observe(session_id="s1", slot="tone", value="terse",
                   entity_id="user:self", domain="coding")
    memory.observe(session_id="s2", slot="tone", value="warm",
                   entity_id="person:other", domain="coding")
    memory.observe(session_id="s3", slot="tone", value="dramatic",
                   entity_id="user:self", modality=Modality.FICTIONAL)
    assert [r.value for r in memory.recall("tone", domain="coding")] == ["terse"]
    assert memory.recall("tone", modality=Modality.FICTIONAL)[0].value == "dramatic"


def test_recall_handles_common_plural_slot_forms_without_embeddings():
    memory = CorrectionRegister(support_threshold=1)
    memory.observe(session_id="s1", slot="response", value="include examples")
    assert [r.value for r in memory.recall("How should responses be written?")] == [
        "include examples"
    ]
    memory.observe(session_id="s2", slot="tests", value="pytest")
    assert [r.value for r in memory.recall("Which test tool should I use?")] == [
        "pytest"
    ]


def test_repeated_correction_in_same_session_does_not_change_winner():
    memory = CorrectionRegister(support_threshold=1)
    memory.observe(session_id="s1", slot="formatter", value="black")
    first = memory.observe(
        session_id="s2", slot="formatter", value="ruff", correction=True,
    )
    second = memory.observe(
        session_id="s2", slot="formatter", value="ruff", correction=True,
    )
    assert first.correction_count == 1
    assert second.correction_count == 2
    assert [r.value for r in memory.active()] == ["ruff"]
