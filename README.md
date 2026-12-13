# CogniVM · Remembering corrections across sessions

[中文](README.zh-CN.md) · [Protocol](MEMORY_INNOVATION.md) · [Review](REVIEW.md) · [Manuscript](PAPER_OUTLINE.md) · [Product guide](PRODUCT_GUIDE.md)

A developer has used Black twice. They switch to `ruff format` for this project. Which formatter should an agent put in its next prompt? What if the developer withdraws that decision? CogniVM keeps a register of current procedures with a source history for each decision.

## Project showcase

- [Official website](https://maile456.github.io/cognivm/) · [Offline page](docs/index.html) with the interactive correction, expiry and withdrawal walkthrough.
- [Animated browser demo](promo/interactive_demo.html) for a full-screen, no-network product walkthrough.
- [48-second video with Mandarin narration and bilingual captions](promo/promo.mp4) · [Subtitles](promo/subtitles.srt) · [Voice track](promo/voiceover.wav) · [Storyboard](promo/storyboard.md)
- [Defense presentation](presentation/thesis_defense.pptx) · [Speaker notes](presentation/SPEAKER_NOTES.md)

Regenerate the local media artifacts when the evidence tables change:

```powershell
python promo/build_video.py
python promo/build_audio.py
python presentation/generate_ppt.py
python presentation/check_layout.py
```

## Try it locally

From the checkout root with Python 3.10 or newer, run `python -m examples.procedural_demo`. The example checks five outputs with a simulated clock. It needs no API key, model or network access.

```text
Two sessions confirm Black  →  black
Explicit correction         →  ruff format
Temporary output setting    →  verbose
At its expiry               →  []
Withdraw formatter switch   →  black
```

```python
from cognivm import CogniVM

vm = CogniVM()
for day in ("Monday", "Tuesday"):
    vm.record_procedure("formatter", "black", session_id=day)
vm.record_procedure("formatter", "ruff format", session_id="Wednesday", correction=True)
print(vm.recall("Which formatter should I use?").render_system_prefix())
```

The [register](cognivm/correction_memory.py) groups events by entity, slot, modality and domain. Support counts distinct sessions. A correction can replace the current choice immediately. Recall filters by validity and lexical overlap. The state transition uses no model calls. The caller supplies the scope and a stable session ID. Free-form corrections, sarcasm and implicit exceptions may be missed.

For a file-backed `CogniVM(db_path=...)`, procedural events live in the same SQLite database as the cold ledger, in the `procedural_events` table. Disk databases enable WAL, `synchronous=FULL`, and a busy timeout. Startup replays committed rows, concurrent instances are covered by SQLite locking, and unlearning marks matching sources revoked. The existing ledger append path still commits its encrypted event before the procedure projection, so cross-table atomicity for a single `ingest()` call is not claimed.

## Evidence and reproduction

The public retrieval tables are in [`practical/study/PUBLIC.md`](practical/study/PUBLIC.md), the structured workflow tables and ablations are in [`practical/study/TRIALS.md`](practical/study/TRIALS.md), and the bounded survivor check is [`practical/study/oracle.json`](practical/study/oracle.json). From the repository root, use the first command for offline verification and the second to create an independent run under `build/`.

The six red-team probes and their limits are recorded in [`practical/study/PROBES.md`](practical/study/PROBES.md).

```powershell
python -S reproduce.py --memory-verify
python reproduce.py --memory
```

The fresh run writes a new directory containing public-study traces and a structured replay. It never overwrites checked-in records.

The [LongMemEval-S pilot](research/records/public-eval-held.json) found **no gain in evidence coverage over StemBM25**. Both found every annotated session in the first five on exactly the same 319 of 379 questions. The projection maps explicit correction cues to one shared slot. This is a weak approximation of a typed developer workflow. Retrieval leaves answer generation and adherence unmeasured.

The [structured workflow replay](practical/study/TRIALS.md) reports Register `39/48` exact with `3/48` contaminated, versus LastWrite `35/48` and `10/48`. The [failure-strata diagnostic](practical/study/FAILURE_ANALYSIS.md) shows why the public corpora do not establish typed correction or revocation gains. These are fixed simulations and selector-visible proxies, not user research.

<details>
<summary>Historical check of LongMemEval-S label definitions</summary>

The previous [session-retrieval study](memeval/ARTIFACT.md) compared session IDs against a narrower turn-tag rule. The current pilot scores session IDs. Full retains all sessions by construction.

<!-- table:Labels -->
| Scope | n | Same labels | Nonempty different | Empty tags | Full hits |
| --- | --- | --- | --- | --- | --- |
| held | 379 | 311 | 27 | 41 | 379 |
| all | 470 | 387 | 32 | 51 | 470 |
<!-- endtable -->

</details>
