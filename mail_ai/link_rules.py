"""
Cấu hình quy tắc "ICD liên kết" (sửa trên giao diện: tab 🔗 ICD liên kết trong mail_ai_gui.py, lưu vào link_rules.json).

Quy tắc: mail thuộc nhãn có quy tắc BẬT + khách đã có 1 ICD đang mở liên quan (khớp từ khóa trong mô tả, đúng Work cho phép)
→ KHÔNG chuyển bình thường mà tạo 1 ICD liên kết (Work = link_work_id, mô tả = nội dung mail, gán đúng NV đang giữ ICD cũ),
rồi đóng Incident gốc bằng trạng thái `close_status` của nhãn (mặc định DXLMua; nhãn CongNoCA đóng bằng CongNoCA).

Không có file link_rules.json (hoặc file lỗi) → dùng giá trị mặc định bên dưới = đúng như code cũ + nhãn CongNoCA.
Mỗi lượt chạy đọc lại file này một lần, nên sửa trên giao diện có hiệu lực từ lượt chạy kế tiếp.
"""
import json
import unicodedata
from pathlib import Path

from ._paths import DATA_DIR

BASE_DIR = DATA_DIR
RULES_PATH = BASE_DIR / "link_rules.json"
CATEGORIES_PATH = BASE_DIR / "categories.json"

DEFAULT_LINK_WORK = "136"          # "Xử lý điện thoại CA tư vấn"
DEFAULT_CLOSE_STATUS = "DXLMua"    # mã 372

_CKS_WORKS = ["60", "64"]          # 60 = ICD "Gia hạn CKS...", 64 = "Bkav CA"/mua mới
_GH_WORKS = ["60", "64", "119"]    # bảng định nghĩa nhãn: "GH CKS phát sinh chuyển work 119 hoặc 60"
_CAPLAI_WORKS = ["60", "64", "127"]    # nhãn CapLai chuyển work 127
_DAILY_WORKS = ["60", "64", "131"]     # nhãn DaiLy chuyển work 131

# Từ khóa nhận diện ICD cũ + Work của ICD cũ được xét (rỗng = mọi Work).
# Từ khóa lấy từ cột 'Định nghĩa' của bảng định nghĩa nhãn (16/10). Khi so khớp BỎ QUA DẤU và hoa thường (hóa = hoá, 'gia han' = 'gia hạn').
_DEFAULT_LABELS = {
    "MuaCKS": (["cks", "chữ ký số", "usb", "token", "mua mới", "mua cks", "báo giá", "bkav ca"], _CKS_WORKS, DEFAULT_CLOSE_STATUS),
    "GHPS": (["cks", "chữ ký số", "usb", "token", "gia hạn", "gh cks", "gh usb", "gh token", "cccd", "giấy phép", "đkkd",
              "giấy ủy quyền", "đơn gh", "đề nghị thanh toán"], _GH_WORKS, DEFAULT_CLOSE_STATUS),
    "CapLai": (["cks", "chữ ký số", "cấp lại", "thay đổi tên", "thay đổi địa chỉ", "đổi tên", "đổi địa chỉ", "chuyển tỉnh"],
               _CAPLAI_WORKS, DEFAULT_CLOSE_STATUS),
    "DaiLy": (["đại lý", "cộng tác viên", "ctv", "cks", "chữ ký số"], _DAILY_WORKS, DEFAULT_CLOSE_STATUS),
    "MuaeHD": (["ehd", "e-hd", "ehoadon", "hóa đơn điện tử", "mua hóa đơn", "số hóa đơn", "báo giá hóa đơn", "hđđt"], [], DEFAULT_CLOSE_STATUS),
    "MuaIvan": (["ivan", "bảo hiểm", "bhxh", "gói cơ bản"], [], DEFAULT_CLOSE_STATUS),
    "Mua_eQLHD": (["eqlhđ", "eqlhd", "quản lý hóa đơn", "hóa đơn đầu vào"], [], DEFAULT_CLOSE_STATUS),
    "Mua_eCT": (["echứng từ", "e-chứng từ", "ect", "chứng từ khấu trừ", "chứng từ thuế", "thuế tncn", "tncn", "thu nhập cá nhân"],
                [], DEFAULT_CLOSE_STATUS),
    # Nhãn thêm 16/10: công nợ CA gắn vào ICD đang mở của khách (GH CKS / eHD / IVan / công nợ...), đóng hồ sơ gốc bằng CongNoCA
    # (mã 3956, KHÔNG phải CongNo 358). Bảng định nghĩa: KH gửi UNC / ghi đã thanh toán, đã có NV mở ICD -> tạo ICD 136, đóng CongNoCA.
    "CongNoCA": (["cks", "chữ ký số", "usb", "token", "công nợ", "thanh toán", "unc", "hóa đơn", "chuyển tiền", "xuất hd",
                  "gia hạn", "gh cks", "ehd", "hóa đơn điện tử", "ivan"], _GH_WORKS, "CongNoCA"),
}


def default_rules() -> dict:
    return {
        "labels": {
            code: {"enabled": True, "keywords": list(kw), "work_ids": list(wk), "link_work_id": DEFAULT_LINK_WORK,
                   "close_status": close}
            for code, (kw, wk, close) in _DEFAULT_LABELS.items()
        },
        "exclude_keywords": ["thu hồi"],     # ICD cũ có mô tả chứa cụm này là quy trình khác -> không liên kết
        "pool_prefix": "kho_",               # ICD cũ do tài khoản Kho_... (kho chung) giữ -> bỏ qua, tìm ICD khác
        "mst_guard": True,                   # mô tả ICD ghi MST mà không trùng MST trong mail -> ICD đơn vị khác, không liên kết
    }


def fold(text: str) -> str:
    """Chữ thường + bỏ dấu tiếng Việt (đ -> d), gộp khoảng trắng: so khớp từ khóa không phụ thuộc cách gõ dấu (hóa / hoá / hoa)"""
    s = unicodedata.normalize("NFD", str(text or "")).replace("đ", "d").replace("Đ", "D")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return " ".join(s.lower().split())


def _clean_list(v) -> list:
    if isinstance(v, str):
        v = [x for x in v.replace(";", ",").replace("\n", ",").split(",")]
    return [str(x).strip() for x in (v or []) if str(x).strip()]


def load_rules() -> dict:
    """Quy tắc đang áp dụng = mặc định + phần người dùng đã sửa (link_rules.json). Lỗi đọc -> mặc định"""
    rules = default_rules()
    try:
        saved = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return rules
    if not isinstance(saved, dict):
        return rules
    for code, r in (saved.get("labels") or {}).items():
        if not isinstance(r, dict):
            continue
        base = rules["labels"].setdefault(code, {"enabled": False, "keywords": [], "work_ids": [],
                                                 "link_work_id": DEFAULT_LINK_WORK, "close_status": DEFAULT_CLOSE_STATUS})
        if "enabled" in r:
            base["enabled"] = bool(r["enabled"])
        if "keywords" in r:
            base["keywords"] = _clean_list(r["keywords"])
        if "work_ids" in r:
            base["work_ids"] = [w for w in _clean_list(r["work_ids"]) if w.isdigit()]
        if str(r.get("link_work_id", "")).strip().isdigit():
            base["link_work_id"] = str(r["link_work_id"]).strip()
        if str(r.get("close_status", "")).strip():
            base["close_status"] = str(r["close_status"]).strip()
    if "exclude_keywords" in saved:
        rules["exclude_keywords"] = _clean_list(saved["exclude_keywords"])
    if "pool_prefix" in saved:
        rules["pool_prefix"] = str(saved["pool_prefix"] or "").strip().lower()
    if "mst_guard" in saved:
        rules["mst_guard"] = bool(saved["mst_guard"])
    return rules


def save_rules(rules: dict):
    tmp = RULES_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rules, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(RULES_PATH)


# ---- mã trạng thái (GHPS, DXLMua, CongNoCA...) <-> incident_status_id, từ categories.json ----
def status_map() -> dict:
    """{mã trạng thái: incident_status_id} gồm 19+ nhãn và các mã ngoài nhãn (DXLMua, CongNo...). Lỗi đọc -> {}"""
    out = {}
    try:
        data = json.loads(CATEGORIES_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    for c in data.get("categories", []):
        if isinstance(c.get("incident_status_id"), int):
            out[c["code"]] = c["incident_status_id"]
    for k, v in (data.get("_unmapped_incident_status_ids_found_in_ccs") or {}).items():
        if isinstance(v, int):
            out.setdefault(k, v)
    return out


def status_id_for_code(code: str):
    for k, v in status_map().items():
        if k.lower() == str(code).lower():
            return v
    return None


def code_for_status_id(status_id):
    """Mã trạng thái ứng với id (nhãn trong categories.json được ưu tiên); không có -> None"""
    for k, v in status_map().items():
        if v == status_id:
            return k
    return None


def close_status_for_label(label: str, rules: dict | None = None) -> str:
    """Mã trạng thái dùng đóng hồ sơ gốc khi nhãn này đi qua quy tắc liên kết (mặc định DXLMua)"""
    r = (rules or load_rules())["labels"].get(label) or {}
    return r.get("close_status") or DEFAULT_CLOSE_STATUS
