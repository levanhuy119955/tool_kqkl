"""Đăng ký trực lễ / Tết (tab 'Đăng ký trực' trên trang /lich-truc – anh HuyLV 16/11).

Mỗi danh sách = 1 cột acc, tiêu đề do người quản lý tự đặt ('Trực Tết 2027', 'Trực 30/4' …) + khoảng ngày lễ (từ – đến)
để task Xếp lịch trực Lễ sau này tự tìm đúng danh sách: lists_for(data, từ, đến) / registered_accs(...).
Người quản lý (đăng nhập PPC: admin hoặc có quyền task Xếp lịch trực) tạo / đổi tiêu đề, ngày / Mở / Khóa / lưu trữ,
xóa tên bất kỳ lúc nào. NV không cần đăng nhập: chỉ thêm / bỏ tên khi danh sách đang Mở.
KHÔNG xóa hẳn danh sách: 'Lưu trữ' chỉ ẩn khỏi NV (khôi phục được), dữ liệu giữ để dùng về sau. Mỗi lần ghi giữ bản trước ở dk.json.bak.
File: DATA_ROOT/groups/<gid>/dang_ky_truc/dk.json =
  {"lists": [{id, title, from, to, open, archived, created, names: [{acc, at}]}], "log": [{at, ip, what}]}
  (from / to: 'YYYY-MM-DD' hoặc '' khi chưa đặt)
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
            lists.insert(0, {"id": new_id, "title": value[:80], "from": "", "to": "", "open": True, "archived": False,
                             "created": _now(), "names": []})
            what = f"Tạo danh sách '{value[:80]}' (đang mở)"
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
            elif op == "dates":
                lst["from"], lst["to"] = _dates(value)
                what = f"'{lst['title']}': ngày trực {lst['from'] or '–'} → {lst['to'] or '–'}"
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
