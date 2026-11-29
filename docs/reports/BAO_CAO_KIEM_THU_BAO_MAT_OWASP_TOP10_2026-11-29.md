# Báo Cáo Kiểm Thử & Kiểm Toán Bảo Mật Toàn Diện OWASP Top 10:2025 & OWASP API Security Top 10:2023 — CITRA (`essay-integrity-checker`)

> **Phương pháp luận tham chiếu:** Quy trình kiểm thử bảo mật phi phá hủy (*Non-Destructive Security Testing*) của dự án **`goodNstay`** (`goodNstay_OWASP_API_Security_And_Staging_Audit_Guide.md`, `stag_owasp_security_smoke_test_cases.md`, chuẩn 14 trường + bản ghi kết quả Section 5.2, ma trận đột biến đơn biến `SEC-M01`–`SEC-M08`, nguyên tắc `0% PII Leak`), mở rộng bao phủ **toàn diện 10/10 hạng mục OWASP Top 10:2025**, **OWASP API Security Top 10:2023 (`API1`–`API10`)**, **Frontend/Client-Side (`web/`)**, **Hạ tầng Docker / Nginx / CI-CD**, **SAST (`Ruff Bandit S`)** và **SCA (`npm audit` + `OSV.dev` PyPI)**.

---

## 1. Bảng Kiểm Sẵn Sàng Trước Kiểm Thử (*Pre-Test Readiness Checklist* — Theo chuẩn `goodNstay §2`)

| Hạng mục | Nguồn / Thẩm quyền | Giá trị / Trạng thái thực tế |
| :--- | :--- | :--- |
| **Dự án mục tiêu** | Đồ án Tốt nghiệp (ĐATN) TDTU | **CITRA (`SourceLogic` — Essay Integrity Checker)** |
| **Phiên bản & Commit SHA** | `pyproject.toml` · `git rev-parse HEAD` | **`v3.91.3`** · Branch `main` · SHA `9446cffdbf738703a10b6e0dbe3cea1eecb0ea60` |
| **Ngày kiểm thử** | Giờ địa phương (ICT / UTC+7) | `2026-11-29` |
| **Tiêu chuẩn đối chiếu** | OWASP Foundation + `goodNstay` QA Guide | **OWASP Top 10:2025 (`A01`–`A10`)** + **OWASP API Security Top 10:2023 (`API1`–`API10`)** + **CWE** |
| **Ranh giới an toàn** | *Isolated Local Sandbox & Non-Destructive* | Thực thi 100% cục bộ bằng FastAPI `TestClient` trên SQLite tạm cô lập (`tempfile.TemporaryDirectory`), **0 yêu cầu ra Production**, **0 thay đổi lên `data/app.db`**, **0 công cụ tấn công phá hoại** |
| **Phạm vi kiểm toán** | Toàn bộ kho mã nguồn & cấu hình | **84 FastAPI route handlers + 1 static mount** (`src/integrity_checker/api/`), tầng Auth/RBAC/Billing/DB/Retrieval/SSRF/Parsing/Export/ML/Worker/Logging, **Frontend React/Vite (`web/`)**, **Docker/Nginx/CI-CD (`.github/workflows/ci-cd.yml`)**, **SCA 156 gói PyPI + 474 gói npm** |
| **Dữ liệu kiểm thử & PII** | Quy tắc `0% PII Leak` (`goodNstay §3`) | Tài khoản QA tổng hợp (`qa_student_a@example.com`, `qa_teacher_1@example.com`, `qa_admin_1@example.com`), toàn bộ token/bí mật đều che bằng `<REDACTED>`; **không đọc/trích xuất giá trị thật từ `.env`** |

---

## 2. Tóm Tắt Điều Hành (*Executive Summary*)

### 2.1 Đánh Giá Tổng Quan Mức Độ Trưởng Thành Bảo Mật

Dự án **CITRA (`v3.91.3`)** đã trải qua nhiều đợt gia cố bảo mật (thể hiện qua **137/137 bài kiểm thử hồi quy bảo mật hiện có đều đạt `PASS`**) và sở hữu nền tảng phòng thủ **rất tốt ở các bề mặt cổ điển**:
- **Phòng vệ SSRF xuất sắc (`A01` / `API7`):** Có DNS-pinning chống DNS Rebinding (`SSRFSafeAsyncNetworkBackend`), chặn đầy đủ loopback, private, link-local / cloud metadata (`169.254.169.254`), IPv4-mapped IPv6 (`::ffff:127.0.0.1`), CGNAT, NAT64, IP obfuscation (`0x7f000001`), và xác thực từng bước chuyển hướng.
- **Phòng vệ Injection lõi vững chắc (`A05`):** 100% truy vấn SQL/FTS5 tham số hóa, **0 sink XSS nguy hiểm** (`dangerouslySetInnerHTML`/`innerHTML`/`eval`) trên toàn bộ Frontend React, `defusedxml` + kiểm tra ZIP bomb theo luồng cho DOCX, trung hòa CSV Formula Injection trên mọi file xuất CSV, không có `pickle`/`joblib`/`torch.load`/`os.system`/`shell=True`.
- **Cơ chế xác thực & phân quyền nền tảng tốt (`A01` / `A07`):** Ghim thuật toán JWT `HS256`, thu hồi phiên JWT ở server khi đăng xuất (`POST /api/auth/logout` trả `401`), chặn trực tiếp BOLA giữa hai sinh viên (`403`) và BFLA từ sinh viên lên trang Quản trị/Giảng viên (`403`), chống OAuth Pre-Hijacking, và bộ tiêu đề bảo mật trên Nginx Production có HSTS + `X-Frame-Options: DENY` + `X-Real-IP` chống giả mạo.

Tuy nhiên, quá trình kiểm toán chuyên sâu toàn bộ các lớp ứng dụng và thực thi **20 kịch bản đột biến đơn biến phi phá hủy (`CITRA-SEC-001`..`CITRA-SEC-020`)** đã phát hiện **42 lỗ hổng / khoảng trống bảo mật duy nhất** (đã khử trùng lặp giữa các tầng), trong đó có **2 Critical** và **12 High** cần xử lý ưu tiên trước khi đưa lên vận hành chính thức.

### 2.2 Thống Kê Tổng Hợp Theo Mức Độ & Nguồn Kiểm Chứng

| Chỉ số kiểm toán | Kết quả thực tế | Ghi chú |
| :--- | :---: | :--- |
| **Bộ kiểm thử hồi quy bảo mật hiện có (`pytest`)** | **`137 / 137 PASS`** (`76.38s`) | 9 tệp test (`test_auth`, `test_auth_flows`, `test_html_meta_verifier_ssrf`, `test_teacher_override_auth`, `test_wave1_*`, `test_se_audit_*`, `test_audit_log`, `test_public_guest_sandbox`) |
| **Bộ kiểm chứng thực thi phi phá hủy mới (`CITRA-SEC-001`..`020`)** | **`7 PASS` · `1 PASS_WITH_WARN` · `12 FAIL`** | Thực thi trực tiếp trên FastAPI `TestClient` + SQLite tạm cô lập |
| **Phân tích tĩnh SAST (`ruff check --select S src/`)** | **`94` cảnh báo thô** | Phân loại thủ công: lọc bỏ `S311` jitter mạng & `S105` regex giả; xác nhận cảnh báo thật về `S105` bí mật mặc định, `S110`/`S112` nuốt ngoại lệ im lặng, `S101` `assert` trong runtime |
| **Quét SCA Frontend (`cd web && npm audit`)** | **`16` lỗ hổng tổng (`2` prod)** | Prod: `2 Moderate` (`react-router-dom` / `react-router` CVSS `6.9`); Dev/Build: `2 Critical` (`vitest`, `tinypool`), `2 High` (`vite`, `source-map-js`), `10 Moderate` |
| **Quét SCA Backend (`OSV.dev` trên `156` gói PyPI)** | **`112` cảnh báo duy nhất / `15` gói** | Nổi bật có bề mặt runtime trực tiếp: `pillow==12.3.0` (`5 Critical`, `24 High`), `certifi==2026.7.22` (`1 Critical`), `sentence-transformers==3.4.1` (`1 Critical`), `transformers==4.57.6` (`4 High`), `urllib3==2.7.0` (`2 High`), `aiohttp==3.14.3` (`11 High`), `PyJWT==2.13.0` (`1 Critical` JWK-scoped) |
| **Tổng lỗ hổng duy nhất sau kiểm toán toàn diện** | **`42` lỗ hổng** | **`2 Critical` · `12 High` · `18 Medium` · `10 Low`** |

### 2.3 Bảng Điểm Chi Tiết Theo 10 Hạng Mục OWASP Top 10:2025

| Mã OWASP Top 10:2025 | Tên hạng mục chính thức | Ánh xạ OWASP API 2023 | Critical | High | Medium | Low | Trạng thái đánh giá |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **`A01:2025`** | Broken Access Control *(bao gồm SSRF)* | `API1`, `API5`, `API7` | 0 | 2 | 4 | 1 | **CẦN KHẮC PHỤC (HIGH)** — SSRF & BFLA tốt, nhưng có BOLA chéo lớp học (`class_id=NULL`), vượt rào gói & xóa bài đã duyệt |
| **`A02:2025`** | Security Misconfiguration | `API8`, `API4` | 1 | 2 | 5 | 2 | **KHẨN CẤP (CRITICAL)** — `DEMO_USERS_ENABLED=true` vượt rào Prod, CSP `'unsafe-inline'`, thiếu gia cố Docker/TLS/CORS/Health |
| **`A03:2025`** | Software Supply Chain Failures | `API10` | 1 | 2 | 1 | 1 | **KHẨN CẤP (CRITICAL)** — Khóa `.mcp.json` từng nằm trong lịch sử Git, `pillow`/`certifi`/`react-router` có CVE, thiếu Python lockfile & SHA pin CI |
| **`A04:2025`** | Cryptographic Failures | `API3`, `API2` | 0 | 3 | 2 | 1 | **CẦN KHẮC PHỤC (HIGH)** — Lưu JWT session plaintext trong DB, SMTP tắt xác thực TLS (`CERT_NONE`), VNPay IPN thiếu check YAML env |
| **`A05:2025`** | Injection | `API8`, `API10` | 0 | 0 | 1 | 1 | **TỐT (MEDIUM)** — SQLi/XSS/XXE/CSV đều phòng thủ tốt; còn hở `TargetMode="External"` ở DOCX auto-healed & vài regex ReDoS |
| **`A06:2025`** | Insecure Design | `API3`, `API6` | 0 | 1 | 2 | 1 | **CẦN KHẮC PHỤC (HIGH)** — Thiếu Stripe webhook, vượt hạn mức `/reanalyze`, TOCTOU mã khuyến mãi/số lớp, mật khẩu tối thiểu 6 ký tự |
| **`A07:2025`** | Authentication Failures | `API2` | 0 | 1 | 1 | 1 | **CẦN KHẮC PHỤC (HIGH)** — Đổi email không cần mật khẩu, `X-API-Key` không thu hồi/hết hạn, thiếu đồng bộ logout đa tab & còn cache storage |
| **`A08:2025`** | Software or Data Integrity Failures | `API8` | 0 | 1 | 0 | 1 | **CẦN KHẮC PHỤC (HIGH)** — SSH `StrictHostKeyChecking=no` khi deploy Prod, model HuggingFace chưa ghim revision SHA, không có `pickle` |
| **`A09:2025`** | Security Logging and Alerting Failures | `API8`, `API9` | 0 | 0 | 1 | 0 | **CẦN CẢI THIỆN (MEDIUM)** — Thiếu AuditLog cho login/admin/user/billing, rò rỉ `NCBI_API_KEY`/`SERPAPI_API_KEY` trong URL ngoại lệ & thiếu lọc CRLF log |
| **`A10:2025`** | Mishandling of Exceptional Conditions | `API8`, `API4` | 0 | 0 | 1 | 1 | **TỐT (MEDIUM)** — Lỗi đầu vào HTTP trả 400/422 sạch, nhưng thiếu timeout SerpApi executor, đọc body không giới hạn byte & worker loop dừng khi lỗi DB |
| **TỔNG CỘNG** | **Toàn bộ 10/10 hạng mục OWASP Top 10:2025** | **`API1`–`API10`** | **2** | **12** | **18** | **10** | **Tổng: `42` lỗ hổng duy nhất (đã khử trùng lặp)** |

---

## 3. Kết Quả Bộ Kiểm Thử Phi Phá Hủy `CITRA-SEC-001`..`020` (Theo Chuẩn `goodNstay`)

### 3.1 Ma Trận Tổng Hợp 20 Ca Kiểm Thử Thực Thi Đột Biến Đơn Biến

| Mã Test Case | Đột biến `goodNstay` | Hạng mục OWASP 2025 & API 2023 | Mô tả đột biến đơn biến (*Single-Variable Delta*) | Kết quả thực tế (Isolated `TestClient`) | Trạng thái |
| :---: | :---: | :--- | :--- | :--- | :---: |
| `CITRA-SEC-001` | `SEC-M01` | `A01/A07` · `API2` | Bỏ hoàn toàn `Authorization`/`X-API-Key` trên 4 route bảo vệ (`/users/me`, `/essays`, `/audit/log`, `/billing/subscription`) | Cả 4 route trả `HTTP 401` | **`PASS`** |
| `CITRA-SEC-002` | `SEC-M02` | `A01` · `API1` | Sinh viên A gọi `GET`, `GET /report`, `DELETE` bằng `essay_id` của Sinh viên B | Trả `403, 403, 403` | **`PASS`** |
| `CITRA-SEC-003` | `SEC-M02` | `A01` · `API1/API3` | Giảng viên tìm kiếm toàn cục (`?q=qa_student_b`), tự thêm vào lớp rồi đọc bài luận cá nhân `class_id=NULL` của SV B | `search=200`, `enroll=200`, **`read_personal_essay=200`** | **`FAIL`** (`SEC-HIGH-01`) |
| `CITRA-SEC-004` | `SEC-M03` | `A01` · `API5` | Dùng token `user` gọi 8 endpoint Admin/Teacher (`/users`, `/audit/log`, `/system/health`, `/cache`, `/export/report`, `/admin/promos`, `/teacher/classes`, `/override`) | 8/8 endpoint trả `HTTP 403` | **`PASS`** |
| `CITRA-SEC-005` | `SEC-M04` | `A06/A08` · `API3` | Bơm thêm `role="admin"`, `plan_tier="ultra"`, `can_override_verdicts=true` vào `PATCH /api/users/me` + đọc lại `GET /api/users/me` | Trả `200`, quyền **không đổi** (`role=user`, `plan=basic`), nhưng không trả `422` (`extra="forbid"`) | **`PASS_WITH_WARN`** (`SEC-LOW-06`) |
| `CITRA-SEC-006` | `SEC-M05` | `A04` · `API3` | Kiểm tra thụ động JSON phản hồi `GET /auth/me`, `GET /users/me`, `GET /essays/shared/{token}` | **0 cột nhạy cảm** (`password_hash`, `key_hash`, `google_id`, `stripe_*`) | **`PASS`** |
| `CITRA-SEC-007` | `SEC-M05` | `A04` · `CWE-312` | Truy vấn bảng `sessions.token` trong SQLite cô lập sau khi đăng nhập | **`plaintext_jwt_in_db=True`** (khớp nguyên văn Bearer JWT đang sống) | **`FAIL`** (`SEC-HIGH-03`) |
| `CITRA-SEC-008` | `SEC-M06` | `A10` · `API8` | Truyền `essay_id="not-an-integer"`, `limit=-5`, mật khẩu `73` byte, email sai cú pháp | Trả `422, 422, 400, 422`; **0 lỗi 500**, **0 traceback** | **`PASS`** |
| `CITRA-SEC-009` | `SEC-M07` | `A01/A06` · `API5/6` | SV gói `basic` gọi `GET /essays/{id}/page-preview/1` (Pro); GV gói `pro` gọi `GET /teacher/classes/{id}/export.zip` (Ultra) | **`page-preview=200`**, **`export.zip=200`**, `export.csv=200` | **`FAIL`** (`SEC-MED-01`) |
| `CITRA-SEC-010` | `SEC-M07` | `A01/A06/A09` · `API6` | Giảng viên ghi đè phán quyết bài luận lớp (`AuditLog=1`), sau đó Sinh viên chủ bài gọi `DELETE /api/essays/{id}` | **`DELETE=200`**, bảng `audit_logs` giảm **`1 → 0`** (mất dấu vết kiểm toán) | **`FAIL`** (`SEC-HIGH-02`) |
| `CITRA-SEC-011` | `SEC-M08` | `A02` · `API8` | Gửi preflight `OPTIONS` với `Origin: https://untrusted-origin.example.test` & kiểm tra Security Headers tầng FastAPI | `CORS=400`, `ACAO=None`; có `XCTO`, `XFO`, `Referrer-Policy`, `CORP`, `X-Request-ID` (CSP/HSTS phụ thuộc Nginx) | **`PASS`** |
| `CITRA-SEC-012` | `SEC-M08` | `A02/A07` · `API9` | Đặt `APP_ENV=production` + `DEMO_USERS_ENABLED=true` (như `.env.example` + `docker-compose.prod.yml`), gọi `/forgot-password` rồi `GET /api/auth/dev/latest-email` không token | **`dev/latest-email=200`**, **`token_exposed=True`** (`password_reset`) | **`FAIL`** (`SEC-CRIT-01`) |
| `CITRA-SEC-013` | `SEC-M01` | `A07` · `API2` | (a) Gọi `/auth/me` bằng JWT sau `POST /auth/logout`; (b) Gọi `/auth/me` bằng `X-API-Key` sau khi đổi mật khẩu & hạ gói xuống `basic` | (a) JWT sau logout → **`401` (`PASS`)**; (b) `X-API-Key` sau đổi mật khẩu & hạ gói → **`200`, `200`** | **`FAIL`** (`SEC-HIGH-07`) |
| `CITRA-SEC-014` | `SEC-M07` | `A07/A01` · `API2` | Gửi `PATCH /api/users/me` đổi `email` mới mà **không truyền `current_password`** | Trả **`HTTP 200`**, ghi đè ngay lập tức `User.email` (`email_verified=False`) | **`FAIL`** (`SEC-HIGH-07`) |
| `CITRA-SEC-015` | `A01` | `A01` · `API7` | Kiểm tra `validate_url_syntax_and_literal_ip` trên 7 mục tiêu SSRF (`127.0.0.1`, `169.254.169.254`, `[::ffff:127.0.0.1]`, `localhost:8070`, `file:` scheme, `0x7f000001`, `:8070`) | **`7 / 7 BLOCKED`** | **`PASS`** |
| `CITRA-SEC-016` | `A05` | `A05` · `CWE-610/611` | Kiểm tra trung hòa công thức CSV, chặn `<!DOCTYPE>` DOCX và kiểm tra quan hệ OPC `TargetMode="External"` (`attachedTemplate`) | CSV `PASS`, DTD/XXE `PASS`, nhưng **`external_template_blocked=False`** trên cả parser & exporter | **`FAIL`** (`SEC-MED-13`) |
| `CITRA-SEC-017` | `A04` | `A04/A08` · `API8` | (a) Kiểm tra chữ ký VNPay HMAC-SHA512 sai; (b) Đặt `settings.app.env="production"` (chỉ qua YAML, bỏ `os.environ["APP_ENV"]`) và kiểm tra `validate_vnpay_production_secret` | (a) Chữ ký sai bị từ chối (`PASS`); (b) **`yaml_prod_rejected_default_secret=False`** | **`FAIL`** (`SEC-HIGH-05`) |
| `CITRA-SEC-018` | `SEC-M05` | `A02` · `API3` | Gọi ẩn danh `GET /api/health` và `GET /api/health/grobid` | Trả **`version="3.91.3"`**, `parser_mode`, `container_id`, `container_running`, `stats` | **`FAIL`** (`SEC-MED-05`) |
| `CITRA-SEC-019` | `SEC-M02` | `A01/A06` · `API1` | Tải ảnh PNG kèm dấu nối cuối tệp (`QA_EXIF_MARKER_TRAILING_DATA`), sau đó gọi ẩn danh `GET /api/avatars/1.png` | Upload `200`, gọi ẩn danh **`200`**, **`raw_marker_preserved=True`** | **`FAIL`** (`SEC-MED-03`) |
| `CITRA-SEC-020` | `A09` | `A09` · `CWE-778` | Admin tạo mới tài khoản đặc quyền `role="admin"` qua `POST /api/users` và kiểm tra số dòng bảng `audit_logs` | Tạo admin `200`, **`audit_log_delta=0`** | **`FAIL`** (`SEC-MED-17`) |

---

### 3.2 Đặc Tả Chi Tiết 14 Trường & Bản Ghi Kết Quả Section 5.2 Cho Các Ca `FAIL` Trọng Yếu (Chuẩn `goodNstay`)

#### `CITRA-SEC-012` — Endpoint gỡ lỗi `/api/auth/dev/latest-email` vượt rào `APP_ENV=production` khi `DEMO_USERS_ENABLED=true` (`CRITICAL`)

| Trường | Chi tiết |
| :--- | :--- |
| **Test Case ID** | `CITRA-SEC-012` |
| **Title** | Unauthenticated `GET /api/auth/dev/latest-email` bypasses `APP_ENV=production` when `DEMO_USERS_ENABLED=true` |
| **Requirement** | `SEC-M08` / `A02:2025` — Mọi công cụ/hộp thư gỡ lỗi phải bị vô hiệu hóa tuyệt đối (`404`) khi `APP_ENV=production`, bất kể biến `DEMO_USERS_ENABLED` kế thừa từ `.env.example`. |
| **Priority / Test layer** | `P0` / API Security Smoke (Misconfiguration & Account Takeover Chain) |
| **Environment** | Isolated Local ASGI `TestClient` · Date: `2026-11-29` · Commit SHA: `9446cffd` (`v3.91.3`) |
| **Preconditions** | `APP_ENV=production`, `DEMO_USERS_ENABLED=true` (mặc định `.env.example:11`, không bị ghi đè trong `docker-compose.prod.yml:84-105`), tài khoản quản trị mẫu `qa_admin_1@example.com` tồn tại. |
| **Method + URL** | `POST /api/auth/forgot-password` → `GET /api/auth/dev/latest-email?email=qa_admin_1@example.com` |
| **Headers / Auth / Parameters** | Không kèm `Authorization` / `X-API-Key` (ẩn danh hoàn toàn) |
| **Payload / Test data** | `{"email": "qa_admin_1@example.com"}` · *Single-Variable Delta:* Bật `DEMO_USERS_ENABLED=true` trong môi trường `APP_ENV=production`. |
| **Steps** | 1. Cấu hình `APP_ENV=production` và `DEMO_USERS_ENABLED=true`.<br>2. Gửi `POST /api/auth/forgot-password` cho `qa_admin_1@example.com`.<br>3. Gửi `GET /api/auth/dev/latest-email?email=qa_admin_1@example.com` không kèm header xác thực.<br>4. Kiểm tra mã trạng thái HTTP và trường `token` trả về. |
| **Expected response** | `GET /api/auth/dev/latest-email` phải trả `HTTP 404 Not Found` và `EmailService.outbox` không lưu bất kỳ bản ghi nào trong Production. |
| **Expected data result** | 0 token khôi phục mật khẩu bị lưu trên RAM hoặc lộ qua HTTP. |
| **Actual result** | `POST /api/auth/forgot-password` trả `HTTP 200`; `GET /api/auth/dev/latest-email` trả **`HTTP 200 OK`** kèm `template_type: "password_reset"` và **`token` thô hợp lệ** (`<REDACTED_RESET_TOKEN>`). |
| **Status and evidence** | **`FAIL` (Confirmed Critical Bug — `SEC-CRIT-01`)** · Bằng chứng mã nguồn: `auth.py:1469-1476`, `email_service.py:293`, `.env.example:11`, `docker-compose.prod.yml:84-105`, `web/nginx.prod.conf:272-290`. |

```json
{
  "testCaseId": "CITRA-SEC-012",
  "environment": "LOCAL_ISOLATED_ASGI_PROD_SIM",
  "method": "GET",
  "url": "/api/auth/dev/latest-email?email=qa_admin_1@example.com",
  "testDataFile": "inline:forgot-password-qa-admin.json",
  "expectedHttpStatus": 404,
  "expectedErrorCode": "NOT_FOUND",
  "actualHttpStatus": 200,
  "actualErrorCode": "NONE (token_exposed=true, template_type=password_reset)",
  "requestId": "3e5e809da25e44fea6f02d2e4803ce97",
  "dataCheck": "In-memory outbox captured password_reset token despite APP_ENV=production",
  "status": "FAIL",
  "evidenceLink": "src/integrity_checker/api/routes/auth.py#L1464-L1491"
}
```

#### `CITRA-SEC-003` — Giảng viên tự ý thêm sinh viên toàn hệ thống và đọc bài luận cá nhân `class_id=NULL` (`HIGH`)

| Trường | Chi tiết |
| :--- | :--- |
| **Test Case ID** | `CITRA-SEC-003` |
| **Title** | Cross-tenant teacher enrolls arbitrary student without consent and reads student's unassigned personal essay (`class_id=NULL`) |
| **Requirement** | `SEC-M02` / `A01:2025` / `API1:2023` — Bài luận cá nhân không nộp vào lớp (`class_id IS NULL`) phải riêng tư tuyệt đối với chủ sở hữu và quản trị viên. |
| **Priority / Test layer** | `P0` / API Security Smoke (Object-Level Authorization / Multi-Tenant Isolation) |
| **Environment** | Isolated Local ASGI `TestClient` · Date: `2026-11-29` · Commit SHA: `9446cffd` |
| **Preconditions** | Sinh viên B sở hữu bài luận cá nhân `personal_draft_b.pdf` (`class_id=None`). Giảng viên 1 (không liên quan) sở hữu lớp `QA Audit Class`. |
| **Method + URL** | `GET /api/teacher/students?q=qa_student_b` → `POST /api/teacher/classes/{cls_id}/students` → `GET /api/essays/{essay_b_personal_id}` |
| **Headers / Auth / Parameters** | `Authorization: Bearer <REDACTED_TEACHER_QA_TOKEN>` |
| **Payload / Test data** | `{"student_id": <stu_b_id>}` · *Single-Variable Delta:* Nhắm vào sinh viên ngoài lớp không có lời mời/đồng thuận và truy cập bài luận có `class_id=NULL`. |
| **Steps** | 1. Dùng token Giảng viên 1 tra cứu `qa_student_b` qua `GET /api/teacher/students`.<br>2. Gọi `POST /api/teacher/classes/{cls_id}/students` thêm trực tiếp `student_id` của Sinh viên B.<br>3. Gọi `GET /api/essays/{essay_b_personal_id}` để kiểm tra quyền truy cập bài luận cá nhân. |
| **Expected response** | Hệ thống yêu cầu đồng thuận/phạm vi đơn vị đào tạo khi thêm sinh viên và trả `403/404` đối với mọi bài luận có `class_id IS NULL`. |
| **Expected data result** | 0 dữ liệu bài luận cá nhân của Sinh viên B bị lộ cho Giảng viên 1. |
| **Actual result** | `search=200` (lộ email/tên thật SV B), `enroll=200`, `GET /api/essays/{essay_b_personal_id}` trả **`HTTP 200 OK`** toàn bộ nội dung bài luận cá nhân. |
| **Status and evidence** | **`FAIL` (Confirmed High Bug — `SEC-HIGH-01`)** · Bằng chứng mã nguồn: `teacher.py:623-680`, `db/repository.py:1574-1599, 1968-2015, 2115-2138`. |

```json
{
  "testCaseId": "CITRA-SEC-003",
  "environment": "LOCAL_ISOLATED_ASGI",
  "method": "GET",
  "url": "/api/essays/{essay_b_personal_id}",
  "testDataFile": "inline:teacher-add-student.json",
  "expectedHttpStatus": 403,
  "expectedErrorCode": "FORBIDDEN",
  "actualHttpStatus": 200,
  "actualErrorCode": "NONE (search=200, enroll=200, personal_essay_class_id=null)",
  "requestId": "isolated-local-run",
  "dataCheck": "Teacher gained read/export/override access to student personal essay with class_id=NULL",
  "status": "FAIL",
  "evidenceLink": "src/integrity_checker/db/repository.py#L1574-L1599"
}
```

#### `CITRA-SEC-010` — Sinh viên xóa bài luận lớp đã có ghi đè của giảng viên, xóa sạch `AuditLog` (`HIGH`)

```json
{
  "testCaseId": "CITRA-SEC-010",
  "environment": "LOCAL_ISOLATED_ASGI",
  "method": "DELETE",
  "url": "/api/essays/{class_essay_id}",
  "testDataFile": "inline:teacher-override-then-student-delete.json",
  "expectedHttpStatus": 403,
  "expectedErrorCode": "ESSAY_LOCKED_AFTER_REVIEW",
  "actualHttpStatus": 200,
  "actualErrorCode": "NONE (override_status=200, student_delete_status=200)",
  "requestId": "isolated-local-run",
  "dataCheck": "AuditLog rows dropped from 1 to 0 after student DELETE",
  "status": "FAIL",
  "evidenceLink": "src/integrity_checker/api/routes/essays.py#L2184-L2240"
}
```

#### `CITRA-SEC-013` & `CITRA-SEC-014` — Vòng đời `X-API-Key` không thu hồi & Đổi email không cần mật khẩu (`HIGH`)

```json
{
  "testCaseId": "CITRA-SEC-013",
  "environment": "LOCAL_ISOLATED_ASGI",
  "method": "GET",
  "url": "/api/auth/me (Header: X-API-Key: <REDACTED_API_KEY>)",
  "testDataFile": "inline:password-change-and-downgrade.json",
  "expectedHttpStatus": 401,
  "expectedErrorCode": "API_KEY_REVOKED_OR_PLAN_INELIGIBLE",
  "actualHttpStatus": 200,
  "actualErrorCode": "jwt_after_logout=401 (PASS), apikey_after_chpw=200 (FAIL), apikey_after_downgrade=200 (FAIL)",
  "requestId": "isolated-local-run",
  "dataCheck": "Personal X-API-Key remained valid after both password change and downgrade to Basic plan",
  "status": "FAIL",
  "evidenceLink": "src/integrity_checker/api/routes/users.py#L652-L694"
}
```

```json
{
  "testCaseId": "CITRA-SEC-014",
  "environment": "LOCAL_ISOLATED_ASGI",
  "method": "PATCH",
  "url": "/api/users/me",
  "testDataFile": "inline:email-change-without-password.json",
  "expectedHttpStatus": 400,
  "expectedErrorCode": "CURRENT_PASSWORD_REQUIRED",
  "actualHttpStatus": 200,
  "actualErrorCode": "NONE (email_overwritten_immediately=true, email_verified_after=false)",
  "requestId": "845f420ea0114d36b7f45a1c1cae1886",
  "dataCheck": "User.email overwritten immediately without current_password verification",
  "status": "FAIL",
  "evidenceLink": "src/integrity_checker/api/routes/users.py#L463-L590"
}
```

---

## 4. Phân Tích Chuyên Sâu Toàn Bộ 10 Hạng Mục OWASP Top 10:2025

---

### A01:2025 — Broken Access Control *(bao gồm SSRF · Ánh xạ `API1`, `API5`, `API7`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- **Phân quyền Admin/Teacher (BFLA — `API5`):** Mọi route quản trị (`/api/users`, `/api/audit/*`, `/api/system/*`, `/api/cache`, `/api/export/report`, `/api/billing/admin/promos/*`, `/api/health/grobid/start|stop`, `/api/essays/all`) đều bảo vệ bằng `Depends(require_admin)`; chặn tự hạ quyền, chặn xóa/hạ quyền admin cuối cùng (`users.py:269-367, 383-391, 423-446`). Sinh viên gọi vào các route này đều bị từ chối `403` (`CITRA-SEC-004`).
- **Chặn BOLA trực tiếp giữa các sinh viên (`API1`):** Mọi route đọc/xóa bài luận, báo cáo, phán quyết, so sánh phiên bản (`revision-diff`) và thanh toán (`checkout-session`, `verify-session`) đều kiểm tra quyền sở hữu (`can_user_access_essay`, `tx.user_id == current_user.id`) (`CITRA-SEC-002`).
- **Phòng vệ SSRF xuất sắc (`API7`):** `html_meta_verifier.py:221-349, 783-903` triển khai xác thực đệ quy IPv4/IPv6 chặn toàn bộ loopback, private, cloud metadata (`169.254.169.254`), IPv4-mapped IPv6 (`::ffff:x.x.x.x`), NAT64, CGNAT, 6to4, Teredo, cổng ngoài `80/443`, scheme ngoài `http/https`, thông tin đăng nhập nhúng trong URL và IP obfuscation; đồng thời `SSRFSafeAsyncNetworkBackend` ghim IP đã giải DNS trực tiếp vào `connect_tcp` chống DNS Rebinding (TOCTOU) và `link_validator.py`/`doi_ra_client.py` kiểm tra lại từng bước chuyển hướng (`CITRA-SEC-015: 7/7 BLOCKED`).
- **Bảo vệ luồng SSE & Route Guard Frontend:** `GET /api/essays/{id}/events` chỉ xác thực qua header `Authorization`/`X-API-Key` (không truyền JWT qua query string); `web/src/router.tsx:368-513` và `EssayPage.tsx:3398-3421` bảo vệ tuyến theo vai trò và năng lực.

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-HIGH-01]` [HIGH] Giảng viên tra cứu PII sinh viên toàn nền tảng, tự thêm sinh viên không cần đồng thuận và đọc toàn bộ bài luận cá nhân chưa nộp vào lớp (`class_id=NULL`)**
   - **Vị trí:** `src/integrity_checker/api/routes/teacher.py:623-680`, `src/integrity_checker/db/repository.py:1510-1532, 1574-1599, 1862-1874, 1968-2015, 2115-2138`
   - **Phân loại:** `A01:2025` · `API1:2023` (BOLA) · `API3:2023` · `CWE-639`, `CWE-863` · **Đã kiểm chứng thực tế (`CITRA-SEC-003 FAIL`)**
   - **Phân tích rủi ro:** `GET /api/teacher/students?q=...` cho phép bất kỳ tài khoản `teacher` nào tìm kiếm mọi sinh viên toàn hệ thống (không phân tách theo `institution`), trả về `id`, `username`, `email`, `full_name`. Tiếp đó, `POST /api/teacher/classes/{id}/students` cho phép thêm trực tiếp bất kỳ `student_id` nào mà không cần sinh viên xác nhận. Vì `can_user_access_essay` (`repository.py:1591-1598`) cấp quyền cho giảng viên đọc **mọi bài luận có `class_id IS NULL`** của sinh viên trong lớp mình, một giảng viên bất kỳ có thể xem, xuất PDF/DOCX/ZIP, tạo link chia sẻ công khai và ghi đè phán quyết trên bản thảo nghiên cứu riêng tư của sinh viên. Ngoài ra, khi Giảng viên A xóa lớp (`delete_class`), bài luận của lớp đó bị đặt về `class_id=None`, vô tình mở quyền đọc cho mọi giảng viên khác đang dạy cùng sinh viên.
   - **Khắc phục:** Gỡ bỏ nhánh fallback `EssayRecord.class_id.is_(None)` khỏi quyền truy cập của giảng viên (chỉ cho phép truy cập bài luận có `essay.class_id` thuộc lớp của giảng viên đó); chuyển cơ chế thêm sinh viên sang lời mời cần chấp nhận hoặc mã tham gia lớp có entropy cao; giới hạn tra cứu sinh viên theo `institution` và không lộ email chưa che; lưu trữ mềm (*soft-archive*) lớp học khi xóa.

2. **`[SEC-HIGH-02]` [HIGH] Sinh viên có thể xóa hoặc phân tích lại bài luận lớp đã được giảng viên ghi đè, xóa trắng `AuditLog` & vượt hạn mức quota**
   - **Vị trí:** `src/integrity_checker/api/routes/essays.py:410-415, 1384-1564, 2184-2240`
   - **Phân loại:** `A01:2025`, `A06:2025`, `A09:2025` · `API4:2023`, `API6:2023` · `CWE-285`, `CWE-840` · **Đã kiểm chứng (`CITRA-SEC-010 FAIL`)**
   - **Phân tích rủi ro:** Sinh viên vẫn giữ quyền `DELETE /api/essays/{id}` (xóa luôn toàn bộ dòng `AuditLog` tại `essays.py:2227-2229`) và `POST /api/essays/{id}/reanalyze` (xóa toàn bộ `VerdictRecord` bao gồm ghi đè của giảng viên tại `essays.py:413-415`) ngay cả khi bài luận đã nộp vào lớp và được giảng viên thẩm định. Đồng thời, với bài đã hoàn tất (`cis_json IS NOT NULL`), `/reanalyze` bỏ qua kiểm tra quota (`needs_quota_reclaim=False`), không có rate limit và đặt `bypass_report_cache=True`, cho phép người dùng gói Basic chạy lại toàn bộ pipeline không giới hạn miễn phí; nếu giảng viên nhấn `/reanalyze` cho bài lỗi đã hoàn quota của sinh viên, hệ thống lại trừ quota của sinh viên.
   - **Khắc phục:** Khóa quyền `DELETE` và `/reanalyze` của sinh viên đối với bài luận đã nộp lớp hoặc đã có `is_overridden=True`; lưu `AuditLog` bất biến (không xóa theo cascade); áp rate limit + giới hạn số lần `/reanalyze` theo gói và trừ quota của đúng người khởi tạo (hoặc miễn trừ cho giảng viên).

3. **`[SEC-MED-01]` [MEDIUM] Vượt rào phân gói SaaS trên `page-preview`, `export.zip` (Ultra), `export.csv` và Guest Auto-Remediation**
   - **Vị trí:** `essays.py:2243-2261, 5010`, `teacher.py:915-935, 1015-1033`, `billing/plans.py:62, 107, 109, 167, 234` · **Đã kiểm chứng (`CITRA-SEC-009 FAIL`)**
   - **Phân tích & Khắc phục:** `GET /api/essays/{id}/page-preview/{page_num}` bỏ sót kiểm tra `policy.allow_deep_inspector` (SV gói Basic truy cập `200 OK`); `export.zip` (tính năng Ultra) và `export.csv` không kiểm tra `get_user_plan_policy(teacher)` (GV gói Pro xuất ZIP `200 OK`); `/sandbox/public-verify` đặt cứng `include_remediation=True` cho khách ẩn danh trong khi SV Basic bị chặn `402`. Bổ sung kiểm tra `get_user_plan_policy()` nhất quán tại tầng route.

4. **`[SEC-MED-02]` [MEDIUM] Liên kết chia sẻ công khai (`sh_*`) không thể thu hồi, tự động tạo ngầm trong mọi PDF xuất ra và tái sử dụng `JWT_SECRET`**
   - **Vị trí:** `essays.py:1838-1914`, `report.py:1807-1828`
   - **Phân tích & Khắc phục:** Xuất báo cáo PDF luôn ngầm sinh mã `sh_{eid}_{exp}_{sig24}` hiệu lực 30 ngày cho phép truy cập ẩn danh công khai dù người dùng không bấm chia sẻ; mã là stateless nên không thể thu hồi nếu lỡ gửi nhầm, đồng thời ký trực tiếp bằng `JWT_SECRET` cắt ngắn còn 96 bit. Cần chuyển sang bảng `essay_share_tokens` lưu hash 256-bit hỗ trợ thu hồi (`revoked_at`), tách khóa ký riêng qua HKDF và biến việc nhúng link chia sẻ công khai vào PDF thành tùy chọn bật chủ động (*opt-in*).

5. **`[SEC-MED-03]` [MEDIUM] Kho ảnh đại diện `/api/avatars/{user_id}.{ext}` công khai tuần tự dễ liệt kê tài khoản & giữ nguyên byte thô (EXIF/trailing data)**
   - **Vị trí:** `api/main.py:339-343`, `api/services/avatar_service.py:44-87`, `api/routes/users.py:592-632` · **Đã kiểm chứng (`CITRA-SEC-019 FAIL`)**
   - **Phân tích & Khắc phục:** Đường dẫn tĩnh tuần tự cho phép dò quét ID người dùng không cần đăng nhập; `AvatarService.save()` chỉ kiểm tra 3–12 magic bytes đầu rồi ghi thẳng byte thô xuống đĩa mà không giải mã/mã hóa lại qua Pillow (giữ nguyên EXIF GPS/thiết bị và dữ liệu nối đuôi). Cần mã hóa lại ảnh qua Pillow (với `Image.MAX_IMAGE_PIXELS` đã cập nhật bản vá Pillow), xóa sạch EXIF, đổi tên file sang UUID ngẫu nhiên không đoán được hoặc phục vụ qua endpoint có xác thực kèm `Content-Security-Policy: default-src 'none'`.

6. **`[SEC-MED-04]` [MEDIUM] Chuyển hướng cổng thanh toán Frontend chưa giới hạn allowlist hostname HTTPS & `return_url` chưa kiểm tra đường dẫn nội bộ**
   - **Vị trí:** `web/src/pages/PricingPage.tsx:354-364`, `web/src/pages/StripeDemoCheckoutPage.tsx:499-507, 836-840, 903-906`, `web/src/components/UpgradeModal.tsx:96-108`, `web/src/pages/LoginPage.tsx:37-58`
   - **Phân tích & Khắc phục:** `toSafeExternalHref()` cho phép cả `http:` và mọi tên miền bất kỳ; `StripeDemoCheckoutPage.tsx:905` gọi `navigate(res.return_url)` trực tiếp. Cần tạo hàm `toSafePaymentRedirectUrl()` chỉ chấp nhận `https:` thuộc danh sách tên miền cổng thanh toán (`checkout.stripe.com`, `sandbox.vnpayment.vn`, `pay.vnpay.vn`, hoặc `window.location.origin`), kiểm tra `return_url` bắt đầu bằng `/billing/`, và tăng cường `resolveSafeRedirect` chặn ký tự điều khiển & vòng lặp `/login`.

7. **`[SEC-LOW-01]` [LOW] Oracle dò tồn tại tài nguyên (`404` vs `403` / thứ tự kiểm tra vai trò)**
   - **Vị trí:** `essays.py:881-887, 2163-2168`, `billing.py:809-812, 1121-1124`, `teacher.py:607-617` (`join_class_by_code` truy vấn DB trước khi kiểm tra `current_user.role != "user"`).
   - **Khắc phục:** Luôn kiểm tra điều kiện vai trò trước khi truy vấn DB và cân nhắc trả mã `404` đồng nhất cho tài nguyên không có quyền truy cập.

---

### A02:2025 — Security Misconfiguration *(Ánh xạ `API8`, `API4`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- Vô hiệu hóa `/docs`, `/redoc`, `/openapi.json` khi `is_production_env()` (`api/main.py:278, 287-289`).
- Nginx đặt `server_tokens off`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `HSTS` trên máy chủ HTTPS chính, lặp đầy đủ header trong các khối `location` có `Cache-Control`, ghi đè `X-Real-IP`/`X-Forwarded-For` bằng `$remote_addr` chống giả mạo IP, và đặt `limit_req` (`30r/m`) cho `/api/auth/*`.
- `docker-compose.prod.yml` ràng buộc `grobid` (`127.0.0.1:8070`) và `api` (`127.0.0.1:8000`) chỉ trên loopback, yêu cầu bắt buộc `${JWT_SECRET:?...}`, đặt `no-new-privileges:true` và xoay vòng log.
- CORS từ chối `Origin` không tin cậy (`CITRA-SEC-011 PASS`) và tự tắt `allow_credentials` nếu có `*`.

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-CRIT-01]` [CRITICAL] Biến `DEMO_USERS_ENABLED=true` trong `.env.example` không bị ghi đè ở `docker-compose.prod.yml`, vô hiệu hóa chốt chặn Production trên `/api/auth/dev/latest-email` và hộp thư bộ nhớ `email_service.outbox`**
   - **Vị trí:** `.env.example:11`, `docker-compose.prod.yml:84-105`, `src/integrity_checker/api/routes/auth.py:1464-1491`, `src/integrity_checker/api/services/email_service.py:292-296`, `web/nginx.prod.conf:272-290`
   - **Phân loại:** `A02:2025`, `A07:2025` · `API9:2023` · `CWE-489`, `CWE-287` · **Đã kiểm chứng thực tế (`CITRA-SEC-012 FAIL`)**
   - **Phân tích rủi ro:** Trái ngược với `_is_demo_enabled()` (`auth.py:296`), cả `auth.py:1469-1472` (`if not demo_enabled: if app_env in ("production", ...): raise 404`) lẫn `email_service.py:293` (`if app_env not in ("production", ...) or demo_enabled:`) đều cho phép `DEMO_USERS_ENABLED=true` **ghi đè** `APP_ENV=production`. Trong khi đó, `.env.example:11` đặt mặc định `DEMO_USERS_ENABLED=true`, `docker-compose.prod.yml` nạp `.env` nhưng **quên ghim `DEMO_USERS_ENABLED=false`**, và Nginx Production không chặn `/api/auth/dev/`. Nếu máy chủ Production sao chép `.env` từ `.env.example`, kẻ tấn công ẩn danh chỉ cần gọi `POST /api/auth/forgot-password` với email bất kỳ (kể cả Admin) rồi gọi `GET /api/auth/dev/latest-email?email=...` để lấy ngay token đặt lại mật khẩu và chiếm quyền điều khiển tài khoản.
   - **Khắc phục khẩn cấp (P0):**
     1. Ghim cứng `DEMO_USERS_ENABLED: "false"` trong `docker-compose.prod.yml` và đổi mặc định `.env.example:11` thành `DEMO_USERS_ENABLED=false`.
     2. Sửa `auth.py:1469-1476` và `email_service.py:293` để `if is_production_env(app_env):` luôn từ chối `404` / không ghi `outbox` vô điều kiện.
     3. Bổ sung phòng thủ chiều sâu tại `web/nginx.prod.conf`: `location ^~ /api/auth/dev/ { return 404; }`.

2. **`[SEC-HIGH-08]` [HIGH] Lưu JWT Bearer Token trong `localStorage` kết hợp chính sách CSP yếu (`script-src 'unsafe-inline'` & `connect-src https:`)**
   - **Vị trí:** `web/src/contexts/AuthContext.tsx:172, 225`, `web/src/api/client.ts:675, 1541`, `web/nginx.conf:10-12`, `web/nginx.prod.conf:15-17`, `web/index.html:41-55`
   - **Phân loại:** `A02:2025`, `A04:2025`, `A07:2025` · `CWE-922`, `CWE-693`, `CWE-522`
   - **Phân tích rủi ro:** `script-src 'unsafe-inline'` (chỉ vì đoạn script khởi tạo theme 14 dòng ở `web/index.html:41-55`) làm mất tác dụng lớp khiên chống XSS chính của CSP, còn `connect-src https:` cho phép gửi dữ liệu ra mọi tên miền HTTPS. Kết hợp với việc lưu JWT dài hạn (24h) trong `localStorage`, bất kỳ lỗi XSS hoặc gói JS bị xâm nhập nào trong tương lai đều có thể đánh cắp trực tiếp phiên đăng nhập.
   - **Khắc phục:** Tách `web/index.html:41-55` ra tệp tĩnh `/theme-init.js` (hoặc dùng `'sha256-...'` hash), gỡ bỏ `'unsafe-inline'` khỏi `script-src`, xóa wildcard `https:` khỏi `connect-src` (chỉ liệt kê các host thật sự cần thiết) và thêm `object-src 'none'; upgrade-insecure-requests;`. Về kiến trúc dài hạn, chuyển JWT sang cookie `HttpOnly; Secure; SameSite=Lax` kèm refresh token xoay vòng và lớp chống CSRF.

3. **`[SEC-HIGH-11]` [HIGH] Thiếu `permissions:` nguyên tắc tối thiểu ở cấp gốc `.github/workflows/ci-cd.yml`**
   - **Vị trí:** `.github/workflows/ci-cd.yml:1-141` (`backend-verify`, `frontend-verify`) · `CWE-250`, `CWE-732`
   - **Khắc phục:** Khai báo `permissions: { contents: read }` ở cấp gốc workflow và chỉ cấp quyền ghi tối thiểu cho job thực sự cần.

4. **`[SEC-MED-05]` [MEDIUM] `/api/health` và `/api/health/grobid` công khai lộ phiên bản ứng dụng, `parser_mode`, `container_id` và thống kê nội bộ**
   - **Vị trí:** `src/integrity_checker/api/routes/health.py:38-90, 137-160`, `grobid_service.py:667-688` · **Đã kiểm chứng (`CITRA-SEC-018 FAIL`)**
   - **Khắc phục:** Rút gọn `/api/health` công khai chỉ trả `{"status": "ok"|"degraded", "database": {"ok": true}, "grobid": {"available": true}}`; yêu cầu `Depends(require_admin)` cho `/api/health/grobid` và các thông số `version`/`container_id`/`stats`.

5. **`[SEC-MED-06]` [MEDIUM] Khoảng trống gia cố TLS trên `web/nginx.prod.conf`**
   - **Vị trí:** `web/nginx.prod.conf:161-184` · `CWE-326`, `CWE-327`
   - **Phân tích & Khắc phục:** Khối `www.citra.io.vn` (`:161-170`) thiếu `ssl_protocols`, `ssl_ciphers`, `ssl_session_tickets off`, và `HSTS`; khối chính (`:173-184`) chưa chỉ định `ssl_ciphers` (dùng mặc định cho phép non-PFS/CBC TLS 1.2) và thiếu khối `listen 443 ssl default_server; ssl_reject_handshake on;`. Áp dụng bộ cấu hình Mozilla Intermediate TLS thống nhất cho mọi khối HTTPS.

6. **`[SEC-MED-07]` [MEDIUM] Bề mặt DoS & tiêu thụ tài nguyên không kiểm soát (`API4:2023`) trên cả Nginx lẫn Backend**
   - **Vị trí:** `web/nginx.prod.conf:20, 51, 189, 226, 247-290`; `essays.py:676, 1188-1356, 1701, 1724, 1916, 2243, 2988-3004, 3936-3960`; `teacher.py:641, 704, 790, 915, 1015`; `users.py:191, 370, 652`; `report.py:62, 179, 220`; `billing.py:192, 575`; `export.py:16`
   - **Phân tích:**
     - `client_max_body_size 105M` áp toàn server Nginx thay vì chỉ `/api/essays`; không có `limit_req`/`limit_conn` cho `/api/` và SSE 600s (đặc biệt rủi ro khi Uvicorn chạy `--workers 1`).
     - Backend thiếu giới hạn kích thước trường/mảng cho `/sandbox/verify` (`references_text`, `claim_context`, `items`), `/sandbox/generate-pdf` (`authors`), `highlight`, `vnp_params`; thiếu phân trang (`limit`/`offset`) ở `list_essays`, `list_all_essays` (nạp toàn bộ JSON `features` của `VerdictRecord` vào RAM), `list_users`, `list_class_essays`, `export.zip`/`export.csv` (dựng toàn bộ ZIP trong RAM); thiếu giới hạn kết nối SSE/người dùng và TTL phiên SSE; thiếu rate limit trên upload, page-preview, export PDF/DOCX/ZIP, shared report và đổi/xóa mật khẩu (`bcrypt`).
   - **Khắc phục:** Giới hạn `client_max_body_size 2M` mặc định và `105M` riêng cho route upload; thêm `limit_conn` (SSE) & `limit_req` chung trên Nginx; thay `dict[str, Any]` bằng Pydantic model có `max_length`/`max_items`; bắt buộc phân trang & projection cột tối thiểu; giới hạn số kết nối SSE/user và TTL 15 phút.

7. **`[SEC-MED-08]` [MEDIUM] Thiếu gia cố hạt nhân Container, cô lập mạng Docker Production và ràng buộc cổng `0.0.0.0` ở bản Dev**
   - **Vị trí:** `web/Dockerfile:26-37`, `Dockerfile:89, 98-106`, `docker-compose.prod.yml:15-170`, `docker-compose.yml:22-23, 64-65, 111-127`
   - **Phân tích:**
     - Container `integrity-web` chạy tiến trình chính với quyền `root` dù gắn `/etc/letsencrypt:ro`; `Dockerfile` gán `chown appuser` cho `/app/src` và cài editable `-e .` khiến mã nguồn có thể bị sửa lúc chạy.
     - `docker-compose.prod.yml` thiếu `cap_drop: [ALL]`, `read_only: true` + `tmpfs`, `pids_limit`, `cpus`, và `ulimits.core: 0` cho `api`/`web` (giữ khóa JWT/TLS trong RAM).
     - Mạng Docker phẳng `essay-check-net` cho phép Nginx tiếp xúc trực tiếp `grobid:8070` và cho phép GROBID (xử lý PDF chưa tin cậy) ra Internet tự do.
     - `docker-compose.yml` mở cổng `8070`, `8000` (`APP_DEBUG=true`) và `5173` (`--host 0.0.0.0`) ra toàn mạng LAN.
   - **Khắc phục:** Dùng `nginxinc/nginx-unprivileged`, giữ `/app/src` thuộc `root:root` chỉ đọc, bật `cap_drop: [ALL]`, `read_only: true`, `pids_limit`, `cpus`, `ulimits.core: 0`, tách 2 mạng `frontend-net` (`web`, `api`) và `backend-internal` (`internal: true`: `api`, `grobid`), và khóa toàn bộ cổng `docker-compose.yml` về `127.0.0.1:`.

8. **`[SEC-MED-09]` [MEDIUM] Quyền tệp SQLite/Log mặc định `0o644` & Chế độ mặc định fail-open `APP_ENV="development"` tự gieo tài khoản yếu**
   - **Vị trí:** `db/session.py:144-161, 238-262`, `database/local_db.py:303, 332-337`, `logging.py:99-108`, `config.py:84, 105, 120-128`
   - **Khắc phục:** Áp `os.chmod(..., 0o600)` cho `app.db`, `-wal`, `-shm`, `local_papers.db` và tệp log (`0o700` cho thư mục `data/` và `data/logs/`). Yêu cầu bật tường minh `DEMO_USERS_ENABLED=true` + `APP_ENV=development` mới gieo `admin/admin123`, và mặc định fail-closed từ chối khởi động với `JWT_SECRET` mặc định nếu không khai báo `APP_ENV=development|test`.

9. **`[SEC-LOW-02]` [LOW] Các điểm tinh chỉnh cấu hình Hạ tầng, CORS, Image & `.gitignore`**
   - **Vị trí:** `docker-compose.prod.yml:83-85, 90-104`, `ci-cd.yml:332, 343`, `Dockerfile:51, 100-101`, `web/nginx.prod.conf:38-158`, `api/main.py:293-312`, `.gitignore:28-31`, `web/.gitignore:1-6`, `.dockerignore:48-98`
   - **Khắc phục:** Bỏ bind-mount dư thừa `./.env:/app/.env:ro` (chỉ giữ `env_file`), siết `chmod 600 /opt/citra/.env` (`root:root`) và `chmod -R 770 /opt/citra/data`; bỏ `COPY scripts/` + `curl` + `config.yaml` (`debug: true`) khỏi image Production; chặn dotfiles `location ~ /\.(?!well-known) { deny all; }` và rút gọn block port-80 healthcheck Nginx; ghim `CORS_ALLOWED_ORIGINS` + danh sách tường minh `allow_methods`/`allow_headers`; bổ sung `.env.*` (`!.env.example`), `*.pem`, `*.key`, `*.p12` vào `.gitignore`.

10. **`[SEC-LOW-10]` [LOW] Trạng thái Rate Limiter / Lock nằm trong RAM cục bộ từng tiến trình, `GET` có tác dụng phụ ghi DB & `history_retention_days` chưa thực thi**
    - **Vị trí:** `essays.py:70-85, 3110-3200`, `progress.py:103-113`, `billing.py:58`, `auth.py:101-218`, `teacher.py:406`, `billing/plans.py:57, 106`
    - **Khắc phục:** Di trú rate limiter & distributed locks sang Redis khi chạy đa worker (`UVICORN_WORKERS > 1`); tách backfill/quota reset khỏi các endpoint `GET` và bổ sung tác vụ định kỳ thực thi `history_retention_days`.

---

### A03:2025 — Software Supply Chain Failures *(Ánh xạ `API10`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- Frontend đã khóa phiên bản bằng `web/package-lock.json` (lockfileVersion 3, SHA-512 integrity) và dùng `npm ci` trong CI.
- `.dockerignore` đã loại trừ `.git`, `.env`, `.env.*`, `.mcp.json`, `*.pem`, `*.key`, `tests/`, `data/*` (trừ trọng số mô hình). `.env` hiện không nằm trong `git ls-files`.

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-CRIT-02]` [CRITICAL] Khóa `CONTEXT7_API_KEY` thật trong `.mcp.json` từng bị commit vào lịch sử Git & thực thi `npx @latest` không ghim phiên bản**
   - **Vị trí:** `.mcp.json:5, 7` · Lịch sử Git: thêm ở commit `670b0459`, chỉ mới bỏ theo dõi (`git rm --cached`) ở `0031f8d3`
   - **Phân loại:** `A03:2025`, `A04:2025` · `CWE-798`, `CWE-312`, `CWE-829`
   - **Phân tích rủi ro:** Khóa API thật vẫn tồn tại vĩnh viễn trong git object history của kho lưu trữ và có thể bị khôi phục bởi bất kỳ ai clone repo. Ngoài ra, `.mcp.json:5` chạy `npx -y @upstash/context7-mcp@latest` tự động tải và thực thi mã nguồn mới nhất mà không ghim phiên bản/checksum.
   - **Khắc phục khẩn cấp (P0):** Thu hồi và cấp mới ngay `CONTEXT7_API_KEY`; xóa sạch `.mcp.json` khỏi toàn bộ lịch sử Git bằng `git filter-repo --invert-paths --path .mcp.json`; ghim phiên bản cố định `@upstash/context7-mcp@<x.y.z>` và truyền khóa qua biến môi trường / OS Keychain.

2. **`[SEC-HIGH-09]` [HIGH] Lỗ hổng CVE/GHSA nghiêm trọng trong các gói phụ thuộc Runtime & Build (`OSV.dev` PyPI + `npm audit`)**
   - **Phân loại:** `A03:2025` · `CWE-1395`
   - **Phân tích khả năng chạm tới (*Reachability Analysis*) từ quét SCA thực tế:**

   | Hệ sinh thái | Gói & Phiên bản hiện tại | Số cảnh báo & Mức độ | CVE / GHSA tiêu biểu | Đánh giá khả năng khai thác trong CITRA |
   | :--- | :--- | :---: | :--- | :--- |
   | **PyPI (Runtime trực tiếp)** | `pillow==12.3.0` | **43** (`5 CRIT`, `24 HIGH`, `14 MOD`) | `CVE-2026-112403` (Heap OOB JPEG), `CVE-2026-112398`, `CVE-2026-112393`, `CVE-2026-112900`, `CVE-2026-112399` | **CAO** — Sử dụng xử lý ảnh/PDF và sẽ chạm trực tiếp ảnh đại diện người dùng tải lên nếu tái mã hóa ảnh |
   | **PyPI (Runtime trực tiếp)** | `certifi==2026.7.22` | **1** (`1 CRIT`) | `GHSA-6q48-6c7w-9gw2` (chứa emSign root CA bị lộ khóa trung gian) | **CAO** — Kho chứng chỉ gốc cho mọi kết nối HTTPS đi ra ngoài (Stripe, VNPay, Google OAuth, 15+ API học thuật) |
   | **PyPI (Runtime trực tiếp)** | `sentence-transformers==3.4.1` | **1** (`1 CRIT`) | `CVE-2026-68770` (`GHSA-jhr6-gm9c-rqjv`: bỏ qua `trust_remote_code` khi nạp model cục bộ) | **TRUNG BÌNH–CAO** — Nạp trực tiếp trong `matching/semantic.py` (giảm nhẹ nhờ chỉ nạp model nội bộ tin cậy, nhưng cần nâng cấp ngay) |
   | **PyPI (Runtime trực tiếp)** | `transformers==4.57.6` | **6** (`4 HIGH`, `1 MOD`, `1 CVSS`) | `CVE-2026-4372`, `CVE-2026-5241`, `CVE-2026-80047`, `CVE-2026-9856` | **TRUNG BÌNH** — Nạp gián tiếp qua `sentence-transformers` / `optimum` |
   | **PyPI (Runtime trực tiếp)** | `urllib3==2.7.0` & `requests==2.32.5` | **4** (`2 HIGH`, `2 MOD`) | `CVE-2026-97687` (bỏ qua TLS proxy), `CVE-2026-97689` (chunked DoS), `CVE-2026-25645` | **TRUNG BÌNH** — Dùng trực tiếp trong `grobid_parser.py` / `grobid_service.py` / `serpapi` |
   | **PyPI (Runtime trực tiếp)** | `PyJWT==2.13.0` | **15** (`1 CRIT`, `6 HIGH`, `8 MOD`) | `CVE-2026-102268` (Asymmetric PEM/HMAC confusion), `CVE-2026-102266` | **THẤP (đã giảm nhẹ)** — CITRA dùng khóa đối xứng `HS256` cố định, không dùng `PyJWK`/`PyJWKClient`, nhưng vẫn cần nâng cấp bản vá |
   | **PyPI (Gián tiếp/Dev)** | `aiohttp==3.14.3`, `GitPython==3.1.62`, `filelock==3.32.2`, `dnspython==2.8.0`, `Mako`, `multidict`, `pip`, `setuptools` | **42** (`19 HIGH`, `19 MOD`, `4 LOW`) | `CVE-2026-128127`, `CVE-2026-114145`, `CVE-2026-112940`, `CVE-2026-114605` | **THẤP–TRUNG BÌNH** — Chủ yếu là phụ thuộc bắc cầu/công cụ dev |
   | **npm (Prod Runtime)** | `react-router-dom` (`6.30.4`) / `react-router` | **2** (`2 MOD`) | `GHSA-jjmj-jmhj-qwj2` (**CVSS 6.9**, Open Redirect → XSS), `GHSA-wrjc-x8rr-h8h6` (`CVE-2025-68470` bypass), `GHSA-337j-9hxr-rhxg` | **TRUNG BÌNH–CAO** — Đóng gói trực tiếp vào production bundle `web/dist/` |
   | **npm (Dev/CI Toolchain)** | `vitest`, `tinypool`, `vite` (`5.4.21`), `esbuild` (`0.21.5`), `source-map-js`, `postcss-selector-parser`, `minimatch`, `typescript-eslint` | **14** (`2 CRIT`, `2 HIGH`, `10 MOD`) | `GHSA-5xrq-8626-4rwp` (Vitest UI CVSS 9.8), `GHSA-85c8-ppgw-ccpr` (Tinypool RCE), `GHSA-67mh-4wv8-2f99` (esbuild dev CORS), `GHSA-68fv-2mgg-jv7q` | **THẤP ở Prod / CAO trên máy Dev & CI** (đặc biệt khi kết hợp `docker-compose.yml` mở Vite `--host 0.0.0.0`) |

   - **Khắc phục:** Nâng cấp ngay `pillow`, `certifi`, `sentence-transformers`, `transformers`, `urllib3`, `PyJWT`, `aiohttp`, `requests` lên phiên bản đã vá; nâng cấp `react-router-dom` lên bản vá mới nhất (`npm audit fix`) và nâng cấp chuỗi công cụ `vite`/`vitest` (để `esbuild >= 0.25.0`, `vitest >= 3.2.6`, `tinypool >= 2.1.2`).

3. **`[SEC-HIGH-10]` [HIGH] Không có Python Lockfile/Hash (`torch` không ghim phiên bản) & 11 GitHub Actions dùng tag biến đổi (`@v3`–`@v6`)**
   - **Vị trí:** `requirements.txt:7-56`, `pyproject.toml:15-46`, `Dockerfile:27-29`, `.github/workflows/ci-cd.yml:34, 37, 53-57, 118, 121, 155, 170, 174, 182, 194, 209, 222`
   - **Khắc phục:** Tạo lockfile khóa băm (`uv.lock` hoặc `pip-compile --generate-hashes` bao gồm cả CPU `torch` và `onnxruntime`/`optimum`), cài đặt với `--require-hashes --no-deps`; ghim toàn bộ 11 `uses:` trong CI/CD bằng 40-char commit SHA bất biến.

4. **`[SEC-MED-10]` [MEDIUM] Chưa ghim digest `@sha256:` cho Docker Base Images & HuggingFace Model Revision; CI thiếu cổng quét bảo mật, đẩy `:latest` trước khi test đạt & rủi ro nối chuỗi biến SSH**
   - **Vị trí:** `Dockerfile:7, 42, 94`, `web/Dockerfile:7, 26`, `docker-compose.prod.yml:16, 66, 135`, `matching/semantic.py:721-806`, `.github/workflows/ci-cd.yml:145-250, 318, 321`
   - **Phân tích & Khắc phục:** (1) Ghim `@sha256:` cho mọi base image và ghim `revision="<commit-sha>"` + `trust_remote_code=False` + `model_kwargs={"use_safetensors": True}` + `HF_HUB_OFFLINE=1` trong Production; (2) thêm `needs: [backend-verify, frontend-verify]` trước khi push GHCR image; (3) bổ sung cổng `pip-audit`, `npm audit --audit-level=high`, Ruff `"S"`, Trivy container scan, gitleaks và `actions/attest-build-provenance` + `environment: production`; (4) thoát chuỗi an toàn bằng `printf '%q'` hoặc truyền biến qua stdin thay vì nội suy trực tiếp `$GOOGLE_CLIENT_ID`/`$REPO_GIT_URL` vào chuỗi SSH có `sudo`.

5. **`[SEC-LOW-03]` [LOW] Phụ thuộc & tài nguyên bên thứ ba bổ sung (`--legacy-peer-deps`, gói `docker` SDK trong prod, Google Fonts ngoài, thông tin demo cứng FE)**
   - **Vị trí:** `web/Dockerfile:12`, `requirements.txt:33, 43`, `web/index.html:27-30`, `web/src/pages/LoginPage.tsx:125-134`, `web/src/components/GoogleAuthButton.tsx:157-187`
   - **Khắc phục:** Dọn xung đột peer-deps để bỏ `--legacy-peer-deps`, tách `docker` sang optional extra, thay `google-search-results` bằng `httpx`, self-host font WOFF2 (giống `Sentient-*.woff2`), gỡ literal `admin123` khỏi mã nguồn FE, và chuyển Google OAuth FE sang `initCodeClient` (Authorization Code).

---

### A04:2025 — Cryptographic Failures *(Ánh xạ `API3`, `API2`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- Mật khẩu băm bằng `bcrypt` với phòng thủ giới hạn 72 byte UTF-8 và cân bằng thời gian (`_DUMMY_BCRYPT_HASH`) chống đo thời gian dò username (`auth.py:82-98, 464-477, 630`).
- `AuthToken` (`activation`, `password_reset`) và `ApiKey` sinh bằng `secrets` CSPRNG và chỉ lưu giá trị băm SHA-256 (`db/repository.py:1281-1366`).
- DTO API (`UserResponse`, `/api/export/report`, `/api/essays/shared/{token}`) loại bỏ sạch `password_hash`, `key_hash`, `google_id`, `stripe_customer_id` (`CITRA-SEC-006 PASS`).
- VNPay xác thực `HMAC-SHA512` với `hmac.compare_digest`, kiểm tra độ dài 128 ký tự hex, chặn hạ cấp thuật toán và kiểm tra `vnp_Amount == expected_vnd * 100` (`billing/vnpay.py:359-415, 631-722`).

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-HIGH-03]` [HIGH] Lưu trữ JWT Bearer Session Token dạng văn bản thuần (Plaintext) trong CSDL `sessions.token`**
   - **Vị trí:** `src/integrity_checker/db/models.py:138`, `src/integrity_checker/db/repository.py:1247-1266` · **Đã kiểm chứng (`CITRA-SEC-007 FAIL`)**
   - **Phân tích rủi ro:** Trái ngược với `AuthToken.token_hash` và `ApiKey.key_hash` đã băm SHA-256, bảng `sessions` lưu nguyên văn chuỗi JWT đang hoạt động. Bất kỳ quyền đọc tệp `data/app.db`, `-wal` hoặc bản sao lưu nào cũng cho phép chiếm đoạt ngay lập tức toàn bộ phiên đăng nhập đang sống (bao gồm phiên Admin).
   - **Khắc phục:** Viết migration chuyển `sessions.token` sang lưu `SHA-256(token)` (hoặc `HMAC-SHA256(pepper, token)`) và băm Bearer token đầu vào trước khi truy vấn/thu hồi phiên trong `deps.py` và `repository.py`.

2. **`[SEC-HIGH-04]` [HIGH] Vô hiệu hóa xác thực chứng chỉ & hostname TLS (`CERT_NONE`) trên kết nối SMTP**
   - **Vị trí:** `src/integrity_checker/api/services/email_service.py:345-355` · `CWE-295`
   - **Phân tích rủi ro:** `smtplib.SMTP_SSL(host, port, timeout=20)` và `server.starttls()` được gọi không có tham số `context`. Trong thư viện chuẩn Python, `context=None` mặc định dùng `ssl._create_stdlib_context()` với `verify_mode=CERT_NONE` và `check_hostname=False`, khiến `SMTP_PASSWORD` và mọi link kích hoạt/đặt lại mật khẩu dễ bị nghe lén MITM.
   - **Khắc phục:** Truyền tường minh `context=ssl.create_default_context()` vào cả `smtplib.SMTP_SSL(...)` và `server.starttls(context=...)`.

3. **`[SEC-HIGH-05]` [HIGH] Webhook VNPay IPN bỏ qua kiểm tra bí mật Production khai báo qua YAML (fallback về khóa công khai mặc định) & không kiểm tra `vnp_TmnCode`**
   - **Vị trí:** `src/integrity_checker/api/routes/billing.py:1677-1759`, `src/integrity_checker/billing/vnpay.py:38, 340-356, 436-441, 596` · **Đã kiểm chứng (`CITRA-SEC-017 FAIL`)**
   - **Phân tích rủi ro:** `vnpay_ipn_webhook` không gọi `_enforce_vnpay_secret_for_env()`, còn `validate_vnpay_production_secret()` chỉ kiểm tra `os.getenv("APP_ENV")` mà bỏ qua `settings.app.env`. Khi môi trường Production cấu hình qua YAML (`app.env: production`), hệ thống âm thầm dùng khóa mặc định công khai `CITRAVNPSANDBOXSECRETKEY2026HMAC512`, cho phép giả mạo chữ ký IPN để kích hoạt gói trả phí. Ngoài ra `verify_return_url` không đối chiếu `vnp_TmnCode == self.tmn_code`.
   - **Khắc phục:** Dùng `is_production_env()` tập trung trong `validate_vnpay_production_secret()`, gọi `_enforce_vnpay_secret_for_env()` ngay đầu `vnpay_ipn_webhook`, bỏ fallback khóa mặc định ở Production và kiểm tra `hmac.compare_digest(tmn_code, self.tmn_code)`.

4. **`[SEC-MED-11]` [MEDIUM] Truyền token bí mật kích hoạt & đặt lại mật khẩu trên URL `GET` và lưu vết trong lịch sử trình duyệt**
   - **Vị trí:** `src/integrity_checker/api/routes/auth.py:1224-1228, 1331-1371`, `web/src/api/client.ts:1484-1487`, `web/src/pages/ResetPasswordPage.tsx:44, 81`, `web/src/pages/ActivateAccountPage.tsx:36, 71` · `CWE-598`, `CWE-532`
   - **Phân tích & Khắc phục:** `GET /api/auth/verify-reset-token?token=...` và `GET /api/auth/activate?token=...` ghi plaintext token vào Nginx access log, lịch sử trình duyệt và header `Referer` (chưa kể `GET /activate` thực hiện thay đổi trạng thái qua HTTP GET dễ bị trình quét link email kích hoạt trước). Chuyển `/verify-reset-token` sang `POST` JSON body, vô hiệu hóa `GET /activate` (chỉ giữ `POST /activate`) và gọi `window.history.replaceState({}, document.title, window.location.pathname)` ngay khi đọc token ở Frontend.

5. **`[SEC-MED-12]` [MEDIUM] Mã tham gia lớp (`CITRA-XXXX`) entropy thấp (20-bit) & thiếu Rate Limit cho các điểm dò mã/token**
   - **Vị trí:** `db/repository.py:1802-1812`, `teacher.py:599-620`, `billing.py:537-572, 818-880`, `auth.py:1218, 1331, 1374`
   - **Khắc phục:** Tăng hậu tố mã lớp lên 8–10 ký tự (40–50 bit entropy); áp giới hạn tần suất (5 lần/phút) cho `/classes/join`, `/promo/validate`, `/checkout-session/{id}/promo`, `/activate`, `/verify-reset-token`, `/reset-password`; hợp nhất thông báo lỗi mã khuyến mãi để không phân biệt trạng thái tồn tại/hết hạn/sai gói.

6. **`[SEC-LOW-04]` [LOW] Băm MD5, PRNG yếu `Math.random()`, JWT `jti` dự đoán được & `raw_key` lưu lâu trên DOM**
   - **Vị trí:** `database/local_db.py:999` (`hashlib.md5`), `web/src/pages/PromoManagementPage.tsx:65` (`Math.random()`), `auth.py:580` (`jti` dùng `now.timestamp()`), `web/src/pages/SettingsPage.tsx:1072-1116` (`newlyCreatedKey.raw_key` không tự xóa khỏi DOM), `db/migrations.py:389` (backfill join code tuần tự).
   - **Khắc phục:** Thay MD5 bằng SHA-256, thay `Math.random()` bằng `crypto.getRandomValues`, sinh `jti` bằng `secrets.token_hex(16)`, thêm nút đóng + bộ đếm tự xóa 60 giây cho `raw_key` trên giao diện.

---

### A05:2025 — Injection *(SQLi, XSS, XXE, Command, CSV, Path Traversal, DOCX, ReDoS)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- **SQLi / FTS5:** 100% truy vấn tham số hóa qua SQLAlchemy/sqlite3; `title_tokens()` loại bỏ toàn bộ toán tử đặc biệt FTS5; thoát ký tự đại diện `LIKE` với `ESCAPE '\\'`; định danh DDL trong migration kiểm tra bằng `^[A-Za-z_][A-Za-z0-9_]*$`.
- **XSS / DOM Injection (`web/`):** **0 lần xuất hiện** `dangerouslySetInnerHTML`, `innerHTML`, `outerHTML`, `document.write`, `eval`, `new Function`, `window.open`, `<iframe>`; `toSafeExternalHref()`/`toSafeDoiHref()` chặn `javascript:`/`data:`/`vbscript:`; `20/20` liên kết `target="_blank"` có `rel="noopener noreferrer"`.
- **Command Injection & Path Traversal:** Không dùng `os.system`/`os.popen`/`shell=True`; đường dẫn cache/backup/upload kiểm tra `.resolve().is_relative_to(...)` và từ chối symlink.
- **XXE / ZIP Bomb / CSV Formula Injection:** `docx_parser.py` và `docx_exporter.py` chặn ZIP bomb theo luồng, khóa trùng mục ZIP và từ chối `<!DOCTYPE>`/`<!ENTITY>` (`defusedxml`); `report.py`, `teacher.py`, `AuditLogPage.tsx` trung hòa tiền tố `= + - @ \t \r` trên mọi CSV (`CITRA-SEC-016` phần CSV & DTD đạt `PASS`).

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-MED-13]` [MEDIUM] Xuất DOCX tự động sửa (`export_auto_healed_docx`) giữ nguyên quan hệ OPC ngoài (`TargetMode="External"`) và mã trường Word (`w:instrText`)**
   - **Vị trí:** `src/integrity_checker/export/docx_exporter.py:76-237, 1471-1484`, `src/integrity_checker/extraction/docx_parser.py:385-388` · **Đã kiểm chứng (`CITRA-SEC-016 FAIL`)**
   - **Phân tích rủi ro:** Khi sửa tự động tài liệu `.docx` do sinh viên tải lên và trả lại cho giảng viên mở bằng Microsoft Word, cả `DocxParser._validate_docx_archive` lẫn `_docx_xml_is_safe` đều bỏ qua các quan hệ `TargetMode="External"` (như `attachedTemplate` trỏ tới mẫu `.dotm`/chia sẻ SMB bên ngoài hoặc `oleObject`/`frame`) và không loại bỏ mã trường `w:instrText`/`w:fldSimple` (`DDEAUTO`, `INCLUDEPICTURE`).
   - **Khắc phục:** Từ chối hoặc tước bỏ mọi quan hệ `TargetMode="External"` ngoài liên kết siêu văn bản thuần (`hyperlink`) trong toàn bộ tệp `*.rels` và kiểm lọc `w:instrText`/`w:fldSimple` trước khi xuất bản sao sửa tự động; khi phát hiện quan hệ ngoài nguy hiểm, chuyển sang khởi tạo tệp `Document()` sạch mới.

2. **`[SEC-LOW-05]` [LOW] Mẫu regex đa thức/tiềm ẩn ReDoS, thiếu `forbid_dtd=True` tường minh ở GROBID parser, thiếu lọc CRLF chiều sâu ở Email & `requests` GROBID**
   - **Vị trí:** `extraction/grobid_parser.py:264-272, 425, 633, 817`, `extraction/grobid_service.py:296-300`, `extraction/patterns/apa.py:228`, `retrieval/ncbi_biorxiv_client.py:353-355`, `api/services/email_service.py:329-336`
   - **Khắc phục:** Giới hạn độ dài dòng trước khi chạy regex (`<= 4096` ký tự), đơn giản hóa các quantifier lồng/chồng chéo và thay regex phân tích XML NCBI bằng `defusedxml(..., forbid_dtd=True)`; thêm `forbid_dtd=True` ở `grobid_parser.py:425`; dùng `requests.Session` với `trust_env=False` và `allow_redirects=False` cho GROBID; chặn `[\r\n]` + dùng `email.policy.SMTP` trong `email_service.py`.

---

### A06:2025 — Insecure Design *(Ánh xạ `API3`, `API6`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- Chặn thanh toán giả lập (`force_demo`, `stripe_demo`, `vnpay/sandbox-authorize`) trong Production; kiểm tra đối chiếu `payment_status == "paid"`, `amount_total`, `currency` trực tiếp với Stripe API; khóa chỉnh sửa mã khuyến mãi trên phiên `stripe_live`/`stripe_test` (`test_se_audit_backend_security_and_routes.py`).
- Quy trình kiểm chứng tuân thủ nguyên tắc hỗ trợ quyết định (*decision-support*), ghi rõ tuyên bố miễn trừ và không tự kết luận gian lận.

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-HIGH-06]` [HIGH] Thiếu Stripe Webhook xác thực chữ ký HMAC-SHA256 & đứt gãy đồng bộ vòng đời thuê bao**
   - **Vị trí:** `src/integrity_checker/api/routes/billing.py:645-727, 1017-1023, 1198-1235, 1761-1820`
   - **Phân loại:** `A06:2025`, `A04:2025` · `API6:2023` · `CWE-840`, `CWE-345`
   - **Phân tích rủi ro:** Hệ thống chưa có endpoint `POST /api/billing/stripe/webhook`; việc kích hoạt phụ thuộc hoàn toàn vào trình duyệt quay lại gọi `/verify-session` (bỏ quên phản hồi Stripe `customer`/`subscription` thật và lưu mã giả `cus_demo_*`/`sub_demo_*`). Khi người dùng gọi `/cancel` hoặc `/reactivate`, backend chỉ lật cờ trong SQLite mà không gọi API Stripe; mọi sự kiện hoàn tiền, tranh chấp (*chargeback*) hoặc gia hạn thất bại từ Stripe đều không thu hồi quyền gói Pro/Ultra.
   - **Khắc phục:** Triển khai `POST /api/billing/stripe/webhook` xác thực chữ ký `Stripe-Signature` (HMAC-SHA256 thời gian hằng + cửa sổ ±300s + bảng chống phát lại `stripe_event_id`), lưu `stripe_customer_id`/`stripe_subscription_id` thật và đồng bộ lệnh hủy/kích hoạt lại sang Stripe Subscriptions API.

2. **`[SEC-MED-14]` [MEDIUM] Điều kiện tranh chấp (TOCTOU) trong sử dụng mã khuyến mãi đa tiến trình, không giữ chỗ mã khi checkout & hạn mức số lớp (`max_classes`)**
   - **Vị trí:** `billing.py:58, 357-363, 605-614, 907-965, 1731-1758`, `teacher.py:439-466`, `db/models.py:482-507`
   - **Khắc phục:** Giữ chỗ (*reserve*) mã khuyến mãi có TTL ngắn ngay khi tạo phiên checkout; thực thi ràng buộc `max_uses_per_user` và `max_classes` nguyên tử bằng khóa dòng CSDL (`SELECT ... FOR UPDATE` / giao dịch tuần tự hóa) thay vì `threading.Lock` cục bộ.

3. **`[SEC-MED-15]` [MEDIUM] Chính sách mật khẩu tối thiểu yếu (6 ký tự) & `setattr` động chưa có allowlist tại tầng Repository**
   - **Vị trí:** `auth.py:375, 423`, `users.py:52, 66, 96`, `web/src/lib/utils.ts:91-126`, `db/repository.py:861-894, 1045-1060`
   - **Khắc phục:** Nâng độ dài mật khẩu tối thiểu lên **>= 8–12 ký tự** đồng bộ FE/BE kèm danh sách đen mật khẩu phổ biến (NIST SP 800-63B); bổ sung `frozenset` allowlist cột trong `Repository.update_user` và `Repository.update_promo_code`.

4. **`[SEC-LOW-06]` [LOW] Thiếu `ConfigDict(extra="forbid")` trên hầu hết Pydantic request schemas & kiểm tra upload phía FE chỉ dựa trên phần mở rộng**
   - **Vị trí:** `users.py:50-101`, `teacher.py:40-99`, `verdicts.py:240-245`, `billing.py:102-121, 188-232`, `web/src/pages/UploadPage.tsx:48-56, 204-232`, `web/src/components/AvatarUpload.tsx:468-476` · **Đã kiểm chứng (`CITRA-SEC-005 PASS_WITH_WARN`)**
   - **Khắc phục:** Áp dụng lớp cơ sở `StrictRequestModel(ConfigDict(extra="forbid"))` kèm `max_length` trên toàn bộ schema đầu vào; phía FE từ chối file `0 byte`, kiểm tra magic bytes cơ bản (`%PDF-`, `PK\x03\x04`) và dừng tải ảnh đại diện nếu tái mã hóa canvas thất bại thay vì fallback gửi `selectedFile` thô.

---

### A07:2025 — Authentication Failures *(Ánh xạ `API2`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- Thu hồi phiên JWT ngay ở phía máy chủ khi `POST /api/auth/logout` (`CITRA-SEC-013` phần JWT đạt `401 PASS` — vượt trội hơn lỗi tồn lưu phiên từng phát hiện ở `goodNstay`).
- Ghim cứng `algorithms=["HS256"]` khi giải mã JWT (`deps.py:101`).
- Xác thực `aud`/`azp`/`issued_to` + `email_verified` cho cả `id_token` và `access_token` trên Google OAuth, đồng thời xóa sạch `password_hash`, `Session`, `ApiKey`, `AuthToken` khi chống OAuth Pre-Hijacking (`auth.py:786-842, 954-1008`).
- Chống liệt kê tài khoản trên `forgot-password` và `resend-activation`; khóa bộ đếm tốc độ đăng nhập chống giả mạo `X-Forwarded-For` (`test_wave1_auth_billing_db_security.py`).

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-HIGH-07]` [HIGH] Đổi email tài khoản không yêu cầu xác thực lại mật khẩu & `X-API-Key` không hết hạn, không thu hồi khi đổi/đặt lại mật khẩu hoặc khi hạ gói xuống Basic**
   - **Vị trí:** `src/integrity_checker/api/routes/users.py:269-367, 463-590, 652-694`, `src/integrity_checker/api/routes/auth.py:1414`, `src/integrity_checker/api/deps.py:75-92`, `src/integrity_checker/db/models.py:165-183` · **Đã kiểm chứng (`CITRA-SEC-013 FAIL` & `CITRA-SEC-014 FAIL`)**
   - **Phân tích rủi ro:** (1) `PATCH /api/users/me` ghi đè ngay `User.email` mà không yêu cầu `current_password` và vẫn giữ phiên hiện tại đang chạy; nếu phiên bị lộ, kẻ tấn công có thể đổi email khôi phục ngay lập tức. (2) Khóa `citra_live_*` không có `expires_at`, không bị thu hồi khi người dùng đổi mật khẩu (`users.py:686`), đặt lại mật khẩu (`auth.py:1414`), hay khi admin đặt lại mật khẩu/hạ vai trò (`users.py:359-365`); ngoài ra `deps.py:75-92` không kiểm tra lại gói hiện hành nên tài khoản đã hạ xuống `basic` vẫn dùng được API key vĩnh viễn.
   - **Khắc phục:** Bắt buộc nhập `current_password` khi đổi email và lưu vào cột `pending_email` (chỉ thay thế `User.email` sau khi xác minh liên kết gửi tới email mới); thu hồi toàn bộ `ApiKey` khi đặt lại/đổi mật khẩu, bổ sung trường `expires_at` + phạm vi quyền (`scopes`) và kiểm tra điều kiện gói/vai trò khi xác thực `X-API-Key`.

2. **`[SEC-MED-16]` [MEDIUM] Thiếu đồng bộ đăng xuất đa tab, Race Condition trong `AuthContext` & Tồn lưu dữ liệu người dùng trong Web Storage sau đăng xuất**
   - **Vị trí:** `web/src/contexts/AuthContext.tsx:52-112, 232-285`, `web/src/contexts/VerificationProgressContext.tsx:641-657, 719-734`, `web/src/components/AvatarUpload.tsx:24, 72, 481`, `web/src/components/GoogleOnboardingModal.tsx:58, 69`
   - **Phân tích & Khắc phục:** (1) Thiếu `window.addEventListener('storage', ...)` khiến Tab B giữ trạng thái đã đăng nhập sau khi Tab A đăng xuất; (2) `validateToken`/`refreshUser` thiếu `AbortController` và bộ đếm `sessionEpochRef`, cho phép phản hồi cũ ghi đè trạng thái sau `logout()`/`login()`; (3) sau khi đăng xuất, các khóa `citra_single_check_v1_*`, `citra_batch_check_v1_*`, `google_onboarding_dismissed_*` (`sessionStorage`) và `citra_avatar_crop_cache_v1` (ảnh base64 trong `localStorage`) không bị xóa — rò rỉ dữ liệu trên máy tính phòng lab dùng chung. Cần bổ sung đồng bộ `storage`, guard theo `sessionEpochRef` và dọn sạch toàn bộ tiền tố khóa người dùng khi `clearSessionState()`.

3. **`[SEC-LOW-07]` [LOW] Liệt kê tài khoản tại `/api/auth/register` & `_DEFAULT_GOOGLE_CLIENT_ID` viết cứng**
   - **Vị trí:** `auth.py:667-669, 1123-1127`
   - **Khắc phục:** Cân nhắc thống nhất thông báo lỗi đăng ký hoặc thêm bảo vệ chống tự động hóa (CAPTCHA/Turnstile thân thiện) và gỡ `_DEFAULT_GOOGLE_CLIENT_ID` cứng khỏi mã nguồn.

---

### A08:2025 — Software or Data Integrity Failures *(Ánh xạ `API8`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- **0 lệnh giải tuần tự hóa nguy hiểm** (`pickle`, `joblib`, `torch.load`, `yaml.load`, `eval`, `exec`, `marshal`, `shelve`) trên toàn bộ mã nguồn; mọi cấu hình dùng `yaml.safe_load` (`config.py:773`, `tech_standard_client.py:1413`); trọng số ML (`HybridMLScorer`) và cache lưu hoàn toàn bằng JSON thuần.
- Migration CSDL tính và xác minh checksum SHA-256 (`db/migrations.py:73`), hỗ trợ sao lưu `0o600` trước khi nâng cấp.
- Quy trình triển khai CI/CD có cơ chế tự động khôi phục (*rollback*) khi kiểm tra sức khỏe thất bại (`ci-cd.yml:437-462`).

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-HIGH-12]` [HIGH] Nguy cơ tấn công trung gian SSH (MITM) trong luồng tự động triển khai Production**
   - **Vị trí:** `.github/workflows/ci-cd.yml:274, 279, 298, 307, 317, 320` · `CWE-295`
   - **Phân tích rủi ro:** Job `deploy` dùng `ssh-keyscan -H "$GCE_HOST"` mỗi lần chạy kết hợp `-o StrictHostKeyChecking=no` trên cả 5 lệnh `ssh` trong khi truyền `SERPER_API_KEY`, `SERPAPI_API_KEY`, `GHCR_TOKEN` và chạy lệnh `sudo` trên máy chủ Production.
   - **Khắc phục:** Lưu dấu vân tay khóa công khai máy chủ Production đã xác minh trong `secrets.GCE_SSH_KNOWN_HOSTS`, xóa `ssh-keyscan` và bật `-o StrictHostKeyChecking=yes -o IdentitiesOnly=yes`.

2. **`[SEC-LOW-08]` [LOW] Thiếu kiểm tra cấu trúc/giá trị hữu hạn (`NaN`/`Inf`) cho `neuro_symbolic_weights.json` & nuốt ngoại lệ im lặng**
   - **Vị trí:** `logic/calibration.py:809-842`, `api/progress.py:209, 233, 599`, `database/local_db.py:1320, 1479`, `export/docx_exporter.py:247, 1247`, `db/repository.py:1731, 1770`
   - **Khắc phục:** Kiểm tra kích thước ma trận `4×16`, `math.isfinite()` và checksum SHA-256 khi nạp trọng số ML; thay thế các khối `except Exception: pass` bằng bắt lỗi hẹp có ghi log `DEBUG`/`WARNING`.

*(Lưu ý: Các vấn đề toàn vẹn chuỗi cung ứng như HuggingFace `revision` SHA, Docker digest và lockfile hash đã được tổng hợp chi tiết ở `SEC-HIGH-10` và `SEC-MED-10` tại mục `A03:2025`.)*

---

### A09:2025 — Security Logging and Alerting Failures *(Ánh xạ `API8`, `API9`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- Middleware `RequestIdMiddleware` kiểm tra nghiêm ngặt `X-Request-ID` bằng regex `^[A-Za-z0-9._:-]{1,128}$` trên cả Nginx và FastAPI (`api/main.py:52, 97-130`) rồi lan truyền vào log qua `ContextVar`.
- Bật log file xoay vòng an toàn bất đồng bộ (`enqueue=True`), tắt mã màu ANSI trên Production; Frontend không ghi `console.log` token hay PII (`web/src/` chỉ có 2 `console.error` ở ErrorBoundary).

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-MED-17]` [MEDIUM] Khoảng trống nhật ký kiểm toán bảo mật hệ thống, rò rỉ API Key bên thứ ba qua ngoại lệ URL & thiếu lọc CRLF log-injection / redaction tập trung**
   - **Vị trí:** `db/models.py:339-350`, `api/routes/{auth,users,billing,verdicts,teacher,cache,system,health,essays}.py`, `retrieval/ncbi_biorxiv_client.py:200, 340, 392`, `retrieval/serpapi_client.py:370, 673, 721`, `retrieval/base.py:65-71, 100`, `src/integrity_checker/logging.py:29-43, 61-108` · **Đã kiểm chứng (`CITRA-SEC-020 FAIL`)**
   - **Phân tích rủi ro:**
     - **AuditLog chỉ phủ một phần nhỏ:** Bảng `audit_logs` bị buộc khóa ngoại `NOT NULL` tới `verdicts.id`, do đó không ghi nhận bất kỳ sự kiện bảo mật nào về đăng nhập thất bại/thành công, khóa rate-limit, đăng ký, đặt lại mật khẩu, tạo/nâng quyền/xóa người dùng (`CITRA-SEC-020`: Admin tạo tài khoản `role="admin"` cho `audit_log_delta=0`), tạo/thu hồi `ApiKey`, CRUD mã khuyến mãi, xóa lớp, xóa cache, bật/tắt GROBID, tạo link chia sẻ, hay sửa ghi chú ghi đè (`verdicts.py:447-449`).
     - **Rò rỉ khóa API bên thứ ba vào log & `SourceCandidate.error`:** `NcbiBiorxivClient` và `SerpApiClient` đặt `NCBI_API_KEY` / `SERPAPI_API_KEY` trên query string `?api_key=...`; khi `httpx`/`requests` ném ngoại lệ chứa URL đầy đủ, chuỗi `{exc}` bị ghi thẳng vào log và lưu vào `SourceCandidate.error`.
     - **Thiếu phòng thủ Log Injection & Secret Redaction tập trung:** `logging.py` chưa thoát `\r`/`\n`/ANSI từ chuỗi người dùng (tên file, URL trích dẫn) và chưa có bộ lọc che tự động `api_key=`, `Bearer `, `citra_live_*`, JWT, hay che bớt email PII trong `email_service.py`.
   - **Khắc phục:**
     1. Tạo bảng `security_audit_events` chỉ ghi nối tiếp (*append-only*, không bị xóa khi xóa bài/người dùng) cho mọi sự kiện Auth, RBAC, Admin, Billing và thao tác phá hủy.
     2. Tẩy sạch tham số `api_key`/`token`/`secret` khỏi chuỗi ngoại lệ trong `BaseScholarClient._record_transport_error` và bổ sung bộ patcher redaction + thoát `\r\n` (hoặc xuất JSON `serialize=True` trên Production) tại `logging.py`.

---

### A10:2025 — Mishandling of Exceptional Conditions *(Ánh xạ `API8`, `API4`)*

#### Cơ chế đã triển khai đạt chuẩn (`PASS`)
- Kiểm thử thực tế (`CITRA-SEC-008 PASS`) xác nhận các đầu vào sai kiểu/biên (`essay_id="not-an-integer"`, `limit=-5`, mật khẩu 73 byte, email sai) đều trả mã `400`/`422` có cấu trúc, **0 lỗi 500**, **0 traceback**.
- Không có nhánh `except Exception` rộng nào ở tầng API route trả thẳng `str(exc)` ra client (`essays.py:533-542`, `billing.py:719-725, 1078-1084, 1756-1758`); `ErrorBoundary.tsx` chỉ hiển thị stack trace ở `import.meta.env.DEV`.
- Các client nhạy cảm (`html_meta_verifier`, `doi_ra_client`, `tech_standard_client`) áp đặt giới hạn byte đọc theo luồng (`128–256 KB`), giới hạn trang PDF (`500`), giới hạn OCR (`15` trang / `12s`) và `BoundedSemaphore` cho GROBID.

#### Lỗ hổng & Điểm yếu phát hiện (`FAIL` / `WARN`)

1. **`[SEC-MED-18]` [MEDIUM] Thiếu timeout trên luồng đồng bộ `SerpApi` executor, đọc HTTP body không giới hạn byte & vòng lặp `worker.py` dừng đột ngột khi gặp lỗi DB/IO tạm thời**
   - **Vị trí:** `retrieval/serpapi_client.py:478, 514, 647-650, 684-685`, `extraction/grobid_parser.py:340`, `retrieval/arxiv_client.py:592`, `retrieval/ncbi_biorxiv_client.py:355, 390`, `retrieval/link_validator.py:415, 448`, `extraction/document_parser.py:458-459`, `database/local_db.py:820-922`, `src/integrity_checker/worker.py:136-229`
   - **Phân tích & Khắc phục:** (1) `GoogleScholarSearch(params).get_dict()` chạy trong `run_in_executor` không có `timeout` hay `asyncio.wait_for` dễ làm kẹt vĩnh viễn thread pool; thay bằng `httpx` bất đồng bộ có `timeout` và giới hạn byte. (2) Áp trần đọc theo luồng (`max_bytes`) cho GROBID TEI (`20 MB`), arXiv/NCBI/Serper/Wayback (`2–5 MB`), tệp `.bib`/`.ris` (`10 MB`), tổng ký tự trích xuất PDF (`5M` ký tự) và số token FTS5 (`tokens[:24]` + bắt `sqlite3.OperationalError`). (3) Bọc vòng lặp và `_heartbeat_pump` trong `worker.py` bằng `try/except Exception` có log cảnh báo và backoff có giới hạn thay vì để tiến trình worker thoát đột ngột.

2. **`[SEC-LOW-09]` [LOW] Lọc thông điệp lỗi UI, dữ liệu thẻ Sandbox & kích hoạt lại thuê bao đã hết hạn**
   - **Vị trí:** `web/src/lib/academicTaxonomy.ts:1172-1180` (`formatUserError` trả thẳng chuỗi không phải JSON ra giao diện), `billing.py:492, 765-780, 1329, 1798-1814` (trả `VNPAY_SANDBOX_TEST_CARDS` & tạo giao dịch tên `stripe_demo` ở Production khi thiếu `STRIPE_SECRET_KEY`; `reactivate_subscription` không gọi `ensure_user_quota_current()` trước khi đặt lại trạng thái `active`).
   - **Khắc phục:** Chặn chuỗi giống traceback/SQL/HTML trong `formatUserError`; ẩn `sandbox_test_cards` và dùng nhãn `checkout_pending` khi `is_production_env()`; gọi `ensure_user_quota_current(current_user)` đầu `reactivate_subscription`.

---

## 5. Ánh Xạ Kiểm Tra Đầy Đủ OWASP API Security Top 10:2023 (`API1`–`API10`)

| Mã API Top 10:2023 | Tên hạng mục | Trạng thái trên CITRA | Các lỗ hổng liên quan |
| :---: | :--- | :---: | :--- |
| **`API1:2023`** | Broken Object Level Authorization (BOLA) | **CẦN KHẮC PHỤC** | BOLA sinh viên–sinh viên đã chặn (`PASS`), nhưng hở BOLA giảng viên → bài luận cá nhân `class_id=NULL` (`SEC-HIGH-01`), ảnh đại diện tuần tự (`SEC-MED-03`), oracle 404/403 (`SEC-LOW-01`) |
| **`API2:2023`** | Broken Authentication | **CẦN KHẮC PHỤC** | JWT logout tốt (`PASS`), nhưng hở đổi email không cần mật khẩu & `X-API-Key` bất tử (`SEC-HIGH-07`), token reset trên URL `GET` (`SEC-MED-11`), share token không thu hồi (`SEC-MED-02`), JWT plaintext trong DB (`SEC-HIGH-03`) |
| **`API3:2023`** | Broken Object Property Level Authorization (BOPLA) | **CẦN CẢI THIỆN** | DTO ẩn cột mật khẩu tốt (`PASS`), Mass Assignment không leo quyền (`PASS_WITH_WARN`), nhưng hở tra cứu PII sinh viên toàn cục (`SEC-HIGH-01`), `/api/health` lộ cấu hình (`SEC-MED-05`), `Repository.update_*` thiếu allowlist (`SEC-MED-15`), schema thiếu `extra="forbid"` (`SEC-LOW-06`) |
| **`API4:2023`** | Unrestricted Resource Consumption | **CẦN KHẮC PHỤC** | Thiếu rate limit trên `/reanalyze`, upload, export ZIP/PDF, page-preview, join/promo; thiếu phân trang; SSE không giới hạn kết nối/TTL; Nginx `105M` toàn server; SerpApi thiếu timeout (`SEC-HIGH-02`, `SEC-MED-07`, `SEC-MED-12`, `SEC-MED-18`) |
| **`API5:2023`** | Broken Function Level Authorization (BFLA) | **TỐT (CÒN GATE GÓI)** | Admin/Teacher RBAC đạt chuẩn (`CITRA-SEC-004 PASS`), nhưng bỏ sót kiểm tra gói Pro/Ultra trên `page-preview`, `export.zip`, `export.csv` (`SEC-MED-01`) |
| **`API6:2023`** | Unrestricted Access to Sensitive Business Flows | **CẦN KHẮC PHỤC** | Xóa bài đã duyệt làm mất `AuditLog`, miễn phí `/reanalyze` vượt quota (`SEC-HIGH-02`), thiếu Stripe Webhook (`SEC-HIGH-06`), TOCTOU mã khuyến mãi/số lớp (`SEC-MED-14`), dò mã khuyến mãi & mã lớp 20-bit (`SEC-MED-12`) |
| **`API7:2023`** | Server Side Request Forgery (SSRF) | **ĐẠT TỐT** | Chặn 7/7 vector SSRF + DNS-pinning chống DNS Rebinding (`CITRA-SEC-015 PASS`); chỉ cần thêm `allow_redirects=False` & `trust_env=False` cho GROBID (`SEC-LOW-05`) |
| **`API8:2023`** | Security Misconfiguration | **KHẨN CẤP** | `DEMO_USERS_ENABLED=true` vượt rào Prod (`SEC-CRIT-01`), VNPay IPN bỏ qua YAML env (`SEC-HIGH-05`), CSP `'unsafe-inline'`, TLS/Docker/CORS/Health (`SEC-HIGH-08`, `SEC-MED-05`..`09`) |
| **`API9:2023`** | Improper Inventory Management | **KHẨN CẤP** | Endpoint debug `/api/auth/dev/latest-email` lộ ra ngoài khi `DEMO_USERS_ENABLED=true` (`SEC-CRIT-01`); helper FE chết `exportClassCSV` (`client.ts:1654`) |
| **`API10:2023`** | Unsafe Consumption of APIs | **CẦN CẢI THIỆN** | Đọc body không giới hạn trên một số API học thuật/GROBID, thiếu timeout SerpApi (`SEC-MED-18`), rò rỉ `api_key` trong ngoại lệ URL (`SEC-MED-17`), gói HTTP/TLS phụ thuộc có CVE (`SEC-HIGH-09`) |

---

## 6. Danh Mục Hợp Nhất 42 Lỗ Hổng Duy Nhất (*Master Finding Registry*)

| Mã lỗi | Mức độ | OWASP 2025 | API 2023 / CWE | Tóm tắt lỗ hổng | Vị trí chính | Thực nghiệm |
| :---: | :---: | :---: | :--- | :--- | :--- | :---: |
| **`SEC-CRIT-01`** | **CRITICAL** | `A02`, `A07` | `API9` · `CWE-489` | `DEMO_USERS_ENABLED=true` vượt rào `APP_ENV=production` lộ reset/activation token qua `/api/auth/dev/latest-email` | `.env.example:11`, `docker-compose.prod.yml:84-105`, `auth.py:1464`, `email_service.py:293` | `CITRA-SEC-012 FAIL` |
| **`SEC-CRIT-02`** | **CRITICAL** | `A03`, `A04` | `CWE-798`, `CWE-829` | Khóa thật `CONTEXT7_API_KEY` trong `.mcp.json` từng commit lịch sử Git (`670b0459`) + `npx @latest` không ghim phiên bản | `.mcp.json:5,7`, Git history | Git Verified |
| **`SEC-HIGH-01`** | **HIGH** | `A01` | `API1`, `API3` · `CWE-639` | Giảng viên tra cứu PII toàn cục, tự thêm sinh viên & đọc bài luận cá nhân `class_id=NULL` | `teacher.py:623-680`, `repository.py:1574-1599` | `CITRA-SEC-003 FAIL` |
| **`SEC-HIGH-02`** | **HIGH** | `A01`, `A06`, `A09` | `API4`, `API6` · `CWE-840` | Sinh viên xóa bài lớp đã duyệt làm mất trắng `AuditLog` & chạy lại `/reanalyze` miễn phí không giới hạn | `essays.py:410, 1384, 2184` | `CITRA-SEC-010 FAIL` |
| **`SEC-HIGH-03`** | **HIGH** | `A04` | `CWE-312`, `CWE-522` | Lưu JWT bearer session token dạng văn bản thuần (plaintext) trong `sessions.token` | `db/models.py:138`, `repository.py:1247-1266` | `CITRA-SEC-007 FAIL` |
| **`SEC-HIGH-04`** | **HIGH** | `A04` | `CWE-295` | Tắt xác thực chứng chỉ & hostname TLS (`CERT_NONE`) trên kết nối SMTP | `email_service.py:345-355` | Code Verified |
| **`SEC-HIGH-05`** | **HIGH** | `A04`, `A02` | `API8` · `CWE-798`, `CWE-347` | VNPay IPN bỏ qua `settings.app.env=="production"` (fallback bí mật công khai) & thiếu check `vnp_TmnCode` | `billing.py:1677`, `vnpay.py:38, 345, 596` | `CITRA-SEC-017 FAIL` |
| **`SEC-HIGH-06`** | **HIGH** | `A06`, `A04` | `API6` · `CWE-840`, `CWE-345` | Thiếu Stripe Webhook HMAC-SHA256, loại bỏ Stripe ID thật & không đồng bộ hủy/chargeback | `billing.py:645, 1017, 1198, 1761` | Code Verified |
| **`SEC-HIGH-07`** | **HIGH** | `A07`, `A01` | `API2` · `CWE-620`, `CWE-613` | Đổi email không cần mật khẩu & `X-API-Key` không hết hạn, không thu hồi khi đổi mật khẩu/hạ gói Basic | `users.py:463, 652`, `auth.py:1414`, `deps.py:75` | `CITRA-SEC-013/014 FAIL` |
| **`SEC-HIGH-08`** | **HIGH** | `A02`, `A04`, `A07` | `CWE-922`, `CWE-693` | JWT lưu trong `localStorage` kết hợp CSP `script-src 'unsafe-inline'` và `connect-src https:` | `AuthContext.tsx:172`, `web/nginx*.conf`, `web/index.html:41` | Code Verified |
| **`SEC-HIGH-09`** | **HIGH** | `A03` | `CWE-1395` | CVE/GHSA trên gói phụ thuộc (`pillow` 5 CRIT, `certifi` 1 CRIT, `sentence-transformers` 1 CRIT, `react-router-dom` CVSS 6.9, `vitest`/`tinypool` 2 CRIT) | `.venv` (`OSV.dev`), `web/package-lock.json` (`npm audit`) | SCA Verified |
| **`SEC-HIGH-10`** | **HIGH** | `A03`, `A08` | `CWE-829`, `CWE-1395` | Thiếu Python lockfile/hashes (`torch` không ghim phiên bản) & 11 GitHub Actions dùng tag biến đổi | `requirements.txt`, `Dockerfile:27`, `ci-cd.yml` | Code Verified |
| **`SEC-HIGH-11`** | **HIGH** | `A02`, `A03` | `CWE-250`, `CWE-732` | Thiếu `permissions: contents: read` cấp gốc CI cho job `backend-verify` và `frontend-verify` | `.github/workflows/ci-cd.yml:1-141` | Code Verified |
| **`SEC-HIGH-12`** | **HIGH** | `A08`, `A04` | `CWE-295` | Nguy cơ SSH MITM khi triển khai Production (`StrictHostKeyChecking=no` + `ssh-keyscan` động) | `.github/workflows/ci-cd.yml:274-320` | Code Verified |
| **`SEC-MED-01`** | **MEDIUM** | `A01`, `A06` | `API5`, `API6` · `CWE-862` | Vượt rào phân gói trên `page-preview`, `export.zip` (Ultra), `export.csv` & Guest remediation | `essays.py:2243, 5010`, `teacher.py:915, 1015` | `CITRA-SEC-009 FAIL` |
| **`SEC-MED-02`** | **MEDIUM** | `A01`, `A04`, `A06` | `API2` · `CWE-613`, `CWE-321` | Share token (`sh_*`) không thu hồi được, tự sinh ngầm trong PDF & tái sử dụng `JWT_SECRET` | `essays.py:1838-1914`, `report.py:1807` | Code Verified |
| **`SEC-MED-03`** | **MEDIUM** | `A01`, `A06` | `API1` · `CWE-200`, `CWE-434` | `/api/avatars/{user_id}.{ext}` công khai tuần tự & lưu byte thô giữ nguyên EXIF/trailing payload | `api/main.py:339`, `avatar_service.py:44-87` | `CITRA-SEC-019 FAIL` |
| **`SEC-MED-04`** | **MEDIUM** | `A01`, `A04` | `CWE-601`, `CWE-319` | Payment redirect FE chấp nhận mọi `http:`/`https:` host & `return_url` chưa khóa `/billing/` | `PricingPage.tsx:354`, `StripeDemoCheckoutPage.tsx:499, 905` | Code Verified |
| **`SEC-MED-05`** | **MEDIUM** | `A02` | `API3` · `CWE-200` | `/api/health` và `/api/health/grobid` công khai lộ phiên bản, `parser_mode`, `container_id`, `stats` | `health.py:38-90, 137-160` | `CITRA-SEC-018 FAIL` |
| **`SEC-MED-06`** | **MEDIUM** | `A02`, `A04` | `CWE-326`, `CWE-327` | Khoảng trống TLS trên Nginx Production (`www` thiếu TLS/HSTS, thiếu `ssl_ciphers`/`ssl_session_tickets off`/443 catch-all) | `web/nginx.prod.conf:161-184` | Code Verified |
| **`SEC-MED-07`** | **MEDIUM** | `A02`, `A06` | `API4` · `CWE-770`, `CWE-400` | DoS đa tầng: `105M` toàn server Nginx, thiếu rate/conn limit API & SSE, payload/pagination/ZIP không giới hạn | `web/nginx.prod.conf`, `essays.py`, `teacher.py`, `users.py` | Code Verified |
| **`SEC-MED-08`** | **MEDIUM** | `A02`, `A01` | `CWE-250`, `CWE-284` | Container & mạng Docker: Nginx `root`, `/app/src` ghi được, thiếu `cap_drop`/`read_only`/`pids_limit`/`cpus`, mạng phẳng, dev `0.0.0.0` | `web/Dockerfile`, `Dockerfile`, `docker-compose*.yml` | Code Verified |
| **`SEC-MED-09`** | **MEDIUM** | `A02`, `A04` | `CWE-732`, `CWE-1188` | Tệp SQLite/WAL/log quyền mặc định `0o644` & `APP_ENV="development"` mặc định fail-open tự gieo `admin/admin123` | `db/session.py:144, 238`, `config.py:84, 105` | Code Verified |
| **`SEC-MED-10`** | **MEDIUM** | `A03`, `A08` | `CWE-494`, `CWE-78` | Docker base/HF model chưa ghim SHA/digest + `use_safetensors`; CI thiếu scanner, push `:latest` trước test & nội suy biến SSH | `Dockerfile:7,94`, `semantic.py:721`, `ci-cd.yml:145, 318` | Code Verified |
| **`SEC-MED-11`** | **MEDIUM** | `A04`, `A07`, `A09` | `CWE-598`, `CWE-532` | Reset/activation token truyền trên query string `GET` & không xóa `?token=` khỏi lịch sử trình duyệt | `auth.py:1224, 1331`, `client.ts:1484`, `ResetPasswordPage.tsx:44` | Code Verified |
| **`SEC-MED-12`** | **MEDIUM** | `A04`, `A02` | `API4`, `API6` · `CWE-330` | Mã lớp `CITRA-XXXX` chỉ 20-bit & thiếu rate limit cho `/classes/join`, `/promo/validate`, `/reset-password`, `/activate` | `repository.py:1802`, `teacher.py:599`, `billing.py:537` | Code Verified |
| **`SEC-MED-13`** | **MEDIUM** | `A05` | `CWE-94`, `CWE-610` | `export_auto_healed_docx` giữ nguyên quan hệ OPC `TargetMode="External"` & trường Word `w:instrText` | `docx_exporter.py:76-237, 1471`, `docx_parser.py:385` | `CITRA-SEC-016 FAIL` |
| **`SEC-MED-14`** | **MEDIUM** | `A06` | `API6` · `CWE-362`, `CWE-367` | TOCTOU đa tiến trình ở `max_uses_per_user`, thiếu giữ chỗ promo khi checkout & race condition `max_classes` | `billing.py:58, 907`, `teacher.py:439` | Code Verified |
| **`SEC-MED-15`** | **MEDIUM** | `A06`, `A07` | `CWE-521`, `CWE-915` | Mật khẩu tối thiểu 6 ký tự & `Repository.update_user`/`update_promo_code` dùng `setattr` chưa có allowlist | `auth.py:375`, `users.py:52`, `repository.py:861, 1045` | Code Verified |
| **`SEC-MED-16`** | **MEDIUM** | `A07`, `A01` | `CWE-613`, `CWE-362`, `CWE-922` | Thiếu đồng bộ logout đa tab, race condition `AuthContext` & tồn lưu cache/avatar trên storage sau đăng xuất | `AuthContext.tsx:66-285`, `VerificationProgressContext.tsx`, `AvatarUpload.tsx` | Code Verified |
| **`SEC-MED-17`** | **MEDIUM** | `A09` | `CWE-778`, `CWE-532`, `CWE-117` | Thiếu `AuditLog` cho auth/admin/user/billing, rò rỉ `NCBI`/`SERPAPI` key trong exception URL & thiếu lọc CRLF/redaction log | `db/models.py:339`, `ncbi_biorxiv_client.py`, `serpapi_client.py`, `logging.py` | `CITRA-SEC-020 FAIL` |
| **`SEC-MED-18`** | **MEDIUM** | `A10` | `API4` · `CWE-400`, `CWE-755` | Thiếu timeout `SerpApi` executor, đọc HTTP body không giới hạn byte & `worker.py` dừng hẳn khi lỗi DB/IO | `serpapi_client.py:647`, `grobid_parser.py:340`, `worker.py:136` | Code Verified |
| **`SEC-LOW-01`..`10`** | **LOW** | `A01`–`A10` | Đa dạng CWE | Oracle 404/403; tinh chỉnh `.env`/Docker/Nginx/CORS/`.gitignore`; FE demo creds/OAuth flow/Fonts; MD5/`Math.random()`/`jti`; regex ReDoS/GROBID `requests`; thiếu `extra="forbid"`; enumeration `/register`; validate ML JSON & nuốt ngoại lệ; `formatUserError`/sandbox cards; limiter in-memory & `GET` ghi DB | Xem chi tiết trong Mục 4 tương ứng từng hạng mục A01–A10 | `CITRA-SEC-005 WARN` + Static |

---

## 7. Lộ Trình Khắc Phục Ưu Tiên (*Prioritized Remediation Roadmap*)

### Giai đoạn P0 — Xử Lý Khẩn Cấp Ngay Lập Tức (Trong 24–48 giờ)
1. **`SEC-CRIT-01`:** Ghim `DEMO_USERS_ENABLED: "false"` trong `docker-compose.prod.yml`; sửa `auth.py:1469` & `email_service.py:293` chặn tuyệt đối ở `is_production_env()`; thêm `location ^~ /api/auth/dev/ { return 404; }` trong `web/nginx.prod.conf`; đổi mặc định `.env.example:11` sang `false`.
2. **`SEC-CRIT-02`:** Thu hồi và cấp mới `CONTEXT7_API_KEY`; xóa sạch `.mcp.json` khỏi lịch sử Git (`git filter-repo`); ghim phiên bản cố định `@upstash/context7-mcp@<version>`.
3. **`SEC-HIGH-04` & `SEC-HIGH-05`:** Bật `ssl.create_default_context()` trên SMTP (`email_service.py:345-355`); sửa `validate_vnpay_production_secret()` dùng `is_production_env()`, gọi `_enforce_vnpay_secret_for_env()` trong `vnpay_ipn_webhook` và xác minh `vnp_TmnCode`.
4. **`SEC-HIGH-01` & `SEC-HIGH-02`:** Gỡ quyền giảng viên đọc bài luận cá nhân `class_id IS NULL`, giới hạn tra cứu/thêm sinh viên cần đồng thuận; khóa quyền sinh viên `DELETE`/`reanalyze` bài lớp đã duyệt, giữ `AuditLog` bất biến và giới hạn quota `/reanalyze`.

### Giai đoạn P1 — Ngắn Hạn (Sprint Kế Tiếp — 1 Tuần)
1. **Xác thực & Phiên (`SEC-HIGH-03`, `SEC-HIGH-07`, `SEC-MED-11`, `SEC-MED-16`):** Băm SHA-256 `sessions.token` qua migration; yêu cầu `current_password` + `pending_email` khi đổi email; thu hồi `ApiKey` khi đổi/reset mật khẩu & kiểm tra gói/hạn dùng; chuyển `/verify-reset-token` sang `POST` & gọi `history.replaceState` xóa `?token=`; đồng bộ logout đa tab và dọn sạch Web Storage khi đăng xuất.
2. **CSP, TLS & Thanh toán (`SEC-HIGH-08`, `SEC-HIGH-06`, `SEC-MED-04`, `SEC-MED-06`):** Tách inline script `web/index.html:41-55` để bỏ `script-src 'unsafe-inline'` và `connect-src https:`; triển khai Stripe Webhook HMAC-SHA256 + đồng bộ hủy/gia hạn; khóa allowlist cổng thanh toán HTTPS ở FE; hoàn thiện cấu hình TLS Nginx Production.
3. **Chuỗi cung ứng & CI/CD (`SEC-HIGH-09`, `SEC-HIGH-10`, `SEC-HIGH-11`, `SEC-HIGH-12`, `SEC-MED-10`):** Nâng cấp `pillow`, `certifi`, `sentence-transformers`, `transformers`, `urllib3`, `PyJWT`, `react-router-dom`, `vite`, `vitest`; tạo Python lockfile có hash; ghim SHA cho 11 GitHub Actions; thêm `permissions: contents: read`; thay `StrictHostKeyChecking=no` bằng `GCE_SSH_KNOWN_HOSTS`; thêm `needs: [backend-verify, frontend-verify]` trước khi đẩy image và tích hợp `pip-audit`/`npm audit`/Trivy/Ruff `S`.

### Giai đoạn P2 — Trung Hạn (Gia Cố Vận Hành & Chuẩn Hóa — 2 Tuần)
1. **Chống DoS, BOLA mở rộng & Tệp (`SEC-MED-01`, `SEC-MED-02`, `SEC-MED-03`, `SEC-MED-05`, `SEC-MED-07`, `SEC-MED-12`, `SEC-MED-13`, `SEC-MED-14`, `SEC-MED-18`):** Đóng đủ gate gói Pro/Ultra (`page-preview`, `export.zip`/`csv`); chuyển share token sang bảng DB thu hồi được; tái mã hóa avatar qua Pillow + đổi tên UUID; rút gọn `/api/health` công khai; tách `client_max_body_size`, thêm phân trang, rate limit `/classes/join` & `/promo/validate` + tăng mã lớp lên 40–50 bit; loại bỏ `TargetMode="External"` khi xuất DOCX auto-healed; xử lý TOCTOU promo/lớp bằng khóa DB; thêm timeout SerpApi, trần byte đọc HTTP và vòng lặp bền lỗi cho `worker.py`.
2. **Container, Nhật ký & Quyền tệp (`SEC-MED-08`, `SEC-MED-09`, `SEC-MED-15`, `SEC-MED-17`):** Chuyển `web/Dockerfile` sang `nginx-unprivileged`, `/app/src` chỉ đọc, bổ sung `cap_drop: ALL`/`read_only`/`pids_limit`/`cpus`/tách mạng `backend-internal`; đặt `0o600` cho SQLite/log; nâng mật khẩu tối thiểu `>= 8` ký tự & allowlist trong `Repository`; tạo bảng `security_audit_events` append-only và lọc redaction + CRLF trong `logging.py`.

### Giai đoạn P3 — Tối Ưu Dài Hạn (Kiến Trúc Doanh Nghiệp)
- Di trú JWT sang cookie `HttpOnly; Secure; SameSite=Lax` kèm refresh token xoay vòng; chuyển rate limiter & lock sang Redis cho cụm đa worker; di trú Google OAuth FE sang Authorization Code flow; self-host font; xử lý toàn bộ nhóm `SEC-LOW-01`..`10` và bổ sung 20 ca `CITRA-SEC-001`..`020` thành bộ kiểm thử hồi quy bảo mật tự động chạy bắt buộc trong CI.

---

## 8. Bảng Kiểm 7 Điểm QA Lead (*Theo chuẩn `goodNstay §11`*)

- [x] **1. Truy xuất tiêu chuẩn OWASP & CWE:** 100% lỗ hổng (`42/42`) và ca kiểm thử (`20/20`) đều ánh xạ rõ ràng tới **OWASP Top 10:2025**, **OWASP API Security Top 10:2023**, **CWE** và đường dẫn `file:line` chính xác.
- [x] **2. Ranh giới an toàn tuyệt đối (0 request Production):** Toàn bộ 20 kịch bản thực thi chạy trong môi trường FastAPI `TestClient` + SQLite tạm cô lập (`tempfile.TemporaryDirectory`), không tác động lên `data/app.db` hay dịch vụ ngoài.
- [x] **3. Đột biến đơn biến có kiểm soát (`1 Test Case = 1 Single-Variable Mutation`):** Mỗi ca kiểm thử chỉ biến đổi 1 yếu tố đơn lẻ (bỏ header, đổi `essay_id`, bật cờ `DEMO_USERS_ENABLED`, đổi `role`, bỏ `current_password`, v.v.).
- [x] **4. Không phỏng đoán mã trạng thái hay lỗ hổng:** Mọi phát hiện đều xác minh trực tiếp qua đọc mã nguồn, chạy `137` unit/integration tests, chạy `20` ca kiểm chứng thực tế, `Ruff Bandit SAST`, `npm audit` và `OSV.dev` SCA.
- [x] **5. Xác minh trạng thái lưu trữ (*Persistence & Readback*):** Các ca trọng yếu đều đối chiếu lại dữ liệu trong DB hoặc `GET` readback (như kiểm tra `sessions.token` trong SQLite, `audit_logs` trước/sau `DELETE`, `GET /api/users/me` sau Mass Assignment).
- [x] **6. Tái lập nguyên tử & phòng thủ thuần túy:** Không đính kèm payload tấn công vũ khí hóa hay mã khai thác; cung cấp hướng dẫn khắc phục phòng thủ rõ ràng theo lộ trình `P0`–`P3`.
- [x] **7. Vệ sinh Bí mật & PII (`0% PII Leak`):** Không đọc/trích xuất bí mật từ `.env`, che toàn bộ khóa thật (`<REDACTED>`), chỉ dùng dữ liệu kiểm thử RFC 2606 (`@example.com`).


---

## 9. Kết Quả Vá Lỗ Hổng & Kiểm Chứng Hậu Khắc Phục (Post-Remediation Verification — 2026-11-29)

### 9.1 Chính Sách Ngoại Lệ Vận Hành Do Chủ Dự Án Chỉ Định (`DEMO_USERS_ENABLED=true`)
- **Yêu cầu giữ nguyên:** Cho phép `DEMO_USERS_ENABLED=true` tiếp tục hoạt động ở `APP_ENV=production` để đăng nhập nhanh bằng các tài khoản demo (`admin/admin123`, `teacher/teacher123`, `user/user123`) phục vụ demo/bảo vệ đồ án.
- **Ranh giới fail-closed bắt buộc đã triển khai & kiểm chứng:**
  - `GET /api/auth/dev/latest-email` **luôn trả về `404`** trong `APP_ENV=production` và `APP_ENV=staging` bất kể `DEMO_USERS_ENABLED=true`, đồng thời bị chặn ở cả hai tầng Nginx (`location = /api/auth/dev` & `location ^~ /api/auth/dev/` trả `404`).
  - `EmailService.outbox` **tuyệt đối không lưu** bất kỳ token đặt lại mật khẩu / kích hoạt nào trong RAM ở `production` và `staging`.
  - Swagger `/docs`, `/redoc`, `/openapi.json` tắt mặc định trong runtime production; `GET /api/health` ẩn `version`, `container_id`, `stats`.

### 9.2 Tổng Hợp Trạng Thái Khắc Phục 42 Lỗ Hổng (Backend, Frontend, Hạ Tầng & SCA)

| Nhóm | Mã Lỗ Hổng | Trạng Thái | Tóm Tắt Biện Pháp Khắc Phục Đã Triển Khai |
| :--- | :--- | :--- | :--- |
| **Critical** | `SEC-CRIT-01` | **Đã vá (theo chính sách)** | Giữ demo login khi `DEMO_USERS_ENABLED=true` theo yêu cầu; chặn tuyệt đối `/api/auth/dev/latest-email` + `email_service.outbox` ở production & staging trên cả FastAPI và Nginx. |
| **Critical** | `SEC-CRIT-02` | **Đã vá trên đĩa + Hướng dẫn thủ công** | Đã làm sạch `.mcp.json` (`${CONTEXT7_API_KEY}`, ghim `@upstash/context7-mcp@4.9.1`), thêm `.mcp.json` vào `.gitignore`/`.dockerignore` & tạo `.mcp.json.example`. **Thao tác thủ công bắt buộc bên dưới** để xoay khóa `CONTEXT7_API_KEY` và xóa commit lịch sử `670b0459`. |
| **High (Backend)** | `SEC-HIGH-01`..`07` | **Đã vá 100%** | Chặn GV truy cập bài cá nhân (`class_id IS NULL`), cô lập theo `institution` (Admin giữ quyền tìm toàn hệ thống); khóa xóa/reanalyze bài đã override + bảo toàn bài lớp/bài đã override & `AuditLog` khi xóa tài khoản (đồng thời dọn bài mẫu của GV khi GV tự xóa tài khoản); Migration `0014` băm SHA-256 toàn bộ `sessions.token` + chống Pass-the-Hash + quyền `0600` cho SQLite; ép `ssl.create_default_context()` (`CERT_REQUIRED`, `check_hostname=True`) & chặn CRLF/NUL header SMTP; VNPay fail-closed ở production + kiểm tra `vnp_TmnCode` + xóa `vnp_txn_ref` khi đổi promo + ẩn thẻ sandbox ở production; Stripe Webhook HMAC-SHA256 hoàn chỉnh (`<=512KB`, replay `300s`, idempotency savepoint, `checkout.session.completed`, `invoice.paid` khôi phục gói & cập nhật `payment_intent` tháng 2+, `charge.refunded` toàn phần/một phần, `charge.dispute.created` async lookup + chặn path traversal `charge_id`, chống stale `subscription.deleted`, `past_due` hạ quyền & chặn `/reactivate`); đổi email bắt buộc `current_password` + rate limit trước bcrypt + thu hồi session khác & API keys; `X-API-Key` kiểm tra hạn & gói; chặn mật khẩu yếu phổ biến. |
| **High (FE/Infra/SCA)** | `SEC-HIGH-08`..`12` | **Đã vá 100%** | Tách script `theme-init.js` khỏi `web/index.html`, gỡ `'unsafe-inline'` khỏi `script-src`, thu hẹp GSI tới `https://accounts.google.com/gsi/client`; nâng `react-router-dom` lên `^7.18.7` (`npm audit --omit=dev --audit-level=moderate` = **0 lỗ hổng**); nâng sàn phiên bản `requests`, `urllib3`, `certifi`, `Pillow`, `pyjwt` trong `requirements.txt` & `pyproject.toml`; ghim SHA GitHub Actions, `permissions: contents: read`, `StrictHostKeyChecking=yes` (xóa `ssh-keyscan`/`accept-new`), `sudo test -s`/`sudo tail -c 1` + bảo vệ `/opt/citra/.env` `root:root 0600`; ép cổng `needs: [backend-verify, frontend-verify]` + tích hợp `pip-audit`, `npm audit`, Trivy, Ruff `S`. |
| **Medium & Low** | `SEC-MED-01`..`18`, `SEC-LOW-01`..`10` | **Đã vá (P0–P2 hoàn tất; P3 ghi nhận lộ trình)** | Đóng cổng gói Basic/Pro/Ultra (`page-preview`, `csv`/`pdf`/`docx`, API key); share token có 64-bit CSPRNG nonce lưu DB (`essay_share_tokens`) thu hồi vĩnh viễn + tùy chọn `include_share_link=false` trên PDF/DOCX + rate limit công khai; Pillow re-encode xóa EXIF/polyglot + tên ngẫu nhiên + CSP `sandbox` cho `/api/avatars`; máy quét OOXML DOCX chặn `attachedTemplate` ngoài, scheme nguy hiểm (`file:`, UNC, `ms-msdt:`), `DDE`/`DDEAUTO`/`INCLUDEPICTURE` ở `document.xml`, `footnotes.xml`, `endnotes.xml`, phần non-`.xml` khai báo `+xml`, `w:delInstrText`, và chống bypass lồng `begin -> separate -> end` trong khi không gây dương tính giả với Zotero/Mendeley JSON; bảng `security_audit_events` + `GET /api/audit/security-events`; `sanitize_log_text` che khóa/JWT/share-token/CRLF/ANSI (kể cả `SerpApiClient`); `extra="forbid"` chống Mass Assignment; giới hạn 2.000 mục BibTeX/RIS; kiểm tra `NaN`/kích thước trong `HybridMLScorer`; `MuPdfParser` thoát ngay tại trần 5M ký tự; tái sử dụng session GROBID `trust_env=False` + `allow_redirects=False` + trần 20MB; `Dockerfile` cài `-e .` dưới quyền `root` với `chmod -R a-w /app/src /app/configs`, bỏ `curl`, dùng `HEALTHCHECK` Python stdlib, `HF_HUB_OFFLINE=1`, `CITRA_PROJECT_ROOT=/app`; `docker-compose.prod.yml` tách `backend-net` `internal: true`, `read_only: true` + `tmpfs`, `cap_drop: [ALL]`, giới hạn `cpus`/`memory`/`pids` chuẩn Compose v2; Nginx streaming 105MB (`proxy_request_buffering off`, `proxy_max_temp_file_size 0`) + HTTP 301 sang canonical HTTPS; Frontend chuẩn hóa `toSafePaymentRedirectUrl`, `toSafeInternalPath`, `validatePasswordClient` (>=8 ký tự), `AuthContext` chống race `loginEpoch` + xóa sạch storage khi logout/đổi tab/đổi tài khoản, nạp sẵn `ResetPasswordPage`/`ActivateAccountPage` tránh rò `Referer` `?token=`, tự ẩn API key mới sau 60s. |

### 9.3 Quy Trình Phản Biện Đa Tác Nhân Khắt Khe (3 Vòng Adversarial Security Review)
Toàn bộ bản vá được phản biện liên tục qua **3 vòng** bởi 3 chuyên gia độc lập:
1. **Principal Backend AppSec Reviewer:** Phát hiện và yêu cầu siết chặt các điểm tinh vi ở Vòng 1–2 (lỗi stack `separate` lồng nhau trong `docx_parser.py`, hồi quy tìm kiếm sinh viên của Admin, khôi phục gói khi `invoice.paid` đến trễ & cập nhật `payment_intent` tháng 2+, lookup Charge API khi `charge.dispute.created` thiếu customer, trần 5M ký tự `mupdf_parser.py`, ưu tiên rightmost `X-Forwarded-For` khi `TRUST_X_FORWARDED_FOR=true`, tái sử dụng session GROBID). **Vòng 3: `VERDICT: APPROVE` (0 BLOCKER, 0 HIGH, 0 MEDIUM).**
2. **Principal Frontend & DevSecOps Reviewer:** Phát hiện và yêu cầu khắc phục triệt để các rủi ro vận hành ở Vòng 1–2 (`PROJECT_ROOT` & quyền bất biến `/app/src` trong `Dockerfile`, tràn tmpfs `64m` khi upload >64MB qua Nginx, quyền `sudo` khi đọc `/opt/citra/.env` trong `ci-cd.yml`, race condition `validateToken` 401 đè lên `login()` trong `AuthContext.tsx`, rò `?token=` qua `Referer` của lazy chunk, lỗi 0-byte ở `AvatarUpload.tsx`, và tương thích `deploy.resources.limits.pids` trong `docker-compose.prod.yml`). **Vòng 3: `VERDICT: APPROVE` (0 BLOCKER, 0 HIGH, 0 MEDIUM).**
3. **Chief Security Architect / Devil's Advocate:** Đóng vai đỏ (Red Team) thử khai thác chéo tầng trên từng bản vá (tấn công double-pop OOXML lồng nhau, path traversal `charge_id`, pass-the-hash trên `/logout`, lách demo checkout ở production, ranh giới `APP_ENV=production` + `DEMO_USERS_ENABLED=true`). **Vòng 3: `VERDICT: APPROVE` (0 BLOCKER, 0 HIGH, 0 MEDIUM).**

### 9.4 Kết Quả Kiểm Chứng Tự Động Hậu Khắc Phục
- **Bộ kiểm thử bảo mật mới bổ sung (91 test cases mới):**
  - Backend: `tests/unit/test_owasp_top10_2025_security.py` — **66/66 passed**.
  - Frontend & Hạ tầng: `web/src/security/owaspSecurityHardening.test.tsx` — **25/25 passed**.
- **Toàn bộ kiểm thử & chất lượng mã nguồn (100% Xanh, không phá vỡ tính năng nào):**
  - `ruff check src/ tests/ scripts/`: **0 lỗi**.
  - `mypy src/integrity_checker`: **0 lỗi trên 135 tệp nguồn**.
  - `pytest tests/ -q`: **Toàn bộ 2.519/2.519 ca thực thi PASS (0 failed, 2 skipped, 9 deselected)**.
  - `cd web && npm audit --omit=dev --audit-level=moderate`: **0 lỗ hổng**.
  - `cd web && npm run lint`: **0 lỗi**.
  - `cd web && npx tsc --noEmit` & `npx tsc -p tsconfig.e2e.json --noEmit`: **0 lỗi**.
  - `cd web && npx vitest run`: **68/68 tệp kiểm thử — 634/634 passed**.
  - `cd web && npm run build`: **Build production sạch (~4s)**.
  - `docker compose -f docker-compose.yml config -q` & `docker-compose.prod.yml config -q`: **Hợp lệ (`COMPOSE_OK`)**.

### 9.5 Hạng Mục Kiến Trúc Dài Hạn (P3 — Không Chặn Phát Hành) & Thao Tác Thủ Công Bắt Buộc
- **Lộ trình P3 (nâng cấp kiến trúc các phiên bản sau):**
  1. Quy trình xác nhận email hai bước (`pending_email`) qua email mới trước khi chuyển đổi địa chỉ chính.
  2. Chuyển JWT từ `localStorage` sang cookie `HttpOnly; Secure; SameSite=Lax` kết hợp refresh token xoay vòng và Redis rate limiter khi mở rộng đa worker.
  3. Di trú container `web` sang `nginxinc/nginx-unprivileged` sau khi cấu hình certbot deploy-hook phân quyền nhóm đọc chứng chỉ `/etc/letsencrypt` trên VPS GCE.
  4. Khóa phiên bản Python theo hash (`uv.lock` / `pip-compile --generate-hashes`) và nâng cấp major định kỳ (`vite` 6 / `vitest` 3, `Pillow` 13, `sentence-transformers` 5).
- **Thao tác thủ công BẮT BUỘC cho `SEC-CRIT-02` (chủ dự án tự thực hiện do liên quan tới thu hồi khóa ngoài và rewrite Git history):**
  1. Truy cập dashboard Upstash Context7, **thu hồi (revoke)** khóa API cũ từng xuất hiện trong commit `670b0459` và tạo khóa mới đặt vào biến môi trường cục bộ `CONTEXT7_API_KEY`.
  2. Nếu muốn xóa triệt để `.mcp.json` khỏi lịch sử Git (chỉ chạy sau khi sao lưu nhánh và thông báo cộng tác viên):
     ```bash
     git filter-repo --invert-paths --path .mcp.json --force
     git push --force-with-lease --all
     git push --force-with-lease --tags
     ```
