"""
Vòng xử lý hàng đợi "Xử lý mail" (Work 126) – chép từ rpa_process_queue.py của bản desktop (Desktop/Mail AI, 28/10/2026),
GIỮ NGUYÊN quy tắc nghiệp vụ (phân loại AI, ICD liên kết, ICD phụ, Cập nhật thư + đóng hồ sơ, chuyển NV, thử lại).
Khác desktop (bản web, task "Xử lý mail tự động" – THIET_KE_XU_LY_MAIL_AI.md):
  - cấu hình qua biến môi trường do web adapter đặt trước khi import (RPA_DRY_RUN, RPA_CONFIDENCE_THRESHOLD, ...);
  - file trạng thái / log nằm ở MAILAI_DATA_DIR (thư mục dữ liệu của nhóm), tách khỏi bản desktop;
  - chạy LIÊN TỤC: run_loop() đăng nhập 1 lần, mỗi N phút gọi run_pass() quét hàng đợi 1 vòng (thay Task Scheduler);
  - CHECKPOINT (Tạm dừng / Dừng của web) giữa các hồ sơ; ON_ITEM_DONE nhận kết quả từng hồ sơ (dòng '=>' + tab Tổng kết).
"""
import csv
import datetime
import io
import json
import os
import re
import sys
import time
import traceback
from pathlib import Path

# Ép UTF-8 cho stdout — cần thiết khi chạy qua cmd/redirect ra file log (mặc định dùng codepage cp1252
# của Windows, không encode được tiếng Việt có dấu). Chỉ bọc nếu chưa phải UTF-8 — tránh bọc 2 lần khi
# file này được import bởi script khác (vd feedback_review.py) đã tự bọc trước đó, vì bọc 2 lần làm
# TextIOWrapper cũ bị giải phóng và đóng luôn buffer bên dưới, gây lỗi "I/O operation on closed file".

from playwright.sync_api import sync_playwright
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from . import link_rules
from ._paths import DATA_DIR
from . import cap_nhat_thu as _cnt
from .cap_nhat_thu import CAP_NHAT_THU_ENABLED, cap_nhat_thu, precheck, _confirm_if_asked, _panel_mail_id, _screenshot
from .chuyen_nv import HANDOFF_USERS, pick_user, advance_user, hand_off
from .classify import classify_email, prompt_fingerprint
from .classify import pick_icd as classify_pick_icd
from . import subject_rules
from . import ho_so_khac
from . import nguoi_gui
from .redact import redact_sensitive

BASE_DIR = DATA_DIR
# Địa chỉ CCS, ưu tiên theo thứ tự (đổi được bằng biến môi trường RPA_CCS_URLS, cách nhau dấu phẩy).
# open_login_page() chọn địa chỉ vào được NHANH (địa chỉ đang bị đánh dấu chậm xếp cuối) và chốt vào CCS_BASE_URL;
# các hàm khác đọc biến này lúc chạy. Đang chạy mà địa chỉ hiện tại chậm liên tục -> switch_ccs_if_slow() đăng nhập lại
# sang địa chỉ khác giữa 2 hồ sơ.
CCS_BASE_URLS = [u.strip().rstrip("/") for u in os.environ.get(
    "RPA_CCS_URLS", "https://ccs3.bkav.com,https://ccs2.bkav.com,https://ccs.bkav.com").split(",") if u.strip()]
CCS_BASE_URL = CCS_BASE_URLS[0]
CCS_STATE_PATH = BASE_DIR / "ccs_host_state.json"     # địa chỉ đang dùng + địa chỉ bị đánh dấu chậm (dùng chung giữa các lượt)


def _env_num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return float(default)


CCS_FAST_SECONDS = _env_num("RPA_CCS_FAST_SECONDS", 10)       # mở trang đăng nhập dưới N giây = địa chỉ nhanh, dùng luôn
CCS_SLOW_GOTO_SECONDS = _env_num("RPA_CCS_SLOW_GOTO_SECONDS", 25)  # 1 lần mở trang quá N giây (hoặc hết giờ chờ) = 1 lần chậm
CCS_SLOW_STREAK = int(_env_num("RPA_CCS_SLOW_STREAK", 2))     # chậm liên tiếp N lần -> chuyển địa chỉ
CCS_SLOW_MINUTES = _env_num("RPA_CCS_SLOW_MINUTES", 30)       # địa chỉ chậm bị xếp cuối trong N phút
_ccs_slow_streak = 0
_ccs_switch_wanted = False


def _load_ccs_state() -> dict:
    try:
        data = json.loads(CCS_STATE_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("slow", {})
            return data
    except (OSError, ValueError):
        pass
    return {"slow": {}, "current": ""}


def _save_ccs_state(state: dict):
    try:
        tmp = CCS_STATE_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(CCS_STATE_PATH)
    except OSError:
        pass


def mark_ccs_slow(url: str, why: str):
    state = _load_ccs_state()
    state["slow"][url] = time.time() + CCS_SLOW_MINUTES * 60
    _save_ccs_state(state)
    print(f"  [CCS] {url} đang chậm ({why}) → xếp cuối trong {CCS_SLOW_MINUTES:.0f} phút tới.")


def _ccs_hosts_in_order() -> list:
    """Địa chỉ theo thứ tự ưu tiên; địa chỉ đang bị đánh dấu chậm (chưa hết hạn) đưa xuống cuối."""
    now = time.time()
    slow = {u for u, until in _load_ccs_state()["slow"].items() if float(until) > now}
    return [u for u in CCS_BASE_URLS if u not in slow] + [u for u in CCS_BASE_URLS if u in slow]
WORK_ID = 126  # "Xử lý mail CA" / "Xử lý mail TTKH"
DRY_RUN = os.environ.get("RPA_DRY_RUN", "1") != "0"
# Chỉ xử lý ĐÚNG 1 Incident trong hàng đợi (để thử chạy thật trên 1 hồ sơ mà không đụng các hồ sơ khác).
# Để trống = xử lý cả hàng đợi như bình thường.
ONLY_INCIDENT = os.environ.get("RPA_ONLY_INCIDENT", "").strip()


def _log_path() -> Path:
    """log ngày (chạy liên tục qua nửa đêm thì sang file ngày mới)"""
    return BASE_DIR / f"rpa_log_{datetime.date.today().isoformat()}.csv"


CHECKPOINT = None       # web: hàm kiểm tra Tạm dừng / Dừng (ném InterruptedError khi bấm Dừng)
ON_ITEM_DONE = None     # web: hàm(item, các dòng log của hồ sơ, loại 'item' | 'stuck') sau mỗi hồ sơ
ON_PASS_DONE = None     # web: hàm(số hồ sơ trong hàng đợi, số hồ sơ kẹt) sau mỗi vòng quét
CREDENTIALS = ("", "")  # web: (tài khoản, mật khẩu) CCS ở tab Cấu hình của task


class LoginFailed(RuntimeError):
    """Sai tài khoản / mật khẩu CCS: DỪNG hẳn (thử lại liên tục dễ bị khóa tài khoản)."""


def _checkpoint():
    if CHECKPOINT:
        CHECKPOINT()


def _item_done(item, rows, kind="item"):
    if ON_ITEM_DONE:
        try:
            ON_ITEM_DONE(item, list(rows), kind)
        except (InterruptedError, KeyboardInterrupt):
            raise
        except Exception as e:  # noqa: BLE001 – ghi tổng kết lỗi không được làm dừng việc xử lý
            print(f"  [!] Không ghi được kết quả hồ sơ: {e}")

# Bộ nhớ kết quả phân loại: mỗi (Incident, mail) chỉ gọi AI 1 lần. Task Scheduler chạy mỗi 5 phút nên mail
# chưa ai xử lý (bị bỏ qua vì confidence thấp, hoặc đang DRY_RUN) sẽ xuất hiện lại ở các lượt sau —
# không có bộ nhớ thì mỗi lượt lại tốn tiền AI cho đúng mail đó. Chỉ lưu kết quả phân loại, KHÔNG lưu
# nội dung mail. Kết quả hết hạn sau CLASSIFY_CACHE_DAYS ngày, hoặc ngay khi prompt/categories.json đổi.
CLASSIFY_CACHE_PATH = BASE_DIR / "classify_cache.json"
CLASSIFY_CACHE_DAYS = 14


def load_classify_cache() -> dict:
    try:
        return json.loads(CLASSIFY_CACHE_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def save_classify_cache(cache: dict):
    cutoff = (datetime.datetime.now() - datetime.timedelta(days=CLASSIFY_CACHE_DAYS)).isoformat()
    kept = {k: v for k, v in cache.items() if v.get("cached_at", "") >= cutoff}
    tmp_path = CLASSIFY_CACHE_PATH.with_suffix(".tmp")
    tmp_path.write_text(json.dumps(kept, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp_path.replace(CLASSIFY_CACHE_PATH)  # ghi file tạm rồi đổi tên: bị ngắt giữa chừng không hỏng cache


class IcdListUnreadable(Exception):
    """Không đọc được danh sách ICD của khách trên trang. Không được coi là 'khách không có ICD nào' —
    nếu đoán sai thì có thể bỏ lỡ ICD mua/gia hạn đang mở cần liên kết. Mail đó được bỏ qua cho NV."""


class LinkAssignFailed(IcdListUnreadable):
    """Không gán được ICD liên kết cho NV đang giữ ICD cũ (không thấy NV trong danh sách người xử lý). Dừng xử lý
    mail này (không tạo ICD không có người nhận, không đóng hồ sơ gốc) để NV xử lý tay."""


# Incident đã làm dở ở chế độ chạy thật (vd đã tạo ICD liên kết nhưng bước đóng hồ sơ thất bại): ghi vào file này để
# các lượt 5 phút sau BỎ QUA, không tạo thêm ICD trùng. NV xử lý tay xong thì xóa dòng tương ứng nếu muốn chạy lại.
MANUAL_INCIDENTS_PATH = BASE_DIR / "manual_incidents.txt"


# (bản web) hồ sơ trong hàng đợi nhưng do NGƯỜI KHÁC giữ: không đóng / không chuyển được -> desktop mở lại hồ sơ ở MỌI
# lượt (3 phút / lần). Nhớ lúc kiểm tra, bỏ qua NOT_MINE_MINUTES phút rồi mới xem lại (có thể đã được chuyển về tool).
NOT_MINE_PATH = BASE_DIR / "not_mine.json"
NOT_MINE_MINUTES = 60


def not_mine_since(incident_id: str):
    try:
        at = json.loads(NOT_MINE_PATH.read_text(encoding="utf-8")).get(str(incident_id))
        when = datetime.datetime.fromisoformat(at) if at else None
    except (OSError, ValueError, TypeError):
        return None
    return when if when and datetime.datetime.now() - when < datetime.timedelta(minutes=NOT_MINE_MINUTES) else None


def mark_not_mine(incident_id: str):
    try:
        data = json.loads(NOT_MINE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    cut = (datetime.datetime.now() - datetime.timedelta(days=2)).isoformat()
    data = {k: v for k, v in data.items() if v >= cut}
    data[str(incident_id)] = datetime.datetime.now().isoformat(timespec="seconds")
    try:
        NOT_MINE_PATH.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass


# ---- (bản web) ĐÓNG TRÙNG: hồ sơ nhiều thư, mỗi thư 1 ICD. Thư đã xử lý chung ở ICD-A -> ICD của thư đó đóng bằng KXL ----
DUP_CLOSE_CODE = "KXL"
DUP_WAIT_MAX = 5          # số lượt chờ thư mới của hồ sơ được xử lý trước khi báo NV đóng tay (~3 phút / lượt)
HANDLED_PATH = BASE_DIR / "handled_mails.json"      # {"mails": {mail_id: {icd, at}}, "dups": {icd_B: {icd, at}},
#                                                     "created": {"mail:Work:NV": {icd, at}} = ICD liên kết/phụ tool đã tạo}


def handled_state() -> dict:
    try:
        data = json.loads(HANDLED_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    cut = (datetime.datetime.now() - datetime.timedelta(days=14)).isoformat()
    return {k: {i: v for i, v in (data.get(k) or {}).items() if v.get("at", "") >= cut}
            for k in ("mails", "dups", "created")}


def _remember(kind: str, key, main_icd):
    data = handled_state()
    data[kind][str(key)] = {"icd": str(main_icd), "at": datetime.datetime.now().isoformat(timespec="seconds")}
    try:
        tmp = HANDLED_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(HANDLED_PATH)
    except OSError as e:
        print(f"  [CẢNH BÁO] Không ghi được {HANDLED_PATH.name}: {e}")


def close_duplicate(page, customer_id, dup_iid, main_iid, username, log_rows, item, dry) -> str:
    """Đóng ICD-B (thư của nó đã xử lý chung ở ICD-A) bằng KXL, NKXL 'Đã xử lý chung ở ICD A'. Người khác giữ -> không đụng."""
    row = {**item, "incident_id_target": str(dup_iid)}
    status_id = link_rules.status_id_for_code(DUP_CLOSE_CODE)
    try:
        goto_support_page(page, customer_id, dup_iid)
        open_incident_detail(page, dup_iid)
        owner = (_cnt._icd_handler(page, str(dup_iid)) or "").strip()
        if _cnt.CHECK_OWNER and owner and owner.lower() != username.lower():
            msg = f"ICD {dup_iid} (thư đã xử lý chung ở ICD {main_iid}) do '{owner}' giữ – không đóng trùng được, NV đóng tay"
            print(f"  [ĐÓNG TRÙNG - BỎ QUA] {msg}")
            log_rows.append({**row, "applied": "DONG_TRUNG_BO_QUA", "reasoning": msg})
            return "DONG_TRUNG_BO_QUA"
        note = f"Đã xử lý chung ở ICD {main_iid} (cùng khách, thư gửi kèm) – đóng trùng."
        if dry:
            print(f"  [DRY_RUN] Sẽ đóng trùng ICD {dup_iid} bằng {DUP_CLOSE_CODE}: {note}")
            log_rows.append({**row, "applied": "DRY_RUN_WOULD_DONG_TRUNG", "reasoning": f"sẽ đóng trùng ICD {dup_iid}"})
            return "DRY_RUN_WOULD_DONG_TRUNG"
        left = _cnt._unprocessed_mail_ids(page, wait_ms=2000)
        if left:
            # KH gửi thêm thư mới (có ICD riêng trong hàng đợi): CCS chỉ cho đóng khi hồ sơ hết thư chưa xử lý.
            # Chờ luồng chính xử lý thư đó rồi lượt sau đóng trùng; chờ quá DUP_WAIT_MAX lượt mới báo NV.
            n = bump_retry(f"dupwait:{dup_iid}")
            if n <= DUP_WAIT_MAX:
                msg = (f"ICD {dup_iid} chờ đóng trùng: hồ sơ còn thư chưa xử lý ({', '.join(left)}), "
                       f"đóng ở lượt sau ({n}/{DUP_WAIT_MAX})")
                print(f"  [ĐÓNG TRÙNG - CHỜ] {msg}")
                log_rows.append({**row, "applied": "DONG_TRUNG_CHO", "reasoning": msg})
                return "DONG_TRUNG_CHO"
            raise RuntimeError(f"ICD {dup_iid} còn thư chưa xử lý ({', '.join(left)}) sau {n - 1} lượt chờ")
        radio = page.locator(_cnt.STATUS_RADIO_SELECTOR.format(status_id))
        if status_id is None or radio.count() == 0:
            raise RuntimeError(f"không thấy ô trạng thái {DUP_CLOSE_CODE} ({status_id})")
        def save_once():
            """điền NKXL + trạng thái, Ghi lại; CCS từ chối -> đóng hộp thoại lỗi, trả về nguyên văn; lưu được -> None"""
            page.locator("#txtProcessContent").fill(note)
            radio.first.check(timeout=10000)
            _cnt._click(page.locator(_cnt.SAVE_BUTTON_SELECTOR).first)
            _confirm_if_asked(page, wait_ms=3000)
            page.wait_for_timeout(3000)
            err = page.get_by_text(re.compile(r"Xử lý lỗi"))
            if not (err.count() and err.first.is_visible()):
                return None
            text = re.sub(r"\s+", " ", err.first.inner_text()).strip()[:160]
            try:
                page.get_by_role("button", name="Đóng", exact=True).last.click(timeout=3000)
            except PlaywrightError:
                pass
            return text

        err_text = save_once()
        # giống luồng chính (cap_nhat_thu): KH chưa xác minh SĐT -> bấm 'Xác minh giữ SĐT' rồi Ghi lại lần nữa
        if err_text and "xác minh số điện thoại" in err_text.lower() and _cnt._verify_phones(page):
            print(f"  [XÁC MINH SĐT] đóng trùng ICD {dup_iid}: đã bấm 'Xác minh giữ SĐT', Ghi lại lần nữa.")
            err_text = save_once()
        if err_text:
            raise RuntimeError("CCS từ chối: " + err_text)
        _remember("dups", dup_iid, main_iid)
        clear_retry(f"dupwait:{dup_iid}")
        msg = f"Đã đóng trùng ICD {dup_iid} bằng {DUP_CLOSE_CODE} (thư đã xử lý chung ở ICD {main_iid})"
        print(f"  [ĐÃ ĐÓNG TRÙNG] {msg}")
        log_rows.append({**row, "applied": "DONG_TRUNG_OK", "reasoning": msg})
        return "DONG_TRUNG_OK"
    except (InterruptedError, KeyboardInterrupt):
        raise
    except Exception as e:  # noqa: BLE001 – đóng trùng lỗi không làm hỏng ICD chính đã đóng xong
        msg = f"đóng trùng ICD {dup_iid} lỗi: {str(e).splitlines()[0][:160] if str(e).strip() else type(e).__name__} – NV đóng tay"
        print(f"  [ĐÓNG TRÙNG - LỖI] {msg}")
        log_rows.append({**row, "applied": "DONG_TRUNG_LOI", "reasoning": msg})
        return "DONG_TRUNG_LOI"


def close_duplicates(page, customer_id, main_iid, mail_ids, icd_rows, username, log_rows, item, dry):
    """Sau khi đóng ICD-A (đã cập nhật cả thư khác): tìm ICD của từng thư khác trong Danh sách ICD của khách (ICD đang mở ở
    Work 126, mở ra xem link 'Mail KH gửi' trỏ đúng thư đó) rồi đóng trùng. Không thấy -> ghi log (lớp chặn ở hồ sơ kẹt)."""
    if not mail_ids:
        return
    if not dry:
        for mid in mail_ids:
            _remember("mails", mid, main_iid)
    want = {str(m) for m in mail_ids}
    for row in icd_rows:
        if not want:
            break
        iid = str(row["incident_id"])
        if iid == str(main_iid) or not row["is_open"] or str(row["work_id"]).strip() != str(WORK_ID):
            continue
        try:
            goto_support_page(page, customer_id, iid)
            open_incident_detail(page, iid)
            mid = get_mail_id_from_current_panel(page)
        except PlaywrightError:
            continue
        if mid and str(mid) in want:
            want.discard(str(mid))
            close_duplicate(page, customer_id, iid, main_iid, username, log_rows, item, dry)
    for mid in want:
        msg = f"không thấy ICD đang mở của thư {mid} trong Danh sách ICD – nếu có sẽ đóng trùng khi gặp là hồ sơ kẹt"
        print(f"  [ĐÓNG TRÙNG] {msg}")
        log_rows.append({**item, "incident_id_target": "", "applied": "DONG_TRUNG_KHONG_THAY", "reasoning": msg})


def load_manual_incidents() -> set:
    try:
        return set(MANUAL_INCIDENTS_PATH.read_text(encoding="utf-8").split())
    except FileNotFoundError:
        return set()


def mark_manual_incident(incident_id: str):
    try:
        with open(MANUAL_INCIDENTS_PATH, "a", encoding="utf-8") as f:
            f.write(f"{incident_id}\n")
    except OSError as e:
        print(f"  [CẢNH BÁO] Không ghi được {MANUAL_INCIDENTS_PATH.name}: {e}")


def unmark_manual_incident(incident_id: str):
    """Bỏ hồ sơ khỏi manual_incidents.txt (đã chuyển được cho NV)."""
    try:
        keep = [i for i in MANUAL_INCIDENTS_PATH.read_text(encoding="utf-8").split() if i != incident_id]
        MANUAL_INCIDENTS_PATH.write_text("".join(f"{i}\n" for i in keep), encoding="utf-8")
    except OSError as e:
        print(f"  [CẢNH BÁO] Không ghi được {MANUAL_INCIDENTS_PATH.name}: {e}")


# Đếm số lượt đã thử xử lý 1 hồ sơ mà gặp lỗi. Lỗi → các lượt 15 phút sau tự thử lại; quá MAX_RETRIES lần mà vẫn lỗi
# thì chuyển hồ sơ cho NV (RPA_HANDOFF_USERS) thay vì lặp mãi. Xóa khi hồ sơ xử lý được.
RETRY_PATH = BASE_DIR / "retry_state.json"
try:
    MAX_RETRIES = max(int(os.environ.get("RPA_MAX_RETRIES", "2")), 0)
except ValueError:
    MAX_RETRIES = 2


def _load_retry() -> dict:
    try:
        data = json.loads(RETRY_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_retry(data: dict):
    try:
        RETRY_PATH.write_text(json.dumps(data), encoding="utf-8")
    except OSError as e:
        print(f"  [CẢNH BÁO] Không ghi được {RETRY_PATH.name}: {e}")


def bump_retry(incident_id: str) -> int:
    """Ghi nhận thêm 1 lần lỗi cho hồ sơ; trả về tổng số lần lỗi (kể cả lần này)."""
    data = _load_retry()
    data[incident_id] = int(data.get(incident_id, 0)) + 1
    _save_retry(data)
    return data[incident_id]


def clear_retry(incident_id: str):
    data = _load_retry()
    if incident_id in data:
        del data[incident_id]
        _save_retry(data)


def playwright_error_summary(e: Exception) -> str:
    """Dòng đầu của lỗi Playwright + vài dòng đầu của 'Call log' — cho biết phần tử nào không thao tác
    được và vì sao (vd 'element is not visible', '<div> intercepts pointer events')."""
    lines = [ln.strip() for ln in str(e).strip().splitlines() if ln.strip()]
    if not lines:
        return type(e).__name__
    summary = lines[0]
    if "Call log:" in lines:
        details = [ln[:160] for ln in lines[lines.index("Call log:") + 1:][:4]]
        if details:
            summary += " | " + " | ".join(details)
    return summary


def error_location(e: Exception) -> str:
    """Hàm và dòng trong file này nơi lỗi xảy ra (frame cuối cùng thuộc rpa_process_queue.py)."""
    frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename.endswith("rpa_process_queue.py")]
    return f"{frames[-1].name}() dòng {frames[-1].lineno}" if frames else "không rõ"


# Ngưỡng an toàn cho chế độ tự động: chỉ THẬT SỰ Lưu khi AI đủ tự tin (confidence >= ngưỡng này).
# Yêu cầu có confidence THẤP HƠN ngưỡng sẽ được BỎ QUA HOÀN TOÀN (không đụng vào Incident/ICD nào) —
# tức là mail đó vẫn nằm nguyên trong hàng đợi "Chưa xử lý" như bình thường để NV tự xử lý thủ công,
# không có rủi ro gì thêm so với hiện tại. Chỉnh qua biến môi trường RPA_CONFIDENCE_THRESHOLD nếu cần.
CONFIDENCE_THRESHOLD = float(os.environ.get("RPA_CONFIDENCE_THRESHOLD", "0.8"))
# (bản web) ngưỡng RIÊNG từng nhãn {nhãn: 0.95} – nhãn hay sai / rủi ro cao đặt ngưỡng cao hơn; > 1 = nhãn này luôn để NV.
# Độ tin cậy AI tự chấm không lọc được ca AI sai mà vẫn rất chắc (8/10 ca bỏ sót có conf >= 0,95) -> siết theo nhãn.
try:
    LABEL_THRESHOLDS = {str(k): float(v) for k, v in json.loads(os.environ.get("RPA_LABEL_THRESHOLDS") or "{}").items()}
except (ValueError, AttributeError, TypeError):
    LABEL_THRESHOLDS = {}


# (bản web) CCS từ chối Ghi lại vì lý do thử lại vẫn y nguyên -> không thử lại (log desktop 21–28/10: 29 lần
# 'chưa thực hiện Xác minh Số điện thoại' bị thử lại rồi mới chuyển NV)
PERMANENT_ERROR_RE = re.compile(r"chưa thực hiện Xác minh Số điện thoại|Xác minh Số điện thoại|"
                                r"đã bị đóng hoặc chuyển cho nhân viên khác", re.IGNORECASE)


# CCS chặn Ghi lại vì KH chưa "Xác minh Số điện thoại" -> chuyển NV với lý do ngắn gọn. KHÔNG nhớ KH để chuyển thẳng các thư sau:
# NV thường xác minh ngay khi nhận hồ sơ đầu, thư sau của KH đó AI Ghi lại được (log 300: 172874436 bị chuyển thừa).
PHONE_BLOCK_REASON = "KH chưa xác minh SĐT trên CCS nên AI không Ghi lại được – NV xác minh SĐT rồi xử lý"


def threshold_for(category: str) -> float:
    return LABEL_THRESHOLDS.get(category, CONFIDENCE_THRESHOLD)

# True = chạy trình duyệt ẩn (không hiện cửa sổ) — dùng khi chạy nền/tự động theo lịch (Task Scheduler).
# False (mặc định) = hiện cửa sổ trình duyệt để quan sát khi chạy tay/kiểm tra.
HEADLESS = os.environ.get("RPA_HEADLESS", "0") == "1"
# ICD liên kết bản 2: tìm ICD ở hồ sơ khác – off / log (chỉ ghi "sẽ làm gì") / on
LINK_OTHER_PROFILES = (os.environ.get("RPA_LINK_OTHER_PROFILES") or "log").strip().lower()
# ICD liên kết theo NV gửi thư (19/11): off / log (chỉ ghi "sẽ nối vào ICD của NV gửi") / on
LINK_SENDER = (os.environ.get("RPA_LINK_SENDER") or "log").strip().lower()

# Work_Id dùng để tạo ICD liên kết khi đã có ICD mua mới/gia hạn cùng loại đang mở cho khách hàng
# (theo yêu cầu nghiệp vụ: không chuyển bình thường nữa, mà nối vào NV đang giữ ICD cũ).
LINK_WORK_ID = 136  # "Xử lý điện thoại CA tư vấn" (mặc định; từng nhãn có thể đặt Work khác trong link_rules.json)
# Trạng thái xử lý mặc định để đóng Incident GỐC (mail mới đến) khi đã tạo ICD liên kết thay vì phân loại bình thường.
DXLMUA_STATUS_ID = 372  # "DXLMua"

# QUY TẮC ICD LIÊN KẾT nằm trong link_rules.json (sửa ở tab "ICD liên kết" của giao diện, xem link_rules.py): nhãn nào áp dụng,
# từ khóa nhận diện ICD cũ (heuristic - cần kiểm chứng với dữ liệu thật), Work của ICD cũ được xét, Work tạo ICD liên kết,
# trạng thái đóng hồ sơ gốc (mặc định DXLMua; CongNoCA đóng bằng CongNoCA), cụm loại trừ ("thu hồi"), tiền tố tài khoản kho
# "Kho_..." (kho chung, không gán việc vào đó), bật/tắt kiểm tra MST. Không có file → mặc định giống hệt trước đây.
# Đọc 1 lần khi chạy (mỗi lượt Task Scheduler là 1 tiến trình mới nên sửa file có hiệu lực từ lượt kế tiếp).
RULES = link_rules.load_rules()
PURCHASE_FAMILY_CATEGORIES = {c for c, r in RULES["labels"].items() if r.get("enabled")}
EXCLUDE_DESC_KEYWORDS = RULES["exclude_keywords"]
POOL_HANDLER_PREFIX = RULES["pool_prefix"] or "kho_"


def link_close_status(category: str) -> tuple[int, str]:
    """(incident_status_id, mã) đóng Incident gốc khi nhãn này đi qua quy tắc liên kết. Mã cấu hình không có trong
    categories.json → dùng DXLMua (kèm cảnh báo) để không bỏ sót việc."""
    code = (RULES["labels"].get(category) or {}).get("close_status") or link_rules.DEFAULT_CLOSE_STATUS
    sid = link_rules.status_id_for_code(code)
    if sid is None:
        print(f"  [CẢNH BÁO] Trạng thái đóng '{code}' của nhãn {category} không có trong categories.json → dùng DXLMua.")
        return DXLMUA_STATUS_ID, "DXLMua"
    return sid, link_rules.code_for_status_id(sid) or code


def status_code_for(status_id, req: dict) -> str:
    """Mã trạng thái hiển thị / kiểm chứng trong NKXL cho hồ sơ gốc: nhãn của chính yêu cầu nếu đúng mã đó (như trước đây),
    nếu không (đóng bằng mã khác do quy tắc liên kết, vd DXLMua) thì tra theo categories.json"""
    if status_id == req.get("incident_status_id"):
        return req["category"]
    if status_id == DXLMUA_STATUS_ID:
        return "DXLMua"
    return link_rules.code_for_status_id(status_id) or req["category"]


def link_work_for(category: str) -> int:
    w = str((RULES["labels"].get(category) or {}).get("link_work_id") or "")
    return int(w) if w.isdigit() else LINK_WORK_ID


def load_ccs_credentials() -> tuple[str, str]:
    username, password = CREDENTIALS
    if not username or not password:
        raise LoginFailed("Chưa có tài khoản / mật khẩu CCS cho task (tab Cấu hình).")
    return username, password


def open_login_page(page) -> None:
    """Mở trang đăng nhập CCS, thử lần lượt từng địa chỉ trong CCS_BASE_URLS (ccs3 trước, ccs sau) và
    chốt địa chỉ đầu tiên vào được vào CCS_BASE_URL — mọi hàm khác dùng chung địa chỉ đó. Chỉ chuyển sang
    địa chỉ kế tiếp khi KHÔNG MỞ ĐƯỢC trang (mạng/DNS/timeout, lỗi HTTP, không có form đăng nhập). Việc
    đăng nhập chỉ làm 1 lần trên địa chỉ đã chọn, nên sai mật khẩu không bị thử lại ở địa chỉ thứ hai
    (tránh bị khóa tài khoản) và phiên đăng nhập (cookie) không bị lẫn giữa hai địa chỉ."""
    global CCS_BASE_URL, _ccs_slow_streak, _ccs_switch_wanted
    problems = []
    slow_ok = []            # (giây, địa chỉ) vào được nhưng chậm
    chosen = None
    for base_url in _ccs_hosts_in_order():
        t0 = time.monotonic()
        try:
            # domcontentloaded: chỉ cần có form đăng nhập, không chờ mọi hình/script tải xong (trang CCS
            # nạp rất nhiều tài nguyên, đường mạng chậm là dễ quá 30s dù trang đã dùng được).
            resp = page.goto(base_url, wait_until="domcontentloaded", timeout=20000)
            if resp is not None and not resp.ok:
                raise RuntimeError(f"HTTP {resp.status}")
            page.wait_for_selector("input[type=password]", timeout=10000)
        except (PlaywrightTimeoutError, PlaywrightError, RuntimeError) as e:
            detail = str(e) if isinstance(e, RuntimeError) else playwright_error_summary(e)
            problems.append(f"{base_url} → {detail}")
            continue
        took = time.monotonic() - t0
        if took <= CCS_FAST_SECONDS:
            chosen = base_url
            break
        # Vào được nhưng chậm: ghi nhận, thử địa chỉ kế tiếp xem có nhanh hơn không
        slow_ok.append((took, base_url))
        mark_ccs_slow(base_url, f"mở trang đăng nhập mất {took:.0f} giây")
    if chosen is None and slow_ok:
        took, chosen = min(slow_ok)
        if page.url.rstrip("/") != chosen and not page.url.startswith(chosen):
            page.goto(chosen, wait_until="domcontentloaded", timeout=30000)
            page.wait_for_selector("input[type=password]", timeout=15000)
        problems.append(f"mọi địa chỉ đều chậm, chọn địa chỉ nhanh nhất ({took:.0f} giây)")
    if chosen is None:
        raise RuntimeError("Không vào được CCS ở mọi địa chỉ: " + " ; ".join(problems))
    CCS_BASE_URL = chosen
    _ccs_slow_streak, _ccs_switch_wanted = 0, False
    state = _load_ccs_state()
    state["current"] = chosen
    _save_ccs_state(state)
    if problems:
        print(f"  [CCS] {'; '.join(problems)} — dùng {chosen}.")
    else:
        print(f"  [CCS] Dùng {chosen}")


def _note_ccs_speed(seconds, failed: bool = False):
    """Ghi nhận tốc độ 1 lần mở trang CCS. Chậm / lỗi liên tiếp CCS_SLOW_STREAK lần -> đánh dấu địa chỉ chậm và xin chuyển."""
    global _ccs_slow_streak, _ccs_switch_wanted
    if failed or seconds > CCS_SLOW_GOTO_SECONDS:
        _ccs_slow_streak += 1
    elif seconds < CCS_FAST_SECONDS:
        _ccs_slow_streak = 0
    if _ccs_slow_streak >= CCS_SLOW_STREAK and not _ccs_switch_wanted:
        _ccs_switch_wanted = True
        mark_ccs_slow(CCS_BASE_URL, f"{_ccs_slow_streak} lần mở trang liên tiếp chậm/hết giờ chờ")


def switch_ccs_if_slow(page, username: str, password: str) -> None:
    """Gọi GIỮA 2 hồ sơ: địa chỉ CCS hiện tại chậm liên tục và còn địa chỉ khác chưa bị đánh dấu chậm -> đăng nhập lại
    sang địa chỉ đó (xóa cookie để trang đăng nhập hiện ra ở mọi địa chỉ)."""
    global _ccs_switch_wanted, _ccs_slow_streak
    if not _ccs_switch_wanted:
        return
    _ccs_switch_wanted, _ccs_slow_streak = False, 0
    old = CCS_BASE_URL
    if _ccs_hosts_in_order()[0] == old:
        print(f"  [CCS] {old} chậm nhưng các địa chỉ khác cũng đang chậm — giữ nguyên.")
        return
    print(f"  [CCS] {old} chậm liên tục → đăng nhập lại sang địa chỉ khác...")
    page.context.clear_cookies()
    login(page, username, password)
    if CCS_BASE_URL != old:
        print(f"  [CCS] Đã chuyển {old} → {CCS_BASE_URL}.")


def login(page, username: str, password: str):
    open_login_page(page)
    # Trang đăng nhập CCS: 2 textbox (Tên đăng nhập/Mật khẩu, không có id ổn định khi khảo sát),
    # nút đăng nhập là 1 <image> (input type=image hoặc <img> trong link) — thử vài cách bấm.
    inputs = page.query_selector_all("input[type=text], input[type=password]")
    if len(inputs) >= 2:
        inputs[0].fill(username)
        inputs[1].fill(password)
    else:
        raise RuntimeError("Không tìm thấy form đăng nhập đúng như kỳ vọng — kiểm tra lại giao diện CCS.")

    for selector in ["input[type=image]", "img[alt*='ăng nhập']", "text=Đăng nhập"]:
        el = page.query_selector(selector)
        if el:
            el.click()
            break
    else:
        raise RuntimeError("Không tìm thấy nút Đăng nhập — kiểm tra lại giao diện CCS.")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(2000)

    if page.query_selector("input[type=password]"):
        raise LoginFailed(f"Vẫn ở trang đăng nhập sau khi bấm Đăng nhập bằng {username} — kiểm tra tài khoản / mật khẩu CCS ở tab Cấu hình")


def safe_goto(page, url: str, timeout: int = 45000, attempts: int = 2):
    """page.goto chỉ chờ domcontentloaded (không chờ sự kiện 'load'), thử lại 1 lần nếu timeout.

    CCS có nhiều tài nguyên/polling treo nên sự kiện 'load' hay không bắn trong 30s dù trang đã dùng được —
    nguyên nhân của hàng loạt lỗi 'Page.goto: Timeout 30000ms exceeded ... waiting until "load"'."""
    for attempt in range(1, attempts + 1):
        t0 = time.monotonic()
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            _note_ccs_speed(time.monotonic() - t0)
            return resp
        except PlaywrightError as e:  # gồm cả TimeoutError lẫn lỗi mạng net::ERR_CONNECTION_TIMED_OUT/RESET...
            _note_ccs_speed(time.monotonic() - t0, failed=True)
            if attempt == attempts:
                raise
            print(f"  [CẢNH BÁO] goto lỗi ({str(e).splitlines()[0][:90]}), thử lại lần {attempt + 1}...")
            page.wait_for_timeout(3000)


RELOGIN_MINUTES = 30


def get_queue_items(page) -> list[dict]:
    """Trả về danh sách {customer_id, incident_id} từ hàng đợi Work_Id=126, lọc Chưa xử lý."""
    safe_goto(page, f"{CCS_BASE_URL}/Managements/MasterPage/ListVer2.aspx?Work_Id={WORK_ID}&F=203")
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(2000)
    # Radio "Chưa xử lý" (P) — chọn để chỉ lấy việc chưa xử lý, không lấy "Trong ngày" mặc định.
    chua_xu_ly = page.query_selector("input[type=radio][value='P']")
    if not chua_xu_ly:
        # không phải trang hàng đợi (phiên CCS hết hạn -> trang đăng nhập / trang lỗi): KHÔNG coi là hàng đợi trống
        # (log 313: từ 12:36 báo "0 hồ sơ" mỗi vòng) -> báo lỗi để vòng sau đăng nhập lại
        title = (page.title() or "").strip()[:60]
        raise RuntimeError(f"không mở được trang hàng đợi Work {WORK_ID} (không thấy mục 'Chưa xử lý'"
                           f"{', trang: ' + title if title else ''}) – có thể phiên CCS đã hết hạn")
    if chua_xu_ly:
        try:
            chua_xu_ly.check(timeout=10000)
        except PlaywrightTimeoutError:
            chua_xu_ly.evaluate("e => e.click()")  # trang đang bận render → click bằng JS, bỏ qua chờ 'stable'
        page.wait_for_timeout(2000)

    items = page.evaluate(
        """
        () => {
            const spans = Array.from(document.querySelectorAll('[onclick*="OpenPopupSuport"]'));
            const seen = new Set();
            const out = [];
            for (const s of spans) {
                const m = s.getAttribute('onclick').match(/OpenPopupSuport\\((\\d+),(\\d+),/);
                if (m) {
                    const key = m[1] + ':' + m[2];
                    if (!seen.has(key)) {
                        seen.add(key);
                        out.push({customer_id: m[1], incident_id: m[2]});
                    }
                }
            }
            return out;
        }
        """
    )
    return items


def get_stuck_items(page, known_ids: set) -> list[dict]:
    """Hồ sơ KẸT: thư đã được 'Cập nhật thư' (nên KHÔNG còn ở mục 'Chưa xử lý') nhưng hồ sơ vẫn MỞ — chỉ thấy ở mục
    'Trong ngày'. Cơ chế thử lại / chuyển NV dựa trên mục 'Chưa xử lý' không nhìn thấy chúng. Gọi khi trang đang ở danh sách
    hàng đợi (ngay sau get_queue_items). Trả về các hồ sơ có ở 'Trong ngày' mà không có trong known_ids."""
    from .chuyen_nv import select_scope
    if not select_scope(page, "today"):
        print("  [CẢNH BÁO] Không chọn được mục 'Trong ngày' — bỏ qua bước quét hồ sơ kẹt.")
        return []
    items = page.evaluate(
        r"""
        () => {
            const seen = new Set(), out = [];
            for (const s of document.querySelectorAll('[onclick*="OpenPopupSuport"]')) {
                const m = s.getAttribute('onclick').match(/OpenPopupSuport\((\d+),(\d+),/);
                if (m && !seen.has(m[2])) { seen.add(m[2]); out.push({customer_id: m[1], incident_id: m[2]}); }
            }
            return out;
        }
        """
    )
    return [it for it in items if it["incident_id"] not in known_ids]


def get_mail_content(page, mail_id: str) -> dict:
    """Đọc nội dung mail thô qua MailContent.aspx. Trả về subject/body."""
    mail_page = page.context.new_page()
    try:
        safe_goto(mail_page, f"{CCS_BASE_URL}/Managements/Mail/MailContent.aspx?Mail_Id={mail_id}")
        text = mail_page.inner_text("body")
    finally:
        mail_page.close()  # đóng tab dù có lỗi — giờ lỗi 1 mail không dừng cả lượt nên tab thừa sẽ dồn lại

    subject_match = re.search(r"Tiêu đề:\s*(.+)", text)
    subject = subject_match.group(1).strip() if subject_match else ""

    # Nội dung nằm sau dòng "Ngày gửi: ..." và trước nút "Đóng" ở cuối trang.
    lines = text.splitlines()
    ngay_gui_idx = next((i for i, l in enumerate(lines) if l.strip().startswith("Ngày gửi:")), None)
    if ngay_gui_idx is not None:
        body_lines = lines[ngay_gui_idx + 1:]
        if body_lines and body_lines[-1].strip() == "Đóng":
            body_lines = body_lines[:-1]
        body = "\n".join(body_lines).strip()
    else:
        body = text.strip()
    # Người gửi ("Gửi từ: Tên [email]") – để tìm ICD ở hồ sơ khác theo email (ICD liên kết bản 2)
    sender_line = (re.search(r"Gửi từ:\s*(.+)", text) or [None, ""])[1]
    sender_email = (re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", sender_line) or [""])[0].lower()
    # Che mật khẩu/OTP/PIN ngay tại đây: mọi nơi dùng mail (gửi AI, ghi log) chỉ thấy bản đã che.
    # "raw" = bản GỐC chưa che (cho NKXL, như read_mail_text) – người gọi pop ra ngay, KHÔNG để lọt vào log/AI
    return {"subject": redact_sensitive(subject), "body": redact_sensitive(body), "sender": sender_email,
            "sender_name": sender_line.split("[")[0].strip(), "raw": _cnt.clean_mail_text(text)}


def support_url(customer_id, incident_id) -> str:
    """Link trang hồ sơ KH Support.aspx của 1 incident (in vào log để NV bấm mở kiểm tra)."""
    return (f"{CCS_BASE_URL}/Managements/MasterPage/Support.aspx"
            f"?Customer_Id={customer_id}&Incident_Id={incident_id}&Work_Id={WORK_ID}")


def goto_support_page(page, customer_id: str, incident_id: str):
    """Mở (hoặc mở lại) trang hồ sơ KH Support.aspx cho 1 incident cụ thể."""
    safe_goto(page, support_url(customer_id, incident_id))
    page.wait_for_load_state("domcontentloaded")
    page.wait_for_timeout(2000)


def open_incident_detail(page, incident_id: str):
    """Mở rộng khung 'Xử lý vấn đề' + 'Mail KH gửi' cho 1 ICD cụ thể trên trang Support.aspx đang mở."""
    page.evaluate(f"OpenICDProcessDetail({incident_id})")
    page.wait_for_timeout(2000)


def get_mail_id_from_current_panel(page) -> str | None:
    """Lấy Mail_Id từ link 'Mail KH gửi' trong khung vừa mở bằng open_incident_detail()."""
    return page.evaluate(
        """
        () => {
            const links = Array.from(document.querySelectorAll('a[onclick*="PopupMailLink1"]'));
            if (!links.length) return null;
            const m = links[links.length - 1].getAttribute('onclick').match(/PopupMailLink1\\((\\d+)\\)/);
            return m ? m[1] : null;
        }
        """
    )


def get_known_incident_ids(page) -> set[str]:
    return set(
        page.evaluate(
            """
            () => Array.from(document.querySelectorAll('[onclick*="OpenICDProcessDetail"]'))
                .map(e => (e.getAttribute('onclick').match(/OpenICDProcessDetail\\((\\d+)\\)/) || [])[1])
                .filter(Boolean)
            """
        )
    )


def close_create_icd_popup_if_open(page):
    """Popup 'Tạo ICD' không phải lúc nào cũng tự đóng ngay sau khi bấm Lưu (AJAX cần thời gian) —
    đợi nó biến mất, nếu vẫn còn thì chủ động đóng để không chặn thao tác tiếp theo."""
    dialog = page.query_selector(".ui-dialog:has(#btnSaveUCCreateICD)")
    if not dialog:
        return
    for _ in range(10):  # đợi tối đa ~5s cho AJAX Lưu xử lý xong và popup tự đóng
        page.wait_for_timeout(500)
        dialog = page.query_selector(".ui-dialog:has(#btnSaveUCCreateICD)")
        if not dialog or not dialog.is_visible():
            return
    print("  [LƯU Ý] Popup 'Tạo ICD' không tự đóng sau khi Lưu — chủ động đóng.")
    close_btn = page.query_selector(".ui-dialog:has(#btnSaveUCCreateICD) .ui-dialog-titlebar-close")
    if close_btn:
        close_btn.click()
        page.wait_for_timeout(1000)


def _icd_rows_or_none(page) -> list | None:
    try:
        return get_all_icd_rows(page)
    except IcdListUnreadable:
        return None


def _all_icd_ids(page, rows=None) -> set[str]:
    rows = rows if rows is not None else _icd_rows_or_none(page)
    return {str(r["incident_id"]) for r in rows} if rows is not None else get_known_incident_ids(page)


def _created_key(mail_id, work_id, category="") -> str:
    return f"{mail_id}:{work_id}:{category}"


def find_created_icd(rows, mail_id, work_id, handler="", category="") -> tuple[str | None, str]:
    """ICD liên kết / ICD phụ CHO THƯ NÀY đã tạo ở lần làm dở trước (hồ sơ kẹt, mất mạng, server khởi động lại) ->
    (mã ICD đang mở | "" = đã tạo nhưng không thấy đang mở | None = chưa tạo, lý do). Dấu hiệu: ICD đang mở cùng Work
    (+ cùng NV với ICD liên kết) có 'Mail_Id=<mã thư>' trong mô tả, hoặc sổ 'created' của tool theo (thư, Work, nhãn) –
    sổ không theo NV: lần làm lại AI / người gửi có thể chọn NV khác cho cùng yêu cầu, vẫn không được tạo thêm."""
    if not mail_id:
        return None, ""
    pat = re.compile(rf"Mail_Id={re.escape(str(mail_id))}(?!\d)")
    for r in rows or []:
        if (r["is_open"] and str(r["work_id"]).strip() == str(work_id) and pat.search(r["description"] or "")
                and (not handler or r["handler"].strip().lower() == str(handler).strip().lower())):
            return str(r["incident_id"]), "mô tả ICD có mã thư"
    hit = handled_state()["created"].get(_created_key(mail_id, work_id, category))
    if hit:
        open_ids = {str(r["incident_id"]) for r in rows or [] if r["is_open"]}
        return (hit["icd"] if hit.get("icd") in open_ids else ""), f"sổ tool ghi đã tạo lúc {hit['at'][11:16]}"
    return None, ""


def create_additional_icd(page, description: str, work_id, customer_id=None, incident_id=None,
                          mail_id=None, category="") -> str | None:
    """Bấm 'Tạo ICD', điền mô tả, chọn Work xử lý (theo work_id của nhãn AI chọn), để TRỐNG người
    xử lý (NV phụ trách sẽ tự nhận việc qua hàng đợi chung), rồi Lưu. Trả về Incident_Id mới tạo
    (hoặc None nếu không xác định được). PHẢI gọi hàm này TRƯỚC khi apply_classification() cho ICD
    gốc — vì Lưu trạng thái xử lý sẽ điều hướng rời khỏi trang hồ sơ KH.
    Trả về "" khi CCS báo 'Tạo vấn đề mới thành công' mà không đọc được mã ICD mới (ICD đã có, chỉ không gán được trạng thái).
    So mã ICD trên view 'Tất cả ICD': view mặc định 'ICD theo Work công việc' không hiện ICD mới ở Work khác (log 307)."""
    all_ids = lambda: _all_icd_ids(page)
    rows = _icd_rows_or_none(page)
    before_ids = _all_icd_ids(page, rows)
    old, why = find_created_icd(rows, mail_id, work_id, category=category)
    if old is not None:
        print(f"  [ICD PHỤ ĐÃ CÓ] ICD {old or '(đã đóng / không thấy)'} Work {work_id} của thư {mail_id} tạo ở lần làm dở "
              f"trước ({why}) — không tạo lại")
        return old

    btn_open = page.query_selector("#btnOpenPopupCreateNewICD")
    if not btn_open:
        print("  [CẢNH BÁO] Không tìm thấy nút 'Tạo ICD' — không tạo được ICD phụ.")
        return None
    btn_open.click()
    page.wait_for_timeout(1000)

    textarea = page.query_selector("#txtDesctiption, textarea[name*='txtDesctiption']")
    if textarea:
        max_len = textarea.get_attribute("maxlength")
        if max_len and max_len.isdigit() and 0 < int(max_len) < len(description):
            description = description[:max(int(max_len) - 12, 1)] + " …[đã cắt]"
        textarea.fill(description)

    if work_id is not None:
        work_set = page.evaluate(
            """
            (workId) => {
                const sel = document.getElementById('ddlwork');
                if (!sel) return false;
                sel.value = String(workId);
                sel.dispatchEvent(new Event('change', {bubbles: true}));
                if (window.jQuery) jQuery(sel).trigger('chosen:updated');
                return sel.value === String(workId);
            }
            """,
            work_id,
        )
        if not work_set:
            print(f"  [CẢNH BÁO] Không set được work xử lý = {work_id} khi tạo ICD phụ.")

    # Luôn để TRỐNG người xử lý (value="0" = "---Chọn nhân viên---") — kể cả khi popup còn nhớ lựa
    # chọn từ lần trước — để NV phụ trách tự nhận việc qua hàng đợi chung, không gán cứng.
    page.evaluate(
        """
        () => {
            const sel = document.getElementById('ddlUserProcess');
            if (!sel) return;
            sel.value = '0';
            sel.dispatchEvent(new Event('change', {bubbles: true}));
            if (window.jQuery) jQuery(sel).trigger('chosen:updated');
        }
        """
    )

    btn_save = page.query_selector("#btnSaveUCCreateICD")
    if not btn_save:
        print("  [CẢNH BÁO] Không tìm thấy nút Lưu ICD mới — không tạo được ICD phụ.")
        return None
    btn_save.click()
    page.wait_for_timeout(2000)
    saved_ok = bool(page.get_by_text("Tạo vấn đề mới thành công").count())
    # popup còn mở sau Lưu: ghi lại chữ trong popup (thông báo kiểm tra dữ liệu của CCS nếu có) + chụp màn hình để tìm nguyên nhân
    dialog = page.query_selector(".ui-dialog:has(#btnSaveUCCreateICD)")
    if dialog and dialog.is_visible():
        page.wait_for_timeout(3000)
        dialog = page.query_selector(".ui-dialog:has(#btnSaveUCCreateICD)")
        saved_ok = saved_ok or bool(page.get_by_text("Tạo vấn đề mới thành công").count())
        if dialog and dialog.is_visible() and not saved_ok:
            msg = " ".join(line.strip() for line in (dialog.inner_text() or "").splitlines()
                           if re.search(r"vui lòng|bắt buộc|lỗi|không được|chưa", line, re.IGNORECASE))[:300]
            print(f"  [POPUP TẠO ICD] vẫn mở sau Lưu{': ' + msg if msg else ' (không có thông báo lỗi)'}")
            _screenshot(page, incident_id or "icd", "tao_icd_phu_chua_dong")
    close_create_icd_popup_if_open(page)

    after_ids = all_ids()
    if not (after_ids - before_ids) and customer_id and incident_id:
        # danh sách ICD trên trang có thể chưa làm mới sau khi Lưu bằng AJAX -> mở lại trang hồ sơ rồi đọc lại
        goto_support_page(page, customer_id, incident_id)
        after_ids = all_ids()
    if customer_id and incident_id:
        open_incident_detail(page, incident_id)       # luồng sau làm việc trên khung của hồ sơ gốc
    new_ids = after_ids - before_ids
    if not new_ids:
        if saved_ok:
            print("  [ĐÃ TẠO ICD PHỤ] CCS báo 'Tạo vấn đề mới thành công' nhưng không đọc được mã ICD mới — "
                  "chưa gán trạng thái cho ICD đó (ICD đã nằm ở hàng đợi Work của nhãn).")
            if mail_id:
                _remember("created", _created_key(mail_id, work_id, category), "")
            return ""
        print("  [CẢNH BÁO] Đã bấm Lưu ICD mới nhưng không phát hiện Incident_Id mới — kiểm tra thủ công.")
        return None
    new_id = sorted(new_ids)[-1]  # ICD mới tạo thường có Incident_Id lớn nhất
    if mail_id:
        _remember("created", _created_key(mail_id, work_id, category), new_id)
    return new_id


_ICD_ROWS_JS = """
    () => {
        const rows = Array.from(document.querySelectorAll('table tr'))
            .filter(tr => tr.querySelector('img[src*="IcondDTK"]'));
        return rows.map(tr => {
            const radio = tr.querySelector('input.rbSelectedICD');
            const img = tr.querySelector('img[src*="IcondDTK"]');
            const tds = Array.from(tr.querySelectorAll('td')).map(td => td.textContent.trim());
            return {
                incident_id: radio ? radio.dataset.icd : null,
                is_open: img.src.includes('unlock'),
                description: tds[1] || '',
                handler: tds[4] || '',
                work_id: tds[5] || '',
            };
        }).filter(r => r.incident_id);
    }
"""


def get_all_icd_rows(page) -> list[dict]:
    """Chuyển sang view 'Tất cả ICD' và đọc toàn bộ danh sách ICD của khách hàng hiện tại.
    Trả về list {incident_id, is_open, description, handler, work_id}.
    Raise IcdListUnreadable nếu không đọc được (KHÔNG trả về danh sách rỗng để người gọi hiểu nhầm là
    'khách không có ICD nào')."""
    all_radio = page.query_selector("#rbTypeLoadListICDAll")
    if not all_radio:
        raise IcdListUnreadable("không thấy radio 'Tất cả ICD' trên trang hồ sơ khách")

    try:
        all_radio.check(timeout=10000)
    except PlaywrightTimeoutError:
        # Radio có trong trang nhưng không bấm được theo kiểu người dùng (ẩn, bị popup che...). Đây chỉ là
        # THAO TÁC ĐỌC nên bấm bằng JS (bỏ qua kiểm tra hiển thị) là chấp nhận được — handler của trang
        # vẫn chạy để nạp danh sách. (Các thao tác GHI như chọn Trạng thái xử lý/Lưu thì KHÔNG làm vậy.)
        page.evaluate("document.getElementById('rbTypeLoadListICDAll').click()")

    # Danh sách nạp bằng AJAX, khách có nhiều ICD thì lâu hơn 2s: đợi đến khi số dòng ổn định.
    rows, last_count, stable = [], -1, 0
    for _ in range(12):
        page.wait_for_timeout(700)
        rows = page.evaluate(_ICD_ROWS_JS)
        stable = stable + 1 if rows and len(rows) == last_count else 0
        last_count = len(rows)
        if stable >= 2:
            break

    if not rows:
        # Ít nhất phải thấy chính Incident đang xử lý — rỗng nghĩa là danh sách chưa nạp được.
        raise IcdListUnreadable("danh sách ICD rỗng sau khi chuyển sang 'Tất cả ICD'")
    return rows


_MST_RE = re.compile(r"(?<!\d)(\d{10})(?:-\d{3})?(?!\d)")


def extract_msts(text: str) -> set:
    """Các dãy 10 chữ số (MST, kể cả dạng 0110740430-001) trong văn bản — dùng để đối chiếu mail với ICD cũ."""
    return set(_MST_RE.findall(text or ""))


def find_related_open_icd(rows: list[dict], category: str, exclude_incident_id: str | None = None,
                          mail_msts: set | None = None, staff_of=None, chooser=None) -> dict | None:
    """Tìm dòng ICD đang mở (is_open=True), KHÁC exclude_incident_id (thường là incident hiện tại),
    có mô tả khớp từ khóa của category (heuristic), áp dụng thêm các bộ lọc:
      - Nếu category thuộc nhóm CKS: chỉ xét ICD có Work trong PURCHASE_FAMILY_WORK_IDS[category].
      - Loại các ICD có mô tả chứa từ khóa trong EXCLUDE_DESC_KEYWORDS (vd "thu hồi" — quy trình khác).
      - Nếu NV đang giữ ICD là tài khoản Kho_... (dùng chung, không phải NV cụ thể), bỏ qua, tìm dòng
        tiếp theo phù hợp thay vì gán việc vào tài khoản kho.
    Trả về dòng khớp MỚI NHẤT (mã Incident lớn nhất) thỏa mọi điều kiện, hoặc None. (Desktop lấy dòng khớp đầu tiên
    trong bảng: khách có 2 ICD mua đang mở của 2 NV thì có thể giao nhầm NV giữ ICD cũ hơn.)"""
    rule = RULES["labels"].get(category) or {}
    keywords = rule.get("keywords") or []
    allowed_work_ids = set(rule.get("work_ids") or []) or None      # rỗng = mọi Work
    # ICD liên kết bản 2 (05/11): đã khoanh Work thì KHÔNG cần khớp từ khóa (từ khóa quá lỏng); chỉ khi để trống Work
    # (xét mọi Work) mới bắt buộc từ khóa để khỏi nối nhầm ICD kỹ thuật / ICD khác loại.
    if not rule.get("enabled") or (allowed_work_ids is None and not keywords):
        return None

    # NV phải nhận được ICD liên kết (Work 136…): tài khoản _CTV có ICD ở Work nhãn nhưng không có ở Work liên kết (20/11)
    link_wk = str(link_work_for(category))
    link_staff = staff_of(link_wk) if staff_of is not None else None
    found = []
    for row in rows:
        if not _open_icd_ok(row, exclude_incident_id, mail_msts):
            continue
        if allowed_work_ids is not None and row["work_id"] not in allowed_work_ids:
            continue
        if allowed_work_ids is None and not any(link_rules.fold(kw) in link_rules.fold(row["description"]) for kw in keywords):
            continue
        if staff_of is not None:
            staff = staff_of(row["work_id"])           # None = không đọc được danh sách -> bỏ qua điều kiện này (có log)
            if staff is not None and row["handler"].strip().lower() not in staff:
                print(f"  (Bỏ ICD {row['incident_id']}: {row['handler']} không có trong danh sách NV Work {row['work_id']})")
                continue
            if link_staff is not None and row["handler"].strip().lower() not in link_staff:
                print(f"  (Bỏ ICD {row['incident_id']}: {row['handler']} không có trong danh sách NV Work liên kết {link_wk})")
                continue
        found.append(row)
    # luật 19/11: nhiều NV khác nhau cùng có ICD phù hợp -> không lấy bừa ICD mới nhất, chooser xét MST / SĐT / NKXL
    # (trả dòng ICD, hoặc {"_ambiguous": True, ...} = không phân định được). 1 NV giữ nhiều ICD -> ICD mới nhất.
    if chooser is not None and len({r["handler"].strip().lower() for r in found}) > 1:
        return chooser(found)
    return max(found, key=lambda r: int(r["incident_id"]) if str(r["incident_id"]).isdigit() else 0,
               default=None)


def _open_icd_ok(row: dict, exclude_incident_id, mail_msts) -> bool:
    """Điều kiện chung của mọi ICD cũ được nối: đang mở, khác incident hiện tại, không thuộc quy trình loại trừ
    ('thu hồi'), không ghi MST của đơn vị khác, không do tài khoản Kho_ giữ"""
    if not row["is_open"] or row["incident_id"] == exclude_incident_id:
        return False
    desc_lower = link_rules.fold(row["description"])         # bỏ dấu + hoa thường: hóa = hoá, 'gia han' = 'gia hạn'
    if any(link_rules.fold(ex) in desc_lower for ex in EXCLUDE_DESC_KEYWORDS):
        return False
    # Mô tả ICD có ghi MST mà KHÔNG trùng MST nào trong mail → ICD của đơn vị khác (vd mail TVAN 0110740430 bị khớp
    # nhầm ICD "Mời GH IVAN … 0107552973"): không liên kết. ICD không ghi MST thì giữ nguyên cách khớp cũ.
    if mail_msts and RULES.get("mst_guard", True):
        icd_msts = extract_msts(row["description"])
        if icd_msts and not (icd_msts & mail_msts):
            return False
    return not row["handler"].lower().startswith(POOL_HANDLER_PREFIX)   # tài khoản kho chung -> bỏ


def find_sender_open_icd(rows: list[dict], category: str, sender: dict | None, full_names: dict | None = None,
                         exclude_incident_id=None, mail_msts: set | None = None,
                         ids: dict | None = None) -> tuple[dict | None, str]:
    """ICD đang mở của CHÍNH NV gửi thư Bkav mà khách trả lời — xét MỌI Work (cấu hình có thể thiếu Work), ưu tiên Work
    đã cấu hình cho nhãn, rồi ICD mới nhất. -> (dòng ICD | None, lý do để ghi log)"""
    rule = RULES["labels"].get(category) or {}
    if not sender or not rule.get("enabled"):
        return None, ""
    cands = [r for r in rows if _open_icd_ok(r, exclude_incident_id, mail_msts)
             and nguoi_gui.is_sender_account(r["handler"], sender, full_names, ids)]
    if not cands:
        return None, f"NV gửi thư {sender['name']} không có ICD đang mở phù hợp"
    accounts = sorted({r["handler"].strip() for r in cands})
    if len({a.lower() for a in accounts}) > 1:      # 2 người trùng tên viết tắt mà CCS không cho họ tên để phân biệt
        return None, f"nhiều tài khoản khớp tên {sender['name']} ({', '.join(accounts)}) — không chắc ai, bỏ qua"
    works = set(rule.get("work_ids") or [])
    best = max(cands, key=lambda r: (r["work_id"] in works,
                                     int(r["incident_id"]) if str(r["incident_id"]).isdigit() else 0))
    return best, f"ICD của NV gửi thư {sender['name']}"


_FULLNAME_CACHE: dict = {}       # tài khoản viết thường -> họ tên (ô 'Chuyển NV khác'), gộp dần qua các hồ sơ
_STAFF_ID_CACHE: dict = {}       # Staff ID -> tài khoản viết thường (value các ô chọn NV), gộp dần qua các hồ sơ / Work
_STAFF_SELECTS = "#drdListUserName, #drdListUserNameChonCXL, #ddlUserProcess"
_READ_OPTIONS_JS = """(sel) => Array.from(document.querySelectorAll(sel)).flatMap(s => Array.from(s.options))
    .map(o => [o.value, o.text])"""


_STAFF_IDS_LOADED_AT = 0.0
# Danh sách NV của Work = handler CCS mà popup 'Tạo ICD' gọi khi đổi Work (POST Work_Id=N&Type=0 ->
# {d: [{User_Id, UserName: 'HuyLV - 8523'}]}). CHỈ ĐỌC, ~0,2s / Work thay cho mở popup ~10s. Lỗi -> null.
_WORK_STAFF_JS = """async (w) => {
    try {
        const r = await fetch('/Managements/Handler/ListUserByWorkProccess.ashx', {method: 'POST',
            headers: {'Content-Type': 'application/x-www-form-urlencoded'}, body: `Work_Id=${w}&Type=0`});
        if (!r.ok) return null;
        const j = await r.json();
        return Array.isArray(j.d) ? j.d.map(u => [String(u.User_Id), u.UserName]) : null;
    } catch (e) { return null; }
}"""
_ALL_STAFF_IDS_JS = """async () => {
    const post = (w) => fetch('/Managements/Handler/ListUserByWorkProccess.ashx', {method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'}, body: `Work_Id=${w}&Type=0`})
        .then(r => r.ok ? r.json() : null).then(j => j && Array.isArray(j.d)
            ? j.d.map(u => [String(u.User_Id), u.UserName]) : null).catch(() => null);
    const works = Array.from(document.querySelectorAll('#ddlwork option')).map(o => o.value)
        .filter(v => /^\\d+$/.test(v) && v !== '0');
    const out = [];
    for (let i = 0; i < works.length; i += 8) {           // 8 Work một lượt cho nhẹ CCS
        const part = works.slice(i, i + 8);
        (await Promise.all(part.map(post))).forEach((list, k) => out.push([part[k], list]));
    }
    return out;
}"""


def _remember_work_staff(work_id: str, options) -> set | None:
    """[(Staff ID, 'HuyLV - 8523')] của 1 Work -> nhớ danh sách NV Work (1 giờ) + Staff ID -> tài khoản"""
    names = {str(t).split(" - ")[0].strip().lower() for _, t in options or [] if str(t).strip()}
    if not names:
        return None
    _STAFF_ID_CACHE.update(nguoi_gui.parse_ids(options))
    _STAFF_CACHE[str(work_id)] = (time.time(), names)
    return names


def ensure_staff_id(page, staff_id: str):
    """Staff ID người gửi chưa biết tài khoản -> đọc danh sách NV MỌI Work qua handler CCS mà popup 'Tạo ICD' dùng
    (ListUserByWorkProccess.ashx, CHỈ ĐỌC; ~15s cho 67 Work, thử 19/11) — tối đa 1 lần / giờ"""
    global _STAFF_IDS_LOADED_AT
    if (not str(staff_id).isdigit() or staff_id in _STAFF_ID_CACHE      # mã kiểu 'HT80' không có trên CCS
            or time.time() - _STAFF_IDS_LOADED_AT < STAFF_CACHE_SEC):
        return
    _STAFF_IDS_LOADED_AT = time.time()
    try:
        t0 = time.time()
        per_work = page.evaluate(_ALL_STAFF_IDS_JS)
        n_ok = sum(1 for w, opts in per_work if _remember_work_staff(w, opts))
        print(f"  (Đã đọc danh sách NV {n_ok}/{len(per_work)} Work qua handler CCS trong {time.time() - t0:.1f}s: "
              f"{len(_STAFF_ID_CACHE)} Staff ID)")
    except PlaywrightError as exc:
        print(f"  [CẢNH BÁO] Không đọc được Staff ID -> tài khoản: {str(exc)[:120]} — khớp người gửi theo tên")


def staff_full_names(page) -> dict:
    """Họ tên đầy đủ (ô 'Chuyển NV khác') + Staff ID -> tài khoản (các ô chọn NV) của trang hồ sơ đang mở — CHỈ ĐỌC"""
    try:
        opts = page.evaluate(_READ_OPTIONS_JS, _STAFF_SELECTS)
        _FULLNAME_CACHE.update(nguoi_gui.parse_full_names(t for _, t in opts))
        _STAFF_ID_CACHE.update(nguoi_gui.parse_ids(opts))
    except PlaywrightError:
        pass
    return _FULLNAME_CACHE


_STAFF_CACHE: dict = {}          # work_id -> (đọc lúc, {tên đăng nhập viết thường})
STAFF_CACHE_SEC = 3600


def get_work_staff(page, work_id) -> set | None:
    """Tên đăng nhập (viết thường) các NV được cấu hình xử lý Work này = danh sách 'Chọn người xử lý' trong popup
    'Tạo ICD' sau khi chọn Work. CHỈ ĐỌC: mở popup, chọn Work, đọc, ĐÓNG popup không Lưu. Nhớ 1 giờ / Work.
    Không đọc được -> None (người gọi bỏ qua điều kiện này)."""
    work_id = str(work_id or "").strip()
    if not work_id.isdigit():
        return None
    hit = _STAFF_CACHE.get(work_id)
    if hit and time.time() - hit[0] < STAFF_CACHE_SEC:
        return hit[1]
    try:                                         # cách nhanh (19/11): gọi thẳng handler của popup
        t0 = time.time()
        staff = _remember_work_staff(work_id, page.evaluate(_WORK_STAFF_JS, work_id))
        if staff:
            print(f"  (Đã đọc danh sách NV Work {work_id} qua handler CCS: {len(staff)} tài khoản, "
                  f"{time.time() - t0:.1f}s)")
            return staff
        print(f"  (Handler CCS không trả danh sách NV Work {work_id} — đọc bằng popup 'Tạo ICD' như cũ)")
    except PlaywrightError as exc:
        print(f"  (Handler CCS lỗi khi đọc NV Work {work_id}: {str(exc)[:100]} — đọc bằng popup 'Tạo ICD' như cũ)")
    btn_open = page.query_selector("#btnOpenPopupCreateNewICD")
    if not btn_open:
        print(f"  [CẢNH BÁO] Không thấy nút 'Tạo ICD' — không đọc được danh sách NV Work {work_id}.")
        return None
    staff = None
    try:
        btn_open.click()
        page.wait_for_timeout(1000)
        read_js = """() => Array.from(document.getElementById('ddlUserProcess')?.options || [])
            .filter(o => o.value && o.value !== '0').map(o => o.text.split(' - ')[0].trim().toLowerCase())"""
        # lượt 700: xóa sẵn option rồi đổi Work -> danh sách không nạp lại (rỗng). Giờ đổi Work giống hệt
        # link_to_existing_icd (đã chạy đúng), rồi chờ danh sách KHÁC danh sách trước khi đổi.
        before = page.evaluate(read_js)
        ok = page.evaluate(
            """(workId) => {
                const sel = document.getElementById('ddlwork');
                if (!sel || !Array.from(sel.options).some(o => o.value === String(workId))) return false;
                sel.value = String(workId);
                sel.dispatchEvent(new Event('change', {bubbles: true}));
                if (window.jQuery) jQuery(sel).trigger('chosen:updated');
                return true;
            }""", work_id)
        if not ok:
            print(f"  [CẢNH BÁO] Popup 'Tạo ICD' không có Work {work_id} — không đọc được danh sách NV.")
            return None
        names = []
        for _ in range(16):                      # tối đa ~8s
            page.wait_for_timeout(500)
            names = page.evaluate(read_js)
            if names and names != before:
                break
        # shortcut: hết 8s mà danh sách y như trước khi đổi Work -> coi như Work mới có đúng danh sách đó
        # (Work mặc định của popup trùng Work cần đọc); nếu CCS nạp chậm hơn 8s thì có thể dùng nhầm danh sách cũ –
        # dòng log số tài khoản trước/sau để soát, thấy hay trùng thì tăng thời gian chờ.
        print(f"  (Popup 'Tạo ICD': trước khi chọn Work {work_id} có {len(before)} tài khoản, sau {len(names)})")
        try:                                     # danh sách NV Work này cũng cho Staff ID -> tài khoản (người gửi thư)
            _STAFF_ID_CACHE.update(nguoi_gui.parse_ids(page.evaluate(_READ_OPTIONS_JS, "#ddlUserProcess")))
        except PlaywrightError:
            pass
        if names:
            staff = set(names)
            _STAFF_CACHE[work_id] = (time.time(), staff)
            print(f"  (Đã đọc danh sách NV Work {work_id}: {len(staff)} tài khoản)")
        else:
            # nhớ cả lần đọc hỏng: khỏi mở popup lại (~10s) ở mỗi hồ sơ cùng Work trong 1 giờ
            _STAFF_CACHE[work_id] = (time.time(), None)
            print(f"  [CẢNH BÁO] Danh sách người xử lý Work {work_id} rỗng / không tải được (bỏ kiểm tra NV Work này 1 giờ).")
    except PlaywrightError as exc:
        print(f"  [CẢNH BÁO] Lỗi khi đọc danh sách NV Work {work_id}: {exc}")
    finally:
        try:
            close_btn = page.query_selector(".ui-dialog:has(#btnSaveUCCreateICD) .ui-dialog-titlebar-close")
            if close_btn and close_btn.is_visible():
                close_btn.click()
                page.wait_for_timeout(500)
            still = page.query_selector(".ui-dialog:has(#btnSaveUCCreateICD)")
            if still and still.is_visible():
                print(f"  [CẢNH BÁO] Popup 'Tạo ICD' (đọc NV Work {work_id}) CHƯA đóng được — không bấm Lưu.")
            else:
                print(f"  (Đã đóng popup 'Tạo ICD' không Lưu – Work {work_id})")
        except PlaywrightError as exc:
            print(f"  [CẢNH BÁO] Lỗi khi đóng popup 'Tạo ICD' (Work {work_id}): {exc}")
    return staff


def link_to_existing_icd(page, description: str, handler_name: str, link_work_id: int = LINK_WORK_ID,
                         customer_id=None, incident_id=None, mail_id=None, category="") -> bool:
    """Tạo ICD liên kết (Work=136 'Xử lý điện thoại CA tư vấn'), gán cho đúng NV đang giữ ICD cũ.
    Dùng khi phát hiện KH đã có ICD mua mới/gia hạn cùng loại đang mở — KHÔNG chuyển theo luồng
    phân loại bình thường nữa.
    Sau Lưu KIỂM TRA ICD mới có thật (CCS báo thành công hoặc có mã ICD mới); không thấy -> LinkAssignFailed để
    không đóng hồ sơ gốc (30/11: mạng chập lúc Lưu, ICD không được tạo mà log vẫn báo đã tạo).
    ICD liên kết của thư này cho NV này đã tạo ở lần làm dở trước -> không tạo lại (hồ sơ kẹt, 30/11)."""
    rows = _icd_rows_or_none(page)
    before_ids = _all_icd_ids(page, rows)
    old, why = find_created_icd(rows, mail_id, link_work_id, handler_name, category)
    if old is not None:
        print(f"  [ICD LIÊN KẾT ĐÃ CÓ] ICD {old or '(đã đóng / không thấy)'} Work {link_work_id} cho {handler_name} "
              f"của thư {mail_id} tạo ở lần làm dở trước ({why}) — không tạo lại")
        return True
    btn_open = page.query_selector("#btnOpenPopupCreateNewICD")
    if not btn_open:
        print("  [CẢNH BÁO] Không tìm thấy nút 'Tạo ICD' — không tạo được ICD liên kết.")
        return False
    btn_open.click()
    page.wait_for_timeout(1000)

    textarea = page.query_selector("#txtDesctiption")
    if textarea:
        max_len = textarea.get_attribute("maxlength")
        if max_len and max_len.isdigit() and 0 < int(max_len) < len(description):
            print(f"  [LƯU Ý] Ô mô tả ICD chỉ cho {max_len} ký tự — cắt bớt nội dung mail ({len(description)} ký tự).")
            description = description[:max(int(max_len) - 12, 1)] + " …[đã cắt]"
        textarea.fill(description)

    # #ddlwork và #ddlUserProcess là <select> bị plugin "chosen" ẩn đi (che bằng div giả lập) nên
    # Playwright không thao tác trực tiếp được (không "visible"). Set giá trị qua JS + bắn event
    # 'change' để cả giá trị submit lẫn hiển thị chosen đều cập nhật đúng.
    work_set = page.evaluate(
        """
        (workId) => {
            const sel = document.getElementById('ddlwork');
            if (!sel) return false;
            sel.value = String(workId);
            sel.dispatchEvent(new Event('change', {bubbles: true}));
            if (window.jQuery) jQuery(sel).trigger('chosen:updated');
            return sel.value === String(workId);
        }
        """,
        link_work_id,
    )
    if not work_set:
        print(f"  [CẢNH BÁO] Không set được work xử lý = {link_work_id} trong popup Tạo ICD.")

    # Khớp tên NV đang giữ ICD cũ với option trong dropdown "Chọn người xử lý" (dạng "HuyLV - 8523": phần trước
    # " - " là tên đăng nhập, so khớp CHÍNH XÁC không phân biệt hoa/thường). Danh sách người xử lý nạp lại bằng AJAX
    # sau khi đổi Work nên phải CHỜ option xuất hiện (tối đa ~8s) — trước đây tìm ngay nên hay không thấy NV.
    handler_js = """
        (handlerName) => {
            const sel = document.getElementById('ddlUserProcess');
            if (!sel) return false;
            const want = handlerName.trim().toLowerCase();
            const opt = Array.from(sel.options).find(o => o.text.split(' - ')[0].trim().toLowerCase() === want);
            if (!opt) return false;
            sel.value = opt.value;
            sel.dispatchEvent(new Event('change', {bubbles: true}));
            if (window.jQuery) jQuery(sel).trigger('chosen:updated');
            return true;
        }
    """
    handler_set = False
    for _ in range(16):
        handler_set = page.evaluate(handler_js, handler_name)
        if handler_set:
            break
        page.wait_for_timeout(500)
    if not handler_set:
        # KHÔNG lưu ICD không có người nhận (yêu cầu của khách sẽ không ai thấy): đóng popup, dừng mail này cho NV.
        close_btn = page.query_selector(".ui-dialog:has(#btnSaveUCCreateICD) .ui-dialog-titlebar-close")
        if close_btn:
            close_btn.click()
            page.wait_for_timeout(500)
        raise LinkAssignFailed(f"không tìm thấy NV '{handler_name}' trong danh sách người xử lý khi tạo ICD liên kết "
                               f"— chưa tạo ICD, NV xử lý tay")

    btn_save = page.query_selector("#btnSaveUCCreateICD")
    if not btn_save:
        print("  [CẢNH BÁO] Không tìm thấy nút Lưu ICD liên kết.")
        return False
    btn_save.click()
    page.wait_for_timeout(2000)
    saved_ok = bool(page.get_by_text("Tạo vấn đề mới thành công").count())
    close_create_icd_popup_if_open(page)
    if not saved_ok:
        new_ids = _all_icd_ids(page) - before_ids
        if not new_ids and customer_id and incident_id:
            # danh sách ICD có thể chưa làm mới sau Lưu AJAX -> mở lại trang hồ sơ rồi đọc lại
            goto_support_page(page, customer_id, incident_id)
            new_ids = _all_icd_ids(page) - before_ids
            open_incident_detail(page, incident_id)
        if not new_ids:
            raise LinkAssignFailed(f"đã bấm Lưu ICD liên kết Work {link_work_id} cho {handler_name} nhưng không thấy "
                                   f"ICD mới trên CCS (mạng/CCS chậm?) — chưa đóng hồ sơ, NV kiểm tra rồi xử lý tay")
    else:
        new_ids = set()
    if mail_id:
        _remember("created", _created_key(mail_id, link_work_id, category), max(new_ids, key=int) if new_ids else "")
    print(f"  [ĐÃ TẠO ICD LIÊN KẾT] Work={link_work_id}, người xử lý dự kiến={handler_name}")
    return True


def apply_classification(page, incident_status_id: int, note: str) -> bool:
    """Chọn radio Trạng thái xử lý + điền Nội dung XL. Chỉ bấm Lưu nếu DRY_RUN=False.
    Trả về True nếu đã (hoặc sẽ) lưu thành công."""
    radio = page.query_selector(
        f"input[name='ctl00$ContentPlaceHolder1$SaveData1$lrdProcess'][value='{incident_status_id}']"
    )
    if not radio:
        print(f"  [CẢNH BÁO] Không tìm thấy radio cho incident_status_id={incident_status_id}")
        return False
    radio.check()

    textarea = page.query_selector("#txtProcessContent, textarea[name*='txtProcessContent']")
    if textarea:
        textarea.fill(note)

    if DRY_RUN:
        print(f"  [DRY_RUN] Sẽ chọn trạng thái xử lý={incident_status_id}, ghi chú: {note[:80]}... "
              f"(chưa bấm Lưu — NV tự kiểm tra và bấm Lưu thủ công)")
        return True

    # LƯU Ý: id="btnSave" bị trùng với nhiều nút khác trên trang (popup SMS, popup khác...) —
    # phải chọn chính xác theo value để không bấm nhầm nút ẩn của popup khác.
    page.click("input[value='Ghi lại (Ctrl+S)']")
    if _confirm_if_asked(page, wait_ms=4000):  # popup "Xác nhận thông tin" (nếu hiện) phải bấm Xác nhận mới lưu
        print("  (đã bấm Xác nhận ở popup 'Xác nhận thông tin')")
    page.wait_for_timeout(1000)
    print(f"  [ĐÃ LƯU] incident_status_id={incident_status_id}")
    return True


# Cột cố định của rpa_log_<ngày>.csv. Phải cố định vì file giờ được ghi NỐI THÊM qua nhiều lượt chạy —
# nếu mỗi lượt tự suy ra cột từ dữ liệu của lượt đó thì các lượt sau sẽ lệch cột so với dòng tiêu đề.
LOG_FIELDNAMES = [
    "logged_at", "customer_id", "incident_id", "incident_id_target", "subject", "body",
    "category", "confidence", "reasoning", "provider", "incident_status_id", "work_id",
    "applied", "linked_to_handler",
]


# Log chỉ giữ phần đầu nội dung mail (đủ để NV đọc lại câu trả lời của khách khi đối soát) — không lưu
# nguyên chuỗi trả lời dài, vì phần trích dẫn thường chứa thông tin khách không cần lưu lâu dài.
LOG_BODY_MAX_CHARS = 1500


def _shorten_body(row: dict) -> dict:
    body = row.get("body") or ""
    if len(body) <= LOG_BODY_MAX_CHARS:
        return row
    return {**row, "body": body[:LOG_BODY_MAX_CHARS] + " …[đã cắt]"}


def _log_row_key(row: dict) -> tuple:
    """Nhận diện 1 quyết định: cùng Incident/ICD, nhãn, kết quả áp dụng và tiêu đề mail thì coi là trùng."""
    return tuple(
        str(row.get(k) or "")
        for k in ("incident_id", "incident_id_target", "category", "applied", "subject")
    )


def write_log_rows(rows: list, quiet: bool = False):
    """Ghi NỐI THÊM vào rpa_log_<ngày>.csv (trước đây ghi đè nên mỗi lượt xóa mất dữ liệu lượt trước — mà
    feedback_review.py cần đúng dự đoán AI cũ để đối soát). Task Scheduler chạy 5 phút/lần nên mail chưa ai
    xử lý lặp lại ở nhiều lượt: dòng trùng với dòng đã có trong file hôm nay sẽ không ghi lại."""
    if not rows:
        return

    fieldnames = LOG_FIELDNAMES
    write_header = True
    existing_keys = set()
    log_path = _log_path()
    if log_path.exists() and log_path.stat().st_size > 0:
        write_header = False
        with open(log_path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            # File đã có (vd tạo bởi bản cũ) thì giữ nguyên tiêu đề của nó để các dòng mới không lệch cột.
            fieldnames = reader.fieldnames or LOG_FIELDNAMES
            existing_keys = {_log_row_key(r) for r in reader}

    now = datetime.datetime.now().isoformat(timespec="seconds")
    new_rows = []
    for row in rows:
        key = _log_row_key(row)
        if key in existing_keys:
            continue
        existing_keys.add(key)
        new_rows.append({"logged_at": now, **_shorten_body(row)})

    if not new_rows:
        if not quiet:
            print("\nKhông có dòng log mới (các quyết định này đã được ghi ở lượt trước).")
        return

    with open(log_path, "a", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore", restval="")
        if write_header:
            writer.writeheader()
        writer.writerows(new_rows)
    if not quiet:
        print(f"\nĐã ghi thêm {len(new_rows)} dòng log vào {log_path}")


# ---- Hồ sơ TREO (CCS không phản hồi): do run_supervisor.py phát hiện + ghi vào hang_state.json, luồng này đọc để quyết định ----
# Số lần treo của hồ sơ: 1 -> thử lại SAU CÙNG trong lượt (sau các hồ sơ khác); 2 -> không xử lý nữa mà CHUYỂN NV (nếu đã cấu hình);
# >= 3 -> bỏ qua, để NV xử lý tay (xóa hồ sơ khỏi hang_state.json để thử lại). Xử lý xong / chuyển được NV thì xóa số lần treo.
HANG_PATH = BASE_DIR / "hang_state.json"


def _load_hang() -> dict:
    try:
        data = json.loads(HANG_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def hang_count(incident_id: str) -> int:
    try:
        return int(_load_hang().get(str(incident_id), 0))
    except (TypeError, ValueError):
        return 0


def clear_hang(incident_id: str):
    data = _load_hang()
    if str(incident_id) in data:
        data.pop(str(incident_id), None)
        try:
            tmp = HANG_PATH.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(HANG_PATH)
        except OSError:
            pass


def run_pass(page, log_rows: list, username: str, password: str):
    """1 vòng quét hàng đợi trên trình duyệt ĐÃ đăng nhập (= 1 lượt Task Scheduler của desktop)."""
    print("Lấy danh sách email chưa xử lý...")
    items = get_queue_items(page)
    # Hồ sơ KẸT (thư đã cập nhật nhưng hồ sơ chưa đóng): chỉ thấy ở mục 'Trong ngày', không có ở 'Chưa xử lý'.
    try:
        stuck_items = get_stuck_items(page, {it["incident_id"] for it in items})
    except Exception as e:  # noqa: BLE001 — quét hồ sơ kẹt lỗi không được làm hỏng việc xử lý hàng đợi chính
        print(f"  [CẢNH BÁO] Quét hồ sơ kẹt lỗi: {str(e).splitlines()[0][:120] if str(e).strip() else type(e).__name__}")
        stuck_items = []
    if ONLY_INCIDENT:
        items = [it for it in items if it["incident_id"] == ONLY_INCIDENT]
        stuck_items = [it for it in stuck_items if it["incident_id"] == ONLY_INCIDENT]
        where = ("tìm thấy trong hàng đợi" if items else "tìm thấy là hồ sơ KẸT (thư đã cập nhật, chưa đóng)" if stuck_items
                 else "KHÔNG có trong hàng đợi — không làm gì")
        print(f"[CHỈ XỬ LÝ INCIDENT {ONLY_INCIDENT}] {where}.")
    print(f"Tìm thấy {len(items)} việc trong hàng đợi Work_Id={WORK_ID}"
          + (f" + {len(stuck_items)} hồ sơ KẸT (thư đã cập nhật nhưng chưa đóng)." if stuck_items else "."))

    classify_cache = load_classify_cache()
    fingerprint = prompt_fingerprint()

    def process_item(item, stuck=False):
        """Xử lý 1 Incident. Tách thành hàm để lỗi của 1 mail không làm sập cả lượt (xem vòng lặp
        gọi hàm này ở cuối _run). stuck=True: hồ sơ KẸT (thư đã cập nhật, chưa đóng – tool làm dở / mất mạng / server
        khởi động lại) -> xử lý tiếp như thường; hồ sơ chỉ ở mục 'Trong ngày' nên chuyển NV phải chọn mục đó."""
        customer_id, incident_id = item["customer_id"], item["incident_id"]
        scope = "today" if stuck else "P"
        _cnt.lap_reset()
        print(f"\n── Hồ sơ {'KẸT ' if stuck else ''}{incident_id} (KH {customer_id}) · {datetime.datetime.now():%H:%M:%S} · "
              f"{support_url(customer_id, incident_id)}"
              + (" – thư đã cập nhật, hồ sơ chưa đóng -> AI xử lý tiếp" if stuck else ""))
        if incident_id in load_manual_incidents():
            # Hồ sơ đã làm dở ở lượt chạy thật trước: KHÔNG xử lý lại (tránh tạo ICD trùng), nhưng nếu nó VẪN còn trong hàng đợi
            # (tức là chưa ai đóng / chuyển) thì chuyển cho NV theo cấu hình để xử lý tay; thử tối đa MAX_RETRIES+1 lần.
            key = f"manual:{incident_id}"
            if HANDOFF_USERS and not DRY_RUN and _load_retry().get(key, 0) <= MAX_RETRIES:
                n = bump_retry(key)
                print(f"  [HỒ SƠ LÀM DỞ] Còn trong hàng đợi — chuyển cho NV xử lý tay (lần {n}).")
                res = hand_off(page, CCS_BASE_URL, incident_id, pick_user(),
                               "hồ sơ làm dở ở lượt chạy trước, luồng tự động không xử lý lại", False, customer_id=customer_id,
                               scope=scope)
                log_rows.append({**item, "incident_id_target": incident_id, "applied": res["applied"],
                                 "reasoning": res["reasoning"]})
                if res["applied"] == "HANDOFF_OK":
                    advance_user()
                    clear_retry(key)
                    unmark_manual_incident(incident_id)
            else:
                print("  [BỎ QUA] Hồ sơ này đã làm dở ở lượt chạy thật trước (xem manual_incidents.txt) — để NV xử lý tay.")
            return

        dup_of = handled_state()["dups"].get(str(incident_id))
        if dup_of:
            print(f"  [BỎ QUA] ICD này đã được đóng trùng (thư đã xử lý chung ở ICD {dup_of['icd']}).")
            return
        held = not_mine_since(incident_id)
        if held:
            print(f"  [BỎ QUA] Hồ sơ do người khác giữ (đã kiểm tra lúc {held:%H:%M}) – không mở lại trong "
                  f"{NOT_MINE_MINUTES} phút; NV giữ hồ sơ tự xử lý.")
            return

        goto_support_page(page, customer_id, incident_id)
        open_incident_detail(page, incident_id)
        _cnt.lap("mở hồ sơ")
        if stuck:
            # hồ sơ kẹt do NV giữ (vd tool đã chuyển NV, NV đang làm dở) -> không đụng (không phân loại, không chuyển lại)
            holder = _cnt._icd_handler(page, incident_id)
            if holder and holder.strip().lower() != str(username).strip().lower():
                print(f"  [BỎ QUA] Hồ sơ kẹt đang do {holder} giữ – NV đang xử lý, tool không đụng.")
                mark_not_mine(incident_id)
                return
        mail_id = get_mail_id_from_current_panel(page)
        for _ in range(2):  # panel mail có thể hiện chậm: chờ rồi mở lại khung chi tiết
            if mail_id:
                break
            page.wait_for_timeout(3000)
            open_incident_detail(page, incident_id)
            mail_id = get_mail_id_from_current_panel(page)
        if not mail_id:
            mail_id = _panel_mail_id(page)  # cách tìm thứ hai (link 'Thư ...', quét cả khung con)
        if not mail_id:
            print("  Không lấy được Mail_Id của hồ sơ.")
            _screenshot(page, incident_id, "khong_co_mail_id")  # xem trang lúc đó hiện gì (thư đã được cập nhật tay?)
            reason = "không đọc được mail của hồ sơ (không lấy được Mail_Id)"
            log_rows.append({**item, "incident_id_target": incident_id, "applied": "ERROR_SKIPPED", "reasoning": reason})
            n = bump_retry(incident_id)
            if not DRY_RUN and HANDOFF_USERS and n > MAX_RETRIES:
                # Lượt trước thử lại vẫn không đọc được → chuyển cho NV (nếu đã cấu hình), không lặp mãi.
                res = hand_off(page, CCS_BASE_URL, incident_id, pick_user(), f"{reason} ({n} lần)", False,
                               customer_id=customer_id, scope=scope)
                if res["applied"] == "HANDOFF_OK":
                    advance_user()
                    clear_retry(incident_id)
                log_rows.append({**item, "incident_id_target": incident_id, "applied": res["applied"],
                                 "reasoning": res["reasoning"]})
            return

        main_of = handled_state()["mails"].get(str(mail_id))
        if main_of and str(main_of["icd"]) != str(incident_id):
            # thư của ICD này đã xử lý xong ở ICD khác (log 311: KH 2092332 bị tạo 2 ICD liên kết cho cùng 1 thư) -> đóng trùng
            print(f"  Thư {mail_id} của hồ sơ này đã xử lý ở ICD {main_of['icd']} -> đóng trùng (KXL), không xử lý lại.")
            close_duplicate(page, customer_id, incident_id, main_of["icd"], username, log_rows, item, DRY_RUN)
            return

        _cnt.lap("tìm Mail_Id")
        mail = get_mail_content(page, mail_id)
        mail_raw = mail.pop("raw")          # bản gốc cho precheck (khỏi đọc lại thư) – không đưa vào log / AI
        _cnt.lap("đọc thư")
        print(f"  Tiêu đề: {mail['subject']}")
        subject_rule = subject_rules.match(mail["subject"])
        if subject_rule and subject_rule.get("_new"):
            print(f"  Thư mẫu Bkav (MỚI – chưa duyệt): {subject_rule['dept']} – AI tự chọn nhãn, không khóa nhóm.")
            print("  💡 Gợi ý: duyệt nhãn cho tiêu đề này ở tab Cấu hình → Thư mẫu & nhãn để khóa nhóm.")
        elif subject_rule:
            print(f"  {'Thư mẫu' if subject_rules.NEW_MODE else 'Mẫu thư'} Bkav: {subject_rule['dept'] or '?'} "
                  f"('{subject_rule['pattern']}') – nhãn được chọn: {', '.join(subject_rule['labels']) or 'chưa xác định'}")
        elif subject_rules.NEW_MODE and subject_rules.thu_mau.looks_bkav(mail["subject"]):
            print("  💡 Gợi ý: tiêu đề có dạng thư Bkav nhưng chưa có trong bảng Thư mẫu – bấm 'Lấy thư mẫu từ CCS' "
                  "hoặc thêm Work chứa thư mẫu này (tab Cấu hình → Thư mẫu & nhãn).")

        # Khóa gồm cả mail_id: KH trả lời thêm trong cùng Incident → mail mới → phân loại lại.
        cache_key = f"{incident_id}:{mail_id}"
        cached = classify_cache.get(cache_key)
        if cached and cached.get("fingerprint") == fingerprint:
            result = cached["result"]
            print("  (dùng kết quả phân loại đã lưu từ lượt trước — không gọi AI lại)")
        else:
            print("  Đang gọi AI phân loại...")
            result = classify_email(mail["subject"], mail["body"], subject_rules.hint(subject_rule), sender=mail.get("sender", ""))
            classify_cache[cache_key] = {
                "fingerprint": fingerprint,
                "cached_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "result": result,
            }
            # Lưu ngay sau mỗi lần gọi AI: nếu mail sau trong lượt này lỗi thì không mất kết quả đã trả tiền.
            # Cache chỉ để tiết kiệm chi phí — lỗi ghi file (vd đang bị khóa) chỉ cảnh báo, không dừng lượt chạy.
            try:
                save_classify_cache(classify_cache)
            except OSError as e:
                print(f"  [CẢNH BÁO] Không ghi được {CLASSIFY_CACHE_PATH.name}: {e}")
        requests = result["requests"]
        print(f"  AI phát hiện {len(requests)} yêu cầu:")
        for r in requests:
            print(f"     - {r['category']} (conf={r.get('confidence')}): {r.get('reasoning')}")
        if result.get("scam_signals"):          # tool phát hiện, đã gửi kèm cho AI (26/11) – để đối chiếu AI có đồng ý không
            print("  [!] Dấu hiệu nghi lừa đảo (tool): " + " | ".join(result["scam_signals"]))

        # Trước khi quyết định luồng xử lý: kiểm tra xem KH đã có ICD mua mới/gia hạn cùng loại
        # đang MỞ hay không (quy tắc nghiệp vụ: nếu có, không chuyển bình thường mà tạo ICD liên
        # kết Work=136 gán cho đúng NV đang giữ ICD cũ).
        _cnt.lap("AI phân loại")

        # Danh sách 'Tất cả ICD' chỉ dùng cho nhãn mua/gia hạn (tìm ICD liên kết) và đóng trùng -> đọc khi cần lần đầu.
        _icd_rows = []

        def icd_rows_now() -> list:
            if not _icd_rows:
                _icd_rows.extend(get_all_icd_rows(page))
                open_incident_detail(page, incident_id)  # đề phòng việc đổi view ICD làm mất khung đang mở
                _cnt.lap("đọc DS ICD")
            return _icd_rows

        def icd_rows_for_dups(result) -> list:
            """Đóng trùng chạy SAU khi hồ sơ chính đã đóng: không đọc được DS ICD thì chỉ ghi 'không thấy' (lớp hồ sơ kẹt
            xử lý sau), không để lỗi đọc làm hồ sơ đã xong bị tính là lỗi / thử lại."""
            if not result.get("merged"):
                return []
            try:
                return icd_rows_now()
            except (PlaywrightError, IcdListUnreadable) as e:
                print(f"  [ĐÓNG TRÙNG] không đọc được danh sách ICD: {str(e).splitlines()[0][:120] if str(e).strip() else type(e).__name__}")
                return []

        mail_msts = extract_msts(f"{mail['subject']}\n{mail['body']}")  # để không ghép nhầm ICD của đơn vị khác

        # PHA A — mọi hành động ở đây chỉ dùng popup "Tạo ICD" (không điều hướng rời trang):
        # tạo ICD phụ (bình thường hoặc liên kết) cho các yêu cầu phụ, và xác định hành động cuối
        # cùng cho yêu cầu chính (đóng bằng DXLMua nếu liên kết, hoặc phân loại bình thường).
        targets = []  # (incident_id, req, status_id_override_hoặc_None)
        primary_req = requests[0]

        def is_confident(req) -> bool:
            """Ngưỡng an toàn: confidence thấp hơn CONFIDENCE_THRESHOLD → bỏ qua hoàn toàn, không
            đụng gì tới yêu cầu này — mail/ICD liên quan vẫn nằm nguyên để NV tự xử lý như cũ."""
            conf = req.get("confidence", 0)
            if conf < threshold_for(req["category"]):
                print(f"  [BỎ QUA - CONFIDENCE THẤP] {req['category']} "
                      f"(conf={conf} < {threshold_for(req['category'])}) — để NV tự xử lý.")
                print("  💡 Gợi ý: AI ngập ngừng – nếu ca kiểu này hay gặp, xem lại mô tả nhãn trong 'Nhãn phân loại' "
                      "hoặc ngưỡng riêng của nhãn (tab Cấu hình).")
                log_rows.append({**item, **mail, **req, "applied": "SKIPPED_LOW_CONFIDENCE"})
                return False
            return True

        def try_handoff(reason: str, req: dict) -> bool:
            """AI không tự xử lý được hồ sơ này → chuyển cho NV khác (nếu đã cấu hình RPA_HANDOFF_USERS).
            Trả về True nếu đã chuyển xong (chạy thật)."""
            if not HANDOFF_USERS:
                return False
            user = pick_user()
            result = hand_off(page, CCS_BASE_URL, incident_id, user, reason, DRY_RUN, customer_id=customer_id, scope=scope)
            done = result["applied"] == "HANDOFF_OK"
            if done:
                advance_user()
                clear_retry(incident_id)
            log_rows.append({**item, "incident_id_target": incident_id, **mail,
                             "category": req.get("category", ""), "confidence": req.get("confidence", ""),
                             "provider": req.get("provider", ""), "applied": result["applied"],
                             "reasoning": result["reasoning"]})
            return done

        pre_plan = None  # kết quả kiểm tra trước của Cập nhật thư (chỉ ở chế độ chạy thật)

        def same_request(other_texts: dict) -> tuple:
            """(bản web) AI phân loại từng thư thật khác của hồ sơ (có lưu kết quả) -> ('same' | 'diff' | 'unsure', giải thích,
            [yêu cầu khác cần chuyển thêm]). Có yêu cầu AI chưa chắc -> 'unsure' (chuyển cả hồ sơ cho NV). Yêu cầu trùng nhãn
            đã có (thư chính / yêu cầu phụ của thư chính) hoặc KXL (cảm ơn, trả lời tự động...) -> không chuyển thêm."""
            labels, extras = [], []
            have = {r["category"] for r in requests}
            for mid, text in other_texts.items():
                key = f"{incident_id}:{mid}"
                hit = classify_cache.get(key)
                if hit and hit.get("fingerprint") == fingerprint:
                    res = hit["result"]
                else:
                    subj = redact_sensitive(_cnt._header(text, "Tiêu đề"))
                    m = re.search(r"Ngày gửi:[^\n]*\n(.*)", text, re.S)
                    res = classify_email(subj, redact_sensitive(m.group(1).strip() if m else text),
                                         subject_rules.hint(subject_rules.match(subj)), sender=_cnt._header(text, "Gửi từ"))
                    classify_cache[key] = {"fingerprint": fingerprint, "result": res,
                                           "cached_at": datetime.datetime.now().isoformat(timespec="seconds")}
                    try:
                        save_classify_cache(classify_cache)
                    except OSError:
                        pass
                off = subject_rules.outside(subject_rules.match(_cnt._header(text, "Tiêu đề")), res["requests"])
                if off:
                    return "unsure", f"thư {mid}: AI chọn {', '.join(off)} ngoài nhóm nhãn của mẫu thư", []
                for r in res["requests"]:
                    labels.append(f"thư {mid}: {r['category']} {r.get('confidence')}")
                    if r.get("confidence", 0) < threshold_for(r["category"]):
                        return "unsure", f"AI chưa chắc: {', '.join(labels)}", []
                    if r["category"] not in have and r["category"] != DUP_CLOSE_CODE:
                        have.add(r["category"])
                        extras.append({**r, "_mail_id": mid, "_mail_text": text})
            if extras:
                return "diff", f"AI: {', '.join(labels)} – có yêu cầu khác thư chính {primary_req['category']}", extras
            return "same", f"AI: {', '.join(labels)} – cùng vấn đề với thư chính", []

        _cnt.OTHER_MAILS_CHECK = same_request

        # Thư trả lời mẫu Bkav mà YÊU CẦU CHÍNH ngoài nhóm của mẫu -> không tự xử lý (dễ sai), chuyển cả hồ sơ cho NV.
        # Yêu cầu phụ ngoài nhóm (vd trả lời thư kỹ thuật kèm hỏi gia hạn) -> đi luồng nhiều yêu cầu: ICD phụ.
        off_group = subject_rules.outside(subject_rule, requests)
        if off_group:
            why = (f"AI chọn {', '.join(off_group)} ngoài nhóm nhãn của thư trả lời bộ phận "
                   f"{subject_rule['dept'] or subject_rule['pattern']} ({', '.join(subject_rule['labels'])})")
            print(f"  [NGOÀI NHÓM MẪU THƯ] {why} — để NV xử lý.")
            print(f"  💡 Gợi ý: nếu AI đúng, thêm {', '.join(off_group)} vào nhóm nhãn của "
                  + (f"tiêu đề '{subject_rule['pattern']}' (tab Cấu hình → Thư mẫu & nhãn)." if subject_rules.NEW_MODE
                     else f"mẫu '{subject_rule['pattern']}' (tab Cấu hình → Mẫu tiêu đề thư Bkav)."))
            log_rows.append({**item, **mail, **primary_req, "applied": "SKIPPED_OUT_OF_GROUP", "reasoning": why})
            try_handoff(why, primary_req)
            return
        created_icd = False  # đã TẠO ICD liên kết/phụ trên CCS → lỗi sau đó không được thử lại (sẽ tạo trùng)

        def link_description() -> str:
            """Mô tả của ICD liên kết = NỘI DUNG MAIL để NV nhận việc đọc được ngay (bản gốc từ precheck nếu có,
            không thì bản đã che mật khẩu của luồng cũ). Bị cắt theo giới hạn độ dài của ô mô tả (nếu có)."""
            if pre_plan and pre_plan.get("ok"):
                return pre_plan["main_text"]
            return f"Tiêu đề: {mail['subject']}\n\n{mail['body']}"

        def with_mail_link(text: str, mid) -> str:
            """ICD liên kết (136): link thư ĐẶT ĐẦU mô tả để NV mở mail ngay, không bị cắt khi ô mô tả giới hạn độ dài"""
            if not mid:
                return text
            return f"Link thư: {CCS_BASE_URL}/Managements/Mail/MailContent.aspx?Mail_Id={mid}&Incident_Id={incident_id}\n{text}"

        sender = nguoi_gui.find_sender(mail["body"]) if LINK_SENDER != "off" else None
        if sender:
            print(f"  (Thư trả lời thư Bkav của NV {sender['name']} – Staff ID {sender['staff_id']}, "
                  f"tài khoản dạng {nguoi_gui.account_prefix(sender['name'])}…)")

        said_no_icd = []          # dòng "người gửi không có ICD" chỉ in 1 lần / mail (tìm ở nhiều hồ sơ khác in lặp)

        def print_link_target(icd: dict):
            """ICD cũ được nối (mọi cách chọn) + link mở nó – để đối soát từ log"""
            print(f"  [ICD liên kết] Nối vào ICD {icd['incident_id']} Work {icd['work_id']} của {icd['handler']} "
                  f"{ho_so_khac.support_link(CCS_BASE_URL, customer_id, icd['incident_id'])}")

        def choose_icd(found: list) -> dict:
            """Nhiều NV cùng có ICD phù hợp (luật anh HuyLV 19/11): (1) ICD có nhắc MST / SĐT / email của thư trong mô tả
            hoặc NKXL; còn nhiều NV -> (2) AI đọc NKXL chọn ICD đúng việc; không chắc -> {"_ambiguous"} (chuyển NV)."""
            texts = {}
            for r in found:
                nk = _cnt.parse_copy_nkxl(_cnt.fetch_text(
                    page, f"{CCS_BASE_URL}/Managements/Common/CopyIncidentProcess.aspx?Incident_Id={r['incident_id']}") or "")
                texts[r["incident_id"]] = (f"ICD {r['incident_id']} · Work {r['work_id']} · NV {r['handler']}\n"
                                           f"Mô tả: {r['description']}\nNKXL (mới nhất trước):\n"
                                           + "\n".join(f"- {u} {at:%d/%m %H:%M}: {c[:300]}" if at else f"- {u}: {c[:300]}"
                                                       for u, at, c in nk[:8]))
            newest = lambda rows: max(rows, key=lambda r: int(r["incident_id"]) if str(r["incident_id"]).isdigit() else 0)
            names = lambda rows: ", ".join(f"ICD {r['incident_id']} ({r['handler']}, Work {r['work_id']})" for r in rows)
            info, plain = ho_so_khac.mail_info(mail)
            pool = found
            if info:
                hit = [r for r in found if ho_so_khac.icd_mentions(texts[r["incident_id"]], info, plain)]
                if hit and len({r["handler"].strip().lower() for r in hit}) == 1:
                    best = newest(hit)
                    print(f"  [ICD liên kết] {len(found)} ICD của nhiều NV ({names(found)}) – chỉ ICD của "
                          f"{best['handler']} nhắc MST / SĐT / email của thư -> chọn ICD {best['incident_id']}")
                    return best
                pool = hit or found
            try:
                res = classify_pick_icd(redact_sensitive(f"Tiêu đề: {mail['subject']}\n{mail['body']}"),
                                        [redact_sensitive(texts[r["incident_id"]]) for r in pool])
            except Exception as exc:  # noqa: BLE001 – AI lỗi = không phân định được
                res = {"index": None, "reason": f"AI lỗi: {str(exc)[:120]}"}
            if res["index"] is not None:
                best = pool[res["index"]]
                print(f"  [ICD liên kết] {len(pool)} ICD của nhiều NV ({names(pool)}) – AI chọn ICD {best['incident_id']} "
                      f"của {best['handler']}: {res['reason']}")
                return best
            print(f"  [ICD liên kết] {len(pool)} ICD của nhiều NV ({names(pool)}) – không phân định được "
                  f"({res['reason'] or 'AI không chắc'})")
            return {"_ambiguous": True, "candidates": pool, "why": names(pool)}

        def find_link(rows: list, cat: str, exclude_incident_id=None, chooser=None) -> dict | None:
            """ICD cũ để nối: ICD đang mở của NV GỬI THƯ trước (mọi Work), không có thì NV khác trong danh sách Work nhãn.
            LINK_SENDER 'log' / DRY_RUN: chỉ ghi 'sẽ nối vào ICD của NV gửi', vẫn dùng cách cũ."""
            normal = lambda: find_related_open_icd(rows, cat, exclude_incident_id=exclude_incident_id,
                                                   mail_msts=mail_msts, staff_of=lambda w: get_work_staff(page, w),
                                                   chooser=chooser)
            if not sender:
                return normal()
            full_names = staff_full_names(page)
            ensure_staff_id(page, sender["staff_id"])
            row, why = find_sender_open_icd(rows, cat, sender, full_names, exclude_incident_id, mail_msts,
                                            _STAFF_ID_CACHE)
            acc = _STAFF_ID_CACHE.get(sender["staff_id"])
            why += f" – khớp Staff ID {sender['staff_id']} = {acc}" if acc else " – khớp theo tên (chưa thấy Staff ID trên CCS)"
            if not row:
                if why and not said_no_icd:
                    said_no_icd.append(why)
                    print(f"  (Người gửi: {why} -> tìm ICD của NV khác như cũ)")
                return normal()
            link_wk = link_work_for(cat)
            staff = get_work_staff(page, link_wk)
            if staff is not None and row["handler"].strip().lower() not in staff:
                # vd tài khoản _CTV không có trong DS người xử lý Work 136 -> trước đây chuyển cả hồ sơ cho NV (20/11)
                print(f"  (Người gửi: {row['handler']} có ICD {row['incident_id']} nhưng không có trong danh sách người "
                      f"xử lý Work {link_wk} – không giao ICD liên kết được -> tìm ICD của NV khác như cũ)")
                return normal()
            works = set((RULES["labels"].get(cat) or {}).get("work_ids") or [])
            trial = LINK_SENDER != "on" or DRY_RUN
            print(f"  {'[THỬ – người gửi] SẼ nối' if trial else '[Người gửi] Nối'} vào ICD {row['incident_id']} "
                  f"Work {row['work_id']} của {row['handler']} ({why})")
            if works and row["work_id"] not in works:
                print(f"  [CẢNH BÁO ICD liên kết] {'Sẽ chuyển' if trial else 'Chuyển'} cho {row['handler']} theo ICD ở "
                      f"Work {row['work_id']} — Work {row['work_id']} CHƯA có trong cấu hình ICD liên kết của nhãn {cat} "
                      f"(đang có: {', '.join(sorted(works))}). Đúng việc thì bổ sung Work này vào thẻ nhãn {cat}.")
            if trial:
                return normal()
            return {**row, "_by_sender": True}

        def link_other_profile(req: dict, msts: set):
            """ICD liên kết bản 2 – mục 12.2/12.3: hồ sơ chứa mail không có ICD cũ phù hợp -> tìm ở hồ sơ khác.
            -> None (xử lý như bình thường) / mã trạng thái đóng hồ sơ mail (đã tạo ICD 136 ở hồ sơ kia) / 'HANDED_OFF'.
            Chế độ 'log' hoặc DRY_RUN: chỉ in + ghi log 'sẽ làm gì', luôn trả None."""
            cat = req["category"]
            res = ho_so_khac.find_other_profile_icd(
                page, CCS_BASE_URL, mail, customer_id, cat,
                lambda rows: find_link(rows, cat),
                log=print, prefer=lambda icd: icd.get("_by_sender"))
            trial = LINK_OTHER_PROFILES != "on" or DRY_RUN
            tag = "[THỬ – hồ sơ khác]" if trial else "[Hồ sơ khác]"
            if res["status"] in ("none", "error"):
                print(f"  {tag} Không nối sang hồ sơ khác: {res['why']}")
                return None
            if res["status"] == "many":
                brief = "; ".join(f"hồ sơ {c['cid']} ICD {c['icd']['incident_id']} ({c['icd']['handler']})"
                                  for c in res["candidates"][:5])
                print(f"  {tag} {res['why']}: {brief}")
                if trial:
                    log_rows.append({**item, **mail, **req, "applied": "WOULD_HANDOFF_MANY_OTHER_PROFILES",
                                     "reasoning": brief})
                    return None
                return "HANDED_OFF" if try_handoff(f"ICD liên kết: {res['why']} – {brief}", req) else None
            icd, cid = res["icd"], res["cid"]
            link_wk = link_work_for(cat)
            other_link = ho_so_khac.support_link(CCS_BASE_URL, cid, icd["incident_id"])
            print(f"  {tag} Hồ sơ {cid} ({res['why']}): ICD {icd['incident_id']} Work {icd['work_id']} đang mở, "
                  f"NV {icd['handler']} -> {'SẼ ' if trial else ''}tạo ICD {link_wk} trên hồ sơ đó. {other_link}")
            if trial:
                log_rows.append({**item, **mail, **req, "applied": "WOULD_LINK_OTHER_PROFILE",
                                 "linked_to_handler": icd["handler"], "reasoning": f"hồ sơ {cid}: {res['why']}"})
                return None
            close_id, close_code = link_close_status(cat)
            mail_profile = ho_so_khac.support_link(CCS_BASE_URL, customer_id, incident_id)
            desc = with_mail_link(f"Thư nằm ở hồ sơ: {mail_profile}\n{link_description()}", mail_id)
            goto_support_page(page, cid, icd["incident_id"])
            try:
                if not link_to_existing_icd(page, desc, icd["handler"], link_wk, cid, icd["incident_id"], mail_id, cat):
                    raise LinkAssignFailed(f"không tạo được ICD liên kết ở hồ sơ {cid} — NV xử lý tay")
            finally:
                goto_support_page(page, customer_id, incident_id)      # về lại hồ sơ chứa mail để Cập nhật thư / đóng
                open_incident_detail(page, incident_id)
            if pre_plan and pre_plan.get("ok"):
                pre_plan["main_text"] = (f"Đã tạo ICD {link_wk} cho {icd['handler']} ở hồ sơ khác: {other_link}\n"
                                         + pre_plan["main_text"])
            log_rows.append({**item, **mail, **req, "applied": "LINKED_ICD_OTHER_PROFILE",
                             "linked_to_handler": icd["handler"], "reasoning": f"hồ sơ {cid}: {res['why']}"})
            print(f"  -> đóng hồ sơ mail bằng {close_code}")
            return close_id

        # Hồ sơ có YÊU CẦU PHỤ mà AI chưa chắc: nếu cứ xử lý yêu cầu chính rồi đóng hồ sơ thì yêu cầu phụ bị bỏ sót (không
        # ai làm). Đã cấu hình chuyển NV → chuyển CẢ hồ sơ cho NV ngay từ đầu, chưa đụng gì trên CCS.
        if (HANDOFF_USERS and len(requests) > 1 and primary_req.get("confidence", 0) >= threshold_for(primary_req["category"])
                and any(r.get("confidence", 0) < threshold_for(r["category"]) for r in requests[1:])):
            low_names = []
            for r in requests[1:]:
                if not is_confident(r):  # ghi log từng yêu cầu bị bỏ qua
                    low_names.append(f"{r['category']} {r.get('confidence')}")
            try_handoff("hồ sơ có yêu cầu phụ AI chưa chắc (" + ", ".join(low_names) + ") — chuyển NV để không bỏ sót",
                        primary_req)
            return

        if not is_confident(primary_req):
            # Không thêm vào targets. Chưa cấu hình chuyển NV thì Incident gốc giữ nguyên trong hàng đợi; đã cấu hình
            # RPA_HANDOFF_USERS thì chuyển hồ sơ cho NV (không Cập nhật thư, không đóng — NV nhận việc tự xử lý).
            try_handoff(f"AI chưa chắc: {primary_req['category']}, tin cậy {primary_req.get('confidence')}"
                        + (f" (ngưỡng riêng nhãn {threshold_for(primary_req['category'])})"
                           if primary_req["category"] in LABEL_THRESHOLDS else ""), primary_req)
        else:
            # Chạy thật: kiểm tra TRƯỚC khi thay đổi bất cứ gì (tạo ICD liên kết/phụ...) rằng hồ sơ gốc đủ điều kiện
            # để Cập nhật thư + đóng bằng 1 lần Ghi lại. Không đủ (còn thư thật khác, không phải chủ hồ sơ...) thì
            # bỏ qua cả mail, không làm dở dang — tránh tạo ICD liên kết rồi không đóng được hồ sơ gốc.
            if not DRY_RUN and CAP_NHAT_THU_ENABLED and primary_req.get("incident_status_id") is not None:
                print("  Đang kiểm tra hồ sơ (thư chưa xử lý, chủ hồ sơ) trước khi xử lý...")
                # trang đang mở đúng hồ sơ + đã có nội dung thư chính -> precheck khỏi tải lại trang / đọc lại thư
                pre_plan = precheck(page, CCS_BASE_URL, customer_id, incident_id, mail_id,
                                    primary_req["incident_status_id"], username,
                                    reuse_page=True, known_texts={str(mail_id): mail_raw})
                _cnt.lap("kiểm tra hồ sơ")
                if not pre_plan["ok"]:
                    print(f"  [CẬP NHẬT THƯ - ĐỂ NV] {pre_plan['reason']} — chưa đụng gì trên hồ sơ.")
                    log_rows.append({**item, **mail, **primary_req,
                                     "applied": "CAN_NV_XEM_NHIEU_THU" if pre_plan.get("multi") else "CAN_NV_XEM",
                                     "reasoning": pre_plan["reason"][:300]})
                    # Chưa đụng gì trên hồ sơ nên chuyển cho NV được (trừ khi hồ sơ không do tài khoản luồng giữ).
                    if not pre_plan.get("owner"):
                        try_handoff(f"luồng tự động không xử lý được: {pre_plan['reason'][:120]}", primary_req)
                    else:
                        mark_not_mine(incident_id)
                    return
                if pre_plan.get("extra_requests"):
                    requests = requests + pre_plan["extra_requests"]     # chuyển theo Work nhãn ở ICD này (như yêu cầu phụ)
                if not _cnt._on_profile(page, incident_id):   # precheck chỉ đọc thư ở tab riêng; lệch trang thì mới về lại
                    goto_support_page(page, customer_id, incident_id)
                    open_incident_detail(page, incident_id)
            primary_link = (
                find_link(icd_rows_now(), primary_req["category"], exclude_incident_id=incident_id, chooser=choose_icd)
                if primary_req["category"] in PURCHASE_FAMILY_CATEGORIES else None
            )
            ambiguous = bool(primary_link and primary_link.get("_ambiguous"))
            if ambiguous:
                # nhiều NV, không phân định được -> chuyển NV xử lý chung (như mục 12.2); không tìm sang hồ sơ khác
                why = f"ICD liên kết: nhiều ICD phù hợp của các NV khác nhau – {primary_link['why']}"
                if DRY_RUN:
                    print(f"  [DRY_RUN] Sẽ chuyển NV xử lý chung: {why}")
                elif try_handoff(why, primary_req):
                    return
                primary_link = None                  # chưa cấu hình chuyển NV -> chuyển Work của nhãn như bình thường
            if primary_link:
                desc = with_mail_link(link_description(), mail_id)
                link_wk = link_work_for(primary_req["category"])
                close_id, close_code = link_close_status(primary_req["category"])
                if DRY_RUN:
                    print(f"  [DRY_RUN] KH đã có ICD '{primary_link['description'][:50]}' đang mở "
                          f"(NV {primary_link['handler']}) — sẽ tạo ICD liên kết Work={link_wk} thay vì chuyển "
                          f"bình thường, rồi đóng Incident gốc bằng {close_code}.")
                    log_rows.append({**item, **mail, **primary_req, "applied": "DRY_RUN_WOULD_LINK_ICD",
                                      "linked_to_handler": primary_link["handler"]})
                else:
                    print_link_target(primary_link)
                    if not link_to_existing_icd(page, desc, primary_link["handler"], link_wk, customer_id, incident_id, mail_id,
                                                primary_req["category"]):
                        raise LinkAssignFailed("không tạo được ICD liên kết — chưa đóng hồ sơ gốc, NV xử lý tay")
                    created_icd = True
                    log_rows.append({**item, **mail, **primary_req, "applied": "LINKED_ICD",
                                      "linked_to_handler": primary_link["handler"]})
                targets.append((incident_id, primary_req, close_id))
            else:
                other = (link_other_profile(primary_req, mail_msts)
                         if primary_req["category"] in PURCHASE_FAMILY_CATEGORIES and LINK_OTHER_PROFILES != "off"
                         and not ambiguous else None)
                if other == "HANDED_OFF":
                    return
                if other:
                    created_icd = True
                    targets.append((incident_id, primary_req, other))
                else:
                    targets.append((incident_id, primary_req, primary_req.get("incident_status_id")))

        for extra in requests[1:]:
            if not is_confident(extra):
                continue  # bỏ qua hoàn toàn yêu cầu phụ này — không tạo ICD gì cho nó

            # Yêu cầu phụ (khách hỏi thêm việc khác: kỹ thuật, gia hạn, cấp lại…) KHÔNG ưu tiên NV gửi thư – NV đó chỉ
            # nhận việc khách đang trả lời (yêu cầu chính); yêu cầu phụ theo Work cấu hình của nhãn hoặc ICD phụ (19/11)
            extra_link = (
                find_related_open_icd(icd_rows_now(), extra["category"], mail_msts=mail_msts,
                                      staff_of=lambda w: get_work_staff(page, w), chooser=choose_icd)
                if extra["category"] in PURCHASE_FAMILY_CATEGORIES else None
            )
            if extra_link and extra_link.get("_ambiguous"):
                # yêu cầu phụ, không phân định được NV -> tạo ICD phụ về Work của nhãn
                print(f"  (Yêu cầu phụ {extra['category']}: không nối ICD liên kết, tạo ICD phụ về Work của nhãn)")
                extra_link = None
            if extra_link:
                desc = with_mail_link(extra.get("_mail_text") or link_description(), extra.get("_mail_id") or mail_id)
                extra_wk = link_work_for(extra["category"])
                if DRY_RUN:
                    print(f"  [DRY_RUN] Yêu cầu phụ {extra['category']}: KH đã có ICD "
                          f"'{extra_link['description'][:50]}' đang mở (NV {extra_link['handler']}) — "
                          f"sẽ tạo ICD liên kết Work={extra_wk} thay vì tạo ICD phân loại bình thường.")
                    log_rows.append({**item, **mail, **extra, "applied": "DRY_RUN_WOULD_LINK_ICD",
                                      "linked_to_handler": extra_link["handler"]})
                else:
                    print_link_target(extra_link)
                    if not link_to_existing_icd(page, desc, extra_link["handler"], extra_wk, customer_id, incident_id,
                                                extra.get("_mail_id") or mail_id, extra["category"]):
                        raise LinkAssignFailed("không tạo được ICD liên kết cho yêu cầu phụ — NV xử lý tay")
                    created_icd = True
                    log_rows.append({**item, **mail, **extra, "applied": "LINKED_ICD",
                                      "linked_to_handler": extra_link["handler"]})
                continue  # yêu cầu phụ đã xử lý xong qua liên kết, không cần tạo ICD phân loại riêng

            if DRY_RUN:
                print(f"  [DRY_RUN] Sẽ tạo ICD phụ cho yêu cầu {extra['category']}: {extra.get('reasoning')} "
                      f"(chưa tạo thật — NV tự tạo tay để duyệt, hoặc bật RPA_DRY_RUN=0 khi đã tin tưởng)")
                log_rows.append({**item, **mail, **extra, "applied": "DRY_RUN_WOULD_CREATE_ICD"})
                continue
            extra_mail = extra.get("_mail_id") or mail_id
            # link thư ở đầu mô tả: NV mở thư ngay + nhận ra ICD phụ đã tạo khi làm lại hồ sơ kẹt (30/11)
            description = with_mail_link(f"[AI] {extra['category']}: {extra.get('reasoning', '')}\n\n"
                                         f"{extra.get('_mail_text') or link_description()}", extra_mail)
            new_incident_id = create_additional_icd(page, description, extra.get("work_id"), customer_id, incident_id,
                                                    extra_mail, extra["category"])
            if new_incident_id == "":      # CCS báo tạo thành công, chỉ không đọc được mã -> không chuyển NV
                created_icd = True
                log_rows.append({**item, **mail, **extra, "applied": "CREATED_ICD_NO_ID"})
            elif new_incident_id:
                created_icd = True
                print(f"  [ĐÃ TẠO ICD PHỤ] Incident_Id={new_incident_id} cho yêu cầu {extra['category']}")
                targets.append((new_incident_id, extra, extra.get("incident_status_id")))
            else:
                # không chắc ICD phụ đã có -> KHÔNG đóng hồ sơ gốc (yêu cầu phụ có thể bị sót), chuyển cả hồ sơ cho NV
                log_rows.append({**item, **mail, **extra, "applied": "NEEDS_MANUAL_EXTRA_ICD"})
                raise LinkAssignFailed(f"không xác nhận được ICD {extra['category']} cho yêu cầu phụ đã tạo chưa — "
                                       f"NV kiểm tra ICD đó rồi xử lý hồ sơ")

        # PHA B — chọn Trạng thái xử lý + Lưu cho từng ICD trong targets. Sau lần Lưu đầu tiên
        # trang sẽ điều hướng rời đi, nên với các ICD tiếp theo phải mở lại Support.aspx trước.
        close_with = None  # (status_id, mã) để Cập nhật thư đóng hồ sơ gốc — chỉ khi hồ sơ gốc đã Lưu lần 1
        for idx, (target_incident_id, req, status_id) in enumerate(targets):
            if idx > 0:
                goto_support_page(page, customer_id, target_incident_id)
                open_incident_detail(page, target_incident_id)

            if status_id is None:
                print(f"  [CẢNH BÁO] Nhãn {req['category']} không có incident_status_id map sẵn — bỏ qua.")
                print(f"  💡 Gợi ý: điền 'Mã trạng thái xử lý' cho nhãn {req['category']} (tab Cấu hình → Nhãn phân loại).")
                log_rows.append({**item, "incident_id_target": target_incident_id, **mail, **req,
                                  "applied": "SKIPPED_NO_MAPPING"})
                if target_incident_id == incident_id:  # hồ sơ gốc: nhãn chưa có mã → chuyển NV (nếu đã cấu hình)
                    try_handoff(f"nhãn {req['category']} chưa có mã trạng thái", req)
                continue

            if target_incident_id == incident_id and pre_plan is not None:
                # HỒ SƠ GỐC, chạy thật + Cập nhật thư bật: cập nhật mọi thư → dán nội dung thư vào NKXL → chọn
                # trạng thái → Ghi lại ĐÚNG 1 LẦN (lần lưu trạng thái đã đóng/chuyển hồ sơ nên không thể lưu lần 2).
                code = status_code_for(status_id, req)
                # Từ sau precheck chưa thao tác gì trên trang (nhãn ngoài nhóm mua/gia hạn: không đọc DS ICD, không mở popup
                # Tạo ICD, không sang hồ sơ khác; chỉ 1 yêu cầu) -> Cập nhật thư dùng luôn trang, khỏi tải lại hồ sơ.
                pre_plan["page_ready"] = (len(targets) == 1 and not created_icd and len(requests) == 1
                                          and req["category"] not in PURCHASE_FAMILY_CATEGORIES)
                _cnt.lap("ICD liên kết/phụ")
                result = cap_nhat_thu(page, CCS_BASE_URL, customer_id, incident_id, mail_id, status_id, code,
                                      False, login_user=username, plan=pre_plan)
                ok = result["applied"] == "CAP_NHAT_THU_OK"
                # Dòng phân loại (để feedback_review đối soát) + dòng chi tiết Cập nhật thư (category trống).
                log_rows.append({**item, "incident_id_target": target_incident_id, **mail, **req,
                                  "applied": "True" if ok else result["applied"]})
                log_rows.append({**item, "incident_id_target": incident_id, "subject": mail["subject"],
                                  "incident_status_id": status_id,
                                  **{k: v for k, v in result.items() if k in ("applied", "reasoning", "body")}})
                if ok:
                    clear_retry(incident_id)
                    _remember("mails", mail_id, incident_id)   # ICD khác của cùng thư này đến sau -> đóng trùng, không làm lại
                    close_duplicates(page, customer_id, incident_id, result.get("merged") or [], icd_rows_for_dups(result), username,
                                     log_rows, item, False)
                else:
                    # THỬ LẠI → CHUYỂN NV: thử lại ở các lượt sau (cả khi đã tạo ICD liên kết/phụ: lần sau nhận ra ICD
                    # đã tạo, không tạo trùng – 30/11; thư đã cập nhật thì gặp lại ở dạng hồ sơ kẹt); quá MAX_RETRIES
                    # lần → chuyển hồ sơ cho NV; không chuyển được / chưa cấu hình → ghi manual_incidents.txt.
                    n = bump_retry(incident_id)
                    permanent = PERMANENT_ERROR_RE.search(result.get("reasoning") or "")
                    if permanent:
                        print(f"  [KHÔNG THỬ LẠI] CCS từ chối vì '{permanent.group(0)}' – thử lại vẫn vậy, chuyển NV ngay.")
                    if n <= MAX_RETRIES and not permanent:
                        print(f"  [THỬ LẠI] Lỗi lần {n}/{MAX_RETRIES + 1} — lượt chạy sau sẽ thử lại hồ sơ này"
                              + (" (ICD liên kết/phụ đã tạo sẽ không tạo lại)." if created_icd else "."))
                    else:
                        why = (f"CCS yêu cầu: {permanent.group(0)}" if permanent else f"lỗi {n} lần liên tiếp")
                        if permanent and "xác minh số điện thoại" in permanent.group(0).lower():
                            reason = PHONE_BLOCK_REASON
                        else:
                            reason = f"luồng tự động không đóng được hồ sơ ({why}): {(result.get('reasoning') or '')[:100]}"
                        handed = try_handoff(reason, req)
                        if not handed:
                            mark_manual_incident(incident_id)
                continue

            note = f"[AI phân loại: {req['category']}, conf={req.get('confidence')}] {req.get('reasoning', '')}"
            applied = apply_classification(page, status_id, note)
            log_rows.append({**item, "incident_id_target": target_incident_id, **mail, **req,
                              "applied": "DRY_RUN" if DRY_RUN else str(applied)})
            if applied and target_incident_id == incident_id:
                close_with = (status_id, status_code_for(status_id, req))

        # Chế độ DRY_RUN: chỉ ĐỌC để ghi log "Cập nhật thư sẽ làm gì" (chạy thật thì đã xử lý ở PHA B ở trên,
        # trong cùng 1 lần Ghi lại) — xem cap_nhat_thu.py. Không ném lỗi ra ngoài.
        if close_with and CAP_NHAT_THU_ENABLED and DRY_RUN:
            result = cap_nhat_thu(page, CCS_BASE_URL, customer_id, incident_id, mail_id,
                                  close_with[0], close_with[1], DRY_RUN, login_user=username)
            # category để trống: feedback_review.py chỉ đối soát các dòng phân loại, không đối soát dòng này.
            # "body" = nội dung sẽ dán/đã dán vào NKXL (đã che mật khẩu, bị cắt như các dòng log khác).
            log_rows.append({**item, "incident_id_target": incident_id, "subject": mail["subject"],
                              "incident_status_id": close_with[0],
                              **{k: v for k, v in result.items() if k in ("applied", "reasoning", "body")}})
            if result.get("applied") == "DRY_RUN_WOULD_CAP_NHAT_THU":
                close_duplicates(page, customer_id, incident_id, result.get("merged") or [], icd_rows_for_dups(result), username,
                                 log_rows, item, True)

    # Lỗi ở 1 mail (phần tử không bấm được, không đọc được danh sách ICD...) CHỈ bỏ qua mail đó rồi làm
    # tiếp mail sau. Trước đây 1 mail lỗi làm sập cả lượt, mà mail đó vẫn nằm trong hàng đợi nên 5 phút
    # sau lỗi y hệt và các mail phía sau không bao giờ được xử lý.
    # Lỗi phân loại AI (cả Claude lẫn Gemini đều hỏng) KHÔNG bắt ở đây — đó là lỗi hệ thống, để lan ra
    # main() dừng lượt.
    consecutive_errors = 0
    # Mỗi lượt chỉ chạy tối đa RPA_MAX_RUN_MINUTES phút (mặc định 10) để KHÔNG kéo qua chu kỳ lịch (15 phút) và không bị
    # Windows cắt ngang giữa chừng một hồ sơ: hết giờ thì ngừng BẮT ĐẦU hồ sơ mới, các hồ sơ còn lại để lượt sau.
    try:
        max_run_seconds = float(os.environ.get("RPA_MAX_RUN_MINUTES", "10")) * 60
    except ValueError:
        max_run_seconds = 600.0
    run_started = time.monotonic()

    def handle_stuck(sitem):
        """Hồ sơ kẹt: thư đã cập nhật, hồ sơ chưa đóng. NV không tự xử lý Work 126 nên kẹt = tool làm dở (mất mạng, server
        khởi động lại...) -> AI xử lý tiếp bằng luồng thường (30/11; trước đây chuyển NV): thư đã xử lý chung ở ICD khác thì
        đóng trùng; ICD liên kết / phụ đã tạo ở lần làm dở thì không tạo lại; bỏ qua Cập nhật thư chính (đã cập nhật).
        Lỗi: thử lại ở lượt sau, quá MAX_RETRIES lần (hoặc lỗi nghiệp vụ) thì chuyển NV như cũ."""
        sid, scid = sitem["incident_id"], sitem["customer_id"]
        try:
            process_item(sitem, stuck=True)
            clear_retry(f"stuck:{sid}")
        except (PlaywrightError, IcdListUnreadable) as e:
            detail = str(e) if isinstance(e, IcdListUnreadable) else playwright_error_summary(e)
            print(f"  [LỖI Ở HỒ SƠ KẸT] {sid}: {detail} (tại {error_location(e)})")
            log_rows.append({**sitem, "applied": "ERROR_SKIPPED", "reasoning": detail[:300]})
            n = bump_retry(f"stuck:{sid}")
            if DRY_RUN or not HANDOFF_USERS or (n <= MAX_RETRIES and not isinstance(e, LinkAssignFailed)):
                return
            res = hand_off(page, CCS_BASE_URL, sid, pick_user(),
                           detail[:160] if isinstance(e, LinkAssignFailed) else f"hồ sơ kẹt, luồng tự động lỗi {n} lần: "
                           f"{detail[:90]}", False, customer_id=scid, scope="today")
            log_rows.append({**sitem, "incident_id_target": sid, "applied": res["applied"], "reasoning": res["reasoning"]})
            if res["applied"] == "HANDOFF_OK":
                advance_user()
                clear_retry(f"stuck:{sid}")
                clear_retry(sid)
                unmark_manual_incident(sid)
        _cnt.lap_summary()

    def run_stuck(group):
        for sitem in group:
            _checkpoint()
            start_row = len(log_rows)
            if not ONLY_INCIDENT and max_run_seconds > 0 and time.monotonic() - run_started > max_run_seconds:
                break
            sid = sitem["incident_id"]
            if hang_count(sid) >= 2:
                print(f"\n--- Hồ sơ KẸT {sid}: đã treo {hang_count(sid)} lần → bỏ qua, để NV xử lý tay "
                      "(xóa khỏi hang_state.json để thử lại).")
                log_rows.append({**sitem, "incident_id_target": sid, "applied": "CAN_NV_XEM",
                                 "reasoning": f"hồ sơ kẹt xử lý bị treo {hang_count(sid)} lần — NV xử lý tay"})
                continue
            try:
                handle_stuck(sitem)
                clear_hang(sid)
            except Exception as e:  # noqa: BLE001 — 1 hồ sơ kẹt lỗi không được làm dừng cả lượt
                print(f"  [LỖI] Xử lý hồ sơ kẹt {sid}: {str(e).splitlines()[0][:150] if str(e).strip() else type(e).__name__}")
            _item_done(sitem, log_rows[start_row:], "stuck")
            write_log_rows(log_rows, quiet=True)

    # Hồ sơ từng bị treo (CCS không phản hồi) làm SAU CÙNG để không chặn các hồ sơ khác
    stuck_first = [s for s in stuck_items if hang_count(s["incident_id"]) == 0]
    stuck_later = [s for s in stuck_items if hang_count(s["incident_id"]) > 0]
    items = [it for it in items if hang_count(it["incident_id"]) == 0] + [it for it in items if hang_count(it["incident_id"]) > 0]
    run_stuck(stuck_first)
    for pos, item in enumerate(items):
        _checkpoint()
        start_row = len(log_rows)
        if not ONLY_INCIDENT and max_run_seconds > 0 and time.monotonic() - run_started > max_run_seconds:
            print(f"\n[HẾT THỜI GIAN LƯỢT] Đã chạy {(time.monotonic() - run_started) / 60:.0f} phút — còn "
                  f"{len(items) - pos}/{len(items)} hồ sơ để lượt sau.")
            break
        try:
            switch_ccs_if_slow(page, username, password)     # CCS đang chậm liên tục -> đăng nhập lại sang ccs2 / ccs
        except Exception as se:  # noqa: BLE001 — chuyển địa chỉ lỗi: thử đăng nhập lại theo thứ tự thường, không được thì dừng lượt
            print(f"  [CCS] Chuyển địa chỉ lỗi: {str(se).splitlines()[0][:150] if str(se).strip() else type(se).__name__}")
            page.context.clear_cookies()
            login(page, username, password)
        inc_id = item["incident_id"]
        hc = hang_count(inc_id)
        if hc >= 2:
            # Xử lý hồ sơ này đã treo >= 2 lần: KHÔNG xử lý nữa. Chuyển cho NV (nếu đã cấu hình); treo >= 3 lần (cả chuyển cũng treo) → bỏ qua.
            print(f"\n── Hồ sơ {inc_id} (KH {item['customer_id']}) · {datetime.datetime.now():%H:%M:%S} · "
                  f"{support_url(item['customer_id'], inc_id)}")
            if hc >= 3 or DRY_RUN or not HANDOFF_USERS:
                why = ("cả việc chuyển NV cũng bị treo" if hc >= 3 else "chưa cấu hình chuyển NV" if not HANDOFF_USERS else "chế độ thử")
                print(f"  [HỒ SƠ TREO {hc} LẦN] {why} → bỏ qua, để NV xử lý tay (xóa khỏi hang_state.json để thử lại).")
                log_rows.append({**item, "incident_id_target": inc_id, "applied": "CAN_NV_XEM",
                                 "reasoning": f"hồ sơ xử lý bị treo {hc} lần ({why}) — NV xử lý tay"})
            else:
                print(f"  [HỒ SƠ TREO {hc} LẦN] Không xử lý nữa — chuyển cho NV xử lý tay.")
                try:
                    res = hand_off(page, CCS_BASE_URL, inc_id, pick_user(), f"luồng tự động bị treo {hc} lần ở hồ sơ này", False,
                                   customer_id=item["customer_id"])
                    log_rows.append({**item, "incident_id_target": inc_id, "applied": res["applied"], "reasoning": res["reasoning"]})
                    if res["applied"] == "HANDOFF_OK":
                        advance_user()
                        clear_hang(inc_id)
                        clear_retry(inc_id)
                except Exception as he:  # noqa: BLE001 — chuyển NV lỗi không được làm dừng lượt
                    print(f"  [CHUYỂN NV - LỖI] {he}")
            write_log_rows(log_rows, quiet=True)
            continue
        try:
            process_item(item)
            clear_hang(inc_id)          # xử lý xong không treo → xóa số lần treo cũ (nếu có)
            consecutive_errors = 0
        except (PlaywrightTimeoutError, PlaywrightError, IcdListUnreadable) as e:
            business = isinstance(e, LinkAssignFailed)   # lỗi nghiệp vụ của riêng hồ sơ này, không phải CCS / VPN hỏng
            if not business:
                consecutive_errors += 1
            detail = str(e) if isinstance(e, IcdListUnreadable) else playwright_error_summary(e)
            print(f"  [LỖI Ở MAIL NÀY] Incident {item['incident_id']}: {detail} "
                  f"(tại {error_location(e)}) — bỏ qua mail này, chuyển sang mail kế tiếp.")
            log_rows.append({**item, "applied": "ERROR_SKIPPED", "reasoning": detail[:300]})
            # Lỗi lặp lại ở nhiều lượt → chuyển hồ sơ cho NV (nếu đã cấu hình), thay vì lặp mãi mỗi 15 phút.
            # Riêng LinkAssignFailed (không giao được ICD liên kết) chuyển luôn, không cần thử lại.
            n_err = bump_retry(item["incident_id"])
            if (not DRY_RUN and HANDOFF_USERS
                    and (n_err > MAX_RETRIES or isinstance(e, LinkAssignFailed))):
                try:
                    res = hand_off(page, CCS_BASE_URL, item["incident_id"], pick_user(),
                                   detail[:160] if business else f"luồng tự động lỗi {n_err} lần: {detail[:90]}", False,
                                   customer_id=item["customer_id"])
                    if res["applied"] == "HANDOFF_OK":
                        advance_user()
                        clear_retry(item["incident_id"])
                    log_rows.append({**item, "incident_id_target": item["incident_id"], "applied": res["applied"],
                                     "reasoning": res["reasoning"]})
                except Exception as he:  # noqa: BLE001 — chuyển NV lỗi không được làm dừng lượt chạy
                    print(f"  [CHUYỂN NV - LỖI] {he}")
            if consecutive_errors >= 2:
                if _ccs_switch_wanted and _ccs_hosts_in_order()[0] != CCS_BASE_URL:
                    # Lỗi do địa chỉ CCS hiện tại chậm/hết giờ chờ: hồ sơ kế tiếp sẽ chạy trên địa chỉ khác, chưa dừng lượt
                    consecutive_errors = 0
                    write_log_rows(log_rows, quiet=True)
                    continue
                # 2 mail liên tiếp cùng lỗi → nhiều khả năng lỗi hệ thống (VPN rớt, CCS đổi giao diện):
                # dừng lượt chạy, không mất thêm 30s/mail cho các mail còn lại.
                _item_done(item, log_rows[start_row:])
                raise
        _cnt.lap_summary()          # 1 dòng '[t] mở hồ sơ 21s · đọc thư 6s · …' – đo bước nào chậm
        _item_done(item, log_rows[start_row:])
        # Ghi log NGAY sau mỗi hồ sơ (không đợi hết lượt): nếu tiến trình bị giám sát ngắt vì treo thì không mất log đã xử lý
        write_log_rows(log_rows, quiet=True)

    run_stuck(stuck_later)      # hồ sơ kẹt từng bị treo: làm sau cùng, sau các hồ sơ khác
    if ON_PASS_DONE:
        ON_PASS_DONE(len(items), len(stuck_items))


def run_loop(every_minutes: float, once: bool, sleep):
    """Bản web: đăng nhập CCS 1 lần, quét hàng đợi mỗi every_minutes phút tới khi bấm Dừng / tới giờ tắt (lịch).
    Lỗi CCS / mạng / AI -> ghi log, đăng nhập lại, đợi vòng sau (KHÔNG dừng task). CCS từ chối đăng nhập -> dừng hẳn.
    sleep(giây): hàm chờ của web (ném InterruptedError khi bấm Dừng)."""
    username, password = load_ccs_credentials()
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=HEADLESS)
        context = browser.new_context()
        page = context.new_page()
        page.set_default_timeout(60000)     # không có supervisor như desktop: không thao tác nào chờ quá 60 giây
        logged = False
        logged_at = 0.0
        try:
            while True:
                log_rows = []
                try:
                    _checkpoint()
                    # phiên CCS hết hạn sau ~35-45 phút (log 313) -> chủ động đăng nhập lại mỗi 30 phút
                    if logged and time.monotonic() - logged_at > RELOGIN_MINUTES * 60:
                        print(f"(đăng nhập lại CCS định kỳ {RELOGIN_MINUTES} phút để phiên không hết hạn)")
                        logged = False
                    if not logged:
                        print("Đăng nhập CCS...")
                        context.clear_cookies()
                        login(page, username, password)
                        logged = True
                        logged_at = time.monotonic()
                    run_pass(page, log_rows, username, password)
                except (InterruptedError, KeyboardInterrupt, LoginFailed):
                    raise
                except (PlaywrightTimeoutError, PlaywrightError) as e:
                    print(f"[-] Lỗi trình duyệt / CCS: {playwright_error_summary(e)} (tại {error_location(e)}) "
                          f"– đăng nhập lại ở vòng sau.")
                    logged = False
                    if page.is_closed():
                        page = context.new_page()
                        page.set_default_timeout(60000)
                except Exception as e:  # noqa: BLE001 – lỗi AI / CCS không vào được: đợi vòng sau
                    first_line = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
                    print(f"[-] Lỗi: {type(e).__name__}: {first_line[:300]} (tại {error_location(e)}) – thử lại ở vòng sau.")
                    logged = False
                finally:
                    write_log_rows(log_rows, quiet=True)
                if once:
                    break
                sleep(every_minutes * 60)
        finally:
            try:
                browser.close()
            except Exception:  # noqa: BLE001
                pass
