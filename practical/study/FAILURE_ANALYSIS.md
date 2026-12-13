# LongMemEval-S failure strata

This is a failure-strata diagnostic over frozen retrieval traces. Strata are selector-visible proxies derived from question type and question wording. The public corpora do not annotate typed corrections, revocations, or habits, so these rows cannot establish performance on those semantics.

| Proxy stratum | n | BM25 | StemBM25 | LatestCue | Register | Register vs StemBM25 |
|---|---:|---:|---:|---:|---:|---:|
| `temporal_update` | 214 | 166/214 (77.6%) | 169/214 (79.0%) | 169/214 (79.0%) | 169/214 (79.0%) | +0 |
| `correction_or_update` | 149 | 144/149 (96.6%) | 144/149 (96.6%) | 144/149 (96.6%) | 144/149 (96.6%) | +0 |
| `habit_or_preference` | 54 | 44/54 (81.5%) | 45/54 (83.3%) | 45/54 (83.3%) | 45/54 (83.3%) | +0 |
| `multi_hop` | 300 | 232/300 (77.3%) | 239/300 (79.7%) | 239/300 (79.7%) | 239/300 (79.7%) | +0 |
| `negation_or_withdrawal` | 4 | 2/4 (50.0%) | 2/4 (50.0%) | 2/4 (50.0%) | 2/4 (50.0%) | +0 |
| `other` | 47 | 47/47 (100.0%) | 47/47 (100.0%) | 47/47 (100.0%) | 47/47 (100.0%) | +0 |

## Interpretation

The Register is a state projection layered on the same StemBM25 evidence. In this corpus it changes ranking only when a cue-derived record overlaps the query. A tie with StemBM25 means the public benchmark did not expose typed state-transition evidence, not that the mechanism has been shown useless. Any claim about withdrawal or forgetting requires a dedicated labeled protocol.

# LoCoMo failure strata

This is a failure-strata diagnostic over frozen retrieval traces. Strata are selector-visible proxies derived from question type and question wording. The public corpora do not annotate typed corrections, revocations, or habits, so these rows cannot establish performance on those semantics.

| Proxy stratum | n | BM25 | StemBM25 | LatestCue | Register | Register vs StemBM25 |
|---|---:|---:|---:|---:|---:|---:|
| `temporal_update` | 423 | 369/423 (87.2%) | 371/423 (87.7%) | 371/423 (87.7%) | 371/423 (87.7%) | +0 |
| `correction_or_update` | 69 | 56/69 (81.2%) | 55/69 (79.7%) | 55/69 (79.7%) | 55/69 (79.7%) | +0 |
| `habit_or_preference` | 93 | 74/93 (79.6%) | 78/93 (83.9%) | 79/93 (84.9%) | 79/93 (84.9%) | +1 |
| `multi_hop` | 326 | 85/326 (26.1%) | 99/326 (30.4%) | 99/326 (30.4%) | 99/326 (30.4%) | +0 |
| `negation_or_withdrawal` | 6 | 5/6 (83.3%) | 5/6 (83.3%) | 5/6 (83.3%) | 5/6 (83.3%) | +0 |
| `other` | 710 | 630/710 (88.7%) | 638/710 (89.9%) | 638/710 (89.9%) | 638/710 (89.9%) | +0 |

## Interpretation

The Register is a state projection layered on the same StemBM25 evidence. In this corpus it changes ranking only when a cue-derived record overlaps the query. A tie with StemBM25 means the public benchmark did not expose typed state-transition evidence, not that the mechanism has been shown useless. Any claim about withdrawal or forgetting requires a dedicated labeled protocol.
