import re
import time
import math
from playwright.sync_api import sync_playwright
from app_config import read_config, chrome_hidden, chrome_args
from ccs_common import open_ccs, host_label, keep_ccs_session, ccs_login_busy, save_ccs_cookies
WORK59_OPTION_TEXT = "Gọi HTKT CKS (59)"
DEPT_AC1_VALUE = "80"               # phòng AC1 trong popup Chuyển ICD (mọi acc đích đều thuộc AC1)
LOGIN_WAIT_SEC = 180                # chờ đăng nhập (kể cả khi phải nhập OTP tay trên Chrome)
MOVE_CONFIRM_SEC = 15               # chờ hồ sơ vừa chuyển biến mất khỏi danh sách

# Mặc định khi config.json chưa có "work59_config" (phải giống load_work59_config trong main_app_v2.py)
DEFAULT_WORK59_CONFIG = {
    "source_users": ["AnhLVb"],
    "target_users": ["AnhNHv", "ChienMTc", "PhuLV"],
    "interval_seconds": 60
}

# Ô tick hồ sơ có id = 'ckbdata' + mã ICD (vd ckbdata170017591) -> dùng id để biết hồ sơ đã chuyển đi chưa
_TASK_ROWS_JS = "els => els.map(el => el.id || '')"
# Bộ lọc work trên trang 'Hỗ trợ kỹ thuật AC thường': nút chọn "Gọi HTKT CKS : <số>" = work 59
WORK59_RADIO_RE = re.compile(r"^\s*Gọi HTKT CKS\s*:", re.IGNORECASE)
# Chẩn đoán: tiêu đề + dòng hồ sơ đầu tiên của danh sách
_LIST_DIAG_JS = """el => { const tr = el.closest('tr'); const tbl = tr ? tr.closest('table') : null;
    const head = tbl ? Array.from(tbl.rows).find(r => r.querySelector('th')) : null;
    const cells = r => r ? Array.from(r.cells).map((c, i) => i + ': ' + (c.innerText || '').trim().slice(0, 30)).join(' | ') : '';
    return [cells(head), cells(tr)]; }"""
_GRID_ROWS_JS = "rows => rows.map(r => Array.from(r.cells).map(c => (c.innerText || '').replace(/\\s+/g, ' ').trim()))"


class BrowserClosedError(RuntimeError):
    pass


def load_live_work59_config():
    """Đọc cấu hình mới nhất từ config.json (%APPDATA%\\PPC_Tool) mỗi chu kỳ -> sửa cấu hình khi đang chạy vẫn có tác dụng"""
    cfg = read_config().get("work59_config")
    return cfg if isinstance(cfg, dict) else dict(DEFAULT_WORK59_CONFIG)


def check_pause_and_stop(stop_event, pause_event):
    """Kiểm tra sự kiện Dừng hẳn hoặc Tạm dừng từ giao diện chính"""
    if stop_event and stop_event.is_set():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
    if pause_event:
        pause_event.wait()
    if stop_event and stop_event.is_set():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")


def acc_matches(text: str, acc: str) -> bool:
    """Khớp ĐÚNG acc (không nhận tên gần giống: 'AnhNH' không khớp 'AnhNHv').
    Nhận các dạng: 'AnhLVb', 'AnhLVb - Lê Văn Anh', 'Lê Văn Anh (AnhLVb)', 'Lê Văn Anh [AnhLVb]'"""
    t = re.sub(r"\s+", " ", text or "").strip().lower()
    a = acc.strip().lower()
    if not t or not a:
        return False
    if t == a:
        return True
    for m in re.finditer(r"[\[\(]([^\]\)]+)[\]\)]", t):
        if m.group(1).strip() == a:
            return True
    first = re.split(r"[\[\(]|\s-\s|\s", t)[0].strip()
    return first == a


def _main_closed(page) -> bool:
    """Chỉ coi là 'Chrome đã bị đóng' khi TRANG CHÍNH đóng thật (cửa sổ phụ như popup Chuyển tự đóng là bình thường)"""
    try:
        return page.is_closed() or not page.context.browser.is_connected()
    except Exception:
        return True


def login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event, menu_name="Phân công làm việc"):
    """Đăng nhập rồi CHỜ tới khi thấy menu CCS (có thể phải nhập OTP tay). Không vào được -> raise.
    menu_name: menu dùng để nhận ra đã vào CCS – tài khoản khác quyền có thể không có 'Phân công làm việc'
    (vd tài khoản chỉ xử lý thư: dùng 'Thư Chưa xác định').
    Đăng nhập được -> cài tự đăng nhập lại khi bị CCS đá phiên giữa chừng (ccs_common.keep_ccs_session)"""
    ccs_login_busy(page, True)
    try:
        if _ccs_logged_in(page, menu_name):
            log_callback("[CCS] ✔ Còn phiên đăng nhập đã lưu -> vào thẳng (không đăng nhập lại).")
        else:
            _login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event, menu_name)
    finally:
        ccs_login_busy(page, False)
    save_ccs_cookies(page)          # PPC Web: giữ phiên cho lượt sau (không phải đăng nhập / OTP lại)
    keep_ccs_session(page, lambda: _login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, None, menu_name),
                     log_callback)


def _ccs_logged_in(page, menu_name, wait_ms=4000) -> bool:
    """Đã vào CCS sẵn (cookie phiên đã lưu còn sống): không có form đăng nhập và thấy menu"""
    try:
        if page.locator("input[type='password']").count():
            return False
        page.get_by_role("link", name=menu_name).first.wait_for(state="visible", timeout=wait_ms)
        return True
    except Exception:
        return False


def _ccs_otp_page(page) -> bool:
    """Sau khi bấm Đăng nhập, CCS chuyển sang trang xác thực OTP (cùng hệ thống OTP với Vala)"""
    from task_bao_cao_ngay import _OTP_BOX_CSS
    try:
        url = (page.url or "").lower()
        if "authenticationendpoint" in url or "iam.bkav.com" in url or page.locator(_OTP_BOX_CSS).count():
            return True
        sms = page.get_by_role("button", name=re.compile(r"Xác thực bằng\s*SMS", re.IGNORECASE))
        return bool(sms.count() and sms.first.is_visible())
    except Exception:
        return False


def _submit_ccs_form(page, ccs_user, ccs_pass, log_callback):
    try:
        page.get_by_role("textbox", name="Tên đăng nhập").fill(ccs_user, timeout=10000)
        page.get_by_role("textbox", name="Mật khẩu").fill(ccs_pass)
        try:
            page.get_by_role("checkbox", name="Duy trì đăng nhập").check(timeout=800)
        except Exception:
            pass
        page.get_by_role("button", name="Đăng nhập").click()
    except Exception as e:
        log_callback(f"[Work 59] [!] Không tự điền được form đăng nhập ({str(e).splitlines()[0][:80]}) - hãy đăng nhập tay trên Chrome.")


def _login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event, menu_name):
    _submit_ccs_form(page, ccs_user, ccs_pass, log_callback)

    menu = page.get_by_role("link", name=menu_name).first      # regex nhiều menu -> khớp >1 link, tránh lỗi strict mode
    hidden = chrome_hidden()
    wait_sec = 30 if hidden else LOGIN_WAIT_SEC       # Chrome ẩn: không ai nhập tay / OTP được -> không chờ lâu
    start, hinted, otp_tried = time.time(), hidden, False
    while time.time() - start < wait_sec:
        check_pause_and_stop(stop_event, pause_event)
        try:
            if menu.is_visible():
                return
        except Exception:
            if _main_closed(page):
                raise BrowserClosedError("Cửa sổ Chrome đã bị đóng.")
        if not otp_tried and _ccs_otp_page(page):
            # PPC Web: CCS đòi OTP -> hỏi mã trên web + nhắn Vala cho chính người chạy (trả lời bằng điện thoại).
            # Desktop -> False, nhập tay trên Chrome
            from vala_otp_relay import otp_via_web_or_vala
            otp_tried = True

            def _menu_shown():
                try:
                    return menu.is_visible()
                except Exception:
                    return False
            def _restart():
                open_ccs(page, log_callback)
                _submit_ccs_form(page, ccs_user, ccs_pass, log_callback)
                page.wait_for_timeout(3000)
            if otp_via_web_or_vala(page, ccs_user, "CCS", _menu_shown, log_callback, stop_event, pause_event,
                                   restart=_restart):
                try:
                    menu.wait_for(state="visible", timeout=20000)
                    return
                except Exception:
                    pass            # -> kiểm tra trang đăng nhập / báo lỗi như cũ bên dưới
                break
        if not hinted and time.time() - start > 10:
            log_callback(f"[Work 59] Chưa vào được CCS. Nếu cần OTP / đăng nhập tay, hãy làm trên cửa sổ Chrome (chờ tối đa {LOGIN_WAIT_SEC // 60} phút)...")
            hinted = True
        page.wait_for_timeout(1000)
    try:
        on_login = page.get_by_role("button", name="Đăng nhập").is_visible()
    except Exception:
        on_login = True
    if not on_login:
        # đã qua trang đăng nhập (MK đúng) nhưng không thấy menu -> tài khoản không có quyền menu đó, KHÔNG phải sai MK
        raise RuntimeError(f"Đã đăng nhập CCS bằng {ccs_user} nhưng không thấy menu '{menu_name}' – tài khoản này chưa "
                           "được phân quyền menu đó trên CCS.")
    if hidden:
        raise RuntimeError("Không đăng nhập được CCS (CCS đòi nhập OTP / đăng nhập tay, hoặc tài khoản / mật khẩu CCS chưa đúng). "
                           "Nếu cần nhập tay: bỏ tick 'Chạy Chrome ẩn' trong ⚙ Cài đặt chung rồi chạy lại.")
    raise RuntimeError(f"Không đăng nhập được CCS sau {LOGIN_WAIT_SEC // 60} phút (chưa nhập OTP, hoặc tài khoản / mật khẩu CCS chưa đúng).")


def ensure_logged_in(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event):
    """Bị văng ra trang đăng nhập (hết phiên) -> đăng nhập lại"""
    try:
        btn_login = page.get_by_role("button", name="Đăng nhập")
        if btn_login.count() == 0 or not btn_login.is_visible():
            return
    except Exception:
        return
    log_callback("[Work 59] ⚠️ Phiên làm việc đã hết hạn. Đang tự động đăng nhập lại...")
    login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
    log_callback("[Work 59] ✔ Đã đăng nhập lại.")


def pick_chosen_option(chosen, typed_text, match_fn) -> str:
    """Chọn 1 mục trong ô chọn kiểu 'chosen' (gõ để lọc) bằng hàm khớp chính xác. Trả về chữ của mục đã chọn, không thấy -> ''"""
    chosen.click()
    chosen.locator("input").fill(typed_text)
    chosen.page.wait_for_timeout(500)
    items = chosen.locator("li.active-result")
    if items.count() == 0:
        items = chosen.locator("ul li")
    texts = items.all_inner_texts()
    for i, t in enumerate(texts):
        if match_fn(t):
            items.nth(i).click()
            return t.strip()
    chosen.locator("input").press("Escape")
    return ""


def enable_receiving(page, frame, source_users, log_callback, stop_event, pause_event, percent="100"):
    """'Phân công làm việc': chọn work 59 rồi đặt % nhận việc cho các acc (chỉ khi chọn đúng work 59).
    Work 59 buổi tối: 100% (mở nhận việc); bàn giao buổi sáng: 0% (ngắt nhận việc).
    percent=None: chỉ ĐỌC, không đổi -> {acc: '% đang đặt' hoặc None nếu không thấy dòng}"""
    read_only = percent is None
    percent = str(percent)
    action = "Đọc mức nhận việc" if read_only else "Mở nhận việc" if percent != "0" else "Ngắt nhận việc"
    log_callback("[Work 59] Vào 'Phân công làm việc' thiết lập nhận việc...")
    page.get_by_role("link", name="Phân công làm việc").click()
    page.wait_for_timeout(2500)

    chosen_work = frame.locator("#ddlWork_chosen")
    chosen_work.wait_for(state="visible", timeout=15000)
    picked = pick_chosen_option(chosen_work, "59", lambda t: WORK59_OPTION_TEXT.lower() in t.lower())
    if not picked:
        # Không chọn được đúng work 59 -> KHÔNG bật nhận việc (tránh bật nhầm trên work khác)
        if not read_only:
            from app_config import save_result_screenshot
            save_result_screenshot(page, "work59_LOI_chon_work", log_callback)
        raise RuntimeError(f"Không chọn được work '{WORK59_OPTION_TEXT}' trong 'Phân công làm việc'.")
    page.wait_for_timeout(1500)
    log_callback(f"[Work 59] [+] Đã chọn work: {picked}")

    try:
        frame.locator("#ddlProductType").select_option("2")
        page.wait_for_timeout(1000)
        ptype = frame.locator("#ddlProductType option:checked").inner_text().strip()
        log_callback(f"[Work 59] [i] Loại sản phẩm đang chọn: '{ptype}'")
    except Exception as e:
        log_callback(f"[Work 59] [!] Không chọn được loại sản phẩm: {str(e).splitlines()[0][:100]}")
    try:
        frame.get_by_role("checkbox", name="Chỉ hiện người đang được phân").check()
        page.wait_for_timeout(1500)
    except Exception as e:
        log_callback(f"[Work 59] [!] Không tick được 'Chỉ hiện người đang được phân': {str(e).splitlines()[0][:100]}")

    results = {src: None if read_only else False for src in source_users}     # acc -> đã ở đúng mức % chưa
    for src in source_users:
        check_pause_and_stop(stop_event, pause_event)
        try:
            rows = frame.locator("#grdlist tr")
            grid = rows.evaluate_all(_GRID_ROWS_JS)
            idx = next((i for i, cells in enumerate(grid) if any(acc_matches(c, src) for c in cells)), None)
            if idx is None:
                log_callback(f"[Work 59] [!] Không thấy dòng của {src} trên bảng phân công work 59 (acc đã được phân công vào work 59 chưa?).")
                continue
            ddl = rows.nth(idx).locator("select[id*='ddlPowerPercent']")
            if ddl.count() == 0:
                log_callback(f"[Work 59] [!] Dòng của {src} không có ô chọn % nhận việc.")
                continue
            if read_only:
                results[src] = ddl.first.input_value()
                log_callback(f"[Work 59] {src}: đang nhận việc {results[src]}%.")
                continue
            if ddl.first.input_value() == percent:
                log_callback(f"[Work 59] ✔ {src} đã đang ở mức nhận việc {percent}%.")
                results[src] = True
                continue
            old = ddl.first.element_handle()
            ddl.first.select_option(percent)
            # chờ trang tải lại THẬT (ô cũ bị thay) – chờ cố định 2s từng đọc nhầm giá trị vừa chọn trên trình duyệt
            # và để lượt tải lại muộn của acc trước ghi đè acc sau (TaoDV T7 14/11)
            for _ in range(30):
                if not old.evaluate("e => e.isConnected"):
                    break
                page.wait_for_timeout(500)
            page.wait_for_timeout(1000)
            # Đọc lại để chắc đã lưu
            grid = rows.evaluate_all(_GRID_ROWS_JS)
            idx = next((i for i, cells in enumerate(grid) if any(acc_matches(c, src) for c in cells)), None)
            val = rows.nth(idx).locator("select[id*='ddlPowerPercent']").first.input_value() if idx is not None else "?"
            if val == percent:
                log_callback(f"[Work 59] ✔ Đã {action} ({percent}%) cho: {src}")
                results[src] = True
            else:
                log_callback(f"[Work 59] [!] Đã chọn {percent}% cho {src} nhưng đọc lại thấy '{val}' - kiểm tra tay trên CCS.")
        except InterruptedError:
            raise
        except Exception as e:
            if _main_closed(page):
                raise BrowserClosedError("Cửa sổ Chrome đã bị đóng.")
            log_callback(f"[Work 59] [-] Lỗi đặt {percent}% nhận việc cho {src}: {str(e).splitlines()[0][:120]}")
    changed = [a for a, ok in results.items() if ok]
    if not read_only and results:
        if changed:
            # xác nhận bằng mức % server đang lưu: vào lại trang, đọc lại (không tin ô chọn trên trình duyệt)
            log_callback("[Work 59] Vào lại trang để xác nhận mức đã lưu trên CCS...")
            saved = enable_receiving(page, frame, changed, log_callback, stop_event, pause_event, percent=None)
            for a in changed:
                if saved.get(a) != percent:
                    results[a] = False
                    log_callback(f"[Work 59] [!] {a}: CCS đang lưu '{saved.get(a)}' chứ không phải {percent}% – chưa {action.lower()} được, kiểm tra tay.")
        from app_config import save_result_screenshot
        save_result_screenshot(page, f"work59_{percent}pct", log_callback)
    return results


def select_work59_filter(frame, page) -> bool:
    """Chọn nút 'Gọi HTKT CKS :' (work 59) để danh sách CHỈ còn hồ sơ work 59. Không chọn được -> False"""
    radio = frame.get_by_role("radio", name=WORK59_RADIO_RE)
    try:
        radio.first.wait_for(state="attached", timeout=8000)
    except Exception:
        return False
    if not radio.first.is_checked():
        radio.first.check()
        page.wait_for_timeout(2000)
    return radio.first.is_checked()


def select_source(frame, page, src_acc) -> bool:
    chosen_user = frame.locator("#ddlUser_chosen")
    chosen_user.wait_for(state="visible", timeout=8000)
    picked = pick_chosen_option(chosen_user, src_acc, lambda t: acc_matches(t, src_acc))
    if picked:
        page.wait_for_timeout(2000)
    return bool(picked)


def read_task_rows(frame) -> list:
    return frame.locator("input[id^='ckbdata']").evaluate_all(_TASK_ROWS_JS)


def move_batch(page, frame, batch_keys, target_user, log_callback):
    """Tick đúng các hồ sơ trong batch_keys rồi chuyển cho target_user.
    Trả về 'ok' | 'target_missing' | 'not_moved' (hồ sơ vẫn còn trong danh sách sau khi bấm Chuyển)"""
    keys = set(batch_keys)
    frame.locator("input[id^='ckbdata']").evaluate_all(
        """(els, keys) => els.forEach(el => {
            const want = keys.includes(el.id || '');
            if (el.checked !== want) { el.checked = want; el.dispatchEvent(new Event('change', { bubbles: true })); }
        })""", list(keys))
    page.wait_for_timeout(300)

    btn_chuyen = frame.locator("img.MoveICD, img[data-content='Chuyển ICD'], img[onclick*='OpenMoveICDPage']").first
    btn_chuyen.scroll_into_view_if_needed()
    with page.expect_popup(timeout=10000) as popup_info:
        btn_chuyen.click(force=True)
    popup = popup_info.value
    # Hộp thoại xác nhận của CCS (nếu có) -> ghi log và đồng ý (đây đúng là thao tác chuyển người dùng muốn)
    popup.on("dialog", lambda d: (log_callback(f"       [Popup] CCS hỏi: '{d.message[:100]}' -> Đồng ý"), d.accept()))
    # Luôn chờ trên TRANG CHÍNH: cửa sổ Chuyển tự đóng sau khi bấm Chuyển, chờ trên nó sẽ báo lỗi "đã bị đóng"
    try:
        popup.wait_for_load_state("domcontentloaded")
        page.wait_for_timeout(1000)

        ddl_dept = popup.locator("#ddlDepartment")
        try:
            cur_dept_val = ddl_dept.input_value()
        except Exception:
            cur_dept_val = ""
        if cur_dept_val != DEPT_AC1_VALUE:
            ddl_dept.select_option(DEPT_AC1_VALUE)
            page.wait_for_timeout(2000)

        ddl_user = popup.locator("#ddlUserDepartment")
        ddl_user.wait_for(state="visible", timeout=6000)
        options = ddl_user.locator("option").evaluate_all("os => os.map(o => [o.value, (o.text || '').replace(/\\s+/g, ' ').trim()])")
        match = next((v for v, t in options if v and acc_matches(t, target_user)), None)
        if not match:
            similar = [t for _, t in options if target_user.lower() in t.lower()]
            log_callback(f"       [!] Không có tài khoản '{target_user}' trong phòng AC1 -> bỏ qua người này"
                         + (f" (tên gần giống: {similar[:3]} - KHÔNG tự chọn)" if similar else "") + ".")
            return "target_missing"
        ddl_user.select_option(match)
        page.wait_for_timeout(500)
        popup.locator("#btnMove").click()
        page.wait_for_timeout(2000)
    finally:
        try:
            if not popup.is_closed():
                popup.close()
        except Exception:
            pass

    # Xác nhận: hồ sơ vừa chuyển phải biến mất khỏi danh sách
    deadline = time.time() + MOVE_CONFIRM_SEC
    while time.time() < deadline:
        page.wait_for_timeout(1000)
        try:
            remaining = set(read_task_rows(frame))
        except Exception:
            continue
        if not (keys & remaining):
            return "ok"
    return "not_moved"


def distribute_from_source(page, frame, src_acc, target_users, state, log_callback, stop_event, pause_event) -> dict:
    """Như _distribute_from_source + chụp ảnh danh sách còn lại của acc nguồn khi có chuyển / chuyển dở (để đối chiếu)"""
    res = _distribute_from_source(page, frame, src_acc, target_users, state, log_callback, stop_event, pause_event)
    if res["moved"] or (res["found"] and not res["ok"]):
        from app_config import save_result_screenshot
        save_result_screenshot(page, f"chia_59_{src_acc}", log_callback)
    return res


def _distribute_from_source(page, frame, src_acc, target_users, state, log_callback, stop_event, pause_event) -> dict:
    """
    Trang 'Hỗ trợ kỹ thuật AC thường' (đang mở): chia đều hồ sơ WORK 59 của src_acc cho target_users theo vòng.
    state = {"pointer": vị trí người nhận kế tiếp (giữ qua các lần gọi), "diag_logged": bool}
    Trả về {"found": số hồ sơ thấy, "moved": số đã chuyển, "ok": False nếu không lọc được / dừng giữa chừng}
    """
    res = {"found": 0, "moved": 0, "ok": False}
    check_pause_and_stop(stop_event, pause_event)
    try:
        # CHỈ chuyển hồ sơ work 59: lọc 'Gọi HTKT CKS' trước và kiểm tra lại sau khi chọn acc
        if not select_work59_filter(frame, page):
            log_callback(f"  • [!] Không chọn được bộ lọc 'Gọi HTKT CKS' (work 59) -> KHÔNG chuyển hồ sơ nào của {src_acc}.")
            return res
        if not select_source(frame, page, src_acc):
            log_callback(f"  • [!] Không tìm thấy đúng acc nguồn '{src_acc}' trong ô chọn người dùng -> bỏ qua.")
            return res
        if not select_work59_filter(frame, page):
            log_callback(f"  • [!] Bộ lọc work 59 bị bỏ chọn sau khi chọn {src_acc} -> KHÔNG chuyển.")
            return res
    except InterruptedError:
        raise
    except Exception as e:
        if _main_closed(page):
            raise BrowserClosedError("Cửa sổ Chrome đã bị đóng.")
        log_callback(f"  • [-] Lỗi lọc acc nguồn {src_acc}: {str(e).splitlines()[0][:120]}")
        return res

    task_keys = read_task_rows(frame)
    res["found"] = len(task_keys)
    if not task_keys:
        log_callback(f"  • Acc [{src_acc}]: Không có việc mới.")
        res["ok"] = True
        return res

    if not state.get("diag_logged"):
        state["diag_logged"] = True
        try:
            head, first = frame.locator("input[id^='ckbdata']").first.evaluate(_LIST_DIAG_JS)
            log_callback(f"  [i] (Chẩn đoán) Tiêu đề danh sách: {head or '(không có)'}")
            log_callback(f"  [i] (Chẩn đoán) Hồ sơ đầu tiên: {first}")
        except Exception:
            pass

    num_targets = len(target_users)
    chunk_size = math.ceil(len(task_keys) / num_targets)
    log_callback(f"  • Acc [{src_acc}]: Phát hiện {len(task_keys)} hồ sơ work 59! Chia cho {num_targets} NV, tối đa {chunk_size} hồ sơ/người...")

    missing_targets = set()
    while True:
        check_pause_and_stop(stop_event, pause_event)
        remaining = read_task_rows(frame)
        if not remaining:
            res["ok"] = True
            return res
        if len(missing_targets) >= num_targets:
            log_callback("    [!] Không tìm thấy acc đích nào trong phòng AC1 -> dừng chia.")
            return res

        target_user = target_users[state["pointer"] % num_targets]
        state["pointer"] += 1
        if target_user in missing_targets:
            continue

        batch = remaining[:chunk_size]
        icd_ids = ", ".join(k.replace("ckbdata", "") for k in batch)
        log_callback(f"    -> Đang gom {len(batch)} việc chuyển cho: {target_user} (ICD {icd_ids})...")
        try:
            result = move_batch(page, frame, batch, target_user, log_callback)
        except InterruptedError:
            raise
        except Exception as move_err:
            if _main_closed(page):
                raise BrowserClosedError("Cửa sổ Chrome đã bị đóng.")
            log_callback(f"    [-] Lỗi thao tác chuyển việc: {str(move_err).splitlines()[0][:120]}")
            return res

        if result == "ok":
            res["moved"] += len(batch)
            log_callback(f"    ✔ Đã chuyển {len(batch)} việc sang [{target_user}] thành công!")
        elif result == "target_missing":
            missing_targets.add(target_user)    # phần này chuyển cho người kế tiếp
        else:
            # Hồ sơ vẫn còn trong danh sách: KHÔNG chuyển tiếp (tránh chuyển 1 hồ sơ cho nhiều người)
            log_callback(f"    [!] Sau {MOVE_CONFIRM_SEC}s hồ sơ vẫn còn trong danh sách của {src_acc} - chưa chắc đã chuyển "
                         f"cho {target_user}. Dừng chia acc này, tải lại trang rồi kiểm tra lại.")
            return res


def run_chuyen_viec_59(ccs_user, ccs_pass, config=None, log_callback=print, stop_event=None, pause_event=None):
    log_callback("================ BẮT ĐẦU AUTO WORK 59 ================")
    log_callback("[Work 59] Khởi động trình duyệt Chrome giám sát...")

    hidden = chrome_hidden()
    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(channel="chrome", headless=hidden, args=chrome_args())
        except Exception as e_chrome:
            # Dự phòng Chromium của Playwright (chỉ có khi chạy từ code đã "playwright install"; bản exe không kèm)
            try:
                browser = playwright.chromium.launch(headless=hidden, args=chrome_args())
            except Exception:
                raise RuntimeError("Không mở được Google Chrome. Máy cần cài Google Chrome để chạy Work 59.") from e_chrome

        context = browser.new_context()
        page = context.new_page()

        try:
            # ---------------- 1. ĐĂNG NHẬP ----------------
            check_pause_and_stop(stop_event, pause_event)
            log_callback(f"[Work 59] Đang truy cập CCS và đăng nhập '{ccs_user}'...")
            ccs_host = open_ccs(page, log_callback)         # ccs3 lỗi -> tự thử ccs2 -> ccs
            login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
            log_callback(f"[Work 59] ✔ Đăng nhập CCS thành công ({host_label(ccs_host)})!")

            frame = page.frame_locator('iframe[name="pnlcontent"]')

            # ---------------- 2. MỞ NHẬN VIỆC CHO ACC NGUỒN (chỉ trên work 59) ----------------
            check_pause_and_stop(stop_event, pause_event)
            enable_receiving(page, frame, load_live_work59_config().get("source_users", []),
                             log_callback, stop_event, pause_event)

            # ---------------- 3. SANG TAB HỖ TRỢ KỸ THUẬT AC THƯỜNG ----------------
            check_pause_and_stop(stop_event, pause_event)
            log_callback("[Work 59] Chuyển sang 'Hỗ trợ kỹ thuật AC thường'...")
            page.get_by_role("link", name="Hỗ trợ kỹ thuật AC thường").click()
            page.wait_for_timeout(2500)

            dist_state = {"pointer": 0, "diag_logged": False}     # con trỏ chia vòng giữ qua các chu kỳ
            cycle = 1
            warned_overlap = set()

            # ================= 4. VÒNG LẶP GIÁM SÁT LIÊN TỤC =================
            log_callback("[Work 59] 🟢 BẮT ĐẦU CHẾ ĐỘ GIÁM SÁT (Chỉ dừng khi bấm STOP).")

            while True:
                check_pause_and_stop(stop_event, pause_event)
                cur_time = time.strftime("%H:%M:%S")
                current_cfg = load_live_work59_config()
                interval = int(current_cfg.get("interval_seconds", 60) or 60)

                try:
                    source_users = current_cfg.get("source_users", [])
                    # Acc vừa là nguồn vừa là đích -> bỏ khỏi đích (không chuyển hồ sơ cho chính acc nguồn)
                    overlap = [a for a in current_cfg.get("target_users", []) if any(a.lower() == s.lower() for s in source_users)]
                    for a in overlap:
                        if a not in warned_overlap:
                            log_callback(f"[{cur_time}] [!] {a} vừa là acc nguồn vừa là acc đích -> không chia việc cho {a}.")
                            warned_overlap.add(a)
                    target_users = [a for a in current_cfg.get("target_users", []) if a not in overlap]

                    if not source_users or not target_users:
                        log_callback(f"[{cur_time}] [!] Chưa cấu hình Acc nguồn hoặc Acc đích. Đợi {interval}s...")
                    else:
                        # Từ chu kỳ 2 trở đi mới tải lại trang
                        if cycle > 1:
                            try:
                                page.reload(wait_until="domcontentloaded", timeout=30000)
                                page.wait_for_timeout(2500)
                            except Exception as e_reload:
                                if _main_closed(page):
                                    raise BrowserClosedError("Cửa sổ Chrome đã bị đóng.")
                                # CCS đang dùng bị sập giữa chừng -> mở lại (tự chuyển ccs3 / ccs2 / ccs) rồi đăng nhập lại
                                log_callback(f"[{cur_time}] [!] Tải lại CCS lỗi ({str(e_reload).splitlines()[0][:80]}) -> mở lại CCS...")
                                open_ccs(page, log_callback)
                            ensure_logged_in(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
                            link_ac = page.get_by_role("link", name="Hỗ trợ kỹ thuật AC thường")
                            if link_ac.is_visible():
                                link_ac.click()
                                page.wait_for_timeout(2000)

                        log_callback(f"\n[{time.strftime('%H:%M:%S')}] --- Chu kỳ {cycle}: Kiểm tra hồ sơ (Đích: {len(target_users)} NV) ---")

                        for src_acc in source_users:
                            distribute_from_source(page, frame, src_acc, target_users, dist_state,
                                                   log_callback, stop_event, pause_event)

                        log_callback(f"[Work 59] Hoàn tất chu kỳ {cycle}. Trực chờ {interval}s cho đợt tiếp theo...")

                except (InterruptedError, BrowserClosedError):
                    raise
                except Exception as cycle_ex:
                    if _main_closed(page):
                        raise BrowserClosedError("Cửa sổ Chrome đã bị đóng.")
                    log_callback(f"[!] Chú ý chu kỳ {cycle}: {str(cycle_ex).splitlines()[0][:150]}. Tự động quét lại ở lượt kế tiếp.")

                # Chờ chu kỳ tiếp theo
                for _ in range(interval):
                    check_pause_and_stop(stop_event, pause_event)
                    time.sleep(1)
                cycle += 1

        except InterruptedError:
            # Bấm Dừng là cách kết thúc bình thường của Work 59
            log_callback("\n[!] ĐÃ DỪNG TIẾN TRÌNH THEO LỆNH NGƯỜI DÙNG.")
        finally:
            log_callback("[Work 59] Đang đóng trình duyệt Chrome...")
            try:
                context.close()
                browser.close()
            except Exception:
                pass
            log_callback("[Work 59] Đã giải phóng tài nguyên hoàn tất.")
