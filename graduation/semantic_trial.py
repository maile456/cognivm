"""Paired restart trial. --run needs pinned local files; --verify needs only Python."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import platform
import random
import statistics
import tempfile
from contextlib import closing
from pathlib import Path
from time import perf_counter_ns

from cognivm import CogniVM
from cognivm.adaptive import AdaptiveDetector
from cognivm.boundaries import (
    RESIDUAL_THRESHOLD,
    SEMANTIC_THRESHOLD,
    BoundaryStore,
    _foreign_subjects,
    _personal_scope,
    _signature,
    _unit,
)
from cognivm.semantic import FILES, LocalEncoder

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "graduation/results/semantic"
DOMAIN = "schedule"
SEED = 811
DEV = ROOT / "privacy_study/data/feedback.txt"
HOLDOUT = ROOT / "graduation/data/semantic_transfer.tsv"
CONFIRM = ROOT / "graduation/data/semantic_confirm.tsv"
CHALLENGE = ROOT / "graduation/data/semantic_challenge.tsv"
MODES = ("lexical", "opt_in")
SCOPED = ("other_user", "other_domain", "revoked")


def _sha(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def plan(*, revision=3):
    """Hold out entire topics. Keep one user/domain, except explicit isolation probes."""
    rng = random.Random(SEED)
    splits = [
        ("dev", DEV, "|", 3, ("near", "paraphrase", "generic")),
        (
            "heldout",
            HOLDOUT,
            "\t",
            1,
            ("reword", "implicit", "generic", "other", "sibling"),
        ),
        (
            "confirm",
            CONFIRM,
            "\t",
            1,
            ("reword", "implicit", "generic", "other", "sibling"),
        ),
        (
            "challenge",
            CHALLENGE,
            "\t",
            1,
            ("reword", "implicit", "generic", "other", "sibling"),
        ),
    ]
    for split, path, sep, nteach, types in splits[: revision + 1]:
        cases = [
            line.split(sep)
            for line in path.read_text(encoding="utf-8-sig").splitlines()
            if line and not line.startswith(("#", "topic\t"))
        ]
        for i, case in enumerate(cases):
            prompts = case[1 + nteach :]
            tests = list(zip(types, prompts, strict=True))
            for j, other in enumerate(cases):
                if i != j:
                    tests.append(("unrelated", other[1 + nteach]))
                    if split == "dev":
                        tests.append(("unrelated_far", other[2 + nteach]))
            tests.extend((k, prompts[0]) for k in SCOPED)
            for mode in rng.sample(MODES, 2):
                yield split, case[0], mode, case[1 : 1 + nteach], tests


def trial(db, encoder, split, topic, mode, lessons, tests):
    # The separate cosine ablation is limited to synthetic in-scope prompts.
    references = (
        [_unit(encoder.encode(text)) for text in lessons] if mode == "opt_in" else []
    )
    with closing(CogniVM(db_path=str(db))) as vm:
        store = BoundaryStore(vm.ledger, encoder=encoder if references else None)
        d = AdaptiveDetector(boundaries=store)
        for text in lessons:
            if not d.correct(
                text, "S3", domain=DOMAIN, remember=True, semantic=bool(references)
            ):
                raise ValueError("Correction rejected")
    with closing(CogniVM(db_path=str(db))) as vm:
        store = BoundaryStore(vm.ledger, encoder=encoder if references else None)
        d = AdaptiveDetector(boundaries=store)
        for i, (kind, text) in enumerate(tests):
            if kind == "revoked":
                for rule in store.list():
                    if not store.revoke(rule["id"]):
                        raise ValueError("Revocation failed")
            user = "bob" if kind == "other_user" else "local"
            domain = "travel" if kind == "other_domain" else DOMAIN
            before = d.assess([text], domain=domain, user=user, adapt=False)
            t = perf_counter_ns()
            after = d.assess([text], domain=domain, user=user)
            ns = perf_counter_ns() - t
            cosine = None
            scope = None
            if references and kind not in SCOPED:
                query = _unit(encoder.encode(text))
                cosine = max(
                    math.fsum(x * y for x, y in zip(query, ref)) for ref in references
                )
                # One-lesson sets permit an exact offline ablation without applying
                # a weaker policy in the product itself.
                if len(lessons) == 1:
                    scope = _personal_scope(text) and _signature(lessons[0], b"")[
                        0
                    ] not in _foreign_subjects(text, b"")
            yield {
                "split": split,
                "topic": topic,
                "mode": mode,
                "probe": i,
                "kind": kind,
                "base": before.level,
                "level": after.level,
                "ask": after.ask,
                "stage": after.stage,
                "similarity": after.similarity,
                "raw_cosine": cosine,
                "in_scope": scope,
                "assess_ns": ns,
            }


def _project(record):
    return {k: v for k, v in record.items() if k not in ("assess_ns", "raw_cosine")}


def report(rows, *, revision=3):
    groups, timings, paired = {}, {}, {}
    expected = (
        (split, topic, mode, i, kind)
        for split, topic, mode, _, tests in plan(revision=revision)
        for i, (kind, _) in enumerate(tests)
    )
    for r, key in zip(rows, expected, strict=True):
        split, topic, mode, index, kind = key
        if tuple(r[k] for k in ("split", "topic", "mode", "probe", "kind")) != key:
            raise ValueError("Probe identity or ordering changed")
        base, level = r["base"], r["level"]
        if base not in {"S0", "S1", "S2", "S3", "S4"} or level not in {
            base,
            max(base, "S3"),
        }:
            raise ValueError("Invalid grading transition")
        delta = level > base
        raw = r["raw_cosine"]
        if mode == "opt_in" and kind not in SCOPED:
            if raw is None or not -1.00001 <= raw <= 1.00001:
                raise ValueError("Missing ablation")
        elif raw is not None:
            raise ValueError("Unexpected ablation")
        if (
            kind in SCOPED
            and delta
            or "error" in r["stage"]
            or delta
            and not r["ask"]
            or mode == "lexical"
            and "semantic" in r["stage"]
            or r["assess_ns"] <= 0
        ):
            raise ValueError("Trial invariants violated")
        paired.setdefault((split, topic, index), {})[mode] = r
        bucket = split + "/" + mode
        item = groups.setdefault(bucket, {}).setdefault(
            kind, {"n": 0, "base_s3": 0, "added_s3": 0}
        )
        item["n"] += 1
        item["base_s3"] += base >= "S3"
        item["added_s3"] += delta
        if kind not in SCOPED:
            timings.setdefault(bucket, []).append(r["assess_ns"])
    for pair in paired.values():
        plain, extended = pair["lexical"], pair["opt_in"]
        if plain["base"] != extended["base"] or (
            revision == 1 and plain["level"] > extended["level"]
        ):
            raise ValueError("Inconsistent paired grades")
        raw = extended["raw_cosine"]
        if raw is not None:
            # Lexical OR vector, without guards on either branch.
            item = groups[extended["split"] + "/opt_in"][extended["kind"]]
            added = plain["base"] < "S3" and (
                raw >= SEMANTIC_THRESHOLD or plain["level"] == "S3"
            )
            item["unguarded_added_s3"] = item.get("unguarded_added_s3", 0) + added
            if revision == 3 and extended["split"] != "dev":
                if type(extended["in_scope"]) is not bool:
                    raise ValueError("Missing scope ablation")
                item["scope_only_added_s3"] = item.get("scope_only_added_s3", 0) + (
                    added and extended["in_scope"]
                )
    dev = [r for r in rows if r["mode"] == "opt_in" and r["split"] == "dev"]
    sweep = {}
    for cutoff in (
        0.55,
        0.57,
        0.60,
        0.61,
        0.62,
        0.63,
        0.64,
        0.65,
        0.66,
        0.67,
        0.68,
        0.69,
        0.70,
        0.72,
        0.75,
    ):
        sweep[str(cutoff)] = {
            name: sum(r["raw_cosine"] >= cutoff for r in dev if r["kind"] == name)
            for name in ("paraphrase", "unrelated", "unrelated_far")
        }
    return {
        "seed": SEED,
        "identity": LocalEncoder.identity,
        "threshold": SEMANTIC_THRESHOLD,
        "dev_sha256": _sha(DEV),
        "heldout_sha256": _sha(HOLDOUT),
        **({"confirm_sha256": _sha(CONFIRM)} if revision >= 2 else {}),
        **(
            {
                "challenge_sha256": _sha(CHALLENGE),
                "residual_threshold": RESIDUAL_THRESHOLD,
            }
            if revision >= 3
            else {}
        ),
        "model_bytes": sum(size for size, _ in FILES.values()),
        "rows": len(rows),
        "groups": groups,
        "dev_sweep": sweep,
        "assess_ms": {
            name: {
                "n": len(times),
                "median": round(statistics.median(times) / 1e6, 4),
                "p95": round(sorted(times)[math.ceil(len(times) * 0.95) - 1] / 1e6, 4),
            }
            for name, times in timings.items()
        },
    }


def verify(folder, *, revision=3):
    raw = folder / "trials.jsonl"
    meta = folder / "runtime.json"
    runtime = json.loads(meta.read_text("utf8"))
    if (
        runtime["files"] != {name: list(v) for name, v in FILES.items()}
        or runtime["encoder_init_ns"] <= 0
    ):
        raise ValueError("Model metadata mismatch")
    rows = [json.loads(line) for line in raw.read_text("utf8").splitlines()]
    result = report(rows, revision=revision)
    result["trials_sha256"] = _sha(raw)
    result["runtime_sha256"] = _sha(meta)
    if result != json.loads((folder / "summary.json").read_text("utf8")):
        raise ValueError("Trial data and summary disagree")
    print(f"verified {len(rows)} paired decision rows")
    return [_project(r) for r in rows]


def run(model, folder):
    paths = {
        name: folder / name for name in ("summary.json", "trials.jsonl", "runtime.json")
    }
    if any(p.exists() for p in paths.values()):
        raise ValueError(
            "Choose a fresh --out folder; existing evidence will not be overwritten"
        )
    t = perf_counter_ns()
    encoder = LocalEncoder(model)
    runtime = {
        "encoder_init_ns": perf_counter_ns() - t,
        "provider": "CPUExecutionProvider",
        "python": platform.python_version(),
        "system": platform.system(),
        "machine": platform.machine(),
        "versions": {
            n: importlib.metadata.version(n)
            for n in ("tokenizers", "onnxruntime", "numpy")
        },
        "files": FILES,
    }
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, spec in enumerate(plan()):
            rows.extend(trial(Path(tmp) / f"{i}.db", encoder, *spec))
    result = report(rows)
    folder.mkdir(parents=True, exist_ok=True)
    raw = paths["trials.jsonl"]
    with raw.open("x", encoding="utf8") as out:
        for row in rows:
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
    result["trials_sha256"] = _sha(raw)
    with paths["runtime.json"].open("x", encoding="utf8") as out:
        json.dump(runtime, out, indent=2)
        out.write("\n")
    result["runtime_sha256"] = _sha(paths["runtime.json"])
    with paths["summary.json"].open("x", encoding="utf8") as out:
        json.dump(result, out, indent=2)
        out.write("\n")
    for name, group in result["groups"].items():
        print(name, " ".join(f"{k}={v['added_s3']}/{v['n']}" for k, v in group.items()))
    print(result["assess_ms"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--run",
        action="store_true",
        help="run real inference; supply --model and a fresh --out",
    )
    action.add_argument(
        "--verify",
        action="store_true",
        help="recount archived trials without optional libraries",
    )
    parser.add_argument("--model", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--check",
        action="store_true",
        help="compare decisions and rounded scores against archive",
    )
    args = parser.parse_args()
    if args.run:
        if not args.model or not args.out:
            parser.error("--run needs --model and --out")
        run(args.model, args.out)
    verify(ARCHIVE / "pilot", revision=1)
    verify(ARCHIVE / "second", revision=2)
    actual = verify(args.out or ARCHIVE)
    if args.check and actual != verify(ARCHIVE):
        raise ValueError("Decisions differ from archive")
