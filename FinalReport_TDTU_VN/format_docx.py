#!/usr/bin/env python3
"""Apply full TDTU/FIT thesis OOXML layout to a Pandoc-generated DOCX.

Enforces A4 paper, Times New Roman 13 pt body / 12 pt data tables & centered
italic captions, 1.5 line spacing, 1.27 cm first-line indent, 16 pt Bold black
Heading 1 (with pageBreakBefore; centered for unnumbered frontmatter/backmatter),
13 pt Bold black Heading 2/3, black Heading 4, bold Cover 1/2 typography,
right-aligned OMML equation numbers, native Word TOC/LOF/LOT fields, explicit
page breaks, and three OOXML page-numbering sections (unnumbered frontmatter,
lowerRoman LOF/LOT/Abbreviations, decimal Chapter 1 onward).
"""

from __future__ import annotations

import argparse
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
REL = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
XML_NS = "http://www.w3.org/XML/1998/namespace"


def qn(local: str, namespace: str = W) -> str:
    return f"{{{namespace}}}{local}"


for prefix, namespace in (
    ("w", W),
    ("m", M),
    ("r", R),
    ("pr", REL),
    ("ct", CT),
):
    ET.register_namespace(prefix, namespace)


FONT = "Times New Roman"
BODY_HALF_POINTS = "26"  # 13 pt * 2
TABLE_HALF_POINTS = "24"  # 12 pt * 2 (TDTU FIT table & caption spec)
CHAPTER_HALF_POINTS = "32"  # 16 pt * 2
LINE_TWIPS = "360"  # 1.5 lines = 1.5 * 240
FIRST_LINE_TWIPS = "720"  # 1 Word tab = 0.5 in = 1.27 cm

CAPTION_STYLE_IDS = {
    "Caption",
    "ImageCaption",
    "TableCaption",
    "Figure",
    "CaptionedFigure",
}

# A4 dimensions in twips (printable text width = 11906 - 1985 - 1134 = 8787 twips).
A4_WIDTH = "11906"  # 21.0 cm
A4_HEIGHT = "16838"  # 29.7 cm
MARGIN_TOP = "1985"  # 3.5 cm
MARGIN_BOTTOM = "1701"  # 3.0 cm
MARGIN_LEFT = "1985"  # 3.5 cm
MARGIN_RIGHT = "1134"  # 2.0 cm
EQ_CENTER_TAB = "4393"  # center of printable text block
EQ_RIGHT_TAB = "8787"  # flush right margin of printable text block

BODY_STYLE_IDS = {
    "Normal",
    "BodyText",
    "FirstParagraph",
    "Compact",
    "TextBody",
}
NO_INDENT_STYLE_IDS = {
    "Title",
    "Subtitle",
    "Heading1",
    "Heading2",
    "Heading3",
    "Heading4",
    "Caption",
    "ImageCaption",
    "TableCaption",
    "Figure",
    "CaptionedFigure",
    "TOC1",
    "TOC2",
    "TOC3",
}
HEADING_ALL_IDS = {
    "Heading1",
    "Heading2",
    "Heading3",
    "Heading4",
    "Heading5",
    "TOCHeading",
    "Heading1Char",
    "Heading2Char",
    "Heading3Char",
    "Heading4Char",
    "Heading5Char",
}
HEADING_BOLD_IDS = {
    "Heading1",
    "Heading2",
    "Heading3",
    "Heading1Char",
    "Heading2Char",
    "Heading3Char",
}

PPR_SCHEMA_ORDER = {
    tag: idx
    for idx, tag in enumerate(
        (
            "pStyle", "keepNext", "keepLines", "pageBreakBefore", "framePr",
            "widowControl", "numPr", "suppressLineNumbers", "pBdr", "shd",
            "tabs", "suppressAutoHyphens", "kinsoku", "wordWrap", "overflowPunct",
            "topLinePunct", "autoSpaceDE", "autoSpaceDN", "bidi", "adjustRightInd",
            "snapToGrid", "spacing", "ind", "contextualSpacing", "mirrorIndents",
            "suppressOverlap", "jc", "textDirection", "textAlignment",
            "textboxTightWrap", "outlineLvl", "divId", "cnfStyle", "rPr",
            "sectPr", "pPrChange",
        )
    )
}
RPR_SCHEMA_ORDER = {
    tag: idx
    for idx, tag in enumerate(
        (
            "rStyle", "rFonts", "b", "bCs", "i", "iCs", "caps", "smallCaps",
            "strike", "dstrike", "outline", "shadow", "emboss", "imprint",
            "noProof", "snapToGrid", "vanish", "webHidden", "color", "spacing",
            "w", "kern", "position", "sz", "szCs", "highlight", "u", "effect",
            "bdr", "shd", "fitText", "vertAlign", "rtl", "cs", "em", "lang",
            "eastAsianLayout", "specVanish", "oMath", "rPrChange",
        )
    )
}
TBLPR_SCHEMA_ORDER = {
    tag: idx
    for idx, tag in enumerate(
        (
            "tblStyle", "tblpPr", "tblOverlap", "bidiVisual",
            "tblStyleRowBandSize", "tblStyleColBandSize", "tblW", "jc",
            "tblCellSpacing", "tblInd", "tblBorders", "shd", "tblLayout",
            "tblCellMar", "tblLook", "tblCaption", "tblDescription", "tblPrChange",
        )
    )
}


def sort_children_by_schema(el: ET.Element, order_map: dict[str, int]) -> None:
    children = list(el)
    children.sort(key=lambda c: order_map.get(c.tag.rsplit("}", 1)[-1], 999))
    for c in list(el):
        el.remove(c)
    for c in children:
        el.append(c)


def normalize_ooxml_order(root: ET.Element) -> None:
    """Enforce exact ECMA-376 child ordering across all w:pPr, w:rPr, and w:tblPr elements."""
    for tag, order_map in (
        (qn("pPr"), PPR_SCHEMA_ORDER),
        (qn("rPr"), RPR_SCHEMA_ORDER),
        (qn("tblPr"), TBLPR_SCHEMA_ORDER),
    ):
        for el in root.findall(".//" + tag):
            sort_children_by_schema(el, order_map)

TITLE_FRAGMENTS = (
    "CITRA:",
    "NEURO-SYMBOLIC PLATFORM",
    "AUTOMATED CITATION",
    "INTEGRITY SCORING",
    "HALLUCINATION DETECTION",
    "NỀN TẢNG NƠ-RON",
    "PHỤC VỤ CHẤM ĐIỂM",
    "CHẤM ĐIỂM TỰ ĐỘNG",
    "TÍNH TOÀN VẸN TRÍCH DẪN",
    "PHÁT HIỆN ẢO GIÁC",
    "NGUỒN TÀI LIỆU",
)


def child(parent: ET.Element, local: str, namespace: str = W) -> ET.Element:
    name = qn(local, namespace)
    found = parent.find(name)
    if found is None:
        found = ET.SubElement(parent, name)
    return found


def set_font(rpr: ET.Element, size: str = BODY_HALF_POINTS) -> None:
    fonts = child(rpr, "rFonts")
    for attr in tuple(fonts.attrib):
        local_attr = attr.rsplit("}", 1)[-1]
        if local_attr.lower().endswith("theme"):
            del fonts.attrib[attr]
    for attr in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(attr), FONT)

    child(rpr, "sz").set(qn("val"), size)
    child(rpr, "szCs").set(qn("val"), size)


def set_black(rpr: ET.Element) -> None:
    color = child(rpr, "color")
    for attr in tuple(color.attrib):
        local_attr = attr.rsplit("}", 1)[-1]
        if local_attr.lower().startswith("theme"):
            del color.attrib[attr]
    color.set(qn("val"), "000000")


def set_bold(rpr: ET.Element, enabled: bool = True) -> None:
    for tag in ("b", "bCs"):
        for node in rpr.findall(qn(tag)):
            rpr.remove(node)
    if enabled:
        ET.SubElement(rpr, qn("b"))
        ET.SubElement(rpr, qn("bCs"))


def set_spacing(ppr: ET.Element, *, before: str | None = None, after: str | None = None) -> None:
    spacing = child(ppr, "spacing")
    spacing.set(qn("line"), LINE_TWIPS)
    spacing.set(qn("lineRule"), "auto")
    if before is not None:
        spacing.set(qn("before"), before)
    if after is not None:
        spacing.set(qn("after"), after)


def set_first_line(ppr: ET.Element, twips: str | None) -> None:
    ind = child(ppr, "ind")
    if twips is None:
        ind.attrib.pop(qn("firstLine"), None)
    else:
        ind.set(qn("firstLine"), twips)
        ind.attrib.pop(qn("hanging"), None)


def style_id(paragraph: ET.Element) -> str:
    ppr = paragraph.find(qn("pPr"))
    if ppr is None:
        return ""
    pstyle = ppr.find(qn("pStyle"))
    return "" if pstyle is None else pstyle.get(qn("val"), "")


def paragraph_text(paragraph: ET.Element) -> str:
    return "".join(t.text or "" for t in paragraph.findall(".//" + qn("t"))).strip()


def has_numbering(paragraph: ET.Element) -> bool:
    ppr = paragraph.find(qn("pPr"))
    return ppr is not None and ppr.find(qn("numPr")) is not None


def make_sect_pr(*, header_rid: str, num_fmt: str | None = None, num_start: str | None = None) -> ET.Element:
    """Build a schema-valid CT_SectPr (headerReference -> pgSz -> pgMar -> pgNumType)."""
    sect_pr = ET.Element(qn("sectPr"))
    ET.SubElement(
        sect_pr,
        qn("headerReference"),
        {qn("type"): "default", qn("id", R): header_rid},
    )
    ET.SubElement(sect_pr, qn("pgSz"), {qn("w"): A4_WIDTH, qn("h"): A4_HEIGHT})
    ET.SubElement(
        sect_pr,
        qn("pgMar"),
        {
            qn("top"): MARGIN_TOP,
            qn("bottom"): MARGIN_BOTTOM,
            qn("left"): MARGIN_LEFT,
            qn("right"): MARGIN_RIGHT,
            qn("header"): "720",
            qn("footer"): "720",
            qn("gutter"): "0",
        },
    )
    if num_fmt is not None:
        attrs = {qn("fmt"): num_fmt}
        if num_start is not None:
            attrs[qn("start")] = num_start
        ET.SubElement(sect_pr, qn("pgNumType"), attrs)
    return sect_pr


def make_field_paragraph(instr: str, placeholder: str) -> ET.Element:
    """Build a native Word complex field paragraph (TOC / LOF / LOT)."""
    p = ET.Element(qn("p"))
    ppr = ET.SubElement(p, qn("pPr"))
    set_spacing(ppr, before="0", after="0")
    set_first_line(ppr, None)

    r_begin = ET.SubElement(p, qn("r"))
    ET.SubElement(r_begin, qn("fldChar"), {qn("fldCharType"): "begin", qn("dirty"): "true"})

    r_instr = ET.SubElement(p, qn("r"))
    it = ET.SubElement(r_instr, qn("instrText"), {qn("space", XML_NS): "preserve"})
    it.text = f" {instr} "

    r_sep = ET.SubElement(p, qn("r"))
    ET.SubElement(r_sep, qn("fldChar"), {qn("fldCharType"): "separate"})

    r_val = ET.SubElement(p, qn("r"))
    rpr = ET.SubElement(r_val, qn("rPr"))
    set_font(rpr, BODY_HALF_POINTS)
    ET.SubElement(rpr, qn("i"))
    ET.SubElement(r_val, qn("t")).text = placeholder

    r_end = ET.SubElement(p, qn("r"))
    ET.SubElement(r_end, qn("fldChar"), {qn("fldCharType"): "end"})
    return p


def make_page_break_paragraph() -> ET.Element:
    p = ET.Element(qn("p"))
    r = ET.SubElement(p, qn("r"))
    ET.SubElement(r, qn("br"), {qn("type"): "page"})
    return p


def patch_styles(styles: ET.Element) -> None:
    defaults = child(styles, "docDefaults")
    rpr_default = child(defaults, "rPrDefault")
    set_font(child(rpr_default, "rPr"))

    ppr_default = child(defaults, "pPrDefault")
    ppr = child(ppr_default, "pPr")
    set_spacing(ppr, before="0", after="0")

    for style in styles.findall(qn("style")):
        sid = style.get(qn("styleId"), "")
        if style.get(qn("type")) == "paragraph":
            style_ppr = child(style, "pPr")
            if sid == "Heading1":
                set_spacing(style_ppr, before="0", after="180")
                child(style_ppr, "pageBreakBefore")
                child(style_ppr, "keepNext")
            elif sid == "Heading2":
                set_spacing(style_ppr, before="180", after="100")
                child(style_ppr, "keepNext")
            elif sid in ("Heading3", "Heading4"):
                set_spacing(style_ppr, before="120", after="60")
                child(style_ppr, "keepNext")
            else:
                set_spacing(style_ppr)

            if sid in BODY_STYLE_IDS:
                set_first_line(style_ppr, FIRST_LINE_TWIPS)
            elif sid in NO_INDENT_STYLE_IDS or sid in CAPTION_STYLE_IDS:
                set_first_line(style_ppr, None)
            if sid in CAPTION_STYLE_IDS:
                child(style_ppr, "jc").set(qn("val"), "center")

        style_rpr = child(style, "rPr")
        if sid in ("Heading1", "Heading1Char"):
            style_size = CHAPTER_HALF_POINTS
        elif sid in CAPTION_STYLE_IDS:
            style_size = TABLE_HALF_POINTS
            set_bold(style_rpr, False)
            child(style_rpr, "i")
            child(style_rpr, "iCs")
        else:
            style_size = BODY_HALF_POINTS
        set_font(style_rpr, style_size)

        if sid in HEADING_ALL_IDS:
            set_black(style_rpr)
        if sid in HEADING_BOLD_IDS:
            set_bold(style_rpr, True)
        if sid in ("Heading4", "Heading4Char"):
            set_bold(style_rpr, True)

    normalize_ooxml_order(styles)


def cover_run_format(is_cover1: bool, run: ET.Element) -> tuple[str, bool]:
    """Return (half_points, is_bold) for Cover 1 (Mau 1/1E) and Cover 2 (Mau 2/2E)."""
    text = "".join(node.text or "" for node in run.findall(".//" + qn("t"))).strip()
    if not text:
        return ("28", False)
    if any(frag in text for frag in TITLE_FRAGMENTS):
        return ("48" if is_cover1 else "44", True)
    if text in (
        "GRADUATION PROJECT",
        "MAJOR: SOFTWARE ENGINEERING",
        "SOFTWARE ENGINEERING",
        "ĐỒ ÁN TỐT NGHIỆP",
        "NGÀNH: KỸ THUẬT PHẦN MỀM",
        "KỸ THUẬT PHẦN MỀM",
    ):
        return ("44" if is_cover1 else "40", True)
    # Non-bold TDTU cover metadata lines (governing body line 1 + advisor label)
    non_bold_prefixes = (
        "VIETNAM GENERAL CONFEDERATION",
        "TỔNG LIÊN ĐOÀN LAO ĐỘNG",
        "Advised by",
        "Người hướng dẫn",
        "Cán bộ hướng dẫn",
        "Under the supervision",
        "Dưới sự hướng dẫn",
        "Advisor:",
        "Giảng viên hướng dẫn:",
    )
    if any(text.startswith(p) for p in non_bold_prefixes):
        return ("28", False)
    return ("28", True)


def _merge_equation_number(eq_para: ET.Element, eq_num_label: str) -> None:
    """Convert an OMML equation paragraph into centered math + flush-right equation number."""
    # Unwrap <m:oMathPara><m:oMath>...</m:oMath></m:oMathPara> into direct <m:oMath>
    omath_nodes: list[ET.Element] = []
    for child_el in list(eq_para):
        if child_el.tag == qn("oMathPara", M):
            for om in list(child_el):
                if om.tag == qn("oMath", M):
                    omath_nodes.append(om)
            eq_para.remove(child_el)
        elif child_el.tag == qn("oMath", M):
            omath_nodes.append(child_el)
            eq_para.remove(child_el)
        elif child_el.tag != qn("pPr"):
            eq_para.remove(child_el)

    ppr = child(eq_para, "pPr")
    set_spacing(ppr, before="80", after="80")
    set_first_line(ppr, None)
    for jc in list(ppr.findall(qn("jc"))):
        ppr.remove(jc)
    for old_tabs in list(ppr.findall(qn("tabs"))):
        ppr.remove(old_tabs)
    tabs = ET.SubElement(ppr, qn("tabs"))
    ET.SubElement(tabs, qn("tab"), {qn("val"): "center", qn("pos"): EQ_CENTER_TAB})
    ET.SubElement(tabs, qn("tab"), {qn("val"): "right", qn("pos"): EQ_RIGHT_TAB})

    # Leading center tab -> OMML equation -> trailing right tab + (N.M)
    r_tab1 = ET.SubElement(eq_para, qn("r"))
    ET.SubElement(r_tab1, qn("tab"))
    for om in omath_nodes:
        eq_para.append(om)
    r_num = ET.SubElement(eq_para, qn("r"))
    rpr_num = ET.SubElement(r_num, qn("rPr"))
    set_font(rpr_num, BODY_HALF_POINTS)
    ET.SubElement(r_num, qn("tab"))
    ET.SubElement(r_num, qn("t")).text = eq_num_label


def transform_sentinels(body: ET.Element) -> None:
    """Resolve @@WORD_PAGEBREAK@@, @@WORD_SECT_*@@, @@WORD_TOC/LOF/LOT@@, and @@EQNUM:...@@."""
    children = list(body)
    i = 0
    while i < len(children):
        el = children[i]
        if el.tag != qn("p"):
            i += 1
            continue
        txt = paragraph_text(el)

        # 1. Right-aligned equation number attached to preceding OMML paragraph
        m_eq = re.fullmatch(r"@@EQNUM:(\([^)]+\))@@", txt)
        if m_eq:
            eq_label = m_eq.group(1)
            # Walk back to nearest paragraph containing m:oMath
            prev_idx = i - 1
            while prev_idx >= 0 and (
                children[prev_idx].tag != qn("p")
                or children[prev_idx].find(".//" + qn("oMath", M)) is None
            ):
                prev_idx -= 1
            if prev_idx >= 0:
                _merge_equation_number(children[prev_idx], eq_label)
            body.remove(el)
            children.pop(i)
            continue

        # 2. Word dynamic TOC / LOF / LOT fields
        if txt == "@@WORD_TOC@@":
            new_p = make_field_paragraph(
                'TOC \\o "1-3" \\h \\z \\u',
                "[Right-click -> Update Field in Word to refresh Table of Contents]",
            )
            idx = list(body).index(el)
            body.remove(el)
            body.insert(idx, new_p)
            children[i] = new_p
            i += 1
            continue

        if txt == "@@WORD_LOF@@":
            new_p = make_field_paragraph(
                'TOC \\h \\z \\t "ImageCaption,1"',
                "[Right-click -> Update Field in Word to refresh List of Figures]",
            )
            idx = list(body).index(el)
            body.remove(el)
            body.insert(idx, new_p)
            children[i] = new_p
            i += 1
            continue

        if txt == "@@WORD_LOT@@":
            new_p = make_field_paragraph(
                'TOC \\h \\z \\t "TableCaption,1"',
                "[Right-click -> Update Field in Word to refresh List of Tables]",
            )
            idx = list(body).index(el)
            body.remove(el)
            body.insert(idx, new_p)
            children[i] = new_p
            i += 1
            continue

        # 3. Section boundaries: Section 1 (empty header) -> Section 2 (lowerRoman) -> Section 3 (decimal)
        if txt == "@@WORD_SECT_ROMAN@@":
            # End of Section 1 (unnumbered frontmatter + TOC)
            p_sec = ET.Element(qn("p"))
            ppr = ET.SubElement(p_sec, qn("pPr"))
            ppr.append(make_sect_pr(header_rid="rIdTDTUEmptyHeader"))
            idx = list(body).index(el)
            body.remove(el)
            body.insert(idx, p_sec)
            children[i] = p_sec
            i += 1
            continue

        if txt == "@@WORD_SECT_ARABIC@@":
            # End of Section 2 (LOF / LOT / Abbreviations with lowerRoman i, ii, ...)
            p_sec = ET.Element(qn("p"))
            ppr = ET.SubElement(p_sec, qn("pPr"))
            ppr.append(make_sect_pr(header_rid="rIdTDTUHeader", num_fmt="lowerRoman", num_start="1"))
            idx = list(body).index(el)
            body.remove(el)
            body.insert(idx, p_sec)
            children[i] = p_sec
            i += 1
            continue

        # 4. Explicit page breaks: drop redundant breaks adjacent to sectPr, another break, or Heading1
        #    (skipping invisible bookmarkStart/bookmarkEnd elements and bookmark-only empty paragraphs emitted by Pandoc!)
        if txt == "@@WORD_PAGEBREAK@@":
            def _is_empty_spacer(node: ET.Element) -> bool:
                if node.tag in (qn("bookmarkStart"), qn("bookmarkEnd")):
                    return True
                if node.tag != qn("p"):
                    return False
                if paragraph_text(node):
                    return False
                nppr = node.find(qn("pPr"))
                if nppr is not None and nppr.find(qn("sectPr")) is not None:
                    return False
                if node.find(".//" + qn("br") + f"[@{qn('type')}='page']") is not None:
                    return False
                return node.find(".//" + qn("drawing")) is None

            prev_idx = i - 1
            while prev_idx >= 0 and _is_empty_spacer(children[prev_idx]):
                prev_idx -= 1
            prev_el = children[prev_idx] if prev_idx >= 0 else None

            next_idx = i + 1
            while next_idx < len(children) and _is_empty_spacer(children[next_idx]):
                next_idx += 1
            next_el = children[next_idx] if next_idx < len(children) else None

            skip = False
            if prev_el is not None and prev_el.tag == qn("p"):
                prev_ppr = prev_el.find(qn("pPr"))
                if (prev_ppr is not None and prev_ppr.find(qn("sectPr")) is not None) or (
                    prev_el.find(".//" + qn("br") + f"[@{qn('type')}='page']") is not None
                ):
                    skip = True
            if not skip and next_el is not None and next_el.tag == qn("p"):
                nxt_txt = paragraph_text(next_el)
                nxt_sid = style_id(next_el)
                if nxt_txt in ("@@WORD_PAGEBREAK@@", "@@WORD_SECT_ROMAN@@", "@@WORD_SECT_ARABIC@@") or nxt_sid == "Heading1":
                    skip = True
            if skip:
                body.remove(el)
                children.pop(i)
                continue
            pb_p = make_page_break_paragraph()
            idx = list(body).index(el)
            body.remove(el)
            body.insert(idx, pb_p)
            children[i] = pb_p
            i += 1
            continue

        i += 1

    # Suppress redundant pageBreakBefore on any Heading1 following a nextPage sectPr carrier (skipping bookmark spacers)
    final_children = list(body)
    for k in range(len(final_children) - 1):
        cur = final_children[k]
        cur_ppr = cur.find(qn("pPr"))
        if cur_ppr is not None and cur_ppr.find(qn("sectPr")) is not None:
            m = k + 1
            while m < len(final_children) and (
                final_children[m].tag in (qn("bookmarkStart"), qn("bookmarkEnd"))
                or (final_children[m].tag == qn("p") and not paragraph_text(final_children[m]))
            ):
                m += 1
            if m < len(final_children):
                nxt = final_children[m]
                if nxt.tag == qn("p") and style_id(nxt) == "Heading1":
                    nxt_ppr = child(nxt, "pPr")
                    child(nxt_ppr, "pageBreakBefore").set(qn("val"), "0")


def patch_document(document: ET.Element) -> None:
    body = document.find(qn("body"))
    assert body is not None

    # First resolve all custom sentinels (page breaks, sections, TOC/LOF/LOT, equation numbers)
    transform_sentinels(body)

    # Center table cells vertically
    for tc in document.findall(".//" + qn("tc")):
        tc_pr = child(tc, "tcPr")
        child(tc_pr, "vAlign").set(qn("val"), "center")

    # Separate frontmatter tables (13 pt) from body/appendix data tables (12 pt)
    front_cell_paras: set[ET.Element] = set()
    body_data_cell_paras: set[ET.Element] = set()
    frontmatter_body_els: set[ET.Element] = set()
    in_main_body = False
    for el in list(body):
        if el.tag == qn("p"):
            txt_u = paragraph_text(el).upper()
            if txt_u.startswith("CHAPTER 1") or txt_u.startswith("CHƯƠNG 1"):
                in_main_body = True
            elif not in_main_body:
                frontmatter_body_els.add(el)
        elif el.tag == qn("tbl"):
            target_set = body_data_cell_paras if in_main_body else front_cell_paras
            target_set.update(el.findall(".//" + qn("p")))

    # Identify cover paragraphs dynamically (Cover 1 before 1st page break; Cover 2 before 1st Heading1)
    cover_map: dict[ET.Element, int] = {}
    pb_count = 0
    for el in body:
        if el.tag != qn("p"):
            continue
        if el.find(".//" + qn("br") + f"[@{qn('type')}='page']") is not None:
            pb_count += 1
            if pb_count >= 2:
                break
            continue
        if style_id(el) == "Heading1":
            break
        cover_map[el] = 1 if pb_count == 0 else 2

    # Identify Abstract / Tóm tắt title & heading blocks in frontmatter (16 pt Bold Centered per Mẫu 5)
    abstract_heading_paras: set[ET.Element] = set()
    body_list = list(body)
    for idx_b, el in enumerate(body_list):
        if el not in frontmatter_body_els or el in cover_map:
            continue
        t_up = paragraph_text(el).upper()
        if t_up in ("ABSTRACT", "TÓM TẮT"):
            abstract_heading_paras.add(el)
            # Also include project title paragraph(s) immediately above ABSTRACT / TÓM TẮT
            for back in range(max(0, idx_b - 3), idx_b):
                cand = body_list[back]
                if cand in frontmatter_body_els and cand not in cover_map:
                    cu = paragraph_text(cand).upper()
                    if any(frag in cu for frag in TITLE_FRAGMENTS):
                        abstract_heading_paras.add(cand)

    for paragraph in document.findall(".//" + qn("p")):
        # Skip pure page-break or section-break carrier paragraphs
        if paragraph.find(".//" + qn("br") + f"[@{qn('type')}='page']") is not None:
            continue
        ppr_existing = paragraph.find(qn("pPr"))
        if ppr_existing is not None and ppr_existing.find(qn("sectPr")) is not None:
            continue
        # Skip already-formatted OMML equation paragraphs
        if paragraph.find(".//" + qn("oMath", M)) is not None:
            continue

        sid = style_id(paragraph)
        ppr = child(paragraph, "pPr")
        set_spacing(ppr)
        is_body_table_para = paragraph in body_data_cell_paras
        is_front_table_para = paragraph in front_cell_paras
        is_caption = sid in CAPTION_STYLE_IDS
        cover_num = cover_map.get(paragraph)
        is_abs_hdr = paragraph in abstract_heading_paras
        txt = paragraph_text(paragraph)

        is_front_date_sig = (
            paragraph in frontmatter_body_els
            and cover_num is None
            and not is_abs_hdr
            and (
                txt.startswith("Ho Chi Minh City,")
                or txt.startswith("Thành phố Hồ Chí Minh,")
                or txt.startswith("TP. Hồ Chí Minh,")
            )
        )

        if cover_num is not None or is_caption or is_abs_hdr:
            set_first_line(ppr, None)
            child(ppr, "jc").set(qn("val"), "center")
        elif is_front_date_sig:
            set_first_line(ppr, None)
            child(ppr, "jc").set(qn("val"), "right")
        elif sid == "Heading1":
            set_first_line(ppr, None)
            is_numbered_chapter = txt.upper().startswith("CHAPTER ") or txt.upper().startswith("CHƯƠNG ")
            if not is_numbered_chapter:
                child(ppr, "jc").set(qn("val"), "center")
            else:
                child(ppr, "jc").set(qn("val"), "left")
        elif is_body_table_para or is_front_table_para:
            set_first_line(ppr, None)
        elif sid in BODY_STYLE_IDS or (not sid and not has_numbering(paragraph)):
            set_first_line(ppr, FIRST_LINE_TWIPS)
        elif sid in NO_INDENT_STYLE_IDS or has_numbering(paragraph):
            set_first_line(ppr, None)

        if sid == "Heading1" or is_abs_hdr:
            size = CHAPTER_HALF_POINTS
        elif is_body_table_para or is_caption:
            size = TABLE_HALF_POINTS
        else:
            size = BODY_HALF_POINTS

        for run in paragraph.findall(".//" + qn("r")):
            run_rpr = child(run, "rPr")
            if cover_num is not None:
                c_size, c_bold = cover_run_format(cover_num == 1, run)
                set_font(run_rpr, c_size)
                set_bold(run_rpr, c_bold)
                set_black(run_rpr)
                continue
            if is_abs_hdr:
                set_bold(run_rpr, True)
                set_black(run_rpr)
                set_font(run_rpr, CHAPTER_HALF_POINTS)
                continue
            if is_caption:
                set_bold(run_rpr, False)
                child(run_rpr, "i")
                child(run_rpr, "iCs")
            if sid in ("Heading1", "Heading2", "Heading3"):
                set_bold(run_rpr, True)
                set_black(run_rpr)
            elif sid in ("Heading4", "Heading5", "TOCHeading"):
                set_black(run_rpr)
            set_font(run_rpr, size)

    # Patch the final body-level sectPr (Section 3: Arabic 1, 2, ... from Chapter 1 onward)
    final_sect_pr = body.find(qn("sectPr"))
    if final_sect_pr is not None:
        body.remove(final_sect_pr)
    body.append(make_sect_pr(header_rid="rIdTDTUHeader", num_fmt="decimal", num_start="1"))

    # Guarantee 100% ECMA-376 OOXML child ordering across entire document.xml
    normalize_ooxml_order(document)


def patch_relationships(rels: ET.Element) -> None:
    existing_ids = {rel.get("Id") for rel in rels.findall(qn("Relationship", REL))}
    if "rIdTDTUHeader" not in existing_ids:
        ET.SubElement(
            rels,
            qn("Relationship", REL),
            {
                "Id": "rIdTDTUHeader",
                "Type": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/header",
                "Target": "header1.xml",
            },
        )
    if "rIdTDTUEmptyHeader" not in existing_ids:
        ET.SubElement(
            rels,
            qn("Relationship", REL),
            {
                "Id": "rIdTDTUEmptyHeader",
                "Type": "http://schemas.openxmlformats.org/officeDocument/2006/relationships/header",
                "Target": "header2.xml",
            },
        )


def patch_content_types(content_types: ET.Element) -> None:
    existing = {ov.get("PartName") for ov in content_types.findall(qn("Override", CT))}
    for part_name in ("/word/header1.xml", "/word/header2.xml"):
        if part_name not in existing:
            ET.SubElement(
                content_types,
                qn("Override", CT),
                {
                    "PartName": part_name,
                    "ContentType": "application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml",
                },
            )


def patch_settings(settings: ET.Element) -> None:
    """Tell Microsoft Word to refresh TOC / LOF / LOT fields automatically on open."""
    uf = child(settings, "updateFields")
    uf.set(qn("val"), "true")


def make_header() -> bytes:
    header = ET.Element(qn("hdr"))
    paragraph = ET.SubElement(header, qn("p"))
    ppr = ET.SubElement(paragraph, qn("pPr"))
    ET.SubElement(ppr, qn("jc"), {qn("val"): "center"})

    field = ET.SubElement(paragraph, qn("fldSimple"), {qn("instr"): " PAGE "})
    run = ET.SubElement(field, qn("r"))
    set_font(ET.SubElement(run, qn("rPr")))
    ET.SubElement(run, qn("t")).text = "1"
    return ET.tostring(header, encoding="UTF-8", xml_declaration=True)


def make_empty_header() -> bytes:
    header = ET.Element(qn("hdr"))
    ET.SubElement(header, qn("p"))
    return ET.tostring(header, encoding="UTF-8", xml_declaration=True)


def serialize(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def format_docx(source: Path, output: Path) -> None:
    with zipfile.ZipFile(source, "r") as zin:
        entries = {name: zin.read(name) for name in zin.namelist()}

    styles = ET.fromstring(entries["word/styles.xml"])
    patch_styles(styles)
    entries["word/styles.xml"] = serialize(styles)

    document = ET.fromstring(entries["word/document.xml"])
    patch_document(document)
    entries["word/document.xml"] = serialize(document)

    if "word/settings.xml" in entries:
        settings = ET.fromstring(entries["word/settings.xml"])
        patch_settings(settings)
        entries["word/settings.xml"] = serialize(settings)

    rels_name = "word/_rels/document.xml.rels"
    rels = ET.fromstring(entries[rels_name])
    patch_relationships(rels)
    entries[rels_name] = serialize(rels)

    content_types = ET.fromstring(entries["[Content_Types].xml"])
    patch_content_types(content_types)
    entries["[Content_Types].xml"] = serialize(content_types)
    entries["word/header1.xml"] = make_header()
    entries["word/header2.xml"] = make_empty_header()

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name, data in entries.items():
            zout.writestr(name, data)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Pandoc-generated input DOCX")
    parser.add_argument("output", type=Path, help="formatted output DOCX")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.source.resolve() == args.output.resolve():
        raise SystemExit("source and output must differ (use a temporary output, then replace the source)")
    format_docx(args.source, args.output)


if __name__ == "__main__":
    main()
