# Desk reads: SQL count and local elapsed time

[Baseline](before.json) · [Current](after.json) · [Harness](../../../scripts/bench_desk.py) · [Regression tests](../../../tests/test_desk_scale.py)

The primary measurement is the number of SQLite statements per call. Each size uses
a new temporary WAL database. Sources alternate between food and travel, with
private-only policies. The first two in every block of four have an approved view.
Every call checks all card fields in order or, on a public screen, the exact
deduplicated food suggestion. The query text is “喝什么”. No user records are read.

## Results

| Sources / events | Read | SQL before → after | Before (ms) | After (ms) |
| ---: | :--- | ---: | ---: | ---: |
| 10 / 16 | Private cards | 35 → 5 | 0.635 [0.616–0.706] | 0.501 [0.425–1.371] |
| 10 / 16 | Public food recall | 25 → 4 | 0.474 [0.459–0.667] | 0.225 [0.207–0.570] |
| 100 / 150 | Private cards | 303 → 5 | 6.194 [5.622–10.560] | 3.726 [3.242–5.359] |
| 100 / 150 | Public food recall | 203 → 4 | 4.538 [4.031–7.839] | 1.550 [1.248–2.712] |
| 1000 / 1500 | Private cards | 3003 → 5 | 68.085 [60.126–106.411] | 45.488 [36.140–85.508] |
| 1000 / 1500 | Public food recall | 2003 → 4 | 46.763 [42.527–53.170] | 26.470 [15.473–61.037] |

Both read paths used the same number of statements across all three sizes
after batching. All six medians fell, but not every call was faster: at 1,000
sources, public recall peaked at 61.037 ms versus 53.170 ms in the baseline.

Times are median [minimum–maximum] milliseconds across 25 warm calls. A separate
traced call counts statements without charging trace callback time to either
implementation, followed by two untimed warmups. The two runs were sequential,
not isolated or interleaved. CPU scheduling and system load affect timings;
sample ranges are not confidence intervals. The JSON files retain every timing,
Python and SQLite versions, and SHA-256 hashes of imported project sources and
the harness after normalizing CRLF to LF.

The current path batches keys and relationships and selects authorized IDs
before decoding recall candidates. Fewer statements do **not** imply constant
time: cards still materialize the entire list, and recall visits the selected
domain. No expiry cleanup was due. This test excludes database creation, writes,
browser rendering, HTTP, model inference, concurrent traffic and long dependency
chains. It measures neither end-to-end response time nor answer quality.

## Reproduce

From a checkout with commit `f945a78` in local history, use PowerShell. The
baseline is an archive, not a checkout change. Both commands use the exact same
harness and write to a fresh location. The results directory is never overwritten.

```powershell
$run = Join-Path $PWD ("build/polish/bench-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $run | Out-Null
git archive --format=zip -o "$run/base.zip" f945a78 cognivm graduation/__init__.py graduation/desk.py
Expand-Archive "$run/base.zip" -DestinationPath "$run/src"
New-Item -ItemType Directory "$run/src/scripts" | Out-Null
Copy-Item scripts/bench_desk.py "$run/src/scripts/"
Push-Location "$run/src"
try {
    python -B -S -m scripts.bench_desk --sizes 10 100 1000 --repeats 25 --out "$run/before.json"
    if ($LASTEXITCODE) { throw "Baseline failed" }
} finally { Pop-Location }
python -B -S -m scripts.bench_desk --sizes 10 100 1000 --repeats 25 --out "$run/after.json"
if ($LASTEXITCODE) { throw "Current run failed" }
$run
```

With a source ZIP and no Git history, run the final Python command alone with
a new output path. Compare statement counts, not exact wall-clock durations.
