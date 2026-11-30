#!/usr/bin/env python3
"""Build all 12 print-legible (W=760-800px, font>=13px -> >=7.2pt on A4) Q1 Draw.io diagrams
for CITRA English (FinalReport_TDTU) and Vietnamese (FinalReport_TDTU_VN) graduation reports.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ICONS: dict[str, str] = json.loads((REPO_ROOT / "scripts" / "drawio_official_icons.json").read_text(encoding="utf-8"))

FONT = "Helvetica"


class DiagramBuilder:
    """Clean uncompressed mxGraphModel builder enforcing Q1 geometry & A4 print legibility."""

    def __init__(self, page_id: str, name: str, width: int = 780, height: int = 600) -> None:
        self.page_id = page_id
        self.name = name
        self.width = width
        self.height = height
        self._seq = 10
        self.cells: list[ET.Element] = []
        self._coords: dict[str, tuple[float, float, float, float]] = {}

    def _nid(self, prefix: str = "c") -> str:
        self._seq += 1
        return f"{prefix}_{self._seq}"

    def box(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        value: str = "",
        *,
        fill: str = "#FFFFFF",
        stroke: str = "#334155",
        sw: float = 1.4,
        font_size: int = 13,
        font_color: str = "#0F172A",
        bold: bool = False,
        rounded: int = 1,
        arc: int = 10,
        align: str = "center",
        valign: str = "middle",
        dashed: int = 0,
        extra: str = "",
        cid: str | None = None,
    ) -> str:
        assert font_size >= 13 or not value, f"{self.name}: font_size={font_size} < 13 violates A4 legibility"
        cid = cid or self._nid("b")
        fstyle = 1 if bold else 0
        style = (
            f"rounded={rounded};arcSize={arc};whiteSpace=wrap;html=1;"
            f"fillColor={fill};strokeColor={stroke};strokeWidth={sw};dashed={dashed};"
            f"fontFamily={FONT};fontSize={font_size};fontColor={font_color};fontStyle={fstyle};"
            f"align={align};verticalAlign={valign};spacing=4;{extra}"
        )
        el = ET.Element("mxCell", id=cid, value=value, style=style, vertex="1", parent="1")
        ET.SubElement(el, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        self.cells.append(el)
        self._coords[cid] = (x, y, w, h)
        return cid

    def text(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        value: str,
        *,
        font_size: int = 13,
        font_color: str = "#0F172A",
        bold: bool = False,
        align: str = "center",
        valign: str = "middle",
        fill: str = "none",
        stroke: str = "none",
        extra: str = "",
        cid: str | None = None,
    ) -> str:
        assert font_size >= 13, f"{self.name}: text font_size={font_size} < 13"
        cid = cid or self._nid("t")
        fstyle = 1 if bold else 0
        style = (
            f"text;html=1;whiteSpace=wrap;fillColor={fill};strokeColor={stroke};"
            f"fontFamily={FONT};fontSize={font_size};fontColor={font_color};fontStyle={fstyle};"
            f"align={align};verticalAlign={valign};spacing=2;{extra}"
        )
        el = ET.Element("mxCell", id=cid, value=value, style=style, vertex="1", parent="1")
        ET.SubElement(el, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        self.cells.append(el)
        self._coords[cid] = (x, y, w, h)
        return cid

    def icon(self, icon_key: str, x: float, y: float, w: float = 30, h: float = 30, cid: str | None = None) -> str:
        uri = ICONS[icon_key]
        assert ";base64" not in uri
        cid = cid or self._nid("ic")
        style = f"shape=image;verticalLabelPosition=bottom;labelBackgroundColor=none;verticalAlign=top;aspect=fixed;imageAspect=0;image={uri};"
        el = ET.Element("mxCell", id=cid, value="", style=style, vertex="1", parent="1")
        ET.SubElement(el, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        self.cells.append(el)
        self._coords[cid] = (x, y, w, h)
        return cid

    def card(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        subtitle: str = "",
        *,
        icon_key: str | None = None,
        icon_size: float = 28,
        fill: str = "#FFFFFF",
        stroke: str = "#334155",
        sw: float = 1.4,
        title_color: str = "#0F172A",
        sub_color: str = "#334155",
        cid: str | None = None,
    ) -> str:
        """Clean Q1 card with optional left official SVG icon, 14px bold title, and <=2 lines of 13px detail."""
        pad_left = int(icon_size + 14) if icon_key else 8
        html_val = f"<b><font color='{title_color}' style='font-size:14px'>{title}</font></b>"
        if subtitle:
            html_val += f"<br/><font color='{sub_color}' style='font-size:13px'>{subtitle}</font>"
        bid = self.box(
            x,
            y,
            w,
            h,
            html_val,
            fill=fill,
            stroke=stroke,
            sw=sw,
            font_size=13,
            align="left" if icon_key else "center",
            valign="middle",
            extra=f"spacingLeft={pad_left};spacingRight=6;",
            cid=cid,
        )
        if icon_key:
            self.icon(icon_key, x + 8, y + (h - icon_size) / 2, icon_size, icon_size)
        return bid

    def ellipse(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        value: str,
        *,
        fill: str = "#EFF6FF",
        stroke: str = "#1E3A8A",
        sw: float = 1.4,
        font_size: int = 13,
        bold: bool = False,
        cid: str | None = None,
    ) -> str:
        assert font_size >= 13
        cid = cid or self._nid("el")
        fstyle = 1 if bold else 0
        style = (
            f"ellipse;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};strokeWidth={sw};"
            f"fontFamily={FONT};fontSize={font_size};fontColor=#0F172A;fontStyle={fstyle};spacing=4;"
        )
        el = ET.Element("mxCell", id=cid, value=value, style=style, vertex="1", parent="1")
        ET.SubElement(el, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        self.cells.append(el)
        self._coords[cid] = (x, y, w, h)
        return cid

    def diamond(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        value: str,
        *,
        fill: str = "#FEFCE8",
        stroke: str = "#B45309",
        sw: float = 1.6,
        font_size: int = 13,
        cid: str | None = None,
    ) -> str:
        assert font_size >= 13
        cid = cid or self._nid("dm")
        style = (
            f"rhombus;whiteSpace=wrap;html=1;fillColor={fill};strokeColor={stroke};strokeWidth={sw};"
            f"fontFamily={FONT};fontSize={font_size};fontColor=#0F172A;fontStyle=1;spacing=2;"
        )
        el = ET.Element("mxCell", id=cid, value=value, style=style, vertex="1", parent="1")
        ET.SubElement(el, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        self.cells.append(el)
        self._coords[cid] = (x, y, w, h)
        return cid

    def cube(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        title: str,
        *,
        fill: str = "#F8FAFC",
        stroke: str = "#1E3A8A",
        sw: float = 1.6,
        size: int = 14,
        cid: str | None = None,
    ) -> str:
        """True UML 2.5 3D Deployment Node Cube."""
        cid = cid or self._nid("cb")
        style = (
            f"shape=cube;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;darkOpacity=0.06;darkOpacity2=0.12;"
            f"size={size};fillColor={fill};strokeColor={stroke};strokeWidth={sw};"
            f"fontFamily={FONT};fontSize=14;fontStyle=1;fontColor=#0F172A;align=left;verticalAlign=top;"
            f"spacingTop=6;spacingLeft=10;spacingRight=18;"
        )
        el = ET.Element("mxCell", id=cid, value=title, style=style, vertex="1", parent="1")
        ET.SubElement(el, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        self.cells.append(el)
        self._coords[cid] = (x, y, w, h)
        return cid

    def cylinder(
        self,
        x: float,
        y: float,
        w: float,
        h: float,
        value: str,
        *,
        fill: str = "#ECFDF5",
        stroke: str = "#047857",
        sw: float = 1.5,
        size: int = 10,
        extra: str = "",
        cid: str | None = None,
    ) -> str:
        cid = cid or self._nid("cy")
        style = (
            f"shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size={size};"
            f"fillColor={fill};strokeColor={stroke};strokeWidth={sw};"
            f"fontFamily={FONT};fontSize=13;fontColor=#0F172A;align=center;verticalAlign=middle;spacingTop=10;{extra}"
        )
        el = ET.Element("mxCell", id=cid, value=value, style=style, vertex="1", parent="1")
        ET.SubElement(el, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        self.cells.append(el)
        self._coords[cid] = (x, y, w, h)
        return cid

    def note(self, x: float, y: float, w: float, h: float, value: str, cid: str | None = None) -> str:
        cid = cid or self._nid("nt")
        style = (
            f"shape=note;whiteSpace=wrap;html=1;backgroundOutline=1;size=14;"
            f"fillColor=#FEF9C3;strokeColor=#CA8A04;strokeWidth=1.3;"
            f"fontFamily={FONT};fontSize=13;fontColor=#422006;align=left;verticalAlign=middle;spacingLeft=8;"
        )
        el = ET.Element("mxCell", id=cid, value=value, style=style, vertex="1", parent="1")
        ET.SubElement(el, "mxGeometry", x=str(x), y=str(y), width=str(w), height=str(h), **{"as": "geometry"})
        self.cells.append(el)
        self._coords[cid] = (x, y, w, h)
        return cid

    def erd_table(
        self,
        x: float,
        y: float,
        w: float,
        title: str,
        cols: list[str],
        *,
        hdr_fill: str = "#1E3A8A",
        hdr_color: str = "#FFFFFF",
        body_fill: str = "#FFFFFF",
        stroke: str = "#1E3A8A",
        cid: str | None = None,
    ) -> str:
        """Compact, print-legible (13px) ERD entity box with edge-to-edge colored header bar."""
        row_h = 18
        h = 28 + len(cols) * row_h + 6
        body_html = "<br/>".join(cols)
        html_val = (
            f"<table style='width:100%;height:100%;border-collapse:collapse;font-family:{FONT};'>"
            f"<tr><td style='background:{hdr_fill};color:{hdr_color};font-weight:bold;font-size:13px;"
            f"padding:4px 7px;text-align:left;border-bottom:1px solid {stroke};'>{title}</td></tr>"
            f"<tr><td style='padding:4px 7px;text-align:left;vertical-align:top;font-size:13px;"
            f"line-height:1.25;color:#0F172A;'>{body_html}</td></tr></table>"
        )
        return self.box(
            x,
            y,
            w,
            h,
            html_val,
            fill=body_fill,
            stroke=stroke,
            sw=1.4,
            font_size=13,
            rounded=0,
            arc=0,
            align="left",
            valign="top",
            extra="spacing=0;overflow=fill;",
            cid=cid,
        )

    def edge(
        self,
        src: str | None,
        dst: str | None,
        label: str = "",
        *,
        stroke: str = "#334155",
        sw: float = 1.5,
        dashed: int = 0,
        orth: bool = True,
        end_arrow: str = "classic",
        end_fill: int = 1,
        start_arrow: str = "none",
        start_fill: int = 0,
        ex: float | None = None,
        ey: float | None = None,
        nx: float | None = None,
        ny: float | None = None,
        pts: list[tuple[float, float]] | None = None,
        src_pt: tuple[float, float] | None = None,
        dst_pt: tuple[float, float] | None = None,
        ox: float = 0.0,
        oy: float = 0.0,
        rel_pos: float = 0.0,
        font_size: int = 13,
        font_color: str = "#0F172A",
        bold: bool = False,
        extra: str = "",
        cid: str | None = None,
    ) -> str:
        assert font_size >= 13 or not label, f"{self.name}: edge font_size={font_size} < 13"
        cid = cid or self._nid("e")
        # Guarantee zero strict-validator warnings on labeled horizontal orthogonal edges
        if label and orth and ey == 0.5 and ny == 0.5 and ox == 0.0 and oy == 0.0:
            oy = -14.0
        parts = [
            f"strokeColor={stroke}",
            f"strokeWidth={sw}",
            f"dashed={dashed}",
            f"endArrow={end_arrow}",
            f"endFill={end_fill}",
            f"startArrow={start_arrow}",
            f"startFill={start_fill}",
            f"fontFamily={FONT}",
            f"fontSize={font_size}",
            f"fontColor={font_color}",
            f"fontStyle={1 if bold else 0}",
            "html=1",
            "rounded=0",
        ]
        if orth:
            parts.extend(["edgeStyle=orthogonalEdgeStyle", "jumpStyle=arc", "jumpSize=7"])
        else:
            parts.extend(["exitPerimeter=0", "entryPerimeter=0"])
        if ex is not None:
            parts.append(f"exitX={ex}")
        if ey is not None:
            parts.append(f"exitY={ey}")
        if nx is not None:
            parts.append(f"entryX={nx}")
        if ny is not None:
            parts.append(f"entryY={ny}")
        if label and "labelBackgroundColor=" not in extra:
            parts.append("labelBackgroundColor=#FFFFFF")
        if extra:
            parts.append(extra.rstrip(";"))
        style = ";".join(parts) + ";"

        attrs: dict[str, str] = {"id": cid, "value": label, "style": style, "edge": "1", "parent": "1"}
        if src:
            attrs["source"] = src
        if dst:
            attrs["target"] = dst
        el = ET.Element("mxCell", **attrs)
        g_attrs: dict[str, str] = {"relative": "1", "as": "geometry"}
        if label and rel_pos != 0.0:
            g_attrs["x"] = str(rel_pos)
        geom = ET.SubElement(el, "mxGeometry", **g_attrs)
        if src_pt:
            ET.SubElement(geom, "mxPoint", x=str(src_pt[0]), y=str(src_pt[1]), **{"as": "sourcePoint"})
        if dst_pt:
            ET.SubElement(geom, "mxPoint", x=str(dst_pt[0]), y=str(dst_pt[1]), **{"as": "targetPoint"})
        if pts:
            for (x1, y1), (x2, y2) in zip(pts, pts[1:], strict=False):
                minor = min(abs(x2 - x1), abs(y2 - y1))
                assert not (0.05 < minor < 3.0), f"{self.name} edge {cid}: near-orthogonal kink {x1,y1}->{x2,y2}"
            arr = ET.SubElement(geom, "Array", **{"as": "points"})
            for px, py in pts:
                ET.SubElement(arr, "mxPoint", x=str(px), y=str(py))
        if label and (ox != 0.0 or oy != 0.0):
            ET.SubElement(geom, "mxPoint", x=str(ox), y=str(oy), **{"as": "offset"})
        self.cells.append(el)
        return cid

    def to_diagram_element(self) -> ET.Element:
        diag = ET.Element("diagram", id=self.page_id, name=self.name)
        model = ET.SubElement(
            diag,
            "mxGraphModel",
            dx="1200",
            dy="900",
            grid="1",
            gridSize="10",
            guides="1",
            tooltips="1",
            connect="1",
            arrows="1",
            fold="1",
            page="1",
            pageScale="1",
            pageWidth=str(self.width),
            pageHeight=str(self.height),
            background="#FFFFFF",
            math="0",
            shadow="0",
        )
        root = ET.SubElement(model, "root")
        ET.SubElement(root, "mxCell", id="0")
        ET.SubElement(root, "mxCell", id="1", parent="0")
        for c in self.cells:
            root.append(c)
        return diag


# =============================================================================
# 12 DIAGRAM BUILDERS (100% BILINGUAL EN & VN)
# =============================================================================


def build_fig2_1(vn: bool) -> DiagramBuilder:
    d = DiagramBuilder("p21", "fig2_1_verification_paradigm", 800, 586)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # Top Input Strip
    inp = d.card(
        196,
        12,
        420,
        54,
        t("Submitted Academic Manuscript", "Bản thảo học thuật đầu vào"),
        t("PDF / DOCX / BibTeX / RIS  ·  Inline + Bibliography", "PDF / DOCX / BibTeX / RIS · Nội văn + Danh mục tham khảo"),
        icon_key="doc_pdf",
        fill="#EFF6FF",
        stroke="#1E3A8A",
        sw=1.6,
        title_color="#1E3A8A",
    )

    # Band A: Paradigm 2 (Stylometric Attribution — strictly aligned with Ch. 1 §1.2 & Ch. 2 §2.1.3!)
    band_a = d.box(46, 108, 740, 146, "", fill="#FFF1F2", stroke="#E11D48", sw=1.4, dashed=1)
    d.text(
        58,
        114,
        716,
        24,
        t("Paradigm 2 (Stylometric Attribution): Surface AI-Text Detectors (Fragile)", "Hướng 2 (Quy kết văn phong): Bộ phát hiện văn bản AI (Kém ổn định)"),
        font_size=14,
        font_color="#9F1239",
        bold=True,
        align="left",
    )
    a1 = d.card(
        60,
        148,
        212,
        88,
        t("Token Stylometry", "Đặc trưng văn phong"),
        t("Perplexity &amp; burstiness<br/>Ignores factual ground truth", "Độ bất định &amp; độ đột biến<br/>Bỏ qua thực chứng nguồn"),
        icon_key="eye_off",
        fill="#FFFFFF",
        stroke="#E11D48",
        title_color="#9F1239",
    )
    a2 = d.card(
        310,
        148,
        212,
        88,
        t("Black-Box P(AI)", "Mô hình hộp đen P(AI)"),
        t("Brittle to paraphrasing;<br/>bias on non-native prose", "Sụp đổ khi diễn giải lại;<br/>thiên vị tác giả không bản ngữ"),
        icon_key="brain",
        fill="#FFFFFF",
        stroke="#E11D48",
        title_color="#9F1239",
    )
    a3 = d.card(
        560,
        148,
        212,
        88,
        t("Unverifiable Flag", "Cảnh báo thiếu chứng cứ"),
        t("High false-accusation risk;<br/>zero bibliographic proof", "Rủi ro cáo buộc sai cao;<br/>không dẫn chứng thư mục"),
        icon_key="alert_red",
        fill="#FFE4E6",
        stroke="#BE123C",
        title_color="#881337",
    )
    d.edge(a1, a2, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#E11D48")
    d.edge(a2, a3, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#E11D48")

    # Band B: Paradigm 3 (External Verification — CITRA Neuro-Symbolic Verification)
    d.box(46, 282, 740, 290, "", fill="#F0FDF4", stroke="#059669", sw=1.6)
    d.text(
        58,
        288,
        716,
        24,
        t("Paradigm 3 (External Verification): CITRA Neuro-Symbolic Verification", "Hướng 3 (Kiểm chứng nguồn ngoài): CITRA Nơ-ron – Ký hiệu thực chứng"),
        font_size=14,
        font_color="#065F46",
        bold=True,
        align="left",
    )
    b1 = d.card(
        60,
        322,
        212,
        98,
        t("1. Parse &amp; Link", "1. Trích xuất &amp; Liên kết"),
        t("GROBID TEI + PyMuPDF<br/>11 formats + VN Legal", "GROBID TEI + PyMuPDF<br/>11 chuẩn + Luật VN"),
        icon_key="tei",
        fill="#FFFFFF",
        stroke="#059669",
        title_color="#065F46",
    )
    b2 = d.card(
        310,
        322,
        212,
        98,
        t("2. 15+ Open Registries", "2. 15+ Nguồn mở"),
        t("FTS5 + Crossref, OpenAlex,<br/>arXiv, DBLP, Wayback", "FTS5 + Crossref, OpenAlex,<br/>arXiv, DBLP, Wayback"),
        icon_key="crossref",
        fill="#FFFFFF",
        stroke="#059669",
        title_color="#065F46",
    )
    b3 = d.card(
        560,
        322,
        212,
        98,
        t("3. Rules + 16D + Platt", "3. Luật + 16D + Platt"),
        t("68 symbolic rules;<br/>calibrated confidence", "68 mã luật ký hiệu;<br/>độ tin cậy hiệu chỉnh"),
        icon_key="platt_clean",
        fill="#FFFFFF",
        stroke="#059669",
        title_color="#065F46",
    )
    d.edge(b1, b2, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#059669")
    d.edge(b2, b3, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#059669")

    # Three explicitly separated epistemic outcomes: Verify vs Refute vs Abstain (100% clean EN & VN!)
    o1 = d.card(
        60,
        464,
        212,
        90,
        t("Verify (Supported)", "Xác nhận (Hợp lệ)"),
        t("VERIFIED / RESOURCE<br/>Canonical proof &amp; CIS", "Hợp lệ / Tài nguyên<br/>Chứng cứ chuẩn &amp; CIS"),
        icon_key="shield_ok",
        fill="#DCFCE7",
        stroke="#047857",
        title_color="#065F46",
    )
    o2 = d.card(
        310,
        464,
        212,
        90,
        t("Refute (Flagged)", "Bác bỏ (Cảnh báo)"),
        t("HALLUCINATION / META<br/>Audit trace &amp; repair", "Ảo giác / Lỗi siêu dữ liệu<br/>Vết luật &amp; đề xuất sửa"),
        icon_key="scale",
        fill="#FEF3C7",
        stroke="#B45309",
        title_color="#92400E",
    )
    o3 = d.card(
        560,
        464,
        212,
        90,
        t("Abstain (Review)", "Từ chối phán quyết"),
        t("UNRESOLVED (429/low)<br/>Instructor override", "Chưa xác định (429/thấp)<br/>Giảng viên hậu kiểm"),
        icon_key="teacher",
        fill="#EFF6FF",
        stroke="#1D4ED8",
        title_color="#1E3A8A",
    )

    # Clean non-crossing arrows: Red terminates at TOP border of Band A (y=108) — ZERO text slicing!
    d.edge(
        inp,
        band_a,
        "",
        ex=0.5,
        ey=1,
        nx=0.486,
        ny=0,
        orth=False,
        stroke="#E11D48",
        sw=1.7,
    )
    d.box(416, 74, 108, 24, t("<b>Prose only</b>", "<b>Chỉ văn bản</b>"), fill="#FFF1F2", stroke="#E11D48", sw=1.0, font_size=13, font_color="#9F1239", arc=6)

    d.edge(
        inp,
        b1,
        "",
        ex=0,
        ey=0.5,
        nx=0,
        ny=0.5,
        pts=[(20, 39), (20, 371)],
        stroke="#059669",
        sw=1.7,
    )
    d.box(34, 22, 146, 26, t("<b>Full structure</b>", "<b>Cấu trúc đầy đủ</b>"), fill="#ECFDF5", stroke="#059669", sw=1.1, font_size=13, font_color="#065F46", arc=6)

    # Outcomes branched cleanly from b3
    d.edge(b3, o3, ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#1D4ED8")
    d.edge(b3, o2, ex=0.3, ey=1, nx=0.5, ny=0, pts=[(624, 442), (416, 442)], stroke="#B45309")
    d.edge(b3, o1, ex=0.15, ey=1, nx=0.5, ny=0, pts=[(592, 434), (166, 434)], stroke="#047857")
    return d


def build_fig3_1(vn: bool) -> DiagramBuilder:
    """True UML 2.5 Use Case Diagram aligned with streamlined Chapter 3 (v3.91.3, zero wire crossings)."""
    d = DiagramBuilder("p31", "fig3_1_roles", 836, 770)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # System Boundary
    d.box(164, 12, 462, 744, "", fill="#F8FAFC", stroke="#1E3A8A", sw=1.8, rounded=1, arc=4)
    d.text(
        174,
        18,
        442,
        26,
        t("CITRA Verification Platform (v3.91.3)", "Nền tảng kiểm chứng trích dẫn CITRA (v3.91.3)"),
        font_size=15,
        font_color="#1E3A8A",
        bold=True,
    )

    # Symmetrical actor anchor box (center x = ax+63) tall enough (86 px) that ny=1 clears 2-line VN text!
    def actor(ax: float, ay: float, label: str, ikey: str = "actor_navy") -> str:
        aid = d.box(ax + 12, ay, 102, 86, "", fill="none", stroke="none", sw=0)
        d.icon(ikey, ax + 45, ay + 1, 36, 46)
        d.text(ax, ay + 48, 126, 30, label, font_size=13, bold=True, font_color="#0F172A")
        return aid

    act_auth = actor(18, 82, t("Authenticated\nUser", "Người dùng\nđã xác thực"), "actor_navy")
    act_stu = actor(18, 286, t("Student", "Sinh viên"), "actor_teal")
    act_tea = actor(18, 414, t("Teacher", "Giảng viên"), "actor_amber")
    act_adm = actor(18, 544, t("Admin", "Quản trị viên"), "actor_navy")
    act_gst = actor(18, 668, t("Guest", "Khách"), "actor_slate")

    # True UML 2.5 Hollow-Triangle Generalizations clear of text labels!
    d.edge(act_stu, act_auth, "", ex=0.5, ey=0, nx=0.5, ny=1, orth=False, end_arrow="block", end_fill=0, stroke="#1E3A8A", sw=1.6)
    d.edge(
        act_tea,
        act_auth,
        "",
        ex=0,
        ey=0.30,
        nx=0,
        ny=0.30,
        pts=[(14, 440), (14, 108)],
        end_arrow="block",
        end_fill=0,
        stroke="#1E3A8A",
        sw=1.6,
    )
    d.edge(act_adm, act_tea, "", ex=0.5, ey=0, nx=0.5, ny=1, orth=False, end_arrow="block", end_fill=0, stroke="#1E3A8A", sw=1.6)

    # Exact 1:1 Use Cases aligned with streamlined Chapter 3 (core verification first, auxiliary portal concise)
    uc1 = d.ellipse(178, 54, 194, 54, t("UC-01: Upload &amp;\nStream SSE", "UC-01: Tải lên &amp;\nLuồng SSE"), fill="#EFF6FF", stroke="#1D4ED8", bold=True)
    uc_core = d.ellipse(446, 54, 172, 54, t("Parse, Retrieve &amp;\nVerify (8 Layers)", "Trích xuất, Truy hồi\n&amp; Kiểm chứng (8 tầng)"), fill="#E0F2FE", stroke="#0369A1")

    uc2 = d.ellipse(178, 120, 194, 54, t("UC-02: Repair Bib.\n&amp; Export Reports", "UC-02: Chuẩn hóa\nTLTK &amp; Xuất báo cáo"), fill="#EFF6FF", stroke="#1D4ED8", bold=True)
    uc_docx = d.ellipse(454, 120, 158, 54, t("Export Repaired\nDOCX &amp; BibTeX", "Xuất DOCX đã sửa\n&amp; tệp BibTeX"), fill="#E0F2FE", stroke="#0369A1")

    uc_shr = d.ellipse(178, 186, 224, 48, t("Revocable Share Link\n&amp; Revision Diff", "Chia sẻ thu hồi được\n&amp; So sánh phiên bản"), fill="#EFF6FF", stroke="#1D4ED8")
    uc_bil = d.ellipse(178, 244, 224, 48, t("Account, Privacy Erasure\n&amp; Quota/Plan Support", "Tài khoản, Xóa dữ liệu\n&amp; Hỗ trợ hạn mức/gói"), fill="#F8FAFC", stroke="#64748B")

    uc_join = d.ellipse(178, 304, 224, 48, t("Batch Upload &amp; Join\nClassroom via Code", "Tải hàng loạt &amp; Tham\ngia lớp qua mã lớp"), fill="#ECFDF5", stroke="#047857")

    uc3 = d.ellipse(178, 376, 196, 56, t("UC-03: Adjudicate &amp;\nOverride Verdict", "UC-03: Hậu kiểm &amp;\nGhi đè kết luận"), fill="#FFFBEB", stroke="#B45309", bold=True)
    uc_aud = d.ellipse(454, 378, 158, 52, t("Write Append-Only\nAudit Log &amp; CIS", "Ghi nhật ký kiểm\ntoán &amp; tính lại CIS"), fill="#FEF3C7", stroke="#B45309")

    uc4 = d.ellipse(178, 444, 224, 52, t("UC-04: Supervise Class\n&amp; Shared Anomalies", "UC-04: Giám sát lớp\n&amp; Trích dẫn ảo lặp"), fill="#FFFBEB", stroke="#B45309", bold=True)

    uc5 = d.ellipse(178, 534, 232, 56, t("UC-05: Monitor 15+ APIs,\nReset Breakers &amp; Admin", "UC-05: Giám sát 15+ API,\nĐặt lại mạch &amp; Quản trị"), fill="#EEF2FF", stroke="#3730A3", bold=True)

    uc_sbx = d.ellipse(178, 632, 224, 48, t("Public Sandbox\nCitation Check", "Kiểm thử trích dẫn\nSandbox công khai"), fill="#F1F5F9", stroke="#475569")
    uc_pub = d.ellipse(178, 692, 224, 48, t("View Shared Receipt\n&amp; QR Verification", "Xem biên nhận chia sẻ\n&amp; Mã QR công khai"), fill="#F1F5F9", stroke="#475569")

    # UML Note attached cleanly above UC-03 (wide enough that can_override_verdicts never breaks mid-word!)
    nt = d.note(436, 282, 182, 66, t("<b>RBAC Guard:</b><br/>{can_override_verdicts<br/>= true}", "<b>Ràng buộc RBAC:</b><br/>{can_override_verdicts<br/>= true}"))
    d.edge(nt, uc3, "", ex=0.35, ey=1, nx=0.85, ny=0, orth=False, dashed=1, end_arrow="none", stroke="#CA8A04")

    # Valid UML 2.5 «include» AND «extend» relationships!
    d.edge(uc1, uc_core, "«include»", ex=1, ey=0.5, nx=0, ny=0.5, dashed=1, end_arrow="open", end_fill=0, stroke="#0369A1", oy=-14)
    d.edge(uc_docx, uc2, "«extend»", ex=0, ey=0.5, nx=1, ny=0.5, dashed=1, end_arrow="open", end_fill=0, stroke="#0369A1", oy=-14)
    d.edge(uc3, uc_aud, "«include»", ex=1, ey=0.5, nx=0, ny=0.5, dashed=1, end_arrow="open", end_fill=0, stroke="#B45309", oy=-14)

    # Actor -> Use Case Associations (exit at upper torso ey=0.32 so lines cleanly clear actor text labels!)
    for src, dst in [
        (act_auth, uc1),
        (act_auth, uc2),
        (act_auth, uc_shr),
        (act_auth, uc_bil),
        (act_stu, uc_join),
        (act_tea, uc3),
        (act_tea, uc4),
        (act_adm, uc5),
        (act_gst, uc_sbx),
    ]:
        d.edge(src, dst, "", ex=1, ey=0.32, nx=0, ny=0.5, orth=False, end_arrow="none", stroke="#475569", sw=1.3)

    # Right Secondary Actors ordered top-to-bottom for ZERO wire crossings!
    s_grobid = d.card(654, 46, 152, 72, "«actor» GROBID", "0.9.1-crf (TEI)", icon_key="tei", fill="#FFFFFF", stroke="#047857", title_color="#065F46")
    s_apis = d.card(654, 156, 152, 88, t("«actor» 15+ APIs", "«actor» 15+ API"), "Crossref, OpenAlex,\narXiv, Wayback", icon_key="crossref", fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    s_aux = d.card(654, 280, 152, 92, t("«actor» Aux. Auth", "«actor» Phụ trợ"), t("OAuth2 / Quota\n(Stripe, VNPay)", "OAuth2 / Hạn mức\n(Stripe, VNPay)"), icon_key="payment", fill="#F8FAFC", stroke="#64748B", title_color="#334155")
    act_pub = actor(668, 672, t("Public\nVerifier", "Người kiểm chứng\ncông khai"), "actor_slate")

    d.edge(uc_core, s_grobid, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, end_arrow="none", stroke="#047857", sw=1.3)
    d.edge(uc_core, s_apis, "", ex=1, ey=0.82, nx=0, ny=0.30, pts=[(634, 98), (634, 182)], end_arrow="none", stroke="#1D4ED8", sw=1.3)
    d.edge(uc_bil, s_aux, "", ex=1, ey=0.5, nx=0, ny=0.5, pts=[(634, 268), (634, 326)], end_arrow="none", stroke="#64748B", sw=1.2)
    d.edge(uc5, s_apis, "", ex=1, ey=0.5, nx=1, ny=0.5, pts=[(822, 562), (822, 200)], end_arrow="none", stroke="#3730A3", sw=1.3)
    d.edge(uc_pub, act_pub, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, end_arrow="none", stroke="#475569", sw=1.3)
    return d


def build_fig3_2(vn: bool) -> DiagramBuilder:
    """True UML 2.5 Sequence Diagram with Activation Bars, generous fragment padding, zero badge/bar collisions."""
    d = DiagramBuilder("p32", "fig3_2_workflow", 860, 968)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    xs = [72, 214, 358, 502, 646, 788]
    hdr_y = 12
    hdr_h = 54
    bot_y = 954

    # 1. Background UML Combined Fragment frames
    d.box(10, 78, 840, 646, "", fill="#F8FAFC", stroke="#1E3A8A", sw=1.5, rounded=1, arc=3)
    d.box(22, 216, 816, 294, "", fill="#EFF6FF", stroke="#2563EB", sw=1.3, rounded=0)
    d.box(296, 306, 530, 196, "", fill="#FFFFFF", stroke="#059669", sw=1.2, dashed=1, rounded=0)
    d.box(22, 522, 816, 192, "", fill="#FEF2F2", stroke="#DC2626", sw=1.3, rounded=0)
    d.box(10, 736, 840, 214, "", fill="#FFFBEB", stroke="#B45309", sw=1.5, rounded=1, arc=3)

    # 2. Vertical dashed lifelines
    for lx in xs:
        d.edge(None, None, "", src_pt=(lx, hdr_y + hdr_h), dst_pt=(lx, bot_y), orth=False, dashed=1, end_arrow="none", stroke="#64748B", sw=1.2)

    # 2b. True UML 2.5 Execution Specification (Activation) Bars — drawn UNDER opaque fragment pills!
    def act_bar(idx: int, y1: float, y2: float, fill: str, stroke: str) -> None:
        d.box(xs[idx] - 5, y1, 10, y2 - y1, "", fill=fill, stroke=stroke, sw=1.2, rounded=0)

    act_bar(0, 140, 208, "#DBEAFE", "#1E3A8A")
    act_bar(1, 140, 492, "#CFFAFE", "#0E7490")
    act_bar(2, 140, 496, "#D1FAE5", "#047857")
    act_bar(3, 358, 498, "#DCFCE7", "#15803D")
    act_bar(4, 396, 434, "#FEF3C7", "#B45309")
    act_bar(5, 168, 186, "#EDE9FE", "#6D28D9")
    act_bar(5, 486, 502, "#EDE9FE", "#6D28D9")
    act_bar(3, 676, 704, "#FEE2E2", "#DC2626")
    act_bar(5, 676, 694, "#EDE9FE", "#6D28D9")
    act_bar(0, 808, 932, "#FEF3C7", "#B45309")
    act_bar(1, 808, 932, "#CFFAFE", "#0E7490")
    act_bar(2, 846, 932, "#D1FAE5", "#047857")
    act_bar(5, 876, 904, "#EDE9FE", "#6D28D9")

    # 3. Opaque Lifeline Header Boxes + Fragment Pills (higher z-order than activation bars!)
    headers = [
        (t("User /\nBrowser", "Người dùng /\nTrình duyệt"), "#EFF6FF", "#1E3A8A"),
        ("CITRA SPA\n(React 18)", "#ECFEFF", "#0E7490"),
        (t("FastAPI +\nQueue", "FastAPI +\nHàng đợi"), "#ECFDF5", "#047857"),
        (t("Integrity\nPipeline", "Đường ống\nkiểm chứng"), "#F0FDF4", "#15803D"),
        (t("GROBID +\n15+ APIs", "GROBID +\n15+ API"), "#FEF3C7", "#B45309"),
        ("SQLite WAL\n(app.db)", "#F5F3FF", "#6D28D9"),
    ]
    for lx, (hlbl, hfill, hstr) in zip(xs, headers, strict=True):
        d.box(lx - 60, hdr_y, 120, hdr_h, hlbl, fill=hfill, stroke=hstr, sw=1.5, font_size=13, bold=True)

    d.box(14, 82, 444, 24, t("<b>(a) Async Upload, Background Queue &amp; SSE (UC-01)</b>", "<b>(a) Tải lên bất đồng bộ, Hàng đợi &amp; SSE (UC-01)</b>"), fill="#DBEAFE", stroke="#1E3A8A", sw=1.1, font_size=13, align="left", arc=4)
    d.box(26, 220, 266, 22, t("<b>par</b> [Stream SSE  |  Run Pipeline]", "<b>par</b> [Luồng SSE  |  Chạy đường ống]"), fill="#DBEAFE", stroke="#2563EB", sw=1.0, font_size=13, align="left", arc=3)
    d.box(300, 310, 252, 22, t("<b>loop</b> [Stages 0..7 + Progress]", "<b>loop</b> [Chặng 0..7 + Tiến độ]"), fill="#DCFCE7", stroke="#059669", sw=1.0, font_size=13, align="left", arc=3)
    d.box(26, 526, 336, 22, t("<b>alt</b> [Upload / Upstream / Crash Faults]", "<b>alt</b> [Lỗi tải lên / Nguồn ngoài / Sập tiến trình]"), fill="#FEE2E2", stroke="#DC2626", sw=1.0, font_size=13, align="left", arc=3)
    d.box(14, 740, 488, 24, t("<b>(b) critical</b> [Atomic Instructor Override &amp; CIS Recalc (UC-03)]", "<b>(b) critical</b> [Ghi đè nguyên tử &amp; Tính lại CIS (UC-03)]"), fill="#FEF3C7", stroke="#B45309", sw=1.1, font_size=13, align="left", arc=4)

    # Dashed operand dividers in par and 3-branch alt
    d.edge(None, None, "", src_pt=(22, 298), dst_pt=(838, 298), orth=False, dashed=1, end_arrow="none", stroke="#2563EB", sw=1.1)
    d.edge(None, None, "", src_pt=(22, 598), dst_pt=(838, 598), orth=False, dashed=1, end_arrow="none", stroke="#DC2626", sw=1.0)
    d.edge(None, None, "", src_pt=(22, 650), dst_pt=(838, 650), orth=False, dashed=1, end_arrow="none", stroke="#DC2626", sw=1.0)

    def msg(i_from: int, i_to: int, y: float, text: str, *, dashed: int = 0, stroke: str = "#0F172A", open_arrow: bool = False, ox: float = 0.0, oy: float = -14.0, bg: str = "#FFFFFF") -> None:
        sx = xs[i_from] + (5 if i_to > i_from else -5)
        dx = xs[i_to] + (-5 if i_to > i_from else 5)
        d.edge(
            None,
            None,
            text,
            src_pt=(sx, y),
            dst_pt=(dx, y),
            orth=False,
            dashed=dashed,
            end_arrow="open" if open_arrow else "classic",
            end_fill=0 if open_arrow else 1,
            stroke=stroke,
            sw=1.5,
            ox=ox,
            oy=oy,
            font_size=13,
            bold=not dashed,
            extra=f"labelBackgroundColor={bg};labelBorderColor=none;spacingLeft=3;spacingRight=3;",
        )

    msg(0, 1, 140, t("1a. Upload draft", "1a. Tải bản thảo"), stroke="#1E3A8A", bg="#F8FAFC")
    msg(1, 2, 140, "1b. POST<br/>/api/essays", stroke="#1E3A8A", oy=-18, bg="#F8FAFC")
    msg(2, 5, 168, t("2. Atomic CAS quota + INSERT essay", "2. Giữ hạn mức CAS + lưu bài viết"), stroke="#6D28D9", bg="#F8FAFC")
    msg(2, 1, 204, t("3. HTTP 200 (id)<br/>+ queue task", "3. HTTP 200 (id)<br/>+ lập lịch nền"), dashed=1, stroke="#047857", open_arrow=True, oy=-18, bg="#F8FAFC")

    msg(1, 2, 288, "4. GET .../events<br/>(Bearer SSE)", stroke="#2563EB", oy=-18, bg="#EFF6FF")

    msg(2, 3, 358, t("5. Slot (≤3/≤2)", "5. Cấp khe (≤3/≤2)"), stroke="#047857", bg="#FFFFFF")
    msg(3, 4, 396, t("6. TEI + 15+ APIs<br/>(SSRF guard)", "6. TEI + 15+ API<br/>(chặn SSRF)"), stroke="#B45309", oy=-18, bg="#FFFFFF")
    msg(4, 3, 438, t("7. Candidates +<br/>HTML metadata", "7. Ứng viên +<br/>siêu dữ liệu web"), dashed=1, stroke="#B45309", open_arrow=True, oy=-18, bg="#FFFFFF")
    msg(3, 2, 460, t("8a. Progress", "8a. Ghi tiến độ"), dashed=1, stroke="#2563EB", open_arrow=True, bg="#FFFFFF")
    msg(2, 1, 470, t("8b. SSE frame", "8b. Khung SSE"), dashed=1, stroke="#2563EB", open_arrow=True, bg="#EFF6FF")
    msg(3, 5, 496, t("9. Persist citations, verdicts, CIS", "9. Lưu trích dẫn, phán quyết, CIS"), stroke="#6D28D9", bg="#FFFFFF")

    # 3 Explicit alt operands cleanly wrapped so neither EN nor VN overflows lifelines!
    msg(2, 0, 588, t("[corrupt/invalid] HTTP 400<br/>(pre-CAS; quota safe)", "[tệp hỏng/sai] HTTP 400<br/>(trước CAS; giữ hạn mức)"), dashed=1, stroke="#DC2626", open_arrow=True, oy=-18, bg="#FEF2F2")
    msg(4, 3, 640, t("[429/err] Fallback<br/>or Rate Abstain", "[429/lỗi] Dự phòng<br/>hoặc từ chối 429"), dashed=1, stroke="#B45309", open_arrow=True, oy=-18, bg="#FEF2F2")
    msg(3, 5, 678, t("[crash] CAS refund (quota_charged: 1→0)", "[sập tiến trình] Hoàn CAS (quota: 1→0)"), stroke="#DC2626", bg="#FEF2F2")
    msg(2, 1, 702, t("SSE error frame", "Khung lỗi SSE"), dashed=1, stroke="#DC2626", open_arrow=True, bg="#FEF2F2")

    # Panel (b) UC-03 Atomic Instructor Override (+28px clear below (b) critical pill; 13. centered inside lane 0-1!)
    msg(0, 1, 808, t("10a. Submit<br/>override", "10a. Gửi yêu<br/>cầu ghi đè"), stroke="#B45309", oy=-18, bg="#FFFBEB")
    msg(1, 2, 846, "10b. POST .../verdicts/<br/>{vid}/override", stroke="#B45309", oy=-18, bg="#FFFBEB")
    msg(2, 5, 876, t("11. Update verdict + recalc CIS + audit_logs", "11. Cập nhật phán quyết + tính lại CIS + audit_logs"), stroke="#6D28D9", bg="#FFFBEB")
    msg(5, 2, 902, t("12. COMMIT atomic SQLite WAL tx", "12. Xác nhận giao dịch WAL nguyên tử"), dashed=1, stroke="#6D28D9", open_arrow=True, bg="#FFFBEB")
    msg(2, 0, 932, t("13. HTTP 200<br/>(new verdict + CIS)", "13. HTTP 200<br/>(nhãn mới + CIS)"), dashed=1, stroke="#047857", open_arrow=True, ox=-72, oy=-18, bg="#FFFBEB")
    return d


def build_fig3_3(vn: bool) -> DiagramBuilder:
    """Complete 18-Table Crow's Foot ERD matching HEAD models.py (0001–0014): zero kinks, zero border crossings, SEC-HIGH-02 synced."""
    d = DiagramBuilder("p33", "fig3_3_data_model", 832, 938)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # Band 1: Core Verification Pipeline, Audit Trail & Cache (5 primary tables — 28 px inner padding clears Crow's Foot!)
    d.box(28, 8, 792, 286, "", fill="#F0FDF4", stroke="#047857", sw=1.6)
    d.text(44, 12, 766, 22, t("app.db (SQLite WAL, Migrations 0001–0014) — Band 1: Core Verification, Audit &amp; Cache (5 Tables)", "app.db (SQLite WAL, 0001–0014) — Khối 1: Lõi kiểm chứng, Kiểm toán &amp; Bộ đệm (5 bảng)"), font_size=13, font_color="#065F46", bold=True, align="left")

    t_essays = d.erd_table(56, 42, 206, "1. essays", ["<b>PK</b> id · <b>FK</b> user_id, class_id", "filename · job_status", "cis_json · style_profile_json", "quota_charged · job_error"], hdr_fill="#047857", stroke="#047857")
    t_cit = d.erd_table(312, 42, 220, "2. citations", ["<b>PK</b> id · <b>FK</b> essay_id", "raw_text · citation_type", "mapping_status · confidence", "citation_link_json"], hdr_fill="#059669", stroke="#059669")
    t_verd = d.erd_table(582, 42, 224, "3. verdicts", ["<b>PK</b> id · <b>FK</b> essay_id", "label · confidence · features", "triggered_rules · is_overridden", "overridden_by"], hdr_fill="#059669", stroke="#059669")

    t_audit = d.erd_table(
        396,
        186,
        224,
        t("4. audit_logs (Append-Only*)", "4. audit_logs (Chỉ nối thêm*)"),
        ["<b>PK</b> id · <b>FK</b> verdict_id", "original_label → new_label", t("actor · *preserved on reviewed", "người sửa · *bảo toàn nếu đã duyệt")],
        hdr_fill="#B45309",
        stroke="#B45309",
    )
    d.erd_table(638, 186, 168, "5. citation_cache", ["<b>PK</b> id · cache_key (UQ)", "source · raw_response", "hit_count · last_hit_at"], hdr_fill="#0369A1", stroke="#0369A1")

    d.edge(t_essays, t_cit, "1:N", ex=1, ey=0.45, nx=0, ny=0.45, start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#059669", oy=-12)
    d.edge(t_essays, t_verd, "1:N", ex=0.5, ey=1, nx=0.18, ny=1, pts=[(155, 166), (622, 166)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#059669", oy=-12)
    d.edge(t_verd, t_audit, "1:N", ex=0.5, ey=1, nx=0.82, ny=0, pts=[(694, 172), (580, 172)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#B45309", ox=20, oy=-10)

    d.note(
        52,
        182,
        322,
        102,
        t(
            "<b>OWASP &amp; Law 91 Erasure (0014):</b><br/>SHA-256 session hashes; revocable share<br/>links; security_audit_events; erasure<br/>anonymizes reviewed/class essays",
            "<b>Bảo mật OWASP &amp; Luật 91 (0014):</b><br/>Băm SHA-256 phiên; liên kết chia sẻ thu hồi;<br/>security_audit_events; xóa tài khoản ẩn<br/>danh bài lớp học &amp; bài đã thẩm định",
        ),
    )

    # Band 2: Identity, Auth & OWASP Security Hardening (6 ORM tables; 28 px left margin + labeled 1:N corridor!)
    d.box(28, 308, 792, 266, "", fill="#F8FAFC", stroke="#1E3A8A", sw=1.4, dashed=1)
    d.text(44, 312, 766, 22, t("app.db — Band 2: Identity, Auth &amp; OWASP Security Ledger (6 Tables)", "app.db — Khối 2: Định danh, Xác thực &amp; Sổ kiểm toán OWASP (6 bảng)"), font_size=13, font_color="#1E3A8A", bold=True, align="left")

    t_users = d.erd_table(56, 342, 222, "6. users", ["<b>PK</b> id · username/email (UQ)", "role · can_override_verdicts", "plan_tier · quota_reset_at", "privacy_consented_at"], hdr_fill="#1E3A8A", stroke="#1E3A8A")
    t_sess = d.erd_table(324, 342, 146, "7. sessions", ["<b>PK</b> id · <b>FK</b> user_id", "token (SHA-256)", "expires_at"], hdr_fill="#1D4ED8", stroke="#1D4ED8")
    t_auth = d.erd_table(486, 342, 154, "8. auth_tokens", ["<b>PK</b> id · <b>FK</b> user_id", "token_hash (UQ)", "token_type · used_at"], hdr_fill="#1D4ED8", stroke="#1D4ED8")
    d.erd_table(656, 342, 150, "9. api_keys", ["<b>PK</b> id · <b>FK</b> user_id", "key_hash (UQ)", "is_active · expires_at"], hdr_fill="#1D4ED8", stroke="#1D4ED8")

    d.erd_table(324, 480, 232, "10. security_audit_events", [t("<b>PK</b> id · actor_id (no FK)", "<b>PK</b> id · actor_id (không FK)"), "action · ip_address · created_at"], hdr_fill="#0F172A", stroke="#0F172A")
    d.erd_table(574, 480, 232, "11. essay_share_tokens", ["<b>PK</b> id · <b>FK</b> essay_id · created_by", "token_hash (UQ) · revoked_at"], hdr_fill="#0F172A", stroke="#0F172A")

    # Straight 0.0-px horizontal edge between t_users (h=106 -> 342+40=382) and t_sess (h=88 -> 342+40=382)!
    d.edge(t_users, t_sess, "1:N", ex=1, ey=0.38, nx=0, ny=0.455, orth=False, start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#1D4ED8", oy=-12)
    # Clean open corridor at y=464 (16px below t_users bottom=448, 16px above t_sec top=480) — labeled 1:N!
    d.edge(t_users, t_auth, "1:N", ex=0.88, ey=1, nx=0.5, ny=1, pts=[(251, 464), (563, 464)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#1D4ED8", oy=-12)

    d.box(
        48,
        484,
        248,
        62,
        t("<b>OWASP Forensic Survival:</b><br/>security_audit_events has no FK<br/>to users (survives account erasure)", "<b>Lưu vết pháp y OWASP:</b><br/>security_audit_events không có FK<br/>tới users (bền vững khi xóa tài khoản)"),
        fill="#FEF2F2",
        stroke="#DC2626",
        sw=1.1,
        font_size=13,
        font_color="#7F1D1D",
        align="left",
        extra="spacingLeft=6;",
    )

    # Left corridor users (1:N) -> essays cleanly outside Band 1 & Band 2 borders
    d.edge(t_users, t_essays, "", ex=0, ey=0.45, nx=0, ny=0.5, pts=[(14, 390), (14, 96)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#047857")
    d.box(2, 238, 34, 20, "<b>1:N</b>", fill="#F0FDF4", stroke="#047857", sw=0.8, font_size=13, font_color="#065F46", arc=4)

    # Band 3: Auxiliary Academic Portal, Quota & Migrations (7 ORM tables → 18 TOTAL)
    d.box(32, 588, 788, 166, "", fill="#FAF5FF", stroke="#64748B", sw=1.3, dashed=1)
    d.text(44, 592, 766, 22, t("app.db — Band 3: Auxiliary Classrooms, Quota/Billing &amp; Migrations (7 Tables → 18 ORM Tables Total)", "app.db — Khối 3: Phụ trợ Lớp học, Hạn mức/Gói &amp; Di trú (7 bảng → Tổng 18 bảng ORM)"), font_size=13, font_color="#334155", bold=True, align="left")

    t_cls = d.erd_table(48, 622, 148, "12. classes", ["<b>PK</b> id · <b>FK</b> teacher_id", "name · join_code (UQ)", "created_at"], hdr_fill="#0F766E", stroke="#0F766E")
    t_mem = d.erd_table(234, 622, 162, "13. class_memberships", ["<b>PK</b> id · <b>FK</b> class_id", "<b>FK</b> student_id", "joined_at"], hdr_fill="#0F766E", stroke="#0F766E")
    d.erd_table(
        412,
        622,
        208,
        t("14–17. Quota / Billing (4)", "14–17. Hạn mức / Gói (4)"),
        ["billing_transactions", "promo_codes · redemptions", "processed_stripe_events"],
        hdr_fill="#64748B",
        stroke="#64748B",
    )
    d.erd_table(634, 622, 172, "18. schema_migrations", ["<b>PK</b> version (0001..0014)", "name · execution_ms", "checksum (SHA-256)"], hdr_fill="#475569", stroke="#475569")

    d.edge(t_cls, t_mem, "1:N", ex=1, ey=0.5, nx=0, ny=0.5, start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#0F766E", oy=-12)

    # Band 4: Offline Tier-0 Retrieval Stores
    d.box(32, 768, 788, 158, "", fill="#EFF6FF", stroke="#1D4ED8", sw=1.4)
    d.text(44, 772, 766, 22, t("Offline Tier-0 Retrieval Stores (Separate Read-Only Artifacts — Outside app.db)", "Kho truy hồi ngoại tuyến Tầng 0 (Tách biệt chỉ đọc — Ngoài app.db)"), font_size=13, font_color="#1E3A8A", bold=True, align="left")

    d.cylinder(
        48,
        804,
        374,
        92,
        t("<b>local_papers.db</b> (SQLite FTS5 BM25)<br/>129,137 eval snapshot (98.42% ACL)<br/>499/500 recall · 87.6 ms mean", "<b>local_papers.db</b> (SQLite FTS5 BM25)<br/>129,137 bản ghi mốc đánh giá (98.42% ACL)<br/>Độ phủ 499/500 · TB 87.6 ms"),
        fill="#DCFCE7",
        stroke="#047857",
        size=8,
    )
    d.icon("sqlite", 56, 836, 26, 26)
    d.icon("acl", 388, 836, 26, 26)

    d.card(
        438,
        808,
        368,
        84,
        t("Curated Classics Cache (In-Memory)", "Bộ đệm kinh điển (Trong bộ nhớ)"),
        t("101 foundational CS / AI / NLP entries · &lt;1 ms<br/>Static read-only lookup (separate from SQLite)", "101 công trình kinh điển CS / AI / NLP · &lt;1 ms<br/>Bảng tra cứu tĩnh chỉ đọc (ngoài SQLite)"),
        icon_key="python",
        fill="#FFFFFF",
        stroke="#1D4ED8",
        title_color="#1E3A8A",
    )
    return d


def build_fig3_4(vn: bool) -> DiagramBuilder:
    """True UML 2.5 Deployment Diagram: CSP/HSTS/read_only/cap_drop:ALL badges, wide left gutter beside grobid, full VN."""
    d = DiagramBuilder("p34", "fig3_4_deployment", 836, 756)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # 1. Left Node: Client Device
    c_cli = d.cube(10, 152, 154, 170, t("«device»\nClient Browser", "«device»\nTrình duyệt"), fill="#EFF6FF", stroke="#1E3A8A")
    d.icon("browser", 34, 218, 28, 28)
    d.icon("tls", 70, 218, 28, 28)
    d.text(30, 254, 124, 60, t("HTTPS TLS 1.2/1.3<br/>fetch() Stream SSE", "HTTPS TLS 1.2/1.3<br/>fetch() Stream SSE"), font_size=13, align="left")

    # 2. Center Host Cube: Docker Engine on GCE (frontend-net / backend-net internal, wide left gutter for ./data line)
    d.cube(
        202,
        12,
        420,
        732,
        t("«executionEnvironment» Docker Host\n(GCE · 2 vCPU · 5.8 GiB · frontend/backend-net)", "«executionEnvironment» Máy chủ Docker\n(GCE · 2 vCPU · 5.8 GiB · frontend/backend-net)"),
        fill="#F8FAFC",
        stroke="#0F172A",
        sw=1.8,
    )
    d.icon("docker", 574, 34, 32, 32)

    # Container 1: integrity-web (with CSP · HSTS · read_only badges matching caption!)
    n_web = d.cube(242, 84, 360, 114, "«container» integrity-web (Nginx 1.27 + SPA)", fill="#ECFEFF", stroke="#0E7490")
    d.icon("nginx", 262, 124, 26, 26)
    d.icon("react", 294, 124, 26, 26)
    d.icon("letsencrypt", 326, 124, 26, 26)
    d.text(358, 120, 234, 72, t("Ports :80/:443 TLS · read_only<br/>CSP · HSTS · X-Request-ID<br/>proxy_buffering off → :8000", "Cổng :80/:443 TLS · read_only<br/>CSP · HSTS · X-Request-ID<br/>proxy_buffering off → :8000"), font_size=13, align="left")

    # Container 2: integrity-api (with cap_drop: ALL · read_only · internal SSRF Guard)
    n_api = d.cube(242, 224, 360, 240, "«container» integrity-api (FastAPI)", fill="#F0FDF4", stroke="#047857")
    d.icon("fastapi", 262, 264, 26, 26)
    d.icon("python", 294, 264, 26, 26)
    d.icon("onnx", 326, 264, 26, 26)
    d.text(
        358,
        258,
        234,
        82,
        t("Uvicorn --workers 1 · :8000<br/>cap_drop: ALL · read_only<br/>≤2 jobs · ONNX SBERT · SSE", "Uvicorn --workers 1 · :8000<br/>cap_drop: ALL · read_only<br/>≤2 việc · ONNX SBERT · SSE"),
        font_size=13,
        align="left",
    )
    n_ssrf = d.card(
        262,
        352,
        322,
        98,
        t("Pinned-IP SSRF Egress Guard", "Lớp chặn SSRF ghim IP đầu ra"),
        t("SSRFSafeAsyncNetworkBackend:<br/>DNS pin · Block RFC 1918/6598<br/>TLS SNI · Untrusted URL/HTML", "SSRFSafeAsyncNetworkBackend:<br/>Ghim DNS · Chặn RFC 1918/6598<br/>TLS SNI · Bảo vệ URL/HTML"),
        icon_key="ssrf_shield",
        fill="#FEF2F2",
        stroke="#DC2626",
        sw=1.5,
        title_color="#991B1B",
    )

    # Container 3: essay-check-grobid (left edge x=242 -> 26 px clear gutter from ./data dashed drop at x=216!)
    n_grob = d.cube(242, 490, 360, 134, "«container» essay-check-grobid (0.9.1-crf)", fill="#FFFBEB", stroke="#B45309")
    d.icon("tei", 262, 532, 26, 26)
    d.icon("java_duke", 294, 532, 26, 26)
    d.text(
        328,
        526,
        262,
        90,
        t("Internal backend-net :8070 · <b>4 GiB</b><br/><b>-Xmx768m</b> · ~3.1 GiB Wapiti CRF<br/>modelPreload=true · pdfalto=1024 MB<br/>concurrency=2 · 0 B swap", "Nội bộ backend-net :8070 · <b>4 GiB</b><br/><b>-Xmx768m</b> · ~3.1 GiB Wapiti CRF<br/>modelPreload=true · pdfalto=1024 MB<br/>concurrency=2 · 0 B swap"),
        font_size=13,
        align="left",
    )

    # Persistent Volumes Row inside Docker Host
    v_sql = d.cylinder(238, 646, 232, 78, t("<b>«artifact» ./data Volume</b><br/>app.db (WAL) + local_papers.db", "<b>«artifact» Phân vùng ./data</b><br/>app.db (WAL) + local_papers.db"), fill="#DCFCE7", stroke="#047857", size=8, extra="spacingLeft=22;")
    d.icon("sqlite", 244, 677, 20, 20)
    d.cylinder(478, 646, 126, 78, t("<b>grobid-cache</b><br/>TEI XML Cache", "<b>grobid-cache</b><br/>Đệm TEI XML"), fill="#FEF3C7", stroke="#B45309", size=8)

    # 3. Right External Services
    ex_apis = d.cube(660, 236, 166, 236, t("«external»\n15+ APIs &amp; URLs", "«external»\n15+ API &amp; URL"), fill="#EFF6FF", stroke="#1D4ED8")
    for idx_i, ik in enumerate(["crossref", "openalex", "arxiv", "dblp", "epmc", "wayback"]):
        row, col = divmod(idx_i, 3)
        d.icon(ik, 680 + col * 42, 304 + row * 38, 26, 26)
    d.text(680, 388, 140, 74, t("Crossref, OpenAlex,<br/>arXiv, DBLP, EPMC,<br/>Wayback &amp; Cited URLs", "Crossref, OpenAlex,<br/>arXiv, DBLP, EPMC,<br/>Wayback &amp; URL nguồn"), font_size=13, align="left")

    ex_pay = d.cube(660, 520, 166, 130, t("«external»\nAux. Gateways", "«external»\nCổng phụ trợ"), fill="#F8FAFC", stroke="#64748B")
    d.icon("payment", 680, 590, 24, 24)
    d.text(710, 584, 108, 60, t("OAuth2 · SMTP\nStripe / VNPay\n(optional)", "OAuth2 · SMTP\nStripe / VNPay\n(tùy chọn)"), font_size=13, align="left")

    # Clean Non-Colliding Connections + Zero Slant + Zero Crossing!
    d.edge(c_cli, n_web, "", ex=1, ey=0.35, nx=0, ny=0.5, pts=[(184, 211), (184, 141)], stroke="#0E7490", sw=1.7)
    d.box(100, 112, 102, 22, "<b>HTTPS / SSE</b>", fill="#FFFFFF", stroke="#0E7490", sw=0.9, font_size=13, font_color="#0E7490", arc=4)

    d.edge(n_web, n_api, "HTTP :8000", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857", ox=50, bold=True)
    d.edge(n_api, n_grob, "TEI :8070", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", ox=48, bold=True)
    d.edge(n_api, v_sql, "", ex=0.0, ey=0.90, nx=0.1, ny=0, pts=[(216, 440), (216, 636), (261, 636)], dashed=1, stroke="#047857", sw=1.2)
    # Strictly vertical drop from n_grob to v_gcache center (478+63=541) -> 0.00 px slant!
    d.edge(None, None, "", src_pt=(541, 624), dst_pt=(541, 646), orth=False, dashed=1, stroke="#B45309", sw=1.2)

    # SSRF Guard -> 15+ APIs & Untrusted URLs; integrity-api bottom-right -> Aux Gateways
    d.edge(n_ssrf, ex_apis, "", ex=1, ey=0.5, nx=0, ny=0.68, stroke="#DC2626", sw=1.7)
    d.box(592, 376, 54, 22, "<b>HTTPS</b>", fill="#FFFFFF", stroke="#DC2626", sw=0.9, font_size=13, font_color="#991B1B", arc=4)

    d.edge(n_api, ex_pay, "", ex=1, ey=0.96, nx=0, ny=0.5, pts=[(636, 454), (636, 585)], stroke="#64748B", sw=1.4)
    d.box(592, 554, 54, 22, "<b>HTTPS</b>", fill="#FFFFFF", stroke="#64748B", sw=0.9, font_size=13, font_color="#334155", arc=4)
    return d


def build_fig4_1(vn: bool) -> DiagramBuilder:
    """8-Layer Pipeline Architecture (zero title crossings, MatchFeatures on connector, DOCX/PDF/JSON/BibTeX/RIS, clean VN)."""
    d = DiagramBuilder("p41", "fig4_1_architecture", 812, 668)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    inp = d.card(
        186,
        12,
        440,
        54,
        t("Manuscript Input (PDF / DOCX / BibTeX / RIS)", "Tài liệu đầu vào (PDF / DOCX / BibTeX / RIS)"),
        t("Uploaded via Multipart REST or Sandbox Endpoint", "Tải lên qua REST đa phần hoặc cổng thử nghiệm"),
        icon_key="doc_pdf",
        fill="#EFF6FF",
        stroke="#1E3A8A",
        sw=1.6,
        title_color="#1E3A8A",
    )

    p1_box = d.box(16, 94, 780, 178, "", fill="#F8FAFC", stroke="#2563EB", sw=1.3, dashed=1)
    d.text(28, 98, 756, 22, t("Phase I: Ingestion, Structural Linking &amp; Multi-Registry Retrieval (Layers 1–4)", "Giai đoạn I: Trích xuất, Liên kết cấu trúc &amp; Truy hồi đa nguồn (Tầng 1–4)"), font_size=13, font_color="#1E3A8A", bold=True, align="left")

    l1 = d.card(26, 130, 174, 128, t("L1. Parsing", "T1. Trích xuất"), t("GROBID TEI + PyMuPDF<br/>12 formats · NFC<br/>&amp; Donor URL repair", "GROBID TEI + PyMuPDF<br/>12 chuẩn · NFC &amp;<br/>Sửa URL / Lọc mục lục"), icon_key="tei", fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    l2 = d.card(220, 130, 174, 128, t("L2. Merging", "T2. Hợp nhất"), t("Work-level dedup.,<br/>canonical grouping<br/>&amp; citation union", "Khử trùng lặp công<br/>trình, gom nhóm &amp;<br/>hợp nhất trích dẫn"), icon_key="merge", fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    l3 = d.card(414, 130, 174, 128, t("L3. Linking", "T3. Liên kết"), t("Bidirectional 7-tier<br/>cascade (tei_link<br/>→ no_keys)", "Liên kết hai chiều<br/>7 bậc (tei_link<br/>→ no_keys)"), icon_key="link", fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    l4 = d.card(608, 130, 174, 128, t("L4. Retrieval", "T4. Truy hồi"), t("Tier 0–3 (15+ APIs),<br/>SSRF Link/Wayback<br/>&amp; Abstract Enrich", "Tầng 0–3 (15+ API),<br/>SSRF/Wayback &amp;<br/>Bổ sung tóm tắt"), icon_key="globe", fill="#FFFFFF", stroke="#047857", title_color="#065F46")

    # Input enters TOP of Phase I container cleanly at x=406 (zero slicing of "Phase I:" title!)
    d.edge(inp, p1_box, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#1E3A8A", sw=1.7)
    d.edge(l1, l2, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#1D4ED8")
    d.edge(l2, l3, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#1D4ED8")
    d.edge(l3, l4, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#047857")

    d.box(16, 326, 780, 224, "", fill="#F0FDF4", stroke="#059669", sw=1.3, dashed=1)
    d.text(28, 330, 756, 22, t("Phase II: Multimodal Matching, Neuro-Symbolic Verification, Scoring &amp; Delivery (Layers 5–8)", "Giai đoạn II: So khớp đa phương thức, Kiểm chứng Nơ-ron–Ký hiệu &amp; Giao diện (Tầng 5–8)"), font_size=13, font_color="#065F46", bold=True, align="left")

    l5 = d.card(26, 376, 174, 156, t("L5. Matching", "T5. So khớp"), t("RapidFuzz + SBERT<br/>Author 1-1 + Venue<br/>+ Context &amp; VI↔EN<br/>→ <b>MatchFeatures</b>", "RapidFuzz + SBERT<br/>Tác giả + Xuất bản<br/>+ Ngữ cảnh VI↔EN<br/>→ <b>MatchFeatures</b>"), icon_key="neural", fill="#FFFFFF", stroke="#059669", title_color="#065F46")
    l6 = d.card(236, 376, 174, 156, t("L6. Verify", "T6. Kiểm chứng"), t("68 Symbolic Rules<br/>+ 16D MLR (α∈{.72,.90})<br/>+ Platt Calibration<br/>→ <b>CitationVerdict</b>", "68 Luật ký hiệu<br/>+ 16D MLR (α∈{.72,.90})<br/>+ Hiệu chỉnh Platt<br/>→ <b>Phán quyết</b>"), icon_key="scale", fill="#FFFFFF", stroke="#B45309", title_color="#92400E")
    l7 = d.card(436, 376, 166, 156, t("L7. CIS &amp; Fix", "T7. CIS &amp; Sửa"), t("5-Component Rubric<br/><b>CIS [0–100]</b> +<br/>BibTeX / DOCX<br/>Auto-Repair", "5 thành phần điểm<br/><b>CIS [0–100]</b> +<br/>Tự chuẩn hóa<br/>BibTeX / DOCX"), icon_key="cis_clean", fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    l8 = d.card(626, 376, 156, 156, t("L8. API &amp; UI", "T8. API &amp; UI"), t("FastAPI REST +<br/>ReadableStream<br/>SSE + React 18<br/>(EN / VI)", "FastAPI REST +<br/>ReadableStream<br/>SSE + React 18<br/>(EN / VI)"), icon_key="fastapi", fill="#FFFFFF", stroke="#0E7490", title_color="#0E7490")

    # L4 -> Phase II routed cleanly along far-left corridor (x=6) into left edge of L5 — ZERO text slicing!
    d.edge(
        l4,
        l5,
        t("SourceResult (candidates + abstracts)", "Kết quả nguồn (ứng viên + tóm tắt)"),
        ex=0.5,
        ey=1,
        nx=0,
        ny=0.5,
        pts=[(695, 298), (6, 298), (6, 454)],
        stroke="#047857",
        sw=1.7,
        oy=-14,
        bold=True,
        font_color="#065F46",
    )
    # Clean compact label x ∈ ℝ¹⁶ fitting 100% inside the 42px L5->L6 gap (zero card overlap!)
    d.edge(l5, l6, "x", ex=1, ey=0.5, nx=0, ny=0.5, stroke="#059669", sw=1.7, oy=-14, bold=True, font_color="#065F46")
    d.edge(l6, l7, "", ex=1, ey=0.5, nx=0, ny=0.5, stroke="#B45309")
    d.edge(l7, l8, "", ex=1, ey=0.5, nx=0, ny=0.5, stroke="#1D4ED8")

    out = d.card(
        120,
        584,
        572,
        68,
        t("Auditable Verification Report &amp; Classroom Analytics", "Báo cáo kiểm chứng truy vết được &amp; Phân tích lớp học"),
        t("CIS [0–100] · 5-Class Verdicts · Rule Trace · Healed DOCX / PDF / JSON / BibTeX Exports", "CIS [0–100] · 5 nhãn phán quyết · Vết luật · Xuất DOCX đã sửa / PDF / JSON / BibTeX"),
        icon_key="shield_ok",
        fill="#DCFCE7",
        stroke="#047857",
        sw=1.6,
        title_color="#065F46",
    )
    d.edge(l8, out, "", ex=0.5, ey=1, nx=1, ny=0.5, pts=[(704, 618)], stroke="#047857", sw=1.6)
    return d


def build_fig4_2(vn: bool) -> DiagramBuilder:
    """Layer 1 & 2 Ingestion & Extraction — EXACT 11 CitationFormat Protocol implementations from patterns/*.py + VN Legal."""
    d = DiagramBuilder("p42", "fig4_2_extraction", 780, 566)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    in_pdf = d.card(80, 14, 260, 58, t("Academic PDF Input", "Tệp PDF học thuật"), t("Digital or Scanned Manuscript", "Bản thảo số hoặc bản quét OCR"), icon_key="doc_pdf", fill="#EFF6FF", stroke="#1E3A8A", title_color="#1E3A8A")
    in_str = d.card(440, 14, 260, 58, t("Structured Inputs", "Đầu vào có cấu trúc"), "DOCX · BibTeX (.bib) · RIS", icon_key="multifile", fill="#F5F3FF", stroke="#6D28D9", title_color="#5B21B6")

    p1 = d.card(18, 116, 236, 98, "GROBID 0.9.1-crf (TEI)", t("Primary PDF parser; preserves<br/>columns, XML &lt;ref target&gt;", "Bộ phân tích PDF chính;<br/>giữ cột &amp; thẻ &lt;ref target&gt;"), icon_key="tei", fill="#ECFDF5", stroke="#047857", title_color="#065F46")
    p2 = d.card(272, 116, 236, 98, t("PyMuPDF + Tesseract OCR", "PyMuPDF + OCR Tesseract"), t("Fast native text, donor URLs<br/>&amp; scanned PDF OCR fallback", "Trích văn bản nhanh, sửa URL<br/>&amp; OCR cho trang PDF quét"), icon_key="pymupdf", fill="#FFFBEB", stroke="#B45309", title_color="#92400E")
    p3 = d.card(526, 116, 236, 98, t("Native Format Readers", "Bộ đọc định dạng gốc"), t("python-docx, BibTeX &amp; RIS<br/>lossless field extraction", "python-docx, BibTeX &amp; RIS<br/>trích trường không mất mát"), icon_key="multifile", fill="#F5F3FF", stroke="#6D28D9", title_color="#5B21B6")

    d.edge(in_pdf, p1, "", ex=0.3, ey=1, nx=0.5, ny=0, pts=[(158, 92), (136, 92)], stroke="#047857")
    d.edge(in_pdf, p2, "", ex=0.75, ey=1, nx=0.5, ny=0, pts=[(275, 92), (390, 92)], stroke="#B45309")
    d.edge(in_str, p3, "", ex=0.5, ey=1, nx=0.5, ny=0, pts=[(570, 92), (644, 92)], stroke="#6D28D9")

    mrg = d.card(
        68,
        256,
        644,
        74,
        t("Hybrid DocumentParser Merger, TOC Filter &amp; Normalization", "Bộ hợp nhất lai DocumentParser, Lọc mục lục &amp; Chuẩn hóa"),
        t("Merges GROBID TEI + regex donors · Discards TOC dot-leaders · Repairs wrapped DOIs<br/>Normalizes VNI/TCVN3 → NFC Unicode · Preserves VN diacritics (e.g., Ho / Hồ)", "Hợp nhất GROBID TEI + regex · Lọc mục lục dấu chấm · Sửa DOI/URL ngắt dòng<br/>Chuẩn hóa VNI/TCVN3 → NFC Unicode · Bảo toàn dấu tiếng Việt (vd: Ho / Hồ)"),
        icon_key="merge",
        fill="#EFF6FF",
        stroke="#1E3A8A",
        sw=1.6,
        title_color="#1E3A8A",
    )
    d.edge(p1, mrg, "", ex=0.5, ey=1, nx=0.15, ny=0, pts=[(136, 236), (165, 236)], stroke="#047857")
    d.edge(p2, mrg, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309")
    d.edge(p3, mrg, "", ex=0.5, ey=1, nx=0.85, ny=0, pts=[(644, 236), (615, 236)], stroke="#6D28D9")

    # EXACT 11 CitationFormat Protocol implementations matching Table 4.2 & patterns/*.py!
    c11 = d.card(
        18,
        372,
        436,
        106,
        t("11 CitationFormat Modules (Priority 100→70)", "11 bộ tách CitationFormat (Ưu tiên 100→70)"),
        t("APA (100), IEEE (90), ACM (88), Harvard (85), Vancouver (80),<br/>Nature (78), CSE (77), ACS (76), AMA (75), Chicago (70),<br/>MLA (70) — Dominant StyleDetector voting", "APA (100), IEEE (90), ACM (88), Harvard (85), Vancouver (80),<br/>Nature (78), CSE (77), ACS (76), AMA (75), Chicago (70),<br/>MLA (70) — Bỏ phiếu chuẩn chủ đạo StyleDetector"),
        icon_key="python",
        fill="#FFFFFF",
        stroke="#1D4ED8",
        sw=1.5,
        title_color="#1E3A8A",
    )
    vnl = d.card(
        466,
        372,
        296,
        106,
        t("VN Legal Helper (Dedicated)", "Bộ tách văn bản Luật VN (Riêng)"),
        t("VN Statutory Parser:<br/>Luật, Nghị định, Thông tư,<br/>Quyết định + issuing authority", "Bộ tách pháp quy VN:<br/>Luật, Nghị định, Thông tư,<br/>Quyết định + cơ quan ban hành"),
        icon_key="scale",
        fill="#FEF3C7",
        stroke="#B45309",
        sw=1.5,
        title_color="#92400E",
    )
    d.edge(mrg, c11, "", ex=0.3, ey=1, nx=0.5, ny=0, pts=[(261, 350), (236, 350)], stroke="#1D4ED8")
    d.edge(mrg, vnl, "", ex=0.75, ey=1, nx=0.5, ny=0, pts=[(551, 350), (614, 350)], stroke="#B45309")

    out = d.box(68, 506, 644, 44, t("<b>Output:</b> Structured Inline[] + ReferenceList[] + StyleProfile → Layer 2 Merging &amp; Layer 3 Linking", "<b>Đầu ra:</b> Trích dẫn nội văn[] + Danh mục[] + StyleProfile → Tầng 2 Hợp nhất &amp; Tầng 3 Liên kết"), fill="#DCFCE7", stroke="#047857", sw=1.5, font_size=13)
    d.edge(c11, out, "", ex=0.5, ey=1, nx=0.35, ny=0, pts=[(236, 492), (293, 492)], stroke="#047857")
    d.edge(vnl, out, "", ex=0.5, ey=1, nx=0.75, ny=0, pts=[(614, 492), (551, 492)], stroke="#047857")
    return d


def build_fig4_3(vn: bool) -> DiagramBuilder:
    """Bidirectional Citation Linking: exact live Jaccard+difflib, POST override route, collector rail from Tiers 1-6, all 8 statuses."""
    d = DiagramBuilder("p43", "fig4_3_linking", 800, 678)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    i1a = d.card(36, 12, 336, 60, t("1A. Inline Body Markers", "1A. Ký hiệu trích dẫn nội văn"), t("[1], [1–3], [14a, 14b], (Author, 2020a)", "[1], [1–3], [14a, 14b], (Tác giả, 2020a)"), icon_key="doc_pdf", fill="#EFF6FF", stroke="#1E3A8A", title_color="#1E3A8A")
    i1b = d.card(428, 12, 336, 60, t("1B. Bibliography Entries", "1B. Mục danh mục tham khảo"), t("Structured ReferenceList[] + TEI xml:id", "Danh mục tham khảo có cấu trúc + TEI xml:id"), icon_key="multifile", fill="#ECFDF5", stroke="#047857", title_color="#065F46")

    spine = d.box(156, 102, 488, 42, t("<b>Dual-Index Spine</b> (TEI ID · DOI · arXiv · Index · Surname+Year)", "<b>Trục chỉ mục kép</b> (TEI ID · DOI · arXiv · Chỉ số · Họ+Năm)"), fill="#DBEAFE", stroke="#1D4ED8", sw=1.6, font_size=13)
    d.edge(i1a, spine, "", ex=0.5, ey=1, nx=0.25, ny=0, pts=[(204, 88), (278, 88)], stroke="#1E3A8A")
    d.edge(i1b, spine, "", ex=0.5, ey=1, nx=0.75, ny=0, pts=[(596, 88), (522, 88)], stroke="#047857")

    steps = [
        ("1. tei_link", "0.98", t("GROBID &lt;ref target='#bN'&gt; XML pointer", "Con trỏ XML &lt;ref target='#bN'&gt; GROBID"), "#ECFDF5", "#047857"),
        ("2. doi_exact", "0.95", t("Normalized DOI equality match", "Khớp chính xác DOI đã chuẩn hóa"), "#ECFDF5", "#047857"),
        ("3. arxiv_exact", "0.95", t("Live normalized arXiv identifier match", "Khớp trực tiếp mã arXiv đã chuẩn hóa"), "#ECFDF5", "#047857"),
        ("4. numeric_index", "0.90", t("[1], ranges [1–3], composite [14a, 14b]", "[1], dải [1–3], trích dẫn ghép [14a, 14b]"), "#EFF6FF", "#1D4ED8"),
        ("5. author_year", "0.90", t("Normalized surname + year + suffix (2020a)", "Họ chuẩn hóa + năm + hậu tố (2020a)"), "#EFF6FF", "#1D4ED8"),
        ("6. fuzzy", "0.65", t("Word-set Jaccard + difflib fallback (τ=0.80)", "Dự phòng Jaccard + difflib (ngưỡng τ=0.80)"), "#FFFBEB", "#B45309"),
        ("7. no_keys", "0.00", t("No key match → orphan / unresolved diagnostic", "Không khớp khóa → mồ côi / chưa xác định"), "#FEF2F2", "#DC2626"),
    ]
    prev_id = spine
    step_ids = []
    y0 = 166
    for idx, (mname, wt, desc, fl, st) in enumerate(steps):
        sy = y0 + idx * 52
        sid = d.box(
            44,
            sy,
            504,
            40,
            f"<b>{mname}</b> (w={wt})  —  {desc}",
            fill=fl,
            stroke=st,
            sw=1.4,
            font_size=13,
            align="left",
            extra="spacingLeft=10;",
        )
        step_ids.append(sid)
        if idx == 0:
            d.edge(spine, sid, "", ex=0.35, ey=1, nx=0.5, ny=0, pts=[(327, 154), (296, 154)], stroke="#1D4ED8")
        else:
            d.edge(prev_id, sid, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#64748B", sw=1.2)
        prev_id = sid

    # Left green short-circuit collector rail connecting ALL Tiers 1–6 into Matched Links!
    for idx in range(6):
        sy_mid = y0 + idx * 52 + 20
        d.edge(None, None, "", src_pt=(44, sy_mid), dst_pt=(18, sy_mid), orth=False, end_arrow="none", stroke="#047857", sw=1.3)
    d.edge(None, None, "", src_pt=(18, y0 + 20), dst_pt=(18, 558), orth=False, end_arrow="none", stroke="#047857", sw=1.5)

    # Separate side callout: manual_review (1.00) with exact live POST route!
    man = d.card(
        572,
        242,
        212,
        134,
        "manual_review\n(w = 1.00)",
        t("Instructor override via<br/>POST /api/essays/{id}/<br/>verdicts/{vid}/override", "Ghi đè giảng viên qua<br/>POST /api/essays/{id}/<br/>verdicts/{vid}/override"),
        icon_key="teacher",
        fill="#FEF9C3",
        stroke="#CA8A04",
        sw=1.5,
        title_color="#854D0E",
    )

    # Bottom 3 Diagnostic Buckets explicitly covering ALL 8 exact CitationMappingStatus enum states (Table 4.4 / statuses.py)!
    o_ok = d.box(20, 574, 210, 88, t("<b>Resolved / Neutral (2)</b><br/>matched · unresolved", "<b>Hợp lệ / Trung tính (2)</b><br/>matched · unresolved"), fill="#DCFCE7", stroke="#047857", sw=1.5, font_size=13)
    o_or = d.box(242, 574, 304, 88, t("<b>Body-Side Issues (4)</b><br/>missing_reference · in_text_mismatch<br/>ambiguous_mapping (0.50) · style_inconsistent", "<b>Lỗi phía thân bài (4)</b><br/>missing_reference · in_text_mismatch<br/>ambiguous_mapping (0.50) · style_inconsistent"), fill="#FEF3C7", stroke="#B45309", sw=1.5, font_size=13)
    o_un = d.box(558, 574, 226, 88, t("<b>Bib-Side Issues (2)</b><br/>uncited_reference<br/>duplicate_reference → s_link", "<b>Lỗi danh mục (2)</b><br/>uncited_reference<br/>duplicate_reference → s_link"), fill="#FEE2E2", stroke="#DC2626", sw=1.5, font_size=13)

    d.edge(None, o_ok, "", src_pt=(18, 558), nx=0.22, ny=0, pts=[(66, 558)], stroke="#047857", sw=1.6)
    d.edge(step_ids[6], o_or, "", ex=0.5, ey=1, nx=0.5, ny=0, pts=[(296, 558), (394, 558)], stroke="#B45309", sw=1.5)
    d.edge(step_ids[6], o_un, "", ex=0.85, ey=1, nx=0.5, ny=0, pts=[(472, 546), (671, 546)], stroke="#DC2626", sw=1.5)
    d.edge(man, o_ok, "", ex=0.5, ey=1, nx=0.85, ny=0, pts=[(678, 532), (199, 532)], dashed=1, stroke="#CA8A04", sw=1.4)
    return d


def build_fig4_4(vn: bool) -> DiagramBuilder:
    """4-Tier Retrieval Waterfall: removes '(All Labeled)' leak, Sub-100 ms (87.6 ms mean), connectors into Output bar."""
    d = DiagramBuilder("p44", "fig4_4_retrieval", 804, 706)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    pre = d.card(
        18,
        12,
        530,
        62,
        t("Pre-Screen Router &amp; SQLite citation_cache (doi:/arxiv:/url:)", "Bộ định tuyến &amp; Bộ đệm SQLite citation_cache (doi:/arxiv:/url:)"),
        t("Cache hit (&lt;5 ms) skips WAN · Extracts DOI, arXiv, URL &amp; title keys", "Trúng đệm (&lt;5 ms) bỏ qua WAN · Tách khóa DOI, arXiv, URL &amp; tiêu đề"),
        icon_key="sqlite",
        fill="#EFF6FF",
        stroke="#1E3A8A",
        sw=1.6,
        title_color="#1E3A8A",
    )

    t0 = d.box(18, 96, 530, 108, "", fill="#ECFDF5", stroke="#047857", sw=1.5)
    d.text(28, 100, 510, 24, t("Tier 0: Sub-100 ms Offline Index (87.6 ms mean · Zero Network)", "Tầng 0: Chỉ mục ngoại tuyến &lt;100 ms (TB 87.6 ms · Không cần mạng)"), font_size=14, font_color="#065F46", bold=True, align="left")
    d.card(30, 128, 258, 66, "local_papers.db (FTS5)", t("129,137 records · 98.42% ACL", "129,137 bài · 98.42% ACL"), icon_key="acl", fill="#FFFFFF", stroke="#047857", title_color="#065F46")
    d.card(300, 128, 236, 66, t("Curated Classics (RAM)", "Kinh điển (RAM)"), t("101 classics · &lt;1 ms", "101 bài kinh điển · &lt;1 ms"), icon_key="python", fill="#FFFFFF", stroke="#047857", title_color="#065F46")

    t1 = d.box(18, 226, 530, 114, "", fill="#EFF6FF", stroke="#1D4ED8", sw=1.5)
    d.text(28, 230, 510, 24, t("Tier 1: Core Parallel APIs (Crossref, OpenAlex + Promotion / DOI RA)", "Tầng 1: API học thuật lõi (Crossref, OpenAlex + Thăng hạng / DOI RA)"), font_size=14, font_color="#1E3A8A", bold=True, align="left")
    t1_items = [("crossref", "Crossref"), ("openalex", "OpenAlex"), ("datacite", "DataCite"), ("doi", "DOI RA")]
    for idx, (ik, lbl) in enumerate(t1_items):
        bx = 30 + idx * 127
        d.box(bx, 260, 116, 68, "", fill="#FFFFFF", stroke="#93C5FD", sw=1.2)
        d.icon(ik, bx + 44, 266, 28, 28)
        d.text(bx + 2, 298, 112, 26, lbl, font_size=13, bold=True)

    t2 = d.box(18, 362, 530, 196, "", fill="#FFFBEB", stroke="#B45309", sw=1.5)
    d.text(28, 366, 510, 24, t("Tier 2: Domain-Specialist Registries &amp; Stage 2.5 Preprints", "Tầng 2: Cơ sở dữ liệu chuyên ngành &amp; Pha 2.5 Tiền ấn phẩm"), font_size=14, font_color="#92400E", bold=True, align="left")
    t2_row1 = [("dblp", "DBLP"), ("epmc", "EuroPMC"), ("doaj", "DOAJ"), ("hal", "HAL/OpenAIRE")]
    t2_row2 = [("openlib", "OpenLib"), ("pypi", "PyPI"), ("hf", "HF Hub"), ("arxiv", "arXiv (2.5)")]
    for r_i, row_items in enumerate((t2_row1, t2_row2)):
        by = 396 + r_i * 78
        for idx, (ik, lbl) in enumerate(row_items):
            bx = 30 + idx * 127
            d.box(bx, by, 116, 68, "", fill="#FFFFFF", stroke="#FCD34D", sw=1.2)
            d.icon(ik, bx + 44, by + 6, 28, 28)
            d.text(bx + 2, by + 38, 112, 26, lbl, font_size=13, bold=True)

    t3 = d.box(
        18,
        580,
        530,
        44,
        t("<b>Tier 3 (Optional Opt-In):</b> Serper / SerpAPI — Disabled by default; API-key gated", "<b>Tầng 3 (Tùy chọn bật thêm):</b> Serper / SerpAPI — Tắt mặc định; cần khóa API"),
        fill="#F1F5F9",
        stroke="#64748B",
        sw=1.3,
        dashed=1,
        font_size=13,
        align="left",
        extra="spacingLeft=10;",
    )

    rail = d.box(578, 12, 212, 612, "", fill="#FEF2F2", stroke="#DC2626", sw=1.5)
    d.text(586, 18, 196, 44, t("Parallel Egress Rail\n(Pinned-IP SSRF)", "Luồng song song\n(Chặn SSRF ghim IP)"), font_size=14, font_color="#991B1B", bold=True)
    d.icon("ssrf_shield", 670, 68, 30, 30)

    d.card(590, 112, 188, 108, "LinkValidator", t("HEAD/GET liveness,<br/>RFC 2606 fake URL,<br/>redirect blocks", "Kiểm tra URL sống,<br/>RFC 2606 URL giả,<br/>chặn chuyển hướng"), icon_key="tls", fill="#FFFFFF", stroke="#DC2626", title_color="#991B1B")
    d.card(590, 238, 188, 108, "SafeHtmlMeta", t("Reads ≤128 KB head<br/>&lt;title&gt; / JSON-LD<br/>&amp; Soft-404 guard", "Đọc ≤128 KB đầu trang<br/>&lt;title&gt; / JSON-LD<br/>&amp; lọc Soft-404"), icon_key="globe", fill="#FFFFFF", stroke="#DC2626", title_color="#991B1B")
    d.card(590, 364, 188, 108, "Wayback CDX", t("Internet Archive<br/>fallback for dead<br/>HTTP 404/410 URLs", "Kho Internet Archive<br/>khôi phục liên kết<br/>chết HTTP 404/410"), icon_key="wayback", fill="#FFFFFF", stroke="#B45309", title_color="#92400E")
    d.card(590, 490, 188, 118, t("Abstract Enrich", "Bổ sung tóm tắt"), t("Queries top 3 of 9<br/>priority adapters<br/>for missing abstracts", "Truy vấn tối đa 3/9<br/>nguồn ưu tiên để bổ<br/>sung tóm tắt thiếu"), icon_key="openalex", fill="#ECFDF5", stroke="#047857", title_color="#065F46")

    d.edge(pre, t0, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857")
    d.edge(t0, t1, t("Miss / low sim", "Không trúng"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#1D4ED8", ox=58)
    d.edge(t1, t2, t("Fallback", "Dự phòng"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", ox=48)
    d.edge(t2, t3, t("If key set", "Nếu bật"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, dashed=1, stroke="#64748B", ox=46)
    d.edge(pre, rail, "", ex=1, ey=0.5, nx=0, ny=0.05, stroke="#DC2626", sw=1.5)

    d.box(18, 650, 772, 42, t("<b>Output:</b> SourceResult (ranked candidates[], abstracts, url_status, html_meta, api_errors[]) → Layer 5 Matching", "<b>Đầu ra:</b> SourceResult (ứng viên[], tóm tắt, trạng thái URL, html_meta, lỗi API[]) → Tầng 5 So khớp"), fill="#DCFCE7", stroke="#047857", sw=1.5, font_size=13)
    # Strictly vertical 0.00-px-slant drops into out_bar!
    d.edge(None, None, "", src_pt=(283, 624), dst_pt=(283, 650), orth=False, stroke="#047857", sw=1.5)
    d.edge(None, None, "", src_pt=(684, 624), dst_pt=(684, 650), orth=False, stroke="#DC2626", sw=1.5)
    return d


def build_fig4_5(vn: bool) -> DiagramBuilder:
    """Layer 5 Multimodal Evidence Matching Engine: exact RapidFuzz token_set_ratio + Levenshtein, clean subscripts & VN."""
    d = DiagramBuilder("p45", "fig4_5_matching", 792, 614)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    in1 = d.card(14, 148, 178, 108, t("Parsed Citation", "Trích dẫn tách"), t("Title, Authors, Year,<br/>Venue, DOI, Context", "Tiêu đề, Tác giả, Năm,<br/>Nơi công bố, DOI, Ngữ cảnh"), icon_key="doc_pdf", fill="#EFF6FF", stroke="#1E3A8A", title_color="#1E3A8A")
    in2 = d.card(14, 346, 178, 108, "SourceCandidate", t("Canonical Metadata<br/>+ Enriched Abstract", "Siêu dữ liệu chuẩn<br/>+ Tóm tắt bổ sung"), icon_key="fts5", fill="#ECFDF5", stroke="#047857", title_color="#065F46")

    m1 = d.card(
        234,
        18,
        354,
        122,
        t("1. Dual Title Fidelity", "1. Độ trung thực tiêu đề kép"),
        t("RapidFuzz token_set_ratio + Levenshtein<br/>+ SBERT e(·) [384-d] (MiniLM / ONNX)<br/><b>Score = max(fuzzy, semantic)</b>", "RapidFuzz token_set_ratio + Levenshtein<br/>+ SBERT e(·) [384-d] (MiniLM / ONNX)<br/><b>Điểm = max(mờ, ngữ nghĩa)</b>"),
        icon_key="multiling",
        fill="#EFF6FF",
        stroke="#1D4ED8",
        title_color="#1E3A8A",
    )
    m2 = d.card(
        234,
        160,
        354,
        122,
        t("2. 1-to-1 Author Reconciliation", "2. Đối chiếu tác giả 1-1"),
        t("Greedy bipartite surname matching;<br/>ASCII fold + short VN surnames (<b>Lê, Lý, Võ, Đỗ, Hồ</b>)<br/>particles (Van/De/Du) &amp; et al.", "Khớp họ hai phía 1-1; lược dấu<br/>nhưng bảo toàn họ ngắn (<b>Lê, Lý, Võ, Đỗ, Hồ</b>)<br/>tiền tố (Van/De/Du) &amp; et al."),
        icon_key="student",
        fill="#ECFDF5",
        stroke="#047857",
        title_color="#065F46",
    )
    m3 = d.card(
        234,
        302,
        354,
        122,
        t("3. Year, Venue &amp; DOI Signals", "3. Tín hiệu Năm, Nơi công bố &amp; DOI"),
        t("Year Δ tolerance (±1 preprint grace)<br/>VenueNormalizer (aliases &amp; acronyms)<br/>DOI Exact Equality (separate bit)", "Sai lệch năm (±1 bản tiền in)<br/>VenueNormalizer (tên tắt &amp; bí danh)<br/>Khớp DOI chính xác (bit riêng biệt)"),
        icon_key="doi",
        fill="#FFFBEB",
        stroke="#B45309",
        title_color="#92400E",
    )
    m4 = d.card(
        234,
        444,
        354,
        150,
        t("4. Semantic Context Alignment", "4. Đối chiếu ngữ cảnh trích dẫn"),
        t("Hierarchical Sentence Pooling (Eq. 2.1):<br/><b>max(s_doc, 0.65·max(sᵢ) + 0.35·s_doc)</b><br/><b>Bilingual Academic Bridge (+0.08)</b><br/>Stance contradiction &amp; lexical guards", "Gộp câu phân cấp (PT 2.1):<br/><b>max(s_doc, 0.65·max(sᵢ) + 0.35·s_doc)</b><br/><b>Cầu nối học thuật VI–EN (+0.08)</b><br/>Phát hiện mâu thuẫn lập trường"),
        icon_key="onnx",
        fill="#F5F3FF",
        stroke="#6D28D9",
        title_color="#5B21B6",
    )

    out = d.card(
        622,
        214,
        156,
        178,
        t("MatchFeatures\n&amp; 16D Vector x", "MatchFeatures\n&amp; Véc-tơ 16D x"),
        t("10 base cues +<br/>6 interaction<br/>terms<br/>→ <b>Layer 6</b>", "10 tín hiệu gốc<br/>+ 6 đặc trưng<br/>tương tác<br/>→ <b>Tầng 6</b>"),
        icon_key="vec16",
        fill="#DCFCE7",
        stroke="#047857",
        sw=1.7,
        title_color="#065F46",
    )

    # Exact port-aligned orthogonal waypoints -> mathematically ZERO vertical kink or upward reversal into any card!
    for target in (m1, m2, m3, m4):
        _, by, _, bh = d._coords[target]
        y_top_port = round(by + bh * 0.35, 1)
        y_bot_port = round(by + bh * 0.65, 1)
        y_mid_port = round(by + bh * 0.50, 1)
        d.edge(in1, target, "", ex=1, ey=0.5, nx=0, ny=0.35, pts=[(206, 202), (206, y_top_port)], stroke="#1E3A8A", sw=1.2)
        d.edge(in2, target, "", ex=1, ey=0.5, nx=0, ny=0.65, pts=[(218, 400), (218, y_bot_port)], stroke="#047857", sw=1.2)
        d.edge(target, out, "", ex=1, ey=0.5, nx=0, ny=0.5, pts=[(604, y_mid_port), (604, 303)], stroke="#047857", sw=1.4)
    return d


def build_fig4_6(vn: bool) -> DiagramBuilder:
    """Layer 6 Neuro-Symbolic Verification & Platt Calibration — exact Order 0 + Groups 1-16 matching Table 4.6!"""
    d = DiagramBuilder("p46", "fig4_6_neurosymbolic", 804, 566)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    i_ml = d.card(14, 62, 212, 124, "MatchFeatures → x", t("16D vector x ∈ ℝ¹⁶<br/>Title, Author, Year,<br/>Venue, Context, Inter.", "Véc-tơ 16 chiều x ∈ ℝ¹⁶<br/>Tiêu đề, Tác giả, Năm,<br/>Nơi công bố, Ngữ cảnh"), icon_key="vec16", fill="#EFF6FF", stroke="#1D4ED8", title_color="#1E3A8A")
    i_sy = d.card(14, 268, 212, 134, t("Provenance Flags", "Cờ nguồn gốc rời rạc"), t("is_retracted, url_status,<br/>HTTP 429, doi_ra,<br/>VN statutory rules", "is_retracted, url_status,<br/>HTTP 429, doi_ra,<br/>quy tắc pháp luật VN"), icon_key="shield_ok", fill="#FFFBEB", stroke="#B45309", title_color="#92400E")

    ml = d.card(270, 62, 230, 124, "HybridMLScorer (MLR)", t("L2 Multinomial Logistic Reg.<br/>C = 0.25 · Balanced weights<br/>→ <b>P_ML(y | x)</b>", "Hồi quy Logistic đa lớp L2<br/>C = 0.25 · Trọng số cân bằng<br/>→ <b>P_ML(y | x)</b>"), icon_key="neural", fill="#EFF6FF", stroke="#1D4ED8", sw=1.6, title_color="#1E3A8A")

    # Exact Order 0 + Groups 1–16 (matching Table 4.6 & caption!)
    sym = d.card(270, 268, 230, 134, t("SymbolicRules (68 R-*)", "Luật ký hiệu (68 R-*)"), t("Order 0 + Groups 1–16:<br/>Deterministic verdicts<br/>→ <b>y_sym, C_sym, rules[]</b>", "Bậc 0 + Nhóm 1–16:<br/>Phán quyết tất định<br/>→ <b>y_sym, C_sym, rules[]</b>"), icon_key="scale", fill="#FFFBEB", stroke="#B45309", sw=1.6, title_color="#92400E")

    fuse = d.box(
        548,
        134,
        242,
        108,
        t("<b>Monotonic Blend</b><br/>p_blend = α·C_sym + (1−α)·P_ML<br/>(α ∈ {0.72, 0.90} · Label y_sym<br/>never inverted by ML)", "<b>Hòa trộn đơn điệu</b><br/>p_blend = α·C_sym + (1−α)·P_ML<br/>(α ∈ {0.72, 0.90} · Nhãn y_sym<br/>không bị đảo bởi ML)"),
        fill="#F0FDF4",
        stroke="#059669",
        sw=1.6,
        font_size=13,
    )

    platt = d.card(
        548,
        282,
        242,
        124,
        "PlattCalibrator",
        t("z = logit(p_blend)<br/>P_cal = clip(σ(az+b), .01, .99)<br/>max(.05, P_cal−δ) if δ &gt; 0", "z = logit(p_blend)<br/>P_cal = clip(σ(az+b), .01, .99)<br/>max(.05, P_cal−δ) nếu δ &gt; 0"),
        icon_key="platt_clean",
        fill="#ECFDF5",
        stroke="#047857",
        sw=1.6,
        title_color="#065F46",
    )

    out = d.card(
        110,
        452,
        584,
        96,
        t("Layer 6 Output: CitationVerdict", "Đầu ra Tầng 6: CitationVerdict"),
        t("<b>label</b> ∈ {VERIFIED, METADATA_ERROR, SUSPECTED_HALLUCINATION, UNRESOLVED, RESOURCE}<br/><b>calibrated_confidence</b> P_cal ∈ {0} ∪ [0.01, 0.99] · <b>triggered_rules[]</b> → Layer 7 CIS", "<b>nhãn</b> ∈ {VERIFIED, METADATA_ERROR, SUSPECTED_HALLUCINATION, UNRESOLVED, RESOURCE}<br/><b>độ tin cậy hiệu chỉnh</b> P_cal ∈ {0} ∪ [0.01, 0.99] · <b>vết luật triggered_rules[]</b> → Tầng 7 CIS"),
        icon_key="shield_ok",
        fill="#DCFCE7",
        stroke="#047857",
        sw=1.7,
        title_color="#065F46",
    )

    d.edge(i_ml, ml, "16D x", ex=1, ey=0.5, nx=0, ny=0.5, stroke="#1D4ED8", oy=-14)
    d.edge(i_sy, sym, t("Flags", "Cờ"), ex=1, ey=0.5, nx=0, ny=0.5, stroke="#B45309", oy=-14)
    d.edge(i_ml, sym, "", ex=0.5, ey=1, nx=0.25, ny=0, pts=[(120, 226), (328, 226)], dashed=1, stroke="#64748B")
    # Cleanly separated edge labels (zero wire collision on vertical stems!)
    d.edge(ml, fuse, "", ex=1, ey=0.5, nx=0, ny=0.35, pts=[(524, 124), (524, 172)], stroke="#1D4ED8")
    d.text(506, 98, 42, 20, "<b>P_ML</b>", font_size=13, font_color="#1D4ED8")
    d.edge(sym, fuse, "", ex=1, ey=0.35, nx=0, ny=0.7, pts=[(524, 315), (524, 210)], stroke="#B45309")
    d.text(500, 318, 48, 20, "<b>C_sym</b>", font_size=13, font_color="#B45309")
    d.edge(fuse, platt, "p_blend", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#059669", ox=42, bold=True)
    d.edge(platt, out, "", ex=0.5, ey=1, nx=0.8, ny=0, pts=[(668, 432), (577, 432)], stroke="#047857")
    d.text(672, 412, 92, 20, t("<b>P_cal</b>", "<b>P_cal (tin cậy)</b>"), font_size=13, font_color="#047857", align="left")
    d.edge(sym, out, "y_sym, rules[]", ex=0.5, ey=1, nx=0.35, ny=0, pts=[(385, 428), (314, 428)], stroke="#B45309", ox=-54, oy=-14, bold=True)
    return d


def build_fig4_7(vn: bool) -> DiagramBuilder:
    """Guarded Symbolic Decision Flow strictly aligned with Table 4.6 (Order 0, Groups 1-4, Group 5, Groups 6-16)."""
    d = DiagramBuilder("p47", "fig4_7_decision_flow", 820, 756)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    st = d.box(235, 12, 350, 42, t("<b>Input:</b> Citation + SourceResult + MatchFeatures", "<b>Đầu vào:</b> Trích dẫn + Kết quả nguồn + MatchFeatures"), fill="#EFF6FF", stroke="#1E3A8A", sw=1.5, font_size=13)

    # Order 0: Resource or VN Statutory Check (includes R-VN-LEGAL-FABRICATED!)
    d0 = d.diamond(286, 78, 248, 90, t("Order 0: Resource or\nVN Statutory Check?", "Bậc 0: Tài nguyên hay\nVăn bản Luật VN?"))
    d.edge(st, d0, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#1E3A8A")

    o_res = d.card(10, 82, 206, 82, "RESOURCE", t("Valid web/std/dataset<br/>or valid VN statute", "Web/chuẩn hợp lệ<br/>hoặc Luật VN hợp lệ"), icon_key="resource", fill="#E0F2FE", stroke="#0369A1", title_color="#075985")
    o_vnl = d.card(604, 82, 206, 82, "META / HALLUC.", t("VNLegalVerifier: conflict<br/>or fabricated statute", "VNLegalVerifier: sai thẩm<br/>quyền hoặc bịa văn bản"), icon_key="scale", fill="#FEF3C7", stroke="#B45309", title_color="#92400E")

    d.edge(d0, o_res, t("Valid", "Hợp lệ"), ex=0, ey=0.5, nx=1, ny=0.5, orth=False, stroke="#0369A1", oy=-14, bold=True)
    d.edge(d0, o_vnl, t("VN fault", "Lỗi luật"), ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#B45309", oy=-14, bold=True)

    # Groups 1–4: Hard Guardrails (G1–2, G4) & Known-Paper Fast Path (G3)
    d14 = d.diamond(280, 214, 260, 96, t("Groups 1–4: Hard Guardrail\nor Known Paper (G3)?", "Nhóm 1–4: Rào chắn cứng\nhay Bài kinh điển (N3)?"))
    d.edge(d0, d14, t("Academic", "Học thuật"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#334155", ox=50, bold=True)

    o_ret = d.card(10, 218, 206, 88, "VERIF. / META_ERR", t("G3: R-KNOWN-PAPER<br/>G1: R-RETRACTED-PAPER", "N3: R-KNOWN-PAPER<br/>N1: R-RETRACTED-PAPER"), icon_key="scale", fill="#FEF3C7", stroke="#B45309", title_color="#92400E")
    o_hal = d.card(604, 218, 206, 88, "SUSPECTED_HALLUC.", t("G1–2, G4: Fake URL /<br/>Chimeric DOI / No Record", "N1–2, N4: URL giả /<br/>DOI lai / Không bản ghi"), icon_key="alert_red", fill="#FEE2E2", stroke="#DC2626", title_color="#991B1B")

    d.edge(d14, o_ret, t("G3 / Retr.", "N3 / Rút"), ex=0, ey=0.5, nx=1, ny=0.5, orth=False, stroke="#B45309", oy=-14, bold=True)
    d.edge(d14, o_hal, t("Fabricated", "Bịa đặt"), ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#DC2626", ox=-6, oy=-14, bold=True)

    # Group 5: Safe Abstention (HTTP 429 / No-CSL / R-FAIL-ALL — strictly Table 4.6!)
    d5 = d.diamond(280, 360, 260, 92, t("Group 5: API Outage /\nRate Limit / No-CSL?", "Nhóm 5: Lỗi API / Cạn\nhạn mức / Thiếu CSL?"))
    d.edge(d14, d5, t("Pass", "Qua"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#334155", ox=34, bold=True)

    o_unr = d.card(596, 362, 214, 90, "UNRESOLVED", t("HTTP 429 · No-CSL DOI<br/>Unindexed Book (G5)", "HTTP 429 · DOI thiếu CSL<br/>Sách chưa chỉ mục (N5)"), icon_key="teacher", fill="#F1F5F9", stroke="#475569", title_color="#1E293B")
    d.edge(d5, o_unr, t("Abstain", "Từ chối"), ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#475569", oy=-14, bold=True)

    # Groups 6–16 Multimodal Evidence Scoring + 16D MLR + Platt (wider 536px so VN & EN both fit cleanly on 2 lines!)
    g616 = d.card(
        142,
        502,
        536,
        74,
        t("Groups 6–16: Multimodal Evidence + 16D MLR + Platt", "Nhóm 6–16: Luật đa phương thức + 16D MLR + Platt"),
        t("Title, Author, Year, Venue, Context · α∈{0.72, 0.90} · Platt [0.01, 0.99]", "Tiêu đề, Tác giả, Năm, Nơi công bố, Ngữ cảnh · α∈{0.72, 0.90} · Platt [0.01, 0.99]"),
        icon_key="platt_clean",
        fill="#ECFDF5",
        stroke="#047857",
        sw=1.6,
        title_color="#065F46",
    )
    d.edge(d5, g616, t("Resolved", "Đủ chứng cứ"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857", ox=54, bold=True)

    f1 = d.box(12, 614, 184, 48, "<b>VERIFIED</b>", fill="#DCFCE7", stroke="#047857", sw=1.6, font_size=13, font_color="#065F46")
    f2 = d.box(216, 614, 184, 48, "<b>METADATA_ERROR</b>", fill="#FEF3C7", stroke="#B45309", sw=1.6, font_size=13, font_color="#92400E")
    f3 = d.box(420, 614, 184, 48, "<b>SUSPECTED_HALLUC.</b>", fill="#FEE2E2", stroke="#DC2626", sw=1.6, font_size=13, font_color="#991B1B")
    f4 = d.box(624, 614, 184, 48, "<b>UNRESOLVED</b>", fill="#F1F5F9", stroke="#475569", sw=1.6, font_size=13, font_color="#1E293B")

    d.edge(g616, f1, "", ex=0.15, ey=1, nx=0.5, ny=0, pts=[(222, 594), (104, 594)], stroke="#047857")
    d.edge(g616, f2, "", ex=0.38, ey=1, nx=0.5, ny=0, pts=[(346, 594), (308, 594)], stroke="#B45309")
    d.edge(g616, f3, "", ex=0.62, ey=1, nx=0.5, ny=0, pts=[(474, 594), (512, 594)], stroke="#DC2626")
    d.edge(g616, f4, "", ex=0.85, ey=1, nx=0.5, ny=0, pts=[(598, 594), (716, 594)], stroke="#475569")

    d.box(
        12,
        686,
        796,
        54,
        t(
            "<b>Held-Out Safety Audit (N = 18,000):</b> 0 / 6,480 Verified → Hallucination · 0 / 5,400 Hallucination → Verified<br/>4 / 3,960 Severe Metadata Error → Hallucination (0.10%) · 2 / 5,400 Hallucination → Unresolved (0.04%)",
            "<b>Kiểm toán an toàn kiểm thử (N = 18,000):</b> 0 / 6,480 Hợp lệ → Ảo giác · 0 / 5,400 Ảo giác → Hợp lệ<br/>4 / 3,960 Lỗi siêu dữ liệu nặng → Ảo giác (0.10%) · 2 / 5,400 Ảo giác → Chưa xác định (0.04%)",
        ),
        fill="#F8FAFC",
        stroke="#1E3A8A",
        sw=1.3,
        font_size=13,
    )
    return d


def build_bundle(vn: bool, out_path: Path) -> None:
    builders = [
        build_fig2_1(vn),
        build_fig3_1(vn),
        build_fig3_2(vn),
        build_fig3_3(vn),
        build_fig3_4(vn),
        build_fig4_1(vn),
        build_fig4_2(vn),
        build_fig4_3(vn),
        build_fig4_4(vn),
        build_fig4_5(vn),
        build_fig4_6(vn),
        build_fig4_7(vn),
    ]
    mxfile = ET.Element("mxfile", host="app.diagrams.net", modified="2026-11-26T14:00:00.000Z", version="24.7.17")
    for b in builders:
        mxfile.append(b.to_diagram_element())

    ET.indent(mxfile, space="  ")
    xml_str = ET.tostring(mxfile, encoding="unicode")
    assert ";base64" not in xml_str, "Forbidden ;base64 detected in generated .drawio XML!"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(xml_str, encoding="utf-8")
    print(f"Wrote {len(builders)} pages to {out_path} ({len(xml_str):,} bytes)")


def main() -> None:
    build_bundle(False, REPO_ROOT / "FinalReport_TDTU" / "picture" / "figures" / "drawio" / "citra_thesis_diagrams.drawio")
    build_bundle(True, REPO_ROOT / "FinalReport_TDTU_VN" / "picture" / "figures" / "drawio" / "citra_thesis_diagrams.drawio")


if __name__ == "__main__":
    main()
