import os
import re
import glob
import json
import time
import random
import calendar
import datetime
import warnings

warnings.filterwarnings("ignore", category=UserWarning)

from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.comments import Comment
from openpyxl.styles import PatternFill
from playwright.sync_api import sync_playwright
from app_config import find_resource, get_output_dir, save_output_file, read_config, chrome_hidden, chrome_args, chrome_profile_dir

from ccs_common import open_ccs, ccs_url, keep_ccs_session

# Danh sách NV MẶC ĐỊNH (chỉ dùng khi config.json chưa có "hau_kiem_staff").
# Thêm / xóa NV: bấm "⚙ Cài đặt NV" trên card Hậu kiểm ICD, không cần sửa code.
DEFAULT_HAU_KIEM_STAFF = [
    "TuanTT", "ThuyTRT", "ThanhTTb", "AnhBTVd",
    "DungNGTp", "LongLQc", "DiepLTd", "TaoDV", "AnhLVb"
]
HAU_KIEM_STAFF_CONFIG_KEY = "hau_kiem_staff"
HAU_KIEM_PICK_COUNT = 6         # bốc ngẫu nhiên 6 NV, chia 3 nhóm x 2 người (nhóm chỉ để trình bày, xếp ngẫu nhiên)
ICD_PER_STAFF = 5               # mỗi NV 5 ICD, mỗi ICD 1 tình huống khác nhau
WORK_ID = "439"                 # Nghe HTKT CKS - 439 (chỉ hậu kiểm work này)

LOGIN_WAIT_SEC = 180            # chờ đăng nhập (kể cả khi phải nhập OTP tay trên Chrome)
TABLE_WAIT_SEC = 60             # chờ bảng thống kê tình huống tải xong
AI_BATCH_SIZE = 10              # số ICD gửi AI chấm trong 1 lần gọi
NKXL_TEXT_LIMIT = 1500          # cắt NKXL quá dài khi gửi AI

# NKXL cuối của NV cho ICD: dòng mới nhất của NV trong khoảng quanh lúc NV chốt tình huống
NKXL_BEFORE_ANCHOR_SEC = 24 * 3600
NKXL_AFTER_ANCHOR_SEC = 36 * 3600

TEMPLATE_GLOB = "HK trang thai cuoi*.xlsx"     # lấy file mới nhất khớp tên (đổi T8_2026 -> T9_2026... không cần sửa code)

# Danh mục tình huống work 439 (theo bảng loại vấn đề trên CCS) - AI dùng để chấm NV chọn đúng/sai.
# Tình huống có trong bảng thống kê mà không có ở đây vẫn được chấm, AI dùng tên hiển thị trên CCS làm mô tả.
STATUS_CATALOG = {
    "AIB": "KH hỏi Bkav có PMKT không, KH có nhu cầu sử dụng",
    "BkavPro": "KH cần được CXL sang Bkav Pro để hỗ trợ tiếp",
    "BSP1": "HTKH liên quan đến BSP",
    "CCS1": "KH cần hỗ trợ thay đổi thông tin, địa chỉ trên CCS",
    "CKS1": "Hỗ trợ CKS lần đầu",
    "CKS2": "Cài đặt CKS, môi trường kê khai, các PM liên quan",
    "CKS3": "HTKH rs pin CKS",
    "CKS4": "BTM hiển thị chưa cắm CKS (USB không nhận, Remote desktop...)",
    "CKS5": "KH cần tải giấy chứng nhận CKS",
    "CKS6": "HTKH ký số offline, ký HSĐT",
    "CKS7": "Lỗi hệ thống CKS (500, 122-, không nhận được OTP...)",
    "CKS8": "HTKH Đăng ký, cập nhật CKS Hải quan, Kho bạc",
    "CKS9": "Kiểm tra hạn dùng, cập nhật thông tin NSD CKS, các thắc mắc liên quan đến CKS",
    "CKSRS1": "Hướng dẫn cài đặt và sử dụng RMS lần đầu",
    "CKSRS2": "KH sử dụng RMS gặp lỗi",
    "CKSRS3": "KH cần hỗ trợ RS mật khẩu RMS",
    "eC1": "KH cần Hướng dẫn sử dụng eContract",
    "eC2": "KH cần reset mật khẩu eContract",
    "eC3": "Hướng dẫn KH demo eContract",
    "eC4": "KH sử dụng eContract gặp lỗi",
    "eHD3": "KH cần hỗ trợ thủ tục với CQT (Thông báo phát hành, thông báo hủy, thay đổi thông tin...)",
    "eHD12": "KH cần hướng dẫn về nghiệp vụ thay thế, điều chỉnh, xóa bỏ HĐ",
    "eHD24": "Lỗi hệ thống eHoadon",
    "eServices1": "KH cần được CXL sang các bộ phận Ban kinh doanh Online (mua, gia hạn, xuất HĐ...)",
    "eServices2": "KH cần được CXL sang Phòng 2 để hỗ trợ sản phẩm eHoadon, eQLHD, eCT",
    "eServices3": "Vấn đề chưa xác định do không liên hệ được với KH (cuộc gọi nhỡ, thư chưa xác định gán tạo ICD trên CCS, bên khác chuyển ICD không ghi rõ vấn đề...)",
    "eServices4": "PT, Trưởng nhóm test tổng đài",
    "eServices5": "KH cần tư vấn về các dịch vụ liên quan đến các SP (xuất hóa đơn, địa chỉ chuyển phát, gói cước...)",
    "eServices6": "NV tư vấn các vấn đề liên quan đến sản phẩm (eContract, TVAN, CKS, IVAN...) mà không phải HTKT",
    "ETAX1": "HTKH đăng ký TK ETAX",
    "ETAX2": "HTKH lấy lại mật khẩu ETAX",
    "ETAX3": "HTKH cập nhật CTS trên ETAX",
    "ETAX4": "HTKH nộp tờ khai, nộp tiền thuế eTax",
    "ETAX5": "HTKH tra cứu tờ khai, GNT, thông báo trên ETAX",
    "ETAX6": "Lỗi hệ thống ETAX",
    "HTKK1": "HTKH cài đặt, xử lý lỗi trên HTKK",
    "IVAN1": "HTKH đăng ký và KKBH lần đầu trên Ivan",
    "IVAN2": "HTKH liên quan đến nghiệp vụ IVAN (Hỏi về cách điền dữ liệu, cách nộp tiền bảo hiểm...)",
    "IVAN3": "KH hỏi về HSD của tài khoản IVAN",
    "IVAN4": "KH cần cập nhật thông tin đơn vị IVAN (Cập nhật CTS, MĐV, SĐT, địa chỉ, email...)",
    "IVAN5": "KH góp ý hệ thống IVAN",
    "IVAN6": "KH cần HD tra cứu C12 trên IVAN",
    "IVAN7": "KH cần reset mật khẩu IVAN",
    "IVAN8": "Lỗi hệ thống IVAN",
    "SPK": "KH gọi nhầm số tổng đài",
    "SPK2": "HTKH kê khai trên phần mềm NCC khác gặp lỗi (một cửa, CO, CBSP, IVAN khác...)",
    "TVAN1": "Lỗi hệ thống TVAN",
    "TVAN2": "Gửi tờ khai, phụ lục TVAN trạng thái CG, CTB...",
    "TVAN3": "HTKH gửi, tra cứu tờ khai, phụ lục trên TVAN",
    "TVAN4": "HTKH thay đổi thông tin đơn vị TVAN (Cập nhật CTS, SĐT, địa chỉ, email..)",
    "TVAN5": "HTKH lấy lại mật khẩu TVAN",
    "TVAN6": "HTKH nộp thuế trên TVAN",
}
_CATALOG_BY_UPPER = {k.upper(): k for k in STATUS_CATALOG}

FILL_WRONG = PatternFill("solid", start_color="FFC7CE", end_color="FFC7CE")     # đỏ nhạt: AI chấm SAI
FILL_CHECK = PatternFill("solid", start_color="FFEB9C", end_color="FFEB9C")     # vàng: cần người xác nhận

_ALL_ROWS_JS = "() => Array.from(document.querySelectorAll('table tr')).map(r => Array.from(r.cells).map(c => (c.innerText || '').trim()))"
_ROW_DIAG_JS = """r => Array.from(r.cells).map((c, i) => i + ': ' + (c.innerText || '').trim().slice(0, 25) +
    Array.from(c.querySelectorAll('a')).map(a => ' <a href=' + (a.getAttribute('href') || '') +
    ' onclick=' + (a.getAttribute('onclick') || '') + '>').join('').slice(0, 150))"""


def get_hau_kiem_staff() -> list:
    """Danh sách NV hậu kiểm: lấy từ config.json, chưa có thì dùng DEFAULT_HAU_KIEM_STAFF"""
    raw = read_config().get(HAU_KIEM_STAFF_CONFIG_KEY)
    if isinstance(raw, list):
        staff = []
        for acc in raw:
            acc_s = str(acc).strip()
            if acc_s and acc_s not in staff:
                staff.append(acc_s)
        return staff
    return list(DEFAULT_HAU_KIEM_STAFF)


def _ctl(stop_event, pause_event):
    """Bấm Dừng -> InterruptedError (giao diện hiện ĐÃ DỪNG); Tạm dừng -> chờ"""
    if stop_event and stop_event.is_set():
        raise InterruptedError("Người dùng đã dừng tiến trình.")
    while pause_event and not pause_event.is_set():
        if stop_event and stop_event.is_set():
            raise InterruptedError("Người dùng đã dừng tiến trình.")
        time.sleep(0.3)


def _sleep(seconds, stop_event, pause_event, page=None):
    end = time.time() + seconds
    while True:
        _ctl(stop_event, pause_event)
        remain = end - time.time()
        if remain <= 0:
            return
        step = min(remain, 0.5)
        if page is not None:
            page.wait_for_timeout(int(step * 1000))
        else:
            time.sleep(step)


def safe_write_cell(ws, row, col, value):
    cell = ws.cell(row=row, column=col)
    if isinstance(cell, MergedCell):
        for rng in ws.merged_cells.ranges:
            if (rng.min_row <= row <= rng.max_row) and (rng.min_col <= col <= rng.max_col):
                cell = ws.cell(row=rng.min_row, column=rng.min_col)
                break
    cell.value = value
    return cell


def _add_comment(cell, text):
    c = Comment(text, "PPC Tool")
    c.width, c.height = 420, 160
    cell.comment = c


def find_template() -> str:
    """File template mới nhất trong thư mục template khớp 'HK trang thai cuoi*.xlsx'"""
    tdir = find_resource("template")
    matches = []
    if os.path.isdir(tdir):
        matches = [m for m in glob.glob(os.path.join(tdir, TEMPLATE_GLOB)) if not os.path.basename(m).startswith("~$")]
    if not matches:
        raise FileNotFoundError(f"Không tìm thấy file template '{TEMPLATE_GLOB}' trong thư mục: {tdir}")
    return max(matches, key=os.path.getmtime)


# ==================== TÌNH HUỐNG ====================
_CODE_RE = re.compile(r"^\s*([A-Za-z]+\d*)")
_UNKNOWN_STATUS_RE = re.compile(r"^\s*[A-Za-z]{2,}\d{0,3}\s*[-–:]\s*\S")


def status_code_of(name: str) -> str:
    """'CKS2 - Cài đặt CKS...' -> 'CKS2' (theo cách viết trong danh mục nếu có)"""
    m = _CODE_RE.match(name or "")
    if not m:
        return ""
    code = m.group(1)
    return _CATALOG_BY_UPPER.get(code.upper(), code)


def is_status_name(text: str) -> bool:
    t = (text or "").strip()
    if not t or "tổng" in t.lower():
        return False
    m = _CODE_RE.match(t)
    if m and m.group(1).upper() in _CATALOG_BY_UPPER:
        return True
    return bool(_UNKNOWN_STATUS_RE.match(t))     # tình huống mới chưa có trong danh mục (dạng 'MÃ - mô tả')


# ==================== NKXL ====================
def pick_last_nkxl(rows, acc, status_code, icd_time, month, year):
    """
    NKXL cuối do chính acc viết cho ICD này. Mốc thời gian: giờ ICD (nếu bảng có) hoặc dòng hệ thống
    'Update tình huống ... [MÃ - ...]' của acc (lúc NV chốt tình huống). Không có mốc -> dòng mới nhất trong tháng.
    Trả về (nội dung, thời gian dạng chữ)
    """
    from task_ra_soat_log_nkxl import SYSTEM_NKXL_RE, parse_ccs_time
    acc_l = acc.lower()
    anchor = icd_time
    if anchor is None and status_code:
        code_re = re.compile(r"\[\s*" + re.escape(status_code) + r"\b", re.IGNORECASE)
        for u_name, u_time, u_content in rows:          # bảng xếp mới nhất lên đầu
            if acc_l in u_name.lower() and "update tình huống" in u_content.lower() and code_re.search(u_content):
                dt, _ = parse_ccs_time(u_time)
                if dt and (dt.year, dt.month) == (year, month):
                    anchor = dt
                    break

    best_key, best = None, ("", "")
    for idx, (u_name, u_time, u_content) in enumerate(rows):
        if acc_l not in u_name.lower() or not u_content.strip() or SYSTEM_NKXL_RE.search(u_content):
            continue
        dt, _ = parse_ccs_time(u_time)
        if dt is None:
            continue
        if anchor:
            delta = (dt - anchor).total_seconds()
            if delta < -NKXL_BEFORE_ANCHOR_SEC or delta > NKXL_AFTER_ANCHOR_SEC:
                continue
        elif (dt.year, dt.month) != (year, month):
            continue
        key = (dt, -idx)
        if best_key is None or key > best_key:
            best_key, best = key, (u_content, u_time)
    return best


def extract_problem_kh(nkxl: str) -> str:
    """Phần 'Vấn đề của KH: ...' trong NKXL, không có -> ''"""
    if not nkxl:
        return ""
    # Dừng ở '#', xuống dòng hoặc mục '- Quá trình hỗ trợ' (không dừng ở chữ 'quá trình' giữa câu: "lỗi trong quá trình ký")
    m = re.search(r"Vấn\s*đề\s*của\s*KH[:\s\-]*([^\n\r#]+?)(?=#|[-–]\s*Quá\s*trình\s*hỗ\s*trợ|[\r\n]|$)", nkxl, re.IGNORECASE)
    prob = m.group(1).strip().lstrip("- ") if m else ""
    if prob.lower() in ("", "mã kh", ":"):
        return ""
    return prob


# ==================== BẢNG ICD TRONG POPUP ====================
def find_header(grid):
    """Dòng tiêu đề của danh sách ICD (chỉ để ghi log chẩn đoán)"""
    for cells in grid[:15]:
        norm = " ".join(cells).lower()
        if len(cells) >= 3 and any(k in norm for k in ("người", "nhân viên", "user", "thời gian", "stt")):
            return cells
    return None


ICD_DETAIL_PATH = "Managements/Common/CopyIncidentProcess.aspx?Incident_Id={}"


def icd_detail_url(icd_id) -> str:
    """Link trang chi tiết ICD trên địa chỉ CCS đang dùng (ccs3 / ccs2 / ccs)"""
    return ccs_url(ICD_DETAIL_PATH.format(icd_id))
# Ô thời gian ICD trên CCS: <span onclick="OpenICDProcessDetail(169985225);">30/09/2026 10:11</span>
_ICD_SPAN_JS = """r => { const el = r.querySelector("[onclick*='OpenICDProcessDetail']");
    return el ? [el.getAttribute('onclick') || '', (el.innerText || '').trim()] : null; }"""


def get_icd_from_row(row_loc) -> tuple:
    """(mã ICD, thời gian ICD dạng chữ) từ ô có onclick OpenICDProcessDetail(id); không có -> ('', '')"""
    try:
        found = row_loc.evaluate(_ICD_SPAN_JS)
    except Exception:
        found = None
    if found:
        m = re.search(r"OpenICDProcessDetail\(\s*['\"]?(\d+)", found[0])
        if m:
            return m.group(1), found[1]
    return "", ""


# Link HSKH trong danh sách ICD: onclick=openDetailTechSupport(event,this,<mã KH>,<mã ICD>,1,439)
_TECH_SUPPORT_JS = """r => { const el = r.querySelector("[onclick*='openDetailTechSupport']");
    return el ? (el.getAttribute('onclick') || '') : ''; }"""
_TECH_SUPPORT_RE = re.compile(r"openDetailTechSupport\(\s*event\s*,\s*this\s*,\s*['\"]?\d+['\"]?\s*,\s*['\"]?(\d+)", re.IGNORECASE)


def get_icd_from_hskh_link(row_loc) -> str:
    """Mã ICD nằm sẵn trong link HSKH của dòng danh sách; không có -> ''"""
    try:
        m = _TECH_SUPPORT_RE.search(row_loc.evaluate(_TECH_SUPPORT_JS) or "")
    except Exception:
        m = None
    return m.group(1) if m else ""


# Trong trang hồ sơ KH, mỗi ICD có ô thời gian bấm được: OpenICDProcessDetail(id) -> [mã ICD, giờ ICD, chữ cả dòng]
_PROFILE_ICDS_JS = r"""() => {
    const seen = new Set(), out = [];
    document.querySelectorAll("[onclick*='OpenICDProcessDetail']").forEach(el => {
        const m = (el.getAttribute('onclick') || '').match(/OpenICDProcessDetail\(\s*['"]?(\d+)/);
        if (!m || seen.has(m[1])) return;
        seen.add(m[1]);
        const tr = el.closest('tr');
        out.push([m[1], (el.innerText || '').trim(), tr ? (tr.innerText || '').replace(/\s+/g, ' ').trim() : '']);
    });
    return out;
}"""
_DATETIME_RE = re.compile(r"\d{1,2}/\d{1,2}/\d{4}\s+\d{1,2}:\d{2}")
ICD_MAX_TRY = 5                 # số ICD tối đa mở thử trong 1 hồ sơ để tìm đúng ICD của tình huống


def rank_profile_icds(cands, acc, st_code, row_times, month, year) -> list:
    """
    Xếp các ICD trong hồ sơ KH theo khả năng là ICD đang hậu kiểm:
    trùng giờ với dòng trong danh sách tình huống > có tên NV > có mã tình huống > thuộc tháng hậu kiểm.
    Trả về [(mã ICD, giờ ICD dạng chữ)]
    """
    from task_ra_soat_log_nkxl import parse_ccs_time
    code_re = re.compile(r"(?<![A-Za-z0-9])" + re.escape(st_code) + r"(?!\d)", re.IGNORECASE) if st_code else None
    ranked = []
    for icd_id, t_text, row_text in cands:
        dt, _ = parse_ccs_time(t_text)
        score = 0
        if dt and dt in row_times:
            score += 8
        if acc.lower() in row_text.lower():
            score += 4
        if code_re and code_re.search(row_text):
            score += 2
        if dt and (dt.year, dt.month) == (year, month):
            score += 1
        if score:
            ranked.append((score, dt or datetime.datetime.min, icd_id, t_text))
    ranked.sort(reverse=True)
    return [(icd_id, t_text) for _, _, icd_id, t_text in ranked]


def icd_has_status(rows, body_text, st_code) -> bool:
    """ICD có dòng 'Update tình huống HTKH thành [MÃ...' -> đúng là ICD của tình huống này"""
    if not st_code:
        return False
    code_re = re.compile(r"\[\s*" + re.escape(st_code) + r"\b", re.IGNORECASE)
    for _, _, content in rows:
        if "update tình huống" in content.lower() and code_re.search(content):
            return True
    return bool(re.search(r"update tình huống[^\n\[]*\[\s*" + re.escape(st_code) + r"\b", body_text or "", re.IGNORECASE))


def pick_icd_nkxl(rows, acc) -> tuple:
    """NKXL mới nhất do acc viết trong trang chi tiết ICD (bỏ dòng hệ thống). Trả về (nội dung, thời gian)"""
    from task_ra_soat_log_nkxl import SYSTEM_NKXL_RE, parse_ccs_time
    best_key, best = None, ("", "")
    for idx, (u_name, u_time, u_content) in enumerate(rows):
        if acc.lower() not in u_name.lower() or not u_content.strip() or SYSTEM_NKXL_RE.search(u_content):
            continue
        dt, _ = parse_ccs_time(u_time)
        key = (dt or datetime.datetime.min, -idx)
        if best_key is None or key > best_key:
            best_key, best = key, (u_content, u_time)
    return best


def open_icd_detail(context, icd_id, stop_event, pause_event):
    """Mở trang chi tiết ICD -> (các dòng NKXL [(người, thời gian, nội dung)], chữ toàn trang)"""
    from task_ra_soat_log_nkxl import read_nkxl_rows
    icd_page = context.new_page()
    try:
        icd_page.goto(icd_detail_url(icd_id), timeout=30000, wait_until="domcontentloaded")
        _sleep(1.5, stop_event, pause_event, icd_page)
        rows = read_nkxl_rows(icd_page)
        try:
            body = icd_page.inner_text("body", timeout=5000)
        except Exception:
            body = ""
        return rows, body
    finally:
        try:
            icd_page.close()
        except Exception:
            pass


# ==================== CÀO CCS ====================
def _login(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event):
    link = page.get_by_role("link", name="Thống kê tình huống AC")
    try:
        txt_user = page.get_by_role("textbox", name="Tên đăng nhập")
        if txt_user.is_visible():
            log_callback(f"[CCS3] Đang điền tài khoản '{ccs_user}'...")
            txt_user.fill(ccs_user)
            page.get_by_role("textbox", name="Mật khẩu").fill(ccs_pass)
            try:
                chk = page.locator("input[type='checkbox']").first
                if chk.is_visible() and not chk.is_checked():
                    chk.check()
            except Exception:
                pass
            page.get_by_role("button", name="Đăng nhập").click()
    except Exception as e:
        log_callback(f"[CCS3] [!] Không tự điền được form đăng nhập ({str(e)[:80]}) - hãy đăng nhập tay trên Chrome.")

    start = time.time()
    hidden = chrome_hidden()
    wait_sec = 30 if hidden else LOGIN_WAIT_SEC       # Chrome ẩn: không ai nhập tay / OTP được -> không chờ lâu
    hinted = hidden
    while time.time() - start < wait_sec:
        _ctl(stop_event, pause_event)
        try:
            if link.is_visible():
                log_callback("[CCS3] [+] ĐĂNG NHẬP THÀNH CÔNG!")
                return
        except Exception:
            pass
        if not hinted and time.time() - start > 10:
            log_callback(f"[CCS3] Chưa vào được CCS. Nếu cần OTP / đăng nhập tay, hãy làm trên cửa sổ Chrome (tool chờ tối đa {LOGIN_WAIT_SEC // 60} phút)...")
            hinted = True
        _sleep(1, stop_event, pause_event, page)
    if hidden:
        raise RuntimeError("Không đăng nhập được CCS (CCS đòi nhập OTP / đăng nhập tay, hoặc tài khoản / mật khẩu CCS chưa đúng). "
                           "Nếu cần nhập tay: bỏ tick 'Chạy Chrome ẩn' trong ⚙ Cài đặt chung rồi chạy lại.")
    raise RuntimeError(f"Không đăng nhập được CCS sau {LOGIN_WAIT_SEC // 60} phút (chưa nhập OTP, hoặc tài khoản / mật khẩu CCS chưa đúng).")


def _fill_date(page, inp, d: datetime.date, time_str: str, label: str, log_callback):
    """Điền ngày dd/mm/yyyy; Chrome hiểu nhầm thành mm/dd thì điền lại dạng đảo. Không khớp -> báo lỗi (không chạy với khoảng ngày sai)."""
    wanted = d.strftime("%d/%m/%Y")
    swapped = f"{d.month:02d}/{d.day:02d}/{d.year}"
    val = ""
    for typed in (wanted, swapped):
        inp.click()
        inp.fill(f"{typed} {time_str}")
        inp.press("Tab")
        page.wait_for_timeout(400)
        val = inp.input_value().strip()
        m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", val)
        if m and (int(m.group(1)), int(m.group(2)), int(m.group(3))) == (d.day, d.month, d.year):
            if typed != wanted:
                log_callback(f"[CCS3] [Tự cân chỉnh] Ô {label} hiểu ngày theo kiểu tháng/ngày -> đã điền lại, hiện '{val}'.")
            return val
    raise RuntimeError(f"Không điền được ô {label} = {wanted} (ô đang hiện '{val}'). Kiểm tra lại trang Thống kê tình huống AC.")


def open_status_popup(page, frame, st_name, stop_event, pause_event):
    """Bấm đúp đúng ô tên tình huống (cột 2 bảng thống kê) để mở danh sách ICD; thử lại 1 lần nếu cửa sổ không mở"""
    cell = frame.locator("table tr td:nth-child(2)").filter(has_text=st_name).first
    last_err = None
    for attempt in range(2):
        _ctl(stop_event, pause_event)
        try:
            cell.scroll_into_view_if_needed(timeout=5000)
            with page.expect_popup(timeout=15000) as p1_info:
                cell.dblclick(timeout=8000)
            return p1_info.value
        except InterruptedError:
            raise
        except Exception as e:
            last_err = e
            _sleep(2, stop_event, pause_event, page)
    raise last_err


def crawl_ccs_with_playwright(selected_staff, target_month, target_year, ccs_user, ccs_pass, log_callback, stop_event=None, pause_event=None):
    """Trả về (icd_results {acc: [item]}, danh sách tên tình huống trong bảng thống kê)"""
    from task_ra_soat_log_nkxl import read_nkxl_rows, show_all_nkxl, parse_ccs_time, NKXL_PAGE_LIMIT

    log_callback("[PLAYWRIGHT] Khởi chạy Chrome tự động hóa CCS3...")
    icd_results = {acc: [] for acc in selected_staff}
    profile_dir = chrome_profile_dir("playwright")

    with sync_playwright() as p:
        try:
            context = p.chromium.launch_persistent_context(
                user_data_dir=profile_dir,
                channel="chrome",
                headless=chrome_hidden(),
                args=chrome_args(["--start-maximized", "--ignore-certificate-errors"]),
                no_viewport=True
            )
        except Exception as e:
            if re.search(r"already in use|ProcessSingleton|user data dir", str(e), re.IGNORECASE):
                raise RuntimeError("Profile Chrome 'User Data PPC Playwright' đang bị một cửa sổ Chrome khác dùng "
                                   "(lần chạy trước chưa đóng?). Đóng cửa sổ Chrome đó rồi chạy lại.")
            raise
        page = context.pages[0] if context.pages else context.new_page()

        try:
            log_callback("[CCS3] Đang mở trang đăng nhập CCS...")
            open_ccs(page, log_callback)        # ccs3 lỗi -> tự thử ccs2 -> ccs
            _sleep(2, stop_event, pause_event, page)
            _login(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
            # bị CCS đá phiên giữa chừng -> tự đăng nhập lại (tối đa MAX_RELOGIN lần / lượt)
            keep_ccs_session(page, lambda: _login(page, ccs_user, ccs_pass, log_callback, stop_event, None), log_callback)

            # 1. Thống kê tình huống AC, work 439, cả tháng
            log_callback("[CCS3] Vào mục 'Thống kê tình huống AC'...")
            page.get_by_role("link", name="Thống kê tình huống AC").click()
            page.wait_for_selector("iframe[name=\"pnlcontent\"]", timeout=20000)
            _sleep(2, stop_event, pause_event, page)
            frame = page.frame(name="pnlcontent") or page.frame_locator("iframe[name=\"pnlcontent\"]")

            frame.locator("#ddlWork").wait_for(timeout=15000)
            frame.locator("#ddlWork").select_option(WORK_ID)
            log_callback(f"[CCS3] [+] Đã chọn điều kiện: Nghe HTKT CKS - {WORK_ID}")

            first_day = datetime.date(target_year, target_month, 1)
            last_day = datetime.date(target_year, target_month, calendar.monthrange(target_year, target_month)[1])
            inp_from = frame.locator("span[id*='rdpFromDate'] input:visible, input[name*='rdpFromDate']:visible").first
            inp_to = frame.locator("span[id*='rdpToDate'] input:visible, input[name*='rdpToDate']:visible").first
            inp_to.wait_for(timeout=10000)
            val_t = _fill_date(page, inp_to, last_day, "23:59", "Đến ngày", log_callback)
            val_f = _fill_date(page, inp_from, first_day, "00:00", "Từ ngày", log_callback)
            log_callback(f"[CCS3] [+] Dải ngày: '{val_f}' -> '{val_t}'")

            frame.get_by_role("button", name="Thống kê").click()
            log_callback("[CCS3] Đang tải bảng thống kê tình huống (vui lòng chờ hệ thống truy vấn)...")

            # 2. Chờ bảng tải xong (số tình huống không đổi 2 lần đọc liên tiếp)
            status_names, last_count, stable = [], -1, 0
            for wait_sec in range(1, TABLE_WAIT_SEC + 1):
                _sleep(1, stop_event, pause_event, page)
                try:
                    texts = frame.locator("table tr td:nth-child(2)").all_inner_texts()
                except Exception:
                    texts = []
                names = []
                for t in texts:
                    t = t.strip()
                    if is_status_name(t) and t not in names:
                        names.append(t)
                if names and len(names) == last_count:
                    stable += 1
                    if stable >= 2:
                        log_callback(f"[CCS3] [+] Bảng đã tải xong sau {wait_sec}s: {len(names)} tình huống.")
                        break
                else:
                    stable = 0
                last_count, status_names = len(names), names

            if not status_names:
                raise RuntimeError(f"Bảng thống kê không có tình huống nào trong tháng {target_month:02d}/{target_year} "
                                   f"(hoặc CCS tải quá {TABLE_WAIT_SEC}s).")
            unknown = [n for n in status_names if status_code_of(n) not in STATUS_CATALOG]
            if unknown:
                log_callback(f"[CCS3] [i] Tình huống chưa có trong danh mục của tool (AI dùng tên trên CCS để chấm): "
                             f"{', '.join(n[:40] for n in unknown)}")

            random.shuffle(status_names)

            # 3. Mỗi tình huống: mở danh sách ICD, bốc ngẫu nhiên 1 ICD cho mỗi NV chưa đủ 5
            header_logged = diag_logged = False
            for st_name in status_names:
                if all(len(icd_results[acc]) >= ICD_PER_STAFF for acc in selected_staff):
                    log_callback(f"[CCS3] [+] ĐÃ THU THẬP ĐỦ {ICD_PER_STAFF} ICD CHO CẢ {len(selected_staff)} NHÂN VIÊN!")
                    break
                _ctl(stop_event, pause_event)
                st_code = status_code_of(st_name)
                log_callback(f"[CCS3] Mở chi tiết tình huống: {st_name[:40]}...")

                page1 = None
                try:
                    page1 = open_status_popup(page, frame, st_name, stop_event, pause_event)
                    page1.wait_for_load_state("domcontentloaded")
                    _sleep(2, stop_event, pause_event, page1)

                    grid = page1.evaluate(_ALL_ROWS_JS)
                    if not header_logged:
                        header_logged = True
                        header = find_header(grid)
                        log_callback("[CCS3] [i] Danh sách ICD có các cột: " + (" | ".join(c[:20] for c in header) if header else "(không nhận ra dòng tiêu đề)"))

                    staff_by_lower = {a.lower(): a for a in selected_staff}
                    row_idx = [i for i, c in enumerate(grid) if len(c) >= 3]
                    random.shuffle(row_idx)
                    taken_here = set()
                    for i in row_idx:
                        _ctl(stop_event, pause_event)
                        cells = grid[i]
                        # NV xử lý: ô có nội dung đúng bằng acc (không phụ thuộc vị trí cột)
                        acc = next((staff_by_lower[c.strip().lower()] for c in cells if c.strip().lower() in staff_by_lower), None)
                        if not acc or acc in taken_here or len(icd_results[acc]) >= ICD_PER_STAFF:
                            continue
                        if any(it["status_code"] == st_code for it in icd_results[acc]):
                            continue
                        taken_here.add(acc)
                        row_loc = page1.locator("table tr").nth(i)

                        if not diag_logged:
                            diag_logged = True
                            try:
                                log_callback("[CCS3] [i] (Chẩn đoán) Cấu trúc dòng ICD đầu tiên: "
                                             + " || ".join(row_loc.evaluate(_ROW_DIAG_JS)))
                            except Exception:
                                pass

                        # Giờ ghi trên dòng danh sách (nếu có) để khớp đúng ICD trong hồ sơ KH
                        row_times = set()
                        for c in cells:
                            for t in _DATETIME_RE.findall(c):
                                dt, _ = parse_ccs_time(t)
                                if dt:
                                    row_times.add(dt)
                        # Mã ICD có sẵn trong link HSKH của dòng (chuẩn nhất); dự phòng ô OpenICDProcessDetail nếu có
                        icd_id, icd_time_text = get_icd_from_hskh_link(row_loc), ""
                        if not icd_id:
                            icd_id, icd_time_text = get_icd_from_row(row_loc)
                        icd_confirmed = bool(icd_id)
                        nkxl, nkxl_time, profile_url, via_icd = "", "", "", False

                        # Mở hồ sơ KH (link trong dòng, như khi bấm tay)
                        page2 = None
                        try:
                            link_hskh = row_loc.locator("td").nth(2).locator("a").first
                            if link_hskh.count() == 0:
                                link_hskh = row_loc.locator("a").first
                            with page1.expect_popup(timeout=10000) as p2_info:
                                link_hskh.click()
                            page2 = p2_info.value
                            page2.wait_for_load_state("domcontentloaded")
                            _sleep(2, stop_event, pause_event, page2)
                            profile_url = page2.url if not page2.url.startswith("about:") else ""

                            profile_icds = page2.evaluate(_PROFILE_ICDS_JS)
                            if icd_id:
                                # Đã biết chắc mã ICD: lấy giờ ICD trong hồ sơ làm mốc chọn NKXL (không cần mở trang ICD)
                                candidates = []
                                if not icd_time_text:
                                    icd_time_text = next((t for i_id, t, _ in profile_icds if i_id == icd_id), "")
                            else:
                                # Tìm đúng ICD trong hồ sơ: mở thử lần lượt, ICD có dòng 'Update tình huống ... [MÃ' là ICD cần tìm
                                candidates = rank_profile_icds(profile_icds, acc, st_code,
                                                               row_times, target_month, target_year)[:ICD_MAX_TRY]
                            first_seen = None
                            for cand_id, cand_time in candidates:
                                _ctl(stop_event, pause_event)
                                icd_rows, icd_body = open_icd_detail(context, cand_id, stop_event, pause_event)
                                if first_seen is None:
                                    first_seen = (cand_id, cand_time, icd_rows)
                                if icd_confirmed or icd_has_status(icd_rows, icd_body, st_code):
                                    icd_id, icd_time_text, icd_confirmed = cand_id, cand_time, True
                                    nkxl, nkxl_time = pick_icd_nkxl(icd_rows, acc)
                                    via_icd = True
                                    break
                            if not icd_confirmed and first_seen:
                                # Không ICD nào có dòng đổi tình huống khớp mã -> lấy ICD khớp nhất, ghi chú để kiểm tra
                                icd_id, icd_time_text = first_seen[0], first_seen[1]
                                nkxl, nkxl_time = pick_icd_nkxl(first_seen[2], acc)
                                via_icd = True

                            if not nkxl:
                                # Dự phòng: NKXL trong bảng Nhật ký xử lý của hồ sơ, quanh giờ ICD
                                icd_time, _ = parse_ccs_time(icd_time_text)
                                rows = read_nkxl_rows(page2)
                                nkxl, nkxl_time = pick_last_nkxl(rows, acc, st_code, icd_time, target_month, target_year)
                                if not nkxl and len(rows) >= NKXL_PAGE_LIMIT and show_all_nkxl(page2):
                                    _sleep(1, stop_event, pause_event, page2)
                                    rows = read_nkxl_rows(page2)
                                    nkxl, nkxl_time = pick_last_nkxl(rows, acc, st_code, icd_time, target_month, target_year)
                                via_icd = False
                        except InterruptedError:
                            raise
                        except Exception as e_p2:
                            log_callback(f"[CCS3] [!] {acc}: lỗi mở hồ sơ KH / ICD ({str(e_p2).splitlines()[0][:100]})")
                        finally:
                            if page2:
                                try:
                                    page2.close()
                                except Exception:
                                    pass

                        item = {
                            "acc": acc,
                            "status_name": st_name,
                            "status_code": st_code,
                            "icd_id": icd_id,
                            "icd_link": icd_detail_url(icd_id) if icd_id else profile_url,
                            "link_is_profile": not icd_id,
                            "icd_confirmed": icd_confirmed,
                            "nkxl_cuoi": nkxl,
                            "nkxl_time": nkxl_time,
                            "problem_kh": extract_problem_kh(nkxl),
                            "ai": None,
                        }
                        icd_results[acc].append(item)
                        note = "" if icd_confirmed or not icd_id else " (chưa xác nhận đúng ICD)"
                        src = "trang ICD" if via_icd else "hồ sơ KH"
                        log_callback(f"[CCS3] [+] {acc} ({len(icd_results[acc])}/{ICD_PER_STAFF}) | {st_code}"
                                     f" | ICD {icd_id or '?'}{note} | NKXL: {('lúc ' + nkxl_time + ' - ' + src) if nkxl else 'KHÔNG TÌM THẤY'}")
                except InterruptedError:
                    raise
                except Exception as e_st:
                    log_callback(f"[CCS3] [!] Bỏ qua tình huống '{st_name[:30]}': {str(e_st).splitlines()[0][:120]}")
                finally:
                    if page1:
                        try:
                            page1.close()
                        except Exception:
                            pass
        finally:
            try:
                context.close()
            except Exception:
                pass

    return icd_results, status_names


# ==================== AI CHẤM TÌNH HUỐNG ====================
AI_PROMPT = """Bạn là cán bộ hậu kiểm chất lượng hỗ trợ khách hàng (HTKH) của Bkav, work "Nghe HTKT CKS - 439".
Nhiệm vụ: với từng ICD dưới đây, kiểm tra nhân viên (NV) đã chọn ĐÚNG "tình huống" (mã loại vấn đề) cho ICD chưa,
dựa trên "Vấn đề của KH" và nội dung NKXL (nhật ký xử lý) NV đã ghi.

DANH MỤC TÌNH HUỐNG (mã: mô tả):
<<CATALOG>>

Quy tắc chấm (QUAN TRỌNG):
1. Tình huống phải chọn theo NGUYÊN NHÂN GỐC mà NV xác định được và đã xử lý (đọc kỹ phần "Quá trình hỗ trợ" trong NKXL),
   KHÔNG chọn theo triệu chứng KH báo hay phần mềm KH đang dùng lúc gặp lỗi.
2. Mã chung chung (vd CKS9 "...các thắc mắc liên quan đến CKS") chỉ đúng khi KHÔNG có mã nào mô tả cụ thể hơn nguyên nhân gốc.
   Nếu nguyên nhân gốc khớp một mã cụ thể (CKS2 cài đặt, CKS3 rs pin, CKS4 máy không nhận CKS, CKS7 lỗi hệ thống CKS...) thì phải chọn mã cụ thể đó.
3. "Đúng": mã NV chọn khớp nguyên nhân gốc / việc NV thực sự hỗ trợ (chấp nhận khi nguyên nhân nằm giữa 2 mã và NV chọn 1 trong 2 mã hợp lý).
4. "Sai": có một mã khác trong danh mục mô tả đúng nguyên nhân gốc rõ ràng hơn mã NV chọn.
5. "Không rõ": NKXL trống hoặc không cho biết KH gặp gì / NV đã làm gì, không đủ căn cứ. KHÔNG được đoán.
6. Chỉ chấm việc chọn tình huống, không chấm cách viết NKXL.

VÍ DỤ ĐÃ ĐƯỢC NGƯỜI HẬU KIỂM XÁC NHẬN:
- NV chọn: CKS9. Vấn đề của KH: "KH k ký được ehđ báo lỗi trong quá trình ký".
  Quá trình hỗ trợ: "check cks k nhận máy báo kh rs máy kh ok".
  -> Triệu chứng là ký hóa đơn điện tử lỗi, nhưng nguyên nhân gốc NV xác định là máy không nhận CKS -> phải chọn CKS4.
  Kết luận: Sai, nên chọn CKS4 (không phải mã eHD vì lỗi không nằm ở phần mềm hóa đơn; không phải CKS9 vì đã có mã cụ thể).

Trả về JSON là MẢNG, mỗi ICD 1 phần tử:
{"id": <id>, "ket_luan": "Đúng" | "Sai" | "Không rõ", "tinh_huong_nen_chon": "<mã trong danh mục; để rỗng nếu Đúng>", "van_de_kh": "<vấn đề chính của KH, tối đa 20 từ>", "nguyen_nhan_goc": "<nguyên nhân gốc NV xác định, tối đa 15 từ; rỗng nếu không rõ>", "ly_do": "<1-2 câu tiếng Việt>"}

DANH SÁCH ICD:
<<ITEMS>>"""


def _build_catalog_text(status_names) -> str:
    lines = [f"- {code}: {desc}" for code, desc in STATUS_CATALOG.items()]
    for name in status_names:
        code = status_code_of(name)
        if code and code not in STATUS_CATALOG:
            lines.append(f"- {name.strip()}")
    return "\n".join(lines)


AI_RETRY_WAITS = [30, 60, 120, 180]     # Gemini quá tải (503) thường chỉ tạm thời: dồn lượt lỗi ra cuối, nghỉ tăng dần rồi thử lại


class AIAllKeysDead(RuntimeError):
    """Mọi key đều hỏng / hết hạn mức -> thử lại cũng vô ích"""


def _new_ai_state():
    from task_ra_soat_log_nkxl import get_gemini_model_code, get_gemini_fallback_models, parse_keys_list, live_secret
    keys = parse_keys_list(live_secret("gemini_api_key", ""))
    primary = get_gemini_model_code()
    models = [primary] + [m for m in get_gemini_fallback_models(primary) if m != primary]
    return {"keys": keys, "models": models, "dead_keys": set(), "dead_models": set()}


def _gemini_json(prompt, state, log_callback, stop_event, pause_event):
    """Thử 1 lượt qua các model / key (key + model trong Cài đặt chung). Trả về (model, dữ liệu JSON); lỗi hết -> raise"""
    from task_ra_soat_log_nkxl import post_json_interruptible, http_error_from, classify_ai_error
    if not state["keys"]:
        raise AIAllKeysDead("chưa có Gemini API key trong Cài đặt chung")
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    errors = []
    for model in state["models"]:
        if model in state["dead_models"]:
            continue
        for k_idx, key in enumerate(state["keys"], start=1):
            if key in state["dead_keys"]:
                continue
            _ctl(stop_event, pause_event)
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            try:
                resp = post_json_interruptible(url, {"Content-Type": "application/json", "X-goog-api-key": key.strip()},
                                               payload, stop_event, log_callback, label=model,
                                               pause_event=pause_event, read_timeout=120)
                if resp.status_code != 200:
                    raise http_error_from(resp)
                parts = (resp.json().get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                raw = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw)
                return model, json.loads(raw)
            except InterruptedError:
                raise
            except Exception as e:
                msg = (str(e).splitlines() or ["?"])[0][:110]
                errors.append(f"{model} key #{k_idx}: {msg}")
                log_callback(f"[AI]   ✖ {model} key #{k_idx}: {msg}")
                kind = classify_ai_error(str(e))
                if kind == "model_missing":
                    state["dead_models"].add(model)
                    break
                if kind in ("no_credit", "fatal"):
                    state["dead_keys"].add(key)
                    continue
                if kind == "overload":
                    break       # quá tải chung của model -> thử model khác
    if len(state["dead_keys"]) >= len(set(state["keys"])):
        raise AIAllKeysDead("mọi Gemini key đều lỗi / hết hạn mức: " + "; ".join(errors[-3:]))
    raise RuntimeError("; ".join(errors[-3:]) or "không còn model nào dùng được")


def _norm_verdict(v) -> str:
    s = str(v or "").strip().lower()
    if s.startswith("sai"):
        return "Sai"
    if s.startswith("đúng") or s.startswith("dung"):
        return "Đúng"
    return "Không rõ"


def ai_judge_items(items, status_names, log_callback, stop_event, pause_event) -> int:
    """Chấm từng ICD, ghi kết quả vào item['ai']. Trả về số ICD không chấm được"""
    if not items:
        return 0
    catalog = _build_catalog_text(status_names)
    state = _new_ai_state()
    for round_no in range(len(AI_RETRY_WAITS) + 1):
        pending = [it for it in items if it["ai"] is None]
        if not pending:
            break
        if round_no > 0:
            wait = AI_RETRY_WAITS[round_no - 1]
            log_callback(f"[AI] Còn {len(pending)} ICD chưa chấm được -> nghỉ {wait}s rồi thử lại (lần {round_no}/{len(AI_RETRY_WAITS)})...")
            _sleep(wait, stop_event, pause_event)
        for start in range(0, len(pending), AI_BATCH_SIZE):
            batch = pending[start:start + AI_BATCH_SIZE]
            log_callback(f"[AI] Đang chấm {len(batch)} ICD ({', '.join(sorted({it['acc'] for it in batch}))})...")
            try:
                _judge_batch(batch, catalog, state, log_callback, stop_event, pause_event)
            except AIAllKeysDead as e:
                log_callback(f"[AI] [!] Dừng chấm AI: {e}")
                return sum(1 for it in items if it["ai"] is None)
            except InterruptedError:
                raise
            except Exception as e:
                log_callback(f"[AI] [!] Lượt này chưa chấm được ({str(e)[:160]}) -> để thử lại sau.")
    failed = sum(1 for it in items if it["ai"] is None)
    if failed:
        log_callback(f"[AI] [!] Sau {len(AI_RETRY_WAITS)} lần thử lại vẫn còn {failed} ICD AI chưa chấm được (ghi 'Chưa chấm').")
    return failed


def _judge_batch(batch, catalog, state, log_callback, stop_event, pause_event):
    """Gửi 1 lượt ICD cho AI, ghi kết quả vào item['ai'] (ICD AI bỏ sót giữ None để thử lại)"""
    blocks = []
    for n, it in enumerate(batch, start=1):
        nkxl = (it["nkxl_cuoi"] or "(không tìm thấy NKXL)")[:NKXL_TEXT_LIMIT]
        blocks.append(f"[id {n}] NV chọn tình huống: {it['status_name']}\n"
                      f"Vấn đề của KH (NV ghi): {it['problem_kh'] or '(không ghi)'}\n"
                      f"NKXL: {nkxl}")
    prompt = AI_PROMPT.replace("<<CATALOG>>", catalog).replace("<<ITEMS>>", "\n\n".join(blocks))
    model, data = _gemini_json(prompt, state, log_callback, stop_event, pause_event)
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [data])
    by_id = {}
    for d in data if isinstance(data, list) else []:
        if isinstance(d, dict):
            try:
                by_id[int(d.get("id"))] = d
            except (TypeError, ValueError):
                pass
    for n, it in enumerate(batch, start=1):
        d = by_id.get(n)
        if not d:
            continue                        # AI bỏ sót -> giữ None, lượt sau thử lại
        verdict = _norm_verdict(d.get("ket_luan"))
        suggest = status_code_of(str(d.get("tinh_huong_nen_chon") or ""))
        if verdict == "Sai" and (not suggest or suggest.upper() == it["status_code"].upper()):
            verdict = "Không rõ"            # AI kết luận Sai nhưng không chỉ ra mã khác -> không tin, để người xác nhận
        cause = str(d.get("nguyen_nhan_goc") or "").strip()
        reason = str(d.get("ly_do") or "").strip()
        it["ai"] = {
            "verdict": verdict,
            "suggest": suggest if verdict == "Sai" else "",
            "problem": str(d.get("van_de_kh") or "").strip(),
            "reason": (f"Nguyên nhân gốc: {cause}. " if cause else "") + reason,
        }
        log_callback(f"[AI] {it['acc']} | {it['status_code']} -> {verdict}"
                     + (f" (nên chọn {suggest})" if verdict == "Sai" else "")
                     + (f": {it['ai']['reason'][:150]}" if verdict != "Đúng" else ""))
    log_callback(f"[AI] (model {model})")


# ==================== CHẠY TASK ====================
def run_hau_kiem_icd(target_month=None, target_year=None, ccs_user="", ccs_pass="", log_callback=print, stop_event=None, pause_event=None):
    """Trả về số mục cần người kiểm tra (AI chấm Sai / Không rõ / chưa chấm / thiếu link ICD). Lỗi nặng -> raise."""
    today = datetime.date.today()
    if not target_month:
        prev_month_day = today.replace(day=1) - datetime.timedelta(days=1)
        target_month, target_year = prev_month_day.month, prev_month_day.year

    template_path = find_template()     # kiểm tra trước khi mở Chrome
    log_callback(f"[HẬU KIỂM] Template: {os.path.basename(template_path)}")

    all_staff = get_hau_kiem_staff()
    if len(all_staff) < HAU_KIEM_PICK_COUNT:
        raise ValueError(f"Danh sách NV hậu kiểm chỉ có {len(all_staff)} người, cần ít nhất {HAU_KIEM_PICK_COUNT}. "
                         "Bấm '⚙ Cài đặt NV' trên card Hậu kiểm ICD để bổ sung.")
    selected_staff = random.sample(all_staff, HAU_KIEM_PICK_COUNT)
    log_callback(f"[HẬU KIỂM] Bắt đầu Hậu kiểm Tháng {target_month:02d}/{target_year}")
    log_callback(f"[HẬU KIỂM] {HAU_KIEM_PICK_COUNT} nhân viên được bốc ngẫu nhiên (trong {len(all_staff)} NV): {', '.join(selected_staff)}")

    from task_ra_soat_log_nkxl import parse_keys_list, live_secret
    if not parse_keys_list(live_secret("gemini_api_key", "")):
        log_callback("[HẬU KIỂM] [!] Chưa có Gemini API key trong Cài đặt chung -> vẫn lấy dữ liệu, nhưng cột vi phạm sẽ ghi 'Chưa chấm'.")

    # Nhóm chỉ để trình bày theo mẫu báo cáo, NV được xếp ngẫu nhiên
    staff_groups = [
        {"group": "Nhóm VĐM cao", "staff": selected_staff[0:2]},
        {"group": "Nhóm VĐM TB", "staff": selected_staff[2:4]},
        {"group": "Nhóm VĐM thấp", "staff": selected_staff[4:6]}
    ]

    icd_data, status_names = crawl_ccs_with_playwright(selected_staff, target_month, target_year, ccs_user, ccs_pass,
                                                       log_callback, stop_event, pause_event)
    real_items = [it for acc in selected_staff for it in icd_data.get(acc, [])]
    if not real_items:
        raise RuntimeError(f"Không tìm thấy ICD nào của {', '.join(selected_staff)} trong work {WORK_ID} tháng {target_month:02d}/{target_year}.")
    for acc in selected_staff:
        n = len(icd_data.get(acc, []))
        if n < ICD_PER_STAFF:
            log_callback(f"[HẬU KIỂM] [i] {acc} chỉ có {n}/{ICD_PER_STAFF} ICD (khác tình huống) trong tháng -> các dòng còn lại ghi 'Không phát sinh'.")

    log_callback(f"[HẬU KIỂM] Gửi {len(real_items)} ICD cho AI chấm tình huống...")
    ai_judge_items(real_items, status_names, log_callback, stop_event, pause_event)
    _ctl(stop_event, pause_event)

    log_callback("[HẬU KIỂM] Nạp file mẫu và ghi kết quả...")
    wb = load_workbook(template_path)
    ws = wb.active

    # Gỡ các ô gộp cũ từ dòng 3 trở xuống để tránh xung đột
    for rng in list(ws.merged_cells.ranges):
        if rng.min_row >= 3:
            ws.unmerge_cells(str(rng))

    safe_write_cell(ws, 1, 1, f"Hậu kiểm trạng thái/tình huống KT ICD HTKH Phòng 1 - Tháng {target_month:02d}/{target_year}")

    current_row = 3
    correct_cases = violation_cases = unsure_cases = unjudged_cases = no_link_cases = 0

    for grp in staff_groups:
        grp_start_row = current_row
        for acc in grp["staff"]:
            acc_start_row = current_row
            cases = list(icd_data.get(acc, []))[:ICD_PER_STAFF]
            for item in cases:
                c_link = safe_write_cell(ws, current_row, 3, item["icd_link"] or "-")
                if item["link_is_profile"]:
                    no_link_cases += 1
                    _add_comment(c_link, "Chưa lấy được link ICD - đây là link hồ sơ KH chứa ICD.")
                    c_link.fill = FILL_CHECK
                elif not item["icd_confirmed"]:
                    no_link_cases += 1
                    _add_comment(c_link, f"Chưa chắc đây đúng là ICD của tình huống {item['status_code']} "
                                         "(không thấy dòng 'Update tình huống' khớp mã) - cần kiểm tra.")
                    c_link.fill = FILL_CHECK
                safe_write_cell(ws, current_row, 4, item["nkxl_cuoi"] or f"(Không tìm thấy NKXL của {acc} trong hồ sơ KH)")

                ai = item["ai"]
                problem = item["problem_kh"] or (ai["problem"] if ai and ai["problem"] else "(NKXL không ghi rõ vấn đề)")
                safe_write_cell(ws, current_row, 5, problem)
                safe_write_cell(ws, current_row, 6, item["status_name"])

                if ai is None:
                    unjudged_cases += 1
                    c_v = safe_write_cell(ws, current_row, 7, "Chưa chấm")
                    c_v.fill = FILL_CHECK
                    _add_comment(c_v, "AI không chấm được ICD này - cần kiểm tra tay.")
                elif ai["verdict"] == "Đúng":
                    correct_cases += 1
                    safe_write_cell(ws, current_row, 7, "Không")
                elif ai["verdict"] == "Sai" and not item["icd_confirmed"]:
                    # Chưa chắc đúng ICD -> NKXL có thể của ICD khác, không kết luận vi phạm
                    unsure_cases += 1
                    c_v = safe_write_cell(ws, current_row, 7, "Cần xác nhận")
                    c_v.fill = FILL_CHECK
                    _add_comment(c_v, f"AI chấm SAI (nên chọn {ai['suggest']}) nhưng chưa chắc đúng ICD. {ai['reason']}")
                elif ai["verdict"] == "Sai":
                    violation_cases += 1
                    c_v = safe_write_cell(ws, current_row, 7, "Có")
                    c_v.fill = FILL_WRONG
                    _add_comment(c_v, f"AI: nên chọn {ai['suggest']}. {ai['reason']}\n(Cần người rà soát xác nhận)")
                else:
                    unsure_cases += 1
                    c_v = safe_write_cell(ws, current_row, 7, "Cần xác nhận")
                    c_v.fill = FILL_CHECK
                    _add_comment(c_v, f"AI chưa đủ căn cứ kết luận. {ai['reason']}")
                current_row += 1

            # Bù đủ 5 dòng cho NV không đủ ICD: không tính vào số trường hợp hậu kiểm
            for _ in range(ICD_PER_STAFF - len(cases)):
                safe_write_cell(ws, current_row, 3, "-")
                safe_write_cell(ws, current_row, 4, "Không phát sinh thêm cuộc gọi trong tháng")
                safe_write_cell(ws, current_row, 5, "Không phát sinh thêm")
                safe_write_cell(ws, current_row, 6, "-")
                safe_write_cell(ws, current_row, 7, "-")
                current_row += 1

            if current_row - 1 > acc_start_row:
                ws.merge_cells(start_row=acc_start_row, start_column=2, end_row=current_row - 1, end_column=2)
            safe_write_cell(ws, acc_start_row, 2, acc)

        if current_row - 1 > grp_start_row:
            ws.merge_cells(start_row=grp_start_row, start_column=1, end_row=current_row - 1, end_column=1)
        safe_write_cell(ws, grp_start_row, 1, grp["group"])

    total_cases = len(real_items)
    comment_row = current_row + 1
    safe_write_cell(ws, comment_row, 1, "Nhận xét:")
    summary_text = (
        f"Phòng 1 đã thực hiện hậu kiểm {total_cases:02d} trường hợp HTKH của {len(selected_staff)} NV Phòng 1 "
        f"trong tháng {target_month:02d}/{target_year}. Kết quả có {correct_cases:02d} TH NV chọn đúng trạng thái/tình huống, "
        f"{violation_cases:02d} TH NV chọn sai trạng thái/tình huống."
    )
    pending = unsure_cases + unjudged_cases
    if unsure_cases:
        summary_text += f" Còn {unsure_cases:02d} TH chưa đủ căn cứ kết luận, cần rà soát lại."
    if unjudged_cases:
        summary_text += f" Còn {unjudged_cases:02d} TH chưa chấm (AI lỗi), cần chấm tay."
    safe_write_cell(ws, comment_row + 1, 1, summary_text)
    log_callback(f"\n[HẬU KIỂM] {summary_text}")

    out_file_path = save_output_file(
        wb.save, os.path.join(get_output_dir(), f"Hau_Kiem_ICD_Phong1_Thang_{target_month:02d}_{target_year}.xlsx"),
        lambda m: log_callback(f"[HẬU KIỂM] {m}"))
    log_callback("\n[+] TẠO BÁO CÁO HẬU KIỂM ICD THÀNH CÔNG!")
    log_callback(f"   -> Đã lưu tại: {out_file_path}")

    # Số dòng cần người xem lại (1 dòng vừa chấm Sai vừa thiếu link ICD chỉ tính 1 lần)
    problems = sum(1 for it in real_items
                   if it["link_is_profile"] or not it["icd_confirmed"] or it["ai"] is None or it["ai"]["verdict"] != "Đúng")
    if violation_cases:
        log_callback(f"[HẬU KIỂM] 👉 {violation_cases} ô 'Có' (tô đỏ) là AI chấm SAI - di chuột vào ô để xem lý do, cần người rà soát xác nhận.")
    if pending:
        log_callback(f"[HẬU KIỂM] 👉 {pending} ô tô vàng ở cột vi phạm cần kiểm tra tay.")
    if no_link_cases:
        log_callback(f"[HẬU KIỂM] [!] {no_link_cases} ô link ICD tô vàng (không lấy được link ICD hoặc chưa chắc đúng ICD) - "
                     "di chuột vào ô để xem. Nếu nhiều, gửi mình dòng '(Chẩn đoán) Cấu trúc dòng ICD đầu tiên' trong log.")
    return problems
