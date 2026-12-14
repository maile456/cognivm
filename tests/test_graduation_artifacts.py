"""Offline checks for the public thesis, defense deck and their evidence."""

import json
import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from graduation.check_media import REL, deck, text
from graduation.reproduce import compare, verify_trials

ROOT = Path(__file__).resolve().parents[1]
GRAD = ROOT / "graduation"
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def read(path):
    return path.read_text(encoding="utf-8-sig")


def test_thesis_sources_and_embedded_figures():
    md = read(GRAD / "THESIS.md")
    refs = dict(re.findall(r"^\[(\d+)\] .*?\]\((https://[^)]+)\)", md, re.MULTILINE))
    figures = re.findall(r"^!\[.*?\]\(([^)]+)\)", md, re.MULTILINE)
    assert refs and figures
    with ZipFile(GRAD / "thesis_draft.docx") as package:
        assert package.testzip() is None
        doc = ET.fromstring(package.read("word/document.xml"))
        paragraphs = [text(p) for p in doc.findall("{*}body/{*}p")]
        assert md.splitlines()[0].removeprefix("# ") in paragraphs
        for heading in ("摘要", "Abstract"):
            abstract = md.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
            assert all(p in paragraphs for p in abstract.strip().split("\n\n"))

        # Resolve each citation to the actual footnote hyperlink, excluding
        # Word's two separator records. A plain-text bibliography is insufficient.
        citations = {
            n.attrib[WORD + "id"] for n in doc.findall(".//{*}footnoteReference")
        }
        notes = ET.fromstring(package.read("word/footnotes.xml"))
        rels = ET.fromstring(package.read("word/_rels/footnotes.xml.rels"))
        urls = {r.attrib["Id"]: r.attrib["Target"] for r in rels}
        cited = {
            n.attrib[WORD + "id"]: urls[n.find(".//{*}hyperlink").attrib[REL + "id"]]
            for n in notes
            if int(n.attrib[WORD + "id"]) > 0
        }
        assert citations == refs.keys()
        assert cited == refs

        rels = ET.fromstring(package.read("word/_rels/document.xml.rels"))
        parts = {r.attrib["Id"]: r.attrib["Target"] for r in rels}
        embedded = [parts[b.attrib[REL + "embed"]] for b in doc.findall(".//{*}blip")]
        assert [package.read("word/" + name) for name in embedded] == [
            (GRAD / path).read_bytes() for path in figures
        ]


def test_thesis_tables_match_experimental_records():
    with ZipFile(GRAD / "thesis_draft.docx") as package:
        doc = ET.fromstring(package.read("word/document.xml"))
    # Preserve native, editable tables and compare every cell to the source.
    tables = doc.findall(".//{*}tbl")
    rows = [
        [text(c) for c in r.findall("{*}tc")]
        for t in tables
        for r in t.findall("{*}tr")
    ]
    lines = [
        line for line in read(GRAD / "THESIS.md").splitlines() if line.startswith("|")
    ]
    assert len(tables) == sum(line.startswith("| ---") for line in lines)
    assert rows == [
        [c.strip() for c in line.strip("|").split("|")]
        for line in lines
        if not line.startswith("| ---")
    ]

    study = json.loads(read(ROOT / "privacy_study/results/summary.json"))
    for key, label in {
        "Rules-last": "原规则只看末轮",
        "Rules-all": "原规则拼接全轮",
        "NoWindow": "增强规则只看末轮",
        "Adaptive": "增强规则与滑窗",
    }.items():
        m = study["held"][key]
        assert [
            label,
            str(m["correct"]),
            f"{m['macro_f1']:.6f}",
            f"{m['p50_ms']:.4f}",
            f"{m['p95_ms']:.4f}",
        ] in rows
    for key, label in {
        "Presidio": "Presidio 基础配置",
        "Presidio-CN": "Presidio 中文扩展",
        "Adaptive": "本文规则，S3 及以上触发",
    }.items():
        m = study["pii"]["all"][key]
        assert [
            label,
            *(f"{m[k]:,}" for k in ("tp", "fp", "fn")),
            f"{m['f1']:.6f}",
        ] in rows

    results = GRAD / "results"
    model = json.loads(read(results / "model.json"))["methods"]
    cold = json.loads(read(results / "cold/model.json"))["methods"]
    drift = compare((verify_trials(results), []), (verify_trials(results / "cold"), []))
    for key, label in {
        "zero_shot": "零样本 3B",
        "cascade": "规则与模型级联",
        "no_l0": "关闭选择性早筛",
        "last_turn": "级联只看末轮",
        "rules": "纯规则滑窗",
    }.items():
        m = model[key]
        assert [
            label,
            str(m["correct"]),
            f"{m['macro_f1']:.6f}",
            str(m["model_calls"]),
            str(m["s4_missed"]),
            f"{m['p50_ms']:.3f}",
        ] in rows
        changed = len(drift["changed_model_ids"][key])
        assert [
            label,
            str(m["correct"]),
            str(cold[key]["correct"]),
            str(changed),
        ] in rows
    workflow = json.loads(read(GRAD / "results/workflow.json"))
    for label, control, baseline, treatment, count, total in [
        (
            "受限场景检出原文标记",
            "关闭门控",
            "no_gate",
            "full",
            "raw_exposures",
            "restricted",
        ),
        (
            "已授权公屏返回建议",
            "关闭建议",
            "no_abstract",
            "full",
            "approved_hints",
            "eligible",
        ),
        (
            "两次选项排列的正确回答",
            "关闭建议",
            "no_abstract",
            "full",
            "qa_correct",
            "qa_n",
        ),
        ("登记节点均已清除", "单表删除", "single_table", "lineage", "clean", "n"),
        ("独立对照仍有效", "单表删除", "single_table", "lineage", "preserved", "n"),
    ]:
        a, b = workflow[baseline], workflow[treatment]
        assert [
            label,
            f"{control} {a[count]}/{a[total]}",
            f"{b[count]}/{b[total]}",
        ] in rows


def test_defense_deck_matches_speaker_notes():
    report = deck(ROOT / "presentation")
    assert report["matching_scripts"] == report["slides"]
    script = read(ROOT / "presentation/PRIVACY_NOTES.md")
    for source in re.findall(r"`([^`]+/[^`]+)`", script):
        assert (ROOT / source).is_file(), source


def test_graduation_links():
    docs = [ROOT / "README.md", ROOT / "README.zh-CN.md", *GRAD.glob("*.md")]
    for path in docs:
        prose = re.sub(r"```.*?```", "", read(path), flags=re.DOTALL)
        for target in re.findall(r"\]\(([^)]+)\)", prose):
            url = urlsplit(target)
            if not url.scheme and not url.netloc and url.path:
                local = (path.parent / unquote(url.path)).resolve()
                assert local.is_relative_to(ROOT) and local.exists(), (path, target)
