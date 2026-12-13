"""LongMemEval-S dense session retrieval, using only user turns for indexing.

Model and pooling protocol (Apache 2.0)
https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2

Encode the first 256 WordPieces of each text including special tokens.
Mean-pool with the attention mask, L2 normalize, and assign each session
the maximum cosine similarity of a user turn with the question. Cache
identical user strings across the run. build_ns includes cache lookups,
encoding uncached turns and vector assembly. query_ns includes encoding
the question, scoring and sorting. Both exclude dataset and model loading.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from time import perf_counter_ns
from urllib.request import urlopen

from .data import ensure as dataset, iter_rows

MODEL = "sentence-transformers/all-MiniLM-L6-v2"
REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
ROOT = Path(__file__).resolve().parents[1] / "build/models/all-MiniLM-L6-v2"
FILES = {
    "config.json": "953f9c0d463486b10a6871cc2fd59f223b2c70184f49815e7efbcab5d8908b41",
    "model.safetensors": "53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db",
    "tokenizer.json": "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037",
}


def _check(path, expected):
    with path.open("rb") as handle:
        digest = hashlib.sha256()
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"model checksum mismatch: {path}")


def ensure_weights():
    ROOT.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        path = ROOT / name
        if path.exists():
            _check(path, expected)
            continue
        with tempfile.TemporaryDirectory(dir=ROOT) as temp:
            part = Path(temp) / name
            url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}"
            with urlopen(url, timeout=180) as src, part.open("xb") as out:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    out.write(chunk)
            _check(part, expected)
            part.rename(path)


def order(scores, positions, count):
    """No matching user turns ranks after every nonempty session."""
    best = [-float("inf")] * count
    for score, pos in zip(scores, positions, strict=True):
        best[pos] = max(best[pos], score)
    return sorted(range(count), key=lambda i: (best[i], i), reverse=True)


def user_texts(sessions):
    return [(index, turn["content"]) for index, turns in enumerate(sessions)
            for turn in turns if turn["role"] == "user"]


class Dense:
    def __init__(self, threads=2):
        ensure_weights()
        import torch
        from tokenizers import Tokenizer
        from transformers import AutoModel

        torch.set_num_threads(threads)
        self.model = AutoModel.from_pretrained(
            ROOT, local_files_only=True, trust_remote_code=False, use_safetensors=True
        ).cpu().eval()
        self.tokenizer = Tokenizer.from_file(str(ROOT / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.no_padding()
        self.cache = {}

    def encode(self, texts):
        """Length-bucketed local fp32 inference. Return vectors in input order."""
        import torch

        result = [None] * len(texts)
        encodings = self.tokenizer.encode_batch(texts)
        indices = sorted(range(len(texts)), key=lambda i: len(encodings[i]))
        with torch.inference_mode():
            for offset in range(0, len(indices), 32):
                batch = indices[offset:offset + 32]
                width = len(encodings[batch[-1]])
                for i in batch:
                    encodings[i].pad(width)
                ids = torch.tensor([encodings[i].ids for i in batch])
                mask = torch.tensor([encodings[i].attention_mask for i in batch])
                hidden = self.model(input_ids=ids, attention_mask=mask).last_hidden_state
                weights = mask.unsqueeze(-1)
                mean = (hidden * weights).sum(1) / weights.sum(1).clamp(min=1)
                vectors = torch.nn.functional.normalize(mean, dim=1)
                for index, vector in zip(batch, vectors, strict=True):
                    result[index] = vector
        return result

    def rank(self, question, sessions):
        import torch

        start = perf_counter_ns()
        turns = user_texts(sessions)
        missing = list(dict.fromkeys(t for _, t in turns if t not in self.cache))
        if missing:
            self.cache.update(zip(missing, self.encode(missing), strict=True))
        positions = [pos for pos, _ in turns]
        vectors = torch.stack([self.cache[t] for _, t in turns]) if turns else None
        ready = perf_counter_ns()
        query = self.encode([question])[0]
        scores = torch.mv(vectors, query).tolist() if turns else []
        ranking = order(scores, positions, len(sessions))
        return dict(rank=ranking, build_ns=ready - start, query_ns=perf_counter_ns() - ready)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("output", type=Path, help="new JSONL output file")
    ap.add_argument("--smoke", action="store_true", help="first development question only")
    args = ap.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    source = dataset()
    encoder = Dense()
    encoder.encode(["Warm up the encoder."])
    args.output.parent.mkdir(parents=True, exist_ok=True)
    count = turns = 0
    with args.output.open("x", encoding="utf-8", newline="\n") as out:
        for row in iter_rows(source):
            qid = row["question_id"]
            if qid.endswith("_abs"):
                continue
            if args.smoke and int(hashlib.sha256(qid.encode()).hexdigest(), 16) % 5:
                continue
            sessions = row["haystack_sessions"]
            result = encoder.rank(row["question"], sessions)
            turns += len(user_texts(sessions))
            count += 1
            print(json.dumps(dict(id=qid, **result)), file=out, flush=True)
            if count % 50 == 0:
                print(f"ranked {count} questions", flush=True)
            if args.smoke:
                break
    if count != (1 if args.smoke else 470):
        raise ValueError(f"unexpected question count {count}")
    print(json.dumps(dict(questions=count, turns=turns, distinct=len(encoder.cache),
                          model=MODEL, revision=REVISION, threads=2)))


if __name__ == "__main__":
    main()
