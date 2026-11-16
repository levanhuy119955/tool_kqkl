"""Số liệu HTKH Thứ 7 lưu trên web (thay Google Sheet 'SL HTKH' – anh HuyLV 16/11).

File JSON: DATA_ROOT/groups/<gid>/thong_ke_thu7/thu7.json, khóa = ngày Thứ 7 ISO:
  {"shifts": {"Sáng": {total, cdu, nhay, du, nv_nghe, nv_goi, xl}, "Chiều": {...}},
   "helper": {"Sáng": {"Nhánh 2": {total, cdu, nhay, du}, "Nhánh 1": {...}}, "Chiều": {...}},
   "note": str, "note_edited": bool, "updated_at", "updated_by", "log": [{at, by, what}]}
Tỉ lệ / TB Nghe / TB XL / tỷ lệ cả ngày luôn TÍNH LẠI từ số (không lưu) -> sửa tay số nào là ra đúng ngay.
Một hàm dựng bảng (block_html) dùng cho trang /lich-truc, ảnh PNG và ảnh gửi Vala.
"""
import datetime
import decimal
import hashlib
import html
import io
import json
import re
import threading

from web import settings

TASK_ID = "thong_ke_thu7"
SHIFTS = ("Sáng", "Chiều")
SHIFT_LABELS = {"Sáng": "Sáng (7h30 -12h)", "Chiều": "Chiều (12h - 20h)"}
BRANCHES = ("Nhánh 2", "Nhánh 1")
FIELDS = ("total", "cdu", "nhay", "du", "nv_nghe", "nv_goi", "xl")
FIELD_LABELS = {"total": "Tổng gọi", "cdu": "Tổng CĐƯ", "nhay": "Tổng nháy", "du": "Tổng ĐƯ",
                "nv_nghe": "NV Nghe", "nv_goi": "NV Gọi", "xl": "Tổng XL"}
COUNT_FIELDS = ("total", "cdu", "nhay", "du")
TITLE = "SỐ LIỆU HTKH THỨ 7 TTKH/PHÒNG 1"
NOTE_MAX = 2000
LOG_KEEP = 30
_LOCK = threading.Lock()
_RATE_LINE = re.compile(r"^(- Tỷ lệ đáp ứng:)[ \t]*(?:[\d.,]+%|⚠[^\n]*)?[ \t]*$", re.MULTILINE)


# ---------- lưu / đọc ----------
def data_dir(group_id):
    path = settings.DATA_ROOT / "groups" / str(int(group_id)) / TASK_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def load(group_id) -> dict:
    try:
        data = json.loads((data_dir(group_id) / "thu7.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(group_id, data):
    folder = data_dir(group_id)
    tmp = folder / "thu7.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(folder / "thu7.json")


def _update(group_id, day_iso, change):
    """Đọc - sửa - ghi 1 bản ghi trong khóa. change(rec | None) -> rec mới.
    shortcut: khóa chỉ trong 1 tiến trình (lượt chạy task là tiến trình con) – trùng lúc task ghi và người sửa tay rất
    hiếm; cần chắc hơn thì chuyển sang bảng SQLite"""
    with _LOCK:
        data = load(group_id)
        rec = change(data.get(day_iso))
        data[day_iso] = rec
        _write(group_id, data)
        return rec


def _empty() -> dict:
    return {"shifts": {s: {f: None for f in FIELDS} for s in SHIFTS},
            "helper": {s: {b: {f: None for f in COUNT_FIELDS} for b in BRANCHES} for s in SHIFTS},
            "note": "", "note_edited": False, "log": []}


def _stamp(rec, by, what):
    now = datetime.datetime.now().strftime("%H:%M %d/%m/%Y")
    rec["updated_at"], rec["updated_by"] = now, by or ""
    rec["log"] = ((rec.get("log") or []) + [{"at": now, "by": by or "", "what": what}])[-LOG_KEEP:]


def parse_saturday(text) -> datetime.date:
    day = datetime.date.fromisoformat(str(text))
    if day.weekday() != 5:
        raise ValueError(f"{day:%d/%m/%Y} không phải Thứ 7.")
    if day > datetime.date.today():
        raise ValueError("Không nhập số liệu cho Thứ 7 chưa tới.")
    return day


# ---------- số tự tính ----------
def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def derived(shift: dict) -> dict:
    du, cdu = _num(shift.get("du")), _num(shift.get("cdu"))
    nv_nghe, nv_goi, xl = _num(shift.get("nv_nghe")), _num(shift.get("nv_goi")), _num(shift.get("xl"))
    return {"rate": du / (du + cdu) if du is not None and cdu is not None and du + cdu else None,
            "tb_nghe": du / nv_nghe if du is not None and nv_nghe else None,
            "tb_xl": xl / nv_goi if xl is not None and nv_goi else None}


def day_rate(rec):
    """Tỷ lệ đáp ứng cả ngày = trung bình Tỉ lệ 2 ca (như ô Nhận xét trên sheet cũ). Thiếu 1 ca -> None"""
    rates = [derived(rec["shifts"][s])["rate"] for s in SHIFTS]
    return None if None in rates else sum(rates) / 2


def rate_text(rate):
    return "" if rate is None else f"{rate * 100:.2f}%"


def _round_half_up(v) -> str:
    return str(int(decimal.Decimal(str(v)).quantize(decimal.Decimal("1"), rounding=decimal.ROUND_HALF_UP)))


def _refresh_rate_line(rec):
    """Dòng '- Tỷ lệ đáp ứng: x%' trong Nhận xét theo số hiện tại (chỉ khi dòng đó chỉ có số / ⚠, không đụng chữ người viết thêm)"""
    text = rate_text(day_rate(rec))
    if text:
        rec["note"] = _RATE_LINE.sub(lambda m: f"{m.group(1)} {text}", rec.get("note") or "", count=1)


# ---------- ghi từ task ----------
def save_from_task(group_id, day, values, by="", log=print) -> dict:
    """values của task_thong_ke_thu7.run_thong_ke_thu7: {"Sáng": {total, cdu, nhay, du, xl}, "Chiều": ..., "note",
    "nv": {ca: (NV Nghe, NV Gọi)} | None, "helper": {(ca, nhánh): {total, cdu, nhay, du}}}.
    Chạy lại cho Thứ 7 đã có: NV Nghe / NV Gọi / Tổng XL đang có số thì GIỮ (có thể người dùng đã sửa tay);
    Nhận xét người dùng đã sửa thì giữ (chỉ cập nhật dòng tỷ lệ)."""
    def change(old):
        rec = old or _empty()
        for s in SHIFTS:
            cur, new = rec["shifts"][s], values[s]
            for f in COUNT_FIELDS:
                cur[f] = new.get(f)
            nv = (values.get("nv") or {}).get(s)
            for f, v in (("nv_nghe", nv[0] if nv else None), ("nv_goi", nv[1] if nv else None), ("xl", new.get("xl"))):
                if cur.get(f) is None:
                    cur[f] = v
                elif v is not None and v != cur[f]:
                    log(f"[Thứ 7] [i] {s} {FIELD_LABELS[f]}: đang có {cur[f]} -> giữ nguyên (tool tính ra {v}).")
            for b in BRANCHES:
                h = (values.get("helper") or {}).get((s, b)) or {}
                rec["helper"][s][b] = {f: h.get(f) for f in COUNT_FIELDS}
        if not rec.get("note_edited"):
            rec["note"] = values.get("note") or ""
        else:
            log("[Thứ 7] [i] Nhận xét đã được sửa tay -> giữ nguyên (chỉ cập nhật dòng tỷ lệ). Tool đề xuất:\n"
                + (values.get("note") or ""))
        _refresh_rate_line(rec)
        _stamp(rec, by, "Chạy task" + (" (chạy lại)" if old else ""))
        return rec
    return _update(group_id, day.isoformat(), change)


# ---------- sửa tay trên trang ----------
def _clean_int(v, label):
    if v is None or v == "":
        return None
    try:
        n = int(str(v).strip())
    except ValueError:
        raise ValueError(f"{label}: '{v}' không phải số nguyên.") from None
    if not 0 <= n <= 100000:
        raise ValueError(f"{label}: {n} ngoài khoảng 0 – 100000.")
    return n


def apply_edit(group_id, day_iso, payload: dict, by: str) -> dict:
    """payload {"shifts": {"Sáng": {field: số | null}}, "note": str}. Thứ 7 chưa có -> tạo mới (task lỗi thì nhập tay)"""
    day = parse_saturday(day_iso)
    shifts = payload.get("shifts") or {}
    clean = {s: {f: _clean_int((shifts.get(s) or {}).get(f), f"{s} {FIELD_LABELS[f]}") for f in FIELDS} for s in SHIFTS}
    note = str(payload.get("note") or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(note) > NOTE_MAX:
        raise ValueError(f"Nhận xét dài quá {NOTE_MAX} ký tự.")

    def change(old):
        rec = old or _empty()
        diffs = [f"{s} {FIELD_LABELS[f]} {rec['shifts'][s].get(f)}→{clean[s][f]}"
                 for s in SHIFTS for f in FIELDS if rec["shifts"][s].get(f) != clean[s][f]]
        for s in SHIFTS:
            rec["shifts"][s].update(clean[s])
        if note != (rec.get("note") or ""):
            diffs.append("Nhận xét")
            rec["note"], rec["note_edited"] = note, True
        _refresh_rate_line(rec)
        _stamp(rec, by, ("Tạo mới" if not old else "Sửa tay") + (": " + "; ".join(diffs) if diffs else " (không đổi)"))
        return rec
    return _update(group_id, day.isoformat(), change)


def import_record(group_id, day, rec, overwrite=False) -> bool:
    """Nhập 1 khối từ Google Sheet cũ. Đã có Thứ 7 đó mà không overwrite -> bỏ qua (False)"""
    done = {"ok": False}

    def change(old):
        if old and not overwrite:
            return old
        done["ok"] = True
        _stamp(rec, "", "Nhập từ Google Sheet")
        return rec
    _update(group_id, day.isoformat(), change)
    return done["ok"]


# ---------- bảng HTML (trang, ảnh, Vala) ----------
_TD = "border:1px solid #9aa4b2;padding:4px 7px;"
_HEAD = _TD + "background:#dbe8f6;font-weight:700;text-align:center;"


def _cell(v, style="", fmt=None):
    text = "" if v is None else (fmt(v) if fmt else str(v))
    return f'<td style="{_TD}text-align:center;{style}">{html.escape(text)}</td>'


def block_html(day: datetime.date, rec: dict) -> str:
    """Bảng 1 khối Thứ 7 (style ghi thẳng vào thẻ -> trang web và ảnh PNG giống hệt nhau)"""
    rows = [f'<tr><td colspan="11" style="{_TD}font-weight:700;font-size:15px;text-align:center;color:#0c447c">{TITLE}</td></tr>',
            f'<tr><td colspan="11" style="{_TD}text-align:center;font-style:italic">Ngày {day.day}/{day.month}/{day.year}</td></tr>',
            f'<tr><td rowspan="2" style="{_HEAD}">Buổi</td><td colspan="7" style="{_HEAD}">Nghe</td>'
            f'<td colspan="3" style="{_HEAD}">Gọi</td></tr>',
            "<tr>" + "".join(f'<td style="{_HEAD}">{h}</td>' for h in (
                "Tổng gọi", "Tổng CĐƯ", "Tổng nháy", "Tổng ĐƯ", "Tỉ lệ", "NV Nghe", "TB Nghe", "NV Gọi", "Tổng XL", "TB XL")) + "</tr>"]
    for s in SHIFTS:
        v, d = rec["shifts"][s], derived(rec["shifts"][s])
        rows.append("<tr>" + f'<td style="{_TD}font-weight:700;white-space:nowrap">{SHIFT_LABELS[s]}</td>'
                    + "".join(_cell(v.get(f)) for f in COUNT_FIELDS)
                    + _cell(d["rate"], "font-weight:700", rate_text) + _cell(v.get("nv_nghe"))
                    + _cell(d["tb_nghe"], fmt=_round_half_up) + _cell(v.get("nv_goi")) + _cell(v.get("xl"))
                    + _cell(d["tb_xl"], fmt=_round_half_up) + "</tr>")
    note = html.escape(rec.get("note") or "").replace("\n", "<br>")
    rows.append(f'<tr><td style="{_TD}font-weight:700;text-align:center">Nhận xét</td>'
                f'<td colspan="10" style="{_TD}text-align:left">{note}</td></tr>')
    return ('<table class="thu7" style="border-collapse:collapse;background:#fff;color:#000;'
            'font:13px Arial,\'Segoe UI\',sans-serif">' + "".join(rows) + "</table>")


def helper_html(rec: dict) -> str:
    """Bảng phụ đối chiếu Nhánh 2 / Nhánh 1 (chỉ trên trang, không vào ảnh)"""
    head = "".join(f'<td style="{_HEAD}">{h}</td>' for h in ("Ca", "Nhánh", "Tổng gọi", "Tổng CĐƯ", "Tổng nháy", "Tổng ĐƯ"))
    body = "".join(
        "<tr>" + _cell(s) + _cell(b) + "".join(_cell(rec["helper"][s][b].get(f) or None) for f in COUNT_FIELDS) + "</tr>"
        for s in SHIFTS for b in BRANCHES)
    return ('<table style="border-collapse:collapse;background:#fff;color:#000;font:12.5px Arial,sans-serif">'
            f"<tr>{head}</tr>{body}</table>")


def version(rec) -> str:
    return hashlib.sha1(json.dumps([rec.get("shifts"), rec.get("note")], ensure_ascii=False,
                                   sort_keys=True).encode("utf-8")).hexdigest()[:10]


def render_png(day, rec, out_path):
    """Chụp bảng thành PNG bằng Chrome ẩn (như ảnh lịch trực)"""
    return html_png(block_html(day, rec), out_path)


def html_png(table_html, out_path, width=1400):
    """Chụp 1 đoạn HTML (bảng có style sẵn) thành PNG bằng Chrome ẩn – dùng chung cho tab Thứ 7 và Tổng hợp NS"""
    from pathlib import Path

    from playwright.sync_api import sync_playwright

    page_html = ("<!doctype html><html><head><meta charset='utf-8'></head>"
                 f"<body style='margin:0;padding:12px;background:#fff'><div id='blk' style='display:inline-block'>"
                 f"{table_html}</div></body></html>")
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport={"width": width, "height": 800}, device_scale_factor=1.5)
            page.set_content(page_html, wait_until="load")
            Path(out_path).write_bytes(page.locator("#blk").screenshot())
        finally:
            browser.close()
    return str(out_path)


def cached_png(group_id, day_iso):
    """Ảnh của bản hiện tại (vẽ lại khi số / nhận xét đổi; xóa ảnh cũ của cùng ngày). Không có Thứ 7 đó -> None"""
    rec = load(group_id).get(day_iso)
    if not rec:
        return None
    folder = data_dir(group_id) / "images"
    folder.mkdir(exist_ok=True)
    path = folder / f"thu7_{day_iso}_{version(rec)}.png"
    if not path.is_file():
        tmp = folder / f"tmp_{day_iso}.png"
        render_png(datetime.date.fromisoformat(day_iso), rec, tmp)
        for old in folder.glob(f"thu7_{day_iso}_*.png"):
            old.unlink(missing_ok=True)
        tmp.replace(path)
    return path


# ---------- Excel ----------
def to_xlsx(items) -> bytes:
    """items: [(ngày, rec)] -> file .xlsx 1 tab, các khối xếp chồng (mới nhất trên cùng) như sheet 'SL HTKH' cũ,
    Tỉ lệ / TB là công thức"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "SL HTKH"
    thin = Side(style="thin", color="9AA4B2")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    head_fill = PatternFill("solid", fgColor="DBE8F6")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    widths = {"A": 3, "B": 18, "C": 10, "D": 11, "E": 11, "F": 10, "G": 10, "H": 10, "I": 10, "J": 10, "K": 10, "L": 10}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w

    def put(r, c, v, bold=False, fill=None, align=center, fmt=None):
        cell = ws.cell(r, c, v)
        cell.border, cell.alignment = box, align
        if bold:
            cell.font = Font(bold=True)
        if fill:
            cell.fill = fill
        if fmt:
            cell.number_format = fmt
        return cell

    r = 2
    for day, rec in sorted(items, key=lambda x: x[0], reverse=True):
        for c in range(2, 13):          # viền cho cả vùng gộp
            for rr in range(r, r + 7):
                ws.cell(rr, c).border = box
        put(r, 2, TITLE, bold=True)
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=12)
        put(r + 1, 2, f"Ngày {day.day}/{day.month}/{day.year}")
        ws.merge_cells(start_row=r + 1, start_column=2, end_row=r + 1, end_column=12)
        put(r + 2, 2, "Buổi", True, head_fill)
        ws.merge_cells(start_row=r + 2, start_column=2, end_row=r + 3, end_column=2)
        put(r + 2, 3, "Nghe", True, head_fill)
        ws.merge_cells(start_row=r + 2, start_column=3, end_row=r + 2, end_column=9)
        put(r + 2, 10, "Gọi", True, head_fill)
        ws.merge_cells(start_row=r + 2, start_column=10, end_row=r + 2, end_column=12)
        for i, h in enumerate(("Tổng gọi", "Tổng CĐƯ", "Tổng nháy", "Tổng ĐƯ", "Tỉ lệ", "NV Nghe", "TB Nghe",
                               "NV Gọi", "Tổng XL", "TB XL")):
            put(r + 3, 3 + i, h, True, head_fill)
        for k, s in enumerate(SHIFTS):
            rr, v = r + 4 + k, rec["shifts"][s]
            put(rr, 2, SHIFT_LABELS[s], bold=True)
            for i, f in enumerate(COUNT_FIELDS):            # C..F
                put(rr, 3 + i, v.get(f))
            put(rr, 7, f'=IFERROR(F{rr}/(F{rr}+D{rr}),"")', bold=True, fmt="0.00%")
            put(rr, 8, v.get("nv_nghe"))
            put(rr, 9, f'=IFERROR(ROUND(F{rr}/H{rr},0),"")', fmt="0")
            put(rr, 10, v.get("nv_goi"))
            put(rr, 11, v.get("xl"))
            put(rr, 12, f'=IFERROR(ROUND(K{rr}/J{rr},0),"")', fmt="0")
        put(r + 6, 2, "Nhận xét", bold=True)
        put(r + 6, 3, rec.get("note") or "", align=Alignment(horizontal="left", vertical="top", wrap_text=True))
        ws.merge_cells(start_row=r + 6, start_column=3, end_row=r + 6, end_column=12)
        ws.row_dimensions[r + 6].height = 15 * max(3, (rec.get("note") or "").count("\n") + 1) + 6
        r += 8
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
