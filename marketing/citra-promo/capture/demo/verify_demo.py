"""Verify the CITRA film v4 demo run tells the intended story — from the real API.

Reads ``demo_ids.json`` from the demo dir and exits non-zero unless:
  * the main thesis has 47 reference verdicts;
  * reference [23] (Smith & Nguyen 2024, DOI 10.9999/...) is ``suspected_hallucination``;
  * the drift reference (Devlin et al.) has a metadata issue (``metadata_error``
    or a year/venue/DOI-metadata mismatch);
  * at least 40 of the remaining 45 references are ``verified``;
  * the teacher can see the class, every class submission completed, and each
    classmate submission also has the Smith & Nguyen reference flagged as
    ``suspected_hallucination``.

Usage (API running against the demo DB):
    .venv/bin/python marketing/citra-promo/capture/demo/verify_demo.py --api http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

DEMO_DIR = Path(os.getenv("CITRA_FILM_DEMO_DIR", "/Users/iannwendy/Desktop/DATN/citra-film-demo"))
HALLUCINATION = "suspected_hallucination"
DRIFT_RULE_HINTS = ("YEAR", "VENUE", "DOI-METADATA", "DOI-CONFLICT", "CHIMERIC", "TITLE-MISMATCH")


def _is_fabricated_ref(v: dict) -> bool:
    raw = v.get("citation_raw") or ""
    return "Smith" in raw and "10.9999/" in raw


def _login(c: httpx.Client, ident: str, pw: str) -> dict[str, str]:
    r = c.post("/api/auth/login", json={"username": ident, "password": pw})
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _row(v: dict) -> str:
    rules = ",".join(v.get("triggered_rules") or [])[:34]
    mism = ",".join(v.get("mismatched_fields") or [])[:18]
    raw = (v.get("citation_raw") or "").replace("\n", " ")[:58]
    return f"{str(v.get('numeric_index')):>4} | {v['label']:<23} | {rules:<34} | {mism:<18} | {raw}"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--api", default="http://127.0.0.1:8000")
    args = ap.parse_args()
    ids = json.loads((DEMO_DIR / "demo_ids.json").read_text(encoding="utf-8"))
    failures: list[str] = []

    with httpx.Client(base_url=args.api, timeout=60) as c:
        student = _login(c, ids["student_email"], ids["student_password"])
        verdicts = c.get(f"/api/essays/{ids['essay_id']}/verdicts", headers=student).json()
        verdicts.sort(key=lambda v: (v.get("numeric_index") is None, v.get("numeric_index") or 0))

        print(f"Essay {ids['essay_id']} — {len(verdicts)} reference verdicts")
        print(f"{'ref':>4} | {'label':<23} | {'triggered_rules':<34} | {'mismatched':<18} | citation")
        print("-" * 150)
        for v in verdicts:
            print(_row(v))
        print("-" * 150)

        by_idx = {v.get("numeric_index"): v for v in verdicts}
        fab_i, drift_i = ids["fabricated_ref_index"], ids["drift_ref_index"]
        if len(verdicts) != 47:
            failures.append(f"expected 47 verdicts, got {len(verdicts)}")

        fab = by_idx.get(fab_i)
        if not fab or not _is_fabricated_ref(fab) or fab["label"] != HALLUCINATION:
            failures.append(f"ref [{fab_i}] not flagged {HALLUCINATION}: {fab and fab['label']}")

        drift = by_idx.get(drift_i)
        drift_ok = bool(drift) and "Devlin" in (drift.get("citation_raw") or "") and (
            drift["label"] == "metadata_error"
            or {"year", "venue"} & set(drift.get("mismatched_fields") or [])
            or any(h in r for r in drift.get("triggered_rules") or [] for h in DRIFT_RULE_HINTS)
        )
        if not drift_ok:
            failures.append(f"drift ref [{drift_i}] has no metadata issue: {drift and _row(drift)}")

        rest = [v for i, v in by_idx.items() if i not in (fab_i, drift_i)]
        n_verified = sum(v["label"] == "verified" for v in rest)
        print(f"Remaining refs verified: {n_verified}/{len(rest)}")
        if n_verified < 40:
            failures.append(f"only {n_verified} of remaining refs verified (< 40)")

        teacher = _login(c, ids["teacher_email"], ids["teacher_password"])
        r = c.get(f"/api/teacher/classes/{ids['class_id']}/essays", headers=teacher)
        r.raise_for_status()
        class_essays = r.json()
        print(f"\nTeacher view of class {ids['class_id']}: {len(class_essays)} submissions")
        for e in class_essays:
            print(f"  essay {e['id']:>3}  {e['username']:<16} {e['filename']:<36} {e['job_status']:<10} CIS={e.get('cis_score')}")
            if e["job_status"] != "completed":
                failures.append(f"class essay {e['id']} job_status={e['job_status']}")
        listed = {e["id"] for e in class_essays}
        for eid in [ids["essay_id"], *ids.get("classmate_essay_ids", [])]:
            if eid not in listed:
                failures.append(f"essay {eid} not visible in teacher class view")

        for eid in ids.get("classmate_essay_ids", []):
            cv = c.get(f"/api/essays/{eid}/verdicts", headers=teacher).json()
            fabs = [v for v in cv if _is_fabricated_ref(v)]
            flagged = [v for v in fabs if v["label"] == HALLUCINATION]
            n_ver = sum(v["label"] == "verified" for v in cv)
            fab_desc = ", ".join(f"[{v.get('numeric_index')}] {v['label']}" for v in fabs) or "missing"
            print(f"  classmate essay {eid}: {len(cv)} refs, {n_ver} verified, Smith & Nguyen -> {fab_desc}")
            if not flagged:
                failures.append(f"classmate essay {eid}: fabricated ref not flagged")

    if failures:
        print("\nFAIL")
        for f in failures:
            print(f"  - {f}")
        return 1
    print("\nPASS — demo data tells the intended story")
    return 0


if __name__ == "__main__":
    sys.exit(main())
