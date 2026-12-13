"""Keep selected manuscript tables verbatim in sync with the frozen results."""
import re
import sys

from .artifacts import ROOT, PUBLISHED

PATTERN = re.compile(r"<!-- table:([^>]+) -->\n.*?<!-- endtable -->", re.DOTALL)


def update(content, report):
    tables = {}
    for section in report.split("\n## ")[1:]:
        name, body = section.strip().split("\n", 1)
        tables[name] = body.strip()
    def insert(match):
        name = match.group(1)
        return f"<!-- table:{name} -->\n{tables[name]}\n<!-- endtable -->"
    changed, count = PATTERN.subn(insert, content)
    if not count or count != content.count("<!-- table:") or count != content.count("<!-- endtable -->"):
        raise ValueError("missing or unmatched table markers")
    return changed


def sync(path, write=False):
    report = (PUBLISHED/"TABLES.md").read_text(encoding="utf-8")
    original = path.read_text(encoding="utf-8")
    changed = update(original, report)
    if changed == original:
        return
    if not write:
        raise ValueError(f"stale generated table in {path}")
    path.write_text(changed, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    for file in ("README.md", "README.zh-CN.md", "PAPER_OUTLINE.md"):
        if (ROOT/file).exists():
            sync(ROOT/file, "--write" in sys.argv)
            print("Checked", file)
