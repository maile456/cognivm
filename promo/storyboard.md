# CogniVM promotional video

The film is generated entirely from local files with Pillow and OpenCV. It uses
`mp4v` because `ffmpeg` and `ffprobe` were not installed on the build host.

Scenes

1. 0–5s. Product promise and local-first positioning.
2. 5–11s. The everyday failure, with old and new procedure values mixed.
3. 11–20s. Scoped support, correction, temporary override and expiry.
4. 20–29s. The real offline demo sequence.
5. 29–37s. Real structured-workflow and public-benchmark evidence.
6. 37–43s. Event ledger, scoped register and agent-prefix architecture.
7. 43–48s. Reproduction command and open-source call to action.

`python promo/build_video.py` regenerates `promo/promo.mp4`. The script reads
`practical/study/trials.jsonl`, `practical/study/long.jsonl`, and
`practical/study/locomo.jsonl`, so displayed metrics come from checked-in raw
traces. It does not claim a user study or general retrieval superiority.
