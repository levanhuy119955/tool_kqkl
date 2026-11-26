"""
Task 2.3 Xếp lịch trực Phòng 1 (giao diện: main_roster_demo.py, mở từ card 2.3 của tool chính):
  - Thứ 7 + Chủ nhật của tuần đang xếp, ca trực Thứ 2-6 của tuần sau
  - Thứ 7: nhóm Tuần chẵn / Tuần lẻ (theo số tuần), đổi lịch chỉ với NV tuần kia và tự trả lượt tuần sau;
    ca trực chọn NGẪU NHIÊN trong danh sách NV của ca (chỉ người thuộc nhóm đi làm); nhóm việc lấy theo cấu hình
  - Chủ nhật: xoay vòng theo danh sách của ca (người làm tuần trước - đọc từ lịch CCS - nhường người kế tiếp)
  - Thứ 2-6: chọn ngẫu nhiên trong danh sách của ca, bỏ người nghỉ / đã có ca cùng ngày
  - Đầu ra: bảng nháp (sửa tay) -> ảnh Thứ 7 - CN gửi NV + Excel -> nhập ca trực lên CCS 'Tạo lịch làm việc'
    (chỉ THÊM, không xóa người đã có; ghi xong tool tự bấm 'Gửi thông báo tới Acs' từng tuần, chờ + thử lại)
"""
import os
import re
import time
import random
import datetime
import unicodedata

from app_config import read_config, update_config, get_output_dir, save_output_file, fallback_note

CFG_KEY = "roster_cfg"
SWAPS_KEY = "roster_swaps"          # [{"week": "2026-W41", "kind": "staff"/"lead", "off": acc nghỉ, "on": acc làm thay}]
WORK_ID = "439"                     # 'Nghe HTKT CKS - 439' trên trang Tạo lịch làm việc

GROUPS = [("nghe", "Nghe"), ("goi", "Gọi đi"), ("mail", "Mail"), ("chat", "Chat")]
GROUP_LABEL = dict(GROUPS)
DAY_KINDS = [("wd", "Thứ 2-6"), ("sat", "Thứ 7"), ("sun", "Chủ nhật"), ("hol", "Ngày lễ")]
DAY_LABEL = dict(DAY_KINDS)
# Loại ca: quyết định dải hiển thị trên ảnh + cách xếp thứ 7 (cả ngày = ca chiều)
KINDS = [("early", "Trực sớm"), ("am", "Sáng"), ("pm", "Chiều 13h-17h"), ("ca4", "Ca 4 (ca ngày từ 12h – giờ theo dòng ca CCS)"),
         ("evening", "Tối"), ("other", "Khác")]
KIND_LABEL = dict(KINDS)
PARITY_LABEL = {"chan": "Tuần chẵn", "le": "Tuần lẻ", "": "–"}
VN_WD = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"]

# 'Ca làm việc cho bộ chia việc' (#drdShift) - người dùng gửi mã HTML 07/10/2026; nút 'Lấy danh sách ca từ CCS' cập nhật lại
DIST_OPTIONS = [
    "BKP - NLV HC: 7h30 - 16h45", "Trực AP: Ca 1 CN (8h - 11h55). Trực AP: Ca 1 CN (13h - 15h55)", "Ca tối nhận PS",
    "BKP - NLV HC T7, CN: 7h30 - 11h45", "BKP - NLV HC sau sinh: 7h30 - 15h45", "BKP - NLV HC sau sinh 7h30 - 16h15",
    "BKP - Trực T7, CN: 7h30 - 15h15", "Ca HC KDOL 8h - 17h", "Trực AC: 17h-20h", "Nhận PS từ 21h - 8h ngày hôm sau",
    "Ca trực 9h30 - 18h30", "Ca trực 13h - 17h", "Trực AC: 17h-21h", "Trực AC: 17h - 18h30", "Trực AC: 7h30 - 11h30",
    "HC AP 8h00:11h55, 13h:16h55.", "Ca làm việc BDP sau sinh 9h-17h", "Trực AP Plus: 7h30:11h55. 13h00:16h25",
    "AP HC sau sinh: 8h30 - 11h55. AP HC sau sinh: 13h - 16h25", "Trực AP: 12h-16h, 17h-21h. Trực AP: 12h-16h, 17h-21h",
    "Ca làm việc BDP sau sinh 8h-16h30", "Ca làm việc NV duyệt RA BDP 18:00 - 23:59", "Ca làm việc BDP sau sinh T7 8h-11h30",
    "Trực kỹ thuật: 12h - 21h", "Trực kỹ thuật: 12h - 16h", "Ca nhận việc PT BKC - 7h45 - 8h29",
    "Trực kỹ thuật AP(T7): 12h - 20h", "Ca nhận việc KDOL 12h15 - 8h30", "Ca nhận việc full BDP 00:10 - 23:59",
    "Trực AP (Ca 5) T2-T6: 21h - 24h", "Trực AP (Ca 5) T7-CN: 20h-24h", "Trực AP (Ca 6): 0h-5h", "Trực AP (Ca 7): 5h-7h:55",
    "Trực kỹ thuật AP: 12h - 21h30", "Ca 6 (Từ thứ 2 - CN: 16h00 - 24h00)", "Ca BKC HC sau sinh 8h - 16h",
    "Ngày làm việc HC 8h00 - 16h45", "Ngày làm việc HC T7 8h00 - 11h45", "NLV Hành chính A T7: 7h30 - 16h",
    "NLV Hành chính A: 7h30 - 16h45", "Nghỉ cả ngày", "Ca làm thêm từ 7h30 - 21h30", "Ca sáng CTV 7h30-12h",
    "Ca làm việc BKC 8h - 21h30", "Ca HC 10h - 18h", "Ca 7h30 - 20h", "Ca 7h30 đến 18h30", "Gọi Bphone 7h15 đên 23h45",
    "Ca thêm tối B 7h30 - 20h", "NHC 8h-17h30", "NLV T7, CN: 8h00 - 15h15",
]
# Tên dòng ca trên bảng lịch CCS (đọc từ ảnh người dùng gửi); nút 'Lấy danh sách ca từ CCS' cập nhật lại
ROW_OPTIONS = [
    "Ca 3 Plus (7h30 - 16h30)", "Ca trực 9h30 - 18h30", "Ca trực 13h - 17h", "AC (Thứ 7: 7h30-11h30)",
    "Ca 6 (Từ thứ 2 - CN: 16h00 - 24h00)", "Ca 4 Bstore (Từ thứ 2 - 6: 12h - 21h00)", "AP HC sau sinh (8h30-16h30)",
    "Ca 4 (Từ thứ 2 - 6: 12h - 21h00)", "Ca 4 (Từ thứ 2 - 6: 12h - 21h30)", "Ca 4 (Thứ 7, CN: 12h - 20h)",
    "Ca 4 (Thứ 7: 12h - 16h)", "Trực kỹ thuật (CN: 08h - 16h)", "Ca 4 (Thứ 7: 16h - 20h)",
    "Ca 5 (Từ thứ 2 - 6: 21h00 - 24h)", "Ca 5 (Từ thứ 2 - 6: 21h30 - 24h)", "Ca 1 (24h - 5h)",
    "Ca 5 (Thứ 7, CN: 20h00 - 24h)", "Ca 2 (5h - 8h)", "Ca Bcall (Thứ 7, CN: 8h - 15h30)", "Bcall (CN: 8h - 12h00)",
    "Ca trưa (12h - 13h30)", "Trực kỹ thuật (Ngày lễ nghỉ: 08h - 17h30)", "Ca 3 (8h - 17h00)",
]

DEFAULT_LEADS = [{"acc": "HuyLV", "parity": "le"}, {"acc": "DatNVc", "parity": "chan"}]
SAT_AM_ID = "t7_hc_sang"            # ca 'Thứ 7 hành chính sáng 8h-12h' (không nhập CCS; số người 0 = cả nhóm đi làm)
NO_PUSH_DEFAULT = {SAT_AM_ID}
# Ca trực mặc định: (id, tên, ngày, loại, dòng ca CCS, ca bộ chia việc, số người). Ô trống = người dùng tự chọn
DEFAULT_SHIFTS = [
    (SAT_AM_ID, "Thứ 7 hành chính sáng (8h-12h)", "sat", "am", "", "", 0),
    ("t7_som", "Trực sớm Thứ 7 (7h30-11h30)", "sat", "early", "AC (Thứ 7: 7h30-11h30)", "", 1),
    ("t7_chieu", "Chiều Thứ 7 (13h-17h)", "sat", "pm", "Ca trực 13h - 17h", "Ca trực 13h - 17h", 2),
    ("t7_ca4", "Ca 4 Thứ 7 (12h-20h)", "sat", "ca4", "Ca 4 (Thứ 7, CN: 12h - 20h)", "Trực kỹ thuật AP(T7): 12h - 20h", 1),
    ("cn_sang", "Chủ nhật trực kỹ thuật (8h-16h)", "sun", "am", "Trực kỹ thuật (CN: 08h - 16h)", "Ca BKC HC sau sinh 8h - 16h", 1),
    ("cn_chieu", "Chủ nhật 12h-20h", "sun", "ca4", "Ca 4 (Thứ 7, CN: 12h - 20h)", "Trực kỹ thuật AP(T7): 12h - 20h", 1),
    ("cn_toi", "Chủ nhật tối (20h-24h)", "sun", "evening", "Ca 5 (Thứ 7, CN: 20h00 - 24h)", "Trực AP (Ca 5) T7-CN: 20h-24h", 0),
    ("t26_som", "Trực sớm Thứ 2-6 (Ca 3 Plus)", "wd", "early", "Ca 3 Plus (7h30 - 16h30)", "", 1),
    ("t26_ca4", "Ca 4 Thứ 2-6 (12h-21h)", "wd", "ca4", "Ca 4 (Từ thứ 2 - 6: 12h - 21h00)", "Trực kỹ thuật: 12h - 21h", 1),
    ("t26_lech", "Ca trực 9h30-18h30", "wd", "other", "Ca trực 9h30 - 18h30", "Ca trực 9h30 - 18h30", 0),
    ("t26_ca5", "Ca 5 Thứ 2-6 (21h-24h)", "wd", "evening", "Ca 5 (Từ thứ 2 - 6: 21h00 - 24h)", "Trực AP (Ca 5) T2-T6: 21h - 24h", 0),
    ("t26_ca6", "Ca 6 (16h-24h)", "wd", "evening", "Ca 6 (Từ thứ 2 - CN: 16h00 - 24h00)", "Ca 6 (Từ thứ 2 - CN: 16h00 - 24h00)", 0),
    # Ngày lễ (mọi thứ trong tuần, kể cả T7 / CN): số người từng ngày lấy từ file kế hoạch trực lễ (Ca 1 / Ca 2 của Phòng 1)
    ("le_ca3", "Ngày lễ - Ca 3 (8h-17h)", "hol", "other", "Ca 3 (8h - 17h00)", "", 0),
    ("le_ca4", "Ngày lễ - Ca 4 (12h-21h)", "hol", "ca4", "Ca 4 (Từ thứ 2 - 6: 12h - 21h00)", "Trực kỹ thuật: 12h - 21h", 0),
]
HOL_CA1_ID, HOL_CA2_ID = "le_ca3", "le_ca4"     # 'Ca 1' / 'Ca 2' trong file kế hoạch trực lễ


# Số người kiêm Chat / Mail mặc định theo ca (Thứ 7 sáng: 1 chat + 1 mail; chiều: 1 chat, không xử lý mail)
DEFAULT_EXTRAS = {SAT_AM_ID: (1, 1), "t7_chieu": (1, 0)}


def _default_shift(t) -> dict:
    i, n, d, k, r, s, c = t
    chat, mail = DEFAULT_EXTRAS.get(i, (0, 0))
    return {"id": i, "name": n, "days": d, "kind": k, "ccs_row": r, "ccs_dist": s, "count": c, "staff": [],
            "push": i not in NO_PUSH_DEFAULT, "chat_count": chat, "mail_count": mail}


# ==================== CẤU HÌNH ====================
def _default_staff() -> list:
    # Bản sao danh sách chung (không ghi đè danh sách NV mà Task 7 / 7.1 có thể đang dùng)
    from task_ra_soat_log_nkxl import global_ext_map
    return [{"acc": acc, "name": "", "parity": "", "groups": ["nghe"]} for acc in global_ext_map()]


def default_cfg() -> dict:
    return {
        "staff": _default_staff(),
        "leads": [dict(x) for x in DEFAULT_LEADS],
        "shifts": [_default_shift(t) for t in DEFAULT_SHIFTS],
        "dist_options": list(DIST_OPTIONS),
        "row_options": list(ROW_OPTIONS),
        "anchor": dict(DEFAULT_ANCHOR),
    }


def _int0(v) -> int:
    try:
        return max(0, int(v))
    except (TypeError, ValueError):
        return 0


def clean_cfg(raw) -> dict:
    base = default_cfg() if not isinstance(raw, dict) else None
    if base:
        return base
    staff, seen = [], set()
    for s in raw.get("staff") or []:
        acc = str((s or {}).get("acc", "")).strip()
        if acc and acc.lower() not in seen:
            seen.add(acc.lower())
            staff.append({"acc": acc, "name": str(s.get("name", "")).strip(),
                          "parity": s.get("parity") if s.get("parity") in ("chan", "le") else "",
                          "groups": [g for g, _ in GROUPS if g in (s.get("groups") or [])]})
    leads = [{"acc": str(x.get("acc", "")).strip(), "parity": x.get("parity") if x.get("parity") in ("chan", "le") else ""}
             for x in raw.get("leads") or [] if str((x or {}).get("acc", "")).strip()]
    shifts, ids = [], set()
    for x in raw.get("shifts") or []:
        sid = str((x or {}).get("id", "")).strip()
        if not sid or sid in ids:
            continue
        ids.add(sid)
        try:
            count = max(0, int(x.get("count", 0)))
        except (TypeError, ValueError):
            count = 0
        if sid == "t7_chieu" and str(x.get("name", "")).strip() == "Cả ngày Thứ 7 (chiều 13h-17h)":
            x = dict(x, name="Chiều Thứ 7 (13h-17h)")      # tên mặc định cũ dễ hiểu nhầm -> đổi
        shifts.append({"id": sid, "name": str(x.get("name", "")).strip() or sid,
                       "days": x.get("days") if x.get("days") in DAY_LABEL else "wd",
                       "kind": x.get("kind") if x.get("kind") in KIND_LABEL else "other",
                       "ccs_row": str(x.get("ccs_row", "")).strip(), "ccs_dist": str(x.get("ccs_dist", "")).strip(),
                       "count": count, "staff": [str(a).strip() for a in x.get("staff") or [] if str(a).strip()],
                       "push": bool(x.get("push", sid not in NO_PUSH_DEFAULT)),
                       "chat_count": _int0(x.get("chat_count", DEFAULT_EXTRAS.get(sid, (0, 0))[0])),
                       "mail_count": _int0(x.get("mail_count", DEFAULT_EXTRAS.get(sid, (0, 0))[1]))})
        shifts[-1]["kind"] = kind_from_hours(shifts[-1], shifts[-1]["kind"])     # loại ca theo giờ, không theo ô chọn
    if SAT_AM_ID not in ids:            # cấu hình cũ chưa có ca hành chính sáng thứ 7 -> thêm vào đầu
        shifts.insert(0, _default_shift(DEFAULT_SHIFTS[0]))
    for t in DEFAULT_SHIFTS:            # cấu hình cũ chưa có 2 ca ngày lễ -> thêm vào cuối
        if t[0] in (HOL_CA1_ID, HOL_CA2_ID) and t[0] not in ids:
            shifts.append(_default_shift(t))
    anchor = raw.get("anchor") if isinstance(raw.get("anchor"), dict) else dict(DEFAULT_ANCHOR)
    try:
        datetime.date.fromisoformat(anchor.get("date", ""))
        if anchor.get("parity") not in ("chan", "le"):
            raise ValueError
    except (TypeError, ValueError):
        anchor = dict(DEFAULT_ANCHOR)
    return {"staff": staff, "leads": leads, "shifts": shifts, "anchor": {"date": anchor["date"], "parity": anchor["parity"]},
            "dist_options": tidy_options(raw.get("dist_options") or DIST_OPTIONS),
            "row_options": tidy_options(raw.get("row_options") or ROW_OPTIONS)}


def load_cfg() -> dict:
    return clean_cfg(read_config().get(CFG_KEY))


def save_cfg(cfg: dict):
    update_config({CFG_KEY: clean_cfg(cfg)})


def load_swaps() -> list:
    raw = read_config().get(SWAPS_KEY)
    return [x for x in raw if isinstance(x, dict) and x.get("week") and x.get("off") and x.get("on")] if isinstance(raw, list) else []


LEAVE_KEY = "roster_leave"          # {date_iso: [acc]} - nghỉ phép khai báo trong tool


def save_swaps(swaps: list):
    update_config({SWAPS_KEY: sorted(swaps, key=lambda x: x["week"])[-120:]})


def sat_of_week(key: str) -> datetime.date:
    """'2026-W41' -> Thứ 7 của tuần đó"""
    y, w = key.split("-W")
    return datetime.date.fromisocalendar(int(y), int(w), 6)


def load_leave() -> dict:
    raw = read_config().get(LEAVE_KEY)
    return {k: [str(a) for a in v] for k, v in raw.items() if isinstance(v, list)} if isinstance(raw, dict) else {}


def save_leave(leave: dict):
    cutoff = (datetime.date.today() - datetime.timedelta(days=60)).isoformat()
    update_config({LEAVE_KEY: {k: v for k, v in leave.items() if k >= cutoff and v}})


def save_week_swaps(week_key: str, swaps: list):
    """Thay các khai báo đổi lịch của 1 tuần (giữ của các tuần khác, bỏ bớt các tuần quá cũ)"""
    keep = [x for x in load_swaps() if x["week"] != week_key]
    keep = sorted(keep, key=lambda x: x["week"])[-60:]
    update_config({SWAPS_KEY: keep + [dict(x, week=week_key) for x in swaps]})


# ==================== TIỆN ÍCH ====================
def norm(s) -> str:
    """So khớp tên ca: không phân biệt hoa thường, dấu cách thừa, dấu gạch '-' '–' '—'"""
    s = unicodedata.normalize("NFC", str(s or "")).lower()
    s = re.sub(r"[–—]", "-", s)
    s = re.sub(r"\s*([-:,.()])\s*", r"\1", s)
    return re.sub(r"\s+", " ", s).strip()


# Dòng không phải ca lọt vào bảng 'Tạo lịch làm việc' (ghi chú đăng ký làm thêm, thanh công cụ khung soạn thảo)
_JUNK_ROW_RE = re.compile(r"^(thông tin đăng ký|font name)", re.I)


def _natural_key(s):
    """Sắp xếp theo tên mà số đúng thứ tự: Ca 1, Ca 2, Ca 3, Ca 3 Plus, Ca 4 ... Ca 10"""
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", norm(s))]


def tidy_options(options) -> list:
    """Danh sách lựa chọn: bỏ trống / trùng / dòng rác, sắp xếp theo tên"""
    out, seen = [], set()
    for o in options or []:
        o = str(o).strip()
        if o and not _JUNK_ROW_RE.match(o) and norm(o) not in seen:
            seen.add(norm(o))
            out.append(o)
    return sorted(out, key=_natural_key)


def match_option(want: str, options: list) -> str:
    """Khớp đúng (sau chuẩn hóa) -> khớp 'chứa' duy nhất -> lỗi kèm danh sách"""
    w = norm(want)
    if not w:
        raise ValueError("chưa cấu hình")
    exact = [o for o in options if norm(o) == w]
    if exact:
        return exact[0]
    part = [o for o in options if w in norm(o)]
    if len(part) == 1:
        return part[0]
    if not part:
        raise ValueError(f"không có lựa chọn nào khớp '{want}'")
    raise ValueError(f"'{want}' khớp nhiều lựa chọn: " + " | ".join(part[:6]))


def week_key(d: datetime.date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


# Luân phiên Thứ 7 tính theo MỐC, đổi nhóm đều đặn mỗi tuần (không theo số tuần chẵn / lẻ thuần túy):
# năm có 53 tuần (vd 2026) thì tuần 53 và tuần 1 năm sau đều là số lẻ -> nếu theo số tuần sẽ có 1 nhóm làm 2 tuần liền
DEFAULT_ANCHOR = {"date": "2026-10-03", "parity": "chan"}      # Thứ 7 03/10/2026 (tuần 40) là nhóm Tuần chẵn


def _sat_of(d: datetime.date) -> datetime.date:
    return d + datetime.timedelta(days=5 - d.weekday())


def parity_of(d: datetime.date, cfg: dict = None) -> str:
    """Nhóm đi làm Thứ 7 của tuần chứa ngày d: 'chan' / 'le' - xen kẽ đều từ mốc (vượt qua năm mới vẫn đúng)"""
    anc = (cfg or {}).get("anchor") or DEFAULT_ANCHOR
    try:
        a = datetime.date.fromisoformat(anc["date"])
        p = anc["parity"] if anc.get("parity") in ("chan", "le") else "chan"
    except (KeyError, TypeError, ValueError):
        a, p = datetime.date.fromisoformat(DEFAULT_ANCHOR["date"]), DEFAULT_ANCHOR["parity"]
    k = ((_sat_of(d) - _sat_of(a)).days // 7) % 2
    return p if k == 0 else ("le" if p == "chan" else "chan")


def plan_dates(base: datetime.date) -> dict:
    """Ngày bất kỳ trong tuần đang xếp -> Thứ 7, CN của tuần đó + Thứ 2-6 tuần sau"""
    monday = base - datetime.timedelta(days=base.weekday())
    sat, sun = monday + datetime.timedelta(days=5), monday + datetime.timedelta(days=6)
    wd = [monday + datetime.timedelta(days=7 + i) for i in range(5)]
    return {"sat": sat, "sun": sun, "wd": wd, "all": [sat, sun] + wd}


def day_kind(d: datetime.date) -> str:
    return {5: "sat", 6: "sun"}.get(d.weekday(), "wd")


def fmt_day(d: datetime.date) -> str:
    return f"{VN_WD[d.weekday()]} {d:%d/%m}"


def primary_group(groups: list) -> str:
    """Dòng chính trên ảnh: Nghe > Gọi đi > Mail > Chat; Mail / Chat còn lại thành nhãn '+ mail' / '+ chat'"""
    for g in ("nghe", "goi", "mail", "chat"):
        if g in groups:
            return g
    return "nghe"


def extra_groups(groups: list) -> list:
    p = primary_group(groups)
    return [g for g in ("mail", "chat") if g in groups and g != p]


# ==================== NHÓM THỨ 7, PHỤ TRÁCH, ĐỔI LỊCH ====================
def parse_swaps(text: str, cfg: dict, sat: datetime.date) -> tuple:
    """
    Mỗi dòng 'A > B' = A (đến lượt tuần này) nghỉ, B (tuần kia) làm thay; 'PT: A > B' cho người phụ trách.
    Trả về (danh sách đổi lịch, lỗi)
    """
    par = parity_of(sat, cfg)
    by_acc = {s["acc"].lower(): s for s in cfg["staff"]}
    leads = {x["acc"].lower(): x for x in cfg["leads"]}
    out, errs = [], []
    for ln in (text or "").splitlines():
        if not ln.strip():
            continue
        kind = "staff"
        body = ln.strip()
        if re.match(r"^\s*PT\s*:", body, re.I):
            kind, body = "lead", body.split(":", 1)[1]
        m = re.match(r"^\s*([\w.]+)\s*(?:>|->|⇄|=>)\s*([\w.]+)\s*$", body)
        if not m:
            errs.append(f"'{ln.strip()}': sai dạng (đúng: 'A > B' hoặc 'PT: A > B')")
            continue
        a, b = m.group(1), m.group(2)
        pool = leads if kind == "lead" else by_acc
        if a.lower() not in pool or b.lower() not in pool:
            errs.append(f"'{ln.strip()}': acc không có trong danh sách {'phụ trách' if kind == 'lead' else 'NV'}")
            continue
        if pool[a.lower()]["parity"] != par or pool[b.lower()]["parity"] == par:
            errs.append(f"'{ln.strip()}': {a} phải thuộc {PARITY_LABEL[par]} (đến lượt tuần này) và {b} thuộc tuần kia")
            continue
        out.append({"kind": kind, "off": pool[a.lower()]["acc"], "on": pool[b.lower()]["acc"]})
    return out, errs


def _apply_swaps(members: list, kind: str, swaps: list, sat: datetime.date) -> tuple:
    """Áp đổi lịch tuần này + trả lượt của đổi lịch tuần trước -> (danh sách, ghi chú {acc: 'thay X'})"""
    wk, prev = week_key(sat), week_key(sat - datetime.timedelta(days=7))
    out, notes = list(members), {}
    low = lambda lst: [x.lower() for x in lst]
    for sw in swaps:
        if sw.get("kind", "staff") != kind:
            continue
        if sw["week"] == wk:            # tuần này: 'off' nghỉ, 'on' làm thay
            if sw["off"].lower() in low(out):
                out = [x for x in out if x.lower() != sw["off"].lower()]
            if sw["on"].lower() not in low(out):
                out.append(sw["on"])
            notes[sw["on"].lower()] = f"thay {sw['off']}"
        elif sw["week"] == prev:        # tuần trước đã đổi -> tuần này trả lượt: 'on' nghỉ, 'off' làm thay
            if sw["on"].lower() in low(out):
                out = [x for x in out if x.lower() != sw["on"].lower()]
            if sw["off"].lower() not in low(out):
                out.append(sw["off"])
            notes[sw["off"].lower()] = f"thay {sw['on']} (trả lượt tuần trước)"
    return out, notes


def sat_group(cfg: dict, swaps: list, sat: datetime.date) -> tuple:
    par = parity_of(sat, cfg)
    return _apply_swaps([s["acc"] for s in cfg["staff"] if s["parity"] == par], "staff", swaps, sat)


def sat_lead(cfg: dict, swaps: list, sat: datetime.date) -> tuple:
    par = parity_of(sat, cfg)
    leads, notes = _apply_swaps([x["acc"] for x in cfg["leads"] if x["parity"] == par], "lead", swaps, sat)
    lead = leads[0] if leads else ""
    return lead, notes.get(lead.lower(), "")


# ==================== XẾP LỊCH ====================
def shift_counts(cfg: dict, shift: dict, history: dict, done: dict, since: datetime.date) -> dict:
    """Số lượt mỗi người đã làm 1 ca từ ngày 'since': ca có nhập CCS đếm theo lịch CCS (dòng ca), ca không nhập CCS
    (hành chính sáng...) đếm theo các bản nháp đã chốt. -> {acc_lower: số lượt}"""
    out = {}
    if shift.get("push", True) and shift["ccs_row"]:
        for d_iso, rows in (history or {}).items():
            if d_iso < since.isoformat() or day_kind(datetime.date.fromisoformat(d_iso)) != shift["days"]:
                continue
            for label, accs in rows.items():
                if norm(label) == norm(shift["ccs_row"]):
                    for a in accs:
                        out[a.lower()] = out.get(a.lower(), 0) + 1
    else:
        for d_iso, cells in (done or {}).items():
            if d_iso >= since.isoformat():
                for a in cells.get(shift["id"], []):
                    out[a.lower()] = out.get(a.lower(), 0) + 1
    return out


def fair_sample(rng, pool: list, n: int, counts: dict) -> list:
    """Chọn ngẫu nhiên n người, người làm ca này ÍT hơn gần đây dễ được chọn hơn (trọng số 1 / (1 + số lượt))"""
    if n >= len(pool):
        return list(pool)
    keyed = [(rng.random() ** (1 + counts.get(a.lower(), 0)), a) for a in pool]
    return [a for _, a in sorted(keyed, reverse=True)[:n]]


DONE_KEY = "roster_done"            # bản nháp đã chốt {date_iso: {shift_id: [acc]}} - để cân đối các lần xếp sau


def load_done() -> dict:
    raw = read_config().get(DONE_KEY)
    return raw if isinstance(raw, dict) else {}


def save_done(cells: dict, work: dict = None, boost_dates=()):
    """Lưu bản nháp đã chốt (ghi đè các ngày của bản nháp này, giữ ~13 tháng). work: phân việc T7 / CN từng người trong
    từng ca -> lưu ở khóa '_work' {shift_id: {acc: việc chính}} của từng ngày (task 2.1 đếm NV Nghe / NV Gọi)"""
    done = load_done()
    strip = lambda rec: {k: v for k, v in (rec or {}).items() if k != "_at"}
    before = {d: repr(strip(done.get(d))) for d, _ in cells}
    for (d_iso, sid), accs in cells.items():
        done.setdefault(d_iso, {})[sid] = list(accs)
    if work is not None:
        by_day = {}
        for (d_iso, sid), accs in cells.items():
            for a in accs:
                w = work.get(work_key(a, d_iso, sid))
                if w:
                    by_day.setdefault(d_iso, {}).setdefault(sid, {})[a] = {"primary": w["primary"], "extras": list(w["extras"])}
        for d_iso in {d for d, _ in cells}:
            if d_iso in by_day:
                done[d_iso]["_work"] = by_day[d_iso]
            else:
                done[d_iso].pop("_work", None)
    now = datetime.datetime.now().strftime("%H:%M %d/%m/%Y")
    for d_iso in {d for d, _ in cells}:
        if d_iso in boost_dates:
            done[d_iso]["_boost"] = True
        else:
            done[d_iso].pop("_boost", None)
        # chốt lại y nguyên -> giữ lúc chốt cũ: không mất mốc 'đã Nhập lên CCS sau lần chốt' của Rà soát (anh HuyLV 11/11)
        if not done[d_iso].get("_at") or repr(strip(done[d_iso])) != before[d_iso]:
            done[d_iso]["_at"] = now                # lúc chốt (hiện khi mở lại)
    # Giữ ~13 tháng: lịch trực lễ cần so với đợt lễ cùng kỳ năm trước (vd Tết năm ngoái) khi cân đối
    cutoff = (datetime.date.today() - datetime.timedelta(days=400)).isoformat()
    update_config({DONE_KEY: {k: v for k, v in done.items() if k >= cutoff}})


def schedule(cfg: dict, swaps: list, base: datetime.date, leave: dict, counts: dict, history: dict,
             holidays: list = None, rng=None, done: dict = None, weeks: int = 4, boost: bool = False) -> dict:
    """
    leave: {date_iso: set(acc_lower)}; counts: {shift_id: số người}; history: {date_iso: {nhãn dòng CCS: [acc]}} các tuần
    trước (có thể rỗng); done: các bản nháp đã chốt (cân đối ca Thứ 7 trong 'weeks' tuần gần đây).
    boost: Tăng cường cả bộ phận Thứ 7 này - nhóm tuần này: trực sớm / Ca 4 / tối / khác như thường, còn lại TẤT CẢ vào ca
    Chiều (làm cả ngày, người trực sớm mặc định không làm chiều); nhóm nghỉ tuần này: chỉ đi buổi sáng (ca hành chính sáng,
    không nhập CCS); phụ trách không xếp.
    Trả về bản nháp {"cells": {(date_iso, shift_id): [acc]}, "warnings", "lead", ...}
    """
    import task_kiem_tra_tldu as tl
    rng = rng or random.Random()
    holidays = tl.load_holidays() if holidays is None else holidays
    dates = plan_dates(base)
    sat, sun = dates["sat"], dates["sun"]
    by_low = {s["acc"].lower(): s["acc"] for s in cfg["staff"]}
    cells, warnings = {}, []
    assigned = {}                       # date_iso -> set(acc_lower)

    def _free(d, accs):
        off = leave.get(d.isoformat(), set())
        taken = assigned.setdefault(d.isoformat(), set())
        return [a for a in accs if a.lower() not in off and a.lower() not in taken]

    def _put(d, shift, people):
        cells[(d.isoformat(), shift["id"])] = list(people)
        assigned.setdefault(d.isoformat(), set()).update(a.lower() for a in people)

    def _need(shift):
        return max(0, int(counts.get(shift["id"], shift["count"])))

    # ---- Thứ 7: nhóm đi làm (đã tính đổi lịch, KHÔNG gồm người phụ trách) ----
    #   1. Ưu tiên xếp đủ số người các ca trực: trực sớm 7h30-11h30 -> Ca 4 / tối / ca khác -> Chiều 13h-17h
    #      (mỗi người 1 ca; chọn trong danh sách ca ∩ nhóm đi làm)
    #   2. Hành chính sáng = tất cả người còn lại (người trực sớm cũng tính vào số người buổi sáng)
    #   3. Hành chính sáng còn thiếu so với số cấu hình -> lấy thêm người ca Chiều làm thêm buổi sáng (thành cả ngày);
    #      lấy hết ca Chiều mà vẫn thiếu -> cảnh báo. Người Ca 4 / ca tối không bị lấy thêm.
    #   Chọn ngẫu nhiên cân đối: ai làm ca đó ít hơn trong 'weeks' tuần gần đây (lịch CCS + bản nháp đã chốt) dễ được chọn hơn
    n_warn0 = len(warnings)
    group, swap_notes = sat_group(cfg, swaps, sat)
    lead, lead_note = sat_lead(cfg, swaps, sat)
    lead_low = {x["acc"].lower() for x in cfg["leads"]}
    group = [a for a in group if a.lower() not in lead_low]
    group_low = {a.lower() for a in group}
    sat_shifts = [s for s in cfg["shifts"] if s["days"] == "sat"]
    since = base - datetime.timedelta(weeks=max(1, int(weeks)))

    def _pick(shift, pool, need):
        pick = fair_sample(rng, pool, need, shift_counts(cfg, shift, history, done, since))
        if len(pick) < need:
            warnings.append(f"{fmt_day(sat)} - {shift['name']}: cần {need}, chỉ có {len(pick)} người phù hợp "
                            "(trong danh sách ca + thuộc nhóm đi làm + không nghỉ) - bổ sung NV vào cấu hình hoặc sửa tay.")
        return pick

    prio = {"early": 0, "ca4": 1, "evening": 1, "other": 1, "pm": 2}
    for shift in sorted((s for s in sat_shifts if s["kind"] in prio), key=lambda s: prio[s["kind"]]):
        if boost and shift["kind"] == "pm":
            continue                                          # tăng cường: ca Chiều nhận tất cả người còn lại (bên dưới)
        need = _need(shift)
        if need:
            _put(sat, shift, _pick(shift, _free(sat, [a for a in shift["staff"] if a.lower() in group_low]), need))
    early_people = [a for s in sat_shifts if s["kind"] == "early" for a in cells.get((sat.isoformat(), s["id"]), [])]
    rest = _free(sat, group)                                  # chưa có ca nào -> làm hành chính sáng
    boost_people = []
    if boost:
        pm_shift = next((s for s in sat_shifts if s["kind"] == "pm"), None)
        if pm_shift:
            cells[(sat.isoformat(), pm_shift["id"])] = list(rest)     # cả ngày: sáng + chiều (ô sáng gán bên dưới)
        else:
            warnings.append("Tăng cường cả bộ phận: chưa có ca loại 'Chiều 13h-17h' cho Thứ 7 ở tab Ca trực -> không xếp được ca chiều.")
        off = leave.get(sat.isoformat(), set())
        boost_people = [s["acc"] for s in cfg["staff"] if s["parity"] in ("chan", "le") and s["acc"].lower() not in group_low
                        and s["acc"].lower() not in lead_low and s["acc"].lower() not in off]
        warnings.append(f"Tăng cường cả bộ phận Thứ 7 {sat:%d/%m}: {len(rest)} người nhóm tuần này vào ca Chiều (cả ngày, nhập CCS); "
                        f"{len(boost_people)} người nhóm nghỉ đi buổi sáng (không nhập CCS, nhãn 'tăng cường' trên ảnh). "
                        "Ai xin không tăng cường thì bỏ ra ở tab Kéo thả.")
    for shift in (s for s in sat_shifts if s["kind"] == "am" and s["id"] != SAT_AM_ID):   # ca sáng tự thêm khác
        need = _need(shift)
        if need:
            got = _pick(shift, [a for a in shift["staff"] if a in rest], need)
            _put(sat, shift, got)
            rest = [a for a in rest if a not in got]
    morning = early_people + rest
    am_shift = next((s for s in sat_shifts if s["id"] == SAT_AM_ID), None)
    am_need = _need(am_shift) if am_shift else 0
    if boost:
        am_need = 0                                           # cả 2 nhóm đi sáng -> không cần lấy thêm người ca Chiều
    if am_need > len(morning):
        pm_people = [a for s in sat_shifts if s["kind"] == "pm" for a in cells.get((sat.isoformat(), s["id"]), [])
                     if a not in morning]
        counts_am = shift_counts(cfg, am_shift, history, done, since) if am_shift else {}
        borrow = fair_sample(rng, pm_people, am_need - len(morning), counts_am)
        morning += borrow
        if am_need > len(morning):
            warnings.append(f"{fmt_day(sat)} - hành chính sáng: cần {am_need}, đã lấy thêm toàn bộ người ca Chiều mà vẫn chỉ có "
                            f"{len(morning)} người - cấu hình lại số người / thêm NV vào nhóm rồi xếp lại, hoặc sửa tay.")
    order_g = {a.lower(): i for i, a in enumerate(group)}
    morning.sort(key=lambda a: order_g.get(a.lower(), 999))   # giữ thứ tự danh sách nhóm cho dễ nhìn
    morning += boost_people                                   # nhóm nghỉ tăng cường đứng sau
    cells[(sat.isoformat(), SAT_AM_ID)] = morning
    assigned.setdefault(sat.isoformat(), set()).update(a.lower() for a in morning)
    if tl.is_holiday(sat, holidays):    # Thứ 7 là ngày lễ -> không xếp lịch Thứ 7 thường, xếp ở tab 'Lịch trực Lễ'
        for k in [k for k in cells if k[0] == sat.isoformat()]:
            del cells[k]
        assigned[sat.isoformat()] = set()
        del warnings[n_warn0:]
        warnings.append(f"{fmt_day(sat)} là ngày lễ (danh sách ngày lễ của task 2.2) - không xếp lịch Thứ 7 thường, "
                        "xếp ở tab 'Lịch trực Lễ'.")

    # ---- Chủ nhật: xoay vòng, người làm tuần trước nhường người kế tiếp ----
    last_sun = (history or {}).get((sun - datetime.timedelta(days=7)).isoformat())
    sun_holiday = tl.is_holiday(sun, holidays)
    if sun_holiday:
        warnings.append(f"{fmt_day(sun)} là ngày lễ (danh sách ngày lễ của task 2.2) - không xếp lịch Chủ nhật thường, "
                        "xếp ở tab 'Lịch trực Lễ'.")
    for shift in (s for s in cfg["shifts"] if s["days"] == "sun" and not sun_holiday):
        need = _need(shift)
        if not need:
            continue
        lst = shift["staff"]
        if not lst:
            warnings.append(f"{fmt_day(sun)} - {shift['name']}: chưa có NV trong danh sách ca.")
            continue
        last = []
        if last_sun is not None and shift["ccs_row"]:
            for label, accs in last_sun.items():
                if norm(label) == norm(shift["ccs_row"]):
                    last += [a.lower() for a in accs]
        elif history is None or last_sun is None:
            warnings.append(f"{fmt_day(sun)} - {shift['name']}: không có lịch CCS tuần trước -> xếp từ đầu danh sách.")
        idx = max((i for i, a in enumerate(lst) if a.lower() in last), default=-1)
        rotated = lst[idx + 1:] + lst[:idx + 1]
        cands = _free(sun, rotated)
        pick = [a for a in cands if a.lower() not in last][:need]
        if len(pick) < need:            # danh sách lẻ / thiếu người -> có người làm 2 tuần liền
            pick += [a for a in cands if a not in pick][:need - len(pick)]
        if len(pick) < need:
            warnings.append(f"{fmt_day(sun)} - {shift['name']}: cần {need}, chỉ có {len(pick)} người.")
        _put(sun, shift, pick)

    # ---- Thứ 2-6 tuần sau: ngẫu nhiên trong danh sách ca ----
    for d in dates["wd"]:
        if tl.is_holiday(d, holidays):
            warnings.append(f"{fmt_day(d)} là ngày lễ (theo danh sách ngày lễ của task 2.2) - không xếp ca thứ 2-6, "
                            "xếp ở tab 'Lịch trực Lễ'.")
            continue
        for shift in (s for s in cfg["shifts"] if s["days"] == "wd"):
            need = _need(shift)
            if not need:
                continue
            cands = _free(d, shift["staff"])
            pick = rng.sample(cands, min(need, len(cands)))
            if len(pick) < need:
                warnings.append(f"{fmt_day(d)} - {shift['name']}: cần {need}, chỉ có {len(pick)} người.")
            _put(d, shift, pick)

    unknown = sorted({a for accs in cells.values() for a in accs if a.lower() not in by_low})
    if unknown:
        warnings.append("Có acc không thuộc danh sách NV Phòng 1: " + ", ".join(unknown))
    return {"dates": dates, "cells": cells, "warnings": warnings, "group": group, "swap_notes": swap_notes,
            "lead": lead, "lead_note": lead_note, "parity": parity_of(sat, cfg), "boost": bool(boost)}


def history_stats(cfg: dict, history: dict) -> list:
    """Số lượt mỗi NV làm từng ca (theo dòng CCS của ca) trong các tuần đã đọc -> [(acc, {tên ca: số lượt})]"""
    out = []
    for s in cfg["staff"]:
        row = {}
        for shift in cfg["shifts"]:
            if not shift["ccs_row"]:
                continue
            n = 0
            for d_iso, rows in (history or {}).items():
                if day_kind(datetime.date.fromisoformat(d_iso)) != shift["days"]:
                    continue
                for label, accs in rows.items():
                    if norm(label) == norm(shift["ccs_row"]) and s["acc"].lower() in (a.lower() for a in accs):
                        n += 1
            if n:
                row[shift["name"]] = n
        out.append((s["acc"], row))
    return out


# ==================== ĐỀ XUẤT SỐ NGƯỜI THỨ 7 (từ số liệu các Thứ 7 trước) ====================
CALL_CACHE_KEY = "roster_sat_calls"   # {date_iso: {"Sáng": {"total","cdu","nhay","du","unknown"}, "Chiều": {...}}} - MySQL
def target_rate() -> float:
    """Tỷ lệ đáp ứng tối thiểu (0..1) = ngưỡng dùng chung của tool (card 2.2 > ⚙ Cài đặt > Nâng cao; mặc định 95%)"""
    import task_kiem_tra_tldu as tl
    return tl.rate_threshold() / 100.0
BASE_WEEKS = 3                        # số Thứ 7 NGÀY THƯỜNG gần nhất làm nền dự báo số cuộc
CAP_WEEKS = 3                         # số Thứ 7 gần nhất (có NV Nghe trên sheet) để tính năng lực 1 NV
LOOKBACK_WEEKS = 52                   # tìm các Thứ 7 tải cao cũ (cùng loại) để tính mức tăng
DEADLINE_WINDOW = 4                   # hạn kê khai rơi trong vòng 4 ngày sau Thứ 7 (CN -> Thứ 4) = Thứ 7 sát hạn


def sat_special(sat: datetime.date, holidays=None, invoice_days=None) -> dict:
    """Thứ 7 tải cao -> {loại: mô tả}: sát hạn kê khai tháng / quý / quyết toán năm (hạn đã lùi sang ngày làm việc nếu rơi
    vào ngày nghỉ, nằm trong DEADLINE_WINDOW ngày sau Thứ 7), cuối tháng (Thứ 7 nằm trong 'invoice_days' ngày cuối tháng
    như task 2.2). Ngày thường -> {}"""
    import calendar
    import task_kiem_tra_tldu as tl
    holidays = tl.load_holidays() if holidays is None else holidays
    if invoice_days is None:
        invoice_days = int(tl.load_params()["invoice_days"])
    out = {}

    def _near(due):
        d = tl.next_working_day(due, holidays)
        return (0 < (d - sat).days <= DEADLINE_WINDOW), d

    later = sat + datetime.timedelta(days=DEADLINE_WINDOW)
    for y, m in sorted({(sat.year, sat.month), (later.year, later.month)}):
        ok, d = _near(datetime.date(y, m, 20))
        if ok:
            out["thang"] = f"sát hạn kê khai tháng ({VN_WD[d.weekday()]} {d:%d/%m})"
        if m in (1, 4, 7, 10):
            due = datetime.date(y, m, calendar.monthrange(y, m)[1])
            ok, d = _near(due)
            if ok:
                out["quy"] = f"sát hạn kê khai quý ({due:%d/%m}" + (f", lùi sang {VN_WD[d.weekday()]} {d:%d/%m})" if d != due else ")")
        if m == 3:
            ok, d = _near(datetime.date(y, 3, 31))
            if ok:
                out["nam"] = f"sát hạn quyết toán năm ({VN_WD[d.weekday()]} {d:%d/%m})"
    last = calendar.monthrange(sat.year, sat.month)[1]
    if sat.day > last - int(invoice_days):
        out["cuoi_thang"] = f"{int(invoice_days)} ngày cuối tháng (KH xuất hóa đơn)"
    return out


def _count_sat_calls(cur, day: datetime.date) -> dict:
    """Số cuộc 1 ngày Thứ 7 theo ca Sáng / Chiều - đúng câu SQL + quy tắc phân loại của task 2.1"""
    import task_thong_ke_thu7 as t7
    start = datetime.datetime.combine(day, t7.SHIFTS[0][1])
    end = datetime.datetime.combine(day, t7.SHIFTS[-1][2])
    out = {s: {"total": 0, "cdu": 0, "nhay": 0, "du": 0, "unknown": 0} for s, _, _ in t7.SHIFTS}
    for branch in t7.BRANCH_ORDER:
        cur.execute(t7.BRANCH_SQL[branch], (start, end))
        for r in cur.fetchall():
            t = r["calldate"]
            if isinstance(t, str):
                t = datetime.datetime.strptime(t[:19], "%Y-%m-%d %H:%M:%S")
            shift = next((name for name, s_from, s_to in t7.SHIFTS if s_from <= t.time() < s_to), None)
            if shift:
                out[shift]["total"] += 1
                out[shift][t7.classify_call(r.get("dcontext"), r.get("dstchannel"), r.get("dst"))] += 1
    return out


def saturday_calls(days: list, mysql_cfg: dict, log, stop_event=None) -> dict:
    """Số cuộc các Thứ 7 ĐÃ QUA -> {date_iso: {"Sáng": {...}, "Chiều": {...}}}. Ngày đã đếm lưu ở cấu hình (không đếm lại)"""
    raw = read_config().get(CALL_CACHE_KEY)
    cache = raw if isinstance(raw, dict) else {}
    need = [d for d in days if d.isoformat() not in cache and d < datetime.date.today()]
    if need:
        import pymysql
        log(f"[Đề xuất] Đếm cuộc gọi {len(need)} ngày Thứ 7 từ MySQL (lần đầu hơi lâu, các lần sau dùng lại số đã đếm)...")
        conn = pymysql.connect(host=mysql_cfg["host"], port=int(mysql_cfg["port"]), user=mysql_cfg["user"],
                               password=mysql_cfg["password"], connect_timeout=15, read_timeout=180, charset="utf8",
                               cursorclass=pymysql.cursors.DictCursor)
        try:
            with conn.cursor() as cur:
                for i, d in enumerate(need, 1):
                    if stop_event is not None and stop_event.is_set():
                        raise InterruptedError()
                    cache[d.isoformat()] = _count_sat_calls(cur, d)
                    if i % 10 == 0:
                        log(f"[Đề xuất]   ... {i}/{len(need)} ngày")
        finally:
            conn.close()
        cutoff = (datetime.date.today() - datetime.timedelta(weeks=LOOKBACK_WEEKS + 8)).isoformat()
        update_config({CALL_CACHE_KEY: {k: v for k, v in cache.items() if k >= cutoff}})
    return {d.isoformat(): cache[d.isoformat()] for d in days if d.isoformat() in cache}


def sheet_staff_history(max_blocks: int = 8) -> dict:
    """NV Nghe / NV Gọi / Tổng XL các khối Thứ 7 gần nhất trên sheet 2.1 -> {date_iso: {"Sáng": {...}, "Chiều": {...}}}"""
    import task_thong_ke_thu7 as t7
    ws = t7.download_sheet(data_only=True)
    out, start = {}, 1
    for _ in range(max_blocks):
        try:
            blk = t7.locate_top_block(ws, start_row=start)
        except RuntimeError:
            break
        rec = {}
        for shift in ("Sáng", "Chiều"):
            r = blk["rows"][shift]
            vals = {}
            for key, field in (("nv nghe", "nv_nghe"), ("nv gọi", "nv_goi"), ("tổng xl", "xl")):
                v = ws.cell(r, blk["cols"][key]).value if key in blk["cols"] else None
                try:
                    vals[field] = float(v) if v not in (None, "") else None
                except (TypeError, ValueError):
                    vals[field] = None
            rec[shift] = vals
        if blk.get("date"):
            out[blk["date"].isoformat()] = rec
        start = blk["bottom"] + 1
    return out


def suggest_staff(cfg: dict, sat: datetime.date, mysql_cfg: dict, log, stop_event=None, group_size: int = None,
                  counts: dict = None, boost_size: int = 0) -> dict:
    """
    Đề xuất NV Nghe / NV Gọi từng buổi cho Thứ 7 'sat' (mục tiêu tỷ lệ đáp ứng >= 95%):
      - Số cuộc cần nghe (ĐƯ + CĐƯ, MySQL) = TB của BASE_WEEKS Thứ 7 ngày thường gần nhất
      - Thứ 7 tải cao (sát hạn / cuối tháng): x mức tăng = trung vị tỷ lệ của các Thứ 7 CÙNG LOẠI trong 1 năm qua so với
        nền của chính chúng; < 2 lần cùng loại -> 'chưa xác định được', KHÔNG tự đoán
      - Năng lực 1 NV = số cuộc / NV Nghe (sheet) của các Thứ 7 gần nhất ĐẠT >= 95% (không vượt mức của tuần không đạt)
      - NV Gọi: như các tuần trước (sáng 1-2 người), tải cao -> sáng 3
      - Chat / Mail: số người cần = 'Số người kiêm Chat / Mail' của ca sáng / ca Chiều (tab Ca trực). Nhóm đi làm còn dư
        người sau khi đủ Nghe + Gọi -> làm CHÍNH Chat / Mail; không dư -> người Nghe / Gọi kiêm thêm
    counts: số người lần này {shift_id: n} (trực sớm / Ca 4 / ca khác giữ người riêng); boost_size: số người tăng cường sáng
    -> {"lines": [báo cáo], "Sáng": {"nghe", "goi", "main": {"chat", "mail"}, "kiem": {...}}, "Chiều": {...},
        "special": {...}, "boost_hint": str}
    """
    import math
    import statistics
    import task_kiem_tra_tldu as tl
    holidays = tl.load_holidays()
    inv = int(tl.load_params()["invoice_days"])
    today = datetime.date.today()
    last = sat - datetime.timedelta(days=7)
    while last >= today:
        last -= datetime.timedelta(days=7)
    past = [last - datetime.timedelta(weeks=k) for k in range(LOOKBACK_WEEKS)]
    calls = saturday_calls(past, mysql_cfg, log, stop_event)
    spec_cache = {}

    def special(d):
        if d not in spec_cache:
            spec_cache[d] = sat_special(d, holidays, inv)
        return spec_cache[d]

    def valid(d):
        c = calls.get(d.isoformat())
        return bool(c) and sum(c[s]["total"] for s in c) > 0 and not tl.is_holiday(d, holidays)

    def load(d, s):
        c = calls[d.isoformat()][s]
        return c["du"] + c["cdu"]

    def rate(d, s):
        c = calls[d.isoformat()][s]
        return c["du"] / (c["du"] + c["cdu"]) if c["du"] + c["cdu"] else None

    def base_of(d):
        return [x for x in past if x < d and valid(x) and not special(x)][:BASE_WEEKS]

    sp = special(sat)
    res = {"lines": [], "Sáng": {"nghe": None, "goi": None}, "Chiều": {"nghe": None, "goi": None}, "special": sp,
           "boost_hint": ""}
    L = res["lines"]
    tr = target_rate()
    tr_txt = f"{tr * 100:g}%"
    L.append(f"📊 ĐỀ XUẤT SỐ NGƯỜI THỨ 7 {sat:%d/%m/%Y} - mục tiêu tỷ lệ đáp ứng ≥ {tr_txt}")
    L.append("Loại ngày: " + ("TẢI CAO - " + "; ".join(sp.values()) if sp else "ngày thường"))
    base = base_of(sat)
    if len(base) < 2:
        L.append(f"⚠ Chưa đủ dữ liệu: cần ít nhất 2 Thứ 7 ngày thường đã qua có số liệu MySQL, đang có {len(base)}.")
        return res
    L.append(f"Nền = {len(base)} Thứ 7 ngày thường gần nhất: {', '.join(f'{d:%d/%m}' for d in base)} "
             "(số cuộc cần nghe = ĐƯ + CĐƯ, lấy từ MySQL như task 2.1; không tính cuộc nháy).")

    # Mức tăng ngày tải cao: chỉ dùng các Thứ 7 cũ CÙNG LOẠI
    uplift = {}
    if sp:
        key = set(sp)
        samples = []
        for d in past:
            if valid(d) and set(special(d)) == key:
                b = base_of(d)
                if len(b) >= 2:
                    samples.append((d, {s: load(d, s) / statistics.mean(load(x, s) for x in b)
                                        for s in ("Sáng", "Chiều") if statistics.mean(load(x, s) for x in b)}))
        if len(samples) >= 2:
            for s in ("Sáng", "Chiều"):
                rs = [r[s] for _, r in samples if s in r]
                if len(rs) >= 2:
                    uplift[s] = (statistics.median(rs), min(rs), max(rs))
            L.append(f"Mức tăng ngày tải cao: tính từ {len(samples)} Thứ 7 cùng loại trong 1 năm qua: "
                     + "; ".join(f"{d:%d/%m/%Y} (" + ", ".join(f"{s} x{r[s]:.2f}" for s in r) + ")" for d, r in samples))
        else:
            L.append(f"⚠ Mức tăng ngày tải cao: CHƯA XÁC ĐỊNH ĐƯỢC - trong 1 năm qua chỉ có {len(samples)} Thứ 7 cùng loại "
                     "(cần ít nhất 2). Số đề xuất bên dưới là MỨC NGÀY THƯỜNG, thực tế sẽ cao hơn.")
            for k in key:       # tham khảo từng loại riêng (không dùng để tính)
                ref = []
                for d in past:
                    if valid(d) and k in special(d) and len(base_of(d)) >= 2:
                        b = base_of(d)
                        ref.append(f"{d:%d/%m/%Y} x{load(d, 'Sáng') / max(1, statistics.mean(load(x, 'Sáng') for x in b)):.2f}")
                if ref:
                    L.append(f"   Tham khảo (sáng) các Thứ 7 có '{SPECIAL_NAMES.get(k, k)}': " + ", ".join(ref[:6]))

    staff_hist = {}
    try:
        staff_hist = sheet_staff_history()
    except Exception as e:
        L.append(f"⚠ Không đọc được NV Nghe / NV Gọi trên Google Sheets: {(str(e).splitlines() or ['?'])[0][:120]}")
    recent = [d for d in past if valid(d) and (staff_hist.get(d.isoformat()) or {}).get("Sáng", {}).get("nv_nghe")][:CAP_WEEKS]

    for s in ("Sáng", "Chiều"):
        base_load = statistics.mean(load(d, s) for d in base)
        L.append("")
        L.append(f"■ {s} ({'7h30-12h' if s == 'Sáng' else '12h-20h, gồm Ca 4'}): nền "
                 + ", ".join(f"{d:%d/%m} {load(d, s)}" for d in base) + f" cuộc -> TB {base_load:.0f}")
        fc, lo, hi = base_load, None, None
        if s in uplift:
            m, a, b = uplift[s]
            fc, lo, hi = base_load * m, base_load * a, base_load * b
            L.append(f"   Tải cao x{m:.2f} (các lần trước x{a:.2f} - x{b:.2f}) -> dự báo {fc:.0f} cuộc ({lo:.0f} - {hi:.0f})")
        ok, fail = [], []
        for d in recent:
            nv = (staff_hist[d.isoformat()].get(s) or {}).get("nv_nghe")
            r = rate(d, s)
            if not nv or r is None:
                continue
            x = load(d, s) / nv
            (ok if r >= tr else fail).append((x, d, nv, r))
            L.append(f"   {d:%d/%m}: {nv:.0f} NV Nghe, {load(d, s)} cuộc -> {x:.1f} cuộc/NV, đạt {r * 100:.2f}% "
                     + ("✔" if r >= tr else f"✘ < {tr_txt}"))
        cap = max((x for x, *_ in ok), default=None)
        if cap is not None and fail and cap >= min(x for x, *_ in fail):
            under = [x for x, *_ in ok if x < min(x2 for x2, *_ in fail)]
            cap = max(under) if under else None
        if cap:
            n = math.ceil(fc / cap - 1e-9)
            res[s]["nghe"] = n
            rng = ""
            if lo is not None:
                rng = f" (khoảng {math.ceil(lo / cap - 1e-9)} - {math.ceil(hi / cap - 1e-9)})"
            L.append(f"   Năng lực 1 NV (mức cao nhất vẫn đạt ≥ {tr_txt}): {cap:.1f} cuộc -> {fc:.0f} / {cap:.1f} = {fc / cap:.2f} "
                     f"-> {n} NV Nghe{rng}")
        elif fail:
            x_f, d_f, nv_f, r_f = min(fail)
            n_min = math.floor(fc / x_f) + 1
            L.append(f"   ⚠ Năng lực 1 NV: CHƯA XÁC ĐỊNH ĐƯỢC (các tuần gần đây không có tuần đạt ≥ {tr_txt} phù hợp). "
                     f"Tuần {d_f:%d/%m} mỗi NV {x_f:.1f} cuộc chỉ đạt {r_f * 100:.2f}% -> cần NHIỀU HƠN {fc / x_f:.1f}, "
                     f"tức tối thiểu {n_min} NV Nghe.")
        else:
            L.append("   ⚠ Năng lực 1 NV: CHƯA XÁC ĐỊNH ĐƯỢC - sheet 2.1 chưa có NV Nghe của các Thứ 7 gần đây.")
        goi_hist = []
        for d in recent:
            rec = staff_hist[d.isoformat()].get(s) or {}
            if rec.get("nv_goi") is not None:
                goi_hist.append(rec["nv_goi"])
            elif rec.get("nv_nghe"):
                goi_hist.append(0.0)        # buổi đó đã điền NV Nghe mà ô NV Gọi trống = không có người gọi
        if goi_hist:
            g = int(round(statistics.median(goi_hist)))
            g = max(1, min(2, g)) if s == "Sáng" else max(0, min(2, g))
            note = f"các tuần trước {', '.join(f'{x:.0f}' for x in goi_hist)}"
        else:
            g, note = (1, "chưa có số các tuần trước, lấy mức tối thiểu") if s == "Sáng" else (None, "chưa có số các tuần trước")
        if s == "Sáng" and sp:
            g, note = 3, note + "; tải cao -> 3"
        res[s]["goi"] = g
        L.append(f"   NV Gọi: {g if g is not None else '?'} ({note})")

    # Chat / Mail: đủ người thì làm chính, không thì kiêm
    counts = counts or {}
    sat_shifts = [x for x in cfg["shifts"] if x["days"] == "sat"]

    def _n(kinds):
        return sum(int(counts.get(x["id"], x["count"]) or 0) for x in sat_shifts if x["kind"] in kinds)
    avail = None
    if group_size is not None:
        # Sáng: cả nhóm trừ người Ca 4 / tối / ca khác (người ca Chiều được lấy thêm làm cả ngày); Chiều: trừ trực sớm, ca tối / khác
        avail = {"Sáng": group_size + boost_size - _n(("ca4", "evening", "other")),
                 "Chiều": group_size - _n(("early", "evening", "other"))}
    L.append("")
    L.append("■ Chat / Mail (số người cần = 'Số người kiêm Chat / Mail' của ca ở tab Ca trực):")
    for s, kind in (("Sáng", "am"), ("Chiều", "pm")):
        need_cm = {g: sum(int(x.get(f"{g}_count", 0) or 0) for x in sat_shifts if x["kind"] == kind) for g in ("chat", "mail")}
        res[s]["main"], res[s]["kiem"] = {"chat": 0, "mail": 0}, dict(need_cm)
        if not any(need_cm.values()):
            L.append(f"   {s}: không cần Chat / Mail.")
            continue
        want_txt = " + ".join(f"{n} {GROUP_LABEL[g]}" for g, n in need_cm.items() if n)
        if res[s]["nghe"] is None or res[s]["goi"] is None or avail is None:
            L.append(f"   {s}: cần {want_txt} -> chưa xác định được NV Nghe / Gọi nên chưa biết dư người -> người Nghe / Gọi KIÊM.")
            continue
        spare = avail[s] - res[s]["nghe"] - res[s]["goi"]
        parts = []
        for g in ("chat", "mail"):
            if need_cm[g] and spare >= need_cm[g]:
                res[s]["main"][g], res[s]["kiem"][g] = need_cm[g], 0
                spare -= need_cm[g]
                parts.append(f"{need_cm[g]} người làm CHÍNH {GROUP_LABEL[g]}")
            elif need_cm[g]:
                parts.append(f"{need_cm[g]} người Nghe / Gọi KIÊM {GROUP_LABEL[g]}")
        L.append(f"   {s}: cần {want_txt}; có tối đa {avail[s]} người cho buổi này, cần {res[s]['nghe'] + res[s]['goi']} Nghe + Gọi "
                 f"-> {'; '.join(parts)}.")

    L.append("")

    def _sum(s):
        r = res[s]
        txt = (f"{r['nghe'] if r['nghe'] is not None else '?'} NV Nghe + {r['goi'] if r['goi'] is not None else '?'} NV Gọi")
        for g in ("chat", "mail"):
            if r.get("main", {}).get(g):
                txt += f" + {r['main'][g]} {GROUP_LABEL[g]} (làm chính)"
            if r.get("kiem", {}).get(g):
                txt += f" (+ {r['kiem'][g]} kiêm {GROUP_LABEL[g].lower()})"
        return f"{s}: {txt}"
    L.append("=> ĐỀ XUẤT: " + " | ".join(_sum(s) for s in ("Sáng", "Chiều")) + " (không tính phụ trách)")
    if avail is not None:
        short = [s for s in ("Sáng", "Chiều") if (res[s]["nghe"] or 0) + (res[s]["goi"] or 0) > avail[s]]
        if short:
            res["boost_hint"] = ("Nhóm đi làm tuần này không đủ người cho " + ", ".join(
                f"buổi {s} (cần {(res[s]['nghe'] or 0) + (res[s]['goi'] or 0)} Nghe + Gọi, có tối đa {avail[s]})" for s in short)
                + " -> nên tick 'Tăng cường cả bộ phận'.")
            L.append("⚠ " + res["boost_hint"])
    return res


SPECIAL_NAMES = {"thang": "sát hạn kê khai tháng", "quy": "sát hạn kê khai quý", "nam": "sát hạn quyết toán năm",
                 "cuoi_thang": "cuối tháng"}


# ==================== CCS: ĐỌC LỊCH / LẤY DANH SÁCH / NHẬP LỊCH ====================
_WEEK_TABLE_JS = r"""() => {
    const ts = Array.from(document.querySelectorAll('table')).filter(t =>
        t.rows.length > 1 && t.rows[0].cells.length > 1 && /Ca làm việc/i.test(t.rows[0].cells[0].innerText || ''));
    if (!ts.length) return null;
    const t = ts[ts.length - 1];
    const headers = Array.from(t.rows[0].cells).map(c => (c.innerText || '').trim());
    const rows = [];
    for (let i = 1; i < t.rows.length; i++) {
        const cells = t.rows[i].cells;
        rows.push({label: (cells[0].innerText || '').replace(/\s+/g, ' ').trim(),
                   cells: Array.from(cells).slice(1).map(c => (c.innerText || '').split(/[\n,;]+/)
                          .map(s => s.trim()).filter(Boolean))});
    }
    return {headers: headers, rows: rows};
}"""

_MARK_CELL_JS = r"""([rowWant, dateWant]) => {
    const norm = s => (s || '').toLowerCase().replace(/[–—]/g, '-').replace(/\s*([-:,.()])\s*/g, '$1')
                                .replace(/\s+/g, ' ').trim();
    document.querySelectorAll('[data-ppc-cell]').forEach(e => e.removeAttribute('data-ppc-cell'));
    const ts = Array.from(document.querySelectorAll('table')).filter(t =>
        t.rows.length > 1 && t.rows[0].cells.length > 1 && /Ca làm việc/i.test(t.rows[0].cells[0].innerText || ''));
    if (!ts.length) return {err: 'notable'};
    const t = ts[ts.length - 1];
    const headers = Array.from(t.rows[0].cells).map(c => (c.innerText || '').trim());
    const col = headers.findIndex(h => h.indexOf(dateWant) >= 0);
    if (col < 0) return {err: 'nodate', headers: headers};
    const labels = [];
    for (let i = 1; i < t.rows.length; i++) {
        const label = (t.rows[i].cells[0].innerText || '').replace(/\s+/g, ' ').trim();
        labels.push(label);
        if (norm(label) === norm(rowWant) && t.rows[i].cells.length > col) {
            t.rows[i].cells[col].setAttribute('data-ppc-cell', '1');
            return {ok: true};
        }
    }
    return {err: 'norow', labels: labels};
}"""


def _stop_check(stop_event):
    if stop_event and stop_event.is_set():
        raise InterruptedError("Người dùng đã dừng.")


def _select_week_yw(page, fl, year: int, week: int) -> bool:
    """Chọn ô Năm (nếu có) + Tuần (#cbweek). Không có lựa chọn đó -> False"""
    sels = fl.locator("select")
    for i in range(sels.count()):
        s = sels.nth(i)
        texts = [x.strip() for x in s.locator("option").all_inner_texts()]
        if texts and all(re.fullmatch(r"\d{4}", x) for x in texts):
            if str(year) not in texts:
                return False
            if s.locator("option:checked").inner_text().strip() != str(year):
                s.select_option(label=str(year))
                page.wait_for_timeout(1500)
            break
    wk = fl.locator("#cbweek")
    if not wk.locator(f"option[value='{week}']").count():
        return False
    if wk.locator("option:checked").get_attribute("value") != str(week):
        wk.select_option(str(week))
        page.wait_for_timeout(1500)
    return True


def _header_has(page, date_str: str) -> bool:
    try:
        res = _frame(page).evaluate(_WEEK_TABLE_JS)
    except Exception:
        return False
    return bool(res) and any(date_str in h for h in res["headers"])


def _select_week(page, fl, day: datetime.date):
    """
    Mở tuần chứa ngày trên CCS. Thử số tuần ISO trước; chỗ giao năm (năm 53 tuần, CCS có thể đánh số khác) thử
    tuần liền kề / năm kề, kiểm tra bảng phải có đúng ngày rồi mới dùng.
    """
    want = day.strftime("%d/%m/%Y")
    if _header_has(page, want):
        return
    y, w, _ = day.isocalendar()
    tries = [(y, w), (y, w - 1), (y, w + 1), (day.year, 1), (day.year, 53), (day.year - 1, 53), (day.year - 1, 52),
             (day.year + 1, 1)]
    seen = set()
    for yy, ww in tries:
        if ww < 1 or (yy, ww) in seen:
            continue
        seen.add((yy, ww))
        if not _select_week_yw(page, fl, yy, ww):
            continue
        for _ in range(12):
            if _header_has(page, want):
                return
            page.wait_for_timeout(500)
    raise RuntimeError(f"Không mở được tuần có ngày {want} trên CCS (đã thử các số tuần quanh {w}/{y}).")


def _frame(page):
    fr = page.frame(name="pnlcontent")
    if fr is None:
        raise RuntimeError("Không thấy khung nội dung CCS (pnlcontent).")
    return fr


def _read_week_grid(page, monday: datetime.date) -> dict:
    """Bảng của tuần đang chọn -> {date_iso: {nhãn dòng: [acc]}}"""
    want = monday.strftime("%d/%m/%Y")
    for _ in range(30):
        try:
            res = _frame(page).evaluate(_WEEK_TABLE_JS)
        except Exception:
            res = None
        if res and any(want in h for h in res["headers"]):
            out = {}
            for ci, h in enumerate(res["headers"][1:]):
                m = re.search(r"(\d{2})/(\d{2})/(\d{4})", h)
                if not m:
                    continue
                d = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                out[d.isoformat()] = {r["label"]: r["cells"][ci] for r in res["rows"] if ci < len(r["cells"]) and r["cells"][ci]}
            return out
        page.wait_for_timeout(500)
    raise RuntimeError(f"Không đọc được bảng lịch tuần có ngày {want}.")


def open_ccs_session(p, ccs_user, ccs_pass, log, stop_event=None, menu_name="Phân công làm việc"):
    """Mở Chrome + đăng nhập CCS -> (browser, page)"""
    from app_config import chrome_hidden, chrome_args
    from ccs_common import open_ccs, host_label
    from task_chuyen_viec_59 import login_ccs
    browser = p.chromium.launch(channel="chrome", headless=chrome_hidden(), args=chrome_args())
    page = browser.new_context(ignore_https_errors=True).new_page()
    host = open_ccs(page, log)
    login_ccs(page, ccs_user, ccs_pass, log, stop_event, None, menu_name=menu_name)
    log(f"[CCS] ✔ Đăng nhập thành công ({host_label(host)}).")
    return browser, page


def read_history(page, base: datetime.date, weeks: int, log, stop_event=None) -> dict:
    """Lịch CCS các tuần trước tuần đang xếp (trang 'Lịch làm việc') -> {date_iso: {nhãn dòng: [acc]}}"""
    page.get_by_role("link", name="Lịch làm việc", exact=True).click()
    fl = page.frame_locator('iframe[name="pnlcontent"]')
    fl.locator("#cbweek").wait_for(timeout=20000)
    monday = base - datetime.timedelta(days=base.weekday())
    out = {}
    for w in range(weeks, 0, -1):
        _stop_check(stop_event)
        mon = monday - datetime.timedelta(weeks=w)
        _select_week(page, fl, mon)
        out.update(_read_week_grid(page, mon))
        log(f"[Lịch CCS] Đã đọc tuần {mon.isocalendar()[1]} ({mon:%d/%m} - {mon + datetime.timedelta(days=6):%d/%m}).")
    return out


def _open_create_page(page, log):
    page.get_by_role("link", name="Tạo lịch làm việc").click()
    fl = page.frame_locator('iframe[name="pnlcontent"]')
    fl.locator("#ddlWorkId").wait_for(timeout=20000)
    _ensure_work(page, fl)
    return fl


def _ensure_work(page, fl) -> bool:
    """Ô công việc phải là WORK_ID (439). Sau Ghi Lại CCS tải lại trang có thể quay về '304 Cấp mới Ivan' (lỗi 24/11
    AnhLVb Ca 4) -> chọn lại. -> True nếu vừa phải chọn lại (bảng vẽ lại, cần chọn lại tuần)"""
    if fl.locator("#ddlWorkId option:checked").get_attribute("value") == WORK_ID:
        return False
    fl.locator("#ddlWorkId").select_option(WORK_ID)
    page.wait_for_timeout(2000)
    return True


def fetch_options(page, log) -> tuple:
    """Trang 'Tạo lịch làm việc': tên các dòng ca + toàn bộ lựa chọn 'Ca làm việc cho bộ chia việc' (mở 1 ô rồi đóng, không ghi)"""
    fl = _open_create_page(page, log)
    res = None
    for _ in range(30):
        try:
            res = _frame(page).evaluate(_WEEK_TABLE_JS)
        except Exception:
            res = None
        if res:
            break
        page.wait_for_timeout(500)
    if not res:
        raise RuntimeError("Không đọc được bảng trên trang Tạo lịch làm việc.")
    # Dòng ca thật có đủ ô theo các cột ngày; dòng ghi chú / khung soạn thảo trong cùng bảng chỉ có 1-2 ô -> bỏ
    n_dates = sum(1 for h in res["headers"][1:] if re.search(r"\d{2}/\d{2}/\d{4}", h))
    all_rows = [r for r in res["rows"] if r["label"]]
    rows = [r["label"] for r in all_rows if len(r["cells"]) >= n_dates and not _JUNK_ROW_RE.match(r["label"])]
    dropped = [r["label"][:60] for r in all_rows if r["label"] not in rows]
    date_h = next((h for h in res["headers"][1:] if re.search(r"\d{2}/\d{2}/\d{4}", h)), None)
    m = re.search(r"\d{2}/\d{2}/\d{4}", date_h or "")
    if not m:
        raise RuntimeError("Không thấy cột ngày trên bảng.")
    mark = _frame(page).evaluate(_MARK_CELL_JS, [rows[0], m.group(0)])
    if not mark.get("ok"):
        raise RuntimeError(f"Không mở được ô để đọc danh sách ca ({mark}).")
    with page.expect_popup() as pi:
        fl.locator('[data-ppc-cell="1"]').click()
    pop = pi.value
    try:
        pop.wait_for_load_state("domcontentloaded")
        pop.locator("#drdShift").wait_for(timeout=15000)
        dist =[x.strip() for x in pop.locator("#drdShift option").all_inner_texts() if x.strip()]
    finally:
        pop.close()         # không bấm Ghi Lại
    rows, dist = tidy_options(rows), tidy_options(dist)
    log(f"[CCS] Đọc được {len(rows)} dòng ca (công việc {WORK_ID}): " + "; ".join(rows))
    if dropped:
        log(f"[CCS] [i] Bỏ {len(dropped)} dòng không phải ca: " + "; ".join(dropped))
    log(f"[CCS] Đọc được {len(dist)} lựa chọn 'Ca làm việc cho bộ chia việc': " + "; ".join(dist))
    return rows, dist


# Trạng thái trang sau postback: đang dựng trang / đang postback AJAX (UpdatePanel) / phần tử đánh dấu trước khi bấm còn không /
# đã có ô chọn ca chưa. KHÔNG chờ readyState 'complete': cửa sổ Phân công có file phụ tải rất chậm (~15 giây) dù nội dung
# chính đã dùng được -> chỉ coi là 'đang tải' khi trang còn đang dựng ('loading')
_PB_STATE_JS = r"""() => {
    let busy = document.readyState === 'loading';
    try {
        if (window.Sys && Sys.WebForms && Sys.WebForms.PageRequestManager)
            busy = busy || Sys.WebForms.PageRequestManager.getInstance().get_isInAsyncPostBack();
    } catch (e) {}
    return {busy: busy, marked: document.querySelectorAll('[data-ppc-old]').length,
            dom: !!document.querySelector('#drdShift')};
}"""
_PB_MARK_JS = r"""() => { document.querySelectorAll('form, #drdShift, #grdUser, #grdAllUser')
    .forEach(e => e.setAttribute('data-ppc-old', '1')); }"""


def _postback(pop, action, ready=None, timeout=15.0, stop_event=None) -> tuple:
    """
    Thao tác gây postback ASP.NET trong cửa sổ Phân công (CCS có lúc tải lại cả trang, có lúc chỉ cập nhật 1 phần bằng
    AJAX - không có 'điều hướng' nên chờ kiểu expect_navigation luôn mất trọn 15 giây). Cách chờ: đánh dấu các phần tử
    trước khi bấm rồi kiểm tra mỗi 0,1 giây: xong khi ready() đúng, hoặc phần tử đánh dấu đã bị vẽ lại, hoặc đã thấy
    postback AJAX chạy rồi kết thúc; cửa sổ tự đóng (sau Ghi Lại) cũng là xong. Kiểm tra nút Dừng trong lúc chờ.
    -> (xong chưa, xong theo cách nào / vì sao hết giờ - để ghi log từng bước)
    """
    try:
        pop.evaluate(_PB_MARK_JS)
        n_marked = pop.evaluate(_PB_STATE_JS)["marked"]
    except Exception:
        n_marked = 0
    try:
        action()
    except Exception:
        if pop.is_closed():                     # bấm Ghi Lại -> cửa sổ tự đóng ngay trong lúc bấm
            return True, "cửa sổ tự đóng"
        raise                                   # bấm / chọn không được -> báo lỗi thật
    deadline = time.time() + timeout
    seen_busy, st, ready_err = False, {}, ""
    while time.time() < deadline:
        _stop_check(stop_event)
        if pop.is_closed():
            return True, "cửa sổ tự đóng"
        try:
            st = pop.evaluate(_PB_STATE_JS)
        except Exception:                       # trang đang tải lại (hoặc vừa đóng) -> thử lại
            seen_busy = True
            st = {}
        else:
            seen_busy = seen_busy or st["busy"]
            if not st["busy"]:
                if ready is not None:
                    try:
                        if ready():
                            return True, "đã thấy kết quả"
                        ready_err = ""
                    except Exception as e:
                        ready_err = (str(e).splitlines() or ["?"])[0][:80]
                elif st["marked"] < n_marked and st.get("dom"):
                    return True, "trang vẽ lại"
                elif seen_busy:
                    return True, "AJAX xong"
        try:
            pop.wait_for_timeout(100)
        except Exception:
            if pop.is_closed():
                return True, "cửa sổ tự đóng"
            raise
    why = (f"HẾT {timeout:.0f}s - đang tải={st.get('busy')}, phần tử đánh dấu {st.get('marked')}/{n_marked}, "
           f"đã thấy AJAX={seen_busy}" + (f", lỗi kiểm tra: {ready_err}" if ready_err else ""))
    return False, why


def _has_acc(text: str, acc: str) -> bool:
    return bool(re.search(rf"(?<![\w.]){re.escape(acc)}(?![\w.])", text or "", re.I))


def _page_alive(page) -> bool:
    try:
        page.evaluate("1")
        return True
    except Exception:
        return False


def _save_and_wait(pop, stop_event=None, timeout=8.0) -> str:
    """
    Bấm Ghi Lại rồi chờ CCS xử lý xong: cửa sổ tự đóng -> xong; cửa sổ tải lại xong mà không tự đóng -> chờ thêm 1 giây
    rồi để tool đóng. Không đóng cửa sổ ngay sau khi bấm (CCS có thể đang tải lại trang chính) -> '' = bình thường,
    chuỗi khác = ghi chú cho log
    """
    try:
        pop.evaluate(_PB_MARK_JS)
        n_marked = pop.evaluate(_PB_STATE_JS)["marked"]
    except Exception:
        n_marked = 0
    try:
        pop.get_by_role("button", name="Ghi Lại").click()
    except Exception:
        if pop.is_closed():
            return ""
        raise
    deadline, reloaded_at = time.time() + timeout, None
    while time.time() < deadline:
        _stop_check(stop_event)
        if pop.is_closed():
            return ""
        if reloaded_at is None:
            try:
                st = pop.evaluate(_PB_STATE_JS)
                if not st["busy"] and st["marked"] < n_marked:
                    reloaded_at = time.time()       # đã lưu, cửa sổ tải lại -> cho CCS thêm 1 giây để tự đóng
            except Exception:
                pass
        elif time.time() - reloaded_at >= 1.0:
            return ""
        try:
            pop.wait_for_timeout(100)
        except Exception:
            if pop.is_closed():
                return ""
            raise
    return f"cửa sổ chưa tự đóng sau {timeout:.0f}s"


def _wait_main_ready(page, stop_event=None, timeout=10.0) -> bool:
    """Chờ bảng lịch trên trang chính đọc được 2 lần liên tiếp (trang không đang tải lại) rồi mới làm ô tiếp theo"""
    page.wait_for_timeout(400)                  # cho CCS kịp bắt đầu tải lại trang chính (nếu có)
    deadline, good = time.time() + timeout, 0
    while time.time() < deadline:
        _stop_check(stop_event)
        try:
            fr = page.frame(name="pnlcontent")
            ok = (fr is not None and fr.evaluate("document.readyState") != "loading"
                  and fr.evaluate(_WEEK_TABLE_JS) is not None)
        except Exception:
            ok = False
        good = good + 1 if ok else 0
        if good >= 2:
            return True
        page.wait_for_timeout(250)
    return False


_ASSIGNED_ROWS_JS = r"""() => {
    // Danh sách NV ĐÃ XẾP trong cửa sổ Phân công (#grdUser): mỗi dòng -> chữ từng ô + các nút / link trong dòng
    const grd = document.querySelector('#grdUser');
    if (!grd) return null;
    return Array.from(grd.querySelectorAll('tr')).map((tr, i) => ({
        index: i,
        cells: Array.from(tr.querySelectorAll('td')).map(td => (td.innerText || '').trim()),
        buttons: Array.from(tr.querySelectorAll('a, input[type=submit], input[type=button], input[type=image], button'))
            .map(b => ({id: b.id || '', text: (b.innerText || b.value || '').trim(), title: b.title || b.getAttribute('alt') || '',
                        img: (b.querySelector('img') || {}).alt || '', href: (b.getAttribute('href') || '').slice(0, 120)})),
    }));
}"""
_ACC_CELL_RE = re.compile(r"^[A-Za-z][A-Za-z0-9._]{1,40}$")


def _assigned_rows(pop) -> list:
    """[(chỉ số dòng, acc, nút bỏ)] của danh sách NV ĐÃ XẾP (#grdUser) trong cửa sổ Phân công.
    Nút bỏ người khỏi ô = link '...lkAddDuty' của chính dòng đó trong #grdUser (theo code click người dùng ghi lại:
    page.locator('#grdUser_ctl02_lkAddDuty').click() rồi Ghi Lại; cùng tên với nút THÊM ở #grdAllUser). None = dòng không có nút"""
    rows = pop.evaluate(_ASSIGNED_ROWS_JS) or []
    out = []
    for r in rows:
        acc = next((c for c in r["cells"] if _ACC_CELL_RE.match(c)), "")
        if not acc:
            continue                                    # dòng tiêu đề / trống
        btn = next((b for b in r["buttons"] if b["id"].endswith("lkAddDuty")), None)
        out.append((r["index"], acc, btn))
    return out


def _remove_assigned(pop, row_index, btn, acc, stop_event):
    """Bấm nút bỏ (#grdUser_ctlNN_lkAddDuty) của 1 dòng trong danh sách đã xếp, chờ CCS cập nhật và kiểm tra acc đã hết"""
    target = (pop.locator(f"#{btn['id']}") if re.fullmatch(r"[\w$:-]+", btn["id"])
              else pop.locator("#grdUser tr").nth(row_index).locator("a[id$='lkAddDuty']"))
    ok, how = _postback(pop, lambda: target.first.click(),
                        ready=lambda: not _has_acc(pop.locator("#grdUser").inner_text(), acc), stop_event=stop_event)
    if _has_acc(pop.locator("#grdUser").inner_text(), acc):
        raise RuntimeError(f"đã bấm xóa {acc} nhưng vẫn còn trong danh sách đã xếp ({how})")
    return how


def preview_replacements(page, items: list, log) -> list:
    """Chế độ GHI ĐÈ: đọc bảng 'Tạo lịch làm việc' các tuần liên quan -> [(item, [acc sẽ bị xóa])]. Bảng không hiện tên NV
    -> trả None (không xem trước được)"""
    out, by_week = [], {}
    for it in items:
        by_week.setdefault(week_key(it["date"]), []).append(it)
    fl = _open_create_page(page, log)
    any_names = False
    for wk, lst in by_week.items():
        monday = lst[0]["date"] - datetime.timedelta(days=lst[0]["date"].weekday())
        _select_week(page, fl, lst[0]["date"])
        grid = _read_week_grid(page, monday)
        any_names = any_names or any(accs for day in grid.values() for accs in day.values())
        for it in lst:
            cell = next((accs for label, accs in grid.get(it["date"].isoformat(), {}).items()
                         if norm(label) == norm(it["row"])), [])
            want = {a.lower() for a in it["accs"]}
            out.append((it, [a for a in cell if a.lower() not in want]))
    return out if any_names else None


def _push_one(ctx, it, log, stop_event) -> tuple:
    """Nhập 1 ô -> (kết quả, các bước kèm số giây). Lỗi -> raise"""
    page, steps = ctx["page"], []
    t = time.time()

    def _step(name, extra=""):
        nonlocal t
        steps.append(f"{name} {time.time() - t:.1f}s" + (f" ⚠ {extra}" if extra else ""))
        t = time.time()
    wk = week_key(it["date"])
    ctx["fl"].locator("#ddlWorkId").wait_for(timeout=20000)
    if _ensure_work(page, ctx["fl"]):
        _step("chọn lại công việc 439")
        ctx["week"] = None
    if wk != ctx["week"]:
        _select_week(page, ctx["fl"], it["date"])
        ctx["week"] = wk
        _step("chọn tuần")
    fl = ctx["fl"]
    mark = None
    for _ in range(20):
        try:
            mark = _frame(page).evaluate(_MARK_CELL_JS, [it["row"], it["date"].strftime("%d/%m/%Y")])
        except Exception:
            mark = None
        if mark and (mark.get("ok") or mark.get("err") == "norow"):
            break
        page.wait_for_timeout(500)
    if not mark or not mark.get("ok"):
        if mark and mark.get("err") == "norow":
            raise RuntimeError(f"không thấy dòng ca '{it['row']}' trên bảng")
        raise RuntimeError(f"không thấy cột ngày {it['date']:%d/%m/%Y} ({mark})")
    try:
        cell_text = fl.locator('[data-ppc-cell="1"]').inner_text(timeout=3000)
    except Exception:
        cell_text = ""
    with page.expect_popup() as pi:
        fl.locator('[data-ppc-cell="1"]').click()
    pop = pi.value
    try:
        # Chỉ chờ nội dung chính (ô chọn ca), không chờ 'load' - cửa sổ có file phụ tải rất chậm
        pop.wait_for_load_state("domcontentloaded")
        pop.locator("#drdShift").wait_for(timeout=15000)
        _step("mở cửa sổ")

        def _assigned():
            grd = pop.locator("#grdUser")
            return grd.inner_text() if grd.count() else ""
        # 1. Ca làm việc cho bộ chia việc
        opts = [x for x in pop.locator("#drdShift option").all_inner_texts()]
        pick = match_option(it["dist"], [o.strip() for o in opts])
        cur = pop.locator("#drdShift option:checked").inner_text().strip()
        if norm(cur) != norm(pick):
            value = pop.evaluate("""t => { const o = Array.from(document.querySelectorAll('#drdShift option'))
                .find(x => x.textContent.trim() === t); return o ? o.value : null; }""", pick)
            if not value:
                raise RuntimeError(f"không chọn được ca bộ chia việc '{pick}'")
            ok, how = _postback(pop, lambda: pop.select_option("#drdShift", value), stop_event=stop_event)
            _step("chọn ca bộ chia việc", "" if ok else how)
        # 1b. GHI ĐÈ (chỉ khi chọn chế độ ghi đè): xóa người đang xếp trong ô mà không có trong danh sách mới
        removed = []
        if it.get("replace"):
            want = {a.lower() for a in it["accs"]}
            for _ in range(40):
                extra = [(i, acc, btn) for i, acc, btn in _assigned_rows(pop) if acc.lower() not in want]
                if not extra:
                    break
                idx, acc, btn = extra[0]
                if btn is None:
                    raise RuntimeError(f"dòng {acc} trong danh sách đã xếp không có nút bỏ (lkAddDuty) – ô này chưa ghi gì, "
                                       "xóa tay trên CCS")
                how = _remove_assigned(pop, idx, btn, acc, stop_event)
                _step(f"xóa {acc}", "" if how in ("đã thấy kết quả", "trang vẽ lại", "AJAX xong") else how)
                removed.append(acc)
        # 2. Thêm từng acc chưa có - 1 NV lỗi thì ghi lại để kiểm tra tay, vẫn thêm các NV khác của ô
        added, skipped, failed = [], [], []
        for acc in it["accs"]:
            try:
                if _has_acc(_assigned(), acc):
                    skipped.append(acc)
                    continue
                row = pop.locator("#grdAllUser tr").filter(
                    has=pop.locator("td", has_text=re.compile(rf"^\s*{re.escape(acc)}\s*$", re.I))).first
                if not row.count():
                    if _has_acc(cell_text, acc):    # đã xếp sẵn trong ô (cửa sổ không liệt kê, 24/11 AnhLVb) -> không phải lỗi
                        skipped.append(acc)
                        continue
                    raise RuntimeError("không thấy trong danh sách NV của cửa sổ")
                ok, how = _postback(pop, lambda r=row: r.locator("a[id$='lkAddDuty']").first.click(),
                                    ready=lambda a=acc: _has_acc(_assigned(), a), stop_event=stop_event)
                _step(f"thêm {acc}", "" if ok else how)
                if not _has_acc(_assigned(), acc):
                    raise RuntimeError("đã bấm thêm nhưng chưa thấy trong danh sách đã xếp")
                added.append(acc)
            except InterruptedError:
                raise
            except Exception as e:
                failed.append(f"{acc} ({(str(e).splitlines() or ['?'])[0][:120]})")
                log(f"[Nhập CCS] [-] {fmt_day(it['date'])} | {it['row']} | {acc}: {failed[-1]} - bỏ qua NV này, làm tiếp.")
                if pop.is_closed():
                    break               # cửa sổ đã đóng / sập -> các NV sau cũng không thêm được
        if not added and not removed:
            if failed:
                raise RuntimeError("không thêm được: " + "; ".join(failed))
            return "bỏ qua - đã có sẵn trên CCS", steps, pick
        # 3. Kiểm tra lại trước khi ghi
        if norm(pop.locator("#drdShift option:checked").inner_text()) != norm(pick):
            raise RuntimeError("ca bộ chia việc bị đổi sau khi thêm NV")
        how = _save_and_wait(pop, stop_event)
        _step("Ghi Lại", how)
    finally:
        try:
            if not pop.is_closed():
                pop.close()
        except Exception:
            pass
    # Sau Ghi Lại CCS có thể tải lại trang chính -> chờ bảng ổn định rồi mới bấm ô tiếp (bấm lúc đang tải dễ làm Chrome sập)
    settled = _wait_main_ready(page, stop_event)
    _step("chờ trang chính", "" if settled else "bảng chưa ổn định sau 10s")
    status = "ok" + (f" (đã có sẵn: {', '.join(skipped)})" if skipped else "") \
        + (f" (đã xóa: {', '.join(removed)})" if removed else "")
    if failed:
        status += f" - ⚠ không thêm được: {'; '.join(failed)}, kiểm tra tay"
    return status, steps, pick


def _verify_all(ctx, results: list, log):
    """Nhập xong: mở lại bảng 'Tạo lịch làm việc' từng tuần, đọc lại các ô vừa ghi -> ô chưa thấy đủ NV thì đổi kết quả
    thành cảnh báo (kiểm tra tay). Bảng không hiện tên NV -> chỉ báo không tự kiểm tra được"""
    written = [(i, it) for i, (it, r) in enumerate(results) if r.startswith("ok")]
    if not written:
        return
    by_week = {}
    for i, it in written:
        by_week.setdefault(week_key(it["date"]), []).append((i, it))
    for wk, lst in by_week.items():
        monday = lst[0][1]["date"] - datetime.timedelta(days=lst[0][1]["date"].weekday())
        try:
            ctx["fl"] = _open_create_page(ctx["page"], log)
            _select_week(ctx["page"], ctx["fl"], lst[0][1]["date"])
            ctx["week"] = wk
            grid = _read_week_grid(ctx["page"], monday)
        except Exception as e:
            log(f"[Nhập CCS] [!] Không đọc lại được bảng tuần {monday:%d/%m} để kiểm tra: {(str(e).splitlines() or ['?'])[0][:120]}")
            continue
        if not any(accs for day in grid.values() for accs in day.values()):
            log(f"[Nhập CCS] [i] Bảng 'Tạo lịch làm việc' tuần {monday:%d/%m} không hiện tên NV -> không tự kiểm tra được, "
                "vào CCS xem tay.")
            continue
        bad = 0
        for i, it in lst:
            cell = next((accs for label, accs in grid.get(it["date"].isoformat(), {}).items()
                         if norm(label) == norm(it["row"])), [])
            text = " ".join(cell)
            miss = [a for a in it["accs"] if not _has_acc(text, a)]
            if miss:
                bad += 1
                results[i] = (it, f"{results[i][1]} - ⚠ đã Ghi Lại nhưng bảng CCS chưa thấy {', '.join(miss)}, kiểm tra tay")
                log(f"[Nhập CCS] [!] {fmt_day(it['date'])} | {it['row']}: bảng CCS chưa thấy {', '.join(miss)} - kiểm tra tay ô này.")
        log(f"[Nhập CCS] Kiểm tra lại bảng CCS tuần {monday:%d/%m}: {len(lst) - bad}/{len(lst)} ô vừa ghi đã có đủ NV.")


def push_to_ccs(page, items: list, log, stop_event=None, reopen=None, progress=None) -> list:
    """
    items: [{"date": date, "row": nhãn dòng CCS, "dist": tên ca bộ chia việc, "accs": [acc]}]
    Mỗi ô: mở cửa sổ -> chọn ca bộ chia việc -> thêm từng acc chưa có -> kiểm tra -> Ghi Lại -> đọc lại bảng.
    Không xóa người đã có. Log từng bước kèm số giây. Trang CCS bị sập (Chrome crash) -> reopen() mở Chrome + đăng nhập
    lại rồi làm lại ô đó (ô đã ghi xong thì lần làm lại thấy 'đã có sẵn').
    Trả về [(item, 'ok' / 'bỏ qua ...' / 'LỖI ...')]
    """
    ctx = {"page": page, "fl": _open_create_page(page, log), "week": None}
    results, reopens = [], 0
    for idx, it in enumerate(sorted(items, key=lambda x: (x["date"], x["row"])), 1):
        label = f"{fmt_day(it['date'])} | {it['row']} | {', '.join(it['accs'])}"
        if progress:
            progress(idx, len(items), label)        # thanh trạng thái: đang làm ô thứ mấy
        for attempt in range(2):
            _stop_check(stop_event)
            t0 = time.time()
            try:
                status, steps, pick = _push_one(ctx, it, log, stop_event)
                detail = f" ({time.time() - t0:.0f} giây: {', '.join(steps)})" if steps else ""
                if status.startswith("ok"):
                    log(f"[Nhập CCS] [{'!' if '⚠' in status else '+'}] {label} -> {pick}{detail}"
                        + (f" | {status[2:].strip(' -')}" if "⚠" in status else ""))
                else:
                    log(f"[Nhập CCS] [i] {label}: đã có sẵn, không ghi{detail}.")
                results.append((it, status))
                break
            except InterruptedError:
                raise
            except Exception as e:
                msg = (str(e).splitlines() or ["?"])[0][:200]
                if reopen and attempt == 0 and reopens < 3 and not _page_alive(ctx["page"]):
                    reopens += 1
                    log(f"[Nhập CCS] [!] {label}: trang CCS bị sập ({msg}) -> mở lại Chrome, đăng nhập lại và làm lại ô này "
                        f"(lần {reopens}/3).")
                    try:
                        ctx["page"] = reopen()
                        ctx["fl"], ctx["week"] = _open_create_page(ctx["page"], log), None
                    except InterruptedError:
                        raise
                    except Exception as e2:
                        msg2 = (str(e2).splitlines() or ["?"])[0][:200]
                        log(f"[Nhập CCS] [-] Không mở lại được CCS ({msg2}) -> dừng, các ô còn lại chưa nhập.")
                        results.append((it, f"LỖI: trang CCS bị sập, mở lại không được ({msg2})"))
                        done_ids = {id(x) for x, _ in results}
                        results += [(x, "LỖI: chưa nhập (CCS bị sập)") for x in items if id(x) not in done_ids]
                        return results
                    continue
                results.append((it, f"LỖI: {msg}"))
                log(f"[Nhập CCS] [-] {label}: {msg} ({time.time() - t0:.0f} giây)")
                break
    _stop_check(stop_event)
    if _page_alive(ctx["page"]):
        _verify_all(ctx, results, log)
        if any(st.startswith(("ok", "LỖI")) for _it, st in results):
            from app_config import save_result_screenshot
            save_result_screenshot(ctx["page"], "lich_truc_ccs", log)
    # Bấm 'Gửi thông báo tới Acs' từng tuần có trong lịch (anh HuyLV 03/11). 19/11: gửi cả tuần chỉ có ô 'đã có sẵn' –
    # tên thêm tay / lượt trước ghi xong mà gửi Acs lỗi thì vẫn được gửi; gửi lại nhiều lần không sao (anh xác nhận).
    # Chưa gửi được -> ⚠ vào kết quả. Ô LỖI (chưa ghi được) không tính.
    written = [i for i, (_it, st) in enumerate(results) if not st.startswith("LỖI")]
    if written:
        errors = send_acs(ctx, [results[i][0]["date"] for i in written], log, stop_event, reopen)
        for i in written:
            it, st = results[i]
            err = errors.get(week_key(it["date"]))
            if err:
                results[i] = (it, f"{st} - ⚠ chưa Gửi thông báo tới Acs ({err}), vào CCS bấm tay")
    return results


ACS_OK = "Gửi thông tin sang Acs thành công"
ACS_WAIT = 180          # giây chờ thông báo sau 1 lần bấm (CCS hay treo)
ACS_TRIES = 3

# Xóa chữ 'thành công' cũ còn trên trang trước khi bấm -> thấy lại là của lần bấm này
_ACS_CLEAR_JS = """t => { let n = 0; for (const el of document.querySelectorAll('body *')) {
    if (!el.children.length && (el.textContent || '').toLowerCase().includes(t)) { el.textContent = ''; n++; } } return n; }"""


def _acs_once(page, stop_event) -> str:
    """Bấm 'Gửi thông báo tới Acs' 1 lần, chờ tới ACS_WAIT giây thông báo thành công (hộp thoại hoặc chữ trên trang).
    Hộp thoại khác (vd hỏi xác nhận) -> đồng ý, chờ tiếp. -> 'ok' / lý do chưa được"""
    msgs = []

    def on_dialog(d):
        msgs.append(d.message or "")
        try:
            d.accept()
        except Exception:
            pass
    page.on("dialog", on_dialog)
    try:
        btn = _frame(page).locator("#btnSendACS")
        btn.wait_for(timeout=20000)
        _frame(page).evaluate(_ACS_CLEAR_JS, ACS_OK.lower())
        btn.click(no_wait_after=True)
        end = time.time() + ACS_WAIT
        while time.time() < end:
            _stop_check(stop_event)
            if any(ACS_OK.lower() in m.lower() for m in msgs):
                return "ok:dialog"      # hộp thoại trình duyệt đã đóng -> ảnh chụp không có dòng chữ
            try:
                text = _frame(page).evaluate("() => document.body ? document.body.innerText : ''")
            except Exception:
                text = ""               # trang đang tải lại
            if ACS_OK.lower() in text.lower():
                return "ok"
            page.wait_for_timeout(1000)
        return f"chờ {ACS_WAIT} giây chưa thấy '{ACS_OK}'" + (f" (CCS báo: {msgs[-1][:150]})" if msgs else "")
    finally:
        page.remove_listener("dialog", on_dialog)


def send_acs(ctx: dict, days: list, log, stop_event=None, reopen=None) -> dict:
    """Mỗi tuần có ô vừa ghi: mở 'Tạo lịch làm việc' đúng tuần -> bấm 'Gửi thông báo tới Acs' -> chờ thông báo thành công.
    CCS treo / lỗi -> thử lại (tối đa ACS_TRIES lần, trang sập thì reopen). -> {week_key: lý do chưa gửi được}"""
    errors = {}
    for day in sorted({d - datetime.timedelta(days=d.weekday()) for d in days}):
        res = ""
        for attempt in range(1, ACS_TRIES + 1):
            _stop_check(stop_event)
            log(f"[Gửi Acs] Tuần {day:%d/%m}: bấm 'Gửi thông báo tới Acs' (lần {attempt}/{ACS_TRIES}), chờ tối đa "
                f"{ACS_WAIT} giây...")
            try:
                if reopen and not _page_alive(ctx["page"]):
                    ctx["page"] = reopen()
                ctx["fl"] = _open_create_page(ctx["page"], log)
                _select_week(ctx["page"], ctx["fl"], day)
                ctx["week"] = week_key(day)
                res = _acs_once(ctx["page"], stop_event)
            except InterruptedError:
                raise
            except Exception as e:
                res = (str(e).splitlines() or ["?"])[0][:200]
            if res.startswith("ok"):
                log(f"[Gửi Acs] [+] Tuần {day:%d/%m}: ✔ {ACS_OK}."
                    + (" (CCS báo bằng hộp thoại – ảnh chụp không có dòng chữ này)" if res == "ok:dialog" else ""))
                from app_config import save_result_screenshot
                try:    # bảng nằm trong iframe cuộn riêng -> cuộn tới nút/dòng 'thành công' rồi mới chụp
                    _frame(ctx["page"]).locator("#btnSendACS").scroll_into_view_if_needed(timeout=3000)
                except Exception:
                    pass
                save_result_screenshot(ctx["page"], f"gui_acs_{day:%d%m}", log)
                break
            log(f"[Gửi Acs] [!] Tuần {day:%d/%m} lần {attempt}: {res}"
                + (" – thử lại." if attempt < ACS_TRIES else " – thôi, cần bấm tay."))
            if attempt < ACS_TRIES:
                time.sleep(5)           # CCS vừa treo -> nghỉ chút rồi mở lại trang
        if not res.startswith("ok"):
            errors[week_key(day)] = res
    return errors


def push_items(cfg: dict, draft_cells: dict, work: dict = None) -> tuple:
    """Bản nháp -> các ô cần nhập CCS (bỏ dòng hành chính sáng; người cả ngày Thứ 7 mà sáng làm Gọi đi không nhập ca chiều).
    work: phân việc từng người trong từng ca trên bản nháp (ưu tiên hơn cấu hình NV)"""
    by_id = {s["id"]: s for s in cfg["shifts"]}
    items, notes = [], []
    for (d_iso, sid), accs in draft_cells.items():
        shift = by_id.get(sid)
        if not shift or not accs or not shift.get("push", True):
            continue
        d = datetime.date.fromisoformat(d_iso)
        push = list(accs)
        if shift["days"] == "sat" and shift["kind"] == "pm":
            # Làm CẢ NGÀY mà buổi SÁNG làm Gọi đi thì không nhập ca chiều - để CCS vẫn chia việc gọi đi buổi sáng
            # (chiều làm gì cũng vậy); chỉ làm chiều, hoặc sáng làm Nghe thì nhập bình thường
            goi = goi_full_day(cfg, draft_cells, work, d_iso)
            held = [a for a in push if a.lower() in goi]
            if held:
                notes.append(f"{fmt_day(d)} {shift['name']}: không nhập {', '.join(held)} (cả ngày, buổi sáng làm Gọi đi - "
                             "phụ trách tự xếp ca chiều trên CCS cuối buổi sáng).")
            push = [a for a in push if a not in held]
        if not push:
            continue
        if not shift["ccs_row"] or not shift["ccs_dist"]:
            notes.append(f"{shift['name']}: chưa cấu hình dòng ca CCS / ca bộ chia việc -> bỏ qua {fmt_day(d)}.")
            continue
        items.append({"date": d, "row": shift["ccs_row"], "dist": shift["ccs_dist"], "accs": push, "shift": shift["name"]})
    return items, notes


# ==================== ẢNH THỨ 7 - CHỦ NHẬT ====================
def _esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


# 2 ca cùng ngày được phép cho 1 người: trực sớm + hành chính sáng, sáng + chiều (cả ngày), trực sớm + chiều.
# Còn lại (Ca 4, ca tối, ca khác, hoặc 2 ca cùng loại) là TRÙNG.
_COMPATIBLE_KINDS = {frozenset({"early", "am"}), frozenset({"am", "pm"}), frozenset({"early", "pm"})}


def kinds_conflict(kind_a: str, kind_b: str) -> bool:
    return frozenset({kind_a, kind_b}) not in _COMPATIBLE_KINDS


def find_conflicts(cfg: dict, cells: dict) -> list:
    """Người bị xếp 2 ca không được phép trong cùng 1 ngày -> [(acc, date_iso, tên ca 1, tên ca 2)]"""
    shifts = {s["id"]: s for s in cfg["shifts"]}
    by_day = {}
    for (d_iso, sid), accs in cells.items():
        if sid not in shifts:
            continue
        for a in accs:
            by_day.setdefault((a.lower(), d_iso), []).append((a, sid))
    out = []
    for (_low, d_iso), lst in by_day.items():
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                s1, s2 = shifts[lst[i][1]], shifts[lst[j][1]]
                if kinds_conflict(s1["kind"], s2["kind"]):
                    out.append((lst[i][0], d_iso, s1["name"], s2["name"]))
    return out


def allowed_groups(cfg: dict, acc: str) -> list:
    """Việc NV được cấu hình làm (tab NV Phòng 1). Acc ngoài danh sách -> cho chọn tất cả"""
    s = next((x for x in cfg["staff"] if x["acc"].lower() == acc.lower()), None)
    if not s:
        return [g for g, _ in GROUPS]
    return [g for g, _ in GROUPS if g in s["groups"]] or ["nghe"]


def config_primary(cfg: dict, acc: str) -> str:
    """Việc chính theo cấu hình NV: Nghe > Gọi đi > Mail > Chat"""
    s = next((x for x in cfg["staff"] if x["acc"].lower() == acc.lower()), None)
    return primary_group(s["groups"]) if s else "nghe"


def weekend_entries(draft: dict, cells: dict) -> list:
    """Các (acc, ngày, ca) Thứ 7 / Chủ nhật trong bản nháp - mỗi người trong mỗi ca được phân việc riêng"""
    days = {draft["dates"]["sat"].isoformat(), draft["dates"]["sun"].isoformat()}
    return [(a, d_iso, sid) for (d_iso, sid), accs in cells.items() if d_iso in days for a in accs]


def work_key(acc: str, d_iso: str, sid: str) -> tuple:
    return (acc.lower(), d_iso, sid)


def assign_extras(cfg: dict, draft: dict, cells: dict, keep: dict = None, rng=None, main: dict = None,
                  days: set = None) -> tuple:
    """
    Phân việc từng người trong từng ca Thứ 7 / CN: việc chính theo cấu hình NV (giữ bản đã sửa trong 'keep'),
    rồi chọn ngẫu nhiên đủ 'Số người kiêm Chat / Mail' của ca - CHỈ người có tick Chat / Mail trong cấu hình,
    hạn chế 1 người kiêm cả 2 (thiếu người thì cảnh báo). Trả về ({(acc_lower, ngày, ca): {"primary", "extras"}}, cảnh báo)
    main: {shift_id: {"chat": n, "mail": n}} - ca Thứ 7 ĐỦ NGƯỜI (theo '📊 Đề xuất số người'): n người làm CHÍNH Chat / Mail
    thay vì Nghe / Gọi kiêm thêm (chọn người có tick việc đó, ưu tiên người làm Nghe; không đủ người có tick -> kiêm như thường)
    """
    rng = rng or random.Random()
    keep = keep or {}
    shifts = {s["id"]: s for s in cfg["shifts"]}
    groups = {s["acc"].lower(): s["groups"] for s in cfg["staff"]}
    work, warnings = {}, []
    # days: các ngày cần phân việc (mặc định Thứ 7 + CN của bản nháp tuần; lịch trực lễ truyền các ngày lễ, draft = None)
    sat_iso = draft["dates"]["sat"].isoformat() if draft else ""
    days = set(days) if days is not None else {sat_iso, draft["dates"]["sun"].isoformat()}
    # Người trực sớm hiện ở dải riêng trên ảnh -> không chọn họ kiêm Chat / Mail của ca hành chính sáng
    early_sat = {a for sid_, s in shifts.items() if s["days"] == "sat" and s["kind"] == "early"
                 for a in cells.get((sat_iso, sid_), [])}
    for acc, d_iso, sid in [(a, d, s) for (d, s), accs in cells.items() if d in days for a in accs]:
        k = work_key(acc, d_iso, sid)
        old = keep.get(k)
        work[k] = {"primary": old["primary"] if old else config_primary(cfg, acc), "extras": []}
    for sid, want in (main or {}).items():
        accs = cells.get((sat_iso, sid), [])
        for g in ("chat", "mail"):
            n = int(want.get(g, 0)) - sum(1 for a in accs if work[work_key(a, sat_iso, sid)]["primary"] == g)
            if n <= 0:
                continue
            cands = [a for a in accs if work_key(a, sat_iso, sid) not in keep and g in groups.get(a.lower(), [])
                     and work[work_key(a, sat_iso, sid)]["primary"] in ("nghe", "goi")
                     and not (sid == SAT_AM_ID and a in early_sat)]
            nghe_first = [a for a in cands if work[work_key(a, sat_iso, sid)]["primary"] == "nghe"]
            pool = nghe_first if len(nghe_first) >= n else cands
            pick = rng.sample(pool, min(n, len(pool)))
            for a in pick:
                work[work_key(a, sat_iso, sid)]["primary"] = g
            if len(pick) < n:
                warnings.append(f"{fmt_day(draft['dates']['sat'])} - {shifts[sid]['name'] if sid in shifts else sid}: đề xuất "
                                f"{int(want.get(g, 0))} người làm chính {GROUP_LABEL[g]} nhưng chỉ có {len(pick)} người có tick "
                                f"{GROUP_LABEL[g]} -> phần còn lại cho kiêm.")
    for (d_iso, sid), accs in cells.items():
        shift = shifts.get(sid)
        if not shift or not accs or d_iso not in days:
            continue
        taken = set()
        for g in ("chat", "mail"):
            need = int(shift.get(f"{g}_count", 0))
            if not need:
                continue
            have = [a for a in accs if work[work_key(a, d_iso, sid)]["primary"] == g]
            need -= len(have)
            free = [a for a in accs if a not in have and work[work_key(a, d_iso, sid)]["primary"] not in ("chat", "mail")
                    and not (sid == SAT_AM_ID and d_iso == sat_iso and a in early_sat)]
            able = [a for a in free if g in groups.get(a.lower(), []) and a not in taken]
            if need > 0 and len(able) < need:   # người có tick nhưng đã kiêm việc kia -> cho kiêm cả 2 còn hơn thiếu
                able += [a for a in free if g in groups.get(a.lower(), []) and a in taken and a not in able]
            pick = rng.sample(able, min(need, len(able))) if need > 0 else []
            if need > len(pick):        # chỉ giao cho người được cấu hình làm việc đó (tab NV Phòng 1) -> thiếu thì báo
                warnings.append(f"{fmt_day(datetime.date.fromisoformat(d_iso))} - {shift['name']}: cần {need + len(have)} "
                                f"người kiêm {GROUP_LABEL[g].lower()}, ca chỉ có {len(have) + len(pick)} người có tick "
                                f"{GROUP_LABEL[g]} ở tab NV Phòng 1 - tick thêm hoặc đổi người trên bảng kéo thả.")
            for a in pick:
                work[work_key(a, d_iso, sid)]["extras"].append(g)
                taken.add(a)
    return work, warnings


def _work_of(work: dict, cfg: dict, acc: str, d_iso: str, sid: str) -> dict:
    return (work or {}).get(work_key(acc, d_iso, sid)) or {"primary": config_primary(cfg, acc), "extras": []}


SESSIONS = {"Sáng": ("early", "am"), "Chiều": ("pm", "ca4")}     # buổi trên sheet 2.1: Sáng 7h30-12h, Chiều 12h-20h


def staff_by_session(cfg: dict, cells: dict, work: dict, sat_iso: str) -> dict:
    """Người làm Nghe / Gọi đi từng buổi Thứ 7 (như cột NV Nghe / NV Gọi của sheet 2.1):
    Sáng = trực sớm + ca sáng (gồm người tăng cường), Chiều = ca Chiều + Ca 4. Mỗi người tính 1 lần / buổi theo việc chính
    (người trực sớm lấy việc ở ca trực sớm); không tính phụ trách, người làm Mail / Chat.
    -> {"Sáng": {"nghe": [acc], "goi": [acc]}, "Chiều": {...}}"""
    leads = {x["acc"].lower() for x in cfg["leads"]}
    out = {}
    for name, kinds in SESSIONS.items():
        seen, res = set(), {"nghe": [], "goi": []}
        for kind in kinds:
            for s in cfg["shifts"]:
                if s["days"] != "sat" or s["kind"] != kind:
                    continue
                for a in cells.get((sat_iso, s["id"]), []):
                    if a.lower() in seen or a.lower() in leads:
                        continue
                    seen.add(a.lower())
                    p = _work_of(work, cfg, a, sat_iso, s["id"])["primary"]
                    if p in res:
                        res[p].append(a)
        out[name] = res
    return out


def finalized_session_staff(day: datetime.date):
    """Lịch Thứ 7 ngày 'day' đã CHỐT (nút ✔ Chốt lịch) -> (staff_by_session, có lưu phân việc không). Chưa chốt -> (None, False)"""
    done = load_done().get(day.isoformat())
    if not done or not any(not k.startswith("_") and v for k, v in done.items()):
        return None, False
    d_iso = day.isoformat()
    cells = {(d_iso, sid): accs for sid, accs in done.items() if not sid.startswith("_")}
    saved = done.get("_work") or {}
    work = {work_key(a, d_iso, sid): _saved_work(w) for sid, m in saved.items() for a, w in m.items()}
    return staff_by_session(load_cfg(), cells, work, d_iso), bool(saved)


def _saved_work(w) -> dict:
    """Phân việc đã lưu khi chốt: bản cũ chỉ lưu việc chính (chuỗi), bản mới lưu {"primary", "extras"}"""
    if isinstance(w, dict):
        out = {"primary": w.get("primary") or "nghe", "extras": list(w.get("extras") or [])}
        if w.get("auto"):
            out["auto"] = True      # người tool tự thêm khi đồng bộ từ CCS, phân Nghe mặc định -> Xếp lịch bôi vàng, cần xem lại
        return out
    return {"primary": str(w or "nghe"), "extras": []}


def load_finalized(cfg: dict, base: datetime.date, swaps: list = None):
    """Lịch đã chốt của tuần đang xếp (Thứ 7, CN + Thứ 2-6 tuần sau) -> (bản nháp, phân việc, lúc chốt); chưa chốt -> None.
    Nhóm đi làm / phụ trách / ghi chú đổi lịch tính lại theo cấu hình + đổi lịch hiện tại"""
    dates = plan_dates(base)
    done = load_done()
    if not any(done.get(x.isoformat()) for x in dates["all"]):
        return None
    sat = dates["sat"]
    cells = {}
    for x in dates["all"]:
        rec = done.get(x.isoformat(), {})
        for s in cfg["shifts"]:
            if s["days"] == day_kind(x):
                cells[(x.isoformat(), s["id"])] = list(rec.get(s["id"], []))
    work = {}
    for x in (sat, dates["sun"]):
        for sid, m in (done.get(x.isoformat(), {}).get("_work") or {}).items():
            for a, w in m.items():
                work[work_key(a, x.isoformat(), sid)] = _saved_work(w)
    swaps = load_swaps() if swaps is None else swaps
    group, swap_notes = sat_group(cfg, swaps, sat)
    lead, lead_note = sat_lead(cfg, swaps, sat)
    lead_low = {x["acc"].lower() for x in cfg["leads"]}
    draft = {"dates": dates, "cells": cells, "warnings": [], "group": [a for a in group if a.lower() not in lead_low],
             "swap_notes": swap_notes, "lead": lead, "lead_note": lead_note, "parity": parity_of(sat, cfg),
             "boost": bool(done.get(sat.isoformat(), {}).get("_boost"))}
    at = next((done[x.isoformat()].get("_at") for x in dates["all"] if done.get(x.isoformat(), {}).get("_at")), "")
    # đồng bộ tự động từ CCS (Tự động cấu hình trực – rà soát) -> nhắc trên Xếp lịch
    for x in dates["all"]:
        for n in done.get(x.isoformat(), {}).get("_sync") or []:
            draft["warnings"].append(f"{fmt_day(x)}: {n}")
    return draft, work, at


def goi_full_day(cfg: dict, cells: dict, work: dict, sat_iso: str) -> set:
    """Người làm cả ngày Thứ 7 mà buổi SÁNG làm Gọi đi (việc chính ở ca hành chính sáng) -> không nhập ca chiều lên CCS
    (để CCS vẫn chia việc gọi đi buổi sáng), phụ trách tự xếp ca chiều cuối buổi sáng. -> {acc_lower}"""
    pm = {a.lower() for s in cfg["shifts"] if s["days"] == "sat" and s["kind"] == "pm"
          for a in cells.get((sat_iso, s["id"]), [])}
    return {a.lower() for a in cells.get((sat_iso, SAT_AM_ID), [])
            if a.lower() in pm and _work_of(work, cfg, a, sat_iso, SAT_AM_ID)["primary"] == "goi"}


# ---- Giờ của ca (để ảnh không xếp ca 8h-16h chung dải 'Sáng 8h – 12h') ----
_HOURS_RE = re.compile(r"(\d{1,2})\s*h\s*(\d{2})?\s*[-–]\s*(\d{1,2})\s*h\s*(\d{2})?", re.I)
BAND_HOURS = {"early": (450, 690), "am": (480, 720), "pm": (780, 1020), "ca4": (720, 1200), "evening": (1200, 1440)}


def parse_hours(text: str):
    """'Trực kỹ thuật (CN: 08h - 16h)' -> (480, 960) phút trong ngày; không có giờ -> None"""
    m = _HOURS_RE.search(text or "")
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2) or 0), int(m.group(3)) * 60 + int(m.group(4) or 0)


def fmt_hours(h) -> str:
    def _f(x):
        hh, mm = divmod(x, 60)
        return f"{hh}h{mm:02d}" if mm else f"{hh}h"
    return f"{_f(h[0])} – {_f(h[1])}"


def kind_from_hours(shift: dict, fallback: str = "other") -> str:
    """Loại ca suy ra từ GIỜ ca (dòng ca CCS / tên ca) – không cho chọn tay nữa (anh HuyLV 19/11: Sáng / Chiều / Tối chỉ là
    cách gọi, CCS chạy theo ca + giờ). Ra đúng loại đang đặt của 15/16 ca cấu hình 05/11 (Ca 4 lễ 12h-21h: Tối -> Ca 4).
    Không đọc được giờ -> giữ loại cũ (fallback)."""
    h = shift_hours(shift)
    if not h:
        return fallback
    start, end = h
    if start < 8 * 60:
        return "early"                  # 7h30-11h30, Ca 3 Plus 7h30-16h30
    if end >= 22 * 60:
        return "evening"                # 20h-24h, 21h-24h, Ca 6 16h-24h
    if 12 * 60 <= start < 13 * 60:
        return "ca4"                    # 12h-20h, 12h-21h
    if start >= 13 * 60 and end <= 17 * 60:
        return "pm"                     # 13h-17h
    if start >= 8 * 60 and end <= 12 * 60:
        return "am"                     # 8h-12h
    return "other"                      # ca dài vắt nhiều buổi: 8h-16h, 8h-17h, 9h30-18h30


def shift_hours(shift: dict):
    """Giờ thật của ca: theo dòng ca CCS (đúng nhất), không có thì theo tên ca. Ca KHÔNG nhập CCS (vd Thứ 7 hành chính
    sáng 8h-12h – lịch chung của công ty) -> theo tên ca trước: dòng ca CCS của ca này không dùng, có thể còn để dòng
    của ca khác (vd 'AC (Thứ 7: 7h30-11h30)' của trực sớm – anh HuyLV 27/10)"""
    if shift.get("push", True) is False:
        return parse_hours(shift.get("name")) or parse_hours(shift.get("ccs_row"))
    return parse_hours(shift.get("ccs_row")) or parse_hours(shift.get("name"))


def hours_mismatch(cfg: dict) -> list:
    """Ca có giờ trong tên khác giờ của dòng ca CCS -> cảnh báo (vd tên '(8h-12h)' mà dòng CCS 08h - 16h)"""
    out = []
    for s in cfg["shifts"]:
        a, b = parse_hours(s["name"]), parse_hours(s.get("ccs_row"))
        if a and b and a != b:
            out.append(f"Ca '{s['name']}': tên ghi {fmt_hours(a)} nhưng dòng ca CCS '{s['ccs_row']}' là {fmt_hours(b)} - "
                       "sửa tên ca ở tab Ca trực cho đúng (ảnh lấy giờ theo dòng ca CCS).")
    return out


def _short_name(name: str) -> str:
    """Tên ca bỏ giờ (giờ ghi riêng theo dòng ca CCS): 'Ca 5 (Thứ 7, CN: 20h00 - 24h)' -> 'Ca 5 (Thứ 7, CN)'"""
    t = _HOURS_RE.sub("", name)
    t = re.sub(r"\s*[:\-–,]\s*\)", ")", t)              # '(CN: )' -> '(CN)'
    t = re.sub(r"\(\s*\)", "", t).strip(" -–·,:")
    return t or name


def is_adhoc_shift(shift: dict) -> bool:
    """Ca anh tự thêm ở tab Ca trực (id 'ca<số>'), xếp tay khi phát sinh – khác các ca có sẵn xoay vòng (t7_, cn_, t26_, le_)"""
    return not str(shift.get("id", "")).startswith(("t7_", "cn_", "t26_", "le_"))


def build_image_html(cfg: dict, draft: dict, cells: dict, work: dict = None) -> str:
    """Bảng ảnh gửi NV: dải buổi (trực sớm / sáng / chiều / Ca 4 / tối...), dòng theo nhóm việc, tên xếp lưới 3 cột.
    work: phân việc từng người trong từng ca {(acc_lower, ngày, ca): {"primary", "extras"}} (thiếu -> theo cấu hình NV)"""
    sat, sun = draft["dates"]["sat"], draft["dates"]["sun"]
    shifts = {s["id"]: s for s in cfg["shifts"]}
    pm_sat = {a.lower() for sid, s in shifts.items() if s["days"] == "sat" and s["kind"] == "pm"
              for a in cells.get((sat.isoformat(), sid), [])}
    morning_sat = {a.lower() for a in cells.get((sat.isoformat(), SAT_AM_ID), [])}
    pm_sat &= morning_sat               # 'cả ngày' = vừa làm sáng vừa làm chiều
    goi_pm = goi_full_day(cfg, cells, work, sat.isoformat())
    notes = draft.get("swap_notes", {})
    group_low = {a.lower() for a in draft.get("group", [])}
    lead_low = {x["acc"].lower() for x in cfg["leads"]}
    # Mỗi người được vẽ theo (acc, ngày, ca) để lấy đúng việc chính / việc kiêm của họ TRONG CA ĐÓ
    def chip(e, *, full=False, morning=False):
        acc, d_iso, sid = e
        w = _work_of(work, cfg, acc, d_iso, sid)
        tags = []
        if full:
            tags.append(('full', "cả ngày"))
        on_sat = d_iso == sat.isoformat()
        is_pm = shifts.get(sid, {}).get("kind") == "pm"
        if notes.get(acc.lower()):
            # Đổi lịch chỉ là chuyện Thứ 7 (không gắn ở ca Chủ nhật); người cả ngày chỉ ghi 1 lần ở buổi sáng
            if on_sat and not (is_pm and acc.lower() in pm_sat):
                tags.append(('swap', notes[acc.lower()]))
        elif on_sat and acc.lower() not in group_low and acc.lower() not in lead_low:
            tags.append(('boost', "tăng cường"))        # không thuộc nhóm đi làm Thứ 7 tuần này
        tags += [('ex', f"+ {GROUP_LABEL[g].lower()}") for g in w["extras"] if g != w["primary"]]
        # Chỉ ở ca Chiều Thứ 7 (cùng người làm ca khác, vd Ca 4 Chủ nhật, thì không gắn)
        if (not morning and acc.lower() in goi_pm and d_iso == sat.isoformat()
                and shifts.get(sid, {}).get("kind") == "pm"):
            tags.append(('note', "PT xếp ca chiều"))
        t = "".join(f'<span class="tag {k}">{_esc(v)}</span>' for k, v in tags)
        return f'<div class="nm"><b>{_esc(acc)}</b>{t}</div>'

    def names(entries, full_of=None, morning=False):
        if not entries:
            return ""
        return '<div class="grid">' + "".join(
            chip(e, full=bool(full_of and full_of(e)), morning=morning) for e in entries) + "</div>"

    def by_group(entries):
        rows = {}
        for e in entries:
            rows.setdefault(_work_of(work, cfg, *e)["primary"], []).append(e)
        return rows

    # Ca có giờ thật khác giờ của dải cùng loại (vd Chủ nhật 8h-16h so với dải Sáng 8h-12h):
    #   - ngày đó chỉ có ca lệch giờ này trong dải -> vẫn chung dải, tiêu đề dải TÁCH theo cột (Thứ 7 '8h – 12h' | CN '8h – 16h')
    #   - ngày đó còn ca khác cùng loại có người -> vẽ dải riêng ghi đúng giờ (để 2 giờ khác nhau không chung 1 ô)
    # Ca phát sinh (anh tự thêm ở tab Ca trực, xếp tay: Ca 3, Ca 5, Ca 6, trực kỹ thuật...) -> dải RIÊNG ghi đúng tên ca,
    # không gộp vào dải chung (Tối / Ca 4...) để nhìn ra ngay
    adhoc = {sid for sid, s in shifts.items() if s["days"] in ("sat", "sun") and is_adhoc_shift(s)}
    odd = {}
    for sid, s in shifts.items():
        h = shift_hours(s)
        if sid in adhoc:
            continue
        if s["days"] in ("sat", "sun") and s["kind"] in BAND_HOURS and sid != SAT_AM_ID and h and h != BAND_HOURS[s["kind"]]:
            odd[sid] = h
    merged, sep = {}, {}
    for kind in BAND_HOURS:
        for dk, d in (("sat", sat), ("sun", sun)):
            o = [sid for sid in odd if shifts[sid]["kind"] == kind and shifts[sid]["days"] == dk]
            normal_used = any(cells.get((d.isoformat(), sid)) for sid, s in shifts.items()
                              if s["kind"] == kind and s["days"] == dk and sid not in odd and sid not in adhoc)
            if len(o) == 1 and not normal_used:
                if cells.get((d.isoformat(), o[0])):
                    merged[(kind, dk)] = odd[o[0]]
            else:
                sep.update({sid: odd[sid] for sid in o})
    BAND_NAME = {"early": "Trực sớm", "am": "Sáng", "pm": "Chiều", "ca4": "Ca 4 ·", "evening": "Tối"}

    def band_title(kind):
        """(tiêu đề cột Thứ 7, tiêu đề cột CN) - giống nhau thì vẽ 1 ô trải hết bảng"""
        return tuple(f"{BAND_NAME[kind]} {fmt_hours(merged.get((kind, dk), BAND_HOURS[kind]))}" for dk in ("sat", "sun"))

    def collect(day, kind, skip=()):
        return [(a, day.isoformat(), sid) for sid, s in shifts.items() if s["days"] == day_kind(day) and s["kind"] == kind
                and sid not in sep and sid not in adhoc for a in cells.get((day.isoformat(), sid), []) if a.lower() not in skip]

    bands = []      # (tiêu đề, [(tên dòng, html thứ 7, html CN)])
    is_full = lambda e: e[0].lower() in pm_sat

    def add_band(title, sat_e, sun_e, split_groups=True, full_of=None, morning=False, row_name="Tất cả kênh"):
        if not sat_e and not sun_e:
            return
        rows = []
        if split_groups:
            gs, gu = by_group(sat_e), by_group(sun_e)
            for g, lab in GROUPS:
                if gs.get(g) or gu.get(g):
                    rows.append((lab, names(gs.get(g, []), full_of, morning), names(gu.get(g, []))))
        else:
            rows.append((row_name, names(sat_e, full_of, morning), names(sun_e)))
        bands.append((title, rows))

    def add_odd(kind, **kw):
        """Các ca lệch giờ không gộp được của loại 'kind': mỗi ca 1 dải, tiêu đề = tên ca (bỏ giờ cũ trong tên) + giờ thật"""
        for sid, h in sep.items():
            s = shifts[sid]
            if s["kind"] != kind:
                continue
            d = sat if s["days"] == "sat" else sun
            ents = [(a, d.isoformat(), sid) for a in cells.get((d.isoformat(), sid), [])]
            name = _short_name(s["name"])
            single = kind in ("ca4", "evening") and len(ents) <= 1
            add_band(f"{name} · {fmt_hours(h)}", ents if s["days"] == "sat" else [], ents if s["days"] == "sun" else [],
                     split_groups=not single, row_name="Nghe + care chat tất cả các kênh", **kw)

    early_low = {a.lower() for sid, s in shifts.items() if s["days"] == "sat" and s["kind"] == "early"
                 for a in cells.get((sat.isoformat(), sid), [])}
    add_band(band_title("early"), collect(sat, "early"), collect(sun, "early"), full_of=is_full, morning=True)
    add_odd("early", full_of=is_full, morning=True)
    # Sáng: người trực sớm đã hiện ở dải trên (vẫn tính trong số người hành chính sáng); người cả ngày đứng trước
    sat_am = [(a, sat.isoformat(), SAT_AM_ID) for a in cells.get((sat.isoformat(), SAT_AM_ID), []) if a.lower() not in early_low]
    sat_am.sort(key=lambda e: not is_full(e))
    add_band(band_title("am"), sat_am, collect(sun, "am"), full_of=is_full, morning=True)
    add_odd("am", full_of=is_full, morning=True)
    add_band(band_title("pm"), collect(sat, "pm"), collect(sun, "pm"))
    add_odd("pm")
    # Ca 4 / ca tối: mỗi ngày chỉ 1 người thì người đó nghe + care chat tất cả các kênh; nhiều người thì chia theo việc
    for kind in ("ca4", "evening"):
        se, su = collect(sat, kind), collect(sun, kind)
        add_band(band_title(kind), se, su, split_groups=max(len(se), len(su)) > 1, row_name="Nghe + care chat tất cả các kênh")
        add_odd(kind)
    for sid, s in shifts.items():
        if s["kind"] == "other" and s["days"] in ("sat", "sun") and sid not in adhoc:
            d = sat if s["days"] == "sat" else sun
            ents = [(a, d.isoformat(), sid) for a in cells.get((d.isoformat(), sid), [])]
            add_band(s["name"], ents if s["days"] == "sat" else [], ents if s["days"] == "sun" else [], split_groups=False)
    # Ca phát sinh: mỗi ca 1 dải 'Tên ca · giờ', theo giờ bắt đầu; 1 người -> nghe + care chat tất cả các kênh
    for sid in sorted(adhoc, key=lambda x: (shift_hours(shifts[x]) or (24 * 60, 0))[0]):
        s = shifts[sid]
        d = sat if s["days"] == "sat" else sun
        ents = [(a, d.isoformat(), sid) for a in cells.get((d.isoformat(), sid), [])]
        h = shift_hours(s)
        name = _short_name(s["name"])
        add_band(f"{name} · {fmt_hours(h)}" if h else s["name"], ents if s["days"] == "sat" else [],
                 ents if s["days"] == "sun" else [], split_groups=len(ents) > 1, row_name="Nghe + care chat tất cả các kênh")

    lead = draft.get("lead") or "?"
    lead_txt = f"{_esc(lead)}" + (f" ({_esc(draft['lead_note'].replace('thay', 'làm thay'))})" if draft.get("lead_note") else "")
    body = []
    for title, rws in bands:
        if isinstance(title, tuple) and title[0] != title[1]:
            # Giờ 2 ngày khác nhau -> tiêu đề dải tách theo cột (cột CN ghi giờ của Chủ nhật)
            body.append(f'<tr><td class="band" colspan="2">{_esc(title[0])}</td><td class="band">{_esc(title[1])}</td></tr>')
        else:
            body.append(f'<tr><td class="band" colspan="3">{_esc(title[0] if isinstance(title, tuple) else title)}</td></tr>')
        for lab, hs, hu in rws:
            body.append(f'<tr><td class="lbl">{_esc(lab)}</td><td>{hs}</td><td>{hu}</td></tr>')
    wk = sat.isocalendar()[1]
    # Nhắc phụ trách: người cả ngày mà sáng làm Gọi đi chưa có ca chiều trên CCS -> phụ trách tự xếp cuối buổi sáng
    goi_names = [a for a in cells.get((sat.isoformat(), SAT_AM_ID), []) if a.lower() in goi_pm]
    alert = (f'<div class="alert">⚠ Phụ trách xếp ca chiều 13h – 17h trên CCS cuối buổi sáng Thứ 7 cho: '
             f'<b>{_esc(", ".join(goi_names))}</b> (sáng làm Gọi đi nên chưa nhập sẵn ca chiều - nhập sẵn thì CCS không chia '
             f'việc gọi đi buổi sáng)</div>') if goi_names else ""
    boost_txt = (" · <b>TĂNG CƯỜNG CẢ BỘ PHẬN</b> (nhóm nghỉ tuần này đi làm buổi sáng)" if draft.get("boost") else "")
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
body{{margin:0;background:#ffffff;font-family:'Segoe UI',Arial,sans-serif;color:#1f2937}}
#roster{{width:980px;padding:22px 26px;background:#ffffff}}
h1{{font-size:21px;margin:0 0 6px;color:#0c447c;font-weight:600}}
.sub{{font-size:14px;color:#374151;margin:0 0 14px}} .sub b{{color:#0c447c}}
table{{width:100%;border-collapse:collapse;table-layout:fixed;font-size:13px}}
th,td{{border:1px solid #cbd5e1;padding:7px 8px;vertical-align:top;text-align:left}}
th{{background:#0c447c;color:#ffffff;font-weight:600;font-size:14px}}
.band{{background:#e6f1fb;color:#0c447c;font-weight:600;font-size:13.5px}}
.lbl{{color:#475569;font-weight:600}}
.grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:5px}}
.nm{{background:#f1f5f9;border-radius:6px;padding:4px 7px;line-height:1.45}}
.nm b{{font-weight:600;color:#111827;margin-right:3px}}
.tag{{display:inline-block;font-size:11px;padding:0 6px;border-radius:5px;margin:1px 2px 0 0}}
.full{{background:#eaf3de;color:#27500a}} .swap{{background:#faeeda;color:#633806}}
.ex{{background:#eeedfe;color:#3c3489}} .note{{background:#fde2e1;color:#791f1f}} .boost{{background:#dff3f6;color:#0b4f5c}}
.legend{{font-size:12px;color:#475569;margin-top:10px;line-height:1.8}}
.alert{{background:#fde2e1;color:#791f1f;border-left:4px solid #dc2626;border-radius:4px;padding:7px 10px;margin:0 0 12px;font-size:13.5px}}
.alert b{{color:#7f1d1d}}
</style></head><body><div id="roster">
<h1>Lịch trực Thứ 7 – Chủ nhật · Tuần {wk} ({sat:%d/%m} – {sun:%d/%m/%Y}) · Phòng 1</h1>
<p class="sub">Người phụ trách: <b>{lead_txt}</b> · Đi làm Thứ 7: <b>{PARITY_LABEL[draft['parity']]}</b>{boost_txt}</p>
{alert}
<table><colgroup><col style="width:15%"><col style="width:57%"><col style="width:28%"></colgroup>
<thead><tr><th>Ca / việc</th><th>Thứ 7 · {sat:%d/%m}</th><th>Chủ nhật · {sun:%d/%m}</th></tr></thead>
<tbody>{''.join(body)}</tbody></table>
<div class="legend"><span class="tag full">cả ngày</span> làm cả sáng và chiều ·
<span class="tag swap">thay X</span> đổi lịch, tuần sau trả lượt · <span class="tag ex">+ chat</span> kiêm thêm việc ·
<span class="tag boost">tăng cường</span> tuần này không đến lượt, đi làm tăng cường ·
<span class="tag note">PT xếp ca chiều</span> làm cả ngày, sáng Gọi đi - phụ trách xếp ca chiều trên CCS cuối buổi sáng ·
Ca 4 / ca tối chỉ có 1 người thì người đó nghe + care chat tất cả các kênh</div>
</div></body></html>"""


def build_weekday_image_html(cfg: dict, draft: dict, cells: dict) -> str:
    """Ảnh riêng các ca Thứ 2-6 (tách khỏi ảnh Thứ 7 - CN cho dễ nhìn): mỗi dòng 1 ca (sắp theo giờ bắt đầu), mỗi cột 1 ngày.
    Ca cả tuần không có ai thì bỏ. Trả về "" nếu không có ai"""
    days = list(draft["dates"]["wd"])
    shifts = [s for s in cfg["shifts"] if s["days"] == "wd"
              and any(cells.get((d.isoformat(), s["id"])) for d in days)]
    if not shifts:
        return ""
    shifts.sort(key=lambda s: (shift_hours(s) or (24 * 60, 0))[0])
    names = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6"]
    head = "".join(f"<th>{names[d.weekday()]} · {d:%d/%m}</th>" for d in days)
    body = []
    for s in shifts:
        h = shift_hours(s)
        title = _short_name(s["name"])
        lab = f'<b>{_esc(title)}</b>' + (f'<div class="hrs">{_esc(fmt_hours(h))}</div>' if h else "")
        tds = []
        for d in days:
            accs = cells.get((d.isoformat(), s["id"])) or []
            tds.append("<td>" + ("".join(f'<div class="nm">{_esc(a)}</div>' for a in accs)
                                 or '<span class="none">–</span>') + "</td>")
        body.append(f'<tr><td class="lbl">{lab}</td>{"".join(tds)}</tr>')
    wk = days[0].isocalendar()[1]
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
body{{margin:0;background:#ffffff;font-family:'Segoe UI',Arial,sans-serif;color:#1f2937}}
#roster{{width:980px;padding:22px 26px;background:#ffffff}}
h1{{font-size:21px;margin:0 0 14px;color:#0c447c;font-weight:600}}
table{{width:100%;border-collapse:collapse;table-layout:fixed;font-size:13px}}
th,td{{border:1px solid #cbd5e1;padding:7px 8px;vertical-align:top;text-align:left}}
th{{background:#0c447c;color:#ffffff;font-weight:600;font-size:14px}}
.lbl{{background:#e6f1fb;color:#0c447c}} .lbl b{{font-weight:600;font-size:13.5px}}
.hrs{{color:#475569;font-size:12px;margin-top:2px}}
.nm{{background:#f1f5f9;border-radius:6px;padding:4px 7px;margin-bottom:4px;font-weight:600;color:#111827}}
.none{{color:#94a3b8}}
</style></head><body><div id="roster">
<h1>Lịch trực ca ngày thường · Tuần {wk} (Thứ 2 {days[0]:%d/%m} – Thứ 6 {days[-1]:%d/%m/%Y}) · Phòng 1</h1>
<table><colgroup><col style="width:20%"><col span="5" style="width:16%"></colgroup>
<thead><tr><th>Ca</th>{head}</tr></thead>
<tbody>{''.join(body)}</tbody></table>
</div></body></html>"""


def render_png(html: str, path: str, width: int = 1040) -> str:
    """Vẽ HTML thành ảnh PNG bằng Chrome (Playwright). width: bề ngang khung (ảnh lịch lễ nhiều ngày thì rộng hơn).
    Trả về đường dẫn đã lưu (thư mục bị chặn ghi -> thư mục dự phòng)"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport={"width": width, "height": 900}, device_scale_factor=2)
            page.set_content(html, wait_until="load")
            data = page.locator("#roster").screenshot()
        finally:
            browser.close()

    def _write(p_out):
        with open(p_out, "wb") as f:
            f.write(data)
    return save_output_file(_write, path)


def copy_image_to_clipboard(path: str):
    """Copy ảnh vào bộ nhớ tạm Windows (dán vào Vala / Zalo bằng Ctrl+V)"""
    import subprocess
    ps = ("Add-Type -AssemblyName System.Windows.Forms; Add-Type -AssemblyName System.Drawing; "
          f"$img = [System.Drawing.Image]::FromFile('{path}'); [System.Windows.Forms.Clipboard]::SetImage($img); $img.Dispose()")
    subprocess.run(["powershell", "-NoProfile", "-STA", "-Command", ps], check=True, capture_output=True,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=30)


def output_path(name: str) -> str:
    return os.path.join(get_output_dir(), name)


# ==================== LỊCH TRỰC LỄ ====================
HOLIDAY_KEY = "roster_holiday"      # kế hoạch trực lễ đang dùng (import từ file): {"title", "source", "days": [...]}


def _parse_count(v) -> int:
    """'10(Huyđộng7)' -> 10; trống / chữ -> 0"""
    m = re.match(r"\s*(\d+)", "" if v is None else str(v))
    return int(m.group(1)) if m else 0


def _cell_date(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", str(v or ""))
    if m:
        try:
            return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def parse_holiday_file(path: str) -> list:
    """
    File kế hoạch số lượng NV trực lễ của phòng: mỗi khối = 1 đợt lễ, tiêu đề 'Phòng | Ca làm việc | <các ngày>' (ngày dạng
    'Thứ 6 13/02/2026' hoặc ô ngày), dòng 'Âm lịch 26/12', các dòng Phòng 1 / Phòng 2 x Ca 1 / Ca 2, số dạng 4 hoặc
    '10(Huyđộng7)'. CHỈ ĐỌC PHÒNG 1. Ô gộp trải xuống cả Phòng 2 = 2 phòng chung 1 số -> Phòng 1 xếp, tính vào Ca 1;
    ô gộp Ca 1 + Ca 2 -> tính vào Ca 1.
    -> [{"title", "sheet", "days": [{"date": iso, "lunar", "ca1", "ca2", "shared"}]}] (khối mới nhất trước)
    """
    import warnings as _w
    from openpyxl import load_workbook
    with _w.catch_warnings():
        _w.simplefilter("ignore")
        wb = load_workbook(path, data_only=True)
    blocks = []
    for ws in wb.worksheets:
        merged = list(ws.merged_cells.ranges)

        def rng_of(r, c):
            return next((m for m in merged if m.min_row <= r <= m.max_row and m.min_col <= c <= m.max_col), None)

        def val(r, c):
            m = rng_of(r, c)
            return ws.cell(m.min_row, m.min_col).value if m else ws.cell(r, c).value
        heads = [c for row in ws.iter_rows() for c in row if norm(c.value) == "phòng"]
        for head in heads:
            top, col0 = head.row, head.column
            m = rng_of(top, col0)
            hdr_bottom = m.max_row if m and m.max_row > top else top + 1
            dates = {}                                  # cột -> ngày
            for r in range(top, hdr_bottom + 1):
                for cc in range(col0 + 1, ws.max_column + 1):
                    d = _cell_date(ws.cell(r, cc).value)
                    if d and cc not in dates and d not in dates.values():
                        dates[cc] = d
            if not dates:
                continue
            dates, fixes = _fix_years(dates)
            lunar = {}
            for r in range(top, hdr_bottom + 2):
                for cc in dates:
                    mm = re.search(r"âm\s*lịch\s*(\d{1,2}\s*/\s*\d{1,2})", str(ws.cell(r, cc).value or ""), re.I)
                    if mm and cc not in lunar:
                        lunar[cc] = mm.group(1).replace(" ", "")
            first_date_col = min(dates)
            ca_col = next((cc for r in range(top, hdr_bottom + 1) for cc in range(col0, first_date_col)
                           if "ca làm việc" in norm(ws.cell(r, cc).value)), col0 + 1)
            # Các dòng dưới tiêu đề tới khi gặp khối khác / hết dòng phòng
            room_rows = []
            for r in range(hdr_bottom + 1, min(ws.max_row, hdr_bottom + 20) + 1):
                room = norm(val(r, col0))
                if room == "phòng":
                    break
                if room.startswith("phòng"):
                    room_rows.append((r, room, norm(val(r, ca_col))))
            # Dòng ca của Phòng 1: nhãn 'Ca 3 (8h - 17h00)' / 'Ca 4 (...)' (file thật) hoặc 'Ca 1' / 'Ca 2'
            p1 = {}
            for r, room, lab in room_rows:
                if not re.match(r"phòng\s*1\b", room):
                    continue
                sec = _hol_section(lab)
                if sec in (HOL_CA1_ID, HOL_CA2_ID) and sec not in p1:
                    p1[sec] = r
            other = {r for r, room, _ in room_rows if not re.match(r"phòng\s*1\b", room)}
            r1, r2 = p1.get(HOL_CA1_ID), p1.get(HOL_CA2_ID)
            if not r1:
                continue
            days = []
            for cc in sorted(dates, key=lambda c: dates[c]):
                m1 = rng_of(r1, cc)
                shared = bool(m1 and any(m1.min_row <= r <= m1.max_row for r in other))
                ca1 = _parse_count(val(r1, cc))
                covers2 = bool(m1 and r2 and m1.min_row <= r2 <= m1.max_row)
                ca2 = 0 if covers2 or not r2 else _parse_count(val(r2, cc))
                days.append({"date": dates[cc].isoformat(), "lunar": lunar.get(cc, ""), "ca1": ca1, "ca2": ca2,
                             "shared": shared})
            d0, d1 = datetime.date.fromisoformat(days[0]["date"]), datetime.date.fromisoformat(days[-1]["date"])
            blocks.append({"title": _hol_span(d0, d1, len(days)), "sheet": ws.title, "days": days,
                           "mode": "count", "notes": fixes})
        blocks += _parse_assigned_blocks(ws, heads, rng_of, val)
    blocks.sort(key=lambda b: b["days"][0]["date"], reverse=True)
    return blocks


HOL_RESERVE_ID = "le_reserve"       # dòng 'Dự phòng' của file đã xếp tên: chỉ hiện trên bảng / ảnh, KHÔNG nhập CCS


def _fix_years(dates: dict) -> tuple:
    """Ngày gõ nhầm năm trong 1 đợt lễ (vd khối 2026 có ô '01/09/2025') -> sửa theo năm của đa số ngày trong đợt nếu sửa xong
    nằm gần các ngày khác (±15 ngày). Đợt lễ vắt qua năm mới (30/12 -> 02/01) không bị sửa nhầm. -> (dates đã sửa, ghi chú)"""
    from collections import Counter
    if not dates:
        return dates, []
    maj = Counter(d.year for d in dates.values()).most_common(1)[0][0]
    ref = sorted(d for d in dates.values() if d.year == maj)
    lo, hi = ref[0] - datetime.timedelta(days=15), ref[-1] + datetime.timedelta(days=15)
    out, notes = {}, []
    for c, d in dates.items():
        if d.year != maj:
            try:
                d2 = d.replace(year=maj)
            except ValueError:
                d2 = None
            if d2 and lo <= d2 <= hi and d2 not in dates.values():
                notes.append(f"ngày {d:%d/%m/%Y} trong file được hiểu là {d2:%d/%m/%Y} (gõ nhầm năm)")
                d = d2
        out[c] = d
    return out, notes


def _hol_section(label) -> str:
    """Nhãn cột 'Ca làm việc' của file trực lễ -> ca trong tool. File ghi 2 kiểu: 'Ca 3 (8h - 17h00)' / 'Ca 4 (...)' hoặc
    'Ca 1' / 'Ca 2' (Ca 1 = Ca 3 8h-17h, Ca 2 = Ca 4 12h-21h - trong file trực lễ không dùng Ca 1 / Ca 2 đêm của CCS);
    'Dự phòng' -> dự phòng (không nhập CCS)"""
    n = norm(label)
    if not n:
        return ""
    if "dự phòng" in n:
        return HOL_RESERVE_ID
    if re.match(r"ca\s*[13]\b", n):
        return HOL_CA1_ID
    if re.match(r"ca\s*[24]\b", n):
        return HOL_CA2_ID
    return "?"


def _parse_assigned_blocks(ws, v1_heads, rng_of, val) -> list:
    """
    Dạng file ĐÃ XẾP TÊN của Phòng 1 (không có cột 'Phòng'): tiêu đề 'Ca làm việc | <các ngày>' (+ dòng 'Âm lịch' nếu có),
    các dòng 'Ca 3 (8h - 17h00)' (nhãn gộp nhiều dòng, mỗi dòng 1 acc mỗi ngày), 'Ca 4 (...)', 'Dự Phòng'.
    Ô ghi giờ ('AnhLVb 08h00 - 21h00'): bắt đầu từ 8h -> Ca 3, kết thúc từ 21h -> Ca 4 (cả 2 thì nhập cả 2 ca).
    Ô chỉ có số (không có tên) -> hiểu là số người (như file số lượng).
    """
    v1_cells = {(h.row, h.column) for h in v1_heads}
    anchors = []
    for row in ws.iter_rows():
        for c in row:
            if norm(c.value) != "ca làm việc":
                continue
            near_v1 = any((r, cc) in v1_cells for r in (c.row - 1, c.row, c.row + 1) for cc in range(1, c.column))
            if not near_v1:
                anchors.append(c)
    blocks = []
    for a in anchors:
        top, col = a.row, a.column
        m = rng_of(top, col)
        hdr_bottom = m.max_row if m else top
        dates = {}
        for r in range(top, hdr_bottom + 2):
            for cc in range(col + 1, ws.max_column + 1):
                d = _cell_date(ws.cell(r, cc).value)
                if d and cc not in dates:
                    dates[cc] = d
            if dates:
                break
        if not dates:
            continue
        dates, fixes = _fix_years(dates)
        lunar = {}
        for r in range(top, hdr_bottom + 2):
            for cc in dates:
                mm = re.search(r"âm\s*lịch\s*(\d{1,2}\s*/\s*\d{1,2})", str(ws.cell(r, cc).value or ""), re.I)
                if mm and cc not in lunar:
                    lunar[cc] = mm.group(1).replace(" ", "")
        start = hdr_bottom + 1
        while start <= ws.max_row and any("âm lịch" in norm(ws.cell(start, cc).value) for cc in dates):
            start += 1                                  # dòng 'Âm lịch' riêng (không nằm trong ô tiêu đề gộp)
        names = {cc: {HOL_CA1_ID: [], HOL_CA2_ID: [], HOL_RESERVE_ID: [], "both": []} for cc in dates}
        counts = {cc: {HOL_CA1_ID: 0, HOL_CA2_ID: 0} for cc in dates}
        empty_run, unknown_labels = 0, set()
        for r in range(start, ws.max_row + 1):
            label = val(r, col)
            if norm(label) in ("ca làm việc", "phòng"):
                break                                   # sang khối khác
            row_vals = [ws.cell(r, cc).value for cc in dates]
            if not norm(label) and not any(v not in (None, "") for v in row_vals) and not any(rng_of(r, cc) for cc in dates):
                empty_run += 1
                if empty_run >= 2:
                    break
                continue
            empty_run = 0
            sec = _hol_section(label)
            if sec == "?":
                unknown_labels.add(str(label).strip())
                continue
            for cc in dates:
                mc = rng_of(r, cc)
                if mc and (mc.min_row != r or mc.min_col != cc):
                    continue                            # ô gộp: chỉ đọc 1 lần ở ô trên cùng
                v = ws.cell(r, cc).value
                text = "" if v is None else str(v).strip()
                if not text:
                    continue
                if re.fullmatch(r"\d+", text):          # chỉ có số -> số người
                    if sec in counts[cc]:
                        counts[cc][sec] += int(text)
                    continue
                acc_m = re.match(r"\s*([A-Za-z][\w.]*)", text)
                if not acc_m:
                    continue
                acc = acc_m.group(1)
                h = parse_hours(text)
                if h:
                    targets = ([HOL_CA1_ID] if h[0] <= 8 * 60 else []) + ([HOL_CA2_ID] if h[1] >= 21 * 60 else [])
                    targets = targets or ([sec] if sec in names[cc] else [])
                elif mc and mc.max_row > r:             # ô gộp xuống nhiều dòng của nhiều ca (không ghi giờ)
                    secs = {_hol_section(val(rr, col)) for rr in range(r, mc.max_row + 1)}
                    targets = [s for s in (HOL_CA1_ID, HOL_CA2_ID, HOL_RESERVE_ID) if s in secs] or [sec]
                else:
                    targets = [sec]
                for t in targets:
                    if t in names[cc] and acc.lower() not in (x.lower() for x in names[cc][t]):
                        names[cc][t].append(acc)
                if HOL_CA1_ID in targets and HOL_CA2_ID in targets:
                    names[cc]["both"].append(acc)
        has_names = any(names[cc][s] for cc in dates for s in (HOL_CA1_ID, HOL_CA2_ID, HOL_RESERVE_ID))
        days = []
        for cc in sorted(dates, key=lambda c: dates[c]):
            n = names[cc]
            days.append({"date": dates[cc].isoformat(), "lunar": lunar.get(cc, ""),
                         "ca1": len(n[HOL_CA1_ID]) if has_names else counts[cc][HOL_CA1_ID],
                         "ca2": len(n[HOL_CA2_ID]) if has_names else counts[cc][HOL_CA2_ID],
                         "shared": False, "names": n if has_names else None})
        if not days:
            continue
        title_txt = ""
        for r in range(max(1, top - 2), top):
            t = " ".join(" ".join(str(ws.cell(r, cc).value or "").split()) for cc in range(1, ws.max_column + 1)).strip()
            if t:
                title_txt = t
        d0, d1 = datetime.date.fromisoformat(days[0]["date"]), datetime.date.fromisoformat(days[-1]["date"])
        notes = list(fixes) + [f"bỏ qua dòng không rõ ca: '{x}'" for x in sorted(unknown_labels) if x]
        blocks.append({"title": _hol_span(d0, d1, len(days))
                                + (" · ĐÃ XẾP TÊN" if has_names else "") + (f" · {title_txt}" if title_txt else ""),
                       "sheet": ws.title, "days": days, "mode": "assigned" if has_names else "count", "notes": notes})
    return blocks


def load_holiday_plan() -> dict:
    raw = read_config().get(HOLIDAY_KEY)
    return raw if isinstance(raw, dict) and raw.get("days") else {}


def save_holiday_plan(plan: dict):
    update_config({HOLIDAY_KEY: plan})


def unfinalize_holiday(dates: list) -> dict:
    """🗑 Bỏ chốt đợt lễ (anh HuyLV 19/11 – chốt nhầm ngày 23/11): xóa 3 ca lễ (+ phân việc) của các ngày khỏi Lịch đã chốt
    (ngày không còn ca nào -> xóa hẳn) và bỏ các ngày dạng dd/mm/yyyy khỏi danh sách ngày lễ (ngày lễ cố định 'dd/mm' giữ).
    -> {removed: [ngày ISO có ca lễ bị xóa], holidays: [ngày bỏ khỏi danh sách]}"""
    import task_kiem_tra_tldu as tl

    done, removed, lele = load_done(), [], (HOL_CA1_ID, HOL_CA2_ID, HOL_RESERVE_ID)
    for d in dates:
        iso = d.isoformat()
        rec = done.get(iso)
        if not isinstance(rec, dict) or not any(sid in rec for sid in lele):
            continue
        for sid in lele:
            rec.pop(sid, None)
            (rec.get("_work") or {}).pop(sid, None)
        if not rec.get("_work"):
            rec.pop("_work", None)
        if any(not k.startswith("_") for k in rec):
            done[iso] = rec
        else:
            done.pop(iso)
        removed.append(iso)
    if removed:
        update_config({DONE_KEY: done})
    wanted = {d.strftime("%d/%m/%Y") for d in dates}
    items = tl.load_holidays()
    keep = [h for h in items if h.strip() not in wanted]
    if len(keep) != len(items):
        tl.save_holidays(keep)
    return {"removed": removed, "holidays": [h for h in items if h.strip() in wanted]}


def sync_holidays(dates: list) -> list:
    """Thêm các ngày của đợt lễ vào danh sách ngày lễ dùng chung (task 2 / 2.2 / xếp lịch tuần) -> các ngày vừa thêm"""
    import task_kiem_tra_tldu as tl
    items, added = tl.load_holidays(), []
    for d in dates:
        if not tl.is_holiday(d, items):
            items.append(d.strftime("%d/%m/%Y"))
            added.append(d.strftime("%d/%m/%Y"))
    if added:
        tl.save_holidays(items)
    return added


def schedule_holiday(cfg: dict, plan: dict, leave: dict, done: dict = None, rng=None) -> dict:
    """
    Xếp lịch trực lễ theo số người từng ngày của kế hoạch (Ca 1 -> ca 'Ngày lễ - Ca 3', Ca 2 -> 'Ngày lễ - Ca 4'), chọn
    trong danh sách NV đã tick ở tab Ca trực, bỏ người nghỉ phép; mỗi ngày 1 người 1 ca (2 ca trùng giờ 12h-17h).
    Cân đối, theo thứ tự ưu tiên: tránh trực 2 ngày liền -> ít ca trong đợt này -> ít ca lễ ở các đợt đã chốt trước.
    leave: {date_iso: set(acc_lower)}
    """
    rng = rng or random.Random()
    shifts = {s["id"]: s for s in cfg["shifts"]}
    days = [(datetime.date.fromisoformat(x["date"]), x) for x in plan.get("days", [])]
    if plan.get("mode") == "assigned":
        # File Phòng 1 đã xếp tên -> lấy đúng tên trong file, không xếp lại
        cells, warnings = {}, []
        known = {s["acc"].lower() for s in cfg["staff"]}
        for d, x in days:
            n = x.get("names") or {}
            for sid in (HOL_CA1_ID, HOL_CA2_ID, HOL_RESERVE_ID):
                cells[(d.isoformat(), sid)] = list(n.get(sid) or [])
        unknown = sorted({a for accs in cells.values() for a in accs if a.lower() not in known})
        if unknown:
            warnings.append("Acc trong file không có ở tab NV Phòng 1 (vẫn giữ nguyên để nhập CCS - kiểm tra gõ đúng acc CCS): "
                            + ", ".join(unknown))
        return {"kind": "holiday", "plan": plan, "dates": [d for d, _ in days], "cells": cells, "warnings": warnings}
    in_plan = {d.isoformat() for d, _ in days}
    prior = {}                                          # số ca lễ đã trực ở các đợt đã chốt trước
    for d_iso, rec in (done or {}).items():
        if d_iso in in_plan or not isinstance(rec, dict):
            continue
        for sid in (HOL_CA1_ID, HOL_CA2_ID):
            for a in rec.get(sid) or []:
                prior[a.lower()] = prior.get(a.lower(), 0) + 1
    count, cells, warnings, worked = {}, {}, [], {}
    for sid in (HOL_CA1_ID, HOL_CA2_ID):
        if sid not in shifts:
            warnings.append(f"Chưa có ca '{dict((t[0], t[1]) for t in DEFAULT_SHIFTS)[sid]}' ở tab Ca trực.")
        elif not shifts[sid]["staff"]:
            warnings.append(f"Ca '{shifts[sid]['name']}' chưa tick NV nào ở tab Ca trực - tick những người được trực lễ.")
    for d, x in days:
        iso, taken = d.isoformat(), set()
        off = leave.get(iso, set())
        prev = worked.get((d - datetime.timedelta(days=1)).isoformat(), set())
        for sid, need in ((HOL_CA1_ID, int(x.get("ca1") or 0)), (HOL_CA2_ID, int(x.get("ca2") or 0))):
            shift = shifts.get(sid)
            cells[(iso, sid)] = []
            if not need or not shift:
                continue
            pool = [a for a in shift["staff"] if a.lower() not in off and a.lower() not in taken]
            rng.shuffle(pool)                           # cùng mức ưu tiên thì ngẫu nhiên
            pool.sort(key=lambda a: (a.lower() in prev, count.get(a.lower(), 0), prior.get(a.lower(), 0)))
            pick = pool[:need]
            if len(pick) < need:
                warnings.append(f"{fmt_day(d)}/{d.year} - {shift['name']}: cần {need}, chỉ có {len(pick)} người "
                                "(đã tick ở tab Ca trực, không nghỉ phép, chưa có ca khác trong ngày).")
            cells[(iso, sid)] = pick
            taken.update(a.lower() for a in pick)
            for a in pick:
                count[a.lower()] = count.get(a.lower(), 0) + 1
        worked[iso] = taken
    return {"kind": "holiday", "plan": plan, "dates": [d for d, _ in days], "cells": cells, "warnings": warnings}


def load_holiday_finalized(plan: dict):
    """Lịch trực lễ đã chốt của các ngày trong kế hoạch -> (cells, lúc chốt, phân việc) hoặc None"""
    done = load_done()
    cells, work, at, found = {}, {}, "", False
    for x in plan.get("days", []):
        rec = done.get(x["date"]) or {}
        for sid in (HOL_CA1_ID, HOL_CA2_ID, HOL_RESERVE_ID):
            cells[(x["date"], sid)] = list(rec.get(sid) or [])
            found = found or (sid in rec and sid != HOL_RESERVE_ID)
            for a, w in ((rec.get("_work") or {}).get(sid) or {}).items():
                work[work_key(a, x["date"], sid)] = _saved_work(w)
        at = at or rec.get("_at", "")
    return (cells, at, work) if found else None


def weekly_on_holidays(cfg: dict, cells: dict, holidays=None) -> list:
    """Ca lịch tuần (không phải ca lễ) có người vào ngày lễ – ngày lễ phải xếp ở tab 'Lịch trực Lễ' (anh HuyLV 18/11)
    cells: {(ngày ISO, id ca): [acc]} -> ['T7 21/11 · Ca ...: A, B']"""
    import task_kiem_tra_tldu as tl

    holidays = tl.load_holidays() if holidays is None else holidays
    by_id, out = {s["id"]: s for s in cfg["shifts"]}, []
    for (d_iso, sid), accs in sorted(cells.items()):
        shift = by_id.get(sid)
        if accs and shift and shift.get("days") != "hol" and tl.is_holiday(datetime.date.fromisoformat(d_iso), holidays):
            out.append(f"{fmt_day(datetime.date.fromisoformat(d_iso))} · {shift['name']}: {', '.join(accs)}")
    return out


def roster_overlap(cfg: dict, cells: dict, hol: bool, done: dict = None) -> list:
    """Chặn cứng (anh HuyLV 23/11): 1 ngày chỉ được chốt 1 loại lịch – lịch lễ HOẶC lịch thường (T2-6 / T7 / CN).
    cells: bản nháp sắp chốt; hol: bản nháp là lịch lễ. Ngày bản nháp có người mà Lịch đã chốt ngày đó đã có người ở loại
    lịch kia -> ['24/11/2026 – Ca lễ 1: A, B'] (rỗng = được chốt)"""
    by_id = {s["id"]: s for s in cfg["shifts"]}
    is_hol = lambda sid: sid in (HOL_CA1_ID, HOL_CA2_ID, HOL_RESERVE_ID) or (by_id.get(sid) or {}).get("days") == "hol"
    done = load_done() if done is None else done
    out = []
    for d_iso in sorted({d for (d, _), accs in cells.items() if accs}):
        rec = done.get(d_iso) if isinstance(done.get(d_iso), dict) else {}
        other = [f"{(by_id.get(sid) or {}).get('name', sid)}: {', '.join(accs)}" for sid, accs in rec.items()
                 if not sid.startswith("_") and accs and is_hol(sid) != hol]
        if other:
            out.append(f"{datetime.date.fromisoformat(d_iso):%d/%m/%Y} – {' · '.join(other)}")
    return out


def _hol_span(d0, d1, n) -> str:
    """Tiêu đề đợt lễ: 1 ngày -> 'dd/mm/yyyy (1 ngày)', nhiều ngày -> 'dd/mm/yyyy → dd/mm/yyyy (n ngày)'"""
    return f"{d0:%d/%m/%Y} (1 ngày)" if d0 == d1 else f"{d0:%d/%m/%Y} → {d1:%d/%m/%Y} ({n} ngày)"


def holiday_push_items(cfg: dict, cells: dict) -> tuple:
    """Bảng nháp lịch lễ -> các ô cần nhập CCS (dòng ca CCS + ca bộ chia việc theo cấu hình 2 ca ngày lễ)"""
    by_id = {s["id"]: s for s in cfg["shifts"]}
    items, notes = [], []
    for (d_iso, sid), accs in sorted(cells.items()):
        shift = by_id.get(sid)
        if not shift or not accs or not shift.get("push", True):
            continue
        d = datetime.date.fromisoformat(d_iso)
        if not shift["ccs_row"] or not shift["ccs_dist"]:
            notes.append(f"{shift['name']}: chưa chọn dòng ca CCS / ca bộ chia việc ở tab Ca trực -> bỏ qua {fmt_day(d)}.")
            continue
        items.append({"date": d, "row": shift["ccs_row"], "dist": shift["ccs_dist"], "accs": list(accs), "shift": shift["name"]})
    return items, notes


def build_holiday_image_html(cfg: dict, plan: dict, cells: dict, work: dict = None) -> tuple:
    """Ảnh lịch trực lễ gửi NV: cột = ngày (thứ, dd/mm, âm lịch); mỗi ca 1 dải (tên + giờ), trong dải chia dòng theo việc
    chính (Nghe / Gọi đi / Mail / Chat) với nhãn '+ chat' / '+ mail'; dải 'Dự phòng' (không nhập CCS) -> (html, bề ngang)"""
    shifts = {s["id"]: s for s in cfg["shifts"]}
    days = plan.get("days", [])
    both = {(x["date"], a.lower()) for x in days for a in ((x.get("names") or {}).get("both") or [])}
    col_w = 108
    width = 150 + col_w * max(1, len(days)) + 60
    ncol = len(days) + 1

    def chip(acc, d_iso, sid):
        w = _work_of(work, cfg, acc, d_iso, sid)
        tags = []
        if (d_iso, acc.lower()) in both or (sid in (HOL_CA1_ID, HOL_CA2_ID) and all(
                acc.lower() in (v.lower() for v in cells.get((d_iso, s2), [])) for s2 in (HOL_CA1_ID, HOL_CA2_ID))):
            tags.append("<span class='tag full'>cả ngày 8h–21h</span>")
        tags += [f"<span class='tag ex'>+ {GROUP_LABEL[g].lower()}</span>" for g in w["extras"] if g != w["primary"]]
        return f"<div class='nm'><b>{_esc(acc)}</b>{''.join(tags)}</div>"
    body = []
    for sid in (HOL_CA1_ID, HOL_CA2_ID):
        s = shifts.get(sid)
        if not s or not any(cells.get((x["date"], sid)) for x in days):
            continue
        h = shift_hours(s)
        name = re.sub(r"\(\s*\)", "", _HOURS_RE.sub("", s["name"])).replace("Ngày lễ", "").strip(" -–·,")
        body.append(f"<tr><td class='band' colspan='{ncol}'>{_esc(name)}{(' · ' + fmt_hours(h)) if h else ''}</td></tr>")
        for g, lab in GROUPS:
            per_day = [[a for a in cells.get((x["date"], sid), []) if _work_of(work, cfg, a, x["date"], sid)["primary"] == g]
                       for x in days]
            if not any(per_day):
                continue
            tds = "".join("<td>" + "".join(chip(a, x["date"], sid) for a in accs) + "</td>" for x, accs in zip(days, per_day))
            body.append(f"<tr><td class='lbl'>{lab}</td>{tds}</tr>")
    if any(cells.get((x["date"], HOL_RESERVE_ID)) for x in days):
        body.append(f"<tr><td class='band rs' colspan='{ncol}'>Dự phòng (không nhập CCS)</td></tr>")
        tds = "".join("<td>" + "".join(f"<div class='nm'><b>{_esc(a)}</b></div>" for a in cells.get((x["date"], HOL_RESERVE_ID), []))
                      + "</td>" for x in days)
        body.append(f"<tr><td class='lbl'>Dự phòng</td>{tds}</tr>")
    head = "".join(
        f"<th>{VN_WD[datetime.date.fromisoformat(x['date']).weekday()]}<br>{datetime.date.fromisoformat(x['date']):%d/%m}"
        + (f"<br><span class='al'>ÂL {_esc(x['lunar'])}</span>" if x.get("lunar") else "")
        + ("<br><span class='sh'>chung 2 phòng</span>" if x.get("shared") else "") + "</th>" for x in days)
    d0 = datetime.date.fromisoformat(days[0]["date"]) if days else datetime.date.today()
    d1 = datetime.date.fromisoformat(days[-1]["date"]) if days else d0
    html = f"""<!doctype html><html><head><meta charset="utf-8"><style>
body{{margin:0;background:#ffffff;font-family:'Segoe UI',Arial,sans-serif;color:#1f2937}}
#roster{{width:{width - 52}px;padding:22px 26px;background:#ffffff}}
h1{{font-size:21px;margin:0 0 6px;color:#7a1f1f;font-weight:600}}
.sub{{font-size:14px;color:#374151;margin:0 0 14px}}
table{{width:100%;border-collapse:collapse;table-layout:fixed;font-size:13px}}
th,td{{border:1px solid #cbd5e1;padding:7px 6px;vertical-align:top;text-align:center}}
th{{background:#9b2c2c;color:#ffffff;font-weight:600;font-size:13px;line-height:1.35}}
th.c0{{width:130px}} .al{{font-weight:400;font-size:11.5px;opacity:.9}} .sh{{font-weight:400;font-size:11px;color:#fde68a}}
.lbl{{color:#475569;font-weight:600;text-align:left;background:#fdf2f2}} .hr{{font-weight:400;font-size:12px}}
.nm{{background:#f1f5f9;border-radius:6px;padding:4px 4px;margin:0 0 4px;color:#111827;line-height:1.4}}
.nm b{{font-weight:600}}
.band{{background:#fdecea;color:#7a1f1f;font-weight:600;font-size:13.5px;text-align:left}} .band.rs{{background:#f1f5f9;color:#475569}}
.tag{{display:inline-block;font-size:10.5px;padding:0 5px;border-radius:5px;margin:2px 0 0 3px;font-weight:400}}
.full{{background:#eaf3de;color:#27500a}} .ex{{background:#eeedfe;color:#3c3489}}
.legend{{font-size:12px;color:#475569;margin-top:10px;line-height:1.8}}
</style></head><body><div id="roster">
<h1>Lịch trực Lễ · {f'{d0:%d/%m/%Y}' if d0 == d1 else f'{d0:%d/%m} – {d1:%d/%m/%Y}'} · Phòng 1</h1>
<p class="sub">{_esc(plan.get('title', ''))}</p>
<table><thead><tr><th class="c0">Ca / việc</th>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>
<div class="legend"><span class="tag full">cả ngày 8h–21h</span> làm cả Ca 3 và Ca 4 · <span class="tag ex">+ chat</span> kiêm thêm việc ·
'chung 2 phòng' = ngày cả 2 phòng chỉ cần 1 người trực (Phòng 1 xếp) · ô trống = không cần người</div>
</div></body></html>"""
    return html, width


# ==================== SỐ LIỆU ĐỢT LỄ (báo cáo sau lễ + tham chiếu để xếp năm sau) ====================
HOLSTATS_KEY = "roster_holiday_stats"   # {id đợt: {"id", "title", "run_at", "staff_source", "days": [...]}} - giữ lâu dài
HOL_SQL_FROM, HOL_SQL_TO = datetime.time(8, 0), datetime.time(21, 0)
BRANCH_PHONE = {"Nhánh 2": "19001854", "Nhánh 1": "1900545414"}


def load_holiday_stats() -> dict:
    raw = read_config().get(HOLSTATS_KEY)
    return raw if isinstance(raw, dict) else {}


def save_holiday_period(rec: dict):
    stats = load_holiday_stats()
    stats[rec["id"]] = rec
    update_config({HOLSTATS_KEY: stats})


def delete_holiday_period(pid: str):
    stats = load_holiday_stats()
    stats.pop(pid, None)
    update_config({HOLSTATS_KEY: stats})


HOLSTATS_AUTO_KEY = "roster_holiday_stats_auto"     # nút bật / tắt ở mục 5 (anh HuyLV 26/11)


def holiday_stats_due(today: datetime.date = None) -> str:
    """Tự lấy số liệu sau lễ: Bật + đợt lễ đang mở đã ✔ Chốt + ngày cuối đã qua + chưa lưu số liệu của đợt
    -> tên đợt (Báo cáo đầu ngày tạo lượt lấy số liệu); không thì ''"""
    if not read_config().get(HOLSTATS_AUTO_KEY):
        return ""
    plan = load_holiday_plan()
    days = sorted(x["date"] for x in plan.get("days") or [])
    today = today or datetime.date.today()
    if not days or days[-1] >= today.isoformat() or not load_holiday_finalized(plan):
        return ""
    if f"{days[0]}_{days[-1]}" in load_holiday_stats():
        return ""
    return plan.get("title") or f"{days[0]} - {days[-1]}"


HOL_QUEUES_KEY = "roster_holiday_queues"    # hàng đợi dự phòng ngày lễ (vd Tết tổng đài không vào 6801 / 6803)
# Người dùng xác nhận 10/10/2026: các ngày Tết tổng đài chạy hàng đợi 9201, 9202 thay 6801, 6803 (2 phòng nghe chung)
DEFAULT_HOL_QUEUES = ["9201", "9202"]


def load_holiday_queues() -> list:
    raw = read_config().get(HOL_QUEUES_KEY)
    if not isinstance(raw, list):
        return list(DEFAULT_HOL_QUEUES)
    return [str(q).strip() for q in raw if re.fullmatch(r"\d+", str(q).strip())]


def save_holiday_queues(queues: list):
    update_config({HOL_QUEUES_KEY: [q for q in queues if re.fullmatch(r"\d+", q)]})


# Dò cuộc gọi của 2 đầu số đi vào đâu (không lọc hàng đợi) - dùng khi ngày lễ không có cuộc nào vào 6801 / 6803
_WHERE_SQL = ("SELECT dst, dcontext, COUNT(*) AS n FROM cdrlog.cdr WHERE calldate >= %s AND calldate < %s AND ("
              "clid LIKE '\"19001854%%' OR clid LIKE '\"AC%%' OR clid LIKE '\"1900545414%%' OR clid LIKE '\"IN_Bkup_CA%%' "
              "OR clid LIKE '\"CA%%' OR clid LIKE '\"BkavCA_DaiLy%%' OR clid LIKE '\"CADL%%') "
              "AND dcontext <> 'from-internal' "        # bỏ cuộc gọi nội bộ giữa NV (tên hiển thị 'Ca...' khớp '\"CA%')
              "GROUP BY dst, dcontext ORDER BY n DESC LIMIT 15")
# + mọi 'ivr-...': KH cúp ở lời chào / menu Tết. app-announcement-425 (gặp 18/02/2026) KHÔNG tính - người dùng không rõ
# có phải lời chào của 2 đầu số Phòng 1 không (10/10/2026)
TET_NHAY_CONTEXTS = {"app-blackhole"}


def _is_tet_nhay(dcontext) -> bool:
    """Ngày Tết: KH nghe lời chào / menu Tết (ivr-93, ivr-95...) rồi cúp, chưa vào hàng đợi = Nháy (cùng luật với
    app-announcement-387/389/397 của ngày thường)"""
    ctx = (dcontext or "").strip().lower()
    return ctx.startswith("ivr-") or ctx in TET_NHAY_CONTEXTS


# shortcut: SML lấy từ dstchannel dạng 'SIP/1234-…', 'PJSIP/1234-…', 'Local/1234@…' – tổng đài đổi kiểu kênh thì sửa ở đây
_CHAN_EXT_RE = re.compile(r"^[A-Za-z]+/(\d{2,6})[-@;]")


def chan_ext(dstchannel) -> str:
    m = _CHAN_EXT_RE.match(str(dstchannel or "").strip())
    return m.group(1) if m else ""


def _count_branches(cur, sqls: dict, start, end, tet: bool = False) -> tuple:
    """-> (theo nhánh, theo giờ, số cuộc ĐƯ theo SML {sml: n})"""
    import task_thong_ke_thu7 as t7
    br = {b: {"total": 0, "cdu": 0, "nhay": 0, "du": 0, "unknown": 0} for b in t7.BRANCH_ORDER}
    hourly, per_ext = {}, {}
    for b in t7.BRANCH_ORDER:
        cur.execute(sqls[b], (start, end))
        for r in cur.fetchall():
            t = r["calldate"]
            if isinstance(t, str):
                t = datetime.datetime.strptime(t[:19], "%Y-%m-%d %H:%M:%S")
            kind = ("nhay" if tet and _is_tet_nhay(r.get("dcontext"))
                    else t7.classify_call(r.get("dcontext"), r.get("dstchannel"), r.get("dst")))
            br[b]["total"] += 1
            br[b][kind] += 1
            h = hourly.setdefault(str(t.hour), {"total": 0, "cdu": 0, "nhay": 0, "du": 0, "unknown": 0})
            h["total"] += 1
            h[kind] += 1
            ext = chan_ext(r.get("dstchannel")) if kind == "du" else ""
            if ext:
                per_ext[ext] = per_ext.get(ext, 0) + 1
    return br, hourly, per_ext


def count_holiday_calls(days: list, mysql_cfg: dict, log, stop_event=None) -> dict:
    """Số cuộc từng ngày 08:00-21:00 theo 2 nhánh (đúng câu SQL + phân loại của task 2.1 - toàn tổng đài 6801 + 6803)
    + theo từng giờ. Ngày không có cuộc nào vào 6801 / 6803 (vd Tết tổng đài chuyển hàng đợi khác):
      - có cấu hình 'hàng đợi dự phòng ngày lễ' -> chạy lại với các hàng đợi đó
      - luôn ghi log cuộc gọi của 2 đầu số hôm đó đi vào đâu (dst / dcontext) để biết hàng đợi
    -> {date_iso: {"branches": {"Nhánh 2": {...}, "Nhánh 1": {...}}, "hourly": {"8": {...}, ...}, "queues": "6801, 6803"}}"""
    import pymysql
    import task_thong_ke_thu7 as t7
    alt = load_holiday_queues()
    # Câu riêng cho hàng đợi Tết: cùng điều kiện đầu số của từng nhánh, chỉ lấy hàng đợi Tết + dòng KH cúp ở lời chào /
    # menu Tết (không trùng các dòng của câu 6801 / 6803 -> cộng 2 câu không bị đếm 2 lần)
    tet_ctx = ", ".join(f"'{c}'" for c in sorted(TET_NHAY_CONTEXTS))
    alt_sqls = {b: sql.split("AND (dst IN (6801, 6803)")[0]
                + f"AND (dst IN ({', '.join(alt)}) OR dcontext LIKE 'ivr-%%' OR dcontext IN ({tet_ctx}))"
                for b, sql in t7.BRANCH_SQL.items()} if alt else None
    out = {}
    conn = pymysql.connect(host=mysql_cfg["host"], port=int(mysql_cfg["port"]), user=mysql_cfg["user"],
                           password=mysql_cfg["password"], connect_timeout=15, read_timeout=180, charset="utf8",
                           cursorclass=pymysql.cursors.DictCursor)
    try:
        with conn.cursor() as cur:
            for d in days:
                _stop_check(stop_event)
                start, end = datetime.datetime.combine(d, HOL_SQL_FROM), datetime.datetime.combine(d, HOL_SQL_TO)
                br, hourly, per_ext = _count_branches(cur, t7.BRANCH_SQL, start, end)
                queues = "6801, 6803"
                main_total = sum(v["total"] for v in br.values())
                if not main_total:
                    cur.execute(_WHERE_SQL, (start, end))
                    where = cur.fetchall()
                    log(f"[Số liệu lễ] [!] {fmt_day(d)}/{d.year}: 0 cuộc vào hàng đợi 6801 / 6803. Cuộc gọi 2 đầu số hôm đó đi vào: "
                        + ("; ".join(f"dst={w.get('dst')} ({w.get('dcontext')}): {w.get('n')}" for w in where) or "không có cuộc nào"))
                if alt_sqls:
                    # Ngày lễ luôn đếm thêm hàng đợi Tết (có ngày chạy cả 2 loại, vd giáp Tết); ngày không dùng thì = 0
                    br2, hourly2, ext2 = _count_branches(cur, alt_sqls, start, end, tet=True)
                    tet_queue_calls = sum(v["du"] + v["cdu"] for v in br2.values())
                    if tet_queue_calls or (not main_total and any(v["total"] for v in br2.values())):
                        for b in br:
                            for k in br[b]:
                                br[b][k] += br2[b][k]
                        for e, n in ext2.items():
                            per_ext[e] = per_ext.get(e, 0) + n
                        for h, v in hourly2.items():
                            cur_h = hourly.setdefault(h, {"total": 0, "cdu": 0, "nhay": 0, "du": 0, "unknown": 0})
                            for k in cur_h:
                                cur_h[k] += v.get(k, 0)
                        queues = ("6801, 6803 + " if main_total else "") + ", ".join(alt)
                        log(f"[Số liệu lễ] {fmt_day(d)}/{d.year}: có cuộc vào hàng đợi Tết {', '.join(alt)} "
                            f"({tet_queue_calls} cuộc vào hàng đợi, {sum(v['nhay'] for v in br2.values())} nháy ở lời chào Tết) "
                            "- đã cộng vào.")
                out[d.isoformat()] = {"branches": br, "hourly": hourly, "queues": queues, "du_ext": per_ext}
                tot = {k: sum(br[b][k] for b in br) for k in ("total", "cdu", "nhay", "du")}
                log(f"[Số liệu lễ] {fmt_day(d)}/{d.year} (hàng đợi {queues}): tổng gọi {tot['total']} = CĐƯ {tot['cdu']} + "
                    f"nháy {tot['nhay']} + ĐƯ {tot['du']}")
    finally:
        conn.close()
    return out


def read_ccs_holiday_staff(page, cfg: dict, dates: list, log, stop_event=None) -> dict:
    """Người đã xếp 2 ca lễ trên CCS (trang 'Lịch làm việc') của các ngày -> {date_iso: {le_ca3: [...], le_ca4: [...]}}.
    Dòng ca trên CCS là CHUNG cả 2 phòng -> chỉ giữ NV có ở tab NV Phòng 1 (gồm phụ trách), người khác ghi log"""
    phong1 = {s["acc"].lower() for s in cfg["staff"]} | {x["acc"].lower() for x in cfg["leads"]}
    shifts = {s["id"]: s for s in cfg["shifts"]}
    rows = {sid: norm(shifts[sid]["ccs_row"]) for sid in (HOL_CA1_ID, HOL_CA2_ID) if shifts.get(sid, {}).get("ccs_row")}
    page.get_by_role("link", name="Lịch làm việc", exact=True).click()
    fl = page.frame_locator('iframe[name="pnlcontent"]')
    fl.locator("#cbweek").wait_for(timeout=20000)
    out, done_weeks = {}, {}
    for d in sorted(dates):
        _stop_check(stop_event)
        monday = d - datetime.timedelta(days=d.weekday())
        if monday not in done_weeks:
            _select_week(page, fl, d)
            done_weeks[monday] = _read_week_grid(page, monday)
            log(f"[Số liệu lễ] Đã đọc lịch CCS tuần {monday:%d/%m} - {monday + datetime.timedelta(days=6):%d/%m/%Y}.")
        day_rows = done_weeks[monday].get(d.isoformat(), {})
        out[d.isoformat()], other = {}, []
        for sid, want in rows.items():
            accs = next((list(a) for lab, a in day_rows.items() if norm(lab) == want), [])
            out[d.isoformat()][sid] = [a for a in accs if a.lower() in phong1]
            other += [a for a in accs if a.lower() not in phong1 and a not in other]
        out[d.isoformat()]["_other"] = other        # người phòng khác cùng dòng ca (ngày nghe chung thì tính vào)
        if other:
            log(f"[Số liệu lễ] {fmt_day(d)}/{d.year}: {len(other)} người không có ở tab NV Phòng 1 (Phòng 2 / khác): "
                + ", ".join(other) + " - chỉ tính vào NV Nghe nếu hôm đó 2 phòng nghe chung hàng đợi Tết.")
    return out


def holiday_name(days: list) -> str:
    """Tên đợt lễ đoán theo ngày: có mùng 1 âm lịch -> Tết Nguyên đán; có 02/09, 30/04, 01/01 -> tên lễ; còn lại để trống"""
    if not days:
        return ""
    y = days[-1]["date"][:4]
    if any(x.get("lunar") == "01/01" for x in days):
        return f"Tết Nguyên đán {y}"
    md = {x["date"][5:] for x in days}
    for key, name, sep in (("09-02", "Quốc khánh 2/9", "/"), ("04-30", "30/4 - 1/5", "/"), ("05-01", "30/4 - 1/5", "/"),
                           ("01-01", "Tết Dương lịch", " ")):
        if key in md:
            return f"{name}{sep}{y}"        # vd 'Quốc khánh 2/9/2026', 'Tết Dương lịch 2027'
    return ""


def read_xl_days(page, dates: list, staff_accs: list, log, stop_event=None, per_acc: dict = None) -> dict:
    """Tổng xử lý (work 59 = AC, dòng 'Tổng Cộng', cột XL mốc 21h30) từng ngày - như task 2.1 -> {date_iso: số hoặc None}.
    per_acc (dict) -> điền thêm XL từng acc: {date_iso: {acc: số}} (bỏ dòng Tổng Cộng / Trung bình, ô trống, số 0)"""
    from task_bao_cao_ngay import check_backlog, parse_grid_column
    import task_thong_ke_thu7 as t7
    frame = page.frame_locator('iframe[name="pnlcontent"]')
    out = {}
    for d in dates:
        _stop_check(stop_event)
        grids = {}
        try:
            check_backlog(page, frame, d, staff_accs, log, stop_event, None, grids_out=grids)
        except InterruptedError:
            raise
        except Exception as e:
            log(f"[Số liệu lễ] [!] {fmt_day(d)}: không đọc được TK công việc ({(str(e).splitlines() or ['?'])[0][:120]}).")
        grid = grids.get(t7.XL_WORK)
        v = None
        if grid:
            data = parse_grid_column(grid, t7.XL_DAY_LABEL, "XL") or {}
            v = next((x for k, x in data.items() if norm(k) == "tổng cộng"), None)
            if per_acc is not None:
                per_acc[d.isoformat()] = {k: x for k, x in data.items()
                                          if x and norm(k) not in ("tổng cộng", "trung bình")}
        out[d.isoformat()] = v
        log(f"[Số liệu lễ] {fmt_day(d)}/{d.year}: Tổng xử lý (work {t7.XL_WORK}, mốc {t7.XL_DAY_LABEL}) = "
            + (str(v) if v is not None else "không đọc được - điền tay"))
    return out


def holiday_day_staff(cfg: dict, cells: dict, work: dict, d_iso: str) -> dict:
    """NV Nghe / NV gọi của CẢ NGÀY theo việc chính (Ca 3 + Ca 4, mỗi người tính 1 lần, theo ca đầu tiên có tên);
    người làm chính Mail / Chat không tính vào 2 số này"""
    seen, out = set(), {"nghe": [], "goi": [], "khac": []}
    for sid in (HOL_CA1_ID, HOL_CA2_ID):
        for a in cells.get((d_iso, sid), []):
            if a.lower() in seen:
                continue
            seen.add(a.lower())
            p = _work_of(work, cfg, a, d_iso, sid)["primary"]
            out["nghe" if p == "nghe" else "goi" if p == "goi" else "khac"].append(a)
    return out


def shared_queue_day(calls_day: dict) -> bool:
    """Ngày tổng đài chạy hàng đợi Tết (2 phòng nghe chung) thay 6801 / 6803"""
    return calls_day.get("queues", "6801, 6803") != "6801, 6803"


def _sml_map() -> dict:
    """acc (thường) -> số máy lẻ, từ Danh bạ SML của task 2.2 (gồm Phòng 1 + Phòng 2)"""
    try:
        import task_kiem_tra_tldu as tl
        return {str(s.get("acc", "")).lower(): str(s.get("sml") or "") for s in tl.load_staff()}
    except Exception:
        return {}


def build_holiday_period(cfg: dict, title: str, days: list, cells: dict, work: dict, calls: dict, xls: dict,
                         staff_source: str, others: dict = None, xl_by: dict = None) -> dict:
    """Gộp số liệu 1 đợt lễ để lưu / xuất. days: [{"date", "lunar"}].
    others: {date_iso: [acc phòng khác trên cùng dòng ca CCS]} - ngày 2 phòng nghe chung hàng đợi Tết thì đếm chung vào
    NV Nghe và ghi chú ACC - SML (rec['p2']).
    Theo người (tab Số liệu trực Lễ, 26/11): rec['du_by'] = {acc: số cuộc ĐƯ} (SML không có trong danh bạ -> 'SML 1234'),
    rec['xl_by'] = {acc: XL} (xl_by của read_xl_days)"""
    smls = _sml_map()
    acc_of = {v: a for a, v in smls.items() if v}
    names = {s["acc"].lower(): s["acc"] for s in cfg.get("staff") or []}
    recs = []
    for x in days:
        iso = x["date"]
        if iso not in calls:
            continue
        st = holiday_day_staff(cfg, cells, work, iso)
        p2 = []
        if shared_queue_day(calls[iso]):
            p2 = [{"acc": a, "sml": smls.get(a.lower(), "")} for a in (others or {}).get(iso, [])]
        recs.append({"date": iso, "lunar": x.get("lunar", ""), "branches": calls[iso]["branches"],
                     "hourly": calls[iso]["hourly"], "queues": calls[iso].get("queues", "6801, 6803"),
                     "staff": {sid: list(cells.get((iso, sid), [])) for sid in (HOL_CA1_ID, HOL_CA2_ID)},
                     "nghe": st["nghe"], "goi": st["goi"], "p2": p2, "xl": xls.get(iso),
                     "du_by": {(names.get(acc_of[e], acc_of[e]) if e in acc_of else f"SML {e}"): n
                               for e, n in (calls[iso].get("du_ext") or {}).items()},
                     "xl_by": dict((xl_by or {}).get(iso) or {})})
    d0, d1 = recs[0]["date"], recs[-1]["date"]
    return {"id": f"{d0}_{d1}", "title": title, "name": holiday_name(days),
            "run_at": datetime.datetime.now().strftime("%H:%M %d/%m/%Y"), "staff_source": staff_source, "days": recs}


def day_nghe(rec: dict) -> int:
    """NV Nghe cả ngày = Phòng 1 làm Nghe + người Phòng 2 nghe chung (ngày hàng đợi Tết)"""
    return len(rec.get("nghe") or []) + len(rec.get("p2") or [])


def day_note(rec: dict) -> str:
    p2 = rec.get("p2") or []
    if not p2:
        return ""
    return (f"Nghe chung hàng đợi {rec.get('queues', '')} với Phòng 2: "
            + ", ".join(f"{x['acc']} - {x['sml'] or '?'}" for x in p2))


def _day_totals(rec: dict) -> dict:
    t = {k: sum(b.get(k, 0) for b in rec["branches"].values()) for k in ("total", "cdu", "nhay", "du")}
    t["rate"] = t["du"] / (t["du"] + t["cdu"]) if t["du"] + t["cdu"] else None
    return t


def export_holiday_report(period: dict, path: str):
    """Excel báo cáo sau lễ (bố cục như báo cáo Phòng 1 đang dùng): sheet Số liệu (mỗi ngày 3 dòng 19001854 / 1900545414 / Tổng),
    sheet Nhân sự (tên từng ca), sheet Theo giờ (số cuộc + tỷ lệ đáp ứng từng mốc giờ)"""
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    wb = Workbook()
    ws = wb.active
    ws.title = "Số liệu"
    thin = Side(style="thin", color="7F7F7F")
    B = Border(left=thin, right=thin, top=thin, bottom=thin)
    C = Alignment(horizontal="center", vertical="center", wrap_text=True)
    YEL, BLUE, GRN = (PatternFill("solid", start_color=c, end_color=c) for c in ("FFFF00", "DDEBF7", "E2EFDA"))
    days = period["days"]
    d0, d1 = datetime.date.fromisoformat(days[0]["date"]), datetime.date.fromisoformat(days[-1]["date"])
    ws.merge_cells("A1:M1")
    name = period.get("name", "")
    ws["A1"] = f"Số liệu HTKH Phòng 1 trực lễ {name + ' ' if name else ''}từ {d0:%d/%m} - {d1:%d/%m/%Y}"
    ws["A1"].font, ws["A1"].fill, ws["A1"].alignment = Font(bold=True, size=12), YEL, C
    for rng, text, fill in (("A2:A3", "Ngày", BLUE), ("B2:B3", "Nhánh", BLUE), ("C2:I2", "Nghe", BLUE), ("J2:L2", "Gọi", GRN),
                            ("M2:M3", "Ghi chú", BLUE)):
        ws.merge_cells(rng)
        c = ws[rng.split(":")[0]]
        c.value, c.font, c.fill, c.alignment = text, Font(bold=True), fill, C
    for col, text in zip("CDEFGHIJKL", ("Tổng gọi", "Tổng CĐƯ", "Tổng nháy", "Tổng ĐƯ", "Tỉ lệ", "NV Nghe", "TB Nghe",
                                         "NV gọi", "Tổng xử lý", "TB xử lý")):
        c = ws[f"{col}3"]
        c.value, c.font, c.fill, c.alignment = text, Font(bold=True), BLUE if col < "J" else GRN, C
    r = 4
    for rec in days:
        d = datetime.date.fromisoformat(rec["date"])
        tot = _day_totals(rec)
        rows = [(BRANCH_PHONE.get(b, b), rec["branches"][b]) for b in ("Nhánh 2", "Nhánh 1") if b in rec["branches"]]
        for i, (lab, v) in enumerate(rows + [("Tổng", tot)]):
            rr = r + i
            denom = v["du"] + v["cdu"]
            vals = [lab, v["total"], v["cdu"], v["nhay"], v["du"], (v["du"] / denom) if denom else None]
            for col, val in zip("BCDEFG", vals):
                c = ws[f"{col}{rr}"]
                c.value, c.alignment = val, C
                if col == "G":
                    c.number_format = "0.00%"
                if lab == "Tổng":
                    c.fill = YEL
        n_ng, n_goi, xl = day_nghe(rec), len(rec["goi"]), rec.get("xl")
        merged = {"A": f"{d:%d/%m/%Y} ({'CN' if d.weekday() == 6 else VN_WD[d.weekday()]})"
                       + (f"\nÂL {rec['lunar']}" if rec.get("lunar") else ""),
                  "H": n_ng, "I": round(tot["du"] / n_ng) if n_ng else None, "J": n_goi, "K": xl,
                  "L": round(xl / n_goi) if (xl is not None and n_goi) else None, "M": day_note(rec) or None}
        for col, val in merged.items():
            ws.merge_cells(f"{col}{r}:{col}{r + 2}")
            ws[f"{col}{r}"].value, ws[f"{col}{r}"].alignment = val, C
        for rr in range(r, r + 3):
            for col in "ABCDEFGHIJKLM":
                ws[f"{col}{rr}"].border = B
        r += 3
    for col in "ABCDEFGHIJKLM":
        for rr in (2, 3):
            ws[f"{col}{rr}"].border = B
    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 14
    for col in "CDEFGHIJKL":
        ws.column_dimensions[col].width = 11
    ws.column_dimensions["M"].width = 40
    # Nhân sự
    ws2 = wb.create_sheet("Nhân sự")
    ws2.append(["Ngày", "Âm lịch", "Ca 3 (8h - 17h00)", "Ca 4 (12h - 21h00)", "NV Nghe Phòng 1 (cả ngày)", "NV gọi (cả ngày)",
                "Phòng 2 nghe chung (ACC - SML)", "Hàng đợi", "Tổng xử lý"])
    for rec in days:
        d = datetime.date.fromisoformat(rec["date"])
        ws2.append([f"{d:%d/%m/%Y} ({VN_WD[d.weekday()]})", rec.get("lunar", ""), ", ".join(rec["staff"].get(HOL_CA1_ID, [])),
                    ", ".join(rec["staff"].get(HOL_CA2_ID, [])), ", ".join(rec["nghe"]), ", ".join(rec["goi"]),
                    ", ".join(f"{x['acc']} - {x['sml'] or '?'}" for x in rec.get("p2") or []), rec.get("queues", ""),
                    rec.get("xl")])
    for c in ws2[1]:
        c.font, c.fill = Font(bold=True), BLUE
    for col, w in zip("ABCDEFGHI", (18, 10, 40, 22, 40, 22, 40, 12, 12)):
        ws2.column_dimensions[col].width = w
    # Theo giờ
    ws3 = wb.create_sheet("Theo giờ")
    hours = list(range(HOL_SQL_FROM.hour, HOL_SQL_TO.hour))
    ws3.append(["SỐ CUỘC GỌI THEO GIỜ (tổng 2 nhánh)"])
    ws3.append(["Ngày"] + [f"{h}h" for h in hours])
    for rec in days:
        ws3.append([rec["date"][8:] + "/" + rec["date"][5:7]] + [(rec["hourly"].get(str(h)) or {}).get("total", 0) for h in hours])
    ws3.append([])
    ws3.append(["TỶ LỆ ĐÁP ỨNG THEO GIỜ (ĐƯ / (ĐƯ + CĐƯ))"])
    ws3.append(["Ngày"] + [f"{h}h" for h in hours])
    for rec in days:
        row = [rec["date"][8:] + "/" + rec["date"][5:7]]
        for h in hours:
            v = rec["hourly"].get(str(h)) or {}
            den = v.get("du", 0) + v.get("cdu", 0)
            row.append(v.get("du", 0) / den if den else None)
        ws3.append(row)
        for c in ws3[ws3.max_row][1:]:
            c.number_format = "0%"
    for rr in (1, len(days) + 4):
        ws3.cell(rr, 1).font = Font(bold=True)
    return save_output_file(wb.save, path)


def suggest_holiday_counts(cfg: dict, plan: dict) -> tuple:
    """
    Đề xuất số người từng ca cho các ngày của kế hoạch lễ dựa vào số liệu các đợt lễ đã lưu:
      - Tải = TB (ĐƯ + CĐƯ) của ngày CÙNG KỲ các năm trước (Tết: cùng ngày âm lịch; lễ cố định: cùng ngày dương)
      - Năng lực 1 NV Nghe = mức cao nhất (ĐƯ + CĐƯ) / NV Nghe của các ngày lễ đã lưu vẫn đạt >= 95% (không vượt mức ngày không đạt)
      - NV Nghe cả ngày = làm tròn lên (tải / năng lực); Ca 4 = 1 NV Nghe (nếu cùng kỳ có Ca 4), còn lại Ca 3
      - NV gọi (làm Ca 3) = như cùng kỳ năm trước, tối đa 2
    -> ({date_iso: {"ca3_nghe", "ca3_goi", "ca4", "ca1", "ca2"} hoặc None}, các dòng giải thích)
    """
    import math
    import statistics
    stats = load_holiday_stats()
    plan_dates = {x["date"] for x in plan.get("days", [])}
    past = [d for p in stats.values() for d in p.get("days", []) if d["date"] not in plan_dates]
    lines = []
    if not past:
        lines.append("⚠ Chưa có số liệu đợt lễ nào được lưu (bấm '📈 Số liệu đợt lễ' / '🗄 Đợt cũ từ CCS') - CHƯA ĐỀ XUẤT ĐƯỢC.")
        return {}, lines
    ok, fail = [], []
    tr = target_rate()
    tr_txt = f"{tr * 100:g}%"
    for d in past:
        t = _day_totals(d)
        n = day_nghe(d)
        if n and t["rate"] is not None:
            (ok if t["rate"] >= tr else fail).append(((t["du"] + t["cdu"]) / n, d["date"], n, t["rate"]))
    cap = max((x for x, *_ in ok), default=None)
    if cap is not None and fail and cap >= min(x for x, *_ in fail):
        under = [x for x, *_ in ok if x < min(x2 for x2, *_ in fail)]
        cap = max(under) if under else None
    if cap:
        best = max((o for o in ok if o[0] == cap), key=lambda o: o[1])
        lines.append(f"Năng lực 1 NV Nghe ngày lễ: {cap:.1f} cuộc/ngày (mức cao nhất vẫn đạt ≥ {tr_txt}, ngày {best[1][8:]}/{best[1][5:7]}/"
                     f"{best[1][:4]}: {best[2]} NV, tỷ lệ {best[3] * 100:.2f}%).")
    else:
        lines.append(f"⚠ Năng lực 1 NV Nghe: CHƯA XÁC ĐỊNH ĐƯỢC (các ngày lễ đã lưu chưa có ngày đạt ≥ {tr_txt} phù hợp).")
    out = {}
    for x in plan.get("days", []):
        d = datetime.date.fromisoformat(x["date"])
        if x.get("lunar"):
            refs = [p for p in past if p.get("lunar") == x["lunar"]]
            how = f"cùng ngày âm lịch {x['lunar']}"
        else:
            refs = [p for p in past if p["date"][5:] == x["date"][5:]]
            how = f"cùng ngày {d:%d/%m}"
        if not refs:
            out[x["date"]] = None
            lines.append(f"• {fmt_day(d)}/{d.year}: chưa có số liệu {how} các năm trước - chưa đề xuất.")
            continue
        load = statistics.mean(_day_totals(p)["du"] + _day_totals(p)["cdu"] for p in refs)
        ref_txt = "; ".join(f"{p['date'][8:]}/{p['date'][5:7]}/{p['date'][:4]}: {_day_totals(p)['du'] + _day_totals(p)['cdu']} cuộc, "
                            f"{day_nghe(p)} Nghe + {len(p.get('goi') or [])} gọi, "
                            + (f"{_day_totals(p)['rate'] * 100:.1f}%" if _day_totals(p)["rate"] is not None else "-") for p in refs)
        if not cap:
            out[x["date"]] = None
            lines.append(f"• {fmt_day(d)}/{d.year}: cùng kỳ ({ref_txt}) - chưa đề xuất vì chưa xác định được năng lực 1 NV.")
            continue
        n_nghe = max(1, math.ceil(load / cap - 1e-9))
        ca4 = 1 if any(p["staff"].get(HOL_CA2_ID) for p in refs) and n_nghe >= 2 else 0
        goi = min(2, int(round(statistics.mean(len(p.get("goi") or []) for p in refs))))
        out[x["date"]] = {"ca3_nghe": n_nghe - ca4, "ca3_goi": goi, "ca4": ca4, "ca1": n_nghe - ca4 + goi, "ca2": ca4}
        lines.append(f"• {fmt_day(d)}/{d.year}: tải ~{load:.0f} cuộc ({how}: {ref_txt}) -> {n_nghe} NV Nghe cả ngày => "
                     f"Ca 3: {n_nghe - ca4} Nghe + {goi} gọi = {n_nghe - ca4 + goi} người · Ca 4: {ca4} người (Nghe)")
    return out, lines


# ==================== EXCEL BẢN NHÁP ====================
def export_excel(cfg: dict, draft: dict, cells: dict, path: str):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
    wb = Workbook()
    ws = wb.active
    ws.title = "Bản nháp"
    thin = Side(style="thin", color="B0C4DE")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    dates = draft["dates"]["all"]
    ws.append([f"LỊCH TRỰC PHÒNG 1 - Thứ 7 {draft['dates']['sat']:%d/%m} ({PARITY_LABEL[draft['parity']]}, phụ trách "
               f"{draft.get('lead') or '?'}) + Chủ nhật + Thứ 2-6 tuần sau"])
    ws["A1"].font = Font(bold=True, size=13, color="1F4E79")
    ws.append(["Ca"] + [fmt_day(d) for d in dates])
    for c in range(1, len(dates) + 2):
        cell = ws.cell(2, c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", start_color="1F4E79", end_color="1F4E79")
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        cell.border = border
    rows = [(s["id"], s["name"] + ("" if s.get("push", True) else " (không nhập CCS)")) for s in cfg["shifts"]]
    if SAT_AM_ID not in {s["id"] for s in cfg["shifts"]}:
        rows.insert(0, (SAT_AM_ID, "Thứ 7 hành chính sáng 8h-12h (không nhập CCS)"))
    for sid, name in rows:
        vals = []
        for d in dates:
            accs = cells.get((d.isoformat(), sid), [])
            vals.append("\n".join(a + (f" ({draft['swap_notes'][a.lower()]})" if a.lower() in draft.get("swap_notes", {}) else "")
                                  for a in accs))
        if not any(vals):
            continue
        ws.append([name] + vals)
        for c in range(1, len(dates) + 2):
            ws.cell(ws.max_row, c).border = border
            ws.cell(ws.max_row, c).alignment = Alignment(vertical="top", wrap_text=True)
    ws.column_dimensions["A"].width = 34
    for i in range(len(dates)):
        ws.column_dimensions[chr(ord("B") + i)].width = 18
    return save_output_file(wb.save, path)
