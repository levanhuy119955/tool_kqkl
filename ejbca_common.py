"""Phần dùng chung cho các task EJBCA (Kiểm tra hạn cert, Gia hạn cert)"""
import time
import base64
import threading

EJBCA_BASE = "https://10.3.10.137:8443/ejbca/adminweb"
EJBCA_ORIGIN = "https://10.3.10.137:8443"
EXPIRE_WITHIN_DAYS = 30
MAX_PAGES = 100                 # chặn vòng lặp vô hạn khi bấm "Next" qua các trang kết quả

# Cửa sổ được phép nhận phím Enter tự động (hộp thoại chọn chứng thư hiện bên trong Chrome)
_SAFE_WINDOW_WORDS = ("chrome", "chromium", "certificate", "chứng chỉ", "chứng thư")


def active_window_is_chrome() -> bool:
    try:
        import pyautogui
        title = (pyautogui.getActiveWindowTitle() or "").lower()
    except Exception:
        return False
    return any(w in title for w in _SAFE_WINDOW_WORDS)


def auto_press_enter(done_event: threading.Event, stop_event=None, max_seconds: float = 20):
    """
    Tự nhấn Enter để chọn chứng thư ở hộp thoại "Select a certificate" khi mở EJBCA.
    An toàn: CHỈ nhấn khi cửa sổ đang được chọn là Chrome (không gõ nhầm vào Zalo / email / Excel...),
    và dừng ngay khi trang đã mở xong (done_event) hoặc người dùng bấm Dừng.
    """
    end = time.time() + max_seconds
    while time.time() < end:
        if done_event.is_set() or (stop_event and stop_event.is_set()):
            return
        time.sleep(1.5)
        if done_event.is_set() or (stop_event and stop_event.is_set()):
            return
        if active_window_is_chrome():
            try:
                import pyautogui
                pyautogui.press('enter')
            except Exception:
                pass


def start_auto_enter(stop_event=None) -> threading.Event:
    """Chạy auto_press_enter trong luồng phụ; set() Event trả về để ngừng nhấn.
    Bản web (máy chủ, Chrome ẩn) đăng nhập bằng file .p12 nên không nhấn phím gì."""
    done = threading.Event()
    from app_config import is_runtime_overridden
    if is_runtime_overridden():
        done.set()
        return done
    threading.Thread(target=auto_press_enter, args=(done, stop_event), daemon=True).start()
    return done


def web_login_context_kwargs() -> dict:
    """Bản web: tham số Playwright new_context để đăng nhập EJBCA bằng chứng thư số .p12 của nhóm
    (cấu hình 'Chứng thư đăng nhập EJBCA' + mật khẩu; trống mật khẩu thì dùng mật khẩu chung chứng thư số).
    Desktop trả {} (Chrome tự hiện hộp chọn chứng thư trong Windows)."""
    from app_config import is_runtime_overridden, load_secret
    if not is_runtime_overridden():
        return {}
    raw = (load_secret("ejbca_login_p12") or "").strip()
    if not raw:
        raise RuntimeError("Chưa có 'Chứng thư đăng nhập EJBCA (.p12)' – quản trị tải file .p12 lên ở tab Cấu hình của task này.")
    if raw.startswith("data:") and "," in raw:
        raw = raw.split(",", 1)[1]
    try:
        pfx = base64.b64decode(raw, validate=True)
    except Exception as exc:
        raise RuntimeError("File chứng thư đăng nhập EJBCA đã lưu bị hỏng – tải lại file .p12 ở tab Cấu hình.") from exc
    password = load_secret("ejbca_login_password") or load_secret("cert_password")
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.serialization import pkcs12
        key, cert, chain = pkcs12.load_key_and_certificates(pfx, password.encode("utf-8") if password else None)
        if key is None or cert is None:
            raise ValueError("file .p12 không có cặp khóa + chứng thư")
    except Exception as exc:
        raise RuntimeError("Không mở được chứng thư đăng nhập EJBCA: mật khẩu file .p12 chưa khớp hoặc file không phải .p12 hợp lệ "
                           "(kiểm tra 'Mật khẩu chứng thư đăng nhập EJBCA' ở tab Cấu hình).") from exc
    import inspect
    from playwright.sync_api import Browser
    if "client_certificates" not in inspect.signature(Browser.new_context).parameters:
        raise RuntimeError("Playwright trên máy chủ quá cũ, chưa hỗ trợ đăng nhập bằng chứng thư số – "
                           "chạy: python -m pip install -U playwright")
    # .p12 xuất từ EJBCA / Windows thường mã hóa kiểu cũ (RC2, 3DES) mà Playwright (OpenSSL 3) từ chối
    # ("Unsupported TLS certificate") -> Python đọc .p12 rồi đưa Playwright cặp chứng thư + khóa dạng PEM (chỉ trong bộ nhớ)
    cert_pem = cert.public_bytes(serialization.Encoding.PEM) + b"".join(
        item.public_bytes(serialization.Encoding.PEM) for item in (chain or []))
    key_pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
    kwargs = {"client_certificates": [{"origin": EJBCA_ORIGIN, "cert": cert_pem, "key": key_pem}]}
    proxy = windows_proxy_for(EJBCA_ORIGIN)
    if proxy:
        kwargs["proxy"] = {"server": proxy}
    return kwargs


def windows_proxy_for(url):
    """Proxy Windows (như trình duyệt) cho url, None nếu đi thẳng. Có chứng thư số, Playwright tự nối tới máy chủ từ Node:
    chỉ theo biến môi trường, bỏ qua proxy Windows -> máy server bật VPN chặn 10.x bị ERR_CONNECTION_CLOSED dù Chrome vẫn vào được.
    shortcut: không đọc file PAC (AutoConfigURL), cần thì thêm ô cấu hình proxy riêng."""
    import os
    import urllib.request
    from urllib.parse import urlparse
    if os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"):
        return None                                   # Playwright đã tự theo biến môi trường (kể cả NO_PROXY)
    get = getattr(urllib.request, "getproxies_registry", None)            # chỉ có trên Windows
    bypass = getattr(urllib.request, "proxy_bypass_registry", None)
    try:
        if not get or bypass(urlparse(url).hostname or ""):
            return None
        proxies = get()
    except Exception:
        return None
    return proxies.get("https") or proxies.get("http") or None


def ensure_ejbca_admin(page, timeout_ms: int = 20000):
    """Bản web: chắc chắn đã vào được trang quản trị EJBCA (chứng thư đăng nhập được chấp nhận), không thì báo lỗi dễ hiểu"""
    try:
        page.get_by_role("link", name="Search End Entities").first.wait_for(timeout=timeout_ms)
    except Exception as exc:
        text = ""
        try:
            text = page.locator("body").inner_text(timeout=3000)[:200].replace("\n", " ")
        except Exception:
            pass
        raise RuntimeError("Không vào được trang quản trị EJBCA bằng chứng thư đăng nhập đã cấu hình "
                           "(chứng thư hết hạn / không có quyền quản trị, hoặc máy chủ không kết nối được 10.3.10.137)."
                           + (f" Trang trả về: {text}" if text else "")) from exc
