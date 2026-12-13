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


def test_lease_overrides_do_not_mutate_support_or_permanently_cancel_a_default():
    memory = CorrectionRegister()
    for s in ('first', 'second'):
        memory.observe(session_id=s, slot='formatter', value='black', created_at_ms=0)
    for value, start, ttl in [('outer', 10, 50), ('inner', 20, 10)]:
        memory.observe(session_id='third', slot='formatter', value=value, correction=True,
                       temporary=True, ttl_ms=ttl, created_at_ms=start)
    version = memory.version(slot='formatter')
    for at, expected in [(9, 'black'), (10, 'outer'), (20, 'inner'), (30, 'outer'), (60, 'black')]:
        assert [r.value for r in memory.recall('formatter', now_ms=at)] == [expected]
    assert memory.version(slot='formatter') == version
    assert memory.recall('outer', now_ms=60) == []
    assert memory.active(now_ms=60)[0].support_sessions == {'first','second'}


def test_revoke_interleaved_scopes_forget_indices_and_mutable_snapshots():
    import pytest
    m = CorrectionRegister(support_threshold=1)
    a = m.observe(session_id='s', slot='formatter', value='black')
    b = m.observe(session_id='s', slot='queue', value='rabbit')
    assert m.revoke(a.source_event_ids[0])
    c = m.observe(session_id='s', slot='database', value='sqlite')
    assert b.source_event_ids != c.source_event_ids
    with pytest.raises(ValueError):
        m.observe(session_id='s', slot='database', value='x', event_id=b.source_event_ids[0])
    with pytest.raises(ValueError):
        m.observe(session_id='s', slot='database', value='x', temporary=True)
    c.support_sessions.clear()
    assert m.recall('database')[0].support_sessions == {'s'}
    assert m.forget_slot('queue') == 1
    assert not m.revoke(b.source_event_ids[0]) and not m.recall('rabbit')
    assert [e.value for e in m.events()] == ['sqlite']


def test_revoke_each_of_two_successive_reversals():
    m = CorrectionRegister(support_threshold=1)
    for i, v in enumerate('ABA'):
        m.observe(session_id='same', slot='plan', value=v, correction=i>0, event_id=str(i))
    assert m.active()[0].value == 'A'
    assert m.revoke('2') and m.active()[0].value == 'B'
    assert m.revoke('1') and m.active()[0].value == 'A'
