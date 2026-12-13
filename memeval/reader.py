"""Pinned local extractive readers for sensitivity tests.

Sources and license terms for the unchanged models:
https://huggingface.co/deepset/minilm-uncased-squad2 (CC BY 4.0)
https://huggingface.co/distilbert/distilbert-base-uncased-distilled-squad (Apache 2.0)

Both use the same uncased BERT vocabulary. We compare answerable questions
only, selecting a nonempty context span by the sum of start and end logits.
This auxiliary probe cannot estimate long-context generative QA accuracy.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import tempfile
from time import perf_counter
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / "build" / "models"
MAX_LENGTH = 384
MAX_SPAN = 30
_VOCAB = "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3"
_MODELS = {
    "minilm": (
        "deepset/minilm-uncased-squad2",
        "934656cdda79824eabf503ed56e15c01ddbdbe3f",
        {
            "config.json": "688d980e03e028843d378fb3bf9919dc4b677b24e2a6ef37c97815d5c056151b",
            "model.safetensors": "240478c7251d5e55be35feb47177054b960259b9328af662ea3cee87ce9755a6",
            "vocab.txt": _VOCAB,
        },
    ),
    "distilbert": (
        "distilbert/distilbert-base-uncased-distilled-squad",
        "dfb8fa0e03905f0b6ea92133e56b6fef138015f2",
        {
            "config.json": "d5c8ffef9b7e1dfb7dceed1f171efc30805f6021d4d16ff867ef697eb043e7d0",
            "model.safetensors": "a8f85421e410ee12fa02f5a2edc45dd7c3db75bfc6c3a05d6bb4c0385527d7c0",
            "vocab.txt": _VOCAB,
        },
    ),
}


def names() -> tuple[str, ...]:
    return tuple(_MODELS)


def _check(path, expected):
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError(f"SHA-256 mismatch for {path}")


def ensure(name, *, offline=False):
    if name not in _MODELS:
        raise ValueError(f"reader must be one of {names()}")
    model, revision, files = _MODELS[name]
    folder = ROOT / name
    for filename, expected in files.items():
        path = folder / filename
        if path.exists():
            _check(path, expected)
        elif offline:
            raise FileNotFoundError(path)
        else:
            folder.mkdir(exist_ok=True, parents=True)
            url = f"https://huggingface.co/{model}/resolve/{revision}/{filename}"
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                part = Path(temp) / filename
                with urlopen(url, timeout=180) as src, part.open("xb") as dest:
                    for chunk in iter(lambda: src.read(1024 * 1024), b""):
                        dest.write(chunk)
                _check(part, expected)
                part.rename(path)
    return folder


def _span(context, encoding, starts, ends):
    """Search only real context tokens. Prefer earlier spans on ties."""
    positions = [i for i, segment in enumerate(encoding.sequence_ids) if segment == 1]
    if not positions:
        return ""
    best = -float("inf")
    begin = end = 0
    offsets = encoding.offsets
    for i in positions:
        for j in range(i, min(i + MAX_SPAN, positions[-1] + 1)):
            score = starts[i] + ends[j]
            if score > best:
                best = score
                begin, end = offsets[i][0], offsets[j][1]
    return context[begin:end]


class Reader:
    """CPU inference. Use one instance per model across all comparison methods."""

    def __init__(self, name, *, offline=False, threads=2):
        folder = ensure(name, offline=offline)
        import torch
        from tokenizers import Tokenizer, models, normalizers, pre_tokenizers, processors
        from transformers import AutoModelForQuestionAnswering

        if threads is not None:
            torch.set_num_threads(threads)
        tokenizer = Tokenizer(models.WordPiece.from_file(str(folder / "vocab.txt")))
        tokenizer.normalizer = normalizers.BertNormalizer(lowercase=True)
        tokenizer.pre_tokenizer = pre_tokenizers.BertPreTokenizer()
        tokenizer.post_processor = processors.BertProcessing(("[SEP]", 102), ("[CLS]", 101))
        tokenizer.enable_truncation(max_length=MAX_LENGTH, strategy="only_second")
        tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        self.tokenizer = tokenizer
        self.model = AutoModelForQuestionAnswering.from_pretrained(
            folder, local_files_only=True, use_safetensors=True, trust_remote_code=False
        ).cpu().eval()
        self.name = name

    def answer(self, question: str, context: str) -> str:
        return self.answers([(question, context)])[0]

    def answers(self, pairs, batch_size=4) -> list[str]:
        """Each pair is (question, context). Tokens after the right limit are dropped."""
        import torch

        if batch_size < 1:
            raise ValueError("batch_size must be positive")
        pairs = list(pairs)
        predictions = []
        with torch.inference_mode():
            for offset in range(0, len(pairs), batch_size):
                batch = pairs[offset:offset + batch_size]
                encodings = self.tokenizer.encode_batch(batch)
                inputs = dict(input_ids=torch.tensor([e.ids for e in encodings]),
                              attention_mask=torch.tensor([e.attention_mask for e in encodings]))
                if self.name == "minilm":
                    inputs["token_type_ids"] = torch.tensor([e.type_ids for e in encodings])
                out = self.model(**inputs)
                for (_, context), enc, start, end in zip(
                    batch, encodings, out.start_logits.tolist(), out.end_logits.tolist(), strict=True
                ):
                    predictions.append(_span(context, enc, start, end))
        return predictions


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="Require all weights in local cache")
    args = parser.parse_args()
    for name in names():
        reader = Reader(name, offline=args.offline)
        question = "What was my cat called?"
        context = "My cat was called Willow."
        first = reader.answer(question, context)
        if first != "Willow":
            raise ValueError((name, first))
        batch = [(question, context + " The garden was warm." * 110)] * 16
        start = perf_counter()
        results = reader.answers(batch)
        elapsed = perf_counter() - start
        print(json.dumps(dict(model=_MODELS[name][0], revision=_MODELS[name][1],
                              parameters=sum(p.numel() for p in reader.model.parameters()),
                              short_answer=first, long_answer=results[0], pairs=len(batch),
                              threads=2, batch_size=4, max_length=MAX_LENGTH, seconds=elapsed)))


if __name__ == "__main__":
    main()
