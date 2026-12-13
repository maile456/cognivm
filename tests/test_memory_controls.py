"""Check the deletion controls against a separate group-by oracle."""
from itertools import groupby
import random

import pytest

from research.memory_controls import Indexed, Replay, RunIndex, SQLite

CONTROLS = [Replay, Indexed, RunIndex, SQLite]


def oracle(events, key, threshold):
    events_for_key = ((value, src) for src, k, value in events if k == key)
    result = None
    for value, rows in groupby(events_for_key, lambda r: r[0]):
        if len({src for _, src in rows}) >= threshold:
            result = value
    return result


def exercise(control, events, deletes, cap):
    db = control(events, cap)
    keys = {key for _, key, _ in events} | {"unknown"}
    try:
        for session in [None, *deletes]:
            if session is not None:
                before = len(events)
                events = [row for row in events if row[0] != session]
                assert db.revoke(session) == before - len(events)
            for key in keys:
                for threshold in range(1, cap + 1):
                    assert db.read(key, threshold) == oracle(events, key, threshold)
    finally:
        if isinstance(db, SQLite):
            db.close()


@pytest.mark.parametrize("control", CONTROLS)
def test_interleaved_sessions(control):
    events = [
        ("a", "db", "A"), ("d", "lang", "Go"), ("a", "db", "A"),
        ("x", "db", "B"), ("x", "db", "C"), ("x", "lang", "Rust"),
        ("b", "db", "A"), ("a", "db", "A"), ("c", "db", "A"),
        ("x", "db", "D"), ("e", "db", "A"), ("e", "lang", "Go"),
        ("f", "db", "E"), ("g", "db", "E"), ("f", "db", "E"),
    ]
    exercise(control, events, ["x", "x", "f", "a", "b", "e", "g", "d", "c"], 5)


@pytest.mark.parametrize("control", CONTROLS)
def test_random_deletions(control):
    rng = random.Random(13917)
    for _ in range(30):
        sources = list("abcdefghi")
        cap = rng.randint(1, 6)
        events = [(rng.choice(sources), rng.choice(["k", "k", "语言"]),
                   rng.choice(["A", "A", "B", "C", ""]))
                  for _ in range(rng.randint(0, 120))]
        rng.shuffle(sources)
        exercise(control, events, sources, cap)


@pytest.mark.parametrize("control", CONTROLS)
def test_invalid_threshold(control):
    with pytest.raises(ValueError):
        control([], 0)
    db = control([], 1)
    try:
        assert db.read("a", 1) is None
        assert db.revoke("missing") == 0
        for bad in (True, 0, 2, 1.0):
            with pytest.raises(ValueError):
                db.read("a", bad)
    finally:
        if isinstance(db, SQLite):
            db.close()
