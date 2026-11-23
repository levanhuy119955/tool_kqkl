"""Task "Gán thư chưa xác định" (PPC Web) – thiết kế: THIET_KE_GAN_THU_CHUA_XAC_DINH.md

CCS -> Quản lý thư -> Thư Chưa xác định (Work 126, Thư thường): thư hệ thống không tự gán được vào hồ sơ KH (không ra / ra
nhiều hồ sơ). Tool bóc MST / SĐT / email / tên trong thư -> tra hồ sơ ở trang Tìm kiếm HSKH (MST theo sản phẩm thư nhắc tới
trước rồi các sản phẩm khác; SĐT / email theo thông tin KH; kết quả có sẵn mã hồ sơ) -> 1 hồ sơ: chọn luôn · nhiều: mở từng
hồ sơ chấm điểm (ICD đang mở, sản phẩm, tên / địa chỉ, ICD gần nhất) · không ra: tạo hồ sơ mới bằng email KH -> cửa sổ 'Hỗ
trợ' của thư: tra SĐT / email của hồ sơ, chọn dòng đúng tên + địa chỉ -> 'Gán thư & Chuyển' (thư sang W126 cho tool Mail AI).
Thư rác (không có tiếng Việt có dấu ở tiêu đề / nội dung, tiêu đề không có tên sản phẩm Bkav) -> bỏ qua, NV tự xóa.
Phần lô-gíc (bóc thông tin, lọc rác, chấm điểm, chọn tên) không đụng trình duyệt -> test được riêng.
"""

import datetime
import json
import os
import re
import time
import unicodedata

from task_vala_relay import (ICD_ROWS_JS, PHONE_RE, LONGNUM_RE, _icd_status, _problem_tokens, _read_nkxl_rows,
                             _unaccent)

WORK_ID = "126"
MAX_PROFILES = 8                # ra quá nhiều hồ sơ -> chỉ mở 8 hồ sơ đầu để chấm điểm
STATE_FILE = "gan_thu_state.json"
JOURNAL_FILE = "gan_thu_log.jsonl"          # mỗi dòng 1 thư đã xử lý -> tab 📊 Tổng kết (ghi ngay sau từng thư)
LOCK_FILE = "gan_thu.lock"
LOCK_STALE_MIN = 40

# Tên sản phẩm (đúng chữ trên tab 'Danh sách sản phẩm' của hồ sơ) -> từ khóa nhận ra trong thư (đã bỏ dấu, chữ thường)
PRODUCTS = {
    "CA": ("bkav ca", "chu ky so", "cks", "token", "chung thu so", "usb token", "gia han ca", "bkavca"),
    "eHoaDon": ("ehoadon", "hoa don dien tu", "hoa don"),
    "Tvan": ("tvan", "bhxh", "bao hiem xa hoi"),
    "IVAN": ("ivan", "hai quan"),
    "eChungTu": ("echungtu", "chung tu dien tu", "chung tu khau tru"),
    "AIBooks": ("aibooks", "ai books"),
    "RMS": ("rms",),
    "eQLHĐ": ("eqlhd", "quan ly hop dong"),
    "eContract": ("econtract", "hop dong dien tu"),
    "Pro": ("bkav pro", "diet virus", "antivirus"),
}
# Trang Tìm kiếm CCS (SearchNew3) – tab 'Tìm HSKH theo thông tin SP': sản phẩm -> (radio sản phẩm, tiêu chí tra MST, tên
# hiện trên CCS). Chỉ Bkav CA / IVAN có ô 'MST/MNS/CMT'; sản phẩm khác chỉ tra theo 'Tài khoản' (tài khoản thường là MST).
# Thứ tự = thứ tự thử khi thư không nhắc tới sản phẩm nào
SEARCH_URL = "Managements/SearchCCS/SearchNew3.aspx?F=722"
SP_SEARCH = {"CA": ("rdCa", "MST", "Bkav CA"), "eHoaDon": ("rdEHoaDon", "ACCOUNT", "eHoaDon"),
             "IVAN": ("rdIvan", "MST", "Bkav IVAN"), "Tvan": ("rdTvan", "ACCOUNT", "Bkav TVAN"),
             "eContract": ("rdEContract", "ACCOUNT", "eContract"), "AIBooks": ("rdAIBooks", "ACCOUNT", "AIBooks"),
             "eChungTu": ("rdECT", "ACCOUNT", "eChungTu"), "eQLHĐ": ("rdEQLHD", "ACCOUNT", "eQLHĐ"),
             "RMS": ("rdSmartRMS", "ACCOUNT", "RMS")}
SP_TAB, KH_TAB = "Tìm HSKH theo thông tin SP", "Tìm HSKH theo thông tin KH"
# Mã đơn vị BHXH (Bkav IVAN): mã cũ 7 ký tự 'TB0164B' / 'TK10758'; mã mới = MST (10 / 13 số) + 3 chữ + 2 số
# '4001271352DNG47', '3703146449001DNG46'. Tra ở Bkav IVAN, ô 'Mã đơn vị'
UNIT_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2}\d{4}[A-Z\d]|\d{10}(?:\d{3})?[A-Z]{3}\d{2})(?![A-Za-z0-9])")
KH_OPTION = {"phone": ("PHONE", "SĐT"), "email": ("EMAIL", "Email"), "name": ("NAME", "Họ tên")}
BKAV_PRODUCT_HINT = re.compile(r"\bbkav\b|ehoadon|echungtu|tvan|ivan|aibooks|econtract|eqlh", re.IGNORECASE)
VN_CHARS = re.compile(r"[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]", re.IGNORECASE)
# tiếng Việt KHÔNG dấu hay gặp ở thư KH ('Cong Ty Hong Chau') – thư rác tiếng nước ngoài gần như không có các cụm này
VN_PLAIN_HINT = re.compile(r"\b(cong ty|cty|tnhh|hoa don|xin chao|ho tro|gia han|chu ky so|ma so thue|mst|"
                           r"cam on|bao gia|thanh toan|hop dong|chung tu|khach hang)\b", re.IGNORECASE)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MST_HINT_RE = re.compile(r"(mst|m[ãa] s[ốo] thu[ếe]|tax ?code|ma so thue)\W{0,8}$", re.IGNORECASE)
# Phần trích dẫn thư cũ (trả lời / chuyển tiếp) -> thông tin trong đó thường là của Bkav (chữ ký TT CSKH), ưu tiên phần trên
QUOTE_RE = re.compile(r"^\s*(-{2,}\s*original message|-{2,}\s*forwarded|from:|t[ừu]:\s|v[àa]o .{5,80} đ[ãa] vi[ếe]t|on .{5,80} wrote:|"
                      r"sent:|g[ửu]i:\s|>{1,})", re.IGNORECASE | re.MULTILINE)
SIGN_RE = re.compile(r"^\s*(tr[âa]n tr[ọo]ng|th[aâ]n [áa]i|best regards|regards|thanks?( you)?|c[ảa]m [ơo]n|many thanks)\b.*$",
                     re.IGNORECASE | re.MULTILINE)
GENERIC_NAMES = {"admin", "info", "support", "ketoan", "ke toan", "kế toán", "contact", "noreply", "no-reply", "mail", "office",
                 "sales", "hr", "accounting", "account receivables", "billing"}


# ==================== LÔ-GÍC (không đụng trình duyệt) ====================
def norm_text(s) -> str:
    return re.sub(r"[ \t\u00a0]+", " ", unicodedata.normalize("NFC", s or "")).strip()


def plain(s) -> str:
    """bỏ dấu, chữ thường, gộp khoảng trắng"""
    return re.sub(r"\s+", " ", _unaccent(s or "").lower()).strip()


def split_quote(body) -> tuple:
    """(phần thư mới, phần trích dẫn thư cũ)"""
    m = QUOTE_RE.search(body or "")
    if not m or m.start() < 15:
        return body or "", ""
    return body[:m.start()], body[m.start():]


def spam_check(subject, body, sender_name="", mailbox="") -> tuple:
    """(là thư rác?, lý do). Xử lý nếu có 1 trong: chữ Việt có dấu (tiêu đề / nội dung) / tên sản phẩm Bkav ở tiêu đề"""
    if VN_CHARS.search(subject or ""):
        return False, "tiêu đề tiếng Việt"
    # tên sản phẩm nằm trong địa chỉ email ('Password Alert for ehoadon@bkav.com') không tính
    if BKAV_PRODUCT_HINT.search(EMAIL_RE.sub(" ", subject or "")):
        return False, "tiêu đề có tên sản phẩm Bkav"
    if VN_CHARS.search(body or ""):
        return False, "nội dung có tiếng Việt"
    # giả danh Bkav: tên người gửi có 'bkav' (vd 'E-mail Helpdesk bkav.com') mà hòm thư không phải của Bkav. Chỉ ghi lý do
    # cho thư tiếng nước ngoài – thư tiếng Việt vẫn xử lý (đại lý hay đặt tên 'Đại lý Bkav ...' gửi từ gmail)
    box = (mailbox or "").lower()
    if "bkav" in (sender_name or "").lower() and box and not re.search(r"@([\w-]+\.)*bkav\.com(\.vn)?$", box):
        return True, f"giả danh Bkav: tên người gửi '{sender_name}' nhưng hòm thư {mailbox} không phải của Bkav"
    if VN_PLAIN_HINT.search(f"{subject or ''} {body or ''}"):
        return False, "có cụm tiếng Việt không dấu (Cong ty / Hoa don / MST...)"
    # không có tên người gửi -> không đủ căn cứ coi là rác: cứ xử lý, không tìm được hồ sơ thì nhắn NV xử lý tay
    if not (sender_name or "").strip():
        return False, "không có tên người gửi – không đủ căn cứ coi là rác"
    # thư tiếng nước ngoài có số giống MST / SĐT (mã đơn hàng, số chứng từ...) vẫn là thư rác
    return True, "không có tiếng Việt ở tiêu đề / nội dung, tiêu đề không có tên sản phẩm Bkav"


def extract_numbers(text, ignore) -> dict:
    """MST + SĐT trong text. ignore: các số của Bkav (bỏ qua). Số 10 chữ số bắt đầu bằng 0 có thể là MST hoặc SĐT:
    có chữ 'MST' đứng trước -> MST; còn lại coi là SĐT (tra cả 2 kiểu nếu là số di động / cố định hợp lệ)"""
    t = norm_text(re.sub(r"\b\d{1,2}:\d{2}\b", " ", text or ""))
    ign = {re.sub(r"\D", "", x) for x in ignore if x}
    msts, phones = [], []
    for m in LONGNUM_RE.finditer(t):
        raw = m.group(1)
        d = re.sub(r"[ ]", "", raw)
        digits = re.sub(r"\D", "", d)
        if digits in ign or digits[:10] in ign:
            continue
        hinted = bool(MST_HINT_RE.search(t[max(0, m.start() - 20):m.start()]))
        if "-" in d or len(digits) == 13:
            val = f"{digits[:10]}-{digits[10:]}" if len(digits) == 13 else d
            if val not in msts:
                msts.append(val)
        elif hinted or not digits.startswith("0"):
            if digits not in msts:
                msts.append(digits)
    for m in PHONE_RE.finditer(t):
        digits = re.sub(r"\D", "", m.group(1))
        if digits in ign or not (10 <= len(digits) <= 11):
            continue
        if MST_HINT_RE.search(t[max(0, m.start() - 20):m.start()]):
            continue
        if re.match(r"\s*-\s*\d{3}(?!\d)", t[m.end():m.end() + 6]):       # '0110740430-001': phần đầu MST chi nhánh, không phải SĐT
            continue
        if len(digits) == 10 and not re.match(r"0[35789]", digits):
            # SĐT 10 số chỉ có đầu 03/05/07/08/09 (cố định là 11 số 02x) -> '0101318977' là MST
            if digits not in msts and not any(x.startswith(digits + "-") for x in msts):
                msts.append(digits)
            continue
        if digits not in phones and digits not in msts and not any(x.startswith(digits + "-") for x in msts):
            phones.append(digits)
    for m in re.finditer(r"(?<![\d])\+?84[ .]?(\d{2,3}[ .]?\d{3}[ .]?\d{3,4})(?!\d)", t):
        digits = "0" + re.sub(r"\D", "", m.group(1))
        if digits not in ign and 10 <= len(digits) <= 11 and digits not in phones:
            phones.append(digits)
    return {"msts": msts, "phones": phones}


def extract_emails(text, mailbox, ignore_domains) -> list:
    out = []
    for e in [mailbox or ""] + EMAIL_RE.findall(text or ""):
        e = e.strip().strip(".").lower()
        if not e or "@" not in e:
            continue
        dom = e.split("@", 1)[1]
        if any(dom == d or dom.endswith("." + d) for d in ignore_domains) or e.startswith(("noreply", "no-reply")):
            continue
        if e not in out:
            out.append(e)
    return out


def signature_name(body) -> str:
    """Tên KH ở chữ ký: dòng ngắn (2-6 từ, chỉ chữ) ngay sau 'Trân trọng / Regards / Cảm ơn...'"""
    new, _ = split_quote(body)
    for m in SIGN_RE.finditer(new):
        lines = [x.strip(" ,.-_*") for x in new[m.end():].splitlines()]
        for ln in [x for x in lines if x][:3]:
            words = ln.split()
            # họ tên: mỗi chữ viết hoa chữ đầu ('Cty a đã thay đổi xong' là câu, không phải tên)
            if 2 <= len(words) <= 6 and all(re.fullmatch(r"[^\W\d_]+\.?", w) and w[0].isupper() for w in words) \
                    and plain(ln) not in GENERIC_NAMES and not SIGN_RE.match(ln):     # bỏ dòng 'Trân trọng' lặp lại
                return ln
    return ""


def ccs_safe_name(name, email="") -> str:
    """họ tên CCS nhận được khi tạo hồ sơ: chỉ chữ + khoảng trắng. CCS từ chối ký tự đặc biệt và không tạo hồ sơ
    (log 201: 'EPRO-QUAN LY MUA SAM' -> "Bạn không được phép nhập ký tự đặc biệt…"). Không còn chữ nào -> lấy phần trước @"""
    s = " ".join(re.sub(r"[^\w\s]|[\d_]", " ", name or "").split())
    if not s:
        s = " ".join(re.sub(r"[^A-Za-z]", " ", (email or "").split("@")[0]).split())
    return s[:100]


def pick_customer_name(body, sender_name, email) -> tuple:
    """(tên, nguồn) để tạo hồ sơ mới: chữ ký -> tên hiển thị 'Gửi từ' -> phần trước @"""
    sig = signature_name(body)
    if sig:
        return sig, "chữ ký thư"
    sn = norm_text(sender_name)
    if sn and "@" not in sn and plain(sn) not in GENERIC_NAMES and re.search(r"[^\W\d_]", sn):
        if "," in sn and len(sn.split(",")) == 2:          # 'Pham, Luyen' -> 'Pham Luyen'
            sn = " ".join(x.strip() for x in sn.split(","))
        return sn, "tên hiển thị ở 'Gửi từ'"
    return (email or "").split("@")[0], "phần trước @ của email"


def mail_products(subject, body) -> list:
    t = plain(f"{subject}\n{split_quote(body)[0]}\n{subject}")
    out = []
    for prod, keys in PRODUCTS.items():
        if any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![a-z0-9])", t) for k in keys):
            out.append(prod)
    return out


def extract_units(text, ignore=()) -> list:
    """mã đơn vị BHXH trong text (chữ in hoa đúng định dạng, xem UNIT_RE)"""
    out = []
    for m in UNIT_RE.finditer(text or ""):
        u = m.group(1)
        if u not in out and u not in ignore:
            out.append(u)
    return out


def sp_order(products) -> list:
    """sản phẩm thư nhắc tới tra trước, rồi tới các sản phẩm còn lại"""
    first = [p for p in products if p in SP_SEARCH]
    return first + [p for p in SP_SEARCH if p not in first]


def mst_variants(mst) -> list:
    """'0110740430-001' -> tra cả MST chi nhánh lẫn MST công ty mẹ"""
    return [mst] + ([mst.split("-")[0]] if "-" in mst else [])


def digits(s) -> str:
    return re.sub(r"\D", "", s or "")


def _cell(r, names, idx) -> str:
    hdr, cells = r.get("hdr") or [], r.get("cells") or []
    for n in names:
        if n in hdr and hdr.index(n) < len(cells):
            return cells[hdr.index(n)]
    return cells[idx] if idx < len(cells) else ""


def same_address(a, b) -> bool:
    x, y = re.sub(r"[^a-z0-9 ]", " ", plain(a)).split(), re.sub(r"[^a-z0-9 ]", " ", plain(b)).split()
    x, y = " ".join(x), " ".join(y)
    return bool(x) and bool(y) and (x == y or (min(len(x), len(y)) >= 10 and (x in y or y in x)))


def name_like(a, b) -> bool:
    """2 họ tên giống nhau: trùng hẳn, chứa nhau, hoặc chung >= 2 chữ ('Khánh Nguyễn Xuân' ~ 'Nguyễn Xuân Khánh')"""
    x, y = plain(a).split(), plain(b).split()
    if not x or not y:
        return False
    if " ".join(x) in " ".join(y) or " ".join(y) in " ".join(x):
        return True
    return len(set(x) & set(y)) >= 2


def same_name(a, b) -> bool:
    """trùng họ tên (bỏ dấu, không kể thứ tự chữ): 'Nguyễn Mai' khác 'Nguyễn Mai Khanh'"""
    x, y = plain(a).split(), plain(b).split()
    return bool(x) and sorted(x) == sorted(y)


def usable_name(name) -> bool:
    """tên người gửi đủ rõ để tra hồ sơ theo Họ tên: >= 2 chữ, không phải email / tên chung chung (Kế toán, Admin...)"""
    n = plain(name)
    return len(n.split()) >= 2 and "@" not in n and n not in GENERIC_NAMES and not any(
        n.startswith(g + " ") for g in GENERIC_NAMES)


def temp_like(row, info) -> bool:
    """hồ sơ 'tạm' (vd 'Kh Nháy Máy', 'Công Vụ Hs' – tạo nhanh khi KH gọi): tên không giống người gửi và hồ sơ không có
    email nào của thư -> chỉ trùng SĐT / MST thì chưa chắc đúng KH"""
    return bool(info.get("name")) and not name_like(row.get("name", ""), info["name"]) and not (
        set(row.get("emails") or []) & set(info.get("emails") or []))


def popup_match(rows, name, field, value) -> list:
    """dòng trong lưới cửa sổ 'Hỗ trợ' trùng họ tên + có đúng SĐT / email vừa tra (lưới không có mã hồ sơ)"""
    out = []
    for r in rows:
        # hồ sơ KHÔNG có họ tên (vd hồ sơ mới tạo chỉ bằng email) -> chỉ khớp theo SĐT / email
        if name and plain(_cell(r, ("Họ tên",), 0)) != plain(name):
            continue
        if field == "phone" and digits(value) in digits(_cell(r, ("Điện thoại", "SĐT"), 2)):
            out.append(r)
        elif field == "email" and value.lower() in _cell(r, ("email", "Email"), 1).lower():
            out.append(r)
    return out


# họ / chữ đệm quá phổ biến: chung các chữ này không nói lên là cùng 1 người ('Nguyễn Thị Hoa' khác 'Nguyễn Thị Mai')
COMMON_NAME_WORDS = {"nguyen", "tran", "le", "pham", "hoang", "huynh", "phan", "vu", "vo", "dang", "bui", "do", "ho", "ngo",
                     "duong", "ly", "thi", "van", "duc", "dinh", "trinh", "doan", "mai", "cao", "lam", "luong", "ha"}


def _close_name(a, b) -> bool:
    """2 họ tên gần giống, so THEO CHỮ (không kể thứ tự: 'thúy mai' ~ 'Mai Thị Thúy'): trùng hẳn, hoặc chung >= 2 chữ trong
    đó có >= 1 chữ KHÔNG phải họ / chữ đệm phổ biến. Không so chuỗi con (tên 'A' / 'Hà' không giống 'Phạm Lê Ngọc Hà')"""
    x, y = set(plain(a).split()), set(plain(b).split())
    if not x or not y:
        return False
    common = x & y
    return x == y or (len(common) >= 2 and bool(common - COMMON_NAME_WORDS))


def _row_brief(r) -> str:
    """1 dòng cửa sổ 'Hỗ trợ' tóm tắt cho log: tên / email / SĐT"""
    return "/".join(x for x in (_cell(r, ("Họ tên",), 0) or "(trống tên)", _cell(r, ("email", "Email"), 1),
                                _cell(r, ("Điện thoại", "SĐT"), 2)) if x)[:90]


def popup_pick(rows, name, field, value, address="", cid="") -> tuple:
    """chọn 1 dòng của hồ sơ đã xác định: trùng tên + SĐT / email; còn nhiều dòng -> lọc thêm theo Địa chỉ của hồ sơ;
    vẫn nhiều mà các dòng cùng tên + SĐT / email + địa chỉ (cùng 1 KH, nhiều thông tin đăng ký) -> lấy dòng đầu.
    -> (dòng hoặc None, giải thích)"""
    match = popup_match(rows, name, field, value)
    if not match and name:
        # tên trên dòng là tên ở THÔNG TIN ĐĂNG KÝ, có thể khác tên hồ sơ. CHỈ nhận khi chắc là cùng hồ sơ: dòng có đúng mã
        # hồ sơ, hoặc tên dòng để trống, hoặc tên gần giống. Dòng mang TÊN NGƯỜI KHÁC thì không gán – SĐT / email dùng chung
        # (kế toán, công ty) hay thuộc hồ sơ khác (log 190: hồ sơ Đàm Xuân Tùng nhưng dòng có email là 'Đào Huy Thường')
        by_value = popup_match(rows, "", field, value)
        sure = [r for r in by_value if (cid and r.get("cid") == str(cid)) or not _cell(r, ("Họ tên",), 0).strip()
                or _close_name(_cell(r, ("Họ tên",), 0), name)]
        if len(sure) == 1:
            row_name = _cell(sure[0], ("Họ tên",), 0)
            why = ("đúng mã hồ sơ" if cid and sure[0].get("cid") == str(cid) else
                   "tên trên dòng để trống" if not row_name.strip() else f"tên trên dòng '{row_name}' gần giống")
            return sure[0], f"không dòng nào đúng tên '{name}', nhưng chỉ 1 dòng có {value} ({why}) -> chọn dòng này"
        # 'Tìm HSKH' theo 1 SĐT / email của hồ sơ ra đúng hồ sơ đó, nhưng dòng chỉ hiện SĐT / email CHÍNH (log 201: tra
        # 02839307021 ra 1 dòng 'Cao Thúy/…/0938070615') -> đúng 1 dòng trùng hẳn tên (mã hồ sơ không lệch) là dòng của hồ sơ
        named = [r for r in rows if plain(_cell(r, ("Họ tên",), 0)) == plain(name)
                 and not (cid and r.get("cid") and r.get("cid") != str(cid))]
        if len(named) > 1 and address:
            named = [r for r in named if same_address(_cell(r, ("Địa chỉ",), 3), address)]
        if len(named) == 1:
            return named[0], (f"chỉ 1 dòng đúng tên '{name}' (Tìm HSKH theo {value} ra hồ sơ này; dòng chỉ hiện SĐT / "
                              "email chính) -> chọn dòng này")
        if by_value:
            others = "; ".join(sorted({_cell(r, ("Họ tên",), 0) or "–" for r in by_value}))[:120]
            return None, (f"không dòng nào đúng tên '{name}' ({len(by_value)} dòng có {value} nhưng tên khác: {others} – "
                          "không gán vào người khác)")
        return None, f"không dòng nào đúng tên '{name}' và có {value}" + (
            f" (các dòng: {'; '.join(_row_brief(r) for r in rows[:4])})" if rows else "")
    if not match:
        return None, f"không dòng nào có {value}"
    if len(match) == 1:
        return match[0], "1 dòng đúng tên" if name else f"1 dòng có {value} (hồ sơ không có họ tên)"
    if address:
        same = [m for m in match if same_address(_cell(m, ("Địa chỉ",), 3), address)]
        if len(same) == 1:
            return same[0], f"{len(match)} dòng đúng tên, 1 dòng đúng cả địa chỉ"
        if same:
            return same[0], f"{len(same)} dòng đúng tên + địa chỉ (cùng 1 KH) -> lấy dòng đầu"
    if all(m["cells"] == match[0]["cells"] for m in match):
        return match[0], f"{len(match)} dòng giống hệt nhau -> lấy dòng đầu"
    return None, f"{len(match)} dòng đúng tên nhưng khác nhau" + (" và không dòng nào đúng địa chỉ hồ sơ" if address else
                                                              " (hồ sơ không có địa chỉ để phân biệt)")


def extract_info(mail, ignore_numbers=(), ignore_domains=("bkav.com",)) -> dict:
    """mail: {subject, sender_name, mailbox, body, attachments} -> thông tin để tra hồ sơ. Ưu tiên phần thư mới (trên phần
    trích dẫn); phần thư mới không có gì thì mới lấy cả phần trích dẫn"""
    new, quoted = split_quote(mail.get("body", ""))
    head = f"{mail.get('subject', '')}\n{new}\n{mail.get('attachments', '')}"
    nums = extract_numbers(head, ignore_numbers)
    nums["units"] = extract_units(head, ignore_numbers)
    src = "phần thư mới"
    if not nums["msts"] and not nums["phones"] and not nums["units"] and quoted:
        q = extract_numbers(quoted, ignore_numbers)
        q["units"] = extract_units(quoted, ignore_numbers)
        if q["msts"] or q["phones"] or q["units"]:
            nums, src = q, "phần trích dẫn thư cũ"
    emails = extract_emails(f"{new}\n{quoted}", mail.get("mailbox", ""), ignore_domains)
    sig = signature_name(mail.get("body", ""))
    return {"msts": nums["msts"], "phones": nums["phones"], "units": nums["units"], "emails": emails, "num_source": src,
            "name": sig or norm_text(mail.get("sender_name", "")), "products": mail_products(mail.get("subject", ""),
                                                                                           mail.get("body", "")),
            "tokens": _problem_tokens(f"{mail.get('subject', '')} {new}")}


def parse_date(s):
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})(?:\s+(\d{1,2}):(\d{2}))?", s or "")
    if not m:
        return None
    try:
        return datetime.datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)), int(m.group(4) or 0), int(m.group(5) or 0))
    except ValueError:
        return None


# Điểm chấm hồ sơ (khi ra nhiều hồ sơ). Mặc định – chỉnh được ở tab Cấu hình -> Chấm điểm hồ sơ
SCORE_DEFAULTS = {"name_full": 40, "name_part": 15, "open_icd": 30, "product": 30, "product_icd": 10, "number": 20,
                  "email": 10, "content": 20}


def score_profile(info, prof, weights=None) -> tuple:
    """(điểm, [lý do]). prof: {name, text, address, products{tên: số}, icds[{desc, date, open, work}], nkxl[{time, content}]}.
    weights: điểm từng tiêu chí (thiếu -> SCORE_DEFAULTS)"""
    w = {**SCORE_DEFAULTS, **(weights or {})}
    pts, why = 0, []

    def add(n, text):
        nonlocal pts
        if n:
            pts += n
            why.append(f"+{n} {text}")
    icds = prof.get("icds") or []
    opened = [x for x in icds if x.get("open")]
    if opened:
        add(w["open_icd"], f"có {len(opened)} ICD đang mở")
    prods = [p for p in info.get("products", []) if (prof.get("products") or {}).get(p, 0) > 0]
    if prods:
        add(w["product"], f"có sản phẩm {', '.join(prods)} (thư nhắc tới)")
    elif info.get("products"):
        descs = plain(" ".join(x.get("desc", "") for x in icds[:5]))
        hit = [p for p in info["products"] if any(k in descs for k in PRODUCTS[p])]
        if hit:
            add(w["product_icd"], f"ICD gần đây nói về {', '.join(hit)}")
    ptext = re.sub(r"[\s.\-]", "", prof.get("text", "")).lower()
    ids = [x.replace("-", "") for x in info.get("msts", [])] + info.get("phones", [])
    hit = [x for x in ids if x and x in ptext]
    if hit:
        add(w["number"] * min(2, len(hit)), f"hồ sơ có số {', '.join(hit)}")
    em = [e for e in info.get("emails", []) if e in prof.get("text", "").lower()]
    if em:
        add(w["email"], f"hồ sơ có email {em[0]}")
    nm = plain(info.get("name", ""))
    pn = plain(prof.get("name", ""))
    if nm and pn and len(nm) > 3:
        if same_name(nm, pn):
            add(w["name_full"], "họ tên trùng người gửi")
        elif nm in pn or pn in nm or _close_name(nm, pn):
            add(w["name_part"], "tên gần giống người gửi")
    toks = info.get("tokens") or set()
    if len(toks) >= 3:
        recent = " ".join([x.get("desc", "") for x in icds[:5]] + [x.get("content", "") for x in (prof.get("nkxl") or [])[:10]])
        rt = _problem_tokens(recent)
        if rt:
            ratio = len(toks & rt) / len(toks)
            add(int(round(w["content"] * ratio)), f"nội dung giống ICD / NKXL gần đây {ratio * 100:.0f}%")
    return pts, why


def latest_icd(prof):
    dates = [d for d in (parse_date(x.get("date")) for x in prof.get("icds") or []) if d]
    return max(dates) if dates else None


def rank_profiles(info, profiles, weights=None) -> list:
    """Chấm điểm + xếp hạng; ngang điểm -> hồ sơ có ICD gần nhất. -> [(prof, điểm, lý do)] tốt nhất trước"""
    scored = []
    for p in profiles:
        pts, why = score_profile(info, p, weights)
        last = latest_icd(p)
        if last:
            why.append(f"ICD gần nhất {last:%d/%m/%Y}")
        scored.append((p, pts, why, last or datetime.datetime.min))
    scored.sort(key=lambda x: (x[1], x[3]), reverse=True)
    return [(p, pts, why) for p, pts, why, _ in scored]


# ==================== TRẠNG THÁI / KHÓA ====================
def _data_path(name):
    from app_config import get_persistent_data_dir
    return os.path.join(get_persistent_data_dir(), name)


def load_state() -> dict:
    try:
        with open(_data_path(STATE_FILE), encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    cut = (datetime.datetime.now() - datetime.timedelta(days=30)).isoformat()
    st["mails"] = {k: v for k, v in (st.get("mails") or {}).items() if v.get("at", "") >= cut}
    return st


def save_state(st):
    path = _data_path(STATE_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def append_journal(entry: dict):
    """ghi 1 dòng nhật ký NGAY sau mỗi thư -> server dừng giữa lượt thì tab Tổng kết vẫn có các thư đã làm tới lúc đó"""
    try:
        with open(_data_path(JOURNAL_FILE), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def read_journal(path) -> list:
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        continue
    except OSError:
        pass
    return out


def latest_per_day(entries, key="mail_id") -> list:
    """Mỗi thư (key: mail_id Gán thư / incident Mail AI) chỉ đếm 1 lần / ngày theo kết quả MỚI NHẤT trong ngày đó (lỗi rồi
    lượt sau xử lý được -> chỉ tính kết quả sau; lỗi hôm qua, hôm nay xong -> hôm qua Lỗi, hôm nay xong – anh HuyLV 18/11)"""
    last = {}
    for i, e in enumerate(entries):
        last[(str(e.get("at", ""))[:10], e.get(key) or f"#{i}")] = i
    keep = set(last.values())
    return [e for i, e in enumerate(entries) if i in keep]


def acquire_lock(run_id, is_alive=None) -> str:
    """'' = lấy được khóa; còn lại = lượt khác đang chạy (mô tả). is_alive(run_id) -> bool: lượt giữ khóa có thật còn chạy
    không (server khởi động lại / lượt bị xóa -> khóa bỏ quên, lấy luôn, không phải đợi LOCK_STALE_MIN phút)"""
    path = _data_path(LOCK_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            info = json.load(f)
        age = (time.time() - float(info.get("ts", 0))) / 60
        owner = info.get("run")
        if age < LOCK_STALE_MIN and str(owner) != str(run_id):
            alive = True
            if is_alive is not None:
                try:
                    alive = bool(is_alive(owner))
                except Exception:
                    alive = True
            if alive:
                return f"lượt #{owner} đang chạy (lần cuối còn hoạt động {age:.0f} phút trước)"
    except (OSError, ValueError):
        pass
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"run": run_id, "ts": time.time()}, f)
    return ""


def touch_lock(run_id):
    try:
        with open(_data_path(LOCK_FILE), "w", encoding="utf-8") as f:
            json.dump({"run": run_id, "ts": time.time()}, f)
    except OSError:
        pass


def release_lock(run_id):
    path = _data_path(LOCK_FILE)
    try:
        with open(path, encoding="utf-8") as f:
            if str(json.load(f).get("run")) != str(run_id):
                return
        os.remove(path)
    except (OSError, ValueError):
        pass


# ==================== THAO TÁC CCS ====================
DETAIL_JS = """
() => {
  const t = id => { const e = document.getElementById(id); return e ? (e.innerText || '').trim() : ''; };
  const body = (document.body.innerText || '');
  const k = body.indexOf('Danh sách file đính kèm');
  let rest = k >= 0 ? body.slice(k) : body;
  const nl = rest.indexOf('\\n');
  rest = nl >= 0 ? rest.slice(nl + 1) : rest;
  return {sender_name: t('lblFromFullName'), mailbox: t('lblMailTo'), subject: t('lblSubject'),
          attachments: t('lblAttackFile'), body: rest};
}
"""

ROWS_JS = """
() => Array.from(document.querySelectorAll('#grdMail_ctl00 > tbody > tr.rgRow, #grdMail_ctl00 > tbody > tr.rgAltRow')).map(r => ({
  id: r.id, cells: Array.from(r.cells).map(c => (c.innerText || '').replace(/\\s+/g, ' ').trim())}))
"""

POPUP_ROWS_JS = """
() => {
  const g = document.querySelector('#grdOrder_ctl00');
  if (!g) return [];
  const hdr = Array.from(g.querySelectorAll('thead th')).map(c => (c.innerText || '').replace(/\\s+/g, ' ').trim());
  return Array.from(g.querySelectorAll(':scope > tbody > tr')).filter(r => r.cells.length > 3).map((r, i) => {
    const html = r.outerHTML;
    const ids = [];
    for (const m of html.matchAll(/Customer_?Id=(\\d+)/gi)) ids.push(m[1]);
    for (const m of html.matchAll(/(?:DetailCustomer|OpenCustomer|ViewCustomer|openDetail)\\w*\\(\\s*'?(\\d{4,})/gi)) ids.push(m[1]);
    return {i: i, id: r.id, hdr: hdr, cells: Array.from(r.cells).map(c => (c.innerText || '').replace(/\\s+/g, ' ').trim()),
            cid: ids[0] || '', html: html.slice(0, 1500)};
  });
}
"""

PROFILE_JS = """
() => {
  const t = id => { const e = document.getElementById(id); return e ? (e.innerText || '').replace(/\\s+/g, ' ').trim() : ''; };
  const products = {};
  document.querySelectorAll('#divAllProduct li').forEach(li => {
    const m = (li.innerText || '').trim().match(/^(.+?)\\s*-\\s*(\\d+)$/);
    if (m) products[m[1].trim()] = parseInt(m[2]);
  });
  return {name: t('lblCustomerNameCustomerInfoView'), phone: t('divPhoneCustomerInfoView'),
          email: t('divEmailCustomerInfoView'), address: t('divAddressCustomerInfoView'), products: products,
          text: (document.body.innerText || '').slice(0, 300000)};
}
"""

# bảng kết quả đang hiện trên trang Tìm kiếm (SearchNew3). Mỗi dòng có OpenPopUpV3(<Customer_Id>, ...) -> mã hồ sơ.
# old = bảng cũ đã đánh dấu trước khi bấm Tìm kiếm (kết quả mới chưa về)
SEARCH_ROWS_JS = """
() => {
  const tbl = Array.from(document.querySelectorAll('table')).find(t => t.offsetParent && t.querySelector('th')
      && /Họ tên|Tên cá nhân|Email/.test((t.querySelector('tr') || t).innerText || ''));   // RMS: 'Tên cá nhân'
  if (!tbl) return {has: false, old: false, hdr: [], rows: []};
  const hdr = Array.from(tbl.querySelectorAll('th')).map(c => (c.innerText || '').replace(/\\s+/g, ' ').trim());
  const rows = [];
  tbl.querySelectorAll('tr').forEach(r => {
    const m = r.innerHTML.match(/OpenPopUpV3\\(\\s*(\\d+)/);
    if (m) rows.push({cid: m[1], cells: Array.from(r.cells).map(c => (c.innerText || '').replace(/\\s+/g, ' ').trim())});
  });
  return {has: true, old: tbl.dataset.gtxOld === '1', hdr: hdr, rows: rows};
}
"""
MARK_OLD_JS = "() => document.querySelectorAll('table').forEach(t => { t.dataset.gtxOld = '1'; })"


class Ccs:
    """Phiên CCS cho 1 lượt: trang danh sách 'Thư Chưa xác định' + mở cửa sổ gán / hồ sơ ở tab riêng"""

    def __init__(self, page, log, stop_event=None, pause_event=None, debug_dir=""):
        self.page, self.log, self.stop, self.pause = page, log, stop_event, pause_event
        self.ctx = page.context
        self.dialogs = []
        self.debug_dir = debug_dir
        self._dumped = set()
        self.sp, self.sp_tab = None, ""          # tab trang Tìm kiếm HSKH (mở 1 lần, dùng cho mọi thư)

    def check(self):
        from task_chuyen_viec_59 import check_pause_and_stop
        check_pause_and_stop(self.stop, self.pause)

    @property
    def frame(self):
        return self.page.frame_locator('iframe[name="pnlcontent"]')

    def _list_frame(self):
        for f in self.page.frames:
            if "MailListAD.aspx" in (f.url or ""):
                return f
        return None

    def _detail_frame(self):
        for f in self.page.frames:
            if "MailDetail.aspx" in (f.url or ""):
                return f
        return None

    def _wait_list_idle(self, timeout=30):
        """chờ frame danh sách tải xong sau postback. Danh sách TRỐNG (NV đã xử lý hết) CCS không vẽ lưới #grdMail mà hiện
        'Không tìm thấy mail nào' -> vẫn coi là tải xong (có ô Lọc thư #drdListWork)"""
        end = time.time() + timeout
        last = ""
        while time.time() < end:
            self.check()
            f = self._list_frame()
            try:
                if f and f.evaluate("() => document.readyState") == "complete" and f.query_selector("#drdListWork"):
                    return f
                if f:
                    last = (f.evaluate("() => (document.body && document.body.innerText) || ''") or "")[:150]
            except Exception:
                pass
            self.page.wait_for_timeout(400)
        raise RuntimeError("Trang 'Thư Chưa xác định' không tải xong sau 30 giây (CCS chậm?)"
                           + (f" – trang đang hiện: {' '.join(last.split())[:120]!r}" if last else ""))

    def _is_empty(self, f) -> bool:
        try:
            return not f.query_selector("#grdMail_ctl00 tr.rgRow, #grdMail_ctl00 tr.rgAltRow") and bool(
                re.search(r"Không tìm thấy (mail|thư)|No records", f.evaluate("() => document.body.innerText || ''"), re.I)
                or not f.query_selector("#grdMail"))
        except Exception:
            return False

    def open_list(self):
        """Menu 'Thư Chưa xác định' -> Lọc thư = Work 126 -> 'Thư thường' (mỗi lần đổi là 1 lần trang tải lại)"""
        self.page.get_by_role("link", name="Thư Chưa xác định").click(timeout=20000)
        self.page.wait_for_timeout(1500)
        f = self._wait_list_idle()
        if f.eval_on_selector("#drdListWork", "e => e.value") != WORK_ID:
            self.frame.locator("#drdListWork").select_option(WORK_ID)
            self.page.wait_for_timeout(1500)
            f = self._wait_list_idle()
        if not f.eval_on_selector("#rbtnOftenMail", "e => e.checked"):
            self.frame.locator("#rbtnOftenMail").check()
            self.page.wait_for_timeout(1500)
            f = self._wait_list_idle()
        if self._is_empty(f):
            self.log(f"   Lọc thư: Xử lý mail TTKH ({WORK_ID}) · Thư thường -> CCS báo 'Không tìm thấy mail nào' – mục Thư Chưa "
                     "xác định đang TRỐNG (NV đã xử lý hết), không có gì để làm.")
            return 0, 0
        total, pages = self.page_info(f)
        self.log(f"   Lọc thư: Xử lý mail TTKH ({WORK_ID}) · Thư thường -> {total} thư / {pages} trang.")
        return total, pages

    def page_info(self, f=None) -> tuple:
        """(số thư, số trang) theo thanh phân trang của lưới thư hiện tại; danh sách trống -> (0, 0)"""
        f = f or self._wait_list_idle()
        if self._is_empty(f):
            return 0, 0
        info = f.evaluate("() => (document.querySelector('.rgPager .rgInfoPart') || document.querySelector('.rgPager') || {}).innerText || ''")
        m = re.search(r"(\d+)\s*items?\s*in\s*(\d+)\s*pages?", info or "")
        return (int(m.group(1)), int(m.group(2))) if m else (len(f.evaluate(ROWS_JS)), 1)

    def goto_page(self, n) -> bool:
        """sang trang n (1, 2, ...) của lưới thư -> False nếu không còn trang n (thư gán xong rời mục, danh sách co lại)"""
        cur_js = "() => { const a = document.querySelector('.rgPager .rgCurrentPage'); return a ? a.innerText.trim() : '1'; }"
        f = self._list_frame()
        cur = f.evaluate(cur_js)
        if str(cur) == str(n):
            return True
        link = self.frame.locator(".rgPager .rgNumPart a").filter(has_text=re.compile(rf"^\s*{n}\s*$"))
        if link.count():
            link.first.click()
        else:
            # pager chỉ hiện 10 số trang -> trang ngay sau trang hiện tại thì bấm 'Trang sau'; còn lại = không có trang n
            nxt = self.frame.locator(".rgPager .rgPageNext")
            if not (str(cur).isdigit() and int(cur) + 1 == n and nxt.count()):
                return False
            nxt.first.click()
        self.page.wait_for_timeout(1500)
        f = self._wait_list_idle()
        return str(f.evaluate(cur_js)) == str(n)

    def page_rows(self):
        f = self._list_frame()
        return (f.evaluate(ROWS_JS) or []) if f else []

    def read_mail(self, row_id, title) -> dict:
        """bấm 1 dòng -> chờ khung nội dung hiện đúng thư -> {mail_id, mailbox_arg, subject, sender_name, mailbox, body, ...}"""
        lf0 = self._list_frame()
        try:
            old = lf0.eval_on_selector("#hplSupport", "e => e.getAttribute('href') || ''") if lf0 else ""
        except Exception:
            old = ""
        self.frame.locator(f"#{row_id} td").nth(1).click()
        start = time.time()
        end = start + 25
        last = {}
        while time.time() < end:
            self.check()
            self.page.wait_for_timeout(700)
            try:
                lf = self._list_frame()
                href = lf.eval_on_selector("#hplSupport", "e => e.getAttribute('href') || ''") if lf else ""
                df = self._detail_frame()
                d = df.evaluate(DETAIL_JS) if df else {}
            except Exception:
                continue
            last = d or {}
            # nhiều thư trùng tiêu đề -> phải chờ link 'Hỗ trợ' đổi sang mã thư mới (thư đang hiện sẵn đúng dòng này thì
            # link không đổi -> sau 6 giây chấp nhận)
            # thư KHÔNG có tiêu đề: không so được tiêu đề -> chỉ nhận khi link 'Hỗ trợ' đã đổi sang thư mới
            no_title = not (title or "").strip()
            if d and ((no_title and href != old) or (not no_title and _same_title(d.get("subject", ""), title)
                                                       and (href != old or time.time() - start > 6))):
                m = re.search(r"openPopupSupport\(\s*(\d+)\s*,\s*'([^']*)'\s*,\s*'([^']*)'\s*,\s*'([^']*)'", href or "")
                if not m:
                    continue
                pt = lf.eval_on_selector("#hdfProductTypeId", "e => e.value || ''") if lf else ""
                d.update({"mail_id": m.group(1), "mail_arg": m.group(2), "ma_dk": m.group(3), "phone_arg": m.group(4),
                          "product_type": pt})
                return d
        raise RuntimeError(f"bấm thư nhưng khung nội dung không hiện đúng thư (đang hiện: {last.get('subject', '')[:60]!r})")

    def popup_url(self, mail) -> str:
        from ccs_common import ccs_url
        from urllib.parse import quote
        return ccs_url(f"Managements/Customer/SearchAndMergeCustomerForA.aspx?Mail_Id={mail['mail_id']}"
                       f"&Mail={quote(mail.get('mail_arg', ''))}&MaDangKy={quote(mail.get('ma_dk', ''))}"
                       f"&ProductType_Id={mail.get('product_type', '')}&Phone={quote(mail.get('phone_arg', ''))}"
                       f"&Work_Id={WORK_ID}")

    def open_popup(self, mail):
        pp = self.ctx.new_page()
        pp.on("dialog", self._on_dialog)
        try:
            pp.goto(self.popup_url(mail), timeout=45000, wait_until="domcontentloaded")
            pp.locator("#btnSearch").wait_for(timeout=20000)
        except Exception as exc:
            pp.close()
            raise RuntimeError(friendly_error(exc, "mở cửa sổ 'Hỗ trợ' (tìm / gán hồ sơ) của thư")) from None
        return pp

    def _click_settle(self, pp, sel):
        """bấm radio; trang tải lại (postback) thì chờ tải xong"""
        pp.evaluate("() => { window.__gtx = 1; }")
        try:
            pp.locator(sel).click(timeout=10000)
        except Exception:
            pass
        pp.wait_for_timeout(500)
        try:
            if pp.evaluate("() => window.__gtx") != 1:
                pp.wait_for_load_state("domcontentloaded")
                pp.locator("#btnSearch").wait_for(timeout=20000)
        except Exception:
            pp.wait_for_load_state("domcontentloaded")
            pp.locator("#btnSearch").wait_for(timeout=20000)

    def _submit_wait(self, pp, sel, timeout=30):
        """bấm nút gửi form -> chờ trang tải lại hẳn (postback) hoặc bảng kết quả đổi (ajax)"""
        def grid_sig():
            try:
                return pp.evaluate("() => { window.__gtx = 1; const g = document.querySelector('#grdOrder'); "
                                   "return g ? g.innerHTML.length + ':' + g.innerText.slice(0, 200) : ''; }")
            except Exception:
                return None
        before = grid_sig()
        pp.locator(sel).click()
        end = time.time() + timeout
        while time.time() < end:
            self.check()
            pp.wait_for_timeout(500)
            try:
                if pp.evaluate("() => window.__gtx") != 1:          # đã tải trang mới
                    pp.wait_for_load_state("domcontentloaded")
                    pp.locator("#btnSearch").wait_for(timeout=20000)
                    pp.wait_for_timeout(400)
                    return
                g = pp.evaluate("() => { const g = document.querySelector('#grdOrder'); "
                                "return g ? g.innerHTML.length + ':' + g.innerText.slice(0, 200) : ''; }")
                if before is not None and g != before:
                    pp.wait_for_timeout(600)
                    return
            except Exception:
                continue                                                # đang chuyển trang
        self.log("      [!] Bấm Tìm kiếm nhưng 30 giây chưa thấy kết quả đổi – đọc bảng hiện tại")

    def _on_dialog(self, dlg):
        msg = (dlg.message or "").strip()
        self.dialogs.append(msg)
        self.log(f"      [hộp thoại CCS] \"{msg[:200]}\" -> bấm OK")
        try:
            dlg.accept()
        except Exception:
            pass

    # ---------- trang Tìm kiếm HSKH (SearchNew3): tra hồ sơ, có sẵn mã hồ sơ ----------
    SP_TIMEOUT = 30
    def _search_page(self):
        if self.sp is not None and not self.sp.is_closed():
            return self.sp
        from ccs_common import ccs_url
        sp = self.ctx.new_page()
        sp.on("dialog", self._on_dialog)
        try:
            sp.goto(ccs_url(SEARCH_URL), timeout=45000, wait_until="domcontentloaded")
            if "default.aspx" in (sp.url or "").lower():
                raise RuntimeError("CCS đưa về trang đăng nhập (phiên CCS hết hạn?)")
            sp.get_by_role("link", name=SP_TAB).first.wait_for(timeout=20000)
        except Exception as exc:
            sp.close()
            raise RuntimeError(friendly_error(exc, "mở trang Tìm kiếm HSKH của CCS")) from None
        self.sp, self.sp_tab = sp, ""
        return sp

    def _sp_open_tab(self, sp, name):
        if self.sp_tab != name:
            sp.get_by_role("link", name=name).first.click(timeout=15000)
            sp.wait_for_timeout(1200)
            self.sp_tab = name

    def _sp_run(self, sp, value, what) -> list:
        """điền ô 'Nhập thông tin cần tìm' -> Tìm kiếm -> chờ bảng kết quả mới -> [{cid, name, phones, emails}] (gộp theo mã
        hồ sơ: 1 KH nhiều chứng thư / tài khoản ra nhiều dòng)"""
        sp.locator("#txtSearch:visible").first.fill(value)
        sp.evaluate(MARK_OLD_JS)
        sp.locator("#btnSearch:visible").first.click(timeout=15000)
        end = time.time() + self.SP_TIMEOUT
        r = {}
        while time.time() < end:
            self.check()
            sp.wait_for_timeout(500)
            try:
                r = sp.evaluate(SEARCH_ROWS_JS) or {}
            except Exception:
                continue                                    # trang đang vẽ lại
            if r.get("has") and not r.get("old"):
                break
        else:
            # KHÔNG coi là 'không ra hồ sơ' (sẽ tạo hồ sơ mới sai) -> báo lỗi để thư được thử lại
            raise RuntimeError(f"trang Tìm kiếm HSKH không trả kết quả sau {self.SP_TIMEOUT} giây khi tra {what} (CCS chậm?)")
        hdr, out = r.get("hdr") or [], {}
        for row in r.get("rows") or []:
            cells = row["cells"]

            def col(n):
                return cells[hdr.index(n)] if n in hdr and hdr.index(n) < len(cells) else ""
            d = out.setdefault(row["cid"], {"cid": row["cid"], "name": col("Họ tên") or col("Tên cá nhân") or (cells[0] if cells else ""),
                                            "phones": [], "emails": [], "address": col("Địa chỉ")})
            for p in re.findall(r"\d{9,11}", col("SĐT")):
                if p not in d["phones"]:
                    d["phones"].append(p)
            for e in EMAIL_RE.findall(col("Email")):
                if e.lower() not in d["emails"]:
                    d["emails"].append(e.lower())
        return list(out.values())

    def search_product(self, prod, value, opt=None) -> list:
        """tab 'Tìm HSKH theo thông tin SP': chọn sản phẩm -> tiêu chí MST (CA / IVAN) hoặc Tài khoản (hoặc opt, vd
        'INDENTYCODE' = Mã đơn vị của IVAN) -> tra"""
        radio, default_opt, label = SP_SEARCH[prod]
        opt = opt or default_opt
        sp = self._search_page()
        self.check()
        self._sp_open_tab(sp, SP_TAB)
        sp.locator(f"#{radio}:visible").first.click(timeout=15000)
        sp.wait_for_timeout(600)
        sp.locator(f"input[name='rpOption'][value='{opt}']:visible").first.click(timeout=15000)
        return self._sp_run(sp, value, f"{'Mã đơn vị' if opt == 'INDENTYCODE' else 'MST'} {value} ({label})")

    def search_customer(self, field, value) -> list:
        """tab 'Tìm HSKH theo thông tin KH': SĐT / Email -> tra"""
        opt, label = KH_OPTION[field]
        sp = self._search_page()
        self.check()
        self._sp_open_tab(sp, KH_TAB)
        sp.locator(f"input[name='rpOption'][value='{opt}']:visible").first.click(timeout=15000)
        return self._sp_run(sp, value, f"{label} {value}")

    # ---------- cửa sổ 'Hỗ trợ' của thư: chỉ dùng để chọn dòng hồ sơ + Gán / Tạo HSKH ----------
    FIELDS = {"mst": ("#chkTaxcode", "#txtTaxCode", "MST"), "phone": ("#rdCustomerPhone", "#txtCustomerPhone", "SĐT"),
              "email": ("#chkEmail", "#txtEmail", "Email"), "name": ("#chkCustomerName", "#txtCustomerName", "Họ tên")}

    MODE_HSKH = "#rdCheckSeach_0"         # 'Tìm kiếm trên: Tìm HSKH'

    def popup_search(self, pp, field, value) -> list:
        """Tìm trong cửa sổ 'Hỗ trợ' ở chế độ 'Tìm HSKH' (giống trang Tìm kiếm bên ngoài -> ra đúng hồ sơ đã chốt; chế độ mặc
        định 'Tìm Thông tin đăng ký' ra dòng đăng ký sản phẩm: tên khác hồ sơ, hồ sơ mới tạo không có – anh HuyLV 28/10).
        Sau mỗi lần tìm CCS tự quay về 'Thông tin đăng ký' -> tick lại 'Tìm HSKH' trước MỖI lần bấm Tìm kiếm.
        -> các dòng kết quả"""
        radio, box, label = self.FIELDS[field]
        self.check()
        for _ in range(3):
            if not pp.locator(self.MODE_HSKH).is_checked():
                self._click_settle(pp, self.MODE_HSKH)
                pp.wait_for_timeout(600)
            # ô chọn ĐÃ được chọn sẵn (vd cửa sổ mở ra chọn sẵn Email + điền sẵn email người gửi) -> KHÔNG bấm lại: bấm làm
            # CCS xóa trắng ô nhập (có khi xóa trễ, sau khi tool đã điền) -> tìm với ô trống, ra 0 dòng
            if not pp.locator(radio).is_checked():
                self._click_settle(pp, radio)
                pp.wait_for_timeout(1200)                       # chờ CCS xóa ô (nếu có) rồi mới điền
            if pp.locator(box).input_value() != value:
                pp.locator(box).fill(value)
            pp.wait_for_timeout(500)
            if (pp.locator(radio).is_checked() and pp.locator(box).input_value() == value
                    and pp.locator(self.MODE_HSKH).is_checked()):
                break
        else:
            self.log(f"      [!] Không giữ được ô {label} = {value} + chế độ 'Tìm HSKH' – vẫn bấm Tìm kiếm")
        self._submit_wait(pp, "#btnSearch")
        try:
            after = pp.locator(box).input_value()
        except Exception:
            after = value
        if after != value:
            self.log(f"      [!] Sau khi bấm Tìm kiếm, ô {label} trên CCS là {after!r} (không phải {value!r}) – kết quả có "
                     "thể không đúng điều kiện")
        # KHÔNG loại dòng có chữ 'Chưa xác định': đó là hồ sơ thật chưa có địa chỉ (vd hồ sơ mới tạo chỉ có email) – vẫn
        # gán được. Dòng nào đúng hồ sơ do popup_pick quyết định (phải khớp SĐT / email + họ tên)
        return pp.evaluate(POPUP_ROWS_JS) or []

    def read_profile(self, cid) -> dict:
        from ccs_common import ccs_url
        pd = self.ctx.new_page()
        try:
            pd.goto(ccs_url(f"Managements/Customer/DetailCustomer.aspx?Customer_Id={cid}&Work_Id={WORK_ID}"),
                    timeout=45000, wait_until="domcontentloaded")
            pd.wait_for_timeout(1500)
            try:
                pd.get_by_text("Tất cả ICD").first.click(timeout=4000)
                pd.wait_for_timeout(2000)
            except Exception:
                pass
            info = pd.evaluate(PROFILE_JS) or {}
            rows = []
            for _ in range(8):
                try:
                    rows = pd.evaluate(ICD_ROWS_JS) or []
                except Exception:
                    rows = []
                if rows or "Danh sách trống" in (info.get("text") or ""):
                    break
                pd.wait_for_timeout(1000)
            icds = []
            for r in rows:
                hdr = r.get("hdr") or []
                cells = r.get("cells") or []

                def col(name):
                    return cells[hdr.index(name)] if name in hdr and hdr.index(name) < len(cells) else ""
                desc = col("Mô tả vấn đề") or (max(cells, key=len) if cells else "")
                if not desc and not any(cells):
                    continue
                icds.append({"desc": desc, "date": col("Ngày tạo"), "work": col("Work"), "owner": col("NV XLC"),
                             "open": _icd_status(r.get("imgs") or [], r.get("fin", "")) == "open"})
            icds.sort(key=lambda x: parse_date(x["date"]) or datetime.datetime.min, reverse=True)
            nk = _read_nkxl_rows(pd, wait_sec=3)
            info.update({"cid": cid, "icds": icds, "nkxl": nk})
            return info
        finally:
            try:
                pd.close()
            except Exception:
                pass

    def select_and_assign(self, pp, row, dry) -> tuple:
        """chọn dòng hồ sơ trong lưới cửa sổ 'Hỗ trợ' -> 'Gán thư & Chuyển'. -> (ok, ghi chú)"""
        loc = pp.locator(f"#{row['id']}") if row.get("id") else pp.locator("#grdOrder_ctl00 > tbody > tr").nth(row["i"])
        if dry:
            return True, "CHẠY THỬ – không bấm 'Gán thư & Chuyển'"
        # CCS đã tự quay về 'Thông tin đăng ký' sau lần tìm -> tick lại 'Tìm HSKH' để lúc gửi form lưới không bị dựng lại
        # theo chế độ khác (dòng đã chọn phải đúng là dòng vừa tìm)
        try:
            if not pp.locator(self.MODE_HSKH).is_checked():
                self._click_settle(pp, self.MODE_HSKH)
                pp.wait_for_timeout(400)
        except Exception:
            pass
        loc.locator("td").first.click()
        pp.wait_for_timeout(800)
        self.dialogs.clear()
        self._submit_wait(pp, "#btnAddAndMove")
        pp.wait_for_timeout(1500)
        try:
            txt = pp.inner_text("body", timeout=5000)
        except Exception:
            txt = ""
        said = " | ".join(self.dialogs)
        if "Đã gán thư" in txt or "Đã gán thư" in said:
            return True, "CCS báo 'Đã gán thư cho Khách hàng thành công'"
        return False, f"không thấy thông báo gán thành công (hộp thoại: {said[:200] or 'không có'})"

    def create_profile(self, email, name, dry) -> tuple:
        """'Tạo HSKH' ở trang Tìm kiếm -> tab 'Tìm HSKH theo thông tin KH' -> chọn Email -> bấm 'Tạo HSKH' -> cửa sổ mới: điền
        email + họ tên -> 'Tạo HSKH'; mọi cảnh báo bấm OK -> (ok, ghi chú).
        KHÔNG dùng nút 'Tạo HSKH' (#Button3) trong cửa sổ 'Hỗ trợ' của thư: nút đó tạo NGAY hồ sơ chỉ có email, không họ tên,
        không mở cửa sổ (log 180–187: 5 hồ sơ trống tên #8050692, #8050700, #8050701...)"""
        if dry:
            return True, "CHẠY THỬ – không tạo"
        sp = self._search_page()
        self.check()
        self._sp_open_tab(sp, KH_TAB)
        sp.locator("input[name='rpOption'][value='EMAIL']:visible").first.click(timeout=15000)
        sp.wait_for_timeout(500)
        btns = sp.get_by_role("button", name="Tạo HSKH")
        btn = next((btns.nth(i) for i in range(btns.count()) if btns.nth(i).is_visible()), None)
        if btn is None:
            return False, "không thấy nút 'Tạo HSKH' ở trang Tìm kiếm (tab Tìm HSKH theo thông tin KH) – không tạo"
        self.dialogs.clear()
        try:
            with sp.expect_popup(timeout=30000) as pi:
                btn.click(timeout=15000)
            np_ = pi.value
        except Exception as exc:
            return False, f"bấm 'Tạo HSKH' ở trang Tìm kiếm nhưng không mở cửa sổ tạo hồ sơ [{str(exc).splitlines()[0][:80]}]"
        clicking = False
        try:
            np_.on("dialog", self._on_dialog)
            np_.wait_for_load_state("domcontentloaded")
            np_.get_by_role("textbox", name=re.compile("Mỗi email phải cách nhau")).fill(email, timeout=20000)
            np_.locator("#ctl00_txtCustomerName").fill(name, timeout=20000)
            clicking = True
            np_.get_by_role("button", name="Tạo HSKH").first.click(timeout=15000)
        except Exception as exc:
            # đang bấm 'Tạo HSKH' mà cửa sổ tự đóng = CCS tạo xong; lỗi ở bước điền / chưa bấm được -> lỗi thật (không tạo)
            if not (clicking and np_.is_closed()):
                try:
                    np_.close()
                except Exception:
                    pass
                return False, f"cửa sổ tạo hồ sơ lỗi khi điền / bấm [{str(exc).splitlines()[0][:80]}]"
        # tạo xong CCS TỰ ĐÓNG cửa sổ (log 190: sau khi bấm OK cảnh báo tên) -> đó là xong, không phải lỗi; chưa đóng thì chờ thêm
        try:
            np_.wait_for_event("close", timeout=8000)
        except Exception:
            pass
        finally:
            try:
                np_.close()
            except Exception:
                pass
        refused = [d for d in self.dialogs if re.search(r"không được phép|ký tự đặc biệt|không hợp lệ|bắt buộc", d, re.I)]
        if refused:
            return False, f"CCS từ chối tạo hồ sơ: {refused[0][:200]}"
        return True, "đã bấm Tạo HSKH" + (f" (hộp thoại: {' | '.join(self.dialogs)[:300]})" if self.dialogs else "")


def friendly_error(exc, step="") -> str:
    """lỗi Playwright -> câu dễ hiểu cho NV / log (giữ chi tiết kỹ thuật ngắn ở cuối)"""
    raw = str(exc).splitlines()[0][:160] if str(exc) else type(exc).__name__
    if raw.startswith(("CCS không phản hồi", "trình duyệt / tab CCS", "mất kết nối tới CCS")):
        return raw                      # đã là câu dễ hiểu (bọc ở bước trong)
    low = raw.lower()
    if "timeout" in low:
        why = "CCS không phản hồi (quá thời gian chờ)"
    elif "target closed" in low or "has been closed" in low or "browser has been" in low:
        why = "trình duyệt / tab CCS bị đóng giữa chừng"
    elif "net::" in low or "connection" in low:
        why = "mất kết nối tới CCS"
    else:
        return f"{step}: {raw}" if step else raw
    return f"{why}{' khi ' + step if step else ''} [{raw[:80]}]"


def _same_title(a, b) -> bool:
    # bỏ ký tự ẩn (zero-width, BOM...) – thư rác hay chèn vào tiêu đề làm so tiêu đề danh sách với khung nội dung lệch
    clean = lambda t: "".join(ch for ch in (t or "") if unicodedata.category(ch) != "Cf")      # noqa: E731
    # + bỏ mọi khoảng trắng: danh sách hiện '還付 について', khung nội dung là '還付﻿について'
    x, y = re.sub(r"\s", "", plain(clean(a)))[:60], re.sub(r"\s", "", plain(clean(b)))[:60]
    return bool(x) and (x == y or x.startswith(y[:40]) or y.startswith(x[:40]))


# ==================== XỬ LÝ 1 THƯ ====================
def _fmt_rows(rows) -> str:
    return "; ".join(f"{r['name']} [#{r['cid']}]" for r in rows[:6]) + (" ..." if len(rows) > 6 else "")


def _find_stage(ccs, field, values, products, log) -> dict:
    """tra trên trang Tìm kiếm HSKH -> {mã hồ sơ: dòng}. MST: thử sản phẩm thư nhắc tới trước, rồi các sản phẩm khác, dừng ở
    sản phẩm đầu tiên ra hồ sơ"""
    found = {}
    for v in values:
        if field == "unit":
            rows = ccs.search_product("IVAN", v, "INDENTYCODE")
            log(f"      • Tra Mã đơn vị {v} (Bkav IVAN, ô Mã đơn vị): {len(rows)} hồ sơ" + (f": {_fmt_rows(rows)}" if rows else ""))
        elif field == "mst":
            rows = []
            for cand in mst_variants(v):
                missed = []
                for prod in sp_order(products):
                    rows = ccs.search_product(prod, cand)
                    if rows:
                        break
                    missed.append(SP_SEARCH[prod][2])
                if missed:
                    log(f"      • Tra MST {cand}: không ra hồ sơ ở {', '.join(missed)}")
                if rows:
                    _, opt, label = SP_SEARCH[prod]
                    log(f"      • Tra MST {cand} – sản phẩm {label} (ô {'MST/MNS/CMT' if opt == 'MST' else 'Tài khoản'}): "
                        f"{len(rows)} hồ sơ: {_fmt_rows(rows)}")
                    break
        else:
            rows = ccs.search_customer(field, v)
            log(f"      • Tra {KH_OPTION[field][1]} {v}: {len(rows)} hồ sơ" + (f": {_fmt_rows(rows)}" if rows else ""))
        for r in rows:
            if r["cid"] not in found:
                r.update({"by": field, "value": v})
                found[r["cid"]] = r
    return found


def _assign(ccs, mail, best, info, dry, why, log) -> dict:
    """mở cửa sổ 'Hỗ trợ' của thư -> tra SĐT (rồi email) của hồ sơ đã chọn -> chọn dòng đúng họ tên + SĐT / email ->
    'Gán thư & Chuyển'. Không chọn chắc được 1 dòng -> không gán, để NV gán tay (nhắn kèm mã hồ sơ)"""
    name, tgt = best["name"], f"{best['name']} [#{best['cid']}]"
    phones = [p for p in info["phones"] if p in best["phones"]] + [p for p in best["phones"] if p not in info["phones"]]
    emails = [e for e in info["emails"] if e in best["emails"]] + [e for e in best["emails"] if e not in info["emails"]]
    # tra LẦN LƯỢT MỌI SĐT của hồ sơ (chế độ 'Tìm HSKH' theo SĐT ra đúng hồ sơ đã chốt – anh HuyLV 28/10), thấy là dừng;
    # hết SĐT mới thử email. Giới hạn 10 SĐT để 1 hồ sơ quá nhiều số không làm treo lượt
    phones = list(dict.fromkeys(phones))
    tries = [("phone", p) for p in phones[:10]] + [("email", e) for e in emails[:2]]
    if not tries:
        return {"result": "ambiguous", "target": tgt,
                "note": f"đã xác định hồ sơ {tgt} ({why}) nhưng hồ sơ không có SĐT / email để chọn trong cửa sổ 'Hỗ trợ' – "
                        "NV gán tay"}
    log(f"   ④ Gán vào {tgt}: mở cửa sổ 'Hỗ trợ' của thư, tra SĐT / email của hồ sơ để chọn đúng dòng")
    pp = ccs.open_popup(mail)
    try:
        for field, v in tries:
            rows = ccs.popup_search(pp, field, v)
            row, how = popup_pick(rows, name, field, v, best.get("address", ""), best.get("cid", ""))
            log(f"      • Tra {ccs.FIELDS[field][2]} {v}: {len(rows)} dòng – {how}")
            if row is None:
                continue
            ok, note = ccs.select_and_assign(pp, row, dry)
            log(f"      -> Gán thư & Chuyển: {note}")
            if not ok:
                return {"result": "error", "note": note, "target": tgt}
            return {"result": "dry" if dry else "assigned", "note": why, "target": tgt}
        return {"result": "ambiguous", "target": tgt,
                "note": f"đã xác định hồ sơ {tgt} ({why}) nhưng trong cửa sổ 'Hỗ trợ' không chọn chắc được dòng của hồ sơ "
                        "này (tên + SĐT / email + địa chỉ) – NV gán tay"}
    finally:
        try:
            pp.close()
        except Exception:
            pass


def _create(ccs, mail, info, dry_create, dry_assign, log) -> dict:
    """không ra hồ sơ nào -> 'Tạo HSKH' bằng email KH -> tra lại email lấy mã hồ sơ mới -> gán"""
    email = info["emails"][0] if info["emails"] else ""
    if not email:
        return {"result": "no_info", "note": "không ra hồ sơ nào và thư không có email KH để tạo hồ sơ mới"}
    name, src = pick_customer_name(mail.get("body", ""), mail.get("sender_name", ""), email)
    name = ccs_safe_name(name, email)
    log(f"   ③ Không ra hồ sơ nào -> TẠO HỒ SƠ MỚI: email {email}, họ tên '{name}' (lấy từ {src})")
    if dry_create:
        log("      -> CHẠY THỬ – không tạo")
        return {"result": "dry", "note": f"sẽ tạo hồ sơ mới ({email}, '{name}') rồi gán", "target": f"HS mới {email}"}
    ok, note = ccs.create_profile(email, name, False)
    log(f"      -> {note}")
    if not ok:
        return {"result": "error", "note": f"tạo hồ sơ lỗi: {note}"}
    again = ccs.search_customer("email", email)
    log(f"      Kiểm tra: tra lại email {email} -> {len(again)} hồ sơ" + (f": {_fmt_rows(again)}" if again else ""))
    mine = [r for r in again if plain(r["name"]) == plain(name)] or again
    if not mine:
        return {"result": "error", "note": f"đã bấm Tạo HSKH nhưng tra lại email {email} không ra hồ sơ"}
    newest = max(mine, key=lambda r: int(r["cid"]))         # mã hồ sơ lớn nhất = hồ sơ vừa tạo
    res = _assign(ccs, mail, newest, info, dry_assign, "hồ sơ mới tạo", log)
    if res["result"] == "assigned":
        res["result"] = "created"
    res["target"] = f"HS mới {res.get('target', '')} ({email})"
    return res


def process_mail(ccs, mail, cfg, dry_assign, dry_create, log) -> dict:
    """-> {'result': assigned/created/dry/no_info/ambiguous/low_score/error, 'note', 'target'}"""
    info = extract_info(mail, cfg.get("ignore_numbers", ()), cfg.get("ignore_domains", ("bkav.com",)))
    log(f"   ① Bóc thông tin ({info['num_source']}): Mã ĐV {info['units'] or '–'} · MST {info['msts'] or '–'} · "
        f"SĐT {info['phones'] or '–'} · "
        f"email {info['emails'][:3] or '–'} · tên '{info['name'] or '–'}' · sản phẩm nhắc tới {info['products'] or '–'}")
    stages = [("unit", info.get("units") or []), ("mst", info["msts"]), ("phone", info["phones"])]
    if not info["msts"] and not info["phones"] and not info.get("units"):
        stages.append(("email", info["emails"]))
    else:
        log("      (có mã đơn vị / MST / SĐT -> chưa tra email; các số này chính xác hơn)")
    found, used = {}, ""
    log("   ② Tra hồ sơ ở trang Tìm kiếm HSKH (ưu tiên Mã đơn vị -> MST -> SĐT -> email):")
    for field, values in stages:
        if values:
            found = _find_stage(ccs, field, values, info["products"], log)
            if found:
                used = field
                break
    as_mst = [p for p in info["phones"] if len(p) == 10]
    if not found and as_mst:
        # số 10 chữ số đầu 03.. vừa có thể là SĐT di động vừa có thể là MST (TP.HCM) -> tra như MST trước khi tra email
        log(f"      SĐT không ra hồ sơ -> thử coi {', '.join(as_mst)} là MST (số 10 chữ số có thể là MST):")
        found = _find_stage(ccs, "mst", as_mst, info["products"], log)
        used = "mst" if found else ""
    if not found and (info["msts"] or info["phones"] or info.get("units")) and info["emails"]:
        log("      Mã đơn vị / MST / SĐT không ra hồ sơ nào -> tra thêm theo email:")
        found = _find_stage(ccs, "email", info["emails"], info["products"], log)
        used = "email" if found else ""
    # chỉ xét hồ sơ tạm với hồ sơ khớp SĐT (hồ sơ tạo nhanh khi KH gọi); khớp MST / mã đơn vị / email là hồ sơ của
    # công ty – người liên hệ khác tên người gửi là bình thường
    temp = [r for r in found.values() if r.get("by") == "phone" and temp_like(r, info)] \
        if usable_name(info["name"]) else []
    if 0 < len(temp) <= 3:
        # dòng kết quả chỉ hiện 1 SĐT / email chính -> mở hồ sơ kiểm lại: hồ sơ có email của thư thì không phải hồ sơ tạm
        sure = []
        for r in temp:
            ccs.check()
            r["_prof"] = ccs.read_profile(r["cid"])
            ptext = (r["_prof"].get("text") or "").lower()
            if not any(e in ptext for e in info["emails"]):
                sure.append(r)
        temp = sure
    if temp:
        # hồ sơ tìm được trông như hồ sơ tạm -> tra thêm theo tên người gửi, gộp lại để chấm điểm (điểm cao nhất thắng)
        log(f"      {_fmt_rows(temp)}: tên không giống người gửi '{info['name']}' và hồ sơ không có email của thư (có "
            "thể là hồ sơ tạm) -> tra thêm theo tên người gửi:")
        by_name = [r for r in ccs.search_customer("name", info["name"]) if same_name(r["name"], info["name"])]
        new = [r for r in by_name if r["cid"] not in found]
        if len(new) > MAX_PROFILES:
            log(f"      • Tra Họ tên '{info['name']}': {len(by_name)} hồ sơ trùng tên – tên quá phổ biến, không dùng được "
                "-> giữ hồ sơ đã tìm")
        else:
            log(f"      • Tra Họ tên '{info['name']}': {len(by_name)} hồ sơ trùng tên" +
                (f", thêm {len(new)} hồ sơ để chấm: {_fmt_rows(new)}" if new else " – không có hồ sơ nào khác -> giữ hồ sơ đã tìm"))
            for r in new:
                r.update({"by": "name", "value": info["name"]})
                found[r["cid"]] = r
    rows = list(found.values())
    if not rows:
        return _create(ccs, mail, info, dry_create, dry_assign, log)
    label = {"unit": "Mã đơn vị", "mst": "MST", "phone": "SĐT", "email": "Email", "name": "Họ tên"}[used]
    if len(rows) == 1:
        best, why = rows[0], f"chỉ 1 hồ sơ khớp {label}"
        log(f"   ③ Chọn hồ sơ: {best['name']} [#{best['cid']}] – {why}")
    else:
        log(f"   ③ Ra {len(rows)} hồ sơ -> mở từng hồ sơ để chấm điểm:" if len(rows) <= MAX_PROFILES else
            f"   ③ Ra {len(rows)} hồ sơ -> chỉ mở {MAX_PROFILES} hồ sơ đầu để chấm điểm (mở hết quá lâu), "
            f"{len(rows) - MAX_PROFILES} hồ sơ sau không xét:")
        profs = []
        for r in rows[:MAX_PROFILES]:
            ccs.check()
            p = r.pop("_prof", None) or ccs.read_profile(r["cid"])
            p["row"] = r
            profs.append(p)
        ranked = rank_profiles(info, profs, cfg.get("weights"))
        for p, pts, why in ranked:
            opened = sum(1 for x in p["icds"] if x["open"])
            log(f"      • {p.get('name') or p['row']['name']} [#{p['cid']}] = {pts} điểm "
                f"({len(p['icds'])} ICD, {opened} đang mở): {'; '.join(why) or 'không có dấu hiệu khớp'}")
        top = ranked[0]
        min_score = int(cfg.get("min_score") or 0)
        if top[1] < min_score:
            cand = "; ".join(f"{p.get('name') or p['row']['name']} [#{p['cid']}] {pts}đ" for p, pts, _ in ranked[:4])
            log(f"      => Điểm cao nhất {top[1]} < ngưỡng {min_score} -> KHÔNG gán, để NV xử lý tay")
            return {"result": "low_score",
                    "note": f"{len(rows)} hồ sơ, điểm cao nhất {top[1]} < ngưỡng {min_score} ({cand})"}
        tie = len(ranked) > 1 and ranked[1][1] == top[1]
        best = dict(top[0]["row"])
        best["phones"] = list(best["phones"])
        best["address"] = best.get("address") or top[0].get("address", "")
        for ph in re.findall(r"\d{9,11}", re.sub(r"[.\-]", "", top[0].get("phone", ""))):   # SĐT trên trang hồ sơ
            if ph not in best["phones"]:
                best["phones"].append(ph)
        why = f"{top[1]} điểm" + (" – NGANG ĐIỂM, chọn hồ sơ có ICD gần nhất" if tie else " – cao nhất")
        log(f"      => Chọn {best['name']} [#{best['cid']}] ({why})")
    return _assign(ccs, mail, best, info, dry_assign, why, log)
