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


def next_key(data: dict, today: datetime.date = None) -> str:
    """Tuần kế tiếp tuần mới nhất đã có (chưa có tuần nào -> tuần hiện tại)"""
    if not data:
        return week_key(today or datetime.date.today())
    return week_key(week_start(max(data)) + datetime.timedelta(days=7))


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
        removed = list(prev.get("removed") or [])          # NV bị xóa tay khỏi Chấm công: tuần sau không tự thêm lại
        gone = {a.lower() for a in (*left, *removed)}
        staff = [s for s in prev.get("staff") or [] if s["acc"].lower() not in gone]
        have = {s["acc"].lower() for s in staff}
        staff += [dict(s) for s in active if s["acc"].lower() not in have | gone]
        data[key] = empty_week(key, staff, prev.get("rota"))
        data[key]["removed"] = removed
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


ACC_RE = re.compile(r"[\w.\-]{2,40}")


def _staff(week, acc, op, value) -> str:
    """Thêm / đổi tên / đổi nhóm / xóa NV trong tuần. Xóa: số đã chấm vẫn giữ trong file (thêm lại là hiện)"""
    staff = week["staff"]
    find = lambda a: next((s for s in staff if s["acc"].lower() == a.lower()), None)    # noqa: E731
    text = str(value or "").strip()
    if op == "add":
        if not ACC_RE.fullmatch(acc):
            raise ValueError("Tên acc chỉ gồm chữ, số, dấu . _ - (2–40 ký tự).")
        if find(acc):
            raise ValueError(f"'{acc}' đã có trong tuần này.")
        staff.append({"acc": acc, "group": text[:30]})
        week["removed"] = [x for x in week.get("removed") or [] if x.lower() != acc.lower()]
        return f"Thêm NV {acc}" + (f" ({text[:30]})" if text else "")
    s = find(acc)
    if not s:
        raise ValueError(f"Không có NV '{acc[:40]}' trong tuần này.")
    old = s["acc"]
    if op == "group":
        before, s["group"] = s.get("group", ""), text[:30]
        return f"{old} – nhóm: '{before}' → '{s['group']}'"
    if op == "del":
        staff.remove(s)
        week["removed"] = [*(week.get("removed") or []), old]
        return f"Xóa NV {old} khỏi tuần"
    if op == "rename":
        if not ACC_RE.fullmatch(text):
            raise ValueError("Tên acc chỉ gồm chữ, số, dấu . _ - (2–40 ký tự).")
        other = find(text)
        if other and other is not s:
            raise ValueError(f"'{text}' đã có trong tuần này.")
        for part in (*week["cells"].values(), *week["notes"].values()):
            if old in part:
                part[text] = part.pop(old)
        s["acc"] = text
        return f"Đổi tên NV {old} → {text}"
    raise ValueError("Thao tác NV không hợp lệ.")


def _apply(week, ch, logged_in) -> str:
    """1 thay đổi {table, acc, col, value} -> mô tả cho lịch sử. Sai -> ValueError"""
    table, acc, col, value = ch.get("table"), str(ch.get("acc") or ""), str(ch.get("col") or ""), ch.get("value")
    if table == "rota":
        if col not in dict(ROTA_DAYS):
            raise ValueError("Ngày lịch làm thêm không hợp lệ.")
        old, week["rota"][col] = week["rota"].get(col, ""), str(value or "").strip()[:100]
        return f"Lịch 17h {dict(ROTA_DAYS)[col]}: '{old}' → '{week['rota'][col]}'"
    if table == "staff":
        return _staff(week, acc.strip(), col, value)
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
    """Tổng giờ làm thêm = Thứ 6 → Thứ 5, KHÔNG gồm CN + làm thêm ngày lễ (2 ngày này tính công thức khác – anh HuyLV 16/11)"""
    row = week["cells"]["ot"].get(acc) or {}
    return sum(row.get(k) or 0 for k in DAY_KEYS)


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
def _grid(ws, title, heads, rows, widths, head_rows=1, merges=(), sums=None, money=()):
    """Ghi 1 bảng có khung: dòng 1 tiêu đề, dòng 2.. tiêu đề cột (nền xanh nhạt, đậm, giữa), kẻ khung mọi ô,
    cố định tiêu đề + 2 cột đầu. sums = {cột tổng: (cột đầu, cột cuối)} -> công thức SUM từng dòng"""
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L

    thin = Side(style="thin", color="9AA4B2")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    fill = PatternFill("solid", fgColor="DCE9F7")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ncol = max(len(h) for h in heads)
    ws.cell(1, 1, title).font = Font(bold=True, size=13)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    for i, h in enumerate(heads):
        for c, v in enumerate(h, start=1):
            ws.cell(2 + i, c, v)
    for (r1, c1, r2, c2) in merges:
        ws.merge_cells(start_row=2 + r1, start_column=c1, end_row=2 + r2, end_column=c2)
    first = 2 + head_rows
    for i, row in enumerate(rows):
        r = first + i
        for c, v in enumerate(row, start=1):
            ws.cell(r, c, v)
        for c, (a, b) in (sums or {}).items():
            ws.cell(r, c, f"=SUM({L(a)}{r}:{L(b)}{r})")
    last = max(first + len(rows) - 1, first - 1)
    for r in range(2, last + 1):
        for c in range(1, ncol + 1):
            cell = ws.cell(r, c)
            cell.border = box
            if r < first:
                cell.fill, cell.font, cell.alignment = fill, Font(bold=True), center
            else:
                cell.alignment = left if widths[c - 1] >= 14 else center
                if c in money:
                    cell.number_format = "#,##0"
                if c in (sums or {}):
                    cell.font = Font(bold=True)
    for c, w in enumerate(widths, start=1):
        ws.column_dimensions[L(c)].width = w
    ws.freeze_panes = ws.cell(first, 3)


def week_xlsx(key, week) -> bytes:
    """Excel 1 tuần: mỗi bảng 1 sheet (Chấm công, Giờ làm thêm, Làm thêm 17h, Care chat), kẻ khung đầy đủ"""
    from openpyxl import Workbook

    title = week_title(key)
    dd = {k: f"{v[8:10]}/{v[5:7]}" for k, v in day_dates(key).items()}
    day_head = [f"{l}\n{dd[k]}" for k, l, _ in DAYS]
    staff = week["staff"]
    cells, notes = week["cells"], week["notes"]
    wb = Workbook()

    ws = wb.active
    ws.title = "Chấm công"
    n = len(DAYS) * 2
    att = [[i, s["acc"]] + [(cells["att"].get(s["acc"]) or {}).get(c) for c in ATT_COLS] + [None]
           for i, s in enumerate(staff, start=1)]
    _grid(ws, f"Chấm công – {title}", [["STT", "Account"] + [x for h in day_head for x in (h, None)] + ["Tổng"],
                                       [None, None] + ["Sáng", "Chiều"] * len(DAYS) + [None]],
          att, [6, 16] + [8] * n + [8], head_rows=2,
          merges=[(0, 1, 1, 1), (0, 2, 1, 2), (0, n + 3, 1, n + 3)] + [(0, 3 + 2 * i, 0, 4 + 2 * i) for i in range(len(DAYS))],
          sums={n + 3: (3, n + 2)})

    ws = wb.create_sheet("Giờ làm thêm")
    k = len(OT_COLS)
    ot = []
    for i, s in enumerate(staff, start=1):
        a = s["acc"]
        n_err = (cells["err"].get(a) or {}).get("n")
        ot.append([i, a, s.get("group") or ""] + [(cells["ot"].get(a) or {}).get(c) for c in OT_COLS]
                  + [None, n_err, (n_err or 0) * FINE or None, notes["err"].get(a, ""), notes["ot"].get(a, "")])
    _grid(ws, f"Giờ làm thêm – {title}",
          [["STT", "Account", "Nhóm"] + day_head + ["CN", "Làm thêm\nngày lễ", "Tổng giờ\n(trừ CN, lễ)", "Số lỗi", "Tiền phạt", "Lý do lỗi", "Ghi chú"]],
          ot, [6, 16, 12] + [9] * k + [10, 8, 12, 28, 36], sums={4 + k: (4, 3 + len(DAYS))}, money=(6 + k,))    # tổng: không gồm CN, lễ

    ws = wb.create_sheet("Làm thêm 17h")
    rota = [[x.strip() for x in str(week["rota"].get(d) or "").split(",") if x.strip()] for d, _ in ROTA_DAYS]
    depth = max([len(x) for x in rota] + [1])
    _grid(ws, f"Lịch làm thêm 17h00 – 17h30 – {title}", [["STT"] + [l for _, l in ROTA_DAYS]],
          [[i + 1] + [x[i] if i < len(x) else None for x in rota] for i in range(depth)], [6] + [16] * len(ROTA_DAYS))
    ws.freeze_panes = "A3"

    ws = wb.create_sheet("Care chat")
    chat = [[i, s["acc"], s.get("group") or ""] + [(cells["chat"].get(s["acc"]) or {}).get(d) for d in DAY_KEYS]
            + [None, notes["chat"].get(s["acc"], "")] for i, s in enumerate(staff, start=1)]
    _grid(ws, f"Giờ care chat – {title}", [["STT", "Account", "Nhóm"] + day_head + ["Tổng giờ", "Ghi chú"]],
          chat, [6, 16, 12] + [9] * len(DAYS) + [10, 36], sums={4 + len(DAYS): (4, 3 + len(DAYS))})
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def summary_xlsx(data, from_key, to_key) -> bytes:
    from openpyxl import Workbook

    keys, rows = summary(data, from_key, to_key)
    wb = Workbook()
    ws = wb.active
    ws.title = "Tổng giờ làm thêm"
    _grid(ws, f"Tổng giờ làm thêm: {week_title(from_key)} → {week_title(to_key)}",
          [["STT", "Account"] + [f"Tuần {int(k[6:])}/{k[:4]}" for k in keys] + ["Tổng"]],
          [[i, acc] + [per.get(k) for k in keys] + [None] for i, (acc, per) in enumerate(rows.items(), start=1)],
          [6, 16] + [11] * len(keys) + [10], sums={3 + len(keys): (3, 2 + len(keys))})
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------- sheet "Cham cong T<tuần>" trong file KPI tháng (anh HuyLV 02/12) ----------
def month_sheet(ws, keys, data, duty, ca56_pay=200000) -> list:
    """Ghi các tuần keys xếp nối nhau từ trên xuống (KPI tháng gọi mỗi sheet 1 tuần); mỗi tuần: bảng chấm công S/C + Số ca giảm trừ, rồi bảng giờ làm thêm.
    duty = {khóa tuần: {acc thường: (số ngày Ca 4 T2-6, số ngày Ca 5/6 T2-6)} | None (chưa chốt lịch)}. Trả về [vấn đề]"""
    from openpyxl.comments import Comment
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter as L

    box = Border(*(Side(style="thin", color="9AA4B2"),) * 4)
    fill = PatternFill("solid", fgColor="DCE9F7")
    mid = Alignment(horizontal="center", vertical="center", wrap_text=True)
    problems, r = [], 1

    def put(row, col, value=None, head=False, money=False):
        c = ws.cell(row, col, value)
        c.border, c.alignment = box, mid
        if head:
            c.fill, c.font = fill, Font(bold=True)
        if money:
            c.number_format = "#,##0"
        return c

    def merge(r1, c1, r2, c2, value):
        for rr in range(r1, r2 + 1):
            for cc_ in range(c1, c2 + 1):
                put(rr, cc_, head=True)
        put(r1, c1, value, head=True)
        if (r1, c1) != (r2, c2):
            ws.merge_cells(start_row=r1, start_column=c1, end_row=r2, end_column=c2)

    def warn(cell, text):
        cell.comment = Comment("⚠ " + text, "Tool_PPC")
        problems.append(text)

    for key in keys:
        week, roster = data.get(key), duty.get(key)
        title = week_title(key)
        n = len(ATT_COLS)
        # bảng 1: STT | Account | T6 S C ... T5 S C | Tổng | Số ca giảm trừ
        merge(r, 1, r + 2, 1, "STT")
        merge(r, 2, r + 2, 2, "Account")
        merge(r, 3, r, n + 3, title)
        merge(r, n + 4, r + 2, n + 4, "Số ca giảm trừ")
        ca4_head = ws.cell(r, n + 4)
        for i, (_, label, _) in enumerate(DAYS):
            merge(r + 1, 3 + 2 * i, r + 1, 4 + 2 * i, label.replace("Thứ ", "T"))
            put(r + 2, 3 + 2 * i, "S", head=True)
            put(r + 2, 4 + 2 * i, "C", head=True)
        merge(r + 1, n + 3, r + 2, n + 3, "Tổng")
        r += 3
        if not week:
            warn(ws.cell(r - 3, 3), f"{title}: tab Chấm công chưa có tuần này")
            r += 3
            continue
        if roster is None:
            warn(ca4_head, f"{title}: lịch trực Thứ 2-6 chưa chốt – Số ca giảm trừ, Trực Ca 5-6 để trống")
        staff, cells, notes = week["staff"], week["cells"], week["notes"]
        duty_of = lambda acc: (roster or {}).get(acc.lower(), (0, 0))      # noqa: E731
        for i, s in enumerate(staff, start=1):
            a = s["acc"]
            att = cells["att"].get(a) or {}
            row = [i, a] + [att.get(c) for c in ATT_COLS] + [att_total(week, a), duty_of(a)[0] or None]
            for c, v in enumerate(row, start=1):
                put(r, c, v)
            r += 1
        r += 1
        # bảng 2
        heads = (["STT", "ACC", "Nhóm"] + [label for _, label, _ in DAYS] + ["CN", "Làm thêm\nngày lễ", "Tổng số giờ\nlàm thêm",
                 "Số lỗi", "Số tiền phạt", "Lý do", "Trực Ca 5-6", "Thưởng KDOL/\nCông nợ", "Số giờ care\nchat", "Số ngày nghỉ\ntrong tháng"])
        for c, h in enumerate(heads, start=1):
            put(r, c, h, head=True)
        ca56_head = ws.cell(r, heads.index("Trực Ca 5-6") + 1)
        if roster is None:
            ca56_head.comment = Comment("⚠ Lịch trực Thứ 2-6 tuần này chưa chốt", "Tool_PPC")
        r += 1
        for i, s in enumerate(staff, start=1):
            a = s["acc"]
            ot = cells["ot"].get(a) or {}
            n_err = (cells["err"].get(a) or {}).get("n")
            chat = sum((cells["chat"].get(a) or {}).values())
            row = ([i, a, s.get("group") or ""] + [ot.get(c) for c in OT_COLS]
                   + [ot_total(week, a), n_err, fine(week, a) or None, notes["err"].get(a, ""),
                      duty_of(a)[1] * ca56_pay or None, None, chat or None, None])
            for c, v in enumerate(row, start=1):
                put(r, c, v, money=heads[c - 1] in ("Số tiền phạt", "Trực Ca 5-6"))
            r += 1
        r += 2
    for c, w in enumerate([6, 16, 12] + [9] * 11 + [26, 12, 13, 11, 12], start=1):    # cột 15 = Lý do (bảng 2)
        ws.column_dimensions[L(c)].width = w
    return problems


def roster_duty(group_id, keys) -> dict:
    """Lịch đã chốt (task Xếp lịch) -> {khóa tuần: {acc thường: (ngày Ca 4 T2-6, ngày Ca 5/Ca 6 T2-6)} | None nếu chưa chốt}"""
    import task_xep_lich as xl
    from web import config_store, roster as roster_mod

    gdata = config_store._entry("group", str(group_id), roster_mod.TASK_ID)["data"]
    done = gdata.get(xl.DONE_KEY) or {}
    shifts = [s for s in xl.clean_cfg(gdata.get(xl.CFG_KEY))["shifts"] if s["days"] == "wd"]
    ca4 = {s["id"] for s in shifts if s["kind"] == "ca4"}
    ca56 = {s["id"] for s in shifts if re.match(r"Ca [56] \(", s["ccs_row"])}
    out = {}
    for key in keys:
        start = week_start(key)
        days = [start + datetime.timedelta(days=d) for d in (0, 3, 4, 5, 6)]        # Thứ 6, Thứ 2 → Thứ 5
        day_rows = [done.get(d.isoformat()) or {} for d in days]
        if not any(row.get(sid) for row in day_rows for sid in ca4 | ca56):
            out[key] = None
            continue
        count = {}
        for row in day_rows:
            for i, ids in enumerate((ca4, ca56)):
                for acc in {a.lower() for sid in ids for a in row.get(sid) or []}:      # 1 ngày tính 1 lần
                    c = count.setdefault(acc, [0, 0])
                    c[i] += 1
        out[key] = {a: tuple(v) for a, v in count.items()}
    return out
