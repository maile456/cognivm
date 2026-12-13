# CogniVM promotional video

[Play the film](promo.mp4) · [Mandarin voice track](voiceover.wav) · [English and Chinese subtitles](subtitles.srt)

The 48-second film has six scenes and eleven narrated cues. The 1080p24 MP4
includes an AAC recording of the local Windows SAPI voice and bilingual
captions burned into the picture. No external subtitle file is needed to play it.

| Seconds | Cues | Picture and narration |
| --- | --- | --- |
| 0–5 | 1 | Introduce local memory for coding agents. |
| 5–11 | 2 | The agent sees two conflicting formatters after a correction. |
| 11–29 | 3–7 | Follow five events. Observe Black, confirm it in a second session, switch to Ruff, enable `verbose` for one simulated second, then clear it. The temporary setting affects output detail only. Ruff stays active. |
| 29–37 | 8–9 | Show the simulated workflow scores, then compare public All@5 counts with StemBM25 and LatestCue. Register ties LatestCue on both datasets. |
| 37–43 | 10 | Trace the active rule from the event ledger through the register to the agent prompt. |
| 43–48 | 11 | Show the offline verification command and repository address. |

The animation illustrates a scripted sequence. Results come from the
`workflow` split of `practical/study/trials.jsonl`, the held split of
`practical/study/long.jsonl` and eligible questions in `practical/study/locomo.jsonl`.
The public metric measures evidence retrieval. It does not estimate answer accuracy.

## Rebuild on Windows

Use Python 3.10+, Segoe UI and Microsoft YaHei UI. Install the development
dependencies once with `python -m pip install -e ".[dev]"`. The media build
uses Pillow, NumPy, OpenCV and FFmpeg supplied by `imageio-ffmpeg`.
Run these commands in order from the repository root.

```powershell
python promo/build_video.py
python promo/build_audio.py
python -m pytest -q tests/test_promo_audio.py
```

The first command writes `build/promo-silent.mp4`. The second uses the default
`zh-CN` SAPI voice (Microsoft Huihui Desktop for the published recording).
Use `python promo/build_audio.py --no-synthesize` to reuse the supplied WAV
when the words and timings are unchanged. Each new recording keeps a pause
before the next cue. The builder rejects speech that would require more than
1.32× speed and leaves the published MP4 in place if decoding, resolution,
frame count or duration checks fail. Edit `SEGMENTS` in `build_audio.py` to
change the spoken Chinese, English translation or cue boundaries.
