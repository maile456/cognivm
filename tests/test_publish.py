import re

import pytest

from memeval.artifacts import ROOT
from memeval.publish import update, sync


def test_update():
    data = "test\n<!-- table:ABC -->\nold\n<!-- endtable -->\n"
    assert update(data, "Title\n## ABC\n\nnew\n") == data.replace("old", "new")
    with pytest.raises(ValueError):
        update("<!-- table:A -->\n", "")
    with pytest.raises(KeyError):
        update(data, "Title\n## Other\nnew\n")


def test_research_docs():
    for name in ("README.md", "README.zh-CN.md", "PAPER_OUTLINE.md",
                 "MEMORY_INNOVATION.md", "memeval/ARTIFACT.md", "memeval/REVIEW.md"):
        path = ROOT/name
        if name == "PAPER_OUTLINE.md" and not path.exists():
            continue
        if name.startswith(("README", "PAPER")):
            sync(path)
        prose = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
        for link in re.findall(r"\]\(([^)]+)\)", prose):
            if not link.startswith(("https://", "http://", "#")):
                target = path.parent/link.split("#",1)[0]
                assert target.exists(), (path, link)
