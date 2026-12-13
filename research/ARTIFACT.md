# Reproducing the coding-agent evidence study

## Quick start

Use a full Git clone containing the v1.5.0 tag and the history of a7d8eec. Work from the repository root on the research branch. The pinned run used Windows amd64, CPython 3.13.12, Go 1.25.0 including standard library source, and SQLite 3.51.1 with FTS5. See [manifest.json](results/manifest.json) for the OS, architecture, packages and input digests. Other Go versions or platforms may select different source files and trigger a mismatch. A source archive without .git still supports the frozen replay.

[SHA256SUMS](results/SHA256SUMS) covers the raw logs, the resolved, curve and stress traces, the manifest and the tables after CRLF normalization. This detects accidental changes. Trust in the checksum file itself requires a trusted copy of the research commit.

```sh
python -m pip install -r research/requirements.txt
python -X utf8 reproduce.py
```

The first BPE use may download tiktoken's cl100k_base data. No cloud model, inference service, project credentials or user repository upload is needed. For disconnected use, install the Python packages and warm the tokenizer cache before the run. No data is pushed. Each full run writes to a new build/ae-* directory. Give --output a nonexistent directory to choose a name. Read commands.jsonl for exact stdout, stderr, command arguments and exit codes, raw.jsonl for selections, curve.jsonl for timings of budget reuse, stress.jsonl for counterexamples, and TABLES.md for the comparison, ablations and costs. A nonzero exit is a failed reproduction. Latencies vary. The replay requires identical non-timing fields including all decisions, costs and scores for the principal experiment.

```sh
python -S -X utf8 reproduce.py --verify
```

The replay works with the Python standard library alone. It checks frozen logs, recomputes scores, compares exact solutions and checks tables, curve choices and stress cases. Both modes compare the paper and the two README tables against the original measurements. New timings stay in the rerun directory. The frozen replay skips Git, Go, extraction, tokenization and solving the MILP. See [frozen tables](results/TABLES.md), [protocol](../TRUE_INNOVATION.md), [review](REVIEW.md) and [paper outline](../PAPER_OUTLINE.md).

## Re-solve from a source archive

The following commands use just the checked-in graph inputs. The first needs only the Python standard library. It re-solves the exact dynamic program and pair-aware greedy baseline for each input. The second also invokes the independent solver in SciPy. The original source fragments are required for token counts and ranking, so those measurements remain part of the full reproduction.

```sh
python -S -m research.resolve
python -m research.resolve --milp
```

仅有源码压缩包时，在根目录运行第一条命令，可从已提交的图重新求解 1611 个案例。第二条命令还会对每个案例重新求解整数规划。重建原文、重跑检索和重新分词需要带完整历史和标签的仓库。

## Local review demo

Run these commands from the repository root on a frozen, shareable source tree. The first prints the selected fragment IDs, actual size and digest. The second simulates a test file edit after planning. Neither sends code to a model.

```sh
python -m research.preview gateway/internal/cognivm TenantVM.Recall TenantVM.Ingest NewTenantVM
python -m research.preview gateway/internal/cognivm TenantVM.Recall TenantVM.Ingest NewTenantVM --drop-test-file cognitive_paradigm_test.go
```

Use --save with a new local filename only when raw source is appropriate. This offline illustration does no masking. A production caller must obtain a consistent snapshot, apply its sharing policy, recheck the snapshot before dispatch and rebuild after any out-of-model change. The displayed budget covers fragments, with no system prompt.

## Protocol and interpretation

1. Read every revision touching gateway/internal/cognivm through a7d8eec. Use the shipped source of bytes, math, path, slices, sort and strings as a second corpus. Extract complete function declarations via go/parser and go/types with host build constraints, LF normalization, bodies including nested closures. Missing direct edges, unexecuted calls, interfaces, helper traversal and assembly are discussed in the review. No project tests from old snapshots are run.
2. Select symbols with a resolved direct test caller. Shuffle by seed 451, 1729, 2026, partition into blocks of six, keep short tails and sort IDs inside each query. These are generated review requests on real code. They overlap across seeds and revisions. The entire pool comprises each requested definition and tests directly calling at least one target. Exclude unrelated files for every method. This prefiltered setup measures selection after retrieval. A user session, patch success or real prompt is a different observation.
3. Price the UTF-8 serialization defined in data.encode including the file/symbol header and blank line. Charge shared tests once. Use 8192, 16384, 32768 bytes. One pair means one definition accompanied by at least one direct caller test. Sum over distinct requested symbols per query. Maximum guaranteed score W takes the worst deletion of one whole test file after packing. Current score N ignores deletions. Next uses the next package-changing Git revision, invalidates any changed file including production files, and performs no reread. No look-ahead in selection.
4. The original v1.5.0 SDK L2 pager processes confirmed equal-priority entries with one tag per target, definitions then tests in stable order. The tag tree is checked against imported files. Deduplicate page IDs at entry level. SQLite FTS5 BM25 uses OR over ID tokens. scikit-learn TF-IDF uses cosine on normalized word vectors. All three admit whole fragments in ranked order skipping oversize items. They receive target IDs, with no trained model. These are reference selectors and a tagged component, not complete product performance estimates.
5. Pair greedy chooses the better prefix under absolute and cost-normalized marginal gains, including backups. HiGHS optimizes the full integer scenario model with zero relative gap and independent validation. Both receive the same edge information as the dynamic program. Full optimizes (W,N,−bytes). Nominal optimizes (N,−bytes). Single keeps the union of cheapest witnesses per goal. Named retains domain labels. Enumerate considers every covered definition subset. The last two isolate computation costs without changing the target. Curve keeps the same target across all smaller budgets and may return a different tied optimum.
6. Warm the first problem, shuffle selector order with seed 712 and measure one wall-clock selection per method per instance. Record per-case nanoseconds and mean actual cl100k_base length. Cost tables exclude extraction, generation and shared validation. Historical partial overlap precludes interpreting query counts as independent trials. Real next-edit behavior can be worse than a nominal strategy.

## Successor check

The original Next uses file survival on the old call graph. In the supplemental check, each retained test and definition must still appear at the same file and ID and the direct call must resolve again in the next package snapshot. See [resolved.jsonl](results/resolved.jsonl). Each lost edge would be recorded as a definition and test index pair. Reproduction includes this check after selection. For an independent rerun use `python -m research.successor build/your-run` after a full pass in that directory.

## Post hoc sensitivity

The full run also emits [a separate comparison](results/COOCCURRENCE.md) and its [paired log](results/cooccurrence.jsonl). Co-occurring sets of two to six distinct API goals come from the resolved calls in each test. Deduplicate identical goal sets within the same snapshot. Each set is evaluated with the tests that proposed the set present and held out. The latter excludes every test with exactly that set of calls. All queries, including empty pools, keep the original three budgets. This comparison addresses dependence on random grouping and was added after inspecting the main results.

## Trace schema

The source, seed, block and budget identify a row. Goal index i maps to bit i of d. Test index j maps to bit j of t. Test tuples store ID, size, call mask. Files list definitions first. Score stores W, N and negative bytes. Edit lists surviving pair counts after removal of each lexicographically sorted candidate test file. Next is null when no package successor exists. Validate a run by checking the manifest hash and recomputing each selected cost and file loss. Rebuild from pinned sources for the actual text.

The bundled finite check covers all nonempty masks for three definitions and three tests, their integer partition shapes in contiguous cost order, and all integer budgets. Larger optional runs support checkpoints. The following command is CPU intensive. Use a new path or resume its own compatible file. One completed shard is appended at a time. Each row includes a source fingerprint, index range, CPU seconds, outcome histogram and digest of the optimum triples. The larger check is separate from the primary tables.

```sh
python -m research.certify --defs 4 --tests 5 --shard 1000 --resume build/check.jsonl
```

## 中文核验要点

运行前保留完整 Git 历史及 v1.5.0 标签。标准库依赖本机安装的 Go 源码，跨系统构建标签可能改变候选池。完整命令会跑 Python、原 Go 网关、提取器、有限图核验、十种选择策略、多预算与边界测试，随后逐字段与冻结结果核对。仅验证存档用 --verify。结果在新的 build 子目录中，提交的论文表格保持原样。

每一行是一次请求和一个预算，W 表示删除任意一个测试文件后还能展示的不同目标数，N 是删除前数量，Next 是按真实后继提交移除所有变化文件后的剩余数量。多条记录共享源文件与历史，计数未作独立样本显著性推断。模型是否能理解、测试是否通过、代理是否修复了缺陷都没有在该指标中测量。
