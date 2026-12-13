# Artifact guide · 复现手册

Run from the repository root on the research branch. The published tables and all three offline checks need only Python 3.10+ and this checkout. The reference machine ran Windows 11 AMD64, Intel Core i5-13500H, Python 3.13.12, PyTorch 2.12.0+cpu and Go 1.25.0. Experiments use CPU inference. A GPU, cloud reader, model account and API key are unnecessary.

## Offline inspection · 离线验收

```powershell
python -S reproduce.py --verify
python -S -m memeval.check_proofs memeval/results
python -S -m memeval.clusters
```

The first command checks [15 raw hashes](results/sha256.json), question order, splits, labels, ranking permutations, budget arithmetic, the development winner, exact certificates, perturbations, window counts and all [published tables](results/TABLES.md). The second command independently checks the evidence bounds from saved histograms without importing the solver. The third reports dialogue-level paired results. Offline checks trust the recorded inputs. Regenerating the embeddings, scores, tokens and histograms requires the full run.

## Complete CPU reproduction · 从公开数据重新运行

Install Go 1.25 and the Python dependencies once. The commands below use a separate Windows environment. With dependencies already available, the last command alone runs the entire experiment.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r memeval/requirements.txt
.\.venv\Scripts\python.exe reproduce.py
```

The runner creates a timestamped directory under `build/`. To give the result a name, choose a path that does not exist. The second line below audits that named run later.

```powershell
python reproduce.py --output build/replication
python -S reproduce.py --audit build/replication
```

Each run executes the Python and Go suites, validates or downloads both datasets and model files, repeats development, retrieves sessions, computes certificates, repeats stress tests, runs two readers and scans full histories. It writes `commands.jsonl`, the raw traces, a fresh manifest and `TABLES.md` in the selected directory. Inputs under `build/datasets` and `build/models` are reused after SHA-256 checks. The measured combined sizes here were 280,188,741 and 490,736,120 bytes respectively. Installing the Python environment, tokenizer cache and Go build cache takes additional space. First use requires access to Hugging Face, GitHub and the tiktoken encoding host. The full scan is the longest step. Each completed panel question appends a line to `windows.jsonl`.

The final comparison checks every parsed field except recorded timestamps and elapsed times. Timing columns are regenerated from each run. Different CPU kernels can change floating point logits and ties. A difference fails the strict check and preserves both directories. Inspect the first mismatched row reported by the command. Failed commands leave partial results and a status in the command log. Run again in a fresh directory. A completed output can be audited without downloading models. Keep the frozen reference files unchanged.

Optional source-level cross-check after downloading the datasets

```powershell
python -S -m memeval.enumerate_support memeval/results
python -S -m memeval.overlap
python -S -m memeval.publish
```

The first command directly enumerates subsets within each utterance using Python sets and combinations. It shares the tokenizer with the index and bypasses the bitset dynamic program. The second measures split overlap and reruns the paired comparison without held questions whose gold sessions appear anywhere in development. The last checks the tables embedded in both READMEs and the manuscript outline against the archived report.

## Inputs and attribution

| Input | Upstream terms | Pinned version and checks |
|---|---|---|
| [LongMemEval-S cleaned](https://huggingface.co/datasets/xiaowu0162/longmemeval-cleaned) | MIT on the card | [data.py](data.py), revision 98d7416 |
| [LoCoMo](https://github.com/snap-research/locomo) | [CC BY-NC 4.0](https://github.com/snap-research/locomo/blob/3eb6f2c585f5e1699204e3c3bdf7adc5c28cb376/LICENSE.txt) | [locomo.py](locomo.py), revision 3eb6f2c |
| [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) | Apache-2.0 | [dense.py](dense.py), revision 1110a24 |
| [deepset MiniLM SQuAD2](https://huggingface.co/deepset/minilm-uncased-squad2) | CC BY 4.0 | [reader.py](reader.py), revision 934656c |
| [DistilBERT SQuAD](https://huggingface.co/distilbert/distilbert-base-uncased-distilled-squad) | Apache-2.0 | [reader.py](reader.py), revision dfb8fa0 |

This repository distributes derived measurements and source code. Conversation text, answer strings and model weights stay in the local cache. Respect the upstream terms, including LoCoMo's noncommercial restriction, when using the data and derivatives. Prediction hashes support equality checks and offer no privacy guarantee.

## Protocol and interpretation

- Seed 811 sets method order and participates in deterministic reader panel selection. Split by the big-endian SHA-256 integer of question ID modulo 5. Remainder zero gives 91 development questions. The remaining 379 form a self-defined held split. The [original protocol](../MEMORY_INNOVATION.md) and grid traces are retained. The 30 abstention questions are excluded. No official hidden test set was used.
- The ranker receives the question and user texts only. Labels are session positions derived from `answer_session_ids`. All@k requires every such position and Any@k requires at least one. Tag@5 uses only nonempty sets with a user `has_answer` tag and an ID containing `answer`. The [upstream repository](https://github.com/xiaowu0162/LongMemEval/tree/main/src/retrieval) is the protocol reference. Gold-conditioned diagnostics run after ranking.
- The additional LoCoMo experiment projects exact evidence turn IDs onto sessions. Both speakers' text is included. Dates, names as metadata, images and captions are excluded. Category 5 contributes 446 exclusions, empty evidence 4, unresolved references 9. Use the dialogue-level sign-flip analysis for dependence within groups. Each of 1,024 flips exchanges an entire dialogue between methods. Interpret under independent group exchangeability only.
- LongMemEval delivers full selected conversations including both roles. Each session is encoded separately with `cl100k_base` after role prefixes, newline separation and two trailing newlines. Fixed-budget admission scans the entire ranking and skips oversized blocks. The full-context row measures all-session coverage and serialization wall time only. Query timing excludes index building, tokenization for cost accounting, downloads and model initialization. Dense indexing amortizes exact repeated turn strings across questions.
- `Summary` selects two user turns by query-blind cosine-to-centroid order before session BM25. It represents extractive summaries. No Mem0 service was run. BM25 uses k1=1.5 and b=0.75, unique query terms and log((N+1)/(df+0.5)). TurnBM25 takes the maximum over indexed turns. StemBM25 uses the shared suffix normalizer. MiniLM retrieves by maximum cosine over 256-WordPiece turn embeddings.
- `v0` uses unstemmed union mass. NoStem, NoDistinct, Uniform and NoRetention remove respectively the suffix rules, exact deduplication, rarity odds and independent retention. SessionPool merges turns. TurnSum and TurnMax aggregate per-turn masses. Ties favor the later session. The primary exact two-sided McNemar test compares Witness with StemBM25 at held All@5. Other tests are exploratory. Test validity depends on independent discordances.
- Two SQuAD readers force a single span of up to 30 tokens. Short probes use at most 6,000 characters and 384 WordPieces including question and special tokens. Chronological is a truncated prefix. Lowercase, strip ASCII punctuation and English articles, then score bag-of-words token F1 and normalized exact match. MiniLM may report two unused pooler weights. The 96-question panel selects the first 16 IDs per held group sorted by SHA-256 of `windows/811/` plus the ID. It scores all overlapping windows per session with stride equal to available width minus 32. It reuses uncalibrated maximum logits for every retrieval method. A larger candidate pool can increase the chance of a spurious maximum. No score here measures official generative QA.
- [Sensitivity tests](REVIEW.md) address repetition, distribution changes, conditional preferences and indirect inference. The offline ceiling proof uses a distinct curve per question with access to gold. It bounds what this specific evidence representation permits.

## 中文速查

归档复核用 `python -S reproduce.py --verify`。完整重算用 `python reproduce.py`。新输出写入独立目录，已存在的目标目录会报错退出。若数值不一致，查看首个差异文件与行号并保留两份结果。每次全量重跑会以本轮实测时间重新生成表格。

优先阅读[主表](results/TABLES.md)、[证明](../MEMORY_INNOVATION.md)和[反例](REVIEW.md)。主指标只检查标注证据是否找全。研究对象是检索排序对重复证据的敏感性。阅读器是补充诊断，随问题变化的理论最优分数仅用来定位误差来源。
