"""
Thư mẫu CCS (cách nhận diện tiêu đề MỚI, 13/11/2026 – THIET_KE_XU_LY_MAIL_AI.md mục 13).

Bảng = {"works": [số Work đọc thư mẫu], "rows": [{"subject", "labels", "status", "situation", "product", "templates"}]}
- subject: tiêu đề thư mẫu CCS (đầy đủ). Thư khách "Re: <tiêu đề>" -> khớp NGUYÊN VĂN sau khi bỏ tiền tố Re/Fwd, dấu, hoa thường.
- status "duyet": AI chỉ chọn yêu cầu chính trong labels (ngoài nhóm -> chuyển NV, như cách cũ).
  status "moi": tiêu đề vừa lấy từ CCS chưa duyệt -> chỉ báo tình huống / sản phẩm cho AI, KHÔNG khóa nhóm.
- templates: [{"id", "name", "works"}] các thư mẫu CCS dùng tiêu đề này (chỉ để xem / so thay đổi).

Không phụ thuộc DATA_DIR / playwright: web (tab Cấu hình, lượt Lấy thư mẫu) import thẳng được.
"""
import re
import unicodedata

DUYET, MOI = "duyet", "moi"
# tiền tố trả lời / chuyển tiếp + nhãn hệ thống mail khách gắn thêm ("[SPAM]", "{EXTERNAL}", "[External]" – log 19/11)
_PREFIX = re.compile(r"^\s*((re|fw|fwd|tl|tr|aw|sv|tra loi|chuyen tiep)\s*(\[\d+\])?\s*:\s*|[\[{](spam|external)[\]}]\s*)+")


def fold(text) -> str:
    s = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return re.sub(r"\s+", " ", "".join(c for c in s if unicodedata.category(c) != "Mn")).strip()


def norm_subject(subject) -> str:
    """'RE: Fwd: Trung tâm … Bkav CA.' -> 'trung tam … bkav ca'"""
    return _PREFIX.sub("", fold(subject)).strip(" .:-")


def match(subject, table) -> dict | None:
    s = norm_subject(subject)
    if not s:
        return None
    return next((r for r in (table or {}).get("rows", []) if norm_subject(r.get("subject")) == s), None)


def looks_bkav(subject) -> bool:
    """tiêu đề có dạng thư Bkav gửi khách (để gợi ý 'chưa có trong bảng thư mẫu')"""
    s = norm_subject(subject)
    return "bkav" in s and bool(re.search(r"trung tam|thu ho tro|ve viec", s))


def describe(row) -> str:
    return " · ".join(x for x in (row.get("situation"), row.get("product")) if x) or "chưa rõ tình huống"


def hint(row) -> str:
    """dòng NGỮ CẢNH gửi kèm cho AI (giữ cách nói của cách cũ để prompt quy tắc 9 vẫn áp dụng)"""
    if not row:
        return ""
    text = (f"NGỮ CẢNH: tiêu đề khớp thư mẫu Bkav gửi khách (\"{row['subject']}\", tình huống: {describe(row)}) "
            "– đây là khách TRẢ LỜI thư đó.")
    labels = row.get("labels") or []
    if row.get("status") == DUYET and labels:
        text += (f" Yêu cầu CHÍNH (việc khách đang trả lời thư này) CHỈ chọn trong nhóm: {', '.join(labels)} – "
                 "dựa vào NỘI DUNG để chọn đúng sản phẩm, và đặt yêu cầu chính ĐẦU TIÊN trong requests. Nội dung có thêm "
                 "yêu cầu ĐỘC LẬP khác (vd mua mới, gia hạn, thanh toán) thì VẪN liệt kê thêm với nhãn đúng, kể cả ngoài nhóm.")
    return text


# ---------------- Gợi ý nhãn cho tiêu đề mới (quy tắc từ khóa, không gọi AI) ----------------
# shortcut: quy tắc viết theo 147 tiêu đề đọc ngày 13/11/2026; tiêu đề kiểu mới lạ -> rơi vào mức "thấp" để anh tự chọn
SITUATIONS = [  # (tình huống, regex trên tiêu đề đã fold) – thứ tự = ưu tiên
    ("Kỹ thuật", r"thu ho tro ky thuat|cap nhat bo sung thoi han|mat khau|cap nhat thong tin chu ky so|huong dan su dung|"
                 r"phan quyen|cap nhat chung thu|truc trac|cap lai tai khoan"),
    ("Cấp lại", r"cap lai"),
    ("Chuyển nhượng", r"chuyen nhuong"),
    ("Dừng / thu hồi", r"tam dung|tam ngung|(?<!su )dung dich vu|dung su dung|thu hoi|hoan tra thiet bi|huy hoa don"),
    ("Thanh toán / công nợ", r"chuyen khoan|thanh toan|cong no|doi chieu|hoa don do|thong tin hoa don"),
    ("Gia hạn", r"gia han|thoi han su dung|han su dung|han dung|sap het so luong|het han"),
    ("Mua mới", r"bao gia|mua moi|dang ky|tai khoan .* tren he thong|hop dong hop tac|moi hop tac"),
    ("Hồ sơ", r"ho so|dia chi gui|chuyen phat"),
]
PRODUCTS = [("CKS RMS", r"remote ?signing|\brms\b"), ("IVAN", r"ivan|bhxh|bao hiem"),
            ("TVAN", r"tvan|ke khai thue|nop thue|to khai"), ("eQLHĐ", r"eqlhd|quan ly hoa don"),
            ("eCT", r"echungtu|chung tu"), ("eContract", r"econtract|hop dong dien tu|contract"),
            ("AIBooks", r"aibooks|ke toan"), ("Bkav Pro", r"bkav pro|endpoint|diet virus"),
            ("eHĐ", r"ehoadon|hoa don dien tu|\behd\b|hddt"),
            ("CKS", r"chu ky so|\bcks\b|bkav ?ca\b|hsm|chung thu so|token|\bpin\b")]
_BUY = {"CKS": "MuaCKS", "CKS RMS": "MuaCKS", "eHĐ": "MuaeHD", "IVAN": "MuaIvan", "TVAN": "GH_TVAN",
        "eQLHĐ": "Mua_eQLHD", "eCT": "Mua_eCT", "AIBooks": "MM_AIB"}
_RENEW = {**_BUY, "CKS": "GHPS", "CKS RMS": "GHPS"}
_EHD_GROUP = {"eHĐ", "eQLHĐ", "eCT", "AIBooks"}


def suggest(subject, names=()) -> dict:
    """tiêu đề (+ tên các thư mẫu) -> {"situation", "product", "labels", "confidence": "cao" | "thap"}"""
    s, n = fold(subject), fold(" ".join(names))
    sit = next((k for k, rx in SITUATIONS if re.search(rx, s)), "Khác")
    if sit == "Mua mới" and re.search(r"\bgh\b|gia han", n) and re.search(r"\bmm\b|mua moi", n):
        sit = "Mua mới + Gia hạn"                   # cùng tiêu đề, tên mẫu có cả MM lẫn GH
    prods = [k for k, rx in PRODUCTS if re.search(rx, s)] or [k for k, rx in PRODUCTS if re.search(rx, n)]
    if "CKS RMS" in prods and "CKS" in prods:
        prods.remove("CKS")
    labels = set()
    if "Mua mới" in sit:
        labels |= {_BUY[p] for p in prods if p in _BUY}
    if "Gia hạn" in sit:
        labels |= {_RENEW[p] for p in prods if p in _RENEW}
    if sit == "Cấp lại":
        labels.add("CapLai")
    if sit == "Kỹ thuật":
        # eHDKT (Work 418) = kỹ thuật nhóm hóa đơn (eHĐ/eQLHĐ/eCT/AIBooks); sản phẩm khác (CKS, IVAN, TVAN…) -> HTKT (Work 59)
        if not prods or set(prods) - _EHD_GROUP:
            labels.add("HTKT")
        if set(prods) & _EHD_GROUP:
            labels.add("eHDKT")
        if re.search(r"mau hoa don|sua mau", n):
            labels.add("HTKT_SuaMau")
    if sit == "Thanh toán / công nợ":
        labels |= {_BUY[p] for p in prods if p in _BUY}
    if sit in ("Chuyển nhượng", "Dừng / thu hồi"):
        labels.add("HOPDONG")                       # NV chọn 13/11 (Work 129)
    if sit in ("Mua mới", "Gia hạn", "Mua mới + Gia hạn", "Thanh toán / công nợ", "Hồ sơ"):
        labels.add("CongNoCA")
    labels.add("KXL")
    known = sit not in ("Khác",) and bool(prods) and len(labels) > 1
    return {"situation": sit, "product": ", ".join(prods), "labels": sorted(labels),
            "confidence": "cao" if known else "thap"}


# ---------------- So kết quả đọc CCS với bảng đang có ----------------
def compare(table, templates, works_read) -> dict:
    """templates: [{"id","name","subject","works":[...]}] vừa đọc; works_read: {work: số mẫu đọc được | "lỗi ..."}.
    -> báo cáo cho tab Cấu hình: thêm mẫu vào tiêu đề có sẵn (tự áp dụng), tiêu đề mới (+ gợi ý), mẫu đã gỡ, Work rỗng."""
    rows = {norm_subject(r.get("subject")): r for r in (table or {}).get("rows", [])}
    by_subject = {}
    for t in templates:
        by_subject.setdefault(norm_subject(t["subject"]), []).append(t)
    added, new = [], []
    for key, ts in by_subject.items():
        row = rows.get(key)
        if row is None:
            new.append({"subject": ts[0]["subject"], "templates": ts, **suggest(ts[0]["subject"], [t["name"] for t in ts])})
            continue
        have = {str(t.get("id")) for t in row.get("templates", [])}
        extra = [t for t in ts if str(t["id"]) not in have]
        if extra:
            added.append({"subject": row["subject"], "templates": extra})
    seen_ids = {str(t["id"]) for t in templates}
    ok_works = {str(w) for w, v in works_read.items() if isinstance(v, int) and v > 0}
    removed = [{"subject": r["subject"], "id": t.get("id"), "name": t.get("name")}
               for r in (table or {}).get("rows", []) for t in r.get("templates", [])
               if str(t.get("id")) not in seen_ids and {str(w) for w in t.get("works", [])} <= ok_works | set(map(str, works_read))
               and {str(w) for w in t.get("works", [])} & ok_works]
    problems = [{"work": w, "detail": v if isinstance(v, str) else "không có thư mẫu nào"}
                for w, v in works_read.items() if not (isinstance(v, int) and v > 0)]
    return {"templates": len(templates), "subjects": len(by_subject), "added": added, "new": new,
            "removed": removed, "problems": problems}


def _self_check():
    t = {"rows": [{"subject": "Trung tâm Chăm sóc khách hàng Bkav CA: Báo giá X.", "labels": ["MuaCKS"], "status": DUYET}]}
    assert match("RE: Fwd: trung tam cham soc khach hang bkav ca: bao gia x", t)
    assert not match("Re: Trung tâm Chăm sóc khách hàng Bkav CA: Báo giá X Y", t)
    s = suggest("Trung tâm Chăm sóc khách hàng Bkav CA: Báo giá và hướng dẫn hoàn thiện thủ tục đăng ký dịch vụ "
                "chứng thực chữ ký số từ xa Bkav RemoteSigning")
    assert s["labels"] == ["CongNoCA", "KXL", "MuaCKS"] and s["confidence"] == "cao", s
    assert suggest("Thông báo tạm dừng sử dụng dịch vụ chữ ký số Bkav CA")["situation"] == "Dừng / thu hồi"
    assert suggest("Hướng dẫn chuyển khoản phí sử dụng dịch vụ Bkav IVAN")["situation"] == "Thanh toán / công nợ"
    r = compare(t, [{"id": "1", "name": "a", "subject": "Re: Trung tâm Chăm sóc khách hàng Bkav CA: Báo giá X", "works": ["64"]},
                    {"id": "2", "name": "b", "subject": "Mới hẳn", "works": ["64"]}], {"64": 2, "449": 0})
    assert len(r["added"]) == 1 and len(r["new"]) == 1 and r["problems"][0]["work"] == "449", r


if __name__ == "__main__":
    _self_check()
    print("ok")
