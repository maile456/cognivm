"""Offline desk read benchmark: python -B -S -m scripts.bench_desk.

Uses a fresh temporary WAL file per size. Seeding bypasses the GUI, but timing
includes expiry checks, SQLite reads, decoding, policy checks and Python results.
The browser, HTTP and model calls are not timed. No user database is opened.
"""

from __future__ import annotations

import argparse
import json
import platform
import sqlite3
import sys
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from cognivm.privacy import EffectiveScopePolicy
from cognivm.types import EpistemicStatus, ScopeHeader, TrustTier
from graduation.desk import PRIVATE, PUBLIC, Desk

WARMUPS = 2


def sources():
    """Fingerprint the imported implementation, including split packages."""
    root = Path(__file__).resolve().parents[1]
    paths = {Path(__file__).resolve()}
    for name, module in sys.modules.copy().items():
        if name.split(".")[0] in {"cognivm", "graduation"} and getattr(
            module, "__file__", None
        ):
            paths.add(Path(module.__file__).resolve())
    # Ignore checkout line endings when comparing Windows with git archive.
    return {
        path.relative_to(root).as_posix(): sha256(
            path.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for path in sorted(paths)
    }


def populate(desk, size):
    expected = []
    for i in range(size):
        domain, preference, code = (
            ("food", "少糖", "less_sugar")
            if i % 2 == 0
            else ("travel", "少走路", "few_steps")
        )
        fields = {
            "session_id": "desk-benchmark",
            "trust_tier": TrustTier.USER_DIRECT,
            "scope": ScopeHeader(domain=domain),
            "status": EpistemicStatus.CONFIRMED,
            "policy": EffectiveScopePolicy(
                allow_contexts=[PRIVATE],
                allowed_domains=[domain],
                allow_proactive=False,
            ),
        }
        source = desk.vm.ledger.append(
            **fields,
            content=f"模拟记录 {i}：请保密，{preference}",
            impact_tags=["desk", "grade:S3"],
        )
        children = []
        if i % 4 < 2:
            view = desk.vm.ledger.append(
                **fields,
                content=code,
                impact_tags=["view"],
                parent_event_ids=[source.event_id],
            )
            children.append(view.event_id)
        expected.append(
            {
                "id": source.event_id,
                "text": source.content,
                "domain": domain,
                "level": "S3",
                "expires": 0,
                "public": False,
                "proactive": False,
                "created": source.created_at_ms,
                "hint": (
                    "优先提供少糖或无糖选项。"
                    if domain == "food"
                    else "优先推荐步行较少、有电梯的路线。"
                ),
                "granted": bool(children),
                "children": children,
                "source": source.session_id[-8:],
            }
        )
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
    for _ in range(WARMUPS):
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
            if cards != expected:
                raise AssertionError(
                    "unexpected card contents, order, or grant relationships"
                )

        def check_public(result):
            if result != ["优先提供少糖或无糖选项。"]:
                raise AssertionError("unexpected public results")

        if conn.execute("PRAGMA journal_mode").fetchone()[0] != "wal":
            raise RuntimeError("expected a temporary WAL database")
        cards = measure(conn, desk.cards, check_cards, repeats)
        desk.dispatch({"op": "switch", "context": PUBLIC})
        public = measure(
            conn, lambda: desk.recall("喝什么", "food"), check_public, repeats
        )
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
    parser.add_argument(
        "--out", type=Path, help="write to a new file instead of stdout"
    )
    args = parser.parse_args()
    if min(args.repeats, *args.sizes) <= 0:
        parser.error("sizes and repeats must be positive")
    if args.out and args.out.exists():
        parser.error("output already exists; choose a new path")
    hashes = sources()
    report = {
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "sqlite": sqlite3.sqlite_version,
        "journal_mode": "wal",
        "warmups": WARMUPS,
        "repeats": args.repeats,
        "sha256_lf": hashes,
        "results": [benchmark(n, args.repeats) for n in args.sizes],
    }
    if sources() != hashes:
        raise RuntimeError("source files changed during the benchmark")
    data = json.dumps(report, indent=2)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("x", encoding="utf-8", newline="\n") as output:
            output.write(data + "\n")
    else:
        print(data)


if __name__ == "__main__":
    main()
