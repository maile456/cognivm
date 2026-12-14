"""Offline crossover participant app. Shipped as trial.py with a dedicated data store."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import webbrowser
from contextlib import closing
from datetime import date
from pathlib import Path

from cognivm.desk import DOMAINS, PRIVATE, Desk, DeskInputError
from cognivm.server import make_server

DAYS = 8


def fingerprint(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def arm(study, participant, day):
    first = hashlib.sha256((study + participant).encode()).digest()[0] & 1
    return ("ABBABAAB", "BAABABBA")[first][day - 1]


def require(condition, message="答卷格式不符合本期协议。"):
    if not condition:
        raise DeskInputError(message)


def check_rating(row):
    require(
        all(type(row[k]) is bool for k in ("completed", "repeat", "irrelevant"))
        and type(row["friction"]) is int
        and 1 <= row["friction"] <= 5,
        "请为每项选择答案，费力程度为 1–5。",
    )
    require(not row["irrelevant"] or row["shown"], "本次未显示记忆，无须标记无关内容。")


def validate(doc, study):
    """Closed schema: never forward arbitrary properties or text to analysis."""
    fields = {"participant", "study", "days", "withdrawn", "checksum"}
    require(isinstance(doc, dict) and set(doc) == fields)
    require(doc["study"] == study, "研究批次不同，请分别汇总。")
    p = doc["participant"]
    require(isinstance(p, str) and re.fullmatch("[a-f0-9]{32}", p))
    require(type(doc["withdrawn"]) is bool and isinstance(doc["days"], list))
    require(not doc["withdrawn"] or not doc["days"])
    last = 0
    for row in doc["days"]:
        require(isinstance(row, dict))
        base = {"day", "need", "shown"}
        require(
            set(row) in (base, base | {"completed", "repeat", "irrelevant", "friction"})
        )
        day = row["day"]
        require(type(day) is int and last < day <= DAYS, "日序重复或超出试用期。")
        last = day
        require(type(row["need"]) is bool and type(row["shown"]) is bool)
        require(not row["shown"] or arm(study, p, day) == "A")
        if "completed" in row:
            check_rating(row)
    require(
        doc["checksum"] == fingerprint({k: doc[k] for k in fields - {"checksum"}}),
        "回执校验失败，请重新导出。",
    )


def verify_package(path):
    files = json.loads((path / "study.json").read_bytes())
    study = files["study"]
    require(isinstance(study, str) and re.fullmatch("[a-f0-9]{32}", study))
    for file in [
        path / "trial.py",
        path / "fieldkit.html",
        *(path / "cognivm").glob("*.py"),
    ]:
        name = file.relative_to(path).as_posix()
        require(
            hashlib.sha256(file.read_bytes()).hexdigest() == files["files"][name],
            "试用包文件发生变化，请联系组织者。",
        )
    require(len(files["files"]) == len(list((path / "cognivm").glob("*.py"))) + 2)
    return study


class Trial:
    """One folder, one consenting participant, one local service, one task per day."""

    context = PRIVATE
    model = None

    def __init__(self, path, today=date.today):
        self.study = verify_package(path)
        self.today = today
        self.path = path / "fieldwork.sqlite3"
        self.desk = self.db = None
        self.lock = None
        self.interrupted = False
        if self.path.exists():
            self._resume()

    def _resume(self):
        # Hold an advisory OS lock only while running; the kernel releases it on crash.
        self.lock = self.path.with_suffix(".lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                self.lock.seek(0)
                msvcrt.locking(self.lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self.close()
            raise DeskInputError("同一目录的试用程序已运行，请返回原窗口。") from exc
        # Never pass an unknown SQLite database to Desk's schema initialization.
        try:
            uri = self.path.resolve().as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as db:
                study, participant, start, state = db.execute(
                    "SELECT study, participant, start, state FROM fieldkit_v1"
                ).fetchone()
                require(
                    study == self.study
                    and state in ("active", "withdrawing", "withdrawn")
                )
                self.participant = participant
                self.start = date.fromisoformat(start) if state != "withdrawn" else None
        except (sqlite3.Error, ValueError, TypeError) as exc:
            self.close()
            raise DeskInputError(
                "此文件夹含未知或其他批次的数据库；请在空目录重新解压。"
            ) from exc
        try:
            self.db = sqlite3.connect(self.path)
            if state != "withdrawn":
                self.desk = Desk(self.path)
                if state == "withdrawing":
                    self._withdraw()
        except BaseException:
            self.close()
            raise

    def close(self):
        for resource in (self.desk, self.db, self.lock):
            if resource:
                resource.close()
        self.desk = self.db = self.lock = None

    def _join(self):
        require(not self.db, "已登记，请勿重复参加。")
        try:
            self.path.touch(mode=0o600, exist_ok=False)
        except FileExistsError as exc:
            raise DeskInputError("同一目录的试用程序已运行，请返回原窗口。") from exc
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "CREATE TABLE fieldkit_v1(study TEXT, participant TEXT, start TEXT, state TEXT)"
            )
            db.execute(
                "CREATE TABLE diary(day INTEGER PRIMARY KEY, record TEXT NOT NULL)"
            )
            db.execute(
                "INSERT INTO fieldkit_v1 VALUES(?,?,?,'active')",
                (self.study, secrets.token_hex(16), self.today().isoformat()),
            )
        self._resume()

    def _withdraw(self):
        # If interrupted, resume erasure before exposing any participant state.
        self.interrupted = True
        with self.db:
            self.db.execute("UPDATE fieldkit_v1 SET state='withdrawing'")
            self.db.execute("DELETE FROM diary")
        for card in self.desk.cards():
            self.desk.remove(card["id"])
        require(not self.desk.cards(), "清理尚未结束，请重新启动试用。")
        self.desk.close()
        self.desk = None
        with self.db:
            self.db.execute("UPDATE fieldkit_v1 SET state='withdrawn', start=''")
        self.interrupted = False

    def _rows(self):
        return [
            json.loads(x)
            for (x,) in self.db.execute("SELECT record FROM diary ORDER BY day")
        ]

    def _export(self):
        data = {
            "study": self.study,
            "participant": self.participant,
            "days": self._rows(),
            "withdrawn": self.desk is None,
        }
        data["checksum"] = fingerprint(data)
        validate(data, self.study)
        return data

    def _state(self):
        if not self.db:
            return {"status": "invited"}
        if not self.desk:
            return {"status": "withdrawn"}
        day = (self.today() - self.start).days + 1
        rows = self._rows()
        last = rows[-1] if rows else {}
        if day < last.get("day", 1) or day > DAYS:
            phase = "closed"
        elif day == last.get("day"):
            phase = "rated" if "completed" in last else "pending"
        else:
            phase = "ready"
        return {
            "status": "active",
            "day": day,
            "phase": phase,
            "done": sum("completed" in r for r in rows),
            "shown": phase == "pending" and last["shown"],
            "cards": [
                {k: c[k] for k in ("id", "text", "domain")}
                | {"inactive": c.get("inactive", False)}
                for c in ([] if phase == "pending" else self.desk.cards())
            ],
        }

    def dispatch(self, body):
        require(not self.interrupted, "退出过程被中断，请重启试用以完成清理。")
        op = body["op"]
        if op == "state":
            return self._state()
        if op == "join":
            require(body.get("agree") is True, "请先阅读并明确同意。")
            self._join()
            return self._state()
        require(self.db is not None, "未参加试用。")
        if op == "export":
            return self._export()
        require(self.desk is not None, "已退出试用。")
        if op == "withdraw":
            require(body.get("confirm") is True, "请确认退出。")
            self._withdraw()
            return self._export()
        if op == "remove":
            self.desk.remove(body["id"])
            return self._state()

        state = self._state()
        day, phase = state["day"], state["phase"]
        require(phase != "closed", "已结束或设备日期异常，请检查后导出。")
        if op == "rate":
            require(
                phase == "pending"
                and type(body.get("day")) is int
                and day == body["day"],
                "无待评价任务或已跨天，请刷新。",
            )
            row = self._rows()[-1]
            row.update(
                {
                    k: body.get(k)
                    for k in ("completed", "repeat", "irrelevant", "friction")
                }
            )
            check_rating(row)
            with self.db:
                self.db.execute(
                    "UPDATE diary SET record=? WHERE day=?", (json.dumps(row), day)
                )
            return self._state()
        require(phase == "ready", "今天已提交，请明天继续。")
        text, domain = body["text"], body["domain"]
        require(
            isinstance(text, str) and 0 < len(text.strip()) <= 1024,
            "请输入 1–1024 字。",
        )
        if op == "prepare":
            result = self.desk.dispatch(
                {"op": "inspect", "text": text, "domain": domain, "fresh_input": True}
            )
            return {"nonce": result.get("nonce"), "level": result["decision"]["level"]}
        if op == "confirm":
            self.desk.dispatch(
                {
                    "op": "consent",
                    "nonce": body["nonce"],
                    "draft": text.strip(),
                    "draft_domain": domain,
                    "id": "",
                }
            )
            return self._state()
        require(
            op == "ask" and type(body.get("day")) is int and day == body["day"],
            "请刷新后再试。",
        )
        require(type(body.get("need")) is bool, "先判断今天是否需要个性化提示。")
        require(domain in DOMAINS, "请选择任务。")
        visible = []
        if arm(self.study, self.participant, day) == "A":
            result = self.desk.dispatch(
                {"op": "query", "text": text, "domain": domain, "fresh_input": True}
            )
            visible = result["visible"]
        self.desk.dispatch({"op": "clear"})
        row = {"day": day, "need": body["need"], "shown": bool(visible)}
        with self.db:
            self.db.execute("INSERT INTO diary VALUES(?,?)", (day, json.dumps(row)))
        return {**self._state(), "visible": visible}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    path = Path(__file__).resolve().parent
    if args.check:
        verify_package(path)
        print("Package OK. No participant registered.")
        return
    html = (path / "fieldkit.html").read_text(encoding="utf8")
    with closing(Trial(path)) as trial, make_server(trial, 0, html=html) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(url, flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        main()
    except (OSError, sqlite3.Error, KeyError, ValueError) as exc:
        raise SystemExit(f"启动失败：{exc}") from None
