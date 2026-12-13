"""Reproduce transparent failure strata for the public retrieval traces.

The public traces contain question type, question text, gold session IDs and
frozen ranks. They do not contain typed correction, revocation, or habit labels.
This script therefore reports auditable lexical/type proxies and marks them as
proxies. It never uses the answer or gold labels for the strata assignment.
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from memeval.data import ensure, iter_rows
from memeval.locomo import corpus, label, project
from memeval.protocol import all_at, split

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "practical" / "study"
NEGATION = re.compile(r"\b(?:not|never|no longer|without|didn[’']t|doesn[’']t|can[’']t|cannot|stop|cancel|withdraw|retract)\b", re.I)
TEMPORAL = re.compile(r"\b(?:before|after|when|recent|latest|currently|current|now|today|date|month|year|first|last|until|yet|recently)\b", re.I)
CHANGE = re.compile(r"\b(?:chang|switch|instead|rather|no longer|used to|previous|new|update|replace)\w*\b", re.I)
HABIT = re.compile(r"\b(?:prefer|favorite|favourite|usually|always|like|dislike|habit|use|format|style|routine)\w*\b", re.I)


def strata(question: str, question_type: str, gold: list[int]) -> list[str]:
    """Assign selector-visible proxy strata without annotations."""
    labels: list[str] = []
    if question_type == "temporal-reasoning" or TEMPORAL.search(question):
        labels.append("temporal_update")
    if question_type == "knowledge-update" or CHANGE.search(question):
        labels.append("correction_or_update")
    if question_type == "single-session-preference" or HABIT.search(question):
        labels.append("habit_or_preference")
    if question_type == "multi-session" or len(gold) > 1:
        labels.append("multi_hop")
    if NEGATION.search(question):
        labels.append("negation_or_withdrawal")
    return labels or ["other"]


def score(rows: list[dict], label: str, method: str) -> tuple[int, int]:
    subset = [r for r in rows if label in r["strata"]]
    hits = sum(all_at(r["results"][method]["rank"], r["gold"], 5) for r in subset)
    return hits, len(subset)


def read_long() -> list[dict]:
    out = []
    for source in iter_rows(ensure()):
        if source["question_id"].endswith("_abs"):
            continue
        by_id = source["question_id"]
        path_row = next((json.loads(line) for line in (STUDY / "long.jsonl").read_text(encoding="utf-8").splitlines() if json.loads(line)["id"] == by_id), None)
        if path_row is None:
            raise ValueError(f"missing frozen row {by_id}")
        gold = [i for i, key in enumerate(source["haystack_session_ids"]) if key in set(source["answer_session_ids"])]
        path_row = dict(path_row)
        path_row["question"] = source["question"]
        path_row["strata"] = strata(source["question"], source["question_type"], gold)
        out.append(path_row)
    return out


def read_locomo() -> list[dict]:
    frozen = [json.loads(line) for line in (STUDY / "locomo.jsonl").read_text(encoding="utf-8").splitlines()]
    out = []
    for sample, item in enumerate(corpus()):
        sessions, locations = project(item["conversation"])
        eligible = {r["id"]: r for r in frozen if r["id"].startswith(f"{sample}/")}
        for qidx, qa in enumerate(item["qa"]):
            key = f"{sample}/{qidx}"
            if key not in eligible:
                continue
            gold, reason = label(qa, locations)
            if reason:
                continue
            row = dict(eligible[key])
            row["question"] = qa["question"]
            row["strata"] = strata(qa["question"], f"locomo-category-{qa['category']}", gold)
            out.append(row)
    return out


def render(rows: list[dict], title: str) -> str:
    methods = ("BM25", "StemBM25", "LatestCue", "Register")
    labels = ("temporal_update", "correction_or_update", "habit_or_preference", "multi_hop", "negation_or_withdrawal", "other")
    lines = [f"# {title}", "", "This is a failure-strata diagnostic over frozen retrieval traces. Strata are selector-visible proxies derived from question type and question wording. The public corpora do not annotate typed corrections, revocations, or habits, so these rows cannot establish performance on those semantics.", "", "| Proxy stratum | n | " + " | ".join(methods) + " | Register vs StemBM25 |", "|---|---:|" + "---:|" * len(methods) + "---:|"]
    for label in labels:
        sub = [r for r in rows if label in r["strata"]]
        if not sub:
            continue
        vals = [sum(all_at(r["results"][m]["rank"], r["gold"], 5) for r in sub) for m in methods]
        denom = len(sub)
        rates = [f"{v}/{denom} ({v/denom:.1%})" for v in vals]
        delta = vals[-1] - vals[1]
        lines.append(f"| `{label}` | {denom} | " + " | ".join(rates) + f" | {delta:+d} |")
    lines += ["", "## Concrete Register misses", ""]
    for label in labels:
        misses = [
            r for r in rows
            if label in r["strata"]
            and not all_at(r["results"]["Register"]["rank"], r["gold"], 5)
        ]
        if not misses:
            continue
        lines.append(f"### `{label}`")
        for row in misses[:5]:
            question = " ".join(row["question"].split())
            lines.append(
                f"- `{row['id']}` gold={row['gold']} "
                f"register@5={row['results']['Register']['rank'][:5]} "
                f"question={question}"
            )
    lines += ["", "## Interpretation", "", "The Register is a state projection layered on the same StemBM25 evidence. In this corpus it changes ranking only when a cue-derived record overlaps the query. A tie with StemBM25 means the public benchmark did not expose typed state-transition evidence, not that the mechanism has been shown useless. Any claim about withdrawal or forgetting requires a dedicated labeled protocol."]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=STUDY / "FAILURE_ANALYSIS.md")
    args = parser.parse_args()
    long = read_long()
    loco = read_locomo()
    payload = {
        "schema": "cognivm.failure-strata.v1",
        "selector_visible_proxy": True,
        "label_warning": "No public typed correction, revocation, or habit annotations",
        "long": {"n": len(long), "counts": dict(Counter(x for r in long for x in r["strata"]))},
        "locomo": {"n": len(loco), "counts": dict(Counter(x for r in loco for x in r["strata"]))},
        "misses": {
            "long": {
                label: [
                    {
                        "id": r["id"],
                        "question": r["question"],
                        "gold": r["gold"],
                        "register_at_5": r["results"]["Register"]["rank"][:5],
                    }
                    for r in long
                    if label in r["strata"]
                    and not all_at(r["results"]["Register"]["rank"], r["gold"], 5)
                ][:5]
                for label in ("temporal_update", "correction_or_update",
                              "habit_or_preference", "multi_hop",
                              "negation_or_withdrawal", "other")
            },
            "locomo": {
                label: [
                    {
                        "id": r["id"],
                        "question": r["question"],
                        "gold": r["gold"],
                        "register_at_5": r["results"]["Register"]["rank"][:5],
                    }
                    for r in loco
                    if label in r["strata"]
                    and not all_at(r["results"]["Register"]["rank"], r["gold"], 5)
                ][:5]
                for label in ("temporal_update", "correction_or_update",
                              "habit_or_preference", "multi_hop",
                              "negation_or_withdrawal", "other")
            },
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(long, "LongMemEval-S failure strata") + "\n" + render(loco, "LoCoMo failure strata"), encoding="utf-8")
    (args.output.with_suffix(".json")).write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
