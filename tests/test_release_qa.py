"""Test the release runner in a checkout-shaped scratch directory, never recursively."""

import json
from hashlib import sha256
from pathlib import Path

import pytest

from graduation import qa


@pytest.fixture
def checkout(tmp_path, monkeypatch):
    root = tmp_path / "含 空格"
    root.mkdir()
    monkeypatch.setattr(qa, "ROOT", root)
    return root


def summary(checkout):
    (path,) = checkout.glob("build/graduation/qa/*/summary.json")
    return json.loads(path.read_bytes())


def test_verify_plan_uses_only_offline_readers():
    offline = qa.commands("fresh", verify=True)
    assert set(offline) == {"memory", "legacy", "privacy", "models", "blind"}
    for command in offline.values():
        assert command.startswith("python -B -S ")
        assert command.split()[-1] in {"--verify", "--memory-verify"}
        assert "--out" not in command and "--run" not in command
    full = qa.commands("fresh", verify=False)
    assert offline.items() <= full.items()
    assert full["workflow"].endswith("--run --out fresh/workflow")


def test_repeated_runs_keep_reports_separate_from_reviewed_evidence(
    checkout, monkeypatch
):
    reviewed = checkout / "graduation/results/final_qa.json"
    reviewed.parent.mkdir(parents=True)
    reviewed.write_bytes(b'{"reviewed": true}')
    monkeypatch.setattr(qa, "commands", lambda folder, verify: {"probe": "python -V"})
    for _ in range(2):
        assert qa.main(["--verify"]) == 0
    summaries = list(checkout.glob("build/graduation/qa/*/summary.json"))
    assert len(summaries) == 2
    for path in summaries:
        report = json.loads(path.read_bytes())
        assert report["status"] == "passed" and report["mode"] == "verify"
        assert path.parent == checkout / report["logs"]
        assert (path.parent / "probe.log").read_bytes().startswith(b"Python ")
    assert reviewed.read_bytes() == b'{"reviewed": true}'


def test_failures_do_not_suppress_later_checks(checkout, monkeypatch):
    (checkout / "fail.py").write_text("print('before exit'); raise SystemExit(17)")
    (checkout / "ok.py").write_text(
        "import sys; sys.stdout.buffer.write(b'x'*10000+b'\\xff')"
    )
    plan = {
        "absent": "missing-cognivm-fixture-binary",
        "fail": "python -S fail.py",
        "last": "python -S ok.py",
    }
    monkeypatch.setattr(qa, "commands", lambda folder, verify: plan)
    assert qa.main([]) == 1
    report = summary(checkout)
    assert report["status"] == "failed" and report["active"] is None
    assert report["planned"] == list(plan)
    absent, failed, last = report["checks"]
    assert absent["status"] == "launch_error" and absent["exit_code"] is None
    assert plan["absent"] in absent["error"]
    assert failed["exit_code"] == 17 and failed["tail"] == ["before exit"]
    assert last["status"] == "passed" and last["exit_code"] == 0
    assert len(last["tail"][0]) <= 350
    for row in report["checks"]:
        log = checkout / report["logs"] / (row["name"] + ".log")
        assert sha256(log.read_bytes()).hexdigest() == row["sha256"]
    assert log.read_bytes() == b"x" * 10000 + b"\xff"


def test_deadline_reports_partial_log(checkout, monkeypatch):
    (checkout / "hang.py").write_text(
        "import time; print('started', flush=True); time.sleep(60)"
    )
    monkeypatch.setattr(
        qa, "commands", lambda folder, verify: {"hang": "python -S hang.py"}
    )
    assert qa.main(["--timeout", "2"]) == 1
    report = summary(checkout)
    (hang,) = report["checks"]
    assert report["timeout_seconds"] == 2
    assert hang["status"] == "timeout" and hang["exit_code"] is None
    assert "2s" in hang["error"] and hang["tail"] == ["started"]


def test_interruption_preserves_completed_checks(checkout, monkeypatch):
    plan = {"ok": "python -V", "stopped": "python -V", "pending": "python -V"}
    monkeypatch.setattr(qa, "commands", lambda folder, verify: plan)
    run = qa.run_check

    def interrupt(name, *args):
        if name == "stopped":
            assert summary(checkout)["active"] == name
            raise KeyboardInterrupt
        return run(name, *args)

    monkeypatch.setattr(qa, "run_check", interrupt)
    assert qa.main(["--verify"]) == 130
    report = summary(checkout)
    assert report["status"] == "interrupted" and report["active"] == "stopped"
    assert [row["name"] for row in report["checks"]] == ["ok"]


def test_checkpoints_preserve_last_good_file_on_replace_failure(checkout, monkeypatch):
    qa.checkpoint(checkout, {"progress": 1})

    def fail_replace(self, target):
        raise PermissionError(target)

    monkeypatch.setattr(Path, "replace", fail_replace)
    with pytest.raises(PermissionError):
        qa.checkpoint(checkout, {"progress": 2})
    assert json.loads((checkout / "summary.json").read_bytes()) == {"progress": 1}


def test_nonpositive_timeout_rejected_before_creating_logs(checkout):
    with pytest.raises(SystemExit) as exc:
        qa.main(["--timeout", "0"])
    assert exc.value.code == 2
    assert not (checkout / "build").exists()
