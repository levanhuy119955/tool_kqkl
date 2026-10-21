import os
import re
import sys
import glob
import math
import random
import subprocess
import threading
import time
import datetime
import warnings
import tkinter as tk
from tkinter import filedialog, messagebox

warnings.filterwarnings("ignore", category=UserWarning)

import requests
import customtkinter as ctk
import ui_style
ui_style.install()      # mọi nút ctk.CTkButton trong tool dùng kiểu nút theo vai trò (ui_style.py)

# Các task 1-6 được import NGAY TRƯỚC KHI CHẠY (trong run_execution_flow), không import lúc mở app:
# - app mở nhanh hơn (task KPI kéo theo easyocr/torch rất nặng)
# - máy thiếu thư viện của 1 task thì chỉ task đó báo lỗi, app vẫn mở được
import app_edition
from task_ra_soat_log_nkxl import (
    run_ra_soat_log_nkxl, run_ra_soat_log_manual, EXT_MAP, EXT_MAP_CONFIG_KEY, reload_ext_map,
    DEFAULT_GEMINI_MODEL, DEFAULT_OPENAI_MODEL, AUDIO_EVAL_EXCLUDE_WORDS,
    auto_pick_gemini_fallbacks, parse_keys_list, normalize_phone_number,
    DEFAULT_EXT_MAP, parse_filename_info, call_direction, dedupe_call_files, filename_ext, global_ext_map
)
from app_config import (
    read_config, update_config, load_secret, save_secret, SECRET_KEYS,
    migrate_secrets_to_keyring, keyring_available, keyring_diagnostic, get_data_dir, get_output_dir, CONFIG_FILE,
    output_dir_warning, preferred_output_dir, can_write_dir, fallback_output_dir, chrome_hidden, CHROME_HIDDEN_KEY, find_resource
)

APP_VERSION = "6.0"

# Chế độ sáng / tối + cỡ chữ: ui_style.install() ở trên đã bật theo lựa chọn lưu trong config (mặc định sáng, 100%)
ctk.set_default_color_theme("blue")

LOG_DIR = os.path.join(get_data_dir(), "logs")
MAX_LOG_LINES = 5000        # Số dòng tối đa giữ trên ô log giao diện (file log vẫn ghi đầy đủ)

# Nút mở nhanh trên dòng log có đường dẫn (vd "-> Đã lưu tại: C:\...\Bao_Cao.xlsx"): áp dụng cho MỌI task
_PATH_START_RE = re.compile(r"[A-Za-z]:\\")
LOG_BTN_OPEN_FILE = " 📄 Mở file "
LOG_BTN_REVEAL = " 📁 Thư mục "
LOG_BTN_OPEN_DIR = " 📂 Mở thư mục "
_LOG_BTN_RE = re.compile("  (?:" + "|".join(re.escape(b) for b in (LOG_BTN_OPEN_FILE, LOG_BTN_REVEAL, LOG_BTN_OPEN_DIR)) + ")")


# Màu log theo mức độ (áp dụng cho MỌI task, nhận biết qua ký hiệu các task đang dùng sẵn)
LOG_LEVEL_COLORS = {"log_error": "#F87171", "log_warn": "#FCD34D", "log_ok": "#4ADE80",
                    "log_summary": "#38BDF8"}      # log_summary: đoạn tổng quan gửi sếp (xanh dương, dễ nhận ra)
_LOG_ERROR_RE = re.compile(r"\[-\]|❌|✖|\[LỖI\]|THẤT BẠI|Thất bại|Traceback|\bLỗi\b", re.UNICODE)
_LOG_WARN_RE = re.compile(r"\[!\]|⚠|\[⚠\]|CẦN KIỂM TRA|cần kiểm tra|Cảnh báo|ĐÃ DỪNG|⏹|⏸", re.UNICODE)
_LOG_OK_RE = re.compile(r"\[\+\]|✔|✅|🎉|THÀNH CÔNG|\[✔\]", re.UNICODE)


def log_level(text) -> str:
    """Mức độ dòng log -> tên tag màu: lỗi (đỏ) > cảnh báo (vàng) > thành công (xanh); dòng thường -> ''"""
    s = str(text)
    if _LOG_ERROR_RE.search(s):
        return "log_error"
    if _LOG_WARN_RE.search(s):
        return "log_warn"
    if _LOG_OK_RE.search(s):
        return "log_ok"
    return ""


class ToolTip:
    """Rê chuột lên widget ~0,5 giây -> hiện khung giải thích (dùng chung cho mọi task)"""

    def __init__(self, widget, text, delay_ms=450, wrap=420):
        self.widget, self.text, self.delay, self.wrap = widget, text, delay_ms, wrap
        self._after = None
        self._tip = None
        for seq, fn in (("<Enter>", self._schedule), ("<Leave>", self._hide), ("<ButtonPress>", self._hide)):
            try:
                widget.bind(seq, fn, add="+")
            except (TypeError, ValueError, NotImplementedError):
                pass

    def _schedule(self, _e=None):
        self._cancel()
        try:
            self._after = self.widget.after(self.delay, self._show)
        except tk.TclError:
            pass

    def _cancel(self):
        if self._after:
            try:
                self.widget.after_cancel(self._after)
            except tk.TclError:
                pass
            self._after = None

    def _show(self):
        self._after = None
        if self._tip or not self.text:
            return
        try:
            x, y = self.widget.winfo_pointerx() + 14, self.widget.winfo_pointery() + 18
            self._tip = tw = tk.Toplevel(self.widget)
            tw.wm_overrideredirect(True)
            tw.attributes("-topmost", True)
            tk.Label(tw, text=self.text, justify="left", wraplength=self.wrap, bg="#1E293B", fg="#E2E8F0",
                     relief="solid", bd=1, font=("Segoe UI", ui_style.fsize(9)), padx=8, pady=5).pack()
            tw.update_idletasks()
            # Không tràn ra ngoài màn hình
            x = min(x, tw.winfo_screenwidth() - tw.winfo_width() - 8)
            y = min(y, tw.winfo_screenheight() - tw.winfo_height() - 8)
            tw.wm_geometry(f"+{x}+{y}")
        except tk.TclError:
            self._tip = None

    def _hide(self, _e=None):
        self._cancel()
        if self._tip:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None


def add_tip(widget, text):
    """Gắn tooltip rồi trả lại chính widget (viết gọn: add_tip(ctk.CTkEntry(...), '...').pack(...))"""
    ToolTip(widget, text)
    return widget


def find_existing_paths(text) -> list:
    """Đường dẫn file / thư mục ĐANG TỒN TẠI trong dòng log (đường dẫn được phép có dấu cách)"""
    found = []
    for line in str(text).splitlines():
        for m in _PATH_START_RE.finditer(line):
            cand = line[m.start():].rstrip()
            # Lấy cả đoạn tới cuối dòng, chưa tồn tại thì cắt bớt phần chữ phía sau (" (12 dòng)", " | ...")
            while len(cand) > 3:
                path = cand.rstrip(" .,;:)]}'\"")
                if len(path) > 3 and os.path.exists(path):
                    if path not in found:
                        found.append(path)
                    break
                cut = max(cand.rfind(" "), cand.rfind("("), cand.rfind("|"))
                if cut <= 2:
                    break
                cand = cand[:cut]
    return found
MAX_LOG_FILES = 30          # Số file log gần nhất được giữ lại

# Nhà cung cấp AI ưu tiên (tên model cụ thể chọn riêng trong Cài đặt chung)
AI_MODELS = [
    "Google Gemini (ưu tiên)",
    "OpenAI (ưu tiên)"
]

# Đơn giá ước tính cũ trong config.json (đã bỏ tính năng) -> xóa khi lưu Cài đặt chung
_OBSOLETE_COST_KEYS = ("cost_input_text_per_m", "cost_input_audio_per_m", "cost_output_per_m",
                       "cost_openai_input_per_m", "cost_openai_output_per_m")


# Danh sách acc Work 59 MẶC ĐỊNH (chỉ dùng khi config.json chưa có "work59_all_accs").
# Thêm / xóa acc: "⚙ Cài đặt Acc" của Work 59 -> "✏ Sửa danh sách acc", không cần sửa code.
DEFAULT_WORK59_ACCS = [
    "AnhNHv", "ChienMTc", "PhuLV", "HungNHH", "AnhBTVd",
    "ThanhTTb", "GiangNTLb", "ThuyTRT", "TuanTT", "VuNTe",
    "LongLQc", "DungNGTp", "DiepLTd", "TaoDV", "AnhLVb", "HuyLV"
]
WORK59_ACCS_CONFIG_KEY = "work59_all_accs"

# Acc CCS: chữ không dấu, số, dấu _ . -
ACC_NAME_RE = re.compile(r"[A-Za-z0-9_.\-]+")

def _clean_acc_list(raw) -> list:
    result = []
    for acc in raw if isinstance(raw, list) else []:
        acc_s = str(acc).strip()
        if acc_s and acc_s not in result:
            result.append(acc_s)
    return result

def load_work59_accs() -> list:
    raw = read_config().get(WORK59_ACCS_CONFIG_KEY)
    return _clean_acc_list(raw) if isinstance(raw, list) else list(DEFAULT_WORK59_ACCS)

def task7_nv_list() -> list:
    """Danh sách acc trong danh sách máy lẻ CHUNG (không đụng danh sách NV của cấu hình chấm đang chạy)"""
    return list(global_ext_map().keys())

SHIFT_OPTIONS = [
    "Cả ngày (07h30 - 18h00)",
    "Ca sáng (07h30 - 12h00)",
    "Ca chiều (13h00 - 17h00)",
    "Ngoài giờ (Từ 17h00)"
]

# ==================== ĐỌC / GHI CẤU HÌNH ====================
# Các hàm save_* sẽ raise nếu ghi lỗi -> giao diện hiện thông báo thay vì báo "thành công" giả.

def load_general_config():
    data = read_config()
    return {
        "ccs_user": data.get("ccs_user", ""),
        "ai_model": data.get("ai_model", AI_MODELS[0]),
        # Mật khẩu / API key: đọc từ Windows Credential Manager (hoặc config.json nếu chưa có keyring)
        "ccs_pass": load_secret("ccs_pass"),
        "gemini_api_key": load_secret("gemini_api_key"),
        "openai_api_key": load_secret("openai_api_key"),
        "cert_password": load_secret("cert_password"),
    }

def save_general_config(cfg_dict):
    plain = {k: v for k, v in cfg_dict.items() if k not in SECRET_KEYS}
    if plain:
        update_config(plain)
    for k in SECRET_KEYS:
        if k in cfg_dict:
            save_secret(k, cfg_dict[k])

def load_work59_config():
    return read_config().get("work59_config", {
        "source_users": ["AnhLVb"],
        "target_users": ["AnhNHv", "ChienMTc", "PhuLV"],
        "interval_seconds": 60
    })

def save_work59_config(config_dict, all_accs=None):
    patch = {"work59_config": config_dict}
    if all_accs is not None:
        patch[WORK59_ACCS_CONFIG_KEY] = all_accs
    update_config(patch)

# Báo cáo đầu ngày - bàn giao Work 59: acc trực đêm (ngắt 0%) và acc ca ngày (nhận hồ sơ còn lại)
DAILY_VALA_TO_KEY = "daily_vala_recipients"    # người nhận Vala của Báo cáo ngày (acc / tên nhóm, cách nhau ';')
DAILY_NIGHT_KEY = "daily_night_accs"
DAILY_DAY_KEY = "daily_day_accs"
DEFAULT_DAILY_NIGHT = ["AnhLVb"]
DEFAULT_DAILY_DAY = ["AnhNHv", "ChienMTc", "PhuLV"]

def load_daily_accs():
    data = read_config()
    night = data.get(DAILY_NIGHT_KEY)
    day = data.get(DAILY_DAY_KEY)
    return (_clean_acc_list(night) if isinstance(night, list) else list(DEFAULT_DAILY_NIGHT),
            _clean_acc_list(day) if isinstance(day, list) else list(DEFAULT_DAILY_DAY))

def save_daily_accs(night, day):
    update_config({DAILY_NIGHT_KEY: list(night), DAILY_DAY_KEY: list(day)})

def load_task7_config():
    # Không gọi reload_ext_map(): Task 7 / 7.1 có thể đang chạy với danh sách NV của cấu hình chấm (use_profile_staff)
    default_cfg = {
        "min_kb": 300,
        "max_kb": 1000,
        "shift": SHIFT_OPTIONS[0],
        "user_targets": {nv: {"enabled": True, "count": 1, "phone": ""} for nv in task7_nv_list()}
    }
    t7_saved = read_config().get("task7_config", {})
    if "user_targets" in t7_saved:
        default_cfg["user_targets"] = t7_saved["user_targets"]
    elif "selected_users" in t7_saved:
        for nv in task7_nv_list():
            default_cfg["user_targets"][nv] = {
                "enabled": (nv in t7_saved["selected_users"]),
                "count": 1,
                "phone": ""
            }
    default_cfg["min_kb"] = t7_saved.get("min_kb", 300)
    default_cfg["max_kb"] = t7_saved.get("max_kb", 1000)
    default_cfg["shift"] = t7_saved.get("shift", SHIFT_OPTIONS[0])
    default_cfg["ai_workers"] = t7_saved.get("ai_workers", 2)     # số cuộc AI chấm song song (1-3)
    return default_cfg

def save_task7_config(config_dict, ext_map=None):
    """Lưu cấu hình Task 7; ext_map (acc -> máy lẻ) lưu cùng lúc để 2 phần luôn khớp nhau"""
    patch = {"task7_config": config_dict}
    if ext_map is not None:
        patch[EXT_MAP_CONFIG_KEY] = ext_map
    update_config(patch)

def load_task7_extra():
    """Cấu hình nâng cao Task 7 (lưu ở cấp ngoài cùng config.json để không bị save_task7_config ghi đè)"""
    data = read_config()
    fallback = data.get("gemini_fallback_models", [])
    def _str(key, default):
        val = data.get(key, "")
        return val.strip() if isinstance(val, str) and val.strip() else default

    def _list(key):
        val = data.get(key, [])
        return [x for x in val if isinstance(x, str)] if isinstance(val, list) else []

    extra = {
        "skip_no_nkxl": bool(data.get("skip_no_nkxl", False)),
        "gemini_fallback_models": fallback if isinstance(fallback, list) else [],
        "gemini_model": _str("gemini_model", DEFAULT_GEMINI_MODEL),
        "openai_model": _str("openai_model", DEFAULT_OPENAI_MODEL),
        # Danh sách model lưu lại từ lần "Kiểm tra kết nối" gần nhất, để hiện sẵn trong ô chọn
        "available_gemini_models": _list("available_gemini_models"),
        "available_openai_audio_models": _list("available_openai_audio_models"),
    }
    return extra

def mask_key(k: str) -> str:
    return f"{k[:4]}…{k[-4:]}" if len(k) > 12 else "••••"


def _set_windows_app_id():
    """
    Khai báo tool là ứng dụng riêng với Windows (AppUserModelID): khi chạy bằng 'python main_app_v2.py', taskbar không
    gom cửa sổ vào nhóm python.exe nữa -> hiện đúng biểu tượng của tool. Phải gọi TRƯỚC khi tạo cửa sổ.
    """
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Bkav.PPCTool.LogDemo" if app_edition.is_log_only() else "Bkav.PPCTool")
    except Exception:
        pass


class ModernPPCTool(ctk.CTk):
    def __init__(self):
        _set_windows_app_id()
        super().__init__()

        # Bản demo (main_log_demo.py): chỉ Task 7 / 7.1 Rà soát Log & NKXL
        self.log_only = app_edition.is_log_only()
        if self.log_only:
            self.title(f"PPC - RÀ SOÁT LOG & NKXL v{APP_VERSION}")
        else:
            self.title(f"PPC AUTOMATION SUITE - ENTERPRISE EDITION v{APP_VERSION}")
        self.geometry("1160x920")
        self._set_app_icon()
        self.minsize(1060, 800)

        # Xử lý đóng app an toàn
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        self.COLOR_BG = "#121824"
        self.COLOR_SIDEBAR = "#1A2234"
        self.COLOR_CARD = "#212D45"
        self.COLOR_ACCENT = "#2563EB"
        self.COLOR_SUCCESS = "#10B981"
        self.COLOR_WARNING = "#F59E0B"
        self.COLOR_DANGER = "#EF4444"

        self.stop_event = threading.Event()
        self.pause_event = threading.Event()
        self.pause_event.set()
        self.is_running = False
        self.worker_thread = None
        self._close_deadline = 0

        # Ngày/tháng Task 7 do main thread cập nhật; thread nền chỉ đọc biến này (không đụng widget Tkinter)
        self._t7_date_lock = threading.Lock()
        self.t7_live_date = None

        # File log tự động cho mỗi lần chạy
        self._log_file_lock = threading.Lock()
        self._log_fp = None

        self.custom_cert_file_path = None
        self.custom_p12_files = []          # Export cert VPN thủ công: các file .p12 đã chọn
        self.custom_manual_wav_files = []
        self.manual_wav_info = {}           # Task 7.1: {đường dẫn: {"acc", "phone", "time"}} người dùng điền / sửa trên card
        self._run_wav_files = []
        self._run_wav_info = {}

        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(1, weight=1)

        # ==================== 0. THANH TIÊU ĐỀ (xanh Bkav, như IVAN) ====================
        self.header_bar = ctk.CTkFrame(self, height=54, corner_radius=0, fg_color=ui_style.HEADER_BG)
        self.header_bar.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.header_bar.pack_propagate(False)       # giữ cao 54px (con bên trong xếp bằng pack)
        self.logo_label = ctk.CTkLabel(self.header_bar, text="🛡️ PPC TOOL", text_color="#FFFFFF",
                                       font=ctk.CTkFont(size=20, weight="bold"))
        self.logo_label.pack(side="left", padx=(20, 10))
        self.sub_logo = ctk.CTkLabel(
            self.header_bar, text="Rà soát Log & NKXL bằng AI" if self.log_only else "Hệ thống tự động hóa định kỳ",
            text_color="#D6E6F7", font=ctk.CTkFont(size=12))
        self.sub_logo.pack(side="left", padx=(0, 10))
        ctk.CTkLabel(self.header_bar, text=f"Version {APP_VERSION}", text_color="#D6E6F7",
                     font=ctk.CTkFont(size=12)).pack(side="right", padx=(10, 20))
        # Chuyển giao diện sáng / tối + cỡ chữ (áp dụng ngay, tool nhớ cho lần mở sau)
        self.btn_theme = add_tip(ctk.CTkButton(
            self.header_bar, text=self._theme_btn_text(), width=96, height=28, fg_color="transparent",
            hover_color=("#185A99", "#22314D"), border_width=1, border_color="#D6E6F7", text_color="#FFFFFF",
            font=ctk.CTkFont(size=12, weight="bold"), command=self._toggle_theme),
            "Chuyển giao diện sáng (kiểu Bkav IVAN) / tối. Áp dụng ngay; cửa sổ cài đặt đang mở nên đóng rồi mở lại "
            "để đổi màu hết.")
        self.btn_theme.pack(side="right", padx=6)
        self.combo_scale = add_tip(ctk.CTkComboBox(
            self.header_bar, values=list(ui_style.SCALES), width=86, height=28, state="readonly",
            command=self._change_scale),
            "Cỡ chữ: phóng to / thu nhỏ chữ, nút, ô nhập của cả tool. Áp dụng ngay. Chọn to (125-160%) mà cửa sổ "
            "bị chật thì kéo cửa sổ to ra hoặc phóng to toàn màn hình.")
        self.combo_scale.set(ui_style.scale_label())
        self.combo_scale.pack(side="right", padx=(6, 0))
        ctk.CTkLabel(self.header_bar, text="Cỡ chữ:", text_color="#D6E6F7",
                     font=ctk.CTkFont(size=12)).pack(side="right", padx=(10, 0))

        # ==================== 1. SIDEBAR ====================
        self.sidebar_frame = ctk.CTkFrame(self, width=250, corner_radius=0, fg_color=self.COLOR_SIDEBAR)
        self.sidebar_frame.grid(row=1, column=0, sticky="nsew")

        self.btn_general_settings = ctk.CTkButton(
            self.sidebar_frame, text="⚙ CÀI ĐẶT CHUNG", height=38,
            font=ctk.CTkFont(size=12, weight="bold"), fg_color="#334155", hover_color="#475569",
            command=self.open_general_settings_popup
        )
        self.btn_general_settings.pack(padx=20, pady=(20, 15), fill="x")

        self.btn_select_all = ctk.CTkButton(
            self.sidebar_frame, text="✔ Chọn tất cả", fg_color="#1E293B", hover_color="#334155", height=32, command=self.select_all_tasks
        )
        self.btn_select_all.pack(padx=20, pady=4, fill="x")

        self.btn_deselect_all = ctk.CTkButton(
            self.sidebar_frame, text="✖ Bỏ chọn tất cả", fg_color="#1E293B", hover_color="#334155", height=32, command=self.deselect_all_tasks
        )
        self.btn_deselect_all.pack(padx=20, pady=4, fill="x")

        self.btn_run = ctk.CTkButton(
            self.sidebar_frame, text="🚀 BẮT ĐẦU CHẠY", height=44,
            font=ctk.CTkFont(size=14, weight="bold"), fg_color=self.COLOR_ACCENT, hover_color="#1D4ED8",
            command=self.start_tasks
        )
        self.btn_run.pack(padx=20, pady=(20, 8), fill="x")

        self.btn_pause = ctk.CTkButton(
            self.sidebar_frame, text="⏸ TẠM DỪNG", height=36,
            font=ctk.CTkFont(size=13, weight="bold"), fg_color=self.COLOR_WARNING, hover_color="#D97706", text_color="#000000",
            state="disabled", command=self.toggle_pause
        )
        self.btn_pause.pack(padx=20, pady=4, fill="x")

        self.btn_stop = ctk.CTkButton(
            self.sidebar_frame, text="🛑 DỪNG HẲN (STOP)", height=36,
            font=ctk.CTkFont(size=13, weight="bold"), fg_color=self.COLOR_DANGER, hover_color="#DC2626",
            state="disabled", command=self.stop_tasks
        )
        self.btn_stop.pack(padx=20, pady=4, fill="x")

        self.lbl_version = ctk.CTkLabel(
            self.sidebar_frame,
            text=(f"Version {APP_VERSION} • Bản Rà soát Log" if self.log_only
                  else f"Version {APP_VERSION} • Enterprise Suite\nTask 7 QA Suite with Dynamic Item Removal"),
            font=ctk.CTkFont(size=11), text_color="#64748B"
        )
        self.lbl_version.pack(side="bottom", padx=20, pady=15)

        # ==================== 2. MAIN CONTENT ====================
        self.main_frame = ctk.CTkFrame(self, fg_color=self.COLOR_BG, corner_radius=0)
        self.main_frame.grid(row=1, column=1, sticky="nsew", padx=20, pady=20)
        self.main_frame.grid_rowconfigure(2, weight=1)
        self.main_frame.grid_columnconfigure(0, weight=1)

        self.top_box = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.top_box.grid(row=0, column=0, sticky="ew", pady=(0, 15))
        
        self.lbl_main_title = ctk.CTkLabel(
            self.top_box,
            text="RÀ SOÁT LOG CUỘC GỌI & NKXL" if self.log_only else "DANH SÁCH HẠNG MỤC CẦN KIỂM TRA & TỰ ĐỘNG HÓA",
            font=ctk.CTkFont(size=18, weight="bold")
        )
        self.lbl_main_title.pack(anchor="w")

        self.progress_bar = ctk.CTkProgressBar(self.top_box, height=8, corner_radius=4)
        self.progress_bar.set(0)
        self.progress_bar.pack(fill="x", pady=(10, 0))

        # Thanh trạng thái: biểu tượng quay + thời gian chạy + số giây chờ phản hồi + bước đang làm,
        # để người dùng biết tool vẫn chạy (vd đang chờ AI) chứ không bị treo
        self.lbl_status = ctk.CTkLabel(self.top_box, text="", font=ctk.CTkFont(size=12), text_color="#94A3B8", anchor="w")
        self.lbl_status.pack(fill="x", pady=(6, 0))
        self._spinner_i = 0
        self._run_started_at = 0.0
        self._last_log_at = 0.0
        self._last_log_text = ""

        self.tasks_container = ctk.CTkScrollableFrame(self.main_frame, height=400, fg_color="transparent")
        self.tasks_container.grid(row=1, column=0, sticky="nsew", pady=(0, 15))

        self.task_vars = {}
        self.task_badges = {}

        today = datetime.date.today()
        first_day_this_month = today.replace(day=1)
        last_day_prev_month = first_day_this_month - datetime.timedelta(days=1)
        default_month = f"Tháng {last_day_prev_month.month:02d}"
        
        cur_year = today.year
        self.years_list = [str(y) for y in range(cur_year - 1, cur_year + 5)]
        self.months_list = [f"Tháng {i:02d}" for i in range(1, 13)]
        default_year = str(last_day_prev_month.year)

        if not self.log_only:
            # 1. Cert EJBCA
            self.create_standard_card(
                "task_cert", "1. Kiểm tra hạn chứng thư số EJBCA (30 ngày)",
                "Tự động truy cập EJBCA qua SSL Client Cert, đọc hạn và xuất file .txt ra thư mục lưu báo cáo", False
            )

            # TASK GIA HẠN CERT
            self.create_gia_han_cert_card()

            # Export cert VPN thủ công từ file .p12 (dùng khi gia hạn cert VPN bằng tay)
            self.create_export_cert_vpn_card()

            # 2. Báo cáo số liệu HTKH đầu ngày (bàn giao Work 59 + tồn việc + tỷ lệ đáp ứng + NV nghỉ -> gửi Vala)
            self.create_daily_report_card()

            # 2.1 Số liệu HTKH Thứ 7 (MySQL tổng đài + CCS -> điền khối trên Google Sheets)
            self.create_saturday_card()

            # 2.2 Kiểm tra tỷ lệ đáp ứng thấp (MySQL tổng đài + lịch trực -> nguyên nhân từng cuộc nhỡ)
            self.create_tldu_card()

            # 2.3 Xếp lịch trực Phòng 1 (cửa sổ riêng: xếp T7 / CN + ca trực tuần sau -> ảnh, Excel, nhập CCS)
            self.create_roster_card()

            # 3. Thống kê lỗi
            self.create_report_card(default_month, default_year)

            # 4. KPI tháng
            self.create_kpi_card(default_month, default_year, default_val=False)

            # 5. Hậu kiểm ICD
            self.create_hau_kiem_card(default_month, default_year, default_val=False)

            # 6. Chuyển việc Work 59
            self.create_work59_card(default_val=False)

        # 7. Rà soát Log & NKXL (Tự động cào từ tổng đài)
        self.create_log_nkxl_card(default_month, default_year)

        # 7.1. Chức năng con: Rà soát Log từ file .wav có sẵn (Import File + Xóa từng file)
        self.create_manual_log_card()

        # 8. Tiếp nhận chat Vala -> chuyển hồ sơ cho NV đang xử lý (cửa sổ riêng, chạy liên tục)
        self.create_vala_relay_card()

        # ==================== 3. CONSOLE LOG ====================
        self.console_box = ctk.CTkFrame(self.main_frame, fg_color=self.COLOR_CARD, corner_radius=8)
        self.console_box.grid(row=2, column=0, sticky="nsew")
        self.console_box.grid_rowconfigure(1, weight=1)
        self.console_box.grid_columnconfigure(0, weight=1)

        self.console_header = ctk.CTkFrame(self.console_box, fg_color="#172033", height=34, corner_radius=8)
        self.console_header.grid(row=0, column=0, sticky="ew", padx=2, pady=2)
        
        self.lbl_console = ctk.CTkLabel(
            self.console_header, text="  💻 Console Logs / Nhật ký thực thi", font=ctk.CTkFont(size=12, weight="bold"), text_color="#38BDF8"
        )
        self.lbl_console.pack(side="left", padx=10)

        self.btn_clear_log = ctk.CTkButton(
            self.console_header, text="Xóa Log", width=60, height=24, fg_color="#334155", hover_color="#475569", 
            font=ctk.CTkFont(size=11), command=self.clear_log
        )
        self.btn_clear_log.pack(side="right", padx=(4, 10))

        self.btn_export_log = ctk.CTkButton(
            self.console_header, text="📥 Xuất Log", width=68, height=24, fg_color="#334155", hover_color="#475569", 
            font=ctk.CTkFont(size=11), command=self.export_log
        )
        self.btn_export_log.pack(side="right", padx=4)

        self.btn_copy_log = ctk.CTkButton(
            self.console_header, text="📋 Sao chép", width=68, height=24, fg_color="#334155", hover_color="#475569", 
            font=ctk.CTkFont(size=11), command=self.copy_log
        )
        self.btn_copy_log.pack(side="right", padx=4)

        self.textbox_log = ctk.CTkTextbox(
            self.console_box, font=ctk.CTkFont(family="Consolas", size=12), fg_color="#0F172A", text_color="#E2E8F0", corner_radius=6
        )
        self.textbox_log.grid(row=1, column=0, sticky="nsew", padx=8, pady=8)

        self._update_t7_live_date()

        # Chuyển mật khẩu / API key còn nằm dạng chữ thường trong config.json sang Windows Credential Manager
        try:
            moved = migrate_secrets_to_keyring()
            if moved:
                self.log(f"[Bảo mật] Đã chuyển {moved} mật khẩu/API key từ config.json sang Windows Credential Manager.")
        except Exception as e_mig:
            self.log(f"[!] Không chuyển được mật khẩu sang Credential Manager: {e_mig}")
        # Máy mới / người dùng mới (chưa có tài khoản, chưa có key) -> tự mở Cài đặt chung
        try:
            gen_cfg = load_general_config()
            if not gen_cfg.get("ccs_user") and not gen_cfg.get("gemini_api_key") and not gen_cfg.get("openai_api_key"):
                self.log("[*] Lần đầu sử dụng trên máy này: hãy nhập tài khoản CCS và API key của bạn trong Cài đặt chung.")
                self.after(600, self.open_general_settings_popup)
        except Exception:
            pass

        if not keyring_available():
            self.log("[!] Chưa dùng được thư viện 'keyring' -> mật khẩu và API key đang lưu dạng chữ thường trong config.json.")
            self.log(f"    {keyring_diagnostic()}")
            # Đường dẫn có dấu cách thì PowerShell cần toán tử & trước chuỗi trong ngoặc kép
            py_cmd = f'& "{sys.executable}"' if " " in sys.executable else sys.executable
            self.log(f"    Cài đúng vào Python này bằng: {py_cmd} -m pip install keyring")

    def on_closing(self):
        if self.worker_thread and self.worker_thread.is_alive():
            if self._close_deadline:
                return  # Đang trong quá trình chờ đóng, bỏ qua lần bấm X tiếp theo
            # Dừng task và chờ tối đa 10s để Playwright kịp đóng Chrome, tránh bỏ lại cửa sổ trình duyệt
            if not self.stop_event.is_set():
                self.stop_tasks()
                self.log("[*] Đang chờ tiến trình dừng hẳn và đóng trình duyệt trước khi thoát (tối đa 10 giây)...")
            self._close_deadline = time.time() + 10
            self.after(200, self._wait_and_destroy)
            return
        self._close_run_log_file()
        self.destroy()

    def _wait_and_destroy(self):
        if self.worker_thread and self.worker_thread.is_alive() and time.time() < self._close_deadline:
            self.after(200, self._wait_and_destroy)
            return
        self._close_run_log_file()
        self.destroy()

    def _update_t7_live_date(self, *_):
        """Chạy trên main thread (khi khởi tạo / khi đổi combobox Task 7)"""
        try:
            m = int(self.combo_log_month.get().replace("Tháng ", ""))
            y = int(self.combo_log_year.get())
            d_val = self.combo_log_day.get()
            d = int(d_val.replace("Ngày ", "")) if "Ngày " in d_val else None
        except Exception:
            return
        with self._t7_date_lock:
            self.t7_live_date = (y, m, d)

    def open_general_settings_popup(self):
        cfg = load_general_config()
        extra = load_task7_extra()
        popup = self._new_popup()
        popup.title("Cài Đặt Chung Hệ Thống")
        popup.geometry("620x760")
        popup.minsize(580, 620)
        popup.grab_set()

        self._popup_header(popup, "⚙ CÀI ĐẶT HỆ THỐNG & POOL KHÓA AI", "Cài đặt chung", pady=(15, 8))

        scroll_box = ctk.CTkScrollableFrame(popup, fg_color="#1E293B", corner_radius=10)
        scroll_box.pack(fill="both", expand=True, padx=20, pady=(0, 10))

        # ---------- 1. Tài khoản ----------
        ctk.CTkLabel(scroll_box, text="1. Tài khoản nội bộ Bkav (CCS / Vala):", font=ctk.CTkFont(weight="bold", size=12)).pack(anchor="w", padx=10, pady=(10, 2))
        entry_user = ctk.CTkEntry(scroll_box, placeholder_text="Tài khoản", height=30)
        entry_user.insert(0, cfg.get("ccs_user", ""))
        entry_user.pack(fill="x", padx=10, pady=(0, 6))

        entry_pwd = ctk.CTkEntry(scroll_box, placeholder_text="Mật khẩu", show="•", height=30)
        entry_pwd.insert(0, cfg.get("ccs_pass", ""))
        entry_pwd.pack(fill="x", padx=10, pady=(0, 4))

        var_show_pwd = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            scroll_box, text="Hiện mật khẩu", variable=var_show_pwd, font=ctk.CTkFont(size=11),
            command=lambda: (entry_pwd.configure(show="" if var_show_pwd.get() else "•"),
                             entry_cert_pwd.configure(show="" if var_show_pwd.get() else "•"))
        ).pack(anchor="w", padx=10, pady=(0, 6))

        # Mật khẩu chung của chứng thư số (task 1.1 Gia hạn cert, 1.2 Xuất cert VPN) - cất trong keyring, không ghi trong code
        add_tip(ctk.CTkLabel(scroll_box, text="Mật khẩu chung chứng thư số (.p12 / .key):", font=ctk.CTkFont(size=11),
                             text_color="#CBD5E1"),
                "Dùng cho task 1.1 Gia hạn cert (mật khẩu đăng ký trên EJBCA, mở file .p12, mã hóa file .key, ghi vào Pass.txt "
                "trong file zip) và là mật khẩu mặc định của task 1.2 Xuất cert VPN.\n"
                "Cất trong Windows Credential Manager như mật khẩu CCS. Chưa nhập thì 2 task này báo lỗi và không chạy."
                ).pack(anchor="w", padx=10, pady=(0, 2))
        entry_cert_pwd = ctk.CTkEntry(scroll_box, placeholder_text="Mật khẩu cert chung", show="•", height=30)
        entry_cert_pwd.insert(0, cfg.get("cert_password", ""))
        entry_cert_pwd.pack(fill="x", padx=10, pady=(0, 6))

        if keyring_available():
            sec_note, sec_color = "🔒 Mật khẩu và API key được cất trong Windows Credential Manager.", "#34D399"
        else:
            sec_note, sec_color = "⚠ Chưa cài 'keyring' (pip install keyring): mật khẩu và key đang lưu dạng chữ thường trong config.json.", "#F87171"
        ctk.CTkLabel(scroll_box, text=sec_note, font=ctk.CTkFont(size=11), text_color=sec_color, wraplength=520, justify="left").pack(anchor="w", padx=10, pady=(0, 10))

        # ---------- 2. Nhà cung cấp & model AI ----------
        ctk.CTkLabel(scroll_box, text="2. Mô hình AI chấm log (Task 7):", font=ctk.CTkFont(weight="bold", size=12)).pack(anchor="w", padx=10, pady=(4, 2))
        combo_model = ctk.CTkComboBox(scroll_box, values=AI_MODELS, height=30, state="readonly")
        saved_model = cfg.get("ai_model", AI_MODELS[0]) or ""
        if saved_model not in AI_MODELS:
            # Giá trị cũ ("GPT-4o Audio Preview (OpenAI)", "Gemini 3.5 Flash ...") -> đổi sang nhà cung cấp tương ứng
            saved_model = AI_MODELS[1] if ("openai" in saved_model.lower() or "gpt" in saved_model.lower()) else AI_MODELS[0]
        combo_model.set(saved_model)
        combo_model.pack(fill="x", padx=10, pady=(0, 6))

        def _model_row(label_text, values, current):
            row = ctk.CTkFrame(scroll_box, fg_color="transparent")
            row.pack(fill="x", padx=10, pady=(0, 6))
            ctk.CTkLabel(row, text=label_text, width=150, anchor="w", font=ctk.CTkFont(size=11)).pack(side="left")
            # Không để readonly: chọn từ danh sách hoặc tự gõ tên model mới
            combo = ctk.CTkComboBox(row, values=values or [current], height=28)
            combo.set(current)
            combo.pack(side="left", fill="x", expand=True)
            return combo

        combo_gemini_model = _model_row("Model Gemini chính:", extra["available_gemini_models"], extra["gemini_model"])
        combo_openai_model = _model_row("Model OpenAI (audio):", extra["available_openai_audio_models"], extra["openai_model"])
        ctk.CTkLabel(scroll_box, text="* Bấm 'Kiểm tra kết nối' (mục 8) để nạp danh sách model thật mà key của bạn dùng được.",
                     font=ctk.CTkFont(size=11), text_color="#94A3B8", wraplength=520, justify="left").pack(anchor="w", padx=10, pady=(0, 10))

        # ---------- 3 & 4. API keys: mỗi ô che / hiện riêng; ô chưa có key luôn cho gõ ----------
        secrets = {"gemini": cfg.get("gemini_api_key", ""), "openai": cfg.get("openai_api_key", "")}
        revealed = {name: not val for name, val in secrets.items()}   # ô trống thì không có gì để che
        key_boxes, key_buttons = {}, {}

        def _render_key(name):
            box, btn = key_boxes[name], key_buttons[name]
            box.configure(state="normal")
            box.delete("1.0", "end")
            if revealed[name]:
                box.insert("1.0", secrets[name])
            else:
                keys = parse_keys_list(secrets[name])
                box.insert("1.0", "\n".join(mask_key(k) for k in keys) + f"\n(Đã lưu {len(keys)} key – bấm 👁 để xem / sửa)")
                box.configure(state="disabled")
            btn.configure(text="🙈 Ẩn key" if revealed[name] else "👁 Hiện / sửa key")

        def _toggle_key(name):
            if revealed[name]:
                secrets[name] = key_boxes[name].get("1.0", "end-1c").strip()
                if not secrets[name]:
                    return      # ô trống: giữ nguyên để gõ tiếp
            revealed[name] = not revealed[name]
            _render_key(name)

        def _make_key_section(name, title, color, bottom_pad):
            hdr = ctk.CTkFrame(scroll_box, fg_color="transparent")
            hdr.pack(fill="x", padx=10, pady=(4, 2))
            ctk.CTkLabel(hdr, text=title, font=ctk.CTkFont(weight="bold", size=12), text_color=color).pack(side="left")
            btn = ctk.CTkButton(hdr, text="", width=120, height=24, font=ctk.CTkFont(size=11),
                                fg_color="#334155", hover_color="#475569", command=lambda: _toggle_key(name))
            btn.pack(side="right")
            ctk.CTkLabel(scroll_box, text="* Có thể nhập nhiều Key, cách nhau bởi dấu phẩy (,) hoặc xuống dòng",
                         font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(anchor="w", padx=10)
            box = ctk.CTkTextbox(scroll_box, height=70, font=ctk.CTkFont(family="Consolas", size=11))
            box.pack(fill="x", padx=10, pady=(4, bottom_pad))
            key_boxes[name], key_buttons[name] = box, btn
            _render_key(name)

        _make_key_section("gemini", "3. Danh sách Google Gemini API Keys (Tự động xoay tua):", "#38BDF8", 10)
        _make_key_section("openai", "4. Danh sách OpenAI API Keys (Dùng cho GPT-4o Audio / Dự phòng):", "#34D399", 12)

        def _current_keys():
            return tuple(
                key_boxes[n].get("1.0", "end-1c").strip() if revealed[n] else secrets[n]
                for n in ("gemini", "openai")
            )

        # ---------- 5. Task 7 nâng cao ----------
        ctk.CTkLabel(scroll_box, text="5. Tùy chọn nâng cao Task 7:", font=ctk.CTkFont(weight="bold", size=12), text_color="#FCD34D").pack(anchor="w", padx=10, pady=(4, 2))

        var_skip_nkxl = ctk.BooleanVar(value=extra["skip_no_nkxl"])
        ctk.CTkCheckBox(
            scroll_box, text="Bỏ qua cuộc gọi không có NKXL (mặc định: vẫn cho AI đánh giá để bắt lỗi không ghi NKXL)",
            variable=var_skip_nkxl, font=ctk.CTkFont(size=11)
        ).pack(anchor="w", padx=10, pady=(2, 6))

        ctk.CTkLabel(scroll_box, text="Model Gemini dự phòng khi model chính quá tải (cách nhau bởi dấu phẩy). "
                                      "Để trống = tool TỰ CHỌN từ danh sách model tìm được khi 'Kiểm tra kết nối':",
                     font=ctk.CTkFont(size=11), text_color="#94A3B8", wraplength=520, justify="left").pack(anchor="w", padx=10)
        entry_fallback = ctk.CTkEntry(scroll_box, height=28, placeholder_text="Để trống = tự chọn (khuyên dùng)")
        entry_fallback.insert(0, ", ".join(extra["gemini_fallback_models"]))
        entry_fallback.pack(fill="x", padx=10, pady=(2, 8))

        # ---------- 6. Thư mục lưu báo cáo ----------
        ctk.CTkLabel(scroll_box, text="6. Thư mục lưu báo cáo / file kết quả của mọi task (để trống = Desktop):", font=ctk.CTkFont(weight="bold", size=12)).pack(anchor="w", padx=10, pady=(4, 2))
        row_out = ctk.CTkFrame(scroll_box, fg_color="transparent")
        row_out.pack(fill="x", padx=10, pady=(2, 10))
        saved_out = read_config().get("output_dir", "")
        entry_out = ctk.CTkEntry(row_out, height=28, placeholder_text=f"Mặc định: {preferred_output_dir() if not saved_out else 'Desktop'}")
        if isinstance(saved_out, str) and saved_out:
            entry_out.insert(0, saved_out)
        entry_out.pack(side="left", fill="x", expand=True)

        def _browse_out():
            d = filedialog.askdirectory(parent=popup, initialdir=entry_out.get().strip() or get_output_dir(), title="Chọn thư mục lưu báo cáo")
            if d:
                entry_out.delete(0, "end")
                entry_out.insert(0, os.path.normpath(d))

        ctk.CTkButton(row_out, text="📂", width=36, height=28, fg_color="#334155", hover_color="#475569", command=_browse_out).pack(side="left", padx=(6, 0))

        # ---------- 7. Chrome ẩn ----------
        ctk.CTkLabel(scroll_box, text="7. Trình duyệt Chrome khi chạy task:", font=ctk.CTkFont(weight="bold", size=12)).pack(anchor="w", padx=10, pady=(4, 2))
        var_chrome_hidden = ctk.BooleanVar(value=chrome_hidden())
        ctk.CTkCheckBox(
            scroll_box, text="Chạy Chrome ẩn (không hiện cửa sổ, không chiếm màn hình)",
            variable=var_chrome_hidden, font=ctk.CTkFont(size=11)
        ).pack(anchor="w", padx=10, pady=(2, 2))
        ctk.CTkLabel(scroll_box, text="Bỏ tick khi cần xem tool thao tác / đăng nhập tay. Task EJBCA (kiểm tra & gia hạn cert) luôn hiện "
                                      "Chrome (cần hộp chọn chứng thư số). Vala cần nhập OTP thì tool tự mở Chrome hiện lên.",
                     font=ctk.CTkFont(size=11), text_color="#94A3B8", wraplength=520, justify="left").pack(anchor="w", padx=10, pady=(0, 10))

        # ---------- 7. Kiểm tra kết nối ----------
        ctk.CTkLabel(scroll_box, text="8. Kiểm tra kết nối (dùng giá trị đang nhập, chưa cần lưu):", font=ctk.CTkFont(weight="bold", size=12)).pack(anchor="w", padx=10, pady=(4, 2))
        btn_test = ctk.CTkButton(scroll_box, text="🔌 Kiểm tra kết nối CCS & API Key", height=32, fg_color="#334155", hover_color="#475569")
        btn_test.pack(anchor="w", padx=10, pady=(2, 4))
        txt_result = ctk.CTkTextbox(scroll_box, height=150, font=ctk.CTkFont(family="Consolas", size=11), fg_color="#0F172A")
        txt_result.pack(fill="x", padx=10, pady=(0, 10))
        txt_result.configure(state="disabled")

        ctk.CTkLabel(scroll_box, text=f"File cấu hình: {CONFIG_FILE}", font=ctk.CTkFont(size=10), text_color="#64748B", wraplength=520, justify="left").pack(anchor="w", padx=10, pady=(0, 8))

        def _append_result(text):
            def _do():
                try:
                    if not txt_result.winfo_exists():
                        return
                    txt_result.configure(state="normal")
                    txt_result.insert("end", text + "\n")
                    txt_result.see("end")
                    txt_result.configure(state="disabled")
                except Exception:
                    pass
            try:
                self.after(0, _do)
            except Exception:
                pass

        def _test_done():
            def _do():
                try:
                    if btn_test.winfo_exists():
                        btn_test.configure(state="normal", text="🔌 Kiểm tra kết nối CCS & API Key")
                except Exception:
                    pass
            try:
                self.after(0, _do)
            except Exception:
                pass

        def _on_models(gemini_models, openai_models, new_gemini=None, new_openai=None):
            """Worker tìm được danh sách model -> nạp vào 2 ô chọn; model đang chọn không dùng được -> chọn model mới (main thread)"""
            def _do():
                try:
                    if gemini_models and combo_gemini_model.winfo_exists():
                        combo_gemini_model.configure(values=gemini_models)
                        if new_gemini:
                            combo_gemini_model.set(new_gemini)
                    if openai_models and combo_openai_model.winfo_exists():
                        combo_openai_model.configure(values=openai_models)
                        if new_openai:
                            combo_openai_model.set(new_openai)
                except Exception:
                    pass
            try:
                self.after(0, _do)
            except Exception:
                pass

        def _run_tests():
            txt_result.configure(state="normal")
            txt_result.delete("1.0", "end")
            txt_result.configure(state="disabled")
            btn_test.configure(state="disabled", text="⏳ Đang kiểm tra...")
            g_keys, o_keys = _current_keys()
            threading.Thread(
                target=self._test_connections_worker,
                args=(entry_user.get().strip(), entry_pwd.get(), g_keys, o_keys, _append_result, _test_done,
                      combo_gemini_model.get().strip(), combo_openai_model.get().strip(), _on_models),
                daemon=True
            ).start()

        btn_test.configure(command=_run_tests)

        def _save():
            g_keys, o_keys = _current_keys()
            fallback_models = [m.strip() for m in re.split(r"[,\n]+", entry_fallback.get()) if m.strip()]
            gemini_model = combo_gemini_model.get().strip() or DEFAULT_GEMINI_MODEL
            openai_model = combo_openai_model.get().strip() or DEFAULT_OPENAI_MODEL

            out_dir = entry_out.get().strip()
            if out_dir:
                try:
                    os.makedirs(out_dir, exist_ok=True)
                except Exception as e_dir:
                    messagebox.showerror("Thư mục không hợp lệ", f"Không tạo/ghi được thư mục lưu báo cáo:\n{out_dir}\n\n{e_dir}", parent=popup)
                    return
                if not can_write_dir(out_dir, refresh=True) and not messagebox.askyesno(
                        "Thư mục bị chặn ghi",
                        f"Tool đang KHÔNG ghi được file vào:\n{out_dir}\n\n(có thể phần mềm diệt virus hoặc Windows "
                        f"'Controlled folder access' chặn). Nếu vẫn chọn, file kết quả sẽ lưu tạm tại:\n{fallback_output_dir()}\n\n"
                        "Vẫn lưu thư mục này?", parent=popup):
                    return

            try:
                save_general_config({
                    "ccs_user": entry_user.get().strip(),
                    "ccs_pass": entry_pwd.get(),   # không strip: mật khẩu có thể chứa khoảng trắng đầu/cuối
                    "cert_password": entry_cert_pwd.get(),
                    "ai_model": combo_model.get().strip(),
                    "gemini_api_key": g_keys,
                    "openai_api_key": o_keys,
                })
                update_config({
                    "skip_no_nkxl": bool(var_skip_nkxl.get()),
                    "gemini_fallback_models": fallback_models,
                    "gemini_model": gemini_model,
                    "openai_model": openai_model,
                    "output_dir": out_dir,
                    CHROME_HIDDEN_KEY: bool(var_chrome_hidden.get()),
                }, remove_keys=_OBSOLETE_COST_KEYS)   # dọn các đơn giá cũ không còn dùng
            except Exception as e_save:
                messagebox.showerror("Lỗi lưu cấu hình", f"Không lưu được cấu hình:\n{e_save}\n\nFile: {CONFIG_FILE}", parent=popup)
                return
            self.log("[Cài Đặt Chung] Đã lưu cấu hình tài khoản, Pool khóa AI và tùy chọn Task 7.")
            popup.destroy()

        ctk.CTkButton(
            popup, text="💾 Lưu Cài Đặt & Cập Nhật Pool Khóa", height=40, fg_color=self.COLOR_SUCCESS, hover_color="#059669",
            font=ctk.CTkFont(size=13, weight="bold"), command=_save
        ).pack(pady=(0, 15))

    def _set_app_icon(self):
        """Biểu tượng cửa sổ / taskbar: assets\\app.ico (bản demo ưu tiên assets\\app_demo.ico). Không có file -> giữ mặc định"""
        stems = ["app_demo", "app"] if self.log_only else ["app"]
        path = ""
        png = find_resource(*[os.path.join("assets", s + ".png") for s in stems])
        if os.path.exists(png) and not getattr(sys, "frozen", False):
            # Chạy từ code: luôn tạo .ico từ ảnh PNG hiện tại (ảnh nhỏ, rất nhanh) -> thay ảnh là thấy ngay,
            # không dùng nhầm .ico cũ. Lưu trong %APPDATA%\PPC_Tool
            try:
                from make_icon import png_to_ico
                path = os.path.join(get_data_dir(), os.path.splitext(os.path.basename(png))[0] + ".ico")
                png_to_ico(png, path)
            except Exception:
                path = ""
        if not path or not os.path.exists(path):
            # Bản exe: dùng .ico đã tạo sẵn lúc build
            path = find_resource(*[os.path.join("assets", s + ".ico") for s in stems])
        if os.path.exists(path):
            try:
                self.iconbitmap(path)       # gọi trước khi CustomTkinter đặt biểu tượng mặc định -> không bị ghi đè
                self._app_icon_path = path
            except Exception:
                pass

    def _popup_header(self, popup, text, topic, size=16, pady=(12, 6)):
        """Dòng tiêu đề cửa sổ cấu hình + nút '❓ Hướng dẫn' ở góc phải. topic = tên mục trong app_help
        hoặc hàm trả về tên mục (vd theo tab đang mở)"""
        import app_help
        from help_viewer import open_help, help_button
        hdr = ctk.CTkFrame(popup, fg_color="transparent")
        hdr.pack(fill="x", padx=15, pady=pady)

        def _open():
            name = topic() if callable(topic) else topic
            open_help(popup, app_help.TOPICS, app_help.HELP, name, title="Hướng dẫn cấu hình")
        tip_topic = topic if not callable(topic) else None
        add_tip(help_button(hdr, _open),
                (app_help.SUMMARY.get(tip_topic, "") + "\n\n" if tip_topic else "")
                + "Bấm để xem: chức năng để làm gì, có những gì, các bước thao tác và ví dụ thực tế. "
                  "Cửa sổ hướng dẫn mở riêng, vừa đọc vừa sửa cấu hình được.").pack(side="right")
        lbl = ctk.CTkLabel(hdr, text=text, font=ctk.CTkFont(size=size, weight="bold"), text_color="#38BDF8")
        lbl.pack(side="left", expand=True)
        return lbl

    def _new_popup(self):
        """Cửa sổ phụ (cài đặt, danh sách acc...) dùng chung biểu tượng của tool"""
        win = ctk.CTkToplevel(self)
        icon = getattr(self, "_app_icon_path", None)
        if icon:
            # CustomTkinter tự đặt biểu tượng mặc định cho cửa sổ phụ sau ~200ms -> đặt lại sau thời điểm đó
            win.after(250, lambda: win.winfo_exists() and win.iconbitmap(icon))
        return win

    @staticmethod
    def _probe_gemini(key, model) -> str:
        """Gửi thử 1 yêu cầu rất nhỏ (~1 token) -> 'ok' | 'busy' (quá tải / hết hạn mức tạm thời) | lỗi khác (vd HTTP 404)"""
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key, "Content-Type": "application/json"},
                json={"contents": [{"parts": [{"text": "ping"}]}], "generationConfig": {"maxOutputTokens": 1}},
                timeout=30)
        except Exception:
            return "busy"           # lỗi mạng tạm thời: không kết luận model hỏng
        if r.status_code == 200:
            return "ok"
        if r.status_code in (429, 500, 502, 503, 504):
            return "busy"
        try:
            msg = r.json().get("error", {}).get("message", "")
        except Exception:
            msg = r.text
        return f"HTTP {r.status_code} {(msg or '')[:90]}"

    def _pick_working_gemini(self, key, chosen, models_found, gem_models, out):
        """
        Model Gemini chính dùng được thật: thử model đang chọn trước; không có trong tài khoản / gọi bị từ chối (vd 404
        'no longer available to new users') -> thử lần lượt theo thứ tự ưu tiên của model dự phòng. Trả về model chọn được.
        """
        if not key:
            return None
        candidates = []
        if chosen and chosen in models_found:
            candidates.append(chosen)
        elif chosen:
            out(f"  ⚠ Model Gemini chính đang chọn '{chosen}' KHÔNG có trong tài khoản -> tự tìm model khác.")
        for m in auto_pick_gemini_fallbacks(gem_models, "", limit=6) + list(gem_models):
            if m not in candidates:
                candidates.append(m)
        for m in candidates[:6]:
            res = self._probe_gemini(key, m)
            if res == "ok":
                if m == chosen:
                    out(f"  ✅ Model Gemini chính '{m}' có sẵn và gọi thử thành công.")
                return m
            if res == "busy":
                # Quá tải / hết hạn mức tạm thời: model vẫn tồn tại -> dùng được, không đổi
                out(f"  ✅ Model Gemini '{m}' có sẵn (đang bận / quá tải tạm thời khi gọi thử).")
                return m
            out(f"  ✖ Model '{m}' gọi thử bị từ chối: {res}")
        out("  ⚠ Không tìm được model Gemini nào gọi thử thành công - kiểm tra lại key / gói dịch vụ.")
        return None

    def _test_connections_worker(self, ccs_user, ccs_pass, gemini_raw, openai_raw, out, done,
                                 chosen_gemini="", chosen_openai="", on_models=None):
        """Chạy trong thread riêng. Chỉ gọi out()/done()/on_models(), không đụng widget trực tiếp."""
        gem_models, audio_models = [], []
        new_gemini = new_openai = None      # model tự đổi khi model đang chọn không dùng được
        try:
            # 1. CCS
            if ccs_user and ccs_pass:
                out("[CCS] Đang thử đăng nhập CCS (ccs3 -> ccs2 -> ccs, chạy ẩn)...")
                try:
                    from playwright.sync_api import sync_playwright
                    from ccs_common import open_ccs, host_label
                    with sync_playwright() as p:
                        browser = p.chromium.launch(channel="chrome", headless=True)
                        try:
                            ctx = browser.new_context(
                                http_credentials={"username": ccs_user, "password": ccs_pass},
                                ignore_https_errors=True
                            )
                            page = ctx.new_page()
                            ccs_host = open_ccs(page, lambda m: out("  " + m))
                            page.get_by_role("textbox", name="Tên đăng nhập").fill(ccs_user)
                            page.get_by_role("textbox", name="Mật khẩu").fill(ccs_pass)
                            page.get_by_role("button", name="Đăng nhập").click()
                            page.get_by_role("link", name="Tìm kiếm", exact=True).wait_for(timeout=15000)
                            out(f"  ✅ Đăng nhập CCS thành công ({host_label(ccs_host)}).")
                        finally:
                            browser.close()
                except Exception as e_ccs:
                    first_line = (str(e_ccs).splitlines() or ["?"])[0]
                    out(f"  ❌ Đăng nhập CCS thất bại: {first_line[:160]}")
            else:
                out("[CCS] Bỏ qua: chưa nhập tài khoản hoặc mật khẩu.")

            # 2. Gemini
            g_keys = parse_keys_list(gemini_raw)
            if g_keys:
                out(f"[Gemini] Kiểm tra {len(g_keys)} key...")
                models_found = set()
                valid_g_key = None
                for i, k in enumerate(g_keys, 1):
                    try:
                        r = requests.get(
                            "https://generativelanguage.googleapis.com/v1beta/models",
                            headers={"x-goog-api-key": k}, params={"pageSize": 1000}, timeout=20
                        )
                        if r.status_code == 200:
                            names = [
                                m.get("name", "").split("/", 1)[-1] for m in r.json().get("models", [])
                                if "generateContent" in m.get("supportedGenerationMethods", [])
                            ]
                            models_found.update(n for n in names if n)
                            valid_g_key = valid_g_key or k
                            out(f"  ✅ Key #{i} ({mask_key(k)}) hợp lệ – {len(names)} model dùng được.")
                        else:
                            out(f"  ❌ Key #{i} ({mask_key(k)}): HTTP {r.status_code} {r.text[:120]}")
                    except Exception as e_g:
                        out(f"  ❌ Key #{i} ({mask_key(k)}): {str(e_g)[:120]}")
                # Chỉ giữ model dùng được để chấm file ghi âm (bỏ model tạo ảnh / TTS / điều khiển máy...)
                gem_models = sorted(m for m in models_found
                                    if m.startswith("gemini") and not any(w in m for w in AUDIO_EVAL_EXCLUDE_WORDS))
                if gem_models:
                    out("  Model Gemini dùng được để chấm log: " + ", ".join(gem_models))
                    good_gemini = self._pick_working_gemini(valid_g_key, chosen_gemini, models_found, gem_models, out)
                    if good_gemini and good_gemini != chosen_gemini:
                        new_gemini = good_gemini
                        out(f"  🔄 Đã đổi Model Gemini chính: '{chosen_gemini or '(trống)'}' -> '{good_gemini}' "
                            f"(xem ở mục 2, bấm Lưu để giữ).")
                    auto_fb = auto_pick_gemini_fallbacks(gem_models, good_gemini or chosen_gemini or DEFAULT_GEMINI_MODEL)
                    if auto_fb:
                        out(f"  🔁 Model dự phòng tool sẽ TỰ DÙNG khi model chính quá tải: {', '.join(auto_fb)}"
                            f" (áp dụng khi ô 'Model Gemini dự phòng' để trống)")
            else:
                out("[Gemini] Chưa có key.")

            # 3. OpenAI
            o_keys = parse_keys_list(openai_raw)
            if o_keys:
                out(f"[OpenAI] Kiểm tra {len(o_keys)} key...")
                audio_found, all_ids = set(), set()
                for i, k in enumerate(o_keys, 1):
                    try:
                        r = requests.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {k}"}, timeout=20)
                        if r.status_code == 200:
                            ids = {m.get("id", "") for m in r.json().get("data", [])}
                            all_ids |= ids
                            # Model chat nhận file âm thanh: tên có "audio" (bỏ realtime - dùng API khác)
                            key_audio = {x for x in ids if "audio" in x and "realtime" not in x}
                            audio_found |= key_audio
                            out(f"  ✅ Key #{i} ({mask_key(k)}) hợp lệ – {len(key_audio)} model audio dùng được.")
                        else:
                            out(f"  ❌ Key #{i} ({mask_key(k)}): HTTP {r.status_code} {r.text[:120]}")
                    except Exception as e_o:
                        out(f"  ❌ Key #{i} ({mask_key(k)}): {str(e_o)[:120]}")
                audio_models = sorted(audio_found)
                if audio_models:
                    out("  Model OpenAI audio dùng được: " + ", ".join(audio_models))
                elif all_ids:
                    out("  ⚠ Tài khoản OpenAI không có model audio nào -> OpenAI không dùng được làm dự phòng chấm log.")
                if all_ids and chosen_openai and chosen_openai in all_ids:
                    out(f"  ✅ Model OpenAI đang chọn '{chosen_openai}' có sẵn.")
                elif audio_models:
                    # Model đang chọn không có trong tài khoản -> tự chọn model audio có sẵn
                    prefer = ["gpt-audio", DEFAULT_OPENAI_MODEL, "gpt-4o-audio-preview"]
                    new_openai = next((m for m in prefer if m in audio_found), audio_models[0])
                    out(f"  🔄 Model OpenAI '{chosen_openai or '(trống)'}' KHÔNG có trong tài khoản -> đã đổi sang '{new_openai}' "
                        f"(xem ở mục 2, bấm Lưu để giữ).")
            else:
                out("[OpenAI] Chưa có key.")
            out("— Hoàn tất kiểm tra —")

            # Lưu lại danh sách để lần sau mở Cài đặt đã có sẵn trong ô chọn (không phải cấu hình quan trọng)
            cache = {}
            if gem_models:
                cache["available_gemini_models"] = gem_models
            if audio_models:
                cache["available_openai_audio_models"] = audio_models
            if cache:
                try:
                    update_config(cache)
                except Exception:
                    pass
            if on_models:
                on_models(gem_models, audio_models, new_gemini, new_openai)
        finally:
            done()

    def choose_cert_list_file(self):
        desktop_dir = get_output_dir()
        fpath = filedialog.askopenfilename(
            initialdir=desktop_dir, title="Chọn file danh sách cert hết hạn",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if fpath:
            self.custom_cert_file_path = fpath
            fname = os.path.basename(fpath)
            self.btn_choose_cert.configure(text=f"📄 {fname[:18]}...", fg_color=self.COLOR_SUCCESS)
            self.task_vars["task_gia_han_cert"].set(True)
            self.log(f"[Gia Hạn Cert] Đã chọn file danh sách: {fpath}")

    def _reset_cert_file_choice(self):
        """Sau mỗi lần chạy gia hạn: bỏ chọn file để lần sau không vô tình gia hạn lại theo file cũ"""
        self.custom_cert_file_path = None
        self.btn_choose_cert.configure(text="📂 File danh sách", fg_color="#334155")

    def _confirm_cert_renewal(self, selected_tasks) -> bool:
        """Gia hạn cert = cấp chứng thư thật + XÓA username cũ trên EJBCA -> bắt buộc chọn file và xác nhận danh sách"""
        fpath = self.custom_cert_file_path
        if not fpath or not os.path.exists(fpath):
            messagebox.showwarning(
                "Chưa chọn file danh sách",
                "Task 'Gia hạn chứng thư số' cần chọn file danh sách bằng tay.\n\n"
                "Bấm '📂 File danh sách' trên card Gia hạn, chọn file kết quả của task Kiểm tra hạn cert "
                "(đã kiểm tra lại nội dung) rồi chạy lại.",
                parent=self
            )
            return False
        try:
            from task_gia_han_cert import read_renew_list
            names = read_renew_list(fpath)
        except Exception as e_read:
            messagebox.showerror("Không đọc được file", f"Không đọc được file danh sách:\n{fpath}\n\n{e_read}", parent=self)
            return False
        if not names:
            messagebox.showwarning("File trống", f"File không có username nào cần gia hạn:\n{fpath}", parent=self)
            return False

        modified = datetime.datetime.fromtimestamp(os.path.getmtime(fpath)).strftime("%d/%m/%Y %H:%M")
        shown = "\n".join(f"  • {n}" for n in names[:25]) + (f"\n  ... và {len(names) - 25} người khác" if len(names) > 25 else "")
        extra = ("\n\n⚠ Bạn cũng đang chọn task Kiểm tra hạn cert: task Gia hạn vẫn dùng file đã chọn ở trên, "
                 "KHÔNG dùng kết quả của lần kiểm tra sắp chạy.") if "task_cert" in selected_tasks else ""
        return messagebox.askyesno(
            "Xác nhận gia hạn chứng thư số",
            f"File: {os.path.basename(fpath)} (sửa lúc {modified})\n\n"
            f"Sẽ GIA HẠN {len(names)} chứng thư:\n{shown}\n\n"
            "Mỗi người: tạo username mới + cấp cert 3 năm, sau đó XÓA username cũ trên EJBCA "
            f"(không hoàn tác được).{extra}\n\nTiếp tục?",
            parent=self
        )

    def choose_manual_wav_files(self):
        desktop_dir = get_output_dir()
        fpaths = filedialog.askopenfilenames(
            initialdir=desktop_dir, title="Chọn các file ghi âm cần đánh giá (.wav, .mp3, .aac, .ogg, .flac)",
            filetypes=[("Audio files", "*.wav;*.mp3;*.aac;*.ogg;*.flac"), ("All files", "*.*")]
        )
        if fpaths:
            existing_set = set(self.custom_manual_wav_files)
            names = {os.path.basename(p).lower(): p for p in self.custom_manual_wav_files}
            added = 0
            for fp in fpaths:
                if fp in existing_set:
                    continue
                other = names.get(os.path.basename(fp).lower())
                if other:
                    # Excel / lịch sử ghi theo tên file -> 2 file cùng tên (khác thư mục, vd 2 file log.wav) sẽ bị lẫn
                    self.log(f"[!] [Task 7.1] Bỏ qua {fp}: trùng tên với file đã chọn ({other}). Đổi tên 1 trong 2 file "
                             "rồi chọn lại.")
                    continue
                self.custom_manual_wav_files.append(fp)
                existing_set.add(fp)
                names[os.path.basename(fp).lower()] = fp
                added += 1
            # Tổng đài lưu 2 file cho cùng 1 cuộc gọi (bản gốc + bản '-..._OTXT') -> giữ bản gốc, không chấm 2 lần
            kept, dropped = dedupe_call_files(self.custom_manual_wav_files)
            self.custom_manual_wav_files = kept
            for drop, keep in dropped:
                info = self.manual_wav_info.pop(drop, None)
                if info and keep not in self.manual_wav_info:
                    self.manual_wav_info[keep] = info       # giữ thông tin đã điền cho bản được giữ lại
                self.log(f"[Task 7.1] Gộp file trùng: bỏ {os.path.basename(drop)} (cùng cuộc gọi với {os.path.basename(keep)}).")

            self.task_vars["task_ra_soat_manual"].set(True)
            self.log(f"[Task 7.1] Đã nạp thêm {added - len(dropped)} file. Tổng cộng hiện có: {len(self.custom_manual_wav_files)} file.")
            self.refresh_manual_wav_display()

    def remove_single_manual_wav(self, fpath):
        """Xóa 1 file duy nhất ra khỏi danh sách nạp"""
        if fpath in self.custom_manual_wav_files:
            self.custom_manual_wav_files.remove(fpath)
            self.manual_wav_info.pop(fpath, None)
            fname = os.path.basename(fpath)
            self.log(f"[Task 7.1] Đã xóa file: {fname}")
            self.refresh_manual_wav_display()

    def _profile_staff(self, task):
        """{acc: máy lẻ} của cấu hình chấm đang chọn cho task (đọc file, không đụng danh sách dùng chung khi task đang chạy)"""
        import cau_hinh_cham as ch
        try:
            return ch.staff_ext_map(ch.load_active(task))
        except Exception:
            return {}

    def _manual_file_defaults(self, fpath, rev_staff):
        """Giá trị gợi ý cho 1 file 7.1 theo tên file: (acc, SĐT, 'dd/mm/yyyy HH:MM:SS', chiều gọi).
        NV chỉ lấy theo danh sách NV của cấu hình chọn cho 7.1; SĐT chỉ điền sẵn khi đúng dạng số điện thoại
        (file gọi máy lẻ - máy lẻ như ..._4263_3028 không điền '3028' -> không chặn chạy)"""
        fname = os.path.basename(fpath)
        _acc, phone, dt = parse_filename_info(fname)
        acc = rev_staff.get(filename_ext(fname), "")
        phone = "" if phone == "Không rõ" or not re.fullmatch(r"0\d{9,10}", normalize_phone_number(phone)) else phone
        return acc, phone, dt.strftime("%d/%m/%Y %H:%M:%S") if dt else "", call_direction(fname)

    def refresh_manual_wav_display(self):
        """Bảng file ghi âm của Task 7.1: mỗi file 1 dòng gồm NV · SĐT KH · Ngày giờ gọi (tự điền theo tên file, sửa / điền
        tay được - file đã đổi tên như log.wav thì điền tay) + nút xóa"""
        for w in self.frame_wav_items.winfo_children():
            w.destroy()

        cnt = len(self.custom_manual_wav_files)
        if cnt == 0:
            self.btn_choose_manual_wav.configure(text="📂 Chọn file ghi âm", fg_color="#334155")
            self.frame_wav_items.pack_forget()
            self.task_vars["task_ra_soat_manual"].set(False)
            return

        self.btn_choose_manual_wav.configure(text=f"📂 Đã chọn {cnt} file log", fg_color=self.COLOR_SUCCESS)
        self.frame_wav_items.pack(fill="x", padx=45, pady=(2, 6))

        staff = self._profile_staff("task71")
        rev_staff = {ext: acc for acc, ext in staff.items()}
        acc_values = sorted(staff, key=str.lower)
        small = ctk.CTkFont(size=11)
        grid = ctk.CTkFrame(self.frame_wav_items, fg_color="#1E293B", corner_radius=6)
        grid.pack(fill="x")
        heads = (("File ghi âm", 330, "Tên file + dung lượng."),
                 ("NV", 130, "Acc NV trong cuộc gọi. Tự nhận theo máy lẻ trong tên file (danh sách NV của cấu hình chấm "
                             "chọn cho Task 7.1); file đổi tên thì chọn / gõ tay. Để trống = 'Không rõ', vẫn chấm."),
                 ("SĐT KH", 115, "SĐT khách hàng để tra NKXL trên CCS. Để trống = không tra NKXL và KHÔNG tính là lỗi NV."),
                 ("Ngày giờ gọi", 140, "Dạng dd/mm/yyyy hh:mm (có thể kèm :ss) - giúp tìm đúng dòng NKXL của cuộc gọi. "
                                       "Không bắt buộc."),
                 ("Chiều", 60, "Gọi ra / Gọi vào theo tên file (máy lẻ đứng trước = gọi ra). File đổi tên -> trống."),
                 ("", 30, ""))
        for j, (txt, w, tip_txt) in enumerate(heads):
            lbl = ctk.CTkLabel(grid, text=txt, width=w, anchor="w", font=ctk.CTkFont(size=11, weight="bold"),
                               text_color="#38BDF8")
            lbl.grid(row=0, column=j, padx=4, pady=(4, 2), sticky="w")
            if tip_txt:
                add_tip(lbl, tip_txt)

        for i, fp in enumerate(self.custom_manual_wav_files, start=1):
            fname = os.path.basename(fp)
            size_kb = os.path.getsize(fp) / 1024 if os.path.exists(fp) else 0
            d_acc, d_phone, d_time, direction = self._manual_file_defaults(fp, rev_staff)
            defaults = {"acc": d_acc, "phone": d_phone, "time": d_time}
            # Ô người dùng CHƯA sửa luôn lấy theo gợi ý mới nhất (vd vừa đổi cấu hình 7.1 -> NV đổi theo danh sách mới);
            # ô đã sửa tay thì giữ nguyên
            info = self.manual_wav_info.get(fp) or {}
            edited = set(info.get("edited") or ())
            info = {k: (info.get(k, "") if k in edited else v) for k, v in defaults.items()}
            info["edited"] = edited
            self.manual_wav_info[fp] = info
            shown = fname if len(fname) <= 40 else fname[:18] + "…" + fname[-20:]
            add_tip(ctk.CTkLabel(grid, text=f"🎵 {shown} ({size_kb:.0f} KB)", width=330, anchor="w",
                                 font=ctk.CTkFont(family="Consolas", size=11), text_color="#E2E8F0"),
                    fp).grid(row=i, column=0, padx=4, pady=2, sticky="w")

            cb_acc = ctk.CTkComboBox(grid, values=acc_values or [""], width=130, height=24, font=small)
            cb_acc.set(info.get("acc", ""))
            cb_acc.grid(row=i, column=1, padx=4, pady=2, sticky="w")
            e_ph = ctk.CTkEntry(grid, width=115, height=24, font=small, placeholder_text="trống = không tra")
            if info.get("phone"):
                e_ph.insert(0, info["phone"])
            e_ph.grid(row=i, column=2, padx=4, pady=2, sticky="w")
            e_tm = ctk.CTkEntry(grid, width=140, height=24, font=small, placeholder_text="dd/mm/yyyy hh:mm")
            if info.get("time"):
                e_tm.insert(0, info["time"])
            e_tm.grid(row=i, column=3, padx=4, pady=2, sticky="w")

            def _sync(_e=None, p=fp, a=cb_acc, ph=e_ph, tm=e_tm, dflt=defaults):
                vals = {"acc": a.get().strip(), "phone": ph.get().strip(), "time": tm.get().strip()}
                vals["edited"] = {k for k in ("acc", "phone", "time") if vals[k] != dflt[k]}
                self.manual_wav_info[p] = vals
            cb_acc.configure(command=lambda _v, s=_sync: s())
            for w in (cb_acc, e_ph, e_tm):
                w.bind("<KeyRelease>", _sync)
                w.bind("<FocusOut>", _sync)
            ctk.CTkLabel(grid, text=direction or "-", width=60, anchor="w", font=small,
                         text_color="#A78BFA" if direction else "#64748B").grid(row=i, column=4, padx=4, pady=2, sticky="w")
            ctk.CTkButton(grid, text="✖", width=24, height=22, fg_color="#991B1B", hover_color="#DC2626",
                          font=ctk.CTkFont(size=10, weight="bold"),
                          command=lambda p=fp: self.remove_single_manual_wav(p)).grid(row=i, column=5, padx=4, pady=2)

    def _collect_manual_file_info(self):
        """Đọc bảng file 7.1 -> ({đường dẫn: {"acc", "phone", "call_time"}}, [lỗi]) để truyền cho luồng chạy"""
        out, errs = {}, []
        for fp in self.custom_manual_wav_files:
            info = self.manual_wav_info.get(fp) or {}
            phone = info.get("phone", "").strip()
            if phone and not re.fullmatch(r"0\d{9,10}", normalize_phone_number(phone)):
                errs.append(f"{os.path.basename(fp)}: SĐT '{phone}' không đúng định dạng (10-11 số)")
            dt = None
            t_raw = info.get("time", "").strip()
            if t_raw:
                for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
                    try:
                        dt = datetime.datetime.strptime(t_raw, fmt)
                        break
                    except ValueError:
                        continue
                if dt is None:
                    errs.append(f"{os.path.basename(fp)}: ngày giờ '{t_raw}' không đúng dạng dd/mm/yyyy hh:mm")
            out[fp] = {"acc": info.get("acc", "").strip(), "phone": phone, "call_time": dt}
        return out, errs

    def create_gia_han_cert_card(self):
        task_id = "task_gia_han_cert"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)

        var = ctk.BooleanVar(value=False)
        self.task_vars[task_id] = var

        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))

        cb = ctk.CTkCheckBox(
            top_row, text="1.1 Tự động gia hạn chứng thư số (EJBCA & Gen Cert)", variable=var,
            font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT
        )
        cb.pack(side="left")

        self.btn_choose_cert = ctk.CTkButton(
            top_row, text="📂 File danh sách", width=120, height=26, font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="#334155", hover_color="#475569", command=self.choose_cert_list_file
        )
        self.btn_choose_cert.pack(side="left", padx=15)

        lbl_desc = ctk.CTkLabel(
            card, text="Bắt buộc chọn file danh sách + xác nhận. Cấp mới 3 năm (.1, .2), tải .p12, gen .cer & .key (DES-CBC) nén zip, rồi xóa username cũ trên EJBCA",
            font=ctk.CTkFont(size=11), text_color="#94A3B8"
        )
        lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))

        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    def create_export_cert_vpn_card(self):
        task_id = "task_export_cert_vpn"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)

        var = ctk.BooleanVar(value=False)
        self.task_vars[task_id] = var

        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))

        ctk.CTkCheckBox(
            top_row, text="1.2 Xuất cert VPN thủ công từ file .p12", variable=var,
            font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT
        ).pack(side="left")

        self.btn_choose_p12 = ctk.CTkButton(
            top_row, text="📂 Chọn file .p12", width=120, height=26, font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="#334155", hover_color="#475569", command=self.choose_p12_files
        )
        self.btn_choose_p12.pack(side="left", padx=15)

        ctk.CTkLabel(top_row, text="Mật khẩu .p12:", font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(side="left")
        # Để trống = dùng 'Mật khẩu chung chứng thư số' trong ⚙ CÀI ĐẶT CHUNG (keyring); chỉ gõ khi file .p12 dùng mật khẩu khác
        self.entry_p12_pwd = add_tip(ctk.CTkEntry(top_row, width=150, height=26, font=ctk.CTkFont(size=11), show="•",
                                                  placeholder_text="trống = mật khẩu chung"),
                                     "Để trống = dùng 'Mật khẩu chung chứng thư số' đã lưu ở ⚙ CÀI ĐẶT CHUNG. "
                                     "Chỉ gõ vào đây khi các file .p12 lần này dùng mật khẩu khác.")
        self.entry_p12_pwd.pack(side="left", padx=(6, 0))

        ctk.CTkLabel(
            card, text="Tách .cer + .key (DES-CBC, giống KeyStore Explorer) + Pass.txt (mật khẩu) và nén .zip cho từng file .p12 (thư mục Export_Cert_VPN)",
            font=ctk.CTkFont(size=11), text_color="#94A3B8"
        ).pack(anchor="w", padx=45, pady=(0, 6))

        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    @staticmethod
    def _yesterday_str():
        return (datetime.date.today() - datetime.timedelta(days=1)).strftime("%d/%m/%Y")

    def create_daily_report_card(self):
        task_id = "task_bao_cao_ngay"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)

        var = ctk.BooleanVar(value=False)
        self.task_vars[task_id] = var

        # Hàng 1: tiêu đề + nút cài đặt acc (giống card Work 59)
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        ctk.CTkCheckBox(
            top_row, text="2. Báo cáo số liệu HTKH đầu ngày", variable=var,
            font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT
        ).pack(side="left")
        ctk.CTkButton(top_row, text="⚙ Cài đặt acc", width=95, height=26, font=ctk.CTkFont(size=11, weight="bold"),
                      fg_color="#334155", hover_color="#475569", command=self.open_config_daily_popup).pack(side="left", padx=15)

        # Hàng 2: ngày báo cáo + tùy chọn
        opt_row = ctk.CTkFrame(card, fg_color="transparent")
        opt_row.pack(fill="x", padx=45, pady=(4, 0))
        ctk.CTkLabel(opt_row, text="Ngày:", font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(side="left", padx=(0, 4))
        self.entry_daily_date = ctk.CTkEntry(opt_row, width=92, height=24, font=ctk.CTkFont(size=11))
        self._daily_default_date = self._yesterday_str()
        self.entry_daily_date.insert(0, self._daily_default_date)
        self.entry_daily_date.pack(side="left")

        self.var_daily_handover = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(opt_row, text="Bàn giao Work 59", variable=self.var_daily_handover, width=20,
                        font=ctk.CTkFont(size=11), checkbox_width=16, checkbox_height=16).pack(side="left", padx=(14, 0))
        self.var_daily_vala = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(opt_row, text="Gửi Vala", variable=self.var_daily_vala, width=20,
                        font=ctk.CTkFont(size=11), checkbox_width=16, checkbox_height=16).pack(side="left", padx=(12, 0))
        # Người nhận Vala: acc hoặc tên nhóm chat, nhiều người cách nhau ';' - trống = gửi cho chính acc CCS đang dùng
        vala_tip = ("Gửi báo cáo cho ai trên Vala:\n"
                    "• Để trống = gửi cho chính acc CCS đang dùng (như trước).\n"
                    "• Acc (vd HuyLV): tìm người có tên hiển thị dạng 'Họ tên (HuyLV)'.\n"
                    "• Tên nhóm chat: gõ ĐÚNG nguyên tên nhóm như trên Vala (không phân biệt hoa thường).\n"
                    "• Nhiều người nhận: cách nhau dấu ;  (vd: HuyLV; Nhóm trực HTKH Phòng 1). Người nào lỗi thì ghi log "
                    "và vẫn gửi người khác.\nLưu khi Enter hoặc rời ô.")
        add_tip(ctk.CTkLabel(opt_row, text="tới:", font=ctk.CTkFont(size=11), text_color="#94A3B8"),
                vala_tip).pack(side="left", padx=(4, 2))
        self.entry_daily_vala_to = add_tip(ctk.CTkEntry(opt_row, width=210, height=24, font=ctk.CTkFont(size=11),
                                                        placeholder_text="trống = chính mình; acc hoặc tên nhóm"), vala_tip)
        saved_to = str(read_config().get(DAILY_VALA_TO_KEY, "") or "")
        if saved_to:
            self.entry_daily_vala_to.insert(0, saved_to)
        self.entry_daily_vala_to.pack(side="left")

        def _save_vala_to(_e=None):
            val = "; ".join(x.strip() for x in re.split(r"[;\n]+", self.entry_daily_vala_to.get()) if x.strip())
            if val != str(read_config().get(DAILY_VALA_TO_KEY, "") or ""):
                try:
                    update_config({DAILY_VALA_TO_KEY: val})
                except Exception as e_save:
                    self.log(f"[-] Không lưu được người nhận Vala: {e_save}")
                    return
                self.log(f"[Báo cáo ngày] Người nhận Vala: {val or '(chính acc CCS đang dùng)'}.")
        self.entry_daily_vala_to.bind("<Return>", _save_vala_to)
        self.entry_daily_vala_to.bind("<FocusOut>", _save_vala_to)
        # Trực tối (sau 21h) -> tỷ lệ tính bằng SQL tới 23:59. Không tick: tool tự bật theo lịch trực CCS
        self.var_daily_ca3 = ctk.BooleanVar(value=False)
        add_tip(ctk.CTkCheckBox(opt_row, text="Trực tối (sau 21h)", variable=self.var_daily_ca3, width=20,
                                font=ctk.CTkFont(size=11), checkbox_width=16, checkbox_height=16),
                "Tỷ lệ đáp ứng tính bằng SQL tới 23:59 thay vì giờ thường (thứ 2-6 tới 20:59).\n"
                "Không cần tick: tool tự đọc lịch làm việc CCS, có NV trong Danh bạ SML (task 2.2) trực ca kết thúc "
                "sau 21h thì tự tính tới 23:59. Chỉ tick để ép khi CCS không đọc được."
                ).pack(side="left", padx=(12, 0))

        ctk.CTkLabel(
            card, text="Ngắt 59 acc trực -> chia việc ca ngày; tồn việc 21h30 (59, 439), tỷ lệ đáp ứng (rps), NV nghỉ (Sheets) -> gửi Vala",
            font=ctk.CTkFont(size=11), text_color="#94A3B8"
        ).pack(anchor="w", padx=45, pady=(2, 6))

        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    def create_saturday_card(self):
        task_id = "task_thu7"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)

        var = ctk.BooleanVar(value=False)
        self.task_vars[task_id] = var

        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        ctk.CTkCheckBox(
            top_row, text="2.1 Số liệu HTKH Thứ 7", variable=var,
            font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT
        ).pack(side="left")
        ctk.CTkButton(top_row, text="⚙ Cài đặt MySQL", width=110, height=26, font=ctk.CTkFont(size=11, weight="bold"),
                      fg_color="#334155", hover_color="#475569", command=self.open_mysql_settings_popup).pack(side="left", padx=15)

        opt_row = ctk.CTkFrame(card, fg_color="transparent")
        opt_row.pack(fill="x", padx=45, pady=(4, 0))
        ctk.CTkLabel(opt_row, text="Ngày thứ 7:", font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(side="left", padx=(0, 4))
        self.entry_thu7_date = ctk.CTkEntry(opt_row, width=92, height=24, font=ctk.CTkFont(size=11))
        # Mặc định: thứ 7 gần nhất ĐÃ QUA (giống default_saturday trong task; không import task để tool mở nhanh)
        today = datetime.date.today()
        last_sat = today - datetime.timedelta(days=(today.weekday() - 5) % 7 or 7)
        self.entry_thu7_date.insert(0, last_sat.strftime("%d/%m/%Y"))
        self.entry_thu7_date.pack(side="left")

        ctk.CTkLabel(
            card, text="Tổng đài (MySQL) + Tổng XL, tồn việc (CCS) -> tự chèn & điền khối 'SỐ LIỆU HTKH THỨ 7' trên Google Sheets (NV Nghe/Gọi theo lịch đã chốt ở 2.3)",
            font=ctk.CTkFont(size=11), text_color="#94A3B8"
        ).pack(anchor="w", padx=45, pady=(2, 6))

        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    # ==================== 2.2 KIỂM TRA TỶ LỆ ĐÁP ỨNG THẤP ====================
    def create_tldu_card(self):
        task_id = "task_tldu"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)
        var = ctk.BooleanVar(value=False)
        self.task_vars[task_id] = var

        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        ctk.CTkCheckBox(
            top_row, text="2.2 Kiểm tra tỷ lệ đáp ứng thấp", variable=var,
            font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT
        ).pack(side="left")
        ctk.CTkButton(top_row, text="⚙ Cài đặt", width=90, height=26, font=ctk.CTkFont(size=11, weight="bold"),
                      fg_color="#334155", hover_color="#475569", command=self.open_tldu_settings_popup).pack(side="left", padx=15)

        opt_row = ctk.CTkFrame(card, fg_color="transparent")
        opt_row.pack(fill="x", padx=45, pady=(4, 0))
        small = ctk.CTkFont(size=11)
        add_tip(ctk.CTkLabel(opt_row, text="Ngày:", font=small, text_color="#94A3B8"),
                "Ngày cần kiểm tra (dd/mm/yyyy). Mặc định là hôm qua.").pack(side="left", padx=(0, 4))
        self.entry_tldu_date = add_tip(ctk.CTkEntry(opt_row, width=92, height=24, font=small),
                                       "Ngày cần kiểm tra (dd/mm/yyyy). Đổi ngày rồi bấm Enter / chuyển ô: giờ SQL tự điền "
                                       "lại theo loại ngày (thứ 2-6, thứ 7, CN, ngày lễ).")
        self.entry_tldu_date.insert(0, self._yesterday_str())
        self.entry_tldu_date.pack(side="left")
        add_tip(ctk.CTkLabel(opt_row, text="Giờ SQL:", font=small, text_color="#94A3B8"),
                "Khung giờ lấy cuộc gọi để tính tỷ lệ và tìm cuộc nhỡ. Tự điền theo tab 'Giờ ca & SQL'; sửa tay được.").pack(
            side="left", padx=(12, 4))
        self.entry_tldu_from = add_tip(ctk.CTkEntry(opt_row, width=52, height=24, font=small),
                                       "Giờ bắt đầu lấy cuộc gọi (HH:MM).")
        self.entry_tldu_from.pack(side="left")
        ctk.CTkLabel(opt_row, text="→", font=small, text_color="#94A3B8").pack(side="left", padx=3)
        self.entry_tldu_to = add_tip(ctk.CTkEntry(opt_row, width=52, height=24, font=small),
                                     "Giờ kết thúc (HH:MM, tính cả phút này: 20:59 = tới trước 21:00).\n"
                                     "Nếu lịch CCS có NV trực ca kết thúc sau 21h, lúc chạy tool tự kéo tới 23:59.")
        self.entry_tldu_to.pack(side="left")
        self.var_tldu_ca3 = ctk.BooleanVar(value=False)
        add_tip(ctk.CTkCheckBox(opt_row, text="Trực tối (sau 21h)", variable=self.var_tldu_ca3, width=20, font=small,
                                checkbox_width=16, checkbox_height=16,
                                command=lambda: self._tldu_refresh_defaults(keep_ca3=True)),
                "Ép giờ SQL tới 23:59 (giờ trong tab 'Giờ ca & SQL').\n"
                "Không cần tick: lúc chạy tool tự đọc lịch làm việc CCS, có NV trong danh bạ trực ca kết thúc sau 21h "
                "(vd Ca 5, Ca 6) thì tự kéo tới 23:59.").pack(side="left", padx=(12, 0))
        self.var_tldu_force = ctk.BooleanVar(value=False)
        add_tip(ctk.CTkCheckBox(opt_row, text="Kiểm tra cả khi đạt", variable=self.var_tldu_force, width=20, font=small,
                                checkbox_width=16, checkbox_height=16),
                "Mặc định tỷ lệ ≥ 95% thì dừng (không cần giải trình). Tick để vẫn phân tích các cuộc nhỡ, "
                "trôi cuộc gọi và SML cần kiểm tra.").pack(side="left", padx=(12, 0))

        self.lbl_tldu_info = ctk.CTkLabel(card, text="", font=small, text_color="#94A3B8", anchor="w", justify="left")
        self.lbl_tldu_info.pack(anchor="w", padx=45, pady=(2, 6))
        # Đổi ngày -> tự điền lại giờ SQL + ca 3 theo loại ngày / ngày cao điểm
        self.entry_tldu_date.bind("<FocusOut>", lambda e: self._tldu_refresh_defaults())
        self.entry_tldu_date.bind("<Return>", lambda e: self._tldu_refresh_defaults())
        self._tldu_refresh_defaults()

        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    # ==================== 2.3 XẾP LỊCH TRỰC PHÒNG 1 ====================
    def create_roster_card(self):
        """Không phải task chạy theo tick: bấm nút mở cửa sổ xếp lịch riêng (thao tác nhiều bước, kéo thả, sửa tay)"""
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        ctk.CTkLabel(top_row, text="2.3 Xếp lịch trực Phòng 1", font=ctk.CTkFont(size=13, weight="bold")).pack(
            side="left", padx=(28, 0))
        add_tip(ctk.CTkButton(top_row, text="📅 Mở xếp lịch", width=120, height=26, font=ctk.CTkFont(size=11, weight="bold"),
                              fg_color=self.COLOR_ACCENT, command=self.open_roster_window),
                "Mở cửa sổ xếp lịch (không cần tick, không chạy theo nút BẮT ĐẦU):\n"
                "• xếp Thứ 7 + Chủ nhật của tuần chọn và ca trực Thứ 2 - 6 tuần sau;\n"
                "• sửa bằng kéo thả, phân việc Nghe / Gọi đi / + Chat / + Mail;\n"
                "• xuất ảnh gửi NV, Excel, nhập ca trực lên CCS (chỉ thêm, không xóa), chốt lịch.\n"
                "Dùng chung tài khoản CCS trong ⚙ CÀI ĐẶT CHUNG. Rê chuột lên từng chữ / nút trong cửa sổ để xem giải thích."
                ).pack(side="left", padx=15)
        ctk.CTkLabel(
            card, text="Lịch Thứ 7 / CN (nhóm chẵn - lẻ, đổi lịch, nghỉ phép) + ca trực tuần sau -> ảnh gửi NV, Excel, nhập CCS",
            font=ctk.CTkFont(size=11), text_color="#94A3B8"
        ).pack(anchor="w", padx=45, pady=(2, 6))

    def open_roster_window(self):
        win = getattr(self, "_roster_win", None)
        if win is not None and win.winfo_exists():      # đang mở -> đưa lên trước, không mở cửa sổ thứ 2
            win.deiconify()
            win.lift()
            win.focus_force()
            return
        try:
            import main_roster_demo as roster_ui
            self._roster_win = roster_ui.RosterWindow(self, getattr(self, "_app_icon_path", None))
        except Exception as e:
            self.log(f"[-] Không mở được cửa sổ xếp lịch: {e}")
            messagebox.showerror("Xếp lịch", f"Không mở được cửa sổ xếp lịch:\n{e}", parent=self)

    # ==================== 8. TIẾP NHẬN CHAT VALA -> CHUYỂN HỒ SƠ CHO NV ====================
    def create_vala_relay_card(self):
        """Không chạy theo tick / nút BẮT ĐẦU: mở cửa sổ riêng, chạy liên tục tới khi bấm Dừng trong cửa sổ đó"""
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        ctk.CTkLabel(top_row, text="8. Tiếp nhận chat Vala -> chuyển hồ sơ cho NV", font=ctk.CTkFont(size=13, weight="bold")).pack(
            side="left", padx=(28, 0))
        add_tip(ctk.CTkButton(top_row, text="Mở Task 8", width=120, height=26, font=ctk.CTkFont(size=11, weight="bold"),
                              fg_color=self.COLOR_ACCENT, command=self.open_vala_relay_window),
                "Mở cửa sổ Task 8 (không cần tick, không chạy theo nút BẮT ĐẦU - chạy liên tục trong cửa sổ riêng):\n"
                "• theo dõi các box chat Vala, nhận tin có link hồ sơ CCS (Work_Id 59 / 439 / 566 / 170...);\n"
                "• mở hồ sơ xem đang chia cho NV nào -> chuyển tiếp tin cho NV đó (nhắn riêng) rồi like tin gốc;\n"
                "• hồ sơ đã đóng chỉ like; lỗi chỉ ghi log. Có nhật ký (Thời gian, Link hồ sơ, Acc nhận việc) và thống kê.\n"
                "Dùng chung tài khoản CCS trong ⚙ CÀI ĐẶT CHUNG. Lần đầu nên chạy thử (tick 'Chạy thử')."
                ).pack(side="left", padx=15)
        ctk.CTkLabel(
            card, text="Box Vala có link hồ sơ -> kiểm tra NV XLC trên CCS -> chuyển tiếp ưu tiên cho NV đó, like tin gốc; ghi nhật ký + thống kê",
            font=ctk.CTkFont(size=11), text_color="#94A3B8"
        ).pack(anchor="w", padx=45, pady=(2, 6))

    def open_vala_relay_window(self):
        win = getattr(self, "_vala_relay_win", None)
        if win is not None and win.winfo_exists():
            win.deiconify()
            win.lift()
            win.focus_force()
            return
        try:
            import main_vala_relay as relay_ui
            self._vala_relay_win = relay_ui.ValaRelayWindow(self, getattr(self, "_app_icon_path", None))
        except Exception as e:
            self.log(f"[-] Không mở được cửa sổ Task 8: {e}")
            messagebox.showerror("Task 8", f"Không mở được cửa sổ Task 8:\n{e}", parent=self)

    def _tldu_refresh_defaults(self, keep_ca3=False):
        """Theo ngày đang nhập: điền giờ SQL mặc định, hiện loại ngày / cao điểm (trực tối tự bật lúc chạy theo lịch CCS)"""
        import task_kiem_tra_tldu as tl
        try:
            d = datetime.datetime.strptime(self.entry_tldu_date.get().strip(), "%d/%m/%Y").date()
        except ValueError:
            self.lbl_tldu_info.configure(text="⚠ Ngày phải có dạng dd/mm/yyyy", text_color="#FCD34D")
            return
        try:
            params, holidays = tl.load_params(), tl.load_holidays()
            dt = tl.day_type(d, holidays)
            peaks = tl.peak_reasons(d, holidays, params["invoice_days"])
            if not keep_ca3:
                self.var_tldu_ca3.set(False)
            w_from, w_to = tl.default_sql_window(d, self.var_tldu_ca3.get(), params, holidays)
        except Exception as e:
            self.lbl_tldu_info.configure(text=f"⚠ Cấu hình 2.2 lỗi: {e}", text_color="#FCD34D")
            return
        for ent, val in ((self.entry_tldu_from, w_from), (self.entry_tldu_to, w_to)):
            ent.delete(0, "end")
            ent.insert(0, val)
        info = f"{tl.DAY_TYPE_LABEL[dt]}" + (f" • Cao điểm: {'; '.join(peaks)}" if peaks else "")
        self.lbl_tldu_info.configure(text=f"{info} • Lịch trực CCS + phân tích cuộc nhỡ, trôi cuộc gọi -> đoạn gửi sếp + Excel",
                                     text_color="#94A3B8")

    def open_tldu_settings_popup(self):
        import task_kiem_tra_tldu as tl
        staff = [dict(s, shifts=list(s["shifts"]), queues=list(s["queues"])) for s in tl.load_staff()]
        hours, holidays, params = tl.load_shift_hours(), tl.load_holidays(), tl.load_params()
        breaks = tl.load_breaks()

        popup = self._new_popup()
        popup.title("Cài đặt 2.2 - Kiểm tra tỷ lệ đáp ứng thấp")
        popup.geometry("1180x760")
        popup.minsize(960, 640)
        popup.grab_set()
        # Nút Hướng dẫn mở đúng mục của tab đang xem (tabs tạo ở dưới, chỉ đọc lúc bấm)
        self._popup_header(popup, "⚙ CÀI ĐẶT KIỂM TRA TỶ LỆ ĐÁP ỨNG THẤP", lambda: "2.2 - " + tabs.get(),
                           size=15, pady=(10, 4))
        small = ctk.CTkFont(size=11)

        # ---------- Tab 1: Danh bạ SML ----------
        rows = []          # [{"data": dict, "acc", "name", "sml", "q": {queue: BooleanVar}, "frame"}]

        def _collect():
            """Đọc lại danh bạ từ các ô đang nhập (giữ lịch trực đã tick)"""
            out = []
            for r in rows:
                d = r["data"]
                d["acc"], d["name"] = r["acc"].get().strip(), r["name"].get().strip()
                d["sml"] = r["sml"].get().strip()
                d["queues"] = [q for q in tl.QUEUES if r["q"][q].get()]
                if d["acc"]:
                    out.append(d)
            return out

        def _matches(query, d_acc, d_name, d_sml):
            q = query.strip().lower()
            return not q or q in d_acc.lower() or q in d_name.lower() or q in d_sml.lower()

        def _on_tab_change():
            if tabs.get() == "Lịch trực":
                _build_roster()
            elif tabs.get() == "Giải lao":
                _build_breaks()

        tabs = ctk.CTkTabview(popup, command=_on_tab_change)
        tabs.pack(fill="both", expand=True, padx=12, pady=4)
        for name in ("Danh bạ SML", "Lịch trực", "Giải lao", "Giờ ca & SQL", "Ngày lễ", "Nâng cao"):
            tabs.add(name)

        t1 = tabs.tab("Danh bạ SML")
        ctk.CTkLabel(t1, text="Mỗi người khai 1 lần: acc, tên, số máy lẻ (SML) và queue người đó được cấu hình "
                              "(tick được cả 2: queue chính 6801 và queue chặn 6803). Chỉ acc có trong danh bạ mới được "
                              "lấy từ lịch trực CCS. Rê chuột lên tiêu đề cột để xem giải thích.",
                     font=small, text_color="#94A3B8", wraplength=1080, justify="left").pack(anchor="w", padx=6)
        search_row1 = ctk.CTkFrame(t1, fg_color="transparent")
        search_row1.pack(fill="x", padx=6, pady=(4, 0))
        entry_search1 = add_tip(ctk.CTkEntry(search_row1, width=300, height=28, font=small,
                                             placeholder_text="🔍 Tìm theo acc, tên hoặc SML..."),
                                "Gõ một phần acc, tên hoặc số máy lẻ để lọc nhanh danh sách (không phân biệt hoa thường).")
        entry_search1.pack(side="left")
        lbl_count1 = ctk.CTkLabel(search_row1, text="", font=small, text_color="#94A3B8")
        lbl_count1.pack(side="left", padx=10)
        head = ctk.CTkFrame(t1, fg_color="transparent")
        head.pack(fill="x", padx=6, pady=(4, 0))
        for txt, w, tip_txt in (
                ("Acc", 150, "Tài khoản NV, viết đúng như trên lịch làm việc CCS (vd AnhLVb) để tool ghép được lịch trực."),
                ("Tên", 260, "Họ tên (chỉ để dễ nhìn, không bắt buộc)."),
                ("SML", 90, "Số máy lẻ của NV (chỉ gồm chữ số, vd 7601). Tổng đài đổ chuông tới số này; "
                            "người chưa có SML bị bỏ qua khi đối chiếu."),
                ("Queue 6801", 90, "Tick các queue SML này được cấu hình nghe: 6801 = queue chính (thường Phòng 1), "
                                   "6803 = queue chặn / tràn (thường Phòng 2). Tick được cả 2. "
                                   "Không tick queue nào thì tool bỏ qua người này."),
                ("Queue 6803", 90, "Queue chặn / tràn 6803: cuộc gọi đổ sang sau 45 giây ở queue chính.")):
            add_tip(ctk.CTkLabel(head, text=txt, width=w, anchor="w", font=ctk.CTkFont(size=11, weight="bold")),
                    tip_txt).pack(side="left", padx=3)
        list_frame = ctk.CTkScrollableFrame(t1, fg_color="#0F172A")
        list_frame.pack(fill="both", expand=True, padx=6, pady=4)

        def _filter_list(*_):
            q = entry_search1.get()
            shown = 0
            for r in rows:
                r["frame"].pack_forget()
            for r in rows:      # pack lại theo đúng thứ tự
                if _matches(q, r["acc"].get(), r["name"].get(), r["sml"].get()):
                    r["frame"].pack(fill="x", pady=1)
                    shown += 1
            lbl_count1.configure(text=f"Đang hiện {shown} / {len(rows)} người")

        def _add_row(d):
            fr = ctk.CTkFrame(list_frame, fg_color="transparent")
            fr.pack(fill="x", pady=1)
            e_acc = ctk.CTkEntry(fr, width=150, height=26, font=small)
            e_acc.insert(0, d["acc"])
            e_acc.pack(side="left", padx=3)
            e_name = ctk.CTkEntry(fr, width=260, height=26, font=small)
            e_name.insert(0, d["name"])
            e_name.pack(side="left", padx=3)
            e_sml = ctk.CTkEntry(fr, width=90, height=26, font=small)
            e_sml.insert(0, d["sml"])
            e_sml.pack(side="left", padx=3)
            q_vars = {}
            for q in tl.QUEUES:
                v = ctk.BooleanVar(value=q in d.get("queues", []))
                ctk.CTkCheckBox(fr, text=q, variable=v, width=90, font=small, checkbox_width=18,
                                checkbox_height=18).pack(side="left", padx=3)
                q_vars[q] = v
            row = {"data": d, "acc": e_acc, "name": e_name, "sml": e_sml, "q": q_vars, "frame": fr}

            def _del():
                if messagebox.askyesno("Xóa", f"Xóa '{e_acc.get().strip() or '(trống)'}' khỏi danh bạ?", parent=popup):
                    rows.remove(row)
                    fr.destroy()
                    _filter_list()
            ctk.CTkButton(fr, text="✖", width=28, height=24, fg_color="#991B1B", hover_color="#DC2626",
                          command=_del).pack(side="left", padx=6)
            rows.append(row)

        for d in staff:
            _add_row(d)
        entry_search1.bind("<KeyRelease>", _filter_list)
        _filter_list()

        def _new_person():
            entry_search1.delete(0, "end")      # bỏ lọc để thấy dòng mới
            _add_row({"acc": "", "name": "", "sml": "", "queues": ["6801"], "shifts": list(tl.DEFAULT_SHIFTS)})
            _filter_list()
            rows[-1]["acc"].focus_set()

        def _add_unknown():
            have = {r["sml"].get().strip() for r in rows}
            new = [x for x in tl.load_unknown_smls() if x["sml"] not in have]
            if not new:
                messagebox.showinfo("SML lạ", "Lần chạy gần nhất không có SML lạ nào (hoặc đã có hết trong danh bạ).", parent=popup)
                return
            entry_search1.delete(0, "end")
            for x in new:
                _add_row({"acc": x.get("acc", ""), "name": "", "sml": x["sml"], "queues": [], "shifts": []})
            _filter_list()
            messagebox.showinfo("SML lạ", f"Đã thêm {len(new)} dòng ở cuối danh sách (chỉ có SML).\n"
                                          "Hãy nhập acc, tick queue cho từng người (và tick Hành chính ở tab Lịch trực nếu cần) "
                                          "rồi Lưu. Dòng chưa nhập acc sẽ không được lưu.", parent=popup)

        btn_row1 = ctk.CTkFrame(t1, fg_color="transparent")
        btn_row1.pack(anchor="w", padx=6, pady=(0, 4))
        add_tip(ctk.CTkButton(btn_row1, text="＋ Thêm người", width=130, fg_color="#334155", hover_color="#475569",
                              command=_new_person), "Thêm 1 dòng trống ở cuối danh sách.").pack(side="left")
        add_tip(ctk.CTkButton(btn_row1, text="＋ Thêm SML lạ (lần chạy gần nhất)", width=230, fg_color="#334155",
                              hover_color="#475569", command=_add_unknown),
                "Lần chạy 2.2 gần nhất, tổng đài đã đổ chuông tới các SML chưa có trong danh bạ (tool không biết giờ trực "
                "của họ nên không tính vào nguyên nhân). Bấm để thêm các SML đó vào cuối danh sách; acc tự nhập tay "
                "(không lấy từ MySQL vì bảng tài khoản tổng đài lưu người cũ của SML).").pack(side="left", padx=8)

        # ---------- Tab 2: Lịch trực (chỉ ca hành chính thứ 2-6; các ca khác đọc từ CCS) ----------
        t2 = tabs.tab("Lịch trực")
        ctk.CTkLabel(t2, text="Chỉ tick NV làm HÀNH CHÍNH thứ 2-6 (ca này không xếp trên CCS). Mọi ca khác (Ca 4, Ca 5, Ca 6, "
                              "Ca 3 Plus, ca trực thứ 7 / CN / ngày lễ...) tool tự đọc từ 'Lịch làm việc' trên CCS theo ngày "
                              "kiểm tra. Hôm đó NV có ca CCS chồng giờ hành chính (vd Ca 3 Plus 7h30-16h30) thì dùng giờ CCS. "
                              "Thứ 7: NV không có trên CCS mà có nghe / gọi -> tính ca sáng 8h-12h (ca chiều lấy từ CCS). "
                              "NV cả ngày không nghe / bận / gọi cuộc nào -> coi là nghỉ.",
                     font=small, text_color="#94A3B8", wraplength=1080, justify="left").pack(anchor="w", padx=6)
        search_row2 = ctk.CTkFrame(t2, fg_color="transparent")
        search_row2.pack(fill="x", padx=6, pady=(4, 0))
        entry_search2 = add_tip(ctk.CTkEntry(search_row2, width=300, height=28, font=small,
                                             placeholder_text="🔍 Tìm theo acc, tên hoặc SML..."),
                                "Gõ một phần acc, tên hoặc số máy lẻ để lọc nhanh.")
        entry_search2.pack(side="left")
        combo_q2 = add_tip(ctk.CTkComboBox(search_row2, values=["Tất cả queue", "Queue 6801", "Queue 6803"], width=150,
                                           height=28, font=small, state="readonly"),
                           "Chỉ hiện người thuộc queue đã chọn.")
        combo_q2.set("Tất cả queue")
        combo_q2.pack(side="left", padx=8)
        lbl_count2 = ctk.CTkLabel(search_row2, text="", font=small, text_color="#94A3B8")
        lbl_count2.pack(side="left", padx=6)
        roster = ctk.CTkScrollableFrame(t2, fg_color="#0F172A")
        roster.pack(fill="both", expand=True, padx=6, pady=4)
        roster_rows = []        # [(dữ liệu người, [widget của dòng], biến tick hành chính)]

        def _filter_roster(*_):
            q = entry_search2.get()
            qsel = combo_q2.get()
            shown = 0
            for d, widgets, _v in roster_rows:
                ok = _matches(q, d["acc"], d["name"], d["sml"]) and (
                    qsel == "Tất cả queue" or qsel.endswith(tuple(d["queues"]) or ("-",)))
                for w in widgets:
                    if ok:
                        w.grid()
                    else:
                        w.grid_remove()
                shown += ok
            lbl_count2.configure(text=f"Đang hiện {shown} / {len(roster_rows)} người")

        def _build_roster():
            for w in roster.winfo_children():
                w.destroy()
            roster_rows.clear()
            people = _collect()
            add_tip(ctk.CTkLabel(roster, text="Người (SML) • queue", font=ctk.CTkFont(size=11, weight="bold"), width=260,
                                 anchor="w"),
                    "Chữ vàng = chưa có SML hoặc chưa tick queue (tool bỏ qua người này).").grid(
                row=0, column=0, padx=4, pady=2, sticky="w")
            add_tip(ctk.CTkLabel(roster, text="Hành chính\n(Thứ 2-6)", font=ctk.CTkFont(size=10, weight="bold"), width=90),
                    "Tick = NV làm hành chính thứ 2-6 (giờ ở tab 'Giờ ca & SQL', mặc định 08:00-17:00). "
                    "Ngày nào NV có ca trên CCS chồng giờ này thì tool dùng giờ ca CCS thay cho hành chính.").grid(
                row=0, column=1, padx=2, pady=2)
            for i, d in enumerate(people, start=1):
                qs = "+".join(d["queues"]) or "chưa có queue"
                warn = not d["sml"] or not d["queues"]
                widgets = [ctk.CTkLabel(roster, text=f"{d['acc']} ({d['sml'] or 'chưa có SML'}) • {qs}", font=small,
                                        width=260, anchor="w", text_color="#FCD34D" if warn else "#E2E8F0")]
                widgets[0].grid(row=i, column=0, padx=4, sticky="w")
                v = ctk.BooleanVar(value=tl.HC_KEY in d["shifts"])

                def _toggle(dd=d, vv=v):
                    if vv.get() and tl.HC_KEY not in dd["shifts"]:
                        dd["shifts"].append(tl.HC_KEY)
                    elif not vv.get() and tl.HC_KEY in dd["shifts"]:
                        dd["shifts"].remove(tl.HC_KEY)
                cb = ctk.CTkCheckBox(roster, text="", variable=v, width=24, checkbox_width=18, checkbox_height=18,
                                     command=_toggle)
                cb.grid(row=i, column=1, padx=2, pady=1)
                widgets.append(cb)
                roster_rows.append((d, widgets, v))
            _filter_roster()

        def _tick_shown(value):
            for d, widgets, v in roster_rows:
                if widgets[0].winfo_ismapped():
                    v.set(value)
                    if value and tl.HC_KEY not in d["shifts"]:
                        d["shifts"].append(tl.HC_KEY)
                    elif not value and tl.HC_KEY in d["shifts"]:
                        d["shifts"].remove(tl.HC_KEY)

        add_tip(ctk.CTkButton(search_row2, text="☑ Tick tất cả đang hiện", width=150, height=28, fg_color="#334155",
                              hover_color="#475569", command=lambda: _tick_shown(True)),
                "Tick Hành chính cho mọi người đang hiện (sau khi lọc).").pack(side="left", padx=(12, 4))
        add_tip(ctk.CTkButton(search_row2, text="☐ Bỏ tick tất cả đang hiện", width=160, height=28, fg_color="#334155",
                              hover_color="#475569", command=lambda: _tick_shown(False)),
                "Bỏ tick Hành chính cho mọi người đang hiện (sau khi lọc).").pack(side="left")
        entry_search2.bind("<KeyRelease>", _filter_roster)
        combo_q2.configure(command=lambda _v: _filter_roster())

        # ---------- Tab Giải lao: cột = 'ca nghỉ', tick ô của NV -> nhập giờ nghỉ riêng; áp dụng MỌI NGÀY ----------
        tb = tabs.tab("Giải lao")
        ctk.CTkLabel(tb, text="Mỗi cột là 1 'ca nghỉ'. Tick ô của NV ở cột nào thì giờ nghỉ của cột đó áp dụng cho NV đó MỌI NGÀY "
                              "(không phân biệt tháng, không phụ thuộc hôm đó NV làm ca nào). Tick xong ô giờ tự điền giờ mặc định "
                              "của cột, sửa riêng cho từng NV được. NV không tick cột nào -> nghỉ theo 'Hành chính Tập đoàn'. "
                              "Cú pháp: 09:05-09:20; 14:05-14:20 (nhận cả 9h05 - 9h20). Dùng khi tổng đài quét tới NV trực ca mà "
                              "máy không online: đúng giờ nghỉ (± độ lệch ở tab Nâng cao) -> ghi 'đang giờ giải lao'.",
                     font=small, text_color="#94A3B8", wraplength=1080, justify="left").pack(anchor="w", padx=6)
        search_rowb = ctk.CTkFrame(tb, fg_color="transparent")
        search_rowb.pack(fill="x", padx=6, pady=(4, 0))
        entry_search_b = add_tip(ctk.CTkEntry(search_rowb, width=300, height=28, font=small,
                                              placeholder_text="🔍 Tìm theo acc, tên hoặc SML..."),
                                 "Gõ một phần acc, tên hoặc số máy lẻ để lọc nhanh.")
        entry_search_b.pack(side="left")
        combo_qb = add_tip(ctk.CTkComboBox(search_rowb, values=["Tất cả queue", "Queue 6801", "Queue 6803"], width=150,
                                           height=28, font=small, state="readonly"),
                           "Chỉ hiện người thuộc queue đã chọn.")
        combo_qb.set("Tất cả queue")
        combo_qb.pack(side="left", padx=8)
        lbl_count_b = ctk.CTkLabel(search_rowb, text="", font=small, text_color="#94A3B8")
        lbl_count_b.pack(side="left", padx=6)

        # Bảng cuộn được cả 2 chiều (nhiều cột ca nghỉ có thể rộng hơn cửa sổ)
        holder = ctk.CTkFrame(tb, fg_color="#0F172A")
        holder.pack(fill="both", expand=True, padx=6, pady=4)
        holder.grid_rowconfigure(0, weight=1)
        holder.grid_columnconfigure(0, weight=1)
        brk_canvas = tk.Canvas(holder, bg="#0F172A", highlightthickness=0)
        brk_vsb = ctk.CTkScrollbar(holder, orientation="vertical", command=brk_canvas.yview)
        brk_hsb = ctk.CTkScrollbar(holder, orientation="horizontal", command=brk_canvas.xview)
        brk_canvas.configure(yscrollcommand=brk_vsb.set, xscrollcommand=brk_hsb.set)
        brk_canvas.grid(row=0, column=0, sticky="nsew")
        brk_vsb.grid(row=0, column=1, sticky="ns")
        brk_hsb.grid(row=1, column=0, sticky="ew")
        brk_inner = tk.Frame(brk_canvas, bg="#0F172A")
        brk_canvas.create_window((0, 0), window=brk_inner, anchor="nw")
        brk_inner.bind("<Configure>", lambda e: brk_canvas.configure(scrollregion=brk_canvas.bbox("all")))

        def _brk_wheel(e):
            """Lăn chuột trong bảng giải lao (giữ Shift = cuộn ngang); không đụng tới các vùng cuộn khác"""
            try:
                if not brk_canvas.winfo_exists():
                    return
                w = brk_canvas.winfo_containing(e.x_root, e.y_root)
            except Exception:
                return
            while w is not None and w is not brk_canvas:
                w = getattr(w, "master", None)
            if w is brk_canvas:
                step = int(-e.delta / 120) or (-1 if e.delta > 0 else 1)
                (brk_canvas.xview_scroll if e.state & 0x1 else brk_canvas.yview_scroll)(step, "units")
        popup.bind_all("<MouseWheel>", _brk_wheel, add="+")

        brk_cols = [dict(c) for c in breaks["columns"]]
        brk_staff = {acc: dict(cells) for acc, cells in breaks["staff"].items()}
        brk_cells = {}      # (acc_lower, id cột) -> (biến tick, ô giờ)
        brk_head = {}       # id cột -> (ô tên, ô giờ mặc định)
        brk_rows = []       # (dữ liệu người, [widget của dòng])
        brk_state = {"built": False, "sig": None}

        def _sync_breaks():
            """Đọc lại các ô đang nhập trên bảng giải lao vào brk_cols / brk_staff"""
            if not brk_state["built"]:
                return
            for c in brk_cols:
                if c["id"] in brk_head:
                    ne, de = brk_head[c["id"]]
                    c["name"] = ne.get().strip() or c["name"]
                    c["default"] = de.get().strip()
            for (acc, cid), (v, e) in brk_cells.items():
                cells = brk_staff.setdefault(acc, {})
                if v.get():
                    cells[cid] = e.get().strip()
                else:
                    cells.pop(cid, None)
                if not cells:
                    brk_staff.pop(acc, None)

        def _filter_breaks(*_):
            q, qsel, shown = entry_search_b.get(), combo_qb.get(), 0
            for d, widgets in brk_rows:
                ok = _matches(q, d["acc"], d["name"], d["sml"]) and (
                    qsel == "Tất cả queue" or qsel.endswith(tuple(d["queues"]) or ("-",)))
                for w in widgets:
                    if ok:
                        w.grid()
                    else:
                        w.grid_remove()
                shown += ok
            lbl_count_b.configure(text=f"Đang hiện {shown} / {len(brk_rows)} người")

        def _build_breaks(force=False):
            people = _collect()
            sig = (tuple((d["acc"].lower(), d["sml"]) for d in people), tuple(c["id"] for c in brk_cols))
            if brk_state["built"] and not force and sig == brk_state["sig"]:
                _filter_breaks()
                return
            _sync_breaks()
            for w in brk_inner.winfo_children():
                w.destroy()
            brk_cells.clear()
            brk_head.clear()
            brk_rows.clear()
            bold = ctk.CTkFont(size=11, weight="bold")
            add_tip(ctk.CTkLabel(brk_inner, text="Ca nghỉ →", font=bold, width=230, anchor="w", fg_color="#0F172A"),
                    "Tên các cột ca nghỉ (sửa trực tiếp trong ô). Nút ✖ cạnh tên để xóa cột.").grid(
                row=0, column=0, padx=4, pady=2, sticky="w")
            add_tip(ctk.CTkLabel(brk_inner, text="Giờ mặc định của cột", font=bold, width=230, anchor="w", fg_color="#0F172A"),
                    "Giờ nghỉ mặc định của từng cột: tick ô của NV thì ô giờ tự điền giá trị này. "
                    "Cột 'Hành chính Tập đoàn' còn là giờ nghỉ của NV không tick cột nào. "
                    "Cột Sáng / Chiều để trống vì mỗi NV một giờ riêng.").grid(row=1, column=0, padx=4, pady=(0, 6), sticky="w")
            for j, c in enumerate(brk_cols, start=1):
                hf = ctk.CTkFrame(brk_inner, fg_color="#0F172A")
                hf.grid(row=0, column=j, padx=3, pady=2, sticky="w")
                ne = add_tip(ctk.CTkEntry(hf, width=150, height=26, font=bold), "Tên ca nghỉ (chỉ để dễ nhìn).")
                ne.insert(0, c["name"])
                ne.pack(side="left")
                if c["id"] != tl.TAPDOAN_COL:
                    add_tip(ctk.CTkButton(hf, text="✖", width=24, height=24, fg_color="#7F1D1D", hover_color="#DC2626",
                                          command=lambda cid=c["id"]: _del_col(cid)),
                            "Xóa cột ca nghỉ này (giờ đã nhập ở cột này cho các NV cũng bị xóa).").pack(side="left", padx=2)
                de = add_tip(ctk.CTkEntry(brk_inner, width=176, height=26, font=small,
                                          placeholder_text="(nhập theo từng NV)" if not c["default"] else None),
                             "Giờ nghỉ mặc định của cột, vd 10:00-10:15; 15:00-15:15")
                if c["default"]:
                    de.insert(0, c["default"])
                de.grid(row=1, column=j, padx=3, pady=(0, 6), sticky="w")
                brk_head[c["id"]] = (ne, de)
            for i, d in enumerate(people, start=2):
                acc = d["acc"].lower()
                lab = ctk.CTkLabel(brk_inner, text=f"{d['acc']} ({d['sml'] or 'chưa có SML'})", font=small, width=230,
                                   anchor="w", fg_color="#0F172A")
                lab.grid(row=i, column=0, padx=4, sticky="w")
                widgets = [lab]
                cells = brk_staff.get(acc, {})
                for j, c in enumerate(brk_cols, start=1):
                    cf = ctk.CTkFrame(brk_inner, fg_color="#0F172A")
                    cf.grid(row=i, column=j, padx=3, pady=1, sticky="w")
                    v = ctk.BooleanVar(value=c["id"] in cells)
                    e = ctk.CTkEntry(cf, width=150, height=24, font=small)
                    if c["id"] in cells and cells[c["id"]]:
                        e.insert(0, cells[c["id"]])

                    def _toggle(vv=v, ee=e, cid=c["id"]):
                        if vv.get():
                            ee.configure(state="normal")
                            if not ee.get().strip():
                                ee.insert(0, brk_head[cid][1].get().strip())
                            ee.focus_set()
                        else:
                            ee.configure(state="disabled")
                    ctk.CTkCheckBox(cf, text="", variable=v, width=22, checkbox_width=18, checkbox_height=18,
                                    command=_toggle).pack(side="left")
                    e.pack(side="left")
                    if not v.get():
                        e.configure(state="disabled")
                    brk_cells[(acc, c["id"])] = (v, e)
                    widgets.append(cf)
                brk_rows.append((d, widgets))
            brk_state["built"], brk_state["sig"] = True, sig
            _filter_breaks()

        def _add_col():
            dlg = ctk.CTkInputDialog(text="Tên ca nghỉ mới (vd: Nghỉ giữa ca tối):", title="Thêm ca nghỉ")
            name = (dlg.get_input() or "").strip()
            try:
                popup.grab_set()
            except tk.TclError:
                pass
            if not name:
                return
            _sync_breaks()
            brk_cols.append({"id": f"c{int(time.time() * 1000)}", "name": name, "default": ""})
            _build_breaks(force=True)

        def _del_col(cid):
            col = next((c for c in brk_cols if c["id"] == cid), None)
            if not col or not messagebox.askyesno("Xóa ca nghỉ", f"Xóa cột '{col['name']}'?", parent=popup):
                return
            _sync_breaks()
            brk_cols[:] = [c for c in brk_cols if c["id"] != cid]
            for cells in brk_staff.values():
                cells.pop(cid, None)
            _build_breaks(force=True)

        add_tip(ctk.CTkButton(search_rowb, text="＋ Thêm ca nghỉ", width=130, height=28, fg_color="#334155",
                              hover_color="#475569", command=_add_col),
                "Tự thêm 1 cột ca nghỉ (đặt tên, nhập giờ mặc định ở dòng 'Giờ mặc định của cột'), rồi tick cho NV.").pack(
            side="left", padx=(12, 0))
        entry_search_b.bind("<KeyRelease>", _filter_breaks)
        combo_qb.configure(command=lambda _v: _filter_breaks())

        # ---------- Tab: Giờ ca & giờ SQL ----------
        t3 = tabs.tab("Giờ ca & SQL")
        hour_entries = {}
        grid3 = ctk.CTkFrame(t3, fg_color="transparent")
        grid3.pack(anchor="w", padx=6, pady=6)
        add_tip(ctk.CTkLabel(grid3, text="Giờ các ca KHÔNG xếp trên CCS (HH:MM, 24:00 = hết ngày):",
                             font=ctk.CTkFont(size=12, weight="bold")),
                "Các ca khác (Ca 4, Ca 5, Ca 6, Ca 3 Plus...) lấy giờ từ tên ca trên lịch làm việc CCS, "
                "vd 'Ca 4 (Từ thứ 2 - 6: 12h - 21h00)' -> 12:00-21:00.").grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 4))
        shift_tips = {
            tl.HC_KEY: "Giờ hành chính thứ 2-6 của NV tick ở tab Lịch trực (mặc định 08:00-17:00; 7h30-8h do Ca 3 Plus "
                       "trên CCS trực sớm). Được online muộn vài phút đầu ca (tab Nâng cao).",
            "sat_am": "Thứ 7: NV không có ca trên CCS nhưng có nghe / gọi trong ngày -> coi là làm ca sáng này. "
                      "Ca chiều thứ 7 luôn xếp trên CCS ('Ca trực 13h - 17h') nên tool không tự suy ra ca chiều.",
        }
        for i, (key, sname, _, _) in enumerate(tl.SHIFT_DEFS, start=1):
            add_tip(ctk.CTkLabel(grid3, text=sname, width=200, anchor="w", font=small),
                    shift_tips.get(key, "")).grid(row=i, column=0, sticky="w")
            e1 = ctk.CTkEntry(grid3, width=64, height=26, font=small)
            e1.insert(0, hours[key][0])
            e1.grid(row=i, column=1, padx=3, pady=2)
            ctk.CTkLabel(grid3, text="→", font=small).grid(row=i, column=2)
            e2 = ctk.CTkEntry(grid3, width=64, height=26, font=small)
            e2.insert(0, hours[key][1])
            e2.grid(row=i, column=3, padx=3, pady=2)
            hour_entries[key] = (e1, e2)
        sql_entries = {}
        base = len(tl.SHIFT_DEFS) + 2
        add_tip(ctk.CTkLabel(grid3, text="Giờ chạy SQL mặc định theo loại ngày:", font=ctk.CTkFont(size=12, weight="bold")),
                "Khung giờ lấy cuộc gọi để tính tỷ lệ đáp ứng và tìm cuộc nhỡ (tự điền vào card 2.2 và dùng cho tỷ lệ SQL "
                "của task 2). Giờ kết thúc tính cả phút đó: 20:59 = tới trước 21:00.").grid(
            row=base, column=0, columnspan=4, sticky="w", pady=(10, 4))
        for i, (pkey, label) in enumerate((("sql_wd", "Thứ 2-6"), ("sql_sat", "Thứ 7"), ("sql_sun", "Chủ nhật"),
                                            ("sql_hol", "Ngày lễ")), start=base + 1):
            ctk.CTkLabel(grid3, text=label, width=200, anchor="w", font=small).grid(row=i, column=0, sticky="w")
            e1 = ctk.CTkEntry(grid3, width=64, height=26, font=small)
            e1.insert(0, params[pkey][0])
            e1.grid(row=i, column=1, padx=3, pady=2)
            ctk.CTkLabel(grid3, text="→", font=small).grid(row=i, column=2)
            e2 = ctk.CTkEntry(grid3, width=64, height=26, font=small)
            e2.insert(0, params[pkey][1])
            e2.grid(row=i, column=3, padx=3, pady=2)
            sql_entries[pkey] = (e1, e2)
        r_ca3 = base + 5
        add_tip(ctk.CTkLabel(grid3, text="Có trực tối (sau 21h): SQL tới", width=200, anchor="w", font=small),
                "Ngày lịch CCS có NV trong danh bạ trực ca kết thúc sau 21h (hoặc tick 'Trực tối' trên card) -> "
                "giờ SQL kéo tới giờ này. Áp dụng cho cả task 2.").grid(row=r_ca3, column=0, sticky="w")
        e_ca3_end = ctk.CTkEntry(grid3, width=64, height=26, font=small)
        e_ca3_end.insert(0, params["sql_wd_ca3_end"])
        e_ca3_end.grid(row=r_ca3, column=3, padx=3, pady=2)

        # ---------- Tab 4: Ngày lễ ----------
        t4 = tabs.tab("Ngày lễ")
        ctk.CTkLabel(t4, text="Mỗi dòng 1 ngày: 'dd/mm' = năm nào cũng nghỉ (vd 30/04); 'dd/mm/yyyy' = riêng 1 năm "
                              "(Tết Nguyên đán, Giỗ Tổ theo âm lịch: thêm mỗi năm). Dùng để tính gia hạn kê khai thuế, "
                              "lịch trực ngày lễ và bỏ qua ngày lễ khi so sánh tải.",
                     font=small, text_color="#94A3B8", wraplength=900, justify="left").pack(anchor="w", padx=6, pady=(0, 4))
        txt_hol = ctk.CTkTextbox(t4, height=360, font=ctk.CTkFont(family="Consolas", size=12))
        txt_hol.insert("1.0", "\n".join(holidays))
        txt_hol.pack(fill="both", expand=True, padx=6, pady=4)

        # ---------- Tab 5: Nâng cao ----------
        t5 = tabs.tab("Nâng cao")
        adv_entries = {}
        grid5 = ctk.CTkFrame(t5, fg_color="transparent")
        grid5.pack(anchor="w", padx=6, pady=6)
        for i, (pkey, label, tip_txt) in enumerate((
                ("threshold", "Ngưỡng tỷ lệ đạt (%)",
                 "Tỷ lệ đáp ứng ≥ ngưỡng này là đạt (không cần giải trình). Mặc định 95.\n"
                 "DÙNG CHUNG cho cả tool: Task 2 (cảnh báo cần giải trình), 2.1 (ô Nhận xét), 2.2, KPI (lấy dòng giải "
                 "trình) và Đề xuất số người ở 2.3 - sửa 1 chỗ ở đây là tất cả đổi theo."),
                ("troi_sec", "Trôi cuộc gọi: chuông reo quá (giây)",
                 "Lượt đổ chuông NO ANSWER dài hơn số giây này = NV không nhấc máy dù máy vẫn online (trôi cuộc gọi, "
                 "lỗi nặng - liệt kê ở sheet 'Trôi cuộc gọi'). Mặc định 13 giây, theo thủ tục cdrlog.NoAnswer_AC. "
                 "NO ANSWER 0 giây = máy không online; 1 tới mốc này = vừa đổ chuông thì KH ngắt (NV chưa kịp nghe)."),
                ("break_tolerance_min", "Giờ giải lao: cho xê dịch ± (phút)",
                 "NV nghỉ sớm / muộn hơn giờ nghỉ đã cấu hình bao nhiêu phút mà vẫn tính là 'đang giờ giải lao'. Mặc định 5."),
                ("hc_grace_min", "Ca hành chính: cho online muộn tối đa (phút đầu ca)",
                 "NV làm HÀNH CHÍNH (tick trong tool, kể cả thứ 7 sáng) chưa online trong số phút đầu ca này "
                 "(vd 8h00-8h05, quẹt thẻ 8h05) -> ghi 'vừa vào ca, chưa kịp online', không tính là 'không online'. "
                 "Ca trực trên CCS (Ca 3 Plus 7h30, Ca 4...) không được lùi: đúng giờ vào ca là phải online. Mặc định 5."),
                ("offline_alert_min", "SML cần kiểm tra: không online liên tục ≥ (phút)",
                 "Trong giờ trực của NV, tổng đài vẫn quét tới SML mà máy không online liên tục quá số phút này -> "
                 "ghi 'Cần check Acc - SML' (mục cần kiểm tra + sheet 'SML cần kiểm tra', không đưa vào đoạn gửi sếp). "
                 "Mặc định 120 phút."),
                ("lookup_before_min", "Tra từng cuộc: số phút TRƯỚC giờ nhỡ",
                 "Khi tra đường đi của 1 cuộc nhỡ theo SĐT: lấy dữ liệu từ bao nhiêu phút trước giờ nhỡ."),
                ("lookup_after_min", "Tra từng cuộc: số phút SAU giờ nhỡ",
                 "Khi tra đường đi của 1 cuộc nhỡ theo SĐT: lấy dữ liệu tới bao nhiêu phút sau giờ nhỡ."),
                ("cluster_gap_min", "Gom 1 mốc nếu các cuộc nhỡ cách nhau ≤ (phút)",
                 "Các cuộc nhỡ gần nhau gom thành 1 mốc thời gian (sheet 'Mốc thời gian') để so sánh tải. "
                 "Số nhỏ -> nhiều mốc lẻ; số lớn -> ít mốc, mỗi mốc dài hơn."),
                ("compare_days", "So tải thứ 2-6: số ngày làm việc trước",
                 "Ngày thường so lượng cuộc gọi với bao nhiêu ngày làm việc liền trước (bỏ thứ 7, CN, ngày lễ)."),
                ("compare_weeks", "So tải thứ 7 / CN / lễ: số tuần trước",
                 "Thứ 7 / CN / ngày lễ so với cùng thứ của bao nhiêu tuần trước."),
                ("invoice_days", "Cao điểm xuất hóa đơn: số ngày cuối tháng",
                 "Bao nhiêu ngày cuối tháng được coi là cao điểm KH xuất hóa đơn (nêu trong đoạn gửi sếp)."))):
            add_tip(ctk.CTkLabel(grid5, text=label, width=360, anchor="w", font=small), tip_txt).grid(
                row=i, column=0, sticky="w", pady=3)
            e = add_tip(ctk.CTkEntry(grid5, width=80, height=26, font=small), tip_txt)
            e.insert(0, str(params[pkey]))
            e.grid(row=i, column=1, padx=6)
            adv_entries[pkey] = e

        # ---------- Lưu ----------
        def _save():
            people = _collect()
            seen = set()
            for d in people:
                if d["acc"].lower() in seen:
                    messagebox.showerror("Trùng acc", f"Acc '{d['acc']}' bị khai 2 lần trong danh bạ.", parent=popup)
                    return
                seen.add(d["acc"].lower())
                if d["sml"] and not d["sml"].isdigit():
                    messagebox.showerror("SML sai", f"SML của '{d['acc']}' phải là số (vd 7601).", parent=popup)
                    return
            new_hours, new_params = {}, dict(params)
            try:
                for key, (e1, e2) in hour_entries.items():
                    tl.parse_hhmm(e1.get())
                    tl.parse_hhmm(e2.get())
                    new_hours[key] = [e1.get().strip(), e2.get().strip()]
                for pkey, (e1, e2) in sql_entries.items():
                    tl.parse_hhmm(e1.get())
                    tl.parse_hhmm(e2.get())
                    new_params[pkey] = [e1.get().strip(), e2.get().strip()]
                tl.parse_hhmm(e_ca3_end.get())
                new_params["sql_wd_ca3_end"] = e_ca3_end.get().strip()
                for pkey, e in adv_entries.items():
                    val = float(e.get().strip().replace(",", "."))
                    if val < 0:
                        raise ValueError(f"'{pkey}' không được âm")
                    new_params[pkey] = val if pkey == "threshold" else int(val)
            except ValueError as e:
                messagebox.showerror("Giá trị không hợp lệ", str(e), parent=popup)
                return
            hol_items = [ln.strip() for ln in txt_hol.get("1.0", "end").splitlines() if ln.strip()]
            bad = [h for h in hol_items if not re.match(r"^\d{1,2}/\d{1,2}(/\d{4})?$", h)]
            if bad:
                messagebox.showerror("Ngày lễ sai dạng", "Các dòng sai dạng (dd/mm hoặc dd/mm/yyyy):\n" + "\n".join(bad), parent=popup)
                return
            # Giải lao: kiểm tra cú pháp giờ mặc định của cột và giờ đã tick cho từng NV
            _sync_breaks()
            keep_accs = {d["acc"].lower() for d in people}
            new_breaks = {"columns": [dict(c) for c in brk_cols],
                          "staff": {a: dict(c) for a, c in brk_staff.items() if a in keep_accs and c}}
            names = {c["id"]: c["name"] for c in brk_cols}
            accs_disp = {d["acc"].lower(): d["acc"] for d in people}
            errs = []
            for c in brk_cols:
                try:
                    tl.parse_break_times(c["default"])
                except ValueError as e_b:
                    errs.append(f"Giờ mặc định cột '{c['name']}': {e_b}")
            for acc, cells in new_breaks["staff"].items():
                for cid, txt in cells.items():
                    if not txt.strip():
                        errs.append(f"{accs_disp.get(acc, acc)} - '{names.get(cid, cid)}': đã tick nhưng chưa nhập giờ")
                        continue
                    try:
                        tl.parse_break_times(txt)
                    except ValueError as e_b:
                        errs.append(f"{accs_disp.get(acc, acc)} - '{names.get(cid, cid)}': {e_b}")
            if errs:
                messagebox.showerror("Giờ giải lao chưa đúng", "\n".join(errs[:20]) + (f"\n... (+{len(errs) - 20})" if len(errs) > 20 else ""),
                                     parent=popup)
                return
            try:
                tl.save_staff(people)
                tl.save_shift_hours(new_hours)
                tl.save_holidays(hol_items)
                tl.save_params(new_params)
                tl.save_breaks(new_breaks)
            except Exception as e_save:
                messagebox.showerror("Lỗi lưu cấu hình", f"Không lưu được cài đặt 2.2:\n{e_save}", parent=popup)
                return
            no_sml = sum(1 for d in people if not d["sml"])
            self.log(f"[2.2] Đã lưu cài đặt: {len(people)} người trong danh bạ"
                     + (f" ({no_sml} người chưa có SML)" if no_sml else "") + ".")
            popup.destroy()
            self._tldu_refresh_defaults(keep_ca3=False)

        ctk.CTkButton(popup, text="💾 Lưu Cài Đặt", height=38, fg_color=self.COLOR_SUCCESS, hover_color="#059669",
                      font=ctk.CTkFont(size=13, weight="bold"), command=_save).pack(pady=8)

    @staticmethod
    def _mysql_cfg():
        """Kết nối MySQL tổng đài (dùng chung task 2, 2.1, 2.2). Chưa có mật khẩu -> None"""
        pwd = load_secret("mysql_pass")
        if not pwd:
            return None
        cfg_all = read_config()
        return {"host": cfg_all.get("mysql_host") or "10.3.45.15", "port": int(cfg_all.get("mysql_port") or 3306),
                "user": cfg_all.get("mysql_user") or "bkavca", "password": pwd}

    def open_mysql_settings_popup(self):
        """Kết nối MySQL tổng đài: máy chủ / cổng / tài khoản lưu config.json, mật khẩu lưu Windows Credential Manager"""
        from task_thong_ke_thu7 import MYSQL_DEFAULT_HOST, MYSQL_DEFAULT_PORT, MYSQL_DEFAULT_USER
        cfg = read_config()
        popup = self._new_popup()
        popup.title("Cài đặt MySQL tổng đài (Task 2.1)")
        popup.geometry("440x330")
        popup.grab_set()
        self._popup_header(popup, "⚙ KẾT NỐI MYSQL TỔNG ĐÀI", "MySQL tổng đài", size=15, pady=(14, 8))

        form = ctk.CTkFrame(popup, fg_color="#1E293B", corner_radius=8)
        form.pack(fill="x", padx=15, pady=4)
        entries = {}
        for i, (key, label, default, secret) in enumerate((
                ("mysql_host", "Máy chủ (Server Host)", cfg.get("mysql_host") or MYSQL_DEFAULT_HOST, False),
                ("mysql_port", "Cổng (Port)", str(cfg.get("mysql_port") or MYSQL_DEFAULT_PORT), False),
                ("mysql_user", "Tài khoản (Username)", cfg.get("mysql_user") or MYSQL_DEFAULT_USER, False),
                ("mysql_pass", "Mật khẩu (Password)", load_secret("mysql_pass"), True))):
            ctk.CTkLabel(form, text=label, font=ctk.CTkFont(size=12)).grid(row=i, column=0, sticky="w", padx=10, pady=5)
            ent = ctk.CTkEntry(form, width=220, height=28, show="•" if secret else "")
            ent.insert(0, default or "")
            ent.grid(row=i, column=1, padx=10, pady=5)
            entries[key] = ent

        lbl_result = ctk.CTkLabel(popup, text="", font=ctk.CTkFont(size=11), text_color="#94A3B8", wraplength=400)
        lbl_result.pack(pady=(6, 0))

        def _values():
            return {k: e.get().strip() for k, e in entries.items()}

        def _test():
            v = _values()
            lbl_result.configure(text="Đang kiểm tra kết nối...", text_color="#94A3B8")

            def _worker():
                try:
                    from task_thong_ke_thu7 import test_mysql
                    ver = test_mysql(v["mysql_host"], v["mysql_port"] or MYSQL_DEFAULT_PORT, v["mysql_user"], v["mysql_pass"])
                    msg, color = f"✅ Kết nối thành công (MySQL {ver}).", "#34D399"
                except Exception as e:
                    msg, color = f"❌ Không kết nối được: {(str(e).splitlines() or ['?'])[0][:150]}", "#F87171"
                self.after(0, lambda: lbl_result.configure(text=msg, text_color=color))
            threading.Thread(target=_worker, daemon=True).start()

        def _save():
            v = _values()
            if not v["mysql_port"].isdigit():
                messagebox.showerror("Sai cổng", "Cổng (Port) phải là số, vd 3306.", parent=popup)
                return
            try:
                update_config({"mysql_host": v["mysql_host"], "mysql_port": int(v["mysql_port"]), "mysql_user": v["mysql_user"]})
                save_secret("mysql_pass", v["mysql_pass"])
            except Exception as e_save:
                messagebox.showerror("Lỗi lưu cấu hình", f"Không lưu được cài đặt MySQL:\n{e_save}", parent=popup)
                return
            self.log("[Thứ 7] Đã lưu cài đặt MySQL tổng đài.")
            popup.destroy()

        row_btn = ctk.CTkFrame(popup, fg_color="transparent")
        row_btn.pack(pady=12)
        ctk.CTkButton(row_btn, text="🔌 Kiểm tra kết nối", width=150, fg_color="#334155", hover_color="#475569",
                      command=_test).pack(side="left", padx=6)
        ctk.CTkButton(row_btn, text="💾 Lưu", width=110, fg_color=self.COLOR_SUCCESS, hover_color="#059669",
                      command=_save).pack(side="left", padx=6)

    def choose_p12_files(self):
        fpaths = filedialog.askopenfilenames(
            initialdir=os.path.expanduser(r"~\Downloads"), title="Chọn file .p12 cần xuất cert",
            filetypes=[("PKCS#12 Certificate", "*.p12;*.pfx"), ("All files", "*.*")]
        )
        if fpaths:
            self.custom_p12_files = list(fpaths)
            self.btn_choose_p12.configure(text=f"📄 Đã chọn {len(fpaths)} file", fg_color=self.COLOR_SUCCESS)
            self.task_vars["task_export_cert_vpn"].set(True)
            self.log(f"[Export Cert VPN] Đã chọn {len(fpaths)} file: " + ", ".join(os.path.basename(p) for p in fpaths))

    def open_config_task7_popup(self, task="task7", cfg_obj=None, on_done=None, parent=None):
        """
        Danh sách NV + nguồn cuộc gọi (ca, dung lượng, chiều gọi) của 1 CẤU HÌNH CHẤM.
        - Mở từ card Task 7 (cfg_obj=None): sửa cấu hình đang chọn cho task, Lưu ghi thẳng vào file cấu hình.
        - Mở từ cửa sổ Sửa cấu hình (cfg_obj = cấu hình đang sửa): chỉ sửa trong bộ nhớ, bấm Lưu cấu hình mới ghi file.
        'AI chấm song song' là cài đặt chung của máy (không theo cấu hình).
        """
        import cau_hinh_cham as ch
        cfg = load_task7_config()           # chỉ dùng ai_workers (cài đặt chung)
        save_to_file = cfg_obj is None
        try:
            prof = ch.load_active(task) if save_to_file else cfg_obj
        except Exception as e:
            messagebox.showerror("Cấu hình chấm", f"Không đọc được cấu hình chấm:\n{e}", parent=parent or self)
            return
        prof.setdefault("nhan_vien", [])
        prof.setdefault("nguon", {"ca": "", "min_kb": 300, "max_kb": 1000, "chieu": "ca_hai"})
        src = prof["nguon"]
        popup = self._new_popup()
        popup.title(f"Nhân viên & nguồn gọi - cấu hình '{prof.get('ten', '')}'")
        popup.geometry("820x700")
        popup.minsize(760, 600)
        if parent is not None:
            try:
                popup.transient(parent)
            except Exception:
                pass
        popup.grab_set()

        def _close():
            popup.destroy()
            if parent is not None:
                try:
                    if parent.winfo_exists():
                        parent.grab_set()
                except Exception:
                    pass
        popup.protocol("WM_DELETE_WINDOW", _close)

        self._popup_header(popup, f"⚙ NHÂN VIÊN & NGUỒN GỌI - {prof.get('ten', '')}", "Task 7 - Rà soát log")

        box_filter = ctk.CTkFrame(popup, fg_color="#1E293B", corner_radius=8)
        box_filter.pack(fill="x", padx=15, pady=(0, 8))

        row_filter = ctk.CTkFrame(box_filter, fg_color="transparent")
        row_filter.pack(fill="x", padx=10, pady=8)

        ctk.CTkLabel(row_filter, text="Ca làm việc:", font=ctk.CTkFont(weight="bold", size=11)).pack(side="left", padx=(0, 5))
        combo_shift = ctk.CTkComboBox(row_filter, values=SHIFT_OPTIONS, width=190, height=26, font=ctk.CTkFont(size=11), state="readonly")
        combo_shift.set(src.get("ca") if src.get("ca") in SHIFT_OPTIONS else SHIFT_OPTIONS[0])
        add_tip(combo_shift, "Chỉ lấy cuộc gọi trong khung giờ của ca này.")
        combo_shift.pack(side="left", padx=(0, 15))

        ctk.CTkLabel(row_filter, text="Dung lượng Min (KB):", font=ctk.CTkFont(weight="bold", size=11)).pack(side="left", padx=(0, 4))
        entry_min_kb = ctk.CTkEntry(row_filter, width=55, height=26, font=ctk.CTkFont(size=11))
        entry_min_kb.insert(0, str(src.get("min_kb", 300)))
        entry_min_kb.pack(side="left", padx=(0, 15))

        ctk.CTkLabel(row_filter, text="Dung lượng Max (KB):", font=ctk.CTkFont(weight="bold", size=11)).pack(side="left", padx=(0, 4))
        entry_max_kb = ctk.CTkEntry(row_filter, width=55, height=26, font=ctk.CTkFont(size=11))
        entry_max_kb.insert(0, str(src.get("max_kb", 1000)))
        entry_max_kb.pack(side="left")
        for _e in (entry_min_kb, entry_max_kb):
            add_tip(_e, "Chỉ lấy file ghi âm có dung lượng trong khoảng Min - Max. File quá nhỏ = cuộc quá ngắn, không đủ "
                        "nội dung; quá lớn = cuộc rất dài, AI chấm lâu / tốn.")

        row_dir = ctk.CTkFrame(box_filter, fg_color="transparent")
        row_dir.pack(fill="x", padx=10, pady=(0, 8))
        dir_tip = ("Lọc cuộc gọi theo chiều, nhận theo tên file ghi âm: máy lẻ đứng trước = NV GỌI RA "
                   "(vd 20260915_101332_4263_010961582629), SĐT đứng trước = KH GỌI VÀO.\n"
                   "Phòng Kinh doanh / Công nợ chủ yếu gọi ra; HTKT thường để cả hai.")
        add_tip(ctk.CTkLabel(row_dir, text="Chiều gọi:", font=ctk.CTkFont(weight="bold", size=11)), dir_tip).pack(
            side="left", padx=(0, 5))
        dir_labels = {v: k for k, v in ch.CHIEU_GOI.items()}
        combo_dir = add_tip(ctk.CTkComboBox(row_dir, values=list(dir_labels), width=190, height=26,
                                            font=ctk.CTkFont(size=11), state="readonly"), dir_tip)
        combo_dir.set(ch.CHIEU_GOI.get(src.get("chieu"), ch.CHIEU_GOI["ca_hai"]))
        combo_dir.pack(side="left")
        ctk.CTkLabel(row_dir, text="Ca, dung lượng, chiều gọi và danh sách NV dưới đây là của riêng cấu hình này.",
                     font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(side="left", padx=(10, 0))

        row_filter2 = ctk.CTkFrame(box_filter, fg_color="transparent")
        row_filter2.pack(fill="x", padx=10, pady=(0, 8))
        workers_tip = ("Số cuộc gọi AI chấm CÙNG LÚC (1-3, mặc định 2). Trong lúc AI chấm, tool tra NKXL trên CCS cho "
                       "cuộc tiếp theo -> nhanh hơn khoảng 30-40%. Không đổi chất lượng chấm.\n"
                       "Đặt 1 nếu key hay báo vượt giới hạn tốc độ (HTTP 429). Áp dụng cho cả Task 7 và 7.1.")
        add_tip(ctk.CTkLabel(row_filter2, text="AI chấm song song:", font=ctk.CTkFont(weight="bold", size=11)),
                workers_tip).pack(side="left", padx=(0, 4))
        entry_workers = add_tip(ctk.CTkEntry(row_filter2, width=36, height=26, font=ctk.CTkFont(size=11)), workers_tip)
        entry_workers.insert(0, str(cfg.get("ai_workers", 2)))
        entry_workers.pack(side="left")
        ctk.CTkLabel(row_filter2, text="cuộc cùng lúc (1-3). Cuộc gọi đã chấm ở lần chạy trước sẽ không bị bốc lại "
                                       "(muốn chấm lại: điền SĐT chỉ định).",
                     font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(side="left", padx=(6, 0))

        box_list = ctk.CTkFrame(popup, fg_color="#1E293B", corner_radius=8)
        box_list.pack(fill="both", expand=True, padx=15, pady=4)

        header = ctk.CTkFrame(box_list, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(8, 4))

        entry_search = ctk.CTkEntry(header, placeholder_text="🔍 Tìm acc / máy lẻ...", width=160, height=26, font=ctk.CTkFont(size=11))
        entry_search.pack(side="left")

        btn_add = ctk.CTkButton(header, text="➕ Thêm nhân viên", width=120, height=26, font=ctk.CTkFont(size=11, weight="bold"),
                                fg_color=self.COLOR_ACCENT, hover_color="#1D4ED8")
        add_tip(btn_add, "Thêm 1 dòng NV: gõ acc + máy lẻ (máy lẻ không trùng người khác). Có hiệu lực sau khi bấm Lưu / Xong.")
        btn_add.pack(side="left", padx=8)

        btn_all = ctk.CTkButton(header, text="Chọn hết", width=65, height=26, font=ctk.CTkFont(size=11), fg_color="#334155")
        btn_all.pack(side="right", padx=2)
        btn_none = ctk.CTkButton(header, text="Bỏ hết", width=55, height=26, font=ctk.CTkFont(size=11), fg_color="#334155")
        btn_none.pack(side="right", padx=2)

        ctk.CTkLabel(
            box_list, text="* Tick = rà soát NV đó. Bỏ trống số log = 1; bỏ trống SĐT = quét ngẫu nhiên. "
                           "Thêm / sửa / xóa (✖) nhân viên chỉ có hiệu lực sau khi bấm Lưu.",
            font=ctk.CTkFont(size=11, slant="italic"), text_color="#94A3B8", wraplength=700, justify="left"
        ).pack(anchor="w", padx=12)

        tbl_head = ctk.CTkFrame(box_list, fg_color="#0F172A", height=26)
        tbl_head.pack(fill="x", padx=10, pady=(4, 0))
        nv_tips = {"Nhân viên (acc)": "Acc CCS của NV (ghi vào cột Acc trong Excel, dùng để tra NKXL).",
                   "Máy lẻ": "Máy lẻ của NV - tool nhận cuộc gọi của ai qua máy lẻ trong tên file ghi âm. Không trùng giữa 2 người.",
                   "Số log": "Số cuộc gọi lấy của NV này mỗi lần chạy (trống = 1).",
                   "SĐT chỉ định (tùy chọn)": "Chỉ chấm cuộc gọi của NV với đúng SĐT này (vd KH phản ánh). Trống = lấy ngẫu nhiên."}
        for text, width, color in (("", 34, "#38BDF8"), ("Nhân viên (acc)", 150, "#38BDF8"), ("Máy lẻ", 80, "#38BDF8"),
                                   ("Số log", 70, "#FCD34D"), ("SĐT chỉ định (tùy chọn)", 180, "#34D399")):
            lbl_h = ctk.CTkLabel(tbl_head, text=text or "✓", width=width, anchor="w",
                                 font=ctk.CTkFont(size=11, weight="bold"), text_color=color)
            add_tip(lbl_h, nv_tips.get(text, "Tick = rà soát NV này ở lần chạy tới."))
            lbl_h.pack(side="left", padx=4)

        frame_scroll = ctk.CTkScrollableFrame(box_list, fg_color="#0B132B")
        frame_scroll.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        rows = []       # mỗi phần tử: dict widget của 1 dòng nhân viên
        old_accs = {s["acc"] for s in prof["nhan_vien"]}
        default_border = entry_min_kb.cget("border_color")

        def _remove_row(item):
            item["frame"].destroy()
            if item in rows:
                rows.remove(item)

        def _add_row(acc="", ext="", saved_item=None, focus=False):
            saved_item = saved_item or {"enabled": True, "count": 1, "phone": ""}
            row_f = ctk.CTkFrame(frame_scroll, fg_color="transparent")
            row_f.pack(fill="x", pady=3)

            v_en = ctk.BooleanVar(value=saved_item.get("enabled", True))
            ctk.CTkCheckBox(row_f, text="", variable=v_en, width=34).pack(side="left", padx=(6, 0))

            entry_acc = ctk.CTkEntry(row_f, width=150, height=26, placeholder_text="VD: NguyenVA", font=ctk.CTkFont(size=12))
            entry_acc.insert(0, acc)
            entry_acc.pack(side="left", padx=4)

            entry_ext = ctk.CTkEntry(row_f, width=80, height=26, placeholder_text="VD: 3028", font=ctk.CTkFont(size=12))
            entry_ext.insert(0, ext)
            entry_ext.pack(side="left", padx=4)

            entry_cnt = ctk.CTkEntry(row_f, width=70, height=26, placeholder_text="1", font=ctk.CTkFont(size=11))
            saved_cnt = saved_item.get("count", 1)
            entry_cnt.insert(0, str(saved_cnt) if saved_cnt else "")
            entry_cnt.pack(side="left", padx=4)

            entry_ph = ctk.CTkEntry(row_f, width=180, height=26, placeholder_text="Bỏ trống = ngẫu nhiên", font=ctk.CTkFont(size=11))
            entry_ph.insert(0, saved_item.get("phone", ""))
            entry_ph.pack(side="left", padx=4)

            item = {"frame": row_f, "var_en": v_en, "entry_acc": entry_acc, "entry_ext": entry_ext,
                    "entry_cnt": entry_cnt, "entry_ph": entry_ph}
            ctk.CTkButton(row_f, text="✖", width=26, height=24, fg_color="#991B1B", hover_color="#DC2626",
                          font=ctk.CTkFont(size=11, weight="bold"), command=lambda: _remove_row(item)).pack(side="left", padx=(6, 0))
            rows.append(item)
            if focus:
                entry_acc.focus_set()
                try:
                    frame_scroll._parent_canvas.yview_moveto(1.0)   # cuộn xuống dòng vừa thêm
                except Exception:
                    pass
            return item

        for s in prof["nhan_vien"]:
            _add_row(s["acc"], s.get("ext", ""), {"enabled": s.get("bat", True), "count": s.get("so_log", 1),
                                                   "phone": s.get("sdt", "")})
        empty_hint = None
        if not prof["nhan_vien"]:
            empty_hint = ctk.CTkLabel(frame_scroll, text="Cấu hình này chưa có NV nào - bấm '➕ Thêm nhân viên'.",
                                      font=ctk.CTkFont(size=11), text_color="#FCD34D")
            empty_hint.pack(anchor="w", padx=8, pady=6)

        def filter_list(*args):
            q = entry_search.get().strip().lower()
            for item in rows:
                acc_txt = item["entry_acc"].get().lower()
                ext_txt = item["entry_ext"].get()
                if not q or q in acc_txt or q in ext_txt:
                    item["frame"].pack(fill="x", pady=3)
                else:
                    item["frame"].pack_forget()

        def _add_new():
            nonlocal empty_hint
            if empty_hint is not None:          # đã có NV -> bỏ dòng nhắc "chưa có NV"
                empty_hint.destroy()
                empty_hint = None
            entry_search.delete(0, "end")
            filter_list()
            _add_row(focus=True)

        entry_search.bind("<KeyRelease>", filter_list)
        btn_add.configure(command=_add_new)
        btn_all.configure(command=lambda: [item["var_en"].set(True) for item in rows])
        btn_none.configure(command=lambda: [item["var_en"].set(False) for item in rows])

        def _mark(entry, bad):
            entry.configure(border_color=self.COLOR_DANGER if bad else default_border)

        def _save():
            new_ext_map, new_targets = {}, {}
            errors = []
            seen_acc, seen_ext = {}, {}
            for item in rows:
                acc = item["entry_acc"].get().strip()
                ext = item["entry_ext"].get().strip()
                phone = item["entry_ph"].get().strip()
                if not acc and not ext:
                    continue        # dòng trống (vừa thêm nhưng chưa nhập) -> bỏ qua
                bad_acc = not acc or acc.lower() in seen_acc
                # Máy lẻ trùng giữa 2 người thì không biết cuộc gọi là của ai -> bắt buộc duy nhất
                bad_ext = not ext.isdigit() or not (3 <= len(ext) <= 6) or ext in seen_ext
                # SĐT chỉ định sau khi chuẩn hóa phải là số VN 10-11 chữ số bắt đầu bằng 0
                bad_ph = bool(phone) and not re.fullmatch(r"0\d{9,10}", normalize_phone_number(phone))
                cnt_raw = item["entry_cnt"].get().strip()
                bad_cnt = bool(cnt_raw) and not (cnt_raw.isdigit() and int(cnt_raw) > 0)    # trống = 1 log
                _mark(item["entry_acc"], bad_acc)
                _mark(item["entry_ext"], bad_ext)
                _mark(item["entry_ph"], bad_ph)
                _mark(item["entry_cnt"], bad_cnt)
                label = acc or f"(máy lẻ {ext})"
                if not acc:
                    errors.append(f"{label}: thiếu tên acc")
                elif acc.lower() in seen_acc:
                    errors.append(f"{acc}: trùng acc")
                if not ext.isdigit() or not (3 <= len(ext) <= 6):
                    errors.append(f"{label}: máy lẻ phải là số 3-6 chữ số")
                elif ext in seen_ext:
                    errors.append(f"{label}: máy lẻ {ext} trùng với {seen_ext[ext]}")
                if bad_ph:
                    errors.append(f"{label}: SĐT chỉ định không đúng định dạng (10-11 số)")
                if bad_cnt:
                    errors.append(f"{label}: Số log phải là số nguyên dương (để trống = 1)")
                if acc:
                    seen_acc[acc.lower()] = acc
                if ext:
                    seen_ext.setdefault(ext, label)
                if bad_acc or bad_ext or bad_ph or bad_cnt:
                    continue

                new_ext_map[acc] = ext
                new_targets[acc] = {
                    "enabled": item["var_en"].get(),
                    "count": int(cnt_raw) if (cnt_raw.isdigit() and int(cnt_raw) > 0) else 1,
                    "phone": phone,
                }

            if errors:
                messagebox.showerror("Danh sách nhân viên chưa hợp lệ",
                                     "Sửa các ô đang tô đỏ:\n\n• " + "\n• ".join(errors[:15]), parent=popup)
                return

            min_raw, max_raw = entry_min_kb.get().strip(), entry_max_kb.get().strip()
            if not min_raw.isdigit() or not max_raw.isdigit():
                _mark(entry_min_kb, not min_raw.isdigit())
                _mark(entry_max_kb, not max_raw.isdigit())
                messagebox.showerror("Dung lượng không hợp lệ", "Dung lượng Min / Max phải là số KB (vd 300 và 1000).",
                                     parent=popup)
                return
            min_kb, max_kb = int(min_raw), int(max_raw)
            if min_kb >= max_kb:
                messagebox.showerror("Dung lượng không hợp lệ", f"Dung lượng Min ({min_kb} KB) phải nhỏ hơn Max ({max_kb} KB).", parent=popup)
                return
            w_raw = entry_workers.get().strip()
            if not (w_raw.isdigit() and 1 <= int(w_raw) <= 3):
                messagebox.showerror("Giá trị không hợp lệ", "'AI chấm song song' phải là số từ 1 đến 3.", parent=popup)
                return

            removed = sorted(old_accs - set(new_ext_map))
            if removed and not messagebox.askyesno(
                    "Xác nhận xóa nhân viên",
                    f"Sẽ xóa {len(removed)} nhân viên khỏi cấu hình '{prof.get('ten', '')}':\n{', '.join(removed)}\n\n"
                    "Tiếp tục lưu?", parent=popup):
                return

            prof["nhan_vien"] = [{"acc": acc, "ext": new_ext_map[acc], "bat": t["enabled"], "so_log": t["count"],
                                  "sdt": t["phone"]} for acc, t in new_targets.items()]
            prof["nguon"] = {"ca": combo_shift.get(), "min_kb": min_kb, "max_kb": max_kb,
                             "chieu": dir_labels.get(combo_dir.get(), "ca_hai")}
            try:
                # AI chấm song song: cài đặt chung của máy (giữ các khóa khác của task7_config)
                t7_saved = read_config().get("task7_config", {})
                t7_saved = dict(t7_saved) if isinstance(t7_saved, dict) else {}
                t7_saved["ai_workers"] = int(w_raw)
                update_config({"task7_config": t7_saved})
                if save_to_file:
                    ch.save_profile(prof, bump=False)   # NV / nguồn gọi không đổi cách chấm -> không tăng phiên bản
            except Exception as e_save:
                messagebox.showerror("Lỗi lưu cấu hình", f"Không lưu được:\n{e_save}", parent=popup)
                return

            added = sorted(set(new_ext_map) - old_accs)
            active_count = sum(1 for v in new_targets.values() if v["enabled"])
            changes = []
            if added:
                changes.append(f"thêm {', '.join(added)}")
            if removed:
                changes.append(f"xóa {', '.join(removed)}")
            self.log(f"[Cấu hình chấm '{prof.get('ten', '')}'] {'Đã lưu' if save_to_file else 'Đã sửa (nhớ bấm Lưu cấu hình)'} "
                     f"NV & nguồn gọi: {len(new_ext_map)} NV ({active_count} đang bật), Ca: {combo_shift.get()}, "
                     f"Dung lượng: {min_kb}-{max_kb} KB, {combo_dir.get()}"
                     + (f" | {'; '.join(changes)}" if changes else "") + ".")
            if on_done:
                on_done()
            if save_to_file and self.custom_manual_wav_files:
                self.refresh_manual_wav_display()   # 7.1 có thể dùng chung cấu hình -> danh sách NV gợi ý đổi theo
            _close()

        ctk.CTkButton(
            popup, text="💾 Lưu NV & nguồn gọi" if save_to_file else "✔ Xong (nhớ bấm Lưu cấu hình)", height=40,
            fg_color=self.COLOR_SUCCESS, hover_color="#059669",
            font=ctk.CTkFont(size=13, weight="bold"), command=_save
        ).pack(pady=10)

    def open_acc_list_editor(self, parent, title, accs, on_save, min_count=1, note="", help_topic="Sửa danh sách acc"):
        """
        Khung sửa danh sách acc dùng chung (Work 59, Hậu kiểm ICD...): thêm / sửa / ✖ xóa,
        kiểm tra trống / trùng / sai định dạng, hỏi xác nhận khi xóa. on_save(list_acc) được gọi khi hợp lệ;
        on_save raise -> báo lỗi và giữ nguyên khung.
        """
        editor = self._new_popup()
        editor.title(title)
        editor.geometry("440x580")
        editor.minsize(400, 480)
        if parent is not None:
            editor.transient(parent)
        editor.grab_set()

        def _close():
            editor.destroy()
            if parent is not None:
                try:
                    parent.grab_set()      # trả quyền thao tác lại cho popup gọi nó
                except Exception:
                    pass

        editor.protocol("WM_DELETE_WINDOW", _close)

        self._popup_header(editor, f"✏ {title}", help_topic, size=15, pady=(12, 4)).configure(wraplength=280)
        if note:
            ctk.CTkLabel(editor, text=note, font=ctk.CTkFont(size=11), text_color="#94A3B8",
                         wraplength=400, justify="left").pack(anchor="w", padx=16, pady=(0, 6))

        row_new = ctk.CTkFrame(editor, fg_color="transparent")
        row_new.pack(fill="x", padx=15, pady=(0, 6))
        entry_new = ctk.CTkEntry(row_new, placeholder_text="Nhập acc mới rồi Enter...", height=28)
        entry_new.pack(side="left", fill="x", expand=True)
        btn_add = ctk.CTkButton(row_new, text="➕ Thêm", width=80, height=28, fg_color=self.COLOR_ACCENT, hover_color="#1D4ED8")
        btn_add.pack(side="left", padx=(6, 0))

        lbl_count = ctk.CTkLabel(editor, text="", font=ctk.CTkFont(size=11), text_color="#94A3B8")
        lbl_count.pack(anchor="w", padx=16)

        frame_list = ctk.CTkScrollableFrame(editor, fg_color="#0F172A")
        frame_list.pack(fill="both", expand=True, padx=15, pady=(2, 8))

        rows = []
        default_border = entry_new.cget("border_color")

        def _refresh_count():
            n = sum(1 for it in rows if it["entry"].get().strip())
            lbl_count.configure(text=f"{n} acc" + (f"  (cần ít nhất {min_count})" if min_count > 1 else ""))

        def _remove(item):
            item["frame"].destroy()
            if item in rows:
                rows.remove(item)
            _refresh_count()

        def _add_row(acc=""):
            fr = ctk.CTkFrame(frame_list, fg_color="transparent")
            fr.pack(fill="x", pady=2)
            ent = ctk.CTkEntry(fr, height=26, font=ctk.CTkFont(size=12))
            ent.insert(0, acc)
            ent.pack(side="left", fill="x", expand=True, padx=(6, 4))
            ent.bind("<KeyRelease>", lambda e: _refresh_count())
            item = {"frame": fr, "entry": ent}
            ctk.CTkButton(fr, text="✖", width=26, height=24, fg_color="#991B1B", hover_color="#DC2626",
                          font=ctk.CTkFont(size=11, weight="bold"), command=lambda: _remove(item)).pack(side="left", padx=(0, 6))
            rows.append(item)
            return item

        def _add_new(*_):
            val = entry_new.get().strip()
            item = _add_row(val)
            entry_new.delete(0, "end")
            if not val:
                item["entry"].focus_set()
            try:
                frame_list._parent_canvas.yview_moveto(1.0)
            except Exception:
                pass
            _refresh_count()

        for acc in accs:
            _add_row(acc)
        _refresh_count()
        btn_add.configure(command=_add_new)
        entry_new.bind("<Return>", _add_new)

        def _save():
            names, seen, errors = [], {}, []
            for item in rows:
                val = item["entry"].get().strip()
                bad = False
                if not val:
                    item["entry"].configure(border_color=default_border)
                    continue
                if not ACC_NAME_RE.fullmatch(val):
                    errors.append(f"{val}: acc chỉ gồm chữ không dấu, số, dấu _ . -")
                    bad = True
                elif val.lower() in seen:
                    errors.append(f"{val}: trùng với {seen[val.lower()]}")
                    bad = True
                item["entry"].configure(border_color=self.COLOR_DANGER if bad else default_border)
                if not bad:
                    seen[val.lower()] = val
                    names.append(val)
            if errors:
                messagebox.showerror("Danh sách chưa hợp lệ", "Sửa các ô đang tô đỏ:\n\n• " + "\n• ".join(errors[:15]), parent=editor)
                return
            if len(names) < min_count:
                messagebox.showerror("Chưa đủ acc", f"Cần ít nhất {min_count} acc (hiện có {len(names)}).", parent=editor)
                return
            removed = [a for a in accs if a not in names]
            if removed and not messagebox.askyesno("Xác nhận xóa",
                                                   f"Sẽ xóa {len(removed)} acc: {', '.join(removed)}\n\nTiếp tục lưu?",
                                                   parent=editor):
                return
            try:
                on_save(names)
            except Exception as e_save:
                messagebox.showerror("Lỗi lưu cấu hình", f"Không lưu được danh sách:\n{e_save}", parent=editor)
                return
            added = [a for a in names if a not in accs]
            changes = []
            if added:
                changes.append(f"thêm {', '.join(added)}")
            if removed:
                changes.append(f"xóa {', '.join(removed)}")
            self.log(f"[{title}] Đã lưu {len(names)} acc" + (f" | {'; '.join(changes)}" if changes else "") + ".")
            _close()

        ctk.CTkButton(editor, text="💾 Lưu danh sách", height=36, fg_color=self.COLOR_SUCCESS, hover_color="#059669",
                      font=ctk.CTkFont(size=13, weight="bold"), command=_save).pack(pady=(0, 12))

    def open_config_hau_kiem_popup(self):
        from task_hau_kiem_icd import get_hau_kiem_staff, HAU_KIEM_STAFF_CONFIG_KEY, HAU_KIEM_PICK_COUNT
        self.open_acc_list_editor(
            None, "Danh sách NV Hậu kiểm ICD", get_hau_kiem_staff(),
            on_save=lambda names: update_config({HAU_KIEM_STAFF_CONFIG_KEY: names}),
            min_count=HAU_KIEM_PICK_COUNT, help_topic="Hậu kiểm ICD - Danh sách NV",
            note=f"Mỗi lần chạy, tool bốc ngẫu nhiên {HAU_KIEM_PICK_COUNT} NV trong danh sách này "
                 f"(chia 3 nhóm x 2 người), nên cần ít nhất {HAU_KIEM_PICK_COUNT} acc."
        )

    def _save_shared_accs(self, names):
        """Lưu danh sách acc dùng chung (Work 59 + Báo cáo đầu ngày); acc bị xóa cũng bị bỏ khỏi các lựa chọn đã lưu"""
        saved = load_work59_config()
        save_work59_config({
            **saved,
            "source_users": [a for a in saved.get("source_users", []) if a in names],
            "target_users": [a for a in saved.get("target_users", []) if a in names],
        }, all_accs=names)
        night, day = load_daily_accs()
        save_daily_accs([a for a in night if a in names], [a for a in day if a in names])

    def open_config_work59_popup(self):
        cfg = load_work59_config()

        def _persist(sel_src, sel_tgt, all_accs):
            # Giữ chu kỳ quét đang lưu (sửa ở ô 'Quét mỗi ... giây' trên card), không ghi đè về 60
            interval = int(load_work59_config().get("interval_seconds", 60) or 60)
            save_work59_config({"source_users": sel_src, "target_users": sel_tgt, "interval_seconds": interval},
                               all_accs=list(all_accs))
            self.log(f"[Work 59] Đã lưu cấu hình: {len(sel_src)} acc nguồn, {len(sel_tgt)} acc đích.")

        self._open_two_list_acc_popup(
            "Cấu hình Phân công Work 59", "⚙ CẤU HÌNH PHÂN CÔNG WORK 59",
            ("1. Acc MỞ NHẬN VIỆC (Nguồn)", "🔍 Tìm acc nguồn..."), ("2. Acc NHẬN VIỆC CHUYỂN ĐẾN (Đích)", "🔍 Tìm acc đích..."),
            cfg.get("source_users", []), cfg.get("target_users", []),
            "Acc vừa là Nguồn vừa là Đích: {accs}\nMột acc chỉ được ở 1 bên (không chuyển việc cho chính acc nguồn).",
            _persist, "Không lưu được cấu hình Work 59", help_topic="Work 59 - Phân công"
        )

    def open_config_daily_popup(self):
        night, day = load_daily_accs()

        def _persist(sel_night, sel_day, all_accs):
            save_daily_accs(sel_night, sel_day)
            self.log(f"[Báo cáo ngày] Đã lưu: {len(sel_night)} acc trực đêm, {len(sel_day)} acc ca ngày.")

        self._open_two_list_acc_popup(
            "Cấu hình bàn giao Work 59 buổi sáng", "⚙ BÀN GIAO WORK 59 BUỔI SÁNG",
            ("1. Acc TRỰC ĐÊM (ngắt về 0%)", "🔍 Tìm acc trực đêm..."), ("2. Acc CA NGÀY (nhận hồ sơ còn lại)", "🔍 Tìm acc ca ngày..."),
            night, day,
            "Acc vừa là Trực đêm vừa là Ca ngày: {accs}\nMột acc chỉ được ở 1 bên.",
            _persist, "Không lưu được cấu hình bàn giao", help_topic="Bàn giao Work 59 sáng"
        )

    def _open_two_list_acc_popup(self, window_title, heading, box_a, box_b, sel_a, sel_b, both_msg, persist, err_title,
                                 help_topic="Work 59 - Phân công"):
        """
        Popup 2 danh sách tick acc (Nguồn/Đích, Trực đêm/Ca ngày...) trên danh sách acc dùng chung, có tìm kiếm và
        nút sửa danh sách acc. persist(chọn_A, chọn_B, danh_sách_acc) lưu cấu hình (raise nếu lỗi).
        """
        all_accs = load_work59_accs()
        popup = self._new_popup()
        popup.title(window_title)
        popup.geometry("560x720")
        popup.minsize(520, 660)
        popup.grab_set()

        self._popup_header(popup, heading, help_topic)

        btn_edit_accs = ctk.CTkButton(popup, text="", height=30, fg_color="#334155", hover_color="#475569",
                                      font=ctk.CTkFont(size=12, weight="bold"))
        btn_edit_accs.pack(padx=15, pady=(0, 4), fill="x")

        box_src = ctk.CTkFrame(popup, fg_color="#1E293B", corner_radius=8)
        box_src.pack(fill="x", padx=15, pady=6)
        header_src = ctk.CTkFrame(box_src, fg_color="transparent")
        header_src.pack(fill="x", padx=10, pady=(8, 4))
        ctk.CTkLabel(header_src, text=box_a[0], font=ctk.CTkFont(size=13, weight="bold"), text_color="#FCD34D").pack(side="left")
        entry_search_src = ctk.CTkEntry(header_src, placeholder_text=box_a[1], width=160, height=26, font=ctk.CTkFont(size=11))
        entry_search_src.pack(side="right")
        frame_src = ctk.CTkScrollableFrame(box_src, height=140, fg_color="#0F172A")
        frame_src.pack(fill="x", padx=10, pady=(0, 8))

        box_tgt = ctk.CTkFrame(popup, fg_color="#1E293B", corner_radius=8)
        box_tgt.pack(fill="x", padx=15, pady=6)
        header_tgt = ctk.CTkFrame(box_tgt, fg_color="transparent")
        header_tgt.pack(fill="x", padx=10, pady=(8, 4))
        ctk.CTkLabel(header_tgt, text=box_b[0], font=ctk.CTkFont(size=13, weight="bold"), text_color="#34D399").pack(side="left")
        entry_search_tgt = ctk.CTkEntry(header_tgt, placeholder_text=box_b[1], width=160, height=26, font=ctk.CTkFont(size=11))
        entry_search_tgt.pack(side="right")
        frame_tgt = ctk.CTkScrollableFrame(box_tgt, height=180, fg_color="#0F172A")
        frame_tgt.pack(fill="x", padx=10, pady=(0, 8))

        # Trạng thái tick theo acc: giữ nguyên khi danh sách acc được sửa và 2 danh sách được vẽ lại
        src_state = {nv: (nv in sel_a) for nv in all_accs}
        tgt_state = {nv: (nv in sel_b) for nv in all_accs}
        src_vars, tgt_vars, src_cbs, tgt_cbs = {}, {}, {}, {}

        def _filter(entry, cbs):
            q = entry.get().strip().lower()
            for nv, cb in cbs.items():
                if q in nv.lower():
                    cb.pack(anchor="w", padx=10, pady=2)
                else:
                    cb.pack_forget()

        def _build(frame, vars_d, cbs_d, state, search_entry):
            for w in frame.winfo_children():
                w.destroy()
            vars_d.clear()
            cbs_d.clear()
            for nv in all_accs:
                v = ctk.BooleanVar(value=state.get(nv, False))
                cb = ctk.CTkCheckBox(frame, text=nv, variable=v, font=ctk.CTkFont(size=12))
                cb.pack(anchor="w", padx=10, pady=2)
                vars_d[nv], cbs_d[nv] = v, cb
            if search_entry.get().strip():
                _filter(search_entry, cbs_d)

        def _rebuild_all():
            _build(frame_src, src_vars, src_cbs, src_state, entry_search_src)
            _build(frame_tgt, tgt_vars, tgt_cbs, tgt_state, entry_search_tgt)
            btn_edit_accs.configure(text=f"✏ Sửa danh sách acc ({len(all_accs)} acc)")

        def _on_accs_saved(names):
            # Giữ các ô đang tick trên màn hình, rồi lưu danh sách mới; acc bị xóa cũng bị bỏ khỏi các lựa chọn đã lưu
            src_state.update({nv: v.get() for nv, v in src_vars.items()})
            tgt_state.update({nv: v.get() for nv, v in tgt_vars.items()})
            self._save_shared_accs(names)
            all_accs[:] = names
            _rebuild_all()

        btn_edit_accs.configure(command=lambda: self.open_acc_list_editor(
            popup, "Danh sách acc (dùng chung Work 59 & Báo cáo đầu ngày)", list(all_accs), on_save=_on_accs_saved,
            note="Danh sách acc hiện trong 2 ô bên dưới (dùng chung cho Work 59 và Báo cáo đầu ngày)."
        ))
        entry_search_src.bind("<KeyRelease>", lambda e: _filter(entry_search_src, src_cbs))
        entry_search_tgt.bind("<KeyRelease>", lambda e: _filter(entry_search_tgt, tgt_cbs))
        _rebuild_all()

        def _save():
            sel_src = [nv for nv, v in src_vars.items() if v.get()]
            sel_tgt = [nv for nv, v in tgt_vars.items() if v.get()]
            both = [nv for nv in sel_src if nv in sel_tgt]
            if both:
                messagebox.showerror("Cấu hình chưa hợp lệ", both_msg.format(accs=", ".join(both)), parent=popup)
                return
            try:
                persist(sel_src, sel_tgt, all_accs)
            except Exception as e_save:
                messagebox.showerror("Lỗi lưu cấu hình", f"{err_title}:\n{e_save}", parent=popup)
                return
            popup.destroy()

        ctk.CTkButton(
            popup, text="💾 Lưu Cấu Hình", height=38, fg_color=self.COLOR_SUCCESS, hover_color="#059669", 
            font=ctk.CTkFont(size=13, weight="bold"), command=_save
        ).pack(pady=12)

    def create_standard_card(self, task_id, title, desc, default_val):
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=65)
        card.pack(fill="x", pady=4, padx=2)
        var = ctk.BooleanVar(value=default_val)
        self.task_vars[task_id] = var
        cb = ctk.CTkCheckBox(card, text=title, variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
        cb.pack(anchor="w", padx=15, pady=(8, 2))
        lbl_desc = ctk.CTkLabel(card, text=desc, font=ctk.CTkFont(size=11), text_color="#94A3B8")
        lbl_desc.pack(anchor="w", padx=45, pady=(0, 8))
        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    def create_report_card(self, default_month, default_year):
        task_id = "task_report"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)
        var = ctk.BooleanVar(value=False)
        self.task_vars[task_id] = var
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        cb = ctk.CTkCheckBox(top_row, text="3. Thống kê lỗi CKS, IVAN, TVAN theo tháng", variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
        cb.pack(side="left")
        self.combo_month = ctk.CTkComboBox(top_row, values=self.months_list, width=100, height=26, font=ctk.CTkFont(size=12), state="readonly")
        self.combo_month.set(default_month)
        self.combo_month.pack(side="left", padx=(15, 5))
        self.combo_year = ctk.CTkComboBox(top_row, values=self.years_list, width=80, height=26, font=ctk.CTkFont(size=12), state="readonly")
        self.combo_year.set(default_year)
        self.combo_year.pack(side="left", padx=5)
        lbl_desc = ctk.CTkLabel(card, text="Lọc dữ liệu Google Sheet, tự động định dạng chuẩn báo cáo Excel", font=ctk.CTkFont(size=11), text_color="#94A3B8")
        lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))
        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    def create_kpi_card(self, default_month, default_year, default_val=False):
        task_id = "task_kpi"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)
        var = ctk.BooleanVar(value=default_val)
        self.task_vars[task_id] = var
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        cb = ctk.CTkCheckBox(top_row, text="4. Tự động lập Báo cáo KPI tháng (Vala & OCR Thứ 7)", variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
        cb.pack(side="left")
        self.combo_kpi_month = ctk.CTkComboBox(top_row, values=self.months_list, width=100, height=26, font=ctk.CTkFont(size=12), state="readonly")
        self.combo_kpi_month.set(default_month)
        self.combo_kpi_month.pack(side="left", padx=(15, 5))
        self.combo_kpi_year = ctk.CTkComboBox(top_row, values=self.years_list, width=80, height=26, font=ctk.CTkFont(size=12), state="readonly")
        self.combo_kpi_year.set(default_year)
        self.combo_kpi_year.pack(side="left", padx=5)
        lbl_desc = ctk.CTkLabel(card, text="Quét Vala theo tháng đã chọn, OCR ảnh Thứ 7, đối chiếu template và xuất Excel KPI", font=ctk.CTkFont(size=11), text_color="#94A3B8")
        lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))
        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    def create_hau_kiem_card(self, default_month, default_year, default_val=False):
        task_id = "task_hau_kiem"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)
        var = ctk.BooleanVar(value=default_val)
        self.task_vars[task_id] = var
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        cb = ctk.CTkCheckBox(top_row, text="5. Hậu kiểm trạng thái/tình huống KT ICD HTKH Phòng 1", variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
        cb.pack(side="left")
        self.combo_hk_month = ctk.CTkComboBox(top_row, values=self.months_list, width=100, height=26, font=ctk.CTkFont(size=12), state="readonly")
        self.combo_hk_month.set(default_month)
        self.combo_hk_month.pack(side="left", padx=(15, 5))
        self.combo_hk_year = ctk.CTkComboBox(top_row, values=self.years_list, width=80, height=26, font=ctk.CTkFont(size=12), state="readonly")
        self.combo_hk_year.set(default_year)
        self.combo_hk_year.pack(side="left", padx=5)
        ctk.CTkButton(top_row, text="⚙ Cài đặt NV", width=95, height=26, font=ctk.CTkFont(size=11, weight="bold"),
                      fg_color="#334155", hover_color="#475569",
                      command=self.open_config_hau_kiem_popup).pack(side="left", padx=10)
        lbl_desc = ctk.CTkLabel(card, text="Cào CCS3, bốc ngẫu nhiên 6 NV (30 ICD), AI đối soát ngữ nghĩa vi phạm và xuất Excel", font=ctk.CTkFont(size=11), text_color="#94A3B8")
        lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))
        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    def create_work59_card(self, default_val=False):
        task_id = "task_chuyen_viec_59"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)
        var = ctk.BooleanVar(value=default_val)
        self.task_vars[task_id] = var
        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))
        cb = ctk.CTkCheckBox(top_row, text="6. Tự động mở nhận việc & phân chia hồ sơ Work 59", variable=var, font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT)
        cb.pack(side="left")
        btn_cfg = ctk.CTkButton(top_row, text="⚙ Cài đặt Acc", width=95, height=26, font=ctk.CTkFont(size=11, weight="bold"), fg_color="#334155", hover_color="#475569", command=self.open_config_work59_popup)
        btn_cfg.pack(side="left", padx=15)

        # Chu kỳ quét hàng đợi (giây): lưu vào work59_config, task đọc lại mỗi vòng nên đổi lúc đang chạy cũng có tác dụng
        interval_tip = ("Bao lâu quét hàng đợi Work 59 một lần (giây, từ 10 đến 3600; mặc định 60).\n"
                        "Enter hoặc rời ô để lưu. Đang chạy mà đổi thì áp dụng từ vòng quét tiếp theo.")
        add_tip(ctk.CTkLabel(top_row, text="Quét mỗi", font=ctk.CTkFont(size=11), text_color="#94A3B8"),
                interval_tip).pack(side="left")
        entry_interval = add_tip(ctk.CTkEntry(top_row, width=50, height=26, font=ctk.CTkFont(size=11), justify="center"),
                                 interval_tip)
        entry_interval.insert(0, str(int(load_work59_config().get("interval_seconds", 60) or 60)))
        entry_interval.pack(side="left", padx=4)
        ctk.CTkLabel(top_row, text="giây", font=ctk.CTkFont(size=11), text_color="#94A3B8").pack(side="left")

        def _desc_text(sec):
            return f"Mở nhận việc 100% cho acc nguồn, quét hàng đợi mỗi {sec}s và gom nhóm chia đều cho acc đích"
        lbl_desc = ctk.CTkLabel(card, text=_desc_text(entry_interval.get()), font=ctk.CTkFont(size=11), text_color="#94A3B8")
        lbl_desc.pack(anchor="w", padx=45, pady=(0, 6))

        def _save_interval(_e=None):
            cfg = load_work59_config()
            old = int(cfg.get("interval_seconds", 60) or 60)
            try:
                sec = int(entry_interval.get().strip())
                if not 10 <= sec <= 3600:
                    raise ValueError
            except ValueError:
                self.log("[!] Work 59: chu kỳ quét phải là số giây từ 10 đến 3600 - giữ nguyên "
                         f"{old} giây.")
                entry_interval.delete(0, "end")
                entry_interval.insert(0, str(old))
                return
            if sec != old:
                try:
                    save_work59_config({**cfg, "interval_seconds": sec})
                except Exception as e_save:
                    self.log(f"[-] Work 59: không lưu được chu kỳ quét: {e_save}")
                    return
                self.log(f"[Work 59] Đã lưu chu kỳ quét: mỗi {sec} giây.")
            lbl_desc.configure(text=_desc_text(sec))
        entry_interval.bind("<Return>", _save_interval)
        entry_interval.bind("<FocusOut>", _save_interval)
        badge = ctk.CTkLabel(card, text="SẴN SÀNG", width=105, height=24, corner_radius=12, fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold"))
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    def create_log_nkxl_card(self, default_month, default_year):
        task_id = "task_ra_soat_log"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8, height=72)
        card.pack(fill="x", pady=4, padx=2)

        var = ctk.BooleanVar(value=False)
        self.task_vars[task_id] = var

        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))

        cb = ctk.CTkCheckBox(
            top_row, text="7. Rà soát Log cuộc gọi & NKXL", variable=var,
            font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color=self.COLOR_ACCENT
        )
        cb.pack(side="left")

        # command=_update_t7_live_date: đổi tháng/năm/ngày khi Task 7 đang chạy sẽ được thread nền nhận qua biến dùng chung
        self.combo_log_month = ctk.CTkComboBox(top_row, values=self.months_list, width=95, height=26, font=ctk.CTkFont(size=12),
                                               state="readonly", command=self._update_t7_live_date)
        self.combo_log_month.set(default_month)
        self.combo_log_month.pack(side="left", padx=(15, 4))

        self.combo_log_year = ctk.CTkComboBox(top_row, values=self.years_list, width=75, height=26, font=ctk.CTkFont(size=12),
                                              state="readonly", command=self._update_t7_live_date)
        self.combo_log_year.set(default_year)
        self.combo_log_year.pack(side="left", padx=4)

        days_options = ["Cả tháng (Random)"] + [f"Ngày {i:02d}" for i in range(1, 32)]
        self.combo_log_day = ctk.CTkComboBox(top_row, values=days_options, width=130, height=26, font=ctk.CTkFont(size=11),
                                             state="readonly", command=self._update_t7_live_date)
        self.combo_log_day.set("Cả tháng (Random)")
        self.combo_log_day.pack(side="left", padx=4)

        btn_cfg_nv = ctk.CTkButton(
            top_row, text="⚙ Cài đặt Log & NV", width=125, height=26, font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="#334155", hover_color="#475569", command=self.open_config_task7_popup
        )
        add_tip(btn_cfg_nv, "Danh sách NV, số log, SĐT chỉ định, ca, dung lượng file, chiều gọi của CẤU HÌNH CHẤM đang chọn "
                            "cho Task 7 (dòng 'Cấu hình chấm' bên dưới). Mỗi cấu hình có danh sách NV riêng.")
        btn_cfg_nv.pack(side="left", padx=6)

        # Cấu hình chấm (cột đánh giá + prompt) - nhiều cấu hình; Task 7 và 7.1 mỗi task chọn cấu hình riêng
        self._build_profile_row(card, "task7")

        lbl_desc = ctk.CTkLabel(
            card, text="Quét voiprecord theo ca/dung lượng, AI chấm theo các cột của Cấu hình chấm, tra NKXL trên CCS, "
                       "xuất Excel (Chi tiết + Tổng hợp + Cần xem lại)",
            font=ctk.CTkFont(size=11), text_color="#94A3B8"
        )
        lbl_desc.pack(anchor="w", padx=45, pady=(2, 6))

        badge = ctk.CTkLabel(
            card, text="SẴN SÀNG", width=105, height=24, corner_radius=12,
            fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold")
        )
        badge.place(relx=1.0, rely=0.5, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    # ---------- Cấu hình chấm (Task 7 / 7.1: mỗi task chọn cấu hình riêng) ----------
    def _build_profile_row(self, card, task):
        """Dòng 'Cấu hình chấm:' (ô chọn + các nút) trên card Task 7 (task='task7') hoặc 7.1 (task='task71')"""
        if not hasattr(self, "_profile_combos"):
            self._profile_combos, self._profile_ids = {}, {}
        other = "Task 7.1" if task == "task7" else "Task 7"
        row_prof = ctk.CTkFrame(card, fg_color="transparent")
        row_prof.pack(fill="x", padx=45, pady=(4, 0))
        add_tip(ctk.CTkLabel(row_prof, text="Cấu hình chấm:", font=ctk.CTkFont(size=11, weight="bold")),
                f"Mỗi cấu hình chấm gồm: cột đánh giá + prompt / điều kiện AI dùng để chấm, danh sách NV, ca / dung lượng / "
                f"chiều gọi. Mỗi task có KHO cấu hình RIÊNG: thêm / sửa / xóa / chọn ở task này KHÔNG ảnh hưởng {other} "
                "(vd Task 7 chấm 'HTKT Phòng 1', Task 7.1 chấm 'Hậu kiểm KD'). Tạo nhiều cấu hình cho các phòng / loại cuộc "
                "gọi khác nhau.").pack(side="left")
        combo = ctk.CTkComboBox(row_prof, values=[], width=240, height=26, font=ctk.CTkFont(size=11), state="readonly",
                                command=lambda name, t=task: self._on_profile_selected(t, name))
        combo.pack(side="left", padx=6)
        self._profile_combos[task] = combo
        # Nhóm nút: [Sửa (chính) · Mới] | [Nhập · Xuất · Lịch sử] | [Xóa] - Xóa đứng riêng cuối hàng cho khỏi bấm nhầm
        groups = (
            (("⚙ Sửa", self._profile_edit, "primary", "Sửa cấu hình đang chọn: NV & nguồn gọi, bối cảnh chung, cột đánh giá, "
                                                     "điểm, cột hệ thống, xem prompt, 🧪 chấm thử 1 file."),
             ("＋ Mới", self._profile_new, "secondary", "Tạo cấu hình mới (trống hoặc sao chép cấu hình đang chọn) và chọn "
                                                      "cho task này.")),
            (("📥 Nhập", self._profile_import, "secondary", "Nhập file cấu hình (.cauhinh.json) người khác gửi và chọn cho "
                                                          "task này."),
             ("📤 Xuất", self._profile_export, "secondary", "Xuất cấu hình đang chọn ra file để gửi cho người / phòng khác "
                                                          "(không kèm danh sách NV)."),
             ("📜 Lịch sử", self._open_history, "secondary", "Tra cứu kết quả đã chấm theo ngày / NV / SĐT, xuất lại Excel.")),
            (("🗑 Xóa", self._profile_delete, "danger", "Xóa cấu hình đang chọn (lịch sử đã chấm vẫn giữ nguyên)."),),
        )
        for gi, group in enumerate(groups):
            if gi:
                ui_style.separator(row_prof, height=22, padx=5)
            for txt, cmd, role, tip_txt in group:
                add_tip(ctk.CTkButton(row_prof, text=txt, width=80, height=28, font=ctk.CTkFont(size=11, weight="bold"),
                                      role=role, command=lambda c=cmd, t=task: c(t)),
                        tip_txt).pack(side="left", padx=2)
        self._refresh_profile_combo()

    def _migrate_task7_staff_once(self):
        """Nâng cấp: danh sách NV + ca / dung lượng của Task 7 bản cũ (lưu chung) chuyển vào cấu hình chấm đang chọn cho
        Task 7 (chỉ chạy 1 lần). Máy chưa từng cài đặt Task 7 thì không nạp danh sách NV mặc định của Phòng 1"""
        import cau_hinh_cham as ch
        raw = read_config()
        if raw.get(ch.STAFF_MIGRATED_KEY):
            return
        t7 = raw.get("task7_config") if isinstance(raw.get("task7_config"), dict) else {}
        saved_map = raw.get(EXT_MAP_CONFIG_KEY)
        if isinstance(saved_map, dict):
            legacy_map = {str(a).strip(): str(e).strip() for a, e in saved_map.items() if str(e).strip().isdigit()}
        else:
            legacy_map = dict(DEFAULT_EXT_MAP) if t7 else {}
        legacy_src = {"ca": t7.get("shift", ""), "min_kb": t7.get("min_kb", 300), "max_kb": t7.get("max_kb", 1000),
                      "chieu": "ca_hai"} if t7 else {}
        moved = ch.migrate_legacy_staff(t7.get("user_targets") or {}, legacy_map, legacy_src)
        if moved:
            msg = (f"[Cấu hình chấm] Đã chuyển {moved} NV của Task 7 vào cấu hình chấm đang chọn cho Task 7 "
                   "(từ giờ mỗi cấu hình có danh sách NV riêng: ⚙ Cài đặt Log & NV).")
            self.after(1500, lambda: self.log(msg))     # lúc này ô nhật ký có thể chưa được tạo

    def _profile_name(self, task):
        combo = getattr(self, "_profile_combos", {}).get(task)
        return combo.get() if combo else ""

    def _refresh_profile_combo(self, select_id=None, task=None):
        """Nạp lại danh sách cấu hình chấm vào các ô chọn (tự tạo 'HTKT Phòng 1' nếu chưa có cấu hình nào).
        select_id + task: chọn cấu hình đó cho task"""
        import cau_hinh_cham as ch
        try:
            ch.ensure_default()             # tách kho cấu hình cũ (1 lần) + bảo đảm mỗi task có cấu hình
            try:
                self._migrate_task7_staff_once()    # lỗi chuyển NV cũ không được làm trống ô chọn cấu hình
            except Exception as e_mig:
                self.after(1500, lambda m=str(e_mig): self.log(f"[!] Chưa chuyển được danh sách NV Task 7 cũ: {m}"))
            if select_id and task:
                ch.set_active_id(select_id, task)
        except Exception as e:
            self.log(f"[!] Không đọc được cấu hình chấm: {e}")
            return
        # MỖI TASK có kho cấu hình RIÊNG: ô chọn của task nào chỉ hiện cấu hình của task đó
        for t, combo in self._profile_combos.items():
            profs = ch.list_profiles(t)
            self._profile_ids[t] = {p["ten"]: p["id"] for p in profs}
            names = list(self._profile_ids[t])
            active = ch.get_active_id(t)
            combo.configure(values=names)
            cur = next((p["ten"] for p in profs if p["id"] == active), names[0] if names else "")
            combo.set(cur)
            if cur and self._profile_ids[t][cur] != active:
                ch.set_active_id(self._profile_ids[t][cur], t)
        if self.custom_manual_wav_files and hasattr(self, "frame_wav_items"):
            self.refresh_manual_wav_display()       # danh sách NV để chọn trên card 7.1 có thể vừa đổi

    def _on_profile_selected(self, task, name):
        import cau_hinh_cham as ch
        pid = self._profile_ids.get(task, {}).get(name)
        if pid:
            ch.set_active_id(pid, task)
            self.log(f"[Cấu hình chấm] {ch.TASK_LABEL.get(task, task)} đang dùng: {name}")
            if task == "task71" and self.custom_manual_wav_files:
                self.refresh_manual_wav_display()       # danh sách NV để chọn theo cấu hình mới

    def _profile_edit(self, task):
        import cau_hinh_ui
        pid = self._profile_ids.get(task, {}).get(self._profile_name(task))
        if not pid:
            return
        try:
            cau_hinh_ui.open_profile_editor(self, pid=pid, on_saved=lambda cfg: self._refresh_profile_combo(cfg["id"], task),
                                            tip=add_tip)
        except Exception as e:
            messagebox.showerror("Cấu hình chấm", f"Không mở được cấu hình:\n{e}", parent=self)

    def _profile_new(self, task):
        import cau_hinh_cham as ch
        import cau_hinh_ui
        cur_name = self._profile_name(task)
        ans = messagebox.askyesnocancel(
            "Tạo cấu hình chấm mới",
            f"Sao chép từ cấu hình đang chọn '{cur_name}' để sửa tiếp?\n\n"
            "Có = sao chép (giữ các cột, bối cảnh)\nKhông = tạo cấu hình trống", parent=self)
        if ans is None:
            return
        try:
            if ans and self._profile_ids.get(task, {}).get(cur_name):
                cfg = ch.load_profile(self._profile_ids[task][cur_name])
                cfg["ten"] = cfg["ten"] + " (bản sao)"
                cfg["task"] = task          # bản sao thuộc đúng task đang thao tác
            else:
                cfg = ch.new_profile("Cấu hình mới", task)
            cau_hinh_ui.open_profile_editor(self, cfg=cfg, is_new=True,
                                            on_saved=lambda saved: self._refresh_profile_combo(saved["id"], task), tip=add_tip)
        except Exception as e:
            messagebox.showerror("Cấu hình chấm", f"Không tạo được cấu hình mới:\n{e}", parent=self)

    def _profile_delete(self, task):
        import cau_hinh_cham as ch
        name = self._profile_name(task)
        pid = self._profile_ids.get(task, {}).get(name)
        if not pid:
            return
        label = ch.TASK_LABEL.get(task, task)
        if len(self._profile_ids.get(task, {})) <= 1:
            messagebox.showinfo("Xóa cấu hình", f"Đây là cấu hình duy nhất của {label} - cần ít nhất 1 cấu hình để chấm.", parent=self)
            return
        # Kho cấu hình của mỗi task là RIÊNG: xóa ở đây chỉ mất cấu hình của task này, task kia không bị ảnh hưởng
        if not messagebox.askyesno(
                "Xóa cấu hình", f"Xóa cấu hình '{name}' của {label}?\n\nKết quả đã chấm bằng cấu hình này trong Lịch sử vẫn giữ nguyên "
                                f"(xuất lại Excel được). Muốn giữ bản dự phòng thì bấm 📤 Xuất trước.\n\n"
                                f"(Chỉ xóa ở {label}; task còn lại có kho cấu hình riêng, không bị đổi.)", parent=self):
            return
        try:
            ch.delete_profile(pid)
        except Exception as e:
            messagebox.showerror("Xóa cấu hình", f"Không xóa được:\n{e}", parent=self)
            return
        self._refresh_profile_combo()
        self.log(f"[Cấu hình chấm] Đã xóa '{name}'. Đang dùng: "
                 + " · ".join(f"{ch.TASK_LABEL[t]} = {self._profile_name(t)}" for t in self._profile_combos))

    def _profile_import(self, task):
        import cau_hinh_cham as ch
        path = filedialog.askopenfilename(parent=self, title="Chọn file cấu hình chấm",
                                          filetypes=[("Cấu hình chấm", "*.cauhinh.json *.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            cfg = ch.import_profile(path, task)
        except Exception as e:
            messagebox.showerror("Nhập cấu hình", f"Không nhập được:\n{e}", parent=self)
            return
        self._refresh_profile_combo(cfg["id"], task)
        label = ch.TASK_LABEL.get(task, task)
        self.log(f"[Cấu hình chấm] Đã nhập '{cfg['ten']}' ({len(cfg['cot'])} cột) và chọn cho {label}.")
        messagebox.showinfo("Nhập cấu hình", f"Đã nhập cấu hình '{cfg['ten']}' và chọn làm cấu hình của {label}.", parent=self)

    def _profile_export(self, task):
        import cau_hinh_cham as ch
        pid = self._profile_ids.get(task, {}).get(self._profile_name(task))
        if not pid:
            return
        try:
            cfg = ch.load_profile(pid)
        except Exception as e:
            messagebox.showerror("Xuất cấu hình", f"Không đọc được cấu hình:\n{e}", parent=self)
            return
        path = filedialog.asksaveasfilename(parent=self, title="Lưu file cấu hình chấm", initialdir=get_output_dir(),
                                            initialfile=f"{cfg['id']}{ch.FILE_EXT}", defaultextension=".json",
                                            filetypes=[("Cấu hình chấm", "*.cauhinh.json")])
        if not path:
            return
        try:
            ch.export_profile(cfg, path)
        except Exception as e:
            messagebox.showerror("Xuất cấu hình", f"Không lưu được:\n{e}", parent=self)
            return
        self.log(f"[Cấu hình chấm] Đã xuất '{cfg['ten']}' ra file: {path}")

    def _open_history(self, task=None):
        import cau_hinh_ui
        try:
            cau_hinh_ui.open_history_window(self, tip=add_tip, task=task)
        except Exception as e:
            messagebox.showerror("Lịch sử chấm", f"Không mở được lịch sử:\n{e}", parent=self)

    def create_manual_log_card(self):
        """Chức năng con 7.1: Import file log .wav có sẵn và danh sách xóa từng file động"""
        task_id = "task_ra_soat_manual"
        card = ctk.CTkFrame(self.tasks_container, fg_color=self.COLOR_CARD, corner_radius=8)
        card.pack(fill="x", pady=4, padx=2)

        var = ctk.BooleanVar(value=False)
        self.task_vars[task_id] = var

        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=15, pady=(6, 0))

        cb = ctk.CTkCheckBox(
            top_row, text="↳ 7.1. Đánh giá Log từ file ghi âm có sẵn (.wav / .mp3 import)", variable=var,
            font=ctk.CTkFont(size=13, weight="bold"), checkmark_color="#FFFFFF", fg_color="#8B5CF6"
        )
        cb.pack(side="left")

        self.btn_choose_manual_wav = ctk.CTkButton(
            top_row, text="📂 Chọn file ghi âm", width=160, height=26, font=ctk.CTkFont(size=11, weight="bold"),
            fg_color="#334155", hover_color="#475569", command=self.choose_manual_wav_files
        )
        add_tip(self.btn_choose_manual_wav,
                "Chọn 1 hoặc nhiều file ghi âm (.wav, .mp3, .aac, .ogg, .flac). Mỗi file hiện 1 dòng: NV / SĐT / ngày giờ "
                "tự điền theo tên file, file đã đổi tên (vd log.wav) thì điền tay. 2 file của cùng 1 cuộc gọi "
                "(bản '-..._OTXT') tự gộp còn 1.")
        self.btn_choose_manual_wav.pack(side="left", padx=15)

        # Cấu hình chấm riêng của Task 7.1 (độc lập với Task 7)
        self._build_profile_row(card, "task71")

        lbl_desc = ctk.CTkLabel(
            card, text="AI bóc băng & chấm theo các cột đang Bật của Cấu hình chấm chọn ở trên; tự tra NKXL trên CCS nếu có SĐT",
            font=ctk.CTkFont(size=11), text_color="#A78BFA"
        )
        lbl_desc.pack(anchor="w", padx=45, pady=(0, 4))

        # KHUNG HIỂN THỊ DANH SÁCH FILE VÀ NÚT XÓA TỪNG FILE ĐỘNG
        self.frame_wav_items = ctk.CTkFrame(card, fg_color="transparent")

        badge = ctk.CTkLabel(
            card, text="SẴN SÀNG", width=105, height=24, corner_radius=12,
            fg_color="#334155", text_color="#E2E8F0", font=ctk.CTkFont(size=10, weight="bold")
        )
        badge.place(relx=1.0, rely=0.25, anchor="e", x=-15)
        self.task_badges[task_id] = badge

    def set_task_badge(self, task_id, status_type, text):
        colors = {
            "ready": ("#334155", "#E2E8F0"),
            "running": (self.COLOR_WARNING, "#000000"),
            "paused": ("#6366F1", "#FFFFFF"),
            "stopped": ("#94A3B8", "#000000"),
            "success": (self.COLOR_SUCCESS, "#FFFFFF"),
            "failed": (self.COLOR_DANGER, "#FFFFFF"),
            "empty": ("#B45309", "#FFFFFF"),
        }
        bg_col, text_col = colors.get(status_type, ("#334155", "#E2E8F0"))
        def _update():
            badge = self.task_badges.get(task_id)
            if badge:
                badge.configure(fg_color=bg_col, text_color=text_col, text=text)
        self.after(0, _update)

    def log(self, text, level=None):
        """level: ép màu cho dòng (vd 'log_summary'); bỏ trống -> tự nhận theo ký hiệu lỗi / cảnh báo / thành công"""
        cur_time = time.strftime("%H:%M:%S")
        log_line = f"[{cur_time}] {text}\n"

        # Ghi nhận bước gần nhất cho thanh trạng thái. Dòng "... vẫn đang chờ / còn Ns" chỉ là nhịp chờ,
        # không tính là bước mới để bộ đếm "đang chờ phản hồi" chạy liên tục
        if not str(text).lstrip().startswith("..."):
            self._last_log_at = time.time()
            last_lines = [ln.strip(" ║│┌└╔╚═─") for ln in str(text).splitlines() if ln.strip(" ║│┌└╔╚═─")]
            if last_lines:
                self._last_log_text = last_lines[-1]

        # Ghi đầy đủ ra file log của lần chạy hiện tại (gọi được từ mọi thread)
        with self._log_file_lock:
            if self._log_fp:
                try:
                    self._log_fp.write(log_line)
                    self._log_fp.flush()
                except Exception:
                    pass

        # Tìm đường dẫn ngay ở luồng gọi log (không làm chậm giao diện)
        try:
            paths = find_existing_paths(text) if ":\\" in str(text) else []
        except Exception:
            paths = []
        level = level or log_level(text)    # lỗi -> đỏ, cảnh báo -> vàng, thành công -> xanh

        def _append():
            self._ensure_log_tags()
            tags = (level,) if level else None
            if paths:
                self.textbox_log.insert("end", log_line[:-1], tags)
                for p in paths:
                    self._insert_open_buttons(p)
                self.textbox_log.insert("end", "\n")
            else:
                self.textbox_log.insert("end", log_line, tags)
            # Chỉ giữ MAX_LOG_LINES dòng cuối trên giao diện để không chậm dần khi chạy lâu
            try:
                line_count = int(self.textbox_log.index("end-1c").split(".")[0])
                if line_count > MAX_LOG_LINES:
                    self.textbox_log.delete("1.0", f"{line_count - MAX_LOG_LINES}.0")
            except Exception:
                pass
            self.textbox_log.see("end")
        try:
            self.after(0, _append)
        except Exception:
            pass  # Cửa sổ đã đóng

    # ---------- Giao diện sáng / tối + cỡ chữ ----------
    @staticmethod
    def _theme_btn_text():
        return "☀ Sáng" if ui_style.current_mode() == "dark" else "🌙 Tối"

    def _toggle_theme(self):
        ui_style.set_mode("light" if ui_style.current_mode() == "dark" else "dark")
        self.btn_theme.configure(text=self._theme_btn_text())
        self._log_tags_ready = False        # màu chữ dòng log (tag tkinter) đặt lại theo chế độ mới
        self._ensure_log_tags()
        self.log(f"[Giao diện] Đã chuyển sang giao diện {'tối' if ui_style.current_mode() == 'dark' else 'sáng'}. "
                 "Cửa sổ cài đặt đang mở nên đóng rồi mở lại để đổi màu hết.")

    def _change_scale(self, label):
        ui_style.set_scale(ui_style.SCALES.get(label, 1.0))
        self.log(f"[Giao diện] Cỡ chữ: {label}.")

    def _ensure_log_tags(self):
        if getattr(self, "_log_tags_ready", False):
            return
        for tag, color in LOG_LEVEL_COLORS.items():
            self.textbox_log.tag_config(tag, foreground=color)
        self._log_tags_ready = True

    def _insert_open_buttons(self, path):
        """Chèn nút bấm ngay sau dòng log: file -> [Mở file] [Thư mục]; thư mục -> [Mở thư mục]"""
        if os.path.isdir(path):
            buttons = [(LOG_BTN_OPEN_DIR, "open")]
        else:
            buttons = [(LOG_BTN_OPEN_FILE, "open"), (LOG_BTN_REVEAL, "reveal")]
        for label, action in buttons:
            self.textbox_log.insert("end", "  ")
            self.textbox_log.insert("end", label, self._open_tag(path, action))

    def _open_tag(self, path, action) -> str:
        """1 tag cho mỗi (đường dẫn, hành động): bấm vào chữ mang tag -> mở. Tag dùng lại khi đường dẫn xuất hiện lại"""
        if not hasattr(self, "_open_tags"):
            self._open_tags = {}
        key = (path, action)
        if key in self._open_tags:
            return self._open_tags[key]
        tag = f"open_{len(self._open_tags)}"
        self._open_tags[key] = tag
        tb = self.textbox_log
        tb.tag_config(tag, background=ui_style.ACCENT if action != "reveal" else "#5B7A99", foreground="#FFFFFF")
        tb.tag_bind(tag, "<Button-1>", lambda e, p=path, a=action: self._open_path(p, a))
        tb.tag_bind(tag, "<Enter>", lambda e: tb._textbox.configure(cursor="hand2"))
        tb.tag_bind(tag, "<Leave>", lambda e: tb._textbox.configure(cursor="xterm"))
        return tag

    def _open_path(self, path, action):
        if not os.path.exists(path):
            messagebox.showwarning("Không tìm thấy",
                                   f"File / thư mục không còn ở vị trí này (đã bị xóa hoặc di chuyển):\n{path}", parent=self)
            return
        try:
            if action == "reveal":
                # Mở thư mục chứa file và chọn sẵn file đó
                subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
            else:
                os.startfile(path)
        except Exception as e:
            messagebox.showerror("Không mở được", f"{path}\n\n{e}", parent=self)

    def _log_text_plain(self) -> str:
        """Nội dung ô log để sao chép / xuất file: bỏ chữ của các nút mở file"""
        return _LOG_BTN_RE.sub("", self.textbox_log.get("1.0", "end-1c")).strip()

    def _open_run_log_file(self):
        try:
            os.makedirs(LOG_DIR, exist_ok=True)
            # Dọn bớt file log cũ, chỉ giữ MAX_LOG_FILES file gần nhất
            old_files = sorted(glob.glob(os.path.join(LOG_DIR, "PPC_*.log")))
            for f_old in old_files[:max(0, len(old_files) - (MAX_LOG_FILES - 1))]:
                try: os.remove(f_old)
                except Exception: pass
            path = os.path.join(LOG_DIR, f"PPC_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.log")
            with self._log_file_lock:
                self._log_fp = open(path, "a", encoding="utf-8")
            return path
        except Exception:
            return None

    def _close_run_log_file(self):
        with self._log_file_lock:
            if self._log_fp:
                try: self._log_fp.close()
                except Exception: pass
                self._log_fp = None

    def _status_tick(self):
        """Cập nhật thanh trạng thái 4 lần/giây trong lúc chạy (main thread)"""
        if not self.is_running:
            return
        now = time.time()
        elapsed = int(now - self._run_started_at)
        idle = int(now - self._last_log_at)
        if self.stop_event.is_set():
            icon, state = "■", "Đang dừng, chờ đóng trình duyệt..."
        elif not self.pause_event.is_set():
            icon, state = "⏸", "Đang tạm dừng"
        else:
            icon = "◐◓◑◒"[self._spinner_i % 4]
            self._spinner_i += 1
            state = "Đang chạy"
        wait_note = f"  •  đang chờ phản hồi {idle}s" if state == "Đang chạy" and idle >= 5 else ""
        detail = self._last_log_text[:120]
        try:
            self.lbl_status.configure(
                text=f"{icon} {state}  •  {elapsed // 60:02d}:{elapsed % 60:02d}{wait_note}  •  {detail}",
                text_color="#FCD34D" if wait_note else "#94A3B8"
            )
            self.after(250, self._status_tick)
        except Exception:
            pass  # Cửa sổ đã đóng

    def _set_result_badge(self, task_id, result):
        """
        Nhãn theo kết quả thực tế của Task 7 / 7.1: result = (số log AI đánh giá được, lưu Excel ok, số log AI lỗi).
        Trả về True nếu coi là chưa thành công.
        """
        if not isinstance(result, tuple) or len(result) < 2:
            self.set_task_badge(task_id, "success", "THÀNH CÔNG")
            return False
        count, excel_ok = result[0], result[1]
        ai_failed = result[2] if len(result) > 2 else 0
        if (count or ai_failed) and not excel_ok:
            self.set_task_badge(task_id, "failed", "LỖI LƯU EXCEL")
            return True
        if count == 0 and ai_failed:
            self.set_task_badge(task_id, "failed", "AI LỖI")
            return True
        if count == 0:
            self.set_task_badge(task_id, "empty", "KHÔNG CÓ KQ")
            return True
        if ai_failed:
            self.set_task_badge(task_id, "empty", f"CÓ {ai_failed} AI LỖI")
            return True
        self.set_task_badge(task_id, "success", "THÀNH CÔNG")
        return False

    def clear_log(self):
        self.textbox_log.delete("1.0", "end")

    def copy_log(self):
        log_content = self._log_text_plain()
        if not log_content:
            return
        self.clipboard_clear()
        self.clipboard_append(log_content)
        self.update()
        self.btn_copy_log.configure(text="✔ Đã Copy", fg_color=self.COLOR_SUCCESS)
        self.after(1500, lambda: self.btn_copy_log.configure(text="📋 Sao chép", fg_color="#334155"))

    def export_log(self):
        log_content = self._log_text_plain()
        if not log_content:
            return
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        desktop_path = get_output_dir()
        file_path = filedialog.asksaveasfilename(
            initialdir=desktop_path, initialfile=f"PPC_Log_{timestamp}.txt", defaultextension=".txt"
        )
        if file_path:
            try:
                with open(file_path, "w", encoding="utf-8") as f:
                    f.write(log_content)
                self.btn_export_log.configure(text="✔ Đã Lưu", fg_color=self.COLOR_SUCCESS)
                self.after(1500, lambda: self.btn_export_log.configure(text="📥 Xuất Log", fg_color="#334155"))
            except Exception as e:
                self.log(f"[-] Lỗi lưu file log: {e}")

    def select_all_tasks(self):
        for var in self.task_vars.values():
            var.set(True)

    def deselect_all_tasks(self):
        for var in self.task_vars.values():
            var.set(False)

    def toggle_pause(self):
        if self.pause_event.is_set():
            self.pause_event.clear()
            self.btn_pause.configure(text="▶ TIẾP TỤC")
            self.btn_pause.set_role("save")
            self.log("[!] Đã tạm dừng tiến trình.")
        else:
            self.pause_event.set()
            self.btn_pause.configure(text="⏸ TẠM DỪNG")
            self.btn_pause.set_role("warning")
            self.log("[!] Đã tiếp tục tiến trình.")

    def stop_tasks(self):
        self.log("\n[🛑] YÊU CẦU DỪNG HẲN: Đang lập tức ngắt toàn bộ trình duyệt & luồng xử lý...")
        self.stop_event.set()
        self.pause_event.set()
        self.btn_stop.configure(state="disabled")
        self.btn_pause.configure(state="disabled")

    def start_tasks(self):
        selected_tasks = [t_id for t_id, var in self.task_vars.items() if var.get()]
        if not selected_tasks:
            self.log("[!] Vui lòng chọn ít nhất một công việc để bắt đầu!")
            return

        if self.worker_thread and self.worker_thread.is_alive():
            self.log("[!] Tiến trình trước vẫn đang dừng, vui lòng đợi vài giây rồi bấm lại.")
            return

        if "task_gia_han_cert" in selected_tasks and not load_secret("cert_password"):
            self.log("[!] Task Gia hạn cert: chưa có 'Mật khẩu chung chứng thư số' - nhập ở ⚙ CÀI ĐẶT CHUNG (mục 1) rồi chạy lại.")
            return
        if "task_gia_han_cert" in selected_tasks and not self._confirm_cert_renewal(selected_tasks):
            self.log("[!] Đã hủy: task Gia hạn cert chưa chọn file danh sách hoặc chưa được xác nhận.")
            return

        cfg = load_general_config()
        ccs_user = cfg.get("ccs_user", "").strip()
        ccs_pass = cfg.get("ccs_pass", "")
        gemini_key = cfg.get("gemini_api_key", "").strip()
        openai_key = cfg.get("openai_api_key", "").strip()
        ai_model = cfg.get("ai_model", AI_MODELS[0])

        need_login_tasks = {"task_kpi", "task_hau_kiem", "task_chuyen_viec_59", "task_ra_soat_log", "task_bao_cao_ngay", "task_thu7"}
        if any(t in selected_tasks for t in need_login_tasks) and (not ccs_user or not ccs_pass):
            self.log("[!] Vui lòng bấm vào '⚙ CÀI ĐẶT CHUNG' để nhập Tài khoản và Mật khẩu!")
            return

        if "task_bao_cao_ngay" in selected_tasks:
            # Tool mở từ hôm trước mà chưa sửa ô ngày -> tự cập nhật thành "hôm qua" của hôm nay
            if self.entry_daily_date.get().strip() == self._daily_default_date != self._yesterday_str():
                self._daily_default_date = self._yesterday_str()
                self.entry_daily_date.delete(0, "end")
                self.entry_daily_date.insert(0, self._daily_default_date)
            try:
                d_report = datetime.datetime.strptime(self.entry_daily_date.get().strip(), "%d/%m/%Y").date()
            except ValueError:
                self.log("[!] Báo cáo đầu ngày: ô Ngày phải có dạng dd/mm/yyyy (vd 30/09/2026)!")
                return
            if d_report >= datetime.date.today():
                self.log("[!] Báo cáo đầu ngày: ngày báo cáo phải là ngày đã qua (mặc định là hôm qua)!")
                return
            night, day = load_daily_accs()
            if self.var_daily_handover.get() and (not night or not day):
                self.log("[!] Báo cáo đầu ngày: chưa chọn acc trực đêm / acc ca ngày (bấm '⚙ Cài đặt acc'), hoặc bỏ tick 'Bàn giao Work 59'.")
                return
            self._run_daily = {"date": d_report, "night": night, "day": day,
                               "handover": self.var_daily_handover.get(), "vala": self.var_daily_vala.get(),
                               "vala_to": self.entry_daily_vala_to.get().strip(),
                               "ca3": self.var_daily_ca3.get(), "mysql": self._mysql_cfg()}

        if "task_thu7" in selected_tasks:
            try:
                d_sat = datetime.datetime.strptime(self.entry_thu7_date.get().strip(), "%d/%m/%Y").date()
            except ValueError:
                self.log("[!] Số liệu Thứ 7: ô ngày phải có dạng dd/mm/yyyy (vd 26/09/2026)!")
                return
            if d_sat.weekday() != 5:
                self.log(f"[!] Số liệu Thứ 7: ngày {d_sat:%d/%m/%Y} không phải thứ 7!")
                return
            if d_sat > datetime.date.today():
                self.log("[!] Số liệu Thứ 7: ngày thứ 7 chưa tới!")
                return
            if d_sat == datetime.date.today() and datetime.datetime.now().time() < datetime.time(20, 30):
                # Ca chiều kết thúc 20h: chạy sớm hơn sẽ ghi số liệu dở dang lên sheet
                self.log("[!] Số liệu Thứ 7: ca chiều chưa kết thúc - chạy sau 20:30 hôm nay (hoặc các ngày sau) để có đủ số liệu.")
                return
            if not load_secret("mysql_pass"):
                self.log("[!] Số liệu Thứ 7: chưa nhập mật khẩu MySQL (bấm '⚙ Cài đặt MySQL' trên card 2.1)!")
                return
            self._run_thu7 = {"date": d_sat, "mysql": self._mysql_cfg()}

        if "task_tldu" in selected_tasks:
            import task_kiem_tra_tldu as tl
            try:
                d_chk = datetime.datetime.strptime(self.entry_tldu_date.get().strip(), "%d/%m/%Y").date()
            except ValueError:
                self.log("[!] 2.2 Kiểm tra tỷ lệ đáp ứng: ô Ngày phải có dạng dd/mm/yyyy!")
                return
            if d_chk > datetime.date.today():
                self.log("[!] 2.2 Kiểm tra tỷ lệ đáp ứng: ngày kiểm tra chưa tới!")
                return
            try:
                t_from, t_to = tl.parse_hhmm(self.entry_tldu_from.get()), tl.parse_hhmm(self.entry_tldu_to.get())
            except ValueError as e_t:
                self.log(f"[!] 2.2 Kiểm tra tỷ lệ đáp ứng: {e_t}")
                return
            if t_from >= t_to:
                self.log("[!] 2.2 Kiểm tra tỷ lệ đáp ứng: giờ SQL 'từ' phải trước giờ 'đến'!")
                return
            mysql_cfg = self._mysql_cfg()
            if not mysql_cfg:
                self.log("[!] 2.2 Kiểm tra tỷ lệ đáp ứng: chưa nhập mật khẩu MySQL (bấm '⚙ Cài đặt MySQL' trên card 2.1)!")
                return
            self._run_tldu = {"date": d_chk, "from": self.entry_tldu_from.get().strip(), "to": self.entry_tldu_to.get().strip(),
                              "ca3": self.var_tldu_ca3.get(), "force": self.var_tldu_force.get(), "mysql": mysql_cfg}

        if "task_export_cert_vpn" in selected_tasks:
            if not self.custom_p12_files:
                self.log("[!] Bạn đã chọn task Xuất cert VPN nhưng chưa chọn file .p12 nào (bấm '📂 Chọn file .p12')!")
                return
            # Ô trống = mật khẩu chung chứng thư số (⚙ CÀI ĐẶT CHUNG, keyring)
            p12_pwd = self.entry_p12_pwd.get().strip() or load_secret("cert_password")
            if not p12_pwd:
                self.log("[!] Task Xuất cert VPN: chưa có mật khẩu .p12 - nhập 'Mật khẩu chung chứng thư số' ở ⚙ CÀI ĐẶT CHUNG "
                         "(hoặc gõ vào ô mật khẩu trên card).")
                return
            # Đọc ô mật khẩu ở luồng giao diện, luồng chạy task chỉ dùng bản sao này
            self._run_p12_files = list(self.custom_p12_files)
            self._run_p12_password = p12_pwd

        if "task_ra_soat_manual" in selected_tasks and not self.custom_manual_wav_files:
            self.log("[!] Bạn đã chọn Task 7.1 nhưng chưa nạp file ghi âm nào!")
            return
        if "task_ra_soat_manual" in selected_tasks:
            # Đọc bảng NV / SĐT / ngày giờ ở luồng giao diện, luồng chạy task chỉ dùng bản sao này
            self._run_wav_info, info_errs = self._collect_manual_file_info()
            if info_errs:
                self.log("[!] Task 7.1: bảng thông tin file có ô chưa đúng - sửa rồi chạy lại:\n  • " + "\n  • ".join(info_errs))
                return

        if "task_ra_soat_log" in selected_tasks or "task_ra_soat_manual" in selected_tasks:
            if "openai" in ai_model.lower() and not openai_key and not gemini_key:
                self.log("[!] Bạn đang chọn ưu tiên OpenAI nhưng chưa nhập API Key trong '⚙ CÀI ĐẶT CHUNG'!")
                return
            elif "gemini" in ai_model.lower() and not gemini_key and not openai_key:
                self.log("[!] Vui lòng nhập ít nhất một Gemini API Key hoặc OpenAI Key trong '⚙ CÀI ĐẶT CHUNG'!")
                return

        # Work 59 chạy liên tục tới khi bấm Dừng -> luôn cho chạy CUỐI, không chặn các task khác
        if "task_chuyen_viec_59" in selected_tasks and selected_tasks[-1] != "task_chuyen_viec_59":
            selected_tasks.remove("task_chuyen_viec_59")
            selected_tasks.append("task_chuyen_viec_59")
            self.log("[i] Work 59 chạy liên tục tới khi bấm Dừng nên được xếp chạy SAU CÙNG, sau các task khác.")

        for t_id in selected_tasks:
            self.set_task_badge(t_id, "ready", "SẴN SÀNG")

        self.stop_event.clear()
        self.pause_event.set()
        self.is_running = True
        self._run_started_at = time.time()
        self._last_log_at = time.time()
        self._last_log_text = "Đang khởi động..."
        self.after(0, self._status_tick)

        self.btn_run.configure(state="disabled", fg_color=ui_style.DISABLED_FG)
        self.btn_pause.configure(state="normal", text="⏸ TẠM DỪNG")
        self.btn_pause.set_role("warning")
        self.btn_stop.configure(state="normal")

        def _month_year(month_attr, year_attr):
            # Bản demo (chỉ Task 7) không có các card Thống kê / KPI / Hậu kiểm -> không có ô tháng/năm của chúng
            cb_m, cb_y = getattr(self, month_attr, None), getattr(self, year_attr, None)
            if cb_m is None or cb_y is None:
                return None, None
            return int(cb_m.get().replace("Tháng ", "")), int(cb_y.get())

        t3_month, t3_year = _month_year("combo_month", "combo_year")
        t4_month, t4_year = _month_year("combo_kpi_month", "combo_kpi_year")
        t5_month, t5_year = _month_year("combo_hk_month", "combo_hk_year")

        t7_month = int(self.combo_log_month.get().replace("Tháng ", ""))
        t7_year = int(self.combo_log_year.get())
        day_val = self.combo_log_day.get()
        t7_day = int(day_val.replace("Ngày ", "")) if "Ngày " in day_val else None
        self._update_t7_live_date()

        # Chụp danh sách file .wav tại thời điểm bấm chạy: xóa file trên giao diện lúc đang chạy không làm lệch vòng lặp
        self._run_wav_files = list(self.custom_manual_wav_files)

        self.worker_thread = threading.Thread(
            target=self.run_execution_flow,
            args=(selected_tasks, t3_month, t3_year, t4_month, t4_year, t5_month, t5_year, t7_year, t7_month, t7_day, ccs_user, ccs_pass, gemini_key, openai_key, ai_model),
            daemon=True
        )
        self.worker_thread.start()

    def run_execution_flow(self, selected_tasks, t3_month, t3_year, t4_month, t4_year, t5_month, t5_year, t7_year, t7_month, t7_day, ccs_user, ccs_pass, gemini_key, openai_key, ai_model):
        self.after(0, self.clear_log)   # Không gọi widget trực tiếp từ thread nền
        log_path = self._open_run_log_file()
        self.log(f"================ KHỞI ĐỘNG TIẾN TRÌNH PPC (v{APP_VERSION}) ================")
        out_warn = output_dir_warning(refresh=True)      # kiểm tra lại quyền ghi mỗi lần bấm chạy
        if out_warn:
            self.log(out_warn)
        else:
            self.log(f"[*] Thư mục lưu báo cáo: {get_output_dir()}")
        if log_path:
            self.log(f"[*] Nhật ký đầy đủ được lưu tại: {log_path}")
        total = len(selected_tasks)
        self.after(0, lambda: self.progress_bar.set(0))
        has_failure = False
        ai_keys_dead = False    # Task 7 vừa dừng vì không còn key / model AI -> 7.1 dùng cùng key, chạy cũng lỗi y hệt

        for index, task_id in enumerate(selected_tasks, start=1):
            if self.stop_event.is_set():
                self.set_task_badge(task_id, "stopped", "ĐÃ BỎ QUA")
                continue
            if task_id == "task_ra_soat_manual" and ai_keys_dead:
                self.log(f"\n[TIẾN TRÌNH {index}/{total}] [!] Bỏ qua Task 7.1: không còn key / model AI dùng được "
                         "(xem lỗi Task 7 ở trên). File đã chọn vẫn giữ nguyên - chạy lại khi có key.")
                self.set_task_badge(task_id, "failed", "HẾT KEY AI")
                has_failure = True
                continue

            self.set_task_badge(task_id, "running", "ĐANG CHẠY...")
            
            try:
                # 1. Check Cert EJBCA
                if task_id == "task_cert":
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Kiểm tra Cert EJBCA...")
                    from task_check_cert import run_check_cert_ejbca
                    run_check_cert_ejbca(log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
                    self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # TASK GIA HẠN CERT
                elif task_id == "task_gia_han_cert":
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Tự động gia hạn chứng thư số & Đóng gói Zip...")
                    from task_gia_han_cert import run_gia_han_cert
                    renew_file = self.custom_cert_file_path
                    # Bỏ chọn file ngay khi bắt đầu: lần chạy sau phải chọn và xác nhận lại
                    self.after(0, self._reset_cert_file_choice)
                    ok_count, problems = run_gia_han_cert(
                        input_file_path=renew_file,
                        log_callback=self.log,
                        stop_event=self.stop_event,
                        pause_event=self.pause_event
                    )
                    if problems:
                        self.set_task_badge(task_id, "empty", f"CÓ {problems} MỤC LỖI")
                        has_failure = True
                    elif ok_count == 0:
                        self.set_task_badge(task_id, "empty", "KHÔNG CÓ KQ")
                        has_failure = True
                    else:
                        self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # 2. Báo cáo số liệu HTKH đầu ngày
                elif task_id == "task_bao_cao_ngay":
                    d = self._run_daily
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Báo cáo số liệu HTKH ngày {d['date']:%d/%m/%Y}...")
                    from task_bao_cao_ngay import run_bao_cao_ngay
                    report, daily_problems = run_bao_cao_ngay(
                        d["date"], ccs_user, ccs_pass, load_work59_accs(), d["night"], d["day"],
                        do_handover=d["handover"], send_vala=d["vala"], vala_recipient=d.get("vala_to") or None,
                        log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event,
                        mysql_cfg=d["mysql"], sql_ca3=d["ca3"]
                    )

                    def _copy_report(text=report):
                        self.clipboard_clear()
                        self.clipboard_append(text)
                    self.after(0, _copy_report)
                    self.log("[Báo cáo ngày] 📋 Đã copy nội dung báo cáo vào bộ nhớ tạm (Ctrl+V để dán).")
                    if daily_problems:
                        self.set_task_badge(task_id, "empty", f"CẦN KIỂM TRA {len(daily_problems)}")
                        has_failure = True
                    else:
                        self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # 2.1 Số liệu HTKH Thứ 7
                elif task_id == "task_thu7":
                    t7s = self._run_thu7
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Số liệu HTKH Thứ 7 ngày {t7s['date']:%d/%m/%Y}...")
                    from task_thong_ke_thu7 import run_thong_ke_thu7
                    thu7_problems = run_thong_ke_thu7(
                        t7s["date"], ccs_user, ccs_pass, t7s["mysql"], load_work59_accs(),
                        log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event
                    )
                    if thu7_problems:
                        self.log(f"[Thứ 7] ⚠ {len(thu7_problems)} mục cần kiểm tra:")
                        for msg in thu7_problems:
                            self.log(f"   - {msg}")
                        self.set_task_badge(task_id, "empty", f"CẦN KIỂM TRA {len(thu7_problems)}")
                        has_failure = True
                    else:
                        self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # 2.2 Kiểm tra tỷ lệ đáp ứng thấp
                elif task_id == "task_tldu":
                    tx = self._run_tldu
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Kiểm tra tỷ lệ đáp ứng ngày {tx['date']:%d/%m/%Y}...")
                    from task_kiem_tra_tldu import run_kiem_tra_tldu
                    summary, tldu_problems, tldu_xlsx = run_kiem_tra_tldu(
                        tx["date"], tx["from"], tx["to"], tx["ca3"], tx["force"], tx["mysql"],
                        ccs_user=ccs_user, ccs_pass=ccs_pass, log_callback=self.log, stop_event=self.stop_event
                    )
                    self.log("\n[2.2] ================ TỔNG QUAN (đã copy, Ctrl+V để dán) ================", level="log_summary")
                    self.log(summary, level="log_summary")
                    self.log("[2.2] ===================================================================", level="log_summary")

                    def _copy_summary(text=summary):
                        self.clipboard_clear()
                        self.clipboard_append(text)
                    self.after(0, _copy_summary)
                    if not tldu_xlsx:
                        tldu_problems = list(tldu_problems) + ["Chưa lưu được file Excel chi tiết (xem dòng [!] ở trên)."]
                    if tldu_problems:
                        self.log(f"[2.2] ⚠ {len(tldu_problems)} mục cần kiểm tra:")
                        for msg in tldu_problems:
                            self.log(f"   - {msg}")
                        self.set_task_badge(task_id, "empty", f"CẦN KIỂM TRA {len(tldu_problems)}")
                        has_failure = True
                    else:
                        self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # Xuất cert VPN thủ công từ file .p12
                elif task_id == "task_export_cert_vpn":
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Xuất cert VPN từ {len(self._run_p12_files)} file .p12...")
                    from task_export_cert_vpn import run_export_cert_vpn
                    exp_ok, exp_failed = run_export_cert_vpn(
                        self._run_p12_files, password=self._run_p12_password,
                        log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event
                    )
                    if exp_failed:
                        self.set_task_badge(task_id, "empty", f"CÓ {exp_failed} FILE LỖI")
                        has_failure = True
                    else:
                        self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # 3. Thống kê lỗi
                elif task_id == "task_report":
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Thống kê lỗi Tháng {t3_month:02d}/{t3_year}...")
                    from task_thong_ke_loi import run_thong_ke_loi_thang
                    tk_rows, tk_problems = run_thong_ke_loi_thang(target_month=t3_month, target_year=t3_year, log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
                    if tk_problems:
                        # Sheet không đọc được / dòng không đọc được ngày -> đã ghi rõ trong log
                        self.set_task_badge(task_id, "empty", f"CẦN KIỂM TRA {tk_problems}")
                        has_failure = True
                    elif tk_rows == 0:
                        self.set_task_badge(task_id, "empty", "KHÔNG CÓ DỮ LIỆU")
                    else:
                        self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # 4. KPI tháng
                elif task_id == "task_kpi":
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Lập Báo cáo KPI Tháng {t4_month:02d}/{t4_year}...")
                    from task_bao_cao_kpi import run_tao_bao_cao_kpi
                    kpi_problems = run_tao_bao_cao_kpi(target_month=t4_month, target_year=t4_year, vala_user=ccs_user, vala_pass=ccs_pass, log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
                    if kpi_problems:
                        # Có ngày thiếu / đọc không chắc chắn -> báo để kiểm tra tay (đã ghi chú ⚠ trong Excel)
                        self.set_task_badge(task_id, "empty", f"CẦN KIỂM TRA {kpi_problems}")
                        has_failure = True
                    else:
                        self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # 5. Hậu kiểm ICD
                elif task_id == "task_hau_kiem":
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Hậu kiểm ICD HTKH Phòng 1 Tháng {t5_month:02d}/{t5_year}...")
                    from task_hau_kiem_icd import run_hau_kiem_icd
                    hk_problems = run_hau_kiem_icd(target_month=t5_month, target_year=t5_year, ccs_user=ccs_user, ccs_pass=ccs_pass, log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
                    if hk_problems:
                        # Có dòng AI chấm Sai / chưa đủ căn cứ / thiếu link ICD -> đã tô màu trong Excel để người rà soát xác nhận
                        self.set_task_badge(task_id, "empty", f"CẦN KIỂM TRA {hk_problems}")
                        has_failure = True
                    else:
                        self.set_task_badge(task_id, "success", "THÀNH CÔNG")

                # 6. Chuyển việc 59
                elif task_id == "task_chuyen_viec_59":
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Tự động điều phối Work 59...")
                    cfg_59 = load_work59_config()
                    from task_chuyen_viec_59 import run_chuyen_viec_59
                    run_chuyen_viec_59(ccs_user=ccs_user, ccs_pass=ccs_pass, config=cfg_59, log_callback=self.log, stop_event=self.stop_event, pause_event=self.pause_event)
                    self.set_task_badge(task_id, "success", "HOÀN TẤT")

                # 7. Rà soát Log & NKXL (Tự động cào VoIP)
                elif task_id == "task_ra_soat_log":
                    # NV, ca, dung lượng, chiều gọi lấy từ cấu hình chấm đang chọn cho Task 7
                    import cau_hinh_cham as ch
                    t7_prof = ch.load_active("task7")
                    staff_map = ch.staff_ext_map(t7_prof)
                    active_targets = {nv: data for nv, data in ch.staff_targets(t7_prof).items()
                                      if data.get("enabled", False) and nv in staff_map}
                    if not active_targets:
                        raise ValueError(f"Cấu hình chấm '{t7_prof['ten']}' chưa có / chưa tick NV nào để rà soát - "
                                         "bấm '⚙ Cài đặt Log & NV' trên card Task 7.")
                    t7_src = t7_prof["nguon"]

                    def get_live_date():
                        # Chỉ đọc biến do main thread cập nhật, không đụng combobox từ thread nền
                        with self._t7_date_lock:
                            return self.t7_live_date or (t7_year, t7_month, t7_day)

                    date_display = f"Ngày {t7_day:02d}/{t7_month:02d}/{t7_year}" if t7_day else f"Tháng {t7_month:02d}/{t7_year}"
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Rà soát Log VoIP ({date_display}) cho {len(active_targets)} NV...")
                    
                    t7_result = run_ra_soat_log_nkxl(
                        target_year=t7_year,
                        target_month=t7_month,
                        target_day=t7_day,
                        user_targets=active_targets,
                        min_log_size_kb=t7_src["min_kb"],
                        max_log_size_kb=t7_src["max_kb"],
                        shift=t7_src["ca"] if t7_src["ca"] in SHIFT_OPTIONS else SHIFT_OPTIONS[0],
                        direction=t7_src["chieu"],
                        ccs_user=ccs_user,
                        ccs_pass=ccs_pass,
                        gemini_api_key=gemini_key,
                        openai_api_key=openai_key,
                        ai_model_name=ai_model,
                        get_live_date_callback=get_live_date,
                        log_callback=self.log,
                        stop_event=self.stop_event,
                        pause_event=self.pause_event
                    )
                    if self._set_result_badge(task_id, t7_result):
                        has_failure = True

                # 7.1. Chức năng con: Rà soát Log thủ công từ file .wav có sẵn
                elif task_id == "task_ra_soat_manual":
                    self.log(f"\n[TIẾN TRÌNH {index}/{total}] Bắt đầu: Đánh giá {len(self._run_wav_files)} file ghi âm thủ công...")
                    t71_result = run_ra_soat_log_manual(
                        wav_files=self._run_wav_files,
                        file_info=self._run_wav_info,
                        ccs_user=ccs_user,
                        ccs_pass=ccs_pass,
                        gemini_api_key=gemini_key,
                        openai_api_key=openai_key,
                        ai_model_name=ai_model,
                        log_callback=self.log,
                        stop_event=self.stop_event,
                        pause_event=self.pause_event
                    )
                    if self._set_result_badge(task_id, t71_result):
                        has_failure = True

            except InterruptedError:
                self.log(f"[!] {task_id} đã dừng theo yêu cầu.")
                self.set_task_badge(task_id, "stopped", "ĐÃ DỪNG")
                has_failure = True
                break
            except ImportError as e_imp:
                # Thiếu thư viện riêng của task (vd easyocr, selenium) -> chỉ task này lỗi
                missing = getattr(e_imp, 'name', None) or e_imp
                if getattr(sys, "frozen", False):
                    # Bản exe: người dùng không cài thêm được -> lỗi đóng gói, báo người build
                    self.log(f"[-] Thất bại tại {task_id}: bản exe đóng gói thiếu thư viện '{missing}'. "
                             f"Báo người build tool để đóng gói lại (v{APP_VERSION}).")
                else:
                    self.log(f"[-] Thất bại tại {task_id}: thiếu thư viện '{missing}'. "
                             f"Cài bằng: pip install -r requirements.txt")
                self.set_task_badge(task_id, "failed", "THIẾU THƯ VIỆN")
                has_failure = True
            except Exception as e:
                self.log(f"[-] Thất bại tại {task_id}: {e}")
                if type(e).__name__ == "AIFatalError":      # hết key / model AI dùng được (Task 7 / 7.1)
                    ai_keys_dead = True
                    self.set_task_badge(task_id, "failed", "HẾT KEY AI")
                else:
                    self.set_task_badge(task_id, "failed", "THẤT BẠI")
                has_failure = True

            curr_progress = index / total
            self.after(0, lambda p=curr_progress: self.progress_bar.set(p))

        if self.stop_event.is_set():
            self.log("\n================ TIẾN TRÌNH ĐÃ BỊ DỪNG HẲN ================")
        else:
            self.log("\n================ ĐÃ HOÀN TẤT TOÀN BỘ TIẾN TRÌNH ================")

        self._close_run_log_file()

        stopped = self.stop_event.is_set()

        def _reset_ui_state():
            self.is_running = False
            total_sec = int(time.time() - self._run_started_at)
            done_text = "■ Đã dừng" if stopped else "✔ Hoàn tất"
            self.lbl_status.configure(text=f"{done_text}  •  tổng thời gian {total_sec // 60:02d}:{total_sec % 60:02d}",
                                      text_color="#94A3B8")
            self.btn_run.configure(state="normal")
            self.btn_run.set_role("save")
            self.btn_pause.configure(state="disabled", text="⏸ TẠM DỪNG")
            self.btn_pause.set_role("warning")
            self.btn_stop.configure(state="disabled")

        self.after(0, _reset_ui_state)

def _report_startup_crash():
    """Bản exe không có cửa sổ console: lỗi lúc mở tool -> ghi crash.log + hiện thông báo thay vì tắt im lặng"""
    import traceback
    err = traceback.format_exc()
    crash_path = os.path.join(LOG_DIR, "crash.log")
    try:
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(crash_path, "a", encoding="utf-8") as f:
            f.write(f"\n===== {datetime.datetime.now():%d/%m/%Y %H:%M:%S} (v{APP_VERSION}) =====\n{err}")
    except Exception:
        pass
    try:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("PPC Tool - Lỗi", f"Tool gặp lỗi và phải đóng.\nChi tiết đã lưu tại:\n{crash_path}\n\n{err[-800:]}")
        root.destroy()
    except Exception:
        pass


if __name__ == "__main__":
    try:
        app = ModernPPCTool()
        app.mainloop()
    except Exception:
        _report_startup_crash()