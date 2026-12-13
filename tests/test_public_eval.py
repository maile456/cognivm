from memeval.public_eval import _explicit_corrections, _projection_order


def test_correction_cue_is_explicit_only():
    assert _explicit_corrections("Actually, switch to black formatting from now on")
    assert not _explicit_corrections("Please explain the formatter")


def test_projection_is_text_only_and_deterministic():
    sessions = [
        ["We use tabs in this repository."],
        ["Actually, switch to spaces from now on."],
        ["The weather is sunny."],
    ]
    first, first_stats = _projection_order(sessions, "What formatting should we use?")
    second, second_stats = _projection_order(sessions, "What formatting should we use?")
    assert first == second
    assert first_stats["correction_events"] == second_stats["correction_events"] == 1
    assert first_stats["active_records"] == second_stats["active_records"] == 1
