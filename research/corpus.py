"""Project compatibility observations, from public PyPI file metadata only."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.request import Request, urlopen


PROJECTS = ("black", "flake8", "mypy", "pip", "pytest", "ruff", "setuptools")
CUTOFF = "2026-01-01T00:00:00.000000Z"
ROOT = Path(__file__).with_name("inputs")
SNAPSHOT = ROOT / "pypi.jsonl"
DIGEST = ROOT / "pypi.sha256"


def extract(project, files):
    """Use canonical PROJECT-VERSION.tar.gz source archives, one row per release."""
    rows = []
    for f in files:
        name = f["filename"]
        rule = f.get("requires-python")
        if not name.startswith(project + "-") or not name.endswith(".tar.gz") or not rule:
            continue
        version = name[len(project) + 1:-len(".tar.gz")]
        if not version or "-" in version or not rule.strip():
            continue
        upload = datetime.fromisoformat(f["upload-time"].replace("Z", "+00:00"))
        if upload.tzinfo is None:
            raise ValueError(name)
        stamp = upload.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        if stamp < CUTOFF:
            rows.append((stamp, project, version, rule, f["hashes"]["sha256"]))
    return rows


def fetch():
    """Optional online audit. No package files are downloaded."""
    rows = []
    for project in PROJECTS:
        request = Request(f"https://pypi.org/simple/{project}/",
                          headers={"Accept": "application/vnd.pypi.simple.v1+json"})
        with urlopen(request, timeout=60) as response:
            data = json.load(response)
        rows.extend(extract(project, data["files"]))
    return sorted(rows)


def encode(rows):
    return "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows).encode()


def read_rows():
    data = SNAPSHOT.read_bytes().replace(b"\r\n", b"\n")
    if sha256(data).hexdigest() != DIGEST.read_text(encoding="ascii").strip():
        raise ValueError("PyPI snapshot digest mismatch")
    rows = [tuple(json.loads(line)) for line in data.splitlines()]
    if (rows != sorted(rows) or len({(p, v) for _, p, v, _, _ in rows}) != len(rows)
            or set(row[1] for row in rows) != set(PROJECTS)
            or any(t >= CUTOFF or not rule or len(d) != 64 for t, _, _, rule, d in rows)):
        raise ValueError("invalid PyPI snapshot")
    return rows


def events() -> list[tuple[str, str, str]]:
    return [(f"{p}@{v}", f"{p}.requires-python", rule) for _, p, v, rule, _ in read_rows()]


def main():
    args = sys.argv[1:]
    if args == ["--capture"]:
        data = encode(fetch())
        with SNAPSHOT.open("xb") as dest:
            dest.write(data)
        with DIGEST.open("x", encoding="ascii") as digest:
            print(sha256(data).hexdigest(), file=digest)
    elif args == ["--online"]:
        if encode(fetch()) != encode(read_rows()):
            raise ValueError("PyPI metadata drift, frozen snapshot left intact")
    elif args:
        raise SystemExit("usage: python -m research.corpus [--online|--capture]")
    rows = read_rows()
    changes, last = Counter(), {}
    for _, project, _, rule, _ in rows:
        changes[project] += int(project in last and last[project] != rule)
        last[project] = rule
    print(json.dumps(dict(events=len(rows), counts=Counter(r[1] for r in rows),
                          changes=changes, first=rows[0][0], last=rows[-1][0],
                          sha256=sha256(encode(rows)).hexdigest()), sort_keys=True))


if __name__ == "__main__":
    main()
