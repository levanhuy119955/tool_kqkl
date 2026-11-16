"""
Mở CCS với địa chỉ dự phòng: ccs3 không vào được -> thử ccs2 -> ccs (cùng hệ thống, chỉ khác địa chỉ).
Địa chỉ vào được sẽ được ưu tiên cho các lần mở sau trong cùng phiên chạy tool (không phải chờ ccs3 hỏng lại).
"""

CCS_HOSTS = [
    "https://ccs3.bkav.com/",
    "https://ccs2.bkav.com/",
    "https://ccs.bkav.com/",
]
CCS_GOTO_TIMEOUT_MS = 20000         # chờ tải trang mỗi địa chỉ
CCS_READY_TIMEOUT_MS = 10000        # chờ thấy form đăng nhập / giao diện CCS sau khi tải

# Dấu hiệu đúng là trang CCS: form đăng nhập, hoặc đã vào sẵn (khung nội dung / menu)
_CCS_READY_SELECTOR = "input[type='password'], iframe[name='pnlcontent'], a:has-text('Tìm kiếm')"

_state = {"active": CCS_HOSTS[0]}


def host_label(url: str) -> str:
    return url.replace("https://", "").rstrip("/")


def current_ccs_url() -> str:
    """Địa chỉ CCS đang dùng (lần mở gần nhất thành công), dạng 'https://ccs3.bkav.com/'"""
    return _state["active"]


def ccs_url(path: str = "") -> str:
    """Ghép đường dẫn con với địa chỉ CCS đang dùng, vd ccs_url('Managements/...aspx?...')"""
    return current_ccs_url() + path.lstrip("/")


CCS_KICK_MARK = "[CCS] ⚠ Mất phiên"     # bộ hẹn giờ nhận ra lượt lỗi vì mất phiên -> cho chạy lại thêm 1 lần
MAX_RELOGIN = 3                           # mỗi trang: quá số lần này thì thôi (tránh khóa tài khoản vì đăng nhập liên tục)


def keep_ccs_session(page, relogin, log_callback=print):
    """Bị CCS đá phiên / hết phiên giữa chừng (trang hoặc khung nội dung hiện form đăng nhập): trước thao tác kế tiếp
    tự đăng nhập lại. Thao tác đang dở KHÔNG làm lại – trang về màn hình chính nên bước đó lỗi hẳn (không lưu nửa vời),
    lượt / hẹn giờ làm lại từ đầu. relogin(): đăng nhập trên trang đang hiện form. Gọi nhiều lần chỉ cài 1 lần."""
    if getattr(page, "_ppc_keep", None):
        return
    state = page._ppc_keep = {"n": 0, "busy": False}

    def handler():
        # trang không phải CCS (vd cùng tab mở Vala) hoặc đang đăng nhập -> bỏ qua
        if state["busy"] or not any(page.url.startswith(h) for h in CCS_HOSTS):
            return
        if state["n"] >= MAX_RELOGIN:
            if state["n"] == MAX_RELOGIN:
                state["n"] += 1
                log_callback(f"{CCS_KICK_MARK} lần nữa – đã tự đăng nhập lại {MAX_RELOGIN} lần trong lượt này, thôi không thử nữa.")
            return
        state["n"] += 1
        state["busy"] = True
        log_callback(f"{CCS_KICK_MARK} đăng nhập (bị đăng xuất / hết phiên) -> tự đăng nhập lại (lần {state['n']}). "
                     "Bước đang làm dở sẽ báo lỗi, lượt được làm lại từ đầu.")
        try:
            open_ccs(page, log_callback)
            relogin()
            log_callback("[CCS] ✔ Đã đăng nhập lại.")
        except Exception as e:  # lỗi trong handler Playwright bị nuốt -> chỉ ghi log, bước sau tự báo lỗi
            log_callback(f"[CCS] [!] Tự đăng nhập lại không được: {(str(e).splitlines() or ['?'])[0][:120]}")
        finally:
            state["busy"] = False

    form = "input[type='password']"
    for loc in (page.locator(form), page.frame_locator("iframe[name='pnlcontent']").locator(form)):
        page.add_locator_handler(loc, handler, no_wait_after=True)


def ccs_login_busy(page, busy: bool):
    """Đang tự đăng nhập (login_ccs) -> handler mất phiên không chen vào"""
    if getattr(page, "_ppc_keep", None):
        page._ppc_keep["busy"] = busy


CCS_COOKIE_FILE = "ccs_cookies.json"       # PPC Web: <profiles>/<acc>/ccs_cookies.json


def write_cookie_file(path, cookies):
    """Ghi cookie (chỉ *.bkav.com) ra file – ghi file tạm rồi đổi tên (2 lượt cùng ghi không làm hỏng file)"""
    import json
    import os
    cookies = [c for c in cookies if "bkav.com" in (c.get("domain") or "")]
    if not cookies:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as stream:
        json.dump(cookies, stream)
    os.replace(tmp, path)


def read_cookie_file(path) -> list:
    import json
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def restore_ccs_cookies(context):
    """PPC Web: nạp cookie CCS đã lưu của người chạy (1 lần / Chrome) -> phiên còn sống thì vào thẳng, không đăng nhập
    lại / không OTP. Desktop: không làm gì"""
    if getattr(context, "_ppc_ccs_restored", False):
        return
    context._ppc_ccs_restored = True
    from app_config import session_file
    path = session_file(CCS_COOKIE_FILE)
    cookies = read_cookie_file(path) if path else []
    if cookies:
        try:
            context.add_cookies(cookies)
        except Exception:
            pass        # file hỏng -> đăng nhập như thường


def save_ccs_cookies(page):
    """PPC Web: lưu cookie CCS (gồm cookie phiên) sau khi vào được CCS, cho các lượt sau dùng lại"""
    from app_config import session_file
    path = session_file(CCS_COOKIE_FILE)
    if not path:
        return
    try:
        write_cookie_file(path, page.context.cookies())
    except Exception:
        pass


def _hosts_in_order():
    active = _state["active"]
    return [active] + [h for h in CCS_HOSTS if h != active]


def open_ccs(page, log_callback=print, goto_timeout_ms=CCS_GOTO_TIMEOUT_MS):
    """
    Mở trang chủ CCS trên page (Playwright), thử lần lượt các địa chỉ. Trả về địa chỉ đã vào được.
    Không vào được địa chỉ nào -> RuntimeError.
    """
    errors = []
    restore_ccs_cookies(page.context)
    hosts = _hosts_in_order()
    for i, host in enumerate(hosts):
        label = host_label(host)
        try:
            resp = page.goto(host, timeout=goto_timeout_ms, wait_until="domcontentloaded")
            if resp is not None and resp.status >= 500:
                raise RuntimeError(f"máy chủ báo lỗi HTTP {resp.status}")
            page.locator(_CCS_READY_SELECTOR).first.wait_for(state="attached", timeout=CCS_READY_TIMEOUT_MS)
            if host != _state["active"] or errors:
                log_callback(f"[CCS] ✔ Đang dùng {label}.")
            _state["active"] = host
            return host
        except Exception as e:
            msg = (str(e).splitlines() or ["?"])[0][:100]
            errors.append(f"{label}: {msg}")
            nxt = f" -> thử {host_label(hosts[i + 1])}..." if i + 1 < len(hosts) else ""
            log_callback(f"[CCS] [!] Không truy cập được {label} ({msg}){nxt}")
    raise RuntimeError("Không truy cập được CCS (đã thử " + ", ".join(host_label(h) for h in hosts) + "). "
                       + " | ".join(errors))
