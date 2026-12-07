"""Vietnamese Legal Statute & Regulatory Verification Engine (Sprint 3.2).

Validates Vietnamese legal citations (Hiến pháp, Bộ luật, Luật, Nghị định,
Thông tư, Quyết định, Nghị quyết) against:
1. Canonical statutory registry (promulgation years, official code numbers `Số hiệu`,
   issuing authority `Cơ quan ban hành`, and vigencia / superseded status).
2. Structural consistency rules for Vietnamese legal document numbers:
   - `QH\\d+` -> must be issued by `Quốc hội` and year must match the National Assembly term
   - `NĐ-CP` -> must be issued by `Chính phủ` and `/YYYY/NĐ-CP` must match the cited year
   - `QĐ-TTg` / `CT-TTg` -> must be issued by `Thủ tướng Chính phủ`
   - `TT-B...` -> must be issued by the corresponding Ministry (`Bộ ...`) and `/YYYY/TT-...` must match year
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class VNLegalVerificationResult:
    """Result of verifying a Vietnamese legal citation."""

    is_valid: bool = True
    is_verified_statute: bool = False
    is_superseded: bool = False
    canonical_name: str | None = None
    canonical_code: str | None = None
    canonical_authority: str | None = None
    superseded_by: str | None = None
    mismatched_fields: list[str] = field(default_factory=list)
    triggered_rules: list[str] = field(default_factory=lambda: ["R-LEGAL-DOCUMENT"])
    reasoning: str = ""


def _normalize_doc_code(code: str) -> str:
    """Normalize a Vietnamese legal document code for case/diacritic-insensitive matching."""
    return code.upper().replace("Đ", "D")


# National Assembly (Quốc hội) legislative terms -> valid promulgation year ranges (inclusive)
_QH_TERM_YEARS: dict[int, tuple[int, int]] = {
    10: (1997, 2002),
    11: (2002, 2007),
    12: (2007, 2011),
    13: (2011, 2016),
    14: (2016, 2021),
    15: (2021, 2026),
    16: (2026, 2031),
}


# Curated registry of foundational Vietnamese Codes (Bộ luật), Laws (Luật), and Decrees (Nghị định)
_STATUTE_REGISTRY: list[dict] = [
    {
        "pattern": re.compile(
            r"\b(?:hiến\s*pháp|"
            r"constitution\s+of\s+(?:the\s+socialist\s+republic\s+of\s+)?viet\s*nam|"
            r"viet\s*nam(?:ese)?\s+constitution|"
            r"(?:national\s+assembly|socialist\s+republic)\s+of\s+(?:the\s+socialist\s+republic\s+of\s+)?viet\s*nam\b.{0,200}?\bconstitution)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Hiến pháp nước Cộng hòa xã hội chủ nghĩa Việt Nam",
        "authority": "Quốc hội",
        "valid_years": {"1946", "1959", "1980", "1992", "2013"},
        "active_years": {"2013"},
        "superseded_map": {
            "1946": "Hiến pháp 2013",
            "1959": "Hiến pháp 2013",
            "1980": "Hiến pháp 2013",
            "1992": "Hiến pháp 2013",
        },
        "codes_by_year": {"2013": "Hiến pháp 2013"},
    },
    {
        "pattern": re.compile(r"\b(?:bộ\s*luật\s*dân\s+sự|civil\s+code)\b", re.IGNORECASE),
        "canonical_name": "Bộ luật Dân sự",
        "authority": "Quốc hội",
        "valid_years": {"1995", "2005", "2015"},
        "active_years": {"2015"},
        "superseded_map": {
            "1995": "Bộ luật Dân sự 2015 (91/2015/QH13)",
            "2005": "Bộ luật Dân sự 2015 (91/2015/QH13)",
        },
        "codes_by_year": {
            "2005": "33/2005/QH11",
            "2015": "91/2015/QH13",
        },
    },
    {
        "pattern": re.compile(r"\b(?:bộ\s*luật\s*hình\s+sự|(?:penal|criminal)\s+code)\b", re.IGNORECASE),
        "canonical_name": "Bộ luật Hình sự",
        "authority": "Quốc hội",
        "valid_years": {"1985", "1999", "2015", "2017"},
        "active_years": {"2015", "2017"},
        "superseded_map": {
            "1985": "Bộ luật Hình sự 2015 (100/2015/QH13, sửa đổi 2017)",
            "1999": "Bộ luật Hình sự 2015 (100/2015/QH13, sửa đổi 2017)",
        },
        "codes_by_year": {
            "1999": "15/1999/QH10",
            "2015": "100/2015/QH13",
            "2017": "12/2017/QH14",
        },
    },
    {
        "pattern": re.compile(r"\b(?:bộ\s*luật\s*lao\s+động|labou?r\s+code)\b", re.IGNORECASE),
        "canonical_name": "Bộ luật Lao động",
        "authority": "Quốc hội",
        "valid_years": {"1994", "2012", "2019"},
        "active_years": {"2019"},
        "superseded_map": {
            "1994": "Bộ luật Lao động 2019 (45/2019/QH14)",
            "2012": "Bộ luật Lao động 2019 (45/2019/QH14)",
        },
        "codes_by_year": {
            "2012": "10/2012/QH13",
            "2019": "45/2019/QH14",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:bộ\s*luật\s*tố\s*tụng\s+dân\s+sự|civil\s+procedure\s+code|code\s+of\s+civil\s+procedure)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Bộ luật Tố tụng dân sự",
        "authority": "Quốc hội",
        "valid_years": {"2004", "2015"},
        "active_years": {"2015"},
        "superseded_map": {
            "2004": "Bộ luật Tố tụng dân sự 2015 (92/2015/QH13)",
        },
        "codes_by_year": {
            "2004": "24/2004/QH11",
            "2015": "92/2015/QH13",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:bộ\s*luật\s*tố\s*tụng\s+hình\s+sự|criminal\s+procedure\s+code|code\s+of\s+criminal\s+procedure)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Bộ luật Tố tụng hình sự",
        "authority": "Quốc hội",
        "valid_years": {"2003", "2015"},
        "active_years": {"2015"},
        "superseded_map": {
            "2003": "Bộ luật Tố tụng hình sự 2015 (101/2015/QH13)",
        },
        "codes_by_year": {
            "2003": "19/2003/QH11",
            "2015": "101/2015/QH13",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:luật\s*doanh\s+nghiệp|law\s+on\s+enterprises?|enterprises?\s+law)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Luật Doanh nghiệp",
        "authority": "Quốc hội",
        "valid_years": {"1999", "2005", "2014", "2020"},
        "active_years": {"2020"},
        "superseded_map": {
            "1999": "Luật Doanh nghiệp 2020 (59/2020/QH14)",
            "2005": "Luật Doanh nghiệp 2020 (59/2020/QH14)",
            "2014": "Luật Doanh nghiệp 2020 (59/2020/QH14)",
        },
        "codes_by_year": {
            "2005": "60/2005/QH11",
            "2014": "68/2014/QH13",
            "2020": "59/2020/QH14",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:luật\s*đầu\s+tư(?!\s+công)|law\s+on\s+investment(?!\s+in\s+the\s+form)|(?<!public\s)investment\s+law)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Luật Đầu tư",
        "authority": "Quốc hội",
        "valid_years": {"2005", "2014", "2020"},
        "active_years": {"2020"},
        "superseded_map": {
            "2005": "Luật Đầu tư 2020 (61/2020/QH14)",
            "2014": "Luật Đầu tư 2020 (61/2020/QH14)",
        },
        "codes_by_year": {
            "2005": "59/2005/QH11",
            "2014": "67/2014/QH13",
            "2020": "61/2020/QH14",
        },
    },
    {
        "pattern": re.compile(r"\b(?:luật\s*đất\s+đai|land\s+law|law\s+on\s+land)\b", re.IGNORECASE),
        "canonical_name": "Luật Đất đai",
        "authority": "Quốc hội",
        "valid_years": {"1993", "2003", "2013", "2024"},
        "active_years": {"2024"},
        "superseded_map": {
            "1993": "Luật Đất đai 2024 (31/2024/QH15)",
            "2003": "Luật Đất đai 2024 (31/2024/QH15)",
            "2013": "Luật Đất đai 2024 (31/2024/QH15)",
        },
        "codes_by_year": {
            "2003": "13/2003/QH11",
            "2013": "45/2013/QH13",
            "2024": "31/2024/QH15",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:luật\s*thương\s+mại|commercial\s+law|law\s+on\s+commerce)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Luật Thương mại",
        "authority": "Quốc hội",
        "valid_years": {"1997", "2005"},
        "active_years": {"2005"},
        "superseded_map": {
            "1997": "Luật Thương mại 2005 (36/2005/QH11)",
        },
        "codes_by_year": {
            "2005": "36/2005/QH11",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:luật\s*sở\s*hữu\s+trí\s*tuệ|law\s+on\s+intellectual\s+property|intellectual\s+property\s+law)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Luật Sở hữu trí tuệ",
        "authority": "Quốc hội",
        "valid_years": {"2005", "2009", "2019", "2022"},
        "active_years": {"2005", "2009", "2019", "2022"},
        "superseded_map": {},
        "codes_by_year": {
            "2005": "50/2005/QH11",
            "2009": "36/2009/QH12",
            "2019": "42/2019/QH14",
            "2022": "07/2022/QH15",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:luật\s*an\s+ninh\s+mạng|law\s+on\s+cyber\s*security|cyber\s*security\s+law)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Luật An ninh mạng",
        "authority": "Quốc hội",
        "valid_years": {"2018"},
        "active_years": {"2018"},
        "superseded_map": {},
        "codes_by_year": {
            "2018": "24/2018/QH14",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:luật\s*giao\s+dịch\s+điện\s*tử|law\s+on\s+electronic\s+transactions?|electronic\s+transactions?\s+law)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Luật Giao dịch điện tử",
        "authority": "Quốc hội",
        "valid_years": {"2005", "2023"},
        "active_years": {"2023"},
        "superseded_map": {
            "2005": "Luật Giao dịch điện tử 2023 (20/2023/QH15)",
        },
        "codes_by_year": {
            "2005": "51/2005/QH11",
            "2023": "20/2023/QH15",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:luật\s+bảo\s*vệ\s*dữ\s*liệu\s+cá\s+nhân|"
            r"law\s+on\s+personal\s+data\s+protection|"
            r"personal\s+data\s+protection\s+law)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Luật Bảo vệ dữ liệu cá nhân",
        "authority": "Quốc hội",
        "valid_years": {"2025"},
        "active_years": {"2025"},
        "superseded_map": {},
        "codes_by_year": {
            "2025": "91/2025/QH15",
        },
    },
    {
        "pattern": re.compile(r"\b(?:bộ\s*luật\s*hàng\s+hải|maritime\s+code)\b", re.IGNORECASE),
        "canonical_name": "Bộ luật Hàng hải Việt Nam",
        "authority": "Quốc hội",
        "valid_years": {"1990", "2005", "2015"},
        "active_years": {"2015"},
        "superseded_map": {
            "1990": "Bộ luật Hàng hải Việt Nam 2015 (95/2015/QH13)",
            "2005": "Bộ luật Hàng hải Việt Nam 2015 (95/2015/QH13)",
        },
        "codes_by_year": {
            "2005": "40/2005/QH11",
            "2015": "95/2015/QH13",
        },
    },
    {
        "pattern": re.compile(
            r"\b(?:nghị\s*định\b(?:(?!\bnghị\s*định\b).){0,200}?\bđăng\s+ký\s+doanh\s+nghiệp|"
            r"decree\b(?:(?!\bdecree\b).){0,200}?\benterprise\s+registration)\b",
            re.IGNORECASE,
        ),
        "canonical_name": "Nghị định về đăng ký doanh nghiệp",
        "authority": "Chính phủ",
        "valid_years": {"2006", "2010", "2015", "2018", "2021", "2025"},
        "active_years": {"2021", "2025"},
        "superseded_map": {
            "2006": "Nghị định 01/2021/NĐ-CP về đăng ký doanh nghiệp",
            "2010": "Nghị định 01/2021/NĐ-CP về đăng ký doanh nghiệp",
            "2015": "Nghị định 01/2021/NĐ-CP về đăng ký doanh nghiệp",
        },
        "codes_by_year": {
            "2006": "88/2006/NĐ-CP",
            "2010": "43/2010/NĐ-CP",
            "2015": "78/2015/NĐ-CP",
            "2018": "108/2018/NĐ-CP",
            "2021": "01/2021/NĐ-CP",
            "2025": "168/2025/NĐ-CP",
        },
    },
    {
        "pattern": re.compile(
            r"\A(?=.*?\b(?:bảo\s*vệ\s*dữ\s*liệu\s+cá\s+nhân|personal\s+data\s+protection)\b)"
            r"(?!.*?\b(?:luật\s+bảo\s*vệ\s*dữ\s*liệu\s+cá\s+nhân|"
            r"law\s+on\s+personal\s+data\s+protection|"
            r"personal\s+data\s+protection\s+law)\b)"
            r".*?\b(?:nghị\s*định\b(?:(?!\bnghị\s*định\b).){0,200}?\bbảo\s*vệ\s*dữ\s*liệu\s+cá\s+nhân|"
            r"decree\b(?:(?!\bdecree\b).){0,200}?\bpersonal\s+data\s+protection)\b",
            re.IGNORECASE | re.DOTALL,
        ),
        "canonical_name": "Nghị định về bảo vệ dữ liệu cá nhân",
        "authority": "Chính phủ",
        "valid_years": {"2023"},
        "active_years": {"2023"},
        "superseded_map": {},
        "codes_by_year": {
            "2023": "13/2023/NĐ-CP",
        },
    },
]

# Document number pattern: e.g. 91/2015/QH13, 23/2015/NĐ-CP, 200/2014/TT-BTC
# Use (?<!\d) instead of \b so PDF T5/vntex kerning glue (e.g. "Luật số91/2025/QH15") parses cleanly.
_DOC_CODE_RE = re.compile(
    r"(?<!\d)(?P<num>\d{1,4})/(?P<code_year>(?:19|20)\d{2})/(?P<suffix>[A-ZĐa-zđ0-9\-]+)\b"
)
_ALL_YEARS_RE = re.compile(r"\b((?:18|19|20)\d{2})\b")
_DOMESTIC_VN_LEGAL_MARKER_RE = re.compile(
    r"(?:"
    r"\b(?:Việt\s*Nam|"
    r"Socialist\s+Republic\s+of\s+Viet\s*Nam|"
    r"(?:National\s+Assembly|Government|Prime\s+Minister|Ministry\s+of\s+[^,.;\n]{1,80})\s+of\s+(?:the\s+Socialist\s+Republic\s+of\s+)?Viet\s*Nam|"
    r"of\s+(?:the\s+Socialist\s+Republic\s+of\s+)?Viet\s*Nam|"
    r"của\s+(?:Quốc\s+hội|Chính\s+phủ|Thủ\s+tướng))\b"
    r"|(?<!\d)\d{1,4}/(?:19|20)\d{2}/(?:QH\d*|N[ĐD]-CP|TT-[A-ZĐ0-9\-]+|TTLT-[A-ZĐ0-9\-]+|Q[ĐD]-TTg|NQ-QH\d*|NQ-UBTVQH\d*|L-CTN|PL-UBTVQH\d*)\b"
    r")",
    re.IGNORECASE,
)
_FOREIGN_MULTIWORD_OR_CODE_RE = re.compile(
    r"\b(?:Nhật\s+Bản|Trung\s+Quốc|Hoa\s+Kỳ|Hàn\s+Quốc|Thái\s+Lan|Tây\s+Ban\s+Nha|"
    r"Thụy\s+Sĩ|Liên\s+minh\s+[Cc]hâu\s+Âu|La\s+Mã|Vương\s+quốc\s+Anh|Cộng\s+hòa\s+Pháp|"
    r"Cộng\s+hòa\s+Liên\s+bang\s+Đức|Liên\s+bang\s+Nga|Napol[eé]on|BGB|UCC|"
    r"U\.?S\.?\s+Constitution|United\s+States|European\s+Union|"
    r"of\s+(?:the\s+)?(?:India|Singapore|Japan|China|Korea|South\s+Korea|Thailand|"
    r"France|Germany|Russia|Russian\s+Federation|England|Wales|Scotland|Ireland|"
    r"Australia|Canada|Italy|Spain|Switzerland|Netherlands|Indonesia|Malaysia|"
    r"Philippines|Brazil|Mexico|United\s+Kingdom|UK|USA|U\.S\.A\.?)|"
    r"(?:French|German|Japanese|Chinese|Korean|Indian|Singapore(?:an)?|British|"
    r"English|Australian|Canadian|Russian|Italian|Spanish|Swiss|Dutch|Thai|"
    r"Indonesian|Malaysian|Philippine|American)\s+"
    r"(?:Constitution|Civil\s+Code|Penal\s+Code|Criminal\s+Code|Labou?r\s+Code|"
    r"Commercial\s+Code|Maritime\s+Code|Law|Act|Statute|Code)|"
    r"Code\s+civil|Civil\s+Code|Common\s+Law)\b",
    re.IGNORECASE,
)
# Single-syllable country names MUST be capitalized (case-sensitive!) and stand in syntactic
# country-modifier position, never matching lowercase Vietnamese syllables ("Tư pháp", "Đạo đức", "Ý kiến", "Thẩm mỹ").
_FOREIGN_COUNTRY_MODIFIER_CS_RE = re.compile(
    r"(?:"
    r"\b(?:[Cc]ủa\s+)?(?:[Nn]ước|[Nn]hà\s+nước|[Vv]ương\s+quốc|[Cc]ộng\s+hòa|[Ll]iên\s+bang)\s+(?:Pháp|Đức|Mỹ|Anh|Nga|Ý|Nhật)"
    r"|\b(?:[Hh]iến\s+pháp|[Bb]ộ\s+luật\s+(?:[Dd]ân\s+sự|[Hh]ình\s+sự|[Ll]ao\s+động|[Tt]hương\s+mại|[Tt]ố\s+tụng(?:\s+dân\s+sự|\s+hình\s+sự)?|[Hh]àng\s+hải)|[Ll]uật\s+(?:[\wÀ-ỹ]+\s+){1,4}?của)\s+(?:Pháp|Đức|Mỹ|Anh|Nga|Ý|Nhật)"
    r")"
    r"(?!\s+(?:luật|lệnh|điển|quyền|chế|trị|lý|nhân|y\b|thuật|quan|học|ngữ|kiến|thức|định|nghĩa|sự|vụ|gia|dân|công))\b"
)


def _is_foreign_legal_citation(text: str) -> bool:
    """Return True if ``text`` cites a foreign / comparative-law statute rather than Vietnamese law."""
    if _DOMESTIC_VN_LEGAL_MARKER_RE.search(text):
        return False
    if _FOREIGN_MULTIWORD_OR_CODE_RE.search(text):
        return True
    return bool(_FOREIGN_COUNTRY_MODIFIER_CS_RE.search(text))


def _has_wrong_qh_authority(text_lower: str, venue_lower: str) -> bool:
    """Return True if a Quốc hội / National Assembly statute is attributed to Government, PM, or a Ministry."""
    return bool(
        re.search(r"\bcủa\s+(?:chính\s+phủ|bộ\s+[a-zà-ỹ]+|thủ\s+tướng)\b", text_lower)
        or re.search(
            r"^\s*(?:\[\s*\d+\s*\]\.?|\d{1,3}\s*[\.\)])?\s*(?:the\s+)?"
            r"(?:chính\s+phủ|thủ\s+tướng(?:\s+chính\s+phủ)?|"
            r"government(?:\s+of\s+(?:the\s+socialist\s+republic\s+of\s+)?viet\s*nam)?|"
            r"prime\s+minister(?:\s+of\s+(?:the\s+socialist\s+republic\s+of\s+)?viet\s*nam)?|"
            r"ministry\s+of\s+[a-z]+|"
            r"bộ\s+(?:tài\s+chính|công\s+an|tư\s+pháp|thông\s+tin|giáo\s+dục|y\s+tế|"
            r"công\s+thương|xây\s+dựng|lao\s+động|nội\s+vụ|ngoại\s+giao|quốc\s+phòng|"
            r"kế\s+hoạch|tài\s+nguyên|nông\s+nghiệp|giao\s+thông|khoa\s+học|văn\s+hóa|văn\s+hoá))\b",
            text_lower,
        )
        or re.search(
            r"\b(?:issued|promulgated|enacted)\s+by\s+(?:the\s+)?"
            r"(?:government|prime\s+minister|ministry\s+of\s+[a-z]+)\b",
            text_lower,
        )
        or (
            not re.search(r"\b(?:national\s+assembly|quốc\s+hội)\b", text_lower)
            and re.search(
                r"(?:^|[,.;:(|\-–—]\s*)(?:the\s+)?"
                r"(?:government|prime\s+minister|ministry\s+of\s+[^,.;\n]{1,80})\s+of\s+"
                r"(?:the\s+socialist\s+republic\s+of\s+)?viet\s*nam\b",
                text_lower,
            )
        )
        or (
            venue_lower
            and not re.search(r"\b(?:quốc\s+hội|national\s+assembly)\b", venue_lower)
            and re.search(
                r"\b(?:chính\s+phủ|thủ\s+tướng|government|prime\s+minister|ministry\s+of\s+[a-z]+|bộ\s+[a-zà-ỹ]+)\b",
                venue_lower,
            )
        )
    )


def _has_wrong_nd_authority(text_lower: str, venue_lower: str) -> bool:
    """Return True if a Chính phủ / Government decree (NĐ-CP) is attributed to NA, Ministry, or Courts."""
    return bool(
        re.search(r"\bcủa\s+(?:quốc\s+hội|tòa\s+án)\b", text_lower)
        or (
            not re.search(r"\b(?:chính\s+phủ|government)\b", text_lower)
            and re.search(r"\bcủa\s+bộ\s+[a-zà-ỹ]+\b", text_lower)
        )
        or re.search(
            r"^\s*(?:\[\s*\d+\s*\]\.?|\d{1,3}\s*[\.\)])?\s*(?:the\s+)?"
            r"(?:quốc\s+hội|national\s+assembly|ministry\s+of\s+[a-z]+|"
            r"bộ\s+(?:tài\s+chính|công\s+an|tư\s+pháp|thông\s+tin|giáo\s+dục|y\s+tế|"
            r"công\s+thương|xây\s+dựng|lao\s+động|nội\s+vụ|ngoại\s+giao|quốc\s+phòng|"
            r"kế\s+hoạch|tài\s+nguyên|nông\s+nghiệp|giao\s+thông|khoa\s+học|văn\s+hóa|văn\s+hoá)|"
            r"tòa\s+án|supreme\s+people['’]?s\s+court)\b",
            text_lower,
        )
        or re.search(
            r"\b(?:issued|promulgated|enacted)\s+by\s+(?:the\s+)?"
            r"(?:national\s+assembly|ministry\s+of\s+[a-z]+|supreme\s+people['’]?s\s+court)\b",
            text_lower,
        )
        or (
            not re.search(r"\b(?:chính\s+phủ|government)\b", text_lower)
            and re.search(
                r"(?:^|[,.;:(|\-–—]\s*)(?:the\s+)?"
                r"(?:national\s+assembly|ministry\s+of\s+[^,.;\n]{1,80})\s+of\s+"
                r"(?:the\s+socialist\s+republic\s+of\s+)?viet\s*nam\b",
                text_lower,
            )
        )
        or (
            venue_lower
            and not re.search(r"\b(?:chính\s+phủ|government)\b", venue_lower)
            and re.search(
                r"\b(?:quốc\s+hội|national\s+assembly|ministry\s+of\s+[a-z]+|bộ\s+[a-zà-ỹ]+|tòa\s+án|supreme\s+people['’]?s\s+court)\b",
                venue_lower,
            )
        )
    )


def verify_vn_legal_citation(
    raw_text: str,
    extracted_year: str | None = None,
    extracted_venue: str | None = None,
) -> VNLegalVerificationResult:
    """Verify a Vietnamese legal reference against statutory registry & structural rules."""
    import datetime
    import unicodedata

    text = unicodedata.normalize("NFC", (raw_text or "").strip())
    years_in_text = _ALL_YEARS_RE.findall(text)
    primary_year = (extracted_year or (years_in_text[-1] if years_in_text else "")).strip()

    code_match = _DOC_CODE_RE.search(text)
    code_str = code_match.group(0) if code_match else None
    code_year = code_match.group("code_year") if code_match else None
    code_suffix = code_match.group("suffix").upper() if code_match else None
    code_suffix_norm = _normalize_doc_code(code_suffix) if code_suffix else None
    code_num = int(code_match.group("num")) if code_match else None
    is_impossible_code_num = bool(
        code_num is not None
        and code_suffix_norm
        and (
            (code_suffix_norm.startswith("QH") and code_num >= 200)
            or (code_suffix_norm == "ND-CP" and code_num >= 400)
        )
    )

    # Strip trailing access/effective-date clauses when validating cited promulgation years,
    # and strip doc codes + amendment clauses separately so APA "(YYYY)" years before a doc code
    # are detected while amended laws like "Bộ luật Hình sự 2015 (100/2015/QH13), sửa đổi 2017" remain valid.
    text_no_access = re.sub(
        r"\b(?:accessed|retrieved|truy\s+cập|effective|có\s+hiệu\s+lực)\b.*$",
        "",
        text,
        flags=re.IGNORECASE,
    )
    promulgation_years_in_text = _ALL_YEARS_RE.findall(text_no_access)
    primary_promulgation_year = (
        extracted_year or (promulgation_years_in_text[-1] if promulgation_years_in_text else primary_year)
    ).strip()
    text_no_amend_no_code = _DOC_CODE_RE.sub(
        " ",
        re.sub(
            r"\b(?:sửa\s+đổi|bổ\s+sung|amended|revised|consolidated)\b.*$",
            "",
            text_no_access,
            flags=re.IGNORECASE,
        ),
    )
    non_code_promulgation_years = _ALL_YEARS_RE.findall(text_no_amend_no_code)
    explicit_cited_years = set(non_code_promulgation_years) | (
        {extracted_year.strip()} if extracted_year and extracted_year.strip() else set()
    )
    explicit_cited_years.discard("")

    mismatches: list[str] = []
    reasons: list[str] = []

    # 0. Validate explicit calendar dates up front (catches non-leap 29/02/2023 on all paths)
    full_date_m = re.search(
        r"ngày\s+(?P<d>\d{1,2})[/-](?P<m>\d{1,2})[/-](?P<y>(?:18|19|20)\d{2})",
        text,
        re.IGNORECASE,
    )
    has_invalid_calendar_date = False
    if full_date_m:
        day_i = int(full_date_m.group("d"))
        mon_i = int(full_date_m.group("m"))
        yr_i = int(full_date_m.group("y"))
        try:
            datetime.date(yr_i, mon_i, day_i)
        except ValueError:
            has_invalid_calendar_date = True
            mismatches.append("year")
            reasons.append(f"Ngày ban hành không tồn tại trong lịch ({full_date_m.group(0)})")

    # Comparative-law exemption: foreign codes (e.g. "Bộ luật Dân sự Pháp 1804", "BGB", "UCC")
    # must be recognized BEFORE matching Vietnam's _STATUTE_REGISTRY so they are neither falsely
    # verified as Vietnamese Quốc hội statutes nor flagged for year mismatch against VN enactments.
    if _is_foreign_legal_citation(text):
        if has_invalid_calendar_date:
            return VNLegalVerificationResult(
                is_valid=False,
                is_verified_statute=False,
                mismatched_fields=["year"],
                triggered_rules=["R-LEGAL-DOCUMENT", "R-VN-LEGAL-FABRICATED"],
                reasoning=reasons[-1],
            )
        return VNLegalVerificationResult(
            is_valid=True,
            is_verified_statute=False,
            mismatched_fields=[],
            triggered_rules=["R-LEGAL-DOCUMENT"],
            reasoning=(
                "Ghi nhận trích dẫn văn bản pháp luật nước ngoài / luật so sánh "
                "(nằm ngoài danh mục văn bản quy phạm pháp luật Việt Nam)."
            ),
        )

    # 1. Check code_year vs cited promulgation date/year consistency & National Assembly term bounds
    if code_suffix_norm and code_year:
        qh_term_m = re.match(r"^QH(\d+)$", code_suffix_norm)
        if qh_term_m:
            qh_term = int(qh_term_m.group(1))
            code_yr_int = int(code_year)
            term_bounds = _QH_TERM_YEARS.get(qh_term)
            if term_bounds is not None and not (term_bounds[0] <= code_yr_int <= term_bounds[1]):
                mismatches.append("year")
                reasons.append(
                    f"Năm ban hành trong số hiệu ({code_str}) không thuộc nhiệm kỳ Quốc hội khóa {qh_term} "
                    f"({term_bounds[0]}–{term_bounds[1]})"
                )
    if code_year and primary_promulgation_year and code_year != primary_promulgation_year and len(set(promulgation_years_in_text)) > 1:
        # Check if there is an explicit promulgation date (Vietnamese or English) whose year disagrees with code_year
        date_year_m = re.search(
            r"(?:ngày\s+\d{1,2}[/-]\d{1,2}[/-]|tháng\s+\d{1,2}[/-]|"
            r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
            r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
            r"\.?\s+(?:\d{1,2},?\s+)?)((?:19|20)\d{2})\b",
            text_no_access,
            re.IGNORECASE,
        )
        if date_year_m and date_year_m.group(1) != code_year:
            mismatches.append("year")
            reasons.append(
                f"Mâu thuẫn năm ban hành trong số hiệu ({code_str}) và ngày ban hành ({date_year_m.group(0)})"
            )

    # Classify subordinate/implementing instruments up front so authority & registry checks
    # never conflate a Decree/Circular referencing its parent Code/Law with the parent itself.
    text_lower = text.lower()
    venue_lower = unicodedata.normalize("NFC", (extracted_venue or "").strip()).lower()
    is_subordinate_instrument = bool(
        re.search(
            r"\b(?:nghị\s*định|thông\s+tư|quyết\s*định|chỉ\s+thị|nghị\s*quyết|"
            r"decree|circular|decision|directive|resolution)\b",
            text_lower,
        )
        or (code_suffix_norm and not code_suffix_norm.startswith("QH"))
    )

    # 2. Check issuing authority consistency with document type & code suffix
    if (
        not is_subordinate_instrument
        and re.search(
            r"\b(?:hiến\s*pháp|bộ\s*luật|"
            r"constitution\s+of\s+(?:the\s+socialist\s+republic\s+of\s+)?viet\s*nam|"
            r"viet\s*nam(?:ese)?\s+constitution|"
            r"(?:civil|penal|criminal|labou?r|maritime)\s+code|"
            r"code\s+of\s+(?:civil|criminal)\s+procedure)\b",
            text_lower,
        )
    ) or (code_suffix_norm and code_suffix_norm.startswith("QH")):
        # Must be Quốc hội / National Assembly; flag if explicitly attributed to Government, Ministry, or Prime Minister
        if _has_wrong_qh_authority(text_lower, venue_lower):
            mismatches.append("venue")
            reasons.append(
                "Sai cơ quan ban hành: Hiến pháp / Bộ luật / Luật (QH) thuộc thẩm quyền ban hành của Quốc hội"
            )
    elif code_suffix_norm == "ND-CP":
        if _has_wrong_nd_authority(text_lower, venue_lower):
            mismatches.append("venue")
            reasons.append(
                f"Sai cơ quan ban hành cho Nghị định {code_str}: Nghị định (NĐ-CP) do Chính phủ ban hành"
            )
    elif code_suffix_norm in ("QD-TTG", "CT-TTG"):
        wrong_ttg_authority = bool(
            re.search(r"\bcủa\s+(?:quốc\s+hội|tòa\s+án)\b", text_lower)
            or re.search(
                r"^\s*(?:\[\s*\d+\s*\]\.?|\d{1,3}\s*[\.\)])?\s*(?:the\s+)?"
                r"(?:quốc\s+hội|national\s+assembly|tòa\s+án|supreme\s+people['’]?s\s+court)\b",
                text_lower,
            )
            or re.search(
                r"\b(?:issued|promulgated|enacted)\s+by\s+(?:the\s+)?"
                r"(?:national\s+assembly|supreme\s+people['’]?s\s+court)\b",
                text_lower,
            )
        )
        if wrong_ttg_authority:
            mismatches.append("venue")
            reasons.append(
                f"Sai cơ quan ban hành cho văn bản {code_str}: QĐ-TTg / CT-TTg do Thủ tướng Chính phủ ban hành"
            )

    # 2b. Flag impossible document code numbers up front so even registry years lacking codes_by_year catch them
    if is_impossible_code_num and code_suffix_norm:
        mismatches.append("title")
        if code_suffix_norm.startswith("QH"):
            reasons.append(
                f"Số hiệu văn bản Quốc hội ({code_str}) vượt quá phạm vi đánh số thực tế của Quốc hội và không tồn tại trong CSDL Quốc gia về VBQPPL"
            )
        else:
            reasons.append(
                f"Số hiệu Nghị định ({code_str}) vượt quá phạm vi đánh số thực tế của Chính phủ và không tồn tại trong CSDL Quốc gia về VBQPPL"
            )

    # 3. Match against curated statutory registry
    # Guard 3a: Subordinate/implementing instruments (Nghị định, Thông tư, Quyết định, Chỉ thị,
    # Nghị quyết, Decree, Circular, Decision, Directive, Resolution, or non-QH code suffix such as
    # NĐ-CP / ND-CP / TT-BTC / QĐ-TTg / QD-TTg) routinely reference their parent Law/Code in their
    # title (e.g. "quy định chi tiết thi hành Luật An ninh mạng"). Never match them against parent
    # Constitution / Code / Law entries in _STATUTE_REGISTRY.
    # Guard 3b: A non-subordinate citation that explicitly names "Bộ luật ..." must only match
    # official "Bộ luật" entries (Vietnam has exactly 6 Codes) so a regular "Luật ..." substring
    # (e.g. "Luật Thương mại") cannot hijack a fabricated Code ("Bộ luật Thương mại điện tử").
    cites_bo_luat = bool(not is_subordinate_instrument and re.search(r"\bbộ\s*luật\b", text_lower))

    eligible_registry = [
        e
        for e in _STATUTE_REGISTRY
        if not (
            is_subordinate_instrument
            and e["canonical_name"].startswith(("Hiến pháp", "Bộ luật", "Luật "))
        )
        and not (cites_bo_luat and not e["canonical_name"].startswith("Bộ luật"))
    ]
    matched_by_idx = [bool(e["pattern"].search(text)) for e in eligible_registry]
    any_name_matched = any(matched_by_idx)
    for entry, name_matched in zip(eligible_registry, matched_by_idx, strict=True):
        code_matched = bool(
            not any_name_matched
            and code_str
            and any(_normalize_doc_code(code_str) == _normalize_doc_code(v) for v in entry["codes_by_year"].values())
        )
        if not name_matched and not code_matched:
            continue

        canonical_name = entry["canonical_name"]
        canonical_authority = entry["authority"]
        valid_years: set[str] = entry["valid_years"]
        codes_by_year: dict[str, str] = entry["codes_by_year"]
        superseded_map: dict[str, str] = entry["superseded_map"]

        # Enforce canonical issuing authority even when no document code (QH/NĐ-CP) is cited
        if "venue" not in mismatches:
            if canonical_authority == "Quốc hội" and _has_wrong_qh_authority(text_lower, venue_lower):
                mismatches.append("venue")
                reasons.append(
                    f"Sai cơ quan ban hành: {canonical_name} thuộc thẩm quyền ban hành của Quốc hội"
                )
            elif canonical_authority == "Chính phủ" and _has_wrong_nd_authority(text_lower, venue_lower):
                mismatches.append("venue")
                reasons.append(
                    f"Sai cơ quan ban hành: {canonical_name} thuộc thẩm quyền ban hành của Chính phủ"
                )

        if (
            not name_matched
            and code_matched
            and canonical_name.startswith("Luật ")
            and re.search(
                r"\b(?:luật\s+(?!số(?:\b|\d))[A-ZÀ-Ỹa-zà-ỹ]{2,}|law\s+on\s+[A-Za-z]{2,})",
                text,
                re.IGNORECASE,
            )
        ):
            mismatches.append("title")
            reasons.append(
                f"Tên văn bản không khớp với số hiệu {code_str} (số hiệu chuẩn thuộc về {canonical_name})"
            )

        # Check if any valid year is cited
        cited_years = set(years_in_text) | ({primary_year} if primary_year else set())
        cited_years.discard("")

        if cited_years and not (cited_years & valid_years):
            mismatches.append("year")
            reasons.append(
                f"Năm ban hành ({', '.join(sorted(cited_years))}) không khớp với lịch sử lập pháp của {canonical_name} "
                f"(các năm hợp lệ: {', '.join(sorted(valid_years))})"
            )
        elif code_year and explicit_cited_years and "year" not in mismatches:
            conflicting_cited_years = sorted(
                y
                for y in explicit_cited_years
                if y != code_year and (y not in valid_years or code_year not in explicit_cited_years)
            )
            if conflicting_cited_years:
                mismatches.append("year")
                reasons.append(
                    f"Năm trích dẫn ({', '.join(conflicting_cited_years)}) không khớp với số hiệu {code_str} "
                    f"và lịch sử lập pháp của {canonical_name} (các năm hợp lệ: {', '.join(sorted(valid_years))})"
                )

        # If a specific year is matched and a code number is provided, verify the exact code number;
        # prefer code_year when valid so amended statutes (e.g. "Bộ luật Hình sự 2015 (100/2015/QH13), sửa đổi 2017")
        # verify against the enactment year of the cited code.
        if code_year and code_year in valid_years:
            matched_year: str | None = code_year
        elif primary_year in valid_years:
            matched_year = primary_year
        else:
            matched_year = next(iter(cited_years & valid_years), None)
        canonical_year_for_code = matched_year or (sorted(entry["active_years"])[-1] if entry.get("active_years") else None)
        expected_code = codes_by_year.get(canonical_year_for_code) if canonical_year_for_code else None
        if expected_code and code_str and _normalize_doc_code(expected_code) != _normalize_doc_code(code_str):
            mismatches.append("title")
            reasons.append(
                f"Sai số hiệu văn bản: {canonical_name} năm {canonical_year_for_code} có số hiệu chuẩn là {expected_code} "
                f"(ghi nhận: {code_str})"
            )

        if mismatches:
            statute_err_rules = ["R-LEGAL-DOCUMENT", "R-VN-LEGAL-MISMATCH"]
            if has_invalid_calendar_date or is_impossible_code_num:
                statute_err_rules.append("R-VN-LEGAL-FABRICATED")
            return VNLegalVerificationResult(
                is_valid=False,
                is_verified_statute=False,
                canonical_name=canonical_name,
                canonical_code=expected_code,
                canonical_authority=canonical_authority,
                mismatched_fields=list(dict.fromkeys(mismatches)),
                triggered_rules=statute_err_rules,
                reasoning="Phát hiện sai lệch thông tin văn bản quy phạm pháp luật Việt Nam: " + "; ".join(reasons),
            )

        is_superseded = bool(matched_year and matched_year in superseded_map and not (cited_years & entry["active_years"]))
        superseded_by = (
            superseded_map.get(matched_year)
            if (is_superseded and matched_year is not None)
            else None
        )
        rules = ["R-LEGAL-DOCUMENT", "R-VN-LEGAL-VERIFIED"]
        if is_superseded:
            rules.append("R-VN-LEGAL-SUPERSEDED")
            reason_msg = (
                f"Đã xác thực văn bản pháp luật Việt Nam: {canonical_name} ({matched_year}"
                + (f", số hiệu {expected_code}" if expected_code else "")
                + f", cơ quan ban hành: {canonical_authority}). "
                f"Lưu ý hiệu lực: Văn bản này đã hết hiệu lực và được thay thế bởi {superseded_by}."
            )
        else:
            reason_msg = (
                f"Đã xác thực văn bản pháp luật Việt Nam hợp lệ: {canonical_name}"
                + (f" ({matched_year})" if matched_year else "")
                + (f" — Số hiệu: {expected_code}" if expected_code else "")
                + f" — Cơ quan ban hành: {canonical_authority} (Đang có hiệu lực thi hành)."
            )

        return VNLegalVerificationResult(
            is_valid=True,
            is_verified_statute=True,
            is_superseded=is_superseded,
            canonical_name=canonical_name,
            canonical_code=expected_code or code_str,
            canonical_authority=canonical_authority,
            superseded_by=superseded_by,
            mismatched_fields=[],
            triggered_rules=rules,
            reasoning=reason_msg,
        )

    # 4. Non-registry legal document (e.g., Nghị định, Thông tư, Quyết định, Bản án)
    # Check for fabricated / hallucinated legal codes, non-existent Bộ luật, or impossible dates
    is_fabricated_legal = False

    # 4a. Vietnam only has 6 official Codes (Bộ luật), all registered above. Any other domestic "Bộ luật" is fabricated
    # (foreign comparative-law codes were already exempted above via _is_foreign_legal_citation,
    # and subordinate implementing decrees/circulars legitimately cite their parent Bộ luật in their title).
    if not is_subordinate_instrument and re.search(r"\bbộ\s*luật\b", text_lower):
        is_fabricated_legal = True
        mismatches.append("title")
        reasons.append(
            "Văn bản có dấu hiệu bịa đặt: Pháp luật Việt Nam chỉ có 6 Bộ luật chính thức (Dân sự, Hình sự, Lao động, Tố tụng dân sự, Tố tụng hình sự, Hàng hải)"
        )

    # 4b. Propagate Step-0 impossible calendar dates (mismatches/reasons already recorded in Step 0)
    if has_invalid_calendar_date:
        is_fabricated_legal = True

    # 4c. Propagate Step-2b impossible document code numbers (mismatches/reasons already recorded in Step 2b)
    if is_impossible_code_num:
        is_fabricated_legal = True

    if mismatches:
        rules_err = ["R-LEGAL-DOCUMENT", "R-VN-LEGAL-MISMATCH"]
        if is_fabricated_legal:
            rules_err.append("R-VN-LEGAL-FABRICATED")
        return VNLegalVerificationResult(
            is_valid=False,
            is_verified_statute=False,
            canonical_code=None if is_fabricated_legal else code_str,
            canonical_authority=extracted_venue,
            mismatched_fields=list(dict.fromkeys(mismatches)),
            triggered_rules=rules_err,
            reasoning="Phát hiện sai lệch / nghi vấn bịa đặt văn bản quy phạm pháp luật Việt Nam: " + "; ".join(reasons),
        )

    rules = ["R-LEGAL-DOCUMENT"]
    inferred_authority = extracted_venue
    if not inferred_authority and code_suffix_norm:
        if code_suffix_norm == "ND-CP":
            inferred_authority = "Chính phủ"
        elif code_suffix_norm in ("QD-TTG", "CT-TTG"):
            inferred_authority = "Thủ tướng Chính phủ"
        elif code_suffix_norm.startswith("QH"):
            inferred_authority = "Quốc hội"
    return VNLegalVerificationResult(
        is_valid=True,
        is_verified_statute=False,
        canonical_code=code_str,
        canonical_authority=inferred_authority,
        mismatched_fields=[],
        triggered_rules=rules,
        reasoning=(
            f"Ghi nhận tài liệu quy phạm pháp luật / hành chính Việt Nam ({code_str or 'nguồn pháp lý'}): "
            f"hợp lệ về cấu trúc số hiệu nhưng ngoài danh mục đạo luật trọng tâm đối chiếu tự động — {text[:90]}..."
        ),
    )
