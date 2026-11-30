"""Shape tests for the CITRA film v4 demo thesis and its reference list.

Run from the worktree root:
    .venv/bin/pytest marketing/citra-promo/capture/demo/test_demo_data.py -v
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import fitz  # PyMuPDF

DEMO_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(DEMO_DIR))

REFS_PATH = DEMO_DIR / "references.json"


def _load_refs() -> list[dict]:
    return json.loads(REFS_PATH.read_text(encoding="utf-8"))


def test_reference_list_shape() -> None:
    refs = _load_refs()
    assert len(refs) == 47
    assert [r["index"] for r in refs] == list(range(1, 48))
    assert {r["kind"] for r in refs} <= {"verified", "drift", "fabricated"}

    fabricated = [r for r in refs if r["kind"] == "fabricated"]
    assert len(fabricated) == 1
    assert fabricated[0]["index"] == 23
    assert "10.9999/" in fabricated[0]["apa"]
    assert fabricated[0]["apa"].startswith("Smith, J., & Nguyen, T. (2024)")

    # Year drift: Devlin et al. (BERT) is NAACL 2019 (DOI 10.18653/v1/N19-1423).
    # The brief proposed citing it as "2018 arXiv", but the real CITRA pipeline
    # (year_tolerance=1) correctly VERIFIES that — it is a legitimate citation of
    # the arXiv version. A detectable drift needs |cited - 2019| >= 2, so the demo
    # cites it as 2021 (real pipeline -> metadata_error, mismatched_fields=[year]).
    drift = [r for r in refs if r["kind"] == "drift"]
    assert len(drift) == 1
    assert "Devlin" in drift[0]["apa"]
    assert "(2021)" in drift[0]["apa"]
    assert "10.18653/v1/N19-1423" in drift[0]["apa"]

    # No other reference may reuse the unregistered DOI prefix.
    others = [r for r in refs if r["kind"] != "fabricated"]
    assert all("10.9999/" not in r["apa"] for r in others)


def test_pdf_contains_references(tmp_path: Path) -> None:
    from build_demo_thesis import build

    out = build(
        tmp_path / "thesis.pdf",
        _load_refs(),
        author="Nguyễn Minh Anh",
        title="Transformer-based Automatic Essay Feedback",
    )
    assert out.exists()

    with fitz.open(out) as doc:
        page_count = doc.page_count
        text = "\n".join(page.get_text() for page in doc)

    assert 8 <= page_count <= 30
    assert "References" in text
    assert "[23]" in text
    assert "10.9999/" in text
    # Every reference index is cited in the body and listed in the bibliography.
    for n in range(1, 48):
        assert f"[{n}]" in text
