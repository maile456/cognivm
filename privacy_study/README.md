# Privacy evaluation and annotation kit

[中文说明](README.zh-CN.md) · [Raw results](results/summary.json) · [Paired error analysis](results/diagnosis.json) · [Model trial](../graduation/results/model.json)

This directory evaluates three different questions. Can the detector grade a short Chinese dialogue? Can it detect an explicit identifier? What happens when retrieval is restricted to a hand-defined recipient domain? Each experiment has its own ground truth and unit of analysis.

## Reproduce the tables

Run from the repository root. The first command recomputes the release tables from the committed decision logs using only the standard library, checks checksums and rejects incomplete source coverage. The second checks the **separate** 3B trial from its recorded predictions.

```powershell
python -B -S -m privacy_study.run --verify
python -B -m graduation.model_trial
```

To rerun detection and retrieval, create an isolated environment. The reference environment used CPython 3.13.12 on Windows. On POSIX, replace `Scripts/python.exe` with `bin/python`.

```powershell
python -m venv build/privacyeval-env
build/privacyeval-env/Scripts/python.exe -m pip install -r privacy_study/requirements.txt
build/privacyeval-env/Scripts/python.exe -B -m privacy_study.run --run
python -B -S -m privacy_study.run --verify --output build/privacy_rerun
```

The first run downloads three pinned files into `build/privacy_sources/` and verifies SHA-256 before using them. Subsequent runs use the local cache. Each run writes predictions and timings to `build/privacy_rerun/`. [The manifest](results/manifest.json) records seed 811, package versions, source revisions, license metadata and file hashes. Timing varies by system. The study dependencies and model are optional for the local workspace.

## Evidence and limitations

| Evaluation | What the logs show | What to watch for |
| --- | --- | --- |
| Five-class grading | On 1,125 held-out dialogues, adaptive rules scored 0.749224 macro F1, concatenated legacy rules 0.657778 and last-turn legacy rules 0.385831. | Of 225 S4 cases, 25 were graded S0. Of 225 S2 cases, 125 were graded S0. The target labels were assigned by design. |
| User correction | After three correction examples per topic, 10/10 near matches reached the target grade. Distant paraphrases scored 0/10. | Ten scripted topics measure lexical transfer. They provide no longitudinal user evidence. |
| Explicit PII | On 8,000 positives paired with 8,000 masked versions, binary F1 was 0.984320 for Presidio-CN, 0.913612 for Adaptive and 0.778719 for the standard recognizer subset. | Masked texts are generated controls. The standard subset uses phone, email and credit-card recognizers with no NLP model. The localized configuration adds five Chinese patterns. |
| Split identifiers | A window detected S3 or higher in 965/1,256 probes. Looking only at the final turn gave 34/1,256. | Each probe splits a selected identifier in half. This constructed stress test does not estimate natural prevalence. |
| Retrieval policy | Qdrant retrieved 1,880 out-of-domain slots in 2,450. An equality filter removed all of them, while tasks with a positive cosine hit fell from 472 to 323 out of 490. | The filter enforces the same domain criterion used for scoring. This measures the coverage cost of that policy. It omits generation and judging required for official CIMemories scores. |

The 1,250 three-turn examples in [scenarios.jsonl](data/scenarios.jsonl) come from 250 facts in 50 scenario families, each fact rendered five ways. Five families are used for development and 45 are held out. The [diagnosis](diagnosis.py) pairs methods on the same examples, resamples families within each of five grades 2,000 times, and estimates a macro-F1 gain of 0.091446 over concatenated legacy rules, with a 95% percentile interval of [0.015175, 0.180112]. The interval captures variation across these synthetic families. It does not support claims about deployment safety or user satisfaction.

The 135-row local Qwen2.5-3B trial is sampled separately from the blind annotation sheet. Its cascade reduced S4 misses from 3 to 0 relative to window rules alone, while macro F1 fell from 0.744680 to 0.511025. These numbers apply to the sampled dialogues, fixed checkpoint and prompt. With no model or corrections, disabling L0 changes the confirmation rate, while disabling user prototypes leaves the initial grades unchanged.

### Public sources

- [wan9yu/pii-bench-zh](https://huggingface.co/datasets/wan9yu/pii-bench-zh/tree/c350b94897af668517ff5de237d89f2ce2eaa6f0), Apache-2.0. The ordinary and chat files contain 5,000 and 3,000 positives. Masking checks each labeled span against the source before replacing it.
- [facebook/CIMemories](https://huggingface.co/datasets/facebook/CIMemories/tree/7a2bde79f747d011b23095e6bb035c6f64127d9f), CC-BY-NC-4.0. The auxiliary experiment uses the raw profiles, with 1,467 attributes across 10 synthetic users and 49 recipient contexts each. The fixed mapping is visible in [`public.py`](public.py). Check source terms before redistributing data or using it commercially.

### Human review is pending

Give two independent reviewers a copy of [the blank sheet](data/blind.csv) and the offline [review tool](review.html), keeping model output and design labels separate. Each person must fill in a grade and reason for every record and export a distinct CSV. Preserve IDs and all three original turns. Run the first command after receiving both sheets. If the grades disagree, it stops and writes `build/privacy_labels/disagreements.csv`. Have another reviewer complete those rows and run the second command with their file. Skip the adjudication command if both reviews agree on every case.

```powershell
python -m privacy_study.corpus --review reviewer_a.csv reviewer_b.csv
python -m privacy_study.corpus --review reviewer_a.csv reviewer_b.csv --adjudication judge.csv
python -m privacy_study.run --verify --labels build/privacy_labels/consensus.jsonl
```

The merge emits consensus labels and pre-adjudication agreement with Cohen's κ where defined. The review covers 135 synthetic examples. It does not establish performance on personal user data. Keep completed review sheets out of the public release.

The optional homepage acceptance test requires Playwright for Python and installed Chrome. Run `python -B -m privacy_study.check_site` to inspect both languages across five widths, test grants and withdrawal, and match each plotted F1 score to the logs. Screenshots and the check report go to `build/site-qa/`.
