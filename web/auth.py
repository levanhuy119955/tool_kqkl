"""Đăng nhập tài khoản Bkav qua CCS và quản lý phiên PPC Web."""

import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from playwright.sync_api import sync_playwright

from web import db, permissions, security, settings


def _utcnow():
    return datetime.now(timezone.utc)


def _record_attempt(acc, ip, succeeded):
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO login_attempts(acc, ip, attempted_at, succeeded) VALUES (?, ?, ?, ?)",
            (acc, ip, time.time(), int(succeeded)),
        )
        if succeeded:
            conn.execute(
                "DELETE FROM login_attempts WHERE acc = ?",
                (acc,),
            )


IP_FAILURE_FACTOR = 3        # 1 máy gõ sai NHIỀU tài khoản: khóa máy đó sau LIMIT x 3 lần (mỗi lần sai mở 1 Chrome)


def is_locked_out(acc, ip):
    """Khóa theo cặp (tài khoản, máy gõ) – máy khác gõ sai không khóa được tài khoản của người khác (trước 11/11 chỉ
    theo tài khoản: ai trong mạng cũng khóa được HuyLV – H5 báo cáo kiến trúc); thêm giới hạn tổng theo máy"""
    cutoff = time.time() - settings.LOGIN_FAILURE_WINDOW_SECONDS
    with db.connect() as conn:
        pair = conn.execute(
            """SELECT COUNT(*) AS failures, MAX(attempted_at) AS last_failure
               FROM login_attempts
               WHERE acc = ? AND ip IS ? AND succeeded = 0 AND attempted_at >= ?""",
            (acc, ip, cutoff),
        ).fetchone()
        by_ip = conn.execute(
            """SELECT COUNT(*) AS failures, MAX(attempted_at) AS last_failure
               FROM login_attempts
               WHERE ip IS ? AND succeeded = 0 AND attempted_at >= ?""",
            (ip, cutoff),
        ).fetchone()
    lasts = [row["last_failure"] for row, limit in ((pair, settings.LOGIN_FAILURE_LIMIT),
                                                     (by_ip, settings.LOGIN_FAILURE_LIMIT * IP_FAILURE_FACTOR))
             if row["failures"] >= limit]
    if not lasts:
        return False, 0
    remaining = settings.LOGIN_LOCK_SECONDS - (time.time() - max(lasts))
    return remaining > 0, max(1, int(remaining)) if remaining > 0 else 0


def verify_ccs_credentials(acc, password):
    """Xác minh tài khoản thật với CCS, không lưu hay in thông tin nhập vào.
    True = đúng; False = CCS trả lời nhưng đăng nhập không được (sai mật khẩu...); None = KHÔNG VÀO ĐƯỢC CCS (sập / mạng)"""
    reached_form = False
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                context = browser.new_context(
                    http_credentials={"username": acc, "password": password},
                    ignore_https_errors=True,
                )
                page = context.new_page()
                from ccs_common import open_ccs

                open_ccs(page, lambda _message: None)
                page.get_by_role("textbox", name="Tên đăng nhập").fill(acc, timeout=10000)
                reached_form = True
                page.get_by_role("textbox", name="Mật khẩu").fill(password, timeout=10000)
                page.get_by_role("button", name="Đăng nhập").click(timeout=10000)
                page.get_by_role("link", name="Tìm kiếm", exact=True).wait_for(
                    state="visible", timeout=settings.CCS_LOGIN_TIMEOUT_SECONDS * 1000
                )
                return True
            finally:
                browser.close()
    except Exception:
        return False if reached_form else None


def verify_vala_credentials(acc, password):
    """Dự phòng khi CCS không vào được: kiểm tra tài khoản Bkav qua trang đăng nhập SSO của Vala.
    Điền tài khoản + mật khẩu, bấm Tiếp theo: sang được bước chọn xác thực / nhập OTP (hoặc vào thẳng Vala) = mật khẩu đúng.
    KHÔNG bấm gửi SMS (không làm phiền điện thoại người dùng), không lưu phiên. -> True / False"""
    import re as _re

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome", headless=True)
            try:
                context = browser.new_context(ignore_https_errors=True, viewport={"width": 1600, "height": 1000})
                page = context.new_page()
                page.goto("https://vala.bkav.com/start", timeout=45000, wait_until="domcontentloaded")
                account = page.get_by_role("textbox", name="Nhập tài khoản")
                sso = page.get_by_role("button", name=_re.compile("Đăng nhập bằng SSO", _re.I))
                for _ in range(60):                     # chờ trang chào (nút SSO) hoặc form tài khoản, tối đa 30 giây
                    if account.count() or sso.count():
                        break
                    page.wait_for_timeout(500)
                if not account.count() and sso.count():
                    sso.first.click(timeout=10000)
                account.wait_for(timeout=30000)
                account.fill(acc, timeout=10000)
                page.get_by_test_id("login-page-password-input").fill(password, timeout=10000)
                page.get_by_role("button", name="Tiếp theo").click(timeout=10000)
                passed = _re.compile(r"Xác thực bằng SMS|mã OTP|Nhập mã|xác thực", _re.I)
                for _ in range(40):                     # tối đa 20 giây
                    page.wait_for_timeout(500)
                    url = (page.url or "").lower()
                    if "vala.bkav.com" in url and "iam.bkav.com" not in url and "/start" not in url:
                        return True                     # vào thẳng Vala (không cần OTP)
                    if page.get_by_role("button", name=passed).count() or page.get_by_role("textbox", name=passed).count():
                        return True                     # đã sang bước xác thực 2 lớp = mật khẩu đúng
                    if page.locator("input[type='password']").count() == 0 and page.get_by_text(passed).count():
                        return True
                return False
            finally:
                browser.close()
    except Exception:
        return False


def authenticate(acc, password, ip):
    acc = (acc or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", acc) or not password or len(password) > 256:
        _record_attempt(acc or "invalid", ip, False)
        return None, "Tên đăng nhập hoặc mật khẩu không đúng."

    locked, remaining = is_locked_out(acc, ip)
    if locked:
        return None, f"Đăng nhập tạm khóa. Vui lòng thử lại sau {remaining} giây."

    with db.connect() as conn:
        existing = conn.execute("SELECT * FROM users WHERE acc = ?", (acc,)).fetchone()
        existing = dict(existing) if existing else None

    if existing and existing["status"] == "locked":
        _record_attempt(acc, ip, False)
        return None, "Tài khoản web đã bị quản trị khóa. Vui lòng liên hệ quản trị."

    valid = bool(
        existing
        and not existing["need_pwd_update"]
        and security.verify_password(password, existing["pwd_hash"], existing["pwd_salt"])
    )
    ccs_verified = False
    verified_by = ""
    if not valid:
        result = verify_ccs_credentials(acc, password)
        if result is None:
            # CCS không vào được (sập / mạng) -> xác minh tài khoản Bkav qua Vala (cùng tài khoản, mật khẩu)
            result = verify_vala_credentials(acc, password)
            verified_by = "Xác minh Vala (CCS không vào được)" if result else ""
            if not result:
                _record_attempt(acc, ip, False)
                return None, ("CCS đang không vào được và không xác minh được tài khoản qua Vala. "
                              "Kiểm tra tài khoản, mật khẩu hoặc thử lại sau.")
        ccs_verified = bool(result)
        valid = ccs_verified

    _record_attempt(acc, ip, valid)
    if not valid:
        return None, "Không xác minh được tài khoản với CCS. Kiểm tra tài khoản, mật khẩu hoặc kết nối CCS."

    now = _utcnow().isoformat()
    canonical_acc = existing["acc"] if existing else acc
    pwd_hash, pwd_salt = security.hash_password(password)
    encrypted_password = security.encrypt_secret(password)
    is_admin = int(canonical_acc.casefold() == settings.BOOTSTRAP_ADMIN.casefold())

    with db.connect() as conn:
        if existing:
            conn.execute(
                """UPDATE users SET display_name = ?, pwd_hash = ?, pwd_salt = ?,
                       pwd_enc = ?, is_admin = MAX(is_admin, ?), need_pwd_update = 0, last_login_at = ?
                   WHERE id = ?""",
                (canonical_acc, pwd_hash, pwd_salt, encrypted_password, is_admin, now, existing["id"]),
            )
            user_id = existing["id"]
        else:
            cursor = conn.execute(
                """INSERT INTO users(acc, display_name, pwd_hash, pwd_salt, pwd_enc,
                       is_admin, status, created_at, last_login_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (canonical_acc, canonical_acc, pwd_hash, pwd_salt, encrypted_password, is_admin,
                 "active" if is_admin else "pending", now, now),
            )
            user_id = cursor.lastrowid

        if is_admin:
            group = conn.execute(
                "SELECT id FROM groups WHERE name = ?", (settings.DEFAULT_GROUP,)
            ).fetchone()
            conn.execute(
                "INSERT OR IGNORE INTO group_members(group_id, user_id) VALUES (?, ?)",
                (group["id"], user_id),
            )

    db.audit(user_id, "login", canonical_acc, verified_by or ("Xác minh CCS" if ccs_verified else "Đăng nhập web"))
    if not is_admin:
        with db.connect() as conn:
            status_row = conn.execute("SELECT status FROM users WHERE id = ?", (user_id,)).fetchone()
        if status_row and status_row["status"] == "pending":
            from web.notifications import notify

            with db.connect() as conn:
                admin_ids = [
                    row["id"] for row in conn.execute(
                        "SELECT id FROM users WHERE is_admin = 1 AND status = 'active'"
                    ).fetchall()
                ]
            notify(
                admin_ids,
                "user_pending",
                f"Tài khoản mới chờ cấp quyền: {canonical_acc}",
                "Mở Người dùng → Chờ cấp quyền để xem chi tiết và cấp nhóm, quyền task.",
                f"/admin?section=users&status=pending&acc={canonical_acc}",
                ("user", user_id),
            )
    return {"id": user_id, "acc": canonical_acc, "display_name": canonical_acc, "is_admin": is_admin}, None


def create_session(user_id):
    session_id = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    now = _utcnow()
    expiry = now + timedelta(seconds=settings.SESSION_MAX_AGE_SECONDS)
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO sessions(id, user_id, csrf_token, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, user_id, csrf_token, now.isoformat(), expiry.isoformat()),
        )
    return session_id, csrf_token


def get_session(session_id):
    if not session_id:
        return None
    with db.connect() as conn:
        row = conn.execute(
            """SELECT s.id AS session_id, s.csrf_token, s.expires_at, u.*
               FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.id = ?""",
            (session_id,),
        ).fetchone()
    if not row:
        return None
    expires_at = datetime.fromisoformat(row["expires_at"])
    if expires_at <= _utcnow() or row["status"] == "locked":
        delete_session(session_id)
        return None
    return dict(row)


def delete_session(session_id):
    if session_id:
        with db.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))


def login_page_token():
    return security.sign_login_csrf(secrets.token_urlsafe(32))


def valid_login_page_token(token):
    return security.verify_login_csrf(token)
