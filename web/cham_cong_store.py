"""Chấm công + giờ làm thêm Phòng 1 theo tuần (thay Google Sheet 'Chấm công' – anh HuyLV 16/11).

Tuần tính Thứ 6 -> Thứ 5, số tuần = tuần ISO của ngày Thứ 5 (như sheet: 'Tuần 47/2026 (13/11 - 19/11)'), khóa '2026-W47'.
File JSON: DATA_ROOT/groups/<gid>/cham_cong/cc.json = {khóa tuần: tuần}
  tuần = {"start": Thứ 6 ISO, "staff": [{"acc", "group"}], "rota": {t2..t6: "TuanTT, LongLQc"},
          "cells": {"att": {acc: {"t6S": 1|0}}, "ot": {acc: {"t6".."t5", "cn", "le": giờ}}, "chat": {acc: {"t6".."t5": giờ}},
                    "err": {acc: {"n": số lỗi}}},
          "notes": {"ot": {acc: chữ}, "chat": {acc: chữ}, "err": {acc: lý do}}, "log": [{at, by, ip, what}]}
Ai cũng xem / sửa (không cần đăng nhập, ghi lịch sử tên tự chọn + IP); Số lỗi + Lý do: chỉ người đăng nhập PPC.
Lưu TỪNG Ô (nhiều người sửa cùng lúc không đè nhau). Tổng / tiền phạt luôn tính lại.
"""
import copy
import datetime
import io
import json
import re
import threading

from web import settings

TASK_ID = "cham_cong"
FILE = "cc.json"
DAYS = (("t6", "Thứ 6", 0), ("t7", "Thứ 7", 1), ("t2", "Thứ 2", 3), ("t3", "Thứ 3", 4), ("t4", "Thứ 4", 5), ("t5", "Thứ 5", 6))
DAY_KEYS = tuple(k for k, _, _ in DAYS)
ATT_COLS = tuple(f"{d}{s}" for d in DAY_KEYS for s in "SC")
OT_COLS = DAY_KEYS + ("cn", "le")
OT_LABELS = {**{k: l for k, l, _ in DAYS}, "cn": "CN", "le": "Làm thêm ngày lễ"}
ROTA_DAYS = (("t2", "Thứ 2"), ("t3", "Thứ 3"), ("t4", "Thứ 4"), ("t5", "Thứ 5"), ("t6", "Thứ 6"))
FINE = 30000
NOTE_MAX, LOG_KEEP = 500, 300
WORK_LABEL = {"nghe": "Nghe", "goi": "Gọi", "mail": "XL Mail CA", "chat": "Chat"}
_LOCK = threading.Lock()


# ---------- tuần ----------
def week_key(day: datetime.date) -> str:
    thu = day + datetime.timedelta(days=(3 - day.weekday()) % 7)          # Thứ 5 cuối kỳ Thứ 6 -> Thứ 5
    year, week, _ = thu.isocalendar()
    return f"{year}-W{week:02d}"


def week_start(key: str) -> datetime.date:
    m = re.fullmatch(r"(\d{4})-W(\d{2})", str(key))
    if not m:
        raise ValueError("Mã tuần không hợp lệ.")
    return datetime.date.fromisocalendar(int(m.group(1)), int(m.group(2)), 4) - datetime.timedelta(days=6)


def week_title(key: str) -> str:
    start = week_start(key)
    end = start + datetime.timedelta(days=6)
    return f"Tuần {int(key[6:])}/{key[:4]} ({start:%d/%m} - {end:%d/%m})"


def day_dates(key: str) -> dict:
    start = week_start(key)
    return {k: (start + datetime.timedelta(days=off)).isoformat() for k, _, off in DAYS}


# ---------- lưu / đọc ----------
def data_dir(group_id):
    path = settings.DATA_ROOT / "groups" / str(int(group_id)) / TASK_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def load(group_id) -> dict:
    try:
        data = json.loads((data_dir(group_id) / FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(group_id, data):
    folder = data_dir(group_id)
    tmp = folder / f"{FILE}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(folder / FILE)


def empty_week(key, staff=(), rota=None) -> dict:
    return {"start": week_start(key).isoformat(), "staff": [dict(s) for s in staff], "rota": dict(rota or {}),
            "cells": {"att": {}, "ot": {}, "chat": {}, "err": {}}, "notes": {"ot": {}, "chat": {}, "err": {}}, "log": []}


def ensure_week(group_id, key, active=(), left=()):
    """Tuần chưa có -> tạo: NV + nhóm + lịch 17h copy từ tuần gần nhất trước đó, thêm người đang làm (active: [{acc, group}])
    chưa có, bỏ người đã nghỉ việc (left: acc). Không điền ô nào (NV tự chấm). Trả về tuần"""
    with _LOCK:
        data = load(group_id)
        if key in data:
            return data[key]
        prev = data.get(max((k for k in data if k < key), default="")) or {}
        gone = {a.lower() for a in left}
        staff = [s for s in prev.get("staff") or [] if s["acc"].lower() not in gone]
        have = {s["acc"].lower() for s in staff}
        staff += [dict(s) for s in active if s["acc"].lower() not in have]
        data[key] = empty_week(key, staff, prev.get("rota"))
        _write(group_id, data)
        return data[key]


# ---------- sửa ô ----------
def _num(v, label, step=0.25, hi=24.0):
    if v in (None, ""):
        return None
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        raise ValueError(f"{label}: '{v}' không phải số.") from None
    if x < 0 or x > hi or abs(x / step - round(x / step)) > 1e-9:
        raise ValueError(f"{label}: chỉ nhận số từ 0 tới {hi:g}, lẻ tới {step:g}.")
    return int(x) if x.is_integer() else x


def _apply(week, ch, logged_in) -> str:
    """1 thay đổi {table, acc, col, value} -> mô tả cho lịch sử. Sai -> ValueError"""
    table, acc, col, value = ch.get("table"), str(ch.get("acc") or ""), str(ch.get("col") or ""), ch.get("value")
    if table == "rota":
        if col not in dict(ROTA_DAYS):
            raise ValueError("Ngày lịch làm thêm không hợp lệ.")
        old, week["rota"][col] = week["rota"].get(col, ""), str(value or "").strip()[:100]
        return f"Lịch 17h {dict(ROTA_DAYS)[col]}: '{old}' → '{week['rota'][col]}'"
    staff = {s["acc"].lower(): s["acc"] for s in week["staff"]}
    if acc.lower() not in staff:
        raise ValueError(f"Không có NV '{acc[:40]}' trong tuần này.")
    acc = staff[acc.lower()]
    if table in ("ot_note", "chat_note", "err_note"):
        if table == "err_note" and not logged_in:
            raise ValueError("Lý do lỗi: chỉ người đăng nhập PPC được sửa.")
        part = table[:-5]
        old = week["notes"][part].get(acc, "")
        text = str(value or "").strip()[:NOTE_MAX]
        if text:
            week["notes"][part][acc] = text
        else:
            week["notes"][part].pop(acc, None)
        return f"{acc} – ghi chú {part}: '{old}' → '{text}'"
    if table == "att":
        if col not in ATT_COLS:
            raise ValueError("Ô chấm công không hợp lệ.")
        new = None if value in (None, "") else int(_num(value, "Chấm công", 1, 1))
    elif table == "ot":
        if col not in OT_COLS:
            raise ValueError("Ô giờ làm thêm không hợp lệ.")
        new = _num(value, f"Giờ làm thêm {OT_LABELS[col]}", hi=72 if col == "le" else 24)    # lễ: cộng nhiều ngày
    elif table == "chat":
        if col not in DAY_KEYS:
            raise ValueError("Ô giờ care chat không hợp lệ.")
        new = _num(value, "Giờ care chat")
    elif table == "err":
        if not logged_in:
            raise ValueError("Số lỗi: chỉ người đăng nhập PPC được sửa.")
        if col != "n":
            raise ValueError("Ô số lỗi không hợp lệ.")
        new = _num(value, "Số lỗi", 1, 100)
    else:
        raise ValueError("Bảng không hợp lệ.")
    row = week["cells"][table].setdefault(acc, {})
    old = row.get(col)
    if new is None:
        row.pop(col, None)
    else:
        row[col] = new
    return f"{acc} – {table} {col}: {'' if old is None else old} → {'' if new is None else new}"


def save_changes(group_id, key, changes, by, ip="", logged_in=False) -> dict:
    """Lưu 1 hoặc nhiều ô (tất cả hoặc không ô nào). by = tên người sửa tự chọn. Trả về tuần sau khi lưu"""
    by = str(by or "").strip()[:40]
    if not by:
        raise ValueError("Chọn 'Tôi là …' trước khi sửa.")
    if not isinstance(changes, list) or not changes or len(changes) > 50:
        raise ValueError("Dữ liệu gửi lên không hợp lệ.")
    with _LOCK:
        data = load(group_id)
        if key not in data:
            raise ValueError("Không có tuần này.")
        week = copy.deepcopy(data[key])
        what = [_apply(week, ch if isinstance(ch, dict) else {}, logged_in) for ch in changes]
        now = datetime.datetime.now().strftime("%H:%M %d/%m/%Y")
        week["log"] = (week.get("log") or []) + [{"at": now, "by": by, "ip": str(ip)[:45], "what": w} for w in what]
        week["log"] = week["log"][-LOG_KEEP:]
        data[key] = week
        _write(group_id, data)
        return week


def import_week(group_id, key, week, overwrite=False) -> bool:
    with _LOCK:
        data = load(group_id)
        if key in data and not overwrite:
            return False
        data[key] = week
        _write(group_id, data)
        return True


# ---------- số tự tính ----------
def att_total(week, acc) -> float:
    return sum(v for v in (week["cells"]["att"].get(acc) or {}).values() if v == 1)


def ot_total(week, acc) -> float:
    """Tổng giờ làm thêm = MỌI cột của tuần, gồm CN + làm thêm ngày lễ (sheet cũ sót 2 cột này – anh HuyLV 16/11)"""
    return sum((week["cells"]["ot"].get(acc) or {}).values())


def fine(week, acc) -> int:
    return int((week["cells"]["err"].get(acc) or {}).get("n") or 0) * FINE


def summary(data, from_key, to_key) -> tuple:
    """Tổng giờ làm thêm từ tuần a tới b: ([khóa tuần], {acc: {khóa: giờ}}) – NV theo thứ tự xuất hiện"""
    keys = sorted(k for k in data if from_key <= k <= to_key)
    out = {}
    for k in keys:
        for s in data[k]["staff"]:
            out.setdefault(s["acc"], {})[k] = ot_total(data[k], s["acc"])
    return keys, out


# ---------- Excel (bố cục như tab tuần của sheet cũ) ----------
def week_xlsx(key, week) -> bytes:
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Font

    wb = Workbook()
    ws = wb.active
    ws.title = f"Tuần {int(key[6:])}{key[:4]}"
    bold, center = Font(bold=True), Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.append(["STT", "Account", week_title(key)])
    ws.append([None, None] + [x for k, _, _ in DAYS for x in (k.upper(), None)] + ["Tổng", None, "Lịch làm thêm từ 17h00 - 17h30 hàng ngày"])
    ws.append([None, None] + ["S", "C"] * len(DAYS) + [None, None] + [l for _, l in ROTA_DAYS])
    ws.merge_cells("C1:O1")
    for i in range(len(DAYS)):
        ws.merge_cells(start_row=2, start_column=3 + 2 * i, end_row=2, end_column=4 + 2 * i)
    rota = [[x.strip() for x in str(week["rota"].get(d) or "").split(",") if x.strip()] for d, _ in ROTA_DAYS]
    for i, s in enumerate(week["staff"], start=1):
        r = 3 + i
        att = week["cells"]["att"].get(s["acc"]) or {}
        ws.append([i, s["acc"]] + [att.get(c) for c in ATT_COLS] + [f"=SUM(C{r}:N{r})"])
        for j, names in enumerate(rota):
            if i <= len(names):
                ws.cell(r, 17 + j, names[i - 1])
    r = ws.max_row + 2
    heads = ["STT", "ACC", "Nhóm"] + [OT_LABELS[c] for c in OT_COLS] + ["Tổng số giờ làm thêm", "Số lỗi", "Số tiền phạt", "Lý do", "Ghi chú"]
    for c, h in enumerate(heads, start=1):
        ws.cell(r, c, h).font = bold
    for i, s in enumerate(week["staff"], start=1):
        rr, ot = r + i, week["cells"]["ot"].get(s["acc"]) or {}
        ws.cell(rr, 1, i), ws.cell(rr, 2, s["acc"]), ws.cell(rr, 3, s.get("group") or "")
        for j, c in enumerate(OT_COLS):
            ws.cell(rr, 4 + j, ot.get(c))
        ws.cell(rr, 12, f"=SUM(D{rr}:K{rr})")
        ws.cell(rr, 13, (week["cells"]["err"].get(s["acc"]) or {}).get("n"))
        ws.cell(rr, 14, f"=M{rr}*{FINE}")
        ws.cell(rr, 15, week["notes"]["err"].get(s["acc"], ""))
        ws.cell(rr, 16, week["notes"]["ot"].get(s["acc"], ""))
        if week["notes"]["ot"].get(s["acc"]):
            ws.cell(rr, 12).comment = Comment(week["notes"]["ot"][s["acc"]], "PPC")
    r = ws.max_row + 2
    ws.cell(r, 1, "Giờ care chat").font = bold
    for c, h in enumerate(["STT", "ACC", "Nhóm"] + [l for _, l, _ in DAYS] + ["Ghi chú"], start=1):
        ws.cell(r + 1, c, h).font = bold
    for i, s in enumerate(week["staff"], start=1):
        rr, ch = r + 1 + i, week["cells"]["chat"].get(s["acc"]) or {}
        ws.cell(rr, 1, i), ws.cell(rr, 2, s["acc"]), ws.cell(rr, 3, s.get("group") or "")
        for j, d in enumerate(DAY_KEYS):
            ws.cell(rr, 4 + j, ch.get(d))
        ws.cell(rr, 10, week["notes"]["chat"].get(s["acc"], ""))
    for row in ws.iter_rows(min_row=1, max_row=3):
        for cell in row:
            cell.alignment, cell.font = center, bold
    ws.column_dimensions["B"].width = 14
    for col in ("O", "P"):
        ws.column_dimensions[col].width = 30
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def summary_xlsx(data, from_key, to_key) -> bytes:
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter

    keys, rows = summary(data, from_key, to_key)
    wb = Workbook()
    ws = wb.active
    ws.title = "Tổng giờ làm thêm"
    ws.append(["Account"] + [f"Tuần {int(k[6:])}/{k[:4]}" for k in keys] + ["Tổng"])
    for i, (acc, per) in enumerate(rows.items(), start=2):
        ws.append([acc] + [per.get(k) for k in keys] + [f"=SUM(B{i}:{get_column_letter(len(keys) + 1)}{i})"])
    ws.column_dimensions["A"].width = 14
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
