"""Đăng ký trực lễ / Tết (tab 'Đăng ký trực' trên trang /lich-truc – anh HuyLV 16/11).

Mỗi danh sách = 1 cột acc, tiêu đề do người quản lý tự đặt ('Trực Tết 2027', 'Trực 30/4' …) + khoảng ngày lễ (từ – đến)
để task Xếp lịch trực Lễ sau này tự tìm đúng danh sách: lists_for(data, từ, đến) / registered_accs(...).
Người quản lý (đăng nhập PPC: admin hoặc có quyền task Xếp lịch trực) tạo / đổi tiêu đề, ngày / Mở / Khóa / lưu trữ,
xóa tên bất kỳ lúc nào. NV không cần đăng nhập: chỉ thêm / bỏ tên khi danh sách đang Mở.
KHÔNG xóa hẳn danh sách: 'Lưu trữ' chỉ ẩn khỏi NV (khôi phục được), dữ liệu giữ để dùng về sau. Mỗi lần ghi giữ bản trước ở dk.json.bak.
File: DATA_ROOT/groups/<gid>/dang_ky_truc/dk.json =
  {"lists": [{id, title, from, to, open, archived, created, names: [{acc, at}]}], "log": [{at, ip, what}]}
  (from / to: 'YYYY-MM-DD' hoặc '' khi chưa đặt; 'table' = bảng lịch trực của danh sách – xem apply_table)
"""
import datetime
import json
import re
import shutil
import threading
from pathlib import Path

from web import settings

TASK_ID = "dang_ky_truc"
FILE = "dk.json"
ACC_RE = re.compile(r"[\w.\-]{2,40}")
MAX_NAMES = 300
LOG_KEEP = 1000
_LOCK = threading.Lock()


def data_dir(group_id):
    path = settings.DATA_ROOT / "groups" / str(int(group_id)) / TASK_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_file(path) -> dict:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("lists"), list):
            for lst in data["lists"]:                      # bản ghi cũ (trước khi có ngày / lưu trữ)
                lst.setdefault("from", ""), lst.setdefault("to", ""), lst.setdefault("archived", False)
            return data
    except (OSError, ValueError):
        pass
    return {"lists": [], "log": []}


def load(group_id) -> dict:
    return load_file(data_dir(group_id) / FILE)


def load_worker() -> dict:
    """Trong lượt chạy task (tiến trình con, vd Xếp lịch trực Lễ): dữ liệu đăng ký của nhóm đang chạy. Tool desktop -> rỗng"""
    from app_config import get_persistent_data_dir, is_runtime_overridden

    if not is_runtime_overridden():
        return {"lists": [], "log": []}
    return load_file(Path(get_persistent_data_dir()).parent / TASK_ID / FILE)


def _write(group_id, data):
    folder = data_dir(group_id)
    if (folder / FILE).exists():
        shutil.copyfile(folder / FILE, folder / f"{FILE}.bak")
    tmp = folder / f"{FILE}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(folder / FILE)


# ---------- đọc cho task khác ----------
def lists_for(data, day_from, day_to=None, include_archived=True) -> list:
    """Danh sách có khoảng ngày giao với [day_from, day_to] (date hoặc 'YYYY-MM-DD'). Danh sách chưa đặt ngày: bỏ qua"""
    a = str(day_from)[:10]
    b = str(day_to or day_from)[:10]
    return [x for x in data.get("lists") or []
            if x.get("from") and x.get("to") and x["from"] <= b and a <= x["to"] and (include_archived or not x.get("archived"))]


def registered_accs(data, day_from, day_to=None) -> list:
    """Acc đã đăng ký trực trong khoảng ngày (theo thứ tự đăng ký, không trùng)"""
    out, seen = [], set()
    for lst in lists_for(data, day_from, day_to):
        for n in lst["names"]:
            if n["acc"].lower() not in seen:
                seen.add(n["acc"].lower())
                out.append(n["acc"])
    return out


# ---------- sửa ----------
def _now():
    return datetime.datetime.now().strftime("%H:%M %d/%m/%Y")


def _dates(value):
    """'YYYY-MM-DD|YYYY-MM-DD' (hoặc '|' để bỏ) -> (from, to)"""
    a, _sep, b = str(value or "").partition("|")
    a, b = a.strip(), (b.strip() or a.strip())
    if not a and not b:
        return "", ""
    try:
        da, db = datetime.date.fromisoformat(a), datetime.date.fromisoformat(b)
    except ValueError:
        raise ValueError("Ngày không hợp lệ.") from None
    if db < da:
        raise ValueError("'Đến ngày' phải sau 'Từ ngày'.")
    if (db - da).days > 60:
        raise ValueError("Khoảng ngày trực tối đa 60 ngày.")
    return da.isoformat(), db.isoformat()


_RANGE_RE = re.compile(r"(\d{1,2})(?:/(\d{1,2}))?(?:/(\d{4}))?\s*(?:[-–—]|đến)\s*(\d{1,2})/(\d{1,2})/(\d{4})", re.I)
_DAY_RE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})")


def span_text(a, b) -> str:
    """'2026-11-24','2026-11-24' -> '24/11/2026' (1 ngày không ghi 'đến'); khác ngày -> '24/11 – 26/11/2026'"""
    if not a:
        return ""
    d0, d1 = datetime.date.fromisoformat(a), datetime.date.fromisoformat(b or a)
    if d0 == d1:
        return f"{d0:%d/%m/%Y}"
    return f"{d0:%d/%m}{'' if d0.year == d1.year else f'/{d0.year}'} – {d1:%d/%m/%Y}"


def title_dates(title):
    """Ngày trực đọc từ tiêu đề (anh HuyLV 19/11): '… 24/11/2026' -> 1 ngày; '… từ 24/11 - 26/11/2026' (hoặc '24 - 26/11/2026',
    '30/12/2026 đến 02/01/2027') -> khoảng. Không đọc được -> None"""
    t = str(title or "")
    try:
        m = _RANGE_RE.search(t)
        if m:
            d1 = datetime.date(int(m.group(6)), int(m.group(5)), int(m.group(4)))
            d0 = datetime.date(int(m.group(3) or d1.year), int(m.group(2) or d1.month), int(m.group(1)))
            if d0 > d1 and not m.group(3):                 # '30/12 - 02/01/2027' -> 30/12/2026
                d0 = d0.replace(year=d0.year - 1)
            return _dates(f"{d0}|{d1}")
        m = _DAY_RE.search(t)
        if m:
            d = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return d.isoformat(), d.isoformat()
    except ValueError:
        pass
    return None


def apply(group_id, op, list_id=None, value="", manager=False, ip="") -> dict:
    """1 thao tác -> dữ liệu sau khi lưu. Sai / không đủ quyền -> ValueError
    op: create(value=tiêu đề), title, dates(value='từ|đến'), open, lock, archive, restore (người quản lý);
        add, remove (value=acc) – đã khóa: không ai thêm được, người quản lý chỉ bỏ tên"""
    value = str(value or "").strip()
    with _LOCK:
        data = load(group_id)
        lists = data["lists"]
        if op == "create":
            if not manager:
                raise ValueError("Chỉ người quản lý (đăng nhập PPC) được tạo danh sách.")
            if not value:
                raise ValueError("Nhập tiêu đề, vd 'Trực Tết 2027'.")
            new_id = max((x["id"] for x in lists), default=0) + 1
            a, b = title_dates(value) or ("", "")
            lists.insert(0, {"id": new_id, "title": value[:80], "from": a, "to": b, "open": True, "archived": False,
                             "created": _now(), "names": []})
            what = f"Tạo danh sách '{value[:80]}' (đang mở)" + (f", ngày trực {span_text(a, b)} (đọc từ tiêu đề)" if a else "")
        else:
            lst = next((x for x in lists if x["id"] == list_id), None)
            if not lst:
                raise ValueError("Không có danh sách này – tải lại trang.")
            if op in ("title", "dates", "open", "lock", "archive", "restore") and not manager:
                raise ValueError("Chỉ người quản lý (đăng nhập PPC) được làm việc này.")
            if lst.get("archived") and op not in ("restore", "title", "dates"):
                raise ValueError(f"'{lst['title']}' đã lưu trữ – khôi phục trước khi sửa.")
            if op == "title":
                if not value:
                    raise ValueError("Tiêu đề không được trống.")
                what, lst["title"] = f"Đổi tiêu đề '{lst['title']}' → '{value[:80]}'", value[:80]
                got = title_dates(value)
                if got:                                    # tiêu đề có ngày -> cập nhật Ngày trực theo tiêu đề
                    lst["from"], lst["to"] = got
                    what += f", ngày trực {span_text(*got)}"
            elif op == "dates":
                lst["from"], lst["to"] = _dates(value)
                what = f"'{lst['title']}': ngày trực {span_text(lst['from'], lst['to']) or '(bỏ)'}"
            elif op in ("open", "lock"):
                lst["open"] = op == "open"
                what = f"{'Mở' if lst['open'] else 'Khóa'} đăng ký '{lst['title']}'"
            elif op in ("archive", "restore"):
                lst["archived"] = op == "archive"
                if lst["archived"]:
                    lst["open"] = False
                what = f"{'Lưu trữ' if lst['archived'] else 'Khôi phục'} danh sách '{lst['title']}' ({len(lst['names'])} người)"
            elif op in ("add", "remove"):
                if not lst["open"] and (op == "add" or not manager):     # đã khóa: không ai đăng ký thêm; QL chỉ bỏ tên
                    raise ValueError(f"'{lst['title']}' đã khóa, không đăng ký / bỏ tên được nữa.")
                hit = next((n for n in lst["names"] if n["acc"].lower() == value.lower()), None)
                if op == "add":
                    if not ACC_RE.fullmatch(value):
                        raise ValueError("Acc chỉ gồm chữ, số, dấu . _ - (2–40 ký tự), vd TuanTT.")
                    if hit:
                        raise ValueError(f"{hit['acc']} đã có trong danh sách.")
                    if len(lst["names"]) >= MAX_NAMES:
                        raise ValueError("Danh sách đã đầy.")
                    lst["names"].append({"acc": value, "at": _now()})
                    what = f"{value} đăng ký '{lst['title']}'"
                else:
                    if not hit:
                        raise ValueError(f"'{value[:40]}' không có trong danh sách.")
                    lst["names"].remove(hit)
                    what = f"Bỏ {hit['acc']} khỏi '{lst['title']}'"
            else:
                raise ValueError("Thao tác không hợp lệ.")
        data["log"] = (data.get("log") or [])[-(LOG_KEEP - 1):] + [{"at": _now(), "ip": str(ip)[:45], "what": what}]
        _write(group_id, data)
        return data


# ---------- Bảng lịch trực (anh HuyLV 19/11): mỗi danh sách 1 bảng, dựng theo mẫu Excel lịch trực lễ Phòng 1 để xin duyệt.
# lst["table"] = {title, days: [iso], shifts: [{name, rows: [[ô mỗi ngày]]}], final, final_at, archived, updated}
# CHỈ admin web sửa (server.py kiểm tra); NV xem được cả lúc Chờ duyệt. Chưa đồng bộ đi đâu ----------
WD_VI = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")
DEFAULT_SHIFTS = (("Ca 3 (8h - 17h00)", 5), ("Ca 4 (12h - 21h00)", 1), ("Dự Phòng", 2))


def _clean_table(raw, old) -> dict:
    """Bảng gửi lên (từ trình duyệt) -> bảng hợp lệ, giữ trạng thái chốt / lưu trữ của bảng cũ. Sai -> ValueError"""
    if not isinstance(raw, dict):
        raise ValueError("Bảng gửi lên không hợp lệ.")
    title = " ".join(str(raw.get("title") or "").split())[:120]
    if not title:
        raise ValueError("Tên bảng không được trống.")
    days = []
    for d in raw.get("days") or []:
        try:
            iso = datetime.date.fromisoformat(str(d)[:10]).isoformat()
        except ValueError:
            raise ValueError(f"Ngày '{str(d)[:20]}' không hợp lệ.") from None
        if iso in days:
            raise ValueError(f"Ngày {iso} bị trùng cột.")
        days.append(iso)
    if not 1 <= len(days) <= 31:
        raise ValueError("Bảng cần 1–31 cột ngày.")
    shifts = []
    for s in raw.get("shifts") or []:
        name = " ".join(str((s or {}).get("name") or "").split())[:60]
        rows = (s or {}).get("rows") or []
        if not name:
            raise ValueError("Tên ca không được trống.")
        if not 1 <= len(rows) <= 40:
            raise ValueError(f"'{name}': cần 1–40 dòng.")
        clean = []
        for r in rows:
            r = list(r or [])[:len(days)] + [""] * max(0, len(days) - len(r or []))
            clean.append([" ".join(str(v or "").split())[:60] for v in r])
        shifts.append({"name": name, "rows": clean})
    if not 1 <= len(shifts) <= 12:
        raise ValueError("Bảng cần 1–12 ca.")
    order = sorted(range(len(days)), key=days.__getitem__)      # cột luôn theo thứ tự ngày (ô đi theo cột)
    days = [days[k] for k in order]
    for s in shifts:
        s["rows"] = [[r[k] for k in order] for r in s["rows"]]
    return {**(old or {}), "title": title, "days": days, "shifts": shifts, "updated": _now()}


def apply_table(group_id, op, list_id, value=None, ip="") -> dict:
    """Thao tác của ADMIN (server.py đã kiểm tra quyền) -> dữ liệu sau khi lưu. Sai -> ValueError
    op: t_create, t_save(value=bảng), t_final, t_unfinal, t_archive, t_restore, t_delete (bảng chưa chốt),
        delete (xóa hẳn danh sách + bảng chưa chốt)"""
    with _LOCK:
        data = load(group_id)
        lst = next((x for x in data["lists"] if x["id"] == list_id), None)
        if not lst:
            raise ValueError("Không có danh sách này – tải lại trang.")
        tb = lst.get("table")
        if op == "delete":
            if tb and tb.get("final"):
                raise ValueError(f"Bảng lịch trực của '{lst['title']}' đã chốt – Bỏ chốt bảng trước rồi mới xóa được danh sách.")
            data["lists"].remove(lst)
            what = f"XÓA HẲN danh sách '{lst['title']}' ({len(lst['names'])} người)" + (" + bảng lịch trực" if tb else "")
        elif op == "t_create":
            if tb:
                raise ValueError("Danh sách này đã có bảng lịch trực.")
            got = title_dates(lst["title"])      # ngày trong tiêu đề thắng 'Ngày trực' cũ (danh sách tạo trước 19/11)
            if got:
                lst["from"], lst["to"] = got
            if not lst.get("from"):
                raise ValueError("Tiêu đề không có ngày (vd 24/11/2026) – ghi ngày vào tiêu đề hoặc đặt 'Ngày trực' trước.")
            d0, d1 = datetime.date.fromisoformat(lst["from"]), datetime.date.fromisoformat(lst["to"] or lst["from"])
            days = [(d0 + datetime.timedelta(days=i)).isoformat() for i in range(min(31, (d1 - d0).days + 1))]
            lst["table"] = {"title": lst["title"], "days": days, "final": False, "final_at": "", "archived": False,
                            "updated": _now(), "shifts": [{"name": n, "rows": [[""] * len(days) for _ in range(k)]}
                                                          for n, k in DEFAULT_SHIFTS]}
            what = f"Tạo bảng lịch trực '{lst['title']}'"
        else:
            if not tb:
                raise ValueError("Danh sách này chưa có bảng lịch trực.")
            if op == "t_save":
                if tb.get("final") or tb.get("archived"):
                    raise ValueError("Bảng đã chốt / lưu trữ – Bỏ chốt / khôi phục trước khi sửa.")
                lst["table"] = _clean_table(value, tb)
                what = f"Sửa bảng lịch trực '{lst['table']['title']}'"
            elif op in ("t_final", "t_unfinal"):
                if tb.get("archived"):
                    raise ValueError("Bảng đã lưu trữ – khôi phục trước.")
                tb["final"], tb["final_at"] = op == "t_final", _now() if op == "t_final" else ""
                if tb["final"]:                 # server.py đã đưa bảng sang Lịch trực lễ (nháp) trước khi chốt
                    tb["pushed_at"] = tb["final_at"]
                what = f"{'Chốt' if tb['final'] else 'Bỏ chốt'} bảng lịch trực '{tb['title']}'" + (" + đưa sang Lịch trực lễ" if tb["final"] else "")
            elif op in ("t_archive", "t_restore"):
                tb["archived"] = op == "t_archive"
                what = f"{'Lưu trữ' if tb['archived'] else 'Khôi phục'} bảng lịch trực '{tb['title']}'"
            elif op == "t_delete":
                if tb.get("final"):
                    raise ValueError("Bảng đã chốt – Bỏ chốt trước rồi mới xóa được.")
                lst.pop("table")
                what = f"Xóa bảng lịch trực '{tb['title']}'"
            else:
                raise ValueError("Thao tác không hợp lệ.")
        data["log"] = (data.get("log") or [])[-(LOG_KEEP - 1):] + [{"at": _now(), "ip": str(ip)[:45], "what": what}]
        _write(group_id, data)
        return data


def find_table(group_id, list_id):
    lst = next((x for x in load(group_id)["lists"] if x["id"] == list_id), None)
    return lst.get("table") if lst else None


def _day_head(iso) -> tuple:
    d = datetime.date.fromisoformat(iso)
    return WD_VI[d.weekday()], f"{d:%d/%m/%Y}"


def table_html(tb) -> str:
    """Bảng như mẫu Excel: dòng tiêu đề vàng, cột 'Ca làm việc' gộp theo ca, mỗi ô 1 acc"""
    from html import escape as e

    ncol = len(tb["days"]) + 1
    td = "border:1px solid #000;padding:5px 10px;font:bold 14px Arial,sans-serif;text-align:center;min-width:130px"
    rows = [f"<tr><td colspan='{ncol}' style='{td};background:#ffff00;font-size:16px'>{e(tb['title'])}</td></tr>",
            f"<tr><td style='{td};background:#ffff00;text-align:left;min-width:240px'>Ca làm việc</td>"
            + "".join(f"<td style='{td};background:#ffff00'>{a}<br>{b}</td>" for a, b in map(_day_head, tb["days"])) + "</tr>"]
    for s in tb["shifts"]:
        for i, r in enumerate(s["rows"]):
            lab = (f"<td rowspan='{len(s['rows'])}' style='{td};text-align:left'>{e(s['name'])}</td>" if i == 0 else "")
            rows.append("<tr>" + lab + "".join(f"<td style='{td}'>{e(v)}</td>" for v in r) + "</tr>")
    return f"<table style='border-collapse:collapse;background:#fff;color:#000'>{''.join(rows)}</table>"


def cached_png(group_id, list_id):
    """Ảnh bảng hiện tại (vẽ lại khi bảng đổi). Không có bảng -> None"""
    import hashlib

    from web import thu7_store

    tb = find_table(group_id, list_id)
    if not tb:
        return None
    ver = hashlib.sha1(json.dumps([tb["title"], tb["days"], tb["shifts"]], ensure_ascii=False).encode("utf-8")).hexdigest()[:10]
    folder = data_dir(group_id) / "images"
    folder.mkdir(exist_ok=True)
    path = folder / f"bang_{int(list_id)}_{ver}.png"
    if not path.is_file():
        for old in folder.glob(f"bang_{int(list_id)}_*.png"):
            old.unlink(missing_ok=True)
        tmp = folder / f"tmp_{int(list_id)}.png"
        thu7_store.html_png(table_html(tb), tmp, width=300 + 160 * len(tb["days"]))
        tmp.replace(path)
    return path


def table_xlsx(tb) -> bytes:
    """Excel đúng mẫu lịch trực lễ Phòng 1 – import thẳng vào Lịch trực lễ được (task_xep_lich._parse_assigned_blocks)"""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Lich truc"
    side = Side(style="thin", color="000000")
    box, bold = Border(left=side, right=side, top=side, bottom=side), Font(name="Arial", bold=True, size=11)
    yellow, mid = PatternFill("solid", fgColor="FFFF00"), Alignment(horizontal="center", vertical="center", wrap_text=True)
    left = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ncol = len(tb["days"]) + 1

    def put(r, c, v, fill=None, align=mid):
        cell = ws.cell(r, c, v)
        cell.font, cell.border, cell.alignment = bold, box, align
        if fill:
            cell.fill = fill
    for c in range(1, ncol + 1):
        put(1, c, tb["title"] if c == 1 else None, yellow)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncol)
    ws.cell(1, 1).font = Font(name="Arial", bold=True, size=13)
    put(2, 1, "Ca làm việc", yellow, left)
    for c, iso in enumerate(tb["days"], start=2):
        a, b = _day_head(iso)
        put(2, c, f"{a}\n{b}", yellow)
    ws.row_dimensions[2].height = 32
    r = 3
    for s in tb["shifts"]:
        for i, row in enumerate(s["rows"]):
            put(r + i, 1, s["name"] if i == 0 else None, None, left)
            for c, v in enumerate(row, start=2):
                put(r + i, c, v or None)
        if len(s["rows"]) > 1:
            ws.merge_cells(start_row=r, start_column=1, end_row=r + len(s["rows"]) - 1, end_column=1)
        r += len(s["rows"])
    ws.column_dimensions["A"].width = 32
    for c in range(2, ncol + 1):
        ws.column_dimensions[get_column_letter(c)].width = 20
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
