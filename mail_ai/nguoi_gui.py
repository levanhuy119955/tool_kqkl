"""
ICD liên kết theo NGƯỜI GỬI thư (19/11/2026): khách trả lời thư Bkav -> phần trích thư cũ có chữ ký NV
("Nguyễn Thị Khánh Linh / Staff ID: 10393") -> tìm ICD đang mở của chính NV đó trước các NV khác.

Tên -> tài khoản: tên chính + chữ đầu họ, đệm (Lê Văn Huy -> HuyLV), người trùng thêm 1 chữ thường (HuyLVa, LinhNTKe).
Có họ tên đầy đủ trên CCS (ô "Chuyển NV khác": "HuyLV [Lê Văn Huy] - Ca 1") thì đối chiếu thêm để khỏi nhầm người
trùng chữ viết tắt (Lê Văn Huy / Lê Viết Huy). Thuần Python, không playwright -> test được.
"""
import re
import unicodedata

# Staff ID dạng số (= User_Id CCS) hoặc mã phòng HTKD kiểu '#HT80', '#AC5063' (log 02–19/11) – mã này không tra được
# trên CCS nên chỉ khớp theo tên
_STAFF_RE = re.compile(r"staff\s*id\s*:\s*#?\s*([A-Za-z]{0,4}\d+)\b", re.IGNORECASE)
_OPTION_RE = re.compile(r"^\s*([\w.]+)\s*\[([^\]]+)\]")


def fold(text) -> str:
    s = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return re.sub(r"\s+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip()


def find_sender(body: str) -> dict | None:
    """Chữ ký NV Bkav ĐẦU TIÊN trong thư (= thư Bkav gần nhất khách trả lời) -> {"name", "staff_id"} hoặc None"""
    lines = str(body or "").splitlines()
    for i, line in enumerate(lines):
        m = _STAFF_RE.search(line)
        if not m:
            continue
        above = [x.strip() for x in lines[max(0, i - 4):i] if x.strip() and not re.fullmatch(r"[_\-=\s]+", x)]
        name = above[-1] if above else ""
        words = name.split()
        if 2 <= len(words) <= 6 and all(w.isalpha() for w in words):
            return {"name": " ".join(words), "staff_id": m.group(1)}
    return None


def account_prefix(name: str) -> str:
    """'Nguyễn Thị Khánh Linh' -> 'LinhNTK'"""
    w = fold(name).split()
    return w[-1].capitalize() + "".join(x[0].upper() for x in w[:-1]) if w else ""


def parse_full_names(option_texts) -> dict:
    """['HuyLV [Lê Văn Huy] - Ca 1', 'AnhLVb [AnhLVb] - Ca 19'] -> {'huylv': 'Lê Văn Huy'} (bỏ dòng không ghi họ tên)"""
    out = {}
    for t in option_texts or []:
        m = _OPTION_RE.match(str(t))
        if m and fold(m.group(1)) != fold(m.group(2)) and len(m.group(2).split()) >= 2:
            out[m.group(1).lower()] = m.group(2).strip()
    return out


def parse_ids(options) -> dict:
    """[(value, text)] các ô chọn NV trên CCS -> {Staff ID: tài khoản viết thường}. value của option = Staff ID
    (anh xác nhận 19/11: 'HuyLV - 8523' = Staff ID 8523). Bỏ option không phải số / 0 / tài khoản Kho_."""
    out = {}
    for value, text in options or []:
        acc = re.split(r"\s*\[|\s+-\s+", str(text).strip(), maxsplit=1)[0].strip().lower()
        if str(value).isdigit() and str(value) != "0" and re.fullmatch(r"[\w.]+", acc) and not acc.startswith("kho"):
            out[str(value)] = acc
    return out


def is_sender_account(account: str, sender: dict, full_names: dict | None = None, ids: dict | None = None) -> bool:
    """Tài khoản có phải của người gửi. Đã biết Staff ID -> tài khoản (ids) thì khớp CHÍNH XÁC theo ID; chưa biết thì
    theo tên: đúng tiền tố (+ tối đa 1 chữ thường) và, nếu CCS có họ tên, họ tên phải trùng"""
    known_acc = (ids or {}).get(str((sender or {}).get("staff_id") or ""))
    if known_acc:
        return str(account or "").strip().lower() == known_acc
    prefix = account_prefix(sender["name"]) if sender else ""
    acc = str(account or "").strip()
    if not prefix or not re.fullmatch(re.escape(prefix) + r"[a-z]?", acc, flags=re.IGNORECASE):
        return False
    known = (full_names or {}).get(acc.lower())
    return known is None or fold(known) == fold(sender["name"])
