"""Reproducible public-benchmark projection for correction-driven memory.

The evaluator keeps retrieval methods text-only.  Gold answers are read only
after a ranking has been produced, so no annotation field is available to a
selector or a memory writer.  ``CorrectionRegister`` is intentionally a
conservative projection: it records only explicit correction cues found in
user turns and uses the resulting active values as a query-time tie breaker.

Examples
--------
    python -m memeval.public_eval --scope dev --limit 20 \
        --output research/records/public-eval-dev.json
    python -m memeval.public_eval --scope held --output research/records/public-eval-held.json
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from time import perf_counter_ns
from typing import Iterable

from cognivm.correction_memory import CorrectionRegister
from cognivm.types import Modality
from .methods import Lexical
from .protocol import all_at, inputs, labels, split, stream


METHODS = ("FullContext", "BM25", "StemBM25", "Summary", "CorrectionRegister")
_CORRECTION = re.compile(
    r"\b(?:actually|instead|rather|from now on|no longer|"
    r"changed to|change to|switch(?:ed)? to|correction|correct(?:ion)?|"
    r"not anymore)\b",
    re.IGNORECASE,
)


def _tokens(text: str) -> set[str]:
    return {w.casefold() for w in re.findall(r"[^\W_]+", text)}


def _explicit_corrections(text: str) -> bool:
    return bool(_CORRECTION.search(text))


def _projection_order(sessions: list[list[str]], question: str) -> tuple[list[int], dict]:
    """Rank sessions with lexical evidence plus explicit correction memory.

    Every event is created from an unannotated user utterance.  Event IDs carry
    only local session/turn coordinates, allowing active values to contribute a
    small recency-aware score without consulting answer labels.
    """
    start = perf_counter_ns()
    base = Lexical(sessions, "StemBM25")
    base_scores = base.index.scores(question, base.tokenize)
    q_tokens = _tokens(question)
    register = CorrectionRegister(support_threshold=1)
    source_session: dict[str, int] = {}
    correction_count = 0
    for session_idx, turns in enumerate(sessions):
        for turn_idx, text in enumerate(turns):
            if not _explicit_corrections(text):
                continue
            # Keep the event value bounded.  This remains a local text
            # projection and avoids an extra model call.
            value = text.strip()
            event_id = f"public-s{session_idx}-t{turn_idx}"
            register.observe(
                session_id=f"public-{session_idx}",
                slot="explicit_correction",
                value=value,
                entity_id="user:self",
                modality=Modality.REAL,
                domain="public-benchmark",
                correction=True,
                event_id=event_id,
                created_at_ms=session_idx * 1_000_000 + turn_idx,
            )
            source_session[event_id] = session_idx
            correction_count += 1
    # Active records are query-filtered by lexical overlap.  Their source
    # sessions receive a bounded bonus, while lexical evidence remains primary.
    bonuses = [0.0] * len(sessions)
    for record in register.recall(
        question,
        entity_id="user:self",
        modality=Modality.REAL,
        domain="public-benchmark",
        limit=64,
    ):
        for event_id in record.source_event_ids:
            idx = source_session.get(event_id)
            if idx is not None:
                bonuses[idx] += 0.05 * (1 + record.correction_count)
    scores = [score + bonus for score, bonus in zip(base_scores, bonuses)]
    order = sorted(range(len(scores)), key=lambda i: (scores[i], i), reverse=True)
    stats = {
        "correction_events": correction_count,
        "active_records": len(register.active(
            entity_id="user:self",
            modality=Modality.REAL,
            domain="public-benchmark",
        )),
        "build_query_ns": perf_counter_ns() - start,
    }
    return order, stats


def _serialize(session: list[str]) -> str:
    return "\n".join(session)


def evaluate(*, scope: str = "dev", limit: int | None = None,
             output: Path | None = None) -> dict:
    if scope not in {"dev", "held", "all"}:
        raise ValueError(scope)
    rows = []
    for row in stream(scope):
        rows.append(row)
        if limit is not None and len(rows) >= limit:
            break
    if not rows:
        raise ValueError(f"no rows for scope={scope}")
    records = []
    totals = {name: {f"all_at_{k}": 0 for k in (1, 3, 5, 10)}
              for name in METHODS if name != "FullContext"}
    for row in rows:
        question, sessions = inputs(row)
        start = perf_counter_ns()
        stem_order = Lexical(sessions, "StemBM25").order(question)
        stem_ns = perf_counter_ns() - start
        start = perf_counter_ns()
        bm_order = Lexical(sessions, "BM25").order(question)
        bm_ns = perf_counter_ns() - start
        start = perf_counter_ns()
        summary_order = Lexical(sessions, "Summary").order(question)
        summary_ns = perf_counter_ns() - start
        start = perf_counter_ns()
        correction_order, correction_stats = _projection_order(sessions, question)
        correction_ns = perf_counter_ns() - start
        method_orders = {
            "FullContext": list(range(len(sessions))),
            "BM25": bm_order,
            "StemBM25": stem_order,
            "Summary": summary_order,
            "CorrectionRegister": correction_order,
        }
        gold = labels(row)["gold"]
        method_metrics = {}
        for name, order in method_orders.items():
            method_metrics[name] = {}
            for k in (1, 3, 5, 10):
                if name == "FullContext":
                    # Full context has no retrieval cutoff.  Reporting a
                    # fabricated top-k hit would conflate context retention
                    # with ranking quality.
                    method_metrics[name][f"all_at_{k}"] = None
                else:
                    hit = all_at(order, gold, k)
                    method_metrics[name][f"all_at_{k}"] = hit
                    totals[name][f"all_at_{k}"] += int(hit)
        records.append({
            "question_id": row["question_id"],
            "question_type": row["question_type"],
            "scope": split(row["question_id"]),
            "n_sessions": len(sessions),
            "full_context_tokens": sum(len(_serialize(s).split()) for s in sessions),
            "methods": method_metrics,
            "timing_ns": {
                "BM25": bm_ns,
                "StemBM25": stem_ns,
                "Summary": summary_ns,
                "CorrectionRegister": correction_ns,
            },
            "correction_stats": correction_stats,
        })
    summary = {
        "schema": "cognivm.public_eval.v1",
        "dataset": "LongMemEval-S cleaned",
        "scope": scope,
        "n": len(records),
        "methods": {
            name: {
                "all_at": ({str(k): totals[name][f"all_at_{k}"] for k in (1, 3, 5, 10)}
                           if name != "FullContext" else None),
                "rate": ({str(k): totals[name][f"all_at_{k}"] / len(records)
                          for k in (1, 3, 5, 10)}
                         if name != "FullContext" else None),
            }
            for name in METHODS
        },
        "records": records,
        "protocol": {
            "gold_used_only_for_scoring": True,
            "selector_fields": ["question", "user-turn content", "session order"],
            "excluded_fields": ["answer", "answer_session_ids", "has_answer"],
            "correction_cue": _CORRECTION.pattern,
        },
    }
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scope", default="dev", choices=("dev", "held", "all"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = evaluate(scope=args.scope, limit=args.limit, output=args.output)
    print(json.dumps({
        "dataset": result["dataset"],
        "scope": result["scope"],
        "n": result["n"],
        "methods": result["methods"],
    }, indent=2))


if __name__ == "__main__":
    main()
