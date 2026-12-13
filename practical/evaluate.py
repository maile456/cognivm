"""Historical development pilot. The legacy *_tokens fields count characters.

Timings include construction. Use practical.trials for token and query costs.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
from time import perf_counter_ns

from cognivm import CorrectionRegister


ROOT = Path(__file__).parent


def load(path: Path = ROOT / "scenarios.jsonl"):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def naive(row, now_ms):
    values = {}
    for event in row["events"]:
        values[(event.get("entity", "user:self"), event["slot"])] = event["value"]
    return list(values.values())


def run_register(row, now_ms):
    register = CorrectionRegister(support_threshold=1)
    for event in row["events"]:
        register.observe(
            session_id=event["session"],
            slot=event["slot"],
            value=event["value"],
            entity_id=event.get("entity", "user:self"),
            correction=event["kind"] == "correct",
            temporary=event["kind"] == "temporary",
            ttl_ms=event.get("ttl_ms", 0),
            created_at_ms=event.get("created_at_ms"),
        )
    records = register.recall(row["query"], now_ms=now_ms)
    return [record.value for record in records]


def score(row, values):
    expected = row["expected"]
    good = bool((not expected and not values) or (expected and expected in values))
    clean = bool(not any(value in values for value in row["forbidden"]))
    return int(good), int(clean)


def evaluate(path: Path = ROOT / "scenarios.jsonl"):
    rows = load(path)
    output = []
    for row in rows:
        now_ms = row["at"] or 0
        start = perf_counter_ns()
        naive_values = naive(row, now_ms)
        naive_ns = perf_counter_ns() - start
        start = perf_counter_ns()
        register_values = run_register(row, now_ms)
        register_ns = perf_counter_ns() - start
        naive_good, naive_clean = score(row, naive_values)
        register_good, register_clean = score(row, register_values)
        output.append({
            "id": row["id"],
            "category": row["category"],
            "naive_values": naive_values,
            "register_values": register_values,
            "naive_correct": naive_good,
            "register_correct": register_good,
            "naive_clean": naive_clean,
            "register_clean": register_clean,
            "naive_tokens": sum(len(value) for value in naive_values),
            "register_tokens": sum(len(value) for value in register_values),
            "naive_ns": naive_ns,
            "register_ns": register_ns,
        })
    return output


def summary(rows):
    return {
        "n": len(rows),
        "by_category": {
            category: {
                "n": len(part),
                "naive_correct": sum(row["naive_correct"] for row in part),
                "register_correct": sum(row["register_correct"] for row in part),
                "naive_clean": sum(row["naive_clean"] for row in part),
                "register_clean": sum(row["register_clean"] for row in part),
                "naive_tokens_mean": sum(row["naive_tokens"] for row in part) / len(part),
                "register_tokens_mean": sum(row["register_tokens"] for row in part) / len(part),
            }
            for category in sorted({row["category"] for row in rows})
            for part in [[row for row in rows if row["category"] == category]]
        },
        "naive_correct": sum(row["naive_correct"] for row in rows),
        "register_correct": sum(row["register_correct"] for row in rows),
        "naive_clean": sum(row["naive_clean"] for row in rows),
        "register_clean": sum(row["register_clean"] for row in rows),
        "naive_tokens_mean": sum(row["naive_tokens"] for row in rows) / len(rows),
        "register_tokens_mean": sum(row["register_tokens"] for row in rows) / len(rows),
        "naive_p99_ns": sorted(row["naive_ns"] for row in rows)[max(0, len(rows) - 1)],
        "register_p99_ns": sorted(row["register_ns"] for row in rows)[max(0, len(rows) - 1)],
    }


def main():
    destination = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "build" / "pilot"
    destination.mkdir(parents=True, exist_ok=True)
    rows = evaluate()
    with (destination / "rows.jsonl").open("w", encoding="utf-8", newline="\n") as output:
        for row in rows:
            print(json.dumps(row, ensure_ascii=False, separators=(",", ":")), file=output)
    summary_data = summary(rows)
    (destination / "summary.json").write_text(
        json.dumps(summary_data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary_data, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
