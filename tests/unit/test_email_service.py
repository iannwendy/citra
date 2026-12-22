"""Unit tests for CITRA EmailService and HTML email templates."""

from __future__ import annotations

import ssl
from unittest.mock import MagicMock, patch

import pytest

from integrity_checker.api.services.email_service import (
    EmailService,
    _mask_email_for_log,
    get_email_service,
)
from integrity_checker.config import EmailConfig


def test_email_config_normalizes_google_app_password():
    cfg = EmailConfig(smtp_password="  zyem odit zzdm lshd  ")
    assert cfg.normalized_password == "zyemoditzzdmlshd"
    assert cfg.from_name == "CITRA"


def test_activation_email_vi_and_en_templates():
    svc = get_email_service()
    svc.clear_outbox()

    msg_vi = svc.send_activation_email(
        to_email="student@example.com",
        username="minh_nguyen",
        full_name="Nguyễn Bảo Minh",
        raw_token="tok_act_12345",
        institution="Ton Duc Thang University",
        lang="vi",
    )
    assert msg_vi.template_type == "activation"
    assert msg_vi.token == "tok_act_12345"
    assert msg_vi.action_url == "http://localhost:5173/activate-account?token=tok_act_12345"
    assert "CITRA" in msg_vi.subject
    assert msg_vi.subject == "Kích hoạt tài khoản CITRA"
    assert "Kích hoạt tài khoản" in msg_vi.html_body
    assert "Nguyễn Bảo Minh" in msg_vi.html_body
    assert "Ton Duc Thang University" in msg_vi.html_body
    assert "hiệu lực 24 giờ" in msg_vi.html_body
    assert "http://localhost:5173/activate-account?token=tok_act_12345" in msg_vi.text_body
    assert "Ton Duc Thang University" in msg_vi.text_body
    assert msg_vi.delivered_via_smtp is False  # Test runtime captures in outbox

    msg_en = svc.send_activation_email(
        to_email="student@example.com",
        username="minh_nguyen",
        full_name="Bao Minh",
        raw_token="tok_act_67890",
        lang="en",
    )
    assert msg_en.subject == "Activate your CITRA account"
    assert "Activate account" in msg_en.html_body
    assert "Valid for 24 hours, single-use only." in msg_en.html_body
    assert "Institution" not in msg_en.html_body
    assert "http://localhost:5173/activate-account?token=tok_act_67890" in msg_en.text_body
    assert len(svc.outbox) == 2


def test_password_reset_and_changed_emails():
    svc = EmailService()
    reset_vi = svc.send_password_reset_email(
        to_email="user@example.com",
        username="scholar_01",
        full_name="Dr. Tran",
        raw_token="reset_tok_abc",
        lang="vi",
    )
    assert reset_vi.template_type == "password_reset"
    assert reset_vi.subject == "Đặt lại mật khẩu CITRA"
    assert reset_vi.action_url == "http://localhost:5173/reset-password?token=reset_tok_abc"
    assert "Đặt lại mật khẩu" in reset_vi.html_body
    assert "hết hạn sau 30 phút" in reset_vi.html_body
    assert reset_vi.action_url in reset_vi.text_body

    reset_en = svc.send_password_reset_email(
        to_email="user@example.com",
        username="scholar_01",
        full_name="Dr. Tran",
        raw_token="reset_tok_en",
        lang="en",
    )
    assert reset_en.subject == "Reset your CITRA password"
    assert "Reset password" in reset_en.html_body
    assert "expires in 30 minutes" in reset_en.html_body

    changed_vi = svc.send_password_changed_email(
        to_email="user@example.com",
        username="scholar_01",
        full_name="Dr. Tran",
        lang="vi",
    )
    assert changed_vi.template_type == "password_changed"
    assert changed_vi.action_url == "http://localhost:5173/login"
    assert "Mật khẩu đã được cập nhật" in changed_vi.html_body
    assert "http://localhost:5173/forgot-password" in changed_vi.html_body
    assert "mailto:privacy@citra.io.vn" in changed_vi.html_body
    assert "sao chép liên kết sau" not in changed_vi.html_body
    assert "http://localhost:5173/forgot-password" in changed_vi.text_body

    changed_en = svc.send_password_changed_email(
        to_email="user@example.com",
        username="scholar_01",
        full_name="Dr. Tran",
        lang="en",
    )
    assert changed_en.template_type == "password_changed"
    assert "Your password has been updated" in changed_en.html_body
    assert "http://localhost:5173/forgot-password" in changed_en.html_body
    assert "copy and paste this link" not in changed_en.html_body
    assert changed_en.action_url == "http://localhost:5173/login"


def test_google_welcome_email_vi_and_en_templates():
    svc = EmailService()
    msg_vi = svc.send_google_welcome_email(
        to_email="khoi@example.com",
        username="nguyenminhkhoi",
        full_name="Nguyễn Minh Khôi",
        raw_token="gw_tok_123",
        lang="vi",
    )
    assert msg_vi.template_type == "google_welcome"
    assert msg_vi.subject == "Chào mừng đến với CITRA"
    assert msg_vi.action_url == "http://localhost:5173/reset-password?token=gw_tok_123"
    assert "Thiết lập mật khẩu" in msg_vi.html_body
    assert "đổi tên đăng nhập lần đầu" in msg_vi.html_body
    assert "@nguyenminhkhoi" not in msg_vi.html_body
    assert "nguyenminhkhoi" in msg_vi.html_body
    assert msg_vi.action_url in msg_vi.text_body

    msg_en = svc.send_google_welcome_email(
        to_email="khoi@example.com",
        username="nguyenminhkhoi",
        full_name="Minh Khoi",
        raw_token="gw_tok_456",
        lang="en",
    )
    assert msg_en.subject == "Welcome to CITRA"
    assert "Set up password" in msg_en.html_body
    assert "customize your username once" in msg_en.html_body
    assert "@nguyenminhkhoi" not in msg_en.html_body
    assert msg_en.action_url in msg_en.text_body


def test_all_templates_enforce_bigtech_layout_and_zero_clutter_invariants():
    svc = EmailService()
    messages = [
        (
            svc.send_activation_email(
                to_email="u@example.com",
                username="user_1",
                full_name="Nguyễn Minh Khôi",
                raw_token="tok_1",
                institution="TDTU",
                lang=lang,
            ),
            "Kích hoạt tài khoản" if lang == "vi" else "Activate account",
            True,
        )
        for lang in ("vi", "en")
    ] + [
        (
            svc.send_password_reset_email(
                to_email="u@example.com",
                username="user_1",
                full_name="Nguyễn Minh Khôi",
                raw_token="tok_2",
                lang=lang,
            ),
            "Đặt lại mật khẩu" if lang == "vi" else "Reset password",
            True,
        )
        for lang in ("vi", "en")
    ] + [
        (
            svc.send_password_changed_email(
                to_email="u@example.com",
                username="user_1",
                full_name="Nguyễn Minh Khôi",
                lang=lang,
            ),
            "Đăng nhập vào CITRA" if lang == "vi" else "Sign in to CITRA",
            False,
        )
        for lang in ("vi", "en")
    ] + [
        (
            svc.send_google_welcome_email(
                to_email="u@example.com",
                username="user_1",
                full_name="Nguyễn Minh Khôi",
                raw_token="tok_3",
                lang=lang,
            ),
            "Thiết lập mật khẩu" if lang == "vi" else "Set up password",
            True,
        )
        for lang in ("vi", "en")
    ]

    forbidden_clutter = (
        "linear-gradient",
        "Neuro-Symbolic",
        "GROBID TEI",
        "Rules R01",
        "KIẾN TRÚC KIỂM CHỨNG",
        "&#128274;",
        "border: 1px dashed",
        "[CITRA]",
    )

    for msg, cta_label, expects_fallback in messages:
        # Concise inbox subject
        assert len(msg.subject) <= 45, f"Subject too long ({len(msg.subject)}): {msg.subject}"
        assert "CITRA" in msg.subject

        html_doc = msg.html_body
        # Design system & client engineering invariants
        assert "#F4F2EC" in html_doc
        assert "#1C1A15" in html_doc
        assert 'name="color-scheme" content="light dark"' in html_doc
        assert "@media only screen and (max-width: 600px)" in html_doc
        assert "@media (prefers-color-scheme: dark)" in html_doc
        assert "<!--[if mso]>" in html_doc
        assert "mso-hide: all;" in html_doc
        assert "&#847;&zwnj;&nbsp;" in html_doc
        assert "table-layout: fixed;" in html_doc
        assert "overflow-wrap: anywhere;" in html_doc
        assert "box-sizing: border-box;" in html_doc
        assert 'rel="noopener noreferrer"' in html_doc
        assert "privacy@citra.io.vn" in html_doc
        assert "citra.io.vn" in html_doc

        # P0 Gmail specificity guard: NEVER blanket-override all links under u + #body / #MessageViewBody
        assert "u + #body a {" not in html_doc
        assert "#MessageViewBody a," not in html_doc
        assert "u + #body .meta-value a {" in html_doc
        assert "u + #body a.cta-link," in html_doc
        assert 'class="cta-td" bgcolor="#1C1A15" style="background-color: #1C1A15; color: #FBFAF6;' in html_doc

        # Footer middot must use single spaces (no double-space &nbsp;&middot;&nbsp; artifact)
        assert "&nbsp;&middot;&nbsp;" not in html_doc
        assert "</a> &middot; " in html_doc

        # Primary CTA MUST appear before metadata box so it sits above the fold on mobile
        assert html_doc.index(cta_label) < html_doc.index('class="meta-box"')

        # Zero BigTech anti-pattern clutter
        for bad in forbidden_clutter:
            assert bad not in html_doc, f"Found clutter token '{bad}' in {msg.template_type}"

        # Plain-text parity
        assert msg.text_body.strip()
        assert "CITRA" in msg.text_body
        assert msg.action_url in msg.text_body

        # Fallback URL only on token-bearing templates (and uses muted fallback-link class)
        if expects_fallback:
            assert html_doc.count(msg.action_url) >= 2
            assert 'class="fallback-link"' in html_doc
        else:
            assert html_doc.count(msg.action_url) == 1
            assert 'class="fallback-link"' not in html_doc
            assert "border: 1px solid #EDEAE1; border-left: 3px solid #B45309;" in html_doc


def test_html_escaping_prevents_injection():
    svc = EmailService()
    msg = svc.send_activation_email(
        to_email="user@example.com",
        username='safe"user<1>',
        full_name="<script>alert('xss')</script>",
        raw_token='tok_safe" onclick="alert(1)',
        institution="<b>Evil Corp</b>",
        lang="en",
    )
    assert "<script>alert('xss')</script>" not in msg.html_body
    assert "&lt;script&gt;alert(&#x27;xss&#x27;)&lt;/script&gt;" in msg.html_body
    assert "&lt;b&gt;Evil Corp&lt;/b&gt;" in msg.html_body
    assert "safe&quot;user&lt;1&gt;" in msg.html_body
    assert 'onclick="alert(1)"' not in msg.html_body
    assert "&quot; onclick=&quot;alert(1)" in msg.html_body


def test_header_injection_rejected_and_email_masked():
    svc = EmailService()
    with pytest.raises(ValueError, match="Invalid control character"):
        svc.send_raw_email(
            to_email="victim@example.com\r\nBcc: evil@example.com",
            subject="Hello",
            html_body="<p>Hi</p>",
            text_body="Hi",
            template_type="activation",
        )

    with pytest.raises(ValueError, match="Invalid control character"):
        svc.send_raw_email(
            to_email="victim@example.com",
            subject="Hello\nX-Injected: yes",
            html_body="<p>Hi</p>",
            text_body="Hi",
            template_type="activation",
        )

    assert _mask_email_for_log("alice@example.com") == "a***@example.com"
    assert _mask_email_for_log("invalid-email") == "<redacted>"


def test_smtp_ssl_delivery_when_forced():
    svc = EmailService()
    with patch("integrity_checker.api.services.email_service.smtplib.SMTP_SSL") as mock_ssl:
        mock_server = MagicMock()
        mock_ssl.return_value.__enter__.return_value = mock_server

        with patch("integrity_checker.api.services.email_service.get_settings") as mock_settings:
            settings_obj = MagicMock()
            settings_obj.email.enabled = True
            settings_obj.email.smtp_host = "smtp.gmail.com"
            settings_obj.email.smtp_port = 465
            settings_obj.email.smtp_user = "wendyxsausage@gmail.com"
            settings_obj.email.normalized_password = "zyemoditzzdmlshd"
            settings_obj.email.from_email = "wendyxsausage@gmail.com"
            settings_obj.email.from_name = "CITRA"
            settings_obj.email.frontend_url = "http://localhost:5173"
            settings_obj.auth.activation_expire_hours = 24
            mock_settings.return_value = settings_obj

            msg = svc.send_activation_email(
                to_email="realuser@gmail.com",
                username="realuser",
                full_name="Real User",
                raw_token="tok_live_123",
                lang="vi",
                force_smtp=True,
            )

            assert msg.delivered_via_smtp is True
            mock_ssl.assert_called_once()
            args, kwargs = mock_ssl.call_args
            assert args == ("smtp.gmail.com", 465)
            assert kwargs["timeout"] == 20
            assert isinstance(kwargs["context"], ssl.SSLContext)
            assert kwargs["context"].verify_mode == ssl.CERT_REQUIRED
            assert kwargs["context"].check_hostname is True
            mock_server.login.assert_called_once_with("wendyxsausage@gmail.com", "zyemoditzzdmlshd")
            assert mock_server.sendmail.call_count == 1


def test_background_tasks_email_dispatch_and_safe_error_handling():
    from fastapi import BackgroundTasks

    from integrity_checker.api.routes.auth import (
        _dispatch_email_task,
        _safe_send_email,
    )

    bg = BackgroundTasks()
    called_with = []

    def fake_sender(*, to_email: str, raw_token: str):
        called_with.append((to_email, raw_token))

    ok = _dispatch_email_task(bg, fake_sender, to_email="bg@example.com", raw_token="tok_bg_1")
    assert ok is True
    assert len(bg.tasks) == 1
    assert bg.tasks[0].func is _safe_send_email

    # Execute the scheduled background task and verify it invokes fake_sender
    bg.tasks[0].func(*bg.tasks[0].args, **bg.tasks[0].kwargs)
    assert called_with == [("bg@example.com", "tok_bg_1")]

    # Safe wrapper catches and logs exceptions without crashing the background worker
    def failing_sender():
        raise RuntimeError("SMTP connection refused")

    _safe_send_email(failing_sender)
    assert _dispatch_email_task(None, failing_sender) is False


def test_email_config_defaults_and_ci_cd_smtp_secret_sync():
    from pathlib import Path

    cfg = EmailConfig()
    assert cfg.smtp_host == "smtp.resend.com"
    assert cfg.smtp_port == 465
    assert cfg.smtp_user == "resend"
    assert cfg.from_email == "noreply@citra.io.vn"

    repo_root = Path(__file__).resolve().parents[2]
    ci_text = (repo_root / ".github" / "workflows" / "ci-cd.yml").read_text(encoding="utf-8")
    assert "SMTP_PASSWORD: ${{ secrets.SMTP_PASSWORD }}" in ci_text
    assert "SMTP_FROM_EMAIL: ${{ vars.SMTP_FROM_EMAIL || 'noreply@citra.io.vn' }}" in ci_text
    assert "/^SMTP_HOST=/d;/^SMTP_PORT=/d;/^SMTP_USER=/d;/^SMTP_PASSWORD=/d;/^SMTP_FROM_EMAIL=/d;/^SMTP_FROM_NAME=/d" in ci_text


def test_create_auth_token_and_session_prune_with_loaded_naive_sqlite_rows(tmp_path):
    """Regression: loading an existing SQLite row (naive DateTime) before pruning with UTC now must not raise TypeError."""
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from integrity_checker.db.models import Base, Session
    from integrity_checker.db.repository import Repository

    db_file = tmp_path / "auth_prune_regression.db"
    engine = create_engine(f"sqlite:///{db_file.as_posix()}")
    Base.metadata.create_all(engine)
    SessionMaker = sessionmaker(bind=engine)

    with SessionMaker() as db:
        repo = Repository(db)
        user = repo.create_user(
            username="prune_user",
            email="prune_user@example.com",
            password_hash="hashed_pw",
            role="student",
        )
        # Seed an already-expired token and session so SQLite persists naive datetimes
        past = datetime.now(UTC) - timedelta(hours=2)
        repo.create_auth_token(user.id, "password_reset", past)
        repo.create_session(user.id, "old-session-token", past)
        repo.commit()
        user_id = user.id

    # Fresh session reproduces forgot_password flow: load existing naive row first, then create_auth_token
    with SessionMaker() as db:
        repo = Repository(db)
        loaded_tok = repo.get_latest_auth_token_for_user(user_id, "password_reset")
        assert loaded_tok is not None
        old_tok_hash = loaded_tok.token_hash
        raw_new, new_row = repo.create_auth_token(
            user_id, "password_reset", datetime.now(UTC) + timedelta(minutes=30)
        )
        assert raw_new and new_row.token_hash != old_tok_hash
        assert db.query(type(new_row)).filter_by(user_id=user_id).count() == 1

        # Same check for sessions: load existing naive Session first, then create_session
        loaded_sess = db.query(Session).filter(Session.user_id == user_id).first()
        assert loaded_sess is not None
        old_sess_token = loaded_sess.token
        new_sess = repo.create_session(
            user_id, "fresh-session-token", datetime.now(UTC) + timedelta(hours=24)
        )
        assert new_sess.token != old_sess_token
        assert db.query(Session).filter_by(user_id=user_id).count() == 1
        repo.commit()

    engine.dispose()


def test_smtp_user_resend_does_not_override_default_from_email(monkeypatch):
    """Non-email SMTP_USER (e.g. 'resend') must not clobber default from_email when SMTP_FROM_EMAIL is unset."""
    from integrity_checker.config import Settings

    monkeypatch.setenv("SMTP_USER", "resend")
    monkeypatch.delenv("SMTP_FROM_EMAIL", raising=False)
    settings_resend = Settings()
    assert settings_resend.email.smtp_user == "resend"
    assert settings_resend.email.from_email == "noreply@citra.io.vn"

    monkeypatch.setenv("SMTP_USER", "sender@custom.edu.vn")
    settings_email_user = Settings()
    assert settings_email_user.email.from_email == "sender@custom.edu.vn"


def test_smtp_response_exception_logs_code_without_leaking_secrets(caplog):
    import smtplib

    svc = EmailService()
    with patch("integrity_checker.api.services.email_service.smtplib.SMTP_SSL") as mock_ssl:
        mock_server = MagicMock()
        mock_server.sendmail.side_effect = smtplib.SMTPDataError(550, b"Sender rejected")
        mock_ssl.return_value.__enter__.return_value = mock_server

        with patch("integrity_checker.api.services.email_service.get_settings") as mock_settings:
            settings_obj = MagicMock()
            settings_obj.email.enabled = True
            settings_obj.email.smtp_host = "smtp.resend.com"
            settings_obj.email.smtp_port = 465
            settings_obj.email.smtp_user = "resend"
            settings_obj.email.normalized_password = "re_secret_key_should_not_leak"
            settings_obj.email.from_email = "noreply@citra.io.vn"
            settings_obj.email.from_name = "CITRA"
            settings_obj.email.frontend_url = "https://citra.io.vn"
            mock_settings.return_value = settings_obj

            with caplog.at_level("ERROR"), pytest.raises(smtplib.SMTPDataError):
                svc.send_raw_email(
                    to_email="alice@gmail.com",
                    subject="Test",
                    html_body="<p>Hi</p>",
                    text_body="Hi",
                    template_type="activation",
                    force_smtp=True,
                )

    assert "SMTPDataError(code=550)" in caplog.text
    assert "a***@gmail.com" in caplog.text
    assert "alice@gmail.com" not in caplog.text
    assert "re_secret_key_should_not_leak" not in caplog.text
