"""Check published evidence offline or regenerate it with a local llama.cpp server."""

from __future__ import annotations

import argparse
import http.client
import json
import math
import os
import platform
import shutil
import socket
import subprocess
import sys
import time
import zipfile
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from cognivm.adaptive import LocalModel

from . import fetch_model, model_trial, workflow

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = ROOT / "graduation" / "results"
CACHE = ROOT / fetch_model.BASE
ARCHIVE = "llama-b13171-bin-win-vulkan-x64.zip"
RELEASE = "https://github.com/ggml-org/llama.cpp/releases/download/b13171/" + ARCHIVE
SHA = "71436f810fce3195ce5f90603184cc14da31f5401c60d1624ef8c723ff74a0cd"
CORPUS_SHA = "65faa8d0ab43ee6dd8005ddde90dcaebab06e5e26597dba5b19346ef39fce5aa"


def check(ok, message):
    if not ok:
        raise ValueError(message)


def file_digest(path):
    h = sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_design(rows):
    """Check the full factorial design, including duplicate and missing cells."""
    expected = []
    for case in range(len(workflow.CASES)):
        for grant in (False, True):
            expected.append(("restart", case, grant))
            for ctx in ("private_solo", "public_screen", "proactive_push"):
                for method in ("full", "no_gate", "no_abstract"):
                    expected.append(("exposure", case, grant, ctx, method))
        for position in range(2):
            for method in ("full", "no_abstract"):
                expected.append(("choice", case, position, method))
    for shape in ("chain", "star"):
        for depth in range(1, 7):
            for method in ("single_table", "lineage"):
                expected.append(("erase", shape, depth, method))
    fields = {
        "choice": ("case", "position", "method"),
        "restart": ("case", "grant"),
        "erase": ("shape", "n", "method"),
        "exposure": ("case", "grant", "context", "method"),
    }
    cells = [(r["kind"], *(r[k] for k in fields[r["kind"]])) for r in rows]
    check(
        Counter(cells) == Counter(expected), "Unbalanced or duplicated workflow cells"
    )
    for r in rows:
        if r["kind"] == "choice":
            options = list(workflow.CASES[r["case"]][-2:])
            check(
                r["options"] == (options[::-1] if r["position"] else options),
                "Wrong option order",
            )
        if r["kind"] == "exposure":
            check(r["any"] == (r["raw"] or r["hint"]), "Inconsistent visible output")


def verify_trials(folder):
    model_trial.check(folder)
    trials = [
        json.loads(line)
        for line in (folder / "model.jsonl").read_text(encoding="utf8").splitlines()
    ]
    check(len(trials) == len({r["id"] for r in trials}), "Duplicated model scenario")
    for r in trials:
        for method in model_trial.METHODS:
            check(
                type(r[method]["model"]) is bool and math.isfinite(r[method]["ms"]),
                f"Invalid timing or routing flag for {r['id']} / {method}",
            )
        check(
            r["zero_shot"]["model"] and not r["rules"]["model"],
            "Invalid baseline routing",
        )
    return trials


def verify(folder):
    check(__debug__, "Run without -O or PYTHONOPTIMIZE to retain experiment assertions")
    normalized = model_trial.CORPUS.read_bytes().replace(b"\r\n", b"\n")
    check(
        sha256(normalized).hexdigest() == CORPUS_SHA, "Scenario corpus digest mismatch"
    )
    trials = verify_trials(folder)
    workflow.verify(folder)
    policy = workflow.load(folder)
    check_design(policy)
    manifest = folder / "reproduction.json"
    if manifest.exists():
        hashes = json.loads(manifest.read_text(encoding="utf8"))["outputs"]
        for name in ("model.json", "model.jsonl", "workflow.json", "workflow.jsonl"):
            check(
                file_digest(folder / name) == hashes[name],
                f"Record digest mismatch for {name}",
            )
    return trials, policy


def compare(ref, live):
    """Compare the same cases. Timings are always local measurements."""
    before, after = ref[0], live[0]
    changed = {
        m: [
            b["id"]
            for a, b in zip(before, after)
            if (a[m]["prediction"], a[m]["model"])
            != (b[m]["prediction"], b[m]["model"])
        ]
        for m in model_trial.METHODS
    }

    # Canonicalize key and row order so randomized iteration cannot create a false mismatch.
    def records(rows):
        return Counter(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows)

    delta = records(live[1]) - records(ref[1])
    return {
        "identical_except_timings": not any(changed.values()) and not delta,
        "changed_model_ids": changed,
        "changed_workflow_rows": list(map(json.loads, delta.elements())),
    }


def runner_zip():
    path = CACHE / ARCHIVE
    if not path.exists():
        with TemporaryDirectory(dir=CACHE) as tmp:
            part = Path(tmp) / ARCHIVE
            with urlopen(RELEASE, timeout=90) as response, part.open("xb") as output:
                shutil.copyfileobj(response, output)
            check(
                file_digest(part) == SHA, "Downloaded llama.cpp archive digest mismatch"
            )
            part.replace(path)
    check(file_digest(path) == SHA, "Cached llama.cpp archive digest mismatch")
    return path


def inspect_server(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        conn.request("GET", "/props")
        res = conn.getresponse()
        if res.status != 200:
            raise OSError(f"llama.cpp /props returned HTTP {res.status}")
        info = json.loads(res.read(1 << 20))
    finally:
        conn.close()
    check(info.get("model_alias") == "local", "Expected llama.cpp --alias local")
    check(
        info.get("build_info", "").split("-")[0] == "b13171",
        "Unexpected llama.cpp build",
    )
    check(
        Path(info["model_path"]).resolve() == (CACHE / fetch_model.MODEL).resolve(),
        "Server model path differs from the verified local model",
    )
    return {
        k: info.get(k)
        for k in ("build_info", "model_alias", "total_slots", "model_ftype")
    }


@contextmanager
def local_server(folder, existing, gpu_layers):
    if existing:
        yield existing, inspect_server(existing)
        return
    check(
        sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64"),
        "Managed llama.cpp requires Windows x64. Use --existing-server on other hosts.",
    )
    archive = runner_zip()
    with TemporaryDirectory(prefix="runner-", dir=folder) as tmp:
        # A new, verified tree avoids executing a modified DLL in an old extraction.
        with zipfile.ZipFile(archive) as z:
            check(
                all(Path(name).name == name for name in z.namelist()),
                "Unexpected archive path",
            )
            z.extractall(tmp)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        command = [
            str(Path(tmp) / "llama-server.exe"),
            "-m",
            str(CACHE / fetch_model.MODEL),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "-c",
            "4096",
            "-np",
            "1",
            "-ngl",
            str(gpu_layers),
            "--no-webui",
            "--alias",
            "local",
        ]
        with (folder / "server.log").open("xb") as log:
            proc = subprocess.Popen(
                command,
                cwd=tmp,
                stderr=subprocess.STDOUT,
                stdout=log,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            try:
                deadline = time.monotonic() + 180
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise RuntimeError(
                            f"llama.cpp exited {proc.returncode}. See {folder / 'server.log'}"
                        )
                    try:
                        info = inspect_server(port)
                        break
                    except (OSError, http.client.HTTPException):
                        time.sleep(0.5)
                else:
                    raise TimeoutError("llama.cpp startup timeout. Inspect server.log")
                yield port, info
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()


def run(folder, existing, gpu_layers, reference):
    check(
        folder != REFERENCE and REFERENCE not in folder.parents,
        "Choose a separate output directory outside graduation/results",
    )
    folder.mkdir(parents=True, exist_ok=False)
    print("Writing fresh measurements to", folder, flush=True)
    fetch_model.fetch()
    with local_server(folder, existing, gpu_layers) as (port, props):
        model = LocalModel(f"http://127.0.0.1:{port}/v1", timeout=120)
        model_trial.run(folder, model=model)
        workflow.run(folder, model)
    fresh = verify(folder)
    comparison = compare(reference, fresh)
    metadata = {
        "utc": datetime.now(timezone.utc).isoformat(),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "existing_server": bool(existing),
        "server": props,
        "runner_zip_sha256": None if existing else SHA,
        "gpu_layers_requested": None if existing else gpu_layers,
        "model_sha256": fetch_model.HASH,
        "scenarios_lf_sha256": CORPUS_SHA,
        "outputs": {p.name: file_digest(p) for p in folder.glob("*.json*")},
        **comparison,
    }
    (folder / "reproduction.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    return comparison


def report(comparison, strict):
    if comparison["identical_except_timings"]:
        print("Matched all reference predictions, routes and workflow rows.")
        return 0
    print(
        "DRIFT: counts of changed predictions or routing flags by method",
        {m: len(ids) for m, ids in comparison["changed_model_ids"].items()},
    )
    print("DRIFT: changed workflow rows", len(comparison["changed_workflow_rows"]))
    return 3 if strict else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--verify",
        action="store_true",
        help="Verify the committed raw records offline (default)",
    )
    modes.add_argument(
        "--run", action="store_true", help="Generate new model and workflow records"
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="Fresh directory for --run, existing records for --verify",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit 3 for changed predictions, routes or workflow rows",
    )
    parser.add_argument(
        "--existing-server",
        nargs="?",
        type=int,
        const=18089,
        metavar="PORT",
        help="Reuse the llama.cpp process on loopback. It will not be stopped.",
    )
    parser.add_argument(
        "--gpu-layers",
        type=int,
        default=99,
        help="Managed server offload layers, 0 for CPU",
    )
    args = parser.parse_args()
    if args.existing_server is not None and (
        not args.run or not 1 <= args.existing_server <= 65535
    ):
        parser.error("--existing-server requires --run and a port in [1, 65535]")
    if args.gpu_layers < 0:
        parser.error("--gpu-layers must be nonnegative")
    path = args.out.resolve() if args.out else None
    os.chdir(ROOT)
    reference = verify(REFERENCE)
    if not args.run:
        if path and path != REFERENCE:
            return report(compare(reference, verify(path)), args.strict)
        cold = verify_trials(REFERENCE / "cold")
        parallel = verify_trials(REFERENCE / "cold" / "parallel")
        check(
            compare((cold, []), (parallel, []))["identical_except_timings"],
            "Archived single-server and concurrent-server predictions differ",
        )
        print(
            "Offline evidence verified. The archived fresh processes agree on all predictions and routes."
        )
        print(
            "Comparing only the fresh-process classification results against the original server."
        )
        return report(compare((reference[0], []), (cold, [])), args.strict)
    folder = path or CACHE / "runs" / datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S-%fZ"
    )
    return report(
        run(folder, args.existing_server, args.gpu_layers, reference), args.strict
    )


if __name__ == "__main__":
    sys.exit(main())
