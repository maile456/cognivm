"""Supplement scripts.bench_desk with invalidations, raw reads and JSON wire costs.

Usage: python -B -S -m scripts.bench_refresh --out NEW.json
Run the same script in the old checkout. Neither data nor answers are cached here.
"""

from __future__ import annotations

import argparse
import json
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from scripts.bench_desk import PUBLIC, Desk, populate, sources


def measure(n, rounds):
    result = {}

    def timed(key, call):
        start = perf_counter_ns()
        answer = call()
        result.setdefault(key, []).append((perf_counter_ns() - start) / 1e6)
        return answer

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "store.db"
        with closing(Desk(path)) as reader, closing(Desk(path)) as writer:
            expected = populate(writer, n)
            if reader.cards() != expected:
                raise AssertionError("bad initial cards")

            # Explicitly request a complete payload, then echo the received
            # revision if supported. Old versions always send all cards.
            def state(version):
                data = reader.dispatch({"op": "state", "cards_revision": version})
                return json.dumps(data, ensure_ascii=False).encode()

            prior = json.loads(state(""))
            sizes = []
            for _ in range(rounds):
                packet = timed(
                    "state_json", lambda: state(prior.get("cards_revision", ""))
                )
                sizes.append(len(packet))
                row = json.loads(packet)
                if row["cards"] is None:
                    if (
                        not prior.get("cards_revision")
                        or prior["cards_revision"] != row["cards_revision"]
                    ):
                        raise AssertionError("missing or changed revision")
                elif row["cards"] != expected:
                    raise AssertionError("bad state")
                raw = timed("private_query", lambda: reader.recall("喝什么", "food"))
                if len(set(raw)) != 3 or not all("少糖" in text for text in raw):
                    raise AssertionError("expected three distinct same-topic raw texts")

            for _ in range(rounds):
                # Mutate grants on another connection without changing the target set.
                expected = populate(writer, 1) + expected
                if timed("cards_after_commit", reader.cards) != expected:
                    raise AssertionError("missed external insert")
            reader.dispatch({"op": "switch", "context": PUBLIC})
            for _ in range(rounds):
                key = expected.pop(0)["id"]
                writer.remove(key)
                answer = timed(
                    "public_after_commit", lambda: reader.recall("喝什么", "food")
                )
                if answer != ["优先提供少糖或无糖选项。"]:
                    raise AssertionError("unexpected view after delete")
            if reader.vm.ledger.count() != n + sum(c["granted"] for c in expected):
                raise AssertionError(
                    "fixture failed to return to its original active size"
                )
            reader.dispatch({"op": "switch", "context": "private_solo"})
            if reader.cards() != expected:
                raise AssertionError("reader did not see the final removal")
    return {
        "sources": n,
        "rounds": rounds,
        "state_bytes": sizes,
        "samples_ms": result,
        "median_ms": {k: median(v) for k, v in result.items()},
    }


def fingerprints():
    path = Path(__file__)
    return {
        **sources(),
        "scripts/bench_refresh.py": sha256(
            path.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--size", type=int, default=1000)
    parser.add_argument("--rounds", type=int, default=15)
    args = parser.parse_args()
    if args.size < 6 or args.rounds <= 0 or args.out.exists():
        parser.error("use size >= 6, positive rounds and a fresh output path")
    hashes = fingerprints()
    record = measure(args.size, args.rounds)
    if hashes != fingerprints():
        raise RuntimeError("source changed during measurement")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8", newline="\n") as f:
        json.dump(dict(record, sha256_lf=hashes), f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
