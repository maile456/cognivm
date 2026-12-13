"""Replay structured developer workflows. Only fresh token counts need tiktoken."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from math import ceil
from pathlib import Path
from random import Random
from statistics import mean, median
from time import perf_counter_ns

from cognivm.correction_memory import CorrectionRegister

ROOT = Path(__file__).resolve().parent
STUDY = ROOT / "study"
SEED, REPEATS, HOUR, LIMIT = 811, 5, 3_600_000, 8
BASE = ("FullContext", "NaiveRAG", "Summary", "LastWrite")
METHODS = BASE + ("Register", "NoCorrection", "NoDedup", "NoTTL", "Threshold1", "NoScope")
TIMING = ("query_ns", "update_ns")


def _read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def read_rows(directory=STUDY):
    return _read(Path(directory) / "trials.jsonl")


def _event(raw, now):
    return dict(session_id=raw["session"], slot=raw["slot"], value=raw["value"],
                entity_id=raw.get("entity", "user:self"), domain=raw.get("domain", "general"),
                created_at_ms=raw.get("created_at_ms", now), correction=raw.get("kind") == "correct",
                temporary="hours" in raw or raw.get("kind") == "temporary",
                ttl_ms=raw.get("ttl_ms", raw.get("hours", 0) * HOUR))


def cases():
    """Labels and diagnostic categories stay outside the inputs to all policies."""
    for row in _read(ROOT / "scenarios.jsonl"):
        gold = {row["events"][0]["slot"]: row["expected"]} if row["expected"] else {}
        yield dict(id=row["id"], split="dev", task=row["id"], case=row["category"],
                   events=[_event(e, 0) for e in row["events"]], query=row["query"],
                   entity="user:self", domain="general", now=row["at"], gold=gold)
    for row in _read(ROOT / "workflows.jsonl"):
        now = row["hour"] * HOUR
        yield dict(id=f'{row["task"]}-{row["hour"]}', split="workflow", task=row["task"],
                   case=row["case"], events=[_event(e, now) for e in row.get("add", [])],
                   query=row["query"], entity=row.get("entity", "user:self"),
                   domain=row.get("domain", "general"), now=now, gold=row["gold"])


class Baseline:
    """Identical visibility and lexical features for all four scoped baselines."""

    def __init__(self, name):
        self.name = name
        self.history = defaultdict(list)
        self.summaries = defaultdict(dict)
        self.leases = defaultdict(list)
        self.support = defaultdict(set)

    def update(self, event):
        scope = event["entity_id"], event["domain"]
        if self.name in ("FullContext", "NaiveRAG"):
            self.history[scope].append(event)
        elif event["temporary"]:
            self.leases[scope].append(event)
        else:
            slot, value = event["slot"], event["value"]
            summary = self.summaries[scope]
            if self.name == "Summary":
                # Distinct-session mode. Incremental ties favor the latest mention.
                counts = self.support[scope, slot, value]
                counts.add(event["session_id"])
                if slot in summary and len(counts) < len(self.support[scope, slot, summary[slot]["value"]]):
                    return
            summary[slot] = event

    def select(self, query, entity, domain, now):
        scope = entity, domain
        if self.name in ("LastWrite", "Summary"):
            by_slot = self.summaries.get(scope, {}).copy()
            for e in self.leases.get(scope, ()):
                if e["created_at_ms"] <= now < e["created_at_ms"] + e["ttl_ms"]:
                    by_slot[e["slot"]] = e
            live = by_slot.values()
        else:
            live = [e for e in self.history.get(scope, ())
                    if not e["temporary"] or e["created_at_ms"] <= now < e["created_at_ms"] + e["ttl_ms"]]
            if self.name == "FullContext":
                return [(e["slot"], e["value"]) for e in live]
        terms = CorrectionRegister._tokens(query)
        scores = []
        for i, e in enumerate(live):
            pair = e["slot"], e["value"]
            overlap = len(terms & CorrectionRegister._tokens(" ".join(pair)))
            if overlap:
                scores.append((overlap, i, pair))
        return [pair for _, _, pair in sorted(scores, reverse=True)[:LIMIT]]


class Register:
    def __init__(self, name):
        self.name = name
        self.memory = CorrectionRegister(support_threshold=1 if name == "Threshold1" else 2)
        self.serial = 0

    def update(self, event):
        event = event.copy()
        if self.name == "NoCorrection":
            event["correction"] = False
        elif self.name == "NoDedup":
            self.serial += 1
            event["session_id"] = str(self.serial)
        elif self.name == "NoTTL" and event["temporary"]:
            event["ttl_ms"] = 2**60
        elif self.name == "NoScope":
            event.update(entity_id="user:self", domain="general")
        self.memory.observe(**event)

    def select(self, query, entity, domain, now):
        if self.name == "NoScope":
            entity, domain = "user:self", "general"
        records = self.memory.recall(query, entity_id=entity, domain=domain, now_ms=now, limit=LIMIT)
        return [(r.slot, r.value) for r in records]


def score(selected, gold):
    guessed = {tuple(pair) for pair in selected}
    expected = set(gold.items())
    return dict(exact=int(guessed == expected), hit=len(guessed & expected),
                required=len(expected), contaminated=int(bool(guessed - expected)))


def block(selected):
    return "\n".join(f"{slot}: {value}" for slot, value in selected)


def run():
    """Repeated complete chronological passes with randomized method order."""
    import tiktoken

    encoding = tiktoken.get_encoding("cl100k_base")
    rng = Random(SEED)
    inputs = list(cases())
    results = []
    for repeat in range(REPEATS):
        stores = {}
        for i, case in enumerate(inputs):
            key = case["task"]
            if key not in stores:
                stores[key] = {m: Baseline(m) if m in BASE else Register(m) for m in METHODS}
            order = list(METHODS)
            rng.shuffle(order)
            if not repeat:
                results.append(dict(case, methods={}))
            for name in order:
                policy = stores[key][name]
                writes = []
                for event in case["events"]:
                    start = perf_counter_ns()
                    policy.update(event)
                    writes.append(perf_counter_ns() - start)
                start = perf_counter_ns()
                pairs = policy.select(case["query"], case["entity"], case["domain"], case["now"])
                duration = perf_counter_ns() - start
                if not repeat:
                    results[i]["methods"][name] = dict(
                        selected=pairs, **score(pairs, case["gold"]),
                        tokens=len(encoding.encode_ordinary(block(pairs))), query_ns=[], update_ns=[])
                record = results[i]["methods"][name]
                if record["selected"] != pairs:
                    raise ValueError(f"unstable output for {case['id']} {name}")
                record["query_ns"].append(duration)
                record["update_ns"].extend(writes)
    return results


def _latencies(samples):
    if not samples:
        return "n/a"
    return f"{median(samples)/1000:.2f} / {sorted(samples)[ceil(.99*len(samples))-1]/1000:.2f}"


def render(rows):
    lines = [
        "# Structured developer memory replay", "",
        "These are authored simulations. Each workflow has eight dependent checkpoints. "
        "The 20 earlier development probes are reported separately. A row measures selected "
        "memory before any answer model. No inference about people or weekly frequency follows.", "",
        "Exact compares sets of (slot, value) pairs. Recall pools correct required pairs across "
        "queries. Contamination counts queries with any extraneous pair. Empty gold requires "
        "abstention for exact credit. Token counts use `cl100k_base` on newline-separated "
        "`slot: value` lines, preserving repeated selections. No shared query or wrapper is charged.", "",
        f"Each of {REPEATS} fresh passes replays the same fixed inputs in time order. "
        f"Seed {SEED} shuffles policy order at each step. The local clock measures a single "
        "policy call, including selection or update, excluding initialization, rendering, "
        "tokenization, persistence and model time. Median and nearest-rank p99 pool calls. "
        "The p99 here describes a small local run and can fluctuate.", "",
        "All baselines filter entity, project and expired events. FullContext returns every "
        "remaining observation. NaiveRAG ranks observations by positive lexical overlap and "
        "breaks ties by recency. Summary keeps the modal value per slot by distinct supporting "
        "sessions, favoring recent ties. LastWrite keeps the latest durable value. Both compact "
        "baselines prioritize the latest live override. All selective methods use the same "
        f"lexical features and cap of {LIMIT} records. FullContext is uncapped. Summary is a "
        "local extractive baseline. No Mem0 or generative reader was run in this track.", "",
        "Register requires two sessions or one explicit correction for durable values. Each "
        "ablation separately demotes corrections to assertions, assigns unique sessions to "
        "events, extends leases beyond the study, accepts one session, or collapses scopes. "
        "One-shot requirements, paraphrases and implicit changes deliberately test the limits "
        "of these structured inputs. Human judgments of task intent are encoded in the fixtures.", "",
    ]
    for split, label in (("workflow", "Multi-session workflows"), ("dev", "Development probes")):
        group = [r for r in rows if r["split"] == split]
        lines.extend([f"## {label}", "",
                      "| Policy | Exact | Pair recall | Contaminated | Mean tokens | Read p50 / p99 (us) | Write p50 / p99 (us) |",
                      "|---|---:|---:|---:|---:|---:|---:|"])
        for name in METHODS:
            results = [r["methods"][name] for r in group]
            counts = {key: sum(r[key] for r in results)
                      for key in ("exact", "hit", "required", "contaminated")}
            reads, writes = [_latencies([n for r in results for n in r[k]]) for k in TIMING]
            lines.append(f"| {name} | {counts['exact']}/{len(group)} | {counts['hit']}/{counts['required']} "
                         f"| {counts['contaminated']}/{len(group)} | {mean(r['tokens'] for r in results):.2f} "
                         f"| {reads} | {writes} |")
        lines.append("")
    lines.extend(["## Workflow disagreements", "",
                  "| Workflow | Register exact | LastWrite exact | Register only | LastWrite only |",
                  "|---|---:|---:|---:|---:|"])
    for task in sorted({r["task"] for r in rows if r["split"] == "workflow"}):
        group = [r for r in rows if r["task"] == task]
        left, right = [{r["id"] for r in group if r["methods"][m]["exact"]}
                       for m in ("Register", "LastWrite")]
        lines.append(f"| {task} | {len(left)}/{len(group)} | {len(right)}/{len(group)} "
                     f"| {len(left-right)} | {len(right-left)} |")
    lines.extend(["", "Register misses on the workflows include the following checkpoints.", ""])
    for row in rows:
        rec = row["methods"]["Register"]
        if row["split"] == "workflow" and not rec["exact"]:
            lines.append(f"- `{row['id']}` ({row['case']}) expected `{row['gold']}` "
                         f"and returned `{dict(rec['selected'])}`.")
    return "\n".join(lines) + "\n"


def _serialize(row):
    return json.dumps(row, sort_keys=True, separators=(",", ":"))


def verify(directory=STUDY):
    """Recompute all decisions and scores offline, reusing logged token counts."""
    rows = read_rows(directory)
    inputs = list(cases())
    if [{k: v for k, v in r.items() if k != "methods"} for r in rows] != inputs:
        raise ValueError("input mismatch")
    stores = {}
    for row in rows:
        if set(row["methods"]) != set(METHODS):
            raise ValueError("method mismatch")
        for name, result in row["methods"].items():
            key = row["task"], name
            if key not in stores:
                stores[key] = Baseline(name) if name in BASE else Register(name)
            policy = stores[key]
            for event in row["events"]:
                policy.update(event)
            pairs = policy.select(row["query"], row["entity"], row["domain"], row["now"])
            if [list(p) for p in pairs] != result["selected"]:
                raise ValueError("selection mismatch")
            check = score(result["selected"], row["gold"])
            if any(result[k] != v for k, v in check.items()):
                raise ValueError("score mismatch")
            if len(result["query_ns"]) != REPEATS or len(result["update_ns"]) != REPEATS * len(row["events"]):
                raise ValueError("sample count mismatch")
            if any(type(x) is not int or x < 0 for k in TIMING for x in result[k]):
                raise ValueError("invalid duration")
            if type(result["tokens"]) is not int or result["tokens"] < 0:
                raise ValueError("invalid token count")
    if render(rows) != (Path(directory) / "TRIALS.md").read_text(encoding="utf-8"):
        raise ValueError("table mismatch")
    return rows


def generate(directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    data, table = directory / "trials.jsonl", directory / "TRIALS.md"
    if data.exists() or table.exists():
        raise FileExistsError("choose a new directory for the trial outputs")
    rows = run()
    data.write_text("".join(_serialize(r) + "\n" for r in rows), encoding="utf-8", newline="\n")
    # Read back JSON first so the table narrative always uses sorted object keys.
    table.write_text(render(read_rows(directory)), encoding="utf-8", newline="\n")
    return verify(directory)


def replay(directory):
    expected, actual = verify(), generate(directory)
    for rows in (expected, actual):
        for row in rows:
            for rec in row["methods"].values():
                for key in TIMING:
                    del rec[key]
    if actual != expected:
        raise ValueError("non-timing results differ from archive")
    return read_rows(directory)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path, help="measure a fresh run in this directory")
    mode.add_argument("--verify", action="store_true", help="audit archived rows and tables offline")
    mode.add_argument("--replay", type=Path, help="measure again and compare non-timing fields")
    args = parser.parse_args()
    rows = verify() if args.verify else replay(args.replay) if args.replay else generate(args.output)
    print(f"{len(rows)} checkpoints x {len(METHODS)} policies verified")


if __name__ == "__main__":
    main()
