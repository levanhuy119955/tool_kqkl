"""
Quản lý cấu hình dùng chung cho giao diện và các task.

- config.json nằm ở %APPDATA%\\PPC_Tool\\ (luôn ghi được, kể cả khi cài exe vào Program Files).
  Lần đầu chạy sẽ tự chép config.json cũ (cạnh file exe/py) sang.
- Ghi file nguyên khối (file tạm + os.replace) và có khóa -> không bao giờ để lại file ghi dở.
- Mật khẩu CCS và API key cất trong Windows Credential Manager (thư viện keyring).
  Nếu máy chưa cài keyring thì tạm lưu trong config.json như trước.
"""
import os
import sys
import json
import contextlib
import contextvars
import threading

try:
    import keyring
    import keyring.errors
    _HAS_KEYRING = True
    _KEYRING_ERROR = ""
except Exception as _e_kr:
    keyring = None
    _HAS_KEYRING = False
    _KEYRING_ERROR = f"{type(_e_kr).__name__}: {_e_kr}"

APP_NAME = "PPC_Tool"
KEYRING_SERVICE = "PPC_OPS_TOOL"
# cert_password: mật khẩu chung của chứng thư số (.p12 / .key / Pass.txt) - task 1.1 Gia hạn cert, 1.2 Xuất cert VPN
SECRET_KEYS = ("ccs_pass", "gemini_api_key", "openai_api_key", "mysql_pass", "cert_password")

_lock = threading.RLock()
_runtime_overrides = None          # tiến trình con chạy lượt (worker): đặt 1 lần cho cả tiến trình
# server web (Xếp lịch chạy ngay trong server, nhiều luồng): cấu hình chỉ của luồng / yêu cầu đang xử lý – luồng khác
# của server không thấy (trước 11/11 đặt biến toàn cục -> luồng khác đọc nhầm cấu hình nhóm khác – H2 báo cáo kiến trúc)
_scoped_overrides = contextvars.ContextVar("ppc_scoped_overrides", default=None)


def _ov():
    """Cấu hình đang áp dụng: của luồng / yêu cầu này (scoped) nếu có, không thì của cả tiến trình (worker)"""
    return _scoped_overrides.get() or _runtime_overrides


@contextlib.contextmanager
def scoped_runtime_overrides(config: dict, secrets: dict, data_dir: str, output_dir: str):
    """Như set_runtime_overrides nhưng chỉ trong khối with của luồng hiện tại (dùng trong server web)"""
    token = _scoped_overrides.set({
        "config": dict(config or {}),
        "secrets": dict(secrets or {}),
        "data_dir": os.fspath(data_dir),
        "output_dir": os.fspath(output_dir),
    })
    try:
        yield
    finally:
        _scoped_overrides.reset(token)


def set_runtime_overrides(config: dict, secrets: dict, data_dir: str, output_dir: str):
    """Cô lập cấu hình task trong tiến trình web; không chạm file/keyring desktop."""
    global _runtime_overrides
    with _lock:
        _runtime_overrides = {
            "config": dict(config or {}),
            "secrets": dict(secrets or {}),
            "data_dir": os.fspath(data_dir),
            "output_dir": os.fspath(output_dir),
        }


def clear_runtime_overrides():
    global _runtime_overrides
    with _lock:
        _runtime_overrides = None


def update_runtime_config(patch: dict):
    """Apply a server-pushed config update to this web worker only."""
    if not isinstance(patch, dict):
        raise TypeError("Runtime config update must be a dictionary.")
    with _lock:
        if _ov() is None:
            raise RuntimeError("Runtime overrides are not active.")
        _ov()["config"].update(patch)


def is_runtime_overridden() -> bool:
    return _ov() is not None


def get_persistent_data_dir() -> str:
    """Return the group/task data root for web workers, or the desktop data root."""
    if _ov() is not None:
        path = _ov()["config"].get("_ppc_group_data_dir")
        if path:
            os.makedirs(path, exist_ok=True)
            return path
    return get_data_dir()


def runtime_persist_values(keys) -> dict:
    """Return only task-declared state keys for the parent process to persist."""
    if _ov() is None:
        return {}
    config = _ov()["config"]
    return {key: config[key] for key in keys if key in config and not key.startswith("_ppc_")}


def get_app_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def get_data_dir():
    if _ov() is not None:
        return _ov()["data_dir"]
    base = os.environ.get("APPDATA") or get_app_dir()
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


CONFIG_BASE_DIR = os.path.join(os.environ.get("APPDATA") or get_app_dir(), APP_NAME)
CONFIG_FILE = os.path.join(CONFIG_BASE_DIR, "config.json")
LEGACY_CONFIG_FILE = os.path.join(get_app_dir(), "config.json")


def find_resource(*candidates) -> str:
    """
    Tìm file tài nguyên đi kèm tool (vd "template/xxx.xlsx"), thử lần lượt:
      1. cạnh file exe / file .py  (thư mục template copy cạnh exe)
      2. trong gói PyInstaller (sys._MEIPASS, khi đóng gói bằng --add-data)
    Có thể truyền nhiều tên thay thế. Không thấy -> trả về đường dẫn đầu tiên (để báo lỗi rõ ràng).
    """
    bases = [get_app_dir()]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass and meipass not in bases:
        bases.append(meipass)
    for rel in candidates:
        for base in bases:
            path = os.path.join(base, rel)
            if os.path.exists(path):
                return path
    return os.path.join(bases[0], candidates[0])


def _windows_desktop_dir():
    """Desktop thật theo Windows (đúng cả khi Desktop được OneDrive chuyển hướng)"""
    try:
        import ctypes
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                        ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]

        # FOLDERID_Desktop = {B4BFCC3A-DB2C-424C-B029-7FE99A87C641}
        folder_id = GUID(0xB4BFCC3A, 0xDB2C, 0x424C,
                         (ctypes.c_ubyte * 8)(0xB0, 0x29, 0x7F, 0xE9, 0x9A, 0x87, 0xC6, 0x41))
        path_ptr = ctypes.c_wchar_p()
        hr = ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path_ptr))
        if hr != 0:
            return None
        path = path_ptr.value
        ctypes.windll.ole32.CoTaskMemFree(path_ptr)
        return path
    except Exception:
        return None


def preferred_output_dir() -> str:
    """
    Thư mục lưu người dùng muốn (chưa kiểm tra ghi được hay không):
      - "output_dir" trong Cài đặt chung nếu người dùng đã chọn,
      - không thì Desktop thật của Windows, rồi Documents, rồi thư mục người dùng.
    """
    if _ov() is not None:
        return _ov()["output_dir"]
    custom = read_config().get("output_dir", "")
    if isinstance(custom, str) and custom.strip():
        try:
            os.makedirs(custom.strip(), exist_ok=True)
            return custom.strip()
        except Exception:
            pass
    home = os.path.expanduser("~")
    for cand in (_windows_desktop_dir(), os.path.join(home, "Desktop"), os.path.join(home, "Documents"), home):
        if cand and os.path.isdir(cand):
            return cand
    return os.getcwd()


# Thư mục dự phòng khi thư mục lưu bị chặn ghi (vd phần mềm diệt virus / Windows 'Controlled folder access' chặn
# PPC_Tool.exe ghi vào Desktop, Documents): nằm trong AppData\Local, không thuộc vùng bị bảo vệ đó
FALLBACK_SUBDIR = "Ketqua"
_PROBE_TTL_SEC = 30
_probe_cache = {}       # thư mục (normcase) -> (ghi được?, thời điểm kiểm tra)


def fallback_output_dir() -> str:
    if _ov() is not None:
        return _ov()["output_dir"]
    base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA") or get_app_dir()
    path = os.path.join(base, APP_NAME, FALLBACK_SUBDIR)
    os.makedirs(path, exist_ok=True)
    return path


def can_write_dir(path: str, refresh: bool = False) -> bool:
    """Thử tạo + xóa 1 file nhỏ trong thư mục. Kết quả nhớ 30 giây (không tạo file thử liên tục)"""
    if _ov() is not None:
        return os.path.isdir(path) and os.access(path, os.W_OK)
    import time
    key = os.path.normcase(os.path.abspath(path))
    hit = _probe_cache.get(key)
    if hit and not refresh and time.time() - hit[1] < _PROBE_TTL_SEC:
        return hit[0]
    probe = os.path.join(path, f".ppc_write_test_{os.getpid()}.tmp")
    try:
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        ok = True
    except OSError:
        ok = False
    try:
        if ok:
            os.remove(probe)
    except OSError:
        pass
    _probe_cache[key] = (ok, time.time())
    return ok


def save_result_screenshot(page, label, log=None) -> str:
    """Chụp ảnh trang sau khi tool đổi cấu hình (hàng đợi, giờ tổng đài, Work 59) vào thư mục kết quả của lượt
    -> người dùng tự đối chiếu, không chỉ tin dòng log. Lỗi chụp chỉ ghi log, không làm hỏng lượt"""
    import re
    import datetime
    name = f"Anh_{re.sub(r'[^0-9A-Za-z_-]+', '_', label).strip('_')}_{datetime.datetime.now():%H%M%S}.png"
    try:
        path = os.path.join(get_output_dir(), name)
        page.screenshot(path=path, full_page=True)
        if log:
            log(f"      📷 Đã chụp ảnh kết quả: {name}")
        return path
    except Exception as e:
        if log:
            log(f"      [!] Không chụp được ảnh kết quả ({str(e).splitlines()[0][:100]}).")
        return ""


def get_output_dir(refresh: bool = False) -> str:
    """
    Thư mục lưu báo cáo / file kết quả của mọi task = preferred_output_dir(); thư mục đó KHÔNG ghi được
    (bị chặn quyền) -> thư mục dự phòng %LOCALAPPDATA%\\PPC_Tool\\Ketqua (xem output_dir_warning()).
    """
    if _ov() is not None:
        return _ov()["output_dir"]
    pref = preferred_output_dir()
    if can_write_dir(pref, refresh):
        return pref
    try:
        return fallback_output_dir()
    except OSError:
        return pref


def output_dir_warning(refresh: bool = False) -> str:
    """Câu cảnh báo khi đang phải lưu vào thư mục dự phòng; ghi được bình thường -> ''"""
    if _ov() is not None:
        return ""
    pref = preferred_output_dir()
    if can_write_dir(pref, refresh):
        return ""
    return (f"[!] Không ghi được file vào thư mục lưu báo cáo: {pref} (có thể phần mềm diệt virus hoặc Windows "
            f"'Controlled folder access' đang chặn tool ghi vào đây). File kết quả sẽ lưu tạm tại: {fallback_output_dir()} "
            f"-> cho phép PPC_Tool.exe trong phần mềm bảo vệ, hoặc đổi thư mục ở ⚙ Cài đặt chung mục 6.")


def fallback_note(path: str) -> str:
    """File vừa lưu nằm trong thư mục dự phòng -> câu giải thích để ghi log; không thì ''"""
    if _ov() is not None:
        return ""
    try:
        fb = os.path.normcase(os.path.abspath(fallback_output_dir()))
        if os.path.normcase(os.path.abspath(path)).startswith(fb + os.sep):
            return (f"[!] Thư mục lưu báo cáo ({preferred_output_dir()}) đang bị chặn ghi (phần mềm diệt virus / "
                    "Windows 'Controlled folder access'?) -> file được lưu tạm vào thư mục dự phòng ở trên.")
    except OSError:
        pass
    return ""


def save_output_file(save_fn, path: str, log_callback=None) -> str:
    """
    Ghi 1 file kết quả bằng save_fn(đường_dẫn) (vd wb.save). Thử lần lượt:
      1. đúng đường dẫn;
      2. bị từ chối (file cũ đang mở trong Excel) -> tên mới kèm giờ _HHMMSS;
      3. vẫn bị từ chối (thư mục bị chặn ghi) -> cùng tên mới trong thư mục dự phòng.
    Trả về đường dẫn đã ghi được; cả 3 lần lỗi -> raise lỗi cuối cùng.
    """
    import datetime
    if _ov() is not None:
        save_fn(path)
        return path
    base, ext = os.path.splitext(path)
    alt = f"{base}_{datetime.datetime.now():%H%M%S}{ext}"
    tries = [path, alt]
    try:
        fb_dir = fallback_output_dir()
        if os.path.normcase(os.path.dirname(os.path.abspath(path))) != os.path.normcase(os.path.abspath(fb_dir)):
            tries.append(os.path.join(fb_dir, os.path.basename(alt)))
    except OSError:
        pass
    last = None
    for i, p in enumerate(tries):
        try:
            save_fn(p)
        except PermissionError as e:
            last = e
            continue
        if log_callback and i == 1:
            log_callback(f"[!] File cũ đang mở / bị khóa ({os.path.basename(path)}) -> đã lưu sang file mới.")
        if i == 2:
            _probe_cache[os.path.normcase(os.path.abspath(os.path.dirname(path)))] = (False, 0)   # lần sau kiểm tra lại
            if log_callback:
                log_callback(f"[!] Không ghi được vào {os.path.dirname(path)} (bị chặn quyền ghi - phần mềm diệt virus / "
                             "Windows 'Controlled folder access'?) -> đã lưu tạm vào thư mục dự phòng.")
        return p
    raise last


CHROME_HIDDEN_KEY = "chrome_hidden"
# Chrome ẩn không có cửa sổ thật -> đặt kích thước để trang web dàn trang như màn hình bình thường
HIDDEN_WINDOW_ARGS = ["--window-size=1600,1000"]


def chrome_hidden() -> bool:
    """Cài đặt chung 'Chạy Chrome ẩn' (mặc định BẬT). Task EJBCA luôn hiện Chrome (cần hộp chọn chứng thư số)."""
    if _ov() is not None:
        return True
    return bool(read_config().get(CHROME_HIDDEN_KEY, True))


def chrome_profile_dir(name: str) -> str:
    """Profile cũ khi chạy desktop; profile riêng/cách ly khi chạy trong worker web."""
    normalized = str(name or "").strip().lower()
    if normalized not in {"vala", "relay", "playwright", "ccs", "google"}:
        raise ValueError(f"Tên Chrome profile không hợp lệ: {name}")
    if _ov() is None:
        profile_name = "User Data PPC Playwright" if normalized in {"playwright", "ccs"} else "User Data PPC"
        return os.path.join(
            os.path.expanduser("~"), "AppData", "Local", "Google", "Chrome", profile_name
        )
    cfg = _ov()["config"]
    profile_root = os.path.join(_ov()["data_dir"], "profiles")
    run_id = str(cfg.get("_ppc_run_id", "unknown"))
    account = str(cfg.get("_ppc_user_acc", "unknown"))
    safe_account = "".join(character for character in account if character.isalnum() or character in "-_.") or "user"
    # Profile đăng nhập (Vala, Google) phải GIỮ giữa các lượt (không thì lượt nào cũng hỏi OTP) -> thư mục cố định
    # của máy chủ theo từng người; profile tạm (CCS) vẫn nằm trong thư mục của lượt
    persistent_root = str(cfg.get("_ppc_profiles_root") or profile_root)
    if normalized == "google":
        return os.path.join(persistent_root, "_system", "google")
    if normalized == "vala":
        return os.path.join(persistent_root, safe_account, "vala")
    if normalized == "relay":
        # Task 8 chạy liên tục -> profile Vala RIÊNG để báo cáo ngày / KPI của cùng người không phải chờ Task 8 dừng
        return os.path.join(persistent_root, safe_account, "vala_relay")
    return os.path.join(profile_root, "_tmp", run_id)


def session_file(filename: str):
    """PPC Web: file lưu phiên đăng nhập (cookie) của NGƯỜI CHẠY, giữ giữa các lượt:
    <profiles>/<acc>/<filename> (cùng chỗ profile Vala). Tool desktop -> None"""
    if _ov() is None:
        return None
    cfg = _ov()["config"]
    root = str(cfg.get("_ppc_profiles_root") or os.path.join(_ov()["data_dir"], "profiles"))
    account = str(cfg.get("_ppc_user_acc", "unknown"))
    safe_account = "".join(character for character in account if character.isalnum() or character in "-_.") or "user"
    return os.path.join(root, safe_account, filename)


def chrome_args(extra=None) -> list:
    """Tham số mở Chrome theo chế độ ẩn / hiện"""
    base = list(extra or [])
    if chrome_hidden():
        return [a for a in base if a != "--start-maximized"] + HIDDEN_WINDOW_ARGS
    return base


def keyring_available() -> bool:
    return _HAS_KEYRING


def keyring_diagnostic() -> str:
    """Lý do không dùng được keyring + Python đang chạy tool (để cài đúng chỗ)"""
    if _HAS_KEYRING:
        return ""
    return f"Lỗi import: {_KEYRING_ERROR} | Python đang chạy tool: {sys.executable}"


def _read_json(path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _write_json_atomic(path, data: dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _migrate_legacy_config():
    """Chép config.json cũ (cạnh exe/py) sang %APPDATA% ở lần chạy đầu tiên"""
    if os.path.exists(CONFIG_FILE) or not os.path.exists(LEGACY_CONFIG_FILE):
        return
    if os.path.abspath(CONFIG_FILE) == os.path.abspath(LEGACY_CONFIG_FILE):
        return
    data = _read_json(LEGACY_CONFIG_FILE)
    if data:
        _write_json_atomic(CONFIG_FILE, data)


def read_config() -> dict:
    """Đọc toàn bộ config.json (không gồm mật khẩu/key nếu đã chuyển sang keyring). Lỗi -> {}"""
    with _lock:
        if _ov() is not None:
            return {
                key: value
                for key, value in _ov()["config"].items()
                if not key.startswith("_ppc_")
            }
        try:
            _migrate_legacy_config()
        except Exception:
            pass
        if not os.path.exists(CONFIG_FILE):
            return {}
        return _read_json(CONFIG_FILE)


def update_config(patch: dict = None, remove_keys=()):
    """Gộp patch vào config.json và ghi nguyên khối. Lỗi ghi file sẽ raise để giao diện báo cho người dùng."""
    with _lock:
        if _ov() is not None:
            if patch:
                _ov()["config"].update(patch)
            for key in remove_keys:
                _ov()["config"].pop(key, None)
            return
        data = read_config()
        if patch:
            data.update(patch)
        for k in remove_keys:
            data.pop(k, None)
        _write_json_atomic(CONFIG_FILE, data)


# ==================== MẬT KHẨU / API KEY ====================
def load_secret(name: str) -> str:
    if _ov() is not None:
        value = _ov()["secrets"].get(name, "")
        return value if isinstance(value, str) else ""
    if _HAS_KEYRING:
        try:
            val = keyring.get_password(KEYRING_SERVICE, name)
            if val is not None:
                return val
        except Exception:
            pass
    # Chưa có keyring hoặc chưa chuyển sang -> đọc từ config.json
    val = read_config().get(name, "")
    return val if isinstance(val, str) else ""


def save_secret(name: str, value: str):
    """Lưu vào keyring (và xóa bản chữ thường khỏi config.json). Không có keyring -> lưu config.json."""
    value = value or ""
    if _ov() is not None:
        if value:
            _ov()["secrets"][name] = value
        else:
            _ov()["secrets"].pop(name, None)
        return
    if _HAS_KEYRING:
        try:
            if value:
                keyring.set_password(KEYRING_SERVICE, name, value)
            else:
                try:
                    keyring.delete_password(KEYRING_SERVICE, name)
                except keyring.errors.PasswordDeleteError:
                    pass
            update_config(remove_keys=(name,))
            return
        except Exception:
            pass  # keyring lỗi -> rơi xuống lưu config.json để không mất dữ liệu
    update_config({name: value})


def migrate_secrets_to_keyring() -> int:
    """Chuyển mật khẩu/key còn nằm trong config.json sang keyring. Trả về số mục đã chuyển."""
    if not _HAS_KEYRING:
        return 0
    moved = 0
    data = read_config()
    for name in SECRET_KEYS:
        val = data.get(name)
        if isinstance(val, str) and val:
            try:
                keyring.set_password(KEYRING_SERVICE, name, val)
                update_config(remove_keys=(name,))
                moved += 1
            except Exception:
                pass
    return moved
