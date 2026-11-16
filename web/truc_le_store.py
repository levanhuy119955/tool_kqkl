"""Đăng ký trực lễ / Tết (tab 'Đăng ký trực' trên trang /lich-truc – anh HuyLV 16/11).

Mỗi danh sách = 1 cột acc, tiêu đề do người quản lý tự đặt ('Trực Tết 2027', 'Trực 30/4' …).
Người quản lý (đăng nhập PPC: admin hoặc có quyền task Xếp lịch trực) tạo / đổi tiêu đề / Mở / Khóa / xóa danh sách,
xóa tên bất kỳ lúc nào. NV không cần đăng nhập: chỉ thêm / bỏ tên khi danh sách đang Mở.
File: DATA_ROOT/groups/<gid>/dang_ky_truc/dk.json = {"lists": [{id, title, open, created, names: [{acc, at}]}], "log": [...]}
"""
import datetime
import json
import re
import threading

from web import settings

TASK_ID = "dang_ky_truc"
FILE = "dk.json"
ACC_RE = re.compile(r"[\w.\-]{2,40}")
MAX_NAMES = 300
LOG_KEEP = 500
_LOCK = threading.Lock()


def data_dir(group_id):
    path = settings.DATA_ROOT / "groups" / str(int(group_id)) / TASK_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def load(group_id) -> dict:
    try:
        data = json.loads((data_dir(group_id) / FILE).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("lists"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"lists": [], "log": []}


def _write(group_id, data):
    folder = data_dir(group_id)
    tmp = folder / f"{FILE}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    tmp.replace(folder / FILE)


def _now():
    return datetime.datetime.now().strftime("%H:%M %d/%m/%Y")


def apply(group_id, op, list_id=None, value="", manager=False, ip="") -> dict:
    """1 thao tác -> dữ liệu sau khi lưu. Sai / không đủ quyền -> ValueError
    op: create(value=tiêu đề), title, open, lock, delete (người quản lý); add, remove (value=acc)"""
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
            lists.insert(0, {"id": new_id, "title": value[:80], "open": True, "created": _now(), "names": []})
            what = f"Tạo danh sách '{value[:80]}' (đang mở)"
        else:
            lst = next((x for x in lists if x["id"] == list_id), None)
            if not lst:
                raise ValueError("Không có danh sách này (có thể vừa bị xóa) – tải lại trang.")
            if op in ("title", "open", "lock", "delete") and not manager:
                raise ValueError("Chỉ người quản lý (đăng nhập PPC) được làm việc này.")
            if op == "title":
                if not value:
                    raise ValueError("Tiêu đề không được trống.")
                what, lst["title"] = f"Đổi tiêu đề '{lst['title']}' → '{value[:80]}'", value[:80]
            elif op in ("open", "lock"):
                lst["open"] = op == "open"
                what = f"{'Mở' if lst['open'] else 'Khóa'} đăng ký '{lst['title']}'"
            elif op == "delete":
                lists.remove(lst)
                what = f"Xóa danh sách '{lst['title']}' ({len(lst['names'])} người)"
            elif op in ("add", "remove"):
                if not lst["open"] and not manager:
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
