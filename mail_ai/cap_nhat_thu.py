"""
Luồng "Cập nhật thư" — bước KHÉP KÍN hồ sơ ở Work 126 sau khi AI đã chọn Trạng thái xử lý để chuyển mail
đi (lần Ghi lại thứ 1, do rpa_process_queue.py làm). Trên CCS, hồ sơ chỉ đóng được khi MỌI thư chưa xử lý
của hồ sơ đã được "Cập nhật thư", nên luồng này:

  1. Mở lại hồ sơ gốc, đọc danh sách thư chưa xử lý (ô chọn #rbMailNotProcess<Mail_Id>) và nội dung từng thư.
  2. Chia thư thành: THƯ CHÍNH (thư AI đã phân loại) / THƯ RÁC HỆ THỐNG (báo gửi lỗi...) / THƯ THẬT KHÁC.
     Có THƯ THẬT KHÁC (khách gửi thêm mail khác, chưa ai phân loại) → KHÔNG đụng gì, để NV xem.
  3. Lần lượt từng thư: tích chọn → "Cập nhật thư" → chờ "Xử lý thành công" → "Đóng".
  4. Dán TOÀN BỘ nội dung thư chính (bản gốc, không che) vào NKXL, chọn Trạng thái xử lý
     (nhãn yêu cầu chính; DXLMua nếu đã tạo ICD liên kết) → "Ghi lại" (lần 2) để ĐÓNG hồ sơ.

DRY_RUN (RPA_DRY_RUN=1): chỉ ĐỌC (mở hồ sơ, đọc thư, phân loại thư) rồi ghi log "sẽ làm gì" — không bấm nút nào.
Tắt riêng luồng này: set RPA_CAP_NHAT_THU=0.

"""
import datetime
import html as _html
import json
import os
import re
import time
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError

from ._paths import DATA_DIR
from .redact import redact_sensitive

BASE_DIR = DATA_DIR
WORK_ID = 126

# Bật/tắt riêng luồng Cập nhật thư mà không cần sửa code (mặc định bật).
CAP_NHAT_THU_ENABLED = os.environ.get("RPA_CAP_NHAT_THU", "1") != "0"

# Thư rác hệ thống: chỉ "Cập nhật thư" cho xong, không xử lý nội dung. Nhận theo người gửi HOẶC tiêu đề.
# Gặp loại thư rác mới thì bổ sung vào đây.
JUNK_SENDER_RE = re.compile(r"mailer-daemon|postmaster", re.IGNORECASE)
JUNK_SUBJECT_RE = re.compile(
    r"undelivered mail|delivery status notification|mail delivery failed|returned mail"
    r"|undeliverable|delivery failure",
    re.IGNORECASE,
)

STATUS_RADIO_SELECTOR = "input[name='ctl00$ContentPlaceHolder1$SaveData1$lrdProcess'][value='{}']"
MAIL_RADIO_PREFIX = "rbMailNotProcess"
SAVE_BUTTON_SELECTOR = "input[value='Ghi lại (Ctrl+S)']"


def _goto(page, url: str, timeout: int = 45000, attempts: int = 2):
    """Như safe_goto của rpa_process_queue.py (chỉ chờ domcontentloaded, thử lại 1 lần). Viết lại ở đây
    thay vì import để file này không phụ thuộc vòng với rpa_process_queue.py."""
    for attempt in range(1, attempts + 1):
        try:
            return page.goto(url, wait_until="domcontentloaded", timeout=timeout)
        except PlaywrightError:
            if attempt == attempts:
                raise
            page.wait_for_timeout(3000)


_LAPS: list = []          # (bước, giây) của hồ sơ đang xử lý – đo thời gian (09/11)
_LAP_T0 = [time.monotonic()]


def lap_reset():
    _LAPS.clear()
    _LAP_T0[0] = time.monotonic()


def lap(label: str):
    """Kết thúc bước `label` (tính từ mốc trước). In gộp 1 dòng ở cuối hồ sơ bằng lap_summary()."""
    now = time.monotonic()
    _LAPS.append((label, now - _LAP_T0[0]))
    _LAP_T0[0] = now


def lap_summary():
    if _LAPS:
        lap("còn lại")
        total = sum(s for _, s in _LAPS)
        print("  [t] " + " · ".join(f"{name} {s:.0f}s" for name, s in _LAPS if s >= 0.5) + f" · TỔNG {total:.0f}s")
    lap_reset()


def _on_profile(page, incident_id) -> bool:
    """Trang đang mở đúng hồ sơ của incident này và đã có khung xử lý (ô NKXL) -> không cần mở lại."""
    return f"Incident_Id={incident_id}" in (page.url or "") and page.query_selector("#txtProcessContent") is not None


def _open_profile(page, base_url: str, customer_id: str, incident_id: str):
    _goto(
        page,
        f"{base_url}/Managements/MasterPage/Support.aspx"
        f"?Customer_Id={customer_id}&Incident_Id={incident_id}&Work_Id={WORK_ID}",
    )
    page.wait_for_timeout(2000)
    try:
        page.evaluate(f"OpenICDProcessDetail({incident_id})")
        page.wait_for_timeout(1500)
    except PlaywrightError:
        pass  # chỉ để mở khung chi tiết như luồng cũ; không mở được vẫn đọc được danh sách thư


NEW_MAIL_WAIT_MS = 3000   # chờ danh sách thư khi đọc lại ngay trước Ghi lại (bình thường rỗng -> tốn đủ thời gian này)


def _unprocessed_mail_ids(page, wait_ms: int = 8000) -> list[str]:
    """Mail_Id của các thư chưa xử lý trên hồ sơ (theo thứ tự trên trang). Danh sách nạp chậm nên chờ tối đa
    wait_ms; hết thời gian mà không có ô nào thì trả về rỗng."""
    ids = []
    for _ in range(max(1, wait_ms // 500)):
        ids = page.evaluate(
            """
            (prefix) => {
                const out = [];
                for (const el of document.querySelectorAll(`input[id^="${prefix}"]`)) {
                    const id = el.id.slice(prefix.length);
                    if (/^\\d+$/.test(id) && !out.includes(id)) out.push(id);
                }
                return out;
            }
            """,
            MAIL_RADIO_PREFIX,
        )
        if ids:
            return ids
        page.wait_for_timeout(500)
    return ids


def read_mail_text(page, base_url: str, mail_id: str) -> str:
    """Toàn bộ nội dung trang thư (Gửi từ, Tiêu đề, Ngày gửi, tệp gắn kèm, nội dung) — bản GỐC, không che
    mật khẩu (NKXL nằm trong CCS nội bộ, NV cần đúng nội dung). Bỏ chữ "Đóng" (nút) ở cuối trang."""
    tab = page.context.new_page()
    try:
        _goto(tab, f"{base_url}/Managements/Mail/MailContent.aspx?Mail_Id={mail_id}")
        text = tab.inner_text("body")
    finally:
        tab.close()
    return clean_mail_text(text)


def clean_mail_text(text: str) -> str:
    """Chữ của trang MailContent.aspx (inner_text body) -> nội dung thư dùng cho NKXL (bỏ nút 'Đóng' cuối trang)."""
    lines = text.replace("\r\n", "\n").split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and lines[-1].strip() == "Đóng":
        lines.pop()
    return "\n".join(lines).strip()


# NKXL dài (> ~1.850 ký tự) bị CCS cắt mất mã trạng thái cuối dòng -> chỉ ghi phần thư MỚI, bỏ phần trích thư cũ
NKXL_MAX = int(os.environ.get("RPA_NKXL_MAX") or 1500)
_QUOTE_RE = re.compile(
    r"^\s*(?:-{2,}\s*(?:Original Message|Forwarded message|Thư gốc|Thư chuyển tiếp)|_{5,}|>|"
    r"(?:From|Sent|Từ|Đã gửi)\s*:|On .{5,200}wrote:|Vào .{5,200}(?:đã )?viết:)",
    re.IGNORECASE)
_HEADER_RE = re.compile(r"^\s*(?:Gửi từ|Tiêu đề|Ngày gửi|Gửi đến|Người nhận|CC|BCC|Tệp|File)", re.IGNORECASE)


def shorten_nkxl(text: str, limit: int = NKXL_MAX, link: str = "") -> str:
    """Nội dung thư để dán NKXL: giữ phần đầu thư (Gửi từ, Tiêu đề...) + nội dung MỚI, bỏ phần trích thư cũ phía dưới,
    gộp dòng trống, quá `limit` ký tự thì cắt (ghi chú để NV mở thư xem đủ)."""
    lines = text.split("\n")
    start = next((i + 1 for i, line in enumerate(lines) if line.strip().startswith("Tiêu đề:")), 0)
    while start < len(lines) and _HEADER_RE.match(lines[start]):
        start += 1
    cut = next((i for i in range(start, len(lines)) if _QUOTE_RE.match(lines[i])), None)
    note = ""
    if cut is not None and any(line.strip() for line in lines[start:cut]):
        lines, note = lines[:cut], f"[… đã bỏ phần trích thư cũ{_see(link)}]"
    # bỏ hết dòng trống (anh HuyLV 05/11: chỉ xuống 1 dòng) cho NKXL gọn, đỡ tốn ký tự
    out = "\n".join(line.rstrip() for line in lines if line.strip()).strip()
    if len(out) > limit:
        out, note = out[:limit].rstrip(), f"[… đã rút gọn{_see(link)}]"
    return f"{out}\n{note}" if note else out


# Tổng NKXL (thư chính + thư khác + ghi chú) quá ~1.850 ký tự thì CCS cắt mất mã trạng thái cuối -> giữ dưới mức này
NKXL_TOTAL_MAX = int(os.environ.get("RPA_NKXL_TOTAL_MAX") or 1800)


def _see(link: str) -> str:
    """đuôi ghi chú rút gọn: kèm link thư để NV bấm xem đủ"""
    return f", xem đầy đủ trong thư: {link}" if link else ", xem đầy đủ trong thư"


def mail_link(base_url: str, mail_id, incident_id) -> str:
    return f"{base_url}/Managements/Mail/MailContent.aspx?Mail_Id={mail_id}&Incident_Id={incident_id}"


def fit_nkxl(text: str, max_len=None, link: str = "") -> str:
    """Cắt NKXL vừa giới hạn (ô NKXL + mức an toàn của CCS) thay vì bỏ cuộc chuyển NV: ghi được bao nhiêu thì ghi"""
    box = int(max_len) if str(max_len or "").isdigit() and int(max_len) > 0 else NKXL_TOTAL_MAX
    limit = min(box, NKXL_TOTAL_MAX)
    if len(text) <= limit:
        return text
    note = f"\n[… đã rút gọn{_see(link)}]"
    return text[:max(limit - len(note), 1)].rstrip() + note


def _header(text: str, label: str) -> str:
    m = re.search(rf"{label}:\s*(.*)", text)
    return m.group(1).strip() if m else ""


def is_junk_mail(text: str) -> bool:
    sender = _header(text, "Gửi từ")
    subject = _header(text, "Tiêu đề")
    return bool(JUNK_SENDER_RE.search(sender) or JUNK_SUBJECT_RE.search(subject))


# (bản web) hàm({mail_id: nội dung} các thư thật khác) -> (loại, giải thích, [yêu cầu KHÁC cần chuyển thêm]);
# loại: 'same' (cùng vấn đề) / 'diff' (có yêu cầu khác) / 'unsure' (AI chưa chắc -> để NV). Lõi gán khi xử lý từng hồ sơ;
# None = như desktop: còn thư thật khác thì để NV.
OTHER_MAILS_CHECK = None

# Tắt kiểm tra "hồ sơ có đang do tài khoản đăng nhập giữ không" bằng RPA_CHECK_OWNER=0.
CHECK_OWNER = os.environ.get("RPA_CHECK_OWNER", "1") != "0"


def _icd_handler(page, incident_id: str) -> str | None:
    """NV đang giữ ICD (cột 'NV XLC' trong Danh sách ICD) của Incident này; None nếu không đọc được."""
    return page.evaluate(
        r"""
        (iid) => {
            for (const tr of document.querySelectorAll('table tr')) {
                const radio = tr.querySelector('input.rbSelectedICD');
                if (radio && radio.dataset.icd === iid) {
                    const tds = tr.querySelectorAll('td');
                    return tds[4] ? tds[4].textContent.trim() : null;
                }
            }
            return null;
        }
        """,
        incident_id,
    )


def _plan(page, base_url, customer_id, incident_id, main_mail_id, status_id, login_user=None,
          reuse_page=False, known_texts=None) -> dict:
    """Bước chỉ ĐỌC: mở hồ sơ, đọc + phân loại thư, kiểm tra trang có đủ ô cần dùng. Trả về
    {"ok": True, "main": id, "main_text": ..., "junk": [(id, tiêu đề)]} hoặc {"ok": False, "reason": ...}.
    Mọi điều kiện dừng đều kiểm tra Ở ĐÂY, trước khi bấm bất cứ nút nào — tránh hồ sơ bị làm dở dang.
    reuse_page: trang ĐANG mở đúng hồ sơ thì không mở lại (tiết kiệm 1 lần tải trang). known_texts: {mail_id: nội dung}
    đã đọc bằng read_mail_text/get_mail_content trước đó -> không mở lại tab thư."""
    if not (reuse_page and _on_profile(page, incident_id)):
        _open_profile(page, base_url, customer_id, incident_id)
    mail_ids = _unprocessed_mail_ids(page)
    known_texts = known_texts or {}

    def read(mid):
        return known_texts.get(str(mid)) or read_mail_text(page, base_url, mid)

    # CCS chỉ cho NV đang giữ hồ sơ Ghi lại — nếu không phải tài khoản đang chạy thì dừng NGAY, trước khi
    # Cập nhật thư (tránh để hồ sơ dở dang: thư đã cập nhật mà không đóng được).
    if CHECK_OWNER and login_user:
        owner = _icd_handler(page, incident_id)
        if owner and owner.lower() != login_user.lower():
            return {"ok": False, "owner": True,  # owner=True: không phải chủ hồ sơ → cũng không chuyển NV được
                    "reason": f"hồ sơ đang do '{owner}' giữ, tài khoản đang chạy là '{login_user}' "
                              f"— CCS sẽ không cho Ghi lại"}

    texts = {mid: read(mid) for mid in mail_ids}
    unreadable = [mid for mid, t in texts.items() if "Tiêu đề:" not in t]
    if unreadable:
        return {"ok": False, "reason": f"không đọc được nội dung thư {', '.join(unreadable)}"}

    real = [mid for mid in mail_ids if not is_junk_mail(texts[mid])]
    if main_mail_id is None:  # chạy thử riêng không chỉ định thư chính
        if len(real) > 1:
            return {"ok": False, "reason": f"có {len(real)} thư thật, không xác định được thư chính (dùng --mail)"}
        # Thư thật duy nhất trong danh sách; danh sách không còn thư thật (đã cập nhật hết) thì lấy thư
        # của Incident từ link "Mail KH gửi" như luồng cũ.
        main_mail_id = real[0] if real else _panel_mail_id(page)
        if not main_mail_id:
            return {"ok": False, "reason": "không xác định được thư của Incident (dùng --mail)"}
    # Thư chính KHÔNG còn trong danh sách = đã được "Cập nhật thư" trước đó (vd lượt trước bị ngắt giữa chừng)
    # → bỏ qua bước cập nhật thư chính, vẫn đọc nội dung để dán NKXL, chọn trạng thái và đóng như bình thường.
    main_pending = main_mail_id in mail_ids
    if not main_pending:
        texts[main_mail_id] = read(main_mail_id)
        if "Tiêu đề:" not in texts[main_mail_id]:
            return {"ok": False, "reason": f"không đọc được nội dung thư chính {main_mail_id}"}
    other_real = [mid for mid in real if mid != main_mail_id]
    merged, extra_requests = [], []
    if other_real:
        subjects = "; ".join(_header(texts[mid], "Tiêu đề")[:60] for mid in other_real)
        kind, why, extra_requests = (OTHER_MAILS_CHECK({mid: texts[mid] for mid in other_real}) if OTHER_MAILS_CHECK
                                     else ("unsure", "", []))
        if kind == "unsure":
            return {"ok": False, "multi": True,
                    "reason": f"hồ sơ còn {len(other_real)} thư thật khác chưa xử lý ({subjects})" + (f" – {why}" if why else "")}
        # (bản web, luồng anh HuyLV 29/10) mỗi thư là 1 ICD nhưng phải cập nhật HẾT thư mới đóng được ICD đang mở:
        # cập nhật cả các thư khác, NKXL ghi đủ nội dung; yêu cầu KHÁC của các thư đó chuyển theo Work nhãn của nó
        # (tạo ICD như mail nhiều yêu cầu); xong luồng chính đóng trùng (KXL) các ICD của thư khác
        merged = other_real
        print(f"  Hồ sơ có {len(other_real)} thư khác ({why}) -> cập nhật hết thư, đóng ICD này"
              + (f", chuyển thêm {len(extra_requests)} yêu cầu khác" if extra_requests else "")
              + ", rồi đóng trùng ICD của các thư kia.")

    if not page.query_selector("#txtProcessContent"):
        return {"ok": False, "reason": "không thấy ô NKXL (#txtProcessContent)"}
    if not page.query_selector(STATUS_RADIO_SELECTOR.format(status_id)):
        return {"ok": False, "reason": f"không thấy ô Trạng thái xử lý mã {status_id}"}
    main_link = mail_link(base_url, main_mail_id, incident_id)
    main_text = shorten_nkxl(texts[main_mail_id], link=main_link) + "".join(
        f"\n----- Thư khác của hồ sơ ({mid}) -----\n"
        f"{shorten_nkxl(texts[mid], NKXL_MAX // 2, link=mail_link(base_url, mid, incident_id))}" for mid in merged)
    max_len = page.get_attribute("#txtProcessContent", "maxlength")
    main_text = fit_nkxl(main_text, max_len, main_link)   # dài quá thì cắt bớt, KHÔNG chuyển NV chỉ vì độ dài

    junk = [(mid, _header(texts[mid], "Tiêu đề")[:60]) for mid in mail_ids if mid != main_mail_id]   # gồm thư rác + thư cùng yêu cầu
    return {"ok": True, "main": main_mail_id, "main_text": main_text, "junk": junk, "main_pending": main_pending,
            "merged": merged, "extra_requests": extra_requests, "max_len": max_len}


_MAIL_ID_RE = re.compile(r"(?:Mail_Id=|PopupMailLink1\(|PopupMail\w*\()\s*['\"]?(\d{5,})")


def _panel_mail_id(page) -> str | None:
    """Mail_Id của thư gắn với Incident đang mở, khi thư đó không còn trong danh sách 'chưa xử lý'.
    Tìm 2 loại link trên hồ sơ: (1) 'Mail KH gửi' (PopupMailLink1, như luồng cũ); (2) link 'Thư ...: <NV> ...'
    (vd 'Thư chưa xác định: PhuongDM g…') — lấy Mail_Id từ onclick/href, không có thì BẤM link để mở popup
    thư rồi đọc Mail_Id trong địa chỉ popup. Không tìm được thì in ra các link 'Thư…' thấy được để chẩn đoán."""
    links = []
    for fr in page.frames:  # quét cả khung con (iframe) — link có thể nằm trong khung
        try:
            found = fr.evaluate(
                r"""
                () => Array.from(document.querySelectorAll('a')).map((a, i) => ({
                    i, text: (a.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 90),
                    onclick: a.getAttribute('onclick') || '', href: a.getAttribute('href') || '',
                })).filter(l => /PopupMailLink1|Mail_Id|MailContent/i.test(l.onclick + l.href) || /Thư|mail/i.test(l.text))
                """
            )
        except PlaywrightError:
            continue
        links += [{**l, "frame": fr} for l in found]
    for l in reversed(links):  # link cuối cùng = thư mới nhất (như luồng cũ)
        m = _MAIL_ID_RE.search(l["onclick"]) or _MAIL_ID_RE.search(l["href"])
        if m:
            return m.group(1)
    for l in reversed(links):
        low_text = l["text"].lower()
        # Dòng Nhật ký có biểu tượng phong bì: 'Thư chưa xác định: ...' (PhuongDM gán thư) hoặc 'Hệ thống nhận mail và gán vào HSKH
        # lúc ...' (hồ sơ do hệ thống tự tạo) — bấm vào mở popup thư, Mail_Id nằm trong địa chỉ popup.
        if "thư" not in low_text and "mail" not in low_text:
            continue
        try:
            link = l["frame"].locator("a").nth(l["i"])
            # 09/11: link ẩn (menu...) bấm sẽ chờ hết 10s rồi mới lỗi; log 'mở hồ sơ 137s' = ~11 link như vậy -> bỏ qua link
            # ẩn, và popup thư (nếu có) mở ngay khi bấm nên chỉ chờ 3s
            if not link.is_visible():
                continue
            with page.expect_popup(timeout=3000) as info:
                link.click(timeout=3000)
            popup = info.value
            popup.wait_for_load_state("domcontentloaded", timeout=15000)
            m = _MAIL_ID_RE.search(popup.url)
            popup.close()
            if m:
                print(f"  (Mail_Id lấy bằng cách bấm link '{l['text'][:40]}')")
                return m.group(1)
        except PlaywrightError:
            continue
    # Hồ sơ do HỆ THỐNG tạo: dòng Nhật ký 'Hệ thống nhận mail và gán vào HSKH' không phải link <a> mà là phần tử khác (biểu
    # tượng phong bì / span có onclick). Tìm trong các dòng Nhật ký phần tử có onclick/href rồi lấy Mail_Id (số 8 chữ số bắt
    # đầu bằng 7, hoặc số trong hàm *Mail*(...)); thất bại thì in HTML của dòng đó để biết cấu trúc thật.
    log_rows = []
    for fr in page.frames:
        try:
            log_rows += fr.evaluate(
                r"""
                () => {
                    const out = [];
                    for (const tr of document.querySelectorAll('tr')) {
                        if (tr.querySelector('tr')) continue;
                        const t = (tr.textContent || '').replace(/\s+/g, ' ').trim();
                        if (!/nhận mail|Thư chưa xác định|gán thư/i.test(t)) continue;
                        const els = tr.querySelectorAll('[onclick], a[href]');
                        out.push({text: t.slice(0, 100), html: tr.outerHTML.replace(/\s+/g, ' ').slice(0, 700),
                                  attrs: Array.from(els).map(e => (e.getAttribute('onclick') || '') + ' ' + (e.getAttribute('href') || ''))});
                    }
                    return out;
                }
                """
            )
        except PlaywrightError:
            continue
    for row in reversed(log_rows):  # dòng cuối = cũ nhất = thư đầu tiên của hồ sơ
        for attr in row["attrs"]:
            m = _MAIL_ID_RE.search(attr) or re.search(r"(?<!\d)(7\d{7})(?!\d)", attr)
            if m:
                return m.group(1)
    print("  [CHẨN ĐOÁN] Không lấy được Mail_Id từ hồ sơ. Các link 'Thư…' thấy được: "
          + (" | ".join(f"{l['text']!r} onclick={l['onclick'][:60]!r} href={l['href'][:60]!r}" for l in links[:15])
             or "(không có)") + f" — số khung trên trang: {len(page.frames)}")
    for row in log_rows[:2]:
        print(f"  [CHẨN ĐOÁN] Dòng Nhật ký thư: {row['text']!r} | onclick/href: {row['attrs'][:4]} | HTML: {row['html']}")
    return None


def _click(locator, timeout: int = 10000):
    """Bấm nút. Playwright bấm theo kiểu người dùng (chờ phần tử hiện, ổn định, không bị che). Trang CCS có thanh cố
    định trên cùng che mất nút / phần tử 'chưa ổn định' làm hết thời gian chờ (lỗi 'Locator.click: Timeout') — khi đó bấm
    bằng JS (chính sự kiện click của nút), như cách luồng cũ xử lý các chỗ trang bận."""
    try:
        locator.scroll_into_view_if_needed(timeout=3000)
    except PlaywrightError:
        pass
    try:
        locator.click(timeout=timeout)
    except PlaywrightError:
        locator.evaluate("el => el.click()")


def _update_one_mail(page, base_url, customer_id, incident_id, mail_id: str):
    """Tích 1 thư → "Cập nhật thư" → chờ "Xử lý thành công" → "Đóng". Mỗi lần chỉ tích 1 thư."""
    radio = page.locator(f"#{MAIL_RADIO_PREFIX}{mail_id}")
    if radio.count() == 0:  # trang có thể đã nạp lại sau lần cập nhật trước
        _open_profile(page, base_url, customer_id, incident_id)
        if mail_id not in _unprocessed_mail_ids(page):
            # (bản web) không còn ô chọn của thư = thư ĐÃ được cập nhật -> xong, không bấm mù rồi chờ hết giờ
            # (log desktop 21–28/10: 44 lần 'Locator.evaluate: Timeout' ở bước cập nhật thư chính)
            print(f"  (thư {mail_id} không còn trong danh sách chưa xử lý – đã được cập nhật trước đó)")
            return
    try:
        radio.check(timeout=10000)
    except PlaywrightError:
        radio.evaluate("el => el.click()")
    # Hộp thoại "Xử lý thành công" có nút "Đóng" — không dựa vào chữ thông báo (có thể nằm trong iframe của
    # hộp thoại) mà chờ có thêm 1 nút "Đóng" đang hiện so với trước khi bấm (get_by_role bỏ qua phần tử ẩn).
    close_btns = page.get_by_role("button", name="Đóng", exact=True)
    before = close_btns.count()
    _click(page.get_by_role("button", name="Cập nhật thư").first)
    dialog_seen = False
    for _ in range(120):  # tối đa ~60s (CCS đang chậm, hộp thoại có thể hiện trễ)
        page.wait_for_timeout(500)
        if close_btns.count() > before:
            dialog_seen = True
            break
    if dialog_seen:
        _click(close_btns.last)
        page.wait_for_timeout(1500)
    else:
        # Không thấy hộp thoại: có thể đã hiện rồi tự đóng / hiện quá chậm. Kiểm tra thư đã thật sự được cập nhật chưa
        # (mở lại hồ sơ): rồi thì coi như xong, chưa thì mới báo lỗi.
        _open_profile(page, base_url, customer_id, incident_id)
        if mail_id in _unprocessed_mail_ids(page, wait_ms=5000):
            raise RuntimeError("bấm 'Cập nhật thư' nhưng không thấy hộp thoại có nút 'Đóng' sau 60s và thư vẫn chưa được cập nhật")
        return

    # Xác nhận thư đã thật sự được cập nhật: ô chọn của thư biến mất (nếu trang không tự nạp lại thì mở lại hồ sơ).
    if radio.count():
        _open_profile(page, base_url, customer_id, incident_id)
        if mail_id in _unprocessed_mail_ids(page, wait_ms=3000):
            raise RuntimeError(f"đã bấm 'Cập nhật thư' + 'Đóng' nhưng thư {mail_id} vẫn nằm trong danh sách chưa xử lý")


def _screenshot(page, incident_id: str, tag: str):
    """Chụp màn hình trang hiện tại để chẩn đoán (lưu trong thư mục dự án). Lỗi chụp thì bỏ qua.
    MẶC ĐỊNH TẮT (không chụp ảnh nào); muốn bật lại để chẩn đoán lỗi: đặt biến môi trường RPA_SCREENSHOTS=1 (dòng set trong run_rpa_auto.bat)."""
    if os.environ.get("RPA_SCREENSHOTS", "0") != "1":
        return
    try:
        shot = Path(os.environ.get("MAILAI_SHOT_DIR") or BASE_DIR) / f"cap_nhat_thu_{incident_id}_{tag}.png"
        page.screenshot(path=str(shot), full_page=True)
        print(f"  Ảnh màn hình ({tag}): {shot}")
    except Exception:
        pass


_NKXL_RE = re.compile(r'_lblUserName">(.*?)</span>.*?_lblProcessDate">(.*?)</span>.*?_lblProcessContent">(.*?)</span>', re.S)


def parse_copy_nkxl(page_html: str) -> list[tuple[str, datetime.datetime | None, str]]:
    """HTML trang CopyIncidentProcess.aspx -> [(tài khoản, giờ ghi, nội dung NKXL)], mới nhất trước"""
    out = []
    for user, when, content in _NKXL_RE.findall(page_html or ""):
        text = _html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<br\s*/?>", "\n", content, flags=re.I))).strip()
        try:
            at = datetime.datetime.strptime(_html.unescape(when).strip(), "%d/%m/%Y %H:%M:%S")
        except ValueError:
            at = None
        out.append((_html.unescape(user).strip(), at, text))
    return out


_FETCH_TEXT_JS = """async (u) => {
    try { const r = await fetch(u, {credentials: 'same-origin'}); return r.ok ? await r.text() : null; }
    catch (e) { return null; }
}"""


def fetch_text(page, url: str) -> str | None:
    """GET 1 trang CCS bằng fetch TRONG trang đang mở (cùng phiên, trình duyệt tự xử lý chứng chỉ). page.request của
    Playwright lỗi 'unable to verify the first certificate' với ccs3 (thiếu chứng chỉ trung gian, log 19/11)."""
    try:
        return page.evaluate(_FETCH_TEXT_JS, url)
    except PlaywrightError:
        return None


def _nkxl_light(page, base_url: str, incident_id) -> list | None:
    """Nhật ký xử lý của ICD qua trang CopyIncidentProcess.aspx (~50 KB, CHỈ ĐỌC, 1 request – không dựng trang hồ sơ
    1,1 MB ~27s). Lỗi / không đọc được -> None (người gọi mở lại hồ sơ như cũ).
    Đọc bằng fetch trong trang (~0,2s); không được thì mở tab riêng (~5s) — page.request lỗi chứng chỉ ccs3 (19/11)."""
    url = f"{base_url}/Managements/Common/CopyIncidentProcess.aspx?Incident_Id={incident_id}"
    tail = lambda u: (u or "").split("?")[0].rsplit("/", 1)[-1] or "?"
    body = fetch_text(page, url)
    rows = parse_copy_nkxl(body or "")
    if rows:
        return rows
    why = ("fetch trong trang lỗi" if body is None else
           f"fetch {len(body)} ký tự, {'có' if 'lblProcessContent' in body else 'không có'} ô NKXL")
    tab = None
    try:
        tab = page.context.new_page()
        tab.goto(url, wait_until="domcontentloaded", timeout=30000)
        html = tab.content()
        rows = parse_copy_nkxl(html)
        if rows:
            print(f"  (Trang Copy ICD: {why}; mở tab riêng thì được)")
            return rows
        why += f"; tab: {len(html)} ký tự, về trang {tail(tab.url)}"
    except PlaywrightError as exc:
        why += f"; tab lỗi {str(exc).splitlines()[0][:80]}"
    finally:
        if tab:
            try:
                tab.close()
            except PlaywrightError:
                pass
    print(f"  [CẢNH BÁO] Không đọc được trang Copy ICD {incident_id}: {why}")
    return None


def _log_entries(page) -> list[str]:
    """Nội dung các dòng trong khung 'Nhật ký xử lý' (mới nhất ở trên). Lấy MỌI dòng của bảng có cột 'Nội dung xử lý' (ô cuối
    mỗi dòng) — có dòng NKXL dài hiển thị không có số thứ tự (STT trống) nên không lọc theo STT. Không thấy bảng đó thì
    dùng cách cũ của feedback_review.py (dòng có STT là số, ô thứ 4)."""
    return page.evaluate(
        r"""
        () => {
            const th = Array.from(document.querySelectorAll('th')).find(t => /Nội dung xử lý/.test(t.textContent));
            const tbl = th ? th.closest('table') : null;
            if (tbl) {
                return Array.from(tbl.querySelectorAll('tr')).filter(tr => tr.querySelector('td'))
                    .map(tr => { const tds = tr.querySelectorAll('td'); return tds[tds.length - 1].textContent.trim(); });
            }
            return Array.from(document.querySelectorAll('table tr')).filter(tr => {
                const tds = tr.querySelectorAll('td');
                return tds.length >= 4 && /^\d+$/.test(tds[0].textContent.trim());
            }).map(tr => tr.querySelectorAll('td')[3].textContent.trim());
        }
        """
    )


def _confirm_if_asked(page, wait_ms: int = 6000) -> bool:
    """Sau "Ghi lại", CCS có thể hiện popup "Xác nhận thông tin" (thông tin đơn hàng) — có thì bấm "Xác nhận".
    get_by_role bỏ qua phần tử ẩn nên chỉ khớp khi popup thật sự đang hiện. Không hiện thì trả về False."""
    btn = page.get_by_role("button", name="Xác nhận", exact=True)
    for _ in range(max(1, wait_ms // 500)):
        if btn.count():
            btn.last.click(timeout=10000)
            page.wait_for_timeout(1500)
            return True
        page.wait_for_timeout(500)
    return False


def _verify_phones(page) -> int:
    """CCS chặn Ghi lại "Bạn chưa thực hiện Xác minh Số điện thoại": bấm "Xác minh giữ SĐT" cho MỌI số trong khung "Xác minh
    Thông tin Số điện thoại di động của Khách hàng" (đầu trang hồ sơ) — cách làm tay của NV (HuyLV 30/10). Hộp thoại xác nhận
    (nếu có) thì đồng ý. Trả về số nút đã bấm. Không ghi số điện thoại ra log."""
    name = "Xác minh giữ SĐT"
    loc = page.get_by_role("button", name=name, exact=True).or_(page.get_by_text(name, exact=True))
    accept = lambda d: d.accept()
    page.on("dialog", accept)
    clicked, idx = 0, 0
    try:
        # bấm xong 1 số thì CCS bỏ dòng đó khỏi khung (log 334: 2 số, chỉ bấm được số đầu) -> danh sách co lại:
        # dòng biến mất thì bấm tiếp nút ĐẦU còn lại, dòng còn nguyên thì sang nút kế tiếp; tối đa 10 lần
        while clicked < 10:
            buttons = [loc.nth(i) for i in range(loc.count())]
            buttons = [b for b in buttons if b.is_visible()]
            if idx >= len(buttons):
                break
            before = len(buttons)
            buttons[idx].click(timeout=10000)
            clicked += 1
            page.wait_for_timeout(1500)
            for label in ("Đồng ý", "Xác nhận", "OK", "Có", "Đóng"):      # popup xác nhận / báo kết quả của CCS
                pop = page.locator(".ui-dialog").get_by_role("button", name=label, exact=True)
                if pop.count() and pop.last.is_visible():
                    pop.last.click(timeout=5000)
                    page.wait_for_timeout(1000)
            page.wait_for_timeout(500)
            if sum(1 for i in range(loc.count()) if loc.nth(i).is_visible()) >= before:
                idx += 1
    finally:
        page.remove_listener("dialog", accept)
    return clicked


def precheck(page, base_url, customer_id, incident_id, main_mail_id, status_id, login_user=None,
             reuse_page=False, known_texts=None) -> dict:
    """Bước chỉ ĐỌC dùng TRƯỚC khi luồng chính làm bất cứ thay đổi nào trên CCS (tạo ICD liên kết/ICD phụ...):
    cho biết hồ sơ có đủ điều kiện để Cập nhật thư + đóng bằng 1 lần Ghi lại không. Trả về dict của _plan()
    ({"ok": True, ...} hoặc {"ok": False, "reason": ...}); truyền kết quả này vào cap_nhat_thu(plan=...)."""
    try:
        return _plan(page, base_url, customer_id, incident_id, main_mail_id, status_id, login_user,
                     reuse_page=reuse_page, known_texts=known_texts)
    except Exception as e:
        first_line = str(e).strip().splitlines()[0][:200] if str(e).strip() else type(e).__name__
        return {"ok": False, "reason": f"lỗi khi kiểm tra trước: {first_line}"}


def cap_nhat_thu(page, base_url: str, customer_id: str, incident_id: str, main_mail_id: str | None,
                 status_id: int, status_code: str, dry_run: bool, login_user: str | None = None,
                 plan: dict | None = None) -> dict:
    """Chạy luồng Cập nhật thư cho 1 hồ sơ — GỒM CẢ lần Ghi lại DUY NHẤT trên hồ sơ gốc (NKXL = nội dung thư +
    Trạng thái xử lý). Không thể tách thành 2 lần lưu: lần lưu trạng thái đã đóng/chuyển hồ sơ, lần thứ 2 bị
    CCS từ chối ("Vấn đề đã bị đóng hoặc chuyển cho nhân viên khác"). Trả về {"applied": ..., "reasoning": ...}:
      DRY_RUN_WOULD_CAP_NHAT_THU / CAP_NHAT_THU_OK / CAN_NV_XEM_NHIEU_THU / CAN_NV_XEM / CAP_NHAT_THU_LOI.
    Không bao giờ ném lỗi ra ngoài — lỗi ở bước này không được làm dừng việc xử lý các mail sau."""
    step = "đọc hồ sơ"
    extra = {}  # nội dung NKXL: "body" (đã che mật khẩu, để ghi log CSV) và "nkxl_raw" (bản gốc, chỉ để in khi chạy riêng)

    def res(applied: str, reasoning: str) -> dict:
        return {"applied": applied, "reasoning": reasoning, **extra}

    try:
        if plan is None:
            plan = _plan(page, base_url, customer_id, incident_id, main_mail_id, status_id, login_user)
        elif not (plan.get("page_ready") and _on_profile(page, incident_id)):
            # đã kiểm tra trước bằng precheck(); trang có thể đã đổi (tạo ICD liên kết/phụ, sang hồ sơ khác).
            # page_ready = người gọi chắc chắn từ sau precheck chưa thao tác gì trên trang -> dùng luôn, khỏi tải lại.
            if _on_profile(page, incident_id):
                # 19/11: vẫn đúng hồ sơ (vd vừa tạo ICD liên kết bằng popup) -> chỉ mở lại khung xử lý của ICD gốc (~1,5s)
                # thay vì tải lại cả trang (~27s trên máy chủ). Ô chọn thư không thấy thì _update_one_mail tự tải lại trang.
                try:
                    page.evaluate(f"OpenICDProcessDetail({incident_id})")
                    page.wait_for_timeout(1500)
                except PlaywrightError:
                    _open_profile(page, base_url, customer_id, incident_id)
            else:
                print(f"  (Mở lại hồ sơ trước khi cập nhật thư – trang đang ở {(page.url or '')[-90:]})")
                _open_profile(page, base_url, customer_id, incident_id)
        if not plan["ok"]:
            applied = "CAN_NV_XEM_NHIEU_THU" if plan.get("multi") else "CAN_NV_XEM"
            print(f"  [CẬP NHẬT THƯ - ĐỂ NV] {plan['reason']} — không cập nhật thư, không đóng hồ sơ.")
            return res(applied, plan["reason"])
        extra = {"body": redact_sensitive(plan["main_text"]), "nkxl_raw": plan["main_text"], "merged": plan.get("merged") or []}

        junk_desc = "".join(f" + thư {mid} ({subj})" for mid, subj in plan["junk"])
        main_desc = f"thư chính {plan['main']}" if plan["main_pending"] else f"thư chính {plan['main']} đã cập nhật trước đó"
        n_update = len(plan["junk"]) + (1 if plan["main_pending"] else 0)
        summary = (f"cập nhật {n_update} thư ({main_desc}{junk_desc}), "
                   f"NKXL {len(plan['main_text'])} ký tự, {status_action(status_code)}"
                   + "".join(f", yêu cầu khác {r['category']} (thư {r.get('_mail_id')})" for r in plan.get("extra_requests") or [])
                   + (f", rồi đóng trùng ICD của thư {', '.join(plan['merged'])}" if plan.get("merged") else ""))
        if dry_run:
            print(f"  [DRY_RUN] Sẽ {summary}.")
            return res("DRY_RUN_WOULD_CAP_NHAT_THU", f"Sẽ {summary}")

        for mid, _ in plan["junk"]:
            step = f"cập nhật thư {mid}"
            _update_one_mail(page, base_url, customer_id, incident_id, mid)
        if plan["main_pending"]:
            step = f"cập nhật thư chính {plan['main']}"
            _update_one_mail(page, base_url, customer_id, incident_id, plan["main"])
        elif plan["junk"]:
            _open_profile(page, base_url, customer_id, incident_id)  # trang có thể đã nạp lại sau thư rác

        lap("cập nhật thư")
        # 12/11: thư MỚI đến trong lúc xử lý (sau bước kiểm tra trước) -> không có trong kế hoạch, Ghi lại sẽ đóng/chuyển hồ sơ
        # mà sót thư đó (log 608: thư 72421491). Đọc lại danh sách ngay trước Ghi lại; còn thư thì KHÔNG Ghi lại.
        step = "đọc lại danh sách thư trước Ghi lại"
        new_mails = _unprocessed_mail_ids(page, wait_ms=NEW_MAIL_WAIT_MS)
        if new_mails:
            reason = (f"thư mới đến trong lúc xử lý ({', '.join(new_mails)}) — chưa Ghi lại, "
                      f"lượt sau xử lý lại cả hồ sơ")
            print(f"  [CẬP NHẬT THƯ - CHỜ] {reason}")
            return res("CAP_NHAT_THU_LOI", reason)
        step = "điền NKXL + chọn trạng thái + Ghi lại"
        entries_before = len(_log_entries(page))
        # mã nhãn ĐẦU NKXL (anh HuyLV 05/11): CCS chỉ thêm mã ở cuối, NKXL dài bị cắt mất cuối thì vẫn biết tool chọn nhãn nào
        head = f"[{status_code}] "
        if not plan["main_text"].startswith(head):
            plan["main_text"] = head + plan["main_text"]
        plan["main_text"] = fit_nkxl(plan["main_text"], plan.get("max_len"), mail_link(base_url, plan["main"], incident_id))   # đã thêm ghi chú (ICD hồ sơ khác...) -> cắt lại
        page.locator("#txtProcessContent").fill(plan["main_text"])
        # Đọc lại ô NKXL: phải chứa đúng nội dung thư (bỏ qua khác biệt khoảng trắng/xuống dòng) mới được Ghi lại.
        norm = lambda s: re.sub(r"\s+", " ", s).strip()
        typed = page.input_value("#txtProcessContent")
        if norm(typed) != norm(plan["main_text"]):
            reason = (f"nội dung trong ô NKXL ({len(typed)} ký tự) khác nội dung thư ({len(plan['main_text'])} ký tự) "
                      f"— không Ghi lại, NV kiểm tra hồ sơ")
            print(f"  [CẬP NHẬT THƯ - LỖI] {reason}")
            return res("CAP_NHAT_THU_LOI", reason)
        page.locator(STATUS_RADIO_SELECTOR.format(status_id)).check(timeout=10000)

        def save_once(tag):
            """bấm Ghi lại (+ Xác nhận nếu hỏi); CCS từ chối bằng hộp thoại "Xử lý lỗi vì: ..." -> trả về nguyên văn, lưu được -> None"""
            # id="btnSave" bị trùng nhiều nút trên trang — chọn theo value như apply_classification().
            _click(page.locator(SAVE_BUTTON_SELECTOR).first)
            if _confirm_if_asked(page):
                print("  (đã bấm Xác nhận ở popup 'Xác nhận thông tin')")
            try:
                page.wait_for_load_state("domcontentloaded", timeout=15000)  # Ghi lại có thể nạp lại trang
            except PlaywrightError:
                pass
            page.wait_for_timeout(4000)
            err = page.get_by_text(re.compile(r"Xử lý lỗi"))
            if not (err.count() and err.first.is_visible()):
                return None
            text = re.sub(r"\s+", " ", err.first.inner_text()).strip()[:200]
            _screenshot(page, incident_id, tag)   # chụp lúc hộp thoại lỗi còn mở -> file của lượt chạy
            try:
                page.get_by_role("button", name="Đóng", exact=True).last.click(timeout=3000)
            except PlaywrightError:
                pass
            return text

        step = "bấm Ghi lại"
        phone_resaved = False
        nkxl_before = _nkxl_light(page, base_url, incident_id)   # để sau Ghi lại chỉ xét dòng NKXL MỚI (1 request nhẹ)
        msg = save_once("ccs_tu_choi_ghi_lai")
        if msg and "xác minh số điện thoại" in msg.lower():
            step = "xác minh SĐT của KH"
            n_phone = _verify_phones(page)
            if n_phone:
                print(f"  [XÁC MINH SĐT] CCS yêu cầu xác minh SĐT -> đã bấm 'Xác minh giữ SĐT' cho {n_phone} số, Ghi lại lần nữa.")
                # bấm xác minh có thể làm mới khung xử lý: điền lại NKXL + trạng thái nếu bị mất rồi mới Ghi lại
                if norm(page.input_value("#txtProcessContent")) != norm(plan["main_text"]):
                    page.locator("#txtProcessContent").fill(plan["main_text"])
                    if norm(page.input_value("#txtProcessContent")) != norm(plan["main_text"]):
                        reason = "đã xác minh SĐT nhưng không điền lại được NKXL — không Ghi lại, NV kiểm tra hồ sơ"
                        print(f"  [CẬP NHẬT THƯ - LỖI] {reason}")
                        return res("CAP_NHAT_THU_LOI", reason)
                page.locator(STATUS_RADIO_SELECTOR.format(status_id)).check(timeout=10000)
                step = "Ghi lại sau khi xác minh SĐT"
                phone_resaved = True
                msg = save_once("ccs_tu_choi_sau_xac_minh_sdt")
            else:
                print("  [XÁC MINH SĐT] không thấy nút 'Xác minh giữ SĐT' trên trang hồ sơ.")
        if msg:
            reason = f"CCS từ chối khi Ghi lại: {msg} — NV kiểm tra hồ sơ"
            print(f"  [CẬP NHẬT THƯ - LỖI] {reason}")
            return res("CAP_NHAT_THU_LOI", reason)

        lap("Ghi lại")
        step = "kiểm tra sau khi Ghi lại"
        # 09/11: Ghi lại thường đã nạp lại trang hồ sơ -> nếu trang hiện tại đã có THÊM dòng Nhật ký (số dòng tăng, chỉ khi
        # <50 dòng) thì kiểm tra luôn trên trang này; không thì mở lại hồ sơ như cũ (log: mở lại tốn ~30s trên ccs3).
        try:
            # chỉ xét URL (hồ sơ vừa đóng có thể không còn ô NKXL nên không dùng _on_profile)
            fresh_page = (entries_before < 50 and f"Incident_Id={incident_id}" in (page.url or "")
                          and len(_log_entries(page)) > entries_before)
        except PlaywrightError:
            fresh_page = False
        subject = _header(plan["main_text"], "Tiêu đề")[:40]

        def last_code(text: str) -> str:
            parts = text.split()
            return re.sub(r"^[^\w]+|[^\w]+$", "", parts[-1], flags=re.UNICODE) if parts else ""

        def is_mine(e: str) -> bool:
            return last_code(e).lower() == status_code.lower() or bool(subject and norm(subject) in norm(e))

        saved = None
        if not fresh_page:
            # 19/11: sau Ghi lại trang hồ sơ không tự cập nhật Nhật ký (log: trước 2 / nay 2 dòng) -> đọc NKXL qua trang
            # CopyIncidentProcess (1 request) thay vì mở lại hồ sơ (~30s). Chỉ xét dòng CHƯA có lúc trước khi bấm Ghi lại
            # (dòng 'cập nhật thư' ghi trước đó không tính). Không đọc được / không khớp -> mở lại hồ sơ kiểm tra như cũ.
            # Đường nhanh bỏ bước đọc lại danh sách thư sau Ghi lại: thư đã đọc lại ngay TRƯỚC Ghi lại (12/11) và từng
            # thư đã báo cập nhật thành công.
            light = _nkxl_light(page, base_url, incident_id) if nkxl_before is not None else None
            old = set(nkxl_before or [])
            fresh = [c for row in (light or []) if row not in old for c in [row[2]]]
            saved = next((e for e in fresh if is_mine(e)), None)
            if saved is None:
                print(f"  (Mở lại hồ sơ để kiểm tra NKXL – trang Copy ICD: "
                      f"{'không đọc được' if light is None else f'{len(fresh)} dòng mới, chưa thấy dòng của tool'})")
                _open_profile(page, base_url, customer_id, incident_id)
        if saved is None:
            left = _unprocessed_mail_ids(page, wait_ms=3000)
            if left:
                reason = f"đã Ghi lại nhưng hồ sơ vẫn còn thư chưa xử lý ({', '.join(left)}) — NV kiểm tra, đóng tay"
                print(f"  [CẬP NHẬT THƯ - LỖI] {reason}")
                return res("CAP_NHAT_THU_LOI", reason)
            # Bằng chứng hồ sơ đã được ghi: trong các dòng MỚI của Nhật ký xử lý phải có dòng NKXL của mình — kết thúc bằng
            # mã trạng thái (CCS tự thêm mã vào cuối) hoặc chứa tiêu đề thư. Không chỉ xét dòng trên cùng: khi chuyển hồ sơ
            # sang work khác, hệ thống tự thêm dòng "Chia: ..." lên trên dòng NKXL. Nhật ký chỉ hiện 50 dòng cuối, đầy 50 thì
            # đếm số dòng không tăng được → xét 6 dòng trên cùng.
            entries = _log_entries(page)
            n_new = len(entries) - entries_before if entries_before < 50 else 6
            fresh = entries[:max(n_new, 0)]
            saved = next((e for e in fresh if is_mine(e)), None)
        else:
            entries = fresh
            print("  (Đã kiểm tra NKXL qua trang Copy ICD – không mở lại hồ sơ)")
        if saved is None:
            reason = (f"đã bấm Ghi lại nhưng Nhật ký xử lý chưa thấy dòng NKXL mới '{status_code}' "
                      f"(trước {entries_before} dòng, nay {len(entries)}; các dòng mới kết thúc bằng "
                      f"{[last_code(e) for e in fresh]}) — NV kiểm tra hồ sơ")
            print(f"  [CẬP NHẬT THƯ - LỖI] {reason}")
            _screenshot(page, incident_id, "nhat_ky_chua_khop")
            return res("CAP_NHAT_THU_LOI", reason)
        # Ghi lại lần 2 sau xác minh SĐT: CCS không gắn mã trạng thái cuối NKXL (đã xem 174506488, 174507397 ngày 20/11)
        if last_code(saved).lower() != status_code.lower() and not phone_resaved:
            summary += " | CHÚ Ý: dòng NKXL trong Nhật ký không kết thúc bằng mã trạng thái — NV đối chiếu"
        tag = "ĐÓNG HS" if status_action(status_code).startswith("đóng") else "CHUYỂN WORK"
        print(f"  [ĐÃ CẬP NHẬT THƯ + {tag}] {summary}")
        return res("CAP_NHAT_THU_OK", summary)
    except Exception as e:
        first_line = str(e).strip().splitlines()[0][:200] if str(e).strip() else type(e).__name__
        reason = f"lỗi ở bước {step}: {first_line} — NV kiểm tra hồ sơ, cập nhật thư/đóng tay nếu còn dở"
        print(f"  [CẬP NHẬT THƯ - LỖI] {reason}")
        _screenshot(page, incident_id, "loi")
        return res("CAP_NHAT_THU_LOI", reason)


def status_action(code: str) -> str:
    """Việc CCS làm khi Ghi lại với mã trạng thái này, theo categories.json:
    nhãn có Work và không đóng -> 'chuyển sang Work 59 – HT kỹ thuật (trạng thái HTKT)'; còn lại -> 'đóng hồ sơ (trạng thái KXL)'."""
    try:
        cats = json.loads((BASE_DIR / "categories.json").read_text(encoding="utf-8"))["categories"]
    except (OSError, ValueError, KeyError):
        cats = []
    c = next((c for c in cats if str(c.get("code", "")).lower() == str(code).lower()), None)
    if c and c.get("work_id") and not c.get("closes_ticket"):
        return f"chuyển sang Work {c['work_id']} – {c.get('name') or code} (trạng thái {code})"
    return f"đóng hồ sơ (trạng thái {code})"


def _status_id_by_code(code: str) -> int | None:
    """Mã trạng thái (GHPS, DXLMua...) → incident_status_id, từ categories.json (gồm cả các mã ngoài 19 nhãn)."""
    data = json.loads((BASE_DIR / "categories.json").read_text(encoding="utf-8"))
    for c in data["categories"]:
        if c["code"].lower() == code.lower():
            return c["incident_status_id"]
    extra = data.get("_unmapped_incident_status_ids_found_in_ccs", {})
    for k, v in extra.items():
        if k.lower() == code.lower() and isinstance(v, int):
            return v
    return None
