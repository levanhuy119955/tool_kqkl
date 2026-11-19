"""
Task 2 - Báo cáo số liệu HTKH Phòng 1 đầu ngày (số liệu của NGÀY HÔM QUA):
  1. Bàn giao Work 59: acc trực đêm -> 0% nhận việc, rồi chia đều hồ sơ work 59 còn lại cho acc ca ngày
  2. Tồn việc mốc 21h30 (cột TN) của work 59 và 439 - trang 'TK công việc của nhân viên A' (CCS)
  3. Tỷ lệ đáp ứng 'Tổng cuộc gọi nhánh 2' - rps.bkav.com
  4. Số NV nghỉ - Google Sheets 'TH NS PHONG 1' (cột NS nghỉ + Ghi Chú)
  5. Ghép báo cáo đúng mẫu (task KPI tháng đọc lại chính các tin này)
"""
import os
import re
from pathlib import Path
import datetime
import time
import unicodedata
import warnings
import requests
from io import BytesIO
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright

from app_config import get_data_dir, chrome_hidden, chrome_args, chrome_profile_dir, HIDDEN_WINDOW_ARGS
from ccs_common import open_ccs, host_label
from task_chuyen_viec_59 import (login_ccs, enable_receiving, distribute_from_source, check_pause_and_stop,
                                 acc_matches, _main_closed, BrowserClosedError)

# ---- Tồn việc (CCS) ----
TON_WORKS = ["59", "439"]           # value của ô 'Công việc' (#ddlWork) - báo cáo ghi đúng số work
TON_TIME_LABEL = "21h30"            # mốc giờ cần xem, cột con 'TN'
TON_FROM_TIME, TON_TO_TIME = "08:00", "23:00"
RESULT_WAIT_SEC = 40

# ---- rps.bkav.com ----
RPS_LOGIN_URL = "https://rps.bkav.com/Login?ReturnUrl=/Default/thong-ke-so-lieu-ac"
RPS_STATS_URL = "https://rps.bkav.com/Default/thong-ke-so-lieu-ac"
RPS_YESTERDAY_VALUE = "4"           # #ddlChoiceTime: lựa chọn 'hôm qua' (theo thao tác ghi lại của người dùng)
RPS_SECTION = "Tổng cuộc gọi nhánh 2"

# ---- Google Sheets nhân sự (chia sẻ công khai) ----
NS_SHEET_ID = "1F4dUuo0fWljYC2KijfQnm6MwOTCCfAYt"

REPORT_TITLE = "Số liệu HTKH Phòng 1 ngày {date} chi tiết như sau:"
NO_BACKLOG_TEXT = "Các work NV đều xử lý hết DSKH không để tồn."
MISSING = "⚠ chưa lấy được"
def rate_ok_threshold() -> float:
    """Ngưỡng tỷ lệ đáp ứng dùng chung (cấu hình ở card 2.2 > ⚙ Cài đặt > Nâng cao)"""
    from task_kiem_tra_tldu import rate_threshold
    return rate_threshold()

# Đánh dấu bảng/tiêu đề cũ trước khi bấm 'Thống kê'/'Tìm' -> chỉ đọc bảng MỚI (không đọc nhầm kết quả của work trước)
_MARK_OLD_JS = "sel => document.querySelectorAll(sel).forEach(e => e.setAttribute('data-ppc-old', '1'))"
_TON_GRID_JS = r"""label => {
    const cands = Array.from(document.querySelectorAll('table:not([data-ppc-old])'))
        .filter(t => /Account/.test(t.innerText || '') && (t.innerText || '').includes(label));
    if (!cands.length) return null;
    const t = cands[cands.length - 1];            // bảng trong cùng (bảng bọc ngoài đứng trước)
    const grid = [];
    Array.from(t.rows).forEach((r, ri) => {
        grid[ri] = grid[ri] || [];
        let ci = 0;
        Array.from(r.cells).forEach(c => {
            while (grid[ri][ci] !== undefined) ci++;
            const txt = (c.innerText || '').replace(/\s+/g, ' ').trim();
            for (let a = 0; a < (c.rowSpan || 1); a++)
                for (let b = 0; b < (c.colSpan || 1); b++) {
                    grid[ri + a] = grid[ri + a] || [];
                    grid[ri + a][ci + b] = txt;
                }
            ci += (c.colSpan || 1);
        });
    });
    return grid.map(r => Array.from(r, x => x === undefined ? '' : x));
}"""
# Toàn bộ chữ của đúng 1 mục: từ sau tiêu đề h4 'section' tới trước tiêu đề h4 kế tiếp
_RPS_SECTION_TEXT_JS = r"""section => {
    const hs = Array.from(document.querySelectorAll('h4'));
    const i = hs.findIndex(x => (x.innerText || '').replace(/\s+/g, ' ').trim().toLowerCase() === section.toLowerCase());
    if (i < 0) return null;
    const range = document.createRange();
    range.setStartAfter(hs[i]);
    if (hs[i + 1]) range.setEndBefore(hs[i + 1]); else range.setEndAfter(document.body.lastChild);
    const div = document.createElement('div');
    div.appendChild(range.cloneContents());
    div.style.position = 'absolute'; div.style.left = '-99999px';
    document.body.appendChild(div);
    const text = div.innerText;
    div.remove();
    return text;
}"""
# 'Tỷ lệ đáp ứng' (nhãn) ... '95.82%' (ô số bên cạnh)
_RPS_RATE_RE = re.compile(r"T[ỷỉ]\s*lệ\s*đáp\s*ứng\s*:?\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*%", re.IGNORECASE)


def _first_line(e) -> str:
    return (str(e).splitlines() or ["?"])[0][:150]


def save_debug_screenshot(page, name) -> str:
    """Chụp màn hình trang lúc lỗi vào thư mục log (log có nút mở file) -> đường dẫn, lỗi -> ''"""
    try:
        path = os.path.join(get_data_dir(), "logs", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        page.screenshot(path=path, full_page=False)
        if _web_prompt_available():
            # PPC Web: chép thêm vào file kết quả của lượt -> người dùng tải / xem được ngay ở lượt chạy
            # (giao diện Vala / CCS đổi thì nhìn ảnh là biết trang đang ở đâu)
            import shutil
            from app_config import get_output_dir
            stamp = datetime.datetime.now().strftime("%H%M%S")
            base, ext = os.path.splitext(name)
            shutil.copyfile(path, os.path.join(get_output_dir(), f"Anh_loi_{base}_{stamp}{ext or '.png'}"))
        return path
    except Exception:
        return ""


# ==================== 1. BÀN GIAO WORK 59 ====================
def handover_work59(page, frame, night_accs, day_accs, log_callback, stop_event, pause_event) -> list:
    """Acc trực đêm -> 0% (ngắt nhận việc) TRƯỚC, rồi chia đều hồ sơ work 59 còn lại cho acc ca ngày. Trả về các vấn đề"""
    problems = []
    day_accs = [a for a in day_accs if not any(a.lower() == n.lower() for n in night_accs)]
    if not night_accs or not day_accs:
        return ["Chưa cấu hình acc ngắt buổi sáng / acc ca ngày cho bàn giao Work 59 (tab Cấu hình → Work 59)."]

    log_callback(f"[Bàn giao 59] Ngắt nhận việc (0%) cho acc trực: {', '.join(night_accs)}")
    try:
        done = enable_receiving(page, frame, night_accs, log_callback, stop_event, pause_event, percent="0")
        problems += [f"Chưa ngắt được nhận việc (0%) của {a} - kiểm tra tay trên CCS." for a, ok in done.items() if not ok]
    except (InterruptedError, BrowserClosedError):
        raise
    except Exception as e:
        problems.append(f"Lỗi ngắt nhận việc work 59: {_first_line(e)}")
        log_callback(f"[Bàn giao 59] [-] {problems[-1]} -> vẫn chia hồ sơ còn lại.")

    check_pause_and_stop(stop_event, pause_event)
    log_callback(f"[Bàn giao 59] Chia hồ sơ work 59 còn lại cho acc ca ngày: {', '.join(day_accs)}")
    page.get_by_role("link", name="Hỗ trợ kỹ thuật AC thường").click()
    page.wait_for_timeout(2500)
    state = {"pointer": 0, "diag_logged": True}
    total_moved = 0
    for src in night_accs:
        res = distribute_from_source(page, frame, src, day_accs, state, log_callback, stop_event, pause_event)
        total_moved += res["moved"]
        if not res["ok"]:
            problems.append(f"Chưa chia hết hồ sơ work 59 của {src} (xem log) - kiểm tra tay.")
    log_callback(f"[Bàn giao 59] Xong: đã chuyển {total_moved} hồ sơ.")
    return problems


# ==================== 2. TỒN VIỆC MỐC 21H30 ====================
def parse_grid_column(grid, label, sub_label):
    """
    Bảng 'THỐNG KÊ SỐ LƯỢNG KHÁCH HÀNG' -> {account: số ở cột con sub_label (TN, XL...) dưới mốc label (12h, 21h30...)}.
    Có cả dòng 'Tổng Cộng' / 'Trung bình' (cột Account của 2 dòng này là chữ đó). Ô trống -> None. Không nhận ra bảng -> None
    """
    for hr in range(len(grid) - 1):
        head = grid[hr]
        acc_col = next((c for c, v in enumerate(head) if v.strip().lower() == "account"), None)
        group_cols = [c for c, v in enumerate(head) if v.strip() == label]
        if acc_col is None or not group_cols:
            continue
        sub = grid[hr + 1]
        val_col = next((c for c in group_cols if c < len(sub) and sub[c].strip().upper() == sub_label.upper()), None)
        if val_col is None:
            return None
        data = {}
        for row in grid[hr + 2:]:
            if len(row) <= max(acc_col, val_col):
                continue
            acc = row[acc_col].strip()
            if not acc or acc.lower() == "account":
                continue
            m = re.match(r"^\d+", row[val_col].strip())
            data[acc] = int(m.group()) if m else None
        return data
    return None


def parse_ton_grid(grid, label=TON_TIME_LABEL):
    """{account: số TN (tồn) ở mốc label}"""
    return parse_grid_column(grid, label, "TN")


def _wait_new_table(page, frame_obj, label, stop_event, pause_event):
    for _ in range(RESULT_WAIT_SEC * 2):
        check_pause_and_stop(stop_event, pause_event)
        try:
            grid = frame_obj.evaluate(_TON_GRID_JS, label)
            if grid:
                return grid
        except Exception:
            pass            # khung đang tải lại sau khi bấm Thống kê
        page.wait_for_timeout(500)
    return None


# Các ô đang hiển thị ngày giờ (dd/mm/yyyy ...) theo thứ tự trên trang -> [id]
_DATE_INPUTS_JS = r"""() => Array.from(document.querySelectorAll('input'))
    .filter(i => i.type !== 'hidden' && i.offsetParent !== null && /\d{1,2}\/\d{1,2}\/\d{4}/.test(i.value || ''))
    .map(i => i.id || '')"""


def find_date_inputs(page, frame, log_callback):
    """
    Ô 'Từ' / 'Đến' của trang TK công việc: tìm theo NỘI DUNG (ô đang chứa ngày), không đoán id.
    Ô 'Đến' có id bắt đầu bằng rdtpEndDate (theo thao tác ghi lại); ô ngày còn lại là 'Từ'.
    """
    ids = []
    for _ in range(20):
        frame_obj = page.frame(name="pnlcontent")
        try:
            ids = [i for i in (frame_obj.evaluate(_DATE_INPUTS_JS) if frame_obj else []) if i]
        except Exception:
            ids = []
        if len(ids) >= 2:
            break
        page.wait_for_timeout(500)
    to_id = next((i for i in ids if i.lower().startswith("rdtpenddate")), None)
    from_id = next((i for i in ids if i != to_id), None)
    if not to_id or not from_id:
        raise RuntimeError(f"Không tìm thấy 2 ô ngày Từ / Đến (các ô ngày thấy được: {ids or 'không có'}).")
    log_callback(f"[Tồn việc] [i] Ô ngày: Từ = #{from_id}, Đến = #{to_id}")
    return frame.locator(f"[id='{from_id}']"), frame.locator(f"[id='{to_id}']")


def check_backlog(page, frame, report_date, staff_accs, log_callback, stop_event, pause_event, grids_out=None):
    """Trả về (câu cho dòng 'Xử lý DSKH' hoặc None, các vấn đề).
    grids_out (dict): nếu truyền vào, lưu luôn bảng đọc được của từng work {work: grid} (task Thứ 7 đọc thêm cột XL)"""
    from task_hau_kiem_icd import _fill_date
    problems = []
    log_callback(f"[Tồn việc] Mở 'TK công việc của nhân viên A' - TK theo ngày {report_date:%d/%m/%Y}...")
    page.get_by_role("link", name="TK công việc của nhân viên A").click()
    page.wait_for_timeout(2500)
    frame.get_by_role("radio", name="TK theo ngày").check()
    page.wait_for_timeout(2000)

    inp_from, inp_to = find_date_inputs(page, frame, log_callback)
    v_to = _fill_date(page, inp_to, report_date, TON_TO_TIME, "Đến", log_callback)
    v_from = _fill_date(page, inp_from, report_date, TON_FROM_TIME, "Từ", log_callback)
    log_callback(f"[Tồn việc] Khoảng thời gian: '{v_from}' -> '{v_to}'")

    frame_obj = page.frame(name="pnlcontent")
    staff_lower = {a.lower(): a for a in staff_accs if not a.lower().startswith("kho")}
    entries = []
    for work in TON_WORKS:
        check_pause_and_stop(stop_event, pause_event)
        frame.locator("#ddlWork").select_option(work)
        page.wait_for_timeout(1500)
        frame_obj = page.frame(name="pnlcontent") or frame_obj
        frame_obj.evaluate(_MARK_OLD_JS, "table")
        frame.get_by_role("button", name="Thống kê").click()
        grid = _wait_new_table(page, page.frame(name="pnlcontent") or frame_obj, TON_TIME_LABEL, stop_event, pause_event)
        if grids_out is not None and grid:
            grids_out[work] = grid
        data = parse_ton_grid(grid) if grid else None
        if data is None:
            problems.append(f"Không đọc được cột TN mốc {TON_TIME_LABEL} của work {work}.")
            log_callback(f"[Tồn việc] [-] {problems[-1]}")
            return None, problems

        staff_rows = {staff_lower[a.lower()]: v for a, v in data.items() if a.lower() in staff_lower}
        if not any(v is not None for v in staff_rows.values()):
            problems.append(f"Work {work}: cột TN mốc {TON_TIME_LABEL} trống (chưa có số liệu?).")
            log_callback(f"[Tồn việc] [-] {problems[-1]}")
            return None, problems
        ton = [(a, v) for a, v in staff_rows.items() if v]
        log_callback(f"[Tồn việc] Work {work}: {len(staff_rows)} NV, "
                     + (", ".join(f"{a} tồn {v}" for a, v in ton) if ton else "không ai tồn") + ".")
        for acc in staff_accs:                      # giữ thứ tự danh sách NV
            if staff_rows.get(acc):
                entries.append(f"{acc} tồn {staff_rows[acc]:02d} HS work {work}")
    return ("; ".join(entries) if entries else NO_BACKLOG_TEXT), problems


# ==================== 3. TỶ LỆ ĐÁP ỨNG (rps.bkav.com) ====================
def read_rps_rate(context, ccs_user, ccs_pass, report_date, log_callback, stop_event, pause_event):
    """Trả về (tỷ lệ dạng '94.75%' hoặc None, các vấn đề)"""
    if report_date != datetime.date.today() - datetime.timedelta(days=1):
        return None, [f"rps chỉ lấy được số liệu 'hôm qua', ngày báo cáo {report_date:%d/%m/%Y} không phải hôm qua - nhập tay tỷ lệ."]
    page = context.new_page()
    try:
        log_callback("[RPS] Đăng nhập rps.bkav.com...")
        page.goto(RPS_LOGIN_URL, timeout=30000, wait_until="domcontentloaded")
        txt_user = page.get_by_role("textbox", name="Tên đăng nhập")
        if txt_user.count() and txt_user.first.is_visible():
            txt_user.fill(ccs_user)
            page.get_by_role("textbox", name="Mật khẩu").fill(ccs_pass)
            page.get_by_role("button", name="Đăng nhập").click()
            page.wait_for_timeout(2500)
        page.goto(RPS_STATS_URL, timeout=30000, wait_until="domcontentloaded")
        ddl = page.locator("#ddlChoiceTime")
        try:
            ddl.wait_for(timeout=15000)
        except Exception:
            return None, ["Không vào được trang thống kê rps (kiểm tra tài khoản / mật khẩu rps hoặc trang rps đổi giao diện)."]

        ddl.select_option(RPS_YESTERDAY_VALUE)
        chosen = ddl.locator("option:checked").inner_text().strip()
        log_callback(f"[RPS] Thời gian đang chọn: '{chosen}'")
        if not re.search(r"qua|yesterday", chosen, re.IGNORECASE):
            options = ddl.locator("option").all_inner_texts()
            return None, [f"Ô thời gian rps đang chọn '{chosen}', không phải 'hôm qua' (các lựa chọn: {', '.join(o.strip() for o in options)})."]

        # Trang rps giữ nguyên tiêu đề, chỉ cập nhật số -> chờ tải xong (không đợi tiêu đề 'mới')
        page.get_by_role("button", name="Tìm").click()
        try:
            page.wait_for_load_state("networkidle", timeout=20000)
        except Exception:
            pass
        page.wait_for_timeout(2000)
        raw, m = None, None
        for _ in range(RESULT_WAIT_SEC * 2):
            check_pause_and_stop(stop_event, pause_event)
            try:
                raw = page.evaluate(_RPS_SECTION_TEXT_JS, RPS_SECTION)
            except Exception:
                raw = None          # trang đang tải lại
            m = _RPS_RATE_RE.search(raw or "")
            if m:
                break
            page.wait_for_timeout(500)
        if m:
            # Bảng của mục có cột Ngày: số liệu phải đúng ngày báo cáo
            dates = set(re.findall(r"\b(\d{2}/\d{2}/\d{4})\b", raw))
            want = report_date.strftime("%d/%m/%Y")
            if dates and want not in dates:
                return None, [f"Số liệu rps đang hiển thị ngày {', '.join(sorted(dates))}, không phải {want}."]
        if not m:
            heads = []
            try:
                heads = page.locator("h4").all_inner_texts()
            except Exception:
                pass
            shot = save_debug_screenshot(page, "rps_debug.png")
            section_tail = re.sub(r"\s+", " ", raw or "")[-200:]
            log_callback(f"[RPS] [i] (Chẩn đoán) Các tiêu đề h4 trên trang: {[h.strip() for h in heads][:12]} | "
                         f"chữ của mục: '{section_tail}'" + (f" | ảnh màn hình: {shot}" if shot else ""))
            return None, [f"Không đọc được 'Tỷ lệ đáp ứng' ở mục '{RPS_SECTION}' trên rps."]
        rate = m.group(1) + "%"
        log_callback(f"[RPS] [+] Tỷ lệ đáp ứng ({RPS_SECTION}): {rate}")
        return rate, []
    finally:
        try:
            page.close()
        except Exception:
            pass


# ==================== 4. NV NGHỈ (Google Sheets) ====================
def _norm(s) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s or ""))).strip().lower()


def _as_date(v):
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(v or ""))
    if m:
        try:
            return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        except ValueError:
            return None
    return None


def _as_number(v):
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"\d+(?:[.,]\d+)?", str(v or ""))
    return float(m.group().replace(",", ".")) if m else None


def format_count(x: float) -> str:
    """1.0 -> '1', 1.5 -> '1,5'"""
    return str(int(x)) if float(x).is_integer() else f"{x:g}".replace(".", ",")


def note_to_name(note: str) -> str:
    """'AnhBTVd nghỉ' / 'HuyLV nghỉ phép' -> 'AnhBTVd' / 'HuyLV'; 'HuyLV nghỉ sáng' giữ nguyên"""
    m = re.match(r"^(\S+)\s+nghỉ(\s+phép)?(\s+cả\s+ngày)?\s*\.?$", note.strip(), re.IGNORECASE)
    return m.group(1) if m else note.strip()


_KD_RE = re.compile(r"\s*tăng\s+cường\b.*$", re.IGNORECASE)


def split_notes(note_parts) -> tuple:
    """Ghi chú Sheets -> (tên NV nghỉ, tên NV tăng cường KD).
    'PhuongDM, ThanhTTb, ThuyTRT tăng cường KD' -> 3 người tăng cường KD (không tính là nghỉ phép)"""
    leave, kd = [], []
    for part in note_parts:
        if _KD_RE.search(part):
            kd += [x.strip() for x in _KD_RE.sub("", part).split(",") if x.strip()]
        else:
            leave.append(note_to_name(part))
    return leave, kd


def fetch_ns_workbook(log_callback):
    urls = [f"https://docs.google.com/spreadsheets/d/{NS_SHEET_ID}/export?format=xlsx",
            f"https://drive.google.com/uc?export=download&id={NS_SHEET_ID}"]
    last = ""
    for url in urls:
        try:
            res = requests.get(url, timeout=60)
            if res.status_code == 200 and res.content[:2] == b"PK":
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    return load_workbook(BytesIO(res.content), data_only=True)
            last = f"HTTP {res.status_code}"
        except Exception as e:
            last = _first_line(e)
    raise RuntimeError(f"Không tải được file nhân sự trên Google Sheets ({last}) - kiểm tra link còn chia sẻ công khai.")


def read_leave(report_date, log_callback):
    """Trả về (chuỗi cho dòng 'Số NV nghỉ phép' hoặc None, các vấn đề, [tên NV tăng cường KD]).
    PPC Web: đọc bảng tab 'Tổng hợp NS Phòng 1' (thay Google Sheet từ 16/11); tool desktop: Google Sheet như cũ"""
    if _web_prompt_available():
        found = _read_leave_web(report_date, log_callback)
        return found if found is not None else _leave_missing(report_date, log_callback, "bảng Tổng hợp NS Phòng 1")
    wb = fetch_ns_workbook(log_callback)
    for ws in wb.worksheets:
        rows = list(ws.iter_rows(values_only=True))
        for hr, row in enumerate(rows[:6]):
            heads = [_norm(c) for c in row]
            if "ghi chú" not in heads or "ns nghỉ" not in heads:
                continue
            c_date = next((i for i, h in enumerate(heads) if h == "ngày"), 0)
            c_group = next((i for i, h in enumerate(heads) if "nhóm việc" in h), 1)
            c_ns = heads.index("ns nghỉ")            # đúng cột 'NS nghỉ' (không phải 'NS nghỉ sinh')
            c_note = heads.index("ghi chú")
            cur, found, ns_val, notes = None, False, None, []
            for r in rows[hr + 1:]:
                if c_date < len(r) and r[c_date] not in (None, ""):
                    cur = _as_date(r[c_date])
                if cur != report_date:
                    if found:
                        break
                    continue
                found = True
                if c_group < len(r) and _norm(r[c_group]) == "tổng ns" and c_ns < len(r):
                    ns_val = _as_number(r[c_ns])
                if c_note < len(r) and str(r[c_note] or "").strip():
                    notes += [part for part in re.split(r"[;\n]", str(r[c_note])) if part.strip()]
            if not found:
                continue
            notes, kd = split_notes(notes)
            if kd:
                log_callback(f"[NV nghỉ] [+] Tăng cường KD (dòng riêng, không tính nghỉ phép): {', '.join(kd)}")
            problems = []
            if ns_val is None:
                return None, [f"Sheets ngày {report_date:%d/%m/%Y} không có số ở ô 'NS nghỉ' dòng 'Tổng NS'."], kd
            if ns_val == 0 and notes:
                problems.append(f"Sheets ngày {report_date:%d/%m/%Y}: NS nghỉ = 0 nhưng Ghi chú có '{'; '.join(notes)}' - kiểm tra lại.")
            if ns_val > 0 and not notes:
                problems.append(f"Sheets ngày {report_date:%d/%m/%Y}: NS nghỉ = {format_count(ns_val)} nhưng Ghi chú trống - không biết tên NV nghỉ.")
            text = format_count(ns_val) + (f" ({'; '.join(notes)})" if notes else "")
            log_callback(f"[NV nghỉ] [+] Ngày {report_date:%d/%m/%Y} (sheet '{ws.title}'): NS nghỉ = {format_count(ns_val)}, "
                         f"Ghi chú: {'; '.join(notes) if notes else '(trống)'} -> {text}")
            return text, problems, kd
    return _leave_missing(report_date, log_callback, "file nhân sự 'TH NS PHONG 1'")


def _read_leave_web(report_date, log_callback):
    """Bảng ngày report_date ở tab Tổng hợp NS Phòng 1 (file của nhóm, cạnh thư mục dữ liệu task) -> như read_leave; chưa có -> None"""
    from web import ns_store

    rec = ns_store.load_worker().get(report_date.isoformat())
    if not rec:
        return None
    ns_val, notes, kd = ns_store.leave_info(rec)
    if kd:
        log_callback(f"[NV nghỉ] [+] Tăng cường KD (dòng riêng, không tính nghỉ phép): {', '.join(kd)}")
    problems = []
    if ns_val == 0 and notes:
        problems.append(f"Bảng NS ngày {report_date:%d/%m/%Y}: NS nghỉ = 0 nhưng đã chọn người nghỉ '{'; '.join(notes)}' - kiểm tra lại.")
    if ns_val > 0 and not notes:
        problems.append(f"Bảng NS ngày {report_date:%d/%m/%Y}: NS nghỉ = {format_count(ns_val)} nhưng chưa chọn tên người nghỉ.")
    if rec.get("source") == "copy" and not rec.get("edited"):
        problems.append(f"Bảng NS ngày {report_date:%d/%m/%Y} là bản tool copy từ ngày trước, chưa ai sửa - kiểm tra lại.")
    text = format_count(ns_val) + (f" ({'; '.join(notes)})" if notes else "")
    log_callback(f"[NV nghỉ] [+] Ngày {report_date:%d/%m/%Y} (bảng Tổng hợp NS Phòng 1): NS nghỉ = {format_count(ns_val)}, "
                 f"người nghỉ: {'; '.join(notes) if notes else '(trống)'} -> {text}")
    return text, problems, kd


def _leave_missing(report_date, log_callback, source):
    # Chủ nhật / ngày lễ không phải ngày làm hành chính nên file nhân sự không có dòng -> ghi 0 (quy ước của phòng)
    try:
        from task_kiem_tra_tldu import day_type, load_holidays
        dt = day_type(report_date, load_holidays())
    except Exception:
        dt = "sun" if report_date.weekday() == 6 else "wd"
    if dt in ("sun", "hol"):
        label = {"sun": "Chủ nhật", "hol": "ngày lễ"}[dt]
        log_callback(f"[NV nghỉ] [i] Ngày {report_date:%d/%m/%Y} là {label}, file nhân sự không có dòng ngày này -> ghi 0.")
        return "0", [], []
    return None, [f"Không thấy ngày {report_date:%d/%m/%Y} trên {source}."], []


# ==================== 5. GỬI QUA VALA ====================
VALA_START_URL = "https://vala.bkav.com/start"
VALA_OTP_WAIT_SEC = 300            # desktop: chờ người dùng tự đăng nhập / nhập OTP trên Chrome (tự bấm gửi lại mã được)
OTP_VALID_SEC = 180                # mã OTP SMS Bkav (Vala / CCS) chỉ hiệu lực 3 phút
OTP_MIN_LEFT_SEC = 20              # mã còn ít hơn mức này -> lấy mã mới rồi mới hỏi (không kịp nhập + điền)
_OTP_RESEND = re.compile(r"Gửi lại|Lấy lại mã|Gửi mã mới|Lấy mã mới", re.IGNORECASE)
# Dùng chung profile Chrome với task KPI (đã đăng nhập Vala 1 lần thì lần sau không phải nhập OTP)


_VALA_COOKIE_FILE = "ppc_vala_cookies.json"


def vala_restore_cookies(context, profile_name):
    """PPC Web: nạp lại cookie đăng nhập Vala / SSO đã lưu của profile (cookie phiên của Vala mất khi đóng Chrome
    -> không có bước này thì lượt nào cũng phải nhập OTP). Desktop: không làm gì."""
    if not _web_prompt_available():
        return
    import json
    path = os.path.join(chrome_profile_dir(profile_name), _VALA_COOKIE_FILE)
    context._ppc_cookie_file = path
    try:
        with open(path, "r", encoding="utf-8") as stream:
            cookies = json.load(stream)
        if isinstance(cookies, list) and cookies:
            context.add_cookies(cookies)
    except FileNotFoundError:
        pass
    except Exception:
        pass        # file hỏng -> đăng nhập lại như thường


def vala_save_cookies(page):
    """PPC Web: lưu cookie Vala / SSO (gồm cả cookie phiên) sau khi đăng nhập xong, để lượt sau dùng lại"""
    path = getattr(page.context, "_ppc_cookie_file", None)
    if not path:
        return
    import json
    try:
        cookies = [c for c in page.context.cookies() if "bkav.com" in (c.get("domain") or "")]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as stream:
            json.dump(cookies, stream)
    except Exception:
        pass


_SSO_BUTTON = re.compile(r"Đăng nhập bằng SSO", re.IGNORECASE)


def _vala_sso_button(page):
    """Nút 'Đăng nhập bằng SSO' của trang chào Vala (hết phiên / profile mới) -> locator hoặc None"""
    try:
        btn = page.get_by_role("button", name=_SSO_BUTTON)
        if not btn.count():
            btn = page.get_by_text(_SSO_BUTTON)
        if btn.count() and btn.first.is_visible():
            return btn.first
    except Exception:
        pass
    return None


def _vala_on_login(page) -> bool:
    url = (page.url or "").lower()
    if any(k in url for k in ("login.do", "authenticationendpoint", "iam.bkav.com")):
        return True
    try:
        if page.locator("input[type='password']").count() > 0:
            return True
    except Exception:
        return False
    return _vala_sso_button(page) is not None       # trang chào "Đăng nhập bằng SSO" cũng là chưa đăng nhập


def _web_prompt_available() -> bool:
    """Đang chạy trong PPC Web (có hộp hỏi người dùng trên web) hay tool desktop"""
    try:
        from app_config import is_runtime_overridden
        return bool(is_runtime_overridden())
    except Exception:
        return False


def _ask_web_otp(message, timeout=OTP_VALID_SEC):
    """PPC Web: hỏi mã OTP trên web của người chạy (chờ tối đa timeout giây, hết -> TimeoutError). Desktop -> None"""
    if not _web_prompt_available():
        return None
    try:
        from web.runner.bridge import ask_user
    except ImportError:
        return None
    return ask_user("otp", message, timeout=timeout)


def otp_left(sent_at) -> int:
    """Số giây mã OTP (gửi lúc sent_at, time.monotonic) còn hiệu lực"""
    return int(OTP_VALID_SEC - (time.monotonic() - sent_at))


def otp_wait_box(page, done, log_callback, tag) -> bool:
    """Chờ ô nhập OTP (gặp nút 'Xác thực bằng SMS' thì bấm – mã gửi về điện thoại). -> True thấy ô / đã vào luôn"""
    clicked = False
    for _ in range(40):
        if done() or page.locator(_OTP_BOX_CSS).count() or page.get_by_role(
                "textbox", name=re.compile(r"OTP", re.IGNORECASE)).count():
            return True
        btn = page.get_by_role("button", name=re.compile(r"Xác thực bằng\s*SMS", re.IGNORECASE))
        try:
            if not clicked and btn.count() and btn.first.is_visible():
                btn.first.click(timeout=5000)
                clicked = True
                log_callback(f"{tag} Đã chọn 'Xác thực bằng SMS' – mã OTP gửi về điện thoại.")
        except Exception:
            pass
        page.wait_for_timeout(500)
    return False


def otp_new_code(page, restart, done, log_callback, tag) -> bool:
    """Mã cũ hết hạn -> xin mã mới: bấm 'Gửi lại mã' nếu trang có, không thì đăng nhập lại từ đầu (restart).
    -> True đã xin được mã mới (hoặc đã vào luôn, xem done()); False không có cách nào"""
    for loc in (page.get_by_role("button", name=_OTP_RESEND), page.get_by_role("link", name=_OTP_RESEND),
                page.get_by_text(_OTP_RESEND)):
        try:
            if loc.count() and loc.first.is_visible() and loc.first.is_enabled():
                label = (loc.first.inner_text() or "").strip()[:30]
                loc.first.click(timeout=5000)
                log_callback(f"{tag} Mã cũ hết hạn -> đã bấm '{label}' để nhận mã mới.")
                page.wait_for_timeout(1500)
                return True
        except Exception:
            continue
    if restart is None:
        return False
    log_callback(f"{tag} Mã cũ hết hạn, trang không có nút gửi lại -> đăng nhập lại từ đầu để nhận mã mới.")
    restart()
    return otp_wait_box(page, done, log_callback, tag)


_OTP_BOX_CSS = ("input[autocomplete='one-time-code'], input[name*='otp' i], input[id*='otp' i], "
                "input[placeholder*='OTP' i], input[inputmode='numeric'], input[maxlength='1']")


def _vala_type_otp(page, code, done=None):
    """Gõ mã OTP như người dùng: bấm vào ô đầu rồi gõ từng số (hợp cả kiểu 1 ô lẫn 6 ô 1 số tự nhảy ô),
    rồi Enter; nút xác nhận còn hiện và bấm được thì bấm (không chờ nút bị khóa)"""
    box = page.get_by_role("textbox", name=re.compile(r"mã OTP|OTP", re.IGNORECASE))
    if not box.count():
        box = page.locator(_OTP_BOX_CSS)
    first = box.first
    first.click(timeout=10000)
    if box.count() == 1:
        first.fill("")
    page.keyboard.type(code, delay=120)
    page.wait_for_timeout(800)
    page.keyboard.press("Enter")
    page.wait_for_timeout(1500)
    if (done() if done else not _vala_on_login(page)):
        return
    for name in ("Tiếp theo", "Xác nhận", "Xác thực", "Đăng nhập", "Tiếp tục"):
        btn = page.get_by_role("button", name=re.compile(name, re.IGNORECASE))
        try:
            if btn.count() and btn.first.is_visible() and btn.first.is_enabled():
                btn.first.click(timeout=5000)
                return
        except Exception:
            continue


def _vala_otp_diag(page) -> str:
    """Mô tả ngắn các ô nhập / nút đang có trên trang OTP (để sửa tool khi Vala đổi giao diện)"""
    try:
        info = page.evaluate("""() => ({
            inputs: [...document.querySelectorAll('input')].filter(i => i.offsetParent).slice(0, 8)
                .map(i => `${i.type}|${i.name || i.id || ''}|${i.placeholder || ''}|max${i.maxLength}`),
            buttons: [...document.querySelectorAll('button')].filter(b => b.offsetParent).slice(0, 8)
                .map(b => `${(b.innerText || '').trim().slice(0, 20)}${b.disabled ? '(khóa)' : ''}`)
        })""")
        return f"Trang Vala ({(page.url or '').split('?')[0][:80]}) – ô nhập: {info.get('inputs')}; nút: {info.get('buttons')}"
    except Exception:
        return ""


def _vala_web_otp(page, log_callback, stop_event, pause_event, label="Vala", done=None, restart=None) -> bool:
    """PPC Web: hỏi OTP trên web, điền vào ô 'Nhập mã OTP', bấm Tiếp theo; sai mã -> hỏi lại (tối đa 3 lần).
    Mã chỉ hiệu lực OTP_VALID_SEC: hộp hỏi đóng khi mã hết hạn, lần sau xin mã mới (otp_new_code, restart()).
    Trả về True nếu đã xử lý (đăng nhập xong), False nếu không chạy trên web.
    label / done(): dùng chung cho CCS (cùng hệ thống OTP) – done() = đã vào được hệ thống (mặc định: hết trang đăng nhập Vala)"""
    if not _web_prompt_available():
        return False
    done = done or (lambda: not _vala_on_login(page))
    tag = f"[{label.upper()}]"
    # Chỉ hỏi OTP khi trang ĐÚNG là đang chờ mã (có ô nhập OTP) – không thì Vala chưa gửi tin nhắn nào.
    if not otp_wait_box(page, done, log_callback, tag):
        # KHÔNG viết cụm 'sai ... mật khẩu' ở đây: web coi đó là mật khẩu Bkav sai và đánh lỗi cả lượt
        raise RuntimeError(f"{label} chưa chuyển sang bước nhập OTP (giao diện đăng nhập đổi / tải chậm, hoặc tài khoản "
                           f"đăng nhập chưa đúng). {_vala_otp_diag(page)}")
    if done():
        return True
    sent, note = time.monotonic(), ""
    for attempt in range(1, 4):
        check_pause_and_stop(stop_event, pause_event)
        if otp_left(sent) < OTP_MIN_LEFT_SEC:
            if not otp_new_code(page, restart, done, log_callback, tag):
                raise RuntimeError(f"Mã OTP {label} đã hết hạn ({OTP_VALID_SEC // 60} phút) và không xin được mã mới – "
                                   f"chạy lại lượt. {_vala_otp_diag(page)}")
            if done():
                return True
            sent, note = time.monotonic(), " (mã MỚI – mã trước đã hết hạn)"
        left = otp_left(sent)
        log_callback(f"{tag} [⚠️ CẦN XÁC THỰC] Nhập mã OTP {label} trên web (chuông 🔔 / hộp yêu cầu của lượt này) – "
                     f"lần {attempt}/3, mã còn hiệu lực {left} giây.")
        try:
            code = _ask_web_otp(f"Nhập mã OTP {label} vừa gửi về điện thoại của bạn{note} – mã chỉ còn hiệu lực {left} giây", left)
        except TimeoutError:
            log_callback(f"{tag} [!] Hết {OTP_VALID_SEC // 60} phút chưa nhập mã – mã đã hết hạn.")
            sent = -OTP_VALID_SEC                 # lần sau xin mã mới
            continue
        if code is None:
            return False
        note = " (mã trước không đúng, nhập lại)"
        code = re.sub(r"\D", "", str(code))
        try:
            _vala_type_otp(page, code, done)
        except Exception as e:
            log_callback(f"{tag} [!] Không điền được mã OTP ({_first_line(e)}). {_vala_otp_diag(page)}")
        for _ in range(20):
            check_pause_and_stop(stop_event, pause_event)
            page.wait_for_timeout(1000)
            if done():
                log_callback(f"{tag} [+] Đã đăng nhập {label}.")
                return True
        log_callback(f"{tag} [!] Vẫn ở trang đăng nhập sau khi nhập OTP – có thể mã sai. {_vala_otp_diag(page)}")
    raise RuntimeError(f"Nhập OTP {label} sai / quá hạn 3 lần – chạy lại lượt để nhận mã mới.")


def _vala_wait_ready(page, stop_event, pause_event, seconds=30):
    """Chờ Vala tải xong: hoặc ra trang đăng nhập, hoặc vào được giao diện chat (profile mới / mạng chậm -> trang trắng
    vài chục giây rồi mới chuyển sang trang đăng nhập; kiểm tra quá sớm sẽ tưởng là đã đăng nhập)"""
    for _ in range(seconds * 2):
        check_pause_and_stop(stop_event, pause_event)
        if _vala_on_login(page):
            return
        try:
            # Giao diện cũ: khung chat / ô tìm kiếm luôn hiện. Vala 20/10/2026: thanh trái có mục 'Trò chuyện', ô 'Nhập tin nhắn...'
            if page.locator("#snw-home-app-chat-wrap, input[placeholder*='Tìm kiếm'], ._2tb72").count() \
                    or page.get_by_text(re.compile(r"^(Trò chuyện|Bảng tin)$")).count() \
                    or page.get_by_placeholder(re.compile(r"Nhập tin nhắn", re.I)).count():
                return
        except Exception:
            pass
        page.wait_for_timeout(500)


def _vala_login(page, user, password, log_callback, stop_event, pause_event):
    _vala_login_inner(page, user, password, log_callback, stop_event, pause_event)
    if not _vala_on_login(page):
        vala_save_cookies(page)         # PPC Web: giữ phiên cho các lượt sau (không phải OTP lại)


def _vala_login_inner(page, user, password, log_callback, stop_event, pause_event):
    _vala_fill_login(page, user, password, log_callback, stop_event, pause_event)

    def restart():          # mã OTP hết hạn mà trang không có nút gửi lại -> đăng nhập lại từ đầu để Vala gửi mã mới
        page.goto(VALA_START_URL, wait_until="domcontentloaded", timeout=45000)
        _vala_fill_login(page, user, password, log_callback, stop_event, pause_event)
    if _vala_on_login(page) and _vala_web_otp(page, log_callback, stop_event, pause_event, restart=restart):
        return
    if _vala_on_login(page):
        log_callback(f"[VALA] [⚠️ CẦN XÁC THỰC] Nhập mã OTP trên cửa sổ Chrome (chờ tối đa {VALA_OTP_WAIT_SEC // 60} phút)...")
    waited = 0
    while _vala_on_login(page):
        check_pause_and_stop(stop_event, pause_event)
        page.wait_for_timeout(1000)
        waited += 1
        if waited % 30 == 0:
            log_callback(f"    ... vẫn đang chờ đăng nhập Vala ({waited}s / {VALA_OTP_WAIT_SEC}s) ...")
        if waited >= VALA_OTP_WAIT_SEC:
            raise RuntimeError(f"Chưa đăng nhập Vala sau {VALA_OTP_WAIT_SEC // 60} phút.")


def _vala_fill_login(page, user, password, log_callback, stop_event, pause_event):
    """Mở được tới bước OTP: trang chào -> SSO -> điền tài khoản / mật khẩu -> chọn SMS (còn phiên thì vào luôn)"""
    _vala_wait_ready(page, stop_event, pause_event)
    if not _vala_on_login(page):
        return
    sso = _vala_sso_button(page)
    if sso is not None:
        # Trang chào Vala -> bấm "Đăng nhập bằng SSO": còn phiên SSO thì tự vào luôn, không thì sang form tài khoản
        log_callback("[VALA] Vala đang ở trang chào -> bấm 'Đăng nhập bằng SSO'...")
        try:
            sso.click(timeout=10000)
        except Exception as e:
            log_callback(f"[VALA] [!] Không bấm được nút 'Đăng nhập bằng SSO' ({_first_line(e)}).")
        for _ in range(40):         # chờ chuyển trang (tối đa 20 giây)
            check_pause_and_stop(stop_event, pause_event)
            page.wait_for_timeout(500)
            if _vala_sso_button(page) is None:
                break
        _vala_wait_ready(page, stop_event, pause_event)
        if not _vala_on_login(page):
            log_callback("[VALA] [+] Đã đăng nhập Vala (phiên SSO còn hiệu lực).")
            return
    try:
        account_box = page.get_by_role("textbox", name="Nhập tài khoản")
        try:
            account_box.wait_for(timeout=8000)
        except Exception:
            if _web_prompt_available():
                # Trang đăng nhập mới chuyển hướng / tải chậm -> nạp lại 1 lần rồi chờ thêm
                page.reload(wait_until="domcontentloaded", timeout=45000)
                account_box.wait_for(timeout=20000)
            else:
                raise
        account_box.fill(user, timeout=8000)
        page.get_by_test_id("login-page-password-input").fill(password)
        page.get_by_role("button", name="Tiếp theo").click()
        page.wait_for_timeout(2500)
        btn_sms = page.get_by_role("button", name=re.compile(r"Xác thực bằng\s*SMS", re.IGNORECASE))
        if btn_sms.count() and btn_sms.first.is_visible():
            btn_sms.first.click()           # chỉ yêu cầu gửi mã OTP về điện thoại của chính người dùng
            page.wait_for_timeout(1500)
    except Exception as e:
        if _web_prompt_available():
            # Web: chưa gửi được tài khoản thì Vala CHƯA gửi OTP -> không hỏi OTP (tránh người dùng chờ tin nhắn không tới)
            shot = save_debug_screenshot(page, "vala_login_debug.png")
            raise RuntimeError(f"Không điền được form đăng nhập Vala ({_first_line(e)}) – Vala chưa gửi OTP. "
                               f"{_vala_otp_diag(page)}" + (" (có ảnh màn hình trong dữ liệu lượt)" if shot else ""))
        log_callback(f"[VALA] [!] Không tự điền được form đăng nhập ({_first_line(e)}) - hãy đăng nhập tay trên Chrome.")


def split_recipients(text) -> list:
    """'HuyLV; Nhóm trực HTKH' -> ['HuyLV', 'Nhóm trực HTKH'] (cách nhau dấu ; hoặc xuống dòng)"""
    return [x.strip() for x in re.split(r"[;\n]+", str(text or "")) if x.strip()]


VALA_CHAT_PANEL = "#snw-home-app-chat-wrap"
ACC_ONLY_POLLS = 20         # acc: 10 giây đầu chỉ nhận dạng 'Tên (acc)', sau đó mới thử tên nhóm 1 chữ


def _vala_match_res(recipient) -> list:
    """
    Cách nhận ra người nhận trong kết quả tìm kiếm Vala: [(regex, được tìm ngoài khung Trò chuyện, từ lượt chờ thứ mấy)].
    - acc -> tên hiển thị dạng 'Lê Văn Huy (HuyLV)' (như code cũ, tìm cả trang được vì có ngoặc nên không nhầm)
    - tên nhóm -> đúng nguyên tên, CHỈ trong khung Trò chuyện: tìm cả trang sẽ khớp nhầm tên tác giả bài đăng trên
      trang chủ (vd 'HuyLV') -> mở trang cá nhân. Acc 1 chữ cũng có thể là tên nhóm -> chỉ thử sau ACC_ONLY_POLLS lượt
    """
    exact = re.compile(r"^\s*" + r"\s+".join(re.escape(w) for w in recipient.split()) + r"\s*$", re.IGNORECASE)
    if re.fullmatch(r"[\w.\-]+", recipient):
        return [(re.compile(r"\(\s*" + re.escape(recipient) + r"\s*\)", re.IGNORECASE), True, 0),
                (exact, False, ACC_ONLY_POLLS)]
    return [(exact, False, 0)]


def send_via_vala(report, user, password, recipient, log_callback, stop_event, pause_event, image_path=None,
                  files=None):
    """Gửi báo cáo trên Vala cho 'recipient': 1 hoặc nhiều người nhận cách nhau ';' - mỗi người là acc (vd HuyLV) hoặc
    tên nhóm chat (đúng nguyên tên như trên Vala). Mặc định chính acc đang dùng. Người nhận nào lỗi -> ghi log, gửi tiếp
    người khác; cuối cùng còn người lỗi -> raise. image_path: gửi kèm 1 ảnh (trước tin chữ) – lỗi ảnh vẫn gửi tin chữ"""
    recipients = split_recipients(recipient) or [user]
    log_callback(f"[VALA] Mở Vala để gửi báo cáo cho {', '.join(recipients)}...")

    def _open(pw, hidden):
        try:
            # Chrome ẩn: đặt kích thước trang cố định (no_viewport khi ẩn làm trang Vala trắng / không hiện form)
            size = {"viewport": {"width": 1600, "height": 1000}} if hidden else {"no_viewport": True}
            ctx = pw.chromium.launch_persistent_context(
                chrome_profile_dir("vala"), channel="chrome", headless=hidden,
                args=(HIDDEN_WINDOW_ARGS if hidden else ["--start-maximized"]), **size)
            vala_restore_cookies(ctx, "vala")
        except Exception as e:
            if re.search(r"already in use|ProcessSingleton", str(e), re.IGNORECASE):
                raise RuntimeError("Profile Chrome 'User Data PPC' đang bị cửa sổ Chrome khác dùng (task KPI?). Đóng nó rồi chạy lại.")
            raise
        pg = ctx.pages[0] if ctx.pages else ctx.new_page()
        # Vala 20/10/2026: /start mở Bảng tin -> vào thẳng trang chat (chưa đăng nhập thì Vala vẫn chuyển sang trang SSO)
        pg.goto("https://vala.bkav.com/messenger/", timeout=45000, wait_until="domcontentloaded")
        pg.wait_for_timeout(3000)
        return ctx, pg

    with sync_playwright() as p:
        hidden = chrome_hidden()
        context, page = _open(p, hidden)
        if hidden and _vala_on_login(page) and not _web_prompt_available():
            # Vala hết phiên đăng nhập -> cần OTP: mở lại Chrome HIỆN LÊN để người dùng nhập (profile chỉ mở được 1 lần)
            log_callback("[VALA] Vala cần đăng nhập lại (OTP) -> mở Chrome hiện lên để bạn nhập mã...")
            context.close()
            context, page = _open(p, False)
        try:
            _vala_login(page, user, password, log_callback, stop_event, pause_event)

            def _fail(step):
                shot = save_debug_screenshot(page, "vala_debug.png")
                raise RuntimeError(step + (f" (ảnh màn hình: {shot})" if shot else ""))

            failed = []
            for rcp in recipients:
                check_pause_and_stop(stop_event, pause_event)
                try:
                    _send_one(page, rcp, report, log_callback, stop_event, pause_event, _fail, image_path=image_path,
                              files=files)
                    log_callback(f"[VALA] [+] Đã gửi báo cáo cho {rcp}.")
                except (InterruptedError, BrowserClosedError):
                    raise
                except Exception as e:
                    failed.append(f"{rcp}: {_first_line(e)}")
                    log_callback(f"[VALA] [-] Không gửi được cho {rcp}: {_first_line(e)} - gửi tiếp người khác.")
            if failed:
                raise RuntimeError("không gửi được cho " + "; ".join(failed))
        finally:
            try:
                context.close()
            except Exception:
                pass


VALA_MESSENGER_URL = "https://vala.bkav.com/messenger/"
# Vala trước: "Tìm kiếm và bắt đầu cuộc hội thoại"; Vala 20/10/2026: "Tìm kiếm và bắt đầu hội thoại" (ẩn sau biểu tượng 🔍)
_CHAT_SEARCH_RE = re.compile(r"Tìm kiếm và bắt đầu (cuộc )?hội", re.IGNORECASE)
_CHAT_SEARCH_ICON = "._2tb72"       # biểu tượng 🔍 cạnh chữ "Trò chuyện" (theo code click người dùng ghi 20/10/2026)


_HIDE_BANNER_JS = """
() => {
  // Dải vàng 'Kết nối trực tuyến đến hệ thống tạm thời bị gián đoạn...' của Vala đè lên đầu cột Trò chuyện -> che nút 🔍
  let n = 0;
  for (const el of document.querySelectorAll('body *')) {
    if (el.children.length > 3) continue;
    const t = (el.innerText || '').trim();
    if (!/^Kết nối trực tuyến .*gián đoạn/i.test(t)) continue;
    let box = el;
    while (box.parentElement && box.parentElement !== document.body
           && (box.parentElement.innerText || '').trim().length < t.length + 40) box = box.parentElement;
    box.style.setProperty('display', 'none', 'important');
    n++;
  }
  return n;
}
"""


def vala_hide_banners(page) -> int:
    """Ẩn dải báo 'kết nối gián đoạn' của Vala (chỉ ẩn trên màn hình, không ảnh hưởng Vala). Trả về số dải đã ẩn"""
    try:
        return page.evaluate(_HIDE_BANNER_JS) or 0
    except Exception:
        return 0


def vala_chat_search(page, timeout_ms=30000):
    """Ô 'Tìm kiếm và bắt đầu cuộc hội thoại' của phần CHAT. Vala bản mới (20/10/2026) mở trang Bảng tin sau đăng nhập –
    ô tìm kiếm chat chỉ có ở phần Chat -> chưa thấy thì mở trang chat (/messenger/), vẫn chưa thì bấm biểu tượng chat ở
    thanh bên trái. Không thấy -> raise"""
    search = page.get_by_role("textbox", name=_CHAT_SEARCH_RE)

    def _wait(ms):
        try:
            search.first.wait_for(timeout=ms)
            return True
        except Exception:
            return False

    def _open_search_icon():
        # Vala mới: ô tìm kiếm ẩn sau biểu tượng 🔍 – bấm (code click ghi lại bấm 2 lần mới hiện ô)
        icon = page.locator(f"{_CHAT_SEARCH_ICON} > svg, {_CHAT_SEARCH_ICON}").first
        vala_hide_banners(page)
        for _ in range(2):
            try:
                if not icon.count():
                    return False
                try:
                    icon.click(timeout=5000)
                except Exception:
                    # Bị phần tử khác đè (dải báo, popup...) -> bấm thẳng bằng sự kiện click, không cần trúng tọa độ
                    vala_hide_banners(page)
                    icon.dispatch_event("click")
            except Exception:
                return False
            if _wait(3000):
                return True
        return False

    if _wait(min(5000, timeout_ms)) or _open_search_icon():
        return search.first
    try:
        page.goto(VALA_MESSENGER_URL, timeout=45000, wait_until="domcontentloaded")
        page.wait_for_timeout(3000)
        if _wait(5000) or _open_search_icon() or _wait(timeout_ms):
            return search.first
    except Exception:
        pass
    for pattern in (r"^(Chat|Trò chuyện|Tin nhắn|Messenger)$", r"Chat|Trò chuyện|Tin nhắn|Messenger"):
        for role in ("link", "button", "menuitem", "tab"):
            item = page.get_by_role(role, name=re.compile(pattern, re.IGNORECASE))
            try:
                if item.count():
                    item.first.click(timeout=5000)
                    if _wait(8000) or _open_search_icon():
                        return search.first
            except Exception:
                continue
    search.first.wait_for(timeout=3000)       # lần cuối: raise TimeoutError nếu vẫn không thấy
    return search.first


def vala_message_editor(page, timeout_ms=15000):
    """Ô 'Nhập tin nhắn...' của cuộc trò chuyện đang mở. Vala đổi giao diện vài lần (combobox có mô tả / textbox / ô
    contenteditable có placeholder) -> thử lần lượt các kiểu cho tới khi thấy 1 ô đang hiện. Không thấy -> None"""
    rx = re.compile(r"Nhập tin nhắn", re.IGNORECASE)
    candidates = [
        lambda: page.get_by_role("combobox", description="Nhập tin nhắn...", exact=True),
        lambda: page.get_by_role("combobox", name=rx),
        lambda: page.get_by_role("textbox", name=rx),
        lambda: page.get_by_placeholder(rx),
        lambda: page.locator("[contenteditable='true'][placeholder*='Nhập tin nhắn'], "
                             "[contenteditable='true'][data-placeholder*='Nhập tin nhắn'], "
                             "[contenteditable='true'][aria-placeholder*='Nhập tin nhắn']"),
    ]
    deadline = time.time() + timeout_ms / 1000
    while time.time() < deadline:
        for make in candidates:
            try:
                loc = make()
                for k in range(min(loc.count(), 3)):
                    if loc.nth(k).is_visible():
                        return loc.nth(k)
            except Exception:
                continue
        page.wait_for_timeout(500)
    return None


_DROP_FILE_JS = """
async ([b64, name, mime, mode]) => {
  // Đưa file (ảnh / Excel...) vào ô chat như người dùng DÁN (Ctrl+V) hoặc KÉO THẢ – tạo file ngay trong trình duyệt,
  // không dùng clipboard của Windows (chạy được cả khi Chrome ẩn / máy khóa màn hình)
  const bytes = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
  const file = new File([bytes], name, {type: mime});
  const dt = new DataTransfer();
  dt.items.add(file);
  const editor = document.activeElement && document.activeElement !== document.body ? document.activeElement
    : document.querySelector('[contenteditable="true"], textarea');
  if (!editor) return 'no-editor';
  if (mode === 'paste') {
    editor.dispatchEvent(new ClipboardEvent('paste', {clipboardData: dt, bubbles: true, cancelable: true}));
    return 'paste';
  }
  const target = editor.closest('form') || editor.parentElement || editor;
  for (const type of ['dragenter', 'dragover', 'drop']) {
    target.dispatchEvent(new DragEvent(type, {dataTransfer: dt, bubbles: true, cancelable: true}));
  }
  return 'drop';
}
"""
_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         ".xls": "application/vnd.ms-excel", ".pdf": "application/pdf", ".txt": "text/plain"}


def _vala_attach_file(page, editor, file_path, log_callback):
    """Gửi 1 file (ảnh / Excel...) vào cuộc trò chuyện đang mở: lần lượt thử DÁN thẳng vào ô chat -> KÉO THẢ vào khung
    chat -> ô chọn file (input type=file). Không qua clipboard Windows, không mở hộp thoại chọn file. Không gửi được -> raise.
    Kiểm tra đã gửi: ảnh -> có thêm ảnh trong khung chat; file khác -> tên file hiện thêm trong khung chat"""
    import base64

    path = Path(file_path)
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    mime = _MIME.get(path.suffix.lower(), "application/octet-stream")
    is_image = mime.startswith("image/")
    label = "ảnh" if is_image else f"file {path.name}"

    def _marker():
        if is_image:
            return page.locator("img").count()
        try:
            # Vala chèn ký tự ẩn (zero-width / gạch nối mềm) vào tên file để xuống dòng -> bỏ trước khi đếm
            return page.evaluate(
                "stem => (document.body.innerText || '').replace(/[\\u200B-\\u200D\\uFEFF\\u00AD]/g, '')"
                ".split(stem).length - 1", path.stem[:40])
        except Exception:
            return 0

    def _pending():
        # File đang chờ gửi trong ô soạn tin (khung xem trước có nút HỦY)
        try:
            cancel = page.get_by_text(re.compile(r"^\s*HỦY\s*$", re.IGNORECASE))
            return any(cancel.nth(k).is_visible() for k in range(min(cancel.count(), 5)))
        except Exception:
            return False

    def _sent(before, had_pending):
        for tick in range(30):
            page.wait_for_timeout(500)
            if _marker() > before:
                return True
            # Dấu hiệu thứ 2: trước khi Enter có file chờ gửi, sau Enter khung chờ biến mất = Vala đã gửi đi
            if had_pending and tick >= 4 and not _pending():
                return True
        return False

    def _cleanup():
        # Dọn lớp phủ "Nhả chuột để gửi tệp" (kéo thả giả) + bỏ file đang chờ để không gửi lặp khi thử cách khác
        try:
            page.evaluate("() => document.querySelectorAll('*').forEach(e => e.dispatchEvent("
                          "new DragEvent('dragleave', {bubbles: true})))")
        except Exception:
            pass
        try:
            cancel = page.get_by_text(re.compile(r"^\s*HỦY\s*$", re.IGNORECASE))
            for k in range(min(cancel.count(), 5)):
                if cancel.nth(k).is_visible():
                    cancel.nth(k).click(timeout=3000)
                    page.wait_for_timeout(500)
        except Exception:
            pass

    def _confirm():
        # Vala có thể hiện ô xem trước với nút Gửi; không có thì Enter trong ô chat
        send = page.get_by_role("button", name=re.compile(r"^\s*(Gửi|Send)\s*$", re.IGNORECASE))
        if send.count() and send.first.is_visible():
            send.first.click()
        else:
            editor.click()
            page.keyboard.press("Enter")

    tried = []
    for mode in ("paste", "drop", "input"):
        before = _marker()
        try:
            if mode == "input":
                inputs = page.locator("input[type=file]")
                want = "image" if is_image else ""
                target = next((inputs.nth(k) for k in range(inputs.count())
                               if not inputs.nth(k).get_attribute("accept")
                               or (want and want in (inputs.nth(k).get_attribute("accept") or "").lower())), None)
                if target is None:
                    tried.append("ô chọn file: không có")
                    continue
                target.set_input_files(str(path))
            else:
                editor.click()
                if page.evaluate(_DROP_FILE_JS, [data, path.name, mime, mode]) == "no-editor":
                    tried.append(f"{mode}: không thấy ô chat")
                    continue
            page.wait_for_timeout(2000)
            had_pending = _pending()
            _confirm()
            if _sent(before, had_pending):
                how = {"paste": "dán vào ô chat", "drop": "kéo thả", "input": "ô chọn file"}[mode]
                log_callback(f"[VALA] [+] Đã gửi {label} ({how}).")
                return
            tried.append(f"{mode}: Vala chưa nhận {label}")
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            tried.append(f"{mode}: {_first_line(e)}")
        if _marker() > before:                  # thực ra đã gửi (kiểm tra chậm) -> KHÔNG thử cách khác kẻo gửi lặp
            log_callback(f"[VALA] [+] Đã gửi {label}.")
            return
        _cleanup()                              # dọn ô chat còn dở trước khi thử cách khác
        try:
            editor.click(timeout=5000)
            page.keyboard.press("Control+A")
            page.keyboard.press("Delete")
        except Exception:
            pass
    raise RuntimeError(f"không gửi được {label} (" + "; ".join(tried) + ")")


_DROP_IMAGE_JS = _DROP_FILE_JS            # tên cũ
_vala_attach_image = _vala_attach_file    # tên cũ


def _send_one(page, recipient, report, log_callback, stop_event, pause_event, _fail, image_path=None, files=None):
    """Tìm 1 người nhận (acc hoặc tên nhóm) trên Vala, mở cuộc trò chuyện, gõ báo cáo và gửi, rồi kiểm tra đã gửi"""
    try:
        search = vala_chat_search(page)
    except Exception:
        _fail("không thấy ô 'Tìm kiếm và bắt đầu cuộc hội thoại' (đã thử mở trang chat Vala)")
    search.click()
    search.fill("")
    search.type(recipient, delay=80)        # gõ từng phím để Vala chạy tìm kiếm như khi gõ tay

    contact = None
    panel = page.locator(VALA_CHAT_PANEL)
    for poll in range(40):
        check_pause_and_stop(stop_event, pause_event)
        has_panel = panel.count() > 0
        for rx, allow_body, from_poll in _vala_match_res(recipient):
            if poll < from_poll:
                continue
            # Không thấy khung Trò chuyện (Vala đổi giao diện) thì đành tìm cả trang
            scopes = [panel] if has_panel else []
            if allow_body or not has_panel:
                scopes.append(page.locator("body"))
            for scope in scopes:
                cands = scope.get_by_text(rx)
                for k in range(min(cands.count(), 10)):
                    if cands.nth(k).is_visible():
                        contact = cands.nth(k)
                        break
                if contact:
                    break
            if contact:
                break
        if contact:
            break
        page.wait_for_timeout(500)
    if not contact:
        try:
            seen = page.evaluate("acc => Array.from(document.querySelectorAll('body *'))"
                                 ".filter(e => e.children.length === 0 && (e.innerText || '').toLowerCase().includes(acc.toLowerCase()))"
                                 ".slice(0, 8).map(e => e.innerText.trim().slice(0, 60))", recipient)
            log_callback(f"[VALA] [i] (Chẩn đoán) Chữ có '{recipient}' trên trang: {seen}")
        except Exception:
            pass
        _fail(f"không thấy người nhận / nhóm '{recipient}' trong kết quả tìm kiếm (acc phải đúng; tên nhóm phải đúng nguyên văn)")
    contact.click()
    page.wait_for_timeout(2500)

    editor = vala_message_editor(page)
    if editor is None:
        try:
            on_profile = page.get_by_text(re.compile(r"Chỉnh sửa thông tin|Dòng thời gian|Theo dõi")).first.is_visible()
        except Exception:
            on_profile = False
        if on_profile:
            _fail(f"bấm vào '{recipient}' nhưng Vala mở TRANG CÁ NHÂN thay vì cuộc trò chuyện - kiểm tra lại người nhận")
        _fail("đã mở cuộc trò chuyện nhưng không thấy ô 'Nhập tin nhắn...'")
    attach_failed = []

    def _attach(path):
        nonlocal editor
        try:
            _vala_attach_file(page, editor, path, log_callback)
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            save_debug_screenshot(page, "vala_dinh_kem.png")
            attach_failed.append(f"{Path(path).name}: {_first_line(e)}")
            log_callback(f"[VALA] [-] Không gửi được {Path(path).name} cho {recipient}: {_first_line(e)}")
        editor = vala_message_editor(page) or editor

    if image_path:                              # ảnh gửi TRƯỚC tin chữ (vd ảnh khung Số liệu Thứ 7)
        _attach(image_path)
    editor.click()
    # Enter = gửi tin; xuống dòng trong cùng 1 tin dùng Shift+Enter
    lines = report.splitlines()
    for i, ln in enumerate(lines):
        check_pause_and_stop(stop_event, pause_event)
        page.keyboard.type(ln)
        if i < len(lines) - 1:
            page.keyboard.press("Shift+Enter")
    page.wait_for_timeout(500)
    page.keyboard.press("Enter")
    page.wait_for_timeout(3000)

    # Xác nhận đã gửi: ô nhập trống lại và tiêu đề báo cáo hiện trong khung chat
    # bỏ emoji / ký hiệu khi so: Vala hiện emoji thành ảnh nên '📊 TỔNG KẾT...' không có nguyên văn trong chữ trang (log 09/11)
    # lọc ký hiệu cả 2 phía: chỉ lọc tiêu đề thì 'RÀ SOÁT 13:50 · Thứ 4' (dấu · còn trong trang) không bao giờ khớp (11/11)
    def _clean(s):
        return re.sub(r"\s+", " ", "".join(ch for ch in s if ch.isalnum() or ch.isspace() or ch in "/:().,-–%")).strip()

    title = _clean(lines[0])
    body = _clean(page.locator("body").inner_text(timeout=10000))
    remain = (editor.inner_text(timeout=5000) or "").strip()
    if title not in body or remain:
        raise RuntimeError("không chắc tin đã gửi (ô nhập chưa trống hoặc chưa thấy tin trong khung chat) - kiểm tra trên Vala.")
    for path in files or []:                    # file (vd Excel chi tiết) gửi SAU tin chữ
        _attach(path)
    if attach_failed:
        raise RuntimeError("đã gửi tin chữ nhưng không gửi được: " + "; ".join(attach_failed))


# ==================== CHẠY TASK ====================
def build_report(report_date, rate, backlog, leave, kd=None) -> str:
    return "\n".join([
        REPORT_TITLE.format(date=report_date.strftime("%d/%m/%Y")),
        f"- Tỷ lệ đáp ứng: {rate or MISSING}",
        f"- Xử lý DSKH: {backlog or MISSING}",
        f"- Số NV nghỉ phép: {leave or MISSING}",
    ] + ([f"- Số NV tăng cường KD: {len(kd)} ({', '.join(kd)})"] if kd else []))


def reconcile_rate_with_sql(report_date, rps_rate, sql_ca3, mysql_cfg, log_callback):
    """
    Tính tỷ lệ đáp ứng nhánh 2 bằng SQL (khung giờ theo loại ngày; có trực tối -> tới 23:59) rồi đối chiếu với rps.
    Báo cáo LUÔN dùng số SQL; lệch với rps -> cảnh báo (tính là mục cần kiểm tra). SQL lỗi -> giữ số rps.
    Trả về (tỷ lệ dùng cho báo cáo dạng '94.75%' hoặc None, các vấn đề)
    """
    from task_kiem_tra_tldu import compute_sql_rate, default_sql_window
    problems = []
    try:
        w_from, w_to = default_sql_window(report_date, sql_ca3)
        res = compute_sql_rate(report_date, w_from, w_to, mysql_cfg)
    except Exception as e:
        problems.append(f"Không tính được tỷ lệ bằng SQL ({_first_line(e)}) - báo cáo tạm dùng số rps.")
        log_callback(f"[Tỷ lệ] [-] {problems[-1]}")
        return rps_rate, problems
    if res["rate"] is None:
        problems.append(f"SQL không có cuộc gọi nhánh 2 nào ({w_from}-{w_to}) - báo cáo tạm dùng số rps.")
        log_callback(f"[Tỷ lệ] [-] {problems[-1]}")
        return rps_rate, problems
    # Số tròn thì bỏ phần thập phân: 100.00% -> 100%, 95.00% -> 95%; số lẻ giữ 2 chữ số (94.75%)
    sql_rate_txt = f"{res['rate']:.2f}".removesuffix(".00") + "%"
    log_callback(f"[Tỷ lệ] SQL nhánh 2 ({w_from}-{w_to}): Tổng {res['total']} = ĐƯ {res['du']} + CĐƯ {res['cdu']} + Nháy {res['nhay']}"
                 f" -> {sql_rate_txt}")
    if rps_rate is None:
        log_callback(f"[Tỷ lệ] [!] Không có số rps để đối chiếu -> báo cáo dùng số SQL {sql_rate_txt}.")
    else:
        try:
            rps_val = float(rps_rate.rstrip("%").replace(",", "."))
        except ValueError:
            rps_val = None
        if rps_val is None or abs(rps_val - res["rate"]) >= 0.01:
            problems.append(f"Tỷ lệ đáp ứng LỆCH: rps {rps_rate} / SQL {sql_rate_txt} -> báo cáo dùng số SQL (rps có thể lỗi đồng bộ).")
            log_callback(f"[Tỷ lệ] [⚠] {problems[-1]}")
        else:
            log_callback(f"[Tỷ lệ] [+] rps và SQL khớp nhau: {sql_rate_txt}.")
    return sql_rate_txt, problems


def run_bao_cao_ngay(report_date, ccs_user, ccs_pass, staff_accs, night_accs, day_accs, do_handover=True,
                     send_vala=True, vala_recipient=None, log_callback=print, stop_event=None, pause_event=None,
                     mysql_cfg=None, sql_ca3=False):
    """Trả về (nội dung báo cáo, danh sách vấn đề cần kiểm tra)"""
    problems = []
    rate = backlog = leave = None
    log_callback(f"[Báo cáo ngày] Số liệu ngày {report_date:%d/%m/%Y} ({['Thứ 2','Thứ 3','Thứ 4','Thứ 5','Thứ 6','Thứ 7','Chủ nhật'][report_date.weekday()]})")

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=chrome_hidden(), args=chrome_args())
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        try:
            # ---- CCS: bàn giao Work 59 + tồn việc ----
            try:
                ccs_host = open_ccs(page, log_callback)
                login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
                log_callback(f"[CCS] ✔ Đăng nhập thành công ({host_label(ccs_host)}).")
                frame = page.frame_locator('iframe[name="pnlcontent"]')

                if do_handover:
                    try:
                        problems += handover_work59(page, frame, night_accs, day_accs, log_callback, stop_event, pause_event)
                    except (InterruptedError, BrowserClosedError):
                        raise
                    except Exception as e:
                        problems.append(f"Lỗi bàn giao Work 59: {_first_line(e)}")
                        log_callback(f"[Bàn giao 59] [-] {problems[-1]}")
                else:
                    log_callback("[Bàn giao 59] Bỏ qua (không tick 'Bàn giao Work 59').")

                check_pause_and_stop(stop_event, pause_event)
                try:
                    backlog, errs = check_backlog(page, frame, report_date, staff_accs, log_callback, stop_event, pause_event)
                    problems += errs
                except (InterruptedError, BrowserClosedError):
                    raise
                except Exception as e:
                    problems.append(f"Lỗi đọc tồn việc: {_first_line(e)}")
                    log_callback(f"[Tồn việc] [-] {problems[-1]}")

                # Lịch trực CCS: có NV (danh bạ task 2.2) trực ca kết thúc sau 21h -> tỷ lệ SQL tính tới 23:59
                check_pause_and_stop(stop_event, pause_event)
                if mysql_cfg and not sql_ca3:
                    try:
                        import task_kiem_tra_tldu as tl
                        roster = tl.read_ccs_roster(page, report_date, log_callback, stop_event)
                        evening = tl.roster_evening(roster, tl.load_staff())
                        if evening:
                            sql_ca3 = True
                            log_callback(f"[Lịch trực CCS] Có trực tối ({', '.join(evening[:6])}"
                                         f"{' ...' if len(evening) > 6 else ''}) -> tỷ lệ SQL tính tới hết ca tối.")
                        else:
                            log_callback("[Lịch trực CCS] Không có NV trực sau 21h -> tỷ lệ SQL tính tới giờ thường.")
                    except (InterruptedError, BrowserClosedError):
                        raise
                    except Exception as e:
                        problems.append(f"Không đọc được lịch trực CCS ({_first_line(e)}) - tỷ lệ SQL tính theo giờ thường "
                                        "(tick 'Trực tối' trên card nếu hôm đó có trực sau 21h).")
                        log_callback(f"[Lịch trực CCS] [-] {problems[-1]}")
            except (InterruptedError, BrowserClosedError):
                raise
            except Exception as e:
                problems.append(f"Lỗi CCS: {_first_line(e)}")
                log_callback(f"[CCS] [-] {problems[-1]}")
                if _main_closed(page):
                    raise BrowserClosedError("Cửa sổ Chrome đã bị đóng.")

            # ---- rps: tỷ lệ đáp ứng ----
            check_pause_and_stop(stop_event, pause_event)
            try:
                rate, errs = read_rps_rate(context, ccs_user, ccs_pass, report_date, log_callback, stop_event, pause_event)
                problems += errs
            except InterruptedError:
                raise
            except Exception as e:
                problems.append(f"Lỗi đọc rps: {_first_line(e)}")
        finally:
            try:
                context.close()
                browser.close()
            except Exception:
                pass

    # ---- SQL: tỷ lệ đáp ứng nhánh 2 (nguồn CHUẨN, rps có lúc lỗi đồng bộ) ----
    check_pause_and_stop(stop_event, pause_event)
    if mysql_cfg:
        rate, errs = reconcile_rate_with_sql(report_date, rate, sql_ca3, mysql_cfg, log_callback)
        problems += errs
    else:
        problems.append("Chưa có mật khẩu MySQL (⚙ Cài đặt MySQL của task 2.1) - tỷ lệ chỉ lấy từ rps, chưa đối chiếu SQL.")
        log_callback(f"[Tỷ lệ] [!] {problems[-1]}")

    # ---- Google Sheets: NV nghỉ (không cần trình duyệt) ----
    check_pause_and_stop(stop_event, pause_event)
    kd = []
    try:
        leave, errs, kd = read_leave(report_date, log_callback)
        problems += errs
    except Exception as e:
        problems.append(_first_line(e))

    report = build_report(report_date, rate, backlog, leave, kd)
    if rate:
        try:
            thr = rate_ok_threshold()
            if float(rate.rstrip("%").replace(",", ".")) < thr:
                problems.append(f"Tỷ lệ đáp ứng {rate} < {thr:g}% - cần bổ sung giải trình ngay dưới dòng tỷ lệ trước khi gửi "
                                "(chạy task 2.2 'Kiểm tra tỷ lệ đáp ứng thấp' để tìm nguyên nhân).")
        except ValueError:
            pass

    log_callback("\n[Báo cáo ngày] ================ NỘI DUNG BÁO CÁO ================")
    for ln in report.splitlines():
        log_callback(ln)
    log_callback("[Báo cáo ngày] ===================================================")

    # ---- Gửi qua Vala cho chính acc đang dùng (vd HuyLV) ----
    check_pause_and_stop(stop_event, pause_event)
    if send_vala:
        try:
            send_via_vala(report, ccs_user, ccs_pass, vala_recipient or ccs_user, log_callback, stop_event, pause_event)
        except InterruptedError:
            raise
        except Exception as e:
            problems.append(f"Chưa gửi được qua Vala: {_first_line(e)} (báo cáo đã copy sẵn, dán tay được).")

    if problems:
        log_callback(f"[Báo cáo ngày] ⚠ {len(problems)} mục cần kiểm tra:")
        for msg in problems:
            log_callback(f"   - {msg}")
    return report, problems
