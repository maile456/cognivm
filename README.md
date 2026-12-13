# CogniVM · Remembering corrections across sessions

[中文](README.zh-CN.md) · [Protocol](MEMORY_INNOVATION.md) · [Review](REVIEW.md) · [Manuscript](PAPER_OUTLINE.md) · [Product guide](PRODUCT_GUIDE.md)

A developer has used Black twice. They switch to `ruff format` for this project. Which formatter should an agent put in its next prompt? What if the developer withdraws that decision? CogniVM keeps a register of current procedures with a source history for each decision.

## Project showcase

- [Official project page](docs/index.html) with the interactive correction, expiry and withdrawal walkthrough.
- [Promotional video](promo/promo.mp4) · [Storyboard](promo/storyboard.md)
- [Defense presentation](presentation/thesis_defense.pptx) · [Speaker notes](presentation/SPEAKER_NOTES.md)

Regenerate the local media artifacts when the evidence tables change:

```powershell
python promo/build_video.py
python presentation/generate_ppt.py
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

For a file-backed `CogniVM(db_path=...)`, the procedural event stream is persisted beside the database as `<db_path>.procedures.json`. Writes use a temporary file followed by replacement, startup replays the event order, and unlearning revokes matching procedural events before the snapshot is saved. The sidecar is intended for a single writer. Multi-process locking and crash-window recovery are not covered.

## Evidence and reproduction

The public retrieval tables are in [`practical/study/PUBLIC.md`](practical/study/PUBLIC.md), the structured workflow tables and ablations are in [`practical/study/TRIALS.md`](practical/study/TRIALS.md), and the bounded survivor check is [`practical/study/oracle.json`](practical/study/oracle.json). From the repository root, use the first command for offline verification and the second to create an independent run under `build/`.

The six red-team probes and their limits are recorded in [`practical/study/PROBES.md`](practical/study/PROBES.md).

```powershell
python -S reproduce.py --memory-verify
python reproduce.py --memory
```

The fresh run writes a new directory containing public-study traces and a structured replay. It never overwrites checked-in records.

The [LongMemEval-S pilot](research/records/public-eval-held.json) found **no gain in evidence coverage over StemBM25**. Both found every annotated session in the first five on exactly the same 319 of 379 questions. The projection maps explicit correction cues to one shared slot. This is a weak approximation of a typed developer workflow. Retrieval leaves answer generation and adherence unmeasured.

The [20 development fixtures](practical/results/rows.jsonl) helped tune lexical matching. The register with support threshold one returned the expected value or silence in 20 cases, versus 12 for last-write-wins. That baseline ignores expiry and returns every entity. Those choices favor the register. The original `*_tokens` fields count characters. The fixtures give no estimate of user pain frequency, weekly benefit or adoption.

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
