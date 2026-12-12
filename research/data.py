"""Read-only extraction from frozen Git objects and installed Go sources."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import random
import subprocess
import tempfile
import zipfile

from cognivm.evidence import Example, Query, Selection, indices

BASE = "a7d8eece24a48a80169a2b2b676dc7f7f7573b83"
TAG = "f84a84338664d8508a6a474a206962ea301b2c46"
SOURCE = "gateway/internal/cognivm"
EXTERNAL = ("bytes", "math", "path", "slices", "sort", "strings")
SEEDS = (451, 1729, 2026)
BUDGETS = (8192, 16384, 32768)


def read(*cmd):
    return subprocess.check_output(cmd).decode("utf-8").strip()


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def sdk_origin():
    if read("git", "rev-list", "-n1", "v1.5.0") != TAG:
        raise ValueError("unexpected v1.5.0 tag")
    # This SDK tree is identical to the tag. Verify actual imported source
    # files, including a CRLF checkout, before allowing the pager baseline.
    from cognivm import paging
    folder = Path(paging.__file__).parent
    files = read("git", "ls-tree", "-r", "--name-only", TAG, "cognivm").splitlines()
    for name in files:
        blob = subprocess.check_output(["git", "show", TAG + ":" + name])
        if (folder / Path(name).name).read_bytes().replace(b"\r\n", b"\n") != blob:
            raise ValueError("SDK source differs from tag: " + name)
    return {"tag": TAG, "tree": read("git", "rev-parse", TAG + ":cognivm"), "files": files}


def snapshots():
    revisions = read("git", "log", "--reverse", "--format=%H", BASE, "--", SOURCE).splitlines()
    if len(revisions) != 21 or revisions[-1][:7] != "f91d90f" or TAG not in revisions:
        raise ValueError("need full git history through " + BASE)
    goroot = Path(read("go", "env", "GOROOT")) / "src"
    with tempfile.TemporaryDirectory() as tmp:
        dirs = []
        changed = []
        for rev in revisions:
            directory = Path(tmp) / rev
            directory.mkdir()
            blob = subprocess.check_output(["git", "archive", "--format=zip", rev, SOURCE])
            with zipfile.ZipFile(io.BytesIO(blob)) as z:
                for name in z.namelist():
                    if Path(name).parent.as_posix() == SOURCE and name.endswith(".go"):
                        (directory / Path(name).name).write_bytes(z.read(name))
            if dirs:
                diff = read("git", "diff", "--name-only", "--no-renames",
                            dirs[-1].name, rev, "--", SOURCE)
                changed.append(sorted(Path(x).name for x in diff.splitlines() if x.endswith(".go")))
            dirs.append(directory)
        dirs.extend(goroot / p for p in EXTERNAL)
        rows = read("go", "-C", "research/extract", "run", ".", *dirs).splitlines()
        names = revisions + list(EXTERNAL)
        for i, (name, row) in enumerate(zip(names, rows, strict=True)):
            data = json.loads(row)
            for field in ("defs", "tests"):
                ids = [item["id"] for item in data[field]]
                if ids != sorted(set(ids)):
                    raise ValueError("duplicate or unsorted IDs")
            yield dict(source=name, raw_sha256=sha(row.encode()), external=name in EXTERNAL,
                       changes=changed[i] if i < len(changed) else None, **data)


def encode(item):
    return f"// {item['file']} :: {item['id']}\n{item['body']}\n\n"


def make_query(snapshot, goals, budget):
    positions = {g: 1 << i for i, g in enumerate(goals)}
    if len(positions) != len(goals):
        raise ValueError("duplicate target")
    defs = {d["id"]: d for d in snapshot["defs"]}
    items = [defs[g] for g in goals]
    examples = []
    for t in snapshot["tests"]:
        mask = sum(positions.get(g, 0) for g in set(t["calls"]))
        if mask:
            items.append(t)
            examples.append(Example(t["file"], len(encode(t).encode()), mask))
    fragments = tuple(map(encode, items))
    sizes = tuple(len(x.encode()) for x in fragments[:len(goals)])
    return Query(sizes, tuple(examples), budget), items, fragments


def tasks(snapshot):
    symbols = sorted({api for t in snapshot["tests"] for api in t["calls"]})
    for seed in SEEDS:
        order = symbols.copy()
        random.Random(seed).shuffle(order)
        # Disjoint blocks within seed, including the last short block.
        for block in range(0, len(order), 6):
            goals = sorted(order[block:block + 6])
            yield seed, block // 6, goals


def selected(q, s):
    return list(indices(s.definitions)) + [len(q.definitions) + i for i in indices(s.examples)]


def after_edit(q, s, items, changed):
    """Conservative file invalidation, no replay of any changed file."""
    bits = sum(1 << i for i in selected(q, s) if items[i]["file"] not in changed)
    n = len(q.definitions)
    return Selection(bits & ((1 << n) - 1), bits >> n)


if __name__ == "__main__":
    print(json.dumps(sdk_origin()))
    for snapshot in snapshots():
        queries = list(tasks(snapshot))
        print(snapshot["source"], snapshot["raw_sha256"], len(snapshot["defs"]),
              len(snapshot["tests"]), len(queries), snapshot["changes"])
