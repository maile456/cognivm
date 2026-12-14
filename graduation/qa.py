"""Run local acceptance from the repository. Logs go to a new build directory."""

from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    stamp = datetime.now(timezone.utc)
    folder = ROOT / "build/graduation/qa" / stamp.strftime("%Y%m%dT%H%M%S-%fZ")
    temp = folder / "temp"
    temp.mkdir(parents=True)
    env = dict(os.environ, TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp),
               PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    relative = folder.relative_to(ROOT).as_posix()
    print(f"Logs: {relative}", flush=True)
    commands = {
        "pytest": "python -B -m pytest -p no:cacheprovider -q",
        "go": "go -C gateway test -mod=readonly -count=1 ./...",
        "vet": "go -C gateway vet ./...",
        "race": "go -C gateway test -mod=readonly -race -count=1 ./...",
        "memory": "python -B -S reproduce.py --memory-verify",
        "legacy": "python -B -S reproduce.py --verify",
        "privacy": "python -B -S -m privacy_study.run --verify",
        "models": "python -B -S -m graduation.reproduce --verify",
        "blind": "python -B -S -m graduation.blind_trial --verify",
        "workflow": f"python -B -m graduation.workflow --run --out {relative}/workflow",
        "desk": "python -B -m graduation.check_browser",
        "shared": "python -B gateway/check_shared_view.py",
        "site": "python -B -m privacy_study.check_site",
        "media": "python -B -S -m graduation.check_media",
    }
    report = {
        "started_utc": stamp.isoformat(),
        "python": platform.python_version(),
        "platform": platform.system() + " " + platform.machine(),
        "logs": relative,
        "scope": "Local checks and offline model evidence. A zero exit does not imply identical inference.",
        "checks": [],
    }
    for name, command in commands.items():
        args = command.split()
        if args[0] == "python":
            args[0] = sys.executable
        start = time.monotonic()
        result = subprocess.run(args, env=env, cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT)
        elapsed = round(time.monotonic() - start, 3)
        (folder / f"{name}.log").write_bytes(result.stdout)
        output = result.stdout.decode("utf-8", errors="replace").replace(str(ROOT), ".")
        report["checks"].append({
            "name": name,
            "command": command,
            "exit_code": result.returncode,
            "seconds": elapsed,
            "sha256": sha256(result.stdout).hexdigest(),
            "tail": [line[:350] for line in output.splitlines()[-5:]],
        })
        (folder / "summary.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"{name}: exit={result.returncode}, {elapsed}s", flush=True)
        if result.returncode:
            print(output[-1800:], flush=True)
    return int(any(c["exit_code"] for c in report["checks"]))


if __name__ == "__main__":
    sys.exit(main())
