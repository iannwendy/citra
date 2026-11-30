"""Seed and run the CITRA film v4 demo environment (fresh DB + real pipeline uploads).

Two subcommands, both run from the worktree root:

    # 1) Fresh demo DB (app's own init_db + migrations), demo users, class, PDFs.
    DATABASE_URL=sqlite:////Users/iannwendy/Desktop/DATN/citra-film-demo/film_demo.db \
      .venv/bin/python marketing/citra-promo/capture/demo/seed_demo.py init --force

    # 2) With the API running against the same DB, upload the three theses
    #    through the real API as each student (submitted to the class), wait
    #    for the real pipeline to finish, and write demo_ids.json.
    .venv/bin/python marketing/citra-promo/capture/demo/seed_demo.py upload \
      --api http://127.0.0.1:8000

No business rows are written with raw SQL: users, class and memberships go
through ``integrity_checker.db.repository.Repository``; essays are created only
by the real ``POST /api/essays`` endpoint.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

DEMO_DIR = Path(os.getenv("CITRA_FILM_DEMO_DIR", "/Users/iannwendy/Desktop/DATN/citra-film-demo"))
DB_PATH = DEMO_DIR / "film_demo.db"
DB_URL = f"sqlite:///{DB_PATH}"
IDS_PATH = DEMO_DIR / "demo_ids.json"
SEED_PATH = DEMO_DIR / "seed_state.json"

HERE = Path(__file__).resolve().parent
WORKTREE = HERE.parents[3]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(WORKTREE / "src"))  # use this checkout's code, not the editable install

INSTITUTION = "Ton Duc Thang University"
PASSWORD_STUDENT = "MinhAnh#Thesis2026"
PASSWORD_CLASSMATE = "Classmate#Thesis2026"
PASSWORD_TEACHER = "LeHoangNam#TDTU2026"
CLASS_NAME = "Đồ án Tốt nghiệp CNTT 2026"
CLASS_DESC = "Graduation thesis cohort 2026 — Faculty of Information Technology, Ton Duc Thang University"

# Plan tier: "pro" is the only non-dev tier that (a) accepts a 47-reference,
# 14-page thesis (basic caps at 30 citations / 15 pages and has no deep inspector)
# and (b) renders as "PRO · n / 50 checks" in the sidebar — no ULTRA/Unlimited badge.
PLAN_TIER = "pro"

STUDENTS = [
    {"key": "student", "username": "minhanh.nguyen", "email": "minhanh.nguyen@student.tdtu.edu.vn",
     "full_name": "Nguyễn Minh Anh", "password": PASSWORD_STUDENT, "pdf": "thesis_2026_nguyen_minh_anh.pdf"},
    {"key": "classmate_linh", "username": "linh.tran", "email": "linh.tran@student.tdtu.edu.vn",
     "full_name": "Trần Linh", "password": PASSWORD_CLASSMATE, "pdf": "thesis_2026_tran_linh.pdf"},
    {"key": "classmate_huy", "username": "huy.pham", "email": "huy.pham@student.tdtu.edu.vn",
     "full_name": "Phạm Huy", "password": PASSWORD_CLASSMATE, "pdf": "thesis_2026_pham_huy.pdf"},
]
TEACHER = {"key": "teacher", "username": "nam.lehoang", "email": "nam.lehoang@tdtu.edu.vn",
           "full_name": "TS. Lê Hoàng Nam", "password": PASSWORD_TEACHER}


def _ensure_demo_db_env() -> None:
    url = os.environ.get("DATABASE_URL", "")
    if url and url != DB_URL:
        raise SystemExit(f"Refusing: DATABASE_URL={url!r} is not the demo DB {DB_URL!r}")
    os.environ["DATABASE_URL"] = DB_URL
    if "essay-integrity-checker/data/app.db" in DB_URL:  # paranoia: never the owner's DB
        raise SystemExit("Refusing to touch the main app.db")


def cmd_init(force: bool) -> None:
    _ensure_demo_db_env()
    DEMO_DIR.mkdir(parents=True, exist_ok=True)
    (DEMO_DIR / "uploads").mkdir(exist_ok=True)
    if DB_PATH.exists():
        if not force:
            raise SystemExit(f"{DB_PATH} exists — pass --force to recreate it")
        for suffix in ("", "-wal", "-shm"):
            Path(f"{DB_PATH}{suffix}").unlink(missing_ok=True)
        IDS_PATH.unlink(missing_ok=True)
    # A fresh DB restarts essay ids at 1, so stale persisted uploads (<id>.pdf)
    # would be served for the wrong essay — always clear them.
    for f in (DEMO_DIR / "uploads").glob("*"):
        if f.is_file():
            f.unlink()

    from build_demo_thesis import build_all

    from integrity_checker.api.routes.auth import _hash_password
    from integrity_checker.db.repository import Repository
    from integrity_checker.db.session import get_engine, get_session, init_db

    init_db()
    engine_url = str(get_engine().url)
    assert engine_url.endswith(str(DB_PATH)), engine_url

    consented = datetime.now(UTC)
    session = get_session()
    try:
        repo = Repository(session)
        teacher = repo.create_user(
            username=TEACHER["username"], password_hash=_hash_password(TEACHER["password"]),
            role="teacher", email=TEACHER["email"], full_name=TEACHER["full_name"],
            institution=INSTITUTION, plan_tier=PLAN_TIER,
            privacy_consented_at=consented, privacy_policy_version="1.0",
        )
        cls = repo.create_class(name=CLASS_NAME, teacher_id=teacher.id, description=CLASS_DESC)
        ids: dict[str, int] = {"teacher_id": teacher.id, "class_id": cls.id}
        for s in STUDENTS:
            u = repo.create_user(
                username=s["username"], password_hash=_hash_password(s["password"]),
                role="user", email=s["email"], full_name=s["full_name"],
                institution=INSTITUTION, plan_tier=PLAN_TIER,
                privacy_consented_at=consented, privacy_policy_version="1.0",
            )
            repo.add_student_to_class(cls.id, u.id)
            ids[f"{s['key']}_id"] = u.id
        repo.commit()
    finally:
        session.close()

    pdfs = build_all(DEMO_DIR)
    SEED_PATH.write_text(json.dumps(ids, indent=2), encoding="utf-8")
    print(f"Seeded {DB_PATH}: {ids}")
    for who, p in pdfs.items():
        print(f"  PDF {who}: {p}")


def _login(client, ident: str, password: str) -> str:  # noqa: ANN001
    r = client.post("/api/auth/login", json={"username": ident, "password": password})
    r.raise_for_status()
    return r.json()["token"]


def _wait_done(client, token: str, essay_id: int, timeout_s: int) -> dict:  # noqa: ANN001
    t0 = time.time()
    last = None
    while time.time() - t0 < timeout_s:
        r = client.get(f"/api/essays/{essay_id}/status", headers={"Authorization": f"Bearer {token}"})
        r.raise_for_status()
        st = r.json()
        status = st.get("status") or st.get("job_status")
        if status != last:
            print(f"    essay {essay_id}: {status} {st.get('stage') or st.get('current_stage') or ''}", flush=True)
            last = status
        if status in ("completed", "failed"):
            return st
        time.sleep(3)
    raise TimeoutError(f"essay {essay_id} did not finish within {timeout_s}s")


def cmd_upload(api: str, timeout_s: int) -> None:
    import httpx

    seed = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    class_id = seed["class_id"]
    essay_ids: dict[str, int] = {}
    with httpx.Client(base_url=api, timeout=120) as client:
        # Classmates first so the main thesis is the newest submission in the class.
        for s in [STUDENTS[1], STUDENTS[2], STUDENTS[0]]:
            token = _login(client, s["email"], s["password"])
            pdf = DEMO_DIR / s["pdf"]
            print(f"Uploading {pdf.name} as {s['email']} to class {class_id}", flush=True)
            with pdf.open("rb") as fh:
                r = client.post(
                    "/api/essays",
                    headers={"Authorization": f"Bearer {token}"},
                    files={"file": (pdf.name, fh, "application/pdf")},
                    data={"class_id": str(class_id)},
                )
            r.raise_for_status()
            essay_id = r.json()["essay_id"]
            essay_ids[s["key"]] = essay_id
            st = _wait_done(client, token, essay_id, timeout_s)
            if (st.get("status") or st.get("job_status")) != "completed":
                raise SystemExit(f"Pipeline failed for {pdf.name}: {st}")

    demo_ids = {
        "student_email": STUDENTS[0]["email"],
        "student_password": STUDENTS[0]["password"],
        "teacher_email": TEACHER["email"],
        "teacher_password": TEACHER["password"],
        "essay_id": essay_ids["student"],
        "class_id": class_id,
        "fabricated_ref_index": 23,
        "drift_ref_index": 7,
        "classmate_essay_ids": [essay_ids["classmate_linh"], essay_ids["classmate_huy"]],
        "classmate_password": PASSWORD_CLASSMATE,
        "classmate_emails": [STUDENTS[1]["email"], STUDENTS[2]["email"]],
    }
    IDS_PATH.write_text(json.dumps(demo_ids, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {IDS_PATH}: essay_id={demo_ids['essay_id']} class_id={class_id}")


def main() -> None:
    ap = argparse.ArgumentParser(description="CITRA film v4 demo environment")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_init = sub.add_parser("init", help="create fresh demo DB, users, class and PDFs")
    p_init.add_argument("--force", action="store_true", help="recreate an existing demo DB")
    p_up = sub.add_parser("upload", help="upload the 3 PDFs through the running API")
    p_up.add_argument("--api", default="http://127.0.0.1:8000")
    p_up.add_argument("--timeout", type=int, default=1800, help="per-essay pipeline timeout (s)")
    args = ap.parse_args()
    if args.cmd == "init":
        cmd_init(args.force)
    else:
        cmd_upload(args.api, args.timeout)


if __name__ == "__main__":
    main()
