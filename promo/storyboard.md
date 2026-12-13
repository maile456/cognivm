# CogniVM promotional video

The visual draft is generated from local files with Pillow and OpenCV. The final
MP4 is re-encoded with the bundled `imageio-ffmpeg` binary so it can carry a
local SAPI narration track and burned-in subtitles. No network or cloud service
is needed.

Scenes

1. 0–5s. Product promise and local-first positioning.
2. 5–11s. The everyday failure, with old and new procedure values mixed.
3. 11–29s. A moving browser-style state transition. Event cards light up in
   sequence, the active value changes from `black` to `ruff format`, a
   temporary `verbose` lease appears, then expiry restores the durable value.
   The right-hand prefix panel changes with the state, so this section is an
   interaction trace rather than a text-only slide.
4. 29–37s. Real structured-workflow and public-benchmark evidence.
5. 37–43s. Event ledger, scoped register and agent-prefix architecture.
6. 43–48s. Reproduction command and open-source call to action.

`python promo/build_video.py` regenerates the silent visual draft. Then
`python promo/build_audio.py` synthesizes the offline narration, writes
`promo/subtitles.srt`, and replaces the MP4 with the H.264/AAC subtitled
version. The script reads
`practical/study/trials.jsonl`, `practical/study/long.jsonl`, and
`practical/study/locomo.jsonl`, so displayed metrics come from checked-in raw
traces. `promo/voiceover.wav` is a 48-second mono source track. It does not
claim a user study or general retrieval superiority.
