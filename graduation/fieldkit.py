"""Package and analyse offline human evaluations. No person or label is simulated here."""

from __future__ import annotations

import argparse
import csv
import json
import secrets
from hashlib import sha256
from io import StringIO
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from privacy_study import corpus

from . import blind_trial
from .fieldkit_session import arm, require, validate

HERE = Path(__file__).resolve().parent

INSTRUCTIONS = """离线体验 · 自愿参与 · 8 个自然日
开始前请与组织者核实用途、保存期限及撤回方式。解压到个人电脑的独立空文件夹，
使用 Python 3.10 或更新版本，在这个文件夹的终端运行：
python -B -S trial.py --open
如未弹出页面，请复制终端显示的本地网址。每天均在同一台设备同一文件夹运行，
同一时间只运行一个窗口，结束后按 Ctrl+C 关闭。请勿更改系统时间、重装或多人共用。
研究仅比较本地记忆提示与不提示，不调用大模型。每天完成一件真实小事，不必刻意触发提示。
不要填写敏感信息。个人偏好仅在当前试用目录存储，不接入日常记忆库。
只交回网页下载的最终 field-*.json；不要发送这个目录或数据库。
可以随时退出。退出后若已交卷，请另把撤回回执发给组织者并要求确认。
关闭程序后可自行删除整个试用目录及下载文件。文件系统、浏览器或备份可能仍有副本。
"""

REVIEW = """自愿独立评审 · 隐私风险分级
开始前请向组织者确认用途、保存期限与退出方式。解压后用现代浏览器打开 review.html。
同意后加载同目录 blind.csv，按整段对话中最高的个人隐私风险标记，并用一句话说明原因。
请勿参考其他人、模型预测或项目答案，不在理由中透露个人信息，不使用在线表格服务。
中途可导出草稿稍后载入；仅在全部完成后提交下载的完整 CSV。请勿改动题目或编号。
可随时关闭页面停止；如已交回，请直接联系组织者撤回并确认不再使用。
"""


def save_json(path, obj):
    path.write_text(
        json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf8",
        newline="\n",
    )


def mapping(seed, role, rows):
    pairs = {sha256((seed + role + r["id"]).encode()).hexdigest()[:16]: r for r in rows}
    require(len(pairs) == len(rows), "分发编号冲突，请重新建立批次。")
    return dict(sorted(pairs.items()))


def review_packet(folder, role, key):
    source = (corpus.BASE / "review.html").read_text(encoding="utf8")
    start = '<div class="bar"><label class="open">'
    require(source.count(start) == 1, "评审界面已变更，请同步检查。")
    page = source.replace(
        start,
        """
        <label><input type="checkbox" id="agree">我已知晓用途与退出方式，自愿独立评审；
        不查看模型或他人答案，随时可关闭退出。</label>
        <fieldset id="form" style="padding:0;border:none;margin:16px 0;min-width:0" disabled>
        """
        + start,
    ).replace("<details>", "</fieldset><details>")
    page = (
        page.replace("data 目录", "本文件夹")
        .replace(
            "const choices=",
            "$('agree').onchange=e=>$('form').disabled=!e.target.checked;\nconst choices=",
        )
        .replace("'review.csv'", f"'field-review-{role}.csv'")
        .replace("'review-draft.csv'", f"'field-review-{role}-draft.csv'")
    )
    sheet = StringIO(newline="")
    writer = csv.writer(sheet, lineterminator="\n")
    writer.writerow(corpus.COLUMNS)
    writer.writerows([alias, *r["turns"], "", ""] for alias, r in key.items())
    with ZipFile(folder / f"review-{role}.zip", "x", ZIP_DEFLATED) as z:
        z.writestr("review.html", page)
        z.writestr("blind.csv", sheet.getvalue().encode("utf-8-sig"))
        z.writestr("README.txt", REVIEW)


def init(out):
    rows = blind_trial.selection()
    blind_trial.verify(blind_trial.REFERENCE)
    out.mkdir(parents=True, exist_ok=False)
    study, salt = secrets.token_hex(16), secrets.token_hex(32)
    for role in ("a", "b"):
        review_packet(out, role, mapping(salt, role, rows))
    files = {
        "trial.py": HERE / "fieldkit_session.py",
        "fieldkit.html": HERE / "fieldkit.html",
    }
    files.update(
        {f"cognivm/{p.name}": p for p in sorted((HERE.parent / "cognivm").glob("*.py"))}
    )
    with ZipFile(out / "participants.zip", "x", ZIP_DEFLATED) as z:
        digests = {}
        for name, file in files.items():
            data = file.read_bytes()
            z.writestr(name, data)
            digests[name] = sha256(data).hexdigest()
        z.write(HERE.parent / "LICENSE", "LICENSE")
        z.writestr("README.txt", INSTRUCTIONS)
        z.writestr("study.json", json.dumps({"study": study, "files": digests}))
    metadata = {
        "study": study,
        "salt": salt,
        "sheet": blind_trial.digest(blind_trial.SHEET),
        "predictions": blind_trial.digest(blind_trial.REFERENCE / "model.jsonl"),
        "packets": {
            p.name: sha256(p.read_bytes()).hexdigest()
            for p in sorted(out.glob("*.zip"))
        },
    }
    save_json(out / "field-private.json", metadata)
    (out / "FIELDKIT.md").write_bytes((HERE / "FIELDKIT.md").read_bytes())
    return {"review_count": len(rows), "status": "packaged_only", "study": study}


def control(kit):
    data = json.loads((kit / "field-private.json").read_bytes())
    for name in ("review-a.zip", "review-b.zip", "participants.zip"):
        require(
            sha256((kit / name).read_bytes()).hexdigest() == data["packets"][name],
            "分发包已被修改。请用原始批次目录。",
        )
    return data


def convert(path, output, key):
    """Accept the original CSV schema, remapping one role's pseudonyms privately."""
    require(path.stat().st_size < 1_000_000, "评审文件过大。")
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f, strict=True))
    require(
        rows
        and rows[0] == corpus.COLUMNS
        and len(rows) == len(key) + 1
        and all(len(r) == len(corpus.COLUMNS) for r in rows),
        "列数、行数或表头错误。",
    )
    expected = {alias: r["turns"] for alias, r in key.items()}
    require(
        {r[0] for r in rows[1:]} == set(expected),
        "评审角色、批次、仲裁版本或编号不符。",
    )
    labels = corpus.validate_labels(path, expected)
    mapped = {key[a]["id"]: grade for a, grade in labels.items()}
    with output.open("w", encoding="utf8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(corpus.COLUMNS)
        # The merge contract requires a non-empty rationale, not a copy in a permanent output.
        writer.writerows([key[a]["id"], *rest] for a, *rest in rows[1:])
    return mapped


def review(kit, out, first, second, judge=None, *, independent=False):
    require(independent, "组织者须先确认双方已同意且独立作答；仲裁员亦须独立。")
    data = control(kit)
    rows = blind_trial.selection()
    predictions = blind_trial.verify(blind_trial.REFERENCE)
    require(
        data["sheet"] == blind_trial.digest(blind_trial.SHEET)
        and data["predictions"]
        == blind_trial.digest(blind_trial.REFERENCE / "model.jsonl"),
        "预测或题目在分发后发生变动，须恢复冻结版本再评分。",
    )
    sources = {"a": first, "b": second}
    if judge:
        sources["judge"] = judge
    hashes = {k: blind_trial.digest(v) for k, v in sources.items()}
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        a, b = [
            convert(sources[role], folder / role, mapping(data["salt"], role, rows))
            for role in ("a", "b")
        ]
        disputed = [row for row in rows if a[row["id"]] != b[row["id"]]]
        key = mapping(data["salt"] + hashes["a"] + hashes["b"], "judge", disputed)
        result = {
            "study": data["study"],
            "responses_lf_sha256": hashes,
            "predictions_lf_sha256": data["predictions"],
            "pending": len(disputed),
        }
        if disputed and not judge:
            out.mkdir(parents=True, exist_ok=False)
            review_packet(out, "judge", key)
        else:
            if judge:
                require(disputed, "两份评审一致，不需要仲裁文件。")
                convert(judge, folder / "judge", key)
            labels = folder / "consensus.jsonl"
            agreement = corpus.merge(
                folder / "a", folder / "b", folder / "judge" if judge else None, labels
            )
            methods = blind_trial.score(predictions, corpus.load(labels))
            result.update(
                pending=0,
                agreement=agreement,
                methods=methods,
                consensus_lf_sha256=blind_trial.digest(labels),
            )
            out.mkdir(parents=True, exist_ok=False)
            for path in folder.glob("consensus.*"):
                (out / path.name).write_bytes(path.read_bytes())
        save_json(out / "report.json", result)
        return result


def report(kit, out, files):
    """Mean of within-person contrasts, not a pooled task success rate."""
    study = control(kit)["study"]
    require(files, "请提供答卷或撤回回执。")
    people, withdrawals = {}, set()
    for file in files:
        require(file.stat().st_size <= 16384, "请仅交回网页下载的 JSON。")
        doc = json.loads(file.read_bytes())
        validate(doc, study)
        p = doc["participant"]
        if doc["withdrawn"]:
            withdrawals.add(p)
        else:
            require(p not in people, "同一参与者有多份答卷，请只选最终一份。")
            people[p] = doc["days"]
    group = sorted(people.keys() - withdrawals)
    paired, unfinished = [], 0
    for p in group:
        parts = {"A": [], "B": []}
        for row in people[p]:
            if "completed" in row:
                parts[arm(study, p, row["day"])].append(row)
            else:
                unfinished += 1
        if min(map(len, parts.values())) >= 3:
            paired.append(parts)
    require(
        paired,
        f"无有效配对：{len(withdrawals)} 人撤回，{len(group)} 人不足每条件 3 天，{unfinished} 天缺反馈；不生成效果报告。",
    )
    result = {
        "study": study,
        "returned": len(group) + len(withdrawals),
        "withdrawn": len(withdrawals),
        "incomplete": len(group) - len(paired),
        "paired": len(paired),
        "unfinished_days": unfinished,
        "rated_days": {a: sum(len(x[a]) for x in paired) for a in "AB"},
        "metrics": {},
    }
    for metric in ("completed", "repeat", "irrelevant", "friction", "shown", "need"):
        measures = {
            a: [mean(row[metric] for row in x[a]) for x in paired] for a in "AB"
        }
        delta = [a - b for a, b in zip(measures["A"], measures["B"])]
        result["metrics"][metric] = {
            "A": mean(measures["A"]),
            "B": mean(measures["B"]),
            "A_minus_B": mean(delta),
            "positive": sum(d > 0 for d in delta),
            "negative": sum(d < 0 for d in delta),
            "tied": sum(d == 0 for d in delta),
        }
    out.mkdir(parents=True, exist_ok=False)
    save_json(out / "report.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("init", "review", "report"):
        sub = commands.add_parser(name)
        sub.add_argument("--out", type=Path, required=True, help="New output directory")
        if name != "init":
            sub.add_argument("--kit", type=Path, required=True)
        if name == "review":
            sub.add_argument("--first", type=Path, required=True)
            sub.add_argument("--second", type=Path, required=True)
            sub.add_argument("--judge", type=Path)
            sub.add_argument(
                "--confirm-independent", action="store_true", dest="independent"
            )
        if name == "report":
            sub.add_argument(
                "files",
                type=Path,
                nargs="+",
                help="Participant exports and withdrawal receipts",
            )
    args = vars(parser.parse_args())
    command = {"init": init, "review": review, "report": report}[args.pop("action")]
    try:
        print(json.dumps(command(**args), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
