"""Bounded check of the default correction register against surviving sources.

The reference function is a direct selection on a list of immutable inputs.
It has no register, contradiction counts, posting lists or state transitions.
Run `python -S -m practical.oracle` to recompute the published check offline.
"""
from __future__ import annotations

from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from typing import NamedTuple

from cognivm import CorrectionRegister


class Event(NamedTuple):
    value: str
    session: str
    correction: bool
    ttl: int
    index: int
    created: int


# A letter describes the payload. Its position fixes the event ID and time.
ALPHABET = tuple(product('AB', 'xy', (False, True), (0, 1, 4)))
DURABLE = tuple(i for i, letter in enumerate(ALPHABET) if letter[3] == 0)
PUBLISHED = Path(__file__).parent / 'study'


def reference(history, now):
    """Read a single scope with support 2, contradiction 1 and surviving IDs."""
    live = [e for e in history if e.ttl and e.created <= now < e.created + e.ttl]
    if live:
        sources = live[-1:]
    else:
        durable = [e for e in history if not e.ttl]
        corrections = [e for e in durable if e.correction]
        if corrections:
            # At threshold one, a later correction defeats all previous values.
            value = corrections[-1].value
        else:
            # Compare the earliest assertion per (value, session). Repeat
            # assertions do not even refresh the recency of a candidate.
            choices = []
            for candidate in 'AB':
                first = {e.session: e for e in reversed(durable) if e.value == candidate}
                if len(first) >= 2:
                    latest = max(first.values(), key=lambda e: e.index)
                    choices.append((len(first), latest.created, latest.index, candidate))
            if not choices:
                return None
            value = max(choices)[-1]
        mentions = [e for e in durable if e.value == value]
        sources = [e for i, e in enumerate(mentions)
                   if e.correction or all(p.session != e.session for p in mentions[:i])]
    last = sources[-1]
    return (last.value, tuple(sorted({e.session for e in sources})),
            tuple(str(e.index) for e in sources), sum(e.correction for e in sources),
            last.created, last.created + last.ttl if last.ttl else 0)


def _read(records):
    if not records:
        return None
    record, = records  # More than one winner is itself a failure.
    if not record.active or record.contradiction_count:
        raise AssertionError(f'ineligible winner {record}')
    return (record.value, tuple(sorted(record.support_sessions)), tuple(record.source_event_ids),
            record.correction_count, record.last_confirmed_ms, record.expires_at_ms)


def _check(history, removed, now_values, digest):
    register = CorrectionRegister()
    for e in history:
        register.observe(slot='tool', session_id=e.session, value=e.value,
                         event_id=str(e.index), created_at_ms=e.created, correction=e.correction,
                         temporary=bool(e.ttl), ttl_ms=e.ttl)
    if removed >= 0 and not register.revoke(str(removed)):
        raise AssertionError(('missing removal', history, removed))
    remaining = [e for e in history if e.index != removed]
    if [e.event_id for e in register.events()] != [str(e.index) for e in remaining]:
        raise AssertionError(('survivor IDs', history, removed))
    for now in now_values:
        expect = reference(remaining, now)
        active = _read(register.active(now_ms=now))
        recalled = _read(register.recall('tool', now_ms=now))
        if active != expect or recalled != expect:
            raise AssertionError((history, removed, now, expect, active, recalled))
        # The traversal and field order are fixed. All strings here are ASCII.
        digest.update(f'{removed},{now},{expect!r}\n'.encode('ascii'))


def check():
    digest = sha256()
    counts = []
    for length in range(5):
        letters = DURABLE if length == 4 else range(len(ALPHABET))
        histories = variants = reads = 0
        for word in product(letters, repeat=length):
            # A tied clock in the durable panel exercises insertion-order ties.
            events = [Event(*ALPHABET[letter], i, 0 if length == 4 else i)
                      for i, letter in enumerate(word)]
            end = events[-1].created if events else 0
            times = sorted({end} | {e.created + e.ttl for e in events
                                    if e.ttl and e.created + e.ttl > end})
            histories += 1
            digest.update(bytes([length, *word]))
            for removed in range(-1, length):
                _check(events, removed, times, digest)
                variants += 1
                reads += len(times)
        if histories != len(letters) ** length or variants != histories * (length + 1):
            raise AssertionError('incomplete enumeration')
        counts.append(dict(length=length, alphabet=len(letters), histories=histories,
                           variants=variants, clocks_checked=reads))
    return {
        'schema': 'cognivm.survivors.v1',
        'scope': 'One tool slot, default support 2, contradiction 1, append order.',
        'encoding': 'IDs are zero-based positions. Letter codes use product(AB, xy, assert/correct, TTL 0/1/4 ms) with TTL varying fastest. TTL zero is durable.',
        'coverage': 'All words of lengths 0 through 3, created at position ms. Also all durable words of length 4 at a tied clock. Each word of length n has n+1 variants, unchanged or one event removed.',
        'clock_proof': 'After the last arrival, all leases have started. Visibility is constant until a lease expires. The final arrival and every subsequent expiry represent every interval, including exact half-open boundaries.',
        'limitations': 'No claim for longer traces, other thresholds, multiple scopes, text extraction, persistence or generated answers.',
        'panels': counts,
        'totals': {key: sum(panel[key] for panel in counts)
                   for key in ('histories', 'variants', 'clocks_checked')},
        'observations': 'Both active and slot recall match value, supporting sessions, source IDs, correction count, confirmation time and expiry at every clock.',
        'trace_sha256': digest.hexdigest(),
    }


def replay(directory):
    path = Path(directory) / 'oracle.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(path)
    report = check()
    with path.open('x', encoding='utf-8', newline='\n') as out:
        print(json.dumps(report, indent=2, sort_keys=True), file=out)
    return report


def verify(directory):
    path = Path(directory) / 'oracle.json'
    saved = json.loads(path.read_text(encoding='utf-8'))
    actual = check()
    if saved != actual:
        raise ValueError(f'bounded survivor check disagrees with {path}')
    return actual


if __name__ == '__main__':
    print(json.dumps(verify(PUBLISHED)['totals'], sort_keys=True))
