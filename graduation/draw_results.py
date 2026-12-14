"""Render the 16 cm Chinese thesis figure with Matplotlib and a local CJK font.

Run ``python -B -m graduation.draw_results``. No model or network is required.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import font_manager, pyplot as plt
from matplotlib.colors import LinearSegmentedColormap

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "privacy_study"
OUTPUT = ROOT / "assets" / "privacy_results.png"
METHODS = {
    "Rules-last": "原规则只看末轮",
    "Rules-all": "原规则合并全文",
    "NoWindow": "新规则只看末轮",
    "Adaptive": "新规则检查多轮",
}
LEVELS = [f"S{i}" for i in range(5)]


def verified_data():
    """Cross-check both published tables against every held-out decision."""
    results = STUDY / "results"
    summary = json.loads((results / "summary.json").read_bytes())
    diagnosis = json.loads((results / "diagnosis.json").read_bytes())
    cases = [json.loads(row) for row in (STUDY / "data/scenarios.jsonl").read_bytes().splitlines()]
    held = {r["id"]: r for r in cases if r["split"] == "held"}
    counts = {name: [[0] * 5 for _ in LEVELS] for name in METHODS}
    seen = set()
    with (results / "zh.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            key = row["id"]
            if key not in held:
                continue
            if key in seen:
                raise ValueError(f"Duplicate evaluation case {key}")
            seen.add(key)
            actual = LEVELS.index(held[key]["level"])
            for name, cm in counts.items():
                predicted = LEVELS.index(row["decisions"][name][0])
                cm[actual][predicted] += 1
    families = len({x["family"] for x in held.values()})
    if seen != held.keys() or families != diagnosis["families"] or len(held) != 1125:
        raise ValueError("Unexpected held-out split or missing predictions")
    if json.loads((results / "manifest.json").read_bytes())["model"] is not None:
        raise ValueError("Figure caption requires the model-free study")
    scores = []
    for name, cm in counts.items():
        stats = summary["held"][name]
        scores_by_level = [2 * cm[i][i] / max(1, sum(cm[i]) + sum(column))
                           for i, column in enumerate(zip(*cm))]
        if (stats["n"] != len(seen) or stats["correct"] != sum(cm[i][i] for i in range(5))
                or stats["macro_f1"] != round(sum(scores_by_level) / 5, 6)
                or stats["f1_by_level"] != [round(x, 6) for x in scores_by_level]):
            raise ValueError(f"Published F1 or counts disagree with raw decisions for {name}")
        if name in diagnosis["cm"] and cm != diagnosis["cm"][name]:
            raise ValueError(f"Published confusion matrix disagrees with raw decisions for {name}")
        scores.append(stats["macro_f1"])
    return scores, diagnosis["cm"]["Adaptive"], len(held), families


def draw():
    scores, cm, n, families = verified_data()
    fonts = {item.name for item in font_manager.fontManager.ttflist}
    choices = ("Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "PingFang SC", "SimHei")
    family = next((name for name in choices if name in fonts), None)
    if not family:
        raise RuntimeError("Install a Chinese font, for example Noto Sans CJK SC, and retry.")
    ink, green, grey = "#142C2A", "#006650", "#48645E"
    with plt.rc_context({"font.family": family, "font.size": 8.5, "axes.labelcolor": ink,
                         "text.color": ink, "xtick.color": ink, "ytick.color": ink,
                         "axes.spines.top": False, "axes.spines.right": False,
                         "axes.spines.left": False, "axes.spines.bottom": False}):
        fig = plt.figure(figsize=(16 / 2.54, 8.35 / 2.54), dpi=360, facecolor="white")
        left = fig.add_axes([.165, .258, .319, .574])
        right = fig.add_axes([.640, .258, .300, .574])
        fig.text(.018, .918, "（a）四种规则的宏平均 F1", size=10, weight="bold")
        fig.text(.536, .918, "（b）新规则检查多轮的混淆矩阵", size=10, weight="bold")
        left.set_xlim(0, 1)
        left.set_xticks([0, .25, .5, .75, 1], ["0", "0.25", "0.50", "0.75", "1"])
        left.set_yticks(range(4), list(METHODS.values()))
        left.set_ylim(3.5, -.5)
        left.tick_params(length=0, pad=5)
        left.set_axisbelow(True)
        left.grid(axis="x", linewidth=.55, color="#D9E1DF")
        left.spines["left"].set_visible(True)
        left.spines["left"].set_color("#A9BDB8")
        left.barh(range(4), scores, height=.51, color=["#90AAA6", "#90AAA6", "#559487", green])
        for index, score in enumerate(scores):
            left.text(score + .024, index, f"{score:.3f}", va="center", size=8.5,
                      weight="bold" if index == 3 else "normal")
        left.set_xlabel("宏平均 F1", labelpad=5)
        cmap = LinearSegmentedColormap.from_list("teal", ["#F2F6F5", "#8AC7B8", "#005746"])
        top = max(max(row) for row in cm)
        right.imshow(cm, cmap=cmap, vmin=0, vmax=top, interpolation="nearest")
        right.set_xticks(range(5), LEVELS)
        right.set_yticks(range(5), LEVELS)
        right.set_xticks([i + .5 for i in range(4)], minor=True)
        right.set_yticks([i + .5 for i in range(4)], minor=True)
        right.grid(which="minor", color="white", linewidth=.9)
        right.tick_params(which="both", length=0, pad=5)
        right.set_xlabel("预测等级", labelpad=5)
        right.set_ylabel("预设等级", labelpad=6)
        for i, row in enumerate(cm):
            for j, count in enumerate(row):
                right.text(j, i, str(count), ha="center", va="center", size=9,
                           color="white" if count >= top * .75 else ink,
                           weight="bold" if i == j else "normal")
        fig.text(.5, .036, f"中文合成留出集共 {n:,} 条对话，覆盖 {families} 个场景族。"
                 "未调用大模型，矩阵内数字为对话条数。", ha="center", size=8, color=grey)
        fig.canvas.draw()
        for item in [*fig.texts, *left.texts, *right.texts, *left.get_yticklabels(),
                     *left.get_xticklabels(), right.yaxis.label, right.xaxis.label, left.xaxis.label]:
            bounds = item.get_window_extent()
            if not all(fig.bbox.contains(*pt) for pt in bounds.get_points()):
                raise ValueError(f"Figure clips label {item.get_text()}")
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(OUTPUT, dpi=360, facecolor="white")
        plt.close(fig)
    print(f"{OUTPUT.name} 16 cm, 360 dpi; held={n}, macro_f1={scores}, "
          f"Adaptive correct={sum(cm[i][i] for i in range(5))}")


if __name__ == "__main__":
    draw()
