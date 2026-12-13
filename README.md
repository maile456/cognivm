# CogniVM · How much should repeated evidence count in agent memory?

[中文](README.zh-CN.md) · [Protocol and proofs](MEMORY_INNOVATION.md) · [Artifact guide](memeval/ARTIFACT.md) · [All tables](memeval/results/TABLES.md) · [Reviewer questions](memeval/REVIEW.md) · [Original product guide](PRODUCT_GUIDE.md)

**The key result is a limit on what tuning can fix.** On 379 held LongMemEval-S questions the frozen retriever found every labeled session in its first five for 315 questions. BM25 with the same token normalization found 319. The paired two-sided exact test gave p=0.21875. Of our 64 misses, just five could be repaired even by choosing a different diminishing-returns curve for every question with access to its gold sessions.

## The research question

A user mentions a city and a month in one story. Elsewhere the same words appear in two unrelated stories. Pooling an entire session can give both accounts the same credit. Counting every turn can give retellings extra weight. We ask which retrieval decisions depend on the value given to repeated evidence.

```text
query + sessions → rare cues and turn positions → common-turn intersections
                                                        ↓
                                  H[r] = cue mass with r supporting turns
                                         ↙                     ↘
                   frozen score Σ H[r](1−2⁻ʳ)         all curves min(r,j)
                             ↓                                  ↓
                     top five sessions             stability or a counterexample
```

[SessionMemory](cognivm/recall.py) counts the mass of query cue subsets found together in a single turn. [CertifiedMemory](cognivm/stability.py) computes exact integer histograms. For each query, every session shares one increasing concave reward with f(0)=0 and f(1)=1. Its discrete slope decreases, so it is a convex mixture of capped linear curves. Agreement across all caps certifies top-five membership. [Independent checks](memeval/check_proofs.py) verify which missed evidence can be recovered under these assumptions.

```python
from cognivm.stability import CertifiedMemory

memory = CertifiedMemory([["Oslo in May"], ["Oslo", "May"], ["Rome in March"]])
result = memory.certify("Oslo May", k=1)
print(result.ranking[:1], result.stable)
```

## Reproduce

```powershell
python -S reproduce.py --verify
python -m pip install -r memeval/requirements.txt
python reproduce.py
```

The first command verifies the published logs and tables offline. The full run uses Python and Go, downloads pinned public inputs on first use, and writes an independent directory under `build/`. See [installation, data terms and scoring](memeval/ARTIFACT.md).

## Results

All@k counts questions for which **every** labeled session is selected. LongMemEval-S has 91 development and 379 held questions. The LoCoMo text-only projection has 1,527 eligible questions in ten dialogues. Full context retains 379/379 held evidence sets by construction and averages 104,079.8 tokens. The Summary baseline indexes two extractive turns per session. It has no Mem0 dependency.

<!-- table:Retrieval -->
| Method | Held All@3 | Held All@5 | Held All@10 | All@5 /470 | LoCoMo @3 | LoCoMo @5 | LoCoMo @10 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Summary | 196 | 219 | 249 | 273 | 427 | 548 | 753 |
| BM25 | 289 | 311 | 338 | 390 | 1078 | 1158 | 1275 |
| TurnBM25 | 278 | 303 | 331 | 379 | 1029 | 1121 | 1259 |
| StemBM25 | 298 | 319 | 346 | 399 | 1102 | 1188 | 1297 |
| MiniLM | 281 | 323 | 355 | 401 | 696 | 845 | 1076 |
| Witness | 289 | 315 | 341 | 396 | 1099 | 1195 | 1300 |
<!-- endtable -->

### Ablations

<!-- table:Ablation -->
| Method | Held All@3 | Held All@5 | Held All@10 | All@5 /470 | LoCoMo @3 | LoCoMo @5 | LoCoMo @10 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v0 | 285 | 306 | 331 | 384 | 1062 | 1138 | 1261 |
| NoStem | 285 | 306 | 335 | 385 | 1077 | 1160 | 1272 |
| NoDistinct | 289 | 315 | 341 | 396 | 1099 | 1195 | 1300 |
| Uniform | 273 | 307 | 341 | 387 | 1029 | 1137 | 1281 |
| NoRetention | 286 | 313 | 336 | 394 | 1087 | 1178 | 1288 |
| SessionPool | 284 | 310 | 338 | 391 | 1053 | 1155 | 1282 |
| TurnSum | 288 | 317 | 344 | 398 | 1093 | 1192 | 1305 |
| TurnMax | 287 | 312 | 338 | 392 | 1073 | 1169 | 1278 |
| Witness | 289 | 315 | 341 | 396 | 1099 | 1195 | 1300 |
<!-- endtable -->

Only the primary paired test was specified in advance. The following analysis was added after observing the negative primary result. Oracle bounds allow label-informed per-question choices. The deployed score uses one fixed curve.

<!-- table:Diagnosis -->
| Dataset | Hits | Capacity | Dominated | Joint | Recoverable | Unknown | Oracle bound |
| --- | --- | --- | --- | --- | --- | --- | --- |
| LongMemEval | 396 | 3 | 64 | 0 | 7 | 0 | 403 |
| held | 315 | 3 | 56 | 0 | 5 | 0 | 320 |
| LoCoMo | 1195 | 12 | 286 | 4 | 30 | 0 | 1225 |
<!-- endtable -->

### Limits

The split holds out question IDs. For 50 held questions, a gold conversation also occurs somewhere in the development data. Removing them leaves 283/329 for Witness and 287/329 for StemBM25. The [manuscript outline](PAPER_OUTLINE.md) discusses overlap and sensitivity.

The guarantee assumes fixed cue histograms and tie rules. It covers set membership only. Changing punctuation can alter support counts. Time, sarcasm, semantic paraphrase, erasure and conditional truth require separate evaluation. The sliding-window reader diagnostic is extractive. The study does not establish an improvement in generative QA or state-of-the-art accuracy. Removing one dialogue eliminates the net LoCoMo gain over StemBM25. See [cases and cost](memeval/results/TABLES.md) and [work log](OVERNIGHT_LOG.md).
