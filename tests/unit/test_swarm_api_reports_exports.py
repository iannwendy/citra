"""Comprehensive regression tests for Stage A (be-api-reports):
- [SHARE-01] & [Blind Spot #4]: Public shared report allowlist, neural-tag stripping, Cache-Control
- [API-03]: Safe GET PDF/DOCX export defaults (include_share_link=False) & active token reuse
- [EXPORT-01..06] & [REPORT-10] & [RC-3]: Localized disclaimers, PDF compliance notice & table SPAN /
  no incomplete_meta double-count, Auto-Healed DOCX notice & PDF source support, RFC 5987 headers,
  BibTeX comma-separated author splitting & @inproceedings conference mapping
- [PERF-01] & [RBAC-01]: Compact JSON payload, matched_sources dedup, Basic Pro-trace redaction
- [SANDBOX-03/08/11] & [API-01/02/09] & [RBAC-03]: BibTeX/RIS sandbox parsing, strict Pydantic 422,
  stance/evidence serialization, <50ms giant prose fast-reject, path/query bounds & preview RBAC order
- [TEACHER-01/05] & [RBAC-03]: Verdict revert endpoint + audit logs, min_length=5 reason, role-before-DB
"""

from __future__ import annotations

import io
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import bcrypt
import fitz
import pytest
from docx import Document as WordDocument
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from integrity_checker.api import deps
from integrity_checker.api.main import create_app
from integrity_checker.api.routes import essays as essays_mod
from integrity_checker.api.routes import report as report_mod
from integrity_checker.db import session as db_session_mod
from integrity_checker.db.models import (
    AuditLog,
    Base,
    CitationRecord,
    Class,
    ClassMembership,
    EssayRecord,
    EssayShareToken,
    SecurityAuditEvent,
    User,
    VerdictRecord,
)
from integrity_checker.export.bibliography_formatter import (
    _split_raw_authors_str,
    format_canonical_entry,
)
from integrity_checker.export.docx_exporter import export_auto_healed_docx
from integrity_checker.models.citation import Citation
from integrity_checker.models.source import SourceCandidate, SourceResult
from integrity_checker.models.validation import (
    CitationVerdict,
    MatchFeatures,
    ValidationLabel,
)
from integrity_checker.pipeline.integrity_pipeline import IntegrityPipeline


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolated FastAPI + SQLite test environment with clean rate limiters and share cache."""
    db_path = tmp_path / "swarm_api_reports.db"
    engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _set_pragma(dbapi_conn, _conn_record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _get_session() -> Session:
        return session_factory()

    def _override_get_db():
        s = session_factory()
        try:
            yield s
        finally:
            s.close()

    monkeypatch.setattr(db_session_mod, "get_session", _get_session)
    monkeypatch.setattr(essays_mod, "UPLOADS_DIR", tmp_path / "uploads")
    (tmp_path / "uploads").mkdir(parents=True, exist_ok=True)
    with essays_mod._active_share_cache_lock:
        essays_mod._ACTIVE_SHARE_TOKEN_CACHE.clear()
    with essays_mod._public_sandbox_rate_lock:
        essays_mod._public_sandbox_rate_buckets.clear()
    with essays_mod._sandbox_verify_rate_lock:
        essays_mod._sandbox_verify_rate_buckets.clear()

    app = create_app()
    app.dependency_overrides[deps.get_db] = _override_get_db

    try:
        yield SimpleNamespace(
            app=app,
            client=TestClient(app),
            session_factory=session_factory,
            uploads_dir=tmp_path / "uploads",
        )
    finally:
        with essays_mod._active_share_cache_lock:
            essays_mod._ACTIVE_SHARE_TOKEN_CACHE.clear()
        app.dependency_overrides.clear()
        engine.dispose()


def _create_user_and_headers(
    env,
    username: str,
    *,
    role: str = "user",
    plan_tier: str = "pro",
    can_override_verdicts: int = 1,
) -> tuple[int, dict[str, str]]:
    pw_hash = bcrypt.hashpw(b"StrongPass123!", bcrypt.gensalt()).decode("utf-8")
    s = env.session_factory()
    try:
        u = User(
            username=username,
            email=f"{username}@example.com",
            password_hash=pw_hash,
            role=role,
            plan_tier=plan_tier,
            subscription_status="active",
            is_active=1,
            can_override_verdicts=can_override_verdicts,
        )
        s.add(u)
        s.commit()
        uid = int(u.id)
    finally:
        s.close()

    resp = env.client.post(
        "/api/auth/login",
        json={"username": username, "password": "StrongPass123!"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    return uid, {"Authorization": f"Bearer {token}"}


# ---------------------------------------------------------------------------
# 1. [SHARE-01] & [Blind Spot #4] & [API-03]
# ---------------------------------------------------------------------------


def test_shared_report_public_allowlist_strips_draft_prose_and_sets_private_cache(
    isolated_env,
) -> None:
    """[SHARE-01] & [Blind Spot #4]: /shared/{token} strips unpublished draft prose, duplicate
    matched_sources, [Neural: ...] tags, and internal override notes while exposing safe allowlist
    + override drift timestamp + Cache-Control: no-store, private."""
    uid, hdrs = _create_user_and_headers(isolated_env, "share_owner", plan_tier="pro")
    s = isolated_env.session_factory()
    try:
        essay = EssayRecord(
            user_id=uid,
            filename="confidential_thesis_2026.pdf",
            num_pages=12,
            job_status="completed",
            cis_json=json.dumps({"score": 84.5, "components": {"verified_ratio": 0.9}}),
        )
        s.add(essay)
        s.flush()
        ovr_ts = datetime(2026, 11, 20, 14, 30, 0, tzinfo=UTC)
        verdict = VerdictRecord(
            essay_id=essay.id,
            citation_raw="Vaswani, A. (2017). Attention Is All You Need. NeurIPS.",
            label="verified",
            confidence=0.95,
            mapping_status="matched",
            mapping_confidence=0.98,
            reasoning=(
                "Confirmed across scholarly databases. "
                "[Neural: content alignment score=0.21 (low) stance=contradiction_risk]"
            ),
            triggered_rules=json.dumps(["R-CONSENSUS-FULL", "R-RETRACTED-PAPER"]),
            mismatched_fields="[]",
            is_overridden=True,
            override_note="INTERNAL NOTE: Student showed signed publisher PDF",
            overridden_by="prof_secret_reviewer",
            context="SECRET UNPUBLISHED MANUSCRIPT DRAFT SENTENCE ALPHA.",
            features=json.dumps(
                {
                    "title_sim_fuzzy": 0.97,
                    "url_status": "archived_alive",
                    "url_status_code": 200,
                    "archive_url": "https://web.archive.org/web/2025/https://example.edu/paper",
                    "cross_lingual_detected": True,
                    "cross_lingual_title_sim": 0.88,
                    "html_meta": {
                        "page_title": "Attention Paper",
                        "site_name": "arXiv",
                        "is_soft_404": False,
                        "_internal_raw_html": "<secret>draft leak</secret>",
                    },
                    "html_meta_title_sim": 0.92,
                    "best_cited_sentence": "SECRET DRAFT SENTENCE MUST NOT LEAK.",
                    "occurrence_alignments": [
                        {"sentence": "ANOTHER UNPUBLISHED SENTENCE", "score": 0.42}
                    ],
                    "best_evidence_sentence": "Abstract evidence sentence.",
                    "evidence_sentences": ["Evidence A"],
                    "original_label": "metadata_error",
                    "override_note": "INTERNAL FEATURE NOTE",
                    "overridden_by": "prof_secret_reviewer",
                    "overridden_at": ovr_ts.isoformat(),
                    "citation_link": {
                        "reference_id": "ref-0001",
                        "status": "matched",
                        "context": "LEAKED LINK CONTEXT SENTENCE",
                    },
                    "matched_sources": [
                        {
                            "source": "openalex",
                            "source_name": "openalex",
                            "title": "Attention Is All You Need",
                            "authors": ["Ashish Vaswani"],
                            "year": "2017",
                            "venue": "NeurIPS",
                            "doi": "10.48550/arXiv.1706.03762",
                            "external_ids": {"arxiv": "1706.03762", "_agreed_sources": ["openalex"]},
                        }
                    ],
                }
            ),
        )
        s.add(verdict)
        s.commit()
        eid = int(essay.id)
    finally:
        s.close()

    share_resp = isolated_env.client.post(f"/api/essays/{eid}/share", headers=hdrs)
    assert share_resp.status_code == 200
    tok = share_resp.json()["share_token"]

    pub_resp = isolated_env.client.get(f"/api/essays/shared/{tok}")
    assert pub_resp.status_code == 200, pub_resp.text
    assert pub_resp.headers.get("cache-control") == "no-store, private"

    raw_text = pub_resp.text
    for forbidden_secret in (
        "SECRET DRAFT SENTENCE",
        "ANOTHER UNPUBLISHED SENTENCE",
        "SECRET UNPUBLISHED MANUSCRIPT",
        "LEAKED LINK CONTEXT SENTENCE",
        "INTERNAL NOTE",
        "INTERNAL FEATURE NOTE",
        "prof_secret_reviewer",
        "_internal_raw_html",
        "_agreed_sources",
        "[Neural:",
    ):
        assert forbidden_secret not in raw_text, f"Leaked private data: {forbidden_secret}"

    data = pub_resp.json()
    assert data["has_instructor_overrides"] is True
    assert data["last_updated_at"] is not None
    v = data["verdicts"][0]
    feats = v["features"]

    # Stripped from public features
    for forbidden_key in (
        "best_cited_sentence",
        "occurrence_alignments",
        "matched_sources",
        "best_evidence_sentence",
        "evidence_sentences",
        "override_note",
        "overridden_by",
        "original_label",
        "context",
    ):
        assert forbidden_key not in feats

    # Public allowlist preserved
    assert feats["url_status"] == "archived_alive"
    assert feats["archive_url"].startswith("https://web.archive.org/")
    assert feats["cross_lingual_detected"] is True
    assert feats["cross_lingual_title_sim"] == pytest.approx(0.88)
    assert feats["html_meta"]["page_title"] == "Attention Paper"
    assert feats["retracted"] is True
    assert feats["is_retracted"] is True
    assert feats["is_overridden"] is True
    assert feats["overridden_at"] is not None
    assert v["is_overridden"] is True
    assert v["overridden_at"] is not None
    assert v["citation_link"]["reference_id"] == "ref-0001"
    assert "context" not in v["citation_link"]


def test_get_report_defaults_no_share_link_and_reuses_active_token_when_opted_in(
    isolated_env,
) -> None:
    """[API-03]: GET PDF/DOCX never mints share tokens by default; include_share_link=true reuses
    an existing active non-revoked token instead of creating duplicates."""
    uid, hdrs = _create_user_and_headers(isolated_env, "export_owner", plan_tier="pro")
    s = isolated_env.session_factory()
    try:
        essay = EssayRecord(
            user_id=uid,
            filename="my_paper.pdf",
            num_pages=4,
            job_status="completed",
            cis_json=json.dumps({"score": 90.0}),
        )
        s.add(essay)
        s.flush()
        s.add(
            VerdictRecord(
                essay_id=essay.id,
                citation_raw="Vaswani, A. (2017). Attention Is All You Need. NeurIPS.",
                label="verified",
                confidence=0.98,
                mapping_status="matched",
                mapping_confidence=1.0,
                reasoning="Confirmed.",
                triggered_rules="[]",
                mismatched_fields="[]",
                features="{}",
            )
        )
        s.commit()
        eid = int(essay.id)
    finally:
        s.close()

    # 1. Default GET PDF & DOCX must NOT create any share token or embed receipt URL
    r_pdf_default = isolated_env.client.get(f"/api/essays/{eid}/report?format=pdf", headers=hdrs)
    r_docx_default = isolated_env.client.get(f"/api/essays/{eid}/report?format=docx", headers=hdrs)
    assert r_pdf_default.status_code == 200
    assert r_docx_default.status_code == 200
    assert r_pdf_default.headers.get("cache-control") == "no-store"
    assert r_docx_default.headers.get("cache-control") == "no-store"

    with fitz.open(stream=r_pdf_default.content, filetype="pdf") as pdf_doc:
        default_pdf_txt = "\n".join(p.get_text() for p in pdf_doc)
    assert "/verify/share/" not in default_pdf_txt

    s = isolated_env.session_factory()
    try:
        tokens = s.query(EssayShareToken).filter(EssayShareToken.essay_id == eid).all()
        assert tokens == []
    finally:
        s.close()

    # 2. Explicit include_share_link=true mints ONCE and reuses across PDF + PDF + DOCX
    r_pdf_1 = isolated_env.client.get(
        f"/api/essays/{eid}/report?format=pdf&include_share_link=true", headers=hdrs
    )
    r_pdf_2 = isolated_env.client.get(
        f"/api/essays/{eid}/report?format=pdf&include_share_link=true", headers=hdrs
    )
    r_docx_1 = isolated_env.client.get(
        f"/api/essays/{eid}/report?format=docx&include_share_link=true", headers=hdrs
    )
    assert r_pdf_1.status_code == 200
    assert r_pdf_2.status_code == 200
    assert r_docx_1.status_code == 200

    with fitz.open(stream=r_pdf_1.content, filetype="pdf") as d1:
        txt1 = "".join("".join(p.get_text() for p in d1).split())
    with fitz.open(stream=r_pdf_2.content, filetype="pdf") as d2:
        txt2 = "".join("".join(p.get_text() for p in d2).split())
    doc_word = WordDocument(io.BytesIO(r_docx_1.content))
    docx_txt = "".join("".join(p.text for p in doc_word.paragraphs).split())

    import re as _re

    m1 = _re.search(r"sh_\d+_\d+_[0-9a-f]{40}", txt1)
    m2 = _re.search(r"sh_\d+_\d+_[0-9a-f]{40}", txt2)
    m3 = _re.search(r"sh_\d+_\d+_[0-9a-f]{40}", docx_txt)
    assert m1 and m2 and m3
    assert m1.group(0) == m2.group(0) == m3.group(0)

    s = isolated_env.session_factory()
    try:
        active_tokens = (
            s.query(EssayShareToken)
            .filter(EssayShareToken.essay_id == eid, EssayShareToken.revoked_at.is_(None))
            .all()
        )
        assert len(active_tokens) == 1
    finally:
        s.close()

    # 3. After revocation, include_share_link=true mints a fresh non-revoked token
    assert isolated_env.client.delete(f"/api/essays/{eid}/share", headers=hdrs).status_code == 200
    r_pdf_3 = isolated_env.client.get(
        f"/api/essays/{eid}/report?format=pdf&include_share_link=true", headers=hdrs
    )
    assert r_pdf_3.status_code == 200
    with fitz.open(stream=r_pdf_3.content, filetype="pdf") as d3:
        txt3 = "".join("".join(p.get_text() for p in d3).split())
    m4 = _re.search(r"sh_\d+_\d+_[0-9a-f]{40}", txt3)
    assert m4 and m4.group(0) != m1.group(0)
    assert isolated_env.client.get(f"/api/essays/shared/{m1.group(0)}").status_code == 403
    assert isolated_env.client.get(f"/api/essays/shared/{m4.group(0)}").status_code == 200


# ---------------------------------------------------------------------------
# 2. [EXPORT-01..06] & [REPORT-10] & [RC-3]
# ---------------------------------------------------------------------------


def test_export_disclaimers_pdf_summary_no_double_count_and_rfc5987_headers(
    isolated_env,
) -> None:
    """Verify EN/VI JSON disclaimers, PDF compliance notice + SPAN + zero incomplete_meta double-count,
    Auto-Healed DOCX compliance notice for PDF sources, and RFC 5987 headers without double extensions."""
    uid, hdrs = _create_user_and_headers(isolated_env, "exp_vn_user", plan_tier="pro")
    vn_filename = "Luận văn Tốt nghiệp ĐH 2026.pdf"
    s = isolated_env.session_factory()
    try:
        essay = EssayRecord(
            user_id=uid,
            filename=vn_filename,
            num_pages=6,
            job_status="completed",
            cis_json=json.dumps({"score": 75.0, "disclaimer": "Hệ thống này chỉ hỗ trợ"}),
        )
        s.add(essay)
        s.flush()
        s.add_all(
            [
                VerdictRecord(
                    essay_id=essay.id,
                    citation_raw="Vaswani, A. (2017). Attention Is All You Need. NeurIPS.",
                    label="verified",
                    confidence=0.98,
                    mapping_status="matched",
                    mapping_confidence=1.0,
                    reasoning="Verified.",
                    triggered_rules="[]",
                    mismatched_fields="[]",
                    features="{}",
                ),
                VerdictRecord(
                    essay_id=essay.id,
                    citation_raw="He, K. (2015). Deep Residual Learning. CVPR.",
                    label="metadata_error",
                    confidence=0.84,
                    mapping_status="matched",
                    mapping_confidence=1.0,
                    reasoning="Year mismatch.",
                    triggered_rules=json.dumps(["R-YEAR-MISMATCH"]),
                    mismatched_fields=json.dumps(["year"]),
                    features="{}",
                ),
                VerdictRecord(
                    essay_id=essay.id,
                    citation_raw="Nguyen, V. A. Incomplete reference missing year",
                    label="metadata_error",
                    confidence=0.60,
                    mapping_status="matched",
                    mapping_confidence=1.0,
                    reasoning="Incomplete bibliographic metadata.",
                    triggered_rules=json.dumps(["R-INCOMPLETE-METADATA"]),
                    mismatched_fields="[]",
                    features="{}",
                ),
                VerdictRecord(
                    essay_id=essay.id,
                    citation_raw="Chính phủ (2025). Nghị định 10/2025/NĐ-CP.",
                    label="resource",
                    confidence=0.95,
                    mapping_status="matched",
                    mapping_confidence=1.0,
                    reasoning="Legal statute.",
                    triggered_rules=json.dumps(["R-LEGAL-DOCUMENT"]),
                    mismatched_fields="[]",
                    features="{}",
                ),
            ]
        )
        s.commit()
        eid = int(essay.id)
    finally:
        s.close()

    # 1. Localized JSON disclaimer (EN vs VI)
    r_en = isolated_env.client.get(f"/api/essays/{eid}/report?format=json&lang=en", headers=hdrs)
    r_vi = isolated_env.client.get(f"/api/essays/{eid}/report?format=json&lang=vi", headers=hdrs)
    assert r_en.status_code == 200 and r_vi.status_code == 200
    en_json = r_en.json()
    vi_json = r_vi.json()
    assert "decision-support" in en_json["disclaimer"].lower()
    assert "Hệ thống này" not in en_json["disclaimer"]
    assert "Hệ thống này" not in en_json["cis"]["disclaimer"]
    assert "hỗ trợ" in vi_json["disclaimer"].lower()

    # 2. RFC 5987 Content-Disposition without double extensions across JSON, CSV, PDF, DOCX, Healed DOCX
    for url, expected_ext in (
        (f"/api/essays/{eid}/report?format=json", "report.json"),
        (f"/api/essays/{eid}/report?format=csv", "report.csv"),
        (f"/api/essays/{eid}/report?format=pdf&lang=en", "report.pdf"),
        (f"/api/essays/{eid}/report?format=docx&lang=en", "report.docx"),
        (f"/api/essays/{eid}/export-healed-docx?style=apa&lang=en", "docx"),
    ):
        resp = isolated_env.client.get(url, headers=hdrs)
        assert resp.status_code == 200, f"{url} failed: {resp.text}"
        cd = resp.headers.get("content-disposition", "")
        assert "filename*=UTF-8''" in cd, cd
        assert ".pdf.report." not in cd.lower(), cd
        assert ".pdf_auto_healed" not in cd.lower(), cd
        assert expected_ext in cd, cd

    # Also verify sandbox helper strips non-pdf extension cleanly
    sandbox_cd = essays_mod._rfc5987_pdf_content_disposition("Luận văn.docx")
    assert ".docx.pdf" not in sandbox_cd.lower()
    assert 'filename="Luan van.pdf"' in sandbox_cd
    assert "filename*=UTF-8''Lu%E1%BA%ADn%20v%C4%83n.pdf" in sandbox_cd

    # 3. PDF EN & VI: Compliance notice present, zero double-count of incomplete_meta
    r_pdf_en = isolated_env.client.get(
        f"/api/essays/{eid}/report?format=pdf&lang=en", headers=hdrs
    )
    with fitz.open(stream=r_pdf_en.content, filetype="pdf") as pdf_en:
        en_pdf_text = " ".join(" ".join(p.get_text().split()) for p in pdf_en)
    assert "Academic Decision-Support Compliance Notice" in en_pdf_text
    assert "Suspected Hallucination" not in en_pdf_text
    # 4 total verdicts -> Verified=1 (25.0%), Details Mismatch=1 (25.0%), Incomplete Details=1 (25.0%), Web/Legal=1 (25.0%)
    assert "Details Mismatch 1 25.0%" in en_pdf_text
    assert "Incomplete Details 1 25.0%" in en_pdf_text

    r_pdf_vi = isolated_env.client.get(
        f"/api/essays/{eid}/report?format=pdf&lang=vi", headers=hdrs
    )
    with fitz.open(stream=r_pdf_vi.content, filetype="pdf") as pdf_vi:
        vi_pdf_text = " ".join(" ".join(p.get_text().split()) for p in pdf_vi)
    assert "Lưu ý tuân thủ" in vi_pdf_text
    assert "Sai lệch thông tin 1 25.0%" in vi_pdf_text
    assert "Thiếu thông tin trích dẫn 1 25.0%" in vi_pdf_text
    assert "Đối chiếu trích dẫn trong bài & danh mục" in vi_pdf_text

    # 4. Auto-Healed DOCX on a PDF source essay ([EXPORT-01] + [EXPORT-05])
    r_heal_en = isolated_env.client.get(
        f"/api/essays/{eid}/export-healed-docx?style=apa&lang=en", headers=hdrs
    )
    assert r_heal_en.status_code == 200
    doc_en = WordDocument(io.BytesIO(r_heal_en.content))
    txt_heal_en = "\n".join(p.text for p in doc_en.paragraphs)
    assert "ACADEMIC DECISION-SUPPORT COMPLIANCE NOTICE" in txt_heal_en
    assert "decision-support" in txt_heal_en.lower()

    healed_vi_bytes = export_auto_healed_docx(
        essay_filename=vn_filename,
        verdicts=[{"citation_raw": "Vaswani (2017). Attention.", "label": "verified"}],
        style="apa",
        original_docx_path=None,
        lang="vi",
    )
    doc_vi = WordDocument(io.BytesIO(healed_vi_bytes))
    txt_heal_vi = "\n".join(p.text for p in doc_vi.paragraphs)
    assert "LƯU Ý TUÂN THỦ" in txt_heal_vi
    assert "decision-support" in txt_heal_vi.lower()


def test_bibtex_comma_author_splitting_and_inproceedings_mapping() -> None:
    """[EXPORT-06] & [REPORT-10]: Comma-separated 'Last, First, Last2, First2' splits into exact
    author pairs, and conference proceedings map to @inproceedings + booktitle (journals stay @article)."""
    assert _split_raw_authors_str("Vaswani, Ashish, Shazeer, Noam, Parmar, Niki") == [
        "Vaswani, Ashish",
        "Shazeer, Noam",
        "Parmar, Niki",
    ]
    assert _split_raw_authors_str("Vaswani, A., Shazeer, N., Parmar, N.") == [
        "Vaswani, A.",
        "Shazeer, N.",
        "Parmar, N",
    ]
    assert _split_raw_authors_str("Acemoglu, Daron, Johnson, Simon, Robinson, James A.") == [
        "Acemoglu, Daron",
        "Johnson, Simon",
        "Robinson, James A",
    ]
    assert _split_raw_authors_str("van der Maaten, Laurens, Hinton, Geoffrey") == [
        "van der Maaten, Laurens",
        "Hinton, Geoffrey",
    ]
    # Regular "First Last, First2 Last2" must stay 4 distinct authors (not paired!)
    assert _split_raw_authors_str(
        "Ashish Vaswani, Noam Shazeer, Niki Parmar, Jakob Uszkoreit"
    ) == ["Ashish Vaswani", "Noam Shazeer", "Niki Parmar", "Jakob Uszkoreit"]

    # List containing comma-packed Last, First pairs
    conf_out = format_canonical_entry(
        {
            "title": "Attention Is All You Need",
            "authors": ["Vaswani, Ashish, Shazeer, Noam, Parmar, Niki"],
            "year": "2017",
            "venue": "NeurIPS",
            "doi": "10.48550/arXiv.1706.03762",
        },
        index=1,
        style="bibtex",
    )
    assert conf_out["bibtex"].startswith("@inproceedings{")
    assert "booktitle = {NeurIPS}" in conf_out["bibtex"]
    assert "author = {Vaswani, Ashish and Shazeer, Noam and Parmar, Niki}" in conf_out["bibtex"]

    for conf_venue in (
        "ICLR",
        "International Conference on Learning Representations (ICLR)",
        "NeurIPS",
        "ICASSP",
        "Proceedings of the Association for Computational Linguistics (ACL)",
        "IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR)",
        "IEEE Symposium on Security and Privacy",
    ):
        rendered = format_canonical_entry(
            {"title": "Conference Study", "authors": ["Smith, John"], "year": "2024", "venue": conf_venue},
            index=1,
            style="bibtex",
        )
        assert rendered["bibtex"].startswith("@inproceedings{"), f"{conf_venue} -> {rendered['bibtex']}"
        assert "booktitle = {" in rendered["bibtex"]

    for journal_venue in (
        "IEEE Transactions on Pattern Analysis and Machine Intelligence",
        "IEEE Access",
        "IEEE Signal Processing Letters",
        "Journal of Machine Learning Research",
        "American Economic Review",
        "Nature",
    ):
        rendered = format_canonical_entry(
            {"title": "Journal Study", "authors": ["Smith, John"], "year": "2024", "venue": journal_venue},
            index=1,
            style="bibtex",
        )
        assert rendered["bibtex"].startswith("@article{"), f"{journal_venue} -> {rendered['bibtex']}"
        assert "journal = {" in rendered["bibtex"]


# ---------------------------------------------------------------------------
# 3. [PERF-01] & [RBAC-01]
# ---------------------------------------------------------------------------


def test_report_json_compact_deduplicated_and_basic_entitlement_redaction(
    isolated_env,
) -> None:
    """[PERF-01] & [RBAC-01]: Compact JSON by default (pretty=true indents), matched_sources
    deduplicated out of features, Basic users have Pro deep traces redacted without breaking
    free Layer-1/Layer-2 diff fields, and Cache-Control stays no-store."""
    basic_uid, basic_hdrs = _create_user_and_headers(
        isolated_env, "basic_perf_u", role="user", plan_tier="basic"
    )
    pro_uid, pro_hdrs = _create_user_and_headers(
        isolated_env, "pro_perf_u", role="user", plan_tier="pro"
    )

    def _seed_rich_essay(owner_id: int) -> int:
        s = isolated_env.session_factory()
        try:
            e = EssayRecord(
                user_id=owner_id,
                filename="long_thesis.pdf",
                num_pages=20,
                job_status="completed",
                cis_json=json.dumps({"score": 82.0}),
            )
            s.add(e)
            s.flush()
            s.add(
                CitationRecord(
                    essay_id=e.id,
                    raw_text="(Vaswani et al., 2017)",
                    citation_type="in_text",
                    style="APA",
                    page_num=2,
                    confidence=0.95,
                    context="Transformers replace recurrence (Vaswani et al., 2017).",
                    mapping_status="matched",
                    mapping_confidence=1.0,
                    citation_link_json=json.dumps([{"reference_id": "ref-0001", "status": "matched"}]),
                )
            )
            s.add(
                CitationRecord(
                    essay_id=e.id,
                    raw_text="Vaswani, A. (2019). Attention Is All You Need. NeurIPS.",
                    citation_type="reference_list",
                    style="APA",
                    page_num=18,
                    confidence=0.98,
                    context="Reference borrowed context from page 2 (Pro Deep Inspector).",
                    mapping_status="matched",
                    mapping_confidence=1.0,
                )
            )
            s.add(
                VerdictRecord(
                    essay_id=e.id,
                    citation_raw="Vaswani, A. (2019). Attention Is All You Need. NeurIPS.",
                    label="metadata_error",
                    confidence=0.89,
                    mapping_status="matched",
                    mapping_confidence=1.0,
                    reasoning="Year mismatch: 2019 vs 2017.",
                    triggered_rules=json.dumps(
                        [
                            "R-YEAR-MISMATCH",
                            "R-SINGLE-SOURCE-PARTIAL",
                            "R-RETRACTED-PAPER",
                            "R-INCOMPLETE-METADATA",
                            "R-URL-CONTENT-MISMATCH",
                            "R-LEGAL-DOCUMENT",
                            "R-CROSS-LINGUAL-TITLE-MATCH",
                        ]
                    ),
                    mismatched_fields=json.dumps(["year"]),
                    context="Transformers replace recurrence (Vaswani et al., 2017).",
                    features=json.dumps(
                        {
                            "title_sim_fuzzy": 0.99,
                            "year_distance": 2,
                            "occurrence_alignments": [{"page": 2, "bbox": [10, 20, 30, 40]}],
                            "best_evidence_sentence": "The dominant sequence transduction models...",
                            "best_cited_sentence": "Transformers replace recurrence.",
                            "rule_trace": [{"rule": "R-YEAR-MISMATCH", "weight": 0.4}],
                            "bbox": [10, 20, 30, 40],
                            "matched_sources": [
                                {
                                    "source": "openalex",
                                    "title": "Attention Is All You Need",
                                    "authors": ["Ashish Vaswani"],
                                    "year": "2017",
                                    "venue": "NeurIPS",
                                    "abstract": "A" * 400,
                                }
                            ],
                        }
                    ),
                )
            )
            s.commit()
            return int(e.id)
        finally:
            s.close()

    basic_eid = _seed_rich_essay(basic_uid)
    pro_eid = _seed_rich_essay(pro_uid)

    # 1. Pro user: compact JSON, no indent, matched_sources deduplicated from features, full Pro trace kept
    r_pro = isolated_env.client.get(f"/api/essays/{pro_eid}/report?format=json", headers=pro_hdrs)
    r_pro_pretty = isolated_env.client.get(
        f"/api/essays/{pro_eid}/report?format=json&pretty=true", headers=pro_hdrs
    )
    assert r_pro.status_code == 200 and r_pro_pretty.status_code == 200
    assert r_pro.headers.get("cache-control") == "no-store"
    assert "etag" not in {k.lower() for k in r_pro.headers}
    assert "\n  " not in r_pro.text
    assert "\n  " in r_pro_pretty.text
    assert len(r_pro.content) < len(r_pro_pretty.content)

    pro_data = r_pro.json()
    pro_v = pro_data["verdicts"][0]
    assert "matched_sources" not in pro_v["features"]
    assert len(pro_v["matched_sources"]) == 1
    assert "R-YEAR-MISMATCH" in pro_v["triggered_rules"]
    assert "R-SINGLE-SOURCE-PARTIAL" in pro_v["triggered_rules"]
    assert "occurrence_alignments" in pro_v["features"]
    assert pro_v["context"] is not None
    assert pro_data["references"][0]["context"] is not None

    # 2. Basic user: Pro rule-engine traces & contexts redacted, display-classification badges & Layer-1/2 diff preserved
    r_basic = isolated_env.client.get(
        f"/api/essays/{basic_eid}/report?format=json", headers=basic_hdrs
    )
    assert r_basic.status_code == 200
    basic_data = r_basic.json()
    basic_v = basic_data["verdicts"][0]
    assert "R-YEAR-MISMATCH" not in basic_v["triggered_rules"]
    assert "R-SINGLE-SOURCE-PARTIAL" not in basic_v["triggered_rules"]
    for public_badge_rule in (
        "R-RETRACTED-PAPER",
        "R-INCOMPLETE-METADATA",
        "R-URL-CONTENT-MISMATCH",
        "R-LEGAL-DOCUMENT",
        "R-CROSS-LINGUAL-TITLE-MATCH",
    ):
        assert public_badge_rule in basic_v["triggered_rules"]
    assert basic_v["context"] is None
    assert "occurrence_alignments" not in basic_v["features"]
    assert "best_evidence_sentence" not in basic_v["features"]
    assert "best_cited_sentence" not in basic_v["features"]
    assert "rule_trace" not in basic_v["features"]
    assert "bbox" not in basic_v["features"]
    assert "matched_sources" not in basic_v["features"]
    assert basic_data["extracted_citations"][0]["context"] is None
    assert basic_data["references"][0]["context"] is None

    # Free Layer-1 / Layer-2 diff fields remain intact for Basic users
    assert basic_v["label"] == "metadata_error"
    assert basic_v["mismatched_fields"] == ["year"]
    assert len(basic_v["matched_sources"]) == 1
    assert basic_v["matched_sources"][0]["year"] == "2017"
    assert basic_v["mapping_status"] == "matched"
    assert basic_v["is_retracted"] is True
    assert basic_v["features"]["title_sim_fuzzy"] == pytest.approx(0.99)
    assert basic_data["extracted_citations"][0]["mapping_status"] == "matched"


# ---------------------------------------------------------------------------
# 4. [SANDBOX-03/08/11] & [API-01/02/09] & [RBAC-03]
# ---------------------------------------------------------------------------


def test_sandbox_bibtex_ris_stance_giant_prose_and_pydantic_validation(
    isolated_env,
) -> None:
    """Verify BibTeX/RIS parsing in both /sandbox/verify & /sandbox/public-verify, strict Pydantic 422,
    stance_label/abstract_context_sim/best_evidence_sentence serialization, and <50ms giant prose guard."""
    _, pro_hdrs = _create_user_and_headers(isolated_env, "sandbox_pro", plan_tier="pro")
    retrieved_titles: list[str] = []

    class _SpyOrchestrator:
        async def retrieve(self, cit: Citation, *, allow_serpapi: bool | None = None) -> SourceResult:
            _ = allow_serpapi
            retrieved_titles.append(cit.title or cit.raw_text)
            return SourceResult(
                citation_raw=cit.raw_text,
                candidates=[
                    SourceCandidate(
                        source_name="crossref",
                        found=True,
                        doi="10.48550/arXiv.1706.03762",
                        title="Attention Is All You Need",
                        authors=["Ashish Vaswani", "Noam Shazeer"],
                        year="2017",
                        venue="NeurIPS",
                        abstract="We propose a new simple network architecture, the Transformer, based solely on attention mechanisms.",
                        confidence=0.98,
                    )
                ],
                sources_queried=["crossref"],
                sources_succeeded=["crossref"],
            )

    class _SpyChecker:
        def check(self, citation: Citation, source: SourceResult, **_kw) -> CitationVerdict:
            return CitationVerdict(
                citation=citation,
                label=ValidationLabel.METADATA_ERROR,
                confidence=0.86,
                reasoning="Claim contradicts source abstract.",
                triggered_rules=["R-CONTENT-CONTRADICTION"],
                mismatched_fields=["content"],
                matched_source=source,
                features=MatchFeatures(
                    title_sim_fuzzy=0.99,
                    stance_label="contradiction_risk",
                    abstract_context_sim=0.19,
                    best_evidence_sentence="We propose a new simple network architecture, the Transformer, based solely on attention mechanisms.",
                    best_evidence_score=0.81,
                    content_alignment_score=0.22,
                    citation_intent="result_comparison",
                ),
            )

    fake_pipeline = IntegrityPipeline(
        orchestrator=_SpyOrchestrator(),  # type: ignore[arg-type]
        checker=_SpyChecker(),  # type: ignore[arg-type]
    )
    isolated_env.app.dependency_overrides[deps.get_pipeline] = lambda: fake_pipeline

    bib_vaswani = """@inproceedings{vaswani2017attention,
      title = {Attention Is All You Need},
      author = {Vaswani, Ashish and Shazeer, Noam},
      booktitle = {NeurIPS},
      year = {2017},
      doi = {10.48550/arXiv.1706.03762}
    }"""

    ris_vaswani = """TY  - CONF
TI  - Attention Is All You Need
AU  - Vaswani, Ashish
AU  - Shazeer, Noam
PY  - 2017
JO  - NeurIPS
DO  - 10.48550/arXiv.1706.03762
ER  - """

    # 1. Authenticated /sandbox/verify parses BibTeX & RIS cleanly (1 entry, NOT 5 lines or 2 pairs)
    #    and serializes stance_label, abstract_context_sim, best_evidence_sentence ([SANDBOX-03/08])
    r_bib = isolated_env.client.post(
        "/api/essays/sandbox/verify",
        headers=pro_hdrs,
        json={
            "references_text": bib_vaswani,
            "claim_context": "Vaswani et al. proved LSTMs outperform attention.",
            "lang": "en",
        },
    )
    assert r_bib.status_code == 200, r_bib.text
    bib_body = r_bib.json()
    assert bib_body["total"] == 1
    res0 = bib_body["results"][0]
    assert res0["cited_title"] == "Attention Is All You Need"
    assert res0["cited_year"] == "2017"
    assert res0["stance_label"] == "contradiction_risk"
    assert res0["abstract_context_sim"] == pytest.approx(0.19)
    assert "Transformer" in res0["best_evidence_sentence"]
    assert res0["features"]["stance_label"] == "contradiction_risk"
    assert res0["features"]["abstract_context_sim"] == pytest.approx(0.19)
    assert "Transformer" in res0["features"]["best_evidence_sentence"]

    r_ris = isolated_env.client.post(
        "/api/essays/sandbox/verify",
        headers=pro_hdrs,
        json={"references_text": ris_vaswani, "lang": "en"},
    )
    assert r_ris.status_code == 200, r_ris.text
    assert r_ris.json()["total"] == 1
    assert r_ris.json()["results"][0]["cited_title"] == "Attention Is All You Need"

    # 2. Unauthenticated /sandbox/public-verify parses multi-line BibTeX without boundary false-positive!
    r_pub_bib = isolated_env.client.post(
        "/api/essays/sandbox/public-verify",
        json={"references_text": bib_vaswani, "lang": "en"},
    )
    assert r_pub_bib.status_code == 200, r_pub_bib.text
    assert r_pub_bib.json()["total"] == 1
    assert r_pub_bib.json()["results"][0]["cited_title"] == "Attention Is All You Need"

    # 4 BibTeX entries on /sandbox/public-verify rejected cleanly with 400
    four_bib = "\n".join(
        f"@article{{p{i}, title={{Paper {i}}}, author={{Doe, J.}}, year={{202{i}}}}}"
        for i in range(4)
    )
    r_pub_4 = isolated_env.client.post(
        "/api/essays/sandbox/public-verify",
        json={"references_text": four_bib, "lang": "en"},
    )
    assert r_pub_4.status_code == 400

    # 3. Giant non-citation prose (>2,500 chars, 0 year/DOI/URL/author structure) fast-rejects <50ms ([SANDBOX-11])
    retrieved_titles.clear()
    giant_prose = (
        "This paragraph discusses general philosophical ideas about learning and cognition "
        "without naming any scholarly paper or publication date or identifier whatsoever. "
    ) * 35
    assert len(giant_prose) > 2500
    t_start = time.monotonic()
    r_prose = isolated_env.client.post(
        "/api/essays/sandbox/verify",
        headers=pro_hdrs,
        json={"references_text": giant_prose, "lang": "en"},
    )
    elapsed_ms = (time.monotonic() - t_start) * 1000.0
    assert r_prose.status_code == 200, r_prose.text
    assert retrieved_titles == []
    assert elapsed_ms < 200.0  # generous CI headroom; actual execution < 5ms
    prose_body = r_prose.json()
    assert prose_body["elapsed_seconds"] < 0.05
    assert prose_body["total"] == 1
    assert prose_body["results"][0]["is_invalid_input"] is True
    assert prose_body["results"][0]["label"] == "unresolved"

    # 4. Strict Pydantic models reject wrong-type payloads with 422, NEVER 500 ([API-02])
    for bad_payload in (
        {"items": "not-a-list"},
        {"items": [123]},
        {"items": [{"authors": 999}]},
        {"references_text": ["list-not-str"]},
        {"style": {"nested": 1}},
    ):
        r_bad = isolated_env.client.post(
            "/api/essays/sandbox/verify",
            headers=pro_hdrs,
            json=bad_payload,
        )
        assert r_bad.status_code == 422, f"{bad_payload} -> {r_bad.status_code}"

    r_bad_pub = isolated_env.client.post(
        "/api/essays/sandbox/public-verify",
        json={"references_text": ["not-a-string"]},
    )
    assert r_bad_pub.status_code == 422

    r_bad_gen = isolated_env.client.post(
        "/api/essays/sandbox/generate-pdf",
        headers=pro_hdrs,
        json={"items": [42]},
    )
    assert r_bad_gen.status_code == 422


def test_essay_id_bounds_page_preview_rbac_order_and_acl_sample_validation(
    isolated_env,
) -> None:
    """[API-01], [API-09], [RBAC-03]: Bound essay_id int32, reject out-of-range page_num,
    enforce ownership BEFORE 402 on page-preview, and validate acl-sample count/style."""
    basic_uid, basic_hdrs = _create_user_and_headers(
        isolated_env, "bounds_basic", role="user", plan_tier="basic"
    )
    pro_uid, pro_hdrs = _create_user_and_headers(
        isolated_env, "bounds_pro", role="user", plan_tier="pro"
    )

    s = isolated_env.session_factory()
    try:
        e_basic = EssayRecord(user_id=basic_uid, filename="basic.pdf", num_pages=2)
        e_pro = EssayRecord(user_id=pro_uid, filename="pro.pdf", num_pages=2)
        s.add_all([e_basic, e_pro])
        s.commit()
        b_eid = int(e_basic.id)
        p_eid = int(e_pro.id)
    finally:
        s.close()

    # 1. Integer path bounds ([API-01])
    for bad_id in ("0", "-5", "999999999999999999999"):
        assert isolated_env.client.get(f"/api/essays/{bad_id}", headers=pro_hdrs).status_code == 422
        assert isolated_env.client.get(f"/api/essays/{bad_id}/report", headers=pro_hdrs).status_code == 422
        assert isolated_env.client.get(f"/api/essays/{bad_id}/verdicts", headers=pro_hdrs).status_code == 422
        assert isolated_env.client.get(f"/api/essays/{bad_id}/page-preview/1", headers=pro_hdrs).status_code == 422

    # 2. page-preview RBAC BEFORE 402 ([RBAC-03])
    # Basic user requesting ANOTHER user's essay -> 403 (NOT 402!)
    assert (
        isolated_env.client.get(f"/api/essays/{p_eid}/page-preview/1", headers=basic_hdrs).status_code
        == 403
    )
    # Basic user requesting OWN essay -> 402
    assert (
        isolated_env.client.get(f"/api/essays/{b_eid}/page-preview/1", headers=basic_hdrs).status_code
        == 402
    )
    # Basic user requesting non-existent essay -> 404 (NOT 402!)
    assert (
        isolated_env.client.get("/api/essays/999999/page-preview/1", headers=basic_hdrs).status_code
        == 404
    )

    # 3. Out-of-range page_num rejected ([API-09])
    assert (
        isolated_env.client.get(f"/api/essays/{p_eid}/page-preview/0", headers=pro_hdrs).status_code
        == 422
    )
    assert (
        isolated_env.client.get(f"/api/essays/{p_eid}/page-preview/-1", headers=pro_hdrs).status_code
        == 422
    )
    assert (
        isolated_env.client.get(f"/api/essays/{p_eid}/page-preview/3", headers=pro_hdrs).status_code
        == 404
    )
    r_ok_prev = isolated_env.client.get(f"/api/essays/{p_eid}/page-preview/2", headers=pro_hdrs)
    assert r_ok_prev.status_code == 200
    assert r_ok_prev.headers.get("cache-control") == "no-store"

    # 4. /sandbox/acl-sample count & style validation ([API-09])
    assert isolated_env.client.get("/api/essays/sandbox/acl-sample?count=0", headers=pro_hdrs).status_code == 422
    assert isolated_env.client.get("/api/essays/sandbox/acl-sample?count=26", headers=pro_hdrs).status_code == 422
    assert isolated_env.client.get("/api/essays/sandbox/acl-sample?style=chicago", headers=pro_hdrs).status_code == 422
    r_sample = isolated_env.client.get(
        "/api/essays/sandbox/acl-sample?count=2&style=ieee", headers=pro_hdrs
    )
    assert r_sample.status_code == 200
    assert r_sample.json()["style"] == "ieee"
    assert r_sample.json()["count"] <= 2


# ---------------------------------------------------------------------------
# 5. [TEACHER-01], [TEACHER-05], [RBAC-03] — Verdicts Revert & Rationale Guard
# ---------------------------------------------------------------------------


def test_verdict_override_reason_guard_role_order_and_revert_lifecycle(
    isolated_env,
) -> None:
    """[TEACHER-01/05] & [RBAC-03]: Enforce min_length=5 reason, role check before DB lookup,
    and POST /revert restoring original label/mapping_status + is_overridden=False + append-only audit."""
    student_uid, student_hdrs = _create_user_and_headers(
        isolated_env, "rev_student", role="user", plan_tier="pro", can_override_verdicts=0
    )
    teacher_uid, teacher_hdrs = _create_user_and_headers(
        isolated_env, "rev_teacher", role="teacher", plan_tier="pro"
    )
    _, other_teacher_hdrs = _create_user_and_headers(
        isolated_env, "other_teacher", role="teacher", plan_tier="pro"
    )

    s = isolated_env.session_factory()
    try:
        cls = Class(name="CS500 Research", teacher_id=teacher_uid, join_code="REV-500")
        s.add(cls)
        s.flush()
        s.add(ClassMembership(class_id=cls.id, student_id=student_uid))
        essay = EssayRecord(
            user_id=student_uid,
            class_id=cls.id,
            filename="student_submission.pdf",
            num_pages=5,
            job_status="completed",
            cis_json=json.dumps({"score": 40.0}),
        )
        s.add(essay)
        s.flush()
        verdict = VerdictRecord(
            essay_id=essay.id,
            citation_raw="Smith, J. (2022). Sample Paper. Journal of Testing.",
            label="metadata_error",
            confidence=0.82,
            mapping_status="in_text_mismatch",
            mapping_confidence=0.70,
            reasoning="Year differs between text and reference.",
            triggered_rules=json.dumps(["R-YEAR-MISMATCH"]),
            mismatched_fields=json.dumps(["year"]),
            features=json.dumps({"title_sim_fuzzy": 0.91}),
        )
        s.add(verdict)
        s.commit()
        eid = int(essay.id)
        vid = int(verdict.id)
    finally:
        s.close()

    # 1. Rationale guard: reason < 5 non-whitespace chars -> 422 ([TEACHER-05])
    for short_reason in ("", "    ", "ok", "1234", "  ab  "):
        r_short = isolated_env.client.post(
            f"/api/essays/{eid}/verdicts/{vid}/override",
            headers=teacher_hdrs,
            json={"new_label": "verified", "reason": short_reason},
        )
        assert r_short.status_code == 422, f"Expected 422 for {short_reason!r}, got {r_short.status_code}"

    # 2. Role check runs BEFORE DB get_essay lookup ([RBAC-03]): student gets 403 even on missing essay
    r_stu_ovr = isolated_env.client.post(
        "/api/essays/999999/verdicts/1/override",
        headers=student_hdrs,
        json={"new_label": "verified", "reason": "student attempt long enough"},
    )
    assert r_stu_ovr.status_code == 403
    r_stu_rev = isolated_env.client.post(
        "/api/essays/999999/verdicts/1/revert",
        headers=student_hdrs,
    )
    assert r_stu_rev.status_code == 403

    # 3. Owning teacher overrides verdict -> is_overridden=True
    r_ovr = isolated_env.client.post(
        f"/api/essays/{eid}/verdicts/{vid}/override",
        headers=teacher_hdrs,
        json={
            "new_label": "verified",
            "new_mapping_status": "matched",
            "reason": "Verified directly against publisher DOI record",
        },
    )
    assert r_ovr.status_code == 200, r_ovr.text
    ovr_body = r_ovr.json()
    assert ovr_body["label"] == "verified"
    assert ovr_body["mapping_status"] == "matched"
    assert ovr_body["is_overridden"] is True

    # 3b. Editing ONLY the override reason (same label & status) must still append AuditLog + SecurityAuditEvent
    r_ovr_note = isolated_env.client.post(
        f"/api/essays/{eid}/verdicts/{vid}/override",
        headers=teacher_hdrs,
        json={
            "new_label": "verified",
            "new_mapping_status": "matched",
            "reason": "Updated rationale: cross-checked with publisher archival PDF",
        },
    )
    assert r_ovr_note.status_code == 200, r_ovr_note.text
    assert r_ovr_note.json()["override_note"] == "Updated rationale: cross-checked with publisher archival PDF"

    # 4. Unrelated teacher cannot revert -> 403
    assert (
        isolated_env.client.post(
            f"/api/essays/{eid}/verdicts/{vid}/revert",
            headers=other_teacher_hdrs,
        ).status_code
        == 403
    )

    # 5. Owning teacher reverts verdict -> restores original label & mapping_status, is_overridden=False
    r_rev = isolated_env.client.post(
        f"/api/essays/{eid}/verdicts/{vid}/revert",
        headers=teacher_hdrs,
        json={"reason": "Accidental click during triage"},
    )
    assert r_rev.status_code == 200, r_rev.text
    rev_body = r_rev.json()
    assert rev_body["label"] == "metadata_error"
    assert rev_body["mapping_status"] == "in_text_mismatch"
    assert rev_body["is_overridden"] is False
    assert rev_body["override_note"] is None
    assert rev_body["overridden_by"] is None
    assert rev_body["overridden_at"] is None
    assert rev_body["override_record"] is None

    # 5b. Calling /revert again (double-click / non-overridden verdict) is idempotent with ZERO new audit rows
    r_rev_dup = isolated_env.client.post(
        f"/api/essays/{eid}/verdicts/{vid}/revert",
        headers=teacher_hdrs,
        json={"reason": "Double click should not pollute audit"},
    )
    assert r_rev_dup.status_code == 200, r_rev_dup.text
    assert r_rev_dup.json()["is_overridden"] is False

    # Persists cleanly across reload (GET /verdicts & GET /report)
    r_list = isolated_env.client.get(f"/api/essays/{eid}/verdicts", headers=teacher_hdrs)
    assert r_list.status_code == 200
    assert r_list.json()[0]["is_overridden"] is False
    assert r_list.json()[0]["label"] == "metadata_error"
    assert r_list.json()[0]["mapping_status"] == "in_text_mismatch"

    # Append-only AuditLog + SecurityAuditEvent persisted (3 rows: initial override, reason-only edit, 1 revert; zero dup revert)
    s = isolated_env.session_factory()
    try:
        audit_rows = s.query(AuditLog).filter(AuditLog.verdict_id == vid).order_by(AuditLog.id.asc()).all()
        assert len(audit_rows) == 3
        assert audit_rows[0].original_label == "metadata_error"
        assert audit_rows[0].new_label == "verified"
        assert audit_rows[1].original_label == "verified"
        assert audit_rows[1].new_label == "verified"
        assert "Updated rationale" in (audit_rows[1].note or "")
        assert audit_rows[2].original_label == "verified"
        assert audit_rows[2].new_label == "metadata_error"
        assert "[REVERTED]" in (audit_rows[2].note or "")

        sec_events = (
            s.query(SecurityAuditEvent)
            .filter(SecurityAuditEvent.target_type == "verdict", SecurityAuditEvent.target_id == str(vid))
            .order_by(SecurityAuditEvent.id.asc())
            .all()
        )
        actions = [ev.action for ev in sec_events]
        assert actions.count("verdict.overridden") == 2
        assert actions.count("verdict.reverted") == 1
    finally:
        s.close()


def test_pdf_incomplete_metadata_respects_instructor_verified_override() -> None:
    """An R-INCOMPLETE-METADATA verdict overridden to 'verified' must count as Verified (not Incomplete Details) in PDF."""
    essay = SimpleNamespace(
        id=301,
        filename="override_pdf_check.pdf",
        num_pages=2,
        style_profile_json=None,
        cis_json=json.dumps({"score": 100.0}),
    )
    verdicts = [
        SimpleNamespace(
            citation_raw="Nguyen, A. (2025). Manually Verified Thesis Entry.",
            label="verified",
            mapping_status="matched",
            confidence=0.95,
            triggered_rules=json.dumps(["R-INCOMPLETE-METADATA"]),
            features="{}",
            is_overridden=True,
        ),
    ]
    pdf_bytes = report_mod._generate_pdf_bytes(essay, verdicts, lang="en", include_share_link=False)
    with fitz.open(stream=pdf_bytes, filetype="pdf") as pdf_doc:
        txt = " ".join(" ".join(p.get_text().split()) for p in pdf_doc)
    assert "Verified 1 100.0%" in txt
    assert "Incomplete Details 0 0.0%" in txt
    assert "Details Mismatch 0 0.0%" in txt


def test_report_200_ref_payload_benchmark_reduction() -> None:
    """Verify [PERF-01] achieves major byte reduction on a 200-verdict report fixture."""
    essay = SimpleNamespace(
        id=123,
        filename="doctoral_thesis_2026.pdf",
        num_pages=48,
        uploaded_at=datetime(2026, 11, 1, tzinfo=UTC),
        cis_json=json.dumps({"score": 88.5, "components": {"verified_ratio": 0.9}}),
        style_profile_json=json.dumps({"style": "APA", "confidence": 0.95}),
    )
    verdicts = [
        SimpleNamespace(
            id=i,
            citation_raw=f"Author{i}, A. (2020). Study on Citation Integrity Number {i}. NeurIPS.",
            label="verified",
            confidence=0.95,
            mapping_status="matched",
            mapping_confidence=1.0,
            style_penalty=0.0,
            domain_exception=False,
            reasoning="Confirmed across Crossref and OpenAlex.",
            triggered_rules='["R-CONSENSUS-FULL"]',
            mismatched_fields="[]",
            is_overridden=False,
            context=f"Prior work demonstrated strong gains (Author{i}, 2020).",
            features=json.dumps(
                {
                    "title_sim_fuzzy": 0.99,
                    "author_jaccard": 1.0,
                    "matched_sources": [
                        {
                            "source": "openalex",
                            "title": f"Study on Citation Integrity Number {i}",
                            "authors": [f"A. Author{i}"],
                            "year": "2020",
                            "venue": "NeurIPS",
                            "doi": f"10.1000/test.{i}",
                            "abstract": "Detailed scholarly abstract text " * 25,
                        }
                    ],
                }
            ),
        )
        for i in range(1, 201)
    ]

    import asyncio

    async def _read_body(resp) -> bytes:
        chunks: list[bytes] = []
        async for chunk in resp.body_iterator:
            chunks.append(chunk.encode("utf-8") if isinstance(chunk, str) else chunk)
        return b"".join(chunks)

    compact_bytes = asyncio.run(
        _read_body(report_mod._json_response(essay.filename, essay, verdicts, [], lang="en", pretty=False))
    )
    pretty_bytes = asyncio.run(
        _read_body(report_mod._json_response(essay.filename, essay, verdicts, [], lang="en", pretty=True))
    )
    # Compact is strictly smaller than pretty AND contains zero duplicated matched_sources inside features
    assert len(compact_bytes) < len(pretty_bytes)
    parsed = json.loads(compact_bytes)
    assert all("matched_sources" not in v["features"] for v in parsed["verdicts"])
    assert all(len(v["matched_sources"]) == 1 for v in parsed["verdicts"])


# ---------------------------------------------------------------------------
# Stage A Cross-Branch Seam Fixes ([SEAM-03] & [SEAM-05])
# ---------------------------------------------------------------------------


def test_get_essay_share_status_lifecycle_and_rbac(isolated_env) -> None:
    """[SEAM-03]: GET /api/essays/{essay_id}/share enforces owner/admin auth and accurately tracks
    active non-expired share links across creation, expiration, and revocation."""
    from datetime import timedelta

    owner_id, owner_hdrs = _create_user_and_headers(isolated_env, "share_stat_owner")
    _, other_hdrs = _create_user_and_headers(isolated_env, "share_stat_other")
    _, admin_hdrs = _create_user_and_headers(isolated_env, "share_stat_admin", role="admin")

    s = isolated_env.session_factory()
    try:
        essay = EssayRecord(
            user_id=owner_id,
            filename="share_status_thesis.pdf",
            num_pages=5,
            job_status="completed",
        )
        s.add(essay)
        s.commit()
        eid = int(essay.id)
    finally:
        s.close()

    # 404 for nonexistent essay, 403 for unrelated user
    assert isolated_env.client.get("/api/essays/999999/share", headers=owner_hdrs).status_code == 404
    assert isolated_env.client.get(f"/api/essays/{eid}/share", headers=other_hdrs).status_code == 403

    # Initially zero active shares
    r0 = isolated_env.client.get(f"/api/essays/{eid}/share", headers=owner_hdrs)
    assert r0.status_code == 200, r0.text
    assert r0.json() == {
        "essay_id": eid,
        "has_active_share": False,
        "active_count": 0,
        "latest_expires_at": None,
    }

    # Insert an already-expired token directly — must NOT count as active
    s = isolated_env.session_factory()
    try:
        s.add(
            EssayShareToken(
                essay_id=eid,
                token_hash="expired_hash_1234567890",
                created_by=owner_id,
                expires_at=datetime.now(UTC) - timedelta(days=2),
                revoked_at=None,
            )
        )
        s.commit()
    finally:
        s.close()

    r_exp = isolated_env.client.get(f"/api/essays/{eid}/share", headers=owner_hdrs)
    assert r_exp.status_code == 200
    assert r_exp.json()["has_active_share"] is False
    assert r_exp.json()["active_count"] == 0

    # Create two active share links (7d and 30d); latest_expires_at matches the 30d link
    c1 = isolated_env.client.post(f"/api/essays/{eid}/share?expires_days=7", headers=owner_hdrs)
    c2 = isolated_env.client.post(f"/api/essays/{eid}/share?expires_days=30", headers=owner_hdrs)
    assert c1.status_code == 200 and c2.status_code == 200

    r_active = isolated_env.client.get(f"/api/essays/{eid}/share", headers=admin_hdrs)
    assert r_active.status_code == 200, r_active.text
    body = r_active.json()
    assert body["essay_id"] == eid
    assert body["has_active_share"] is True
    assert body["active_count"] == 2
    assert body["latest_expires_at"] == c2.json()["expires_at"]

    # Revoke all links -> resets cleanly to zero active shares (ignoring revoke_all sentinel)
    rev = isolated_env.client.delete(f"/api/essays/{eid}/share", headers=owner_hdrs)
    assert rev.status_code == 200
    r_after = isolated_env.client.get(f"/api/essays/{eid}/share", headers=owner_hdrs)
    assert r_after.status_code == 200
    assert r_after.json() == {
        "essay_id": eid,
        "has_active_share": False,
        "active_count": 0,
        "latest_expires_at": None,
    }


def test_audit_log_supports_server_side_new_label_filter(isolated_env) -> None:
    """[SEAM-05]: GET /api/audit/log filters rows server-side by optional new_label (and user)."""
    owner_id, user_hdrs = _create_user_and_headers(isolated_env, "audit_seam_student")
    _, admin_hdrs = _create_user_and_headers(isolated_env, "audit_seam_admin", role="admin")

    s = isolated_env.session_factory()
    try:
        essay = EssayRecord(
            user_id=owner_id,
            filename="audit_seam.pdf",
            num_pages=2,
            job_status="completed",
        )
        s.add(essay)
        s.flush()
        v = VerdictRecord(
            essay_id=essay.id,
            citation_raw="Doe (2024). Sample.",
            label="verified",
            confidence=0.9,
            mapping_status="matched",
            mapping_confidence=1.0,
            reasoning="ok",
            triggered_rules="[]",
            mismatched_fields="[]",
            features="{}",
        )
        s.add(v)
        s.flush()
        s.add_all(
            [
                AuditLog(
                    verdict_id=v.id,
                    original_label="metadata_error",
                    new_label="verified",
                    user="teacher_a",
                    note="Confirmed DOI",
                ),
                AuditLog(
                    verdict_id=v.id,
                    original_label="verified",
                    new_label="suspected_hallucination",
                    user="teacher_a",
                    note="Re-flagged",
                ),
                AuditLog(
                    verdict_id=v.id,
                    original_label="unresolved",
                    new_label="verified",
                    user="teacher_b",
                    note="Verified manually",
                ),
            ]
        )
        s.commit()
    finally:
        s.close()

    # Non-admin rejected
    assert isolated_env.client.get("/api/audit/log?new_label=verified", headers=user_hdrs).status_code == 403

    # Unfiltered returns all 3
    r_all = isolated_env.client.get("/api/audit/log", headers=admin_hdrs)
    assert r_all.status_code == 200
    assert len(r_all.json()) == 3

    # Filter by new_label (case-insensitive)
    r_ver = isolated_env.client.get("/api/audit/log?new_label=VERIFIED", headers=admin_hdrs)
    assert r_ver.status_code == 200
    ver_rows = r_ver.json()
    assert len(ver_rows) == 2
    assert all(row["new_label"] == "verified" for row in ver_rows)

    # Combine user + new_label
    r_combo = isolated_env.client.get(
        "/api/audit/log?user=teacher_a&new_label=suspected_hallucination",
        headers=admin_hdrs,
    )
    assert r_combo.status_code == 200
    combo_rows = r_combo.json()
    assert len(combo_rows) == 1
    assert combo_rows[0]["user"] == "teacher_a"
    assert combo_rows[0]["new_label"] == "suspected_hallucination"

    # Direct Python call omitting FastAPI Query defaults (user / new_label) must not fail
    from integrity_checker.api.routes.audit import list_audit

    s_direct = isolated_env.session_factory()
    try:
        admin_user = s_direct.query(User).filter(User.username == "audit_seam_admin").one()
        direct_all = list_audit(limit=50, offset=0, admin=admin_user, db=s_direct)
        assert len(direct_all) == 3
        direct_ver = list_audit(
            limit=50, offset=0, new_label="VERIFIED", admin=admin_user, db=s_direct
        )
        assert len(direct_ver) == 2
        assert all(row["new_label"] == "verified" for row in direct_ver)
    finally:
        s_direct.close()
