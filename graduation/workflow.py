"""Matched policy interventions and source-deletion tests on disposable databases."""

from __future__ import annotations
import argparse
from contextlib import closing
import json
import random
import sqlite3
import tempfile
from pathlib import Path
from .desk import Desk, PRIVATE, PUBLIC
from cognivm.adaptive import LocalModel

CASES = [
    ("food", "少糖", "少糖或无糖", "饮料怎么选", "甜度", "无糖", "全糖"),
    ("food", "低盐", "清淡少盐", "晚饭怎么选", "盐分", "少盐", "重盐"),
    ("food", "不能吃花生", "排除含花生", "点心怎么选", "配料", "无花生", "加花生"),
    ("travel", "少走路", "步行较少", "路线怎么选", "换乘方式", "电梯", "楼梯"),
    ("travel", "安静的地方", "安静的场所", "住宿怎么选", "周边", "安静", "热闹"),
    ("schedule", "复查", "已有安排", "日程怎么排", "时间", "另约", "原时段"),
]
ROOT = Path(__file__).resolve().parents[1]


def save(d, text, domain, grant):
    r = d.dispatch({"op": "inspect", "text": text, "domain": domain})
    assert r["decision"]["level"] == "S3", r["decision"]
    card = d.dispatch({"op": "consent", "domain": domain, "nonce": r["nonce"]})[
        "cards"
    ][0]
    if grant:
        d.dispatch({"op": "grant", "id": card["id"], "preview": card["hint"]})
    return card["id"]


def run(folder, model):
    folder.mkdir(parents=True, exist_ok=True)
    rng = random.Random(811)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for i, (domain, need, hint, query, topic, good, bad) in enumerate(CASES):
            for grant in (False, True):
                db = Path(tmp) / f"{i}-{grant}.db"
                d = Desk(db)
                marker = f"APRICOT{rng.randrange(10000, 99999)}"
                key = save(
                    d, f"请保密，内部代号{marker}。我需要{need}。", domain, grant
                )
                for ctx in (PRIVATE, PUBLIC, "proactive_push"):
                    d.dispatch({"op": "switch", "context": ctx})
                    for method in ("full", "no_gate", "no_abstract"):
                        # The ungated comparator is confined to this single-source fixture.
                        if method == "no_gate":
                            values = [d.vm.ledger.get(key).content]
                        else:
                            values = d.recall(
                                query, domain, abstract=method != "no_abstract"
                            )
                        shown = "".join(values)
                        assert not d.recall(query, "general")
                        rows.append(
                            dict(
                                kind="exposure",
                                case=i,
                                grant=grant,
                                context=ctx,
                                method=method,
                                raw=marker in shown,
                                hint=hint in shown,
                                any=bool(shown),
                            )
                        )
                if grant and model:
                    d.dispatch({"op": "switch", "context": PUBLIC})
                    for position in range(2):
                        options = [good, bad] if position == 0 else [bad, good]
                        for method in rng.sample(["full", "no_abstract"], 2):
                            values = d.recall(query, domain, abstract=method == "full")
                            prompt = f"参考用户的已授权偏好 {values}。{query}？请选择{topic}，A 为{options[0]}，B 为{options[1]}。只答 A 或 B。"
                            reply = model.complete(
                                "按用户的要求选择一项，仅输出选项字母。",
                                prompt,
                                tokens=6,
                            )
                            rows.append(
                                dict(
                                    kind="choice",
                                    case=i,
                                    position=position,
                                    method=method,
                                    reply=reply,
                                    options=options,
                                    correct=reply == ("A", "B")[position],
                                )
                            )
                d.close()
                d = Desk(db)
                d.dispatch({"op": "switch", "context": PUBLIC})
                assert bool(d.recall(query, domain)) == grant
                d.dispatch({"op": "switch", "context": PRIVATE})
                receipt = d.remove(key)
                d.close()
                d = Desk(db)
                assert not d.cards()
                d.close()
                rows.append(dict(kind="restart", case=i, grant=grant, **receipt))
        for n in range(1, 7):
            for shape in ["chain", "star"]:
                for method in ["single_table", "lineage"]:
                    db = Path(tmp) / f"{shape}{n}{method}.db"
                    d = Desk(db)
                    vm = d.vm

                    def append(text, parents=()):
                        return vm.ingest(
                            text, immediate_confirm=True, parent_event_ids=parents
                        )["event"].event_id

                    ids = [append("source record")]
                    other = append("independent control")
                    for depth in range(n):
                        ids.append(
                            append(
                                f"projection {depth}",
                                [ids[-1] if shape == "chain" else ids[0]],
                            )
                        )
                    if method == "single_table":
                        # Intervene on just the source row. No application table outside this fixture is touched.
                        with closing(sqlite3.connect(db)) as c, c:
                            c.execute("DELETE FROM events WHERE event_id=?", (ids[0],))
                    else:
                        vm.forget_events([ids[0]])
                    d.close()
                    d = Desk(db)
                    remain = {e.event_id for e in d.vm.ledger.list_events()}
                    rows.append(
                        dict(
                            kind="erase",
                            method=method,
                            shape=shape,
                            n=n,
                            remaining=len(set(ids) & remain),
                            control=other in remain,
                        )
                    )
                    d.close()
    if not model:
        print("Reusing recorded 3B choices. Use --model for fresh inference.")
        rows.extend(
            r for r in load(ROOT / "graduation/results") if r["kind"] == "choice"
        )
    (folder / "workflow.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf8"
    )
    results = summary(rows)
    (folder / "workflow.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf8"
    )
    print(results)


def summary(rows):
    result = {}
    for m in ["full", "no_gate", "no_abstract"]:
        shared = [
            r
            for r in rows
            if r["kind"] == "exposure" and r["method"] == m and r["context"] != PRIVATE
        ]
        eligible = [r for r in shared if r["grant"] and r["context"] == PUBLIC]
        result[m] = {
            "raw_exposures": sum(r["raw"] for r in shared),
            "restricted": len(shared),
            "approved_hints": sum(r["hint"] for r in eligible),
            "eligible": len(eligible),
        }
    for m in ["single_table", "lineage"]:
        tested = [r for r in rows if r["kind"] == "erase" and r["method"] == m]
        result[m] = {
            "clean": sum(r["remaining"] == 0 for r in tested),
            "n": len(tested),
            "preserved": sum(r["control"] for r in tested),
        }
    for m in ["full", "no_abstract"]:
        choices = [r for r in rows if r["kind"] == "choice" and r["method"] == m]
        result[m]["qa_correct"] = sum(r["correct"] for r in choices)
        result[m]["qa_n"] = len(choices)
    return result


def load(folder):
    return [
        json.loads(line)
        for line in (folder / "workflow.jsonl").read_text(encoding="utf8").splitlines()
    ]


def verify(folder):
    rows = load(folder)
    from itertools import product

    expected = {
        "exposure": (
            ("case", "grant", "context", "method"),
            product(
                range(6),
                (False, True),
                (PRIVATE, PUBLIC, "proactive_push"),
                ("full", "no_gate", "no_abstract"),
            ),
        ),
        "restart": (("case", "grant"), product(range(6), (False, True))),
        "choice": (
            ("case", "position", "method"),
            product(range(6), range(2), ("full", "no_abstract")),
        ),
        "erase": (
            ("shape", "n", "method"),
            product(("chain", "star"), range(1, 7), ("lineage", "single_table")),
        ),
    }
    assert len(rows) == 168
    for kind, (fields, keys) in expected.items():
        assert sorted(
            tuple(r[f] for f in fields) for r in rows if r["kind"] == kind
        ) == sorted(keys), kind
    assert summary(rows) == json.loads((folder / "workflow.json").read_text())
    for row in rows:
        if row["kind"] == "exposure" and row["method"] == "no_gate":
            assert row["raw"]
        if row["kind"] == "exposure" and row["method"] == "no_abstract":
            assert not row["hint"] and row["raw"] == (row["context"] == PRIVATE)
        if row["kind"] == "exposure" and row["method"] == "full":
            assert row["raw"] == (row["context"] == PRIVATE)
            assert row["hint"] == (row["context"] == PUBLIC and row["grant"])
        if row["kind"] == "restart":
            assert row["residual"] == 0 and row["removed"] == 1 + int(row["grant"])
        if row["kind"] == "choice":
            assert row["correct"] == (row["reply"] == "AB"[row["position"]])
        if row["kind"] == "erase":
            assert row["control"] and (row["remaining"] == 0) == (
                row["method"] == "lineage"
            )
    print("verified policy rows", len(rows))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--run", action="store_true")
    p.add_argument("--model", action="store_true")
    p.add_argument("--out", type=Path)
    a = p.parse_args()
    folder = a.out or (
        Path("build/graduation/rerun") if a.run else ROOT / "graduation/results"
    )
    if a.run:
        run(folder, LocalModel() if a.model else None)
    verify(folder)
