import os
import re
import sys
import json
import time
import shutil
import random
import datetime
import tempfile
import threading
import base64
import hashlib
import urllib.parse
import concurrent.futures
import requests
from playwright.sync_api import sync_playwright
from app_config import (read_config, update_config, load_secret, get_output_dir, get_data_dir,
                        get_persistent_data_dir,
                        save_output_file, chrome_hidden, chrome_args)
from ccs_common import open_ccs, host_label
# Cột đánh giá / prompt / điểm / Excel theo "Cấu hình chấm" người dùng tự khai (THIET_KE_BO_CHAM.md bản 2)
import cau_hinh_cham as ch
import cau_hinh_excel
import lich_su_cham

# Quét cả tháng: số cuộc gọi tối đa lấy của 1 NV (chế độ ngẫu nhiên) trong 1 ngày, để mẫu rải đều nhiều ngày
MAX_PER_DAY_PER_ACC = 2

# Chấm AI song song: luồng chính vẫn tải ghi âm / tra CCS cho cuộc tiếp theo trong lúc AI chấm (cấu hình 1-3, mặc định 2)
AI_WORKERS_DEFAULT = 2
AI_WORKERS_MAX = 3

# Định dạng ghi âm Task 7.1 nhận được. OpenAI chỉ đọc wav / mp3; các định dạng khác chỉ gửi Gemini
AUDIO_MIME = {".wav": "audio/wav", ".mp3": "audio/mp3", ".aac": "audio/aac", ".ogg": "audio/ogg", ".flac": "audio/flac"}
OPENAI_AUDIO_FORMATS = {".wav": "wav", ".mp3": "mp3"}

# Lịch sử 'đã chấm' kiểu cũ (trước bản cấu hình chấm) - chỉ còn đọc, lịch sử mới nằm trong lich_su_cham.db
REVIEW_HISTORY_FILE = "task7_reviewed.json"

# Danh sách acc -> máy lẻ MẶC ĐỊNH (chỉ dùng khi config.json chưa có "task7_ext_map").
# Thêm / xóa nhân viên: sửa trong giao diện Task 7 -> "⚙ Cài đặt Log & NV", không cần sửa code.
DEFAULT_EXT_MAP = {
    "AnhBTVd": "3028", "ThanhTTb": "7038", "GiangNTLb": "3018", "ThuyTRT": "3950",
    "TuanTT": "3297", "VuNTe": "7123", "LongLQc": "3991", "DungNGTp": "3293",
    "DiepLTd": "4160", "TaoDV": "3945", "AnhLVb": "7601", "PhuLV": "3953",
    "HungNHH": "4263", "AnhNHv": "3785"
}
EXT_MAP_CONFIG_KEY = "task7_ext_map"

# Luôn cập nhật TẠI CHỖ (clear + update) để nơi khác đã import vẫn thấy danh sách mới
EXT_MAP = {}
REV_EXT_MAP = {}

# ==================== ĐỌC CẤU HÌNH ĐỘNG ====================
def read_live_configs():
    return read_config()

def clean_ext_map(raw) -> dict:
    """Chỉ giữ cặp acc (chữ) -> máy lẻ (số) hợp lệ, bỏ khoảng trắng"""
    result = {}
    if isinstance(raw, dict):
        for acc, ext in raw.items():
            acc_s, ext_s = str(acc).strip(), str(ext).strip()
            if acc_s and ext_s.isdigit():
                result[acc_s] = ext_s
    return result

def global_ext_map() -> dict:
    """
    Danh sách acc -> máy lẻ CHUNG trong config.json (bản sao mới, KHÔNG đụng EXT_MAP đang dùng). Chưa có trong config ->
    DEFAULT_EXT_MAP. Có key nhưng rỗng = người dùng đã xóa hết -> tôn trọng. Task 2.2 / Xếp lịch / giao diện dùng hàm
    này để không ghi đè danh sách NV của cấu hình chấm khi Task 7 / 7.1 đang chạy.
    """
    raw = read_live_configs().get(EXT_MAP_CONFIG_KEY)
    return clean_ext_map(raw) if isinstance(raw, dict) else dict(DEFAULT_EXT_MAP)

def reload_ext_map() -> dict:
    """Nạp lại danh sách chung vào EXT_MAP / REV_EXT_MAP (gọi khi KHÔNG có Task 7 / 7.1 đang chạy)"""
    new_map = global_ext_map()
    EXT_MAP.clear()
    EXT_MAP.update(new_map)
    REV_EXT_MAP.clear()
    REV_EXT_MAP.update({ext: acc for acc, ext in new_map.items()})
    return EXT_MAP

reload_ext_map()

def use_profile_staff(profile: dict) -> dict:
    """
    Task 7 / 7.1 dùng danh sách NV (acc -> máy lẻ) của CẤU HÌNH CHẤM đang chạy thay cho danh sách chung. Chạy xong gọi
    reload_ext_map() để trả lại danh sách chung (task 2.2 / xếp lịch vẫn lấy danh sách đó làm mặc định).
    """
    new_map = clean_ext_map(ch.staff_ext_map(profile))
    EXT_MAP.clear()
    EXT_MAP.update(new_map)
    REV_EXT_MAP.clear()
    REV_EXT_MAP.update({ext: acc for acc, ext in new_map.items()})
    return EXT_MAP

def live_secret(name: str, fallback: str) -> str:
    """Đọc lại API key mới nhất (keyring / config.json) để đổi key giữa chừng không cần chạy lại task"""
    try:
        return load_secret(name) or fallback
    except Exception:
        return fallback

# ==================== CƠ CHẾ NGẮT TIẾN TRÌNH / TẠM DỪNG HOÀN TOÀN ====================
def interruptible_sleep(seconds: float, stop_event=None, pause_event=None) -> float:
    """
    Nghỉ `seconds` giây, bấm Dừng là ngắt ngay (kể cả đang Tạm dừng).
    Thời gian Tạm dừng KHÔNG tính vào thời gian nghỉ (tạm dừng 1 phút giữa lúc chờ 5s thì tiếp tục chờ nốt).
    Trả về số giây đã tạm dừng (để các bộ đếm thời gian bỏ phần này ra).
    """
    paused = 0.0
    end_time = time.time() + seconds
    while True:
        if stop_event and stop_event.is_set():
            raise InterruptedError("Tiến trình đã được yêu cầu dừng hẳn.")
        if pause_event is not None and not pause_event.is_set():
            t0 = time.time()
            while not pause_event.is_set():
                if stop_event and stop_event.is_set():
                    raise InterruptedError("Tiến trình đã được yêu cầu dừng hẳn.")
                time.sleep(0.05)
            dt = time.time() - t0
            paused += dt
            end_time += dt
            continue        # quay lại đầu vòng: kiểm tra Dừng trước khi làm gì tiếp
        remaining = end_time - time.time()
        if remaining <= 0:
            return paused
        time.sleep(min(0.05, remaining))

def check_stop_signal(stop_event, pause_event=None, browser=None, context=None) -> float:
    """Kiểm tra tín hiệu: Không bị treo khi đang Pause mà bấm Stop. Trả về số giây đã tạm dừng."""
    t0 = time.time()
    while pause_event and not pause_event.is_set():
        if stop_event and stop_event.is_set():
            break
        time.sleep(0.05)
    paused = time.time() - t0

    if stop_event and stop_event.is_set():
        # Đóng thẳng trình duyệt (tự đóng mọi context). context.close() riêng có thể chờ trang CCS đang tải dở rất lâu
        target = browser or context
        if target:
            try: target.close()
            except Exception: pass
        raise InterruptedError("Tiến trình đã được yêu cầu dừng hẳn.")
    return paused

def close_playwright(context, browser, pw, log_cb=None):
    """
    Đóng trình duyệt + Playwright, đo thời gian từng bước. Bước nào chậm (>3s) thì ghi log
    để biết lúc bấm Dừng tool bị chậm ở đâu. Có trình duyệt thì không đóng context riêng (browser.close() tự đóng hết,
    context.close() phải chờ các trang đang tải dở -> từng mất ~29s khi bấm Dừng)
    """
    for name, obj, method in (("context", None if browser else context, "close"), ("trình duyệt", browser, "close"),
                              ("Playwright", pw, "stop")):
        if not obj:
            continue
        t0 = time.time()
        try:
            getattr(obj, method)()
        except Exception:
            pass
        dt = time.time() - t0
        if log_cb and dt > 3:
            log_cb(f"  [i] Đóng {name} mất {dt:.0f}s.")

def normalize_phone_number(raw_phone: str) -> str:
    unquoted = urllib.parse.unquote(raw_phone)
    clean_p = unquoted.split("-")[0].strip()
    clean_p = clean_p.replace("+84", "0").replace("%2B84", "0")
    digits = re.sub(r"[^\d]", "", clean_p)

    m = re.search(r"(0[235789]\d{8,9})", digits)
    if m:
        return m.group(1)

    if digits.startswith("84") and len(digits) >= 11:
        digits = "0" + digits[2:]

    if len(digits) == 12 and (digits.startswith("010") or digits.startswith("980")):
        digits = "0" + digits[3:]

    return digits

def parse_filename_info(filename: str):
    base_name = os.path.splitext(filename)[0]
    base_clean = base_name.split("-")[0]
    parts = base_clean.split("_")

    if len(parts) < 3:
        return "Manual_Upload", "Không rõ", None

    time_part = parts[0] + "_" + parts[1]
    dt = None
    try:
        dt = datetime.datetime.strptime(time_part, "%Y%m%d_%H%M%S")
    except Exception:
        pass

    part_a = parts[2]
    part_b = parts[3] if len(parts) >= 4 else ""

    acc = "Manual_Upload"
    ext = ""
    phone = "Không rõ"

    if part_a in REV_EXT_MAP or (len(part_a) <= 4 and part_a.isdigit() and len(part_b) > 4):
        ext = part_a
        raw_phone = part_b
    else:
        raw_phone = part_a
        ext = part_b

    if ext in REV_EXT_MAP:
        acc = REV_EXT_MAP[ext]
    elif ext:
        acc = f"Ext_{ext}"

    if raw_phone:
        phone = normalize_phone_number(raw_phone)

    return acc, phone, dt

# Chiều cuộc gọi theo tên file: máy lẻ đứng trước = NV GỌI RA (vd 20260915_101332_4263_010961582629),
# SĐT đứng trước = KH GỌI VÀO. Tên file không đúng mẫu (file đổi tên) -> không rõ
DIR_OUT, DIR_IN = "Gọi ra", "Gọi vào"
DIRECTION_FILTERS = {"ca_hai": "Cả gọi vào và gọi ra", "goi_vao": "Chỉ cuộc KH gọi vào", "goi_ra": "Chỉ cuộc NV gọi ra"}

def call_direction(filename: str) -> str:
    parts = os.path.splitext(filename)[0].split("-")[0].split("_")
    if len(parts) < 4:
        return ""
    part_a, part_b = parts[2], parts[3]
    if part_a in REV_EXT_MAP or (len(part_a) <= 4 and part_a.isdigit() and len(part_b) > 4):
        return DIR_OUT
    if part_b in REV_EXT_MAP or (len(part_b) <= 4 and part_b.isdigit() and len(part_a) > 4):
        return DIR_IN
    return ""

def filename_ext(filename: str) -> str:
    """Máy lẻ trong tên file ghi âm (phần số ngắn 3-6 chữ số cạnh SĐT); không có -> ''"""
    parts = os.path.splitext(filename)[0].split("-")[0].split("_")
    if len(parts) < 4:
        return ""
    a, b = parts[2], parts[3]
    if a.isdigit() and 3 <= len(a) <= 6 and len(b) > 6:
        return a
    if b.isdigit() and 3 <= len(b) <= 6 and len(a) > 6:
        return b
    return ""

def direction_allowed(direction: str, flt: str) -> bool:
    """flt: 'ca_hai' / 'goi_vao' / 'goi_ra'. Không xác định được chiều -> chỉ lấy khi lọc 'ca_hai'"""
    if flt == "goi_vao":
        return direction == DIR_IN
    if flt == "goi_ra":
        return direction == DIR_OUT
    return True

def call_dedupe_key(filename: str):
    """Khóa nhận 1 cuộc gọi: tổng đài lưu 2 file cho cùng 1 cuộc (bản gốc + bản có hậu tố '-..._OTXT') -> cùng khóa.
    Tên file không đúng mẫu -> None (không gộp)"""
    acc, phone, dt = parse_filename_info(filename)
    if not dt or phone == "Không rõ":
        return None
    return acc, phone, dt.strftime("%Y%m%d%H%M%S")

def dedupe_call_files(paths: list):
    """Gộp file trùng của cùng 1 cuộc gọi, ưu tiên bản gốc (không có '-' trong tên).
    Trả về (danh sách giữ lại theo thứ tự cũ, [(file bỏ, file giữ)])"""
    keep, by_key, dropped = [], {}, []
    for p in paths:
        key = call_dedupe_key(os.path.basename(p))
        if key is None:
            keep.append(p)
            continue
        if key not in by_key:
            by_key[key] = p
            keep.append(p)
            continue
        cur = by_key[key]
        if "-" in os.path.splitext(os.path.basename(cur))[0] and "-" not in os.path.splitext(os.path.basename(p))[0]:
            keep[keep.index(cur)] = p      # file mới là bản gốc -> thay chỗ bản có hậu tố
            by_key[key] = p
            dropped.append((cur, p))
        else:
            dropped.append((p, cur))
    return keep, dropped

def parse_keys_list(raw_keys_str: str) -> list:
    if not raw_keys_str:
        return []
    parts = re.split(r"[,\n\r]+", raw_keys_str)
    return [p.strip() for p in parts if p.strip()]

def get_hours_for_shift(shift_name: str) -> list:
    # Đã fix lỗi 5: Không quét thừa giờ 18 cho ca cả ngày
    if "sáng" in shift_name.lower():
        return [f"{h:02d}" for h in range(7, 12)]
    elif "chiều" in shift_name.lower():
        return [f"{h:02d}" for h in range(13, 17)]
    elif "ngoài giờ" in shift_name.lower():
        return [f"{h:02d}" for h in range(17, 23)]
    return [f"{h:02d}" for h in range(7, 18)]

def is_within_shift_time(dt: datetime.datetime, shift_name: str) -> bool:
    if "sáng" in shift_name.lower():
        if dt.hour < 7 or dt.hour >= 12:
            return False
        if dt.hour == 7 and dt.minute < 30:
            return False
        return True
    elif "chiều" in shift_name.lower():
        return 13 <= dt.hour < 17
    elif "ngoài giờ" in shift_name.lower():
        return dt.hour >= 17
    else:
        if dt.hour < 7 or dt.hour >= 18:
            return False
        if dt.hour == 7 and dt.minute < 30:
            return False
        return True

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-audio-preview"

def _configured_model(key: str, default: str) -> str:
    val = read_live_configs().get(key, "")
    return val.strip() if isinstance(val, str) and val.strip() else default

def get_gemini_model_code(preferred_model: str = "") -> str:
    """Model Gemini chính: chọn trong Cài đặt chung ("gemini_model"), mặc định DEFAULT_GEMINI_MODEL"""
    return _configured_model("gemini_model", DEFAULT_GEMINI_MODEL)

def get_openai_model_code() -> str:
    """Model OpenAI có nhận audio: chọn trong Cài đặt chung ("openai_model"), mặc định DEFAULT_OPENAI_MODEL"""
    return _configured_model("openai_model", DEFAULT_OPENAI_MODEL)

def is_openai_preferred(preferred_model: str) -> bool:
    pref = (preferred_model or "").lower()
    return "openai" in pref or "gpt" in pref

def describe_ai_setup(preferred_model: str) -> str:
    """Dòng log mô tả model thực tế sẽ dùng, theo thứ tự thử"""
    gem = get_gemini_model_code()
    fallbacks, source = resolve_gemini_fallbacks(gem)
    # Bỏ model đã báo 404 (không có trong tài khoản) - lúc chấm tool cũng không gửi tới các model này
    dead = {m for p, m in list(_SESSION_DEAD_MODELS) if p == "gemini"}    # list(): luồng chấm khác có thể đang thêm
    fallbacks = [m for m in fallbacks if m not in dead]
    src_txt = {"manual": "dự phòng", "auto": "dự phòng tự chọn", "default": "dự phòng mặc định"}[source]
    gem_txt = gem + (f" ({src_txt}: {', '.join(fallbacks)})" if fallbacks else "")
    oa_txt = get_openai_model_code()
    order = f"OpenAI {oa_txt} -> Gemini {gem_txt}" if is_openai_preferred(preferred_model) else f"Gemini {gem_txt} -> OpenAI {oa_txt}"
    return f"Mô hình AI (thứ tự thử): {order}"

# Model Gemini không dùng để chấm file ghi âm (tạo ảnh, đọc chữ thành giọng, chỉ chép lời, hội thoại trực tiếp...)
AUDIO_EVAL_EXCLUDE_WORDS = ("tts", "image", "computer-use", "robotics", "embedding", "customtools",
                            "transcribe", "omni", "live", "native-audio")
# Chưa từng "Kiểm tra kết nối" (chưa biết tài khoản có model nào) thì thử các bí danh / bản ổn định phổ biến
DEFAULT_GEMINI_FALLBACKS = ["gemini-flash-latest", "gemini-2.5-flash"]
AUTO_FALLBACK_LIMIT = 3

def auto_pick_gemini_fallbacks(available: list, primary: str, limit: int = AUTO_FALLBACK_LIMIT) -> list:
    """
    Tự chọn model dự phòng từ danh sách model thật của tài khoản, theo thứ tự ưu tiên:
      1. gemini-flash-latest (bí danh luôn trỏ tới bản Flash mới nhất)
      2. gemini-2.5-flash (bản ổn định)
      3. các bản "gemini-X-flash" còn lại, số phiên bản cao trước (không lấy bản lite / preview)
      4. bản Pro (chậm hơn nhưng khác cụm máy chủ với Flash)
    """
    usable = [m for m in available
              if isinstance(m, str) and m.startswith("gemini") and m != primary
              and not any(w in m for w in AUDIO_EVAL_EXCLUDE_WORDS)]
    picks = []

    def _add(model):
        if model in usable and model not in picks:
            picks.append(model)

    _add("gemini-flash-latest")
    _add("gemini-2.5-flash")

    def _version(model):
        m = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash", model)
        return float(m.group(1)) if m else None

    for model in sorted((x for x in usable if _version(x) is not None), key=_version, reverse=True):
        _add(model)
    _add("gemini-pro-latest")
    _add("gemini-2.5-pro")
    return picks[:limit]

def resolve_gemini_fallbacks(primary_model: str):
    """
    Model Gemini dự phòng khi model chính quá tải. Trả về (danh sách, nguồn):
      "manual"  : người dùng tự điền ô "Model Gemini dự phòng"
      "auto"    : ô để trống -> tự chọn từ danh sách model tìm được ở lần "Kiểm tra kết nối" gần nhất
      "default" : chưa từng kiểm tra -> dùng DEFAULT_GEMINI_FALLBACKS
    """
    cfg = read_live_configs()
    manual = []
    raw = cfg.get("gemini_fallback_models", [])
    for m in raw if isinstance(raw, list) else []:
        if isinstance(m, str) and m.strip() and m.strip() != primary_model and m.strip() not in manual:
            manual.append(m.strip())
    if manual:
        return manual, "manual"
    available = cfg.get("available_gemini_models", [])
    if isinstance(available, list) and available:
        return auto_pick_gemini_fallbacks(available, primary_model), "auto"
    return [m for m in DEFAULT_GEMINI_FALLBACKS if m != primary_model], "default"

def get_gemini_fallback_models(primary_model: str) -> list:
    return resolve_gemini_fallbacks(primary_model)[0]

def targets_signature(user_targets: dict) -> tuple:
    """Chữ ký danh sách NV + SĐT chỉ định, dùng để biết khi nào phải cào lại Voip"""
    return tuple(sorted((nv, normalize_phone_number(d.get("phone", "").strip())) for nv, d in user_targets.items()))

# ==================== LỊCH SỬ CUỘC GỌI ĐÃ CHẤM (không bốc lại ở lần chạy sau) ====================
# Từ bản cấu hình chấm: lưu trong lich_su_cham.db (lich_su_cham.py). File JSON cũ chỉ còn ĐỌC để không bốc lại các
# cuộc đã chấm trước khi nâng cấp.
def load_reviewed_legacy() -> dict:
    """{link ghi âm: {"m": "YYYY-MM", "acc", "at"}} - lịch sử 'đã chấm' kiểu cũ (task7_reviewed.json)"""
    try:
        with open(os.path.join(get_persistent_data_dir(), REVIEW_HISTORY_FILE), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}

def reviewed_urls_and_month_count(year: int, month: int) -> tuple:
    """(tập link đã chấm xong ở mọi lần chạy, số cuộc của tháng year/month) - gộp CSDL lịch sử + file JSON cũ"""
    legacy = load_reviewed_legacy()       # chấm trước khi nâng cấp -> không trùng với CSDL mới
    urls = set(legacy)
    n_month = sum(1 for v in legacy.values() if isinstance(v, dict) and v.get("m") == f"{year}-{month:02d}")
    try:
        urls |= lich_su_cham.reviewed_urls()
        n_month += lich_su_cham.count_reviewed_month(year, month)
    except Exception:
        pass
    return urls, n_month

_WAV_LINK_RE = re.compile(r'href="([^"]+\.wav)"', re.IGNORECASE)
_SIZE_TOKEN_RE = re.compile(r"^(\d+(?:\.\d+)?)([KMG]?)$", re.IGNORECASE)
_SIZE_UNIT = {"": 1 / 1024, "K": 1, "M": 1024, "G": 1024 * 1024}

def parse_listing_size_kb(segment_html: str):
    """
    Dung lượng (KB) của 1 file trong trang danh sách thư mục (Apache: "770K", nginx: "788480" byte).
    Lấy token số cuối cùng sau link; token ngày/giờ ("2026-09-14", "11:15") không khớp nên không bị đọc nhầm.
    Không có -> None (khi đó kiểm tra dung lượng từng file như cũ).
    """
    tokens = re.sub(r"<[^>]+>", " ", segment_html).split()
    for tok in reversed(tokens):
        m = _SIZE_TOKEN_RE.match(tok)
        if m:
            size_kb = float(m.group(1)) * _SIZE_UNIT[m.group(2).upper()]
            return size_kb if size_kb > 0 else None
    return None


class VoipScanner:
    """
    Quét danh sách cuộc gọi trên voiprecord theo từng ngày, TIẾP TỤC ĐƯỢC:
      - scan_initial(): quét tới khi mọi NV đủ số ứng viên dự phòng
      - scan_more_for(acc): NV hết ứng viên -> quét thêm vài ngày chưa quét (cho tới khi hết tháng)
    Gộp file trùng, chỉ giữ cuộc gọi trong ca; nếu trang có cột dung lượng thì lọc dung lượng ngay khi quét.
    """
    EXTRA_DAYS_PER_ROUND = 3

    def __init__(self, req, target_year, target_month, target_day, shift, user_targets,
                 min_kb, max_kb, stop_event, pause_event, log_cb, direction: str = "ca_hai"):
        self.req = req                  # APIRequestContext: GĐ1 dùng p.request, GĐ2 đổi sang context.request
        self.year, self.month, self.day = target_year, target_month, target_day
        self.shift = shift
        self.direction = direction      # lọc chiều gọi: 'ca_hai' / 'goi_vao' / 'goi_ra'
        self.dir_filtered = 0
        self.user_targets = user_targets
        self.min_kb, self.max_kb = min_kb, max_kb
        self.stop_event, self.pause_event, self.log_cb = stop_event, pause_event, log_cb

        self.hours = get_hours_for_shift(shift)
        self.target_phones = {}
        for nv, data in user_targets.items():
            raw_ph = data.get("phone", "").strip()
            if raw_ph:
                self.target_phones[nv] = normalize_phone_number(raw_ph)

        # Số ứng viên dự phòng cần gom ở lần quét đầu (nhiều file sẽ bị loại do dung lượng / NKXL)
        self.min_needed = {}
        for nv, data in user_targets.items():
            req_cnt = data.get("count", 1)
            self.min_needed[nv] = req_cnt * 2 if nv in self.target_phones else req_cnt * 5

        self.spread_days = target_day is None   # quét cả tháng -> giới hạn MAX_PER_DAY_PER_ACC cuộc/NV/ngày
        self.records = []                       # toàn bộ ứng viên đã gom (mọi NV)
        self.counts = {nv: 0 for nv in user_targets}
        self.seen_calls = {}                    # (acc, phone, thời điểm gọi) -> bản ghi, để gộp file trùng
        self.dup_count = 0
        self.size_filtered = 0
        self.listing_has_size = None
        self.pending_days = self._list_days()
        self.total_days = len(self.pending_days)
        self.scanned_days = 0

    @property
    def exhausted(self) -> bool:
        return not self.pending_days

    def _list_days(self) -> list:
        if self.day is not None:
            return [self.day]
        month_url = f"https://voiprecord.bkav.com/{self.year:04d}/{self.month:02d}/"
        try:
            html_m = self.req.get(month_url, timeout=10000).text()
            days = sorted({int(x) for x in re.findall(r'href="(\d{2})/"', html_m)})
        except Exception:
            days = []
        days = days or list(range(1, 29))
        random.shuffle(days)
        return days

    def _scan_day(self, d: int) -> dict:
        """Quét 1 ngày -> {acc: [bản ghi mới]} (đã gộp trùng, lọc ca và lọc dung lượng nếu có)"""
        day_candidates = {nv: [] for nv in self.user_targets}
        for hh in self.hours:
            check_stop_signal(self.stop_event, self.pause_event)
            dir_url = f"https://voiprecord.bkav.com/{self.year:04d}/{self.month:02d}/{d:02d}/{hh}/"
            try:
                resp_dir = self.req.get(dir_url, timeout=6000)
                if resp_dir.status != 200:
                    continue
                html_dir = resp_dir.text()
            except Exception:
                continue

            links = list(_WAV_LINK_RE.finditer(html_dir))
            for i, m_link in enumerate(links):
                filename = m_link.group(1).split("/")[-1]
                acc, phone, dt = parse_filename_info(filename)
                if acc not in self.user_targets:
                    continue
                if acc in self.target_phones and phone != self.target_phones[acc]:
                    continue
                direction = call_direction(filename)
                if not direction_allowed(direction, self.direction):
                    self.dir_filtered += 1
                    continue
                if not dt:
                    dt = datetime.datetime(self.year, self.month, d, int(hh), 0)
                if not is_within_shift_time(dt, self.shift):
                    continue

                # Dung lượng hiển thị ngay trên trang (nếu có) -> loại sớm, không tốn lượt kiểm tra từng file
                seg_end = links[i + 1].start() if i + 1 < len(links) else min(len(html_dir), m_link.end() + 400)
                size_kb = parse_listing_size_kb(html_dir[m_link.end():seg_end])
                if size_kb is not None and self.listing_has_size is None:
                    self.listing_has_size = True
                    self.log_cb("[i] Trang voiprecord có hiển thị dung lượng file -> lọc dung lượng ngay khi quét.")

                # Tổng đài lưu 2 file cho cùng 1 cuộc gọi (bản gốc + bản có hậu tố "-..."): chỉ giữ 1, ưu tiên bản gốc
                call_key = (acc, phone, dt.strftime("%Y%m%d%H%M%S"))
                is_plain = "-" not in os.path.splitext(filename)[0]
                if call_key in self.seen_calls:
                    self.dup_count += 1
                    existing = self.seen_calls[call_key]
                    if existing and is_plain and "-" in os.path.splitext(existing["filename"])[0]:
                        existing["filename"] = filename
                        existing["url"] = dir_url + filename
                    continue

                if size_kb is not None and not (self.min_kb <= size_kb <= self.max_kb):
                    self.seen_calls[call_key] = None     # ghi nhận để bản trùng của nó cũng bị bỏ
                    self.size_filtered += 1
                    continue

                rec = {"acc": acc, "phone": phone, "url": dir_url + filename, "call_time": dt,
                       "filename": filename, "size_kb": size_kb, "direction": direction}
                self.seen_calls[call_key] = rec
                day_candidates[acc].append(rec)
        return day_candidates

    def _take_from_day(self, day_candidates: dict, only_acc=None) -> int:
        """Chọn ngẫu nhiên trong ngày (không thiên về giờ sáng sớm), giới hạn số cuộc/NV/ngày"""
        added = 0
        for nv, cands in day_candidates.items():
            if not cands:
                continue
            random.shuffle(cands)
            room = len(cands)
            if self.spread_days and nv not in self.target_phones:
                room = min(room, MAX_PER_DAY_PER_ACC)
            picked = cands[:room]
            self.records.extend(picked)
            self.counts[nv] += len(picked)
            if only_acc is None or nv == only_acc:
                added += len(picked)
        return added

    def _next_day(self) -> int:
        d = self.pending_days.pop(0)
        self.scanned_days += 1
        return d

    def scan_initial(self) -> list:
        self.log_cb(f"[*] Bắt đầu quét nhanh danh sách cuộc gọi Tháng {self.month:02d}/{self.year}...")
        while self.pending_days:
            check_stop_signal(self.stop_event, self.pause_event)
            self._take_from_day(self._scan_day(self._next_day()))
            if all(self.counts[nv] >= self.min_needed[nv] for nv in self.user_targets):
                self.log_cb(f"[+] Đã gom đủ ứng viên, tạm dừng quét ({len(self.records)} cuộc gọi, "
                            f"đã quét {self.scanned_days}/{self.total_days} ngày).")
                break
        self._log_summary()
        return self.records

    def scan_more_for(self, acc: str) -> int:
        """Quét thêm tối đa EXTRA_DAYS_PER_ROUND ngày chưa quét; trả về số ứng viên mới của acc"""
        if not self.pending_days:
            return 0
        added, days_done = 0, []
        while self.pending_days and len(days_done) < self.EXTRA_DAYS_PER_ROUND:
            check_stop_signal(self.stop_event, self.pause_event)
            d = self._next_day()
            days_done.append(f"{d:02d}")
            added += self._take_from_day(self._scan_day(d), only_acc=acc)
            if added:
                break
        self.log_cb(f"  [🔍] Hết ứng viên của {acc} -> quét thêm ngày {', '.join(days_done)}: "
                    f"+{added} cuộc gọi (đã quét {self.scanned_days}/{self.total_days} ngày).")
        return added

    def _log_summary(self):
        if self.dup_count:
            self.log_cb(f"[i] Đã gộp {self.dup_count} file ghi âm trùng (cùng 1 cuộc gọi lưu 2 file).")
        if self.size_filtered:
            self.log_cb(f"[i] Đã loại sớm {self.size_filtered} cuộc gọi ngoài dải {self.min_kb}-{self.max_kb} KB (theo dung lượng hiển thị trên trang).")
        if self.dir_filtered:
            self.log_cb(f"[i] Đã bỏ {self.dir_filtered} file khác chiều gọi đang lọc ({DIRECTION_FILTERS.get(self.direction, '')}).")
        days_used = len({r["call_time"].date() for r in self.records})
        self.log_cb(f"[+] Gom được {len(self.records)} cuộc gọi ứng viên, rải trên {days_used} ngày.")

# Dòng trong bảng "Nhật ký xử lý" do hệ thống tự sinh (đứng tên NV nhưng không phải NKXL NV tự viết).
# Gặp mẫu mới thì bổ sung vào đây.
SYSTEM_NKXL_PATTERNS = [
    r"^\s*Chuyển\s*:",                     # Chuyển: ICD 164796165; Từ TaoDV ==> AnhBTVd
    r"==>",
    r"^\s*Update tình huống",              # Update tình huống HTKH thành [CKS2 - ...]
    r"^\s*Gọi\s*:\s*\+?\d+\s*,\s*lúc",     # Gọi: 0983740415, lúc 24/08/26 08:37 (log cuộc gọi tự động)
    r"^\s*Gán CKS vào ICD",                # Gán CKS vào ICD: Serial ..., MST ...
    r"^\s*Thêm theo QH",                   # Thêm theo QH Mua Customer_Id 576799
]
SYSTEM_NKXL_RE = re.compile("|".join(SYSTEM_NKXL_PATTERNS), re.IGNORECASE)
NKXL_PAGE_LIMIT = 50                  # Mặc định popup chỉ hiện "50 NKXL cuối"

# Đọc cả bảng trong 1 lần gọi (nhanh hơn nhiều so với inner_text từng ô). t.rows chỉ lấy dòng của chính bảng, không lẫn bảng con
_TABLE_GRID_JS = "t => Array.from(t.rows).map(r => Array.from(r.cells).map(c => (c.innerText || '').trim()))"
_ALL_ROWS_JS = "() => Array.from(document.querySelectorAll('table tr')).map(r => Array.from(r.cells).map(c => (c.innerText || '').trim()))"

def read_nkxl_rows(page_detail) -> list:
    """Đọc bảng 'Nhật ký xử lý' (STT | Người xử lý | Thời gian xử lý | Nội dung xử lý) -> [(người, thời gian, nội dung)]"""
    try:
        tbl = page_detail.locator("table").filter(has_text="Người xử lý").filter(has_text="Nội dung xử lý").last
        tbl.wait_for(state="attached", timeout=5000)
        grid = tbl.evaluate(_TABLE_GRID_JS)
    except Exception:
        grid = []

    idx_name, idx_time, idx_content = 1, 2, 3
    header_i = -1
    for i, cells in enumerate(grid):
        norm = [re.sub(r"\s+", " ", c).lower() for c in cells]
        if any("người xử lý" in c for c in norm) and any("nội dung" in c for c in norm):
            for j, c in enumerate(norm):
                if "người xử lý" in c:
                    idx_name = j
                elif "thời gian" in c:
                    idx_time = j
                elif "nội dung" in c:
                    idx_content = j
            header_i = i
            break

    rows = []
    need = max(idx_name, idx_time, idx_content)
    for cells in grid[header_i + 1:]:
        if len(cells) > need:
            rows.append((cells[idx_name], cells[idx_time], cells[idx_content]))

    if not rows:
        # Không nhận diện được bảng (giao diện khác) -> cách cũ: mọi dòng có >= 4 ô, cột 1/2/3
        try:
            page_detail.wait_for_selector("table", timeout=4000)
            rows = [(c[1], c[2], c[3]) for c in page_detail.evaluate(_ALL_ROWS_JS) if len(c) >= 4]
        except Exception:
            rows = []
    return rows

def show_all_nkxl(page_detail) -> bool:
    """Chọn radio 'Tất cả NKXL' để xem cả NKXL cũ hơn 50 dòng cuối"""
    radio = page_detail.get_by_role("radio", name="Tất cả NKXL")
    if radio.count() == 0:
        return False
    radio.first.check()
    try:
        page_detail.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    return True

def pick_best_nkxl(rows, acc: str, is_real_acc: bool, call_time):
    """
    Chọn NKXL CUỐI CÙNG (mới nhất) do chính acc nhập cho cuộc gọi này.
    NV thường tạo ICD lúc đang gọi (dòng "Tạo ICD: ..." còn trống) rồi mới cập nhật nội dung đầy đủ,
    nên dòng mới nhất trong khoảng thời gian của cuộc gọi mới là NKXL thật.
    Trả về ((thời điểm ghi, nội dung, thời gian dạng chữ) | None, số dòng hệ thống đã bỏ)
    """
    best, best_key, skipped = None, None, 0
    for row_idx, (u_name, u_time, u_content) in enumerate(rows):
        if not u_content:
            continue
        # Chỉ xét cột NGƯỜI XỬ LÝ: nội dung có tên acc (vd "Từ TaoDV ==> AnhBTVd") không có nghĩa NV đó viết
        if is_real_acc:
            if acc.lower() not in u_name.lower():
                continue
        elif len(u_content) <= 10:
            continue
        if SYSTEM_NKXL_RE.search(u_content):
            skipped += 1
            continue
        entry_dt = nkxl_entry_time_in_window(u_time, call_time)
        if entry_dt is None:
            continue
        # Mới nhất thắng; cùng thời điểm thì dòng nằm trên (bảng xếp mới nhất lên đầu) thắng
        key = (entry_dt, -row_idx)
        if best_key is None or key > best_key:
            best_key = key
            best = (entry_dt, u_content, u_time)
    return best, skipped

NKXL_BEFORE_CALL_SEC = 30 * 60       # Cho phép NKXL ghi trước giờ bắt đầu cuộc gọi tối đa 30 phút (lệch đồng hồ, mở ICD trước)
NKXL_AFTER_CALL_SEC = 36 * 3600      # và muộn nhất 36 giờ sau cuộc gọi

def clean_nkxl_text(text: str) -> str:
    """Bỏ dấu ':' / '-' / '•' thừa ở đầu nội dung NKXL (vd ': KH báo lỗi...' -> 'KH báo lỗi...')"""
    return re.sub(r"^[\s:：\-–—•*]+", "", text or "").strip()

def parse_ccs_time(text: str):
    """'24/08/2026 08:24' -> (datetime, có_giờ). Không đọc được -> (None, False)"""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\D+(\d{1,2}):(\d{2}))?", text or "")
    if not m:
        return None, False
    d, mo, y, hh, mm = m.groups()
    try:
        if hh is not None:
            return datetime.datetime(int(y), int(mo), int(d), int(hh), int(mm)), True
        return datetime.datetime(int(y), int(mo), int(d)), False
    except ValueError:
        return None, False

def nkxl_entry_time_in_window(u_time: str, call_time):
    """
    Thời điểm ghi NKXL nếu nằm trong khoảng của cuộc gọi (30 phút trước -> 36 giờ sau), ngoài khoảng -> None.
    Không biết giờ gọi -> chấp nhận mọi dòng (dòng không đọc được giờ coi là cũ nhất).
    """
    entry_dt, has_clock = parse_ccs_time(u_time)
    if not call_time:
        return entry_dt or datetime.datetime.min
    if entry_dt is None:
        return None
    if not has_clock:
        # Chỉ có ngày: chấp nhận ngày gọi hoặc ngày hôm sau
        return entry_dt if (entry_dt.date() - call_time.date()).days in (0, 1) else None
    delta = (entry_dt - call_time).total_seconds()
    if delta < -NKXL_BEFORE_CALL_SEC or delta > NKXL_AFTER_CALL_SEC:
        return None
    return entry_dt

NKXL_LOOKUP_ERROR = "⚠ Lỗi tra cứu CCS - chưa lấy được NKXL, cần tự kiểm tra trên CCS"
NKXL_LOOKUP_ERROR_NOTE = "Lỗi tra cứu CCS nên không lấy được NKXL - KHÔNG coi là lỗi của NV (không chấm các cột về NKXL)"


def get_nkxl_from_ccs(page, phone: str, acc: str, call_time: datetime.datetime | None,
                      log_cb=print, stop_event=None, pause_event=None, with_status: bool = False):
    """
    Trả về (nội dung NKXL, link hồ sơ CCS); with_status=True -> (NKXL, link, lỗi_tra_cứu).
    Không có NKXL thì chuỗi rỗng. Tra bị LỖI (CCS tải chậm / trang khác thường) -> tải lại trang CCS và thử lại 1 lần (chờ
    lâu hơn); vẫn lỗi -> lỗi_tra_cứu = True để nơi gọi báo AI KHÔNG coi thiếu NKXL là lỗi của NV.
    """
    if not phone or phone == "Không rõ" or len(phone) < 7:
        return ("", "", False) if with_status else ("", "")

    check_stop_signal(stop_event, pause_event)
    log_cb(f"[*] Tra cứu CCS cho SĐT: {phone} (Acc: {acc})...")
    last_err = None
    for attempt in (1, 2):
        try:
            nkxl, link = _ccs_lookup_once(page, phone, acc, call_time, log_cb, stop_event, pause_event,
                                          find_timeout=5000 if attempt == 1 else 15000)
            return (nkxl, link, False) if with_status else (nkxl, link)
        except InterruptedError:
            raise
        except Exception as e:
            last_err = e
            if attempt == 1:
                short = (str(e).strip().splitlines() or [""])[0][:120]
                log_cb(f"  [!] Tra CCS lỗi ({short}) -> tải lại trang CCS và thử lại 1 lần...")
                try:
                    page.reload(wait_until="domcontentloaded", timeout=30000)
                    page.get_by_role("link", name="Tìm kiếm", exact=True).wait_for(timeout=15000)
                except InterruptedError:
                    raise
                except Exception:
                    pass
    log_cb(f"  [-] Lỗi tra cứu SĐT {phone} trên CCS (đã thử lại): {last_err}")
    return ("", "", True) if with_status else ("", "")


def _ccs_lookup_once(page, phone: str, acc: str, call_time, log_cb, stop_event, pause_event, find_timeout: int = 5000):
    """1 lượt tra NKXL trên CCS. Lỗi thao tác trang -> raise (get_nkxl_from_ccs thử lại)"""
    try:
        page.get_by_role("link", name="Tìm kiếm", exact=True).click()
        interruptible_sleep(0.6, stop_event, pause_event)

        frame = page.frame_locator('iframe[name="pnlcontent"]')
        btn_find_kh = frame.get_by_role("link", name="Tìm HSKH theo thông tin KH")
        btn_find_kh.wait_for(timeout=find_timeout)
        btn_find_kh.click()
        interruptible_sleep(0.4, stop_event, pause_event)

        frame.get_by_role("radio", name="SĐT").check()
        input_search = frame.get_by_role("textbox", name="Nhập thông tin cần tìm")
        input_search.fill(phone)

        frame.get_by_role("button", name="Tìm kiếm", exact=True).click()
        interruptible_sleep(1.5, stop_event, pause_event)

        tbl_result = frame.locator("table").filter(has_text="Họ tên").filter(has_text="Chức năng").last
        try:
            # CCS phản hồi chậm thì chờ thêm, không kết luận "không có hồ sơ" quá sớm
            tbl_result.wait_for(state="attached", timeout=6000)
        except Exception:
            log_cb(f"  [!] SĐT {phone} không có hồ sơ khách hàng nào trên CCS.")
            return "", ""

        # Không dùng filter(has=frame.locator("td")): locator từ FrameLocator mang theo selector iframe -> luôn ra 0 dòng
        data_rows = tbl_result.locator("tr:has(td)").all()
        total_profiles = len(data_rows)

        if total_profiles == 0:
            log_cb(f"  [!] Không tìm thấy hồ sơ nào cho SĐT {phone}.")
            return "", ""

        log_cb(f"  [+] Tìm thấy chính xác {total_profiles} hồ sơ khách hàng cho SĐT {phone}. Bắt đầu kiểm tra...")

        # NV chưa rõ (file 7.1 đổi tên, để trống ô NV) -> không lọc theo người xử lý, chọn NKXL theo thời gian
        is_real_acc = bool(acc) and not acc.startswith(("Manual", "Ext_", "Không rõ"))
        best = None             # (thời điểm ghi, nội dung, tên hồ sơ, thời gian ghi dạng chữ, link hồ sơ)
        skipped_system = 0
        profile_links = []      # link các hồ sơ đã mở, để người dùng tự mở kiểm tra khi không khớp NKXL

        for idx in range(total_profiles):
            check_stop_signal(stop_event, pause_event)

            current_rows = tbl_result.locator("tr:has(td)").all()
            if idx >= len(current_rows):
                break

            row = current_rows[idx]
            cols = row.locator("td").all()
            if len(cols) < 8:
                continue

            customer_name = cols[0].inner_text().strip().replace("\n", " ")

            btn_view = row.locator('img[src*="view.png"], img[alt*="Xem chi tiết HSKH"], [data-content*="Xem chi tiết HSKH"]').first
            if btn_view.count() == 0:
                btn_view = cols[7].locator("a").first
            if btn_view.count() == 0:
                continue

            page_detail = None
            try:
                with page.expect_popup(timeout=8000) as popup_info:
                    btn_view.click()
                page_detail = popup_info.value
                page_detail.wait_for_load_state("domcontentloaded")
                interruptible_sleep(1.0, stop_event, pause_event)

                # Link hồ sơ (lấy trước khi bấm "Tất cả NKXL" vì trang có thể đổi URL khi tải lại)
                profile_url = page_detail.url or ""
                if profile_url.startswith("about:"):
                    profile_url = ""
                profile_links.append((customer_name, profile_url))
                log_cb(f"  [i] Hồ sơ {customer_name}: {profile_url or '(không lấy được link)'}")

                # Duyệt HẾT bảng rồi chọn dòng gần thời điểm gọi nhất (bảng xếp mới nhất lên đầu,
                # lấy dòng khớp đầu tiên sẽ ra nhầm các dòng ghi sau đó)
                rows = read_nkxl_rows(page_detail)
                cand, skipped = pick_best_nkxl(rows, acc, is_real_acc, call_time)

                # 50 dòng cuối chưa có NKXL của acc -> mở "Tất cả NKXL" (cuộc gọi cũ có thể đã bị đẩy khỏi 50 dòng cuối)
                if cand is None and len(rows) >= NKXL_PAGE_LIMIT and show_all_nkxl(page_detail):
                    log_cb(f"  [i] Hồ sơ {customer_name}: chưa thấy NKXL trong {NKXL_PAGE_LIMIT} dòng cuối -> xem 'Tất cả NKXL'...")
                    interruptible_sleep(1.0, stop_event, pause_event)
                    rows = read_nkxl_rows(page_detail)
                    cand, skipped = pick_best_nkxl(rows, acc, is_real_acc, call_time)

                skipped_system += skipped
                if cand and (best is None or cand[0] > best[0]):
                    best = (cand[0], cand[1], customer_name, cand[2], profile_url)
            except InterruptedError:
                raise
            except Exception as e_pop:
                log_cb(f"  [!] Kiểm tra popup [{customer_name}]: {e_pop}")
            finally:
                if page_detail:
                    try: page_detail.close()
                    except Exception: pass

            # ICD của cuộc gọi nằm trong 1 hồ sơ: hồ sơ này đã có NKXL của acc trong khoảng thời gian cuộc gọi -> dừng
            if best:
                break

        if skipped_system:
            log_cb(f"  [i] Đã bỏ qua {skipped_system} dòng do hệ thống tự sinh của {acc} (chuyển ICD, update tình huống, log cuộc gọi...).")

        matched_nkxl = ""
        profile_link = ""
        if best:
            matched_nkxl = clean_nkxl_text(best[1])
            profile_link = best[4]
            log_cb(f"  [✔] Khớp NKXL tại hồ sơ: {best[2]} (Thời gian ghi log: {best[3]})")
        elif len(profile_links) == 1:
            # Không khớp NKXL nhưng chỉ có 1 hồ sơ -> vẫn trả link để người dùng mở kiểm tra
            profile_link = profile_links[0][1]

        if matched_nkxl:
            log_cb(f"  [+] ĐÃ LẤY ĐƯỢC ĐÚNG NKXL TRÊN CCS ({len(matched_nkxl)} ký tự):")
            log_cb("  ┌" + "─" * 68)
            for line in matched_nkxl.strip().splitlines():
                log_cb(f"  │ {line}")
            log_cb("  └" + "─" * 68)
        else:
            log_cb(f"  [!] Đã duyệt {len(profile_links)}/{total_profiles} hồ sơ nhưng KHÔNG CÓ NKXL phù hợp trên CCS.")

        if profile_link:
            log_cb(f"  🔗 Link hồ sơ CCS: {profile_link}")

        return matched_nkxl, profile_link

    except InterruptedError:
        raise

# ==================== KẾT QUẢ AI DẠNG JSON ====================
# Prompt, cấu trúc JSON (Gemini ép đúng cấu trúc; OpenAI theo mô tả trong prompt) và cách tính điểm sinh từ cấu hình
# chấm đang chọn - xem cau_hinh_cham.build_prompt / build_schema / evaluate
def parse_ai_json(text: str) -> dict:
    """Lấy object JSON từ câu trả lời của AI (chịu được ```json ... ``` hoặc chữ thừa trước / sau). Sai -> ValueError"""
    s = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text or "")
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("AI_BAD_FORMAT: câu trả lời không có JSON")
    try:
        data = json.loads(s[i:j + 1])
    except json.JSONDecodeError as e:
        raise ValueError(f"AI_BAD_FORMAT: JSON lỗi ({e})")
    if not isinstance(data, dict):
        raise ValueError("AI_BAD_FORMAT: JSON không phải object")
    return data

AI_CONNECT_TIMEOUT = 10       # giây chờ kết nối tới server AI
AI_READ_TIMEOUT = 120         # giây chờ AI trả kết quả (bình thường ~20-40s)
AI_MIN_READ_TIMEOUT = 30      # thời gian còn lại của cuộc gọi ít hơn mức này thì không gửi thêm request
AI_HEARTBEAT_SEC = 15         # cứ mỗi 15s in 1 dòng "vẫn đang chờ" để người dùng biết tool không bị treo
AI_CALL_BUDGET_SEC = 240      # tổng thời gian tối đa thử AI cho 1 cuộc gọi (mọi lượt, mọi key cộng lại)
AI_BACKOFF_SCHEDULE = [15, 30, 60]   # nghỉ tăng dần giữa các lượt thử lại
AI_MAX_OVERLOAD_PER_MODEL = 2 # 503 là quá tải CHUNG của model: thử tối đa 2 key rồi chuyển model/nhà cung cấp khác
AI_FAIL_STREAK_TO_DEFER = 2   # số cuộc gọi liên tiếp AI lỗi tạm thời -> tạm dồn AI về cuối task
AI_DEFERRED_COOLDOWN_SEC = 60 # nghỉ trước lượt thử lại các cuộc gọi đã hoãn

class AITransientError(RuntimeError):
    """AI lỗi tạm thời (quá tải / không phản hồi / hết hạn mức) -> cuộc gọi được hoãn để thử lại sau"""

class AIFatalError(RuntimeError):
    """Mọi API key đều bị từ chối -> gọi tiếp cuộc nào cũng lỗi, dừng task để người dùng sửa cấu hình"""

# Key / model đã chắc chắn không dùng được, nhớ trong suốt 1 task để không thử lại ở mỗi cuộc gọi
_SESSION_DEAD_KEYS = set()      # {(provider, key)}
_SESSION_DEAD_MODELS = set()    # {(provider, model)}
_SESSION_DAY_EXHAUSTED = set()  # {(provider, mã key, model)}: key đã hết hạn mức NGÀY của model đó
# Model vừa báo quá tải (503): các luồng chấm song song dùng chung -> luồng khác thử model khác TRƯỚC trong 60s
_MODEL_COOLDOWN = {}            # {(provider, model): thời điểm hết tạm tránh}
OVERLOAD_COOLDOWN_SEC = 60

# Nhớ qua các lần chạy (config.json, KHÔNG lưu key - chỉ lưu mã băm ngắn của key):
#  - model trả HTTP 404 (không có trong tài khoản): bỏ qua 7 ngày
#  - key + model hết hạn mức ngày (429 'PerDay'): bỏ qua tới giờ Google đặt lại hạn mức (nửa đêm giờ Mỹ ~ 15h giờ VN)
AI_STATE_CONFIG_KEY = "task7_ai_state"
DEAD_MODEL_KEEP_DAYS = 7
QUOTA_RESET_UTC_HOUR = 8
_AI_STATE_LOCK = threading.Lock()

def _key_id(key: str) -> str:
    return hashlib.sha256(key.strip().encode("utf-8")).hexdigest()[:12]

def _day_exhausted(provider: str, key: str, model: str) -> bool:
    return (provider, _key_id(key), model) in _SESSION_DAY_EXHAUSTED

def _load_ai_state() -> dict:
    st = read_config().get(AI_STATE_CONFIG_KEY)
    return st if isinstance(st, dict) else {}

def _live_ai_state(st: dict) -> tuple:
    """(model 404 còn hạn {provider|model: ngày}, key hết hạn mức còn hạn {provider|mã key|model: hết hạn UTC})"""
    today = datetime.date.today()
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    dead = {}
    for pm, day_s in (st.get("dead_models") or {}).items():
        try:
            if (today - datetime.date.fromisoformat(day_s)).days < DEAD_MODEL_KEEP_DAYS:
                dead[pm] = day_s
        except (TypeError, ValueError):
            pass
    exhausted = {}
    for ent, until in (st.get("day_exhausted") or {}).items():
        try:
            if datetime.datetime.fromisoformat(until) > now_utc:
                exhausted[ent] = until
        except (TypeError, ValueError):
            pass
    return dead, exhausted

def _next_quota_reset_utc() -> datetime.datetime:
    """Lần Google đặt lại hạn mức ngày kế tiếp (nửa đêm giờ Mỹ, lấy tròn 08:00 UTC = 15:00 giờ VN)"""
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    reset = now_utc.replace(hour=QUOTA_RESET_UTC_HOUR, minute=0, second=0, microsecond=0)
    if reset <= now_utc:
        reset += datetime.timedelta(days=1)
    return reset

def quota_reset_text() -> str:
    """'15:00 ngày 10/10' (giờ máy) - lúc các key hết hạn mức hôm nay dùng lại được"""
    return _next_quota_reset_utc().astimezone().strftime("%H:%M ngày %d/%m")

def _remember_ai_state(dead_model=None, exhausted=None):
    """Lưu thêm 1 model 404 (provider, model) hoặc 1 cặp key hết hạn mức ngày (provider, key, model)"""
    with _AI_STATE_LOCK:
        dead, exh = _live_ai_state(_load_ai_state())
        if dead_model:
            dead[f"{dead_model[0]}|{dead_model[1]}"] = datetime.date.today().isoformat()
        if exhausted:
            reset = _next_quota_reset_utc()
            provider, key, model = exhausted
            exh[f"{provider}|{_key_id(key)}|{model}"] = reset.isoformat()
        try:
            update_config({AI_STATE_CONFIG_KEY: {"dead_models": dead, "day_exhausted": exh}})
        except Exception:
            pass

def reset_ai_session(log_cb=None):
    """Gọi đầu mỗi task: người dùng có thể đã sửa key / nạp tiền giữa 2 lần chạy. Nạp lại model 404 / key hết hạn mức ngày"""
    _SESSION_DEAD_KEYS.clear()
    _SESSION_DEAD_MODELS.clear()
    _SESSION_DAY_EXHAUSTED.clear()
    _MODEL_COOLDOWN.clear()
    dead, exh = _live_ai_state(_load_ai_state())
    for pm in dead:
        provider, _, model = pm.partition("|")
        _SESSION_DEAD_MODELS.add((provider, model))
    for ent in exh:
        parts = tuple(ent.split("|"))
        if len(parts) == 3:
            _SESSION_DAY_EXHAUSTED.add(parts)
    if log_cb and dead:
        log_cb(f"[i] Bỏ qua model đã báo không có trong tài khoản (HTTP 404) trong {DEAD_MODEL_KEEP_DAYS} ngày qua: "
               + ", ".join(pm.partition("|")[2] for pm in dead))
    if log_cb and exh:
        until = max(datetime.datetime.fromisoformat(v) for v in exh.values()).astimezone()
        log_cb(f"[i] {len(exh)} cặp key + model đã hết hạn mức trong ngày -> chưa dùng lại cho tới "
               f"{until:%H:%M ngày %d/%m} (giờ Google đặt lại hạn mức).")

# Tài khoản hết tiền / chưa kích hoạt thanh toán: chờ bao lâu cũng không hết -> bỏ key ngay
_NO_CREDIT_RE = re.compile(
    r"insufficient_quota|credit_balance_exhausted|no credits remaining|billing_hard_limit_reached|"
    r"billing_not_active|account_deactivated",
    re.IGNORECASE,
)

def classify_ai_error(msg: str) -> str:
    if _NO_CREDIT_RE.search(msg):
        return "no_credit"      # hết tiền / chưa bật thanh toán -> bỏ key đến hết task
    if "HTTP_429" in msg and "[PER_DAY]" in msg:
        return "daily_quota"    # hết hạn mức NGÀY của model với key này -> chờ bao lâu trong ngày cũng vô ích
    if "HTTP_429" in msg:
        return "rate_limit"     # vượt giới hạn tốc độ -> tạm thời, đổi key có tác dụng
    if any(code in msg for code in ("HTTP_500", "HTTP_502", "HTTP_503", "HTTP_504")):
        return "overload"
    if "HTTP_TIMEOUT" in msg or "HTTP_CONNECTION" in msg:
        return "timeout"
    if "HTTP_404" in msg:
        return "model_missing"  # model không có trong tài khoản -> bỏ MODEL đó, key vẫn dùng được cho model khác
    if "HTTP_400" in msg and not re.search(r"API_KEY_INVALID|API key not valid|invalid_api_key", msg, re.IGNORECASE):
        return "bad_request"    # lỗi do chính file / nội dung gửi lên (file hỏng, quá lớn...) -> key vẫn tốt
    if re.search(r"HTTP_4\d\d", msg):
        return "fatal"          # key sai / hết hiệu lực / không có quyền -> không thử lại key này
    return "other"              # trả rỗng / lỗi đọc kết quả -> thử key khác

def http_error_from(resp) -> RuntimeError:
    """Lỗi HTTP gọn trên 1 dòng: 'HTTP_503: UNAVAILABLE The model is overloaded...' (không in nguyên JSON nhiều dòng)"""
    detail = ""
    per_day = False
    try:
        err = resp.json().get("error", {})
        if isinstance(err, dict):
            code = err.get("status") or err.get("code") or err.get("type") or ""
            detail = f"{code} {err.get('message', '')}".strip()
            # Hết hạn mức THEO NGÀY: Gemini ghi trong details[].violations[].quotaId (vd GenerateRequestsPerDay...)
            blob = (json.dumps(err.get("details") or [], ensure_ascii=False) + " " + str(err.get("message", ""))).lower()
            per_day = "perday" in blob.replace("_", "").replace(" ", "") or "per day" in blob
    except Exception:
        pass
    detail = re.sub(r"\s+", " ", detail or resp.text or "").strip()[:160]
    if resp.status_code == 429 and per_day:
        detail = "[PER_DAY] " + detail
    return RuntimeError(f"HTTP_{resp.status_code}: {detail}")

def post_json_interruptible(url, headers, payload, stop_event=None, log_cb=None, label="AI",
                            pause_event=None, read_timeout=AI_READ_TIMEOUT):
    """
    requests.post chạy trong luồng phụ để bấm Dừng có hiệu lực ngay (không phải đợi hết timeout).
    Lỗi timeout / mất kết nối được đổi thành HTTP_TIMEOUT / HTTP_CONNECTION để coi là lỗi tạm thời.
    """
    box = {}

    def _worker():
        try:
            box["resp"] = requests.post(url, headers=headers, json=payload, timeout=(AI_CONNECT_TIMEOUT, read_timeout))
        except Exception as e_req:
            box["err"] = e_req

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    start = time.time()
    next_beat = AI_HEARTBEAT_SEC
    while t.is_alive():
        t.join(0.2)
        if stop_event and stop_event.is_set():
            # Luồng phụ tự kết thúc khi request xong / hết timeout; kết quả bị bỏ
            raise InterruptedError("Tiến trình đã được yêu cầu dừng hẳn.")
        elapsed = time.time() - start
        if log_cb and t.is_alive() and next_beat <= elapsed < read_timeout:
            if pause_event is not None and not pause_event.is_set():
                # Không cắt ngang được request đang chạy: báo rõ để người dùng không tưởng Tạm dừng không ăn
                log_cb(f"  ⏸ Đã tạm dừng – đang chờ lệnh gọi {label} hiện tại kết thúc ({int(elapsed)}s)...")
            else:
                log_cb(f"    ... vẫn đang chờ {label} phản hồi ({int(elapsed)}s / tối đa {int(read_timeout)}s) ...")
            next_beat += AI_HEARTBEAT_SEC

    if "err" in box:
        err = box["err"]
        if isinstance(err, requests.exceptions.Timeout):
            raise RuntimeError(f"HTTP_TIMEOUT: {label} không phản hồi sau {int(read_timeout)}s")
        if isinstance(err, requests.exceptions.ConnectionError):
            raise RuntimeError(f"HTTP_CONNECTION: mất kết nối tới {label}: {str(err)[:80]}")
        raise err
    return box["resp"]

def call_single_gemini(api_key: str, model_code: str, audio_b64: str, prompt: str,
                       stop_event=None, log_cb=None, pause_event=None,
                       read_timeout=AI_READ_TIMEOUT, mime: str = "audio/wav", schema: dict = None) -> tuple[str, dict]:
    endpoint = f"https://generativelanguage.googleapis.com/v1beta/models/{model_code}:generateContent"
    headers = {"Content-Type": "application/json", "X-goog-api-key": api_key.strip()}
    payload = {
        "contents": [{"parts": [{"inlineData": {"mimeType": mime, "data": audio_b64}}, {"text": prompt}]}]
    }
    use_schema = bool(schema)
    if use_schema:
        # Ép trả đúng cấu trúc JSON sinh từ danh sách cột của cấu hình chấm -> không lỗi đọc sai mẫu
        payload["generationConfig"] = {"responseMimeType": "application/json", "responseSchema": schema}
    resp = post_json_interruptible(endpoint, headers, payload, stop_event, log_cb, label=model_code,
                                   pause_event=pause_event, read_timeout=read_timeout)
    if resp.status_code == 400 and use_schema and re.search(r"schema|generation_?config|response_?mime",
                                                            resp.text or "", re.IGNORECASE):
        # Model (dự phòng) cũ không nhận responseSchema -> gửi lại không ép cấu trúc, prompt vẫn yêu cầu JSON
        if log_cb:
            log_cb(f"  [i] {model_code} không nhận cấu trúc JSON ép buộc -> gửi lại chỉ theo mô tả trong prompt.")
        return call_single_gemini(api_key, model_code, audio_b64, prompt, stop_event, log_cb, pause_event,
                                  read_timeout, mime, schema=None)
    if resp.status_code == 200:
        data = resp.json()
        cands = data.get("candidates") or []
        if not cands or "content" not in cands[0]:
            reason = cands[0].get("finishReason", "UNKNOWN") if cands else data.get("promptFeedback", {}).get("blockReason", "NO_CANDIDATES")
            raise RuntimeError(f"EMPTY_RESPONSE: finishReason={reason}")
        text_res = "".join(
            p.get("text", "") for p in cands[0]["content"].get("parts", []) if not p.get("thought")
        ).strip()
        if not text_res:
            raise RuntimeError(f"EMPTY_RESPONSE: finishReason={cands[0].get('finishReason', 'UNKNOWN')}")
        usage_meta = data.get("usageMetadata", {})
        return text_res, usage_meta
    raise http_error_from(resp)

def call_single_openai(api_key: str, audio_b64: str, prompt: str,
                       stop_event=None, log_cb=None, pause_event=None,
                       read_timeout=AI_READ_TIMEOUT, model_code: str = DEFAULT_OPENAI_MODEL,
                       audio_format: str = "wav") -> tuple[str, dict]:
    headers = {"Authorization": f"Bearer {api_key.strip()}", "Content-Type": "application/json"}
    payload = {
        "model": model_code, "modalities": ["text"],
        "messages": [{"role": "user", "content": [{"type": "text", "text": prompt}, {"type": "input_audio", "input_audio": {"data": audio_b64, "format": audio_format}}]}]
    }
    resp = post_json_interruptible("https://api.openai.com/v1/chat/completions", headers, payload,
                                   stop_event, log_cb, label=model_code,
                                   pause_event=pause_event, read_timeout=read_timeout)
    if resp.status_code == 200:
        data = resp.json()
        text_res = (data["choices"][0]["message"].get("content") or "").strip()
        if not text_res:
            raise RuntimeError(f"EMPTY_RESPONSE: finish_reason={data['choices'][0].get('finish_reason', 'UNKNOWN')}")
        usage = data.get("usage", {})
        usage_meta = {
            "provider": "openai",
            "promptTokenCount": usage.get("prompt_tokens", 0),
            "candidatesTokenCount": usage.get("completion_tokens", 0),
            "totalTokenCount": usage.get("total_tokens", 0),
            # Token audio tính giá khác token chữ
            "audioPromptTokens": (usage.get("prompt_tokens_details") or {}).get("audio_tokens", 0),
        }
        return text_res, usage_meta
    raise http_error_from(resp)

# ==================== ƯỚC TÍNH CHI PHÍ (VNĐ) ====================
# Giá niêm yết THAM KHẢO (USD / 1 triệu token), cập nhật 07/10/2026: (input chữ, input audio, output gồm cả "thinking").
# Dò theo tên model, dòng đầu tiên khớp thắng (Flash-Lite phải đứng trước Flash). Model chưa có trong bảng -> tính
# theo Gemini 3.5 Flash (model mặc định, giá cao) để không báo thấp hơn thực tế. Chi phí thật xem trên trang thanh toán.
# Key miễn phí thì chi phí thực tế là 0đ, con số ước tính cho biết nếu dùng key trả phí sẽ tốn khoảng bao nhiêu.
PROMO_37_UNTIL = datetime.date(2026, 12, 31)    # Gemini 3.7 / 3.8 Flash giảm giá tới hết ngày này
PRICE_RULES = [
    (r"gemini-3\.5-flash-lite", (0.30, 0.30, 2.50), "Gemini 3.5 Flash-Lite"),
    (r"gemini-3\.5-flash", (1.50, 1.50, 9.00), "Gemini 3.5 Flash"),
    (r"gemini-3\.[78]-flash(?!-lite)", "promo37", "Gemini 3.7 / 3.8 Flash"),
    (r"gemini-3\.1-flash-lite", (0.25, 0.50, 1.50), "Gemini 3.1 Flash-Lite"),
    (r"gemini-3(\.\d)?-pro", (2.00, 2.00, 12.00), "Gemini 3.x Pro"),
    (r"gemini-2\.5-flash-lite", (0.10, 0.30, 0.40), "Gemini 2.5 Flash-Lite"),
    (r"gemini-2\.5-flash", (0.30, 1.00, 2.50), "Gemini 2.5 Flash"),
    (r"gemini-2\.5-pro", (1.25, 1.25, 10.00), "Gemini 2.5 Pro"),
    (r"flash-latest", (1.50, 1.50, 9.00), "Gemini Flash bản mới nhất (tạm tính giá 3.5 Flash)"),
    (r"flash-lite", (0.30, 0.30, 2.50), "Flash-Lite (tạm tính giá 3.5 Flash-Lite)"),
    (r"pro", (2.00, 2.00, 12.00), "Pro (tạm tính giá 3.x Pro)"),
    (r"", (1.50, 1.50, 9.00), "Gemini 3.5 Flash (model chưa có trong bảng giá)"),
]
OPENAI_PRICES = {"mini": ((0.15, 10.00, 0.60), "OpenAI audio mini"), "": ((2.50, 40.00, 10.00), "OpenAI audio")}
USD_TO_VND = 26_000         # tỷ giá ước tính; ghi đè được bằng "usd_vnd_rate" trong config.json

def model_prices(provider: str, model: str) -> tuple:
    """((giá chữ vào, giá audio vào, giá ra) USD / 1 triệu token, tên bảng giá)"""
    m = (model or "").lower()
    if provider == "openai":
        return OPENAI_PRICES["mini"] if "mini" in m else OPENAI_PRICES[""]
    for pattern, prices, label in PRICE_RULES:
        if re.search(pattern, m):
            if prices == "promo37":
                promo = datetime.date.today() <= PROMO_37_UNTIL
                return ((0.75, 0.75, 3.75) if promo else (1.50, 1.50, 7.50)), label + (" - giá khuyến mãi" if promo else "")
            return prices, label
    return PRICE_RULES[-1][1], PRICE_RULES[-1][2]

def usd_vnd_rate() -> float:
    try:
        return float(read_live_configs().get("usd_vnd_rate", USD_TO_VND))
    except (TypeError, ValueError):
        return float(USD_TO_VND)

def format_vnd(amount: float) -> str:
    """12345.6 -> '12.346 đ'; số rất nhỏ giữ 1 chữ số thập phân để không hiện 0 đ"""
    if 0 < amount < 10:
        return f"{amount:.1f}".replace(".", ",") + " đ"
    return f"{amount:,.0f}".replace(",", ".") + " đ"

def estimate_cost_usd(provider: str, model: str, text_in: int, audio_in: int, out_tokens: int):
    """Trả về (USD ước tính, tên bảng giá đã dùng)"""
    (p_text, p_audio, p_out), label = model_prices(provider, model)
    usd = (text_in * p_text + audio_in * p_audio + out_tokens * p_out) / 1_000_000
    return usd, label

def _rotate(seq: list, k: int) -> list:
    return seq[k % len(seq):] + seq[:k % len(seq)] if seq else seq

# ==================== NGỮ CẢNH LẦN CHẠY: cấu hình chấm đang dùng + lịch sử ====================
# Task 7 / 7.1 chạy lần lượt (không đồng thời) nên dùng chung 1 ngữ cảnh cho cả lần chạy: cấu hình chấm chụp lúc bắt đầu
# (sửa cấu hình giữa chừng không làm lệch cột trong file đang ghi), id lần chạy trong lịch sử, thông tin cho sheet Tổng hợp
_RUN = {"profile": None, "task": "task7", "run_id": None, "meta": {}}

def start_run_context(task_key: str, period: str, model_desc: str, log_cb) -> dict:
    profile = ch.load_active(task_key)
    errs = ch.validate(profile)
    if errs:
        raise ValueError(f"Cấu hình chấm '{profile['ten']}' chưa hợp lệ - sửa ở nút ⚙ Sửa trên card "
                         f"{ch.TASK_LABEL.get(task_key, 'Task 7')}:\n- " + "\n- ".join(errs))
    cols = ch.task_columns(profile, task_key)
    log_cb(f"[*] Cấu hình chấm: {profile['ten']} (phiên bản {profile['phien_ban']}) - "
           f"{len(cols)} cột đánh giá: {', '.join(c['ten'] for c in cols) or '(không có, chỉ bóc băng + cột hệ thống)'}")
    _RUN.update(profile=profile, task=task_key, run_id=None,
                meta={"started_at": datetime.datetime.now().strftime("%d/%m/%Y %H:%M"), "period": period,
                      "model": model_desc, "cost_vnd": 0.0})
    try:
        removed = lich_su_cham.prune()
        if removed:
            log_cb(f"[i] Lịch sử chấm: đã tự xóa {removed} lần chạy cũ hơn {lich_su_cham.KEEP_MONTHS} tháng.")
        _RUN["run_id"] = lich_su_cham.start_run(task_key, profile, period, model_desc)
    except Exception as e:
        log_cb(f"[!] Không ghi được lịch sử chấm ({e}) - vẫn chấm và xuất Excel bình thường.")
    return profile

def finish_run_context(excel_path: str, totals=None):
    """Kết thúc lần chạy (gọi ở MỌI đường ra: xong / Dừng / lỗi): chốt lịch sử + trả lại danh sách NV chung"""
    if _RUN.get("run_id"):
        try:
            # Lần chạy không ra file (Dừng sớm / không có kết quả) -> không ghi đường dẫn file không tồn tại
            path = excel_path if excel_path and os.path.exists(excel_path) else ""
            lich_su_cham.finish_run(_RUN["run_id"], excel_path=path, cost_vnd=getattr(totals, "cost_vnd", None))
        except Exception:
            pass
    reload_ext_map()        # use_profile_staff() lúc bắt đầu đã thay bằng NV của cấu hình chấm -> trả lại danh sách chung

class HistoryResults(list):
    """Danh sách kết quả của lần chạy: mỗi dòng thêm vào được ghi luôn vào lịch sử chấm (lỗi ghi lịch sử thì bỏ qua)"""
    def append(self, row):
        super().append(row)
        if _RUN.get("run_id"):
            try:
                lich_su_cham.add_call(_RUN["run_id"], row)
            except Exception:
                pass

def _call_time_text(dt) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if isinstance(dt, datetime.datetime) else str(dt or "")

def ai_evaluate_call_and_nkxl(raw_gemini_keys: str, raw_openai_keys: str, preferred_model: str,
                              wav_path: str, nkxl_content: str, log_cb=print, stop_event=None, pause_event=None,
                              key_offset: int = 0, call_info: dict = None, nkxl_note: str = "",
                              profile_override: dict = None):
    """
    Gửi 1 file ghi âm + NKXL cho AI chấm theo cấu hình chấm của lần chạy (_RUN). key_offset: các luồng chấm song song
    bắt đầu từ key khác nhau (đỡ đụng giới hạn tốc độ của cùng 1 key).
    Trả về (kết quả đã chấm theo cột, usage, các dòng khung kết quả để in log)
    """
    check_stop_signal(stop_event, pause_event)
    task_key = _RUN["task"]
    # profile_override: Chấm thử 1 file trong cửa sổ cấu hình (cấu hình đang sửa, chưa cần Lưu)
    profile = profile_override or _RUN["profile"] or ch.load_active(task_key)

    file_size_kb = os.path.getsize(wav_path) / 1024
    ext = os.path.splitext(wav_path)[1].lower()
    mime = AUDIO_MIME.get(ext, "audio/wav")
    oa_format = OPENAI_AUDIO_FORMATS.get(ext) if ext in AUDIO_MIME else "wav"
    log_cb(f"[*] Đang nạp audio ({file_size_kb:.1f} KB) vào hệ thống AI phân tích...")

    with open(wav_path, "rb") as f:
        audio_b64 = base64.b64encode(f.read()).decode("utf-8")

    prompt = ch.build_prompt(profile, task_key, nkxl_content, call_info, nkxl_note)
    schema = ch.build_schema(profile, task_key)
    gemini_keys = parse_keys_list(raw_gemini_keys)
    openai_keys = parse_keys_list(raw_openai_keys)

    if not gemini_keys and not openai_keys:
        raise ValueError("Chưa cấu hình bất kỳ API Key nào trong Cài Đặt Chung!")

    gemini_model_code = get_gemini_model_code()
    openai_model_code = get_openai_model_code()

    # Thứ tự thử: (tên hiển thị, nhà cung cấp, model). Model Gemini dự phòng chỉ được dùng khi model chính lỗi.
    gem_models = [gemini_model_code] + get_gemini_fallback_models(gemini_model_code)
    gem_groups = [(f"Gemini {m}", "gemini", m) for m in gem_models] if gemini_keys else []
    # OpenAI chỉ đọc được wav / mp3
    oa_groups = [(f"OpenAI {openai_model_code}", "openai", openai_model_code)] if openai_keys and oa_format else []
    groups = (oa_groups + gem_groups) if is_openai_preferred(preferred_model) else (gem_groups + oa_groups)
    if not groups:
        raise RuntimeError(f"File {ext} chỉ Gemini đọc được nhưng chưa có Gemini API key (OpenAI chỉ nhận .wav / .mp3).")
    # (số thứ tự key hiển thị, key): luồng thứ k bắt đầu từ key thứ k
    keys_of = {"gemini": _rotate(list(enumerate(gemini_keys, start=1)), key_offset),
               "openai": _rotate(list(enumerate(openai_keys, start=1)), key_offset)}

    started = time.time()
    paused_total = [0.0]        # thời gian người dùng Tạm dừng -> không tính vào quỹ AI_CALL_BUDGET_SEC
    # Nhớ trong cả task (không chỉ cuộc gọi này): key bị từ chối / hết tiền, model không có trong tài khoản
    dead_keys, dead_models = _SESSION_DEAD_KEYS, _SESSION_DEAD_MODELS
    last_errors = []
    fallback_hint_shown = False

    def _elapsed() -> float:
        return time.time() - started - paused_total[0]

    def _remaining() -> float:
        return AI_CALL_BUDGET_SEC - _elapsed()

    def _has_usable_combo() -> bool:
        return any((p, m) not in dead_models
                   and any((p, k) not in dead_keys and not _day_exhausted(p, k, m) for _, k in keys_of[p])
                   for _, p, m in groups)

    def _fatal_reason() -> str:
        """Vì sao không còn key / model nào dùng được - nêu rõ từng nguyên nhân để người dùng biết phải làm gì"""
        why = []
        if _SESSION_DAY_EXHAUSTED:
            why.append(f"key Gemini đã hết hạn mức trong ngày (dùng lại được từ {quota_reset_text()})")
        if any(p == "openai" for p, _ in list(dead_keys)):
            why.append("key OpenAI bị từ chối / hết tiền")
        if any(p == "gemini" for p, _ in list(dead_keys)):
            why.append("có key Gemini bị từ chối")
        if dead_models:
            why.append("model không có trong tài khoản: " + ", ".join(m for _, m in list(dead_models)))
        return ("Không còn key / model AI nào dùng được: " + ("; ".join(why) or "không rõ nguyên nhân")
                + ". Thêm key khác / nạp tiền / chọn model khác trong Cài đặt chung rồi chạy lại.")

    if not _has_usable_combo():
        raise AIFatalError(_fatal_reason())

    def _try_round():
        """1 lượt thử qua các model/nhà cung cấp. Trả về ("ok", (text, usage), kinds) | ("budget"|"fail", None, kinds)"""
        kinds = []
        # Model vừa báo quá tải (ở luồng này hoặc luồng chấm song song khác) -> xếp xuống cuối lượt, thử model khác trước.
        # Mọi model đều đang quá tải thì vẫn thử theo thứ tự cũ
        now_ts = time.time()
        cooling = {(p, m) for _, p, m in groups if _MODEL_COOLDOWN.get((p, m), 0) > now_ts}
        ordered = sorted(groups, key=lambda g: (g[1], g[2]) in cooling)
        if cooling and ordered != groups:
            log_cb("  [i] " + ", ".join(m for _, p, m in groups if (p, m) in cooling)
                   + f" vừa báo quá tải (trong {OVERLOAD_COOLDOWN_SEC}s qua) -> thử model khác trước.")
        for label, provider, model in ordered:
            if (provider, model) in dead_models:
                continue
            overload_hits = 0
            for k_idx, key in keys_of[provider]:
                if (provider, key) in dead_keys or _day_exhausted(provider, key, model):
                    continue
                paused_total[0] += check_stop_signal(stop_event, pause_event)
                if _remaining() < AI_MIN_READ_TIMEOUT:
                    return "budget", None, kinds
                log_cb(f"  -> Gửi AI phân tích: {label} (Key #{k_idx})...")
                read_timeout = min(AI_READ_TIMEOUT, _remaining())
                try:
                    if provider == "gemini":
                        text, usage = call_single_gemini(key, model, audio_b64, prompt, stop_event, log_cb, pause_event,
                                                         read_timeout, mime=mime, schema=schema)
                    else:
                        text, usage = call_single_openai(key, audio_b64, prompt, stop_event, log_cb, pause_event,
                                                         read_timeout, model, audio_format=oa_format)
                    data = parse_ai_json(text)      # sai cấu trúc -> lỗi 'other' -> thử key / model tiếp theo
                    _MODEL_COOLDOWN.pop((provider, model), None)    # model trả lời được -> hết tránh
                    log_cb(f"  [✔] {label} đã phân tích thành công!")
                    # Ghi lại model thực sự trả lời để ước tính chi phí đúng bảng giá
                    usage = dict(usage, provider=provider, model=model)
                    return "ok", (data, usage), kinds
                except InterruptedError:
                    raise
                except Exception as ex:
                    msg = str(ex)
                    kind = classify_ai_error(msg)
                    kinds.append(kind)
                    last_errors.append(f"{label} key #{k_idx}: {msg[:90]}")
                    if kind == "daily_quota":
                        _SESSION_DAY_EXHAUSTED.add((provider, _key_id(key), model))
                        _remember_ai_state(exhausted=(provider, key, model))
                        log_cb(f"  [!] Key #{k_idx} đã hết hạn mức TRONG NGÀY của {label} -> không dùng cặp key + model "
                               f"này nữa cho tới {quota_reset_text()} (Google đặt lại hạn mức). Thử key / model khác...")
                    elif kind == "rate_limit":
                        # Giới hạn tốc độ tính theo từng key -> đổi key có tác dụng
                        log_cb(f"  [!] Key #{k_idx} vượt giới hạn tốc độ (HTTP 429). Thử key tiếp theo...")
                    elif kind == "no_credit":
                        dead_keys.add((provider, key))
                        log_cb(f"  [!] Key #{k_idx}: tài khoản {provider.upper()} hết tiền / chưa bật thanh toán "
                               f"({msg[:70]}) -> bỏ key này đến hết task. Nạp thêm tiền cho tài khoản để dùng lại.")
                    elif kind == "model_missing":
                        dead_models.add((provider, model))
                        _remember_ai_state(dead_model=(provider, model))
                        log_cb(f"  [!] {label} không có trong tài khoản (HTTP 404) -> bỏ model này "
                               f"(các lần chạy trong {DEAD_MODEL_KEEP_DAYS} ngày tới cũng bỏ qua).")
                        break
                    elif kind == "bad_request":
                        # Lỗi nằm ở file gửi lên: thử model khác vô ích -> báo lỗi riêng cuộc gọi này (ghi dòng "AI lỗi")
                        log_cb(f"  [!] {label} từ chối nội dung gửi lên: {msg[:120]}")
                        raise RuntimeError(f"AI từ chối file ghi âm này: {msg[:150]}")
                    elif kind == "fatal":
                        dead_keys.add((provider, key))
                        log_cb(f"  [!] Key #{k_idx} bị từ chối ({msg[:90]}) -> bỏ key này đến hết task.")
                    elif kind == "overload":
                        overload_hits += 1
                        _MODEL_COOLDOWN[(provider, model)] = time.time() + OVERLOAD_COOLDOWN_SEC
                        log_cb(f"  [!] Key #{k_idx}: {label} báo quá tải ({msg[:70]}).")
                        if overload_hits >= AI_MAX_OVERLOAD_PER_MODEL:
                            # Quá tải là của model, không phải của key -> thử tiếp key khác vô ích
                            log_cb(f"  [i] {label} đang quá tải chung -> chuyển model/nhà cung cấp khác.")
                            break
                    elif kind == "timeout":
                        # Không gửi lại ngay model vừa treo (tránh bị tính phí 2 lần cho cùng 1 cuộc gọi)
                        log_cb(f"  [!] Key #{k_idx}: {msg[:110]}. Tạm bỏ qua {label} ở lượt này.")
                        break
                    elif "AI_BAD_FORMAT" in msg:
                        log_cb(f"  [!] {label} trả kết quả sai cấu trúc ({msg[:90]}). Thử lại với key / model tiếp theo...")
                    else:
                        log_cb(f"  [!] Key #{k_idx} lỗi: {msg[:100]}. Thử key tiếp theo...")
        return "fail", None, kinds

    ai_data = None
    last_usage_meta = {}
    total_rounds = len(AI_BACKOFF_SCHEDULE) + 1
    for round_no in range(1, total_rounds + 1):
        paused_total[0] += check_stop_signal(stop_event, pause_event)
        status, result, kinds = _try_round()
        if status == "ok":
            ai_data, last_usage_meta = result
            break
        if status == "budget":
            break
        if not _has_usable_combo():
            raise AIFatalError(_fatal_reason() + f" Lỗi cuối: {last_errors[-1] if last_errors else ''}")
        if round_no == total_rounds:
            break

        wait_sec = AI_BACKOFF_SCHEDULE[round_no - 1]
        if _remaining() - wait_sec < AI_MIN_READ_TIMEOUT:
            break
        if "overload" in kinds and len(gem_models) == 1 and gemini_keys and not fallback_hint_shown:
            log_cb("  [💡] Gợi ý: điền 'Model Gemini dự phòng' trong Cài đặt chung để tự chuyển model khi model chính quá tải.")
            fallback_hint_shown = True
        reason = "tất cả key hết hạn mức (429)" if set(kinds) == {"rate_limit"} else "server AI quá tải / không phản hồi"
        log_cb(f"  [⏳] Lượt {round_no}/{total_rounds} thất bại ({reason}). Nghỉ {wait_sec}s rồi thử lại "
               f"(đã dùng {int(_elapsed())}s / tối đa {AI_CALL_BUDGET_SEC}s cho cuộc gọi này)...")
        remain = wait_sec
        while remain > 0:
            step = min(5, remain)
            paused_total[0] += interruptible_sleep(step, stop_event, pause_event)
            remain -= step
            if remain > 0:
                log_cb(f"    ... Chờ máy chủ AI hồi phục: còn {remain}s ...")

    if not ai_data:
        raise AITransientError(f"AI không phản hồi được sau {int(_elapsed())}s "
                               f"({'; '.join(last_errors[-2:]) or 'không rõ lỗi'})")

    # Số token lấy thẳng từ AI trả về; chi phí chỉ là ƯỚC TÍNH theo bảng giá tham khảo
    p_tokens = last_usage_meta.get("promptTokenCount", 0)
    # Token "thinking" của Gemini cũng được tính như output
    c_tokens = last_usage_meta.get("candidatesTokenCount", 0) + last_usage_meta.get("thoughtsTokenCount", 0)
    t_tokens = last_usage_meta.get("totalTokenCount", p_tokens + c_tokens)
    if last_usage_meta.get("provider") == "openai":
        audio_tokens = last_usage_meta.get("audioPromptTokens", 0)
    else:
        audio_tokens = sum(d.get("tokenCount", 0) for d in last_usage_meta.get("promptTokensDetails", []) or []
                           if d.get("modality") == "AUDIO")
    audio_tokens = min(audio_tokens, p_tokens)

    cost_usd, price_label = estimate_cost_usd(last_usage_meta.get("provider", "gemini"), last_usage_meta.get("model", ""),
                                              p_tokens - audio_tokens, audio_tokens, c_tokens)
    rate = usd_vnd_rate()
    cost_vnd = cost_usd * rate

    log_cb(f"  📊 [Tokens Usage] Input: {p_tokens:,} (audio {audio_tokens:,}) | Output: {c_tokens:,} | Total: {t_tokens:,}")
    log_cb(f"  💰 Chi phí ước tính: ~{format_vnd(cost_vnd)} (≈ ${cost_usd:.4f} | giá tham khảo {price_label}, "
           f"tỷ giá {format_vnd(rate)}/USD)")

    # Chuẩn hóa kết quả theo từng cột + tool tự tính điểm / xếp loại theo cấu hình chấm (không dùng điểm AI tự cộng)
    ev = ch.evaluate(profile, task_key, ai_data)
    # Khung kết quả: trả về để luồng chính in liền 1 khối (chấm song song không bị chen dòng)
    box = ch.log_box(profile, task_key, ev)

    usage_summary = {
        "p_tokens": p_tokens,
        "c_tokens": c_tokens,
        "t_tokens": t_tokens,
        "cost_usd": cost_usd,
        "cost_vnd": cost_vnd,
    }

    return ev, usage_summary, box

def test_evaluate_file(profile: dict, wav_path: str, acc: str = "", phone: str = "", call_time=None,
                       nkxl_text: str = "", log_cb=print, stop_event=None):
    """
    🧪 Chấm thử 1 file trong cửa sổ cấu hình: AI chấm theo cấu hình ĐANG SỬA (chưa cần Lưu). Không tra CCS (NKXL dán tay,
    không bắt buộc), không ghi Excel / lịch sử. Lấy API key + model như khi chạy thật.
    Trả về (kết quả đã chấm theo cột, usage). Lỗi AI -> exception (AITransientError / AIFatalError / RuntimeError).
    """
    cfg = read_live_configs()
    gemini_key = live_secret("gemini_api_key", "")
    openai_key = live_secret("openai_api_key", "")
    if not gemini_key and not openai_key:
        raise RuntimeError("Chưa có Gemini / OpenAI API key - nhập ở ⚙ Cài đặt chung.")
    fname = os.path.basename(wav_path)
    direction = call_direction(fname)
    phone_n = normalize_phone_number(phone) if phone else ""
    call_info = {"acc": acc, "phone": phone_n,
                 "time": call_time.strftime("%d/%m/%Y %H:%M") if isinstance(call_time, datetime.datetime) else "",
                 "direction": direction}
    note = "" if nkxl_text.strip() else "Chấm thử: không dán NKXL - KHÔNG coi việc thiếu NKXL là lỗi của NV"
    log_cb(f"[*] {describe_ai_setup(cfg.get('ai_model', ''))}")
    ev, usage, _box = ai_evaluate_call_and_nkxl(gemini_key, openai_key, cfg.get("ai_model", ""), wav_path, nkxl_text,
                                               log_cb=log_cb, stop_event=stop_event, call_info=call_info,
                                               nkxl_note=note, profile_override=ch.normalize(profile))
    ev = dict(ev, direction=direction)
    return ev, usage

# ==================== XỬ LÝ 1 CUỘC GỌI ĐÃ ĐỦ ĐIỀU KIỆN (dùng chung Task 7 / 7.1) ====================
def _base_row(item: dict) -> dict:
    """Thông tin cuộc gọi chung cho dòng Excel / lịch sử (không phụ thuộc kết quả AI)"""
    return {"acc": item.get("acc", ""), "url": item.get("url", ""), "filename": item.get("filename", ""),
            "phone": item.get("phone", ""), "call_time": _call_time_text(item.get("call_time")),
            "direction": item.get("direction") or call_direction(item.get("filename", "")),
            "nkxl": item.get("nkxl", ""), "ccs_link": item.get("ccs_link", "")}

def evaluate_call_item(item: dict, gemini_api_key, openai_api_key, ai_model_name, log_cb, stop_event, pause_event,
                       key_offset: int = 0):
    """
    item: {"acc", "url", "filename", "wav_path", "nkxl", "ccs_link", "phone", "call_time", "nkxl_note"}
    Trả về (dòng kết quả Excel, usage, các dòng khung kết quả để in log).
    Lỗi AI tạm thời -> AITransientError, hết key dùng được -> AIFatalError.
    """
    ct = item.get("call_time")
    call_info = {"acc": item.get("acc") if not str(item.get("acc", "")).startswith(("Manual", "Ext_", "Không rõ")) else "",
                 "phone": item.get("phone") if item.get("phone") not in ("", None, "Không rõ") else "",
                 "time": ct.strftime("%d/%m/%Y %H:%M") if isinstance(ct, datetime.datetime) else "",
                 "direction": item.get("direction") or call_direction(item.get("filename", ""))}
    ev, usage, box = ai_evaluate_call_and_nkxl(
        gemini_api_key, openai_api_key, ai_model_name, item["wav_path"], item.get("nkxl", ""),
        log_cb=log_cb, stop_event=stop_event, pause_event=pause_event, key_offset=key_offset,
        call_info=call_info, nkxl_note=item.get("nkxl_note", "")
    )
    row = dict(_base_row(item), status="OK", **ev)
    return row, usage, box

def ai_failed_row(item: dict, reason: str) -> dict:
    """Dòng Excel cho cuộc gọi hợp lệ nhưng AI không đánh giá được -> người rà soát tự nghe và chấm"""
    return dict(_base_row(item), status="AI_FAIL", reason=reason, transcript="", cols={}, score=None, grade="",
                errors=[], serious=None, ket_luan="")

def finalize_on_stop(results: list, deferred: list, ai_failed: int, target_excel_file: str, log_cb, unit="log",
                     reason: str = "Đã bấm Dừng trước khi AI đánh giá lại",
                     header: str = "⏹ ĐÃ DỪNG THEO YÊU CẦU - chốt kết quả đã có:") -> str:
    """
    Task dừng giữa chừng (bấm DỪNG, hoặc hết key / model AI dùng được): chốt file Excel với các log ĐÃ đánh giá (vốn đã
    lưu đệm sau mỗi log), thêm dòng 'chưa đánh giá' (lý do = reason) cho các log chưa kịp chấm, rồi in rõ đường dẫn file.
    Trả về đường dẫn file.
    """
    done_urls = {r.get("url") for r in results}
    pending = [it for it in deferred if it.get("url") not in done_urls]
    for it in pending:
        results.append(ai_failed_row(it, reason))
    log_cb("\n" + header)
    if not results:
        log_cb(f"   Chưa có {unit} nào được đánh giá -> không có file kết quả.")
        return ""
    path, ok = target_excel_file, True
    if pending:
        try:
            path, ok = export_to_excel(results, target_filepath=target_excel_file, log_cb=log_cb)
        except Exception as e:
            ok = False
            log_cb(f"   [!] Lưu file lần cuối lỗi: {e}")
    evaluated = len(results) - ai_failed - len(pending)
    log_cb(f"   {evaluated} {unit} đã đánh giá"
           + (f", {ai_failed} {unit} AI lỗi" if ai_failed else "")
           + (f", {len(pending)} {unit} chưa kịp đánh giá (ghi dòng cần chấm tay)" if pending else "") + ".")
    if os.path.exists(path):
        log_cb(f"📁 File kết quả (dừng giữa chừng): {path}")
    elif not ok:
        log_cb(f"   [!] Không lưu được file Excel: {path}")
    return path


def wrap_up_early(pipe, results: list, totals, deferred: list, ai_failed: int, target_excel_file: str, log_cb,
                  unit: str, fatal: Exception = None) -> str:
    """
    Task phải dừng giữa chừng (bấm Dừng / hết key - model AI dùng được): lấy kết quả các cuộc AI đã chấm xong, cuộc chưa
    kịp chấm ghi dòng 'cần chấm tay', lưu Excel và in đường dẫn. (results là HistoryResults -> tự ghi lịch sử chấm)
    Trả về đường dẫn file Excel thực tế (có thể khác target_excel_file nếu file cũ đang mở)
    """
    if pipe:
        finished, unfinished = pipe.harvest_on_stop()
        for _it, (row, usage, _box) in finished:
            results.append(row)
            totals.add(usage)
        deferred.extend(unfinished)
        _RUN["meta"]["cost_vnd"] = getattr(totals, "cost_vnd", 0.0)
        if finished and not unfinished:     # có dòng chưa kịp chấm thì finalize_on_stop tự lưu lại
            try:
                target_excel_file, _ok = export_to_excel(results, target_filepath=target_excel_file, log_cb=log_cb)
            except Exception as e_save:
                log_cb(f"   [!] Lưu file lần cuối lỗi: {e_save}")
    _RUN["meta"]["cost_vnd"] = getattr(totals, "cost_vnd", 0.0)
    if fatal is None:
        return finalize_on_stop(results, deferred, ai_failed, target_excel_file, log_cb, unit=unit)
    return finalize_on_stop(results, deferred, ai_failed, target_excel_file, log_cb, unit=unit,
                            reason=f"AI không chấm được: {str(fatal)[:200]}",
                            header="⚠ KHÔNG CÒN KEY / MODEL AI DÙNG ĐƯỢC - dừng task, chốt kết quả đã có:")

def retry_deferred_items(deferred: list, gemini_api_key, openai_api_key, ai_model_name,
                         log_cb, stop_event, pause_event, on_result=None) -> list:
    """
    Thử lại AI lần cuối cho các cuộc gọi đã hoãn (sau khi nghỉ cho server hồi phục).
    AI vẫn lỗi liên tục thì không thử tiếp các cuộc còn lại (tránh tốn thời gian vô ích).
    on_result(item, dòng kết quả | None, usage | None, lý do lỗi): gọi NGAY sau mỗi cuộc -> bấm Dừng / hết key giữa chừng
    vẫn giữ được các cuộc đã chấm lại thành công. Trả về danh sách các bộ đó.
    """
    outcomes = []

    def _emit(item, row, usage, reason):
        outcomes.append((item, row, usage, reason))
        if on_result:
            on_result(item, row, usage, reason)
    if not deferred:
        return outcomes
    log_cb(f"\n================ THỬ LẠI AI CHO {len(deferred)} CUỘC GỌI ĐÃ HOÃN ================")
    log_cb(f"[⏳] Nghỉ {AI_DEFERRED_COOLDOWN_SEC}s cho server AI hồi phục trước khi thử lại...")
    remain = AI_DEFERRED_COOLDOWN_SEC
    while remain > 0:
        step = min(10, remain)
        interruptible_sleep(step, stop_event, pause_event)
        remain -= step
        if remain > 0:
            log_cb(f"    ... còn {remain}s ...")

    fail_streak = 0
    for i, item in enumerate(deferred, start=1):
        check_stop_signal(stop_event, pause_event)
        if fail_streak >= AI_FAIL_STREAK_TO_DEFER:
            _emit(item, None, None, "AI vẫn quá tải liên tục ở lượt thử lại cuối task")
            continue
        log_cb(f"\n[{i}/{len(deferred)}] Thử lại AI: {item['filename']} (NV {item['acc']})")
        try:
            row, usage, box = evaluate_call_item(
                item, live_secret("gemini_api_key", gemini_api_key), live_secret("openai_api_key", openai_api_key),
                read_live_configs().get("ai_model", ai_model_name), log_cb, stop_event, pause_event
            )
            log_block(log_cb, box)
            _emit(item, row, usage, "")
            fail_streak = 0
        except (InterruptedError, AIFatalError):
            raise
        except AITransientError as e_ai:
            fail_streak += 1
            log_cb(f"  [-] Vẫn lỗi: {e_ai}")
            _emit(item, None, None, str(e_ai))
        except Exception as e_other:
            log_cb(f"  [-] Lỗi: {e_other}")
            _emit(item, None, None, str(e_other))
    return outcomes

# ==================== CHẤM AI SONG SONG ====================
# Mọi dòng log của các luồng AI và khung kết quả đều đi qua khóa này -> khung kết quả 1 cuộc gọi in liền, không bị chen
_LOG_LOCK = threading.RLock()

def log_block(log_cb, lines):
    with _LOG_LOCK:
        for ln in lines:
            log_cb(ln)

class _AnyEvent:
    """Coi như 'đã dừng' khi người dùng bấm Dừng HOẶC task tự hủy các luồng AI (vd hết key dùng được)"""
    def __init__(self, *events):
        self.events = [e for e in events if e is not None]

    def is_set(self) -> bool:
        return any(e.is_set() for e in self.events)

class AIPipeline:
    """
    Gửi AI chấm ở luồng phụ (tối đa `workers` cuộc cùng lúc) để luồng chính vẫn tải ghi âm / tra NKXL trên CCS
    cho cuộc tiếp theo (thao tác Chrome chỉ chạy ở luồng chính). Kết quả lấy về bằng collect() ở luồng chính.
    """
    def __init__(self, workers, log_cb, stop_event, pause_event):
        self.workers = max(1, min(AI_WORKERS_MAX, int(workers or 1)))
        self.log_cb, self.pause_event, self.stop_event = log_cb, pause_event, stop_event
        self.abort = threading.Event()
        self.stop = _AnyEvent(stop_event, self.abort)
        self.pool = concurrent.futures.ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="task7_ai")
        self.pending = {}       # future -> item
        self.seq = 0

    def busy(self) -> int:
        return len(self.pending)

    def submit(self, item, gemini_api_key, openai_api_key, ai_model_name):
        self.seq += 1
        tag = f"{item['acc']} #{self.seq}"

        def _wlog(text, _tag=tag):
            with _LOG_LOCK:
                self.log_cb(f"  ⟨AI {_tag}⟩ {str(text).strip()}")
        fut = self.pool.submit(evaluate_call_item, item, gemini_api_key, openai_api_key, ai_model_name,
                               _wlog, self.stop, self.pause_event, self.seq - 1)
        self.pending[fut] = item
        if self.workers > 1:
            self.log_cb(f"  [→] Đã gửi AI chấm (⟨AI {tag}⟩, {self.busy()}/{self.workers} luồng đang chấm) - "
                        "chuẩn bị cuộc tiếp theo trong lúc chờ...")

    def collect(self, wait_free: bool = False, wait_any: bool = False) -> list:
        """
        Lấy các cuộc AI đã chấm xong: [(item, (dòng, usage, khung) | None, lỗi | None)].
        wait_free: đủ luồng đang chấm thì chờ tới khi xong ít nhất 1 cuộc; wait_any: còn cuộc đang chấm thì chờ xong ít nhất 1.
        """
        while self.pending:
            if self.stop_event is not None and self.stop_event.is_set():
                raise InterruptedError("Tiến trình đã được yêu cầu dừng hẳn.")
            done = [f for f in self.pending if f.done()]
            need_wait = not done and (wait_any or (wait_free and len(self.pending) >= self.workers))
            if not need_wait:
                break
            concurrent.futures.wait(list(self.pending), timeout=0.3, return_when=concurrent.futures.FIRST_COMPLETED)
        out = []
        for f in [f for f in self.pending if f.done()]:
            item = self.pending.pop(f)
            try:
                out.append((item, f.result(), None))
            except BaseException as e:      # noqa: BLE001 - trả lỗi về luồng chính xử lý
                out.append((item, None, e))
        return out

    def harvest_on_stop(self) -> tuple:
        """Bấm Dừng: lấy kết quả các cuộc đã chấm xong, trả về (kết quả xong, các cuộc chưa kịp chấm); hủy phần còn lại"""
        finished, unfinished = [], []
        for f, item in list(self.pending.items()):
            if f.done() and not f.cancelled() and f.exception() is None:
                finished.append((item, f.result()))
            else:
                unfinished.append(item)
        self.shutdown()
        return finished, unfinished

    def shutdown(self):
        self.abort.set()
        self.pending.clear()
        try:
            self.pool.shutdown(wait=False, cancel_futures=True)
        except TypeError:       # Python < 3.9
            self.pool.shutdown(wait=False)

def ai_workers_setting() -> int:
    """Số cuộc AI chấm song song (Cài đặt Log & NV của Task 7), 1-3, mặc định 2"""
    try:
        n = int((read_live_configs().get("task7_config") or {}).get("ai_workers", AI_WORKERS_DEFAULT))
    except (TypeError, ValueError):
        n = AI_WORKERS_DEFAULT
    return max(1, min(AI_WORKERS_MAX, n))

class UsageTotals:
    """Cộng dồn số token và chi phí ước tính AI của cả task"""
    def __init__(self):
        self.count, self.p_tokens, self.c_tokens = 0, 0, 0
        self.cost_usd, self.cost_vnd = 0.0, 0.0

    def add(self, usage: dict):
        self.count += 1
        self.p_tokens += usage.get("p_tokens", 0)
        self.c_tokens += usage.get("c_tokens", 0)
        self.cost_usd += usage.get("cost_usd", 0.0)
        self.cost_vnd += usage.get("cost_vnd", 0.0)

    def log(self, log_cb):
        log_cb("\n" + "=" * 25 + " TỔNG HỢP TÀI NGUYÊN AI TIÊU THỤ " + "=" * 25)
        log_cb(f"  • Tổng số log AI đã đánh giá:    {self.count}")
        log_cb(f"  • Tổng Input Tokens:              {self.p_tokens:,}")
        log_cb(f"  • Tổng Output Tokens:             {self.c_tokens:,}")
        log_cb(f"  • Tổng Tokens (In + Out):         {(self.p_tokens + self.c_tokens):,}")
        log_cb(f"  • Tổng chi phí ước tính:          ~{format_vnd(self.cost_vnd)} (≈ ${self.cost_usd:.4f})")
        if self.count:
            log_cb(f"  • Trung bình mỗi log:             ~{format_vnd(self.cost_vnd / self.count)}")
        log_cb("    (Ước tính theo bảng giá tham khảo; key miễn phí thì chi phí thực là 0 đ. "
               "Chi phí thật xem trên trang thanh toán Google AI Studio / OpenAI.)")
        log_cb("=" * 75 + "\n")

def export_to_excel(results, out_prefix="Ra_soat_Log_NKXL", target_filepath=None, log_cb=print):
    """
    Ghi file Excel kết quả theo cấu hình chấm của lần chạy (3 sheet: Chi tiết cuộc gọi / Tổng hợp / Cần xem lại).
    Trả về (out_path thực tế, ok). out_path có thể đổi sang file mới nếu file cũ đang bị Excel khóa / thư mục bị chặn.
    """
    if target_filepath is None:
        out_path = os.path.join(get_output_dir(), f"{out_prefix}_{datetime.datetime.now():%Y%m%d_%H%M%S}.xlsx")
    else:
        out_path = target_filepath
    ok = False
    try:
        wb = cau_hinh_excel.build_workbook(_RUN["profile"] or ch.load_active(_RUN["task"]), _RUN["task"], list(results), _RUN["meta"])
        # File đang mở trong Excel -> file mới kèm giờ; thư mục bị chặn ghi -> thư mục dự phòng. Các lần lưu sau
        # (lưu đệm sau mỗi log) dùng luôn đường dẫn mới này
        new_path = save_output_file(wb.save, out_path, lambda m: log_cb(f"  {m}"))
        if new_path != out_path:
            log_cb(f"  [!] Từ giờ kết quả lưu vào file: {new_path}")
        out_path, ok = new_path, True
        if _RUN.get("run_id"):
            try:
                lich_su_cham.set_excel_path(_RUN["run_id"], out_path)
            except Exception:
                pass
    except Exception as e_save:
        log_cb(f"  [!] Lưu đệm Excel lỗi: {e_save}")
    return out_path, ok

# ==================== TIẾN TRÌNH TASK 7.1 (IMPORT .WAV THỦ CÔNG) ====================
def run_ra_soat_log_manual(wav_files: list, ccs_user: str = "", ccs_pass: str = "",
                           gemini_api_key: str = "", openai_api_key: str = "",
                           ai_model_name: str = "Gemini 3.5 Flash (Google - Mới nhất)",
                           log_callback=print, stop_event=None, pause_event=None, file_info: dict = None):
    """file_info: {đường dẫn file: {"acc", "phone", "call_time" (datetime | None)}} người dùng điền / sửa trên card 7.1
    (file đã đổi tên không bóc được thông tin từ tên). Ô trống -> lấy theo tên file"""
    log_callback("================ BẮT ĐẦU TASK 7.1: ĐÁNH GIÁ LOG GHI ÂM TỰ CHỌN ================")
    log_callback(f"[*] Số lượng file đã nạp: {len(wav_files)}")
    reset_ai_session(log_callback)
    pipe = None
    prepared = None         # file đã tra NKXL xong nhưng chưa kịp gửi AI (dừng giữa chừng thì vẫn ghi vào Excel)
    file_info = file_info or {}
    log_callback(f"[*] {describe_ai_setup(ai_model_name)}")
    profile = start_run_context("task71", f"{len(wav_files)} file chọn tay", describe_ai_setup(ai_model_name), log_callback)
    use_profile_staff(profile)  # máy lẻ trong tên file -> acc theo danh sách NV của cấu hình chọn cho Task 7.1
    # Tổng đài lưu 2 file cho cùng 1 cuộc gọi (bản gốc + bản '-..._OTXT'): chỉ chấm 1 lần (giao diện đã gộp khi chọn file,
    # đây là chốt chặn thêm)
    wav_files, dropped = dedupe_call_files(list(wav_files))
    for drop, kept in dropped:
        log_callback(f"[i] Bỏ file trùng {os.path.basename(drop)} (cùng cuộc gọi với {os.path.basename(kept)}).")

    def _file_meta(fpath):
        """(acc, SĐT, thời điểm gọi, chiều gọi) của 1 file: ô người dùng điền trên card ưu tiên hơn tên file"""
        fname = os.path.basename(fpath)
        acc, phone, dt = parse_filename_info(fname)
        info = file_info.get(fpath) or {}
        if info.get("acc"):
            acc = info["acc"]
        if info.get("phone"):
            phone = normalize_phone_number(info["phone"])
        if info.get("call_time"):
            dt = info["call_time"]
        return acc, phone, dt, call_direction(fname)

    results = HistoryResults()      # mỗi dòng thêm vào được ghi luôn vào lịch sử chấm
    excel_ok = False
    ai_failed = 0
    totals = UsageTotals()
    need_ccs = bool(ccs_user and ccs_pass)
    p = None
    page = None
    browser = None
    context = None

    desktop = get_output_dir()
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    target_excel_file = os.path.join(desktop, f"Ra_soat_Log_Manual_{timestamp}.xlsx")
    deferred = []           # file AI lỗi tạm thời -> thử lại cuối task (khai báo sớm để bước chốt khi Dừng dùng được)

    try:
        if need_ccs:
            try:
                check_stop_signal(stop_event, pause_event)
                log_callback("[*] Khởi động trình duyệt để hỗ trợ tra cứu CCS nếu phát hiện SĐT...")
                p = sync_playwright().start()
                browser = p.chromium.launch(
                    channel="chrome", headless=chrome_hidden(),
                    args=chrome_args(["--disable-dev-shm-usage", "--no-sandbox", "--disable-gpu"])
                )
                context = browser.new_context(
                    http_credentials={"username": ccs_user, "password": ccs_pass},
                    ignore_https_errors=True
                )
                page = context.new_page()
                ccs_host = open_ccs(page, log_callback)     # ccs3 lỗi -> tự thử ccs2 -> ccs
                page.get_by_role("textbox", name="Tên đăng nhập").fill(ccs_user)
                page.get_by_role("textbox", name="Mật khẩu").fill(ccs_pass)
                page.get_by_role("button", name="Đăng nhập").click()
                # Xác nhận đăng nhập thành công: menu "Tìm kiếm" chỉ xuất hiện sau khi vào được CCS
                page.get_by_role("link", name="Tìm kiếm", exact=True).wait_for(timeout=15000)
                log_callback(f"[+] Đã kết nối sẵn sàng hệ thống CCS ({host_label(ccs_host)}).")
            except InterruptedError:
                raise
            except Exception as e_ccs:
                log_callback(f"[!] Không thể đăng nhập CCS: {e_ccs}. Sẽ thực hiện đánh giá độc lập (không có NKXL).")
                page = None

        deferred = []           # file AI lỗi tạm thời -> thử lại cuối task
        ai_fail_streak = 0
        pipe = AIPipeline(ai_workers_setting(), log_callback, stop_event, pause_event)
        if pipe.workers > 1:
            log_callback(f"[*] AI chấm song song tối đa {pipe.workers} file cùng lúc (sửa ở ⚙ Cài đặt Log & NV).")

        def _save():
            nonlocal target_excel_file, excel_ok
            _RUN["meta"]["cost_vnd"] = totals.cost_vnd       # chi phí ước tính cho sheet Tổng hợp
            target_excel_file, excel_ok = export_to_excel(results, target_filepath=target_excel_file, log_cb=log_callback)

        def _handle(outcomes):
            """Xử lý các file AI đã chấm xong (luồng chính): ghi kết quả + lưu đệm Excel"""
            nonlocal ai_fail_streak, ai_failed
            fatal = None
            for item, res, err in outcomes:
                if err is None:
                    row, usage, box = res
                    log_block(log_callback, [f"\n[✔] KẾT QUẢ AI: {item['filename']} (NV {item['acc']})"] + box)
                    results.append(row)
                    totals.add(usage)
                    ai_fail_streak = 0
                    _save()
                    log_callback(f"[✔] Đã đánh giá xong & lưu đệm file {item['idx']}/{len(wav_files)}: {item['filename']}\n")
                elif isinstance(err, (InterruptedError, AIFatalError)):
                    deferred.append(item)       # để bước chốt ghi dòng "chưa đánh giá" cho file này
                    fatal = fatal or err        # xử lý hết các file khác trong đợt này rồi mới dừng
                elif isinstance(err, AITransientError):
                    ai_fail_streak += 1
                    deferred.append(item)
                    log_callback(f"  [⏸] {item['filename']}: {err}. Hoãn file này, sẽ thử lại cuối task.")
                    if ai_fail_streak == AI_FAIL_STREAK_TO_DEFER:
                        log_callback(f"  [⚠] AI lỗi {ai_fail_streak} file liên tiếp -> tạm dồn AI về cuối task. "
                                     "Nên điền 'Model Gemini dự phòng' trong Cài đặt chung.")
                else:
                    log_callback(f"[-] Lỗi phân tích file {item['filename']}: {err}")
                    results.append(ai_failed_row(item, str(err)))
                    ai_failed += 1
                    _save()
            if fatal is not None:
                raise fatal

        for idx, fpath in enumerate(wav_files, 1):
            check_stop_signal(stop_event, pause_event, browser, context)
            _handle(pipe.collect())

            live_cfg = read_live_configs()
            gemini_api_key = live_secret("gemini_api_key", gemini_api_key)
            openai_api_key = live_secret("openai_api_key", openai_api_key)
            ai_model_name = live_cfg.get("ai_model", ai_model_name)

            fname = os.path.basename(fpath)
            log_callback(f"\n[{idx}/{len(wav_files)}] Đang xử lý file: {fname}")

            acc, phone, dt, direction = _file_meta(fpath)
            if acc == "Manual_Upload":
                acc = "Không rõ"
            log_callback(f"  [+] Thông tin file: NV {acc} | SĐT: {phone}"
                         + (f" | Gọi lúc: {dt:%d/%m/%Y %H:%M}" if isinstance(dt, datetime.datetime) else "")
                         + (f" | {direction}" if direction else ""))

            nkxl_text, ccs_link, nkxl_note = "", "", ""
            if page and phone != "Không rõ":
                nkxl_text, ccs_link, ccs_err = get_nkxl_from_ccs(page, phone, acc, dt, log_cb=log_callback, stop_event=stop_event,
                                                                 pause_event=pause_event, with_status=True)
                if ccs_err:
                    # Tra lỗi (không phải NV không ghi NKXL) -> AI không chấm oan các cột NKXL; Excel ghi rõ để tự kiểm tra
                    nkxl_text, nkxl_note = NKXL_LOOKUP_ERROR, NKXL_LOOKUP_ERROR_NOTE
                    log_callback("  [!] Vẫn gửi AI chấm, báo AI KHÔNG tính lỗi NKXL cho NV (do tra CCS lỗi).")
            elif phone == "Không rõ":
                # File đổi tên (vd log.wav) và không điền SĐT trên card: không tra được -> báo AI đây không phải lỗi NV
                nkxl_note = "Không có SĐT (tên file không có, chưa điền tay) nên không tra được NKXL - KHÔNG coi là lỗi của NV"
            elif not page:
                nkxl_note = "Không đăng nhập được CCS nên không tra được NKXL - KHÔNG coi là lỗi của NV"

            item = {"acc": acc, "url": fname, "filename": fname, "wav_path": fpath, "nkxl": nkxl_text,
                    "ccs_link": ccs_link, "idx": idx, "phone": phone if phone != "Không rõ" else "",
                    "call_time": dt, "nkxl_note": nkxl_note, "direction": direction}
            prepared = item

            # Đủ số file đang chấm -> chờ 1 file xong rồi mới gửi tiếp
            _handle(pipe.collect(wait_free=True))
            prepared = None
            if ai_fail_streak >= AI_FAIL_STREAK_TO_DEFER:
                log_callback("  [⏸] AI đang lỗi liên tục -> hoãn file này, sẽ thử lại cuối task.")
                deferred.append(item)
                continue
            pipe.submit(item, gemini_api_key, openai_api_key, ai_model_name)

        while pipe.busy():      # chờ các file còn đang chấm; file nào xong thì in kết quả + lưu Excel ngay
            _handle(pipe.collect(wait_any=True))
        pipe.shutdown()

        # Thử lại cuối task các file đã hoãn; vẫn lỗi -> ghi dòng "AI lỗi" để rà thủ công
        def _on_retry(item, row, usage, reason):
            """Ghi NGAY từng file thử lại (Dừng / hết key giữa lượt thử lại vẫn giữ các file đã chấm được)"""
            nonlocal ai_failed
            if row:
                results.append(row)
                totals.add(usage)
            else:
                results.append(ai_failed_row(item, reason))
                ai_failed += 1
        retry_deferred_items(deferred, gemini_api_key, openai_api_key, ai_model_name, log_callback, stop_event,
                             pause_event, on_result=_on_retry)
        if deferred:
            _save()

    except (InterruptedError, AIFatalError) as e_early:
        # Bấm Dừng / hết key - model dùng được: vẫn ra file Excel gồm file đã chấm + dòng 'cần chấm tay' cho MỌI file
        # chưa chấm (file đang chuẩn bị, file đang chờ AI, file chưa tới lượt) -> quản lý thấy đủ danh sách
        if prepared:
            deferred.append(prepared)
        covered = ({it["filename"] for it in deferred} | {r.get("url") for r in results}
                   | ({it["filename"] for it in pipe.pending.values()} if pipe else set()))
        for fp in wav_files:
            fname = os.path.basename(fp)
            if fname not in covered:
                acc, ph, dt0, dir0 = _file_meta(fp)
                deferred.append({"acc": "Không rõ" if acc == "Manual_Upload" else acc, "url": fname, "filename": fname,
                                 "wav_path": fp, "nkxl": "", "ccs_link": "", "phone": ph if ph != "Không rõ" else "",
                                 "call_time": dt0, "direction": dir0})
                covered.add(fname)
        target_excel_file = wrap_up_early(pipe, results, totals, deferred, ai_failed, target_excel_file, log_callback, "file",
                      fatal=e_early if isinstance(e_early, AIFatalError) else None) or target_excel_file
        raise
    finally:
        if pipe:
            pipe.shutdown()
        close_playwright(context, browser, p, log_callback)
        finish_run_context(target_excel_file, totals)

    ok_count = len(results) - ai_failed
    if results and not excel_ok:
        log_callback(f"[!] Có {len(results)} kết quả nhưng KHÔNG lưu được file Excel (xem lỗi phía trên): {target_excel_file}")
    elif results:
        log_callback(f"🎉 ĐÃ XUẤT BÁO CÁO: {os.path.basename(target_excel_file)} "
                     f"({ok_count} file đã đánh giá{f', {ai_failed} file AI lỗi cần rà thủ công' if ai_failed else ''})")
        log_callback(f"📁 Đường dẫn file: {target_excel_file}")
        totals.log(log_callback)
    else:
        log_callback("[-] Không có kết quả nào được xuất file.")

    log_callback("================ HOÀN TẤT TASK 7.1 ================\n")
    return ok_count, excel_ok, ai_failed

# ==================== TIẾN TRÌNH TASK 7 TỰ ĐỘNG ====================
def run_ra_soat_log_nkxl(target_year: int, target_month: int, target_day: int | None,
                         user_targets: dict,
                         min_log_size_kb: int = 300,
                         max_log_size_kb: int = 1000,
                         shift: str = "Cả ngày (07h30 - 18h00)",
                         ccs_user: str = "", ccs_pass: str = "",
                         gemini_api_key: str = "", openai_api_key: str = "",
                         ai_model_name: str = "Gemini 3.5 Flash (Google - Mới nhất)",
                         get_live_date_callback=None,
                         log_callback=print, stop_event=None, pause_event=None, direction: str = "ca_hai"):
    log_callback("================ BẮT ĐẦU TASK 7: RÀ SOÁT LOG CUỘC GỌI & NKXL (TỰ ĐỘNG) ================")
    reset_ai_session(log_callback)
    pipe = None             # AIPipeline: chấm AI song song (tạo sau khi vào được CCS)
    prepared = None         # cuộc đã tải ghi âm + tra NKXL xong nhưng chưa kịp gửi AI
    success_by_acc = {}     # số log đã chấm xong của từng NV
    log_callback(f"[*] {describe_ai_setup(ai_model_name)}")
    log_callback(f"[*] Ca làm việc: {shift}")
    log_callback(f"[*] Tiêu chuẩn dung lượng: {min_log_size_kb} KB - {max_log_size_kb} KB")
    log_callback(f"[*] Chiều gọi: {DIRECTION_FILTERS.get(direction, DIRECTION_FILTERS['ca_hai'])}")
    period = (f"Ngày {target_day:02d}/{target_month:02d}/{target_year}" if target_day
              else f"Tháng {target_month:02d}/{target_year}")
    profile = start_run_context("task7", period, describe_ai_setup(ai_model_name), log_callback)
    use_profile_staff(profile)  # NV (acc -> máy lẻ) lấy từ cấu hình chấm đang chọn cho Task 7

    scanner = None          # VoipScanner: danh sách ứng viên, quét thêm ngày được khi cần
    totals = UsageTotals()

    desktop = get_output_dir()
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    target_excel_file = os.path.join(desktop, f"Ra_soat_Log_NKXL_{timestamp}.xlsx")

    # ==================== GIAI ĐOẠN 1: QUÉT VOIP LẦN ĐẦU ====================
    try:
        with sync_playwright() as p:
            # Chỉ cần gửi HTTP request để đọc thư mục -> dùng APIRequestContext, không cần mở trình duyệt
            voip_req = p.request.new_context(
                http_credentials={"username": ccs_user, "password": ccs_pass},
                ignore_https_errors=True
            )
            try:
                if get_live_date_callback:
                    cur_y, cur_m, cur_d = get_live_date_callback()
                    target_year, target_month, target_day = cur_y, cur_m, cur_d

                scanner = VoipScanner(voip_req, target_year, target_month, target_day, shift, user_targets,
                                      min_log_size_kb, max_log_size_kb, stop_event, pause_event, log_callback, direction)
                scanner.scan_initial()
            finally:
                try: voip_req.dispose()
                except Exception: pass
    except InterruptedError:
        finish_run_context("", None)        # dừng trước khi chấm: vẫn đóng lần chạy trong lịch sử
        raise
    except Exception as e_voip:
        scanner = None
        log_callback(f"[!] Lỗi quét voiprecord: {e_voip}. Sẽ thử quét lại sau khi đăng nhập CCS.")

    # ==================== GIAI ĐOẠN 2: CHẠY CCS & AI ====================
    results = HistoryResults()      # mỗi dòng thêm vào được ghi luôn vào lịch sử chấm
    excel_ok = False
    ai_failed = 0
    p_ccs = None
    browser = None
    context = None
    page = None
    temp_dir = None
    deferred = []           # khai báo sớm để bước chốt khi bấm Dừng dùng được

    try:
        check_stop_signal(stop_event, pause_event)
        temp_dir = tempfile.mkdtemp(prefix="bkav_voip_")
        log_callback("\n[*] Khởi động phiên làm việc mới kết nối CCS...")

        p_ccs = sync_playwright().start()
        browser = p_ccs.chromium.launch(
            channel="chrome", headless=chrome_hidden(),
            args=chrome_args(["--disable-dev-shm-usage", "--no-sandbox", "--disable-gpu"])
        )
        context = browser.new_context(
            http_credentials={"username": ccs_user, "password": ccs_pass},
            ignore_https_errors=True
        )
        page = context.new_page()

        ccs_host = open_ccs(page, log_callback)     # ccs3 lỗi -> tự thử ccs2 -> ccs
        page.get_by_role("textbox", name="Tên đăng nhập").fill(ccs_user)
        page.get_by_role("textbox", name="Mật khẩu").fill(ccs_pass)
        page.get_by_role("button", name="Đăng nhập").click()
        try:
            # Menu "Tìm kiếm" chỉ xuất hiện sau khi đăng nhập thành công
            page.get_by_role("link", name="Tìm kiếm", exact=True).wait_for(timeout=15000)
        except Exception:
            raise RuntimeError(f"Đăng nhập CCS ({host_label(ccs_host)}) thất bại (CCS không phản hồi, hoặc tài khoản / mật khẩu CCS chưa đúng).")
        log_callback(f"[+] Đã kết nối và đăng nhập sẵn sàng hệ thống CCS ({host_label(ccs_host)}).")

        if scanner:
            scanner.req = context.request       # GĐ1 đã đóng request context riêng -> dùng tiếp của phiên CCS

        def _save():
            nonlocal target_excel_file, excel_ok
            _RUN["meta"]["cost_vnd"] = totals.cost_vnd       # chi phí ước tính cho sheet Tổng hợp
            target_excel_file, excel_ok = export_to_excel(results, target_filepath=target_excel_file, log_cb=log_callback)

        processed = set()
        tried_urls = set()          # cuộc gọi đã kiểm tra (không kiểm tra lại khi quét thêm ngày)
        deferred = []               # cuộc gọi hợp lệ nhưng AI lỗi tạm thời -> thử lại cuối task
        success_by_acc, pending_by_acc = {}, {}
        inflight_by_acc = {}        # cuộc gọi đã gửi AI, đang chờ chấm (chấm song song)
        no_more_calls = set()       # NV đã hết cuộc gọi phù hợp trong tháng
        ai_fail_streak = 0
        pipe = AIPipeline(ai_workers_setting(), log_callback, stop_event, pause_event)
        if pipe.workers > 1:
            log_callback(f"[*] AI chấm song song tối đa {pipe.workers} cuộc cùng lúc, trong lúc đó tool tra CCS cho cuộc "
                         "tiếp theo (sửa ở ⚙ Cài đặt Log & NV).")

        # Cuộc gọi đã chấm ở các lần chạy trước: không bốc lại (trừ khi điền SĐT chỉ định cho NV)
        reviewed, n_month = reviewed_urls_and_month_count(target_year, target_month)
        if n_month:
            log_callback(f"[i] {n_month} cuộc gọi tháng {target_month:02d}/{target_year} đã chấm ở các lần chạy trước -> không "
                         "bốc lại (muốn chấm lại 1 cuộc: điền SĐT chỉ định cho NV đó).")

        def _handle(outcomes):
            """Xử lý các cuộc AI đã chấm xong (luồng chính): ghi kết quả, lưu đệm Excel, xóa file ghi âm tạm"""
            nonlocal ai_fail_streak, ai_failed
            # Dừng / hết key: xử lý HẾT các cuộc trong đợt này (cuộc đã chấm xong vẫn được ghi - đã tốn tiền) rồi mới dừng
            fatal = None
            for item, res, err in outcomes:
                a = item["acc"]
                inflight_by_acc[a] = max(0, inflight_by_acc.get(a, 0) - 1)
                keep = False
                try:
                    if err is None:
                        row, usage, box = res
                        log_block(log_callback, [f"\n[✔] KẾT QUẢ AI: {item['filename']} (NV {a})"] + box)
                        results.append(row)
                        totals.add(usage)
                        success_by_acc[a] = success_by_acc.get(a, 0) + 1
                        ai_fail_streak = 0
                        _save()     # lưu đệm ngay sau mỗi log hoàn thành (lịch sử chấm đã ghi khi append)
                        log_callback(f"[✔] ĐÃ HOÀN THÀNH VÀ LƯU ĐỆM LOG {success_by_acc[a]}/{item['target']} CỦA {a} "
                                     f"(SĐT: {item['phone']} | {item['size_kb']:.0f} KB)\n")
                    elif isinstance(err, (InterruptedError, AIFatalError)):
                        deferred.append(item)   # để bước chốt ghi dòng "chưa đánh giá" cho cuộc này
                        fatal = fatal or err
                        continue
                    elif isinstance(err, AITransientError):
                        ai_fail_streak += 1
                        deferred.append(item)
                        pending_by_acc[a] = pending_by_acc.get(a, 0) + 1
                        keep = True
                        log_callback(f"  [⏸] {item['filename']}: {err}. Hoãn cuộc gọi này, sẽ thử lại cuối task.")
                        if ai_fail_streak == AI_FAIL_STREAK_TO_DEFER:
                            log_callback(f"  [⚠] AI lỗi {ai_fail_streak} cuộc gọi liên tiếp -> tạm dồn AI về cuối task, "
                                         "vẫn tiếp tục lấy dữ liệu cho các NV khác. Nên điền 'Model Gemini dự phòng' trong Cài đặt chung.")
                    else:
                        log_callback(f"  [-] Lỗi AI phân tích {item['filename']}: {err}. Ghi dòng 'AI lỗi', sẽ lấy cuộc gọi khác của {a}...")
                        results.append(ai_failed_row(item, str(err)))
                        ai_failed += 1
                        _save()
                finally:
                    if not keep and os.path.exists(item["wav_path"]):
                        try: os.remove(item["wav_path"])
                        except Exception: pass
            if fatal is not None:
                raise fatal
        # Ứng viên của GĐ1 quét theo danh sách NV / dải dung lượng ban đầu; đổi thì quét lại
        scanned_sig = (targets_signature(user_targets), min_log_size_kb, max_log_size_kb,
                       tuple(sorted(EXT_MAP.items())), direction) if scanner else None

        while True:
            check_stop_signal(stop_event, pause_event, browser, context)

            if get_live_date_callback:
                cur_y, cur_m, cur_d = get_live_date_callback()
                if (cur_y, cur_m) != (target_year, target_month):
                    log_callback(f"\n[🔄] PHÁT HIỆN BẠN ĐỔI THỜI GIAN -> Chuyển sang Tháng {cur_m:02d}/{cur_y}. Tự động cào lại Voip...")
                    target_year, target_month, target_day = cur_y, cur_m, cur_d
                    processed.clear()
                    success_by_acc.clear()
                    pending_by_acc.clear()
                    no_more_calls.clear()
                    scanned_sig = None

            live_cfg = read_live_configs()
            # Thêm / xóa NV, đổi dung lượng / chiều gọi trong cấu hình chấm giữa chừng -> áp dụng ngay
            # (cột chấm vẫn giữ theo bản chụp lúc bắt đầu để file Excel không lệch cột)
            try:
                live_prof = ch.load_profile(_RUN["profile"]["id"])
            except Exception:
                live_prof = None
            if live_prof:
                use_profile_staff(live_prof)
                active_targets = {nv: d for nv, d in ch.staff_targets(live_prof).items()
                                  if d.get("enabled", False) and nv in EXT_MAP}
                if active_targets:
                    user_targets = active_targets
                min_log_size_kb = live_prof["nguon"]["min_kb"]
                max_log_size_kb = live_prof["nguon"]["max_kb"]
                direction = live_prof["nguon"]["chieu"]
            # NV đã bị xóa khỏi danh sách máy lẻ -> không rà soát nữa
            user_targets = {nv: d for nv, d in user_targets.items() if nv in EXT_MAP}

            gemini_api_key = live_secret("gemini_api_key", gemini_api_key)
            openai_api_key = live_secret("openai_api_key", openai_api_key)
            ai_model_name = live_cfg.get("ai_model", ai_model_name)
            # False (mặc định): cuộc gọi không có NKXL vẫn được AI đánh giá -> bắt được lỗi "không ghi NKXL"
            skip_no_nkxl = bool(live_cfg.get("skip_no_nkxl", False))

            cur_sig = (targets_signature(user_targets), min_log_size_kb, max_log_size_kb,
                       tuple(sorted(EXT_MAP.items())), direction)
            if cur_sig != scanned_sig:
                if scanned_sig is not None:
                    log_callback("\n[🔄] Danh sách NV / máy lẻ / SĐT chỉ định / dải dung lượng / chiều gọi vừa thay đổi -> "
                                 "Tự động cào lại Voip...")
                scanner = VoipScanner(context.request, target_year, target_month, target_day, shift, user_targets,
                                      min_log_size_kb, max_log_size_kb, stop_event, pause_event, log_callback, direction)
                scanner.scan_initial()
                scanned_sig = cur_sig

            def _count(nv):
                return success_by_acc.get(nv, 0) + pending_by_acc.get(nv, 0) + inflight_by_acc.get(nv, 0)

            pending_nv = [nv for nv in user_targets if nv not in processed]
            if not pending_nv:
                # Đã lấy đủ cuộc cho mọi NV -> chờ AI chấm xong hết (cuộc nào xong thì in kết quả + lưu Excel ngay).
                # Cuộc nào AI lỗi hẳn (không phải lỗi tạm thời) làm NV thiếu chỉ tiêu -> quay lại lấy thêm cuộc khác cho NV đó
                while pipe.busy():
                    _handle(pipe.collect(wait_any=True))
                short = [nv for nv in user_targets
                         if nv not in no_more_calls and _count(nv) < user_targets[nv].get("count", 1)]
                if short:
                    processed.difference_update(short)
                    continue
                break

            acc = pending_nv[0]
            cfg_data = user_targets[acc]
            target_count = cfg_data.get("count", 1)
            target_phone = normalize_phone_number(cfg_data.get("phone", "").strip())
            success_by_acc.setdefault(acc, 0)
            pending_by_acc.setdefault(acc, 0)

            ph_info = f"SĐT chỉ định: {target_phone}" if target_phone else "Ngẫu nhiên"
            log_callback(f"\n================ BẮT ĐẦU RÀ SOÁT NV: {acc} (Chỉ tiêu: {target_count} log | {ph_info}) ================")

            date_changed = False
            # Cuộc gọi đang hoãn AI / đang chờ AI chấm được tính tạm vào chỉ tiêu (xong mà lỗi hẳn thì lấy bù sau)
            while _count(acc) < target_count:
                check_stop_signal(stop_event, pause_event, browser, context)
                _handle(pipe.collect())
                if _count(acc) >= target_count:
                    break

                if get_live_date_callback:
                    cur_y, cur_m, cur_d = get_live_date_callback()
                    if (cur_y, cur_m) != (target_year, target_month):
                        date_changed = True
                        break

                candidates = [r for r in scanner.records
                              if r["acc"] == acc and r["url"] not in tried_urls
                              and (not target_phone or r["phone"] == target_phone)
                              and (target_phone or r["url"] not in reviewed)]
                if not candidates:
                    # Hết ứng viên -> quét thêm ngày chưa quét (tới khi hết tháng) thay vì bỏ cuộc
                    if scanner.exhausted:
                        no_more_calls.add(acc)
                        break
                    scanner.scan_more_for(acc)
                    continue

                call = candidates[-1] if target_phone else random.choice(candidates)
                tried_urls.add(call["url"])
                phone, url, filename, call_time = call["phone"], call["url"], call["filename"], call["call_time"]

                log_callback(f"[*] Kiểm tra log: {filename} (SĐT: {phone})")

                # Trang danh sách đã cho biết dung lượng thì khỏi hỏi lại server
                if call.get("size_kb") is None:
                    try:
                        head_resp = context.request.head(url)
                        if head_resp.status == 200:
                            content_len = int(head_resp.headers.get("content-length", 0))
                            if content_len > 0:
                                head_size_kb = content_len / 1024
                                if head_size_kb < min_log_size_kb:
                                    log_callback(f"  [!] Bỏ qua sớm: {head_size_kb:.0f} KB < {min_log_size_kb} KB.")
                                    continue
                                if head_size_kb > max_log_size_kb:
                                    log_callback(f"  [!] Bỏ qua sớm: {head_size_kb:.0f} KB > {max_log_size_kb} KB.")
                                    continue
                    except Exception:
                        pass

                # Tải và kiểm tra dung lượng TRƯỚC (nhanh), tra CCS SAU (thao tác giao diện 5-15s)
                wav_local_path = os.path.join(temp_dir, filename)
                keep_wav = False            # cuộc gọi bị hoãn AI -> giữ file để thử lại cuối task
                try:
                    try:
                        resp_wav = context.request.get(url)
                        if resp_wav.status != 200:
                            log_callback(f"  [-] Lỗi tải audio: HTTP {resp_wav.status}")
                            continue
                        wav_bytes = resp_wav.body()
                    except InterruptedError:
                        raise
                    except Exception as e_dl:
                        log_callback(f"  [-] Lỗi tải audio: {e_dl}")
                        continue

                    file_size_kb = len(wav_bytes) / 1024
                    if file_size_kb < min_log_size_kb:
                        log_callback(f"  [!] Bỏ qua: {file_size_kb:.0f} KB < {min_log_size_kb} KB.")
                        continue
                    if file_size_kb > max_log_size_kb:
                        log_callback(f"  [!] Bỏ qua: {file_size_kb:.0f} KB > {max_log_size_kb} KB.")
                        continue

                    with open(wav_local_path, "wb") as f:
                        f.write(wav_bytes)
                    log_callback(f"  [✔] Log đạt chuẩn ({file_size_kb:.0f} KB, dải {min_log_size_kb}-{max_log_size_kb} KB)")

                    nkxl_text, ccs_link, ccs_err = get_nkxl_from_ccs(page, phone, acc, call_time, log_cb=log_callback,
                                                                     stop_event=stop_event, pause_event=pause_event,
                                                                     with_status=True)
                    nkxl_note = ""
                    if ccs_err:
                        # Tra lỗi (không phải NV không ghi NKXL): vẫn chấm, báo AI không tính lỗi NKXL; Excel ghi rõ để tự kiểm tra
                        nkxl_text, nkxl_note = NKXL_LOOKUP_ERROR, NKXL_LOOKUP_ERROR_NOTE
                        log_callback("  -> Tra CCS lỗi: vẫn gửi AI đánh giá, báo AI KHÔNG tính lỗi NKXL cho NV.")
                    elif not nkxl_text:
                        if skip_no_nkxl:
                            log_callback(f"  -> Không có NKXL trên CCS cho SĐT {phone}. Bỏ qua cuộc gọi này (skip_no_nkxl = true), chuyển sang log khác của {acc}...")
                            continue
                        log_callback(f"  -> Không có NKXL trên CCS cho SĐT {phone}. Vẫn gửi AI đánh giá (ghi nhận: Không có NKXL)...")

                    item = {"acc": acc, "url": url, "filename": filename, "wav_path": wav_local_path,
                            "nkxl": nkxl_text, "ccs_link": ccs_link, "call_time": call_time, "phone": phone,
                            "size_kb": file_size_kb, "target": target_count, "nkxl_note": nkxl_note,
                            "direction": call.get("direction") or call_direction(filename)}

                    # Đủ số cuộc đang chấm -> chờ 1 cuộc xong rồi mới gửi tiếp (trong lúc chờ thì CCS ở trên đã tra xong)
                    prepared = item
                    _handle(pipe.collect(wait_free=True))
                    prepared = None
                    if ai_fail_streak >= AI_FAIL_STREAK_TO_DEFER:
                        log_callback("  [⏸] AI đang lỗi liên tục -> hoãn cuộc gọi này, sẽ thử lại cuối task.")
                        deferred.append(item)
                        pending_by_acc[acc] += 1
                        keep_wav = True
                        continue

                    pipe.submit(item, gemini_api_key, openai_api_key, ai_model_name)
                    inflight_by_acc[acc] = inflight_by_acc.get(acc, 0) + 1
                    keep_wav = True         # file ghi âm xóa sau khi AI chấm xong (trong _handle)
                finally:
                    if not keep_wav and os.path.exists(wav_local_path):
                        try: os.remove(wav_local_path)
                        except Exception: pass

            if not date_changed and acc in no_more_calls:
                done, pend, wait = success_by_acc.get(acc, 0), pending_by_acc.get(acc, 0), inflight_by_acc.get(acc, 0)
                if done + pend + wait < target_count:
                    log_callback(f"[!] NV {acc}: lấy được {done + pend + wait}/{target_count} log"
                                 f"{f' ({wait} cuộc đang chờ AI chấm)' if wait else ''}"
                                 f"{f', {pend} cuộc đang hoãn chờ thử lại AI' if pend else ''} – "
                                 f"không còn cuộc gọi phù hợp (đã quét {scanner.scanned_days}/{scanner.total_days} ngày).")

            processed.add(acc)

        # Thử lại cuối task các cuộc gọi đã hoãn; vẫn lỗi -> ghi dòng "AI lỗi" để rà thủ công
        def _on_retry(item, row, usage, reason):
            """Ghi NGAY từng cuộc thử lại (Dừng / hết key giữa lượt thử lại vẫn giữ các cuộc đã chấm được - lần sau
            không bốc lại, không tốn tiền chấm lại)"""
            nonlocal ai_failed
            if row:
                results.append(row)
                totals.add(usage)
                log_callback(f"[✔] Đã đánh giá được cuộc gọi hoãn của {item['acc']}: {item['filename']}")
            else:
                results.append(ai_failed_row(item, reason))
                ai_failed += 1
                log_callback(f"[!] {item['acc']}: {item['filename']} vẫn AI lỗi -> ghi dòng 'AI lỗi – chưa đánh giá' để rà thủ công.")
        retry_deferred_items(deferred, gemini_api_key, openai_api_key, ai_model_name, log_callback, stop_event,
                             pause_event, on_result=_on_retry)
        if deferred:
            _save()

    except (InterruptedError, AIFatalError) as e_early:
        # Bấm Dừng / hết key - model dùng được: vẫn ra file Excel (log đã chấm + dòng 'cần chấm tay' cho cuộc đang chờ /
        # đang chuẩn bị) và ghi rõ NV nào chưa rà soát đủ chỉ tiêu
        if prepared:
            deferred.append(prepared)
        short = [f"{nv} ({success_by_acc.get(nv, 0)}/{d.get('count', 1)})" for nv, d in (user_targets or {}).items()
                 if success_by_acc.get(nv, 0) < d.get("count", 1)]
        target_excel_file = wrap_up_early(pipe, results, totals, deferred, ai_failed, target_excel_file, log_callback, "log",
                      fatal=e_early if isinstance(e_early, AIFatalError) else None) or target_excel_file
        if short:
            log_callback(f"[!] Chưa rà soát đủ chỉ tiêu (đã chấm / cần): {', '.join(short)} - chạy lại Task 7 sau "
                         "(các cuộc đã chấm sẽ không bị bốc lại).")
        raise
    finally:
        if pipe:
            pipe.shutdown()
        close_playwright(context, browser, p_ccs, log_callback)
        if temp_dir:
            shutil.rmtree(temp_dir, ignore_errors=True)
        finish_run_context(target_excel_file, totals)

    ok_count = len(results) - ai_failed
    if results and not excel_ok:
        log_callback(f"[!] Có {len(results)} kết quả nhưng KHÔNG lưu được file Excel (xem lỗi phía trên): {target_excel_file}")
    elif results:
        log_callback(f"🎉 ĐÃ XUẤT BÁO CÁO: {os.path.basename(target_excel_file)} "
                     f"({ok_count} log đã đánh giá{f', {ai_failed} log AI lỗi cần rà thủ công' if ai_failed else ''})")
        log_callback(f"📁 Đường dẫn file: {target_excel_file}")
        totals.log(log_callback)
    else:
        log_callback("[-] Không có mẫu log nào thỏa mãn điều kiện để xuất Excel.")

    log_callback("================ HOÀN TẤT TASK 7 ================\n")
    return ok_count, excel_ok, ai_failed