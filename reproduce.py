"""Re-run the historical CPU study or the correction-memory artifact."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys

from memeval.artifacts import PUBLISHED, ROOT, check_manifest, compare, manifest


def now():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def commands(dest):
    py = [sys.executable, "-X", "utf8", "-m"]
    yield [*py, "pytest", "-q"]
    yield ["go", "-C", "gateway", "test", "-count=1", "-v", "./..."]
    yield [*py, "memeval.data"]
    for module, file in (("dev", "dev-v0"), ("tune", "dev-grid"), ("run", "main"),
                         ("dense", "dense"), ("locomo", "locomo")):
        yield [*py, "memeval."+module, str(dest/(file+".jsonl"))]
    for module in ("locomo_dense", "certificates", "boundaries", "ceilings", "sensitivity",
                   "continuous", "stress", "answers", "windows"):
        yield [*py, "memeval."+module, str(dest)]


def run(dest):
    dest.mkdir(parents=True, exist_ok=False)
    print("Writing", dest, flush=True)
    with (dest/"commands.jsonl").open("x", encoding="utf-8", newline="\n") as log:
        for cmd in commands(dest):
            start = now()
            print(start, *cmd, flush=True)
            process = subprocess.run(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            out = process.stdout.decode("utf-8", "replace")
            print(json.dumps(dict(start=start, end=now(), command=cmd, status=process.returncode,
                                  output=out), ensure_ascii=True), file=log, flush=True)
            print(out[-600:], flush=True)
            process.check_returncode()
    (dest/"sha256.json").write_text(json.dumps(manifest(dest), sort_keys=True, indent=2)+"\n",
                                    encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--verify", action="store_true", help="verify published traces, offline")
    choice.add_argument("--output", type=Path, help="new empty destination to create")
    choice.add_argument("--audit", type=Path, help="verify an existing reproduction directory")
    choice.add_argument("--memory-verify", action="store_true",
                        help="verify the correction-memory artifact without changing files")
    choice.add_argument("--memory", action="store_true",
                        help="replay the correction-memory artifact under a fresh build directory")
    args = parser.parse_args()
    if args.memory_verify or args.memory:
        memory_commands = [
            [sys.executable, "-S", "-m", "memeval.public_study", "--verify"],
            [sys.executable, "-S", "-m", "practical.trials", "--verify"],
            [sys.executable, "-S", "-m", "practical.oracle"],
            [sys.executable, "-S", "-m", "examples.procedural_demo"],
        ]
        if args.memory:
            stamp = datetime.now().strftime("memory-%Y%m%d-%H%M%S-%f")
            root = (ROOT / "build" / stamp).resolve()
            root.mkdir(parents=True, exist_ok=False)
            memory_commands = [
                [sys.executable, "-m", "memeval.public_study",
                 "--output", str(root / "public-study")],
                [sys.executable, "-m", "practical.trials",
                 "--replay", str(root / "structured-replay")],
                [sys.executable, "-S", "-m", "practical.oracle"],
                [sys.executable, "-S", "-m", "examples.procedural_demo"],
            ]
            (root / "commands.jsonl").write_text(
                "".join(json.dumps({"command": cmd}, ensure_ascii=True) + "\n"
                        for cmd in memory_commands),
                encoding="utf-8",
            )
            print(f"Writing {root}", flush=True)
        for command in memory_commands:
            print("$", *command, flush=True)
            process = subprocess.run(command, cwd=ROOT, check=False)
            if process.returncode:
                raise SystemExit(process.returncode)
        print("Correction-memory artifact verified", flush=True)
        return
    check_manifest(PUBLISHED)
    if args.verify:
        dest = PUBLISHED
    elif args.audit:
        dest = args.audit.resolve()
    else:
        dest = (args.output or ROOT/"build"/datetime.now().strftime("ae-%Y%m%d-%H%M%S-%f")).resolve()
        run(dest)
    check_manifest(dest)
    from memeval.report import render
    tables = render(dest)
    file = dest/"TABLES.md"
    if args.verify or args.audit:
        if file.read_text(encoding="utf-8") != tables:
            raise ValueError("tables disagree with recorded traces")
    else:
        file.write_text(tables, encoding="utf-8", newline="\n")
    counts = compare(dest)
    print(json.dumps(counts, sort_keys=True))
    print("Verified", file, now())


if __name__ == "__main__":
    main()
