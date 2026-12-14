# CogniVM · Control when your assistant can use a memory

[中文](README.zh-CN.md) · [Bilingual website](https://maile456.github.io/cognivm/) · [Offline demo](docs/index.html) · [50-second film](promo/privacy_demo.mp4) · [Defense slides](presentation/privacy_defense.pptx)

You want your assistant to suggest a low-sugar drink while you share your screen. Your diagnosis should stay private. CogniVM lets you **save the original, approve a specific suggestion for a shared screen, and withdraw that suggestion independently**. The workspace runs on your computer.

## Try it without keeping any records

Use Python 3.10 or later. No API key, model download or third-party runtime package is required. If you already have the `product-polish` checkout, run just the last line from its root.

```bash
git clone --branch product-polish --single-branch https://github.com/maile456/cognivm.git
cd cognivm
python -m cognivm --demo --open
```

The demo opens a browser on an available local port. If the tab doesn't open, use the URL printed in your terminal. **Ctrl+C stops the service and discards the demo database.** Closing the tab alone does not stop it.

![The local workspace showing a fictional private record and a separate low-sugar suggestion](docs/assets/desk-workspace.png)

### Try a change of audience

The workspace uses Chinese controls. The [bilingual website](docs/index.html) offers the same example as a scripted walkthrough.

1. In private mode, click **填入饮料示例** to load the fictional example, then **检测并预览** to check its grade. The record is still unsaved.
2. Click **确认保存**. Review the proposed suggestion and choose **授权公屏摘要** to allow it for food recommendations on a shared screen.
3. Switch to **公共屏幕**. Load the sample question and click **查询记忆**. The answer offers low-sugar options. Switch to **主动提醒** and repeat the query. The suggestion disappears.
4. Return to private mode. **撤销摘要** withdraws the suggestion while retaining the source. **级联删除** removes the source and its registered descendants from active memory.

**Search and shortcuts.** In private mode, search source text and suggestions in **我的记忆** or filter by task and permission. This filters the loaded list locally, without sending a query. Switching modes clears the filters. In the text box, **Ctrl+Enter** (⌘+Enter on macOS) previews without saving in private mode and runs a query in the other two modes.

**Check the scope.** A hint is a fixed suggestion, not a free-form summary. When several hints match or the rules recognize a negation or withdrawal, no new hint is proposed. Rules can miss nuances. If you allow the original on a shared screen, it takes precedence over the hint. To share only the hint, keep the original private. Switch modes before sharing a window. Tabs share one local session, but switching modes does not clear content already displayed in other tabs.

### Keep your own records

Run `python -m cognivm --open` for the [persistent workspace](http://127.0.0.1:8766/). Its default SQLite file is `~/.cognivm/desk/personal.sqlite3`. Use `--port 0` if port 8766 is busy.

- **Install once:** run `python -m pip install .` from the checkout in a virtual environment. Within that environment, `cognivm-desk --open` works from any directory. Add `--demo` for an empty temporary session.
- **Upgrading:** if the current directory contains `build/personal.sqlite3`, the new launcher asks you to choose a database rather than silently switching. To keep using that file, run `python -m cognivm --db build/personal.sqlite3 --open`. The source-only `python -m graduation.desk` still defaults to that path.

## What the checks found

The [workflow log](graduation/results/workflow.jsonl) covers six scripted needs, including food, travel and scheduling. Exposure, choice accuracy and deletion are measured separately.

| Check | Comparison | With the relevant control |
| --- | ---: | ---: |
| Private source marker visible in restricted queries | 24/24 without the gate | **0/24** with the gate |
| Approved hints shown on a shared screen | 0/6 with hints disabled | **6/6** with hints enabled |
| Correct model choices on the same six tasks, reversing option order | 8/12 with hints disabled | **12/12** with hints enabled |
| All registered descendants removed in chain and star tests | 0/12 deleting only the source row | **12/12** with cascade deletion |

These checks cover specific markers and registered source links. A viewer might infer private information from a suggestion. Deletion does not reach backups, screenshots, model parameters or untracked copies. Event keys live in the same SQLite database as the events. Protect the database with local file permissions.

### When does a local model help?

On [1,125 held-out synthetic dialogues](privacy_study/results/summary.json), the five-class macro F1 was **0.7492** for window rules, **0.6578** for legacy rules on all turns, and **0.4526** with the window disabled. The window rules still graded 25 of 225 critical cases as public. The full set contains 250 underlying facts in five arrangements each. Human review of the [blind sample](privacy_study/data/blind.csv) is pending.

![Macro F1 across four rule settings and the window classifier’s confusion matrix. Rows are assigned grades and columns are predictions.](assets/privacy_results.png)

The [3B trial](graduation/results/model.json) scored the same 135 dialogues across methods, including 27 critical cases. The model was Qwen2.5-3B-Instruct Q4_K_M. The workspace defaults to rules because the cascade missed fewer critical cases here but cost more time and reduced overall grading quality.

| Method | Correct | Macro F1 | Critical cases missed | Grading p95 |
| --- | ---: | ---: | ---: | ---: |
| Window rules | 99/135 | 0.7447 | 3 | 0.558 ms |
| Rules with optional model review | 72/135 | 0.5110 | 0 | 90.429 ms |
| Zero-shot model | 36/135 | 0.1791 | 2 | 100.446 ms |

**Fresh-process variation.** The [standalone run](graduation/results/cold/model.json) and [concurrent-server run](graduation/results/cold/parallel/model.json) agreed on every prediction and routing flag. Compared with the original server, the cascade differed on 14 of 135 examples and scored 71/135. Rule outputs stayed identical. All runs included warm-up. The timing column measures grading in the original run and excludes server startup. Median cascade latency was 33.209 ms with one server and 716.615 ms with two. Close other model servers before benchmarking.

Two further limits matter. The [correction test](privacy_study/results/feedback.jsonl) reached 10/10 for close wording and 0/10 for more distant paraphrases after three corrections per topic. On 8,000 Chinese PII examples paired with masked controls, localized Presidio scored higher binary F1 than the project detector, 0.9843 versus 0.9136. See the [evaluation protocol](privacy_study/README.md) for source licenses, baselines and the separate retrieval experiment.

## Verify the evidence

From the repository root, run the offline evidence checks using only the Python standard library:

```bash
python -B -S -m graduation.qa --verify
```

This recomputes statistics from saved results, not fresh inference. The printed `build/graduation/qa/` run directory contains individual logs and `summary.json`. The model check reports the known `DRIFT` above. Run `python -B -S -m graduation.reproduce --verify --strict` to return exit code 3 for that difference.

To check the slides and decode the film, run `python -B -S -m graduation.check_media` with FFmpeg and ffprobe installed. For fresh model inference on Windows x64, run `python -m graduation.reproduce --run`. The [reproduction guide](graduation/REPRODUCE.md) covers downloads, checksums, existing servers and separate run directories. The [evaluation kit](privacy_study/README.md) explains how to rerun the public datasets.

## Project and defense materials

| Topic | Files |
| --- | --- |
| Thesis in Chinese | [Read online](graduation/THESIS.md) · [Editable Word draft](graduation/thesis_draft.docx) |
| System | [Engineering report](graduation/ENGINEERING.md) · [Test report](graduation/TEST_REPORT.md) · [Acceptance checklist](graduation/ACCEPTANCE.md) |
| Demonstration | [Narrated 1080p film](promo/privacy_demo.mp4) · [Subtitles](promo/privacy_demo.srt) · [Recording and build script](promo/build_privacy_video.py) |
| Defense | [Slides](presentation/privacy_defense.pptx) · [Speaker notes](presentation/PRIVACY_NOTES.md) · [Q&A and live demo](graduation/DEFENSE_QA.md) |

## Developer memory and earlier experiments

`python -m examples.procedural_demo` replays a switch from Black to `ruff format`, a temporary instruction, expiry and withdrawal. The [procedure register](cognivm/correction_memory.py) uses explicit scopes and session IDs. It stores durable events in SQLite. The workspace's privacy corrections are separate and last only for the current session.

The [structured simulation](practical/study/TRIALS.md) found exact matches at 39/48 checkpoints for the register and 35/48 for LastWrite. In the [LongMemEval-S pilot](research/records/public-eval-held.json), the register and StemBM25 recovered all annotated sessions in the top five for the same 319 of 379 questions. This measures evidence retrieval. See [public results](practical/study/PUBLIC.md), [failure analysis](practical/study/FAILURE_ANALYSIS.md) and the [earlier interactive page](docs/procedures.html). Run `python -S reproduce.py --memory-verify` to verify this earlier study offline.

<details>
<summary>Historical LongMemEval-S label audit</summary>

The [session-retrieval study](memeval/ARTIFACT.md) compared annotated session IDs with a narrower turn-tag definition. Full context retains every session by construction.

<!-- table:Labels -->
| Scope | n | Same labels | Nonempty different | Empty tags | Full hits |
| --- | --- | --- | --- | --- | --- |
| held | 379 | 311 | 27 | 41 | 379 |
| all | 470 | 387 | 32 | 51 | 470 |
<!-- endtable -->

</details>
