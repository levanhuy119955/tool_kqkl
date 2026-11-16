"""
Task 2.1 - Số liệu HTKH Thứ 7 (Phòng 1): điền khối 'SỐ LIỆU HTKH THỨ 7 TTKH/PHÒNG 1' trên Google Sheets.
  1. MySQL (cdrlog.cdr): cuộc gọi Nhánh 1 / Nhánh 2 theo ca Sáng 7h30-12h, Chiều 12h-20h -> Tổng gọi, CĐƯ, Nháy, ĐƯ
  2. CCS 'TK công việc của nhân viên A' (work 59 = AC): Tổng XL dòng 'Tổng Cộng' (Sáng = mốc 12h, Chiều = 21h30 - 12h)
     + tồn việc mốc 21h30 work 59 / 439 (giống task Báo cáo đầu ngày)
  3. Google Sheets (ai có link đều sửa được): chèn khối mới trên cùng (copy khung tuần trước), điền số, NV Nghe / NV Gọi
     theo lịch Thứ 7 đã chốt ở task 2.3 (chưa chốt -> để trống cho người dùng điền), điền bảng phụ Nhánh 2 / Nhánh 1
     để đối chiếu, rồi tải file về kiểm tra lại.
"""
import re
import datetime
import unicodedata
import decimal
import warnings
import requests
from io import BytesIO
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from playwright.sync_api import sync_playwright

from app_config import chrome_hidden, chrome_args
from ccs_common import open_ccs, host_label
from task_chuyen_viec_59 import login_ccs, check_pause_and_stop, BrowserClosedError
from task_bao_cao_ngay import check_backlog, parse_grid_column, save_debug_screenshot, NO_BACKLOG_TEXT

# ---------- MySQL tổng đài ----------
MYSQL_DEFAULT_HOST = "10.3.45.15"
MYSQL_DEFAULT_PORT = 3306
MYSQL_DEFAULT_USER = "bkavca"

SHIFTS = [("Sáng", datetime.time(7, 30), datetime.time(12, 0)),
          ("Chiều", datetime.time(12, 0), datetime.time(20, 0))]

# Câu lệnh của người dùng (giữ nguyên điều kiện lọc). '%%' = ký tự % trong LIKE khi truyền tham số
BRANCH_SQL = {
    "Nhánh 2": (
        "SELECT calldate, clid, src, dst, dcontext, dstchannel, duration, disposition FROM cdrlog.cdr "
        "WHERE calldate >= %s AND calldate < %s "
        "AND ( clid LIKE '\"19001854%%' OR clid LIKE '\"AC%%' ) "
        "AND (dst IN (6801, 6803) OR dcontext IN ('app-announcement-387', 'app-announcement-321', 'app-announcement-389') "
        "OR dst = 'vms4809')"
    ),
    "Nhánh 1": (
        "SELECT calldate, clid, src, dst, dcontext, dstchannel, duration, disposition FROM cdrlog.cdr "
        "WHERE calldate >= %s AND calldate < %s "
        "AND ( clid LIKE '\"1900545414%%' OR clid LIKE '\"IN_Bkup_CA%%' OR clid LIKE '\"CA%%' "
        "OR clid LIKE '\"BkavCA_DaiLy%%' OR clid LIKE '\"CADL%%' ) "
        "AND (dst IN (6801, 6803) OR dcontext IN ('app-announcement-397', 'app-announcement-321') OR dst = 'vms4809')"
    ),
}
BRANCH_ORDER = ["Nhánh 2", "Nhánh 1"]       # thứ tự dòng trong bảng phụ đối chiếu

# Phân loại (dựa vào dcontext + dstchannel; dst chỉ dùng nhận cuộc vào hộp thư thoại; bỏ qua duration, disposition)
NHAY_CONTEXTS = {"app-announcement-387", "app-announcement-389", "app-announcement-397"}
CDU_CONTEXTS_EMPTY_CHANNEL = {"app-announcement-321", "ext-queues"}
VOICEMAIL_DST = "vms4809"       # KH vào hộp thư thoại (dcontext ext-local, dstchannel trống) = cuộc nhỡ

# ---------- Google Sheets ----------
SHEET_ID = "1-lPAKBCmz441ZCqR34908DBufGWKKwgn"
SHEET_GID = "133089200"
SHEET_TAB = "SL HTKH"
SHEET_EDIT_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit?gid={SHEET_GID}#gid={SHEET_GID}"


def _sheet_target():
    """(id file, gid tab, tên tab) của Google Sheets 'SL HTKH': cấu hình 'thu7_sheet_url' / 'thu7_sheet_tab' (PPC Web);
    trống / sai dạng -> file mặc định của Phòng 1 (tool desktop không đặt khóa này)"""
    from app_config import read_config
    cfg = read_config()
    url = str(cfg.get("thu7_sheet_url") or "").strip()
    m = re.search(r"/spreadsheets/d/([\w-]{20,})", url)
    sheet_id = m.group(1) if m else SHEET_ID
    g = re.search(r"[#&?]gid=(\d+)", url)
    gid = g.group(1) if (m and g) else (SHEET_GID if not m else "0")
    tab = str(cfg.get("thu7_sheet_tab") or "").strip() or SHEET_TAB
    return sheet_id, gid, tab


def _sheet_edit_url():
    sheet_id, gid, _tab = _sheet_target()
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit?gid={gid}#gid={gid}"
BLOCK_TITLE = "SỐ LIỆU HTKH THỨ 7"
NO_BACKLOG_SAT = "Các work NV trực đều xử lý hết danh sách không để tồn."
NOTE_LAST_LINE = "- Không phát sinh vấn đề bất thường trong ngày làm việc."
XL_WORK = "59"                  # 'AC' trong ô Công việc
XL_MORNING_LABEL, XL_DAY_LABEL = "12h", "21h30"


def _first_line(e) -> str:
    return (str(e).splitlines() or ["?"])[0][:150]


def _norm(s) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(s or ""))).strip().lower()


def default_saturday(today=None) -> datetime.date:
    """Thứ 7 gần nhất ĐÃ QUA (hôm nay là thứ 7 thì lấy thứ 7 tuần trước - số liệu trong ngày chưa đủ)"""
    today = today or datetime.date.today()
    delta = (today.weekday() - 5) % 7 or 7
    return today - datetime.timedelta(days=delta)


# ==================== 1. MYSQL: ĐẾM CUỘC GỌI ====================
def classify_call(dcontext, dstchannel, dst=None) -> str:
    ctx = (dcontext or "").strip().lower()
    chan = (dstchannel or "").strip()
    if ctx in NHAY_CONTEXTS:
        return "nhay"
    if not chan and (ctx in CDU_CONTEXTS_EMPTY_CHANNEL or str(dst or "").strip().lower() == VOICEMAIL_DST):
        return "cdu"
    if ctx == "ext-queues" and chan:
        return "du"
    return "unknown"


def count_calls(day, host, port, user, password, log_callback, stop_event=None, pause_event=None):
    """
    Trả về (counts, unknown_rows):
      counts[ca][nhánh] = {"total", "cdu", "nhay", "du", "unknown"}
      unknown_rows = các cuộc không khớp quy tắc (để kiểm tra tay)
    """
    import pymysql
    start = datetime.datetime.combine(day, SHIFTS[0][1])
    end = datetime.datetime.combine(day, SHIFTS[-1][2])
    log_callback(f"[MySQL] Kết nối {host}:{port} ({user})...")
    conn = pymysql.connect(host=host, port=int(port), user=user, password=password, connect_timeout=15,
                           read_timeout=180, charset="utf8", cursorclass=pymysql.cursors.DictCursor)
    counts = {s[0]: {b: {"total": 0, "cdu": 0, "nhay": 0, "du": 0, "unknown": 0} for b in BRANCH_SQL} for s in SHIFTS}
    unknown_rows = []
    try:
        with conn.cursor() as cur:
            for branch in BRANCH_ORDER:
                check_pause_and_stop(stop_event, pause_event)
                cur.execute(BRANCH_SQL[branch], (start, end))
                rows = cur.fetchall()
                log_callback(f"[MySQL] {branch}: {len(rows)} cuộc gọi ({start:%d/%m/%Y %H:%M} -> {end:%H:%M}).")
                for r in rows:
                    t = r["calldate"]
                    if isinstance(t, str):
                        t = datetime.datetime.strptime(t[:19], "%Y-%m-%d %H:%M:%S")
                    shift = next((name for name, s_from, s_to in SHIFTS if s_from <= t.time() < s_to), None)
                    if not shift:
                        continue
                    kind = classify_call(r.get("dcontext"), r.get("dstchannel"), r.get("dst"))
                    c = counts[shift][branch]
                    c["total"] += 1
                    c[kind] += 1
                    if kind == "unknown":
                        unknown_rows.append((branch, t, r.get("clid"), r.get("dst"), r.get("dcontext"), r.get("dstchannel")))
    finally:
        conn.close()
    return counts, unknown_rows


def shift_totals(counts, shift) -> dict:
    tot = {k: sum(counts[shift][b][k] for b in BRANCH_SQL) for k in ("total", "cdu", "nhay", "du", "unknown")}
    denom = tot["du"] + tot["cdu"]
    tot["rate"] = tot["du"] / denom if denom else None
    return tot


def test_mysql(host, port, user, password) -> str:
    """Thử kết nối (dùng cho nút 'Kiểm tra' trong cài đặt). Trả về chuỗi phiên bản MySQL, lỗi -> raise"""
    import pymysql
    conn = pymysql.connect(host=host, port=int(port), user=user, password=password, connect_timeout=10)
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            return str(cur.fetchone()[0])
    finally:
        conn.close()


# ==================== 2. CCS: TỔNG XL + TỒN VIỆC ====================
def read_ccs(day, ccs_user, ccs_pass, staff_accs, log_callback, stop_event, pause_event):
    """Trả về (xl_sang, xl_chieu, câu Xử lý DSKH, các vấn đề) - giá trị không lấy được = None"""
    problems, grids = [], {}
    backlog = xl_morning = xl_day = None
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=chrome_hidden(), args=chrome_args())
        context = browser.new_context(ignore_https_errors=True)
        page = context.new_page()
        try:
            ccs_host = open_ccs(page, log_callback)
            login_ccs(page, ccs_user, ccs_pass, log_callback, stop_event, pause_event)
            log_callback(f"[CCS] ✔ Đăng nhập thành công ({host_label(ccs_host)}).")
            frame = page.frame_locator('iframe[name="pnlcontent"]')
            backlog, errs = check_backlog(page, frame, day, staff_accs, log_callback, stop_event, pause_event, grids_out=grids)
            problems += errs
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            problems.append(f"Lỗi CCS: {_first_line(e)}")
            log_callback(f"[CCS] [-] {problems[-1]}")
        finally:
            try:
                context.close()
                browser.close()
            except Exception:
                pass

    grid = grids.get(XL_WORK)
    if grid:
        def _total(label):
            data = parse_grid_column(grid, label, "XL") or {}
            return next((v for k, v in data.items() if _norm(k) == "tổng cộng"), None)
        v12, v2130 = _total(XL_MORNING_LABEL), _total(XL_DAY_LABEL)
        if v12 is not None and v2130 is not None:
            xl_morning, xl_day = v12, v2130 - v12
            log_callback(f"[CCS] Tổng XL work {XL_WORK} (dòng Tổng Cộng): mốc {XL_MORNING_LABEL} = {v12}, "
                         f"mốc {XL_DAY_LABEL} = {v2130} -> Sáng {xl_morning}, Chiều {xl_day}")
            if xl_day < 0:
                problems.append(f"Tổng XL mốc {XL_DAY_LABEL} ({v2130}) nhỏ hơn mốc {XL_MORNING_LABEL} ({v12}) - kiểm tra tay.")
        elif v12 is not None:
            # CCS có lúc trống số liệu sau 12h -> vẫn điền ca sáng, ca chiều để trống cho người dùng điền tay
            xl_morning = v12
            problems.append(f"CCS trống số liệu mốc {XL_DAY_LABEL} -> chỉ điền Tổng XL ca Sáng ({v12}), ca Chiều điền tay.")
            log_callback(f"[CCS] [!] {problems[-1]}")
        else:
            problems.append(f"Không đọc được ô XL dòng 'Tổng Cộng' ở mốc {XL_MORNING_LABEL} / {XL_DAY_LABEL} (work {XL_WORK}) "
                            f"- đọc được: {XL_MORNING_LABEL}={v12}, {XL_DAY_LABEL}={v2130}.")
            log_callback(f"[CCS] [-] {problems[-1]}")
    elif not any("Lỗi CCS" in p for p in problems):
        problems.append(f"Không đọc được bảng thống kê work {XL_WORK} để lấy Tổng XL.")
        log_callback(f"[CCS] [-] {problems[-1]}")
    if backlog == NO_BACKLOG_TEXT:
        backlog = NO_BACKLOG_SAT
    return xl_morning, xl_day, backlog, problems


# ==================== 3. GOOGLE SHEETS ====================
def download_sheet(data_only):
    sheet_id, _gid, sheet_tab = _sheet_target()
    urls = [f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx",
            f"https://drive.google.com/uc?export=download&id={sheet_id}"]
    last = ""
    for url in urls:
        try:
            res = requests.get(url, timeout=60)
            if res.status_code == 200 and res.content[:2] == b"PK":
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    wb = load_workbook(BytesIO(res.content), data_only=data_only)
                ws = wb[sheet_tab] if sheet_tab in wb.sheetnames else next(
                    (w for w in wb.worksheets if any(BLOCK_TITLE.lower() in _norm(c.value) for row in w.iter_rows(max_row=200) for c in row)), None)
                if ws is None:
                    raise RuntimeError(f"không thấy sheet '{sheet_tab}'")
                return ws
            last = f"HTTP {res.status_code}"
        except Exception as e:
            last = _first_line(e)
    raise RuntimeError(f"Không tải được file Google Sheets ({last}).")


def _merged_range_of(ws, row, col):
    for rng in ws.merged_cells.ranges:
        if rng.min_row <= row <= rng.max_row and rng.min_col <= col <= rng.max_col:
            return rng
    return None


def _parse_block_date(text):
    m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", str(text or ""))
    if not m:
        return None
    try:
        return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def locate_top_block(ws, start_row=1) -> dict:
    """Vị trí khối thứ 7 đầu tiên từ dòng start_row: dòng, cột, ô ngày, ô số liệu, ô nhận xét, bảng phụ Nhánh 2/Nhánh 1"""
    title = None
    for row in ws.iter_rows(min_row=start_row, max_row=min(ws.max_row, start_row + 400)):
        for c in row:
            if BLOCK_TITLE.lower() in _norm(c.value):
                title = c
                break
        if title:
            break
    if not title:
        raise RuntimeError(f"Không thấy khối '{BLOCK_TITLE}' trên sheet '{ws.title}'.")
    rng = _merged_range_of(ws, title.row, title.column)
    top = rng.min_row if rng else title.row
    first_col = rng.min_col if rng else title.column
    last_col = rng.max_col if rng else title.column

    info = {"top": top, "first_col": first_col, "last_col": last_col, "rows": {}, "cols": {}, "helper": None}
    for r in range(top, top + 15):
        for c in range(1, last_col + 1):
            raw = ws.cell(r, c).value
            v = _norm(raw)
            # Ô ngày: chữ 'Ngày 26/9/2026', hoặc ô NGÀY THÁNG / công thức (vd =ngày tuần trước + 7) hiển thị "Ngày d/m/yyyy"
            if "date_cell" not in info and r <= top + 3 and (
                    isinstance(raw, (datetime.datetime, datetime.date)) or (v.startswith("ngày") and _parse_block_date(raw))):
                info["date_cell"] = (r, c)
                info["date"] = raw.date() if isinstance(raw, datetime.datetime) else (
                    raw if isinstance(raw, datetime.date) else _parse_block_date(raw))
            elif v.startswith("sáng") and "Sáng" not in info["rows"]:
                info["rows"]["Sáng"] = r
            elif v.startswith("chiều") and "Chiều" not in info["rows"]:
                info["rows"]["Chiều"] = r
            elif v == "nhận xét" and "note_label_row" not in info:
                lab = _merged_range_of(ws, r, c)
                info["note_label_row"] = lab.min_row if lab else r
                info["bottom"] = lab.max_row if lab else r
            elif v in ("tổng gọi", "tổng cđư", "tổng nháy", "tổng đư", "tỉ lệ", "nv nghe", "tb nghe", "nv gọi", "tổng xl", "tb xl") \
                    and v not in info["cols"]:
                info["cols"][v] = c
            elif v.startswith("- tỷ lệ") and "note_cell" not in info:
                info["note_cell"] = (r, c)
    need = ["date_cell", "note_label_row"]
    missing = [k for k in need if k not in info] + [k for k in ("Sáng", "Chiều") if k not in info["rows"]] + \
              [k for k in ("tổng gọi", "tổng cđư", "tổng nháy", "tổng đư", "nv nghe", "nv gọi", "tổng xl") if k not in info["cols"]]
    if missing:
        raise RuntimeError(f"Khối thứ 7 trên cùng (dòng {top}) thiếu: {', '.join(missing)} - bố cục sheet đã đổi?")
    if "note_cell" not in info:
        # Ô nội dung nhận xét = ô ngay bên phải nhãn 'Nhận xét'
        lab_col = next(c for c in range(1, last_col + 1) if _norm(ws.cell(info["note_label_row"], c).value) == "nhận xét")
        lab = _merged_range_of(ws, info["note_label_row"], lab_col)
        info["note_cell"] = (info["note_label_row"], (lab.max_col if lab else lab_col) + 1)
    info["note_text"] = str(ws.cell(*info["note_cell"]).value or "")
    info["height"] = info["bottom"] - top + 1

    # Bảng phụ đối chiếu bên phải khối: tiêu đề 'Tổng gọi | Tổng CĐƯ | Tổng Nháy | Tổng ĐƯ' + các dòng 'Nhánh 2'/'Nhánh 1'
    for r in range(top, info["bottom"] + 1):
        for c in range(last_col + 1, last_col + 15):
            if _norm(ws.cell(r, c).value) == "tổng gọi":
                hcols = {}
                for cc in range(c, c + 6):
                    hv = _norm(ws.cell(r, cc).value)
                    if hv in ("tổng gọi", "tổng cđư", "tổng nháy", "tổng đư"):
                        hcols[hv] = cc
                label_col = c - 1
                # Chỉ trong phạm vi các dòng của khối (dòng ngoài khối không được copy sang khối mới)
                branch_rows = [rr for rr in range(r + 1, info["bottom"] + 1)
                               if _norm(ws.cell(rr, label_col).value) in ("nhánh 2", "nhánh 1")]
                if len(hcols) == 4 and len(branch_rows) >= 4:
                    info["helper"] = {"cols": hcols, "label_col": label_col,
                                      "rows": [(rr, ws.cell(rr, label_col).value.strip()) for rr in branch_rows[:4]],
                                      "last_col": max(hcols.values())}
                break
        if info["helper"]:
            break
    return info


def cell_ref(row, col) -> str:
    return f"{get_column_letter(col)}{row}"


class SheetEditor:
    """Thao tác Google Sheets bằng bàn phím: ô Name Box để chọn ô/vùng, Enter để sửa, Delete để xóa"""

    def __init__(self, page, log_callback):
        self.page = page
        self.log = log_callback
        self.name_box = page.locator("#t-name-box, input.waffle-name-box").first

    def goto(self, ref):
        self.name_box.click()
        self.name_box.fill(ref)
        self.name_box.press("Enter")
        self.page.wait_for_timeout(250)

    def set_row(self, start_ref, values):
        """Điền các ô LIỀN NHAU trên 1 dòng: gõ số rồi Tab sang ô bên phải (nhanh hơn chọn từng ô). None / '' -> xóa ô"""
        self.goto(start_ref)
        for v in values:
            if v is None or v == "":
                self.page.keyboard.press("Delete")
            else:
                self.page.keyboard.type(str(v))
            self.page.keyboard.press("Tab")
        self.page.wait_for_timeout(300)

    def set(self, ref, value):
        """Ghi giá trị vào ô (None / '' -> xóa ô). Chữ bắt đầu bằng '-' thêm dấu ' để Sheets không hiểu là công thức"""
        self.goto(ref)
        if value is None or value == "":
            self.page.keyboard.press("Delete")
            self.page.wait_for_timeout(200)
            return
        text = str(value)
        if text[:1] in "-+=":
            text = "'" + text
        self.page.keyboard.press("Enter")           # mở ô ở chế độ sửa
        self.page.wait_for_timeout(200)
        self.page.keyboard.press("Control+A")
        lines = text.split("\n")
        for i, ln in enumerate(lines):
            self.page.keyboard.type(ln)
            if i < len(lines) - 1:
                self.page.keyboard.press("Alt+Enter")   # xuống dòng trong cùng 1 ô
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(300)

    def set_formula(self, ref, formula):
        """Ghi công thức (bắt đầu bằng '='), không thêm dấu ' như chữ thường"""
        self.goto(ref)
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(200)
        self.page.keyboard.press("Control+A")
        self.page.keyboard.type(formula)
        self.page.keyboard.press("Enter")
        self.page.wait_for_timeout(300)

    def clear(self, ref):
        self.goto(ref)
        self.page.keyboard.press("Delete")
        self.page.wait_for_timeout(200)

    def insert_rows_above(self, n):
        """Menu Insert -> Rows -> Insert n rows above (vùng đang chọn phải có đúng n dòng)"""
        self.page.locator("#docs-insert-menu").click()
        self.page.wait_for_timeout(600)
        self.page.get_by_role("menuitem", name=re.compile(r"^\s*(Rows|Hàng)\b", re.IGNORECASE)).first.hover()
        self.page.wait_for_timeout(600)
        self.page.get_by_role("menuitem", name=re.compile(
            r"Insert\s+" + str(n) + r"\s+rows?\s+above|Chèn\s+" + str(n) + r"\s+hàng.*trên", re.IGNORECASE)).first.click()
        self.page.wait_for_timeout(1500)

    def copy_paste(self, src_range, dst_cell):
        self.goto(src_range)
        self.page.keyboard.press("Control+C")
        self.page.wait_for_timeout(800)
        self.goto(dst_cell)
        self.page.keyboard.press("Control+V")
        self.page.wait_for_timeout(2500)


def fill_google_sheet(day, values, log_callback, stop_event, pause_event):
    """
    values: {"Sáng": {...}, "Chiều": {...}, "note": str, "helper": {(ca, nhánh): {...}}}
    Trả về danh sách vấn đề. Khối của ngày đã có ở trên cùng -> chỉ điền lại, không chèn thêm.
    """
    problems = []
    ws = download_sheet(data_only=True)         # giá trị đã tính (ô ngày dạng công thức -> ra ngày)
    blk = locate_top_block(ws)
    log_callback(f"[Sheets] Khối trên cùng: dòng {blk['top']}-{blk['bottom']} ({blk['height']} dòng), ngày {blk['date']:%d/%m/%Y}"
                 + (f"; bảng phụ ở cột {get_column_letter(blk['helper']['label_col'])}" if blk["helper"] else "; không thấy bảng phụ Nhánh"))
    if blk["date"] > day:
        raise RuntimeError(f"Sheet đã có khối ngày {blk['date']:%d/%m/%Y} mới hơn {day:%d/%m/%Y} ở trên cùng - không chèn để tránh sai thứ tự.")
    insert = blk["date"] != day
    n = blk["height"]
    last_col = max(blk["last_col"], blk["helper"]["last_col"] if blk["helper"] else 0)
    first_col = blk["first_col"] if not blk["helper"] else min(blk["first_col"], blk["helper"]["label_col"])

    with sync_playwright() as p:
        from app_config import is_runtime_overridden
        if is_runtime_overridden():
            # PPC Web: Chrome ẩn (headless) không dùng được bộ nhớ tạm khi copy khung khối -> mở Chrome thật
            # nhưng đặt cửa sổ ra ngoài màn hình máy chủ (không ai thấy, không cướp chuột / bàn phím)
            browser = p.chromium.launch(channel="chrome", headless=False,
                                        args=["--window-position=-32000,-32000", "--window-size=1600,1000"])
        else:
            browser = p.chromium.launch(channel="chrome", headless=chrome_hidden(), args=chrome_args(["--start-maximized"]))
        context = browser.new_context(no_viewport=True)
        try:
            context.grant_permissions(["clipboard-read", "clipboard-write"], origin="https://docs.google.com")
        except Exception:
            pass
        page = context.new_page()
        try:
            log_callback("[Sheets] Mở Google Sheets...")
            page.goto(_sheet_edit_url(), timeout=60000, wait_until="domcontentloaded")
            ed = SheetEditor(page, log_callback)
            ed.name_box.wait_for(timeout=60000)
            page.wait_for_timeout(3000)
            check_pause_and_stop(stop_event, pause_event)

            top = blk["top"]
            if insert:
                # Chèn n dòng phía trên khối cũ rồi copy nguyên khung (định dạng + công thức) của khối cũ lên
                ed.goto(f"{cell_ref(top, blk['first_col'])}:{cell_ref(top + n - 1, blk['last_col'])}")
                ed.insert_rows_above(n)
                log_callback(f"[Sheets] Đã chèn {n} dòng trên khối {blk['date']:%d/%m/%Y}.")
                ed.copy_paste(f"{cell_ref(top + n, first_col)}:{cell_ref(top + 2 * n - 1, last_col)}", cell_ref(top, first_col))
                if not _frame_pasted(blk, log_callback):
                    # Paste không ăn (vd Chrome ẩn không dùng được bộ nhớ tạm) -> hoàn tác lần chèn dòng, không để lại 8 dòng trống
                    page.keyboard.press("Control+z")
                    page.wait_for_timeout(2000)
                    raise RuntimeError("Copy khung khối tuần trước lên khối mới KHÔNG thành công -> đã hoàn tác (Ctrl+Z) lần chèn dòng. "
                                       "Mở sheet kiểm tra không còn dòng trống; nếu đang chạy Chrome ẩn: bỏ tick 'Chạy Chrome ẩn' "
                                       "trong ⚙ Cài đặt chung rồi chạy lại.")
                log_callback("[Sheets] Đã copy khung khối tuần trước lên khối mới.")
            else:
                log_callback(f"[Sheets] Khối ngày {day:%d/%m/%Y} đã có ở trên cùng -> điền lại số liệu (không chèn thêm).")
            check_pause_and_stop(stop_event, pause_event)

            # Ô ngày là giá trị (copy khung vẫn giữ ngày tuần trước) -> khối mới: gõ ngày ngay
            date_ref = cell_ref(*blk["date_cell"])
            if insert:
                ed.set(date_ref, f"Ngày {day.day}/{day.month}/{day.year}")
            # Số liệu 2 ca (Tỉ lệ / TB Nghe / TB XL là công thức -> giữ nguyên)
            cols = blk["cols"]
            main_keys = (("tổng gọi", "total"), ("tổng cđư", "cdu"), ("tổng nháy", "nhay"), ("tổng đư", "du"))
            main_cols = [cols[k] for k, _ in main_keys]
            adjacent = main_cols == list(range(main_cols[0], main_cols[0] + len(main_cols)))
            for shift in ("Sáng", "Chiều"):
                r = blk["rows"][shift]
                v = values[shift]
                if adjacent:
                    ed.set_row(cell_ref(r, main_cols[0]), [v.get(f) for _, f in main_keys])
                else:
                    for key, field in main_keys:
                        ed.set(cell_ref(r, cols[key]), v.get(field))
                if v.get("xl") is not None:
                    ed.set(cell_ref(r, cols["tổng xl"]), v["xl"])
                elif insert:
                    ed.clear(cell_ref(r, cols["tổng xl"]))      # không để lại số của tuần trước
                # Ghi lại công thức 3 cột tự tính (khối tuần trước có thể có công thức sai, vd TB XL chia cứng cho 2)
                L = {k: get_column_letter(c) for k, c in cols.items()}
                formulas = {
                    "tỉ lệ": f"=({L['tổng đư']}{r})/({L['tổng đư']}{r}+{L['tổng cđư']}{r})",   # ĐƯ / (ĐƯ + CĐƯ)
                    "tb nghe": f"={L['tổng đư']}{r}/{L['nv nghe']}{r}",                          # ĐƯ / NV Nghe
                    "tb xl": f"={L['tổng xl']}{r}/{L['nv gọi']}{r}",                             # Tổng XL / NV Gọi
                }
                for key, fml in formulas.items():
                    if key in cols:
                        ed.set_formula(cell_ref(r, cols[key]), fml)
                    else:
                        problems.append(f"Không thấy cột '{key}' trong khối - chưa ghi công thức.")
                # NV Nghe / NV Gọi: theo lịch Thứ 7 đã chốt (task 2.3); chưa chốt -> khối mới để trống cho người dùng điền.
                # Chạy lại cho khối đã có: ô đã có số thì GIỮ NGUYÊN (có thể người dùng đã sửa tay theo thực tế)
                nv = (values.get("nv") or {}).get(shift)
                for key, idx in (("nv nghe", 0), ("nv gọi", 1)):
                    ref = cell_ref(r, cols[key])
                    cur_v = None if insert else ws.cell(r, cols[key]).value
                    if nv is not None and cur_v in (None, ""):
                        ed.set(ref, nv[idx])
                    elif nv is not None:
                        if str(cur_v).strip() not in (str(nv[idx]), f"{nv[idx]}.0"):
                            log_callback(f"[Sheets] [i] {shift} {key}: ô đang có {cur_v} -> giữ nguyên (lịch đã chốt ra {nv[idx]}).")
                    elif insert:
                        ed.clear(ref)                           # không để lại số của tuần trước
                check_pause_and_stop(stop_event, pause_event)
            # Nhận xét: khối đã có mà người dùng đã viết thêm (giải trình...) -> không ghi đè
            existing_lines = [ln for ln in blk["note_text"].splitlines() if ln.strip()]
            if insert or len(existing_lines) <= 3:
                ed.set(cell_ref(*blk["note_cell"]), values["note"])
            else:
                log_callback("[Sheets] [i] Ô Nhận xét đã được viết thêm -> giữ nguyên. Nội dung tool đề xuất:\n" + values["note"])
                values["rate_text_check"] = False
            # Bảng phụ đối chiếu: Nhánh 2, Nhánh 1 (ca sáng), Nhánh 2, Nhánh 1 (ca chiều); số 0 để trống như mẫu
            if blk["helper"]:
                hp = blk["helper"]
                h_keys = (("tổng gọi", "total"), ("tổng cđư", "cdu"), ("tổng nháy", "nhay"), ("tổng đư", "du"))
                h_cols = [hp["cols"][k] for k, _ in h_keys]
                h_adjacent = h_cols == list(range(h_cols[0], h_cols[0] + len(h_cols)))
                for idx, (row, label) in enumerate(hp["rows"]):
                    shift = "Sáng" if idx < 2 else "Chiều"
                    branch = "Nhánh 2" if "2" in label else "Nhánh 1"
                    hv = values["helper"][(shift, branch)]
                    if h_adjacent:
                        ed.set_row(cell_ref(row, h_cols[0]), [hv[f] or "" for _, f in h_keys])
                    else:
                        for key, field in h_keys:
                            ed.set(cell_ref(row, hp["cols"][key]), hv[field] or "")
            else:
                problems.append("Không thấy bảng phụ 'Nhánh 2 / Nhánh 1' cạnh khối - chưa điền số đối chiếu.")
            ed.goto(date_ref)
            page.wait_for_timeout(3000)          # chờ Google lưu

            # Kiểm tra lại trên file tải về (trình duyệt vẫn mở để sửa ô ngày nếu cần)
            check_problems, top_date = verify_sheet(day, values, log_callback)
            if top_date is not None and top_date != day:
                log_callback(f"[Sheets] Ô ngày khối mới đang là {top_date:%d/%m/%Y} -> gõ lại 'Ngày {day.day}/{day.month}/{day.year}'.")
                ed.set(date_ref, f"Ngày {day.day}/{day.month}/{day.year}")
                page.wait_for_timeout(5000)
                check_problems, top_date = verify_sheet(day, values, log_callback)
            problems += check_problems
        except (InterruptedError, BrowserClosedError):
            raise
        except Exception as e:
            shot = save_debug_screenshot(page, "sheets_debug.png")
            raise RuntimeError(f"Lỗi thao tác Google Sheets: {_first_line(e)}" + (f" (ảnh màn hình: {shot})" if shot else ""))
        finally:
            try:
                context.close()
                browser.close()
            except Exception:
                pass

    return problems


def _frame_pasted(blk_before, log_callback) -> bool:
    """
    Sau khi chèn dòng + paste: khối trên cùng nằm đúng chỗ cũ, đủ dòng Sáng / Chiều, VÀ khối ngay dưới trùng ngày với nó
    (khối mới là bản copy của khối tuần trước, chưa đổi ngày). File tải về chậm cập nhật thì 2 khối khác ngày -> thử lại.
    """
    import time
    for attempt in range(5):
        time.sleep(3)
        try:
            ws = download_sheet(data_only=True)
            blk = locate_top_block(ws)
            nxt = locate_top_block(ws, start_row=blk["bottom"] + 1)
        except Exception as e:
            log_callback(f"[Sheets] [i] Kiểm tra khung lần {attempt + 1}: {_first_line(e)}")
            continue
        if blk["top"] == blk_before["top"] and blk["rows"] == blk_before["rows"] and nxt["date"] == blk["date"]:
            return True
    return False


def verify_sheet(day, values, log_callback):
    """Tải lại file, kiểm tra khối trên cùng đúng ngày và đúng số đã điền -> (các vấn đề, ngày của khối trên cùng)"""
    import time
    last_err, top_date = "", None
    for attempt in range(4):
        time.sleep(5 if attempt else 3)
        try:
            ws = download_sheet(data_only=True)
            blk = locate_top_block(ws)
        except Exception as e:
            last_err = _first_line(e)
            continue
        top_date = blk["date"]
        if blk["date"] != day:
            last_err = f"khối trên cùng đang là ngày {blk['date']:%d/%m/%Y}"
            if attempt >= 1:
                break           # file đã cập nhật nhưng ngày vẫn sai -> để bên gọi gõ lại ô ngày
            continue
        wrong = []
        for shift in ("Sáng", "Chiều"):
            r = blk["rows"][shift]
            for key, field in (("tổng gọi", "total"), ("tổng cđư", "cdu"), ("tổng nháy", "nhay"), ("tổng đư", "du"), ("tổng xl", "xl")):
                want = values[shift].get(field)
                got = ws.cell(r, blk["cols"][key]).value
                if want is not None and (got is None or float(got) != float(want)):
                    wrong.append(f"{shift} {key}: muốn {want}, đang là {got}")
        note = str(ws.cell(*blk["note_cell"]).value or "")
        if values["rate_text"] and values.get("rate_text_check", True) and values["rate_text"] not in note:
            wrong.append("ô Nhận xét chưa có tỷ lệ đáp ứng")
        if not wrong:
            log_callback(f"[Sheets] [+] Đã kiểm tra lại trên file: khối ngày {day:%d/%m/%Y} đúng số liệu.")
            return [], top_date
        last_err = "; ".join(wrong)
    log_callback(f"[Sheets] [!] Kiểm tra lại chưa khớp: {last_err}")
    return [f"Kiểm tra lại Google Sheets chưa khớp ({last_err}) - mở sheet xem tay."], top_date


# ==================== CHẠY TASK ====================
def build_note(rate_text, backlog) -> str:
    return "\n".join([
        f"- Tỷ lệ đáp ứng: {rate_text or '⚠ chưa tính được'}",
        f"- Xử lý DSKH: {backlog or '⚠ chưa lấy được'}",
        NOTE_LAST_LINE,
    ])


def run_thong_ke_thu7(day, ccs_user, ccs_pass, mysql_cfg, staff_accs, log_callback=print, stop_event=None, pause_event=None,
                      save=None):
    """Trả về (danh sách vấn đề cần kiểm tra). Lỗi nặng (MySQL / Google Sheets) -> raise.
    save(day, values): PPC Web lưu số liệu vào trang /lich-truc thay cho Google Sheets (desktop không truyền -> điền sheet)"""
    problems = []
    log_callback(f"[Thứ 7] Thống kê ngày {day:%d/%m/%Y}")

    # 1. MySQL - bắt buộc (không có số Nghe thì không điền sheet)
    counts, unknown_rows = count_calls(day, mysql_cfg["host"], mysql_cfg["port"], mysql_cfg["user"], mysql_cfg["password"],
                                       log_callback, stop_event, pause_event)
    totals = {s: shift_totals(counts, s) for s, _, _ in SHIFTS}
    if not any(t["total"] for t in totals.values()):
        # Không có cuộc nào: ngày chưa có dữ liệu / tổng đài lỗi -> không tạo khối toàn số 0 trên sheet
        raise RuntimeError(f"MySQL không có cuộc gọi nào ngày {day:%d/%m/%Y} (07:30-20:00) - chưa có dữ liệu? Không điền Google Sheets.")
    for s, t in totals.items():
        log_callback(f"[Thứ 7] Ca {s} (Nhánh 1 + 2): Tổng gọi {t['total']} = CĐƯ {t['cdu']} + Nháy {t['nhay']} + ĐƯ {t['du']}"
                     + (f" + {t['unknown']} chưa rõ" if t["unknown"] else "")
                     + (f" | Tỉ lệ {t['rate'] * 100:.2f}%" if t["rate"] is not None else ""))
    if unknown_rows:
        problems.append(f"{len(unknown_rows)} cuộc gọi không khớp quy tắc phân loại (đã tính vào Tổng gọi, chưa vào CĐƯ/Nháy/ĐƯ) - xem log.")
        log_callback("[Thứ 7] [!] Cuộc gọi chưa phân loại được (kiểm tra tay):")
        for branch, t, clid, dst, ctx, chan in unknown_rows[:30]:
            log_callback(f"    {branch} | {t:%H:%M:%S} | clid={clid} | dst={dst} | dcontext={ctx} | dstchannel={chan or '(trống)'}")
        if len(unknown_rows) > 30:
            log_callback(f"    ... và {len(unknown_rows) - 30} cuộc khác.")

    rates = [t["rate"] for t in totals.values() if t["rate"] is not None]
    rate_text = f"{sum(rates) / len(rates) * 100:.2f}%" if len(rates) == 2 else None
    if rate_text is None:
        problems.append("Không tính được tỷ lệ đáp ứng (ca không có cuộc ĐƯ/CĐƯ nào).")
    else:
        # Ghi rõ phạm vi: task 2.2 chạy cho thứ 7 cũng tính đúng cách này; ngày thường mới chỉ tính Nhánh 2 (theo rps)
        log_callback(f"[Thứ 7] Tỷ lệ đáp ứng (Nhánh 1 + 2, TB 2 ca): {rate_text} - theo cách tính của sheet 'SL HTKH' "
                     "(task 2.2 chạy cho thứ 7 cũng tính như vậy).")

    # 2. CCS - Tổng XL + tồn việc
    check_pause_and_stop(stop_event, pause_event)
    xl_morning, xl_day, backlog, errs = read_ccs(day, ccs_user, ccs_pass, staff_accs, log_callback, stop_event, pause_event)
    problems += errs
    totals["Sáng"]["xl"], totals["Chiều"]["xl"] = xl_morning, xl_day

    note = build_note(rate_text, backlog)
    from task_kiem_tra_tldu import rate_threshold        # ngưỡng dùng chung (card 2.2 > ⚙ Cài đặt > Nâng cao)
    thr = rate_threshold()
    if rate_text and float(rate_text.rstrip("%")) < thr:
        problems.append(f"Tỷ lệ đáp ứng {rate_text} < {thr:g}% - bổ sung giải trình trong ô Nhận xét.")
    log_callback("[Thứ 7] Nhận xét:\n" + note)

    # NV Nghe / NV Gọi từ lịch Thứ 7 đã chốt ở task 2.3 (không tính phụ trách, người làm chính Mail / Chat)
    nv = None
    try:
        import task_xep_lich as xl
        sess, has_work = xl.finalized_session_staff(day)
    except Exception as e:
        sess, has_work = None, False
        problems.append(f"Không đọc được lịch Thứ 7 đã chốt (2.3): {_first_line(e)}")
    if sess:
        nv = {s: (len(sess[s]["nghe"]), len(sess[s]["goi"])) for s in ("Sáng", "Chiều")}
        for s in ("Sáng", "Chiều"):
            log_callback(f"[Thứ 7] Lịch đã chốt - {s}: {nv[s][0]} NV Nghe ({', '.join(sess[s]['nghe']) or '-'}), "
                         f"{nv[s][1]} NV Gọi ({', '.join(sess[s]['goi']) or '-'})")
        if not has_work:
            log_callback("[Thứ 7] [i] Lịch được chốt trước khi tool lưu phân việc -> việc chính lấy theo cấu hình NV "
                         "(chốt lại ở 2.3 nếu đã đổi việc trên bảng).")
    else:
        log_callback(f"[Thứ 7] [i] Chưa có lịch Thứ 7 {day:%d/%m/%Y} đã chốt ở task 2.3 -> NV Nghe / NV Gọi để trống, điền tay.")

    # 3. Lưu: PPC Web (save) hoặc Google Sheets (desktop)
    check_pause_and_stop(stop_event, pause_event)
    values = {"Sáng": totals["Sáng"], "Chiều": totals["Chiều"], "note": note, "rate_text": rate_text, "nv": nv,
              "helper": {(s, b): counts[s][b] for s, _, _ in SHIFTS for b in BRANCH_SQL}}
    if save:
        save(day, values)
        return problems
    problems += fill_google_sheet(day, values, log_callback, stop_event, pause_event)
    log_callback(f"[Thứ 7] Link sheet: {_sheet_edit_url()}")
    if nv:
        log_callback("[Thứ 7] 👉 NV Nghe / NV Gọi đã điền theo lịch đã chốt - thực tế khác thì sửa tay trên sheet.")
    else:
        log_callback("[Thứ 7] 👉 Nhớ điền NV Nghe / NV Gọi cho 2 ca (TB Nghe / TB XL tự tính khi có số).")
    return problems


# ==================== ẢNH KHUNG KẾT QUẢ (gửi Vala) ====================
def _xl_color(color) -> str:
    """Màu openpyxl -> '#rrggbb' (bỏ màu theo theme / trong suốt)"""
    try:
        rgb = color.rgb if color is not None else None
    except Exception:
        return ""
    if isinstance(rgb, str) and len(rgb) == 8 and rgb not in ("00000000",):
        return "#" + rgb[2:]
    return ""


def _xl_text(cell, round_int=False) -> str:
    v = cell.value
    if v is None:
        return ""
    if round_int and isinstance(v, (int, float)) and not isinstance(v, bool):
        # TB Nghe / TB XL trên ảnh: làm tròn tới số nguyên, .5 làm tròn LÊN (23.80 -> 24, 66.50 -> 67)
        return str(int(decimal.Decimal(str(v)).quantize(decimal.Decimal("1"), rounding=decimal.ROUND_HALF_UP)))
    fmt = str(cell.number_format or "")
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if "%" in fmt:
            digits = len(fmt.split(".")[1].rstrip("%")) if "." in fmt else 0
            return f"{v * 100:.{digits}f}%"
        if isinstance(v, float) and not v.is_integer():
            digits = len(fmt.split(".")[1]) if "." in fmt and fmt.split(".")[1].isdigit() else 2
            return f"{v:.{min(digits, 2)}f}"
        return str(int(v))
    if isinstance(v, datetime.datetime):
        return f"{v:%d/%m/%Y}"
    if isinstance(v, datetime.date):
        return f"{v:%d/%m/%Y}"
    return str(v)


def block_html(ws, top, bottom, first_col, last_col, round_cols=()) -> str:
    """HTML của vùng khối trên sheet: giữ ô gộp, màu nền, chữ đậm / màu chữ, căn lề, viền, độ rộng cột, chiều cao dòng"""
    import html

    merged_start, merged_skip = {}, set()
    for rng in ws.merged_cells.ranges:
        if rng.max_row < top or rng.min_row > bottom or rng.max_col < first_col or rng.min_col > last_col:
            continue
        r0, c0 = max(rng.min_row, top), max(rng.min_col, first_col)
        r1, c1 = min(rng.max_row, bottom), min(rng.max_col, last_col)
        merged_start[(r0, c0)] = (r1 - r0 + 1, c1 - c0 + 1)
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if (r, c) != (r0, c0):
                    merged_skip.add((r, c))
    cols = []
    for c in range(first_col, last_col + 1):
        width = ws.column_dimensions[get_column_letter(c)].width or 10
        cols.append(f'<col style="width:{int(width * 7 + 6)}px">')
    rows = []
    for r in range(top, bottom + 1):
        height = ws.row_dimensions[r].height
        cells = []
        for c in range(first_col, last_col + 1):
            if (r, c) in merged_skip:
                continue
            cell = ws.cell(r, c)
            style = []
            fill = _xl_color(cell.fill.fgColor) if cell.fill and cell.fill.fill_type == "solid" else ""
            if fill:
                style.append(f"background:{fill}")
            font = cell.font
            if font is not None:
                if font.b:
                    style.append("font-weight:700")
                if font.i:
                    style.append("font-style:italic")
                fc = _xl_color(font.color)
                if fc:
                    style.append(f"color:{fc}")
            align = cell.alignment
            h = (align.horizontal or "") if align else ""
            if h in ("center", "centerContinuous"):
                style.append("text-align:center")
            elif h == "right" or (not h and isinstance(cell.value, (int, float))):
                style.append("text-align:right")
            v = (align.vertical or "") if align else ""
            style.append("vertical-align:" + {"top": "top", "bottom": "bottom"}.get(v, "middle"))
            border = cell.border
            for side in ("top", "right", "bottom", "left"):
                b = getattr(border, side, None) if border else None
                if b is not None and b.style:
                    width = 2 if b.style in ("medium", "thick", "double") else 1
                    style.append(f"border-{side}:{width}px solid {_xl_color(b.color) or '#000'}")
            span = merged_start.get((r, c))
            attrs = f' rowspan="{span[0]}" colspan="{span[1]}"' if span else ""
            text = html.escape(_xl_text(cell, round_int=c in round_cols)).replace("\n", "<br>")
            cells.append(f'<td{attrs} style="{";".join(style)}">{text}</td>')
        rows.append(f'<tr style="height:{int((height or 21) * 1.33)}px">{"".join(cells)}</tr>')
    return ("<!doctype html><html><head><meta charset='utf-8'><style>"
            "body{margin:0;padding:12px;background:#fff;font:13px Arial,'Segoe UI',sans-serif;color:#000}"
            "table{border-collapse:collapse;table-layout:fixed}"
            "td{padding:2px 5px;border:1px solid #e3e3e3;overflow:hidden;white-space:pre-wrap;word-break:break-word}"
            "</style></head><body><table id='blk'><colgroup>" + "".join(cols) + "</colgroup>"
            + "".join(rows) + "</table></body></html>")


def render_block_image(day, out_path, log_callback=print, include_helper=False) -> str:
    """Tải lại sheet SAU khi điền -> chụp khối Thứ 7 'day' (khối trên cùng) thành ảnh PNG (Chrome ẩn, không clipboard).
    Trả về đường dẫn ảnh. Khối trên cùng không phải ngày 'day' -> raise"""
    ws = download_sheet(data_only=True)
    blk = locate_top_block(ws)
    if blk["date"] != day:
        raise RuntimeError(f"Khối trên cùng của sheet là ngày {blk['date']:%d/%m/%Y}, không phải {day:%d/%m/%Y} - không chụp ảnh.")
    first_col, last_col = blk["first_col"], blk["last_col"]       # khung kết quả chính (bỏ bảng phụ Nhánh 1 / 2 bên phải)
    if include_helper and blk["helper"]:
        first_col = min(first_col, blk["helper"]["label_col"])
        last_col = max(last_col, blk["helper"]["last_col"])
    round_cols = {blk["cols"][k] for k in ("tb nghe", "tb xl") if k in blk["cols"]}
    html_text = block_html(ws, blk["top"], blk["bottom"], first_col, last_col, round_cols)
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport={"width": 2400, "height": 1200}, device_scale_factor=1.5)
            page.set_content(html_text, wait_until="load")
            page.locator("#blk").screenshot(path=str(out_path))
        finally:
            browser.close()
    log_callback(f"[Thứ 7] Đã chụp ảnh khung kết quả ngày {day:%d/%m/%Y} trên sheet.")
    return str(out_path)
