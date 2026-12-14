"""Run acceptance checks in a source checkout; never refresh published evidence."""

import argparse
import json
import os
import platform
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def commands(relative, *, verify):
    evidence = {
        "memory": "python -B -S reproduce.py --memory-verify",
        "legacy": "python -B -S reproduce.py --verify",
        "privacy": "python -B -S -m privacy_study.run --verify",
        "models": "python -B -S -m graduation.reproduce --verify",
        "blind": "python -B -S -m graduation.blind_trial --verify",
    }
    if verify:
        return evidence
    return {
        "pytest": "python -B -m pytest -p no:cacheprovider -q",
        "go": "go -C gateway test -mod=readonly -count=1 ./...",
        "vet": "go -C gateway vet ./...",
        "race": "go -C gateway test -mod=readonly -race -count=1 ./...",
        **evidence,
        "workflow": f"python -B -m graduation.workflow --run --out {relative}/workflow",
        "fresh3b_archive": "python -B -S -m graduation.reproduce --verify --out graduation/results/refactor",
        "purpose_archive": "python -B -S -m graduation.purpose_trial --verify",
        "purpose_live": f"python -B -S -m graduation.purpose_trial --run --out {relative}/purpose",
        "boundary_live": f"python -B -S -m graduation.boundary_trial --check --out {relative}/boundaries",
        "agent_archive": "python -B -S -m graduation.agent_trial --verify",
        "agent_live": f"python -B -S -m graduation.agent_trial --run --out {relative}/agent",
        "intent_archive": "python -B -S -m graduation.intent_trial --verify",
        "intent_live": f"python -B -S -m graduation.intent_trial --run --out {relative}/intent",
        "intent_decisions": f"python -B -S -m graduation.intent_trial --verify --out {relative}/intent --compare",
        "semantic_archive": "python -B -S -m graduation.semantic_trial --verify",
        "release_3b": "python -B -S -m graduation.reproduce --verify --out graduation/results/round2",
        "fieldkit": "python -B -m graduation.fieldkit_browser",
        "desk": "python -B -m graduation.check_browser",
        "shared": "python -B gateway/check_shared_view.py",
        "site": "python -B -m privacy_study.check_site",
        "media": "python -B -S -m graduation.check_media",
    }


def checkpoint(folder, report):
    """Interrupted writes must not destroy the last complete progress report."""
    staging = folder / "summary.json.tmp"
    staging.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    staging.replace(folder / "summary.json")


def stop_tree(process):
    # A check may itself run Go, Playwright, FFmpeg or several Python processes.
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=10,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass  # At a minimum stop our direct child below.
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if process.poll() is None:
        process.kill()
    process.wait()


def log_details(path):
    """Hash exact bytes; retain only the end of verbose logs in memory."""
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
        stream.seek(max(0, stream.tell() - 8192))
        output = stream.read().decode("utf-8", errors="replace").replace(str(ROOT), ".")
    return digest.hexdigest(), output


def run_check(name, command, folder, env, timeout):
    args = command.split()  # Static commands, repository-relative paths only.
    if args[0] == "python":
        args[0] = sys.executable
    start = time.monotonic()
    log = folder / f"{name}.log"
    code = None
    error = None
    with log.open("xb") as stream:
        try:
            process = subprocess.Popen(
                args,
                env=env,
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=stream,
                stderr=subprocess.STDOUT,
                start_new_session=os.name != "nt",
            )
        except OSError as exc:
            status = "launch_error"
            error = f"Could not start {args[0]}: {exc}"
        else:
            try:
                code = process.wait(timeout=timeout)
                status = "passed" if code == 0 else "failed"
            except subprocess.TimeoutExpired:
                stop_tree(process)
                status = "timeout"
                error = f"Exceeded {timeout}s limit"
            except KeyboardInterrupt:
                stop_tree(process)
                raise
    elapsed = round(time.monotonic() - start, 3)
    digest, output = log_details(log)
    print(f"{name}: {status}, exit={code}, {elapsed}s", flush=True)
    if error:
        print(error, flush=True)
    if status != "passed" or name == "models":
        print(output[-1800:], flush=True)
    return {
        "name": name,
        "command": command,
        "status": status,
        "exit_code": code,
        "error": error,
        "seconds": elapsed,
        "sha256": digest,
        "tail": [line[:350] for line in output.splitlines()[-5:]],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Only audit saved study and model records offline (standard library)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        metavar="SECONDS",
        help="Time limit per command in seconds (default: 600)",
    )
    args = parser.parse_args(argv)
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    if not __debug__:
        parser.error("Disable Python optimization so that verification assertions run")

    stamp = datetime.now(timezone.utc)
    folder = ROOT / "build/graduation/qa" / stamp.strftime("%Y%m%dT%H%M%S-%fZ")
    temp = folder / "temp"
    temp.mkdir(parents=True)
    env = dict(
        os.environ,
        TEMP=str(temp),
        TMP=str(temp),
        TMPDIR=str(temp),
        PYTHONUTF8="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUNBUFFERED="1",
    )
    relative = folder.relative_to(ROOT).as_posix()
    print(f"Logs: {relative}", flush=True)
    plan = commands(relative, verify=args.verify)
    report = {
        "started_utc": stamp.isoformat(),
        "python": platform.python_version(),
        "platform": platform.system() + " " + platform.machine(),
        "logs": relative,
        "mode": "verify" if args.verify else "full",
        "scope": "A zero exit verifies saved evidence, not identical model inference.",
        "timeout_seconds": args.timeout,
        "planned": list(plan),
        "status": "running",
        "checks": [],
    }
    try:
        for name, command in plan.items():
            report["active"] = name
            checkpoint(folder, report)
            print(f"Running {name}: {command}", flush=True)
            report["checks"].append(run_check(name, command, folder, env, args.timeout))
    except KeyboardInterrupt:
        report["status"] = "interrupted"
        checkpoint(folder, report)
        return 130

    failed = [c["name"] for c in report["checks"] if c["status"] != "passed"]
    report.update(
        status="failed" if failed else "passed",
        active=None,
        finished_utc=datetime.now(timezone.utc).isoformat(),
    )
    checkpoint(folder, report)
    print(
        f"{len(plan) - len(failed)}/{len(plan)} passed. Report: {relative}/summary.json"
    )
    if failed:
        print("Failed checks:", ", ".join(failed))
    return int(bool(failed))


if __name__ == "__main__":
    sys.exit(main())
