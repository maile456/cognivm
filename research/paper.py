"""Synchronize paper tables with the independently replayed frozen trace."""
from pathlib import Path
import sys
from .report import tabulate, validate


def verify_tables(meta, rows, *, write=False):
    tables = tabulate(meta, rows).split("## Sensitivity")[0].strip()
    tables = tables.replace("# Measured results", "### Measured results").replace("## Cost across", "### Cost across")
    path = Path("PAPER_OUTLINE.md")
    original = path.read_text(encoding="utf-8")
    a, b = "<!-- BEGIN MEASURED TABLES -->", "<!-- END MEASURED TABLES -->"
    before, tail = original.split(a)
    _, after = tail.split(b)
    updated = before + a + "\n" + tables + "\n" + b + after
    if write:
        path.write_text(updated, encoding="utf-8")
    elif original != updated:
        raise ValueError("paper table drift")
    for readme in ("README.md", "README.zh-CN.md"):
        lines = Path(readme).read_text(encoding="utf-8").replace("**", "").splitlines()
        for line in tables.split("### Cost")[0].splitlines():
            if line.startswith("| ") and not line.startswith("| Selector"):
                cells = line.split("|")[1:6]
                if "|" + "|".join(cells) + "|" not in lines:
                    raise ValueError((readme, cells))
    print("Matched paper and both README tables to", len(rows), "queries")


if __name__ == "__main__":
    verify_tables(*validate(Path("research/results")), write="--write" in sys.argv)
