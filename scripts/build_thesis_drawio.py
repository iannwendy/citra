#!/usr/bin/env python3
"""Build all 12 print-legible (Arial, font>=14px -> >=7.1pt on A4 15.5 cm) Q1 Draw.io diagrams
for CITRA English (FinalReport_TDTU) and Vietnamese (FinalReport_TDTU_VN) graduation reports.
"""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ICONS: dict[str, str] = json.loads((REPO_ROOT / "scripts" / "drawio_official_icons.json").read_text(encoding="utf-8"))

# Arial Bold natively includes U+0129 ('ĩ') on macOS, eliminating bold Vietnamese kerning breaks ('ngữ nghĩa').
FONT = "Arial"


class DiagramBuilder:
    """Clean uncompressed mxGraphModel builder enforcing Q1 geometry & A4 print legibility."""

    def __init__(self, page_id: str, name: str, width: int = 800, height: int = 600) -> None:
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
        font_size: int = 14,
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
        assert font_size >= 14 or not value, f"{self.name}: font_size={font_size} < 14 violates A4 legibility"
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
        font_size: int = 14,
        font_color: str = "#0F172A",
        bold: bool = False,
        align: str = "center",
        valign: str = "middle",
        fill: str = "none",
        stroke: str = "none",
        extra: str = "",
        cid: str | None = None,
    ) -> str:
        assert font_size >= 14, f"{self.name}: text font_size={font_size} < 14"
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
        title_size: int = 15,
        sub_size: int = 14,
        fill: str = "#FFFFFF",
        stroke: str = "#334155",
        sw: float = 1.4,
        title_color: str = "#0F172A",
        sub_color: str = "#334155",
        pad_right: int = 8,
        cid: str | None = None,
    ) -> str:
        """Clean Q1 card with optional left official SVG icon, bold title, and <=2 lines of 14px detail."""
        assert title_size >= 14 and sub_size >= 14
        pad_left = int(icon_size + 14) if icon_key else 8
        html_val = f"<b><font color='{title_color}' style='font-size:{title_size}px'>{title}</font></b>"
        if subtitle:
            html_val += f"<br/><font color='{sub_color}' style='font-size:{sub_size}px'>{subtitle}</font>"
        bid = self.box(
            x,
            y,
            w,
            h,
            html_val,
            fill=fill,
            stroke=stroke,
            sw=sw,
            font_size=sub_size,
            align="left" if icon_key else "center",
            valign="middle",
            extra=f"spacingLeft={pad_left};spacingRight={pad_right};",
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
        font_size: int = 14,
        bold: bool = False,
        cid: str | None = None,
    ) -> str:
        assert font_size >= 14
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
        font_size: int = 14,
        cid: str | None = None,
    ) -> str:
        assert font_size >= 14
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
        font_size: int = 14,
        cid: str | None = None,
    ) -> str:
        """True UML 2.5 3D Deployment Node Cube."""
        cid = cid or self._nid("cb")
        style = (
            f"shape=cube;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;darkOpacity=0.06;darkOpacity2=0.12;"
            f"size={size};fillColor={fill};strokeColor={stroke};strokeWidth={sw};"
            f"fontFamily={FONT};fontSize={font_size};fontStyle=1;fontColor=#0F172A;align=left;verticalAlign=top;"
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
        font_size: int = 14,
        extra: str = "",
        cid: str | None = None,
    ) -> str:
        assert font_size >= 14
        cid = cid or self._nid("cy")
        style = (
            f"shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size={size};"
            f"fillColor={fill};strokeColor={stroke};strokeWidth={sw};"
            f"fontFamily={FONT};fontSize={font_size};fontColor=#0F172A;align=center;verticalAlign=middle;spacingTop=10;{extra}"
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
            f"fontFamily={FONT};fontSize=14;fontColor=#422006;align=left;verticalAlign=middle;spacingLeft=8;spacingRight=8;"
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
        """Compact, print-legible (14px) ERD entity box with edge-to-edge colored header bar."""
        row_h = 20
        h = 30 + len(cols) * row_h + 8
        body_html = "<br/>".join(cols)
        html_val = (
            f"<table style='width:100%;height:100%;border-collapse:collapse;font-family:{FONT};'>"
            f"<tr><td style='background:{hdr_fill};color:{hdr_color};font-weight:bold;font-size:14px;"
            f"padding:4px 7px;text-align:left;border-bottom:1px solid {stroke};'>{title}</td></tr>"
            f"<tr><td style='padding:4px 7px;text-align:left;vertical-align:top;font-size:14px;"
            f"line-height:1.28;color:#0F172A;'>{body_html}</td></tr></table>"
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
            font_size=14,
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
        font_size: int = 14,
        font_color: str = "#0F172A",
        bold: bool = False,
        extra: str = "",
        cid: str | None = None,
    ) -> str:
        assert font_size >= 14 or not label, f"{self.name}: edge font_size={font_size} < 14"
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

    def content_bbox(self) -> tuple[float, float, float, float]:
        xs: list[float] = []
        ys: list[float] = []
        for x, y, w, h in self._coords.values():
            xs.extend([x, x + w])
            ys.extend([y, y + h])
        for el in self.cells:
            geom = el.find("mxGeometry")
            if geom is None:
                continue
            for pt in geom.findall(".//mxPoint"):
                if pt.attrib.get("as") == "offset":
                    continue
                if "x" in pt.attrib and "y" in pt.attrib:
                    xs.append(float(pt.attrib["x"]))
                    ys.append(float(pt.attrib["y"]))
        return (min(xs), min(ys), max(xs), max(ys))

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
# 12 DIAGRAM BUILDERS (100% BILINGUAL EN & VN — >= 7.1 pt PRINT LEGIBILITY)
# =============================================================================


def build_fig2_1(vn: bool) -> DiagramBuilder:
    """Paradigm 2 (Stylometry) vs Paradigm 3 (CITRA External Verification) — Suspected/Nghi ngờ, 0 orphan wraps."""
    d = DiagramBuilder("p21", "fig2_1_verification_paradigm", 812, 622)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    inp = d.card(
        192,
        12,
        452,
        58,
        t("Submitted Academic Manuscript", "Bản thảo học thuật đầu vào"),
        t("PDF / DOCX / BibTeX / RIS · Inline + Bibliography", "PDF / DOCX / BibTeX / RIS · Nội văn + Danh mục tham khảo"),
        icon_key="doc_pdf",
        title_size=15,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1E3A8A",
        sw=1.6,
        title_color="#1E3A8A",
    )

    # Band A: Paradigm 2 (Stylometric Attribution)
    band_a = d.box(42, 112, 756, 156, "", fill="#FFF1F2", stroke="#E11D48", sw=1.4, dashed=1)
    d.text(
        54,
        118,
        732,
        26,
        t("Paradigm 2 (Stylometric Attribution): Surface AI-Text Detectors (Fragile)", "Hướng 2 (Quy kết văn phong): Bộ phát hiện văn bản AI (Kém ổn định)"),
        font_size=15,
        font_color="#9F1239",
        bold=True,
        align="left",
    )
    a1 = d.card(
        56,
        152,
        222,
        102,
        t("Token Stylometry", "Đặc trưng văn phong"),
        t("Perplexity &amp; burstiness;<br/>ignores factual truth", "Độ bất định &amp; đột biến;<br/>bỏ qua thực chứng nguồn"),
        icon_key="eye_off",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#E11D48",
        title_color="#9F1239",
    )
    a2 = d.card(
        310,
        152,
        224,
        102,
        t("Black-Box P(AI)", "Mô hình hộp đen P(AI)"),
        t("Brittle to paraphrasing;<br/>bias on non-native prose", "Sụp đổ khi diễn giải lại;<br/>thiên vị tác giả ngoại ngữ"),
        icon_key="brain",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#E11D48",
        title_color="#9F1239",
    )
    a3 = d.card(
        564,
        152,
        222,
        102,
        t("Unverifiable Flag", "Cảnh báo vô căn cứ"),
        t("High false-accusation risk;<br/>zero bibliographic proof", "Rủi ro cáo buộc sai cao;<br/>không dẫn chứng thư mục"),
        icon_key="alert_red",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFE4E6",
        stroke="#BE123C",
        title_color="#881337",
    )
    d.edge(a1, a2, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#E11D48")
    d.edge(a2, a3, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#E11D48")

    # Band B: Paradigm 3 (CITRA External Neuro-Symbolic Verification)
    d.box(42, 294, 756, 314, "", fill="#F0FDF4", stroke="#059669", sw=1.6)
    d.text(
        54,
        300,
        732,
        26,
        t("Paradigm 3 (External Verification): CITRA Neuro-Symbolic Verification", "Hướng 3 (Kiểm chứng nguồn ngoài): CITRA Nơ-ron – Ký hiệu thực chứng"),
        font_size=15,
        font_color="#065F46",
        bold=True,
        align="left",
    )
    b1 = d.card(
        56,
        336,
        222,
        106,
        t("1. Parse &amp; Link", "1. Trích xuất &amp; Liên kết"),
        t("GROBID TEI + PyMuPDF<br/>11+VN (12 formats)", "GROBID TEI + PyMuPDF<br/>11+VN (12 chuẩn)"),
        icon_key="tei",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#059669",
        title_color="#065F46",
    )
    b2 = d.card(
        310,
        336,
        224,
        106,
        t("2. 15+ Open Registries", "2. 15+ Nguồn mở"),
        t("FTS5 + Crossref, OpenAlex,<br/>arXiv, DBLP, Wayback", "FTS5 + Crossref, OpenAlex,<br/>arXiv, DBLP, Wayback"),
        icon_key="crossref",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#059669",
        title_color="#065F46",
    )
    b3 = d.card(
        564,
        336,
        222,
        106,
        t("3. Rules + 16D + Platt", "3. Luật + 16D + Platt"),
        t("69 symbolic rules;<br/>calibrated confidence", "69 mã luật ký hiệu;<br/>độ tin cậy hiệu chỉnh"),
        icon_key="platt_clean",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#059669",
        title_color="#065F46",
    )
    d.edge(b1, b2, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#059669")
    d.edge(b2, b3, ex=1, ey=0.5, nx=0, ny=0.5, stroke="#059669")

    # Three explicitly separated epistemic outcomes: Verify vs Refute (hedged Suspected/Nghi ngờ!) vs Abstain
    o1 = d.card(
        56,
        488,
        222,
        104,
        t("Verify (Supported)", "Xác nhận (Hợp lệ)"),
        t("VERIFIED / RESOURCE<br/>Canonical proof &amp; CIS", "Hợp lệ / Tài nguyên<br/>Chứng cứ chuẩn &amp; CIS"),
        icon_key="shield_ok",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#DCFCE7",
        stroke="#047857",
        title_color="#065F46",
    )
    o2 = d.card(
        304,
        488,
        236,
        104,
        t("Refute (Flagged)", "Bác bỏ (Cảnh báo)"),
        t("SUSPECTED HALLUC. /<br/>META · Audit &amp; repair", "Nghi ngờ ảo giác / Lỗi siêu<br/>dữ liệu · Vết luật &amp; sửa"),
        icon_key="scale",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FEF3C7",
        stroke="#B45309",
        title_color="#92400E",
    )
    o3 = d.card(
        564,
        488,
        222,
        104,
        t("Abstain (Review)", "Từ chối phán quyết"),
        t("UNRESOLVED (429/low)<br/>Instructor override", "Chưa xác định (429/thấp)<br/>Giảng viên hậu kiểm"),
        icon_key="teacher",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1D4ED8",
        title_color="#1E3A8A",
    )

    # Non-crossing arrows: Red terminates at TOP border of Band A (y=112)
    d.edge(inp, band_a, "", ex=0.5, ey=1, nx=0.497, ny=0, orth=False, stroke="#E11D48", sw=1.7)
    d.box(430, 78, 114, 26, t("<b>Prose only</b>", "<b>Chỉ văn bản</b>"), fill="#FFF1F2", stroke="#E11D48", sw=1.0, font_size=14, font_color="#9F1239", arc=6)

    d.edge(inp, b1, "", ex=0, ey=0.5, nx=0, ny=0.5, pts=[(16, 41), (16, 389)], stroke="#059669", sw=1.7)
    d.box(28, 22, 152, 28, t("<b>Full structure</b>", "<b>Cấu trúc đầy đủ</b>"), fill="#ECFDF5", stroke="#059669", sw=1.1, font_size=14, font_color="#065F46", arc=6)

    # Outcomes branched cleanly from b3
    d.edge(b3, o3, ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#1D4ED8")
    d.edge(b3, o2, ex=0.32, ey=1, nx=0.5, ny=0, pts=[(635, 466), (422, 466)], stroke="#B45309")
    d.edge(b3, o1, ex=0.14, ey=1, nx=0.5, ny=0, pts=[(595, 456), (167, 456)], stroke="#047857")
    return d


def build_fig3_1(vn: bool) -> DiagramBuilder:
    """True UML 2.5 Use Case Diagram (v3.100.1): Batch Upload on Authenticated User, Aux. Services, 0-slant e_71, clean VI."""
    d = DiagramBuilder("p31", "fig3_1_roles", 830, 820)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # System Boundary
    d.box(164, 10, 468, 796, "", fill="#F8FAFC", stroke="#1E3A8A", sw=1.8, rounded=1, arc=4)
    d.text(
        172,
        16,
        452,
        28,
        t("CITRA Verification Platform (v3.100.1)", "Nền tảng kiểm chứng trích dẫn CITRA (v3.100.1)"),
        font_size=15,
        font_color="#1E3A8A",
        bold=True,
    )

    def actor(ax: float, ay: float, label: str, ikey: str = "actor_navy") -> str:
        aid = d.box(ax + 12, ay, 102, 88, "", fill="none", stroke="none", sw=0)
        d.icon(ikey, ax + 45, ay + 1, 36, 46)
        d.text(ax - 2, ay + 48, 130, 36, label, font_size=14, bold=True, font_color="#0F172A")
        return aid

    act_auth = actor(18, 96, t("Authenticated\nUser", "Người dùng\nđã xác thực"), "actor_navy")
    act_stu = actor(18, 326, t("Student", "Sinh viên"), "actor_teal")
    act_tea = actor(18, 452, t("Teacher", "Giảng viên"), "actor_amber")
    act_adm = actor(18, 580, t("Admin", "Quản trị viên"), "actor_navy")
    act_gst = actor(18, 710, t("Guest", "Khách"), "actor_slate")

    # True UML 2.5 Hollow-Triangle Generalizations
    d.edge(act_stu, act_auth, "", ex=0.5, ey=0, nx=0.5, ny=1, orth=False, end_arrow="block", end_fill=0, stroke="#1E3A8A", sw=1.6)
    d.edge(
        act_tea,
        act_auth,
        "",
        ex=0,
        ey=0.30,
        nx=0,
        ny=0.30,
        pts=[(14, 478), (14, 122)],
        end_arrow="block",
        end_fill=0,
        stroke="#1E3A8A",
        sw=1.6,
    )
    d.edge(act_adm, act_tea, "", ex=0.5, ey=0, nx=0.5, ny=1, orth=False, end_arrow="block", end_fill=0, stroke="#1E3A8A", sw=1.6)

    # Use Cases — Batch Upload on Authenticated User (matching FR-03 & router.tsx:383-387); Student-only Join Classroom!
    uc1 = d.ellipse(176, 52, 200, 56, t("UC-01: Upload &amp;\nStream SSE", "UC-01: Tải lên &amp;\nLuồng SSE"), fill="#EFF6FF", stroke="#1D4ED8", bold=True)
    uc_core = d.ellipse(450, 52, 174, 56, t("Parse, Retrieve &amp;\nVerify (8 Layers)", "Trích xuất, Truy hồi\n&amp; Kiểm chứng (8 tầng)"), fill="#E0F2FE", stroke="#0369A1")

    uc2 = d.ellipse(176, 120, 204, 56, t("UC-02: Repair Bib.\n&amp; Export Reports", "UC-02: Chuẩn hóa\nthư mục &amp; Xuất báo cáo"), fill="#EFF6FF", stroke="#1D4ED8", bold=True)
    uc_docx = d.ellipse(454, 120, 166, 56, t("Export Repaired\nDOCX &amp; BibTeX", "Xuất DOCX đã sửa\n&amp; tệp BibTeX"), fill="#E0F2FE", stroke="#0369A1")

    uc_bat = d.ellipse(176, 188, 246, 54, t("Batch Upload, Share Link\n&amp; Revision Diff", "Tải hàng loạt, Liên kết chia sẻ\n&amp; So sánh phiên bản"), fill="#EFF6FF", stroke="#1D4ED8")
    uc_bil = d.ellipse(176, 250, 232, 52, t("Account, Privacy Erasure\n&amp; Quota/Plan Support", "Tài khoản, Xóa dữ liệu\n&amp; Hỗ trợ hạn mức/gói"), fill="#F8FAFC", stroke="#64748B")

    # Student-specific classroom enrollment only
    uc_join = d.ellipse(176, 326, 232, 52, t("Join Classroom\nvia Join Code", "Tham gia lớp học\nqua mã lớp"), fill="#ECFDF5", stroke="#047857")

    uc3 = d.ellipse(176, 404, 204, 58, t("UC-03: Adjudicate &amp;\nOverride Verdict", "UC-03: Hậu kiểm &amp;\nGhi đè kết luận"), fill="#FFFBEB", stroke="#B45309", bold=True)
    uc_aud = d.ellipse(454, 406, 166, 54, t("Write Append-Only\nAudit Log &amp; CIS", "Ghi nhật ký kiểm\ntoán &amp; tính lại CIS"), fill="#FEF3C7", stroke="#B45309")

    uc4 = d.ellipse(176, 476, 234, 56, t("UC-04: Supervise Class\n&amp; Shared Anomalies", "UC-04: Giám sát lớp\n&amp; Trích dẫn ảo lặp"), fill="#FFFBEB", stroke="#B45309", bold=True)

    uc5 = d.ellipse(176, 570, 278, 62, t("UC-05: Monitor 15+ APIs,\nReset Breakers &amp; Admin", "UC-05: Giám sát 15+ API,\nĐặt lại bộ ngắt mạch &amp; Quản trị"), fill="#EEF2FF", stroke="#3730A3", bold=True)

    uc_sbx = d.ellipse(176, 672, 234, 52, t("Public Sandbox\nCitation Check", "Kiểm thử trích dẫn\nSandbox công khai"), fill="#F1F5F9", stroke="#475569")
    uc_pub = d.ellipse(176, 736, 234, 52, t("View Shared Receipt\n&amp; QR Verification", "Xem biên nhận chia sẻ\n&amp; Mã QR công khai"), fill="#F1F5F9", stroke="#475569")

    # UML Note cleanly above UC-03
    nt = d.note(436, 304, 186, 70, t("<b>RBAC Guard:</b><br/>{can_override_verdicts<br/>= true}", "<b>Ràng buộc RBAC:</b><br/>{can_override_verdicts<br/>= true}"))
    d.edge(nt, uc3, "", ex=0.35, ey=1, nx=0.85, ny=0, orth=False, dashed=1, end_arrow="none", stroke="#CA8A04")

    # UML 2.5 «include» & «extend»
    d.edge(uc1, uc_core, "«include»", ex=1, ey=0.5, nx=0, ny=0.5, dashed=1, end_arrow="open", end_fill=0, stroke="#0369A1", oy=-14)
    d.edge(uc_docx, uc2, "«extend»", ex=0, ey=0.5, nx=1, ny=0.5, dashed=1, end_arrow="open", end_fill=0, stroke="#0369A1", oy=-14)
    d.edge(uc3, uc_aud, "«include»", ex=1, ey=0.5, nx=0, ny=0.5, dashed=1, end_arrow="open", end_fill=0, stroke="#B45309", oy=-14)

    # Actor -> Use Case Associations
    for src, dst in [
        (act_auth, uc1),
        (act_auth, uc2),
        (act_auth, uc_bat),
        (act_auth, uc_bil),
        (act_stu, uc_join),
        (act_tea, uc3),
        (act_tea, uc4),
        (act_adm, uc5),
        (act_gst, uc_sbx),
    ]:
        d.edge(src, dst, "", ex=1, ey=0.32, nx=0, ny=0.5, orth=False, end_arrow="none", stroke="#475569", sw=1.3)

    # Right Secondary Actors (EN Aux. Services matches VI Phụ trợ!)
    s_grobid = d.card(658, 44, 154, 74, "«actor» GROBID", "0.9.1-crf (TEI)", icon_key="tei", icon_size=26, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#047857", title_color="#065F46")
    s_apis = d.card(658, 152, 154, 96, t("«actor» 15+ APIs", "«actor» 15+ API"), "Crossref, OpenAlex,<br/>arXiv, Wayback", icon_key="crossref", icon_size=26, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    s_aux = d.card(658, 282, 154, 98, t("«actor» Aux.\nServices", "«actor» Phụ trợ"), t("OAuth2 / Quota<br/>(Stripe, VNPay)", "OAuth2 / Hạn mức<br/>(Stripe, VNPay)"), icon_key="payment", icon_size=26, title_size=14, sub_size=14, fill="#F8FAFC", stroke="#64748B", title_color="#334155")

    # Exact center alignment for e_71: uc_pub center Y = 736 + 26 = 762.0 -> act_pub y = 762 - 44 = 718 (h=88 -> ny=0.5 = 762.0 EXACT!)
    act_pub = actor(672, 718, t("Public\nVerifier", "Người kiểm chứng\ncông khai"), "actor_slate")

    d.edge(uc_core, s_grobid, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, end_arrow="none", stroke="#047857", sw=1.3)
    d.edge(uc_core, s_apis, "", ex=1, ey=0.82, nx=0, ny=0.30, pts=[(642, 98), (642, 181)], end_arrow="none", stroke="#1D4ED8", sw=1.3)
    d.edge(uc_bil, s_aux, "", ex=1, ey=0.5, nx=0, ny=0.5, pts=[(642, 276), (642, 331)], end_arrow="none", stroke="#64748B", sw=1.2)
    d.edge(uc5, s_apis, "", ex=1, ey=0.5, nx=1, ny=0.5, pts=[(822, 601), (822, 200)], end_arrow="none", stroke="#3730A3", sw=1.3)
    # Mathematically 0.00-px-slant horizontal connector!
    d.edge(uc_pub, act_pub, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, end_arrow="none", stroke="#475569", sw=1.3)
    return d


def build_fig3_2(vn: bool) -> DiagramBuilder:
    """True UML 2.5 Sequence Diagram: clean 10b. clearance, zero 8b. pale-blue leak, split 13a/13b, headroom for 1b., full VI."""
    d = DiagramBuilder("p32", "fig3_2_workflow", 844, 1020)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # Wider lane 1-2 (204 -> 364 = 160 px, bar-to-bar = 150 px) gives generous breathing room for 10b. and 8b.!
    xs = [68, 204, 364, 508, 646, 778]
    hdr_y = 10
    hdr_h = 56
    bot_y = 1004

    # 1. Background UML Combined Fragment frames
    d.box(8, 76, 828, 666, "", fill="#F8FAFC", stroke="#1E3A8A", sw=1.5, rounded=1, arc=3)
    d.box(18, 232, 808, 292, "", fill="#EFF6FF", stroke="#2563EB", sw=1.3, rounded=0)
    # Loop box left edge cleanly at x=346 (right next to FastAPI bar x=359) so 8b. stays 100% inside pale-blue par lane!
    d.box(346, 322, 470, 192, "", fill="#FFFFFF", stroke="#059669", sw=1.2, dashed=1, rounded=0)
    d.box(18, 536, 808, 196, "", fill="#FEF2F2", stroke="#DC2626", sw=1.3, rounded=0)
    d.box(8, 754, 828, 246, "", fill="#FFFBEB", stroke="#B45309", sw=1.5, rounded=1, arc=3)

    # 2. Vertical dashed lifelines
    for lx in xs:
        d.edge(None, None, "", src_pt=(lx, hdr_y + hdr_h), dst_pt=(lx, bot_y), orth=False, dashed=1, end_arrow="none", stroke="#64748B", sw=1.2)

    # 2b. UML 2.5 Activation Bars
    def act_bar(idx: int, y1: float, y2: float, fill: str, stroke: str) -> None:
        d.box(xs[idx] - 5, y1, 10, y2 - y1, "", fill=fill, stroke=stroke, sw=1.2, rounded=0)

    act_bar(0, 154, 222, "#DBEAFE", "#1E3A8A")
    act_bar(1, 154, 506, "#CFFAFE", "#0E7490")
    act_bar(2, 154, 508, "#D1FAE5", "#047857")
    act_bar(3, 374, 508, "#DCFCE7", "#15803D")
    act_bar(4, 412, 452, "#FEF3C7", "#B45309")
    act_bar(5, 184, 202, "#EDE9FE", "#6D28D9")
    act_bar(5, 496, 512, "#EDE9FE", "#6D28D9")
    act_bar(3, 694, 722, "#FEE2E2", "#DC2626")
    act_bar(5, 694, 712, "#EDE9FE", "#6D28D9")
    # Panel (b) activation bars — clean UML nested returns 13a (FastAPI->SPA) then 13b (SPA->User)!
    act_bar(0, 828, 982, "#FEF3C7", "#B45309")
    act_bar(1, 828, 982, "#CFFAFE", "#0E7490")
    act_bar(2, 870, 944, "#D1FAE5", "#047857")
    act_bar(5, 898, 922, "#EDE9FE", "#6D28D9")

    # 3. Opaque Lifeline Headers + Fragment Pills (above lifelines and bars in z-order)
    headers = [
        (t("User /\nBrowser", "Người dùng /\nTrình duyệt"), "#EFF6FF", "#1E3A8A"),
        ("CITRA SPA\n(React 18)", "#ECFEFF", "#0E7490"),
        (t("FastAPI +\nQueue", "FastAPI +\nHàng đợi"), "#ECFDF5", "#047857"),
        (t("Integrity\nPipeline", "Đường ống\nkiểm chứng"), "#F0FDF4", "#15803D"),
        (t("GROBID +\n15+ APIs", "GROBID +\n15+ API"), "#FEF3C7", "#B45309"),
        ("SQLite WAL\n(app.db)", "#F5F3FF", "#6D28D9"),
    ]
    for lx, (hlbl, hfill, hstr) in zip(xs, headers, strict=True):
        d.box(lx - 58, hdr_y, 116, hdr_h, hlbl, fill=hfill, stroke=hstr, sw=1.5, font_size=14, bold=True)

    d.box(12, 80, 476, 26, t("<b>(a) Async Upload, Background Queue &amp; SSE (UC-01)</b>", "<b>(a) Tải lên bất đồng bộ, Hàng đợi &amp; SSE (UC-01)</b>"), fill="#DBEAFE", stroke="#1E3A8A", sw=1.1, font_size=14, align="left", arc=4)
    d.box(22, 236, 284, 24, t("<b>par</b> [Stream SSE  |  Run Pipeline]", "<b>par</b> [Luồng SSE  |  Chạy đường ống]"), fill="#DBEAFE", stroke="#2563EB", sw=1.0, font_size=14, align="left", arc=3)
    d.box(350, 326, 264, 24, t("<b>loop</b> [Stages 0..7 + Progress]", "<b>loop</b> [Chặng 0..7 + Tiến độ]"), fill="#DCFCE7", stroke="#059669", sw=1.0, font_size=14, align="left", arc=3)
    d.box(22, 540, 366, 24, t("<b>alt</b> [Upload / Upstream / Crash Faults]", "<b>alt</b> [Lỗi tải lên / Nguồn ngoài / Sập tiến trình]"), fill="#FEE2E2", stroke="#DC2626", sw=1.0, font_size=14, align="left", arc=3)
    d.box(12, 758, 526, 26, t("<b>(b) critical</b> [Atomic Instructor Override &amp; CIS Recalc (UC-03)]", "<b>(b) critical</b> [Ghi đè nguyên tử &amp; Tính lại CIS (UC-03)]"), fill="#FEF3C7", stroke="#B45309", sw=1.1, font_size=14, align="left", arc=4)

    # Dashed operand dividers
    d.edge(None, None, "", src_pt=(18, 314), dst_pt=(826, 314), orth=False, dashed=1, end_arrow="none", stroke="#2563EB", sw=1.1)
    d.edge(None, None, "", src_pt=(18, 614), dst_pt=(826, 614), orth=False, dashed=1, end_arrow="none", stroke="#DC2626", sw=1.0)
    d.edge(None, None, "", src_pt=(18, 668), dst_pt=(826, 668), orth=False, dashed=1, end_arrow="none", stroke="#DC2626", sw=1.0)

    def msg(i_from: int, i_to: int, y: float, text: str, *, dashed: int = 0, stroke: str = "#0F172A", open_arrow: bool = False, ox: float = 0.0, oy: float = -15.0, bg: str = "#FFFFFF") -> None:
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
            font_size=14,
            bold=not dashed,
            extra=f"labelBackgroundColor={bg};labelBorderColor=none;spacingLeft=3;spacingRight=3;",
        )

    # Generous headroom (+20px) for 1b. below (a) header pill!
    msg(0, 1, 154, t("1a. Upload<br/>draft", "1a. Tải<br/>bản thảo"), stroke="#1E3A8A", oy=-19, bg="#F8FAFC")
    msg(1, 2, 154, "1b. POST<br/>/api/essays", stroke="#1E3A8A", oy=-19, bg="#F8FAFC")
    msg(2, 5, 184, t("2. Atomic CAS quota + INSERT essay", "2. Giữ hạn mức CAS + lưu bài viết"), stroke="#6D28D9", bg="#F8FAFC")
    msg(2, 1, 220, t("3. HTTP 200 (id)<br/>+ queue task", "3. HTTP 200 (id)<br/>+ lập lịch nền"), dashed=1, stroke="#047857", open_arrow=True, oy=-19, bg="#F8FAFC")

    msg(1, 2, 304, "4. GET .../events<br/>(Bearer SSE)", stroke="#2563EB", oy=-19, bg="#EFF6FF")

    msg(2, 3, 374, t("5. Slot (≤3/≤2)", "5. Khe (≤3/≤2)"), stroke="#047857", bg="#FFFFFF")
    msg(3, 4, 412, t("6. TEI + 15+ APIs<br/>(SSRF guard)", "6. TEI + 15+ API<br/>(chặn SSRF)"), stroke="#B45309", oy=-19, bg="#FFFFFF")
    msg(4, 3, 452, t("7. Candidates +<br/>HTML metadata", "7. Ứng viên +<br/>siêu dữ liệu web"), dashed=1, stroke="#B45309", open_arrow=True, oy=-19, bg="#FFFFFF")
    msg(3, 2, 474, t("8a. Progress", "8a. Tiến độ"), dashed=1, stroke="#2563EB", open_arrow=True, bg="#FFFFFF")
    # 8b. centered at ox=-8 in pale-blue lane (209..346) -> ZERO intrusion into white loop box (x=346)!
    msg(2, 1, 488, t("8b. SSE frame", "8b. Khung SSE"), dashed=1, stroke="#2563EB", open_arrow=True, ox=-10, bg="#EFF6FF")
    msg(3, 5, 508, t("9. Persist citations, verdicts, CIS", "9. Lưu trích dẫn, phán quyết, CIS"), stroke="#6D28D9", bg="#FFFFFF")

    # 3 Explicit alt operands — VI preserves quota_charged: 1→0 and từ chối an toàn!
    msg(2, 0, 602, t("[corrupt/invalid] HTTP 400<br/>(pre-CAS; quota safe)", "[tệp hỏng/sai] HTTP 400<br/>(trước CAS; giữ hạn mức)"), dashed=1, stroke="#DC2626", open_arrow=True, oy=-19, bg="#FEF2F2")
    msg(4, 3, 656, t("[429/err] Fallback<br/>or Rate Abstain", "[429/lỗi] Dự phòng<br/>hoặc từ chối an toàn"), dashed=1, stroke="#B45309", open_arrow=True, oy=-19, bg="#FEF2F2")
    msg(3, 5, 698, t("[crash] CAS refund (quota_charged: 1→0)", "[sập] Hoàn CAS (quota_charged: 1→0)"), stroke="#DC2626", bg="#FEF2F2")
    msg(2, 1, 722, t("SSE error frame", "Khung lỗi SSE"), dashed=1, stroke="#DC2626", open_arrow=True, bg="#FEF2F2")

    # Panel (b) UC-03 — 10b. fits 100% inside 150px lane with zero touch on CITRA SPA bar; 13a/13b clean UML return!
    msg(0, 1, 828, t("10a. Submit<br/>override", "10a. Gửi yêu<br/>cầu ghi đè"), stroke="#B45309", oy=-19, bg="#FFFBEB")
    msg(1, 2, 870, "10b. POST .../verdicts/<br/>{vid}/override", stroke="#B45309", oy=-19, bg="#FFFBEB")
    msg(2, 5, 898, t("11. Update verdict + recalc CIS + audit_logs", "11. Cập nhật nhãn + tính lại CIS + audit_logs"), stroke="#6D28D9", bg="#FFFBEB")
    msg(5, 2, 922, t("12. COMMIT atomic SQLite WAL tx", "12. Xác nhận giao dịch WAL nguyên tử"), dashed=1, stroke="#6D28D9", open_arrow=True, bg="#FFFBEB")
    msg(2, 1, 944, t("13a. HTTP 200<br/>(verdict + CIS)", "13a. HTTP 200<br/>(nhãn + CIS)"), dashed=1, stroke="#047857", open_arrow=True, oy=-19, bg="#FFFBEB")
    msg(1, 0, 982, t("13b. Render<br/>updated CIS", "13b. Hiển thị<br/>CIS mới"), dashed=1, stroke="#047857", open_arrow=True, oy=-19, bg="#FFFBEB")
    return d


def build_fig3_3(vn: bool) -> DiagramBuilder:
    """Complete 18-Table Crow's Foot ERD: audit_logs.user, promo_redemptions, sessions.token (UQ),
    users->api_keys FK, >=45px/30px stems, crisp e_19 clearance below 2. citations, VI Phân vùng + kiểm toán bảo mật.
    """
    d = DiagramBuilder("p33", "fig3_3_data_model", 834, 1054)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # Band 1: Core Verification, Audit & Cache (5 Tables) — generous 76px vertical corridor between row 1 & row 2!
    d.box(32, 8, 792, 344, "", fill="#F0FDF4", stroke="#047857", sw=1.6)
    d.text(
        46,
        12,
        766,
        24,
        t("app.db (SQLite WAL, Migrations 0001–0014) — Band 1: Core Verification, Audit &amp; Cache (5 Tables)", "app.db (SQLite WAL, 0001–0014) — Phân vùng 1: Lõi kiểm chứng, Kiểm toán &amp; Bộ đệm (5 bảng)"),
        font_size=14,
        font_color="#065F46",
        bold=True,
        align="left",
    )

    # Row 1: y=44, 4 cols -> h = 30 + 80 + 8 = 118 -> bottom y = 162
    t_essays = d.erd_table(50, 44, 212, "1. essays", ["<b>PK</b> id · <b>FK</b> user_id, class_id", "filename · job_status", "cis_json · style_profile_json", "quota_charged · job_error"], hdr_fill="#047857", stroke="#047857")
    t_cit = d.erd_table(310, 44, 216, "2. citations", ["<b>PK</b> id · <b>FK</b> essay_id", "raw_text · citation_type", "mapping_status · confidence", "citation_link_json"], hdr_fill="#059669", stroke="#059669")
    t_verd = d.erd_table(576, 44, 234, "3. verdicts", ["<b>PK</b> id · <b>FK</b> essay_id", "label · confidence · features", "triggered_rules · is_overridden", "overridden_by"], hdr_fill="#059669", stroke="#059669")

    # Row 2: y=240 -> corridor y=162..240 (78px tall!)
    t_audit = d.erd_table(
        388,
        240,
        232,
        t("4. audit_logs (Append-Only*)", "4. audit_logs (Chỉ nối thêm*)"),
        ["<b>PK</b> id · <b>FK</b> verdict_id", "original_label → new_label", t("user · *preserved on reviewed", "user · *bảo toàn nếu đã duyệt")],
        hdr_fill="#B45309",
        stroke="#B45309",
    )
    d.erd_table(634, 240, 176, "5. citation_cache", ["<b>PK</b> id · cache_key (UQ)", "source · raw_response", "hit_count · last_hit_at"], hdr_fill="#0369A1", stroke="#0369A1")

    # essays -> citations: 48px straight horizontal stem (>=45px!)
    d.edge(t_essays, t_cit, "1:N", ex=1, ey=0.45, nx=0, ny=0.45, start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#059669", oy=-12)
    # e_19 essays -> verdicts: horizontal channel lowered to y=194 (32px below 2. citations bottom=162!)
    # Label 1:N at oy=-11 sits at y~175..191 -> 13px crisp whitespace below 2. citations green bottom border!
    d.edge(t_essays, t_verd, "1:N", ex=0.5, ey=1, nx=0.18, ny=1, pts=[(156, 194), (618, 194)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#059669", oy=-11)
    # verdicts -> audit_logs: drop 44px from y=162 to y=206, left to x=582, drop 34px (>=30px stub!) into audit_logs top y=240!
    d.edge(t_verd, t_audit, "1:N", ex=0.58, ey=1, nx=0.84, ny=0, pts=[(712, 206), (583, 206)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#B45309", ox=24, oy=-11)

    d.note(
        48,
        228,
        326,
        112,
        t(
            "<b>OWASP &amp; Law 91 Erasure (0014):</b><br/>SHA-256 session hashes; revocable share<br/>links; security_audit_events; erasure<br/>anonymizes reviewed/class essays",
            "<b>Bảo mật OWASP &amp; Luật 91 (0014):</b><br/>Băm SHA-256 phiên; liên kết chia sẻ thu hồi;<br/>security_audit_events; xóa tài khoản ẩn<br/>danh bài lớp học &amp; bài đã thẩm định",
        ),
    )

    # Band 2: Identity, Auth & OWASP Security Ledger (6 Tables) — includes users->api_keys FK + sessions.token (UQ)!
    d.box(32, 366, 792, 314, "", fill="#F8FAFC", stroke="#1E3A8A", sw=1.4, dashed=1)
    d.text(
        46,
        370,
        766,
        24,
        t("app.db — Band 2: Identity, Auth &amp; OWASP Security Ledger (6 Tables)", "app.db — Phân vùng 2: Định danh, Xác thực &amp; Sổ kiểm toán OWASP (6 bảng)"),
        font_size=14,
        font_color="#1E3A8A",
        bold=True,
        align="left",
    )

    # Row 1: y=402 -> users h=118 (bot 520); sessions/auth/api_keys h=98 (bot 500)
    t_users = d.erd_table(50, 402, 224, "6. users", ["<b>PK</b> id · username/email (UQ)", "role · can_override_verdicts", "plan_tier · quota_reset_at", "privacy_consented_at"], hdr_fill="#1E3A8A", stroke="#1E3A8A")
    t_sess = d.erd_table(320, 402, 152, "7. sessions", ["<b>PK</b> id · <b>FK</b> user_id", "token (SHA-256, UQ)", "expires_at"], hdr_fill="#1D4ED8", stroke="#1D4ED8")
    t_auth = d.erd_table(486, 402, 156, "8. auth_tokens", ["<b>PK</b> id · <b>FK</b> user_id", "token_hash (UQ)", "token_type · used_at"], hdr_fill="#1D4ED8", stroke="#1D4ED8")
    t_keys = d.erd_table(656, 402, 154, "9. api_keys", ["<b>PK</b> id · <b>FK</b> user_id", "key_hash (UQ)", "is_active · expires_at"], hdr_fill="#1D4ED8", stroke="#1D4ED8")

    # Row 2: y=584 -> corridor y=500..584 (84px tall!)
    d.erd_table(320, 584, 238, "10. security_audit_events", [t("<b>PK</b> id · actor_id (no FK)", "<b>PK</b> id · actor_id (không FK)"), "action · ip_address · created_at"], hdr_fill="#0F172A", stroke="#0F172A")
    d.erd_table(572, 584, 238, "11. essay_share_tokens", ["<b>PK</b> id · <b>FK</b> essay_id · created_by", "token_hash (UQ) · revoked_at"], hdr_fill="#0F172A", stroke="#0F172A")

    # users -> sessions: 46px straight horizontal Crow's Foot stem (>=45px), exact y = 446.0!
    # users: y=402, h=118 -> (446-402)/118 = 0.3729; sessions: y=402, h=98 -> (446-402)/98 = 0.4490
    d.edge(t_users, t_sess, "1:N", ex=1, ey=0.3729, nx=0, ny=0.4490, orth=False, start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#1D4ED8", oy=-12)
    # users -> auth_tokens: corridor at y=544 (stub up into auth_tokens bottom=500 is 44px >= 30px!)
    d.edge(t_users, t_auth, "1:N", ex=0.86, ey=1, nx=0.5, ny=1, pts=[(243, 544), (564, 544)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#1D4ED8", oy=-11)
    # NEW intra-band users -> api_keys: parallel corridor at y=566 (22px below auth_tokens wire, 66px stub up into api_keys!)
    d.edge(t_users, t_keys, "1:N", ex=0.62, ey=1, nx=0.5, ny=1, pts=[(189, 566), (733, 566)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#1D4ED8", ox=145, oy=-11)

    d.box(
        48,
        584,
        258,
        78,
        t("<b>OWASP Forensic Survival:</b><br/>security_audit_events has no FK<br/>to users (survives account erasure)", "<b>Lưu vết kiểm toán bảo mật OWASP:</b><br/>security_audit_events không có FK<br/>tới users (bền vững khi xóa tài khoản)"),
        fill="#FEF2F2",
        stroke="#DC2626",
        sw=1.1,
        font_size=14,
        font_color="#7F1D1D",
        align="left",
        extra="spacingLeft=6;",
    )

    # Left corridor users (1:N) -> essays cleanly outside Band 1 & Band 2 borders
    d.edge(t_users, t_essays, "", ex=0, ey=0.45, nx=0, ny=0.5, pts=[(16, 455), (16, 103)], start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#047857")
    d.box(2, 272, 36, 22, "<b>1:N</b>", fill="#F0FDF4", stroke="#047857", sw=0.8, font_size=14, font_color="#065F46", arc=4)

    # Band 3: Auxiliary Classrooms, Quota/Billing & Migrations (7 Tables -> 18 ORM Tables Total)
    d.box(32, 694, 792, 178, "", fill="#FAF5FF", stroke="#64748B", sw=1.3, dashed=1)
    d.text(
        46,
        698,
        766,
        24,
        t("app.db — Band 3: Auxiliary Classrooms, Quota/Billing &amp; Migrations (7 Tables → 18 ORM Tables Total)", "app.db — Phân vùng 3: Phụ trợ Lớp học, Hạn mức/Gói &amp; Di trú (7 bảng → Tổng 18 bảng ORM)"),
        font_size=14,
        font_color="#334155",
        bold=True,
        align="left",
    )

    # classes right=200, class_memberships left=246 -> 46px straight Crow's Foot stem (>=45px!), single-line titles!
    t_cls = d.erd_table(44, 730, 156, "12. classes", ["<b>PK</b> id · <b>FK</b> teacher_id", "name · join_code(UQ)", "created_at"], hdr_fill="#0F766E", stroke="#0F766E")
    t_mem = d.erd_table(246, 730, 184, "13. class_memberships", ["<b>PK</b> id · <b>FK</b> class_id", "<b>FK</b> student_id", "joined_at"], hdr_fill="#0F766E", stroke="#0F766E")
    d.erd_table(
        440,
        730,
        194,
        t("14–17. Quota / Billing (4)", "14–17. Hạn mức / Gói (4)"),
        ["billing_transactions", "promo_codes", "promo_redemptions", "processed_stripe_events"],
        hdr_fill="#64748B",
        stroke="#64748B",
    )
    d.erd_table(644, 730, 172, "18. schema_migrations", ["<b>PK</b> version (0001..0014)", "name · execution_ms", "checksum (SHA-256)"], hdr_fill="#475569", stroke="#475569")

    d.edge(t_cls, t_mem, "1:N", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, start_arrow="ERmandOne", end_arrow="ERzeroToMany", stroke="#0F766E", oy=-12)

    # Band 4: Offline Tier-0 Retrieval Stores
    d.box(32, 886, 792, 158, "", fill="#EFF6FF", stroke="#1D4ED8", sw=1.4)
    d.text(
        46,
        890,
        766,
        24,
        t("Offline Tier-0 Retrieval Stores (Separate Read-Only Artifacts — Outside app.db)", "Kho truy hồi ngoại tuyến Tầng 0 (Tách biệt chỉ đọc — Ngoài app.db)"),
        font_size=14,
        font_color="#1E3A8A",
        bold=True,
        align="left",
    )

    d.cylinder(
        46,
        924,
        378,
        104,
        t("<b>local_papers.db</b> (SQLite FTS5 BM25)<br/>129,187 rows (129,137 eval; 98.39% ACL)<br/>499/500 recall · 87.6 ms (at 128,626)", "<b>local_papers.db</b> (SQLite FTS5 BM25)<br/>129,187 bài (129,137 đánh giá; 98.39% ACL)<br/>Độ phủ 499/500 · 87.6 ms (mốc 128,626)"),
        fill="#DCFCE7",
        stroke="#047857",
        size=8,
    )
    d.icon("sqlite", 54, 962, 26, 26)
    d.icon("acl", 390, 962, 26, 26)

    d.card(
        438,
        928,
        374,
        96,
        t("Curated Classics Cache (In-Memory)", "Bộ đệm kinh điển (Trong bộ nhớ)"),
        t("102 CS / AI / NLP classics (104 keys) · &lt;1 ms<br/>Static read-only lookup (separate from SQLite)", "102 công trình kinh điển (104 khóa) · &lt;1 ms<br/>Bảng tra cứu tĩnh chỉ đọc (ngoài SQLite)"),
        icon_key="python",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#1D4ED8",
        title_color="#1E3A8A",
    )
    return d


def build_fig3_4(vn: bool) -> DiagramBuilder:
    """True UML 2.5 Deployment Diagram: 0.00px e_53 straight line, e_51 off 3D bevel, HTTPS/SSE >=10px clear,
    crisp EuroPMC, GROBID Runtime Cache, HTTPS/SMTPS, VI ≤2 tác vụ.
    """
    d = DiagramBuilder("p34", "fig3_4_deployment", 834, 790)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # 1. Left Node: Client Device
    c_cli = d.cube(8, 160, 152, 174, t("«device»\nClient Browser", "«device»\nTrình duyệt"), fill="#EFF6FF", stroke="#1E3A8A")
    d.icon("browser", 32, 228, 28, 28)
    d.icon("tls", 68, 228, 28, 28)
    d.text(28, 262, 124, 62, t("HTTPS TLS 1.2/1.3<br/>fetch() Stream SSE", "HTTPS TLS 1.2/1.3<br/>fetch() Stream SSE"), font_size=14, align="left")

    # 2. Center Host Cube: Docker Engine on GCE (x=206..600, inner 3D bevel at x=206+14=220!)
    d.cube(
        206,
        10,
        394,
        770,
        t("«executionEnvironment» Docker Host\n(GCE · 2 vCPU · 5.8 GiB · frontend/backend-net)", "«executionEnvironment» Máy chủ Docker\n(GCE · 2 vCPU · 5.8 GiB · frontend/backend-net)"),
        fill="#F8FAFC",
        stroke="#0F172A",
        sw=1.8,
    )
    d.icon("docker", 554, 32, 30, 30)

    # Container 1: integrity-web (left edge x=246 -> leaves 26px inner lane 220..246 for e_51 at x=232!)
    n_web = d.cube(246, 86, 342, 120, "«container» integrity-web (Nginx 1.27 + SPA)", fill="#ECFEFF", stroke="#0E7490")
    d.icon("nginx", 262, 128, 24, 24)
    d.icon("react", 290, 128, 24, 24)
    d.icon("letsencrypt", 318, 128, 24, 24)
    d.text(346, 122, 234, 78, t("Ports :80/:443 TLS · read_only<br/>CSP · HSTS · X-Request-ID<br/>proxy_buffering off → :8000", "Cổng :80/:443 TLS · read_only<br/>CSP · HSTS · X-Request-ID<br/>proxy_buffering off → :8000"), font_size=14, align="left")

    # Container 2: integrity-api
    n_api = d.cube(246, 232, 342, 248, "«container» integrity-api (FastAPI)", fill="#F0FDF4", stroke="#047857")
    d.icon("fastapi", 262, 272, 24, 24)
    d.icon("python", 290, 272, 24, 24)
    d.icon("onnx", 318, 272, 24, 24)
    d.text(
        346,
        266,
        234,
        88,
        t("Uvicorn --workers 1 · :8000<br/>cap_drop: ALL · read_only<br/>≤2 jobs · ONNX SBERT · SSE", "Uvicorn --workers 1 · :8000<br/>cap_drop: ALL · read_only<br/>≤2 tác vụ · ONNX SBERT · SSE"),
        font_size=14,
        align="left",
    )
    # n_ssrf: y=362, h=104 -> center Y = 414.0 EXACT!
    n_ssrf = d.card(
        260,
        362,
        312,
        104,
        t("Pinned-IP SSRF Egress Guard", "Lớp chặn SSRF ghim IP đầu ra"),
        t("SSRFSafeAsyncNetworkBackend:<br/>DNS pin · Block RFC 1918/6598<br/>TLS SNI · Untrusted URL/HTML", "SSRFSafeAsyncNetworkBackend:<br/>Ghim DNS · Chặn RFC 1918/6598<br/>TLS SNI · Bảo vệ URL/HTML"),
        icon_key="ssrf_shield",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FEF2F2",
        stroke="#DC2626",
        sw=1.5,
        title_color="#991B1B",
    )

    # Container 3: essay-check-grobid
    n_grob = d.cube(246, 506, 342, 144, "«container» essay-check-grobid (0.9.1-crf)", fill="#FFFBEB", stroke="#B45309")
    d.icon("tei", 262, 548, 24, 24)
    d.icon("java_duke", 290, 548, 24, 24)
    d.text(
        318,
        542,
        262,
        100,
        t("Internal backend-net :8070 · <b>4 GiB</b><br/><b>-Xmx768m</b> · ~3.1 GiB Wapiti CRF<br/>modelPreload=true · pdfalto=1024 MB<br/>concurrency=2 · 0 B swap", "Nội bộ backend-net :8070 · <b>4 GiB</b><br/><b>-Xmx768m</b> · ~3.1 GiB Wapiti CRF<br/>modelPreload=true · pdfalto=1024 MB<br/>concurrency=2 · 0 B swap"),
        font_size=14,
        align="left",
    )

    # Persistent Volumes Row inside Docker Host (clarifies ./data holds SHA-256 TEI cache; grobid-cache is runtime cache!)
    v_sql = d.cylinder(
        238,
        672,
        222,
        90,
        t("<b>«artifact» ./data Volume</b><br/>app.db · local_papers.db<br/>SHA-256 TEI XML cache", "<b>«artifact» Phân vùng ./data</b><br/>app.db · local_papers.db<br/>Đệm TEI XML SHA-256"),
        fill="#DCFCE7",
        stroke="#047857",
        size=8,
        extra="spacingLeft=24;",
    )
    d.icon("sqlite", 244, 710, 20, 20)
    d.cylinder(
        466,
        672,
        122,
        90,
        t("<b>grobid-cache</b><br/>GROBID<br/>Runtime Cache", "<b>grobid-cache</b><br/>Đệm thực thi<br/>GROBID"),
        fill="#FEF3C7",
        stroke="#B45309",
        size=8,
    )

    # 3. Right External Services (x=674..832, wide 74px pure-white gutter 600..674 so badges NEVER cross Docker Host border!)
    # ex_apis: y=246, h=240 -> ny=0.70 is 246 + 168 = 414.0 EXACT (matches n_ssrf center Y=414.0 with 0.00px slant!)
    ex_apis = d.cube(674, 246, 158, 240, t("«external»\n15+ APIs &amp; URLs", "«external»\n15+ API &amp; URL"), fill="#EFF6FF", stroke="#1D4ED8")
    for idx_i, ik in enumerate(["crossref", "openalex", "arxiv", "dblp", "epmc", "wayback"]):
        row, col = divmod(idx_i, 3)
        d.icon(ik, 692 + col * 42, 314 + row * 38, 26, 26)
    d.text(690, 398, 136, 78, t("Crossref, OpenAlex,<br/>arXiv, DBLP, EPMC,<br/>Wayback &amp; URLs", "Crossref, OpenAlex,<br/>arXiv, DBLP, EPMC,<br/>Wayback &amp; URL"), font_size=14, align="left")

    ex_pay = d.cube(674, 536, 158, 136, t("«external»\nAux. Gateways", "«external»\nCổng phụ trợ"), fill="#F8FAFC", stroke="#64748B")
    d.icon("payment", 692, 608, 24, 24)
    d.text(720, 602, 108, 64, t("OAuth2 · SMTP<br/>Stripe / VNPay<br/>(optional)", "OAuth2 · SMTP<br/>Stripe / VNPay<br/>(tùy chọn)"), font_size=14, align="left")

    # Clean Non-Colliding Connections!
    # HTTPS / SSE badge shifted left (x=88..196 -> 10px clear gap before Docker Host left border x=206!)
    d.edge(c_cli, n_web, "", ex=1, ey=0.35, nx=0, ny=0.5, pts=[(184, 221), (184, 146)], stroke="#0E7490", sw=1.7)
    d.box(88, 114, 108, 24, "<b>HTTPS / SSE</b>", fill="#FFFFFF", stroke="#0E7490", sw=0.9, font_size=14, font_color="#0E7490", arc=4)

    d.edge(n_web, n_api, "HTTP :8000", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857", ox=52, bold=True)
    d.edge(n_api, n_grob, "TEI :8070", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", ox=50, bold=True)
    # e_51 vertical shaft shifted from x=216 to x=232 (12px right of inner 3D bevel x=220, 14px left of n_grob x=246!)
    d.edge(n_api, v_sql, "", ex=0.0, ey=0.88, nx=0.12, ny=0, pts=[(232, 450), (232, 660), (265, 660)], dashed=1, stroke="#047857", sw=1.3)
    # Strictly vertical drop from n_grob to grobid-cache center (466+61=527)
    d.edge(None, None, "", src_pt=(527, 650), dst_pt=(527, 672), orth=False, dashed=1, stroke="#B45309", sw=1.3)

    # e_53: 0.00px straight horizontal line (y=414.0 -> y=414.0)! HTTPS badge cleanly inside 600..674 gutter!
    d.edge(n_ssrf, ex_apis, "", ex=1, ey=0.5, nx=0, ny=0.70, orth=False, stroke="#DC2626", sw=1.7)
    d.box(609, 382, 56, 24, "<b>HTTPS</b>", fill="#FFFFFF", stroke="#DC2626", sw=0.9, font_size=14, font_color="#991B1B", arc=4)

    # Aux. Gateways -> HTTPS / SMTPS cleanly inside 600..674 gutter!
    d.edge(n_api, ex_pay, "", ex=1, ey=0.94, nx=0, ny=0.5, pts=[(637, 465), (637, 604)], stroke="#64748B", sw=1.4)
    d.box(604, 546, 66, 42, "<b>HTTPS /<br/>SMTPS</b>", fill="#FFFFFF", stroke="#64748B", sw=0.9, font_size=14, font_color="#334155", arc=4)
    return d


def build_fig4_1(vn: bool) -> DiagramBuilder:
    """8-Layer Pipeline Architecture: typed inter-layer contracts, graceful degradation fallback strip,
    11+VN (12 formats), 0.72/0.90, VI Đối sánh / Nơi công bố / REST tải tệp (Multipart), zero orphan wraps.
    """
    d = DiagramBuilder("p41", "fig4_1_architecture", 820, 812)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    inp = d.card(
        166,
        10,
        488,
        60,
        t("Manuscript Input (PDF / DOCX / BibTeX / RIS)", "Tài liệu đầu vào (PDF / DOCX / BibTeX / RIS)"),
        t("Uploaded via Multipart REST or Sandbox Endpoint", "Tải lên qua REST tải tệp (Multipart) hoặc Sandbox"),
        icon_key="doc_pdf",
        icon_size=28,
        title_size=15,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1E3A8A",
        sw=1.6,
        title_color="#1E3A8A",
    )

    p1_box = d.box(16, 98, 788, 222, "", fill="#F8FAFC", stroke="#2563EB", sw=1.3, dashed=1)
    d.text(
        28,
        102,
        764,
        24,
        t("Phase I: Ingestion, Structural Linking &amp; Multi-Registry Retrieval (Layers 1–4)", "Giai đoạn I: Trích xuất, Liên kết cấu trúc &amp; Truy hồi đa nguồn (Tầng 1–4)"),
        font_size=14,
        font_color="#1E3A8A",
        bold=True,
        align="left",
    )

    # Clean cards + typed contract pills cleanly BELOW card bottoms inside each Phase box (zero corner straddling!)
    l1 = d.card(26, 134, 174, 148, t("L1. Parsing", "T1. Trích xuất"), t("GROBID TEI +<br/>PyMuPDF/OCR<br/>11+VN (12 formats)<br/>NFC, TOC &amp; URL", "GROBID TEI +<br/>PyMuPDF/OCR<br/>11+VN (12 chuẩn)<br/>NFC, lọc &amp; URL"), icon_key="tei", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    l2 = d.card(224, 134, 174, 148, t("L2. Merging", "T2. Hợp nhất"), t("Work-level dedup.,<br/>canonical grouping<br/>&amp; inline citation<br/>union", "Khử trùng lặp công<br/>trình, gom nhóm<br/>&amp; hợp nhất dấu<br/>trích dẫn"), icon_key="merge", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    l3 = d.card(422, 134, 174, 148, t("L3. Linking", "T3. Liên kết"), t("Bidirectional 7-tier<br/>cascade (tei_link<br/>→ no_keys)<br/>8 mapping states", "Liên kết hai chiều<br/>7 bậc (tei_link<br/>→ no_keys)<br/>8 trạng thái khớp"), icon_key="link", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    l4 = d.card(620, 134, 174, 148, t("L4. Retrieval", "T4. Truy hồi"), t("Tier 0–3 (15+ APIs)<br/>SSRF Link/Wayback<br/>&amp; Top-3 Abstract<br/>Enrichment", "Tầng 0–3 (15+ API)<br/>SSRF / Wayback &amp;<br/>Bổ sung tóm tắt<br/>top-3 ưu tiên"), icon_key="globe", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#047857", title_color="#065F46")

    d.edge(inp, p1_box, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#1E3A8A", sw=1.7)
    d.edge(l1, l2, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#1D4ED8", sw=1.6)
    d.edge(l2, l3, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#1D4ED8", sw=1.6)
    d.edge(l3, l4, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#047857", sw=1.6)

    # Typed inter-layer contract pills cleanly beneath arrows inside Phase I (y=290..312, clear of card bottom 282!)
    d.box(176, 290, 72, 22, "<b>Citation[]</b>", fill="#EFF6FF", stroke="#93C5FD", sw=0.9, font_size=14, font_color="#1E3A8A", arc=4)
    d.box(378, 290, 66, 22, "<b>Canon[]</b>", fill="#EFF6FF", stroke="#93C5FD", sw=0.9, font_size=14, font_color="#1E3A8A", arc=4)
    d.box(580, 290, 58, 22, "<b>Link[]</b>", fill="#ECFDF5", stroke="#6EE7B7", sw=0.9, font_size=14, font_color="#065F46", arc=4)

    d.box(16, 372, 788, 246, "", fill="#F0FDF4", stroke="#059669", sw=1.3, dashed=1)
    d.text(
        28,
        376,
        764,
        24,
        t("Phase II: Multimodal Matching, Neuro-Symbolic Verification, Scoring &amp; Delivery (Layers 5–8)", "Giai đoạn II: Đối sánh đa phương thức, Kiểm chứng Nơ-ron–Ký hiệu &amp; Giao diện (Tầng 5–8)"),
        font_size=14,
        font_color="#065F46",
        bold=True,
        align="left",
    )

    l5 = d.card(26, 410, 176, 168, t("L5. Matching", "T5. Đối sánh"), t("RapidFuzz + SBERT<br/>Author 1-1 + Venue<br/>+ Context VI↔EN<br/>→ <b>MatchFeatures</b>", "RapidFuzz + SBERT<br/>Tác giả + Nơi công<br/>bố + Ngữ cảnh VI↔EN<br/>→ <b>MatchFeatures</b>"), icon_key="neural", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#059669", title_color="#065F46")
    l6 = d.card(228, 410, 182, 168, t("L6. Verify", "T6. Kiểm chứng"), t("69 Symbolic Rules<br/>+ 16D MLR<br/>α∈{0.72, 0.90}<br/>+ Platt → <b>Verdict</b>", "69 Luật ký hiệu<br/>+ 16D MLR<br/>α∈{0.72, 0.90}<br/>+ Platt → <b>Phán quyết</b>"), icon_key="scale", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#B45309", title_color="#92400E")
    l7 = d.card(436, 410, 168, 168, t("L7. CIS &amp; Fix", "T7. CIS &amp; Sửa"), t("5-Component<br/><b>CIS [0–100]</b> +<br/>BibTeX / DOCX<br/>Auto-Repair", "5 thành phần<br/><b>CIS [0–100]</b> +<br/>Tự chuẩn hóa<br/>BibTeX / DOCX"), icon_key="cis_clean", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#1D4ED8", title_color="#1E3A8A")
    l8 = d.card(630, 410, 164, 168, t("L8. API &amp; UI", "T8. API &amp; UI"), t("FastAPI REST +<br/>ReadableStream<br/>SSE + React 18<br/>(EN / VI)", "FastAPI REST +<br/>ReadableStream<br/>SSE + React 18<br/>(EN / VI)"), icon_key="fastapi", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#0E7490", title_color="#0E7490")

    # L4 -> L5 typed SourceResult contract cleanly along far-left corridor
    d.edge(
        l4,
        l5,
        t("SourceResult (candidates + abstracts)", "SourceResult (ứng viên + tóm tắt)"),
        ex=0.5,
        ey=1,
        nx=0,
        ny=0.5,
        pts=[(707, 348), (6, 348), (6, 494)],
        stroke="#047857",
        sw=1.7,
        oy=-14,
        bold=True,
        font_color="#065F46",
    )
    d.edge(l5, l6, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#059669", sw=1.7)
    d.edge(l6, l7, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#B45309", sw=1.6)
    d.edge(l7, l8, "", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#1D4ED8", sw=1.6)

    d.box(186, 586, 58, 22, "<b>x∈ℝ¹⁶</b>", fill="#ECFDF5", stroke="#6EE7B7", sw=0.9, font_size=14, font_color="#065F46", arc=4)
    d.box(386, 586, 74, 22, "<b>Verdict[]</b>", fill="#FFFBEB", stroke="#FCD34D", sw=0.9, font_size=14, font_color="#92400E", arc=4)
    d.box(580, 586, 74, 22, "<b>CIS+Fix</b>", fill="#EFF6FF", stroke="#93C5FD", sw=0.9, font_size=14, font_color="#1E3A8A", arc=4)

    # Graceful Degradation Contracts banner directly fulfilling the caption & Ch.4 §4.1!
    d.box(
        16,
        634,
        788,
        66,
        t(
            "<b>Graceful Degradation Fallbacks:</b>  <b>L1</b> GROBID unavailable → PyMuPDF + pdfplumber / OCR  ·  "
            "<b>L4</b> HTTP 429 / outage → Tier-0 FTS5 (129,187) + API_EXHAUSTED  ·  <b>L6</b> insufficient evidence → safe <b>UNRESOLVED</b>",
            "<b>Cơ chế hạ cấp an toàn:</b>  <b>T1</b> GROBID gián đoạn → PyMuPDF + pdfplumber / OCR  ·  "
            "<b>T4</b> HTTP 429 / lỗi mạng → FTS5 Tầng 0 (129,187) + API_EXHAUSTED  ·  <b>T6</b> thiếu chứng cứ → <b>UNRESOLVED</b> an toàn",
        ),
        fill="#FFFBEB",
        stroke="#D97706",
        sw=1.3,
        dashed=1,
        font_size=14,
        font_color="#78350F",
        align="left",
        extra="spacingLeft=10;spacingRight=8;",
    )

    out = d.card(
        68,
        720,
        626,
        74,
        t("Auditable Verification Report &amp; Classroom Analytics", "Báo cáo kiểm chứng truy vết được &amp; Phân tích lớp học"),
        t("CIS [0–100] · 5-Class Verdicts · Rule Trace · Healed DOCX / PDF / JSON / BibTeX", "CIS [0–100] · 5 nhãn phán quyết · Vết luật · Xuất DOCX đã sửa / PDF / JSON / BibTeX"),
        icon_key="shield_ok",
        icon_size=28,
        title_size=15,
        sub_size=14,
        fill="#DCFCE7",
        stroke="#047857",
        sw=1.6,
        title_color="#065F46",
    )
    # Route L8 -> out cleanly around the right margin (zero slicing across degradation strip!)
    d.edge(l8, out, "", ex=0.5, ey=1, nx=1, ny=0.5, pts=[(712, 624), (812, 624), (812, 757)], stroke="#047857", sw=1.6)
    return d


def build_fig4_2(vn: bool) -> DiagramBuilder:
    """Layer 1 & 2 Ingestion & Extraction — ZERO micro Z-kinks (every drop vertically aligned!), mentions pdfplumber."""
    d = DiagramBuilder("p42", "fig4_2_extraction", 784, 608)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # Row 2 card centers: p1=136, p2=392, p3=648!
    # Row 1 aligned so p1 (136) & p2 (392) lie DIRECTLY under in_pdf, and p3 (648) directly under in_str!
    in_pdf = d.card(66, 12, 396, 62, t("Academic PDF Input", "Tệp PDF học thuật"), t("Digital or Scanned Manuscript", "Bản thảo số hoặc bản quét OCR"), icon_key="doc_pdf", icon_size=26, title_size=15, sub_size=14, fill="#EFF6FF", stroke="#1E3A8A", title_color="#1E3A8A")
    in_str = d.card(528, 12, 240, 62, t("Structured Inputs", "Đầu vào cấu trúc"), "DOCX · BibTeX · RIS", icon_key="multifile", icon_size=26, title_size=15, sub_size=14, fill="#F5F3FF", stroke="#6D28D9", title_color="#5B21B6")

    p1 = d.card(16, 114, 240, 110, "GROBID 0.9.1-crf (TEI)", t("Primary PDF parser; keeps<br/>columns &amp; XML &lt;ref target&gt;", "Bộ phân tích PDF chính;<br/>giữ cột &amp; thẻ &lt;ref target&gt;"), icon_key="tei", icon_size=26, title_size=14, sub_size=14, fill="#ECFDF5", stroke="#047857", title_color="#065F46")
    p2 = d.card(272, 114, 240, 110, t("PyMuPDF + pdfplumber", "PyMuPDF + pdfplumber"), t("2-col native text, donor URLs<br/>&amp; Tesseract OCR fallback", "Văn bản 2 cột, sửa URL<br/>&amp; OCR Tesseract PDF quét"), icon_key="pymupdf", icon_size=26, title_size=14, sub_size=14, fill="#FFFBEB", stroke="#B45309", title_color="#92400E")
    p3 = d.card(528, 114, 240, 110, t("Native Format Readers", "Bộ đọc định dạng gốc"), t("python-docx, BibTeX &amp; RIS<br/>lossless field extraction", "python-docx, BibTeX &amp; RIS<br/>trích trường không mất mát"), icon_key="multifile", icon_size=26, title_size=14, sub_size=14, fill="#F5F3FF", stroke="#6D28D9", title_color="#5B21B6")

    # 3 pure 0.00-px-jog straight vertical arrows from Row 1 -> Row 2!
    # p1 center=136 -> ex=(136-66)/396 = 0.1768; p2 center=392 -> ex=(392-66)/396 = 0.8232; p3 center=648 -> ex=0.5!
    d.edge(in_pdf, p1, "", ex=0.1768, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857", sw=1.6)
    d.edge(in_pdf, p2, "", ex=0.8232, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", sw=1.6)
    d.edge(in_str, p3, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#6D28D9", sw=1.6)

    # Row 3: full-width merger (x=16..768, w=752) so all 3 drops from Row 2 are 0.00-px straight vertical!
    mrg = d.card(
        16,
        262,
        752,
        84,
        t("Hybrid DocumentParser Merger, TOC Filter &amp; Normalization", "Bộ hợp nhất lai DocumentParser, Lọc mục lục &amp; Chuẩn hóa"),
        t("Merges GROBID TEI + regex donors · Discards TOC dot-leaders · Repairs wrapped DOIs<br/>Normalizes VNI/TCVN3 → NFC Unicode · Preserves VN diacritics (e.g., Ho / Hồ)", "Hợp nhất GROBID TEI + regex · Lọc mục lục dấu chấm · Sửa DOI/URL ngắt dòng<br/>Chuẩn hóa VNI/TCVN3 → NFC Unicode · Bảo toàn dấu tiếng Việt (vd: Ho / Hồ)"),
        icon_key="merge",
        icon_size=28,
        title_size=15,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1E3A8A",
        sw=1.6,
        title_color="#1E3A8A",
    )
    # p1 center=136 -> nx=(136-16)/752 = 0.1596; p2 center=392 -> nx=0.5; p3 center=648 -> nx=(648-16)/752 = 0.8404
    d.edge(p1, mrg, "", ex=0.5, ey=1, nx=0.1596, ny=0, orth=False, stroke="#047857", sw=1.6)
    d.edge(p2, mrg, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", sw=1.6)
    d.edge(p3, mrg, "", ex=0.5, ey=1, nx=0.8404, ny=0, orth=False, stroke="#6D28D9", sw=1.6)

    # Row 4: c11 (x=16, w=452 -> center=242), vnl (x=484, w=284 -> center=626)
    c11 = d.card(
        16,
        384,
        452,
        120,
        t("11 CitationFormat Modules (Priority 100→70)", "11 bộ tách CitationFormat (Ưu tiên 100→70)"),
        t("APA (100), IEEE (90), ACM (88), Harvard (85), Vancouver (80),<br/>Nature (78), CSE (77), ACS (76), AMA (75), Chicago (70),<br/>MLA (70) — Dominant StyleDetector voting", "APA (100), IEEE (90), ACM (88), Harvard (85), Vancouver (80),<br/>Nature (78), CSE (77), ACS (76), AMA (75), Chicago (70),<br/>MLA (70) — Bỏ phiếu chuẩn chủ đạo StyleDetector"),
        icon_key="python",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#1D4ED8",
        sw=1.5,
        title_color="#1E3A8A",
    )
    vnl = d.card(
        484,
        384,
        284,
        120,
        t("VN Legal Helper (Dedicated)", "Bộ tách Luật VN (Riêng)"),
        t("VN Statutory Parser:<br/>Luật, Nghị định, Thông tư,<br/>Quyết định + issuing authority", "Bộ tách pháp quy VN:<br/>Luật, Nghị định, Thông tư,<br/>Quyết định + cơ quan ban hành"),
        icon_key="scale",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FEF3C7",
        stroke="#B45309",
        sw=1.5,
        title_color="#92400E",
    )
    # Pure straight vertical drops from mrg -> c11 (x=242 -> ex=(242-16)/752 = 0.3005) and mrg -> vnl (x=626 -> ex=(626-16)/752 = 0.8112)
    d.edge(mrg, c11, "", ex=0.3005, ey=1, nx=0.5, ny=0, orth=False, stroke="#1D4ED8", sw=1.6)
    d.edge(mrg, vnl, "", ex=0.8112, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", sw=1.6)

    # Row 5: Output bar aligned with full width (x=16..768, w=752) -> 2 pure straight vertical drops!
    out = d.box(
        16,
        540,
        752,
        52,
        t("<b>Output:</b> Structured Inline[] + ReferenceList[] + StyleProfile → Layer 2 Merging &amp; Layer 3 Linking", "<b>Đầu ra:</b> Trích dẫn nội văn[] + Danh mục[] + StyleProfile → Tầng 2 Hợp nhất &amp; Tầng 3 Liên kết"),
        fill="#DCFCE7",
        stroke="#047857",
        sw=1.5,
        font_size=14,
    )
    d.edge(c11, out, "", ex=0.5, ey=1, nx=0.3005, ny=0, orth=False, stroke="#047857", sw=1.6)
    d.edge(vnl, out, "", ex=0.5, ey=1, nx=0.8112, ny=0, orth=False, stroke="#047857", sw=1.6)
    return d


def build_fig4_3(vn: bool) -> DiagramBuilder:
    """Bidirectional Citation Linking (Alg 4.1):
    - 7. no_keys ONLY feeds missing_reference!
    - Steps 1-6 feed Resolved/Neutral (left green rail) & Linked Body Issues (in_text_mismatch, ambiguous_mapping, style_inconsistent)!
    - Steps 8-9 Post-Linking Audit feeds Bib-Side Issues (uncited_reference, duplicate_reference)!
    - 5. author_year separated from 6. fuzzy (difflib 0.84 vs Jaccard 0.80); 3. arxiv_exact 'Direct'; ZERO micro Z-kinks!
    """
    d = DiagramBuilder("p43", "fig4_3_linking", 812, 748)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    i1a = d.card(36, 10, 344, 62, t("1A. Inline Body Markers", "1A. Dấu trích dẫn nội văn"), t("[1], [1–3], [14a, 14b], (Author, 2020a)", "[1], [1–3], [14a, 14b], (Tác giả, 2020a)"), icon_key="doc_pdf", icon_size=26, title_size=14, sub_size=14, fill="#EFF6FF", stroke="#1E3A8A", title_color="#1E3A8A")
    i1b = d.card(424, 10, 356, 62, t("1B. Bibliography Entries", "1B. Mục danh mục tham khảo"), t("Structured ReferenceList[] + TEI xml:id", "Danh mục tham khảo cấu trúc + TEI xml:id"), icon_key="multifile", icon_size=26, title_size=14, sub_size=14, fill="#ECFDF5", stroke="#047857", title_color="#065F46")

    # Spine spans x=116..680 (w=564) so i1a center=208 and i1b center=602 drop 100% STRAIGHT vertically!
    spine = d.box(116, 100, 564, 44, t("<b>Dual-Index Spine</b> (TEI ID · DOI · arXiv · Index · Surname+Year)", "<b>Trục chỉ mục kép</b> (TEI ID · DOI · arXiv · Chỉ số · Họ+Năm)"), fill="#DBEAFE", stroke="#1D4ED8", sw=1.6, font_size=14)
    d.edge(i1a, spine, "", ex=0.5, ey=1, nx=0.1631, ny=0, orth=False, stroke="#1E3A8A", sw=1.6)
    d.edge(i1b, spine, "", ex=0.5, ey=1, nx=0.8617, ny=0, orth=False, stroke="#047857", sw=1.6)

    # Steps 1-7: x=38, w=500 -> center = 288 (lies straight under spine x=116..680 at ex=(288-116)/564 = 0.3050 -> ZERO Z-kink!)
    steps = [
        ("1. tei_link", "0.98", t("GROBID &lt;ref target='#bN'&gt; XML pointer", "Con trỏ XML &lt;ref target='#bN'&gt; GROBID"), "#ECFDF5", "#047857"),
        ("2. doi_exact", "0.95", t("Normalized DOI equality match", "Khớp chính xác DOI đã chuẩn hóa"), "#ECFDF5", "#047857"),
        ("3. arxiv_exact", "0.95", t("Direct normalized arXiv identifier match", "Khớp trực tiếp mã arXiv đã chuẩn hóa"), "#ECFDF5", "#047857"),
        ("4. numeric_index", "0.90", t("[1], ranges [1–3], composite [14a, 14b]", "[1], dải [1–3], trích dẫn ghép [14a, 14b]"), "#EFF6FF", "#1D4ED8"),
        ("5. author_year", "0.90", t("Surname+year+suffix; difflib fallback (τ=0.84)", "Họ+năm+hậu tố; dự phòng difflib (τ=0.84)"), "#EFF6FF", "#1D4ED8"),
        ("6. fuzzy", "0.65", t("Word-set title Jaccard (τ=0.80, conf=0.65·s)", "Khớp mờ Jaccard tiêu đề (τ=0.80, 0.65·s)"), "#FFFBEB", "#B45309"),
        ("7. no_keys", "0.00", t("No key match → missing_reference only", "Không khớp khóa → chỉ missing_reference"), "#FEF2F2", "#DC2626"),
    ]
    prev_id = spine
    step_ids = []
    y0 = 166
    for idx, (mname, wt, desc, fl, st) in enumerate(steps):
        sy = y0 + idx * 56
        sid = d.box(
            38,
            sy,
            500,
            44,
            f"<b>{mname}</b> (w={wt}) — {desc}",
            fill=fl,
            stroke=st,
            sw=1.4,
            font_size=14,
            align="left",
            extra="spacingLeft=8;spacingRight=4;",
        )
        step_ids.append(sid)
        if idx == 0:
            # Pure straight vertical drop from spine -> step 1 (x=288 -> ex=0.3050)!
            d.edge(spine, sid, "", ex=0.3050, ey=1, nx=0.5, ny=0, orth=False, stroke="#1D4ED8", sw=1.5)
        else:
            d.edge(prev_id, sid, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#64748B", sw=1.2)
        prev_id = sid

    # Left green collector rail from Steps 1-6 -> Resolved / Neutral (2)
    for idx in range(6):
        sy_mid = y0 + idx * 56 + 22
        d.edge(None, None, "", src_pt=(38, sy_mid), dst_pt=(16, sy_mid), orth=False, end_arrow="none", stroke="#047857", sw=1.3)
    d.edge(None, None, "", src_pt=(16, y0 + 22), dst_pt=(16, 594), orth=False, end_arrow="none", stroke="#047857", sw=1.5)

    # Right amber collector rail from Steps 1-6 -> Linked Body Issues (in_text_mismatch, ambiguous_mapping, style_inconsistent)!
    # Bus at x=558 (20px right of steps right edge=538, 22px left of side cards x=580!)
    for idx in range(6):
        sy_mid = y0 + idx * 56 + 22
        d.edge(None, None, "", src_pt=(538, sy_mid), dst_pt=(558, sy_mid), orth=False, end_arrow="none", stroke="#B45309", sw=1.3)
    d.edge(None, None, "", src_pt=(558, y0 + 22), dst_pt=(558, 594), orth=False, end_arrow="none", stroke="#B45309", sw=1.5)

    # Right side cards (x=580, w=216 -> right=796):
    # Card 1: manual_review (w=1.00)
    man = d.card(
        580,
        172,
        216,
        142,
        "manual_review\n(w = 1.00)",
        t("Instructor override:<br/>POST /api/essays/{id}/<br/>verdicts/{vid}/override", "Ghi đè giảng viên:<br/>POST /api/essays/{id}/<br/>verdicts/{vid}/override"),
        icon_key="teacher",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FEF9C3",
        stroke="#CA8A04",
        sw=1.5,
        title_color="#854D0E",
    )
    # Card 2: Steps 8-9 Post-Linking Audit (Alg 4.1 Steps 8-9: DuplicateDetector + B \ C_cited!)
    post = d.card(
        580,
        366,
        216,
        162,
        t("Steps 8–9:\nPost-Link Audit", "Bước 8–9:\nHậu kiểm danh mục"),
        t("DuplicateDetector (≥0.92)<br/>&amp; Uncited set B \\ C_cited<br/>(runs after Steps 1–6)", "DuplicateDetector (≥0.92)<br/>&amp; Chưa trích B \\ C_cited<br/>(chạy sau Bước 1–6)"),
        icon_key="merge",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FEE2E2",
        stroke="#DC2626",
        sw=1.5,
        title_color="#991B1B",
    )
    # Clean C-bracket from 1B Bibliography Entries right side -> Steps 8-9 Post-Link Audit right side (ZERO stair-step!)
    d.edge(i1b, post, "", ex=1, ey=0.5, nx=1, ny=0.5, pts=[(808, 41), (808, 447)], stroke="#DC2626", sw=1.3, dashed=1)

    # Bottom 4 Diagnostic Buckets covering ALL 8 exact CitationMappingStatus states (2 + 1 + 3 + 2 = 8)!
    o_ok = d.box(16, 626, 174, 108, t("<b>Resolved / Neutral (2)</b><br/>matched<br/>unresolved", "<b>Hợp lệ / Trung tính (2)</b><br/>matched<br/>unresolved"), fill="#DCFCE7", stroke="#047857", sw=1.5, font_size=14)
    o_mis = d.box(202, 626, 172, 108, t("<b>No-Key Orphan (1)</b><br/>missing_reference<br/>(only 7. no_keys)", "<b>Mồ côi (1)</b><br/>missing_reference<br/>(chỉ 7. no_keys)"), fill="#FEE2E2", stroke="#DC2626", sw=1.5, font_size=14)
    o_bod = d.box(386, 626, 206, 108, t("<b>Linked Body Issues (3)</b><br/>in_text_mismatch<br/>ambiguous_mapping (0.50)<br/>style_inconsistent", "<b>Lỗi thân bài đã nối (3)</b><br/>in_text_mismatch<br/>ambiguous_mapping (0.50)<br/>style_inconsistent"), fill="#FEF3C7", stroke="#B45309", sw=1.5, font_size=14)
    o_bib = d.box(604, 626, 192, 108, t("<b>Bib-Side Issues (2)</b><br/>uncited_reference<br/>duplicate_reference<br/>→ s_link", "<b>Lỗi danh mục (2)</b><br/>uncited_reference<br/>duplicate_reference<br/>→ s_link"), fill="#FEE2E2", stroke="#DC2626", sw=1.5, font_size=14)

    # 1. Left green rail (Steps 1-6) -> Resolved / Neutral
    d.edge(None, o_ok, "", src_pt=(16, 594), nx=0.30, ny=0, pts=[(68, 594)], stroke="#047857", sw=1.6)
    # 2. 7. no_keys (center x=288) -> ONLY missing_reference (center x=288) -> 100% STRAIGHT VERTICAL DROP!
    d.edge(step_ids[6], o_mis, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#DC2626", sw=1.7)
    # 3. Right amber rail (Steps 1-6 at x=558) -> Linked Body Issues (o_bod center x=489)
    d.edge(None, o_bod, "", src_pt=(558, 594), nx=0.5, ny=0, pts=[(489, 594)], stroke="#B45309", sw=1.6)
    # 4. Steps 8-9 Post-Link Audit (center x=688) -> Bib-Side Issues (o_bib x=604..796, center x=700 -> ex=0.555 -> straight drop!)
    d.edge(post, o_bib, "", ex=0.555, ey=1, nx=0.5, ny=0, orth=False, stroke="#DC2626", sw=1.6)
    # 5. manual_review dashed override -> Resolved / Neutral (routed cleanly at y=574 with arc jumps!)
    d.edge(man, o_ok, "", ex=0.14, ey=1, nx=0.80, ny=0, pts=[(610, 338), (570, 338), (570, 574), (155, 574)], dashed=1, stroke="#CA8A04", sw=1.4)
    return d


def build_fig4_4(vn: bool) -> DiagramBuilder:
    """4-Tier Retrieval Waterfall (CRIT-02 + MED-V4):
    - Tier 1: Core Parallel APIs (Crossref, OpenAlex) + Domain Promotion (DataCite, TechStandard: RFC/PyPI/NPM/GitHub, HF Hub)
    - Tier 2: Domain Specialists (DBLP, crisp EuroPMC, DOAJ, HAL/OpenAIRE, NCBI/bioRxiv, OpenLib/Google Books)
              + Ordered Post-Tier Fallback ((i) Global DOI RA, (ii) arXiv 2.5, (iii) Wikidata/OpenCitations)
    - Red Parallel Egress Rail (Pinned-IP SSRF): ONLY LinkValidator (per-hop SSRF check), SafeHtmlMeta (no orphan trang), Wayback CDX
    - Post-Retrieval Abstract Enrichment OUTSIDE red rail, fed AFTER candidate selection, using generic 'enrich' icon!
    - VI: → Tầng 5 Đối sánh, Tier 0->1 'Không trúng / độ tương đồng thấp'.
    """
    d = DiagramBuilder("p44", "fig4_4_retrieval", 826, 874)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # Pre-screen Router & SQLite Cache
    pre = d.card(
        14,
        10,
        554,
        66,
        t("Pre-Screen Router &amp; SQLite citation_cache (doi:/arxiv:/url:)", "Bộ định tuyến &amp; Bộ đệm SQLite citation_cache (doi:/arxiv:/url:)"),
        t("Cache hit (&lt;5 ms) skips WAN · Extracts DOI, arXiv, URL &amp; title keys", "Trúng đệm (&lt;5 ms) bỏ qua WAN · Tách khóa DOI, arXiv, URL &amp; tiêu đề"),
        icon_key="sqlite",
        icon_size=28,
        title_size=14,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1E3A8A",
        sw=1.6,
        title_color="#1E3A8A",
    )

    # Tier 0: Sub-100 ms Offline Index
    t0 = d.box(14, 98, 554, 112, "", fill="#ECFDF5", stroke="#047857", sw=1.5)
    d.text(24, 102, 534, 24, t("Tier 0: Sub-100 ms Offline Index (87.6 ms at 128,626 · Zero Net)", "Tầng 0: Chỉ mục ngoại tuyến &lt;100 ms (87.6 ms/128,626 · 0 mạng)"), font_size=14, font_color="#065F46", bold=True, align="left")
    d.card(26, 132, 266, 68, "local_papers.db (FTS5)", t("129,187 records · 98.39% ACL", "129,187 bài · 98.39% ACL"), icon_key="acl", icon_size=26, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#047857", title_color="#065F46")
    d.card(304, 132, 252, 68, t("Curated Classics (RAM)", "Kinh điển (RAM)"), t("102 works (104 keys) · &lt;1 ms", "102 bài (104 khóa) · &lt;1 ms"), icon_key="python", icon_size=26, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#047857", title_color="#065F46")

    # Tier 1: Core Parallel APIs + Tier 1 Domain Promotion (PyPI/TechStandard & HF Hub PROMOTED HERE; DOI RA MOVED OUT!)
    t1 = d.box(14, 242, 554, 154, "", fill="#EFF6FF", stroke="#1D4ED8", sw=1.5)
    d.text(24, 246, 534, 24, t("Tier 1: Core Parallel APIs + Domain-Cued Promotion", "Tầng 1: API lõi song song + Ưu tiên theo lĩnh vực"), font_size=14, font_color="#1E3A8A", bold=True, align="left")
    # Row 1a: Default Core APIs (2 wide crisp cards)
    d.card(26, 274, 262, 50, t("Crossref (Core)", "Crossref (Lõi)"), t("DOI + Retraction Watch", "DOI + Retraction Watch"), icon_key="crossref", icon_size=26, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#93C5FD", title_color="#1E3A8A")
    d.card(298, 274, 258, 50, t("OpenAlex (Core)", "OpenAlex (Lõi)"), t("Works + Abstracts", "Công trình + Tóm tắt"), icon_key="openalex", icon_size=26, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#93C5FD", title_color="#1E3A8A")
    # Row 1b: Tier 1 Promotion (DataCite, TechStandard: RFC/PyPI/NPM/GitHub, HF Hub)
    d.card(26, 332, 148, 56, "DataCite", t("Non-CR DOI", "DOI ngoài CR"), icon_key="datacite", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#60A5FA", title_color="#1E3A8A")
    d.card(182, 332, 232, 56, "TechStandard (PyPI)", "RFC / PyPI / NPM / GitHub", icon_key="pypi", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#60A5FA", title_color="#1E3A8A")
    d.card(422, 332, 134, 56, "HF Hub", t("Models/Data", "Mô hình/DL"), icon_key="hf", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#60A5FA", title_color="#1E3A8A")

    # Tier 2: Domain Specialists (6 cards incl. NCBI/bioRxiv & Google Books!) + Ordered Post-Tier Fallback (DOI RA, arXiv 2.5, Wikidata/OpenCitations!)
    t2 = d.box(14, 424, 554, 240, "", fill="#FFFBEB", stroke="#B45309", sw=1.5)
    d.text(24, 428, 534, 24, t("Tier 2: Domain Specialists &amp; Ordered Post-Tier Fallback", "Tầng 2: Cơ sở dữ liệu chuyên ngành &amp; Dự phòng hậu Tầng 2"), font_size=14, font_color="#92400E", bold=True, align="left")

    # Specialists 2x3 grid (w=172 each, h=46, crisp vector icons!)
    spec_rows = [
        [("dblp", "DBLP", "CS / AI"), ("epmc", "EuroPMC", t("Biomed", "Y sinh")), ("doaj", "DOAJ", t("Open Journals", "Tạp chí mở"))],
        [("hal", "HAL / OpenAIRE", t("EU Open", "Kho mở EU")), ("ncbi", "NCBI / bioRxiv", t("PubMed/Pre.", "Y sinh/Tiền in")), ("gbooks", t("OpenLib / Books", "OpenLib / Sách"), "Google Books")],
    ]
    for r_i, row_items in enumerate(spec_rows):
        by = 456 + r_i * 54
        for c_i, (ik, lbl, sub) in enumerate(row_items):
            bx = 26 + c_i * 178
            d.card(bx, by, 172, 48, lbl, sub, icon_key=ik, icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#FCD34D", title_color="#92400E", pad_right=4)

    # Ordered Post-Tier Fallback sub-strip inside Tier 2 (single-line header + generous clearance above cards!)
    d.box(24, 566, 534, 90, "", fill="#FEF3C7", stroke="#D97706", sw=1.1, dashed=1, arc=6)
    d.text(32, 570, 518, 22, t("Post-Tier Fallback: (i) Global DOI RA  →  (ii) arXiv (2.5)  →  (iii) Wikidata", "Dự phòng hậu T2: (i) Global DOI RA  →  (ii) arXiv (2.5)  →  (iii) Wikidata"), font_size=14, font_color="#92400E", bold=True, align="left")
    d.card(32, 598, 152, 50, "(i) DOI RA", t("Global Handle", "Handle toàn cầu"), icon_key="doi", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#D97706", title_color="#92400E", pad_right=4)
    d.card(194, 598, 152, 50, "(ii) arXiv (2.5)", t("Serialized API", "API tuần tự"), icon_key="arxiv", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#D97706", title_color="#92400E", pad_right=4)
    d.card(356, 598, 194, 50, "(iii) Wikidata", "OpenCitations", icon_key="wikidata", icon_size=24, title_size=14, sub_size=14, fill="#FFFFFF", stroke="#D97706", title_color="#92400E", pad_right=4)

    # Tier 3 (Optional Opt-In)
    t3 = d.box(
        14,
        690,
        554,
        42,
        t("<b>Tier 3 (Optional Opt-In):</b> Serper / SerpAPI — Disabled by default; API-key gated", "<b>Tầng 3 (Tùy chọn):</b> Serper / SerpAPI — Tắt mặc định; cần khóa API"),
        fill="#F1F5F9",
        stroke="#64748B",
        sw=1.3,
        dashed=1,
        font_size=14,
        align="left",
        extra="spacingLeft=10;",
    )

    # POST-RETRIEVAL Abstract Enrichment (OUTSIDE red SSRF rail, fed AFTER candidate selection, generic 'enrich' icon!)
    enrich = d.card(
        14,
        752,
        554,
        58,
        t("Post-Retrieval Consensus &amp; Abstract Enrich", "Đồng thuận ứng viên &amp; Bổ sung tóm tắt hậu truy hồi"),
        t("After candidate selection: top 3 of 9 priority adapters fill missing abstracts", "Sau chọn ứng viên: truy vấn tối đa 3/9 nguồn ưu tiên bổ sung tóm tắt thiếu"),
        icon_key="enrich",
        icon_size=28,
        title_size=14,
        sub_size=14,
        fill="#ECFDF5",
        stroke="#047857",
        sw=1.5,
        title_color="#065F46",
    )

    # Right Column: Parallel Egress Rail (Pinned-IP SSRF) — ONLY the 3 SSRF URL modules (slightly wider so VI has 0 orphan wraps!)
    rail = d.box(588, 10, 228, 548, "", fill="#FEF2F2", stroke="#DC2626", sw=1.5)
    d.text(594, 16, 216, 44, t("Parallel Egress Rail\n(Pinned-IP SSRF)", "Luồng song song\n(Chặn SSRF ghim IP)"), font_size=14, font_color="#991B1B", bold=True)
    d.icon("ssrf_shield", 687, 66, 30, 30)

    d.card(
        598,
        112,
        208,
        130,
        "LinkValidator",
        t("HEAD/GET liveness,<br/>RFC 2606 fake URL,<br/>per-hop SSRF check", "Kiểm tra URL sống,<br/>RFC 2606 URL giả,<br/>kiểm SSRF từng chặng"),
        icon_key="tls",
        icon_size=24,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#DC2626",
        title_color="#991B1B",
        pad_right=4,
    )
    d.card(
        598,
        258,
        208,
        130,
        "SafeHtmlMeta",
        t("Reads ≤128 KB head,<br/>&lt;title&gt; / JSON-LD<br/>&amp; Soft-404 guard", "Đọc ≤128 KB đầu,<br/>&lt;title&gt; / JSON-LD<br/>&amp; lọc Soft-404"),
        icon_key="globe",
        icon_size=24,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#DC2626",
        title_color="#991B1B",
        pad_right=4,
    )
    d.card(
        598,
        404,
        208,
        136,
        "Wayback CDX",
        t("Internet Archive<br/>fallback for dead<br/>HTTP 404/410 URLs", "Kho Internet Archive<br/>khôi phục liên kết<br/>chết HTTP 404/410"),
        icon_key="wayback",
        icon_size=24,
        title_size=14,
        sub_size=14,
        fill="#FFFFFF",
        stroke="#B45309",
        title_color="#92400E",
        pad_right=4,
    )

    # Vertical progression arrows (center x = 14 + 277 = 291)
    d.edge(pre, t0, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857", sw=1.5)
    d.edge(t0, t1, t("Miss / low sim", "Không trúng / độ tương đồng thấp"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#1D4ED8", ox=128 if vn else 64, bold=True)
    d.edge(t1, t2, t("Fallback", "Dự phòng"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", ox=50, bold=True)
    d.edge(t2, t3, t("If key set", "Nếu bật"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, dashed=1, stroke="#64748B", ox=48)
    d.edge(t3, enrich, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857", sw=1.5)
    # Pre-screen -> SSRF rail (exact horizontal y = 43.0! rail y=10, h=548 -> ny=(43-10)/548 = 0.0602)
    d.edge(pre, rail, "", ex=1, ey=0.5, nx=0, ny=0.0602, orth=False, stroke="#DC2626", sw=1.6)

    # Output Bar — VI uses Đối sánh (NOT So khớp!)
    d.box(
        14,
        828,
        802,
        42,
        t("<b>Output:</b> SourceResult (ranked candidates[], abstracts, url_status, html_meta, api_errors[]) → Layer 5 Matching", "<b>Đầu ra:</b> SourceResult (ứng viên[], tóm tắt, trạng thái URL, html_meta, lỗi API[]) → Tầng 5 Đối sánh"),
        fill="#DCFCE7",
        stroke="#047857",
        sw=1.5,
        font_size=14,
    )
    # Strictly vertical 0.00-px-slant drops into Output bar!
    d.edge(None, None, "", src_pt=(291, 810), dst_pt=(291, 828), orth=False, stroke="#047857", sw=1.6)
    d.edge(None, None, "", src_pt=(702, 558), dst_pt=(702, 828), orth=False, stroke="#DC2626", sw=1.6)
    return d


def build_fig4_5(vn: bool) -> DiagramBuilder:
    """Layer 5 Multimodal Evidence Matching Engine (at 0.95\\textwidth -> W_bbox<=776 -> >=7.16 pt!):
    - Arial bold 'ngữ nghĩa' with ZERO kerning gap
    - Zero orphan Hồ) / Năm, wraps + semicolon before particles/tiền tố
    - Restores VI↔EN in EN & '& bảo vệ từ vựng' in VI
    - Widened 18px jump-arc clearance between parallel vertical buses!
    """
    d = DiagramBuilder("p45", "fig4_5_matching", 792, 650)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    in1 = d.card(
        10,
        152,
        180,
        118,
        t("Parsed Citation", "Trích dẫn tách"),
        t("Title, Authors, Year,<br/>Venue, DOI, Context", "Tiêu đề, Tác giả,<br/>Năm, Nơi công bố,<br/>DOI, Ngữ cảnh"),
        icon_key="doc_pdf",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1E3A8A",
        title_color="#1E3A8A",
    )
    in2 = d.card(
        10,
        366,
        180,
        118,
        "SourceCandidate",
        t("Canonical Metadata<br/>+ Enriched Abstract", "Siêu dữ liệu chuẩn<br/>+ Tóm tắt bổ sung"),
        icon_key="fts5",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#ECFDF5",
        stroke="#047857",
        title_color="#065F46",
    )

    # Middle column: x=242, w=366 -> right=608 (18px bus separation: bus1 x=206, bus2 x=224!)
    m1 = d.card(
        242,
        14,
        366,
        130,
        t("1. Dual Title Fidelity", "1. Độ trung thực tiêu đề kép"),
        t("RapidFuzz token_set_ratio + Levenshtein<br/>+ SBERT e(·) [384-d] (MiniLM / ONNX)<br/><b>Score = max(fuzzy, semantic)</b>", "RapidFuzz token_set_ratio + Levenshtein<br/>+ SBERT e(·) [384-d] (MiniLM / ONNX)<br/><b>Điểm = max(mờ, ngữ nghĩa)</b>"),
        icon_key="multiling",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1D4ED8",
        title_color="#1E3A8A",
    )
    m2 = d.card(
        242,
        162,
        366,
        130,
        t("2. 1-to-1 Author Reconciliation", "2. Đối chiếu tác giả 1-1"),
        t("Greedy bipartite surname matching;<br/>ASCII fold + VN surnames (<b>Lê, Lý, Võ, Đỗ, Hồ</b>);<br/>particles (Van/De/Du) &amp; et al.", "Khớp họ hai phía 1-1; lược dấu nhưng<br/>giữ họ ngắn (<b>Lê, Lý, Võ, Đỗ, Hồ</b>);<br/>tiền tố (Van/De/Du) &amp; et al."),
        icon_key="student",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#ECFDF5",
        stroke="#047857",
        title_color="#065F46",
    )
    m3 = d.card(
        242,
        310,
        366,
        130,
        t("3. Year, Venue &amp; DOI Signals", "3. Tín hiệu Năm, Nơi công bố &amp; DOI"),
        t("Year Δ tolerance (±1 preprint grace)<br/>VenueNormalizer (aliases &amp; acronyms)<br/>DOI Exact Equality (separate bit)", "Sai lệch năm (±1 bản tiền in)<br/>VenueNormalizer (tên tắt &amp; bí danh)<br/>Khớp DOI chính xác (bit riêng biệt)"),
        icon_key="doi",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFBEB",
        stroke="#B45309",
        title_color="#92400E",
    )
    m4 = d.card(
        242,
        458,
        366,
        172,
        t("4. Semantic Context Alignment", "4. Đối chiếu ngữ cảnh trích dẫn"),
        t("Hierarchical Sentence Pooling (Eq. 2.1):<br/><b>max(s_doc, 0.65·max(sᵢ) + 0.35·s_doc)</b><br/><b>Bilingual VI↔EN Bridge (+0.08)</b><br/>Stance contradiction &amp; lexical guards", "Gộp câu phân cấp (PT 2.1):<br/><b>max(s_doc, 0.65·max(sᵢ) + 0.35·s_doc)</b><br/><b>Cầu nối học thuật VI↔EN (+0.08)</b><br/>Mâu thuẫn lập trường &amp; bảo vệ từ vựng"),
        icon_key="onnx",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#F5F3FF",
        stroke="#6D28D9",
        title_color="#5B21B6",
    )

    out = d.card(
        636,
        222,
        148,
        196,
        t("MatchFeatures\n&amp; 16D Vector x", "MatchFeatures\n&amp; Véc-tơ 16D x"),
        t("10 base cues +<br/>6 interaction<br/>terms<br/>→ <b>Layer 6</b>", "10 tín hiệu gốc<br/>+ 6 đặc trưng<br/>tương tác<br/>→ <b>Tầng 6</b>"),
        icon_key="vec16",
        icon_size=24,
        title_size=14,
        sub_size=14,
        fill="#DCFCE7",
        stroke="#047857",
        sw=1.7,
        title_color="#065F46",
        pad_right=4,
    )

    # Exact port-aligned orthogonal waypoints with wide 18px bus separation (x=206 vs x=224 -> crisp jump arcs!)
    for target in (m1, m2, m3, m4):
        _, by, _, bh = d._coords[target]
        y_top_port = round(by + bh * 0.34, 1)
        y_bot_port = round(by + bh * 0.66, 1)
        y_mid_port = round(by + bh * 0.50, 1)
        d.edge(in1, target, "", ex=1, ey=0.5, nx=0, ny=0.34, pts=[(206, 211), (206, y_top_port)], stroke="#1E3A8A", sw=1.2)
        d.edge(in2, target, "", ex=1, ey=0.5, nx=0, ny=0.66, pts=[(224, 425), (224, y_bot_port)], stroke="#047857", sw=1.2)
        d.edge(target, out, "", ex=1, ey=0.5, nx=0, ny=0.5, pts=[(622, y_mid_port), (622, 320)], stroke="#047857", sw=1.4)
    return d


def build_fig4_6(vn: bool) -> DiagramBuilder:
    """Layer 6 Neuro-Symbolic Verification & Platt Calibration:
    - Wide 64px channels around 16D x / Flags and C_sym / P_ML (zero border/shaft collision!)
    - Leading zeros (0.01, 0.99, 0.05) and explicit spaced δ_style > 0
    - 'Tương tác' included in VI top-left card
    - Bottom Z-kinks eliminated (straight vertical drops into CitationVerdict)!
    """
    d = DiagramBuilder("p46", "fig4_6_neurosymbolic", 836, 606)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    i_ml = d.card(
        10,
        48,
        208,
        134,
        "MatchFeatures → x",
        t("16D vector x ∈ ℝ¹⁶<br/>Title, Author, Year,<br/>Venue, Context, Inter.", "Véc-tơ 16D x ∈ ℝ¹⁶<br/>Tiêu đề, Tác giả, Năm,<br/>Nơi công bố, Ngữ cảnh,<br/>Tương tác"),
        icon_key="vec16",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1D4ED8",
        title_color="#1E3A8A",
        pad_right=6,
    )
    i_sy = d.card(
        10,
        266,
        208,
        142,
        t("Provenance Flags", "Cờ nguồn gốc rời rạc"),
        t("is_retracted, url_status,<br/>HTTP 429, doi_ra,<br/>VN statutory rules", "is_retracted, url_status,<br/>HTTP 429, doi_ra,<br/>quy tắc pháp luật VN"),
        icon_key="shield_ok",
        icon_size=26,
        title_size=14,
        sub_size=14,
        fill="#FFFBEB",
        stroke="#B45309",
        title_color="#92400E",
        pad_right=6,
    )

    # Gap 1 = 64px (218..282) for '16D x' & 'Flags'; Col 2: x=282, w=216 (right=498); Gap 2 = 64px (498..562); Col 3: x=562, w=264 (right=826)
    ml = d.card(
        282,
        48,
        216,
        134,
        "HybridMLScorer (MLR)",
        t("L2 Multinomial Log. Reg.<br/>C = 0.25 · Balanced<br/>→ <b>P_ML(y | x)</b>", "Hồi quy Logistic L2<br/>C = 0.25 · Cân bằng<br/>→ <b>P_ML(y | x)</b>"),
        icon_key="neural",
        icon_size=24,
        title_size=14,
        sub_size=14,
        fill="#EFF6FF",
        stroke="#1D4ED8",
        sw=1.6,
        title_color="#1E3A8A",
    )
    sym = d.card(
        282,
        266,
        216,
        142,
        t("SymbolicRules (69 R-*)", "Luật ký hiệu (69 R-*)"),
        t("Order 0 + Groups 1–16:<br/>Deterministic verdicts<br/>→ <b>y_sym, C_sym, rules</b>", "Bậc 0 + Nhóm 1–16:<br/>Phán quyết tất định<br/>→ <b>y_sym, C_sym, rules</b>"),
        icon_key="scale",
        icon_size=24,
        title_size=14,
        sub_size=14,
        fill="#FFFBEB",
        stroke="#B45309",
        sw=1.6,
        title_color="#92400E",
        pad_right=4,
    )

    fuse = d.box(
        562,
        118,
        264,
        116,
        t("<b>Monotonic Blend</b><br/>p_blend = α·C_sym + (1−α)·P_ML<br/>(α ∈ {0.72, 0.90} · Label y_sym<br/>never inverted by ML)", "<b>Hòa trộn đơn điệu</b><br/>p_blend = α·C_sym + (1−α)·P_ML<br/>(α ∈ {0.72, 0.90} · Nhãn y_sym<br/>không bị đảo bởi ML)"),
        fill="#F0FDF4",
        stroke="#059669",
        sw=1.6,
        font_size=14,
    )

    platt = d.card(
        562,
        278,
        264,
        134,
        "PlattCalibrator",
        t("z = logit(p_blend)<br/>P_cal = clip(σ(az+b), 0.01, 0.99)<br/>max(0.05, P_cal−δ_style) if δ_style &gt; 0", "z = logit(p_blend)<br/>P_cal = clip(σ(az+b), 0.01, 0.99)<br/>max(0.05, P_cal−δ_style) nếu δ_style &gt; 0"),
        icon_key="platt_clean",
        icon_size=24,
        title_size=14,
        sub_size=14,
        fill="#ECFDF5",
        stroke="#047857",
        sw=1.6,
        title_color="#065F46",
        pad_right=4,
    )

    # Wide output box (x=72..768, w=696) so BOTH sym (cx=390) and platt (cx=694) drop 100% STRAIGHT VERTICALLY!
    out = d.card(
        72,
        472,
        696,
        116,
        t("Layer 6 Output: CitationVerdict", "Đầu ra Tầng 6: CitationVerdict"),
        t("<b>label</b> ∈ {VERIFIED, METADATA_ERROR, SUSPECTED_HALLUCINATION,<br/>UNRESOLVED, RESOURCE} · <b>P_cal</b> ∈ {0} ∪ [0.01, 0.99] · <b>triggered_rules[]</b> → L7 CIS", "<b>nhãn</b> ∈ {VERIFIED, METADATA_ERROR, SUSPECTED_HALLUCINATION,<br/>UNRESOLVED, RESOURCE} · <b>P_cal</b> ∈ {0} ∪ [0.01, 0.99] · <b>vết luật</b> → T7 CIS"),
        icon_key="shield_ok",
        icon_size=28,
        title_size=15,
        sub_size=14,
        fill="#DCFCE7",
        stroke="#047857",
        sw=1.7,
        title_color="#065F46",
    )

    # Wide 64px Gap 1 (218..282): ox=-4, oy=-17 lifts labels cleanly off arrow shafts & well clear of arrowheads/box borders!
    d.edge(i_ml, ml, "16D x", ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#1D4ED8", ox=-4, oy=-17, extra="labelBackgroundColor=none;")
    d.edge(i_sy, sym, t("Flags", "Cờ"), ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#B45309", ox=-4, oy=-17, extra="labelBackgroundColor=none;")
    d.edge(i_ml, sym, "", ex=0.5, ey=1, nx=0.25, ny=0, pts=[(114, 224), (336, 224)], dashed=1, stroke="#64748B")

    # Wide 64px Gap 2 (498..562): vertical shaft at x=530 -> labels P_ML & C_sym cleanly centered with generous margins!
    d.edge(ml, fuse, "", ex=1, ey=0.5, nx=0, ny=0.35, pts=[(530, 115), (530, 159)], stroke="#1D4ED8", sw=1.5)
    d.text(500, 86, 60, 22, "<b>P_ML</b>", font_size=14, font_color="#1D4ED8")
    d.edge(sym, fuse, "", ex=1, ey=0.35, nx=0, ny=0.72, pts=[(530, 316), (530, 202)], stroke="#B45309", sw=1.5)
    d.text(498, 322, 64, 22, "<b>C_sym</b>", font_size=14, font_color="#B45309")

    d.edge(fuse, platt, "p_blend", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#059669", ox=44, bold=True)

    # Pure 0.00-px-jog straight vertical drops into out (x=72, w=696)!
    # sym cx=390 -> nx=(390-72)/696 = 0.4569; platt cx=694 -> nx=(694-72)/696 = 0.8937
    d.edge(sym, out, "y_sym, rules[]", ex=0.5, ey=1, nx=0.4569, ny=0, orth=False, stroke="#B45309", ox=-62, bold=True)
    d.edge(platt, out, t("P_cal", "P_cal"), ex=0.5, ey=1, nx=0.8937, ny=0, orth=False, stroke="#047857", ox=32, bold=True)
    return d


def build_fig4_7(vn: bool) -> DiagramBuilder:
    """Guarded Symbolic Decision Flow (CRIT-03 + H7 + M3 + L1 + Pair-5 Localization/Wrap):
    - R-RETRACTED-PAPER at Step 8 Post-Calibration Override; Order 0 fake/dead URL guard on Diamond 1 right branch.
    - Pure VN verdict headers matching Hình 2.1 & Hình 5.2; widened o_g32 (w=268) so R-FUTURE-YEAR-KNOWN-AUTHOR stays on ONE unbroken line!
    - Spaced α ∈ {0.72, 0.90}; exact 0.00-px horizontal/vertical drops; ZERO Z-jogs!
    """
    d = DiagramBuilder("p47", "fig4_7_decision_flow", 844, 910)
    def t(en: str, vi: str) -> str:
        return vi if vn else en

    # Center X axis = 440 (x=4..840 -> span=836, w_eff=876, min_print=7.02 pt >= 7.0 pt!)
    st = d.box(245, 10, 390, 44, t("<b>Input:</b> Citation + SourceResult + MatchFeatures", "<b>Đầu vào:</b> Trích dẫn + Kết quả nguồn + MatchFeatures"), fill="#EFF6FF", stroke="#1E3A8A", sw=1.5, font_size=14)

    # Diamond 1 — Order 0 (center x=440, y=78..178 -> center Y = 128.0 EXACT!)
    d0 = d.diamond(318, 78, 244, 100, t("Order 0: Resource or\nVN Statutory Check?", "Bậc 0: Tài nguyên hay\nVăn bản Luật VN?"))
    d.edge(st, d0, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#1E3A8A", sw=1.5)

    # Left & Right Order 0 cards: center Y = 128.0 EXACT!
    o_res = d.card(4, 82, 246, 92, t("RESOURCE", "Tài nguyên"), t("Valid web/std/dataset<br/>or valid VN statute", "Web/chuẩn hợp lệ<br/>hoặc Luật VN hợp lệ"), icon_key="resource", icon_size=26, title_size=14, sub_size=14, fill="#E0F2FE", stroke="#0369A1", title_color="#075985")
    o_vnl = d.card(610, 78, 230, 100, t("META / HALLUC.", "Lỗi siêu dữ liệu / Ảo giác"), t("Fake/dead web URL guard;<br/>VNLegalVerifier conflict /<br/>fabricated statute", "Chặn URL web giả/chết;<br/>Luật VN sai thẩm quyền /<br/>bịa văn bản"), icon_key="scale", icon_size=22, title_size=14, sub_size=14, fill="#FEF3C7", stroke="#B45309", title_color="#92400E", pad_right=4)

    d.edge(d0, o_res, t("Valid", "Hợp lệ"), ex=0, ey=0.5, nx=1, ny=0.5, orth=False, stroke="#0369A1", oy=-15, bold=True)
    d.edge(d0, o_vnl, t("Fault", "Lỗi"), ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#B45309", oy=-15, bold=True)

    # Diamond 2 — Groups 1-4 (center x=440, y=222..334 -> w=240, h=112, center Y = 278.0 EXACT; generous inner text clearance!)
    d14 = d.diamond(320, 222, 240, 112, t("Groups 1–4: Hard Guardrail\nor Known Paper (G3)?", "Nhóm 1–4: Rào chắn cứng\nhay Bài kinh điển (N3)?"))
    d.edge(d0, d14, t("Academic", "Học thuật"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#334155", ox=50, bold=True)

    # Left exit (x=4..266, w=262, h=116, center Y=278.0 EXACT): top-left icon beside header so full 248px width below keeps
    # R-FUTURE-YEAR-KNOWN-AUTHOR on ONE completely unbroken line in BOTH EN & VN!
    o_g32_title = t("VERIF. / META_ERR", "Hợp lệ / Lỗi siêu dữ liệu")
    o_g32_body = t(
        "G3: R-KNOWN-PAPER<br/>G2 (→ metadata_error):<br/>R-FUTURE-YEAR-KNOWN-AUTHOR",
        "N3: R-KNOWN-PAPER<br/>N2 (→ Lỗi siêu dữ liệu):<br/>R-FUTURE-YEAR-KNOWN-AUTHOR",
    )
    o_g32_html = (
        f"<div style='padding-left:28px;margin-bottom:4px;'><b><font color='#92400E' style='font-size:14px'>{o_g32_title}</font></b></div>"
        f"<div style='line-height:1.30;'><font color='#334155' style='font-size:14px'>{o_g32_body}</font></div>"
    )
    o_g32 = d.box(
        4,
        220,
        262,
        116,
        o_g32_html,
        fill="#FEF3C7",
        stroke="#B45309",
        sw=1.4,
        font_size=14,
        align="left",
        valign="middle",
        extra="spacingLeft=8;spacingRight=6;",
    )
    d.icon("scale", 12, 236, 20, 20)

    # Right exit: x=630..840 (w=210) -> 70px arrow gap; ox=-6, oy=-16 puts 'Fabricated'/'Bịa đặt' cleanly clear of borders!
    o_hal = d.card(
        630,
        222,
        210,
        112,
        t("SUSPECTED_HALLUC.", "Nghi ngờ ảo giác"),
        t("G1–2, G4: Fake URL /<br/>Chimeric DOI / No Record", "N1–2, N4: URL giả /<br/>DOI lai / Không bản ghi"),
        icon_key="alert_red",
        icon_size=22,
        title_size=14,
        sub_size=14,
        fill="#FEE2E2",
        stroke="#DC2626",
        title_color="#991B1B",
        pad_right=4,
    )

    d.edge(d14, o_g32, t("G3 / G2", "N3 / N2"), ex=0, ey=0.5, nx=1, ny=0.5, orth=False, stroke="#B45309", ox=3, oy=-16, bold=True, extra="labelBackgroundColor=none;")
    d.edge(d14, o_hal, t("Fabricated", "Bịa đặt"), ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#DC2626", ox=-2, oy=-16, bold=True, extra="labelBackgroundColor=none;")

    # Diamond 3 — Group 5 (center x=440, y=380..484 -> center Y = 432.0 EXACT; right tip=562, o_unr left=630 -> 68px gap!)
    d5 = d.diamond(318, 380, 244, 104, t("Group 5: API Outage /\nRate Limit / No-CSL?", "Nhóm 5: Lỗi API / Cạn\nhạn mức / Thiếu CSL?"))
    d.edge(d14, d5, t("Pass", "Qua"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#334155", ox=34, bold=True)

    # Right exit: y=384, h=96 -> center Y = 432.0 EXACT (0.00-px horizontal arrow; w=218 keeps VN 'HTTP 429 · DOI thiếu CSL' unbroken!)
    o_unr = d.card(
        622,
        384,
        218,
        96,
        t("UNRESOLVED", "Chưa xác định"),
        t("HTTP 429 · No-CSL DOI<br/>Unindexed Book (G5)", "HTTP 429 · DOI thiếu CSL<br/>Sách chưa chỉ mục (N5)"),
        icon_key="teacher",
        icon_size=22,
        title_size=14,
        sub_size=14,
        fill="#F1F5F9",
        stroke="#475569",
        title_color="#1E293B",
        pad_right=4,
    )
    d.edge(d5, o_unr, t("Abstain", "Từ chối"), ex=1, ey=0.5, nx=0, ny=0.5, orth=False, stroke="#475569", ox=-4, oy=-16, bold=True, extra="labelBackgroundColor=none;")

    # Groups 6-16 Multimodal Evidence + 16D MLR + Platt (center x=440)
    g616 = d.card(
        145,
        532,
        590,
        78,
        t("Groups 6–16: Multimodal Evidence + 16D MLR + Platt", "Nhóm 6–16: Luật đa phương thức + 16D MLR + Platt"),
        t("Title, Author, Year, Venue, Context · α ∈ {0.72, 0.90} · Platt [0.01, 0.99]", "Tiêu đề, Tác giả, Năm, Nơi công bố, Ngữ cảnh · α ∈ {0.72, 0.90} · Platt [0.01, 0.99]"),
        icon_key="platt_clean",
        icon_size=28,
        title_size=15,
        sub_size=14,
        fill="#ECFDF5",
        stroke="#047857",
        sw=1.6,
        title_color="#065F46",
    )
    d.edge(d5, g616, t("Sufficient Evidence", "Đủ chứng cứ"), ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857", ox=74 if not vn else 56, bold=True)

    # Step 8 Post-Calibration Override (x=48..832, w=784, center=440 -> straight vertical drop from g616 AND into all 4 verdicts!)
    s8 = d.card(
        48,
        640,
        784,
        72,
        t("Step 8 Post-Calibration Override (G1: R-RETRACTED-PAPER)", "Bước 8 Ghi đè hậu hiệu chỉnh (N1: R-RETRACTED-PAPER)"),
        t("If is_retracted: downgrade VERIFIED / UNRESOLVED → METADATA_ERROR (after G1–G16 &amp; Platt)", "Nếu is_retracted: hạ Hợp lệ / Chưa xác định → Lỗi siêu dữ liệu (sau N1–N16 &amp; Platt)"),
        icon_key="scale",
        icon_size=28,
        title_size=14,
        sub_size=14,
        fill="#FEF3C7",
        stroke="#B45309",
        sw=1.6,
        title_color="#92400E",
    )
    d.edge(g616, s8, "", ex=0.5, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", sw=1.6)

    # 4 Final Verdict Boxes (x=4..840; centers: f1=101, f2=312, f3=528, f4=743 — ALL inside s8 x=48..832 -> 4 pure straight vertical drops!)
    f1 = d.box(4, 754, 194, 52, t("<b>VERIFIED</b>", "<b>Hợp lệ</b>"), fill="#DCFCE7", stroke="#047857", sw=1.6, font_size=14, font_color="#065F46")
    f2 = d.box(214, 754, 196, 52, t("<b>METADATA_ERROR</b>", "<b>Lỗi siêu dữ liệu</b>"), fill="#FEF3C7", stroke="#B45309", sw=1.6, font_size=14, font_color="#92400E")
    f3 = d.box(426, 754, 204, 52, t("<b>SUSPECTED_HALLUC.</b>", "<b>Nghi ngờ ảo giác</b>"), fill="#FEE2E2", stroke="#DC2626", sw=1.6, font_size=14, font_color="#991B1B")
    f4 = d.box(646, 754, 194, 52, t("<b>UNRESOLVED</b>", "<b>Chưa xác định</b>"), fill="#F1F5F9", stroke="#475569", sw=1.6, font_size=14, font_color="#1E293B")

    # Exact straight vertical drops from s8 (x=48, w=784)!
    d.edge(s8, f1, "", ex=(101 - 48) / 784, ey=1, nx=0.5, ny=0, orth=False, stroke="#047857", sw=1.6)
    d.edge(s8, f2, "", ex=(312 - 48) / 784, ey=1, nx=0.5, ny=0, orth=False, stroke="#B45309", sw=1.6)
    d.edge(s8, f3, "", ex=(528 - 48) / 784, ey=1, nx=0.5, ny=0, orth=False, stroke="#DC2626", sw=1.6)
    d.edge(s8, f4, "", ex=(743 - 48) / 784, ey=1, nx=0.5, ny=0, orth=False, stroke="#475569", sw=1.6)

    d.box(
        4,
        830,
        836,
        64,
        t(
            "<b>Held-Out Safety Audit (N = 18,000):</b> 0 / 6,480 Verified → Hallucination · 0 / 5,400 Hallucination → Verified<br/>4 / 3,960 Severe Metadata Error → Hallucination (0.10%) · 2 / 5,400 Hallucination → Unresolved (0.04%)",
            "<b>Kiểm toán an toàn kiểm thử (N = 18,000):</b> 0 / 6,480 Hợp lệ → Ảo giác · 0 / 5,400 Ảo giác → Hợp lệ<br/>4 / 3,960 Lỗi siêu dữ liệu nặng → Ảo giác (0.10%) · 2 / 5,400 Ảo giác → Chưa xác định (0.04%)",
        ),
        fill="#F8FAFC",
        stroke="#1E3A8A",
        sw=1.3,
        font_size=14,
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
    mxfile = ET.Element("mxfile", host="app.diagrams.net", modified="2026-12-02T06:00:00.000Z", version="24.7.17")
    tag = "VI" if vn else "EN"
    for b in builders:
        min_x, min_y, max_x, max_y = b.content_bbox()
        w_eff = (max_x - min_x) + 40.0
        target_pt = 417.40 if b.name == "fig4_5_matching" else 439.37
        printed_pt = 14.0 * (target_pt / w_eff)
        assert printed_pt >= 7.0, f"[{tag}] {b.name}: printed body font {printed_pt:.2f} pt < 7.0 pt (w_eff={w_eff:.1f})"
        print(f"  [{tag}] {b.name:<28s} bbox={max_x - min_x:5.1f}x{max_y - min_y:5.1f}  effW={w_eff:5.1f}  min_print={printed_pt:.2f} pt")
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
