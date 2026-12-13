# Structured developer memory replay

These are authored simulations. Each workflow has eight dependent checkpoints. The 20 earlier development probes are reported separately. A row measures selected memory before any answer model. No inference about people or weekly frequency follows.

Exact compares sets of (slot, value) pairs. Recall pools correct required pairs across queries. Contamination counts queries with any extraneous pair. Empty gold requires abstention for exact credit. Token counts use `cl100k_base` on newline-separated `slot: value` lines, preserving repeated selections. No shared query or wrapper is charged.

Each of 5 fresh passes replays the same fixed inputs in time order. Seed 811 shuffles policy order at each step. The local clock measures a single policy call, including selection or update, excluding initialization, rendering, tokenization, persistence and model time. Median and nearest-rank p99 pool calls. The p99 here describes a small local run and can fluctuate.

All baselines filter entity, project and expired events. FullContext returns every remaining observation. NaiveRAG ranks observations by positive lexical overlap and breaks ties by recency. Summary keeps the modal value per slot by distinct supporting sessions, favoring recent ties. LastWrite keeps the latest durable value. Both compact baselines prioritize the latest live override. All selective methods use the same lexical features and cap of 8 records. FullContext is uncapped. Summary is a local extractive baseline. No Mem0 or generative reader was run in this track.

Register requires two sessions or one explicit correction for durable values. Each ablation separately demotes corrections to assertions, assigns unique sessions to events, extends leases beyond the study, accepts one session, or collapses scopes. One-shot requirements, paraphrases and implicit changes deliberately test the limits of these structured inputs. Human judgments of task intent are encoded in the fixtures.

## Multi-session workflows

| Policy | Exact | Pair recall | Contaminated | Mean tokens | Read p50 / p99 (us) | Write p50 / p99 (us) |
|---|---:|---:|---:|---:|---:|---:|
| FullContext | 8/48 | 56/56 | 40/48 | 19.94 | 3.90 / 9.10 | 1.40 / 4.50 |
| NaiveRAG | 16/48 | 53/56 | 29/48 | 10.88 | 37.80 / 157.50 | 1.40 / 4.00 |
| Summary | 33/48 | 45/56 | 12/48 | 4.38 | 26.40 / 56.20 | 3.20 / 9.20 |
| LastWrite | 35/48 | 47/56 | 10/48 | 4.44 | 29.85 / 146.10 | 2.00 / 6.10 |
| Register | 39/48 | 48/56 | 3/48 | 4.08 | 37.25 / 95.40 | 44.90 / 583.80 |
| NoCorrection | 18/48 | 17/56 | 6/48 | 1.69 | 23.85 / 83.20 | 45.10 / 129.00 |
| NoDedup | 34/48 | 46/56 | 8/48 | 4.29 | 38.10 / 239.30 | 47.30 / 269.50 |
| NoTTL | 32/48 | 40/56 | 10/48 | 4.00 | 35.90 / 81.90 | 44.60 / 111.50 |
| Threshold1 | 39/48 | 51/56 | 6/48 | 4.52 | 38.15 / 144.30 | 43.10 / 135.40 |
| NoScope | 33/48 | 43/56 | 9/48 | 4.17 | 36.65 / 147.90 | 46.00 / 215.40 |

## Development probes

| Policy | Exact | Pair recall | Contaminated | Mean tokens | Read p50 / p99 (us) | Write p50 / p99 (us) |
|---|---:|---:|---:|---:|---:|---:|
| FullContext | 8/20 | 16/16 | 12/20 | 7.75 | 2.90 / 4.50 | 1.20 / 3.10 |
| NaiveRAG | 8/20 | 16/16 | 12/20 | 7.75 | 25.70 / 60.70 | 1.25 / 6.30 |
| Summary | 16/20 | 12/16 | 4/20 | 2.55 | 20.35 / 51.80 | 2.70 / 8.30 |
| LastWrite | 16/20 | 12/16 | 4/20 | 2.80 | 17.95 / 48.90 | 1.70 / 4.60 |
| Register | 16/20 | 12/16 | 0/20 | 2.05 | 24.70 / 68.10 | 42.40 / 244.70 |
| NoCorrection | 11/20 | 7/16 | 4/20 | 1.70 | 25.00 / 53.30 | 43.05 / 91.50 |
| NoDedup | 16/20 | 12/16 | 0/20 | 2.05 | 25.80 / 62.00 | 43.25 / 321.60 |
| NoTTL | 12/20 | 12/16 | 4/20 | 2.65 | 30.90 / 65.90 | 42.80 / 234.70 |
| Threshold1 | 20/20 | 16/16 | 0/20 | 2.75 | 33.10 / 67.30 | 42.70 / 111.30 |
| NoScope | 16/20 | 12/16 | 4/20 | 2.70 | 29.05 / 66.40 | 43.85 / 167.00 |

## Workflow disagreements

| Workflow | Register exact | LastWrite exact | Register only | LastWrite only |
|---|---:|---:|---:|---:|
| analytics | 5/8 | 6/8 | 0 | 1 |
| docs | 6/8 | 7/8 | 0 | 1 |
| migration | 6/8 | 7/8 | 1 | 2 |
| mobile | 8/8 | 5/8 | 3 | 0 |
| python | 7/8 | 5/8 | 2 | 0 |
| release | 7/8 | 5/8 | 3 | 1 |

Register misses on the workflows include the following checkpoints.

- `python-120` (paraphrase) expected `{'formatter': 'ruff format'}` and returned `{}`.
- `migration-0` (one-shot) expected `{'database': 'SQLite'}` and returned `{}`.
- `migration-744` (implicit-change) expected `{'database': 'SQLite', 'queue': 'RabbitMQ'}` and returned `{'database': 'SQLite', 'queue': 'NATS'}`.
- `docs-72` (one-shot) expected `{'format': 'Markdown'}` and returned `{}`.
- `docs-120` (paraphrase) expected `{'tone': 'terse'}` and returned `{}`.
- `analytics-96` (implicit-change) expected `{'renderer': 'Plotly'}` and returned `{'renderer': 'Vega'}`.
- `analytics-144` (lexical-collision) expected `{}` and returned `{'timezone': 'Europe/Paris'}`.
- `analytics-168` (paraphrase) expected `{'renderer': 'Plotly'}` and returned `{}`.
- `release-0` (one-shot) expected `{'channel': 'stable', 'registry': 'GHCR'}` and returned `{'channel': 'stable'}`.
