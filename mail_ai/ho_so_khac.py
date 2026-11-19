"""ICD liên kết bản 2 – tìm ICD đang mở ở HỒ SƠ KHÁC của khách (THIET_KE_XU_LY_MAIL_AI.md mục 12.2).

Chỉ gọi khi hồ sơ đang chứa mail không có ICD cũ phù hợp (mail có thể bị gán nhầm hồ sơ).
1. Thông tin nhận diện lấy TỪ MAIL (không lấy từ hồ sơ hiện tại): MST, email người gửi, SĐT, tên.
2. Tra HSKH trên CCS (dùng lại hàm tra của task Gán thư) theo MST / email / SĐT.
3. Lớp hồ sơ: trùng MST, HOẶC trùng email + (SĐT hoặc tên công ty).
4. Lớp ICD: đạt điều kiện ICD liên kết của nhãn (Work, NV của Work, không Kho, MST, loại trừ) VÀ mô tả / NKXL của ICD
   nhắc tới MST / SĐT / email của mail.
5. Đúng 1 NV -> "one"; nhiều NV khác nhau -> "many"; không có -> "none".
Hàm chỉ ĐỌC (trang Tìm kiếm, trang hồ sơ, trang chi tiết ICD); việc tạo ICD do queue_runner làm.
"""
import re

MAX_PROFILES = 5


def pure_profile_match(prof: dict, hits: set, info: dict, mail_plain: str, plain) -> str:
    """Lý do hồ sơ khớp ('' = không khớp). prof: {cid, name, phones, emails}; hits: cách tra ra hồ sơ này
    ({'mst'} / {'email'} / {'phone'}); info: thông tin trích từ mail."""
    if "mst" in hits:
        return "trùng MST"
    phones = set(info.get("phones") or [])
    emails = {e.lower() for e in info.get("emails") or []}
    email_ok = "email" in hits or bool(emails & {e.lower() for e in prof.get("emails") or []})
    if not email_ok:
        return ""
    if "phone" in hits or phones & set(prof.get("phones") or []):
        return "trùng email + SĐT"
    name = plain(prof.get("name") or "")
    if len(name) >= 6 and name in mail_plain:
        return "trùng email + tên"
    return ""


def icd_mentions(text: str, info: dict, plain) -> str:
    """Mô tả / NKXL của ICD có nhắc tới MST / SĐT / email của mail không -> thứ được nhắc ('' = không)"""
    t = plain(text or "")
    # gộp số bị tách bởi dấu cách / chấm / gạch ('0912 345 678') nhưng KHÔNG nối các số khác nhau với nhau
    nums = set(re.findall(r"\d+", re.sub(r"(?<=\d)[ .\-](?=\d)", "", text or "")))
    for m in info.get("msts") or []:
        d = re.sub(r"\D", "", m)[:10]
        if any(n.startswith(d) for n in nums):        # MST chi nhánh 0101234567-001 -> 0101234567001
            return f"MST {m}"
    for p in info.get("phones") or []:
        if p in nums:
            return f"SĐT {p}"
    for e in info.get("emails") or []:
        if e.lower() in t:
            return f"email {e}"
    return ""


def mail_info(mail: dict):
    """MST / email / SĐT trong mail (task_gan_thu.extract_info) + hàm plain -> (info, plain); thiếu module -> (None, None)"""
    try:
        import task_gan_thu as tg
    except Exception:
        return None, None
    return tg.extract_info({"subject": mail.get("subject", ""), "body": mail.get("body", ""),
                            "mailbox": mail.get("sender", ""), "sender_name": mail.get("sender_name", "")}), tg.plain


def find_other_profile_icd(page, base_url: str, mail: dict, current_cid: str, category: str, pick_icd, log=print,
                           prefer=None) -> dict:
    """-> {"status": "one"|"many"|"none"|"error", "cid", "icd" (dòng ICD), "why", "candidates": [...], "info"}
    pick_icd(rows) = find_related_open_icd đã gắn nhãn / điều kiện NV (queue_runner truyền vào).
    prefer(icd) True = ICD ưu tiên (của NV gửi thư): có thì chỉ xét các ICD đó, bỏ ICD của NV khác."""
    try:
        import task_gan_thu as tg
    except Exception as exc:                      # thiếu module của tool chính -> bỏ qua bước này, không làm hỏng mail
        return {"status": "error", "why": f"không nạp được hàm tra hồ sơ ({exc})", "candidates": []}

    info = mail_info(mail)[0]
    if not (info["msts"] or info["emails"] or info["phones"]):
        return {"status": "none", "why": "mail không có MST / email / SĐT để tra", "candidates": [], "info": info}
    mail_plain = tg.plain(f"{mail.get('subject', '')}\n{mail.get('body', '')}")

    ccs = tg.Ccs(page, log)
    sp = page.context.new_page()
    sp.on("dialog", ccs._on_dialog)
    found = {}                                    # cid -> (hồ sơ, {cách tra})
    try:
        sp.goto(f"{base_url}/{tg.SEARCH_URL}", timeout=45000, wait_until="domcontentloaded")
        sp.get_by_role("link", name=tg.SP_TAB).first.wait_for(timeout=20000)
        ccs.sp, ccs.sp_tab = sp, ""
        # MST: tra ở Bkav CA (ô MST) và eHoaDon (tài khoản thường là MST) – KH chỉ dùng eHĐ vẫn ra hồ sơ
        # số 10 chữ số đầu 0 không có chữ 'MST' đứng trước bị coi là SĐT, nhưng MST cùng độ dài (log 870: 'Công ty X
        # (0301939611)') -> tra thêm kiểu MST TRƯỚC, rồi mới tra SĐT (anh HuyLV 09/11)
        mst_vals = info["msts"][:2] + [p for p in info["phones"][:1] if len(p) == 10 and p not in info["msts"]]
        queries = [("mst", lambda v, p=p: ccs.search_product(p, v), m) for m in mst_vals for p in ("CA", "eHoaDon")]
        queries += [("email", lambda v: ccs.search_customer("email", v), e) for e in info["emails"][:1]]
        queries += [("phone", lambda v: ccs.search_customer("phone", v), p) for p in info["phones"][:1]]
        for kind, fn, value in queries:
            for prof in fn(value):
                cid = str(prof.get("cid") or "")
                if cid and cid != str(current_cid):
                    found.setdefault(cid, (prof, set()))[1].add(kind)
    except Exception as exc:
        return {"status": "error", "why": f"lỗi khi tra hồ sơ khác: {str(exc)[:150]}", "candidates": [], "info": info}
    finally:
        try:
            sp.close()
        except Exception:
            pass

    matched = [(cid, prof, why) for cid, (prof, hits) in found.items()
               if (why := pure_profile_match(prof, hits, info, mail_plain, tg.plain))][:MAX_PROFILES]
    if not matched:
        return {"status": "none", "why": f"tra được {len(found)} hồ sơ khác, không hồ sơ nào khớp đủ chặt",
                "candidates": [], "info": info}

    candidates = []
    for cid, prof, why in matched:
        rows = read_profile_icds(page, base_url, cid, log)
        icd = pick_icd(rows) if rows else None
        if not icd:
            continue
        nkxl = read_icd_text(page, base_url, icd["incident_id"])
        said = icd_mentions(f"{icd.get('description', '')}\n{nkxl}", info, tg.plain)
        if not said:
            log(f"  (Hồ sơ {cid}: ICD {icd['incident_id']} của {icd['handler']} không nhắc MST / SĐT / email của mail – bỏ)")
            continue
        candidates.append({"cid": cid, "icd": icd, "why": f"{why}; ICD nhắc {said}", "name": prof.get("name", "")})

    preferred = [c for c in candidates if prefer and prefer(c["icd"])]
    if preferred:
        candidates = preferred
    handlers = {c["icd"]["handler"].strip().lower() for c in candidates}
    if not candidates:
        return {"status": "none", "why": f"{len(matched)} hồ sơ khớp nhưng không có ICD đang mở phù hợp",
                "candidates": [], "info": info}
    if len(handlers) > 1:
        return {"status": "many", "why": "nhiều NV khác nhau đang giữ ICD phù hợp", "candidates": candidates, "info": info}
    best = max(candidates, key=lambda c: int(c["icd"]["incident_id"]) if str(c["icd"]["incident_id"]).isdigit() else 0)
    return {"status": "one", "cid": best["cid"], "icd": best["icd"], "why": best["why"], "candidates": candidates,
            "info": info}


def read_profile_icds(page, base_url: str, cid: str, log=print) -> list:
    """Danh sách ICD của hồ sơ cid, cùng dạng get_all_icd_rows (incident_id, is_open, description, handler, work_id).
    Mở trang hồ sơ ở TAB RIÊNG (không làm mất trang hồ sơ đang chứa mail)."""
    from .queue_runner import IcdListUnreadable, get_all_icd_rows
    tab = page.context.new_page()
    try:
        tab.goto(support_link(base_url, cid), timeout=45000, wait_until="domcontentloaded")
        tab.wait_for_timeout(1500)
        try:
            return get_all_icd_rows(tab)
        except IcdListUnreadable:
            pass
        # trang hồ sơ không kèm mã ICD không nạp được danh sách -> lấy 1 mã ICD bất kỳ ở trang chi tiết KH rồi mở lại kèm mã
        tab.goto(f"{base_url}/Managements/Customer/DetailCustomer.aspx?Customer_Id={cid}&Work_Id=126",
                 timeout=45000, wait_until="domcontentloaded")
        tab.wait_for_timeout(1500)
        try:
            tab.get_by_text("Tất cả ICD").first.click(timeout=4000)
            tab.wait_for_timeout(2000)
        except Exception:
            pass
        m = re.search(r"(?:Incident_Id=|OpenICDProcessDetail\(|data-icd=\")(\d{6,})", tab.content())
        if not m:
            raise IcdListUnreadable("không thấy mã ICD nào ở trang chi tiết khách hàng")
        tab.goto(support_link(base_url, cid, m.group(1)), timeout=45000, wait_until="domcontentloaded")
        tab.wait_for_timeout(1500)
        return get_all_icd_rows(tab)
    except Exception as exc:
        log(f"  [CẢNH BÁO] Không đọc được danh sách ICD của hồ sơ {cid}: {str(exc)[:120]}")
        return []
    finally:
        try:
            tab.close()
        except Exception:
            pass


def read_icd_text(page, base_url: str, incident_id) -> str:
    """Chữ trang chi tiết ICD (thông tin + NKXL) – để đối chiếu MST / SĐT / email.
    19/11: page.request lỗi chứng chỉ ccs3 -> trả "" âm thầm (chỉ còn so mô tả ICD); giờ fetch trong trang, lỗi thì ghi log."""
    from .cap_nhat_thu import fetch_text
    text = fetch_text(page, f"{base_url}/Managements/Common/CopyIncidentProcess.aspx?Incident_Id={incident_id}")
    if text is None:
        print(f"  [CẢNH BÁO] Không đọc được NKXL ICD {incident_id} (trang Copy ICD) – chỉ đối chiếu theo mô tả ICD")
        return ""
    return re.sub(r"<[^>]+>", " ", text)


def support_link(base_url: str, cid, incident_id=None) -> str:
    return (f"{base_url}/Managements/MasterPage/Support.aspx?Customer_Id={cid}"
            + (f"&Incident_Id={incident_id}" if incident_id else "") + "&Work_Id=126")
