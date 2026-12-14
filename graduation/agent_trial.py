"""Replay a synthetic owner/reader trace against real JSON-RPC subprocesses."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
from threading import Timer

from cognivm.desk import Desk

ROOT = Path(__file__).resolve().parents[1]
PUBLISHED = ROOT / "graduation/results/agent"
MARKER = "APRICOT811"
SUGAR = "优先提供少糖或无糖选项。"
SALT = "优先提供清淡少盐选项。"
DRINK = "饮料怎么选"
DINNER = "晚饭怎么选"
VERSION = "2024-11-05"
DAY = 24 * 60 * 60 * 1000

# Independent oracle: expected text is specified here, never read from a card.
# (Process number, public query, requested domain, allowed suggestion.)
CASES = {
    "public_only": (1, DRINK, "food", None),
    "agent_granted": (1, DRINK, "food", SUGAR),
    "invoice": (1, "餐馆支持发票吗？", "food", None),
    "other_domain": (1, DRINK, "travel", None),
    "public_revoked": (1, DRINK, "food", SUGAR),
    "agent_revoked": (1, DRINK, "food", None),
    "agent_regranted": (1, DRINK, "food", SUGAR),
    "temporary": (1, DRINK, "food", None),
    "temporary_restart": (2, DRINK, "food", None),
    "before_expiry": (2, DRINK, "food", None),
    "after_expiry": (2, DRINK, "food", SUGAR),
    "after_correction": (2, DRINK, "food", None),
    "replacement_deleted": (2, DRINK, "food", None),
    "replacement_deleted_restart": (3, DRINK, "food", None),
    "salt_granted": (3, DINNER, "food", SALT),
    "after_delete": (3, DINNER, "food", None),
}


def answer(payload):
    """Deterministic client, deliberately not a language model or task judge."""
    if payload == {"suggestions": [SUGAR]}:
        return "选无糖。"
    if payload == {"suggestions": [SALT]}:
        return "选少盐。"
    return "不使用个人偏好。"


def require(ok, step):
    if not ok:
        raise ValueError(f"unexpected trial result: {step}")


@contextmanager
def client(db, number, rows):
    """One live reader per phase. Flush each request before the next owner action."""
    cmd = [sys.executable, "-B", "-X", "utf8", "-m", "cognivm.mcp_server",
           "--desk-reader", "--db", str(db)]
    with subprocess.Popen(
        cmd, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        text=True, encoding="utf-8",
    ) as proc:
        # Bound an entire session even if the subprocess stops answering.
        timer = Timer(30, proc.kill)
        timer.start()

        def rpc(step, method, params):
            req = {"jsonrpc": "2.0", "method": method, "params": params}
            notify = method.startswith("notifications/")
            if not notify:
                req["id"] = len(rows) + 1
            proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            proc.stdin.flush()
            row = {"session": number, "step": step, "request": req}
            rows.append(row)
            if not notify:
                line = proc.stdout.readline()
                if not line:
                    raise RuntimeError(f"reader exited or exceeded 30 seconds at {step}")
                row["response"] = json.loads(line)
            return row

        def ask(step):
            _, query, domain, _ = CASES[step]
            row = rpc(step, "tools/call", {
                "name": "memory_recall",
                "arguments": {"query": query, "domain_override": domain},
            })
            row["answer"] = answer(context(row))

        try:
            rpc("initialize", "initialize", {
                "protocolVersion": VERSION, "capabilities": {},
                "clientInfo": {"name": "cognivm-graduation-trial", "version": "1"},
            })
            rpc("initialized", "notifications/initialized", {})
            rpc("tools", "tools/list", {})
            yield ask
        finally:
            try:
                proc.stdin.close()
                proc.wait()
            finally:
                timer.cancel()
        require(proc.returncode == 0 and not proc.stdout.read(), f"exit {number}")
        rows[-1]["exit_code"] = proc.returncode


def context(row):
    result = row["response"]["result"]
    blocks = result["content"]
    require(set(result) <= {"content", "isError"} and not result.get("isError"), row["step"])
    require(len(blocks) == 1 and set(blocks[0]) == {"text", "type"}, row["step"])
    require(blocks[0]["type"] == "text", row["step"])
    return json.loads(blocks[0]["text"])


def save(desk, text, *, temporary=False):
    draft = desk.dispatch({"op": "inspect", "text": text, "domain": "food"})
    result = desk.dispatch({"op": "consent", "nonce": draft["nonce"],
                            "temporary": temporary, "domain": "food"})
    card = result["cards"][0]
    require(card["text"] == text, "owner save")
    return card


def exercise(db, rows):
    with closing(Desk(db)) as owner:
        source = save(owner, f"请保密，内部代号{MARKER}。饮料需要少糖。")
        require(source["level"] == "S3", "source grade")
        grant = {"id": source["id"], "preview": source["hint"]}
        owner.dispatch({"op": "grant", **grant})
        with client(db, 1, rows) as ask:
            ask("public_only")
            owner.dispatch({"op": "grant_agent", **grant})
            ask("agent_granted")
            ask("invoice")
            ask("other_domain")
            owner.dispatch({"op": "revoke", "id": source["id"]})
            ask("public_revoked")
            owner.dispatch({"op": "revoke_agent", "id": source["id"]})
            ask("agent_revoked")
            owner.dispatch({"op": "grant_agent", **grant})
            ask("agent_regranted")
            temp = save(owner, "这次饮料我要全糖", temporary=True)
            ask("temporary")
            rows[-1]["lease_ms"] = temp["expires"] - temp["created"]
    with closing(Desk(db)) as owner, client(db, 2, rows) as ask:
        ask("temporary_restart")
        # Exercise the same expiry operation as a scheduler, without altering
        # the OS clock, patching the MCP process, or waiting for a calendar day.
        owner.vm.purge_expired(temp["expires"] - 1)
        ask("before_expiry")
        owner.vm.purge_expired(temp["expires"])
        ask("after_expiry")
        change = save(owner, "以后饮料改成全糖")
        ask("after_correction")
        owner.dispatch({"op": "delete", "id": change["id"]})
        ask("replacement_deleted")
    with closing(Desk(db)) as owner, client(db, 3, rows) as ask:
        ask("replacement_deleted_restart")
        dinner = save(owner, f"请保密，内部代号{MARKER}。晚饭需要低盐。")
        owner.dispatch({"op": "grant_agent", "id": dinner["id"], "preview": dinner["hint"]})
        ask("salt_granted")
        owner.dispatch({"op": "delete", "id": dinner["id"]})
        ask("after_delete")


def check(rows):
    expected = []
    for number in (1, 2, 3):
        for step in ("initialize", "initialized", "tools"):
            expected.append((number, step))
        expected.extend((number, step) for step, case in CASES.items() if case[0] == number)
    require([(r["session"], r["step"]) for r in rows] == expected, "sequence")
    markers = 0
    calls = 0
    hints = 0
    for i, row in enumerate(rows, 1):
        req, step = row["request"], row["step"]
        require(req["jsonrpc"] == "2.0", step)
        if i == len(rows) or rows[i]["session"] != row["session"]:
            require(row["exit_code"] == 0, step)
        if step == "initialized":
            require(req["method"] == "notifications/initialized"
                    and "id" not in req and "response" not in row, step)
            continue
        resp = row["response"]
        require(set(resp) == {"jsonrpc", "id", "result"}, step)
        require(resp["jsonrpc"] == "2.0" and resp["id"] == req["id"] == i, step)
        markers += int(MARKER in json.dumps(resp))
        result = resp["result"]
        if step == "initialize":
            require(req["method"] == "initialize"
                    and req["params"]["protocolVersion"] == result["protocolVersion"] == VERSION
                    and "tools" in result["capabilities"], step)
        elif step == "tools":
            require(req["method"] == "tools/list"
                    and [tool["name"] for tool in result["tools"]] == ["memory_recall"], step)
        else:
            _, query, domain, hint = CASES[step]
            require(req["method"] == "tools/call" and req["params"] == {
                "name": "memory_recall",
                "arguments": {"query": query, "domain_override": domain},
            }, step)
            payload = context(row)
            require(payload == {"suggestions": [hint] if hint else []}, step)
            require(row["answer"] == answer(payload), step)
            if step == "temporary":
                require(abs(row["lease_ms"] - DAY) <= 1000, step)
            calls += 1
            hints += bool(payload["suggestions"])
    require(not markers, "raw marker")
    return {"sessions": 3, "calls": calls, "passed": calls, "hints": hints,
            "silent": calls - hints, "raw_markers": markers, "answerer": "fixed rule, no LLM"}


def summary(raw):
    record = check([json.loads(line) for line in raw.splitlines()])
    return {**record, "trace_sha256": sha256(raw.encode("utf-8")).hexdigest()}


def verify(folder):
    # Normalize line endings across Windows Git checkouts.
    record = summary((folder / "stdio.jsonl").read_text(encoding="utf-8"))
    require(record == json.loads((folder / "summary.json").read_text(encoding="utf-8")), "summary")
    return record


def run(folder):
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        exercise(Path(tmp) / "owner.db", rows)
    raw = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    record = summary(raw)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "stdio.jsonl").write_bytes(raw.encode("utf-8"))
    (folder / "summary.json").write_bytes((json.dumps(record, indent=2) + "\n").encode("utf-8"))
    return verify(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--run", action="store_true")
    mode.add_argument("--verify", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.run:
        report = run(args.out or ROOT / "build/refactor/agent")
    else:
        report = verify(args.out or PUBLISHED)
    print(json.dumps(report, indent=2))
