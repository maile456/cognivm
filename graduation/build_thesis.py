"""Build the public, anonymized Word draft from THESIS.md and measured figures.

Run `python -m graduation.build_thesis` with python-docx 1.2.0. Word fields
are retained for pagination. No macros, external assets or personal metadata.
"""

from pathlib import Path
import re
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement as E
from docx.oxml.ns import qn
from docx.shared import Pt, Cm, RGBColor
from docx.opc.constants import RELATIONSHIP_TYPE as RT, CONTENT_TYPE as CT
from docx.opc.part import XmlPart
from docx.opc.packuri import PackURI
from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER

BASE = Path(__file__).resolve().parent
SOURCE = BASE / "THESIS.md"
OUTPUT = BASE / "thesis_draft.docx"
WIDTH = 16.0


def element(tag, **attrs):
    node = E("w:" + tag)
    for name, value in attrs.items():
        node.set(qn("w:" + name), str(value))
    return node


def font(obj, size, bold=False, cn="宋体", latin="Times New Roman"):
    obj.font.name = latin
    obj.font.size = Pt(size)
    obj.font.bold = bold
    obj.font.color.rgb = RGBColor.from_string("171C1B")
    pr = obj._element.get_or_add_rPr()
    fs = pr.rFonts
    for key in list(fs.attrib):
        if key.lower().endswith("theme"):
            del fs.attrib[key]
    fs.set(qn("w:eastAsia"), cn)
    return obj


def field(p, name):
    p._p.append(element("fldSimple", instr=name))


def hyperlink(p, label, url):
    link = E("w:hyperlink")
    link.set(qn("r:id"), p.part.relate_to(url, RT.HYPERLINK, is_external=True))
    r = p.add_run(label)
    font(r, 10.5)
    r.font.color.rgb = RGBColor.from_string("14574F")
    link.append(r._r)
    p._p.append(link)


def add_footnotes(doc, refs):
    root = E("w:footnotes")
    for i, kind in [(-1, "separator"), (0, "continuationSeparator")]:
        note = element("footnote", id=i, type=kind)
        root.append(note)
        p = element("p")
        note.append(p)
        r = element("r")
        p.append(r)
        r.append(element(kind))
    part = XmlPart(
        PackURI("/word/footnotes.xml"), CT.WML_FOOTNOTES, root, doc.part.package
    )
    doc.part.relate_to(part, RT.FOOTNOTES)
    for i, (pre, title, url, tail) in refs.items():
        note = element("footnote", id=i)
        root.append(note)
        p = element("p")
        note.append(p)
        pr = element("pPr")
        p.append(pr)
        pr.append(element("spacing", after=36, line=225, lineRule="auto"))

        def run(target, txt="", sup=False):
            r = element("r")
            target.append(r)
            pr = element("rPr")
            r.append(pr)
            pr.append(
                element(
                    "rFonts",
                    ascii="Times New Roman",
                    hAnsi="Times New Roman",
                    eastAsia="宋体",
                )
            )
            pr.append(element("sz", val=18))
            if sup:
                pr.append(element("vertAlign", val="superscript"))
                r.append(element("footnoteRef"))
            else:
                t = element("t")
                t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                t.text = txt
                r.append(t)

        run(p, sup=True)
        run(p, "  " + pre)
        link = E("w:hyperlink")
        link.set(qn("r:id"), part.relate_to(url, RT.HYPERLINK, is_external=True))
        p.append(link)
        run(link, title)
        run(p, tail)


def make_table(doc, lines, caption):
    cells = [[v.strip() for v in x.strip("|").split("|")] for x in lines]
    fields = cells[0]
    rows = [fields, *cells[2:]]
    widths = {
        "3-1": [1.6, 4.5, 4.0, 5.9],
        "5-1": [4.3, 5.7, 6.0],
        "6-1": [3.9, 6.2, 5.9],
        "7-1": [4.7, 2.2, 3.1, 3, 3],
        "7-2": [4, 1.8, 2.8, 2.5, 2.2, 2.7],
        "7-3": [4.3, 3.7, 3.7, 4.3],
        "7-4": [5.8, 2.2, 2.1, 2.0, 3.9],
        "7-5": [6.9, 5.5, 3.6],
        "7-6": [4.4, 5.6, 6.0],
    }[caption.split()[1]]
    t = doc.add_table(rows=len(rows), cols=len(fields))
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    t.autofit = False
    borders = element("tblBorders")
    t._tbl.tblPr.append(borders)
    for edge in ["top", "bottom", "insideH"]:
        borders.append(element(edge, val="single", sz=5, color="B3C5C0"))
    for col, w in zip(t.columns, widths):
        col.width = Cm(w)
    for i, row in enumerate(rows):
        tr = t.rows[i]._tr.get_or_add_trPr()
        tr.append(element("cantSplit"))
        if i == 0:
            tr.append(element("tblHeader"))
        for j, (value, w) in enumerate(zip(row, widths)):
            c = t.cell(i, j)
            c.width = Cm(w)
            c.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if i == 0 or i % 2 == 0:
                c._tc.get_or_add_tcPr().append(
                    element("shd", fill="E0ECE8" if not i else "F4F7F6")
                )
            p = c.paragraphs[0]
            pf = p.paragraph_format
            pf.space_before = Pt(3)
            pf.space_after = Pt(3)
            pf.line_spacing = 1.08
            pf.keep_with_next = i < len(rows) - 1
            pf.keep_together = True
            p.alignment = Align.RIGHT if cells[1][j].endswith(":") else Align.LEFT
            font(p.add_run(value), 10.5, i == 0, "黑体" if not i else "宋体")


def contents(doc, headings):
    # Cached values match the reviewed A4 Word export. Word can update PAGEREF
    # fields after layout or template changes without any external links.
    pages = [2, 3, 5, 6, 7, 8, 10, 11, 13, 16, 18, 18]
    assert len(headings) == len(pages)
    p = doc.add_paragraph()
    p.paragraph_format.page_break_before = True
    p.alignment = Align.CENTER
    p.paragraph_format.space_after = Pt(22)
    font(p.add_run("目  录"), 16, True, "黑体")
    for i, (heading, page) in enumerate(zip(headings, pages)):
        p = doc.add_paragraph()
        pf = p.paragraph_format
        pf.space_after = Pt(10)
        pf.tab_stops.add_tab_stop(Cm(15.8), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        p.add_run(heading + "\t")
        ref = element("fldSimple", instr=f"PAGEREF section{i} \\h")
        run = element("r")
        text = element("t")
        text.text = str(page)
        run.append(text)
        ref.append(run)
        p._p.append(ref)


def build():
    md = SOURCE.read_text("utf-8-sig")
    lines = md.splitlines()
    title = lines[0][2:]
    refs = {
        int(n): (a, b, c, d)
        for n, a, b, c, d in re.findall(
            r"^\[(\d+)\] (.*?)\[([^\]]+)\]\((https://[^)]+)\)(.*)$", md, re.M
        )
    }
    assert list(refs) == list(range(1, 13))
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21)
    sec.page_height = Cm(29.7)
    sec.left_margin = sec.right_margin = Cm(2.5)
    sec.top_margin = Cm(2.45)
    sec.bottom_margin = Cm(2.35)
    sec.header_distance = sec.footer_distance = Cm(1.25)
    sec.different_first_page_header_footer = True
    normal = doc.styles["Normal"]
    font(normal, 12)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.27
    normal.paragraph_format.widow_control = True
    for style, sz in [("Title", 20), ("Heading 1", 16), ("Heading 2", 13)]:
        st = doc.styles[style]
        font(st, sz, True, "黑体")
        st.paragraph_format.keep_with_next = True
        st.paragraph_format.space_before = Pt(10 if style == "Heading 2" else 0)
        st.paragraph_format.space_after = Pt(7)
        for border in st.element.xpath("./w:pPr/w:pBdr/w:bottom"):
            border.set(qn("w:val"), "nil")
    h = sec.header.paragraphs[0]
    h.alignment = Align.CENTER
    font(h.add_run("个人智能体可控记忆管理方法研究与应用"), 9)
    foot = sec.footer.paragraphs[0]
    foot.alignment = Align.CENTER
    field(foot, "PAGE")
    cp = doc.core_properties
    cp.title = title
    cp.author = "CogniVM"
    cp.last_modified_by = "CogniVM"
    cp.subject = "毕业设计论文初稿"
    cp.comments = ""
    p = doc.add_paragraph()
    p.alignment = Align.CENTER
    p.paragraph_format.space_before = Pt(94)
    font(p.add_run("本科毕业设计论文初稿"), 16, True, "黑体")
    p = doc.add_paragraph(style="Title")
    p.alignment = Align.CENTER
    p.paragraph_format.space_before = Pt(47)
    p.paragraph_format.line_spacing = 1.45
    p.add_run(title.replace("门控的", "门控的\n"))
    p = doc.add_paragraph()
    p.alignment = Align.CENTER
    p.paragraph_format.space_before = Pt(25)
    font(
        p.add_run(
            "Controllable Memory for Personal Agents through On-Device\nAdaptive Sensitivity Grading and Contextual Gating"
        ),
        14,
    )
    p = doc.add_paragraph()
    p.alignment = Align.CENTER
    p.paragraph_format.space_before = Pt(119)
    font(p.add_run("CogniVM 研究原型\n2026 年 12 月"), 12)
    headings = [line[3:] for line in lines if line.startswith("## ")]
    add_footnotes(doc, refs)
    idx = 1
    caption = ""
    is_en = False
    seen = []
    section = ""
    while idx < len(lines):
        text = lines[idx]
        idx += 1
        if not text.strip():
            continue
        if text.startswith("## "):
            section = text[3:]
            is_en = section == "Abstract"
            if section == "1 绪论":
                contents(doc, headings)
            heading_index = headings.index(section)
            p = doc.add_heading(section, level=1)
            p._p.insert(
                1,
                element(
                    "bookmarkStart", id=heading_index, name=f"section{heading_index}"
                ),
            )
            p._p.append(element("bookmarkEnd", id=heading_index))
            p.alignment = Align.CENTER
            p.paragraph_format.page_break_before = section in (
                "摘要",
                "Abstract",
                "1 绪论",
                "参考文献",
            )
            if not p.paragraph_format.page_break_before:
                p.paragraph_format.space_before = Pt(18)
        elif text.startswith("### "):
            doc.add_heading(text[4:], level=2)
        elif text.startswith("!["):
            label, image = re.fullmatch(r"!\[(.*?)\]\((.*?)\)", text).groups()
            p = doc.add_paragraph()
            p.alignment = Align.CENTER
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.line_spacing = 1
            p.add_run().add_picture(str(BASE / image), width=Cm(WIDTH))
            p = doc.add_paragraph()
            p.alignment = Align.CENTER
            font(p.add_run(label), 10.5)
        elif re.match(r"^(表|算法) \d-\d  ", text):
            caption = text
            p = doc.add_paragraph()
            p.alignment = Align.CENTER
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.space_before = Pt(6)
            font(p.add_run(text), 10.5, True, "黑体")
        elif text.startswith("|"):
            block = [text]
            while idx < len(lines) and lines[idx].startswith("|"):
                block.append(lines[idx])
                idx += 1
            make_table(doc, block, caption)
        elif text.startswith("```"):
            code = []
            while not lines[idx].startswith("```"):
                code.append(lines[idx])
                idx += 1
            idx += 1
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.keep_together = True
            pf.left_indent = Cm(0.55)
            pf.line_spacing = 1.10
            font(p.add_run("\n".join(code)), 10, latin="Consolas")
        elif text.startswith("> "):
            p = doc.add_paragraph()
            p.alignment = Align.CENTER
            font(p.add_run(text[2:]), 11, latin="Cambria Math")
        elif section == "参考文献":
            n = int(text[1 : text.index("]")])
            pre, label, url, tail = refs[n]
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.keep_together = True
            pf.line_spacing = 1.05
            pf.space_after = Pt(5)
            pf.left_indent = Cm(0.85)
            pf.first_line_indent = Cm(-0.85)
            font(p.add_run(f"[{n}]  " + pre), 10.5)
            hyperlink(p, label, url)
            font(p.add_run(tail), 10.5)
        else:
            p = doc.add_paragraph()
            is_key = text.startswith(("关键词", "Keywords:"))
            if not is_en and not is_key:
                p.paragraph_format.first_line_indent = Pt(24)
            if is_en:
                p.paragraph_format.line_spacing = 1.17
            for token in re.split(r"(\[\d+\])", text):
                if re.fullmatch(r"\[\d+\]", token):
                    n = int(token[1:-1])
                    if n == 11:
                        p.add_run(", ").font.superscript = True
                    seen.append(n)
                    r = p.add_run()
                    r.font.superscript = True
                    r._r.append(element("footnoteReference", id=n))
                elif token:
                    p.add_run(token)
    assert seen == list(refs), seen
    doc.save(OUTPUT)
    check = Document(OUTPUT)
    assert len(check.tables) == 9 and len(check.inline_shapes) == 2
    print(
        OUTPUT,
        len(check.paragraphs),
        "paragraphs,",
        len(check.tables),
        "tables,",
        len(seen),
        "notes",
    )


if __name__ == "__main__":
    build()
