from pathlib import Path
import json, zipfile, textwrap
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.text import MSO_AUTO_SIZE
from PIL import Image, ImageDraw, ImageFont
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "presentation"
ASSETS = ROOT / "assets"
CHARTS = OUT / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)

NAVY = RGBColor(18, 27, 44)
INK = RGBColor(33, 40, 53)
MUTED = RGBColor(96, 107, 124)
BLUE = RGBColor(39, 111, 191)
TEAL = RGBColor(24, 150, 139)
ORANGE = RGBColor(221, 126, 56)
CREAM = RGBColor(248, 247, 243)
WHITE = RGBColor(255, 255, 255)
LIGHT = RGBColor(231, 235, 239)


def chart_public():
    labels = ["BM25", "Summary", "StemBM25", "LatestCue", "Register"]
    values = [311, 219, 319, 319, 319]
    fig, ax = plt.subplots(figsize=(10, 4.4), dpi=180)
    fig.patch.set_facecolor("#f8f7f3")
    ax.set_facecolor("#f8f7f3")
    colors = ["#276fbf", "#dd7e38", "#188f86", "#5b6f95", "#132a46"]
    bars = ax.bar(labels, values, color=colors, width=.62)
    ax.set_ylim(0, 379)
    ax.set_ylabel("All@5 questions / 379", color="#606b7c")
    ax.grid(axis="y", color="#dfe4e8", linewidth=.8)
    ax.set_axisbelow(True)
    for spine in ax.spines.values(): spine.set_visible(False)
    ax.tick_params(colors="#606b7c")
    for bar, value in zip(bars, values):
        ax.text(bar.get_x()+bar.get_width()/2, value+8, str(value), ha="center", color="#132a46", weight="bold")
    fig.tight_layout()
    path = CHARTS / "public_all5.png"
    fig.savefig(path, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


def chart_workflow():
    labels = ["Full", "Naive", "Summary", "LastWrite", "Register"]
    exact = [8, 16, 33, 35, 39]
    contam = [40, 29, 12, 10, 3]
    fig, ax = plt.subplots(figsize=(10, 4.4), dpi=180)
    fig.patch.set_facecolor("#f8f7f3")
    ax.set_facecolor("#f8f7f3")
    x = range(len(labels)); w=.36
    ax.bar([i-w/2 for i in x], exact, width=w, color="#188f86", label="Exact / 48")
    ax.bar([i+w/2 for i in x], contam, width=w, color="#dd7e38", label="Contaminated / 48")
    ax.set_xticks(list(x), labels)
    ax.set_ylim(0, 48)
    ax.grid(axis="y", color="#dfe4e8", linewidth=.8)
    ax.set_axisbelow(True)
    for spine in ax.spines.values(): spine.set_visible(False)
    ax.set_ylabel("Count", color="#606b7c")
    ax.tick_params(colors="#606b7c")
    ax.legend(frameon=False, ncol=2, loc="upper left")
    fig.tight_layout()
    path = CHARTS / "workflow_exact_contam.png"
    fig.savefig(path, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


PUBLIC_CHART = chart_public()
WORKFLOW_CHART = chart_workflow()

prs = Presentation()
prs.slide_width = Inches(13.333333)
prs.slide_height = Inches(7.5)
blank = prs.slide_layouts[6]


def add_bg(slide, dark=False):
    bg = slide.background.fill
    bg.solid(); bg.fore_color.rgb = NAVY if dark else CREAM
    # top rule
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, Inches(13.333), Inches(.08))
    shape.fill.solid(); shape.fill.fore_color.rgb = TEAL if not dark else ORANGE
    shape.line.fill.background()


def add_text(slide, text, x, y, w, h, size=22, color=INK, bold=False, font="Aptos", align=PP_ALIGN.LEFT, valign=MSO_ANCHOR.TOP):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame; tf.clear(); tf.word_wrap=True; tf.margin_left=0; tf.margin_right=0; tf.margin_top=0; tf.margin_bottom=0; tf.vertical_anchor=valign
    p = tf.paragraphs[0]; p.alignment=align
    r = p.add_run(); r.text=text; r.font.name=font; r.font.size=Pt(size); r.font.bold=bold; r.font.color.rgb=color
    return box


def add_title(slide, kicker, title, subtitle=None, dark=False):
    add_text(slide, kicker.upper(), .72, .48, 11.6, .28, 10, TEAL if not dark else ORANGE, True)
    add_text(slide, title, .72, .82, 11.8, .72, 29, WHITE if dark else NAVY, True)
    if subtitle: add_text(slide, subtitle, .74, 1.64, 11.7, .44, 13, RGBColor(209,219,229) if dark else MUTED)


def add_footer(slide, n):
    add_text(slide, f"COGNIVM  /  {n:02d}", .72, 7.08, 3, .22, 8, MUTED)


def card(slide, x, y, w, h, heading, body, accent=TEAL, dark=False):
    sh=slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor(28,43,64) if dark else WHITE
    sh.line.color.rgb = RGBColor(50,68,91) if dark else LIGHT
    sh.line.width = Pt(1)
    sh2=slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(.07), Inches(h))
    sh2.fill.solid(); sh2.fill.fore_color.rgb=accent; sh2.line.fill.background()
    add_text(slide, heading, x+.28, y+.2, w-.5, .32, 13, WHITE if dark else NAVY, True)
    add_text(slide, body, x+.28, y+.63, w-.5, h-.82, 11, RGBColor(212,220,229) if dark else INK)


def add_image(slide, path, x, y, w=None, h=None):
    return slide.shapes.add_picture(str(path), Inches(x), Inches(y), width=Inches(w) if w else None, height=Inches(h) if h else None)


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text

# 1 cover
s=prs.slides.add_slide(blank); add_bg(s, True)
if (ASSETS/"cognivm_logo.png").exists(): add_image(s, ASSETS/"cognivm_logo.png", .8, .7, 1.0, 1.0)
add_text(s,"COGNIVM", 2.0, .84, 3, .4, 16, RGBColor(211,224,237), True)
add_text(s,"让智能体记住\n你真正纠正过的事", .8, 2.0, 8.4, 1.65, 38, WHITE, True)
add_text(s,"Correction-driven procedural memory for long-running agents", .84, 4.05, 8.5, .42, 16, RGBColor(191,207,222))
card(s,9.45,1.9,2.9,3.25,"今晚可验证","真实代码\n真实日志\n真实边界\n\nLongMemEval-S\nLoCoMo\n结构化工作流",accent=ORANGE,dark=True)
add_text(s,"毕业设计答辩版 · 2026-12-14", .84, 6.65, 5, .3, 11, RGBColor(170,187,203))
notes(s,"今天介绍 CogniVM 的长期记忆打磨版本。核心问题很具体：用户已经纠正过的工作习惯，智能体下一次是否真的只记住当前规则？")

# 2 value
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"01 / Value","记忆的关键不是存得更多，而是少犯旧错","A local, inspectable register for current procedures."); add_footer(s,2)
card(s,.75,2.35,3.75,2.55,"真实痛点","旧方案、新方案和一次性指令混在一起，下一轮继续误导。",TEAL)
card(s,4.8,2.35,3.75,2.55,"用户体感","“我已经说过了”不需要再解释五次。当前值、作用域和有效期一眼可见。",BLUE)
card(s,8.85,2.35,3.75,2.55,"工程约束","写入不调用 LLM。撤回可重放。所有结果都能回到事件来源。",ORANGE)
add_text(s,"一句话定位",.78,5.45,2.2,.3,11,TEAL,True); add_text(s,"让长期 Agent 把“纠正”当作可撤回的程序规则，而不是又一条相似文本。",.78,5.83,11.4,.55,24,NAVY,True)
notes(s,"这里不把 RAG、摘要或图谱重新包装成创新。我们只解决一个用户每天会遇到的具体问题：旧规则继续污染下一轮推理。")

# 3 pain points
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"02 / Problem","四个高频失误，来自同一个状态问题","A memory item needs a lifecycle, not only a similarity score."); add_footer(s,3)
for i,(h,b,a) in enumerate([("旧值泄漏","A 改成 B 后，A 仍被召回",ORANGE),("临时污染","这一次的要求被当成长期偏好",BLUE),("作用域串台","本人、他人、项目和模态混在一起",TEAL),("无法撤回","删除摘要里的一个来源会留下衍生残留",ORANGE)]): card(s,.8+(i%2)*6.05,2.2+(i//2)*2.1,5.55,1.6,h,b,a)
notes(s,"四个问题在普通追加式记忆中往往被同一个相似度分数掩盖。CogniVM 把它们拆成状态、作用域、有效期和撤回操作。")

# 4 mechanism
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"03 / Mechanism","纠正驱动的程序记忆","Support, correction, scope and expiry are explicit state."); add_footer(s,4)
# flow
xs=[.9,3.55,6.2,8.85,11.0]
for i,(h,b,a) in enumerate([("Observe","session + slot + value",BLUE),("Support","distinct sessions",TEAL),("Correct","supersede old value",ORANGE),("Lease","TTL override",BLUE),("Recall","active value only",TEAL)]):
    card(s,xs[i],2.45,2.05,1.72,h,b,a)
    if i<4: add_text(s,"→",xs[i]+2.16,3.05,.35,.35,20,MUTED,True,align=PP_ALIGN.CENTER)
add_text(s,"状态保证",.92,5.15,2,.25,11,TEAL,True); add_text(s,"同一作用域至多一个当前值；临时覆盖到期后恢复长期证据；撤回后按 surviving events 重放。",.92,5.5,11.3,.65,21,NAVY,True)
notes(s,"状态机是本项目的核心。普通断言需要不同会话的支持，明确纠正可即时生效，临时记录只在 TTL 内覆盖长期值，撤回会从剩余事件重放。")

# 5 scope
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"04 / Scope","记忆先隔离，再召回","A procedure is addressed by entity, slot, modality and domain."); add_footer(s,5)
card(s,.85,2.2,2.7,2.6,"ENTITY","user:self\nperson:other",TEAL)
card(s,3.75,2.2,2.7,2.6,"SLOT","formatter\noutput_style\nqueue",BLUE)
card(s,6.65,2.2,2.7,2.6,"MODALITY","real\nfictional\nthird_party",ORANGE)
card(s,9.55,2.2,2.7,2.6,"DOMAIN","coding\nproject:alpha\ngeneral",TEAL)
add_text(s,"same words ≠ same rule",1.0,5.55,4,.35,24,NAVY,True); add_text(s,"作用域错误会把正确的事实变成错误的提示。",7.1,5.57,5,.35,18,MUTED)
notes(s,"工程上最容易被忽略的是 scope。一个人的偏好不能泄漏到另一个人，也不能从现实模态泄漏到小说模态。")

# 6 architecture
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"05 / System","从事件到模型前缀的最短路径","The register is an additive module inside CogniVM."); add_footer(s,6)
card(s,.8,2.0,3.0,2.0,"1 · Write path","chat / API\n→ ledger event\n→ correction register",BLUE)
card(s,5.15,2.0,3.0,2.0,"2 · State path","scope index\nsupport sets\nleases + provenance",TEAL)
card(s,9.5,2.0,3.0,2.0,"3 · Read path","query cues\nactive records\n[ACTIVE PROCEDURAL MEMORY]",ORANGE)
add_text(s,"Existing CogniVM layers remain infrastructure",.9,5.15,6,.32,12,MUTED,True)
add_text(s,"ledger · exact facts · scratchpad · pager · unlearning · privacy",.9,5.62,11,.38,22,NAVY,True)
notes(s,"系统没有新增云端调用。现有 CogniVM 的 ledger、pager 和 unlearning 保持不变，新增模块只负责程序性纠正的生命周期。")

# 7 demo
s=prs.slides.add_slide(blank); add_bg(s, True); add_title(s,"06 / Demo","一次纠正，下一次只保留当前规则","The demo is deterministic and runs offline.",True); add_footer(s,7)
code="""Two sessions confirm Black       →  black
Explicit correction               →  ruff format
Temporary output setting          →  verbose
At expiry                         →  []
Withdraw formatter switch        →  black"""
box=s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(.9), Inches(2.25), Inches(7.1), Inches(3.25)); box.fill.solid(); box.fill.fore_color.rgb=RGBColor(29,45,67); box.line.color.rgb=RGBColor(53,75,99)
add_text(s,code,1.25,2.7,6.4,2.25,20,RGBColor(223,233,241),font="Cascadia Mono")
card(s,8.6,2.25,3.25,3.25,"Run it","python -m examples.procedural_demo\n\nNo API key\nNo network\nNo model call",accent=ORANGE,dark=True)
notes(s,"这是可以直接在答辩现场运行的 0.5 秒级演示。它展示纠正、临时覆盖、到期和撤回后的恢复。")

# 8 public chart
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"07 / Evidence","公开检索轨没有制造优势","Negative results are part of the artifact."); add_footer(s,8)
add_image(s,PUBLIC_CHART,.85,2.05,7.6,None)
card(s,9.0,2.2,3.3,3.3,"LongMemEval-S held","Register 319/379 All@5\nStemBM25 319/379\n\nNo reliable retrieval gain.\nRegister costs more to build.",ORANGE)
notes(s,"这是最重要的诚实结果。公开数据上的 typed projection 与 StemBM25 没有拉开差距，因此论文叙事不能声称通用检索 SOTA。")

# 9 workflow chart
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"08 / Evidence","结构化工作流中，污染明显下降","The benefit appears when the task has typed scope and lifecycle."); add_footer(s,9)
add_image(s,WORKFLOW_CHART,.85,2.05,7.6,None)
card(s,9.0,2.2,3.3,3.3,"Register","Exact 39/48\nContaminated 3/48\n\nLastWrite\nExact 35/48\nContaminated 10/48",TEAL)
notes(s,"结构化工作流才是机制的适用范围。Register 严格一致数更高，污染更少，但写入更慢。这个结果来自固定模拟，不是用户研究。")

# 10 ablation
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"09 / Ablation","每个组件都有可观察的代价与收益","Ablations expose where the behavior comes from."); add_footer(s,10)
rows=[("Register","39/48","3/48","4.08"),("Threshold1","39/48","6/48","4.52"),("NoTTL","32/48","10/48","4.00"),("NoScope","33/48","9/48","4.17"),("NoCorrection","18/48","6/48","1.69")]
add_text(s,"Policy",.9,2.0,2,.3,12,MUTED,True); add_text(s,"Exact",4.2,2.0,1.5,.3,12,MUTED,True); add_text(s,"Contaminated",6.2,2.0,2,.3,12,MUTED,True); add_text(s,"Mean tokens",9.0,2.0,2,.3,12,MUTED,True)
for i,row in enumerate(rows):
    y=2.48+i*.65
    if i==0:
        sh=s.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE,Inches(.75),Inches(y-.12),Inches(11.8),Inches(.56)); sh.fill.solid(); sh.fill.fore_color.rgb=RGBColor(226,239,239); sh.line.fill.background()
    for j,val in enumerate(row): add_text(s,val,[.9,4.2,6.2,9.0][j],y,[2.6,1.5,2.2,2][j],.28,16,NAVY if i==0 else INK,i==0)
add_text(s,"Register and LastWrite win different cases: the mechanism is useful, but not free.",.9,6.2,11.4,.35,16,NAVY,True)
notes(s,"消融说明 TTL、scope 和 correction 不是装饰。Threshold1 提高了召回但增加污染，说明支持阈值是可调的工程旋钮。")

# 11 oracle
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"10 / Verification","状态机经过可重复的 survivor 检查","A bounded exhaustive checker guards the implementation contract."); add_footer(s,11)
card(s,.85,2.15,3.5,2.8,"18,521","histories",BLUE)
card(s,4.95,2.15,3.5,2.8,"77,553","withdrawal variants",TEAL)
card(s,9.05,2.15,3.5,2.8,"153,041","clock checks",ORANGE)
add_text(s,"All active() and recall() results matched the direct surviving-event reference.",.95,5.65,11.2,.4,22,NAVY,True,align=PP_ALIGN.CENTER)
notes(s,"oracle 不是全系统形式化证明。它是一个有边界的回归保护：一槽位、两值、两会话和固定 TTL 面板上的所有短历史都与直接参考实现一致。")

# 12 red team
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"11 / Red team","失败边界写进产品，而不是藏起来","What the system still does not understand."); add_footer(s,12)
for i,(h,b,a) in enumerate([("Paraphrase","同义改写可能召回为空",ORANGE),("Implicit change","隐含改口可能保留旧值",ORANGE),("One-shot","一次性需求需显式 TTL",BLUE),("Scale","长历史会增加事件和索引成本",BLUE),("Downstream","撤回不清除已生成回答",TEAL),("Users","尚未完成真实用户研究",TEAL)]): card(s,.75+(i%3)*4.2,2.1+(i//3)*2.0,3.8,1.55,h,b,a)
notes(s,"答辩时主动说出限制比声称全能更可信。现在的保证覆盖 typed events 和 local state，不覆盖自然语言理解、模型执行和外部派生数据。")

# 13 open source
s=prs.slides.add_slide(blank); add_bg(s); add_title(s,"12 / Open source","从十秒 demo 到一键复现","Every claim has a command or a raw record behind it."); add_footer(s,13)
card(s,.8,2.0,3.65,2.7,"体验","python -m examples.procedural_demo",TEAL)
card(s,4.85,2.0,3.65,2.7,"验收","python -S reproduce.py --memory-verify",BLUE)
card(s,8.9,2.0,3.65,2.7,"重放","python reproduce.py --memory",ORANGE)
add_text(s,"137 tests passed · no push performed in this session",.85,5.55,11.3,.4,20,NAVY,True,align=PP_ALIGN.CENTER)
notes(s,"开源交付有三条路径：十秒体验、离线验收和新目录重放。原始日志和生成表格都在仓库中。")

# 14 close
s=prs.slides.add_slide(blank); add_bg(s, True); add_title(s,"13 / Close","让 Agent 停止重复旧决定","A small, inspectable memory contract beats a larger pile of stale context.",True); add_footer(s,14)
add_text(s,"谢谢",.85,2.35,4,.7,38,WHITE,True)
add_text(s,"下一步：真实用户任务、端到端模型遵循率、持久化压力与隐私审计",.9,3.55,10.7,.55,20,RGBColor(204,216,228))
add_text(s,"CogniVM  ·  ccfa-memory",.9,6.25,5,.3,12,RGBColor(160,181,200))
notes(s,"最后强调边界：当前工程已经可运行、可复现、可审计，但真实用户收益和模型遵循率仍需要后续研究。")

pptx = OUT / "thesis_defense.pptx"
prs.save(pptx)
print(pptx)
