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


def _hosts_in_order():
    active = _state["active"]
    return [active] + [h for h in CCS_HOSTS if h != active]


def open_ccs(page, log_callback=print, goto_timeout_ms=CCS_GOTO_TIMEOUT_MS):
    """
    Mở trang chủ CCS trên page (Playwright), thử lần lượt các địa chỉ. Trả về địa chỉ đã vào được.
    Không vào được địa chỉ nào -> RuntimeError.
    """
    errors = []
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
