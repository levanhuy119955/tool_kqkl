"""
Chuyển hồ sơ cho NV khác khi AI không tự xử lý được (AI chưa chắc / nhãn chưa có mã trạng thái), thay vì để nguyên
trong hàng đợi. Làm giống luồng "bàn giao việc 59" của tool PPC: ở trang hàng đợi Work 126 → tick đúng hồ sơ → nút
"Chuyển ICD" → popup: chọn người nhận → "Chuyển" → kiểm tra hồ sơ đã biến mất khỏi hàng đợi.

Cấu hình (biến môi trường, đặt trong run_rpa_auto.bat hoặc ở giao diện Mail AI → tab Điều khiển):
    RPA_HANDOFF_USERS   danh sách tài khoản nhận, cách nhau dấu phẩy (vd "HuyLV,AnhNH"); chia VÒNG TRÒN. TRỐNG = TẮT
                        tính năng (hồ sơ để nguyên trong hàng đợi như trước).
    RPA_HANDOFF_DEPT    (tuỳ chọn) value của phòng trong popup Chuyển (vd 80 = AC1). Trống = giữ phòng mặc định của popup;
                        NV nhận thuộc phòng khác thì phải đặt.
RPA_DRY_RUN=1: chỉ ghi log "sẽ chuyển cho ...", không thao tác.
"""
import json
import os
import re
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError

from ._paths import DATA_DIR
from .cap_nhat_thu import _icd_handler, _open_profile

BASE_DIR = DATA_DIR
WORK_ID = 126
HANDOFF_USERS = [u.strip() for u in os.environ.get("RPA_HANDOFF_USERS", "").split(",") if u.strip()]
HANDOFF_DEPT = os.environ.get("RPA_HANDOFF_DEPT", "").strip()
STATE_PATH = BASE_DIR / "handoff_state.json"   # vị trí người nhận kế tiếp (chia vòng tròn)
MOVE_BTN = "img.MoveICD, img[data-content='Chuyển ICD'], img[onclick*='OpenMoveICDPage']"

_TICK_ONLY_JS = """(els, want) => els.forEach(el => {
    const on = (el.id || '') === want;
    if (el.checked !== on) { el.checked = on; el.dispatchEvent(new Event('change', { bubbles: true })); }
})"""


def pick_user() -> str | None:
    """Người nhận kế tiếp (vòng tròn). None nếu chưa cấu hình."""
    if not HANDOFF_USERS:
        return None
    try:
        pointer = int(json.loads(STATE_PATH.read_text(encoding="utf-8")).get("pointer", 0))
    except (OSError, ValueError):
        pointer = 0
    return HANDOFF_USERS[pointer % len(HANDOFF_USERS)]


def advance_user():
    """Gọi sau khi chuyển THÀNH CÔNG để lần sau sang người kế tiếp."""
    try:
        pointer = int(json.loads(STATE_PATH.read_text(encoding="utf-8")).get("pointer", 0))
    except (OSError, ValueError):
        pointer = 0
    try:
        STATE_PATH.write_text(json.dumps({"pointer": (pointer + 1) % max(len(HANDOFF_USERS), 1)}), encoding="utf-8")
    except OSError:
        pass


def _acc_matches(text: str, acc: str) -> bool:
    """Khớp ĐÚNG tài khoản. Ô chọn người nhận trong popup 'Chuyển ICD' hiển thị 'TàiKhoản [Họ tên]', vd
    'PhuongDM [Đào Thị Mai Phương]' — TÀI KHOẢN ĐỨNG TRƯỚC, họ tên nằm trong ngoặc. Họ tên của người khác có thể trùng tên tài
    khoản ('PhuongDM_xoathu [PhuongDM]'), nên KHÔNG được coi chữ trong ngoặc là tài khoản. Chỉ so phần đứng trước
    ' [' / ' (' / ' - ' với acc, chính xác, không phân biệt hoa/thường."""
    t = re.sub(r"\s+", " ", text or "").strip().lower()
    a = acc.strip().lower()
    if not t or not a:
        return False
    return re.split(r"\s*[\[\(]|\s-\s", t)[0].strip() == a


def select_scope(page, scope: str = "P"):
    """Chọn mục lọc của hàng đợi: 'P' = Chưa xử lý (thư chưa cập nhật); 'today' = Trong ngày (gồm cả hồ sơ đã cập nhật thư
    nhưng CHƯA đóng — không còn ở mục 'Chưa xử lý')."""
    if scope == "today":
        radio = page.get_by_role("radio", name=re.compile(r"Trong ng[àa]y", re.IGNORECASE)).first
        try:
            radio.check(timeout=10000)
        except PlaywrightError:
            try:
                radio.evaluate("e => e.click()")
            except PlaywrightError:
                return False
    else:
        radio = page.query_selector("input[type=radio][value='P']")
        if radio:
            try:
                radio.check(timeout=10000)
            except PlaywrightError:
                radio.evaluate("e => e.click()")
    page.wait_for_timeout(2500)
    return True


def _open_queue(page, base_url: str, scope: str = "P"):
    """Mở hàng đợi Work 126, chọn mục lọc (mặc định 'Chưa xử lý', như get_queue_items của rpa_process_queue.py)."""
    page.goto(f"{base_url}/Managements/MasterPage/ListVer2.aspx?Work_Id={WORK_ID}&F=203",
              wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(2000)
    select_scope(page, scope)


def hand_off(page, base_url: str, incident_id: str, target_user: str, reason: str, dry_run: bool,
             customer_id: str | None = None, scope: str = "P") -> dict:
    """Chuyển hồ sơ cho target_user. Trả về {"applied": ..., "reasoning": ...}:
    HANDOFF_OK / DRY_RUN_WOULD_HANDOFF / HANDOFF_LOI. Không ném lỗi ra ngoài."""
    if dry_run:
        msg = f"Sẽ chuyển hồ sơ cho {target_user} ({reason})"
        print(f"  [DRY_RUN] {msg}.")
        return {"applied": "DRY_RUN_WOULD_HANDOFF", "reasoning": msg}

    def fail(text: str) -> dict:
        msg = f"Chuyển cho {target_user} THẤT BẠI: {text} — hồ sơ vẫn ở hàng đợi, NV xử lý tay"
        print(f"  [CHUYỂN NV - LỖI] {msg}")
        return {"applied": "HANDOFF_LOI", "reasoning": msg}

    try:
        _open_queue(page, base_url, scope)
        boxes = page.locator("input[id^='ckbdata']")
        target_id = f"ckbdata{incident_id}"
        if page.locator(f"input[id='{target_id}']").count() == 0 and scope != "today":
            # thư đã được cập nhật (vd CCS từ chối Ghi lại sau bước cập nhật thư) -> hồ sơ rời mục 'Chưa xử lý', nằm ở 'Trong ngày'
            select_scope(page, "today")
        if page.locator(f"input[id='{target_id}']").count() == 0:
            ids = boxes.evaluate_all("els => els.slice(0, 5).map(e => e.id)")
            return fail(f"không thấy ô tick của hồ sơ {incident_id} trong hàng đợi (các ô thấy được: {ids})")
        boxes.evaluate_all(_TICK_ONLY_JS, target_id)
        page.wait_for_timeout(300)

        move_btns = page.locator(MOVE_BTN)
        if move_btns.count() == 0:
            return fail("không thấy nút 'Chuyển ICD' trên trang hàng đợi")
        btn = move_btns.first
        try:
            onclick = btn.evaluate("el => (el.getAttribute('onclick') || '').slice(0, 160)")
        except PlaywrightError:
            onclick = "?"
        # Nút có thể bị ẩn (không cuộn tới / không bấm được theo kiểu người dùng) → thử bấm thường rồi bấm bằng JS
        # (kích hoạt đúng onclick OpenMoveICDPage của nút). Không dùng scroll_into_view_if_needed (treo 30s khi nút ẩn).
        popup = None
        chosen_text = ""
        for how in ("click", "js"):
            try:
                with page.expect_popup(timeout=8000) as info:
                    if how == "click":
                        btn.click(timeout=4000, force=True)
                    else:
                        btn.evaluate("el => el.click()")
                popup = info.value
                break
            except PlaywrightError:
                continue
        if popup is None:
            return fail(f"bấm nút 'Chuyển ICD' không mở được popup (onclick={onclick!r})")
        popup.on("dialog", lambda d: d.accept())  # hộp thoại xác nhận của CCS (nếu có): đồng ý
        try:
            popup.wait_for_load_state("domcontentloaded")
            page.wait_for_timeout(1000)
            if HANDOFF_DEPT:
                ddl_dept = popup.locator("#ddlDepartment")
                if ddl_dept.input_value() != HANDOFF_DEPT:
                    ddl_dept.select_option(HANDOFF_DEPT)
                    page.wait_for_timeout(2000)
            ddl_user = popup.locator("#ddlUserDepartment")
            ddl_user.wait_for(state="visible", timeout=6000)
            # Danh sách người nhận nạp lại bằng AJAX sau khi đổi phòng → đọc lại tối đa ~8s cho đến khi thấy người nhận.
            options, match = [], None
            for _ in range(16):
                options = ddl_user.locator("option").evaluate_all(
                    "os => os.map(o => [o.value, (o.text || '').replace(/\\s+/g, ' ').trim()])")
                match = next((i for i, (v, t) in enumerate(options) if v and _acc_matches(t, target_user)), None)
                if match is not None:
                    break
                popup.wait_for_timeout(500)
            if match is None:
                try:
                    dept_now = popup.locator("#ddlDepartment").input_value()
                except PlaywrightError:
                    dept_now = "?"
                sample = [t for _, t in options if t][:8]
                return fail(f"không có tài khoản '{target_user}' trong danh sách người nhận của popup Chuyển "
                            f"(phòng đang chọn: {dept_now!r}; {len(options)} mục, ví dụ: {sample}; "
                            f"NV thuộc phòng khác thì đặt RPA_HANDOFF_DEPT)")
            # Chọn theo VỊ TRÍ (index), không theo value/nhãn (Playwright khớp cả hai nên có thể chọn nhầm người có tên gần giống,
            # vd 'PhuongDM' và 'PhuongDM_xoathu'), rồi KIỂM TRA lại mục đang chọn — sai người thì KHÔNG bấm Chuyển.
            ddl_user.select_option(index=match)
            page.wait_for_timeout(500)
            chosen_text = ddl_user.evaluate("s => s.selectedIndex >= 0 ? (s.options[s.selectedIndex].text || '').trim() : ''")
            if not _acc_matches(chosen_text, target_user):
                return fail(f"popup chọn nhầm người: đang chọn '{chosen_text}' thay vì '{target_user}' — KHÔNG bấm Chuyển")
            print(f"  (người nhận được chọn trong popup: '{chosen_text}')")
            popup.locator("#btnMove").click()
            page.wait_for_timeout(2000)
        finally:
            try:
                if not popup.is_closed():
                    popup.close()
            except PlaywrightError:
                pass

        # Hồ sơ vừa chuyển phải biến mất khỏi hàng đợi của tài khoản luồng.
        for _ in range(8):
            page.wait_for_timeout(2000)
            _open_queue(page, base_url, scope)
            if page.locator(f"input[id='{target_id}']").count() == 0:
                # Đối chiếu NGƯỜI ĐANG GIỮ hồ sơ sau khi chuyển: phải đúng target_user (không phải tên gần giống).
                if customer_id:
                    try:
                        _open_profile(page, base_url, customer_id, incident_id)
                        owner = (_icd_handler(page, incident_id) or "").strip()
                    except Exception:  # noqa: BLE001 — không đọc được thì không kết luận sai
                        owner = ""
                    if owner and owner.lower() != target_user.strip().lower():
                        return fail(f"hồ sơ đã chuyển NHẦM cho '{owner}' thay vì '{target_user}' — NV chuyển lại bằng tay")
                msg = f"Đã chuyển hồ sơ cho {target_user} (mục chọn: '{chosen_text}') ({reason})"
                print(f"  [ĐÃ CHUYỂN CHO NV] {msg}")
                return {"applied": "HANDOFF_OK", "reasoning": msg}
        return fail("đã bấm Chuyển nhưng hồ sơ vẫn còn trong hàng đợi")
    except Exception as e:  # noqa: BLE001
        first = str(e).strip().splitlines()[0][:160] if str(e).strip() else type(e).__name__
        return fail(first)
