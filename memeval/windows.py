"""Supplementary exhaustive span search across whole histories on a held-out panel."""
from collections import defaultdict
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys
from statistics import mean
from time import perf_counter_ns

from .answers import score
from .metrics import read, load
from .protocol import stream
from .run import serialize
from .reader import MAX_LENGTH, MAX_SPAN, Reader

PANEL = ("Full", "Summary", "BM25", "StemBM25", "MiniLM", "Witness")


def select(rows):
    strata = defaultdict(list)
    for r in rows:
        if r["split"] == "held":
            strata[r["group"]].append(r["id"])
    return {qid for ids in strata.values() for qid in sorted(
        ids, key=lambda s: sha256(("windows/811/" + s).encode()).digest())[:16]}


def cover(n, width, overlap=32):
    if width <= overlap:
        raise ValueError("question too long")
    start = 0
    while start < n:
        end = min(n, start + width)
        yield start, end
        if end == n:
            break
        start = end - overlap


def span_max(starts, ends):
    """Best nonempty span, earliest start then earliest end on ties."""
    best = None
    for i, a in enumerate(starts):
        for j in range(i, min(i+MAX_SPAN, len(ends))):
            candidate = a + ends[j]
            if best is None or candidate > best[0]:
                best = candidate, i, j
    return best


def full_scan(reader, row):
    import torch
    tokenizer = reader.tokenizer
    q = tokenizer.encode(row["question"], add_special_tokens=False).ids
    width = MAX_LENGTH - len(q) - 3
    sessions = row["haystack_sessions"]
    texts = [serialize(turns) for turns in sessions]
    enc = tokenizer.encode_batch(texts, add_special_tokens=False)
    ids = [e.ids for e in enc]
    offsets = [e.offsets for e in enc]
    windows = [(i, a, b) for i, seq in enumerate(ids) for a, b in cover(len(seq), width)]
    best = [None]*len(texts)
    tokens = 0
    pre = [101, *q, 102]
    with torch.inference_mode():
        for j in range(0, len(windows), 8):
            batch = windows[j:j+8]
            inputs = [pre + ids[i][a:b] + [102] for i, a, b in batch]
            tokens += sum(map(len, inputs))
            tensor = torch.nn.utils.rnn.pad_sequence(
                [torch.tensor(x) for x in inputs], batch_first=True)
            positions = torch.arange(tensor.shape[1])[None, :]
            mask = positions < torch.tensor(list(map(len, inputs)))[:, None]
            seg = ((positions >= len(pre)) & mask).long()
            output = reader.model(input_ids=tensor, attention_mask=mask.long(), token_type_ids=seg)
            for (i, a, b), start, end in zip(batch, output.start_logits.tolist(),
                                              output.end_logits.tolist(), strict=True):
                part = slice(len(pre), len(pre)+b-a)
                total, left, right = span_max(start[part], end[part])
                if best[i] is None or total > best[i][0]:
                    first, last = offsets[i][a+left][0], offsets[i][a+right][1]
                    best[i] = total, texts[i][first:last]
    candidates = [dict(logit=s, **score(answer, row["answer"])) for s, answer in best]
    return dict(id=row["question_id"], width=width, sizes=list(map(len, ids)),
                windows=len(windows), tokens=tokens, spans=candidates)


def panel_results(record, scan):
    if scan["id"] != record["id"] or len(scan["sizes"]) != len(record["sizes"]):
        raise ValueError("query alignment")
    widths = [list(cover(n, scan["width"])) for n in scan["sizes"]]
    if (len(widths) != len(scan["spans"]) or sum(map(len, widths)) != scan["windows"] or
            sum(b-a+MAX_LENGTH-scan["width"] for windows in widths for a, b in windows) != scan["tokens"]):
        raise ValueError("window accounting")
    results = {}
    for name in PANEL:
        candidates = (range(len(widths)) if name == "Full"
                      else record["results"][name]["rank"][:5])
        pick = max(candidates, key=lambda i: (scan["spans"][i]["logit"], -i))
        result = scan["spans"][pick]
        results[name] = dict(f1=result["f1"], exact=result["exact"], session=pick,
                             windows=sum(len(widths[i]) for i in candidates),
                             tokens=sum(b-a+MAX_LENGTH-scan["width"]
                                        for i in candidates for a, b in widths[i]))
    return results


def run(root):
    rows = read(root)
    ids = select(rows)
    reader = Reader("minilm", threads=3)
    reader.tokenizer.no_truncation()
    reader.tokenizer.no_padding()
    path = root / "windows.jsonl"
    done = load(path) if path.exists() else []
    for r, row in zip(rows, stream(), strict=True):
        if r["id"] not in ids:
            continue
        if done:
            panel_results(r, done.pop(0))
            continue
        start = datetime.now().astimezone().isoformat()
        ts = perf_counter_ns()
        result = full_scan(reader, row)
        result.update(elapsed_ns=perf_counter_ns()-ts, started=start,
                      ended=datetime.now().astimezone().isoformat())
        panel_results(r, result)
        with path.open("a", encoding="utf-8", newline="\n") as f:
            print(json.dumps(result, separators=(",", ":")), file=f)
        print(r["id"], result["windows"], round(result["elapsed_ns"]/1e9, 2), flush=True)


def verify(root):
    rows = read(root)
    ids = select(rows)
    if len(ids) != 96:
        raise ValueError("panel should contain 96 distinct questions")
    cases = [r for r in rows if r["id"] in ids]
    return [panel_results(r, scan) for r, scan in
            zip(cases, load(root / "windows.jsonl"), strict=True)]


def summarize(rows):
    return {m: dict(f1=mean(r[m]["f1"] for r in rows), exact=sum(r[m]["exact"] for r in rows),
                    windows=sum(r[m]["windows"] for r in rows),
                    tokens=sum(r[m]["tokens"] for r in rows)) for m in PANEL}


if __name__ == "__main__":
    root = Path(sys.argv[1])
    if "--verify" not in sys.argv:
        run(root)
    print(json.dumps(summarize(verify(root))))
