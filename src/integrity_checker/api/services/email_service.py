"""Transactional HTML Email Service for CITRA.

Aligned with CITRA's live Solva Warm Editorial Monochrome design system:
- Canvas #F4F2EC, elevated white card #FFFFFF, hairline #E7E3D9, deep espresso ink/CTA #1C1A15
- Responsive table-based HTML (max-width 560px), 100% inline styles + mobile & dark-mode CSS
- Hidden preheader with zero-width padding, bulletproof MSO-safe CTA, auto-link prevention
- Multipart/alternative MIME messages (Plain-text + HTML)
- Supports Resend SMTP (and generic SMTP) over SMTP_SSL (port 465) and STARTTLS (port 587)
- Records sent messages in an in-memory outbox during explicit dev/test runtimes
"""

from __future__ import annotations

import html
import logging
import os
import smtplib
import ssl
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.policy import SMTP as SMTP_EMAIL_POLICY
from email.utils import formataddr, formatdate, make_msgid

from integrity_checker.config import get_settings, is_production_env, is_test_runtime

logger = logging.getLogger(__name__)

# Domains reserved by RFC 2606 / local test suites that should not be routed to external SMTP.
_RESERVED_TEST_DOMAINS = (
    "@example.com",
    "@example.org",
    "@example.net",
    "@test.local",
    "@citra.test",
    "@localhost",
)
_TEST_ONLY_RESERVED_DOMAINS = (
    "@university.edu.vn",
)

# Brand constants (aligned with CITRA production web identity)
_BRAND_NAME = "CITRA"
_BRAND_DOMAIN = "citra.io.vn"
_BRAND_URL = "https://citra.io.vn"
_SUPPORT_EMAIL = "privacy@citra.io.vn"

# Solva Warm Editorial Monochrome tokens (matches web/src/index.css --solva-* tokens)
_COLOR_CANVAS = "#F4F2EC"
_COLOR_CARD = "#FFFFFF"
_COLOR_BORDER = "#E7E3D9"
_COLOR_HAIRLINE = "#EDEAE1"
_COLOR_META_BG = "#FBFAF6"
_COLOR_CALLOUT_BG = "#F7F5EE"
_COLOR_INK = "#1C1A15"
_COLOR_BODY = "#3D3A34"
_COLOR_MUTED = "#5E5A52"
_COLOR_FOOTER = "#666159"
_COLOR_CTA_BG = "#1C1A15"
_COLOR_CTA_FG = "#FBFAF6"
_COLOR_ALERT_ACCENT = "#B45309"

# Dark mode equivalents
_DARK_CANVAS = "#141310"
_DARK_CARD = "#1E1C17"
_DARK_BORDER = "#332F26"
_DARK_INK = "#FBFAF6"
_DARK_BODY = "#D8D3C8"
_DARK_MUTED = "#A8A296"
_DARK_ALERT_ACCENT = "#D97706"

_FONT_SANS = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif"
)
_FONT_MONO = (
    "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, 'Liberation Mono', monospace"
)

# Zero-width preheader padding prevents inbox previews from leaking visible card copy.
_PREHEADER_PAD = "&#847;&zwnj;&nbsp;" * 80


def _mask_email_for_log(email_addr: str) -> str:
    """Return privacy-safe masked email address for logs (e.g. a***@example.com)."""
    clean = (email_addr or "").strip()
    if "@" not in clean:
        return "<redacted>"
    local, domain = clean.split("@", 1)
    prefix = local[0] if local else "*"
    return f"{prefix}***@{domain}"


def _reject_header_injection(field_name: str, value: str) -> str:
    """Reject CR/LF/NUL characters in SMTP header values (CWE-93 defense-in-depth)."""
    if any(ch in value for ch in ("\r", "\n", "\x00")):
        raise ValueError(f"Invalid control character in email header '{field_name}'")
    return value


@dataclass
class SentEmailMessage:
    """Captured email record for test assertions and audit logging."""

    to_email: str
    subject: str
    html_body: str
    text_body: str
    template_type: str  # "activation" | "password_reset" | "password_changed" | "google_welcome"
    action_url: str | None = None
    token: str | None = None
    delivered_via_smtp: bool = False
    sent_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class _MetaRow:
    """Single key-value metadata row inside the compact account details box."""

    label: str
    value: str
    tabular_nums: bool = False


def _is_reserved_test_email(email: str) -> bool:
    lowered = email.strip().lower()
    if any(lowered.endswith(domain) for domain in _RESERVED_TEST_DOMAINS):
        return True
    if is_test_runtime() and any(lowered.endswith(domain) for domain in _TEST_ONLY_RESERVED_DOMAINS):
        return True
    return False


def _esc(value: str) -> str:
    """Escape dynamic text/attributes strictly for HTML interpolation."""
    return html.escape(value, quote=True)


def _render_cta_button(*, label: str, url: str) -> str:
    """Render a left-aligned, MSO-safe, solid primary CTA button (44px height)."""
    escaped_url = _esc(url)
    escaped_label = _esc(label)
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" '
        'style="margin: 20px 0 0 0; border-collapse: separate; border-spacing: 0;">'
        "<tr>"
        f'<td align="left" class="cta-td" bgcolor="{_COLOR_CTA_BG}" '
        f'style="background-color: {_COLOR_CTA_BG}; color: {_COLOR_CTA_FG}; border-radius: 8px;">'
        f'<a href="{escaped_url}" target="_blank" rel="noopener noreferrer" class="cta-link" '
        f'style="display: inline-block; padding: 13px 24px; font-family: {_FONT_SANS}; '
        f"font-size: 14px; font-weight: 600; line-height: 18px; color: {_COLOR_CTA_FG}; "
        f'text-decoration: none; border-radius: 8px; background-color: {_COLOR_CTA_BG}; '
        'mso-padding-alt: 0;">'
        '<!--[if mso]><i style="mso-font-width: 150%; mso-text-raise: 26pt;" hidden>&emsp;</i>'
        '<span style="mso-text-raise: 13pt;"><![endif]-->'
        f"{escaped_label}"
        '<!--[if mso]></span><i style="mso-font-width: 150%;" hidden>&emsp;&#8203;</i><![endif]-->'
        "</a>"
        "</td>"
        "</tr>"
        "</table>"
    )


def _render_meta_box(meta_rows: list[_MetaRow]) -> str:
    """Render a compact, zero-overflow account metadata box (2-col desktop, stacked mobile)."""
    if not meta_rows:
        return ""

    rendered_rows: list[str] = []
    last_idx = len(meta_rows) - 1
    for idx, row in enumerate(meta_rows):
        border_css = (
            f"border-bottom: 1px solid {_COLOR_HAIRLINE};"
            if idx < last_idx
            else "border-bottom: none;"
        )
        border_cls = " meta-cell-border" if idx < last_idx else ""
        tabular_css = " font-variant-numeric: tabular-nums;" if row.tabular_nums else ""
        rendered_rows.append(
            '<tr class="meta-row">'
            f'<td width="100" valign="top" class="meta-label email-muted{border_cls}" '
            f'style="width: 100px; box-sizing: border-box; padding: 10px 8px 10px 14px; '
            f"font-family: {_FONT_SANS}; font-size: 12px; font-weight: 500; line-height: 18px; "
            f'color: {_COLOR_MUTED}; white-space: nowrap; vertical-align: top; {border_css}">'
            f"{_esc(row.label)}"
            "</td>"
            f'<td valign="top" class="meta-value email-ink{border_cls}" '
            f'style="box-sizing: border-box; padding: 10px 14px 10px 8px; '
            f"font-family: {_FONT_SANS}; font-size: 13px; font-weight: 500; line-height: 18px; "
            f"color: {_COLOR_INK}; vertical-align: top; word-break: break-word; "
            f'overflow-wrap: anywhere;{tabular_css} {border_css}">'
            f"{_esc(row.value)}"
            "</td>"
            "</tr>"
        )

    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'class="meta-box" bgcolor="{_COLOR_META_BG}" '
        f'style="margin: 20px 0 0 0; width: 100%; background-color: {_COLOR_META_BG}; '
        f"border: 1px solid {_COLOR_BORDER}; border-radius: 8px; "
        'border-collapse: separate; border-spacing: 0;">'
        "<tr>"
        '<td style="padding: 0;">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        'class="meta-table" style="width: 100%; table-layout: fixed; border-collapse: collapse;">'
        "<tbody>"
        f"{''.join(rendered_rows)}"
        "</tbody>"
        "</table>"
        "</td>"
        "</tr>"
        "</table>"
    )


def _render_security_and_fallback(
    *,
    is_vi: bool,
    security_note: str | None = None,
    security_callout_html: str | None = None,
    fallback_url: str | None = None,
) -> str:
    """Render the quiet lower section beneath a hairline divider."""
    parts: list[str] = []

    if security_callout_html:
        parts.append(
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
            'style="width: 100%; border-collapse: separate; border-spacing: 0;">'
            "<tr>"
            f'<td class="security-callout email-body" bgcolor="{_COLOR_CALLOUT_BG}" '
            f'style="padding: 12px 14px; background-color: {_COLOR_CALLOUT_BG}; '
            f"border: 1px solid {_COLOR_HAIRLINE}; border-left: 3px solid {_COLOR_ALERT_ACCENT}; "
            f'border-radius: 0 6px 6px 0; font-family: {_FONT_SANS}; font-size: 13px; '
            f'line-height: 1.55; color: {_COLOR_BODY};">'
            f"{security_callout_html}"
            "</td>"
            "</tr>"
            "</table>"
        )
    elif security_note:
        parts.append(
            f'<p class="email-muted" style="margin: 0; font-family: {_FONT_SANS}; '
            f'font-size: 13px; line-height: 1.55; color: {_COLOR_MUTED};">'
            f"{_esc(security_note)}"
            "</p>"
        )

    if fallback_url:
        escaped_url = _esc(fallback_url)
        fallback_prompt = (
            "Nếu nút trên không hoạt động, hãy sao chép liên kết sau vào trình duyệt:"
            if is_vi
            else "If the button doesn't work, copy and paste this link into your browser:"
        )
        top_margin = "14px" if parts else "0"
        parts.append(
            f'<p class="email-muted" style="margin: {top_margin} 0 4px 0; font-family: {_FONT_SANS}; '
            f'font-size: 12px; line-height: 1.55; color: {_COLOR_MUTED};">'
            f"{_esc(fallback_prompt)}"
            "</p>"
            f'<p style="margin: 0; font-family: {_FONT_MONO}; font-size: 11.5px; '
            'line-height: 1.5; word-break: break-all; overflow-wrap: anywhere;">'
            f'<a href="{escaped_url}" target="_blank" rel="noopener noreferrer" '
            f'class="fallback-link" style="color: {_COLOR_MUTED}; text-decoration: underline; '
            f'word-break: break-all; overflow-wrap: anywhere;">{escaped_url}</a>'
            "</p>"
        )

    if not parts:
        return ""

    return (
        f'<div class="email-hairline" style="margin: 20px 0 0 0; padding: 16px 0 0 0; '
        f'border-top: 1px solid {_COLOR_HAIRLINE};">'
        f"{''.join(parts)}"
        "</div>"
    )


def _render_email_shell(
    *,
    lang: str,
    preheader: str,
    headline: str,
    greeting: str,
    body: str,
    cta_label: str | None = None,
    cta_url: str | None = None,
    expiry_note: str | None = None,
    meta_rows: list[_MetaRow] | None = None,
    security_note: str | None = None,
    security_callout_html: str | None = None,
    show_fallback_url: bool = True,
) -> str:
    """Render a minimal, responsive, BigTech SaaS HTML email in CITRA Solva Monochrome style."""
    is_vi = lang.lower().startswith("vi")
    safe_lang = _esc(lang)
    footer_tagline = (
        f"{_BRAND_NAME} · Nền tảng xác minh trích dẫn học thuật"
        if is_vi
        else f"{_BRAND_NAME} · Academic Citation Verification"
    )
    support_prefix = "Hỗ trợ" if is_vi else "Support"

    cta_html = _render_cta_button(label=cta_label, url=cta_url) if cta_label and cta_url else ""

    expiry_html = ""
    if expiry_note:
        expiry_html = (
            f'<p class="email-muted" style="margin: 12px 0 0 0; font-family: {_FONT_SANS}; '
            f'font-size: 13px; line-height: 1.55; color: {_COLOR_MUTED};">'
            f"{_esc(expiry_note)}"
            "</p>"
        )

    meta_html = _render_meta_box(meta_rows or [])
    lower_html = _render_security_and_fallback(
        is_vi=is_vi,
        security_note=security_note,
        security_callout_html=security_callout_html,
        fallback_url=cta_url if (show_fallback_url and cta_url) else None,
    )
    footer_links_html = (
        f'<a href="{_BRAND_URL}" target="_blank" rel="noopener noreferrer" class="footer-link" '
        f'style="color: {_COLOR_FOOTER}; text-decoration: none;">{_BRAND_DOMAIN}</a>'
        f" &middot; {_esc(support_prefix)}: "
        f'<a href="mailto:{_SUPPORT_EMAIL}" class="footer-link" '
        f'style="color: {_COLOR_FOOTER}; text-decoration: none;">{_SUPPORT_EMAIL}</a>'
    )

    return f"""<!DOCTYPE html>
<html lang="{safe_lang}" xmlns="http://www.w3.org/1999/xhtml" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta http-equiv="X-UA-Compatible" content="IE=edge" />
  <meta name="x-apple-disable-message-reformatting" />
  <meta name="format-detection" content="telephone=no, address=no, email=no, date=no, url=no" />
  <meta name="color-scheme" content="light dark" />
  <meta name="supported-color-schemes" content="light dark" />
  <title>{_esc(headline)} — {_BRAND_NAME}</title>
  <!--[if mso]>
  <noscript>
    <xml>
      <o:OfficeDocumentSettings>
        <o:AllowPNG/>
        <o:PixelsPerInch>96</o:PixelsPerInch>
      </o:OfficeDocumentSettings>
    </xml>
  </noscript>
  <![endif]-->
  <style type="text/css">
    :root {{
      color-scheme: light dark;
      supported-color-schemes: light dark;
    }}
    html, body {{
      margin: 0 !important;
      padding: 0 !important;
      width: 100% !important;
      -webkit-text-size-adjust: 100%;
      -ms-text-size-adjust: 100%;
    }}
    table, td {{
      mso-table-lspace: 0pt !important;
      mso-table-rspace: 0pt !important;
    }}
    #MessageViewBody .meta-value a,
    u + #body .meta-value a {{
      color: inherit !important;
      text-decoration: none !important;
      font-size: inherit !important;
      font-family: inherit !important;
      font-weight: inherit !important;
      line-height: inherit !important;
    }}
    u + #body a.cta-link,
    #MessageViewBody a.cta-link {{
      color: {_COLOR_CTA_FG} !important;
      text-decoration: none !important;
    }}
    a.inline-link {{
      color: {_COLOR_BODY} !important;
      text-decoration: underline !important;
    }}
    a.fallback-link {{
      color: {_COLOR_MUTED} !important;
      text-decoration: underline !important;
    }}
    a.footer-link {{
      color: {_COLOR_FOOTER} !important;
      text-decoration: none !important;
    }}
    @media only screen and (max-width: 600px) {{
      .email-outer {{
        padding: 16px 10px !important;
      }}
      .email-card-pad {{
        padding: 22px 20px !important;
      }}
      .email-h1 {{
        font-size: 20px !important;
        line-height: 1.3 !important;
      }}
      .meta-table,
      .meta-table tbody,
      .meta-table tr,
      .meta-table td {{
        display: block !important;
        width: 100% !important;
        box-sizing: border-box !important;
      }}
      .meta-label {{
        padding: 10px 14px 2px 14px !important;
        border-bottom: none !important;
      }}
      .meta-value {{
        padding: 0 14px 10px 14px !important;
      }}
      .email-footer {{
        padding: 16px 4px 4px 4px !important;
      }}
    }}
    @media (prefers-color-scheme: dark) {{
      body, .email-bg {{
        background-color: {_DARK_CANVAS} !important;
      }}
      .email-card {{
        background-color: {_DARK_CARD} !important;
        border-color: {_DARK_BORDER} !important;
      }}
      .email-hairline {{
        border-color: {_DARK_BORDER} !important;
      }}
      .email-ink {{
        color: {_DARK_INK} !important;
      }}
      .email-body {{
        color: {_DARK_BODY} !important;
      }}
      .email-muted, .email-footer-text {{
        color: {_DARK_MUTED} !important;
      }}
      .meta-box {{
        background-color: {_DARK_CANVAS} !important;
        border-color: {_DARK_BORDER} !important;
      }}
      .meta-cell-border {{
        border-color: {_DARK_BORDER} !important;
      }}
      .security-callout {{
        background-color: {_DARK_CANVAS} !important;
        border-color: {_DARK_BORDER} !important;
        border-left-color: {_DARK_ALERT_ACCENT} !important;
      }}
      .cta-td {{
        background-color: {_DARK_INK} !important;
        color: {_COLOR_INK} !important;
      }}
      .cta-link,
      u + #body a.cta-link,
      #MessageViewBody a.cta-link {{
        background-color: {_DARK_INK} !important;
        color: {_COLOR_INK} !important;
      }}
      a.inline-link {{
        color: {_DARK_BODY} !important;
      }}
      a.fallback-link {{
        color: {_DARK_MUTED} !important;
      }}
      a.footer-link {{
        color: {_DARK_MUTED} !important;
      }}
    }}
  </style>
  <style type="text/css">
    /* Separate block so strict parsers never drop responsive/dark rules above */
    a[x-apple-data-detectors] {{
      color: inherit !important;
      text-decoration: none !important;
      font-size: inherit !important;
      font-family: inherit !important;
      font-weight: inherit !important;
      line-height: inherit !important;
    }}
  </style>
</head>
<body id="body" class="email-bg" bgcolor="{_COLOR_CANVAS}" style="margin: 0; padding: 0; width: 100%; background-color: {_COLOR_CANVAS}; font-family: {_FONT_SANS}; color: {_COLOR_INK}; -webkit-font-smoothing: antialiased;">
  <!-- Hidden Preheader -->
  <div style="display: none; font-size: 1px; line-height: 1px; max-height: 0; max-width: 0; opacity: 0; overflow: hidden; mso-hide: all;" aria-hidden="true">{_esc(preheader)}{_PREHEADER_PAD}</div>

  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="email-bg" bgcolor="{_COLOR_CANVAS}" style="width: 100%; background-color: {_COLOR_CANVAS}; border-collapse: collapse;">
    <tr>
      <td align="center" class="email-outer" style="padding: 40px 16px;">
        <!--[if mso]>
        <table role="presentation" align="center" border="0" cellpadding="0" cellspacing="0" width="560">
        <tr>
        <td>
        <![endif]-->
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width: 560px; width: 100%; margin: 0 auto; border-collapse: collapse;">
          <!-- Main Card -->
          <tr>
            <td>
              <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="email-card" bgcolor="{_COLOR_CARD}" style="width: 100%; background-color: {_COLOR_CARD}; border: 1px solid {_COLOR_BORDER}; border-radius: 12px; border-collapse: separate; border-spacing: 0;">
                <tr>
                  <td align="left" class="email-card-pad" style="padding: 36px 40px;">
                    <!-- Brand Wordmark -->
                    <div class="email-hairline" style="padding: 0 0 16px 0; border-bottom: 1px solid {_COLOR_HAIRLINE};">
                      <span class="email-ink" style="font-family: {_FONT_SANS}; font-size: 17px; font-weight: 700; letter-spacing: 0.08em; line-height: 22px; color: {_COLOR_INK};">{_BRAND_NAME}</span>
                    </div>

                    <!-- Headline -->
                    <h1 class="email-h1 email-ink" style="margin: 20px 0 12px 0; font-family: {_FONT_SANS}; font-size: 22px; font-weight: 700; letter-spacing: -0.02em; line-height: 1.3; color: {_COLOR_INK};">
                      {_esc(headline)}
                    </h1>

                    <!-- Greeting & Concise Body -->
                    <p class="email-body" style="margin: 0 0 10px 0; font-family: {_FONT_SANS}; font-size: 15px; font-weight: 400; line-height: 1.6; color: {_COLOR_BODY};">
                      {_esc(greeting)}
                    </p>
                    <p class="email-body" style="margin: 0; font-family: {_FONT_SANS}; font-size: 15px; font-weight: 400; line-height: 1.6; color: {_COLOR_BODY};">
                      {_esc(body)}
                    </p>

                    <!-- Primary CTA -->
                    {cta_html}

                    <!-- Expiry / Session Note -->
                    {expiry_html}

                    <!-- Account Details -->
                    {meta_html}

                    <!-- Security Notice & Fallback Link -->
                    {lower_html}
                  </td>
                </tr>
              </table>
            </td>
          </tr>

          <!-- Quiet Footer Outside Card -->
          <tr>
            <td align="left" class="email-footer" style="padding: 20px 4px 0 4px;">
              <p class="email-footer-text" style="margin: 0; font-family: {_FONT_SANS}; font-size: 12px; line-height: 1.6; color: {_COLOR_FOOTER};">
                {_esc(footer_tagline)}<br />
                {footer_links_html}
              </p>
            </td>
          </tr>
        </table>
        <!--[if mso]>
        </td>
        </tr>
        </table>
        <![endif]-->
      </td>
    </tr>
  </table>
</body>
</html>"""


class EmailService:
    """Service for building and sending CITRA transactional HTML emails."""

    def __init__(self) -> None:
        self.outbox: list[SentEmailMessage] = []

    def clear_outbox(self) -> None:
        """Clear in-memory test outbox."""
        self.outbox.clear()

    def send_raw_email(
        self,
        *,
        to_email: str,
        subject: str,
        html_body: str,
        text_body: str,
        template_type: str,
        action_url: str | None = None,
        token: str | None = None,
        force_smtp: bool = False,
    ) -> SentEmailMessage:
        """Send a multipart (text + HTML) email via configured SMTP (Resend) and record in outbox."""
        settings = get_settings()
        safe_to = _reject_header_injection("To", to_email.strip())
        safe_subject = _reject_header_injection("Subject", subject)
        record = SentEmailMessage(
            to_email=safe_to,
            subject=safe_subject,
            html_body=html_body,
            text_body=text_body,
            template_type=template_type,
            action_url=action_url,
            token=token,
            delivered_via_smtp=False,
        )

        # Keep last 100 emails in memory for explicit dev/test environments ONLY —
        # NEVER in production or staging regardless of DEMO_USERS_ENABLED (SEC-CRIT-01).
        raw_cfg_env = getattr(getattr(settings, "app", None), "env", "")
        cfg_env = raw_cfg_env if isinstance(raw_cfg_env, str) else ""
        app_env = (os.getenv("APP_ENV") or cfg_env).strip().lower()
        is_dev_or_test_env = (
            not is_production_env(app_env)
            and app_env not in ("staging", "stage", "preprod", "uat")
            and (app_env in ("", "development", "dev", "test", "testing") or is_test_runtime())
        )
        if is_dev_or_test_env:
            if len(self.outbox) >= 100:
                self.outbox.pop(0)
            self.outbox.append(record)

        masked_to = _mask_email_for_log(to_email)

        # Skip external network SMTP in pytest (unless force_smtp=True) or reserved RFC 2606 domains
        if (is_test_runtime() and not force_smtp) or (
            _is_reserved_test_email(to_email) and not force_smtp
        ):
            logger.info(
                "Email captured in outbox (template=%s, to=%s, test_mode=%s)",
                template_type,
                masked_to,
                is_test_runtime(),
            )
            return record

        if not settings.email.enabled:
            logger.info("Email sending disabled in config; skipped SMTP for %s", masked_to)
            return record

        smtp_password = settings.email.normalized_password
        if not smtp_password:
            logger.warning(
                "SMTP_PASSWORD is not configured; email to %s was not delivered via SMTP.",
                masked_to,
            )
            return record

        safe_from_email = _reject_header_injection("From", settings.email.from_email.strip())
        safe_from_name = _reject_header_injection("From-Name", settings.email.from_name)
        from_addr_formatted = formataddr((safe_from_name, safe_from_email))
        from_domain = (
            safe_from_email.split("@", 1)[1].strip()
            if "@" in safe_from_email
            else _BRAND_DOMAIN
        )

        msg = MIMEMultipart("alternative", policy=SMTP_EMAIL_POLICY)
        msg["Subject"] = safe_subject
        msg["From"] = from_addr_formatted
        msg["Reply-To"] = from_addr_formatted
        msg["To"] = safe_to
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain=from_domain)

        msg.attach(MIMEText(text_body, "plain", "utf-8"))
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        host = settings.email.smtp_host
        port = settings.email.smtp_port
        user = settings.email.smtp_user
        tls_ctx = ssl.create_default_context()

        try:
            if port == 465:
                with smtplib.SMTP_SSL(host, port, timeout=20, context=tls_ctx) as server:
                    server.login(user, smtp_password)
                    server.sendmail(safe_from_email, [safe_to], msg.as_string())
            else:
                with smtplib.SMTP(host, port, timeout=20) as server:
                    server.ehlo()
                    server.starttls(context=tls_ctx)
                    server.ehlo()
                    server.login(user, smtp_password)
                    server.sendmail(safe_from_email, [safe_to], msg.as_string())

            record.delivered_via_smtp = True
            logger.info("Sent %s HTML email via SMTP to %s", template_type, masked_to)
        except Exception as exc:
            err_detail = (
                f"{type(exc).__name__}(code={exc.smtp_code})"
                if isinstance(exc, smtplib.SMTPResponseException)
                else type(exc).__name__
            )
            logger.error(
                "Failed to send %s email to %s via SMTP: %s",
                template_type,
                masked_to,
                err_detail,
            )
            raise

        return record

    def send_activation_email(
        self,
        *,
        to_email: str,
        username: str,
        full_name: str | None,
        raw_token: str,
        institution: str | None = None,
        lang: str = "vi",
        force_smtp: bool = False,
    ) -> SentEmailMessage:
        """Build and send the Account Activation HTML email."""
        settings = get_settings()
        frontend_url = settings.email.frontend_url.rstrip("/")
        expire_hours = settings.auth.activation_expire_hours
        action_url = f"{frontend_url}/activate-account?token={raw_token}"

        display_name = full_name.strip() if full_name and full_name.strip() else username
        clean_institution = institution.strip() if institution and institution.strip() else None
        is_vi = lang.lower().startswith("vi")

        if is_vi:
            subject = "Kích hoạt tài khoản CITRA"
            preheader = (
                f"Xác nhận địa chỉ email để hoàn tất kích hoạt tài khoản CITRA "
                f"(hiệu lực {expire_hours} giờ)."
            )
            headline = "Kích hoạt tài khoản của bạn"
            greeting = f"Xin chào {display_name},"
            body = "Vui lòng xác nhận địa chỉ email để hoàn tất kích hoạt tài khoản CITRA."
            cta_label = "Kích hoạt tài khoản"
            expiry_note = f"Liên kết có hiệu lực trong {expire_hours} giờ, chỉ dùng một lần."
            meta_rows = [
                _MetaRow("Tài khoản", username),
                _MetaRow("Email", to_email),
            ]
            if clean_institution:
                meta_rows.append(_MetaRow("Đơn vị", clean_institution))
            security_note = (
                "Nếu bạn không yêu cầu tạo hoặc cập nhật tài khoản CITRA, "
                "bạn có thể bỏ qua email này."
            )
            inst_line = f"Đơn vị: {clean_institution}\n" if clean_institution else ""
            text_body = (
                f"{greeting}\n\n"
                f"{body}\n"
                f"{action_url}\n\n"
                f"{expiry_note}\n"
                f"Tài khoản: {username}\n"
                f"Email: {to_email}\n"
                f"{inst_line}\n"
                f"{security_note}\n\n"
                f"— {_BRAND_NAME} ({_BRAND_DOMAIN})"
            )
        else:
            subject = "Activate your CITRA account"
            preheader = (
                f"Confirm your email address to activate your CITRA account "
                f"(valid for {expire_hours} hours)."
            )
            headline = "Activate your account"
            greeting = f"Hello {display_name},"
            body = "Please confirm your email address to complete your CITRA account activation."
            cta_label = "Activate account"
            expiry_note = f"Valid for {expire_hours} hours, single-use only."
            meta_rows = [
                _MetaRow("Username", username),
                _MetaRow("Email", to_email),
            ]
            if clean_institution:
                meta_rows.append(_MetaRow("Institution", clean_institution))
            security_note = (
                "If you did not request a CITRA account or email update, "
                "you can safely ignore this email."
            )
            inst_line = f"Institution: {clean_institution}\n" if clean_institution else ""
            text_body = (
                f"{greeting}\n\n"
                f"{body}\n"
                f"{action_url}\n\n"
                f"{expiry_note}\n"
                f"Username: {username}\n"
                f"Email: {to_email}\n"
                f"{inst_line}\n"
                f"{security_note}\n\n"
                f"— {_BRAND_NAME} ({_BRAND_DOMAIN})"
            )

        html_body = _render_email_shell(
            lang=lang,
            preheader=preheader,
            headline=headline,
            greeting=greeting,
            body=body,
            cta_label=cta_label,
            cta_url=action_url,
            expiry_note=expiry_note,
            meta_rows=meta_rows,
            security_note=security_note,
            show_fallback_url=True,
        )

        return self.send_raw_email(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
            template_type="activation",
            action_url=action_url,
            token=raw_token,
            force_smtp=force_smtp,
        )

    def send_password_reset_email(
        self,
        *,
        to_email: str,
        username: str,
        full_name: str | None,
        raw_token: str,
        lang: str = "vi",
        force_smtp: bool = False,
    ) -> SentEmailMessage:
        """Build and send the Forgot Password / Password Reset HTML email."""
        settings = get_settings()
        frontend_url = settings.email.frontend_url.rstrip("/")
        expire_minutes = settings.auth.reset_expire_minutes
        action_url = f"{frontend_url}/reset-password?token={raw_token}"

        display_name = full_name.strip() if full_name and full_name.strip() else username
        is_vi = lang.lower().startswith("vi")
        timestamp_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

        if is_vi:
            subject = "Đặt lại mật khẩu CITRA"
            preheader = (
                f"Sử dụng liên kết bên trong để đặt lại mật khẩu CITRA "
                f"(hiệu lực {expire_minutes} phút)."
            )
            headline = "Đặt lại mật khẩu"
            greeting = f"Xin chào {display_name},"
            body = (
                "Chúng tôi nhận được yêu cầu đặt lại mật khẩu cho tài khoản của bạn. "
                "Nhấn nút bên dưới để tạo mật khẩu mới."
            )
            cta_label = "Đặt lại mật khẩu"
            expiry_note = (
                f"Liên kết hết hạn sau {expire_minutes} phút và chỉ dùng một lần. "
                "Các phiên đăng nhập cũ sẽ tự động đăng xuất sau khi đổi mật khẩu."
            )
            meta_rows = [
                _MetaRow("Tài khoản", username),
                _MetaRow("Email", to_email),
                _MetaRow("Thời điểm", timestamp_str, tabular_nums=True),
            ]
            security_note = (
                "Nếu bạn không yêu cầu đặt lại mật khẩu, hãy bỏ qua email này — "
                "mật khẩu hiện tại của bạn vẫn an toàn."
            )
            text_body = (
                f"{greeting}\n\n"
                f"{body}\n"
                f"{action_url}\n\n"
                f"{expiry_note}\n"
                f"Tài khoản: {username}\n"
                f"Email: {to_email}\n"
                f"Thời điểm: {timestamp_str}\n\n"
                f"{security_note}\n\n"
                f"— {_BRAND_NAME} ({_BRAND_DOMAIN})"
            )
        else:
            subject = "Reset your CITRA password"
            preheader = (
                f"Use the link inside to reset your CITRA password "
                f"(expires in {expire_minutes} minutes)."
            )
            headline = "Reset your password"
            greeting = f"Hello {display_name},"
            body = (
                "We received a request to reset the password for your account. "
                "Click the button below to choose a new password."
            )
            cta_label = "Reset password"
            expiry_note = (
                f"This link expires in {expire_minutes} minutes and can only be used once. "
                "All existing sessions will be signed out after the change."
            )
            meta_rows = [
                _MetaRow("Username", username),
                _MetaRow("Email", to_email),
                _MetaRow("Requested", timestamp_str, tabular_nums=True),
            ]
            security_note = (
                "If you did not request a password reset, you can safely ignore this email — "
                "your current password remains unchanged."
            )
            text_body = (
                f"{greeting}\n\n"
                f"{body}\n"
                f"{action_url}\n\n"
                f"{expiry_note}\n"
                f"Username: {username}\n"
                f"Email: {to_email}\n"
                f"Requested: {timestamp_str}\n\n"
                f"{security_note}\n\n"
                f"— {_BRAND_NAME} ({_BRAND_DOMAIN})"
            )

        html_body = _render_email_shell(
            lang=lang,
            preheader=preheader,
            headline=headline,
            greeting=greeting,
            body=body,
            cta_label=cta_label,
            cta_url=action_url,
            expiry_note=expiry_note,
            meta_rows=meta_rows,
            security_note=security_note,
            show_fallback_url=True,
        )

        return self.send_raw_email(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
            template_type="password_reset",
            action_url=action_url,
            token=raw_token,
            force_smtp=force_smtp,
        )

    def send_password_changed_email(
        self,
        *,
        to_email: str,
        username: str,
        full_name: str | None,
        lang: str = "vi",
        force_smtp: bool = False,
    ) -> SentEmailMessage:
        """Build and send a security confirmation email after password reset."""
        settings = get_settings()
        frontend_url = settings.email.frontend_url.rstrip("/")
        action_url = f"{frontend_url}/login"
        forgot_url = f"{frontend_url}/forgot-password"
        escaped_forgot_url = _esc(forgot_url)
        display_name = full_name.strip() if full_name and full_name.strip() else username
        is_vi = lang.lower().startswith("vi")
        timestamp_str = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")

        if is_vi:
            subject = "Mật khẩu CITRA của bạn đã được cập nhật"
            preheader = "Mật khẩu tài khoản CITRA của bạn vừa thay đổi thành công."
            headline = "Mật khẩu đã được cập nhật"
            greeting = f"Xin chào {display_name},"
            body = (
                "Mật khẩu tài khoản CITRA của bạn đã được cập nhật thành công. "
                "Tất cả phiên đăng nhập trước đó đã được đăng xuất tự động."
            )
            cta_label = "Đăng nhập vào CITRA"
            meta_rows = [
                _MetaRow("Tài khoản", username),
                _MetaRow("Email", to_email),
                _MetaRow("Thời điểm", timestamp_str, tabular_nums=True),
            ]
            security_callout_html = (
                f'<strong class="email-ink" style="color: {_COLOR_INK};">'
                "Không phải bạn thực hiện?</strong> Vui lòng "
                f'<a href="{escaped_forgot_url}" target="_blank" rel="noopener noreferrer" '
                f'class="inline-link" style="color: {_COLOR_BODY}; text-decoration: underline;">'
                "đặt lại mật khẩu ngay</a> hoặc liên hệ "
                f'<a href="mailto:{_SUPPORT_EMAIL}" class="inline-link" '
                f'style="color: {_COLOR_BODY}; text-decoration: underline;">'
                f"{_SUPPORT_EMAIL}</a>."
            )
            text_body = (
                f"{greeting}\n\n"
                f"{body}\n"
                f"Đăng nhập tại: {action_url}\n\n"
                f"Tài khoản: {username}\n"
                f"Email: {to_email}\n"
                f"Thời điểm: {timestamp_str}\n\n"
                f"Không phải bạn thực hiện? Đặt lại mật khẩu ngay tại {forgot_url} "
                f"hoặc liên hệ {_SUPPORT_EMAIL}.\n\n"
                f"— {_BRAND_NAME} ({_BRAND_DOMAIN})"
            )
        else:
            subject = "Your CITRA password has been updated"
            preheader = "The password for your CITRA account was just updated."
            headline = "Your password has been updated"
            greeting = f"Hello {display_name},"
            body = (
                "The password for your CITRA account has been updated. "
                "All previous active sessions have been signed out automatically."
            )
            cta_label = "Sign in to CITRA"
            meta_rows = [
                _MetaRow("Username", username),
                _MetaRow("Email", to_email),
                _MetaRow("Updated", timestamp_str, tabular_nums=True),
            ]
            security_callout_html = (
                f'<strong class="email-ink" style="color: {_COLOR_INK};">'
                "Didn&#x27;t make this change?</strong> Please "
                f'<a href="{escaped_forgot_url}" target="_blank" rel="noopener noreferrer" '
                f'class="inline-link" style="color: {_COLOR_BODY}; text-decoration: underline;">'
                "reset your password immediately</a> or contact "
                f'<a href="mailto:{_SUPPORT_EMAIL}" class="inline-link" '
                f'style="color: {_COLOR_BODY}; text-decoration: underline;">'
                f"{_SUPPORT_EMAIL}</a>."
            )
            text_body = (
                f"{greeting}\n\n"
                f"{body}\n"
                f"Sign in at: {action_url}\n\n"
                f"Username: {username}\n"
                f"Email: {to_email}\n"
                f"Updated: {timestamp_str}\n\n"
                f"Didn't make this change? Reset your password immediately at {forgot_url} "
                f"or contact {_SUPPORT_EMAIL}.\n\n"
                f"— {_BRAND_NAME} ({_BRAND_DOMAIN})"
            )

        html_body = _render_email_shell(
            lang=lang,
            preheader=preheader,
            headline=headline,
            greeting=greeting,
            body=body,
            cta_label=cta_label,
            cta_url=action_url,
            meta_rows=meta_rows,
            security_callout_html=security_callout_html,
            show_fallback_url=False,
        )

        return self.send_raw_email(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
            template_type="password_changed",
            action_url=action_url,
            force_smtp=force_smtp,
        )

    def send_google_welcome_email(
        self,
        *,
        to_email: str,
        username: str,
        full_name: str | None,
        raw_token: str,
        lang: str = "vi",
        force_smtp: bool = False,
    ) -> SentEmailMessage:
        """Build and send a welcome + initial password setup HTML email for new Google OAuth users."""
        settings = get_settings()
        frontend_url = settings.email.frontend_url.rstrip("/")
        action_url = f"{frontend_url}/reset-password?token={raw_token}"
        display_name = full_name.strip() if full_name and full_name.strip() else username
        is_vi = lang.lower().startswith("vi")

        if is_vi:
            subject = "Chào mừng đến với CITRA"
            preheader = (
                "Tài khoản CITRA của bạn đã sẵn sàng. "
                "Bạn có thể đặt mật khẩu đăng nhập bất kỳ lúc nào."
            )
            headline = "Chào mừng đến với CITRA"
            greeting = f"Xin chào {display_name},"
            body = (
                "Tài khoản CITRA của bạn đã được tạo qua Google. "
                "Nếu muốn đăng nhập thêm bằng email và mật khẩu, "
                "hãy thiết lập mật khẩu bên dưới."
            )
            cta_label = "Thiết lập mật khẩu"
            expiry_note = (
                "Liên kết có hiệu lực trong 24 giờ và chỉ dùng một lần. "
                "Bạn cũng có thể đổi tên đăng nhập lần đầu hoặc đặt mật khẩu "
                "trong Hồ sơ cá nhân."
            )
            meta_rows = [
                _MetaRow("Tài khoản", username),
                _MetaRow("Email", to_email),
            ]
            security_note = "Bạn không bắt buộc phải đặt mật khẩu nếu chỉ đăng nhập bằng Google."
            text_body = (
                f"{greeting}\n\n"
                f"{body}\n"
                f"{action_url}\n\n"
                f"{expiry_note}\n"
                f"Tài khoản: {username}\n"
                f"Email: {to_email}\n\n"
                f"{security_note}\n\n"
                f"— {_BRAND_NAME} ({_BRAND_DOMAIN})"
            )
        else:
            subject = "Welcome to CITRA"
            preheader = (
                "Your CITRA account is ready. "
                "You can set a password anytime to sign in with email."
            )
            headline = "Welcome to CITRA"
            greeting = f"Hello {display_name},"
            body = (
                "Your CITRA account has been created with Google. "
                "If you would also like to sign in with your email and a password, "
                "set one up below."
            )
            cta_label = "Set up password"
            expiry_note = (
                "This link is valid for 24 hours and can only be used once. "
                "You can also customize your username once or set a password anytime in your Profile."
            )
            meta_rows = [
                _MetaRow("Username", username),
                _MetaRow("Email", to_email),
            ]
            security_note = (
                "Setting a password is optional if you prefer to sign in exclusively with Google."
            )
            text_body = (
                f"{greeting}\n\n"
                f"{body}\n"
                f"{action_url}\n\n"
                f"{expiry_note}\n"
                f"Username: {username}\n"
                f"Email: {to_email}\n\n"
                f"{security_note}\n\n"
                f"— {_BRAND_NAME} ({_BRAND_DOMAIN})"
            )

        html_body = _render_email_shell(
            lang=lang,
            preheader=preheader,
            headline=headline,
            greeting=greeting,
            body=body,
            cta_label=cta_label,
            cta_url=action_url,
            expiry_note=expiry_note,
            meta_rows=meta_rows,
            security_note=security_note,
            show_fallback_url=True,
        )

        return self.send_raw_email(
            to_email=to_email,
            subject=subject,
            html_body=html_body,
            text_body=text_body,
            template_type="google_welcome",
            action_url=action_url,
            token=raw_token,
            force_smtp=force_smtp,
        )


_email_service_singleton = EmailService()


def get_email_service() -> EmailService:
    """Return the singleton EmailService instance."""
    return _email_service_singleton
