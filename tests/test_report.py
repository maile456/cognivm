import pytest

from memeval.artifacts import PUBLISHED
from memeval.report import render, table
from reproduce import commands, run


def test_archived_report_and_commands(tmp_path):
    assert render(PUBLISHED) == (PUBLISHED/"TABLES.md").read_text(encoding="utf-8")
    assert list(commands(tmp_path))[-1][-2:] == ["memeval.windows", str(tmp_path)]
    with pytest.raises(FileExistsError):
        run(tmp_path)


def test_misaligned_table():
    with pytest.raises(ValueError):
        table(["id"], [["extra","column"]])
