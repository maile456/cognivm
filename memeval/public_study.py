"""Session evidence on LongMemEval-S and LoCoMo. See practical/study/PUBLIC.md.

Run ``python -m memeval.public_study --output build/public-replay`` for a fresh
run or ``python -S -m memeval.public_study --verify`` for a data-free audit.
The scoring layer alone receives annotations. No model is called.
"""
from __future__ import annotations

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
from random import Random
import re
from statistics import mean, median
from time import perf_counter_ns

from cognivm.correction_memory import CorrectionRegister
from cognivm.recall import normalize, rank
from . import data, locomo, metrics, protocol
from .methods import Lexical
from .run import serialize

PUBLISHED = Path(__file__).resolve().parents[1] / "practical" / "study"
REFERENCE = Path(__file__).resolve().parent / "results"
SEED = 811
BASE = ("BM25", "Summary", "StemBM25")
METHODS = (*BASE, "LatestCue", "Register")
CHANGE = re.compile(r"\b(?:actually|instead|from now on|no longer|changed? to|"
                    r"switch(?:ed)? to|correction|not anymore)\b", re.I)
PREFERENCE = re.compile(r"\bI (?:prefer|usually use|always use|like|love)\b", re.I)
SKIP = set(normalize("actually instead now no longer changed switch correction anymore "
                     "prefer usually always use like love just really also want need"))


def observations(sessions):
    """A fixed, deliberately noisy substitute for human-annotated slots.

    Six distinct stems per sentence give candidate topic keys. The value is
    the first two content stems after the marker (or before for 'X instead').
    Gold sessions, question, dates, speaker IDs and answers are unavailable.
    """
    for s, turns in enumerate(sessions):
        for turn in turns:
            for sentence in re.split(r"[.!?\n]+", turn):
                correction = CHANGE.search(sentence)
                marker = correction or PREFERENCE.search(sentence)
                if not marker:
                    continue
                words = [w for w in normalize(sentence) if w not in SKIP]
                after = [w for w in normalize(sentence[marker.end():]) if w not in SKIP]
                value = " ".join((after or words)[:2])
                for topic in list(dict.fromkeys(words))[:6]:
                    yield s, topic, value, bool(correction)


def sources(sessions, method):
    """Compare the same projection with and without support across sessions."""
    if method == "LatestCue":
        return {topic: s for s, topic, _, correction in observations(sessions) if correction}
    register = CorrectionRegister(support_threshold=2)
    positions = {}
    for i, (s, topic, value, correction) in enumerate(observations(sessions), 1):
        key = str(i)
        register.observe(slot=topic, value=value, session_id=str(s), event_id=key,
                         correction=correction, created_at_ms=i)
        positions[key] = s
    return {r.slot: positions[r.source_event_ids[-1]] for r in register.active()}


def build(sessions, method):
    """Return a query function. Each variant pays for its own lexical index."""
    if method in BASE:
        order = Lexical(sessions, method).order
        return lambda q: (order(q), {})
    index = Lexical(sessions, "StemBM25")
    latest = sources(sessions, method)

    def query(question):
        scores = index.index.scores(question, normalize)
        count = Counter(latest[w] for w in set(normalize(question)) if w in latest)
        for i, n in count.items():
            scores[i] += .1 * min(n, 3)
        return rank(scores), {str(i): count[i] for i in sorted(count)}

    return query


def indexes(sessions, rng):
    names = list(METHODS)
    rng.shuffle(names)
    result = {}
    for name in names:
        start = perf_counter_ns()
        query = build(sessions, name)
        result[name] = (query, perf_counter_ns() - start)
    return result


def retrieve(models, question, blocks, rng):
    names = [*METHODS, "Full"]
    rng.shuffle(names)
    results = {}
    for name in names:
        if name == "Full":
            selected = list(range(len(blocks)))
            row = {}
        else:
            query, duration = models[name]
            start = perf_counter_ns()
            ranking, boosts = query(question)
            row = dict(build_ns=duration, query_ns=perf_counter_ns() - start, rank=ranking)
            if name not in BASE:
                row["boost_counts"] = boosts
            selected = ranking[:5]
        start = perf_counter_ns()
        context = "".join(blocks[i] for i in selected)
        row["join_ns"] = perf_counter_ns() - start
        del context
        results[name] = row
    return {name: results[name] for name in ("Full", *METHODS)}


def run_long(rng, encode):
    for row in protocol.stream():
        question, sessions = protocol.inputs(row)
        blocks = [serialize(session) for session in row["haystack_sessions"]]
        results = retrieve(indexes(sessions, rng), question, blocks, rng)
        yield dict(**protocol.labels(row), sizes=[len(encode(b)) for b in blocks], results=results)


def run_locomo(rng, encode):
    for i, sample in enumerate(locomo.corpus()):
        sessions, locations = locomo.project(sample["conversation"])
        blocks = ["\n".join(s) + "\n\n" for s in sessions]
        sizes = [len(encode(b)) for b in blocks]
        models = indexes(sessions, rng)
        for j, qa in enumerate(sample["qa"]):
            # Run every question before applying the existing eligibility rule.
            results = retrieve(models, qa["question"], blocks, rng)
            gold, reason = locomo.label(qa, locations)
            if not reason:
                yield dict(id=f"{i}/{j}", group=qa["category"], gold=gold,
                           sizes=sizes, results=results)


def stats(rows, name):
    entries = [r["results"][name] for r in rows]
    full = name == "Full"
    result = [name, len(rows)]
    pairs = [(r["gold"], e.get("rank", [])) for r, e in zip(rows, entries)]
    if full:
        result += ["—"] * 3
    else:
        result += [sum(protocol.all_at(order, gold, k) for gold, order in pairs) for k in (5, 10)]
        result.append(sum(bool(set(gold) & set(order[:5])) for gold, order in pairs))
    costs = [sum(r["sizes"]) if full else sum(r["sizes"][i] for i in e["rank"][:5])
             for r, e in zip(rows, entries)]
    result.append(f"{mean(costs):.1f}")
    for field, quantile in (("build_ns", .5), ("query_ns", .5), ("query_ns", .99),
                            ("join_ns", .5)):
        if field not in entries[0]:
            result.append("—")
            continue
        readings = sorted(e[field] / 1e6 for e in entries)
        ms = median(readings) if quantile == .5 else readings[ceil(.99 * len(rows)) - 1]
        result.append(f"{ms:.5f}")
    return result


def table(columns, rows):
    def line(row):
        return "| " + " | ".join(map(str, row)) + " |"
    return "\n".join([line(columns), line(["---"] * len(columns)), *map(line, rows)])


def render(root=PUBLISHED):
    root = Path(root)
    long = metrics.load(root / "long.jsonl")
    loco = metrics.load(root / "locomo.jsonl")
    held = [r for r in long if r["split"] == "held"]
    dev = [r for r in long if r["split"] == "dev"]
    panels = [("LongMemEval-S held", held), ("LongMemEval-S dev", dev),
              ("LongMemEval-S all", long), ("LoCoMo", loco)]
    text = [
        "# Public session retrieval study",
        "This measures evidence coverage. Answer accuracy and user satisfaction remain untested. "
        "The earlier pilot already inspected the held split, so results are exploratory. "
        "Full retains every gold session by construction and has no ranking cutoff. "
        "All@k counts questions with every gold session in the first k. Any@5 needs one.",
        "LongMemEval-S excludes 30 abstentions. Only user turns enter its indexes. "
        "LoCoMo includes both speakers without identifiers, using 1,527 questions from ten dialogues "
        "after excluding category 5 and missing or unresolved evidence. "
        "The retrieval unit is a complete session for every method. Summary ranks via the two "
        "user utterances nearest each session centroid (both speakers on LoCoMo). "
        "BM25 is the naive lexical retrieval baseline.",
        "Both projections add 0.1 per matched query stem (cap 0.3 per session) to StemBM25. "
        "Each sentence with a change cue or preference supplies up to six lexical topics. "
        "LatestCue uses the most recent change per topic. Register also accepts a value supported "
        "across two sessions. Values use two content stems after a marker or the first two in "
        "the sentence if none follow. Session order resolves recency and later positions break ties. "
        "Lexical topics can collide, preference matching is narrow, and change cues can be incidental. "
        "The corpora lack typed corrections, expiry or revocation labels.",
        "Costs are mean cl100k_base token counts summed over separate complete session blocks "
        "(top five or full history). LongMemEval-S uses both roles with role prefixes for output. "
        "LoCoMo joins plain utterances using newlines. Build and query times are local wall-clock "
        "milliseconds. Join measures assembling preformatted blocks separately. Times exclude "
        "tokenization for accounting, disk I/O and any reader. Each dialogue index in LoCoMo is "
        "built once and its build time is repeated per eligible question. "
        f"Method execution order uses seed {SEED}.",
    ]
    for title, rows in panels:
        text += ["## " + title, table(
            ["Method", "n", "All@5", "All@10", "Any@5", "Tokens", "Build p50",
             "Query p50", "Query p99", "Join p50"],
            [stats(rows, method) for method in ("Full", *METHODS)])]
    groups = []
    for group in sorted({r["group"] for r in held}):
        rows = [r for r in held if r["group"] == group]
        groups.append([group, len(rows), *[stats(rows, m)[2] for m in METHODS]])
    text += ["## Held LongMemEval-S by question type, All@5",
             table(["Type", "n", *METHODS], groups)]
    differences = []
    for title, rows in panels:
        for baseline in ("StemBM25", "LatestCue"):
            paired = metrics.test_pair(rows, baseline, "Register")
            count = sum(set(r["results"][baseline]["rank"][:5]) !=
                        set(r["results"]["Register"]["rank"][:5]) for r in rows)
            changed = sum(r["results"][baseline]["rank"] !=
                          r["results"]["Register"]["rank"] for r in rows)
            differences.append([title, baseline, changed, count, paired["wins"],
                                paired["ties"], paired["losses"]])
    text += ["## Register against simpler controls",
             table(["Dataset", "Control", "Order changed", "Set@5 changed",
                    "Wins All@5", "Ties", "Losses"], differences),
             "Paired counts are descriptive. Overlap across questions and within dialogues "
             "precludes treating all questions as independent trials. A tied All@5 result "
             "provides no evidence of superior retrieval. Compare timing and set changes as well.",
             "## Replay",
             "Run `python -S -m memeval.public_study --verify` to audit saved ranks offline. "
             "With `tiktoken==0.13.0`, run `python -m memeval.public_study --output build/public-replay` "
             "to regenerate in a fresh directory. The loaders check source digests before use. "
             "Only clock fields may differ. Data and preprocessing details are in "
             "[the corpus guide](../../memeval/ARTIFACT.md).",
             f"LongMemEval-S SHA-256 `{data.SHA256}`\n\nLoCoMo SHA-256 `{locomo.SHA256}`"]
    return "\n\n".join(text) + "\n"


def check_row(row, reference, is_long):
    n = len(row["sizes"])
    if is_long:
        keys = ("id", "group", "gold", "split", "tagged", "sizes")
        if any(row[k] != reference[k] for k in keys):
            raise ValueError("misaligned LongMemEval-S row")
    elif (row["id"], row["group"], row["gold"], n) != (
            f"{reference['sample']}/{reference['question']}", reference["category"],
            reference["gold"], reference["sessions"]):
        raise ValueError("misaligned LoCoMo row")
    if tuple(row["results"]) != ("Full", *METHODS) or min(row["sizes"]) <= 0:
        raise ValueError("bad methods or lengths")
    for name, entry in row["results"].items():
        if entry["join_ns"] < 0:
            raise ValueError("negative join time")
        if name == "Full":
            continue
        if sorted(entry["rank"]) != list(range(n)) or min(entry["query_ns"], entry["build_ns"]) < 0:
            raise ValueError("invalid ranks or timings")
        if name in BASE and entry["rank"] != reference["results"][name]["rank"]:
            raise ValueError("baseline ranking drift")
        if name not in BASE:
            if any(not 0 <= int(i) < n or count < 1 for i, count in entry["boost_counts"].items()):
                raise ValueError("invalid projected source")
            if not entry["boost_counts"] and entry["rank"] != row["results"]["StemBM25"]["rank"]:
                raise ValueError("zero projection changed ranks")


def without_clocks(row):
    return {**row, "results": {m: {k: v for k, v in e.items() if k not in
            {"build_ns", "query_ns", "join_ns"}} for m, e in row["results"].items()}}


def digest(path):
    return sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def verify(root=PUBLISHED):
    """Validate coverage, reference labels, baseline rankings and regenerated tables."""
    root = Path(root)
    totals = {}
    manifest = json.loads((root / "public-sha256.json").read_text(encoding="utf-8"))
    for name, refs in (("long", metrics.read(REFERENCE, dense=False)),
                       ("locomo", [r for r in locomo.verify(REFERENCE / "locomo.jsonl")
                                   if not r["excluded"]])):
        path = root / f"{name}.jsonl"
        rows = metrics.load(path)
        for row, ref in zip(rows, refs, strict=True):
            check_row(row, ref, name == "long")
        if manifest[name] != digest(path):
            raise ValueError(f"{name} digest mismatch")
        if root.resolve() != PUBLISHED.resolve():
            original = metrics.load(PUBLISHED / path.name)
            for row, ref in zip(rows, original, strict=True):
                if without_clocks(row) != without_clocks(ref):
                    raise ValueError(f"{name} non-timing mismatch at {row['id']}")
        totals[name] = len(rows)
    if (root / "PUBLIC.md").read_text(encoding="utf-8") != render(root):
        raise ValueError("public table mismatch")
    return totals


def replay(root):
    """Write new traces without replacing a previous run."""
    import tiktoken
    encode = tiktoken.get_encoding("cl100k_base").encode_ordinary
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    manifest = {}
    for name, generator in (("long", run_long), ("locomo", run_locomo)):
        path = root / f"{name}.jsonl"
        with path.open("x", encoding="utf-8", newline="\n") as out:
            for row in generator(Random(SEED), encode):
                print(json.dumps(row, separators=(",", ":")), file=out)
        manifest[name] = digest(path)
    with (root / "public-sha256.json").open("x", encoding="utf-8", newline="\n") as out:
        print(json.dumps(manifest, indent=2), file=out)
    with (root / "PUBLIC.md").open("x", encoding="utf-8", newline="\n") as out:
        out.write(render(root))
    return verify(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--output", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify() if args.verify else replay(args.output)))
