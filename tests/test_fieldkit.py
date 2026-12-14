"""Offline synthetic protocol tests. Never use these ratings as human evidence."""

import csv
import io
import json
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import date, timedelta
from zipfile import ZipFile

import pytest

from graduation import blind_trial, fieldkit
from graduation.fieldkit_session import Trial, arm, fingerprint


@pytest.fixture
def kit(tmp_path):
    path = tmp_path / "kit"
    fieldkit.init(path)
    return path


def packet(path, role):
    with ZipFile(path / f"review-{role}.zip") as z:
        assert set(z.namelist()) == {"blind.csv", "review.html", "README.txt"}
        assert 'id="agree"' in z.read("review.html").decode()
        return list(csv.reader(io.StringIO(z.read("blind.csv").decode("utf-8-sig"))))


def write_answer(path, role, grade="S1", diverge=False):
    header, *rows = packet(path, role)
    target = path.parent / f"field-review-{role}.csv"
    for i, row in enumerate(rows):
        assert row[-2:] == ["", ""]
        row[-2:] = ["S3" if diverge and i == 0 else grade, "合成自测，非真人"]
    with target.open("w", encoding="utf8", newline="") as f:
        csv.writer(f).writerows([header, *rows])
    return target


def test_separate_blinded_forms_and_limited_arbitration(kit, tmp_path):
    a, b = [packet(kit, r)[1:] for r in ("a", "b")]
    keys = {x["id"] for x in blind_trial.selection()}
    ka, kb = [{x[0] for x in rows} for rows in (a, b)]
    assert len(ka | kb | keys) == len(keys) * 3
    assert [x[1:4] for x in a] != [x[1:4] for x in b]
    first, second = write_answer(kit, "a"), write_answer(kit, "b", diverge=True)
    queue = tmp_path / "arbitrate"
    assert fieldkit.review(kit, queue, first, second, independent=True)["pending"] == 1
    assert not (queue / "consensus.jsonl").exists()
    _, dispute = packet(queue, "judge")
    assert dispute[1:4] == b[0][1:4] and dispute[0] not in ka | kb | keys
    judge = write_answer(queue, "judge", "S2")
    out = tmp_path / "scored"
    result = fieldkit.review(kit, out, first, second, judge, independent=True)
    assert result["agreement"]["disagreements"] == 1
    assert set(result["methods"]) == set(blind_trial.METHODS)
    assert "合成自测" not in (out / "report.json").read_text(encoding="utf8")
    assert (out / "consensus.jsonl").read_text().count("S2") == 1
    assert result == fieldkit.review(
        kit, tmp_path / "again", first, second, judge, independent=True
    )
    first.write_text(
        first.read_text(encoding="utf8").replace("自测", "变化"), encoding="utf8"
    )
    with pytest.raises(ValueError):
        fieldkit.review(kit, tmp_path / "stale", first, second, judge, independent=True)


def test_identity_files_incomplete_duplicate_text_and_no_disagreement(kit, tmp_path):
    a, b = write_answer(kit, "a"), write_answer(kit, "b")
    out = tmp_path / "results"
    with pytest.raises(ValueError):
        fieldkit.review(kit, out, a, b)
    with pytest.raises(ValueError):
        fieldkit.review(kit, out, a, a, independent=True)
    text = b.read_text(encoding="utf8").splitlines()
    for bad in (
        text[:-1],
        [*text, text[1]],
        [*text[:-1], text[-1] + ",x"],
        [*text[:-1], text[-1].replace(",", ",变", 1)],
    ):
        b.write_text("\n".join(bad), encoding="utf8")
        with pytest.raises(ValueError):
            fieldkit.review(kit, out, a, b, independent=True)
    b.write_text("\n".join(text), encoding="utf8")
    assert (
        fieldkit.review(kit, out, a, b, independent=True)["agreement"]["kappa"] is None
    )
    with pytest.raises(FileExistsError):
        fieldkit.init(kit)
    with pytest.raises(FileExistsError):
        fieldkit.review(kit, out, a, b, independent=True)


def unpack(kit, name="person"):
    path = kit.parent / name
    with ZipFile(kit / "participants.zip") as z:
        assert not any(n.endswith((".sqlite3", ".csv", ".jsonl")) for n in z.namelist())
        z.extractall(path)
    return path


def test_standalone_and_unrelated_database_never_upgraded(kit):
    path = unpack(kit)
    subprocess.run(
        [sys.executable, "-B", "-S", "trial.py", "--check"], cwd=path, check=True
    )
    db = path / "fieldwork.sqlite3"
    assert not db.exists()
    with closing(sqlite3.connect(db)) as unrelated:
        unrelated.execute("CREATE TABLE personal (x TEXT)")
    before = db.read_bytes()
    with pytest.raises(ValueError):
        Trial(path)
    assert before == db.read_bytes()
    (path / "fieldkit.html").write_text("edited")
    assert subprocess.run(
        [sys.executable, "-B", "-S", "trial.py", "--check"], cwd=path, check=False
    ).returncode


def send(t, op, **kwargs):
    return t.dispatch(dict(op=op, **kwargs))


def register(t):
    assert send(t, "state")["status"] == "invited"
    with pytest.raises(ValueError):
        send(t, "join", agree="yes")
    with pytest.raises(ValueError):
        send(t, "export")
    send(t, "join", agree=True)
    text = "我喜欢喝温水"
    preview = send(t, "prepare", text=text, domain="food")
    with pytest.raises(ValueError):
        send(t, "confirm", text=text + "改", domain="food", nonce=preview["nonce"])
    preview = send(t, "prepare", text=text, domain="food")
    send(t, "confirm", text=text, domain="food", nonce=preview["nonce"])


def ask(t, d, **kwargs):
    return send(t, "ask", day=d, text="今天喝温水合适吗？", domain="food", **kwargs)


def rate(t, d, **kwargs):
    return send(t, "rate", day=d, completed=True, repeat=False, **kwargs)


def test_real_store_crossover_restart_and_minimal_export(kit):
    path = unpack(kit)
    now = date(2030, 1, 15)
    with closing(Trial(path, today=lambda: now)) as t:
        assert not (path / "fieldwork.sqlite3").exists()
        register(t)
        with pytest.raises(ValueError):
            ask(t, 1)
        with pytest.raises(ValueError):
            ask(t, 8, need=True)
        ask(t, 1, need=True)
    with closing(Trial(path, today=lambda: now)) as t:
        assert send(t, "state")["phase"] == "pending"
        with pytest.raises(ValueError):
            ask(t, 1, need=False)
        with pytest.raises(ValueError):
            rate(t, 1, friction=6, irrelevant=False)
        for d in range(1, 9):
            if d != 1:
                now += timedelta(days=1)
                ask(t, d, need=d % 2 == 1)
            rate(t, d, friction=d % 5 + 1, irrelevant=False)
            with pytest.raises(ValueError):
                rate(t, d, friction=1, irrelevant=False)
        payload = send(t, "export")
        assert "温水" not in json.dumps(payload, ensure_ascii=False)
        assert "2030-" not in json.dumps(payload)
        p = payload["participant"]
        seq = "".join(arm(payload["study"], p, d) for d in range(1, 9))
        assert seq in ("ABBABAAB", "BAABABBA")
        assert [r["shown"] for r in payload["days"]] == [x == "A" for x in seq]
        now += timedelta(days=1)
        with pytest.raises(ValueError):
            ask(t, 9, need=False)
        with pytest.raises(ValueError):
            send(t, "withdraw")
        withdrawn = send(t, "withdraw", confirm=True)
        assert withdrawn["withdrawn"] and withdrawn["days"] == []
        assert withdrawn["participant"] == p
    with closing(Trial(path)) as t:
        assert send(t, "export") == withdrawn
        with pytest.raises(ValueError):
            send(t, "join", agree=True)


def submit(kit, name, n, withdraw=False):
    now = date(2030, 1, 15)
    with closing(Trial(unpack(kit, name), today=lambda: now)) as t:
        register(t)
        for day in range(1, n + 1):
            ask(t, day, need=True)
            if n > 1:
                rate(t, day, friction=2, irrelevant=False)
            now += timedelta(days=1)
        doc = kit.parent / f"{name}.json"
        doc.write_text(json.dumps(send(t, "export")))
        if withdraw:
            receipt = doc.with_suffix(".withdrawn.json")
            receipt.write_text(json.dumps(send(t, "withdraw", confirm=True)))
            return [receipt, doc]
        return [doc]


def test_paired_report_reject_bad_and_honor_withdrawal(kit, tmp_path):
    files = (
        submit(kit, "first", 8)
        + submit(kit, "second", 1)
        + submit(kit, "third", 8, True)
    )
    report = fieldkit.report(kit, tmp_path / "report", files)
    assert report == fieldkit.report(kit, tmp_path / "reversed", files[::-1])
    assert report["paired"] == report["withdrawn"] == report["incomplete"] == 1
    assert report["unfinished_days"] == 1
    assert report["metrics"]["completed"]["A_minus_B"] == 0
    assert report["metrics"]["shown"]["A_minus_B"] == 1
    first = json.loads(files[0].read_text())
    assert first["participant"] not in json.dumps(report)
    with pytest.raises(ValueError):
        fieldkit.report(kit, tmp_path / "double", [*files, files[0]])
    for key, value in [
        ("text", "do not collect"),
        ("day", 9),
        ("completed", 1),
        ("friction", 0),
    ]:
        bad = json.loads(files[0].read_text())
        bad["days"][0][key] = value
        with pytest.raises(ValueError):
            fieldkit.validate(bad, first["study"])
    other = "0" * 32
    with pytest.raises(ValueError):
        fieldkit.validate(first, other)


def test_interrupted_withdrawal_is_finished_before_next_session(kit, monkeypatch):
    path = unpack(kit)
    with closing(Trial(path)) as t:
        register(t)
        with pytest.raises(ValueError, match="已运行"), closing(Trial(path)):
            pass
        ask(t, 1, need=False)

        def interrupted(_):
            raise sqlite3.OperationalError("simulated interruption")

        monkeypatch.setattr(t.desk, "remove", interrupted)
        with pytest.raises(sqlite3.OperationalError):
            send(t, "withdraw", confirm=True)
        with pytest.raises(ValueError, match="重启"):
            send(t, "state")
    with closing(Trial(path)) as resumed:
        assert send(resumed, "state") == {"status": "withdrawn"}
        assert not send(resumed, "export")["days"]
    with closing(sqlite3.connect(path / "fieldwork.sqlite3")) as db:
        assert not db.execute("SELECT * FROM key_vault").fetchall()
        assert not db.execute("SELECT * FROM diary").fetchall()


def test_partial_and_invalid_returns_never_become_evidence(kit, tmp_path):
    files = submit(kit, "incomplete", 1)
    with pytest.raises(ValueError, match="无有效配对"):
        fieldkit.report(kit, tmp_path / "empty", files)
    assert not (tmp_path / "empty").exists()
    doc = json.loads(files[0].read_text())
    row = doc["days"][0]
    row["repeat"] = True
    doc.pop("checksum")
    doc["checksum"] = fingerprint(doc)
    files[0].write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="格式"):
        fieldkit.report(kit, tmp_path / "partial", files)
    del row["repeat"]
    with pytest.raises(ValueError, match="校验"):
        fieldkit.validate(doc, doc["study"])
    doc.pop("checksum")
    doc["days"] *= 2
    doc["checksum"] = fingerprint(doc)
    with pytest.raises(ValueError, match="日序"):
        fieldkit.validate(doc, doc["study"])
