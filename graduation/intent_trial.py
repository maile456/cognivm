"""Paired task selection before and after the revision. See INTENT.md."""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from cognivm.purpose import applicable
from graduation import purpose_trial as audit

RESULTS = audit.ROOT / "results/intent"
# Number of pairs *per code*. These hashes bind data, not predictions.
FROZEN = {
    "holdout": (6, "72d3bd4d60a273a4e15aec76ec5fc8a3d75e129bdfa90fab166a72bad1221322"),
    "challenge": (
        8,
        "9784c05514c418c38e676b5b3e431817d87c3b2e10220ab46f33540717b09555",
    ),
}
REV = "39950518857f9cf7e5150c3028766935a34b8862"
BASE = "4c22ef63f3a68e77ed1da74e56ff1d68fc5db9bdb2f62263dc3b652c004602bb"
FIRST = "fab7d0267605560c6745e76d0f2aaa44e8d105d27df0d5a1a86952cb2b0c4802"
# Generation one did not have this private-text API. Fail rather than measure
# a different code path if the public-only trial tries to use it.
GUARD = '\n\ndef prepare_raw(*args):\n    raise AssertionError("public grants only")\n'
SOURCES = [
    "cognivm/purpose.py",
    "cognivm/desk.py",
    "cognivm/selection.py",
    "cognivm/ledger.py",
    "cognivm/adaptive.py",
    "cognivm/abstraction.py",
    "graduation/purpose_trial.py",
    "graduation/workflow.py",
]


def digest(data):
    return sha256(data.encode()).hexdigest()


def holdout(split, root=audit.ROOT / "data"):
    per_code, expected = FROZEN[split]
    data = (root / f"intent_{split}.tsv").read_text(encoding="utf8")
    if digest(data) != expected:
        raise ValueError(f"the frozen {split} changed")
    rows = list(csv.DictReader(data.splitlines(), delimiter="\t"))
    if Counter(r["code"] for r in rows) != {c: per_code for c in audit.HINT}:
        raise ValueError("unexpected number of pairs per suggestion")
    earlier = list(audit.pairs().values())
    if split == "challenge":
        earlier.extend(holdout("holdout", root).values())
    dev = {p[t] for p in earlier for t in audit.TASKS}
    texts = {p[t] for p in rows for t in audit.TASKS}
    if texts & dev or "" in texts or len(texts) != 2 * len(rows):
        raise ValueError("empty, repeated or reused held-out question")
    return dict(enumerate(rows, 1))


@contextmanager
def dataset(split):
    # Reuse the original scheduler, single-threaded controls and every replay
    # invariant. Only the frozen input and its authenticated digest differ.
    if split == "development":
        yield audit.pairs()
    elif split in FROZEN:
        pairs = holdout(split)
        with (
            patch.object(audit, "pairs", return_value=pairs),
            patch.object(audit, "FROZEN", FROZEN[split][1]),
        ):
            yield pairs
    else:
        raise ValueError(f"unknown split: {split}")


def check_decisions(folder, pairs):
    """Cross-check Desk output against the predicate on *all* eligible codes."""
    raw, _ = audit.paths(folder, False)
    for line in raw.read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        if row["phase"] != "fresh" or row["method"] != "purpose":
            continue
        pair = pairs[row["pair"]]
        question = pair[row["task"]]
        domain = audit.HINT[pair["code"]].domain
        direct = sorted(c for c in audit.HINT if applicable(c, question, domain))
        if row["visible"] != direct:
            raise ValueError(f"Desk and direct classification differ: {row}")


def same_decisions(before, after):
    """After normal verification, additionally compare every field except ns."""
    if before.resolve() == after.resolve():
        raise ValueError("expected a separate run")
    rows = 0
    with before.open(encoding="utf8") as ref, after.open(encoding="utf8") as new:
        for rows, (a, b) in enumerate(zip(ref, new, strict=True), start=1):
            if json.loads(a) | {"ns": 0} != json.loads(b) | {"ns": 0}:
                raise ValueError(f"different decision at {after}:{rows}")
    return rows


def breakdown(result, pairs):
    metrics = result["methods"]["purpose"]
    bad = set(metrics["missed_ids"] + metrics["extra_ids"] + metrics["unrelated_ids"])
    return {
        code: {
            "both_correct": sum(
                i not in bad and p["code"] == code for i, p in pairs.items()
            ),
            "failed": sorted(i for i in bad if pairs[i]["code"] == code),
        }
        for code in audit.HINT
    }


def snapshot():
    rules = (RESULTS / "candidate/purpose.py.txt").read_text(encoding="utf8")
    if digest(rules) != FIRST:
        raise ValueError("changed first-generation rules")
    return rules


def trial(folder, variant, *, run=False, initial=False):
    path = folder / variant
    manifest = path / "manifest.json"
    if run:
        hashes = {
            name: digest((audit.ROOT.parent / name).read_text(encoding="utf8"))
            for name in SOURCES
        }
    else:
        hashes = json.loads(manifest.read_text(encoding="utf8"))["sources_sha256_lf"]
    if set(hashes) != set(SOURCES):
        raise ValueError("incomplete source manifest")
    identity = "final"
    if digest(json.dumps(hashes, sort_keys=True)) == BASE:
        identity = "baseline"
    elif hashes["cognivm/purpose.py"] == digest(
        snapshot() + ("" if initial else GUARD)
    ):
        identity = "candidate"
    if variant != identity:
        raise ValueError(f"wrong source for {variant}")
    if run:
        path.mkdir(parents=True, exist_ok=False)
    record = {"sources_sha256_lf": hashes, "splits": {}}
    splits = ("development", "holdout") if initial else ("development", *FROZEN)
    for split in splits:
        with dataset(split) as pairs:
            where = path / split
            summary = (audit.run if run else audit.verify)(where)
            if run:
                check_decisions(where, pairs)
            grouped = breakdown(summary, pairs)
            print(split, grouped)
            record["splits"][split] = {
                "summary_sha256_lf": digest(
                    (where / "trial.json").read_text(encoding="utf8")
                ),
                "by_code": grouped,
            }
    if run:
        manifest.write_text(json.dumps(record, indent=2) + "\n", encoding="utf8")
    if record != json.loads(manifest.read_text(encoding="utf8")):
        raise ValueError(f"archived results changed: {manifest}")
    return record


def run_all(folder):
    """Execute each variant in an isolated process; no edits to the checkout."""
    repo = audit.ROOT.parent
    helpers = ("__init__.py", "desk.py", "purpose_trial.py", "workflow.py")
    archive = subprocess.check_output(
        [
            "git",
            "archive",
            "--format=zip",
            REV,
            "cognivm",
            *("graduation/" + n for n in helpers),
        ],
        cwd=repo,
    )
    for variant in ("baseline", "candidate", "final"):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            grad = root / "graduation"
            (grad / "data").mkdir(parents=True)
            if variant == "baseline":
                with ZipFile(BytesIO(archive)) as old:
                    old.extractall(root)
            else:
                shutil.copytree(
                    repo / "cognivm",
                    root / "cognivm",
                    ignore=shutil.ignore_patterns("__pycache__"),
                )
                for name in helpers:
                    shutil.copyfile(audit.ROOT / name, grad / name)
            if variant == "candidate":
                (root / "cognivm/purpose.py").write_text(
                    snapshot() + GUARD, encoding="utf8"
                )
            shutil.copyfile(Path(__file__), grad / "intent_trial.py")
            (grad / "results/intent/candidate").mkdir(parents=True)
            (grad / "results/intent/candidate/purpose.py.txt").write_text(
                snapshot(), encoding="utf8"
            )
            for name in (
                "purpose_pairs.tsv",
                "intent_holdout.tsv",
                "intent_challenge.tsv",
            ):
                shutil.copyfile(audit.ROOT / "data" / name, grad / "data" / name)
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    "-S",
                    "-X",
                    "utf8",
                    "-m",
                    "graduation.intent_trial",
                    "--run",
                    "--variant",
                    variant,
                    "--out",
                    str(folder.resolve()),
                ],
                cwd=root,
                check=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="run in a fresh directory")
    mode.add_argument(
        "--verify", action="store_true", help="verify both traces (default)"
    )
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--compare",
        action="store_true",
        help="verify --out against published decisions (not timings)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="also reproduce baseline and first attempt; requires Git",
    )
    parser.add_argument(
        "--variant",
        choices=("final", "baseline", "candidate"),
        default="final",
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()
    if args.compare and (not args.out or args.run):
        parser.error("--compare requires --out and is a verification operation")
    out = args.out or (Path("build/intent") if args.run else RESULTS / "replay")
    if args.run:
        if args.all:
            run_all(out)
        else:
            trial(out, args.variant, run=True)
    else:
        if not args.out:
            for arm in ("baseline", "candidate"):
                trial(RESULTS, arm, initial=True)
                for part in ("development", "holdout"):
                    file = Path(arm) / part / "trial.jsonl"
                    same_decisions(RESULTS / file, out / file)
        for arm in (
            ("baseline", "candidate", "final")
            if args.all or not args.out
            else ("final",)
        ):
            trial(out, arm)
            if args.compare:
                reference = RESULTS / "replay"
                trial(reference, arm)
                count = 0
                for part in ("development", *FROZEN):
                    file = Path(arm) / part / "trial.jsonl"
                    count += same_decisions(reference / file, out / file)
                print(f"{arm}: {count} decisions identical, excluding ns")
