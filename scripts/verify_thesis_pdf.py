#!/usr/bin/env python3
"""Automated typography, layout, hyperlink, citation, and TDTU/FIT compliance verifier
for FinalReport_TDTU/thesis.pdf (English) and FinalReport_TDTU_VN/thesis.pdf (Vietnamese).
"""

from __future__ import annotations

import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import fitz

REPO_ROOT = next(
    (p for p in Path(__file__).resolve().parents if (p / "FinalReport_TDTU").is_dir()),
    Path.cwd(),
)

# TeX pt -> PDF bp conversion: 1 TeX pt = 72 / 72.27 bp (~0.996264 bp)
TEX_PT_TO_BP = 72.0 / 72.27

# Expected A4 text-block horizontal center with left=3.5cm (99.21 bp), right=2.0cm (56.69 bp) on 595.28 bp page:
# [99.21, 538.58] -> center = 318.90 bp
EXPECTED_TEXT_CENTER_X = 318.9
CENTER_TOLERANCE_BP = 14.0

FRONTMATTER_TEX_FILES = (
    "LoiCamOn.tex",
    "LoiCamDoan.tex",
    "CamKet.tex",
    "TomTatVN.tex",
    "TomTat.tex",
)
BODY_TEX_FILES = (
    "chapter1_rewritten.tex",
    "chapter2_rewritten.tex",
    "chapter3_rewritten.tex",
    "chapter4_rewritten.tex",
    "chapter5_rewritten.tex",
    "chapter6_rewritten.tex",
    "PhuLuc.tex",
)


def _approx_pt(actual_bp: float, target_tex_pt: float, tol: float = 0.25) -> bool:
    return abs(actual_bp - target_tex_pt * TEX_PT_TO_BP) <= tol


def _is_bold(font_name: str, flags: int) -> bool:
    return "bold" in font_name.lower() or bool(flags & 16)


def _is_italic(font_name: str, flags: int) -> bool:
    return "italic" in font_name.lower() or "oblique" in font_name.lower() or bool(flags & 2)


def _normalize_nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _compact_upper(text: str) -> str:
    return re.sub(r"\s+", "", _normalize_nfc(text)).upper()


def _strip_tex_comments(tex: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", tex)


def _parse_braced_group(text: str, open_idx: int) -> tuple[str, int]:
    """Extract the inner content of a balanced `{...}` group starting at `open_idx`."""
    if open_idx >= len(text) or text[open_idx] != "{":
        raise ValueError(f"Expected '{{' at index {open_idx}")
    depth = 0
    idx = open_idx
    start = open_idx + 1
    while idx < len(text):
        ch = text[idx]
        if ch == "\\" and idx + 1 < len(text):
            idx += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:idx], idx + 1
        idx += 1
    return text[start:], len(text)


def _parse_bracket_group(text: str, open_idx: int) -> tuple[str, int]:
    """Extract the inner content of a balanced `[...]` optional argument starting at `open_idx`."""
    if open_idx >= len(text) or text[open_idx] != "[":
        raise ValueError(f"Expected '[' at index {open_idx}")
    depth = 0
    brace_depth = 0
    idx = open_idx
    start = open_idx + 1
    while idx < len(text):
        ch = text[idx]
        if ch == "\\" and idx + 1 < len(text):
            idx += 2
            continue
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        elif ch == "[" and brace_depth == 0:
            depth += 1
        elif ch == "]" and brace_depth == 0:
            depth -= 1
            if depth == 0:
                return text[start:idx], idx + 1
        idx += 1
    return text[start:], len(text)


def _extract_command_args(tex: str, commands: tuple[str, ...]) -> list[tuple[str, str, str]]:
    """Extract `(cmd, optional_arg, braced_arg)` tuples for given LaTeX commands."""
    pattern = re.compile(rf"\\({'|'.join(re.escape(c) for c in commands)})\*?\s*")
    results: list[tuple[str, str, str]] = []
    pos = 0
    while True:
        m = pattern.search(tex, pos)
        if not m:
            break
        cmd = m.group(1)
        idx = m.end()
        opt_arg = ""
        if idx < len(tex) and tex[idx] == "[":
            opt_arg, idx = _parse_bracket_group(tex, idx)
            while idx < len(tex) and tex[idx].isspace():
                idx += 1
        if idx < len(tex) and tex[idx] == "{":
            main_arg, idx = _parse_braced_group(tex, idx)
            results.append((cmd, opt_arg, main_arg))
        pos = idx
    return results


def _parse_aux_newlabels(aux_txt: str) -> list[tuple[str, str, str, str, str]]:
    """Parse balanced `\\newlabel{key}{{num}{page}{title}{dest}{extra}}` entries from `.aux`."""
    out: list[tuple[str, str, str, str, str]] = []
    for m in re.finditer(r"\\newlabel\{([^}]+)\}\{", aux_txt):
        key = m.group(1)
        body, _ = _parse_braced_group(aux_txt, m.end() - 1)
        fields: list[str] = []
        pos = 0
        while pos < len(body) and len(fields) < 5:
            if body[pos] == "{":
                val, pos = _parse_braced_group(body, pos)
                fields.append(val)
            else:
                pos += 1
        if len(fields) >= 4:
            out.append((key, fields[0], fields[1], fields[2], fields[3]))
    return out


def _parse_toc_entries(toc_txt: str) -> list[tuple[str, str, str, str]]:
    """Parse balanced `\\contentsline {level}{title}{page}{dest}` entries from `.toc`."""
    out: list[tuple[str, str, str, str]] = []
    pos = 0
    for m in re.finditer(r"\\contentsline\s*", toc_txt):
        idx = m.end()
        fields: list[str] = []
        while idx < len(toc_txt) and len(fields) < 4:
            if toc_txt[idx].isspace():
                idx += 1
                continue
            if toc_txt[idx] == "{":
                val, idx = _parse_braced_group(toc_txt, idx)
                fields.append(val)
            else:
                break
        if len(fields) == 4:
            out.append((fields[0], fields[1], fields[2], fields[3]))
        pos = idx
    _ = pos
    return out


def _split_bib_entries(bib_txt: str) -> dict[str, str]:
    """Return mapping `bibitem_key -> entry_body` from comment-stripped `TaiLieuThamKhao.tex`."""
    clean = _strip_tex_comments(bib_txt)
    parts = re.split(r"\\bibitem\{([^}]+)\}", clean)
    entries: dict[str, str] = {}
    for i in range(1, len(parts) - 1, 2):
        key = parts[i].strip()
        body = parts[i + 1].split(r"\end{otherlanguage*}", maxsplit=1)[0]
        body = body.split(r"\end{thebibliography}", maxsplit=1)[0].strip()
        entries[key] = body
    return entries


def check_bibliography_hygiene(bib_txt: str, is_vn: bool, folder_name: str) -> list[str]:
    """Verify OC-01 IEEE bibliography preservation plus PDF-H3, PDF-H6, and PDF-M10 hygiene."""
    errors: list[str] = []
    clean = _strip_tex_comments(bib_txt)

    # OC-01: Preserve flat numbered IEEE bibliography
    if r"\begin{thebibliography}{99}" not in clean or r"\bibitem{" not in clean:
        errors.append(f"[{folder_name}] TaiLieuThamKhao.tex must preserve IEEE numbered bibliography")

    # PDF-H3: Official heading macro
    expected_heading = "DANH MỤC TÀI LIỆU THAM KHẢO" if is_vn else "REFERENCES"
    if rf"\renewcommand\bibname{{{expected_heading}}}" not in clean:
        errors.append(
            f"[{folder_name}] TaiLieuThamKhao.tex must define \\renewcommand\\bibname{{{expected_heading}}}"
        )

    if is_vn and ("Accessed:" in clean or "[Online]. Available:" in clean):
        errors.append(
            f"[{folder_name}] Vietnamese bibliography contains unlocalized English 'Accessed:' / '[Online]'"
        )

    # IEEE month abbreviations: June, July unabbreviated; Sept. (never Jun./Jul./Sep.)
    bad_months = re.findall(r"\b(?:Jun|Jul|Sep)\.", clean)
    if bad_months:
        errors.append(
            f"[{folder_name}] Non-IEEE month abbreviations in TaiLieuThamKhao.tex ({len(bad_months)}): {bad_months[:5]}"
        )

    entries = _split_bib_entries(clean)

    # PDF-H6: Law 91/2025/QH15 exact enactment date + EN original Vietnamese title
    law_entry = entries.get("law91-2025", "")
    if not law_entry:
        errors.append(f"[{folder_name}] Missing \\bibitem{{law91-2025}} entry")
    elif is_vn:
        if "26/06/2025" not in law_entry:
            errors.append(f"[{folder_name}] [61] law91-2025 missing exact enactment date '26/06/2025'")
    else:
        if "June 26, 2025" not in law_entry:
            errors.append(f"[{folder_name}] [61] law91-2025 missing exact enactment date 'June 26, 2025'")
        if "Luật Bảo vệ dữ liệu cá nhân" not in law_entry:
            errors.append(
                f"[{folder_name}] EN [61] law91-2025 missing original Vietnamese title 'Luật Bảo vệ dữ liệu cá nhân'"
            )

    # PDF-M10 entry metadata checks
    huang_entry = entries.get("huang2025hallucination", "")
    if huang_entry and "Art. no. 42" not in huang_entry:
        errors.append(f"[{folder_name}] [2] huang2025hallucination missing 'Art. no. 42'")

    sadasivan_entry = entries.get("Sadasivan2023", "")
    if sadasivan_entry and "stress testing ai text detectors under various attacks" not in sadasivan_entry.lower():
        errors.append(f"[{folder_name}] [15] Sadasivan2023 missing official TMLR subtitle")

    ieee29148_entry = entries.get("ieee29148", "")
    if ieee29148_entry and (
        r"\textit{ISO/IEC/IEEE International Standard" not in ieee29148_entry
        or r"in \textit{ISO/IEC/IEEE" in ieee29148_entry
    ):
        errors.append(
            f"[{folder_name}] [59] ieee29148 must match IEEE standard format (italicized title, upright standard ID)"
        )

    return errors


def check_ieee_citation_order(
    bib_txt: str,
    body_files: list[tuple[str, str]],
    front_files: list[tuple[str, str]],
    folder_name: str,
) -> list[str]:
    """Enforce strict ascending IEEE first-appearance citation order [1]..[N],
    0 uncited/undefined entries, 0 descending adjacent pairs, and 0 frontmatter/heading/caption cites.
    """
    errors: list[str] = []
    clean_bib = _strip_tex_comments(bib_txt)
    bib_keys = re.findall(r"\\bibitem\{([^}]+)\}", clean_bib)
    if len(bib_keys) != len(set(bib_keys)):
        seen_dup: set[str] = set()
        dups = [k for k in bib_keys if k in seen_dup or seen_dup.add(k)]  # type: ignore[func-returns-value]
        errors.append(f"[{folder_name}] Duplicate \\bibitem keys: {dups}")
    key_to_idx = {k: i + 1 for i, k in enumerate(bib_keys)}

    # 0 citations in abstracts / frontmatter
    cite_re = re.compile(r"\\cite(?:\[[^\]]*\])?\{([^}]+)\}")
    adj_cite_re = re.compile(r"\\cite(?:\[[^\]]*\])?\{([^}]+)\}\s*,\s*\\cite(?:\[[^\]]*\])?\{([^}]+)\}")

    for fname, raw in front_files:
        clean = _strip_tex_comments(raw)
        if cite_re.search(clean):
            errors.append(f"[{folder_name}] Unexpected \\cite{{}} inside frontmatter file {fname}")

    seen_order: list[tuple[str, int, str]] = []
    seen_set: set[str] = set()
    undefined_keys: list[tuple[str, str]] = []
    descending_pairs: list[tuple[str, str, int, str, int]] = []

    for fname, raw in body_files:
        clean = _strip_tex_comments(raw)

        # 0 citations in headings or captions
        for cmd, opt_arg, main_arg in _extract_command_args(
            clean, ("chapter", "section", "subsection", "subsubsection", "caption")
        ):
            if cite_re.search(opt_arg) or cite_re.search(main_arg):
                errors.append(f"[{folder_name}] Unexpected \\cite{{}} inside \\{cmd} in {fname}")

        # Collect all \cite[...]{...} in exact document order
        for m in cite_re.finditer(clean):
            keys = [k.strip() for k in m.group(1).split(",") if k.strip()]
            # Multi-key ascending check inside single \cite{a,b}
            key_indices = [key_to_idx.get(k, -1) for k in keys]
            for (ka, ia), (kb, ib) in zip(
                zip(keys, key_indices, strict=False),
                zip(keys[1:], key_indices[1:], strict=False),
                strict=False,
            ):
                if ia > 0 and ib > 0 and ia >= ib:
                    descending_pairs.append((fname, ka, ia, kb, ib))

            for k in keys:
                if k not in key_to_idx:
                    undefined_keys.append((fname, k))
                    continue
                if k not in seen_set:
                    seen_set.add(k)
                    seen_order.append((k, key_to_idx[k], fname))

        # Adjacent \cite{a}, \cite{b} ascending check (catches [22], [21])
        for m in adj_cite_re.finditer(clean):
            left_keys = [k.strip() for k in m.group(1).split(",") if k.strip()]
            right_keys = [k.strip() for k in m.group(2).split(",") if k.strip()]
            if left_keys and right_keys:
                ka, kb = left_keys[-1], right_keys[0]
                ia, ib = key_to_idx.get(ka, -1), key_to_idx.get(kb, -1)
                if ia > 0 and ib > 0 and ia >= ib:
                    descending_pairs.append((fname, ka, ia, kb, ib))

    if undefined_keys:
        errors.append(f"[{folder_name}] Undefined \\cite keys: {undefined_keys[:5]}")

    uncited = [k for k in bib_keys if k not in seen_set]
    if uncited:
        errors.append(f"[{folder_name}] Uncited \\bibitem entries ({len(uncited)}): {uncited[:5]}")

    out_of_order = [
        (pos + 1, k, idx, fn)
        for pos, (k, idx, fn) in enumerate(seen_order)
        if idx != pos + 1
    ]
    if out_of_order:
        errors.append(
            f"[{folder_name}] IEEE first-appearance citation order violations ({len(out_of_order)}): "
            f"{out_of_order[:6]}"
        )

    if descending_pairs:
        errors.append(
            f"[{folder_name}] Out-of-order (descending) adjacent citations ({len(descending_pairs)}): "
            f"{descending_pairs[:5]}"
        )

    return errors


def _normalize_tex_for_glossary_search(tex: str) -> str:
    """Normalize LaTeX formatting and subscript wrappers so tokens like
    `\\textit{P}\\textsubscript{90}` and `P_{90}` match glossary keys cleanly.
    """
    s = _strip_tex_comments(tex)
    # Unwrap simple inline formatting commands (up to 3 nesting levels)
    fmt_re = re.compile(r"\\(?:textbf|textit|texttt|text|emph|mbox|mathrm)\{([^{}]*)\}")
    for _ in range(3):
        nxt = fmt_re.sub(r"\1", s)
        if nxt == s:
            break
        s = nxt
    # Normalize P_{90} / P\textsubscript{90} -> P90
    s = re.sub(r"([A-Za-z])\\textsubscript\{([A-Za-z0-9]+)\}", r"\1\2", s)
    s = re.sub(r"([A-Za-z])_\{([A-Za-z0-9]+)\}", r"\1\2", s)
    return s


def check_glossary_usage(
    abbr_txt: str,
    corpus_texts: list[str],
    folder_name: str,
) -> list[str]:
    """Verify 0 dead (0-use) abbreviation entries in DanhMucTuVietTat.tex (e.g. JVM)."""
    errors: list[str] = []
    clean_abbr = _strip_tex_comments(abbr_txt)
    abbr_keys = [
        m.group(1).strip()
        for m in re.finditer(r"^([A-Za-z0-9/\-]+)\s*&", clean_abbr, flags=re.M)
    ]
    norm_corpus = "\n".join(_normalize_tex_for_glossary_search(t) for t in corpus_texts)

    dead_keys: list[str] = []
    for ak in abbr_keys:
        # Allow optional plural 's' or trailing digits (e.g. FRs, RQ1..RQ5, OBJ-1..OBJ-6, Macro-F1)
        pat = rf"(?<![A-Za-z0-9]){re.escape(ak)}(?:s|\d+)?(?![A-Za-z0-9])"
        if not re.search(pat, norm_corpus):
            dead_keys.append(ak)

    if dead_keys:
        errors.append(
            f"[{folder_name}] Dead 0-use glossary entries in DanhMucTuVietTat.tex ({len(dead_keys)}): {dead_keys}"
        )
    return errors


def check_camket_fraud(camket_txt: str, is_vn: bool, folder_name: str) -> list[str]:
    """Verify PDF-H4 statutory declaration wording (EN 'fraud', VN 'gian lận' & signature line)."""
    errors: list[str] = []
    clean = _strip_tex_comments(camket_txt)
    if not is_vn:
        if not re.search(r"\bfraud\b", clean, flags=re.I):
            errors.append(
                f"[{folder_name}] EN CamKet.tex missing mandatory statutory keyword 'fraud' (Mau 4-2E)"
            )
        if re.search(r"\bacademic\s+dishonesty\b", clean, flags=re.I):
            errors.append(
                f"[{folder_name}] EN CamKet.tex must use statutory 'fraud', not 'academic dishonesty'"
            )
    else:
        if "gian lận" not in clean.lower():
            errors.append(f"[{folder_name}] VN CamKet.tex missing mandatory keyword 'gian lận' (Mau 4-2)")
        if "(Ký tên và ghi rõ họ tên)" not in clean:
            errors.append(
                f"[{folder_name}] VN CamKet.tex missing verbatim Mau 4-2 signature '(Ký tên và ghi rõ họ tên)'"
            )
    return errors


def check_vn_localization_hygiene(
    body_files: list[tuple[str, str]],
    pdf_body_pages: list[tuple[int, str]],
    pdf_caption_blocks: list[tuple[int, str]],
    folder_name: str,
) -> list[str]:
    """Enforce PDF-M5 / OC-05 VN localization hygiene outside TaiLieuThamKhao.tex:
    0 'Proposed', 0 comma-decimal '75,1', 0 '/works/doi:.', and 0 'et al.' in VN captions/citations
    (explicitly preserving cleared English APA/parser syntax illustrations).
    """
    errors: list[str] = []
    et_al_re = re.compile(r"\bet\s+al\.", flags=re.I)

    for fname, raw in body_files:
        clean = _strip_tex_comments(raw)
        if re.search(r"\bProposed\b", clean):
            errors.append(f"[{folder_name}] Unlocalized English 'Proposed' found in VN {fname}")
        if re.search(r"75(?:,|\{,\})1", clean):
            errors.append(f"[{folder_name}] Mixed comma-decimal '75,1' found in VN {fname} (OC-05)")
        if "/works/doi:." in clean or r"\texttt{/works/doi:}." in clean:
            errors.append(f"[{folder_name}] Double punctuation '/works/doi:.' found in VN {fname}")

        # 0 'et al.' inside any VN caption (e.g. Hinh 5.6 / Hinh 5.7)
        for _cmd, opt_arg, main_arg in _extract_command_args(clean, ("caption",)):
            if et_al_re.search(opt_arg) or et_al_re.search(main_arg):
                errors.append(
                    f"[{folder_name}] Unlocalized 'et al.' inside VN caption in {fname}: {main_arg[:60]!r}"
                )

        # 0 narrative VN citations using 'et al.' before \cite or in Ch. 5 demo references
        # Normalize inline formatting (e.g., \textit{et al.}) so italicized variants are caught too.
        norm_clean = _normalize_tex_for_glossary_search(clean)
        if re.search(r"et\s+al\.(?:\s|~)*\\cite(?:\[[^\]]*\])?\{", norm_clean, flags=re.I):
            errors.append(f"[{folder_name}] Unlocalized narrative 'et al. \\cite' in VN {fname}")
        if re.search(r"\b(?:Jumper|Devlin)\s+et\s+al\.", norm_clean):
            # Exclude cleared APA parser example "(Vaswani et al., 2017; Devlin et al., 2019)"
            for m in re.finditer(r"\b(?:Jumper|Devlin)\s+et\s+al\.", norm_clean):
                ctx = norm_clean[max(0, m.start() - 35) : m.end() + 20]
                if "Vaswani et al., 2017" not in ctx:
                    errors.append(
                        f"[{folder_name}] Unlocalized 'et al.' in VN demo text ({fname}): {ctx.strip()!r}"
                    )

    for pno_1, raw_page in pdf_body_pages:
        page_txt = _normalize_nfc(raw_page)
        if re.search(r"\bProposed\b", page_txt):
            errors.append(f"[{folder_name}] Unlocalized 'Proposed' on VN PDF page {pno_1}")
        if "75,1" in page_txt:
            errors.append(f"[{folder_name}] Mixed comma-decimal '75,1' on VN PDF page {pno_1}")
        if "/works/doi:." in page_txt:
            errors.append(f"[{folder_name}] Double punctuation '/works/doi:.' on VN PDF page {pno_1}")

    for pno_1, cap_txt in pdf_caption_blocks:
        if et_al_re.search(_normalize_nfc(cap_txt)):
            errors.append(
                f"[{folder_name}] Unlocalized 'et al.' in VN PDF caption on page {pno_1}: {cap_txt[:60]!r}"
            )

    return errors


def check_pdf_links_and_bookmarks(
    doc: fitz.Document,
    folder: Path,
    is_vn: bool,
    ch1_pno: int,
    ref_pno: int,
    folder_name: str,
) -> list[str]:
    """Verify LINK-01..04: 0 broken clickable PDF links, 0 off-by-1 TOC/bookmark targets,
    0 duplicate hyperref destinations in `.aux`, and exact Appendix label resolution.
    """
    errors: list[str] = []
    toc_path = folder / "thesis.toc"
    aux_path = folder / "thesis.aux"

    # Build printed page label -> 1-based physical PDF page number from actual top headers
    printed_to_pdf: dict[str, int] = {}
    for pno in range(2, ch1_pno):
        lines = [ln.strip() for ln in doc[pno].get_text("text").splitlines() if ln.strip()]
        if lines and re.fullmatch(r"[ivxlcdm]+", lines[0]):
            printed_to_pdf[lines[0]] = pno + 1
    for pno in range(ch1_pno, len(doc)):
        lines = [ln.strip() for ln in doc[pno].get_text("text").splitlines() if ln.strip()]
        if lines and re.fullmatch(r"\d+", lines[0]):
            printed_to_pdf[lines[0]] = pno + 1

    resolved_names = doc.resolve_names()
    toc_dest_to_printed: dict[str, str] = {}

    # 1. TOC entries (.toc) & Sidebar Bookmarks vs printed page numbers (LINK-01, LINK-02)
    if toc_path.exists():
        toc_txt = toc_path.read_text(encoding="utf-8", errors="ignore")
        expected_ref_toc = "DANH MỤC TÀI LIỆU THAM KHẢO" if is_vn else "REFERENCES"
        if expected_ref_toc not in toc_txt:
            errors.append(f"[{folder_name}] thesis.toc missing expected {expected_ref_toc!r} entry")

        toc_entries = _parse_toc_entries(toc_txt)
        for _lvl, title, printed_pg, dest in toc_entries:
            toc_dest_to_printed[dest] = printed_pg
            exp_pdf = printed_to_pdf.get(printed_pg)
            info = resolved_names.get(dest)
            if info is None:
                errors.append(
                    f"[{folder_name}] TOC destination {dest!r} ({title[:35]!r}) missing from PDF named destinations"
                )
            elif exp_pdf is not None and (info["page"] + 1) != exp_pdf:
                errors.append(
                    f"[{folder_name}] Broken TOC anchor {dest!r} ({title[:35]!r}): "
                    f"resolves to PDF p.{info['page'] + 1}, expected p.{exp_pdf} (printed {printed_pg!r})"
                )

        bookmarks = doc.get_toc(simple=False)
        for _lvl, bm_title, bm_page, _bm_dest in bookmarks:
            if not (1 <= bm_page <= len(doc)):
                errors.append(
                    f"[{folder_name}] PDF bookmark {bm_title[:35]!r} points out-of-range p.{bm_page}"
                )
        if len(bookmarks) == len(toc_entries):
            for (_lvl, _toc_title, printed_pg, dest), (_blvl, bm_title, bm_page, _bdest) in zip(
                toc_entries, bookmarks, strict=False
            ):
                exp_pdf = printed_to_pdf.get(printed_pg)
                if exp_pdf is not None and bm_page != exp_pdf:
                    errors.append(
                        f"[{folder_name}] Broken PDF bookmark {bm_title[:40]!r} ({dest}): "
                        f"lands on PDF p.{bm_page}, expected p.{exp_pdf} (printed {printed_pg!r})"
                    )
        else:
            errors.append(
                f"[{folder_name}] PDF bookmark count ({len(bookmarks)}) != thesis.toc entries ({len(toc_entries)})"
            )

    # 2. Clickable TOC links on TOC pages (LINK-01, LINK-02)
    toc_heading = "MỤC LỤC" if is_vn else "CONTENTS"
    lof_heading = "DANH MỤC HÌNH VẼ" if is_vn else "LIST OF FIGURES"
    toc_start = next(
        (
            p
            for p in range(2, ch1_pno)
            if any(_compact_upper(ln) == _compact_upper(toc_heading) for ln in doc[p].get_text("text").splitlines()[:4])
        ),
        -1,
    )
    lof_start = next(
        (
            p
            for p in range(max(2, toc_start + 1), ch1_pno)
            if any(_compact_upper(ln) == _compact_upper(lof_heading) for ln in doc[p].get_text("text").splitlines()[:4])
        ),
        -1,
    )
    if toc_start >= 0 and lof_start > toc_start:
        for pno in range(toc_start, lof_start):
            for lk in doc[pno].get_links():
                if lk.get("kind") not in (fitz.LINK_GOTO, fitz.LINK_NAMED):
                    continue
                named = lk.get("nameddest", "")
                if named and named in toc_dest_to_printed:
                    printed_pg = toc_dest_to_printed[named]
                    exp_pdf = printed_to_pdf.get(printed_pg)
                    actual_pdf = (
                        resolved_names[named]["page"] + 1
                        if named in resolved_names
                        else (lk.get("page", -1) + 1)
                    )
                    if exp_pdf is not None and actual_pdf != exp_pdf:
                        errors.append(
                            f"[{folder_name}] Broken TOC link on p.{pno + 1} ({named}): "
                            f"jumps to p.{actual_pdf}, expected p.{exp_pdf} (printed {printed_pg!r})"
                        )

    # 3. Duplicate hyperref destinations & Appendix label accuracy in .aux (LINK-03, LINK-04)
    if aux_path.exists():
        aux_txt = aux_path.read_text(encoding="utf-8", errors="ignore")
        newlabels = _parse_aux_newlabels(aux_txt)
        dest_to_keys: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
        for key, num, printed_pg, _title, dest in newlabels:
            if dest:
                dest_to_keys[dest].append((key, num, printed_pg))
        for dest, items in dest_to_keys.items():
            if len(items) > 1:
                errors.append(
                    f"[{folder_name}] Duplicate hyperref destination {dest!r} in thesis.aux: {items}"
                )

        # Locate actual Appendix A..E heading pages in PDF
        app_re = (
            re.compile(r"^Phụ\s*lục\s+([A-Z]):")
            if is_vn
            else re.compile(r"^Appendix\s+([A-Z]):")
        )
        actual_app_pages: dict[str, int] = {}
        app_scan_start = ref_pno if ref_pno < len(doc) else ch1_pno
        for pno in range(app_scan_start, len(doc)):
            for ln in _normalize_nfc(doc[pno].get_text("text")).splitlines():
                m_app = app_re.match(ln.strip())
                if m_app and m_app.group(1) not in actual_app_pages:
                    actual_app_pages[m_app.group(1)] = pno + 1

        for key, num, printed_pg, _title, dest in newlabels:
            if not dest:
                continue
            info = resolved_names.get(dest)
            if info is None:
                errors.append(
                    f"[{folder_name}] Label {key!r} destination {dest!r} missing from PDF named destinations"
                )
                continue
            resolved_pdf = info["page"] + 1
            exp_pdf = printed_to_pdf.get(printed_pg)
            if exp_pdf is not None and resolved_pdf != exp_pdf:
                errors.append(
                    f"[{folder_name}] Label {key!r} ({dest}) resolves to PDF p.{resolved_pdf} "
                    f"but .aux records printed p.{printed_pg!r} (PDF p.{exp_pdf})"
                )
            if key.startswith("app:") and re.fullmatch(r"[A-Z]", num) and num in actual_app_pages:
                heading_pdf = actual_app_pages[num]
                if resolved_pdf != heading_pdf or (exp_pdf is not None and exp_pdf != heading_pdf):
                    errors.append(
                        f"[{folder_name}] Broken Appendix label {key!r} (Appendix {num}): "
                        f"resolves to p.{resolved_pdf} (aux p.{exp_pdf}), actual heading on p.{heading_pdf}"
                    )

    # 4. Global internal link sanity across ALL pages
    broken_internal = 0
    for pno in range(len(doc)):
        for lk in doc[pno].get_links():
            kind = lk.get("kind")
            if kind == fitz.LINK_NAMED:
                named = lk.get("nameddest", "")
                info = resolved_names.get(named)
                if info is None or not (0 <= info["page"] < len(doc)):
                    broken_internal += 1
            elif kind == fitz.LINK_GOTO:
                target = lk.get("page", -1)
                if not (0 <= target < len(doc)):
                    broken_internal += 1
    if broken_internal:
        errors.append(f"[{folder_name}] Found {broken_internal} broken/dangling internal PDF hyperlinks")

    return errors


def is_forbidden_sub13_tnr_span(size_bp: float, text: str, is_post_ref: bool = False) -> bool:
    """Return True if a Times New Roman span in Ch. 1..end is a leftover sub-13pt
    table/caption/note size (e.g. 12pt=11.96bp, 11.5pt=11.46bp, 11pt=10.96bp,
    10.8pt=10.76bp \\footnotesize, or 10pt=9.96bp), while exempting:
    - math/text subscripts & superscripts (< 9.85 bp, e.g. 6.48 / 7.97 / 9.07 bp),
    - emulated small caps \\textsc{...} (10.5pt=10.46bp strictly uppercase alpha text),
    - Appendix lstlisting pure-digit line numbers (<= 10.2 bp on post-ref pages).
    """
    stripped = text.strip()
    if not stripped or not (9.85 <= size_bp <= 12.60):
        return False
    # Exempt emulated small caps (\textsc -> 10.5pt all-caps with letters, e.g. REFCHECKER)
    if _approx_pt(size_bp, 10.5) and any(ch.isalpha() for ch in stripped) and stripped == stripped.upper():
        return False
    # Exempt Appendix code listing pure-digit line numbers
    if is_post_ref and stripped.isdigit() and size_bp <= 10.2:
        return False
    return True


def check_13pt_format_config(format_txt: str, folder_name: str) -> list[str]:
    """Verify format.tex enforces uniform 13pt across body, data tables, captions, and citraalgo."""
    errors: list[str] = []
    clean = _strip_tex_comments(format_txt)

    if re.search(r"\\changefontsizes\{(?:10|11|11\.5|12)pt\}", clean):
        errors.append(
            f"[{folder_name}] format.tex still contains sub-13pt \\changefontsizes{{...}} (must be 13pt)"
        )

    bad_fs = re.findall(r"\\fontsize\{(?:10|11|11\.5|12)pt\}", clean)
    if bad_fs:
        errors.append(
            f"[{folder_name}] format.tex still contains sub-13pt \\fontsize{{...}}: {bad_fs}"
        )

    m_cap = re.search(r"\\DeclareCaptionFont\{tdtucaption\}\{([^\n]+)\}", clean)
    if not m_cap or r"\fontsize{13pt}" not in m_cap.group(1):
        errors.append(
            f"[{folder_name}] format.tex tdtucaption must specify \\fontsize{{13pt}}"
        )

    m_algo = re.search(r"\\newenvironment\{citraalgo\}(.*?)(?=\\newenvironment|\\newcommand|\\makeatother|\Z)", clean, flags=re.S)
    if not m_algo or r"\fontsize{13pt}" not in m_algo.group(1):
        errors.append(
            f"[{folder_name}] format.tex citraalgo environment must specify \\fontsize{{13pt}}"
        )

    return errors


def verify_edition(folder_name: str, is_vn: bool) -> list[str]:
    errors: list[str] = []
    folder = REPO_ROOT / folder_name
    pdf_path = folder / "thesis.pdf"
    toc_path = folder / "thesis.toc"
    log_path = folder / "thesis.log"
    bib_path = folder / "TaiLieuThamKhao.tex"
    abbr_path = folder / "DanhMucTuVietTat.tex"
    camket_path = folder / "CamKet.tex"
    format_path = folder / "format.tex"

    if not pdf_path.exists():
        return [f"[{folder_name}] Missing compiled {pdf_path}"]

    if format_path.exists():
        errors.extend(
            check_13pt_format_config(
                format_path.read_text(encoding="utf-8"),
                folder_name=folder_name,
            )
        )

    doc = fitz.open(pdf_path)

    # 1. Paper size A4 portrait (595.28 x 841.89 bp)
    p0_rect = doc[0].rect
    if abs(p0_rect.width - 595.28) > 2.0 or abs(p0_rect.height - 841.89) > 2.0:
        errors.append(f"[{folder_name}] Non-A4 page geometry: {p0_rect}")

    # 2. Cover 1 (Mau 1 / 1E) = 24pt title, 22pt project/major, no student IDs;
    #    Cover 2 (Mau 2 / 2E) = 22pt title, 20pt project/major, with IDs (OC-03)
    c1_spans = [
        s
        for b in doc[0].get_text("dict")["blocks"]
        if b.get("type") == 0
        for ln in b["lines"]
        for s in ln["spans"]
        if s["text"].strip()
    ]
    c2_spans = [
        s
        for b in doc[1].get_text("dict")["blocks"]
        if b.get("type") == 0
        for ln in b["lines"]
        for s in ln["spans"]
        if s["text"].strip()
    ]
    c1_text = doc[0].get_text("text")
    c2_text = doc[1].get_text("text")
    p2_text = doc[2].get_text("text")

    if "523H0054" in c1_text:
        errors.append(f"[{folder_name}] Cover 1 (Mau 1/1E) should list author names without Student ID")
    if "523H0054" not in c2_text:
        errors.append(f"[{folder_name}] Cover 2 (Mau 2/2E) missing Student ID 523H0054")
    expected_p3 = "LỜI CẢM ƠN" if is_vn else "ACKNOWLEDGMENT"
    if expected_p3 not in p2_text:
        errors.append(
            f"[{folder_name}] Cover pages overflowed 2 pages (Page 3 expected {expected_p3!r}, got {p2_text[:80]!r})"
        )

    if not any(_approx_pt(s["size"], 24.0) and _is_bold(s["font"], s["flags"]) for s in c1_spans):
        errors.append(f"[{folder_name}] Cover 1 missing 24pt Bold thesis title")
    if not any(_approx_pt(s["size"], 22.0) and _is_bold(s["font"], s["flags"]) for s in c1_spans):
        errors.append(f"[{folder_name}] Cover 1 missing 22pt Bold project/major line")
    if not any(_approx_pt(s["size"], 22.0) and _is_bold(s["font"], s["flags"]) for s in c2_spans):
        errors.append(f"[{folder_name}] Cover 2 missing 22pt Bold thesis title")
    if not any(_approx_pt(s["size"], 20.0) and _is_bold(s["font"], s["flags"]) for s in c2_spans):
        errors.append(f"[{folder_name}] Cover 2 missing 20pt Bold project/major line")

    # 3. Abstract / Tom tat headings (Mau 5: 16pt Bold)
    found_tomtat_16 = False
    found_abstract_16 = False
    for pno in range(2, min(12, len(doc))):
        for b in doc[pno].get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            for ln in b["lines"]:
                txt = "".join(s["text"] for s in ln["spans"]).strip()
                if txt == "TÓM TẮT":
                    found_tomtat_16 = all(
                        _approx_pt(s["size"], 16.0) and _is_bold(s["font"], s["flags"])
                        for s in ln["spans"]
                        if s["text"].strip()
                    )
                elif txt == "ABSTRACT":
                    found_abstract_16 = all(
                        _approx_pt(s["size"], 16.0) and _is_bold(s["font"], s["flags"])
                        for s in ln["spans"]
                        if s["text"].strip()
                    )
    if not found_tomtat_16 or not found_abstract_16:
        errors.append(
            f"[{folder_name}] Abstract/Tom tat headings must be 16pt Bold (TomTat={found_tomtat_16}, Abstract={found_abstract_16})"
        )

    # 4. TOC orphan subsection check & Abbreviations A-Z order + 0-use guard
    toc_txt = toc_path.read_text(encoding="utf-8")
    sec_nums = re.findall(r"\\numberline \{([0-9.]+)\}", toc_txt)
    children: dict[str, list[str]] = defaultdict(list)
    for n in sec_nums:
        if n.count(".") > 3:
            errors.append(f"[{folder_name}] Heading exceeds 3 subsection levels: {n}")
        if "." in n:
            children[n.rsplit(".", 1)[0]].append(n)
    orphans = {p: c for p, c in children.items() if len(c) < 2}
    if orphans:
        errors.append(f"[{folder_name}] Orphan subsection groups (<2 items): {orphans}")

    abbr_txt = abbr_path.read_text(encoding="utf-8")
    abbr_keys = [
        m.group(1).strip()
        for m in re.finditer(r"^([A-Za-z0-9/\-]+)\s*&", _strip_tex_comments(abbr_txt), flags=re.M)
    ]
    if abbr_keys != sorted(abbr_keys, key=str.upper):
        errors.append(f"[{folder_name}] DanhMucTuVietTat.tex is not sorted strictly A-Z")

    body_files_data = [
        (fn, (folder / fn).read_text(encoding="utf-8"))
        for fn in BODY_TEX_FILES
        if (folder / fn).exists()
    ]
    front_files_data = [
        (fn, (folder / fn).read_text(encoding="utf-8"))
        for fn in FRONTMATTER_TEX_FILES
        if (folder / fn).exists()
    ]
    glossary_corpus = [
        (folder / fn).read_text(encoding="utf-8")
        for fn in ("TomTatVN.tex", "TomTat.tex", *BODY_TEX_FILES)
        if (folder / fn).exists()
    ]
    errors.extend(check_glossary_usage(abbr_txt, glossary_corpus, folder_name))

    # 5. Locate Chapter 1 start page (Arabic page "1") & References start page (PDF-H3)
    ch1_header = "CHƯƠNG 1." if is_vn else "CHAPTER 1."
    ref_header = "DANH MỤC TÀI LIỆU THAM KHẢO" if is_vn else "REFERENCES"
    ref_header_compact = _compact_upper(ref_header)
    ch1_pno = -1
    ref_pno = len(doc)
    for pno in range(len(doc)):
        ptxt = _normalize_nfc(doc[pno].get_text("text"))
        lines_nonempty = [ln.strip() for ln in ptxt.splitlines() if ln.strip()]
        if (
            ch1_pno < 0
            and lines_nonempty
            and lines_nonempty[0] == "1"
            and any(ln.startswith(ch1_header) for ln in lines_nonempty[:4])
        ):
            ch1_pno = pno
        elif (
            ch1_pno >= 0
            and pno > ch1_pno + 20
            and len(lines_nonempty) >= 2
            and any(_compact_upper(ln) == ref_header_compact for ln in lines_nonempty[1:3])
        ):
            ref_pno = pno
            break
    if ch1_pno < 0:
        errors.append(f"[{folder_name}] Could not locate {ch1_header} body page")
        return errors
    if ref_pno >= len(doc):
        errors.append(f"[{folder_name}] Could not locate {ref_header!r} References heading page")

    # Verify LOF/LOT colon prefix & Roman 'i' start in frontmatter (OC-04)
    front_txt = "\n".join(doc[p].get_text("text") for p in range(2, ch1_pno))
    expected_lof_prefix = "Hình 2.1:" if is_vn else "Figure 2.1:"
    expected_lot_prefix = "Bảng 2.1:" if is_vn else "Table 2.1:"
    if expected_lof_prefix not in front_txt:
        errors.append(f"[{folder_name}] LOF missing {expected_lof_prefix!r} colon format")
    if expected_lot_prefix not in front_txt:
        errors.append(f"[{folder_name}] LOT missing {expected_lot_prefix!r} colon format")

    # 6. Scan body & appendix pages for uniform 13pt typography (TDTU §2.1 & §2.3):
    #    13pt italic centered captions (body, Appendix E tables, Listings, Algorithms, continuation headers),
    #    monotonic float order, 13pt data tables & body text, zero leftover 12pt/10pt spans, and zero '??'
    fig_prefix = "Hình " if is_vn else "Figure "
    tab_prefix = "Bảng " if is_vn else "Table "
    cap_re = re.compile(rf"^({fig_prefix}|{tab_prefix})(\d+)\.(\d+):\s+\S")
    algo_re = (
        re.compile(r"^Thuật\s*toán\s+(\d+)\.(\d+):")
        if is_vn
        else re.compile(r"^Algorithm\s+(\d+)\.(\d+):")
    )
    app_tab_cap_re = (
        re.compile(r"^Bảng\s+([A-Z])\.(\d+):\s+\S")
        if is_vn
        else re.compile(r"^Table\s+([A-Z])\.(\d+):\s+\S")
    )
    app_lst_cap_re = (
        re.compile(r"^Đoạn\s*mã\s+([A-Z])\.(\d+):\s+\S")
        if is_vn
        else re.compile(r"^Listing\s+([A-Z])\.(\d+):\s+\S")
    )
    cont_head_re = (
        re.compile(r"^Bảng\s+(?:\d+|[A-Z])\.\d+\s*\(tiếp\s*theo\s*trang\s*trước\)$")
        if is_vn
        else re.compile(r"^Table\s+(?:\d+|[A-Z])\.\d+\s*\(continued\s+from\s+previous\s+page\)$")
    )
    cont_foot_re = (
        re.compile(r"^Xem\s*tiếp\s*trang\s*sau$")
        if is_vn
        else re.compile(r"^Continued\s+on\s+next\s+page$")
    )

    caption_count = 0
    algo_caption_count = 0
    app_table_caption_count = 0
    app_listing_caption_count = 0
    bad_captions: list[str] = []
    seen_fig_nums: list[tuple[int, int, int]] = []
    seen_tab_nums: list[tuple[int, int, int]] = []
    spans_13pt = 0
    bold_13pt_spans = 0
    forbidden_sub13_spans: list[str] = []
    pdf_body_pages: list[tuple[int, str]] = []
    pdf_caption_blocks: list[tuple[int, str]] = []

    def _validate_13pt_caption_line(
        pno_1: int,
        ln: dict,
        line_txt: str,
        *,
        require_centered: bool = True,
        allow_math_bold_after_prefix: bool = False,
    ) -> None:
        x0, _, x1, _ = ln["bbox"]
        line_center = 0.5 * (x0 + x1)
        tnr_spans = [
            s
            for s in ln["spans"]
            if s["text"].strip() and "times" in s["font"].lower() and s["size"] > 9.5
        ]
        if not tnr_spans:
            bad_captions.append(f"p.{pno_1} missing 13pt TNR spans ({line_txt[:45]})")
            return
        for idx_s, s in enumerate(tnr_spans):
            if not _approx_pt(s["size"], 13.0):
                bad_captions.append(f"p.{pno_1} size={s['size']:.2f}bp ({line_txt[:45]})")
            if allow_math_bold_after_prefix and idx_s > 0:
                continue
            if _is_bold(s["font"], s["flags"]):
                bad_captions.append(f"p.{pno_1} unexpected BOLD ({line_txt[:45]})")
            if not _is_italic(s["font"], s["flags"]):
                bad_captions.append(f"p.{pno_1} not ITALIC ({line_txt[:45]})")
        if require_centered and abs(line_center - EXPECTED_TEXT_CENTER_X) > CENTER_TOLERANCE_BP:
            bad_captions.append(
                f"p.{pno_1} not centered (center={line_center:.1f} vs {EXPECTED_TEXT_CENTER_X}, {line_txt[:45]})"
            )

    for pno in range(len(doc)):
        raw_page_txt = doc[pno].get_text("text")
        if "??" in raw_page_txt:
            errors.append(f"[{folder_name}] Unresolved '??' reference on PDF page {pno + 1}")

    for pno in range(ch1_pno, ref_pno):
        pdf_body_pages.append((pno + 1, doc[pno].get_text("text")))
        d = doc[pno].get_text("dict")
        page_lines = [
            ln
            for b in d["blocks"]
            if b.get("type") == 0
            for ln in b["lines"]
            if "".join(s["text"] for s in ln["spans"]).strip()
        ]
        in_caption = False
        cur_cap_lines: list[str] = []
        prev_cap_y1 = -1.0
        for ln in page_lines:
            line_txt = _normalize_nfc("".join(s["text"] for s in ln["spans"]).strip())
            tnr_spans = [
                s
                for s in ln["spans"]
                if s["text"].strip() and "times" in s["font"].lower() and s["size"] > 9.5
            ]
            m_cap = cap_re.match(line_txt)
            if m_cap:
                if cur_cap_lines:
                    pdf_caption_blocks.append((pno + 1, " ".join(cur_cap_lines)))
                in_caption = True
                cur_cap_lines = [line_txt]
                prev_cap_y1 = ln["bbox"][3]
            elif (
                in_caption
                and ln["bbox"][1] - prev_cap_y1 <= 14.0
                and tnr_spans
                and all(_approx_pt(s["size"], 13.0) and _is_italic(s["font"], s["flags"]) for s in tnr_spans)
            ):
                cur_cap_lines.append(line_txt)
                prev_cap_y1 = ln["bbox"][3]
            else:
                if cur_cap_lines:
                    pdf_caption_blocks.append((pno + 1, " ".join(cur_cap_lines)))
                    cur_cap_lines = []
                in_caption = False
        if cur_cap_lines:
            pdf_caption_blocks.append((pno + 1, " ".join(cur_cap_lines)))

        for b in d["blocks"]:
            if b.get("type") != 0:
                continue
            for ln in b["lines"]:
                line_txt = _normalize_nfc("".join(s["text"] for s in ln["spans"]).strip())
                if not line_txt:
                    continue
                m_cap = cap_re.match(line_txt)
                if m_cap:
                    caption_count += 1
                    cap_kind, cap_ch, cap_num = m_cap.group(1), int(m_cap.group(2)), int(m_cap.group(3))
                    if cap_kind == fig_prefix:
                        seen_fig_nums.append((cap_ch, cap_num, pno + 1))
                    else:
                        seen_tab_nums.append((cap_ch, cap_num, pno + 1))
                    _validate_13pt_caption_line(pno + 1, ln, line_txt, require_centered=True)
                elif algo_re.match(line_txt):
                    algo_caption_count += 1
                    _validate_13pt_caption_line(
                        pno + 1,
                        ln,
                        line_txt,
                        require_centered=True,
                        allow_math_bold_after_prefix=True,
                    )
                elif cont_head_re.match(line_txt):
                    _validate_13pt_caption_line(pno + 1, ln, line_txt, require_centered=True)
                elif cont_foot_re.match(line_txt):
                    _validate_13pt_caption_line(pno + 1, ln, line_txt, require_centered=False)
                else:
                    for s in ln["spans"]:
                        if not s["text"].strip() or "times" not in s["font"].lower():
                            continue
                        if _approx_pt(s["size"], 13.0):
                            spans_13pt += 1
                            if _is_bold(s["font"], s["flags"]):
                                bold_13pt_spans += 1
                        elif is_forbidden_sub13_tnr_span(s["size"], s["text"], is_post_ref=False):
                            forbidden_sub13_spans.append(
                                f"p.{pno+1} size={s['size']:.2f}bp ({s['text'].strip()[:35]!r})"
                            )

    # Scan References + Appendices (ref_pno..len(doc)) for 13pt Appendix captions, continuation headers, & zero sub-13pt leaks
    for pno in range(ref_pno, len(doc)):
        d = doc[pno].get_text("dict")
        for b in d["blocks"]:
            if b.get("type") != 0:
                continue
            for ln in b["lines"]:
                line_txt = _normalize_nfc("".join(s["text"] for s in ln["spans"]).strip())
                if not line_txt:
                    continue
                if app_tab_cap_re.match(line_txt):
                    app_table_caption_count += 1
                    _validate_13pt_caption_line(pno + 1, ln, line_txt, require_centered=True)
                elif app_lst_cap_re.match(line_txt):
                    app_listing_caption_count += 1
                    _validate_13pt_caption_line(pno + 1, ln, line_txt, require_centered=True)
                elif cont_head_re.match(line_txt):
                    _validate_13pt_caption_line(pno + 1, ln, line_txt, require_centered=True)
                elif cont_foot_re.match(line_txt):
                    _validate_13pt_caption_line(pno + 1, ln, line_txt, require_centered=False)
                else:
                    for s in ln["spans"]:
                        if not s["text"].strip() or "times" not in s["font"].lower():
                            continue
                        if is_forbidden_sub13_tnr_span(s["size"], s["text"], is_post_ref=True):
                            forbidden_sub13_spans.append(
                                f"p.{pno+1} size={s['size']:.2f}bp ({s['text'].strip()[:35]!r})"
                            )

    # Monotonic caption order guard (prevents out-of-order float inversion such as Table 5.2 before Table 5.1)
    for label, seq in (("Figure", seen_fig_nums), ("Table", seen_tab_nums)):
        for prev, curr in zip(seq, seq[1:], strict=False):
            if (curr[0], curr[1]) <= (prev[0], prev[1]):
                errors.append(
                    f"[{folder_name}] Out-of-order {label} caption: "
                    f"{prev[0]}.{prev[1]} (p.{prev[2]}) before {curr[0]}.{curr[1]} (p.{curr[2]})"
                )

    if caption_count != 57:
        errors.append(
            f"[{folder_name}] Expected 57 captions (35 tables + 22 figures), found {caption_count}"
        )
    if algo_caption_count != 2:
        errors.append(
            f"[{folder_name}] Expected 2 Algorithm headers (4.1, 4.2), found {algo_caption_count}"
        )
    if ref_pno < len(doc):
        if app_table_caption_count != 2:
            errors.append(
                f"[{folder_name}] Expected 2 Appendix table captions (E.1, E.2), found {app_table_caption_count}"
            )
        if app_listing_caption_count != 2:
            errors.append(
                f"[{folder_name}] Expected 2 Appendix listing captions (A.1, B.1), found {app_listing_caption_count}"
            )
    if bad_captions:
        errors.append(
            f"[{folder_name}] Caption style/alignment violations ({len(bad_captions)}): {bad_captions[:5]}"
        )
    if forbidden_sub13_spans:
        errors.append(
            f"[{folder_name}] Forbidden sub-13pt (12pt/11pt/10pt) table/caption/body TNR spans "
            f"({len(forbidden_sub13_spans)}): {forbidden_sub13_spans[:5]}"
        )
    if spans_13pt < 6000 or bold_13pt_spans < 300:
        errors.append(
            f"[{folder_name}] Too few 13pt body/table spans ({spans_13pt}) or 13pt bold spans ({bold_13pt_spans})"
        )

    # 7. IEEE Reference style, metadata hygiene & strict first-appearance citation order (OC-01, PDF-H3/H5/H6/M10)
    bib_txt = bib_path.read_text(encoding="utf-8")
    errors.extend(check_bibliography_hygiene(bib_txt, is_vn=is_vn, folder_name=folder_name))
    errors.extend(
        check_ieee_citation_order(
            bib_txt=bib_txt,
            body_files=body_files_data,
            front_files=front_files_data,
            folder_name=folder_name,
        )
    )

    # 8. Statutory CamKet wording (PDF-H4) & VN localization hygiene (PDF-M5, OC-05)
    if camket_path.exists():
        errors.extend(
            check_camket_fraud(
                camket_path.read_text(encoding="utf-8"),
                is_vn=is_vn,
                folder_name=folder_name,
            )
        )
    if is_vn:
        errors.extend(
            check_vn_localization_hygiene(
                body_files=body_files_data,
                pdf_body_pages=pdf_body_pages,
                pdf_caption_blocks=pdf_caption_blocks,
                folder_name=folder_name,
            )
        )

    # 9. Clickable PDF hyperlinks, bookmarks & .aux destination integrity (LINK-01..04)
    errors.extend(
        check_pdf_links_and_bookmarks(
            doc=doc,
            folder=folder,
            is_vn=is_vn,
            ch1_pno=ch1_pno,
            ref_pno=ref_pno,
            folder_name=folder_name,
        )
    )

    # 10. Log file check for undefined citations/references
    if log_path.exists():
        log_txt = log_path.read_text(encoding="utf-8", errors="ignore")
        if "There were undefined references" in log_txt or "Citation `" in log_txt:
            errors.append(f"[{folder_name}] XeLaTeX log reports undefined references or citations")

    print(
        f"[OK] {folder_name}: pages={len(doc)}, captions={caption_count}+{app_table_caption_count + app_listing_caption_count}app+{algo_caption_count}algo "
        f"(all 13pt italic centered), spans_13pt={spans_13pt} (bold={bold_13pt_spans}), sub13_leaks={len(forbidden_sub13_spans)}"
    )
    return errors


def main() -> int:
    all_errors = verify_edition("FinalReport_TDTU", is_vn=False) + verify_edition(
        "FinalReport_TDTU_VN", is_vn=True
    )
    if all_errors:
        for err in all_errors:
            print("ERROR:", err, file=sys.stderr)
        return 1
    print("ALL TDTU/FIT THESIS FORMATTING & IEEE BIBLIOGRAPHY CHECKS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
