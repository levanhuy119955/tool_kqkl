"""
Mẫu tiêu đề thư Bkav: KH trả lời thư do 1 bộ phận Bkav gửi -> tiêu đề mang mẫu cố định của bộ phận đó.

Mỗi mẫu: {"pattern": cụm chữ trong tiêu đề, "dept": bộ phận gửi, "labels": [nhãn được chọn]}.
- Khớp: tiêu đề (bỏ dấu, chữ thường) có chứa pattern; nhiều mẫu khớp -> lấy mẫu DÀI nhất (cụ thể nhất).
- Có mẫu khớp -> AI được báo "thư trả lời bộ phận X, chỉ chọn trong các nhãn ..., dựa vào nội dung để chọn đúng sản phẩm".
- labels rỗng = CHƯA XÁC ĐỊNH: chỉ báo bộ phận cho AI, không giới hạn nhãn.
- Nhóm nhãn chỉ ràng buộc YÊU CẦU CHÍNH (việc khách trả lời thư đó, AI đặt đầu tiên); nội dung có thêm yêu cầu độc lập
  khác (mua, gia hạn...) thì AI vẫn liệt kê thêm, tool tạo ICD phụ như thư nhiều yêu cầu.
- Yêu cầu chính ngoài nhóm -> không tự xử lý, chuyển NV (queue_runner).

Bảng mặc định lập từ log bản desktop 15/9 – 29/10/2026 (1.510 hồ sơ, 71% là thư trả lời mẫu Bkav). Sửa ở tab Cấu hình
(bản web ghi ra subject_rules.json trong thư mục dữ liệu).
"""
import json
import os
from pathlib import Path

from ._paths import DATA_DIR
from .link_rules import fold
from . import thu_mau

RULES_PATH = DATA_DIR / "subject_rules.json"
THU_MAU_PATH = DATA_DIR / "thu_mau.json"
# Cách nhận diện tiêu đề (tab Cấu hình, bật qua lại): "new" = bảng Thư mẫu CCS (thu_mau.py), khác = mẫu tiêu đề cũ ở dưới
NEW_MODE = os.environ.get("MAILAI_SUBJECT_MODE", "") == "new"


def _thu_mau_table() -> dict:
    try:
        return json.loads(THU_MAU_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}

# Bảng mặc định: subject_rules.default.json (web đọc file này làm giá trị mặc định ở tab Cấu hình – không import gói
# trước khi đặt MAILAI_DATA_DIR). 5 mẫu cuối nhãn rỗng = chưa xác định, bổ sung sau.
DEFAULT_RULES = json.loads((Path(__file__).with_name("subject_rules.default.json")).read_text(encoding="utf-8"))


def _clean(rules) -> list:
    out = []
    for r in rules if isinstance(rules, list) else []:
        if not isinstance(r, dict) or not fold(r.get("pattern", "")):
            continue
        labels = r.get("labels") or []
        if isinstance(labels, str):
            labels = labels.replace(";", ",").split(",")
        out.append({"pattern": str(r["pattern"]).strip(), "dept": str(r.get("dept") or "").strip(),
                    "labels": [str(x).strip() for x in labels if str(x).strip()]})
    return out


def load_rules() -> list:
    """subject_rules.json (bản web ghi từ tab Cấu hình); chưa có / lỗi -> bảng mặc định"""
    try:
        return _clean(json.loads(RULES_PATH.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return _clean(DEFAULT_RULES)


def rules_text() -> str:
    """cho dấu vân tay prompt: đổi bảng mẫu -> phân loại lại các mail chưa xử lý"""
    if NEW_MODE:
        rows = [{k: r.get(k) for k in ("subject", "labels", "status", "situation", "product")}
                for r in _thu_mau_table().get("rows", [])]
        return json.dumps(["new", rows], ensure_ascii=False, sort_keys=True)
    return json.dumps(load_rules(), ensure_ascii=False, sort_keys=True)


def match(subject: str, rules: list | None = None) -> dict | None:
    """-> {"pattern", "dept", "labels", ...} hoặc None. Cách mới: labels rỗng khi tiêu đề chưa duyệt (không khóa nhóm)."""
    if NEW_MODE and rules is None:
        row = thu_mau.match(subject, _thu_mau_table())
        if not row:
            return None
        locked = row.get("status") == thu_mau.DUYET
        return {"pattern": row["subject"], "dept": thu_mau.describe(row),
                "labels": list(row.get("labels") or []) if locked else [], "_row": row, "_new": not locked}
    s = fold(subject)
    hits = [r for r in (load_rules() if rules is None else rules) if fold(r["pattern"]) in s]
    return max(hits, key=lambda r: len(fold(r["pattern"]))) if hits else None


def hint(rule: dict | None) -> str:
    """dòng ngữ cảnh gửi kèm cho AI"""
    if not rule:
        return ""
    if rule.get("_row"):
        return thu_mau.hint(rule["_row"])
    text = (f"NGỮ CẢNH: tiêu đề khớp mẫu thư do bộ phận \"{rule['dept'] or 'Bkav'}\" của Bkav gửi cho khách "
            f"(mẫu \"{rule['pattern']}\") – đây là khách TRẢ LỜI thư đó.")
    if rule["labels"]:
        text += (f" Yêu cầu CHÍNH (việc khách đang trả lời thư này) CHỈ chọn trong nhóm: {', '.join(rule['labels'])} – "
                 "dựa vào NỘI DUNG để chọn đúng sản phẩm, và đặt yêu cầu chính ĐẦU TIÊN trong requests. Nội dung có thêm "
                 "yêu cầu ĐỘC LẬP khác (vd mua mới, gia hạn, thanh toán) thì VẪN liệt kê thêm với nhãn đúng, kể cả ngoài nhóm.")
    return text


def outside(rule: dict | None, requests: list) -> list:
    """YÊU CẦU CHÍNH (đầu tiên) nằm ngoài nhóm của mẫu -> [nhãn]; yêu cầu phụ ngoài nhóm được phép (ICD phụ).
    Mẫu chưa xác định nhãn -> không giới hạn."""
    if not rule or not rule["labels"] or not requests:
        return []
    return [requests[0]["category"]] if requests[0].get("category") not in rule["labels"] else []
