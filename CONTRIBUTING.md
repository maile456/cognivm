# Contributing to CogniVM

CogniVM is a local, single-owner memory desk. Its core contract: the owner can
preview a memory, choose where it may appear, revoke a recommendation without
losing the source, and remove the source and its registered derivatives together.

## Start from a checkout

Use Python 3.10+ in a fresh virtual environment. The desk itself uses the standard
library. For manual testing use a disposable, empty database and synthetic text:

```sh
python -m cognivm --demo
```

Open the address printed by the process. To test persistence, use a new database
path under `build/` and reopen that same path after restarting. Do not commit
personal data, database files, model weights or reviewer drafts.

## Choose the smallest useful check

Run these commands from the repository root, not from the installed wheel.

| Change | Local check |
| --- | --- |
| Recorded results or tables | `python -B -S -m graduation.qa --verify` |
| Python or published artifacts | `python -m pip install ".[dev]"` then `python -B -m pytest -q` |
| Desk UI | Install Playwright and Chrome, then `python -B -m graduation.check_browser` |
| Gateway | `go -C gateway test -mod=readonly -count=1 ./...` then `go -C gateway vet ./...` |
| Packaging | Install with `python -m pip install .` in a clean environment, then `python -I scripts/smoke_wheel.py` |

The five offline checks use only Python and the checked-in records. They neither
download a model nor generate new predictions. A `DRIFT` line means the archived
model processes disagreed. To treat that disagreement as a separate failure,
run `python -B -S -m graduation.reproduce --verify --strict` (exit 3 for drift).
See the [reproduction guide](graduation/REPRODUCE.md) before collecting new data.

## Full acceptance

Install Go as specified in [gateway/go.mod](gateway/go.mod), a C toolchain for
Go race detection, Google Chrome, FFmpeg and ffprobe. Then run:

```sh
python -m pip install ".[dev]" playwright
python -B -m graduation.qa
```

Each run prints a fresh `build/graduation/qa/<UTC timestamp>/` directory.
Inspect `summary.json` for the mode, planned checks, current step and final
status. Each check streams its combined output to a separate log. A timeout
or missing executable fails that check but later checks still run. The default
limit is 600 seconds **per check**; use `--timeout 900` on a slower machine.
The runner exits 0 on success, 1 on check failure and 130 on Ctrl+C. A partial
report with a nonfinal status is not a passing run.

For releases, test a clean source archive and the installed wheel separately.
Use Python 3.10 as well as your development version. Verify that none of the
archived files changed during the run. Keep raw logs local: they can include
absolute paths from the host. Remote CI is not enabled on this branch.

## Pull requests

- Reproduce the issue with a focused regression test. Cover both the intended
  result and an important negative case (wrong task, expired item or revoked grant).
- Keep runtime dependencies small. The Go gateway uses the standard library.
- Describe what changed, which checks you ran and their limits. Never replace a
  recorded batch just to make a failing assertion pass.
