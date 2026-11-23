"""Tổng hợp nhân sự Phòng 1 theo ngày (thay Google Sheet 'TH NS PHONG 1' – anh HuyLV 16/11).

File JSON: DATA_ROOT/groups/<gid>/tong_hop_ns/ns.json, khóa = ngày ISO:
  {"rows": {nhóm: {di_lam, p2_tc, p1_tc, nghi, nghi_sinh, note}}, "off": [{"acc", "part": ""|"sáng"|"chiều"}],
   "kd": [acc tăng cường kinh doanh], "source": "copy"|"roster"|"import"|"edit", "edited": bool,
   "updated_at", "updated_by", "log": [{at, by, what}]}
Tổng NS từng dòng = đi làm + P1 đi tăng cường + nghỉ + nghỉ sinh (như công thức SUM(C,E:G) của sheet), dòng Tổng NS = cộng
cột – luôn TÍNH LẠI, không lưu.
- Chủ nhật, ngày lễ: không có bảng.
- Ngày làm việc chưa có bảng: tool copy bảng ngày gần nhất trước đó (06:00 qua bộ hẹn giờ, hoặc khi mở trang).
- Thứ 7 có lịch đã chốt: đếm theo việc chính từng người (Xếp lịch); chốt lại thì đồng bộ lại nếu chưa ai sửa tay.
- Báo cáo đầu ngày đọc 'NS nghỉ' dòng Tổng NS + tên người nghỉ / tăng cường KD (leave_info).
"""
import copy
import datetime
import hashlib
import html
import io
import json
import re
import threading

from web import settings

TASK_ID = "tong_hop_ns"
FILE = "ns.json"
GROUPS = (("tp", "Trưởng phòng"), ("tn", "Trưởng nhóm"), ("nghe", "Nghe HTKH"), ("goi", "Gọi HTKH"),
          ("chat", "Chat Zalo, face"), ("remote", "Remote"), ("rms", "RMS lần đầu"), ("demo", "Demo eContract"),
          ("mail", "XL mail CA"))
COLS = (("di_lam", "NS đi làm trong ngày"), ("p2_tc", "Phòng 2 sang tăng cường"), ("p1_tc", "Phòng 1 đi Tăng cường"),
        ("nghi", "NS nghỉ"), ("nghi_sinh", "NS nghỉ sinh"))
TOTAL_COLS = ("di_lam", "p1_tc", "nghi", "nghi_sinh")       # SUM(C,E:G): không cộng 'Phòng 2 sang tăng cường'
PARTS = ("", "sáng", "chiều")
WORK_TO_GROUP = {"nghe": "nghe", "goi": "goi", "chat": "chat", "mail": "mail"}
SAT_KIND_ORDER = ("early", "am", "pm", "ca4")
NOTE_MAX, NAMES_MAX, LOG_KEEP = 300, 60, 30
_LOCK = threading.Lock()
_KD_RE = re.compile(r"\s*tăng\s+cường\b.*$", re.IGNORECASE)
_OFF_RE = re.compile(r"^(?P<names>[^\d;]+?)\s+nghỉ(?:\s+phép)?(?:\s+(?P<part>cả\s+ngày|sáng|chiều))?\s*\.?$", re.IGNORECASE)


# ---------- lưu / đọc ----------
def data_dir(group_id):
    path = settings.DATA_ROOT / "groups" / str(int(group_id)) / TASK_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_file(path) -> dict:
    try:
        with open(path, "r", encoding="utf-8") as stream:
            data = json.load(stream)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def load(group_id) -> dict:
    return load_file(data_dir(group_id) / FILE)


def load_worker() -> dict:
    """Trong lượt chạy task (tiến trình con): bảng NS của nhóm đang chạy (cạnh thư mục dữ liệu task). Tool desktop -> {}"""
    from pathlib import Path

    from app_config import get_persistent_data_dir, is_runtime_overridden

    if not is_runtime_overridden():
        return {}
    return load_file(Path(get_persistent_data_dir()).parent / TASK_ID / FILE)


def _write(group_id, data):
    folder = data_dir(group_id)
    tmp = folder / f"{FILE}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(folder / FILE)


def _update(group_id, day_iso, change):
    """Đọc - sửa - ghi 1 ngày trong khóa. change(rec | None) -> rec mới, hoặc None = không đổi.
    shortcut: khóa trong 1 tiến trình (chỉ máy chủ web ghi file này); cần chắc hơn thì chuyển sang SQLite"""
    with _LOCK:
        data = load(group_id)
        rec = change(copy.deepcopy(data.get(day_iso)))
        if rec is None:
            return data.get(day_iso)
        data[day_iso] = rec
        _write(group_id, data)
        return rec


def empty_rows() -> dict:
    return {g: {**{c: 0 for c, _ in COLS}, "note": ""} for g, _ in GROUPS}


def _stamp(rec, by, what):
    now = datetime.datetime.now().strftime("%H:%M %d/%m/%Y")
    rec["updated_at"], rec["updated_by"] = now, by or ""
    rec["log"] = ((rec.get("log") or []) + [{"at": now, "by": by or "", "what": what}])[-LOG_KEEP:]


# ---------- số tự tính ----------
def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _fmt(v) -> str:
    v = _num(v)
    return str(int(v)) if float(v).is_integer() else f"{v:g}".replace(".", ",")


def row_total(row) -> float:
    return sum(_num(row.get(c)) for c in TOTAL_COLS)


def col_totals(rec) -> dict:
    out = {c: sum(_num(rec["rows"].get(g, {}).get(c)) for g, _ in GROUPS) for c, _ in COLS}
    out["total"] = sum(row_total(rec["rows"].get(g, {})) for g, _ in GROUPS)
    return out


def off_notes(rec) -> list:
    """['PhuLV', 'TuanTT nghỉ chiều'] – như Báo cáo đầu ngày ghi trong ngoặc sau số NV nghỉ"""
    return [o["acc"] if not o.get("part") else f"{o['acc']} nghỉ {o['part']}" for o in rec.get("off") or []]


def off_count(rec) -> float:
    return sum(0.5 if o.get("part") else 1 for o in rec.get("off") or [])


def summary_note(rec) -> str:
    """Câu ghi chú dòng Tổng NS: 'PhuLV, LongLQc nghỉ; TuanTT nghỉ chiều; PhuongDM, ThuyTRT tăng cường KD'"""
    full = [o["acc"] for o in rec.get("off") or [] if not o.get("part")]
    parts = ([f"{', '.join(full)} nghỉ"] if full else []) + \
        [f"{o['acc']} nghỉ {o['part']}" for o in rec.get("off") or [] if o.get("part")]
    if rec.get("kd"):
        parts.append(f"{', '.join(rec['kd'])} tăng cường KD")
    return "; ".join(parts)


def leave_info(rec):
    """Cho Báo cáo đầu ngày: (NS nghỉ dòng Tổng NS, tên người nghỉ, tên người tăng cường KD)"""
    return col_totals(rec)["nghi"], off_notes(rec), list(rec.get("kd") or [])


def staffing_line(rec, cmp_recs) -> str:
    """Câu giải trình nhân sự cho Kiểm tra tỷ lệ đáp ứng: số NV Nghe đi làm so với các ngày so sánh + ai nghỉ / tăng cường.
    rec: bảng ngày kiểm tra (None -> ''), cmp_recs: bảng các ngày so sánh (ngày nào không có bảng thì bỏ)"""
    if not rec:
        return ""
    nghe = rec["rows"].get("nghe") or {}
    now = _num(nghe.get("di_lam"))
    prev = [_num((r["rows"].get("nghe") or {}).get("di_lam")) for r in cmp_recs if r]
    text = f"- Nhân sự Nghe HTKH: {_fmt(now)} người đi làm"
    if prev:
        avg = sum(prev) / len(prev)
        text += (f", ít hơn trung bình các ngày so sánh ({_fmt(round(avg, 1))} người)" if now < avg - 0.25
                 else f" (trung bình các ngày so sánh {_fmt(round(avg, 1))} người)")
    if _num(nghe.get("p1_tc")):
        text += f"; {_fmt(nghe['p1_tc'])} người Nghe đi tăng cường"
    if rec.get("off"):
        text += "; nghỉ: " + ", ".join(off_notes(rec))
    if rec.get("kd"):
        text += "; tăng cường KD: " + ", ".join(rec["kd"])
    return text + "."


def parse_notes(text):
    """Ghi chú kiểu sheet cũ -> (người nghỉ [{acc, part}], người tăng cường KD, phần chữ còn lại).
    'PhuLV, LongLQc nghỉ' / 'TuanTT nghỉ chiều' / 'PhuongDM, ThanhTTb tăng cường KD'"""
    off, kd, rest = [], [], []
    for part in re.split(r"[;\n]+", str(text or "")):
        part = part.strip()
        if not part:
            continue
        names = lambda s: [x.strip() for x in s.split(",") if x.strip()]
        if _KD_RE.search(part):
            got = names(_KD_RE.sub("", part))
            if got and all(re.fullmatch(r"[\w.\-]+", x) for x in got):
                kd += got
                continue
        m = _OFF_RE.match(part)
        if m and all(re.fullmatch(r"[\w.\-]+", x) for x in names(m.group("names"))):
            p = (m.group("part") or "").lower()
            off += [{"acc": x, "part": "" if p.startswith("cả") else p} for x in names(m.group("names"))]
            continue
        rest.append(part)
    return off, kd, "; ".join(rest)


# ---------- tool tự tạo bảng ----------
def _is_holiday(group_id, day) -> bool:
    try:
        from web import scheduler
        return scheduler.is_holiday(group_id, day)
    except Exception:
        return False


def needs_table(group_id, day, is_holiday=None) -> bool:
    return day.weekday() != 6 and not (is_holiday or _is_holiday)(group_id, day)


def saturday_from_roster(group_id, day):
    """Lịch Thứ 7 đã chốt -> bảng NS (đếm mỗi người 1 lần theo việc chính ở ca đầu tiên trong ngày; phụ trách = Trưởng
    nhóm; Trưởng phòng / nghỉ / tăng cường = 0). Chưa chốt -> None"""
    import task_xep_lich as xl
    from web import config_store, roster as roster_mod

    gdata = config_store._entry("group", str(group_id), roster_mod.TASK_ID)["data"]
    iso = day.isoformat()
    done = (gdata.get(xl.DONE_KEY) or {}).get(iso) or {}
    cfg = xl.clean_cfg(gdata.get(xl.CFG_KEY))
    sat = [s for s in cfg["shifts"] if s["days"] == "sat"]
    sat.sort(key=lambda s: SAT_KIND_ORDER.index(s["kind"]) if s["kind"] in SAT_KIND_ORDER else 9)
    if not any(done.get(s["id"]) for s in sat):
        return None
    work = {xl.work_key(a, iso, sid): xl._saved_work(w)
            for sid, m in (done.get("_work") or {}).items() for a, w in (m or {}).items()}
    leads = {str(x.get("acc", "")).lower() for x in cfg.get("leads") or []}
    people, seen = {g: [] for g, _ in GROUPS}, set()
    for s in sat:
        for acc in done.get(s["id"]) or []:
            if acc.lower() in seen:
                continue
            seen.add(acc.lower())
            group = "tn" if acc.lower() in leads else WORK_TO_GROUP.get(xl._work_of(work, cfg, acc, iso, s["id"])["primary"], "nghe")
            people[group].append(acc)
    rows = empty_rows()
    for g, accs in people.items():
        rows[g]["di_lam"] = len(accs)
        rows[g]["note"] = ", ".join(accs)
    return rows


def ensure_day(group_id, day, by="tool", is_holiday=None, roster=None):
    """Bảo đảm ngày 'day' có bảng (gọi lúc 06:00 và khi mở trang). Trả về bản ghi hoặc None (CN / lễ / chưa có ngày nào).
    roster(group_id, day) -> rows | None (mặc định saturday_from_roster)"""
    if not needs_table(group_id, day, is_holiday):
        return None
    iso = day.isoformat()
    rows = None
    if day.weekday() == 5:
        try:
            rows = (roster or saturday_from_roster)(group_id, day)
        except Exception:
            rows = None

    def change(rec):
        if rows is not None and (rec is None or (rec.get("source") in ("roster", "copy") and not rec.get("edited"))):
            if rec and rec.get("source") == "roster" and rec.get("rows") == rows:
                return None
            new = {"rows": rows, "off": [], "kd": [], "source": "roster", "edited": False, "log": (rec or {}).get("log") or []}
            _stamp(new, by, "Đồng bộ từ lịch Thứ 7 đã chốt")
            return new
        if rec is not None:
            return None
        data = load(group_id)
        earlier = [k for k in data if k < iso]
        # ngày thường không copy từ Thứ 7 (ít người đi làm) -> lấy ngày thường gần nhất, không có mới dùng Thứ 7
        weekdays = [k for k in earlier if day.weekday() == 5 or datetime.date.fromisoformat(k).weekday() != 5]
        prev = max(weekdays or earlier, default=None)
        if not prev:
            return None
        src = data[prev]
        new = {"rows": copy.deepcopy(src.get("rows") or empty_rows()), "off": copy.deepcopy(src.get("off") or []),
               "kd": list(src.get("kd") or []), "source": "copy", "edited": False, "log": []}
        _stamp(new, by, f"Copy từ ngày {prev[8:10]}/{prev[5:7]}/{prev[:4]} – sửa lại cho đúng hôm nay")
        return new

    return _update(group_id, iso, change)


# ---------- người dùng sửa ----------
def _clean_num(v, label):
    if v in (None, ""):
        return 0
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        raise ValueError(f"{label}: '{v}' không phải số.") from None
    if x < 0 or x > 500 or (x * 2) != int(x * 2):
        raise ValueError(f"{label}: chỉ nhận số từ 0 tới 500, lẻ được 0,5.")
    return int(x) if x.is_integer() else x


def _clean_acc(v) -> str:
    acc = str(v or "").strip()
    if not re.fullmatch(r"[\w.\-]{1,40}", acc):
        raise ValueError(f"Tên '{acc[:40]}' không hợp lệ (chỉ chữ, số, dấu . - _).")
    return acc


def parse_day(text) -> datetime.date:
    day = datetime.date.fromisoformat(str(text))
    if day > datetime.date.today():
        raise ValueError("Không nhập cho ngày chưa tới.")
    if day.weekday() == 6:
        raise ValueError("Chủ nhật không cần bảng nhân sự.")
    return day


def apply_edit(group_id, day_iso, payload: dict, by: str) -> dict:
    """Lưu bảng người dùng sửa trên trang (cả bảng mới cho ngày chưa có)"""
    day = parse_day(day_iso)
    raw_rows = payload.get("rows") if isinstance(payload.get("rows"), dict) else {}
    rows = empty_rows()
    for g, glabel in GROUPS:
        src = raw_rows.get(g) if isinstance(raw_rows.get(g), dict) else {}
        for c, clabel in COLS:
            rows[g][c] = _clean_num(src.get(c), f"{glabel} – {clabel}")
        rows[g]["note"] = str(src.get("note") or "").strip()[:NOTE_MAX]
    off, seen = [], set()
    for o in (payload.get("off") or [])[:NAMES_MAX]:
        acc = _clean_acc((o or {}).get("acc"))
        part = str((o or {}).get("part") or "")
        if part not in PARTS:
            raise ValueError(f"Buổi nghỉ '{part}' không hợp lệ.")
        if acc.lower() not in seen:
            seen.add(acc.lower())
            off.append({"acc": acc, "part": part})
    kd = []
    for a in (payload.get("kd") or [])[:NAMES_MAX]:
        acc = _clean_acc(a)
        if acc.lower() not in {x.lower() for x in kd}:
            kd.append(acc)

    def change(rec):
        new = {"rows": rows, "off": off, "kd": kd, "source": "edit", "edited": True, "log": (rec or {}).get("log") or []}
        _stamp(new, by, "Sửa tay" if rec else "Thêm bảng")
        return new

    return _update(group_id, day.isoformat(), change)


def import_record(group_id, day_iso, rec, overwrite=False) -> bool:
    """Script nhập từ Google Sheet: ghi 1 ngày (đã có thì bỏ qua trừ khi overwrite)"""
    done = {"ok": False}

    def change(old):
        if old and not overwrite:
            return None
        done["ok"] = True
        new = {**rec, "source": "import", "edited": False, "log": []}
        _stamp(new, "", "Nhập từ Google Sheet")
        return new

    _update(group_id, day_iso, change)
    return done["ok"]


# ---------- bảng HTML (trang + ảnh) ----------
_TD = "border:1px solid #9aa4b2;padding:4px 7px;"
_HEAD = _TD + "background:#dbe8f6;font-weight:700;text-align:center;"


def table_html(day: datetime.date, rec: dict) -> str:
    """Bảng 1 ngày như sheet cũ (style ghi thẳng vào thẻ -> trang và ảnh PNG giống nhau)"""
    e = html.escape
    head = "".join(f'<td style="{_HEAD}">{e(h)}</td>' for h in
                   ("Ngày", "Nhóm việc", *(l for _, l in COLS), "Tổng NS", "Ghi chú"))
    body = []
    for i, (g, label) in enumerate(GROUPS):
        row = rec["rows"].get(g) or {}
        first = (f'<td rowspan="{len(GROUPS) + 1}" style="{_TD}text-align:center;font-weight:700;white-space:nowrap">'
                 f'{day:%d/%m/%Y}</td>') if i == 0 else ""
        body.append("<tr>" + first + f'<td style="{_TD}white-space:nowrap">{e(label)}</td>'
                    + "".join(f'<td style="{_TD}text-align:center">{_fmt(row.get(c))}</td>' for c, _ in COLS)
                    + f'<td style="{_TD}text-align:center">{_fmt(row_total(row))}</td>'
                    + f'<td style="{_TD}">{e(row.get("note") or "")}</td></tr>')
    tot = col_totals(rec)
    bold = "font-weight:700;background:#f3f6fa;"
    body.append(f'<tr><td style="{_TD}{bold}">Tổng NS</td>'
                + "".join(f'<td style="{_TD}{bold}text-align:center">{_fmt(tot[c])}</td>' for c, _ in COLS)
                + f'<td style="{_TD}{bold}text-align:center">{_fmt(tot["total"])}</td>'
                + f'<td style="{_TD}{bold}color:#9a3412">{e(summary_note(rec))}</td></tr>')
    return ('<table class="ns" style="border-collapse:collapse;background:#fff;color:#000;'
            'font:13px Arial,\'Segoe UI\',sans-serif">' + f"<tr>{head}</tr>" + "".join(body) + "</table>")


def version(rec) -> str:
    return hashlib.sha1(json.dumps([rec.get("rows"), rec.get("off"), rec.get("kd")], ensure_ascii=False,
                                   sort_keys=True).encode("utf-8")).hexdigest()[:10]


def cached_png(group_id, day_iso):
    """Ảnh bảng bản hiện tại (vẽ lại khi số đổi). Không có ngày đó -> None"""
    from web import thu7_store

    rec = load(group_id).get(day_iso)
    if not rec:
        return None
    folder = data_dir(group_id) / "images"
    folder.mkdir(exist_ok=True)
    path = folder / f"ns_{day_iso}_{version(rec)}.png"
    if not path.is_file():
        tmp = folder / f"tmp_{day_iso}.png"
        thu7_store.html_png(table_html(datetime.date.fromisoformat(day_iso), rec), tmp, width=1500)
        for old in folder.glob(f"ns_{day_iso}_*.png"):
            old.unlink(missing_ok=True)
        tmp.replace(path)
    return path


# ---------- Excel (bố cục như sheet cũ: 1 dòng tiêu đề, mỗi ngày 10 dòng, mới nhất trên cùng, Tổng NS là công thức) ----------
def to_xlsx(items) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    thin = Side(style="thin", color="9AA4B2")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for col, w in zip("ABCDEFGHI", (13, 22, 12, 13, 13, 10, 10, 10, 70)):
        ws.column_dimensions[col].width = w
    for i, h in enumerate(("Ngày", "Nhóm việc", *(l for _, l in COLS), "Tổng NS", "Ghi Chú"), start=1):
        c = ws.cell(1, i, h)
        c.font, c.border, c.alignment, c.fill = Font(bold=True), box, center, PatternFill("solid", fgColor="DBE8F6")
    r = 2
    for day, rec in sorted(items, key=lambda x: x[0], reverse=True):
        top = r
        for g, label in GROUPS:
            row = rec["rows"].get(g) or {}
            ws.cell(r, 2, label)
            for k, (c, _) in enumerate(COLS):
                ws.cell(r, 3 + k, _num(row.get(c)))
            ws.cell(r, 8, f"=SUM(C{r},E{r}:G{r})")
            ws.cell(r, 9, row.get("note") or "")
            r += 1
        ws.cell(r, 2, "Tổng NS").font = Font(bold=True)
        for col in "CDEFGH":
            ws[f"{col}{r}"] = f"=SUM({col}{top}:{col}{r - 1})"
            ws[f"{col}{r}"].font = Font(bold=True)
        ws.cell(r, 9, summary_note(rec))
        ws.cell(top, 1, day).number_format = "dd/mm/yyyy"
        ws.merge_cells(start_row=top, start_column=1, end_row=r, end_column=1)
        for rr in range(top, r + 1):
            for cc in range(1, 10):
                ws.cell(rr, cc).border = box
                if cc != 9:
                    ws.cell(rr, cc).alignment = center
        r += 1
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
