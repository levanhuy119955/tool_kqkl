"""
Task 2.2 - Kiểm tra tỷ lệ đáp ứng thấp (< 95%) - tìm nguyên nhân các cuộc chưa đáp ứng (CĐƯ) NHÁNH 2 (1900 1854);
riêng THỨ 7 tính như sheet 'SL HTKH' của task 2.1: Nhánh 1 + 2, tỷ lệ = trung bình ca Sáng / Chiều (day_rate / sat_rate):
  A. CCS 'Lịch làm việc': lịch trực của ngày (mọi ca trừ hành chính thứ 2-6 - ca này tick cố định trong tool).
     Có NV trong danh bạ trực ca kết thúc sau 21h -> giờ SQL kéo tới 23:59 (trực tối)
  B. MySQL: tỷ lệ đáp ứng + danh sách cuộc CĐƯ (cùng quy tắc với task 2.1 / rps)
  C. Hoạt động cả ngày của các SML (câu 'Check nghe của NV' của người dùng, mở rộng): suy ra NV có đi làm không
     (có nghe / bận / gọi ra), thứ 7 không có trên CCS -> ca sáng 8h-12h (chỉ hoạt động buổi chiều -> 13h-17h),
     SML trực ca bị quét nhưng không online liên tục quá 2 tiếng -> 'SML cần kiểm tra'
  D. Từng cuộc CĐƯ: lượt tổng đài đổ chuông tới SML trong lúc KH chờ, phân loại theo disposition + số giây đổ chuông:
       FAILED/BUSY = online nhưng bận | NO ANSWER 0 giây = không online (hoặc đang giờ giải lao) |
       NO ANSWER 1-13 giây = vừa đổ tới thì KH ngắt (NV chưa kịp nghe) | NO ANSWER > 13 giây = TRÔI (NV không nhấc máy)
     (mốc 13 giây theo thủ tục cdrlog.NoAnswer_AC của người dùng - tool chỉ ĐỌC, không gọi thủ tục vì nó ghi vào DB)
  E. Ngày cao điểm + so sánh tải với các ngày trước
  F. Đầu ra: đoạn gửi sếp + Excel (chi tiết cuộc nhỡ, mốc thời gian, trôi cuộc gọi, SML cần kiểm tra, lịch trực, so tải)
Không dùng AI: mọi câu chữ sinh từ số liệu theo quy tắc.

Phần đầu file chỉ dùng thư viện nhẹ (giao diện gọi để tính giờ SQL / ngày cao điểm); pymysql, openpyxl, playwright nạp khi chạy.
"""
import os
import re
import calendar
import datetime
import time

from app_config import read_config, update_config, get_output_dir, save_output_file

# ==================== CẤU HÌNH MẶC ĐỊNH ====================
STAFF_KEY = "tldu_staff"            # [{"acc", "name", "sml", "queues": ["6801", "6803"], "shifts": ["wd_hc"]}]
SHIFT_HOURS_KEY = "tldu_shift_hours"
HOLIDAYS_KEY = "tldu_holidays"      # ["01/01", "30/04", "dd/mm/yyyy", ...] - "dd/mm" = năm nào cũng nghỉ
PARAMS_KEY = "tldu_params"
BREAKS_KEY = "tldu_breaks"          # {"columns": [{"id", "name", "default"}], "staff": {acc_lower: {col_id: "09:05-09:20"}}}
UNKNOWN_SML_KEY = "tldu_unknown_smls"   # SML lạ của lần chạy gần nhất [{"sml", "acc"}] -> nút thêm nhanh vào danh bạ

# Queue chính 6801 (thường SML Phòng 1), queue chặn / tràn 6803 (thường SML Phòng 2). 1 NV có thể ở cả 2 queue
QUEUES = ["6801", "6803"]
QUEUE_LABEL = {"6801": "queue chính 6801", "6803": "queue chặn 6803"}

# Ca KHÔNG xếp trên CCS: mã -> (tên, giờ bắt đầu, giờ kết thúc mặc định). Chỉ 'wd_hc' là ô tick trong Lịch trực;
# thứ 7 sáng = giờ mặc định cho NV đi làm thứ 7 mà không có ca trên CCS (suy ra từ dữ liệu tổng đài).
# Ca chiều thứ 7 luôn xếp trên CCS ('Ca trực 13h - 17h') -> tool không tự suy ra ca chiều
SHIFT_DEFS = [
    ("wd_hc",  "Hành chính (Thứ 2-6)",          "08:00", "17:00"),     # 7h30-8h do Ca 3 Plus (CCS) trực sớm
    ("sat_am", "Thứ 7 sáng (không có ca CCS)",  "08:00", "12:00"),
]
_OLD_DEFAULT_HOURS = {"wd_hc": ["07:30", "17:00"]}      # mặc định cũ (sai) -> tự đổi sang mặc định mới
# Ca hành chính (tick trong tool) được online muộn tối đa N phút đầu ca (quẹt thẻ 8h05). Ca trực CCS: đúng giờ là phải online
GRACE_LABELS = ("Hành chính", "Thứ 7 sáng (không có ca CCS)")
SAT_AFTERNOON = datetime.time(13, 0)    # thứ 7: có nghe / gọi từ giờ này mà không có ca CCS -> ghi chú tham khảo
ABSENT_MIN_STARTED_MIN = 30             # kiểm tra hôm nay: ca phải bắt đầu ít nhất 30 phút mới xét 'coi là nghỉ'
HC_KEY = "wd_hc"
DAY_TYPE_LABEL = {"wd": "Thứ 2-6", "sat": "Thứ 7", "sun": "Chủ nhật", "hol": "Ngày lễ"}
DEFAULT_SHIFTS = [HC_KEY]           # người mới thêm: mặc định làm hành chính thứ 2-6

DEFAULT_PARAMS = {
    "threshold": 95.0,
    "sql_wd": ["07:30", "20:59"], "sql_wd_ca3_end": "23:59",     # sql_wd_ca3_end: có trực tối -> SQL tới giờ này
    "sql_sat": ["07:30", "20:00"], "sql_sun": ["08:00", "20:00"], "sql_hol": ["08:00", "20:59"],
    "lookup_before_min": 30, "lookup_after_min": 120,     # tra từng cuộc: 30 phút trước -> 2 tiếng sau
    "cluster_gap_min": 30,                                # cuộc nhỡ cách nhau <= 30 phút -> cùng 1 mốc
    "compare_days": 3, "compare_weeks": 3,                # so tải: 3 ngày thường trước / 3 tuần trước (T7, CN)
    "invoice_days": 3,                                    # 3 ngày cuối tháng đông KH xuất hóa đơn
    "break_tolerance_min": 5,                             # giờ nghỉ cho xê dịch +/- 5 phút
    "troi_sec": 13,                                       # NO ANSWER đổ chuông > 13 giây = trôi (như cdrlog.NoAnswer_AC)
    "offline_alert_min": 120,                             # trong giờ trực, bị quét mà không online liên tục > 2 tiếng
    "hc_grace_min": 5,                                    # ca hành chính: 5 phút đầu ca chưa online -> chưa tính lỗi
}
LATE_HANGUP_SEC = 5     # lượt đổ chuông cuối dừng trong vòng 5 giây trước khi KH cúp -> "KH cúp khi vừa đổ chuông tới"
DEFAULT_HOLIDAYS = ["01/01", "30/04", "01/05", "02/09"]
EVENING_AFTER = datetime.time(21, 0)    # NV trực ca kết thúc sau 21h -> có trực tối

# Phòng 1: lấy từ danh sách máy lẻ Task 7. Phòng 2 (queue 6803): danh sách người dùng cung cấp 05/10/2026
DEFAULT_P2_STAFF = [
    ("AnhNgTQb", "Nguyễn Thị Quỳnh Anh", ""), ("AnhNTHm", "Nguyễn Thị Hồng Ánh", "3996"),
    ("ChiLTQ", "Lê Thị Quỳnh Chi", "3015"), ("ChungNVc", "Ngọ Văn Chung", "3243"),
    ("DucVMe", "Vũ Minh Đức", "4027"), ("DuongHD", "Hà Đức Dương", "3971"),
    ("GiangPTHb", "GiangPTHb", "4241"), ("GiangTTTb", "Thi Thị Trà Giang", "4450"),
    ("HopNT", "Nguyễn Thị Hợp", "7576"), ("HuongBH", "Bàn Hồng Hương", "3573"),
    ("HuyenTTu", "Trần Thị Huyền", "3588"), ("HuyLT", "Lưu Tuấn Huy", "2712"),
    ("KienNTq", "Nguyễn Trung Kiên", "3047"), ("LinhNgTm", "Nguyễn Thị Linh", "3974"),
    ("LinhNTKe", "Nguyễn Thị Khánh Linh", "4023"), ("LyNTHc", "LyNTHc", "3069"),
    ("MyHTT", "MyHTT", "3074"), ("NamNTp", "Nguyễn Tiến Nam", "3014"),
    ("NganPTb", "Phan Thu Ngân", "4115"), ("QuynhTTNb", "Trần Thị Như Quỳnh", "7581"),
    ("SoiNQ", "Ngô Quang Soi", "4255"), ("TanTN", "Trần Nhật Tân", "2935"),
    ("ThaoDTu", "Đỗ Thị Thảo", "3240"), ("ThuyTTx", "Trần Thu Thủy", "2903"),
    ("TrangNTc", "Nguyễn Thu Trang", "3706"),
]

# Giờ giải lao: các cột "ca nghỉ" (tick cho NV nào thì giờ nghỉ của cột đó áp dụng cho NV đó MỌI NGÀY)
TAPDOAN_COL = "tapdoan"
DEFAULT_BREAK_COLUMNS = [
    {"id": "sang", "name": "Sáng (8h-12h)", "default": ""},
    {"id": "chieu", "name": "Chiều (13h-17h)", "default": ""},
    {"id": TAPDOAN_COL, "name": "Hành chính Tập đoàn", "default": "10:00-10:15; 15:00-15:15"},
    {"id": "ca4", "name": "Ca 4 (Thứ 7, CN: 12h-20h)", "default": "14:45-15:00; 16:00-17:00"},
    {"id": "calech", "name": "Ca trực 9h30 - 18h30 (Ca lệch)", "default": "11:00-11:15; 16:00-16:15"},
    {"id": "ca6", "name": "Ca 6 (Từ thứ 2 - CN: 16h00 - 24h00)", "default": "19:45-20:45"},
]
# Điền sẵn theo bảng nghỉ Phòng 1 (từ 17/09/2026) và Phòng 2 (02/04/2026) người dùng gửi: (sáng, chiều)
_DEFAULT_BREAK_GROUPS = [
    (("AnhLVb", "TaoDV", "HangHTg", "AnhBTVd"), "09:05-09:20", "14:05-14:20"),
    (("ThanhTTb", "TuanTT", "LongLQc"), "09:25-09:40", "14:25-14:40"),
    (("LanhNTb", "DungNGTp", "DiepLTd"), "11:15-11:30", "16:15-16:30"),
    (("HuongBH",), "09:00-09:15", "14:00-14:15"),
    (("TrangNTc",), "09:20-09:35", "14:20-14:35"),
    (("LyNTHc",), "09:40-09:55", "14:40-14:55"),
    (("TanTN", "NganPTb"), "10:55-11:10", "15:55-16:10"),
    (("ChungNVc", "SoiNQ"), "11:15-11:30", "16:15-16:30"),
]

# Câu lệnh của người dùng (giữ nguyên điều kiện). '%%' = ký tự % trong LIKE khi truyền tham số
SQL_CDU_NHANH2 = (
    "SELECT calldate, clid, src, dst, dcontext, dstchannel, duration, disposition FROM cdrlog.cdr "
    "WHERE calldate >= %s AND calldate < %s "
    "AND ( clid LIKE '\"19001854%%' OR clid LIKE '\"AC%%' ) "
    "AND (dst IN (6801, 6803) OR dcontext IN ('app-announcement-321') OR dst = 'vms4809') AND dstchannel = ''"
)
# Thứ 7 tính như sheet 'SL HTKH' của task 2.1: thêm Nhánh 1 (1900 545414) - cùng điều kiện đầu số với câu 'Nhánh 1' của 2.1
SQL_CDU_NHANH1 = (
    "SELECT calldate, clid, src, dst, dcontext, dstchannel, duration, disposition FROM cdrlog.cdr "
    "WHERE calldate >= %s AND calldate < %s "
    "AND ( clid LIKE '\"1900545414%%' OR clid LIKE '\"IN_Bkup_CA%%' OR clid LIKE '\"CA%%' "
    "OR clid LIKE '\"BkavCA_DaiLy%%' OR clid LIKE '\"CADL%%' ) "
    "AND (dst IN (6801, 6803) OR dcontext IN ('app-announcement-321') OR dst = 'vms4809') AND dstchannel = ''"
)
SQL_TRACE_PHONE = (
    "SELECT calldate, clid, src, dst, dcontext, dstchannel, duration, disposition FROM cdrlog.cdr "
    "WHERE calldate >= %s AND calldate < %s AND (dst = '' OR src = %s) ORDER BY calldate"
)
# 'Check nghe của NV' của người dùng, bỏ lọc ANSWERED + group by, thêm src (NV gọi ra) - đã chạy thử 29/09/2026
SQL_SML_ACTIVITY = (
    "SELECT calldate, src, dst, duration, disposition FROM cdrlog.cdr "
    "WHERE calldate >= %s AND calldate < %s AND (dst IN ({ph}) OR src IN ({ph})) ORDER BY calldate"
)
# Điều kiện của thủ tục cdrlog.NoAnswer_AC ('Trôi'), bỏ "src like '0%'" để lấy cả số dạng +84
SQL_TROI = (
    "SELECT calldate, src, dst, duration FROM cdrlog.cdr "
    "WHERE calldate >= %s AND calldate < %s AND disposition = 'NO ANSWER' AND duration > %s "
    "AND (clid LIKE '%%19001854%%' OR clid LIKE '%%AC%%') ORDER BY calldate"
)
SQL_TROI_SAT = (        # thứ 7: thêm các đầu số Nhánh 1
    "SELECT calldate, src, dst, duration FROM cdrlog.cdr "
    "WHERE calldate >= %s AND calldate < %s AND disposition = 'NO ANSWER' AND duration > %s "
    "AND (clid LIKE '%%19001854%%' OR clid LIKE '%%AC%%' OR clid LIKE '%%1900545414%%' OR clid LIKE '\"IN_Bkup_CA%%' "
    "OR clid LIKE '\"CA%%' OR clid LIKE '\"BkavCA_DaiLy%%' OR clid LIKE '\"CADL%%') ORDER BY calldate"
)
# Không tra acc theo SML từ MySQL: bảng cdrcalog.subscriber lưu người được cấp SML lần đầu, không cập nhật khi SML
# chuyển người (kiểm tra 06/10/2026: 3028 -> DiemTTKb, 7601 -> TuanLMb_AC) -> tên sai. Acc chỉ lấy từ Danh bạ SML.


# ==================== ĐỌC / GHI CẤU HÌNH ====================
def _norm_sml(v) -> str:
    s = str(v or "").strip()
    return s if s.isdigit() else ""


def default_staff() -> list:
    # Bản sao danh sách chung (không ghi đè danh sách NV mà Task 7 / 7.1 có thể đang dùng)
    from task_ra_soat_log_nkxl import global_ext_map
    staff = [{"acc": acc, "name": "", "sml": ext, "queues": ["6801"], "shifts": list(DEFAULT_SHIFTS)}
             for acc, ext in global_ext_map().items()]
    staff += [{"acc": acc, "name": name, "sml": sml, "queues": ["6803"], "shifts": list(DEFAULT_SHIFTS)}
              for acc, name, sml in DEFAULT_P2_STAFF]
    return staff


_P2_DEFAULT_ACCS = {acc.lower() for acc, _, _ in DEFAULT_P2_STAFF}


def clean_staff(raw) -> list:
    out, seen = [], set()
    for it in raw if isinstance(raw, list) else []:
        if not isinstance(it, dict):
            continue
        acc = str(it.get("acc", "")).strip()
        if not acc or acc.lower() in seen:
            continue
        seen.add(acc.lower())
        if isinstance(it.get("queues"), list):
            queues = [q for q in QUEUES if q in [str(x) for x in it["queues"]]]
        else:
            # Dữ liệu bản cũ (1 cột 'room'): bản đó lưu nhầm mọi người thành P1 -> người trong danh sách Phòng 2 về lại 6803
            room_p2 = str(it.get("room", "")).upper() == "P2" or acc.lower() in _P2_DEFAULT_ACCS
            queues = ["6803"] if room_p2 else ["6801"]
        out.append({
            "acc": acc, "name": str(it.get("name", "")).strip(), "sml": _norm_sml(it.get("sml")),
            "queues": queues,
            # Các ca khác nay lấy từ CCS -> chỉ còn ô tick hành chính thứ 2-6
            "shifts": [HC_KEY] if HC_KEY in (it.get("shifts") or []) else [],
        })
    return out


def load_staff() -> list:
    raw = read_config().get(STAFF_KEY)
    return clean_staff(raw) if isinstance(raw, list) else default_staff()


def save_staff(staff: list):
    update_config({STAFF_KEY: clean_staff(staff)})


def load_shift_hours() -> dict:
    saved = read_config().get(SHIFT_HOURS_KEY) or {}
    hours = {}
    for key, _, start, end in SHIFT_DEFS:
        val = saved.get(key) if isinstance(saved, dict) else None
        ok = isinstance(val, list) and len(val) == 2 and val != _OLD_DEFAULT_HOURS.get(key)
        hours[key] = [val[0], val[1]] if ok else [start, end]
    return hours


def save_shift_hours(hours: dict):
    update_config({SHIFT_HOURS_KEY: hours})


def load_holidays() -> list:
    raw = read_config().get(HOLIDAYS_KEY)
    return [str(x).strip() for x in raw if str(x).strip()] if isinstance(raw, list) else list(DEFAULT_HOLIDAYS)


def save_holidays(items: list):
    update_config({HOLIDAYS_KEY: items})


def load_params() -> dict:
    cfg = read_config()
    saved = cfg.get(PARAMS_KEY)
    params = dict(DEFAULT_PARAMS)
    if isinstance(saved, dict):
        params.update({k: v for k, v in saved.items() if k in DEFAULT_PARAMS})
    # PPC Web: ngưỡng tỷ lệ đạt, cao điểm hóa đơn, giờ SQL theo loại ngày nằm ở ⚙ Cấu hình chung của nhóm (rate_params)
    shared = cfg.get("rate_params")
    if isinstance(shared, dict):
        params.update({k: v for k, v in shared.items() if k in DEFAULT_PARAMS})
    return params


def rate_threshold() -> float:
    """Ngưỡng tỷ lệ đáp ứng đạt (%) DÙNG CHUNG cho mọi task (Task 2, 2.1, 2.2, KPI, đề xuất số người 2.3) - sửa ở
    card 2.2 > ⚙ Cài đặt > tab Nâng cao > 'Ngưỡng tỷ lệ đạt (%)'. Mặc định 95"""
    try:
        return float(load_params()["threshold"])
    except (KeyError, TypeError, ValueError):
        return float(DEFAULT_PARAMS["threshold"])


def save_params(params: dict):
    update_config({PARAMS_KEY: params})


def default_breaks() -> dict:
    staff = {}
    for accs, am, pm in _DEFAULT_BREAK_GROUPS:
        for acc in accs:
            staff[acc.lower()] = {"sang": am, "chieu": pm}
    return {"columns": [dict(c) for c in DEFAULT_BREAK_COLUMNS], "staff": staff}


def clean_breaks(raw) -> dict:
    if not isinstance(raw, dict):
        return default_breaks()
    cols, ids = [], set()
    for c in raw.get("columns") or []:
        if isinstance(c, dict) and str(c.get("id", "")).strip() and str(c.get("id")) not in ids:
            ids.add(str(c["id"]))
            cols.append({"id": str(c["id"]), "name": str(c.get("name", "")).strip() or str(c["id"]),
                         "default": str(c.get("default", "")).strip()})
    staff = {}
    for acc, cells in (raw.get("staff") or {}).items():
        if isinstance(cells, dict):
            kept = {cid: str(v).strip() for cid, v in cells.items() if cid in ids}
            if kept:
                staff[str(acc).strip().lower()] = kept
    return {"columns": cols, "staff": staff}


def load_breaks() -> dict:
    raw = read_config().get(BREAKS_KEY)
    return clean_breaks(raw) if isinstance(raw, dict) else default_breaks()


def save_breaks(data: dict):
    update_config({BREAKS_KEY: clean_breaks(data)})


def load_unknown_smls() -> list:
    raw = read_config().get(UNKNOWN_SML_KEY)
    return [x for x in raw if isinstance(x, dict) and _norm_sml(x.get("sml"))] if isinstance(raw, list) else []


# ==================== GIỜ: PHÂN TÍCH CHUỖI ====================
def parse_hhmm(s) -> datetime.time:
    """'07:30' -> time; '24:00' -> 23:59:59 (hết ngày)"""
    m = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(s or ""))
    if not m:
        raise ValueError(f"Giờ không hợp lệ: '{s}' (dạng HH:MM)")
    h, mi = int(m.group(1)), int(m.group(2))
    if h == 24 and mi == 0:
        return datetime.time(23, 59, 59)
    if h > 23 or mi > 59:
        raise ValueError(f"Giờ không hợp lệ: '{s}'")
    return datetime.time(h, mi)


def _mk_time(h, mi) -> datetime.time:
    h, mi = int(h), int(mi or 0)
    if h >= 24:
        return datetime.time.max
    if mi > 59:
        raise ValueError
    return datetime.time(h, mi)


_BREAK_SEG_RE = re.compile(r"^\s*(\d{1,2})\s*[:hH]\s*(\d{2})?\s*[-–—]\s*(\d{1,2})\s*[:hH]\s*(\d{2})?\s*$")


def parse_break_times(text) -> list:
    """'09:05-09:20; 14h05 - 14h20' -> [(09:05, 09:20), (14:05, 14:20)]. Sai cú pháp -> ValueError"""
    out = []
    for seg in re.split(r"[;,\n]", str(text or "")):
        if not seg.strip():
            continue
        m = _BREAK_SEG_RE.match(seg)
        if not m:
            raise ValueError(f"'{seg.strip()}' sai cú pháp (đúng: 09:05-09:20; 14:05-14:20)")
        try:
            a, b = _mk_time(m.group(1), m.group(2)), _mk_time(m.group(3), m.group(4))
        except ValueError:
            raise ValueError(f"'{seg.strip()}' có giờ không hợp lệ")
        if a >= b:
            raise ValueError(f"'{seg.strip()}': giờ bắt đầu phải trước giờ kết thúc")
        out.append((a, b))
    return out


def breaks_for(acc: str, breaks: dict) -> list:
    """Giờ nghỉ của 1 NV (áp dụng mọi ngày): hợp các cột đã tick; không tick cột nào -> giờ Tập đoàn"""
    cells = breaks["staff"].get(acc.lower()) or {}
    windows = []
    for cid, txt in cells.items():
        try:
            windows += parse_break_times(txt)
        except ValueError:
            pass
    if not cells:
        col = next((c for c in breaks["columns"] if c["id"] == TAPDOAN_COL), None)
        try:
            windows = parse_break_times(col["default"] if col else DEFAULT_BREAK_COLUMNS[2]["default"])
        except ValueError:
            windows = []
    return windows


def break_at(t: datetime.datetime, windows: list, tol_min: int):
    """Khung nghỉ chứa thời điểm t (cho xê dịch +/- tol_min phút) -> (bắt đầu, kết thúc) hoặc None"""
    tol = datetime.timedelta(minutes=int(tol_min))
    for a, b in windows:
        if datetime.datetime.combine(t.date(), a) - tol <= t <= datetime.datetime.combine(t.date(), b) + tol:
            return a, b
    return None


def fmt_hhmm(t: datetime.time) -> str:
    return "24:00" if t == datetime.time.max or t >= datetime.time(23, 59, 59) else f"{t.hour:02d}:{t.minute:02d}"


# ==================== LỊCH: NGÀY LỄ, LOẠI NGÀY, CAO ĐIỂM ====================
def is_holiday(d: datetime.date, holidays=None) -> bool:
    holidays = load_holidays() if holidays is None else holidays
    for h in holidays:
        m = re.match(r"^\s*(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\s*$", h)
        if not m:
            continue
        if int(m.group(1)) == d.day and int(m.group(2)) == d.month and (not m.group(3) or int(m.group(3)) == d.year):
            return True
    return False


def day_type(d: datetime.date, holidays=None) -> str:
    """Ngày lễ ưu tiên hơn thứ 7 / CN"""
    if is_holiday(d, holidays):
        return "hol"
    return {5: "sat", 6: "sun"}.get(d.weekday(), "wd")


def next_working_day(d: datetime.date, holidays=None) -> datetime.date:
    """Hạn rơi vào thứ 7, CN, ngày lễ -> lùi sang ngày làm việc liền sau"""
    while d.weekday() >= 5 or is_holiday(d, holidays):
        d += datetime.timedelta(days=1)
    return d


def peak_reasons(d: datetime.date, holidays=None, invoice_days=3) -> list:
    """Lý do ngày d là cao điểm: hạn kê khai tháng / quý / quyết toán năm (có gia hạn), cuối tháng xuất hóa đơn"""
    holidays = load_holidays() if holidays is None else holidays
    reasons = []
    if d == next_working_day(datetime.date(d.year, d.month, 20), holidays):
        reasons.append("hạn kê khai thuế tháng (ngày 20)" + ("" if d.day == 20 else ", được gia hạn do ngày 20 rơi vào ngày nghỉ"))
    for m in (1, 4, 7, 10):     # hạn kê khai quý: ngày cuối tháng đầu quý sau
        due = datetime.date(d.year, m, calendar.monthrange(d.year, m)[1])
        if d == next_working_day(due, holidays):
            reasons.append(f"hạn kê khai thuế quý ({due:%d/%m})" + ("" if d == due else ", được gia hạn"))
    due_year = datetime.date(d.year, 3, 31)
    if d == next_working_day(due_year, holidays):
        reasons.append("hạn quyết toán thuế năm (31/03)" + ("" if d == due_year else ", được gia hạn"))
    last_day = calendar.monthrange(d.year, d.month)[1]
    if d.day > last_day - int(invoice_days):
        reasons.append(f"{int(invoice_days)} ngày cuối tháng (KH xuất hóa đơn)")
    return reasons


def default_sql_window(d: datetime.date, evening: bool, params=None, holidays=None) -> tuple:
    """Giờ chạy SQL mặc định theo loại ngày -> ('07:30', '20:59'); có trực tối (sau 21h) -> tới 23:59"""
    params = params or load_params()
    start, end = params[f"sql_{day_type(d, holidays)}"]
    if evening:
        end = params["sql_wd_ca3_end"]
    return start, end


def default_report_date(today=None) -> datetime.date:
    return (today or datetime.date.today()) - datetime.timedelta(days=1)


def comparison_dates(d: datetime.date, params=None, holidays=None) -> list:
    """Thứ 2-6: 3 ngày làm việc liền trước (bỏ T7, CN, ngày lễ). T7 / CN / ngày lễ: cùng thứ của các tuần trước"""
    params = params or load_params()
    holidays = load_holidays() if holidays is None else holidays
    out = []
    if day_type(d, holidays) == "wd":
        cur = d
        while len(out) < int(params["compare_days"]):
            cur -= datetime.timedelta(days=1)
            if cur.weekday() < 5 and not is_holiday(cur, holidays):
                out.append(cur)
    else:
        for w in range(1, int(params["compare_weeks"]) + 1):
            out.append(d - datetime.timedelta(weeks=w))
    return out


# ==================== LỊCH TRỰC CCS ====================
_SHIFT_HOURS_RE = re.compile(r"(\d{1,2})h(\d{2})?\s*[-–]\s*(\d{1,2})h(\d{2})?", re.IGNORECASE)
ROSTER_SKIP_RE = re.compile(r"ngày\s*nghỉ", re.IGNORECASE)      # dòng 'Ngày nghỉ (Hoặc ko phải quẹt thẻ)': bỏ qua


def parse_shift_label(label: str):
    """'Ca 4 (Từ thứ 2 - 6: 12h - 21h00)' -> (12:00, 21:00); 'Ca 6 (...: 16h00 - 24h00)' -> (16:00, hết ngày).
    Ca qua đêm bắt đầu từ 24h ('Ca 1 (24h - 5h)') / không có giờ -> None"""
    found = _SHIFT_HOURS_RE.findall(label or "")
    if not found:
        return None
    h1, m1, h2, m2 = found[-1]
    if int(h1) >= 24:
        return None
    start, end = _mk_time(h1, m1), _mk_time(h2, m2)
    if end <= start:            # qua nửa đêm -> tính tới hết ngày
        end = datetime.time.max
    return start, end


_ROSTER_TABLE_JS = r"""want => {
    const tables = Array.from(document.querySelectorAll('table')).filter(t =>
        t.rows.length > 1 && t.rows[0].cells.length > 1 && /Ca làm việc/i.test(t.rows[0].cells[0].innerText || ''));
    if (!tables.length) return {found: false, headers: []};
    const t = tables[tables.length - 1];
    const headers = Array.from(t.rows[0].cells).map(c => (c.innerText || '').trim());
    const col = headers.findIndex(h => h.indexOf(want) >= 0);
    if (col < 0) return {found: false, headers: headers};
    const rows = [];
    for (let i = 1; i < t.rows.length; i++) {
        const cells = t.rows[i].cells;
        if (cells.length <= col) continue;
        rows.push({label: (cells[0].innerText || '').replace(/\s+/g, ' ').trim(),
                   accs: (cells[col].innerText || '').split(/[\n,;]+/).map(s => s.trim()).filter(Boolean)});
    }
    return {found: true, headers: headers, rows: rows};
}"""


def _roster_frame(page):
    fr = page.frame(name="pnlcontent")
    if fr is None:
        raise RuntimeError("Không thấy khung nội dung CCS (pnlcontent).")
    return fr


def read_ccs_roster(page, day: datetime.date, log_callback=print, stop_event=None) -> list:
    """
    Trên CCS ĐÃ đăng nhập: 'Lịch làm việc' -> chọn năm / tuần chứa ngày -> đọc cột của ngày.
    Trả về [{"label", "start", "end", "accs": [...]}] (chỉ các ca có giờ; bỏ dòng 'Ngày nghỉ').
    """
    page.get_by_role("link", name="Lịch làm việc", exact=True).click()
    fl = page.frame_locator('iframe[name="pnlcontent"]')
    fl.locator("#cbweek").wait_for(timeout=20000)
    iso_year, iso_week, _ = day.isocalendar()
    want = day.strftime("%d/%m/%Y")

    def _pick(year, week):
        sels = fl.locator("select")
        for i in range(sels.count()):
            s = sels.nth(i)
            texts = [x.strip() for x in s.locator("option").all_inner_texts()]
            if texts and all(re.fullmatch(r"\d{4}", x) for x in texts):
                if str(year) in texts and s.locator("option:checked").inner_text().strip() != str(year):
                    s.select_option(label=str(year))
                    page.wait_for_timeout(1500)
                break
        wk = fl.locator("#cbweek")
        if wk.locator("option:checked").inner_text().strip() != str(week):
            wk.select_option(str(week))
            page.wait_for_timeout(1500)

    tries = [(iso_year, iso_week)]
    for delta in (-7, 7):       # CCS đánh số tuần khác ISO -> thử tuần liền kề
        y, w, _ = (day + datetime.timedelta(days=delta)).isocalendar()
        tries.append((y, w))
    last_headers = []
    for year, week in tries:
        if stop_event and stop_event.is_set():
            raise InterruptedError("Người dùng đã dừng tiến trình.")
        _pick(year, week)
        res = None
        for _ in range(20):
            try:
                res = _roster_frame(page).evaluate(_ROSTER_TABLE_JS, want)
            except Exception:
                res = None              # khung đang tải lại
            if res and res.get("found"):
                break
            page.wait_for_timeout(500)
        if res and res.get("found"):
            out, skipped = [], []
            for r in res["rows"]:
                if ROSTER_SKIP_RE.search(r["label"]):
                    continue
                hrs = parse_shift_label(r["label"])
                if not hrs:
                    if r["accs"]:
                        skipped.append(r["label"])
                    continue
                if r["accs"]:
                    out.append({"label": r["label"], "start": hrs[0], "end": hrs[1], "accs": r["accs"]})
            if skipped:
                log_callback(f"[Lịch trực CCS] [i] Bỏ qua các ca không đọc được giờ / ngoài ngày: {'; '.join(skipped)}")
            return out
        last_headers = (res or {}).get("headers") or last_headers
    raise RuntimeError(f"Không thấy cột ngày {want} trên lịch làm việc CCS (các cột đang hiện: {', '.join(last_headers[1:]) or '?'}).")


def fetch_ccs_roster(day: datetime.date, ccs_user, ccs_pass, log_callback=print, stop_event=None) -> list:
    """Mở Chrome, đăng nhập CCS rồi đọc lịch trực của ngày (task 2.2 không có sẵn phiên CCS)"""
    from playwright.sync_api import sync_playwright
    from app_config import chrome_hidden, chrome_args
    from ccs_common import open_ccs, host_label
    from task_chuyen_viec_59 import login_ccs
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=chrome_hidden(), args=chrome_args())
        try:
            context = browser.new_context(ignore_https_errors=True)
            page = context.new_page()
            host = open_ccs(page, log_callback)
            login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, None)
            log_callback(f"[CCS] ✔ Đăng nhập thành công ({host_label(host)}).")
            return read_ccs_roster(page, day, log_callback, stop_event)
        finally:
            try:
                browser.close()
            except Exception:
                pass


def roster_for_staff(roster: list, staff: list) -> dict:
    """{acc_lower: [(start, end, tên ca)]} - chỉ acc có trong danh bạ (lịch CCS có cả NV bên khác)"""
    known = {s["acc"].lower() for s in staff}
    out = {}
    for r in roster or []:
        for acc in r["accs"]:
            if acc.lower() in known:
                out.setdefault(acc.lower(), []).append((r["start"], r["end"], r["label"]))
    return out


def roster_evening(roster: list, staff: list) -> list:
    """NV trong danh bạ trực ca kết thúc sau 21h -> ['AnhLVb (Ca 6 ...)'] (rỗng = không có trực tối)"""
    by_acc = {s["acc"].lower(): s["acc"] for s in staff}
    return [f"{by_acc[a]} ({lab})" for a, ivs in roster_for_staff(roster, staff).items()
            for _, end, lab in ivs if end > EVENING_AFTER]


def log_roster(roster: list, staff: list, day: datetime.date, log_callback):
    mine = roster_for_staff(roster, staff)
    by_acc = {s["acc"].lower(): s["acc"] for s in staff}
    per_label = {}
    for a, ivs in mine.items():
        for _, _, lab in ivs:
            per_label.setdefault(lab, []).append(by_acc[a])
    if per_label:
        log_callback(f"[Lịch trực CCS] {day:%d/%m}: " + "; ".join(f"{lab}: {', '.join(sorted(v))}" for lab, v in per_label.items()))
    else:
        log_callback(f"[Lịch trực CCS] {day:%d/%m}: không có NV nào trong Danh bạ SML được xếp ca trên CCS.")


# ==================== MYSQL ====================
def _connect(mysql_cfg):
    import pymysql
    return pymysql.connect(host=mysql_cfg["host"], port=int(mysql_cfg["port"]), user=mysql_cfg["user"],
                           password=mysql_cfg["password"], connect_timeout=15, read_timeout=180,
                           charset="utf8", cursorclass=pymysql.cursors.DictCursor)


def _as_dt(v):
    if isinstance(v, datetime.datetime):
        return v
    return datetime.datetime.strptime(str(v)[:19], "%Y-%m-%d %H:%M:%S")


def sql_rate(cur, start: datetime.datetime, end: datetime.datetime, branches=("Nhánh 2",)) -> dict:
    """Tỷ lệ đáp ứng theo đúng câu 'Tổng gọi nhánh ...' + quy tắc phân loại của task 2.1 (công thức như rps).
    Mặc định chỉ nhánh 2 (ngày thường, task 2); thứ 7 truyền cả 2 nhánh (xem sat_rate)"""
    from task_thong_ke_thu7 import BRANCH_SQL, classify_call
    counts = {"total": 0, "cdu": 0, "nhay": 0, "du": 0, "unknown": 0}
    times = []
    for b in branches:
        cur.execute(BRANCH_SQL[b], (start, end))
        for r in cur.fetchall():
            counts["total"] += 1
            counts[classify_call(r.get("dcontext"), r.get("dstchannel"), r.get("dst"))] += 1
            times.append(_as_dt(r["calldate"]))
    denom = counts["du"] + counts["cdu"]
    counts["rate"] = counts["du"] * 100.0 / denom if denom else None
    counts["times"] = sorted(times)
    counts["scope"] = "nhánh 2" if tuple(branches) == ("Nhánh 2",) else "Nhánh 1 + 2"
    return counts


SAT_BRANCHES = ("Nhánh 2", "Nhánh 1")


def sat_rate(cur, start: datetime.datetime, end: datetime.datetime) -> dict:
    """
    Thứ 7 - tính giống sheet 'SL HTKH' của task 2.1: Nhánh 1 + 2, tỷ lệ RIÊNG từng ca (Sáng 7h30-12h, Chiều 12h-20h)
    rồi lấy TRUNG BÌNH các ca có số liệu. Chạy giữa ngày (mới có ca sáng) -> chỉ ca sáng. Khung giờ nằm ngoài 2 ca
    -> tính chung cả khung. Các ô Tổng / ĐƯ / CĐƯ / Nháy = cộng các ca.
    Khung kéo quá 2 ca (vd có trực tối -> SQL tới 23:59): phần ngoài ca thành 1 phần riêng 'Ngoài 2 ca', CỘNG vào Tổng / ĐƯ /
    CĐƯ / Nháy + danh sách cuộc nhỡ, nhưng KHÔNG vào trung bình tỷ lệ (giữ đúng cách tính của sheet 2.1).
    """
    from task_thong_ke_thu7 import SHIFTS
    day = start.date()
    parts = []
    for name, s_from, s_to in SHIFTS:
        a = max(start, datetime.datetime.combine(day, s_from))
        b = min(end, datetime.datetime.combine(day, s_to))
        if a < b:
            p = sql_rate(cur, a, b, SAT_BRANCHES)
            p["shift"] = name
            parts.append(p)
    first = datetime.datetime.combine(day, min(s for _, s, _ in SHIFTS))
    last = datetime.datetime.combine(day, max(e for _, _, e in SHIFTS))
    for a, b, name in ((start, min(end, first), "Ngoài 2 ca (trước 7h30)"), (max(start, last), end, "Ngoài 2 ca (tối)")):
        if parts and a < b:
            p = sql_rate(cur, a, b, SAT_BRANCHES)
            if p["total"]:
                p["shift"], p["extra"] = name, True
                parts.append(p)
    if not parts:
        res = sql_rate(cur, start, end, SAT_BRANCHES)
        res["parts"] = []
        return res
    res = {k: sum(p[k] for p in parts) for k in ("total", "cdu", "nhay", "du", "unknown")}
    rates = [p["rate"] for p in parts if p["rate"] is not None and not p.get("extra")]
    res["rate"] = sum(rates) / len(rates) if rates else None
    res["times"] = sorted(t for p in parts for t in p["times"])
    res["parts"] = parts
    res["scope"] = "Nhánh 1 + 2, TB 2 ca" if len(rates) == 2 else "Nhánh 1 + 2"
    return res


def day_rate(cur, d: datetime.date, start: datetime.datetime, end: datetime.datetime, holidays=None) -> dict:
    """Thứ 7 (không phải ngày lễ) -> cách tính của sheet thứ 7 (sat_rate); ngày khác -> chỉ nhánh 2 như rps"""
    if day_type(d, holidays) == "sat":
        return sat_rate(cur, start, end)
    return sql_rate(cur, start, end)


def compute_sql_rate(day: datetime.date, start_hhmm: str, end_hhmm: str, mysql_cfg) -> dict:
    """Dùng cho task 2 (Báo cáo đầu ngày): tỷ lệ đáp ứng nhánh 2 tính bằng SQL"""
    start = datetime.datetime.combine(day, parse_hhmm(start_hhmm))
    end = datetime.datetime.combine(day, parse_hhmm(end_hhmm)) + datetime.timedelta(minutes=1)    # 20:59 -> < 21:00
    for attempt in range(4):
        try:
            conn = _connect(mysql_cfg)
            try:
                with conn.cursor() as cur:
                    res = sql_rate(cur, start, end)
            finally:
                conn.close()
            break
        except Exception as e:
            # 1047 WSREP: node Galera đang đồng bộ lại, thường hết sau vài phút -> chờ 60s thử lại (tối đa 3 lần)
            if attempt == 3 or not (getattr(e, "args", None) and e.args[0] == 1047):
                raise
            time.sleep(60)
    res.pop("times", None)
    return res


def fmt_rate(r) -> str:
    return "?" if r is None else f"{r:.2f}%"


def fmt_hm(t) -> str:
    return f"{t.hour:02d}h{t.minute:02d}"


def fmt_dur(minutes: float) -> str:
    h, m = divmod(int(round(minutes)), 60)
    return f"{h} tiếng {m:02d} phút" if h else f"{m} phút"


# ==================== HOẠT ĐỘNG SML CẢ NGÀY ====================
def load_activity(cur, day: datetime.date, smls: list) -> dict:
    """{sml: [(thời điểm, loại, số giây)]}; loại: ans (nghe), busy (bận), out (gọi ra), noans (NO ANSWER)"""
    act = {s: [] for s in smls}
    if not smls:
        return act
    start = datetime.datetime.combine(day, datetime.time.min)
    vals = [str(s) for s in smls]
    ph = ", ".join(["%s"] * len(vals))
    cur.execute(SQL_SML_ACTIVITY.format(ph=ph), [start, start + datetime.timedelta(days=1)] + vals + vals)
    for r in cur.fetchall():
        t = _as_dt(r["calldate"])
        src, dst = str(r.get("src") or "").strip(), str(r.get("dst") or "").strip()
        disp = (r.get("disposition") or "").strip().upper()
        dur = int(r.get("duration") or 0)
        if src in act:
            act[src].append((t, "out", dur))
        if dst in act:
            kind = "ans" if disp == "ANSWERED" else "busy" if disp in ("FAILED", "BUSY") else "noans"
            act[dst].append((t, kind, dur))
    return act


def worked_times(events) -> list:
    """Thời điểm NV có làm việc: nghe máy / bận cuộc khác / gọi ra"""
    return [t for t, kind, _ in events if kind in ("ans", "busy", "out")]


def build_duty(day, dt, staff, roster, hours, activity, log_callback) -> tuple:
    """
    Giờ trực trong ngày của từng NV: {acc_lower: [(start, end, tên ca)]} + danh sách NV coi là nghỉ.
      - ca trên CCS; hành chính thứ 2-6 (tick) nếu không có ca CCS chồng giờ (ca CCS chồng giờ thay hành chính,
        vd Ca 3 Plus 7h30-16h30; ca không chồng giờ cộng thêm, vd hành chính + Ca 5 21h-24h)
      - thứ 7 không có ca CCS mà có làm việc -> ca sáng 8h-12h (ca chiều luôn xếp trên CCS, không tự suy ra)
      - cả ngày không nghe / bận / gọi ra cuộc nào -> coi là nghỉ (không tính vào nguyên nhân)
    Trả về (giờ trực, NV nghỉ, ghi chú tham khảo: thứ 7 có nghe / gọi buổi chiều mà không có ca chiều trên CCS)
    """
    ccs = roster_for_staff(roster, staff)
    hc = (parse_hhmm(hours[HC_KEY][0]), parse_hhmm(hours[HC_KEY][1]), "Hành chính")
    sat_am = (parse_hhmm(hours["sat_am"][0]), parse_hhmm(hours["sat_am"][1]), "Thứ 7 sáng (không có ca CCS)")
    duty, absent, sat_inferred, sat_notes = {}, [], [], []
    # Kiểm tra ngày hôm nay (đang diễn ra): NV có ca chưa bắt đầu / mới vào ca chưa đủ lâu thì chưa nghe cuộc nào là
    # bình thường -> không kết luận 'nghỉ', vẫn tính là có ca (vd chạy 11h25, Ca 4 từ 12h)
    now = datetime.datetime.now()
    cutoff = now.hour * 60 + now.minute if day == now.date() else None
    not_started = []
    for s in staff:
        if not s["sml"] or not s.get("queues"):
            continue
        acc = s["acc"].lower()
        ivs = list(ccs.get(acc, []))
        if dt == "wd" and HC_KEY in s["shifts"] and not any(a < hc[1] and hc[0] < b for a, b, _ in ivs):
            ivs.insert(0, hc)
        worked = worked_times(activity.get(s["sml"], []))
        if dt == "sat" and not ivs and worked:
            ivs.append(sat_am)
            sat_inferred.append(s["acc"])
        if dt == "sat" and worked:
            # Nghe / gọi buổi chiều nhưng không thuộc ca nào -> có thể đổi ca mà chưa cập nhật CCS (chỉ ghi chú, không tính lỗi)
            pm = [t for t in worked if t.time() >= SAT_AFTERNOON and not any(_in_iv(t.time(), a, b) for a, b, _ in ivs)]
            if pm:
                sat_notes.append(f"Thứ 7: {s['acc']} - {s['sml']} có nghe / gọi buổi chiều ({pm[0]:%H:%M}"
                                 + (f"-{pm[-1]:%H:%M}" if len(pm) > 1 else "") + f", {len(pm)} lượt) nhưng không có ca chiều "
                                 "trên CCS - có thể đổi ca chưa cập nhật lịch CCS (tham khảo, không tính lỗi).")
        if not ivs:
            continue
        if not worked and cutoff is not None:
            first = min(a for a, _, _ in ivs)
            if cutoff - (first.hour * 60 + first.minute) < ABSENT_MIN_STARTED_MIN:
                duty[acc] = ivs
                not_started.append(f"{s['acc']} ({first:%H:%M})")
                continue
        if not worked:
            # Coi là nghỉ; phân biệt: vẫn bị quét (SML còn trong queue nhưng không online) / không có dòng nào (không ở queue / sai SML)
            n_scan = sum(1 for _, kind, _ in activity.get(s["sml"], []) if kind == "noans")
            if n_scan:
                reason = (f"cả ngày bị quét {n_scan} lượt nhưng không online (nghỉ mà vẫn để SML trong queue, "
                          "hoặc đi làm mà quên bật máy?)")
            else:
                reason = ("cả ngày không có lượt quét nào - SML không nằm trong queue hoặc sai số SML "
                          "(kiểm tra lại Danh bạ SML / cấu hình queue)")
            absent.append((s, reason))
            continue
        duty[acc] = ivs
    if not_started:
        log_callback(f"[Lịch trực] [i] Chưa tới giờ vào ca hoặc mới vào ca chưa tới {ABSENT_MIN_STARTED_MIN} phút "
                     f"(chưa xét nghỉ, vẫn tính là có ca): {', '.join(not_started)}")
    if sat_inferred:
        log_callback(f"[Lịch trực] Thứ 7 không có ca CCS nhưng có làm việc -> tính ca sáng "
                     f"{hours['sat_am'][0]}-{hours['sat_am'][1]}: {', '.join(sat_inferred)}")
    for s, reason in absent:
        note = f"Coi là nghỉ (không tính vào nguyên nhân): {s['acc']} - {s['sml']}: {reason}."
        sat_notes.append(note)          # đưa vào mục cần kiểm tra cùng các ghi chú lịch trực
    return duty, absent, sat_notes


def _in_iv(t: datetime.time, a: datetime.time, b: datetime.time) -> bool:
    return a <= t < b or (b == datetime.time.max and t >= a)


def duty_at(duty: dict, staff_by_acc: dict, t: datetime.datetime) -> list:
    return [staff_by_acc[a] for a, ivs in duty.items() if any(_in_iv(t.time(), x, y) for x, y, _ in ivs)]


def grace_smls_at(duty: dict, staff_by_acc: dict, t: datetime.datetime, grace_min: int) -> set:
    """SML đang trong N phút đầu ca HÀNH CHÍNH (tick trong tool) và không có ca CCS nào đang chạy -> chưa online chưa tính lỗi"""
    out = set()
    g = datetime.timedelta(minutes=int(grace_min))
    for a, ivs in duty.items():
        active = [(x, y, lab) for x, y, lab in ivs if _in_iv(t.time(), x, y)]
        if active and all(lab in GRACE_LABELS and t < datetime.datetime.combine(t.date(), x) + g for x, _, lab in active):
            out.add(staff_by_acc[a]["sml"])
    return out


def offline_runs(day, duty, staff_by_acc, activity, alert_min) -> list:
    """Trong giờ trực: SML bị quét (NO ANSWER 0 giây) liên tục, không nghe / bận / gọi ra / đổ chuông được -> quá alert_min"""
    out = []
    for acc, ivs in duty.items():
        s = staff_by_acc[acc]
        events = activity.get(s["sml"], [])
        for a, b, lab in ivs:
            run = []
            for t, kind, dur in events + [(None, "end", 0)]:
                if t is not None and not _in_iv(t.time(), a, b):
                    continue
                if kind == "noans" and dur == 0:
                    run.append(t)
                    continue
                if len(run) >= 2 and (run[-1] - run[0]).total_seconds() / 60 >= alert_min:
                    out.append({"acc": s["acc"], "sml": s["sml"], "shift": lab, "from": run[0], "to": run[-1],
                                "minutes": (run[-1] - run[0]).total_seconds() / 60, "rings": len(run)})
                run = []
    return sorted(out, key=lambda x: (x["acc"].lower(), x["from"]))


# ==================== PHÂN TÍCH TỪNG CUỘC NHỠ ====================
def analyze_missed_call(miss, rows, staff_by_sml, duty, breaks, params, grace_smls=frozenset()):
    """
    miss: dòng CĐƯ. rows: các dòng tra theo SĐT (đã lọc đúng SĐT). duty: NV đang trong giờ trực lúc nhỡ.
    grace_smls: SML đang trong 5 phút đầu ca hành chính. Trả về {"stopped", "cause", "detail", "rings", ...}
    """
    t0 = _as_dt(miss["calldate"])
    wait = int(miss.get("duration") or 0)
    t_end = t0 + datetime.timedelta(seconds=wait + 5)
    ctx = (miss.get("dcontext") or "").strip().lower()
    dst = str(miss.get("dst") or "").strip()
    if ctx == "app-announcement-321":
        stopped = "Hết queue (321)"
    elif dst in ("6801", "6803"):
        stopped = dst
    elif dst.lower() == "vms4809":
        stopped = "Hộp thư thoại (vms4809)"
    else:
        stopped = dst or "?"
    troi_sec, tol = int(params["troi_sec"]), int(params["break_tolerance_min"])

    t_hang = t0 + datetime.timedelta(seconds=wait)      # lúc KH cúp máy

    # Các lượt tổng đài đổ chuông tới máy lẻ NV trong lúc KH đang chờ
    rings = {}          # sml -> {"count", "statuses": set, "max_dur", "last": thời điểm lượt cuối, "last_dur"}
    for r in rows:
        if (r.get("dcontext") or "").strip().lower() != "from-internal":
            continue
        tr = _as_dt(r["calldate"])
        if not (t0 <= tr <= t_end):
            continue
        sml = str(r.get("dst") or "").strip()
        if not sml:
            continue
        dur = int(r.get("duration") or 0)
        info = rings.setdefault(sml, {"count": 0, "statuses": set(), "max_dur": 0, "last": tr, "last_dur": dur, "first": tr})
        info["count"] += 1
        info["first"] = min(info["first"], tr)
        info["statuses"].add((r.get("disposition") or "").strip().upper())
        info["max_dur"] = max(info["max_dur"], dur)
        if tr > info["last"] or (tr == info["last"] and dur > info["last_dur"]):
            info["last"], info["last_dur"] = tr, dur

    def who(sml):
        s = staff_by_sml.get(sml)
        return f"{s['acc']} - {sml}" if s else f"{sml} (chưa có trong danh bạ)"

    # Xét theo LƯỢT ĐỔ CHUÔNG CUỐI tới mỗi SML (lượt 1-4 giây lẻ tẻ giữa các lượt 0 giây = chập chờn, bỏ qua):
    #   FAILED/BUSY -> bận | có lượt > 13 giây -> trôi | lượt cuối 1-13 giây dừng sát lúc KH cúp -> KH cúp khi vừa đổ tới |
    #   lượt cuối 0 giây -> không online (đầu ca hành chính 5 phút / giờ giải lao / ngoài giờ trực: không tính lỗi)
    duty_smls = {s["sml"] for s in duty}
    busy, troi, late, short, on_break, grace, duty_off, shift_off, unknown_off = [], [], [], [], [], [], [], [], []
    for sml in sorted(rings):
        info = rings[sml]
        last_end = info["last"] + datetime.timedelta(seconds=info["last_dur"])
        if info["statuses"] & {"FAILED", "BUSY", "ANSWERED"}:
            busy.append(sml)
        elif info["max_dur"] > troi_sec:
            troi.append(sml)                # chuông reo hết lượt mà không nhấc máy (máy vẫn online)
        elif info["last_dur"] > 0 and last_end >= t_hang - datetime.timedelta(seconds=LATE_HANGUP_SEC):
            late.append(sml)                # lượt cuối vừa đổ chuông thì KH cúp máy
        elif info["last_dur"] > 0:
            short.append(sml)               # lượt cuối reo ngắn rồi bị ngắt giữa chừng (không rõ lý do)
        elif sml in duty_smls:
            win = break_at(info["last"], breaks_for(staff_by_sml[sml]["acc"], breaks), tol)
            if win:
                on_break.append((sml, win))
            elif sml in grace_smls:
                grace.append(sml)
            else:
                duty_off.append(sml)
        elif sml in staff_by_sml:
            shift_off.append(sml)
        else:
            unknown_off.append(sml)
    unknown = sorted(x for x in rings if x not in staff_by_sml)
    duty_q = {q: [s for s in duty if q in s["queues"]] for q in QUEUES}
    relevant = duty_q[stopped] if stopped in QUEUES else duty     # hết queue / hộp thư -> SML trực cả 2 queue
    not_scanned = [s for s in relevant if s["sml"] not in rings]

    stop_text = QUEUE_LABEL.get(stopped, "hết thời gian chờ của các queue (321)" if stopped.startswith("Hết")
                                else "hộp thư thoại vms4809 (KH được chuyển vào để lại lời nhắn)" if stopped.startswith("Hộp")
                                else stopped)
    # Số giây chờ của cuộc gọi tính CẢ lúc KH nghe lời chào / chọn nhánh (IVR) -> ước tính thời gian chờ trong queue
    # từ lượt đổ chuông đầu tiên tới lúc KH cúp máy
    first_ring = min((i["first"] for i in rings.values()), default=None)
    queue_wait = max(0, int((t_hang - first_ring).total_seconds())) if first_ring else None
    lines = [f"KH chờ {wait} giây (tính cả lúc nghe lời chào / chọn nhánh), cuộc gọi dừng ở {stop_text}."]
    if first_ring:
        lines.append(f"Tổng đài bắt đầu đổ chuông tới NV lúc {first_ring:%H:%M:%S}, "
                     f"KH chờ trong queue khoảng {queue_wait} giây rồi cúp máy.")
    if not rings:
        lines.append("Trong lúc KH chờ, tổng đài chưa quét qua SML nào (KH cúp máy trước khi được chuyển tới NV).")
    else:
        parts = []
        if busy:
            parts.append("đang bận nghe máy KH khác: " + ", ".join(
                who(x) + ("" if x in duty_smls or x not in staff_by_sml else " (ngoài ca)") for x in busy))
        if troi:
            parts.append("KHÔNG NHẤC MÁY - chuông reo hết lượt, máy vẫn online (trôi cuộc gọi): " + ", ".join(
                f"{who(x)} ({rings[x]['max_dur']} giây)" for x in troi))
        if late:
            parts.append("KH cúp máy khi tổng đài vừa đổ chuông tới (NV chưa kịp nghe): " + ", ".join(
                f"{who(x)} ({rings[x]['last_dur']} giây{'' if x in duty_smls or x not in staff_by_sml else ', ngoài giờ trực'})"
                for x in late))
        if short:
            parts.append("đổ chuông vài giây rồi bị ngắt (chưa nhấc máy): " + ", ".join(
                f"{who(x)} ({rings[x]['last_dur']} giây lúc {rings[x]['last']:%H:%M:%S}"
                f"{'' if x in duty_smls or x not in staff_by_sml else ', ngoài giờ trực'})" for x in short))
        if on_break:
            parts.append("NV trực ca đang giờ giải lao: " + ", ".join(
                f"{who(x)} ({fmt_hhmm(w[0])}-{fmt_hhmm(w[1])})" for x, w in on_break))
        if grace:
            parts.append(f"NV hành chính mới vào ca (trong {int(params['hc_grace_min'])} phút đầu ca), chưa online: "
                         + ", ".join(who(x) for x in grace))
        if duty_off:
            parts.append("NV trực ca không online điện thoại: " + ", ".join(who(x) for x in duty_off))
        if shift_off:
            parts.append("NV chưa vào ca / ngoài giờ trực, không online (bình thường): " + ", ".join(who(x) for x in shift_off))
        if unknown_off:
            parts.append("không online: " + ", ".join(who(x) for x in unknown_off))
        lines.append(f"Tổng đài đã quét qua {len(rings)} SML - " + "; ".join(parts) + ".")
        if not (busy or troi or late or short or on_break or grace or duty_off):
            lines.append("Chưa quét tới NV trực ca nào thì KH đã cúp máy.")
    if not_scanned and rings:
        where = f" của {QUEUE_LABEL[stopped]}" if stopped in QUEUES else ""
        lines.append(f"SML trong lịch trực{where} chưa tới lượt quét (tổng đài quét lần lượt theo thứ tự SML trong queue, "
                     "KH cúp máy trước khi tới lượt): " + ", ".join(f"{s['acc']} - {s['sml']}" for s in not_scanned) + ".")
    if not duty:
        lines.append("Không có NV nào trong giờ trực ở thời điểm này.")

    # Nguyên nhân chính (trôi là lỗi nặng nhất -> ưu tiên)
    if troi:
        cause = "troi"
    elif busy and duty_off:
        cause = "busy_offline"
    elif busy:
        cause = "busy"
    elif duty_off:
        cause = "offline"
    elif late:
        cause = "late"
    elif on_break:
        cause = "on_break"
    elif grace:
        cause = "start_shift"
    elif stopped == "6803" and not duty_q["6803"]:
        cause = "overflow_no_sml"
    else:
        cause = "not_distributed"       # không quét SML nào / chỉ quét SML ngoài giờ trực hoặc lạ đang không online
    return {"stopped": stopped, "cause": cause, "detail": " ".join(lines), "wait": wait, "time": t0, "t_end": t_end,
            "queue_wait": queue_wait,
            "rings": rings, "unknown_smls": unknown,
            "names": {"offline": [who(x) for x in duty_off], "troi": [who(x) for x in troi],
                      "on_break": [who(x) for x, _ in on_break]}}


CAUSE_TEXT = {
    "troi": "do nhân viên không nhấc máy (chuông reo hết lượt)",
    "busy": "do nhân viên đều đang bận hỗ trợ KH khác",
    "offline": "do nhân viên không online điện thoại",
    "busy_offline": "do nhân viên online đều đang bận",
    "late": "KH ngắt máy khi cuộc gọi vừa đổ tới nhân viên",
    "on_break": "do nhân viên đang trong giờ giải lao",
    "start_shift": "do nhân viên hành chính vừa vào ca, chưa kịp online điện thoại",
    "not_distributed": "KH cúp máy trước khi được chuyển tới nhân viên trực ca",
    "overflow_no_sml": "đã chuyển sang hàng chờ dự phòng (6803) nhưng không có nhân viên trực",
    "other": "chưa xác định được nguyên nhân (cần kiểm tra tay)",
}
NAMED_CAUSES = ("offline", "troi", "on_break")     # đoạn gửi sếp kèm tên NV - SML
VN_WEEKDAY = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]


def fmt_pct_vn(v, digits=2) -> str:
    """90.99 -> '90,99%' (dấu phẩy thập phân kiểu Việt cho đoạn gửi sếp)"""
    return "?" if v is None else f"{v:.{digits}f}".replace(".", ",") + "%"


def phone_key(p) -> str:
    """Gộp cùng 1 khách: '+84837447989' và '0837447989' -> '0837447989'"""
    digits = re.sub(r"\D", "", str(p or ""))
    if digits.startswith("84") and len(digits) >= 11:
        digits = "0" + digits[2:]
    return digits or str(p or "").strip()


def cluster_calls(results, gap_min) -> list:
    """Gom các cuộc nhỡ cách nhau <= gap_min phút thành 1 mốc thời gian"""
    clusters = []
    for r in sorted(results, key=lambda x: x["time"]):
        if clusters and (r["time"] - clusters[-1][-1]["time"]).total_seconds() <= gap_min * 60:
            clusters[-1].append(r)
        else:
            clusters.append([r])
    return clusters


def _load_window(cl):
    """Khung giờ so sánh tải của 1 mốc: từ 15 phút trước cuộc đầu tới 15 phút sau cuộc cuối"""
    pad = datetime.timedelta(minutes=15)
    a, b = cl[0]["time"] - pad, cl[-1]["time"] + pad
    # không tràn sang ngày trước / ngày sau (trực tối tới 23:59)
    return (a.time() if a.date() == cl[0]["time"].date() else datetime.time.min,
            b.time() if b.date() == cl[-1]["time"].date() else datetime.time.max)


def load_windows(clusters) -> list:
    """Khung so sánh tải của các mốc; khung chồng / nối nhau thì gộp thành 1 khung"""
    wins = []
    for cl in clusters:            # clusters đã theo thứ tự thời gian
        a, b = _load_window(cl)
        if wins and a <= wins[-1][1]:
            wins[-1][1] = max(wins[-1][1], b)
        else:
            wins.append([a, b])
    return wins


LOAD_MIN_EXTRA = 3      # chỉ nêu khung tải khi tăng thêm >= 3 cuộc (tránh "tăng 100%" từ 3 lên 6 cuộc)
LOAD_MIN_PCT = 10


def _count_in(times, t_from, t_to) -> int:
    return sum(1 for x in times if t_from <= x.time() < t_to)


# ==================== CHẠY TASK ====================
def run_kiem_tra_tldu(day: datetime.date, sql_from: str, sql_to: str, evening_forced: bool, check_even_if_ok: bool,
                      mysql_cfg: dict, ccs_user="", ccs_pass="", log_callback=print, stop_event=None):
    """Trả về (đoạn tổng quan, danh sách vấn đề cần kiểm tra, đường dẫn Excel hoặc '')"""
    def _stop():
        if stop_event and stop_event.is_set():
            raise InterruptedError("Người dùng đã dừng tiến trình.")

    params, hours, holidays, staff = load_params(), load_shift_hours(), load_holidays(), load_staff()
    breaks = load_breaks()
    problems = []
    dt = day_type(day, holidays)
    log_callback(f"[TLĐƯ] Ngày {day:%d/%m/%Y} ({DAY_TYPE_LABEL[dt]})")
    peaks = peak_reasons(day, holidays, params["invoice_days"])
    if peaks:
        log_callback(f"[TLĐƯ] [i] Ngày cao điểm: {'; '.join(peaks)}")
    missing_sml = [s["acc"] for s in staff if not s["sml"]]
    if missing_sml:
        problems.append(f"Danh bạ SML có {len(missing_sml)} người chưa có số máy lẻ: {', '.join(missing_sml)} (bỏ qua khi đối chiếu).")
        log_callback(f"[TLĐƯ] [!] {problems[-1]}")
    staff_by_sml = {s["sml"]: s for s in staff if s["sml"]}
    staff_by_acc = {s["acc"].lower(): s for s in staff}

    # ---- A. Lịch trực CCS + trực tối ----
    roster = []
    if ccs_user and ccs_pass:
        try:
            log_callback("[Lịch trực CCS] Đọc lịch làm việc trên CCS...")
            roster = fetch_ccs_roster(day, ccs_user, ccs_pass, log_callback, stop_event)
            log_roster(roster, staff, day, log_callback)
        except InterruptedError:
            raise
        except Exception as e:
            problems.append(f"Không đọc được lịch trực CCS ({(str(e).splitlines() or ['?'])[0][:150]}) - "
                            "chỉ dùng lịch hành chính trong tool, các ca khác coi như không có NV trực.")
            log_callback(f"[Lịch trực CCS] [-] {problems[-1]}")
    else:
        problems.append("Chưa có tài khoản CCS (⚙ CÀI ĐẶT CHUNG) - không đọc được lịch trực CCS.")
        log_callback(f"[Lịch trực CCS] [!] {problems[-1]}")
    evening = roster_evening(roster, staff)
    evening_end = params["sql_wd_ca3_end"]
    # Chỉ tự kéo giờ kết thúc khi người dùng KHÔNG sửa tay giờ kết thúc (vẫn = giờ mặc định của ngày khi không trực tối)
    # hoặc tự tick 'Trực tối'. Sửa tay 10:00 -> 10:15 thì giữ đúng 10:15.
    _, plain_to = default_sql_window(day, False, params, holidays)
    end_untouched = parse_hhmm(sql_to) == parse_hhmm(plain_to)
    if (evening_forced or (evening and end_untouched)) and parse_hhmm(sql_to) < parse_hhmm(evening_end):
        why = ("tick 'Trực tối' trên card" if evening_forced and not evening
               else "có trực tối: " + ", ".join(evening[:6]) + (" ..." if len(evening) > 6 else ""))
        log_callback(f"[TLĐƯ] Giờ SQL kéo tới {evening_end} ({why}).")
        sql_to = evening_end
    # Ngày đang diễn ra mà khung giờ kết thúc sau giờ hiện tại -> cắt ở giờ hiện tại. Các ngày so sánh tải dùng cùng
    # khung đã cắt, không thì so 'mới tới 11h25' với 'đủ tới 11h59' -> hôm nay luôn bị thấp hơn
    now = datetime.datetime.now()
    def_from, def_to = default_sql_window(day, bool(evening) or evening_forced, params, holidays)
    # Người dùng tự sửa khung (khác mặc định của ngày) - xét TRƯỚC khi tool tự cắt tới giờ hiện tại
    manual = (parse_hhmm(sql_from), parse_hhmm(sql_to)) != (parse_hhmm(def_from), parse_hhmm(def_to))
    if day == now.date() and now.time() < parse_hhmm(sql_from):
        raise RuntimeError(f"Khung giờ SQL {sql_from} -> {sql_to} hôm nay CHƯA TỚI (bây giờ mới {now:%H:%M}) nên chưa có "
                           f"cuộc gọi nào. Sửa giờ bắt đầu về trước {now:%H:%M} (vd khung mặc định {def_from} -> {def_to}) "
                           "hoặc chờ tới giờ rồi chạy lại.")
    cut = day == now.date() and parse_hhmm(sql_from) <= now.time() < parse_hhmm(sql_to)
    if cut:
        log_callback(f"[TLĐƯ] [i] Khung giờ {sql_from} -> {sql_to} chưa hết (bây giờ {now:%H:%M}) -> chỉ tính tới "
                     f"{now:%H:%M}, các ngày so sánh cũng tính cùng khung.")
        sql_to = f"{now:%H:%M}"
    start = datetime.datetime.combine(day, parse_hhmm(sql_from))
    end = datetime.datetime.combine(day, parse_hhmm(sql_to)) + datetime.timedelta(minutes=1)    # 20:59 -> < 21:00
    # Khung khác mặc định của ngày (sửa tay hoặc cắt tới giờ hiện tại) -> đoạn gửi sếp ghi rõ 'khung 07h30–08h52' thay cho 'cả ngày'
    full_day = (parse_hhmm(sql_from), parse_hhmm(sql_to)) == (parse_hhmm(def_from), parse_hhmm(def_to))
    window_txt = "" if full_day else f"{fmt_hm(parse_hhmm(sql_from))}–{fmt_hm(parse_hhmm(sql_to))}"
    why = [w for w, on in (("khung giờ sửa tay", manual), ("tính tới giờ hiện tại, ngày chưa kết thúc", cut)) if on]
    log_callback(f"[TLĐƯ] Giờ SQL {sql_from} -> {sql_to}" + (f" ({'; '.join(why)})" if why and not full_day else ""))

    conn = _connect(mysql_cfg)
    try:
        with conn.cursor() as cur:
            # ---- B1. Tỷ lệ đáp ứng (thứ 7: Nhánh 1 + 2, TB 2 ca như sheet 2.1; ngày khác: nhánh 2 như rps) ----
            is_sat = dt == "sat"
            rate = day_rate(cur, day, start, end, holidays)
            for p in rate.get("parts") or []:
                log_callback(f"[TLĐƯ]   {'' if p.get('extra') else 'Ca '}{p['shift']} (Nhánh 1 + 2): Tổng {p['total']} = ĐƯ {p['du']} "
                             f"+ CĐƯ {p['cdu']} + Nháy {p['nhay']} -> {fmt_rate(p['rate'])}"
                             + (" – cộng vào tổng + danh sách cuộc nhỡ, không vào trung bình 2 ca" if p.get("extra") else ""))
            log_callback(f"[TLĐƯ] Tổng gọi {rate['scope']}: {rate['total']} = ĐƯ {rate['du']} + CĐƯ {rate['cdu']} + Nháy {rate['nhay']}"
                         + (f" + {rate['unknown']} chưa rõ" if rate["unknown"] else "") + f" -> Tỷ lệ đáp ứng {fmt_rate(rate['rate'])}"
                         + (" (thứ 7: tính như sheet 'SL HTKH' của task 2.1)" if is_sat else ""))
            if rate["rate"] is None:
                raise RuntimeError(f"Không có cuộc gọi ({rate['scope']}) nào trong khung giờ đã chọn - kiểm tra lại ngày / giờ SQL.")
            # Chạy khung giờ ngắn -> tính thêm tỷ lệ cả ngày (khung mặc định của ngày) để báo cáo "Tỷ lệ đáp ứng cuối ngày"
            day_rate_line = ""
            if window_txt:
                d_start = datetime.datetime.combine(day, parse_hhmm(def_from))
                d_end = datetime.datetime.combine(day, parse_hhmm(def_to)) + datetime.timedelta(minutes=1)
                now = datetime.datetime.now()
                partial = d_start < now < d_end         # ngày đang diễn ra -> mới tính được tới bây giờ
                dr = day_rate(cur, day, d_start, now if partial else d_end, holidays)
                same = (dr["total"], dr["du"], dr["cdu"], dr["nhay"]) == (rate["total"], rate["du"], rate["cdu"], rate["nhay"])
                if dr["rate"] is not None and not same:     # trùng số với khung đang xét -> không nhắc lại
                    thr = float(params["threshold"])
                    label = f"Tỷ lệ đáp ứng tính tới {now:%Hh%M}" if partial else "Tỷ lệ đáp ứng cuối ngày"
                    day_rate_line = (f"{label} đạt {fmt_pct_vn(dr['rate'])}"
                                     + ("" if dr["rate"] >= thr else f", không đạt chỉ tiêu {fmt_pct_vn(thr, 0)}") + ".")
                    log_callback(f"[TLĐƯ] {label.replace('Tỷ lệ đáp ứng', 'Tỷ lệ cả ngày')} ({def_from} -> "
                                 f"{f'{now:%H:%M}' if partial else def_to}): Tổng {dr['total']} = ĐƯ {dr['du']} + CĐƯ {dr['cdu']} "
                                 f"+ Nháy {dr['nhay']} -> {fmt_rate(dr['rate'])}")
            ok = rate["rate"] >= float(params["threshold"])
            if ok and not check_even_if_ok:
                text = (f"Tỷ lệ đáp ứng ngày {day:%d/%m/%Y} ({VN_WEEKDAY[day.weekday()]})"
                        + (f" khung {window_txt}" if window_txt else "")
                        + f" đạt {fmt_pct_vn(rate['rate'])}, đạt chỉ tiêu {fmt_pct_vn(float(params['threshold']), 0)}, "
                        "không cần giải trình." + (f"\n{day_rate_line}" if day_rate_line else ""))
                log_callback(f"[TLĐƯ] [+] {text}")
                return text, problems, ""

            # ---- C. Hoạt động cả ngày của SML -> giờ trực, NV nghỉ, SML không online kéo dài ----
            _stop()
            activity = load_activity(cur, day, sorted(staff_by_sml))
            duty, absent, sat_notes = build_duty(day, dt, staff, roster, hours, activity, log_callback)
            for note in sat_notes:
                problems.append(note)
                log_callback(f"[Lịch trực] [!] {note}")
            alert_min = int(params["offline_alert_min"])
            off_runs = offline_runs(day, duty, staff_by_acc, activity, alert_min)
            for r in off_runs:
                problems.append(f"Cần check {r['acc']} - {r['sml']}: được quét trong queue nhưng không online liên tục "
                                f"{fmt_dur(r['minutes'])} ({r['from']:%H:%M}-{r['to']:%H:%M}, {r['shift']}) - xem sheet 'SML cần kiểm tra'.")
                log_callback(f"[TLĐƯ] [!] {problems[-1]}")

            # ---- B2. Danh sách cuộc CĐƯ ----
            _stop()
            cur.execute(SQL_CDU_NHANH2, (start, end))
            misses = [dict(r, branch="Nhánh 2") for r in cur.fetchall()]
            if is_sat:
                # Thứ 7 tính tỷ lệ cả Nhánh 1 -> phải giải trình cả cuộc nhỡ Nhánh 1. Lấy cả khung giờ SQL (kể cả tối khi có
                # trực tối, kéo tới 23:59) – trước đây lọc trong 2 ca nên rơi mất cuộc nhỡ sau 20:00 (log 445: 25 thay vì 27)
                cur.execute(SQL_CDU_NHANH1, (start, end))
                misses = misses + [dict(r, branch="Nhánh 1") for r in cur.fetchall()]
                n1 = sum(1 for m in misses if m["branch"] == "Nhánh 1")
                log_callback(f"[TLĐƯ] Danh sách cuộc CĐƯ (Nhánh 1 + 2): {len(misses)} cuộc "
                             f"(Nhánh 2: {len(misses) - n1}, Nhánh 1: {n1}).")
            else:
                log_callback(f"[TLĐƯ] Danh sách cuộc CĐƯ nhánh 2: {len(misses)} cuộc.")
            if len(misses) != rate["cdu"]:
                problems.append(f"Số cuộc trong danh sách CĐƯ ({len(misses)}) khác số CĐƯ khi tính tỷ lệ ({rate['cdu']}) - "
                                "do khác điều kiện lọc giữa 2 câu SQL, kiểm tra tay nếu cần.")
                log_callback(f"[TLĐƯ] [!] {problems[-1]}")

            # ---- Trôi cuộc gọi cả khung giờ (thủ tục NoAnswer_AC) ----
            _stop()
            cur.execute(SQL_TROI_SAT if is_sat else SQL_TROI, (start, end, int(params["troi_sec"])))
            troi_rows = cur.fetchall()

            # ---- D. Tra từng cuộc ----
            results, seen_phone, scanned_unknown = [], {}, set()
            for idx, m in enumerate(sorted(misses, key=lambda r: _as_dt(r["calldate"])), start=1):
                _stop()
                t0 = _as_dt(m["calldate"])
                phone = str(m.get("src") or "").strip()
                cur.execute(SQL_TRACE_PHONE, (t0 - datetime.timedelta(minutes=int(params["lookup_before_min"])),
                                              t0 + datetime.timedelta(minutes=int(params["lookup_after_min"])), phone))
                rows = [r for r in cur.fetchall() if str(r.get("src") or "").strip() == phone]     # chỉ dòng của đúng SĐT
                res = analyze_missed_call(m, rows, staff_by_sml, duty_at(duty, staff_by_acc, t0), breaks, params,
                                          grace_smls_at(duty, staff_by_acc, t0, int(params["hc_grace_min"])))
                res["phone"], res["phone_key"] = phone, phone_key(phone)
                res["branch"] = m.get("branch", "Nhánh 2")
                if is_sat and res["branch"] == "Nhánh 1":
                    res["detail"] = "[Nhánh 1 - 1900 545414] " + res["detail"]
                scanned_unknown.update(res["unknown_smls"])
                # SĐT nhỡ nhiều lần (0xxx và +84xxx là cùng 1 khách): mỗi lần 1 cuộc, ghi chú liên hệ với lần trước
                prev = seen_phone.get(res["phone_key"])
                if prev:
                    gap = int((t0 - prev["time"]).total_seconds() // 60)
                    note = f" [Gọi lại lần {prev['n'] + 1}, sau cuộc nhỡ lúc {fmt_hm(prev['time'])} {gap} phút"
                    if prev["cause"] in ("busy", "busy_offline") and gap <= 10:
                        note += "; ngay cuộc trước NV cũng đang bận nên cuộc này khả năng cao vẫn bận"
                    res["detail"] += note + "]"
                    seen_phone[res["phone_key"]] = {"time": t0, "n": prev["n"] + 1, "cause": res["cause"]}
                else:
                    seen_phone[res["phone_key"]] = {"time": t0, "n": 1, "cause": res["cause"]}
                results.append(res)
                log_callback(f"[TLĐƯ] {idx}/{len(misses)} {t0:%H:%M:%S} {phone}"
                             + (f" | {res['branch']}" if is_sat else "")
                             + f" | dừng ở {res['stopped']} | {CAUSE_TEXT[res['cause']]}")
            if scanned_unknown:
                problems.append(f"Tổng đài quét qua {len(scanned_unknown)} SML chưa có trong Danh bạ SML: "
                                + ", ".join(sorted(scanned_unknown))
                                + " - không biết giờ trực nên không tính vào nguyên nhân; bổ sung ở ⚙ 2.2 > Danh bạ SML "
                                "(nút 'Thêm SML lạ') rồi chạy lại.")
                log_callback(f"[TLĐƯ] [!] {problems[-1]}")
            try:
                update_config({UNKNOWN_SML_KEY: [{"sml": x, "acc": ""} for x in sorted(scanned_unknown)]})
            except Exception:
                pass

            # ---- E. So sánh tải ----
            _stop()
            cmp_days = comparison_dates(day, params, holidays)
            cmp_rates = {}
            for cd in cmp_days:
                c_from = datetime.datetime.combine(cd, start.time())
                c_to = datetime.datetime.combine(cd, (end - datetime.timedelta(minutes=1)).time()) + datetime.timedelta(minutes=1)
                cmp_rates[cd] = day_rate(cur, cd, c_from, c_to, holidays)     # thứ 7 so với các thứ 7 trước, cùng cách tính
    finally:
        conn.close()

    # ---- Trôi cuộc gọi: gắn tên + cuộc nhỡ tương ứng ----
    troi_list = []
    for r in troi_rows:
        sml = str(r.get("dst") or "").strip()
        t = _as_dt(r["calldate"])
        s = staff_by_sml.get(sml)
        pk = phone_key(r.get("src"))
        miss = next((x for x in results if x["phone_key"] == pk and x["time"] <= t <= x["t_end"]), None)
        troi_list.append({"acc": s["acc"] if s else "", "known": bool(s), "sml": sml, "time": t,
                          "phone": str(r.get("src") or "").strip(), "dur": int(r.get("duration") or 0), "miss": miss})
    if troi_list:
        per = {}
        for x in troi_list:
            key = f"{x['acc'] or '?'} - {x['sml']}"
            per[key] = per.get(key, 0) + 1
        problems.append(f"TRÔI CUỘC GỌI ({len(troi_list)} lượt chuông reo > {int(params['troi_sec'])} giây không nhấc máy): "
                        + ", ".join(f"{k}: {v} lần" for k, v in sorted(per.items(), key=lambda kv: -kv[1]))
                        + " - xem sheet 'Trôi cuộc gọi'.")
        log_callback(f"[TLĐƯ] [⚠] {problems[-1]}")
    else:
        log_callback(f"[TLĐƯ] [+] Không có lượt trôi cuộc gọi (chuông reo > {int(params['troi_sec'])} giây) trong khung giờ.")

    clusters = cluster_calls(results, int(params["cluster_gap_min"])) if results else []
    day_total = rate["total"]
    avg_day = sum(r["total"] for r in cmp_rates.values()) / len(cmp_rates) if cmp_rates else 0
    log_callback(f"[TLĐƯ] Tổng gọi {'cả ngày' if not window_txt else 'trong khung ' + window_txt} {day_total} cuộc; "
                 f"trung bình {len(cmp_rates)} ngày so sánh ({', '.join(f'{d:%d/%m}' for d in cmp_days)}): {avg_day:.0f} cuộc.")
    loads = []          # mỗi khung tải (đã gộp): số cuộc hôm đó / các ngày trước + số cuộc nhỡ trong khung
    # Khung tải nới rộng quanh cụm cuộc nhỡ -> cắt lại trong khung giờ SQL (sửa tay 10:00-10:15 thì nhãn không lan ra 09h47-10h28)
    win_lo = start.time()
    win_hi = end.time() if end.date() == day else datetime.time.max      # end = giờ kết thúc + 1 phút (loại trừ)
    for w_from, w_to in load_windows(clusters):
        w_from, w_to = max(w_from, win_lo), min(w_to, win_hi)
        if w_from >= w_to:
            continue
        now_cnt = _count_in(rate["times"], w_from, w_to)
        prev_cnts = [_count_in(r["times"], w_from, w_to) for r in cmp_rates.values()]
        avg = sum(prev_cnts) / len(prev_cnts) if prev_cnts else None
        in_win = [r for r in results if w_from <= r["time"].time() < w_to]
        increased = avg is not None and now_cnt - avg >= LOAD_MIN_EXTRA and (
            avg < 1 or (now_cnt - avg) * 100 / avg >= LOAD_MIN_PCT)
        w_to_label = parse_hhmm(sql_to) if w_to == win_hi else w_to       # nhãn ghi đúng giờ kết thúc người dùng chọn
        loads.append({"from": w_from, "to": w_to, "to_label": w_to_label, "now": now_cnt, "prev": prev_cnts, "avg": avg, "increased": increased,
                      "misses": len(in_win), "miss_from": in_win[0]["time"] if in_win else None,
                      "miss_to": in_win[-1]["time"] if in_win else None})
        log_callback(f"[TLĐƯ] Tải khung {fmt_hm(w_from)} - {fmt_hm(w_to_label)}: {now_cnt} cuộc / TB ngày trước {avg or 0:.1f} "
                     f"({', '.join(str(c) for c in prev_cnts)}) - nhỡ {len(in_win)} cuộc" + (" -> TĂNG" if increased else ""))

    # ---- F. Đoạn tổng quan + Excel ----
    staff_line = ""
    try:        # PPC Web: số NV Nghe đi làm / ai nghỉ theo tab Tổng hợp NS Phòng 1 (desktop: không có -> bỏ dòng này)
        from web import ns_store
        ns = ns_store.load_worker()
        staff_line = ns_store.staffing_line(ns.get(day.isoformat()), [ns.get(d.isoformat()) for d in cmp_rates])
    except Exception as e:
        log_callback(f"[TLĐƯ] [!] Không đọc được bảng Tổng hợp NS Phòng 1: {e}")
    if staff_line:
        log_callback(f"[TLĐƯ] {staff_line[2:]}")
    summary = build_summary(day, rate, results, peaks, loads, day_total, avg_day if cmp_rates else None, params, window_txt,
                            day_rate_line, staff_line)
    try:
        excel_path = export_excel(day, rate, results, clusters, loads, cmp_rates, troi_list, off_runs, staff, duty, absent,
                                  sql_from, sql_to, params, log_callback)
    except Exception as e:      # không lưu được Excel vẫn trả đoạn tổng quan + mục cần kiểm tra (đã tính xong)
        log_callback(f"[TLĐƯ] [!] Không lưu được file Excel chi tiết: {e} -> vẫn hiện đoạn tổng quan bên dưới.")
        excel_path = ""
    return summary, problems, excel_path


def _hm_range(a, b) -> str:
    return fmt_hm(a) if (a.hour, a.minute) == (b.hour, b.minute) else f"{fmt_hm(a)}–{fmt_hm(b)}"


def _load_phrase(w, first: bool) -> str:
    """'khung 16h50–18h03 có 45 cuộc (tăng 118% so với trung bình các ngày trước), nhỡ 23 cuộc'"""
    text = f"khung {_hm_range(w['from'], w.get('to_label', w['to']))} có {w['now']} cuộc"
    if w["avg"] < 1:
        text += " (các ngày trước " + ("không có cuộc nào)" if w["avg"] == 0 else "gần như không có cuộc nào)")
    else:
        text += f" (tăng {(w['now'] - w['avg']) * 100 / w['avg']:.0f}%" + (" so với trung bình các ngày trước)" if first else ")")
    return text + f", nhỡ {w['misses']:02d} cuộc"


def build_summary(day, rate, results, peaks, loads, day_total, avg_day, params, window_txt="", day_rate_line="",
                  staff_line="") -> str:
    """Đoạn gửi sếp: kết luận - nguyên nhân chính (tải + phân loại) - [tỷ lệ cuối ngày] - chi tiết đính kèm - hướng xử lý.
    window_txt: khung giờ sửa tay ('07h30–08h52'); rỗng = cả ngày. day_rate_line: 'Tỷ lệ đáp ứng cuối ngày đạt ...'"""
    thr = float(params["threshold"])
    date_txt = f"ngày {day:%d/%m/%Y} ({VN_WEEKDAY[day.weekday()]})" + (f" khung {window_txt}" if window_txt else "")
    scope = f"trong khung {window_txt}" if window_txt else "cả ngày"
    prev_txt = "cùng khung các ngày trước" if window_txt else "các ngày trước"
    if not results:
        return (f"Tỷ lệ đáp ứng {date_txt} đạt {fmt_pct_vn(rate['rate'])}. "
                "Không có cuộc chưa đáp ứng nào trong danh sách." + (f"\n{day_rate_line}" if day_rate_line else ""))
    n_calls, n_cust = len(results), len({r["phone_key"] for r in results})
    if rate["rate"] >= thr:
        head = (f"Tỷ lệ đáp ứng {date_txt} đạt {fmt_pct_vn(rate['rate'])}, đạt chỉ tiêu {fmt_pct_vn(thr, 0)}; "
                f"{'trong khung' if window_txt else 'trong ngày'} ghi nhận nhỡ {n_calls:02d} cuộc gọi (từ {n_cust:02d} khách hàng).")
    else:
        head = (f"Tỷ lệ đáp ứng {date_txt} đạt {fmt_pct_vn(rate['rate'])}, không đạt chỉ tiêu {fmt_pct_vn(thr, 0)} "
                f"do nhỡ {n_calls:02d} cuộc gọi (từ {n_cust:02d} khách hàng).")

    # - Tải: tối đa 2 khung có tải tăng và nhỡ nhiều nhất
    peak_txt = ("trùng thời điểm " + ", ".join(peaks)) if peaks else ""
    inc = sorted((w for w in loads if w["increased"]), key=lambda w: (-w["misses"], -(w["now"] - w["avg"])))[:2]
    if inc:
        load_line = ("- Lượng cuộc gọi tăng đột biến" + (f", {peak_txt}" if peak_txt else "") + ": "
                     + "; ".join(_load_phrase(w, i == 0) for i, w in enumerate(inc)) + ".")
    else:
        if avg_day and day_total > avg_day * (1 + LOAD_MIN_PCT / 100):
            load_line = (f"- Tổng lượng cuộc gọi {scope} là {day_total} cuộc, tăng {(day_total - avg_day) * 100 / avg_day:.0f}% "
                         f"so với trung bình {prev_txt} ({avg_day:.0f} cuộc)")
        elif avg_day:
            load_line = (f"- Lượng cuộc gọi {scope} không tăng so với {prev_txt} "
                         f"({day_total} / trung bình {avg_day:.0f} cuộc)")
        else:
            load_line = "- Chưa có số liệu các ngày trước để so sánh lượng cuộc gọi"
        if peak_txt:
            load_line += f", {peak_txt}"
        top = max((w for w in loads if w["misses"]), key=lambda w: w["misses"], default=None)
        if top:
            load_line += (f"; các cuộc nhỡ tập trung {'lúc' if top['misses'] == 1 else 'khung'} "
                          f"{_hm_range(top['miss_from'], top['miss_to'])} ({top['misses']:02d} cuộc)")
        load_line += "."

    # - Phân loại: nhiều -> ít; không online / không nhấc máy / giải lao kèm tên NV - SML
    counts, names = {}, {c: {} for c in NAMED_CAUSES}
    for r in results:
        counts[r["cause"]] = counts.get(r["cause"], 0) + 1
        if r["cause"] in NAMED_CAUSES:
            for w in r["names"][r["cause"]]:
                names[r["cause"]][w] = names[r["cause"]].get(w, 0) + 1
    parts = []
    for c in sorted(counts, key=lambda k: -counts[k]):
        part = f"{counts[c]:02d} cuộc {CAUSE_TEXT[c]}"
        if c in NAMED_CAUSES and names[c]:
            part += " (" + ", ".join(sorted(names[c], key=lambda k: -names[c][k])) + ")"
        parts.append(part)

    return "\n".join([
        head,
        "Nguyên nhân chính:",
        load_line,
    ] + ([staff_line] if staff_line else []) + [
        "- Phân loại cuộc nhỡ: " + "; ".join(parts) + ".",
    ] + ([day_rate_line] if day_rate_line else []) + [
        "Chi tiết từng cuộc gọi nhỡ như file đính kèm.",
        "Hướng xử lý: ",
    ])


def export_excel(day, rate, results, clusters, loads, cmp_rates, troi_list, off_runs, staff, duty, absent,
                 sql_from, sql_to, params, log_callback) -> str:
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    wb = Workbook()
    thin = Side(style="thin", color="B0C4DE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    red_fill = PatternFill("solid", start_color="FDE2E1", end_color="FDE2E1")

    def _header(ws, headers):
        ws.append(headers)
        row = ws.max_row
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row, c)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", start_color="1F4E79", end_color="1F4E79")
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = border

    def _body(ws, n_cols, left_from=99, fill=None):
        for c in range(1, n_cols + 1):
            cell = ws.cell(ws.max_row, c)
            cell.border = border
            cell.alignment = Alignment(vertical="top", wrap_text=True, horizontal="left" if c >= left_from else "center")
            if fill:
                cell.fill = fill

    def _widths(ws, widths):
        for i, w in enumerate(widths):
            ws.column_dimensions[chr(ord("A") + i)].width = w

    # 1. Chi tiết từng cuộc nhỡ
    ws = wb.active
    ws.title = "Chi tiết cuộc nhỡ"
    ws.append([f"KIỂM TRA TỶ LỆ ĐÁP ỨNG {rate.get('scope', 'nhánh 2').upper()} - NGÀY {day:%d/%m/%Y} ({sql_from} - {sql_to})"])
    ws.append([f"Tổng gọi {rate['total']} | Đáp ứng {rate['du']} | Chưa đáp ứng {rate['cdu']} | Nháy {rate['nhay']} | "
               f"Tỷ lệ đáp ứng {fmt_rate(rate['rate'])}"])
    ws.append([])
    headers = ["STT", "Thời gian nhỡ", "SĐT nhỡ", "Queue dừng ở", "Tổng số giây chờ (gồm nghe lời chào)",
               "Giây chờ trong queue (ước tính)", "Nguyên nhân", "Chi tiết"]
    _header(ws, headers)
    for i, r in enumerate(sorted(results, key=lambda x: x["time"]), start=1):
        ws.append([i, r["time"].strftime("%H:%M:%S"), r["phone"], r["stopped"], r["wait"],
                   r["queue_wait"] if r["queue_wait"] is not None else "", CAUSE_TEXT[r["cause"]], r["detail"]])
        _body(ws, len(headers), left_from=7)
        if r["cause"] == "troi":
            ws.cell(ws.max_row, 7).fill = red_fill
    ws["A1"].font = Font(bold=True, size=13, color="1F4E79")
    _widths(ws, (6, 14, 16, 16, 14, 14, 38, 100))

    # 2. Các mốc nhỡ + tải khung giờ tương ứng
    ws3 = wb.create_sheet("Mốc thời gian")
    hdr3 = ["STT", "Mốc nhỡ", "Số cuộc nhỡ", "Khung so sánh tải", "Số cuộc gọi trong khung",
            "TB cùng khung các ngày trước", "Từng ngày trước", "Tăng / giảm", "Tải tăng (≥3 cuộc, ≥10%)"]
    _header(ws3, hdr3)
    for i, cl in enumerate(clusters, start=1):
        t = cl[0]["time"].time()
        w = next((x for x in loads if x["from"] <= t < x["to"]), None)
        if w and w["avg"] is not None:
            diff = w["now"] - w["avg"]
            trend = (f"{'+' if diff >= 0 else ''}{diff:.1f} cuộc"
                     + (f" ({diff * 100 / w['avg']:+.0f}%)" if w["avg"] >= 1 else ""))
        else:
            trend = ""
        ws3.append([i, _hm_range(cl[0]["time"], cl[-1]["time"]), len(cl),
                    _hm_range(w["from"], w.get("to_label", w["to"])) if w else "", w["now"] if w else "",
                    round(w["avg"], 1) if w and w["avg"] is not None else "",
                    ", ".join(str(c) for c in w["prev"]) if w else "", trend,
                    "Tải tăng" if w and w["increased"] else ""])
        _body(ws3, len(hdr3))
    _widths(ws3, (6, 16, 10, 16, 12, 14, 16, 16, 14))

    # 3. Trôi cuộc gọi (kiểm tra lại với NV - lỗi nặng, cảnh báo WEC)
    ws4 = wb.create_sheet("Trôi cuộc gọi")
    ws4.append([f"TRÔI CUỘC GỌI: đổ chuông tới SML > {int(params['troi_sec'])} giây mà NV không nhấc máy (máy vẫn online) - "
                f"ngày {day:%d/%m/%Y} ({sql_from} - {sql_to})"])
    ws4["A1"].font = Font(bold=True, size=12, color="9C0006")
    _header(ws4, ["STT", "Acc", "SML", "Thời điểm trôi", "SĐT KH", "Số giây đổ chuông", "Thuộc cuộc nhỡ?"])
    for i, x in enumerate(sorted(troi_list, key=lambda y: ((y["acc"] or "~").lower(), y["sml"], y["time"])), start=1):
        acc = x["acc"] + ("" if x["known"] else " (chưa có trong danh bạ)") if x["acc"] else "(chưa có trong danh bạ)"
        ws4.append([i, acc, x["sml"], x["time"].strftime("%H:%M:%S"), x["phone"], x["dur"],
                    f"Có - cuộc nhỡ lúc {x['miss']['time']:%H:%M:%S}" if x["miss"] else "Không (cuộc gọi không bị nhỡ)"])
        _body(ws4, 7, fill=red_fill if x["miss"] else None)
    if not troi_list:
        ws4.append(["", "Không có lượt trôi cuộc gọi trong khung giờ."])
    _widths(ws4, (6, 26, 10, 14, 18, 14, 30))

    # 4. SML cần kiểm tra (không online kéo dài trong giờ trực)
    ws5 = wb.create_sheet("SML cần kiểm tra")
    ws5.append([f"SML được quét trong queue nhưng KHÔNG ONLINE liên tục ≥ {fmt_dur(int(params['offline_alert_min']))} "
                f"trong giờ trực - ngày {day:%d/%m/%Y}"])
    ws5["A1"].font = Font(bold=True, size=12, color="9C5700")
    _header(ws5, ["STT", "Acc", "SML", "Ca trực", "Từ", "Đến", "Thời lượng không online", "Số lượt bị quét", "Ghi chú"])
    for i, r in enumerate(off_runs, start=1):
        ws5.append([i, r["acc"], r["sml"], r["shift"], r["from"].strftime("%H:%M"), r["to"].strftime("%H:%M"),
                    fmt_dur(r["minutes"]), r["rings"], "Cần check: quên bật điện thoại / nghỉ nhưng vẫn để SML trong queue?"])
        _body(ws5, 9, left_from=4)
    if not off_runs:
        ws5.append(["", "Không có SML nào cần kiểm tra."])
    _widths(ws5, (6, 16, 10, 34, 8, 8, 18, 12, 50))

    # 5. Lịch trực đã dùng (để đối chiếu)
    ws6 = wb.create_sheet("Lịch trực")
    _header(ws6, ["Acc", "SML", "Queue", "Giờ trực trong ngày", "Ghi chú"])
    by_acc = {s["acc"].lower(): s for s in staff}
    for acc in sorted(duty, key=lambda a: a.lower()):
        s = by_acc[acc]
        ws6.append([s["acc"], s["sml"], "+".join(s["queues"]),
                    "; ".join(f"{lab} ({fmt_hhmm(a)}-{fmt_hhmm(b)})" for a, b, lab in duty[acc]), ""])
        _body(ws6, 5, left_from=4)
    for s, reason in absent:
        ws6.append([s["acc"], s["sml"], "+".join(s["queues"]), "", f"Coi là nghỉ: {reason}"])
        _body(ws6, 5, left_from=4, fill=PatternFill("solid", start_color="EEEEEE", end_color="EEEEEE"))
    _widths(ws6, (16, 10, 12, 70, 50))

    # 6. So sánh tải
    ws2 = wb.create_sheet("So sánh tải")
    ws2.append(["Ngày", f"Tổng gọi ({rate.get('scope', 'nhánh 2')})", "Đáp ứng", "Chưa đáp ứng", "Nháy", "Tỷ lệ đáp ứng"])
    ws2.append([f"{day:%d/%m/%Y} (ngày kiểm tra)", rate["total"], rate["du"], rate["cdu"], rate["nhay"], fmt_rate(rate["rate"])])
    for cd, r in cmp_rates.items():
        ws2.append([f"{cd:%d/%m/%Y}", r["total"], r["du"], r["cdu"], r["nhay"], fmt_rate(r["rate"])])
    for cell in ws2[1]:
        cell.font = Font(bold=True)
    ws2.column_dimensions["A"].width = 24

    path = save_output_file(wb.save, os.path.join(get_output_dir(), f"Kiem_tra_TLDU_{day:%Y%m%d}.xlsx"),
                            lambda m: log_callback(f"[TLĐƯ] {m}"))
    log_callback(f"[TLĐƯ] [+] Đã lưu bảng chi tiết: {path}")
    return path
