"""Counterexamples to stronger claims about frozen retrieval.

These tests pass when a documented limitation is reproducible. They do
not measure the performance of a reader or modify the ranking policy.
"""
from cognivm.recall import SessionMemory
from memeval.protocol import inputs


def test_monthly_reversals_hide_latest_conditional_exception():
    # Two years of alternating defaults, followed by an explicit exception.
    history = [
        [f"{2023 + i // 12}-{1 + i % 12:02d} I prefer {('email', 'chat')[i % 2]} "
         "as my notification channel at work."]
        for i in range(24)
    ]
    history.append(["2025-01 Keep the default, but phone me during pager duty."])
    memory = SessionMemory(history)
    question = "Which notification channel do I prefer at work when on call?"
    # The one current exception is absent from the five selected sessions.
    assert 24 not in memory.retrieve(question, 5)
    assert memory.retrieve(question, 1) == [23]


def test_sarcasm_outranks_plain_language_correction():
    memory = SessionMemory([
        ["Oh yes, I just love receiving notifications at dawn. /s"],
        ["Seriously, ping me only after lunch."],
    ])
    assert memory.retrieve("When do I love receiving notifications?", 1) == [0]


def test_synonym_change_can_reverse_retrieval():
    memory = SessionMemory([
        ["I travel to the office by subway."],
        ["The paint on the train in this photo looks nice."],
    ])
    assert memory.retrieve("Do I ride the subway?", 1) == [0]
    assert memory.retrieve("Do I ride the train?", 1) == [1]


def test_record_removal_can_leave_a_deducible_fact():
    history = [
        ["The planning meeting is on Thursday."],
        ["The planning meeting falls one day after my gym class."],
        ["My gym class is on Wednesday."],
        ["I have a new desk."],
    ]
    # Rebuild the index from scratch after removing the direct assertion.
    remaining = history[1:]
    memory = SessionMemory(remaining)
    top = memory.retrieve("When is the planning meeting relative to gym class?", 2)
    assert set(top) == {0, 1}
    clues = " ".join(remaining[i][0] for i in top)
    assert "Thursday" not in clues
    assert "one day after" in clues and "Wednesday" in clues
    # A deterministic reader suffices to recover the day from both clues.
    days = "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
    gym_day = next(i for i, day in enumerate(days) if day in clues)
    assert days[(gym_day + 1) % 7] in history[0][0]


def test_assistant_echo_does_not_enter_user_index():
    cue = "green notebook"
    other = {"role": "user", "content": "I bought paper."}
    row = {"question": cue, "haystack_sessions": [
        [{"role": "user", "content": cue}], [other],
    ]}
    q, before = inputs(row)
    row["haystack_sessions"][1].append({"role": "assistant", "content": cue})
    _, after = inputs(row)
    assert before == after
    assert SessionMemory(after).retrieve(q, 1) == [0]
