"""Build a sparse, evidence-first CogniVM defense deck."""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "presentation"
CHARTS = OUT / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)
NAVY = RGBColor(14, 25, 42)
INK = RGBColor(25, 36, 52)
MUTED = RGBColor(92, 106, 123)
TEAL = RGBColor(18, 145, 139)
TEAL_LIGHT = RGBColor(222, 242, 239)
ORANGE = RGBColor(224, 126, 51)
ORANGE_LIGHT = RGBColor(251, 235, 220)
BLUE = RGBColor(48, 111, 180)
BLUE_LIGHT = RGBColor(227, 237, 249)
CREAM = RGBColor(248, 247, 243)
WHITE = RGBColor(255, 255, 255)
LINE = RGBColor(222, 228, 233)
W, H = 13.333333, 7.5
BLANK = Presentation().slide_layouts[6]


def make_chart(path, labels, series, ymax, ylabel="Count"):
    fig, ax = plt.subplots(figsize=(8.4, 3.5), dpi=180)
    fig.patch.set_facecolor("#f8f7f3")
    ax.set_facecolor("#f8f7f3")
    colors = ["#306fb4", "#e07e33", "#12918b", "#5b6f95", "#0e192a"]
    if len(series) == 1:
        bars = ax.bar(labels, series[0], color=colors[:len(labels)])
        for bar, value in zip(bars, series[0]):
            ax.text(bar.get_x() + bar.get_width() / 2, value + ymax * .02,
                    str(value), ha="center", color="#0e192a", weight="bold")
    else:
        x = list(range(len(labels)))
        width = .36
        for i, values in enumerate(series):
            off = (i - .5) * width
            ax.bar([n + off for n in x], values, width=width,
                   color=["#12918b", "#e07e33"][i],
                   label=["Exact / 48", "Contaminated / 48"][i])
        ax.set_xticks(x, labels)
        ax.legend(frameon=False, ncol=2, loc="upper left", fontsize=8)
    ax.set_ylim(0, ymax)
    ax.set_ylabel(ylabel, color="#5c6a7b")
    ax.grid(axis="y", color="#dfe4e8", linewidth=.8)
    ax.set_axisbelow(True)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.tick_params(colors="#5c6a7b", labelsize=9)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


PUBLIC = make_chart(CHARTS / "public_all5.png",
                    ["BM25", "Summary", "StemBM25", "LatestCue", "Register"],
                    [[311, 219, 319, 319, 319]], 379, "All@5 / 379")
WORKFLOW = make_chart(CHARTS / "workflow_exact_contam.png",
                      ["Full", "Naive", "Summary", "LastWrite", "Register"],
                      [[8, 16, 33, 35, 39], [40, 29, 12, 10, 3]], 48)

prs = Presentation()
prs.slide_width = Inches(W)
prs.slide_height = Inches(H)
blank = prs.slide_layouts[6]


def rect(slide, x, y, w, h, fill, line=None, rounded=False):
    sh = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE,
                                Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid()
    sh.fill.fore_color.rgb = fill
    if line:
        sh.line.color.rgb = line
        sh.line.width = Pt(1)
    else:
        sh.line.fill.background()
    return sh


def txt(slide, value, x, y, w, h, size=18, color=INK, bold=False,
        font="Aptos", align=PP_ALIGN.LEFT):
    sh = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = sh.text_frame
    tf.clear()
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.TOP
    p = tf.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = value
    run.font.name = font
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return sh


def background(slide, dark=False):
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = NAVY if dark else CREAM
    rect(slide, 0, 0, W, .08, ORANGE if dark else TEAL)


def heading(slide, section, title, claim, number, dark=False):
    txt(slide, section.upper(), .72, .42, 4, .2, 10, ORANGE if dark else TEAL, True)
    txt(slide, title, .72, .78, 12, .55, 27, WHITE if dark else NAVY, True)
    txt(slide, claim, .74, 1.48, 11.7, .32, 13,
        RGBColor(198, 211, 225) if dark else MUTED)
    txt(slide, f"COGNIVM  /  {number:02d}", .72, 7.08, 2.5, .18, 8, MUTED)


def note(slide, value):
    slide.notes_slide.notes_text_frame.text = value


def card(slide, title, body, x, y, w, h, accent, fill=WHITE, size=14):
    rect(slide, x, y, w, h, fill, LINE if fill == WHITE else fill, True)
    rect(slide, x, y, .07, h, accent)
    txt(slide, title, x + .25, y + .22, w - .4, .28, 14,
        NAVY if fill == WHITE else WHITE, True)
    txt(slide, body, x + .25, y + .68, w - .4, h - .82, size,
        INK if fill == WHITE else RGBColor(220, 230, 239))


def metric(slide, value, label, x, y, accent):
    rect(slide, x, y, 3.55, 1.55, WHITE, LINE, True)
    rect(slide, x, y, .07, 1.55, accent)
    txt(slide, value, x + .28, y + .27, 2.8, .45, 29, NAVY, True)
    txt(slide, label, x + .28, y + .95, 2.8, .25, 12, MUTED)


def pill(slide, value, x, y, w, fill, color=INK):
    rect(slide, x, y, w, .38, fill, fill, True)
    txt(slide, value, x, y + .08, w, .16, 10, color, True, align=PP_ALIGN.CENTER)


def add_image(slide, path, x, y, w, h):
    slide.shapes.add_picture(str(path), Inches(x), Inches(y),
                             width=Inches(w), height=Inches(h))


def arrow(slide, x, y):
    txt(slide, "→", x, y, .3, .3, 22, MUTED, True, align=PP_ALIGN.CENTER)


# 01
s = prs.slides.add_slide(blank); background(s, True)
txt(s, "COGNIVM", .82, .78, 3, .25, 15, RGBColor(205, 221, 235), True)
txt(s, "让 Agent\n停止重复旧决定", .82, 2.0, 7.2, 1.35, 40, WHITE, True)
txt(s, "Correction-driven procedural memory", .86, 3.72, 6.4, .3, 16, RGBColor(184, 203, 220))
metric(s, "39 / 48", "结构化工作流 exact", 8.75, 2.25, TEAL)
metric(s, "3 / 48", "结构化工作流污染", 8.75, 4.05, ORANGE)
txt(s, "毕业设计答辩版 · 2026-12-14", .84, 6.64, 5, .2, 11, RGBColor(168, 188, 207))
note(s, "今天只讲一个产品问题：用户已经纠正过的工作习惯，下一次是否真的只保留当前规则？")

# 02
s = prs.slides.add_slide(blank); background(s)
heading(s, "01 / Thesis", "记忆的价值是少犯旧错", "把纠正变成可撤回的程序规则。", 2)
txt(s, "不是存更多。", .86, 2.2, 5.8, .55, 31, NAVY, True)
txt(s, "是让当前规则在下一次任务里稳定生效。", .86, 2.9, 9.7, .58, 27, TEAL, True)
pill(s, "scope", .9, 4.38, 1.3, TEAL_LIGHT, TEAL)
pill(s, "TTL", 2.4, 4.38, 1.0, BLUE_LIGHT, BLUE)
pill(s, "withdraw", 3.65, 4.38, 1.55, ORANGE_LIGHT, ORANGE)
txt(s, "不串台 · 不过期 · 能反悔", .9, 5.18, 9.9, .4, 18, MUTED)
note(s, "产品定位很窄。它不声称替代通用检索，而是让当前程序规则可见、可撤回、可复现。")

# 03
s = prs.slides.add_slide(blank); background(s)
heading(s, "02 / Failure", "相似度分数看不见生命周期", "旧值、临时值和作用域被混成一堆文本。", 3)
for i, (title, body, accent, fill) in enumerate([
    ("旧值泄漏", "A → B，下一轮仍召回 A", ORANGE, ORANGE_LIGHT),
    ("临时污染", "这一次的要求变成长期偏好", BLUE, BLUE_LIGHT),
    ("作用域串台", "coding 的规则流入 writing", TEAL, TEAL_LIGHT),
    ("无法撤回", "删摘要，来源链仍然存在", ORANGE, ORANGE_LIGHT),
]):
    x, y = .9 + (i % 2) * 6.05, 2.3 + (i // 2) * 1.95
    rect(s, x, y, 5.55, 1.46, fill, fill, True)
    txt(s, title, x + .28, y + .25, 4.8, .3, 16, NAVY, True)
    txt(s, body, x + .28, y + .78, 4.8, .28, 15, INK)
note(s, "这四类失误都是状态问题。单一相似度排序无法表达改口、有效期、作用域和来源撤回。")

# 04
s = prs.slides.add_slide(blank); background(s)
heading(s, "03 / Mechanism", "一个作用域，只暴露一个当前值", "事件保留，视图可重放。", 4)
for i, (title, body, fill, accent) in enumerate([
    ("OBSERVE", "不同 session 计支持", BLUE_LIGHT, BLUE),
    ("CORRECT", "明确改口，立即覆盖", ORANGE_LIGHT, ORANGE),
    ("LEASE", "TTL 内临时覆盖", BLUE_LIGHT, BLUE),
    ("REVOKE", "删除事件后重放", TEAL_LIGHT, TEAL),
]):
    x = .8 + i * 3.1
    rect(s, x, 2.5, 2.55, 1.58, fill, fill, True)
    pill(s, title, x + .2, 2.75, 1.35, accent, WHITE)
    txt(s, body, x + .2, 3.38, 2.1, .35, 13, NAVY, True)
    if i < 3: arrow(s, x + 2.65, 3.12)
txt(s, "fold(E \\ {eᵢ})", 1.02, 5.25, 3.2, .45, 24, NAVY, True, "Cascadia Mono")
txt(s, "撤回不是改字符串，而是从剩余事件重建当前视图。", 4.3, 5.32, 7.6, .3, 18, MUTED)
note(s, "核心不是摘要，而是事件到当前视图的确定性折叠。撤回后按剩余事件重放。")

# 05
s = prs.slides.add_slide(blank); background(s)
heading(s, "04 / Scope", "先隔离，再召回", "同一个词，不代表同一条规则。", 5)
for i, (title, value, accent) in enumerate([
    ("ENTITY", "user:self", TEAL), ("SLOT", "formatter", BLUE),
    ("MODALITY", "real", ORANGE), ("DOMAIN", "coding", TEAL)]):
    x = .92 + i * 3.1
    card(s, title, value, x, 2.35, 2.55, 1.75, accent, WHITE, 18)
    if i < 3: arrow(s, x + 2.67, 3.0)
txt(s, "(entity, slot, modality, domain)", 2.85, 5.15, 7.7, .4, 25, TEAL, True, "Cascadia Mono", PP_ALIGN.CENTER)
note(s, "coding 的 formatter 规则不应自动出现在 writing 或另一个人的上下文里。")

# 06
s = prs.slides.add_slide(blank); background(s)
heading(s, "05 / System", "写入、状态、召回是一条短路径", "无需新增云端模型调用。", 6)
for i, (title, body, accent) in enumerate([
    ("WRITE", "ledger event\n+ register", BLUE),
    ("STATE", "scope index\n+ support + TTL", TEAL),
    ("READ", "active records\n→ prompt prefix", ORANGE)]):
    x = .95 + i * 4.05
    card(s, title, body, x, 2.45, 3.25, 1.82, accent, WHITE, 18)
    if i < 2: arrow(s, x + 3.38, 3.15)
txt(s, "ledger · exact facts · scratchpad · pager · unlearning", 1.0, 5.45, 11.1, .3, 17, MUTED, align=PP_ALIGN.CENTER)
note(s, "原有基础设施继续工作，新增寄存器只接管程序规则生命周期。")

# 07
s = prs.slides.add_slide(blank); background(s, True)
heading(s, "06 / Demo", "一次纠正，下一次只保留当前规则", "离线、确定性、无需 API key。", 7, True)
rect(s, .9, 2.2, 7.2, 3.55, RGBColor(24, 40, 61), RGBColor(50, 72, 94), True)
for i, (left, right, accent) in enumerate([
    ("two confirmations", "black", TEAL), ("explicit correction", "ruff format", ORANGE),
    ("temporary TTL", "verbose", BLUE), ("at expiry", "∅", MUTED),
    ("withdraw correction", "black", TEAL)]):
    y = 2.62 + i * .58
    txt(s, left, 1.25, y, 3.6, .25, 16, RGBColor(190, 205, 220), False, "Cascadia Mono")
    txt(s, "→", 4.95, y, .4, .25, 16, accent, True, align=PP_ALIGN.CENTER)
    txt(s, right, 5.55, y, 2.15, .25, 17, WHITE, True, "Cascadia Mono")
card(s, "RUN", "python -m examples.procedural_demo\n\n0.5 s  ·  no network", 8.65, 2.2, 3.35, 3.55, ORANGE, RGBColor(28, 44, 65), 14)
note(s, "演示五个真实状态：长期确认、明确改口、临时覆盖、到期恢复和撤回恢复。")

# 08
s = prs.slides.add_slide(blank); background(s)
heading(s, "07 / Public", "公开检索没有制造优势", "Register 与 StemBM25 在 held 集均为 319/379。", 8)
add_image(s, PUBLIC, .8, 2.15, 7.55, 3.35)
card(s, "319 = 319", "不是通用检索 SOTA。\n\n价值要在有 scope 和 lifecycle 的程序规则里检验。", 8.8, 2.3, 3.35, 2.95, ORANGE, ORANGE_LIGHT, 15)
note(s, "这是负结果，也必须保留。不能写成通用检索领先。")

# 09
s = prs.slides.add_slide(blank); background(s)
heading(s, "08 / Workflow", "优势出现在结构化规则里", "固定工作流模拟：更少污染，略高 exact。", 9)
add_image(s, WORKFLOW, .8, 2.15, 7.55, 3.35)
card(s, "39 / 48", "exact decisions\n\n3 / 48 contaminated\nLastWrite: 10 / 48", 8.8, 2.3, 3.35, 2.95, TEAL, TEAL_LIGHT, 15)
note(s, "Register 为 39/48 exact、3/48 contaminated，LastWrite 为 35/48 和 10/48。它是模拟，不是用户研究。")

# 10
s = prs.slides.add_slide(blank); background(s)
heading(s, "09 / Ablation", "组件带来可观测的取舍", "TTL、scope 和 correction 都改变结果。", 10)
columns = [(.95, 2.8), (4.25, 1.3), (6.15, 1.3), (8.25, 1.4)]
for (x, width), value in zip(columns, ["Policy", "Exact", "Contam.", "Tokens"]):
    txt(s, value, x, 2.05, width, .2, 11, MUTED, True)
rows = [("Register", "39/48", "3/48", "4.08"), ("Threshold1", "39/48", "6/48", "4.52"),
        ("NoTTL", "32/48", "10/48", "4.00"), ("NoScope", "33/48", "9/48", "4.17"),
        ("NoCorrection", "18/48", "6/48", "1.69")]
for i, row in enumerate(rows):
    y = 2.47 + i * .64
    rect(s, .82, y - .12, 10.95, .52, TEAL_LIGHT if i == 0 else WHITE, LINE, True)
    for (x, width), value in zip(columns, row):
        txt(s, value, x, y, width, .22, 16, NAVY if i == 0 else INK, i == 0)
rect(s, 8.95, 5.9, 2.8, .62, ORANGE_LIGHT, ORANGE_LIGHT, True)
txt(s, "少污染 ≠ 零代价", 9.12, 6.1, 2.45, .2, 14, ORANGE, True, align=PP_ALIGN.CENTER)
note(s, "去掉 correction 后 exact 降到 18/48，去掉 TTL 或 scope 后污染上升。")

# 11
s = prs.slides.add_slide(blank); background(s)
heading(s, "10 / Verification", "状态机有边界清晰的回归保护", "直接 reference 与实现逐点一致。", 11)
metric(s, "18,521", "histories", .95, 2.45, BLUE)
metric(s, "77,553", "withdrawal variants", 4.9, 2.45, TEAL)
metric(s, "153,041", "clock checks", 8.85, 2.45, ORANGE)
txt(s, "active() 与 recall() 全部匹配", 1.0, 5.15, 11.2, .42, 24, NAVY, True, align=PP_ALIGN.CENTER)
note(s, "这是限定面板上的穷举回归检查，不是任意自然语言或并发写入的完整证明。")

# 12
s = prs.slides.add_slide(blank); background(s)
heading(s, "11 / Limits", "边界公开，承诺才可信", "当前机制依赖 typed events 和本地状态。", 12)
for i, (title, body, accent) in enumerate([
    ("语义", "反讽、同义改写、隐含改口可能漏掉", ORANGE),
    ("下游", "撤回不清除已生成回答和外部摘要", BLUE),
    ("并发", "SQLite 事务压力边界仍需扩大", TEAL),
    ("证据", "结构化检查点不是用户研究", ORANGE)]):
    x, y = .9 + (i % 2) * 6.0, 2.3 + (i // 2) * 1.9
    card(s, title, body, x, y, 5.45, 1.4, accent, WHITE, 14)
note(s, "限制写进产品文档。真实用户研究、模型遵循率和多进程压力测试仍是后续工作。")

# 13
s = prs.slides.add_slide(blank); background(s)
heading(s, "12 / Reproduce", "每个主张都有命令或原始记录", "答辩现场可以从零复核。", 13)
for i, (title, command, accent) in enumerate([
    ("体验", "python -m examples.procedural_demo", TEAL),
    ("验收", "python -S reproduce.py --memory-verify", BLUE),
    ("重放", "python reproduce.py --memory", ORANGE)]):
    card(s, title, command, .85 + i * 4.15, 2.45, 3.55, 1.72, accent, WHITE, 14)
txt(s, "139 tests passed  ·  no API key  ·  no network", 1.0, 5.55, 11.1, .3, 18, NAVY, True, align=PP_ALIGN.CENTER)
note(s, "三条命令分别对应十秒体验、离线验收和新目录重放。")

# 14
s = prs.slides.add_slide(blank); background(s, True)
heading(s, "13 / Close", "让 Agent 停止重复旧决定", "小而可审计的记忆契约，胜过一堆过期上下文。", 14, True)
txt(s, "可运行\n可复现\n可撤回", .88, 2.35, 5.4, 2.1, 38, WHITE, True)
txt(s, "下一步：真实用户任务 · 端到端遵循率 · 并发压力", .92, 4.55, 10.3, .35, 18, RGBColor(202, 216, 229))
txt(s, "CogniVM", .92, 6.35, 3.0, .25, 13, RGBColor(164, 184, 202), True)
note(s, "工程已经可运行、可复现、可审计，但真实用户收益和端到端模型遵循率仍需后续研究。")

target = OUT / "thesis_defense.pptx"
prs.save(target)
print(target)
