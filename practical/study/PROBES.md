# Red-team probes and failure boundaries

This file separates verified behavior from open questions. The structured
workflow rows are fixed simulations, not a user study. Commands below run
without a model or network once the checked-in records are present.

## Six reviewer attacks

| Attack | Observed evidence | Boundary |
| --- | --- | --- |
| A → B → A and withdrawal | `examples.procedural_demo` and `tests/test_correction_memory.py` return the surviving value after each withdrawal | Requires ordered events with unique IDs |
| Temporary instruction survives too long | The demo returns `verbose` before 2000 ms and an empty result at 2000 ms | The caller must provide a correct TTL |
| Same-session repetition inflates confidence | `practical/study/oracle.json` checks duplicate assertions and every single-event withdrawal | The support guarantee is about session identity, not semantic deduplication |
| Entity or domain contamination | `tests/test_correction_memory.py` and the `NoScope` ablation exercise separate scopes | Scope extraction is supplied by the caller |
| Paraphrase and implicit change | `python-120`, `docs-120`, `migration-744`, and `analytics-168` are listed in `TRIALS.md` as failures | Lexical matching does not infer intent or synonyms |
| Public retrieval advantage | `PUBLIC.md` reports Register = StemBM25 on held LongMemEval-S at 319/379, and Register = LatestCue on all 1,997 top-five sets | The method is a typed state contract, not a general retrieval improvement |

## Reproduction

```powershell
python -S reproduce.py --memory-verify
python -S -m practical.oracle
```

The exhaustive local checker covers 18,521 short histories, 77,553
unchanged-or-single-withdrawal variants and 153,041 clock checks. It covers one
slot, two values, two sessions and the published TTL panel. It does not prove
the behavior of longer histories, a natural-language extractor, a persistence
layer or an answer model.

## What remains unmeasured

No experiment here establishes weekly pain frequency, five-task retention,
model adherence, cloud cost, multi-user deployment, privacy leakage from
downstream summaries or performance under thousands of slots. These are
limitations and planned follow-up measurements.
