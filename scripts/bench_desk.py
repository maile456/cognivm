"""Offline desk read benchmark: python -B -S -m scripts.bench_desk.

Uses a fresh temporary WAL file per size. Seeding bypasses the GUI, but timing
includes expiry checks, SQLite reads, decoding, policy checks and Python results.
The browser, HTTP and model calls are not timed. No user database is opened.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import platform
import sqlite3
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from cognivm.privacy import EffectiveScopePolicy
from cognivm.types import EpistemicStatus, ScopeHeader, TrustTier
from graduation.desk import Desk, PRIVATE, PUBLIC


def populate(desk, size):
    expected = []
    for i in range(size):
        domain, preference, code = (
            ("food", "少糖", "less_sugar")
            if i % 2 == 0
            else ("travel", "少走路", "few_steps")
        )
        fields = dict(
            session_id="desk-benchmark",
            trust_tier=TrustTier.USER_DIRECT,
            scope=ScopeHeader(domain=domain),
            status=EpistemicStatus.CONFIRMED,
            policy=EffectiveScopePolicy(
                allow_contexts=[PRIVATE], allowed_domains=[domain], allow_proactive=False
            ),
        )
        source = desk.vm.ledger.append(
            **fields, content=f"模拟记录 {i}：请保密，{preference}", impact_tags=["desk", "grade:S3"]
        )
        children = []
        if i % 4 < 2:
            view = desk.vm.ledger.append(
                **fields, content=code, impact_tags=["view"], parent_event_ids=[source.event_id]
            )
            children.append(view.event_id)
        expected.append((source.event_id, source.content, bool(children), children))
    return expected[::-1]


def measure(conn, read, validate, repeats):
    statements = 0

    def count(_):
        nonlocal statements
        statements += 1

    # Trace a separate call; expanding SQL while timing would penalize N+1 twice.
    conn.set_trace_callback(count)
    try:
        validate(read())
    finally:
        conn.set_trace_callback(None)
    for _ in range(2):
        validate(read())
    elapsed = []
    for _ in range(repeats):
        start = perf_counter_ns()
        result = read()
        elapsed.append((perf_counter_ns() - start) / 1e6)
        validate(result)
    return {"sql": statements, "median_ms": median(elapsed), "samples_ms": elapsed}


def benchmark(size, repeats):
    with TemporaryDirectory() as tmp, closing(Desk(Path(tmp) / "desk.db")) as desk:
        expected = populate(desk, size)
        conn = desk.vm.ledger._conn

        def check_cards(cards):
            actual = [(c["id"], c["text"], c["granted"], c["children"]) for c in cards]
            if actual != expected:
                raise AssertionError("unexpected card contents, order, or grant relationships")

        def check_public(result):
            if result != ["优先提供少糖或无糖选项。"]:
                raise AssertionError("unexpected public results")

        cards = measure(conn, desk.cards, check_cards, repeats)
        desk.dispatch({"op": "switch", "context": PUBLIC})
        public = measure(conn, lambda: desk.recall("喝什么", "food"), check_public, repeats)
        return {
            "sources": size,
            "events": desk.vm.ledger.count(),
            "cards": cards,
            "public_recall": public,
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=[10, 100, 1000])
    parser.add_argument("--repeats", type=int, default=15)
    args = parser.parse_args()
    if min(args.repeats, *args.sizes) <= 0:
        parser.error("sizes and repeats must be positive")
    root = Path(__file__).resolve().parents[1]
    print(json.dumps({
        "python": platform.python_version(),
        "platform": platform.platform(),
        "sqlite": sqlite3.sqlite_version,
        "sha256": {
            p: sha256((root / p).read_bytes()).hexdigest()
            for p in ("cognivm/ledger.py", "graduation/desk.py", "scripts/bench_desk.py")
        },
        "results": [benchmark(n, args.repeats) for n in args.sizes],
    }, indent=2))


if __name__ == "__main__":
    main()
