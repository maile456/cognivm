# Public session retrieval study

This measures evidence coverage. Answer accuracy and user satisfaction remain untested. The earlier pilot already inspected the held split, so results are exploratory. Full retains every gold session by construction and has no ranking cutoff. All@k counts questions with every gold session in the first k. Any@5 needs one.

LongMemEval-S excludes 30 abstentions. Only user turns enter its indexes. LoCoMo includes both speakers without identifiers, using 1,527 questions from ten dialogues after excluding category 5 and missing or unresolved evidence. The retrieval unit is a complete session for every method. Summary ranks via the two user utterances nearest each session centroid (both speakers on LoCoMo). BM25 is the naive lexical retrieval baseline.

Both projections add 0.1 per matched query stem (cap 0.3 per session) to StemBM25. Each sentence with a change cue or preference supplies up to six lexical topics. LatestCue uses the most recent change per topic. Register also accepts a value supported across two sessions. Values use two content stems after a marker or the first two in the sentence if none follow. Session order resolves recency and later positions break ties. Lexical topics can collide, preference matching is narrow, and change cues can be incidental. The corpora lack typed corrections, expiry or revocation labels.

Costs are mean cl100k_base token counts summed over separate complete session blocks (top five or full history). LongMemEval-S uses both roles with role prefixes for output. LoCoMo joins plain utterances using newlines. Build and query times are local wall-clock milliseconds. Join measures assembling preformatted blocks separately. Times exclude tokenization for accounting, disk I/O and any reader. Each dialogue index in LoCoMo is built once and its build time is repeated per eligible question. Method execution order uses seed 811.

## LongMemEval-S held

| Method | n | All@5 | All@10 | Any@5 | Tokens | Build p50 | Query p50 | Query p99 | Join p50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full | 379 | — | — | — | 104079.8 | — | — | — | 0.29680 |
| BM25 | 379 | 311 | 338 | 361 | 13136.8 | 9.42450 | 0.16550 | 0.75080 | 0.02210 |
| Summary | 379 | 219 | 249 | 324 | 12529.1 | 14.34160 | 0.14350 | 0.46070 | 0.02390 |
| StemBM25 | 379 | 319 | 346 | 364 | 13271.9 | 12.28510 | 0.17660 | 0.48460 | 0.01830 |
| LatestCue | 379 | 319 | 346 | 364 | 13271.0 | 23.71900 | 0.21900 | 1.10990 | 0.01780 |
| Register | 379 | 319 | 346 | 364 | 13271.0 | 28.50310 | 0.21780 | 0.63930 | 0.01880 |

## LongMemEval-S dev

| Method | n | All@5 | All@10 | Any@5 | Tokens | Build p50 | Query p50 | Query p99 | Join p50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full | 91 | — | — | — | 104028.2 | — | — | — | 0.32960 |
| BM25 | 91 | 79 | 82 | 89 | 13015.1 | 10.05950 | 0.19220 | 1.14190 | 0.02310 |
| Summary | 91 | 54 | 64 | 79 | 12646.8 | 15.53120 | 0.16580 | 3.89050 | 0.02630 |
| StemBM25 | 91 | 80 | 87 | 89 | 13288.5 | 13.08950 | 0.19420 | 1.06890 | 0.01980 |
| LatestCue | 91 | 80 | 87 | 89 | 13317.9 | 25.12290 | 0.23120 | 1.13540 | 0.02210 |
| Register | 91 | 80 | 87 | 89 | 13317.9 | 30.15440 | 0.22690 | 0.80390 | 0.02280 |

## LongMemEval-S all

| Method | n | All@5 | All@10 | Any@5 | Tokens | Build p50 | Query p50 | Query p99 | Join p50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full | 470 | — | — | — | 104069.8 | — | — | — | 0.30680 |
| BM25 | 470 | 390 | 420 | 450 | 13113.3 | 9.56245 | 0.17180 | 0.75080 | 0.02250 |
| Summary | 470 | 273 | 313 | 403 | 12551.9 | 14.51655 | 0.14755 | 0.80760 | 0.02485 |
| StemBM25 | 470 | 399 | 433 | 453 | 13275.1 | 12.44525 | 0.17865 | 0.50180 | 0.01845 |
| LatestCue | 470 | 399 | 433 | 453 | 13280.1 | 23.95285 | 0.22010 | 1.10990 | 0.01880 |
| Register | 470 | 399 | 433 | 453 | 13280.1 | 29.04380 | 0.22000 | 0.65190 | 0.01945 |

## LoCoMo

| Method | n | All@5 | All@10 | Any@5 | Tokens | Build p50 | Query p50 | Query p99 | Join p50 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Full | 1527 | — | — | — | 16952.0 | — | — | — | 0.01390 |
| BM25 | 1527 | 1158 | 1275 | 1332 | 3150.6 | 5.02210 | 0.04310 | 0.14950 | 0.00260 |
| Summary | 1527 | 548 | 753 | 709 | 2995.3 | 8.08980 | 0.03270 | 0.12420 | 0.00270 |
| StemBM25 | 1527 | 1188 | 1297 | 1367 | 3174.3 | 6.44180 | 0.04450 | 0.14300 | 0.00260 |
| LatestCue | 1527 | 1189 | 1297 | 1368 | 3174.6 | 13.87740 | 0.05210 | 0.17820 | 0.00260 |
| Register | 1527 | 1189 | 1297 | 1368 | 3174.6 | 15.47250 | 0.05220 | 0.19790 | 0.00260 |

## Held LongMemEval-S by question type, All@5

| Type | n | BM25 | Summary | StemBM25 | LatestCue | Register |
| --- | --- | --- | --- | --- | --- | --- |
| knowledge-update | 61 | 60 | 38 | 60 | 60 | 60 |
| multi-session | 103 | 69 | 44 | 76 | 76 | 76 |
| single-session-assistant | 45 | 42 | 40 | 43 | 43 | 43 |
| single-session-preference | 24 | 17 | 13 | 19 | 19 | 19 |
| single-session-user | 44 | 44 | 35 | 44 | 44 | 44 |
| temporal-reasoning | 102 | 79 | 49 | 77 | 77 | 77 |

## Register against simpler controls

| Dataset | Control | Order changed | Set@5 changed | Wins All@5 | Ties | Losses |
| --- | --- | --- | --- | --- | --- | --- |
| LongMemEval-S held | StemBM25 | 50 | 2 | 0 | 379 | 0 |
| LongMemEval-S held | LatestCue | 1 | 0 | 0 | 379 | 0 |
| LongMemEval-S dev | StemBM25 | 15 | 1 | 0 | 91 | 0 |
| LongMemEval-S dev | LatestCue | 0 | 0 | 0 | 91 | 0 |
| LongMemEval-S all | StemBM25 | 65 | 3 | 0 | 470 | 0 |
| LongMemEval-S all | LatestCue | 1 | 0 | 0 | 470 | 0 |
| LoCoMo | StemBM25 | 138 | 6 | 1 | 1526 | 0 |
| LoCoMo | LatestCue | 0 | 0 | 0 | 1527 | 0 |

Paired counts are descriptive. Overlap across questions and within dialogues precludes treating all questions as independent trials. A tied All@5 result provides no evidence of superior retrieval. Compare timing and set changes as well.

## Replay

Run `python -S -m memeval.public_study --verify` to audit saved ranks offline. With `tiktoken==0.13.0`, run `python -m memeval.public_study --output build/public-replay` to regenerate in a fresh directory. The loaders check source digests before use. Only clock fields may differ. Data and preprocessing details are in [the corpus guide](../../memeval/ARTIFACT.md).

LongMemEval-S SHA-256 `d6f21ea9d60a0d56f34a05b609c79c88a451d2ae03597821ea3d5a9678c3a442`

LoCoMo SHA-256 `79fa87e90f04081343b8c8debecb80a9a6842b76a7aa537dc9fdf651ea698ff4`
