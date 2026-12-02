import os
import re
import json
import time
import base64
import hashlib
import datetime
import warnings

warnings.filterwarnings("ignore", category=UserWarning)

from openpyxl import load_workbook
from openpyxl.cell.cell import MergedCell
from openpyxl.comments import Comment
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter
from copy import copy
try:
    from selenium import webdriver
    from selenium.common.exceptions import WebDriverException
    from selenium.webdriver.common.by import By
    from selenium.webdriver.chrome.options import Options
except ImportError:         # PPC Web không cài Selenium: gom tin Vala bằng Playwright (_gather_playwright)
    webdriver = None
from app_config import (find_resource, get_output_dir, save_output_file, chrome_hidden, chrome_profile_dir,
                        HIDDEN_WINDOW_ARGS, is_runtime_overridden, read_config)

VALA_URL_DEFAULT = "https://vala.bkav.com/messenger/gid.353286830018566/"
VALA_URL = VALA_URL_DEFAULT


def _vala_url() -> str:
    """Link nhóm chat Vala chứa tin báo cáo ngày (cấu hình 'kpi_vala_url'; trống = nhóm mặc định)"""
    url = str(read_config().get("kpi_vala_url") or "").strip()
    return url if url.startswith("https://vala.bkav.com/") else VALA_URL_DEFAULT

# Template theo SỐ TUẦN của tháng (tên file giữ nguyên như thư mục template)
TEMPLATE_5_WEEKS = "KPI thang 7_2026.xlsx"
TEMPLATE_4_WEEKS = "KPI thang 8_2026.xlsx"

def rate_ok_threshold() -> float:
    """Ngưỡng tỷ lệ đáp ứng dùng chung (card 2.2 > ⚙ Cài đặt > Nâng cao; mặc định 95): từ ngưỡng trở lên không cần giải trình"""
    from task_kiem_tra_tldu import rate_threshold
    return rate_threshold()


DEFAULT_TOTAL_STAFF = 20        # chỉ dùng khi không tìm thấy "Tổng NV" trong template
OTP_WAIT_SEC = 300              # chờ người dùng đăng nhập / nhập OTP Vala tối đa 5 phút
MAX_SCROLL_STEPS = 400          # số lần cuộn ngược tối đa trong nhóm chat
SCROLL_STALE_STEPS = 8          # cuộn mà nội dung không đổi N lần liên tiếp -> đã tới đầu nhóm chat
MAX_REPORT_LINES = 40           # 1 tin báo cáo không dài quá N dòng (chặn dính sang tin khác)

# ==================== DỪNG / TẠM DỪNG ====================
def check_control(stop_event, pause_event):
    """Tạm dừng thì chờ; bấm Dừng thì ngắt ngay (raise để giao diện hiện 'ĐÃ DỪNG')"""
    while pause_event and not pause_event.is_set():
        if stop_event and stop_event.is_set():
            break
        time.sleep(0.3)
    if stop_event and stop_event.is_set():
        raise InterruptedError("Tiến trình đã bị dừng theo yêu cầu.")


def sleep_ctl(seconds, stop_event, pause_event):
    end = time.time() + seconds
    while time.time() < end:
        check_control(stop_event, pause_event)
        time.sleep(0.2)


# ==================== EXCEL ====================
def safe_write_cell(ws, row, col, value, num_format=None, comment_text=None):
    cell = ws.cell(row=row, column=col)
    if isinstance(cell, MergedCell):
        for rng in ws.merged_cells.ranges:
            if cell.coordinate in rng:
                cell = ws.cell(row=rng.min_row, column=rng.min_col)
                break

    cell.comment = None
    cell.value = value
    if num_format and value is not None:
        cell.number_format = num_format

    if comment_text:
        c = Comment(comment_text.strip(), "Tool_PPC")
        line_count = len(comment_text.strip().split("\n"))
        c.width = 400
        c.height = max(75, line_count * 28 + 25)
        cell.comment = c
    return cell


def _has_border(cell) -> bool:
    b = cell.border
    return any(getattr(side, "style", None) for side in (b.left, b.right, b.top, b.bottom))


def _copy_cell_style(src, dst):
    if isinstance(src, MergedCell) or isinstance(dst, MergedCell):
        return
    dst._style = copy(src._style)       # khung, màu nền, font, căn lề, định dạng số


def ensure_detail_week_format(ws, r_date, max_col=12, log_callback=None):
    """Bảng chi tiết: tuần chưa có khung / màu nền trong file mẫu (vd tuần thứ 5 của template 'KPI thang 7')
    -> chép nguyên định dạng 2 dòng (ngày + tỷ lệ) của tuần ngay trên, kể cả các ô gộp (cột TB...) và chiều cao dòng.
    Template đã định dạng sẵn thì không đụng tới."""
    src_date = r_date - 2
    if src_date < 1 or _has_border(ws.cell(r_date, 2)) or not _has_border(ws.cell(src_date, 2)):
        return False
    for offset in (0, 1):
        src_row, dst_row = src_date + offset, r_date + offset
        for col in range(1, max_col + 1):
            _copy_cell_style(ws.cell(src_row, col), ws.cell(dst_row, col))
        height = ws.row_dimensions[src_row].height
        if height:
            ws.row_dimensions[dst_row].height = height
    for rng in list(ws.merged_cells.ranges):
        if rng.min_col > max_col:
            continue
        if src_date <= rng.min_row and rng.max_row <= src_date + 1:
            # Ô gộp gọn trong tuần trên (vd cột 'Tỉ lệ ĐƯ TB' gộp 2 dòng) -> gộp tương ứng ở tuần mới
            target = (f"{get_column_letter(rng.min_col)}{rng.min_row + 2}:"
                      f"{get_column_letter(rng.max_col)}{rng.max_row + 2}")
            if not any(other.min_row <= rng.max_row + 2 and rng.min_row + 2 <= other.max_row
                       and other.min_col <= rng.max_col and rng.min_col <= other.max_col
                       for other in ws.merged_cells.ranges):
                ws.merge_cells(target)
        elif rng.min_row < src_date and rng.max_row == src_date + 1:
            # Ô gộp dọc kéo dài qua nhiều tuần (vd cột 'Ghi chú') kết thúc ở tuần trên -> kéo dài xuống tuần mới
            top_left = (rng.min_row, rng.min_col)
            ws.unmerge_cells(str(rng))
            ws.merge_cells(start_row=top_left[0], start_column=top_left[1],
                           end_row=rng.max_row + 2, end_column=rng.max_col)
    if log_callback:
        log_callback(f"[KPI] [i] Mẫu chưa định dạng dòng {r_date}-{r_date + 1} -> đã chép khung / màu nền của tuần trên.")
    return True


def ensure_summary_week_format(ws, col, rows=range(3, 12)):
    """Bảng tổng hợp (dòng 3-11): cột tuần chưa định dạng -> chép định dạng + độ rộng của cột tuần bên trái.
    Cột còn ô gộp (template 5 tuần: tuần 5 là G3:G4 + G5:G11 gộp tay) -> tách ô rồi chép định dạng như cột tuần thường."""
    merged = [m for m in list(ws.merged_cells.ranges)
              if m.min_col <= col <= m.max_col and m.min_row >= rows[0] and m.max_row <= rows[-1]]
    for m in merged:
        ws.unmerge_cells(str(m))
    if col < 2 or (not merged and _has_border(ws.cell(rows[0], col))) or not _has_border(ws.cell(rows[0], col - 1)):
        return
    for row in rows:
        _copy_cell_style(ws.cell(row, col - 1), ws.cell(row, col))
    left, right = get_column_letter(col - 1), get_column_letter(col)
    if ws.column_dimensions[left].width and not ws.column_dimensions[right].width:
        ws.column_dimensions[right].width = ws.column_dimensions[left].width


def ensure_total_staff_column(ws, col, tong_nv, rows=range(3, 12)):
    """Cột 'Tổng NV' ngay sau tuần cuối (nhãn gộp dòng 3-4, số gộp dòng 5-11) như template 4 tuần. Template 5 tuần không có
    (cột G là tuần 5) -> tạo ở cột sau tuần 5, chép định dạng cột bên trái, kéo tiêu đề dòng 1-2 tới cột mới."""
    head = ws.cell(rows[0], col).value
    if isinstance(head, str) and re.search(r"t[ổo]ng", head, re.IGNORECASE):
        return
    for m in [m for m in list(ws.merged_cells.ranges)
              if m.min_col <= col <= m.max_col and m.min_row >= rows[0] and m.max_row <= rows[-1]]:
        ws.unmerge_cells(str(m))
    for row in rows:
        _copy_cell_style(ws.cell(row, col - 1), ws.cell(row, col))
        ws.cell(row, col).value = None
    left, right = get_column_letter(col - 1), get_column_letter(col)
    if ws.column_dimensions[left].width and not ws.column_dimensions[right].width:
        ws.column_dimensions[right].width = ws.column_dimensions[left].width
    ws.cell(rows[0], col).value = "Tổng NV"
    total = ws.cell(rows[0] + 2, col)
    total.value = int(tong_nv) if float(tong_nv).is_integer() else tong_nv
    total.number_format = "General"
    total.alignment = Alignment(horizontal="center", vertical="center")
    ws.merge_cells(start_row=rows[0], start_column=col, end_row=rows[0] + 1, end_column=col)
    ws.merge_cells(start_row=rows[0] + 2, start_column=col, end_row=rows[-1], end_column=col)
    for m in list(ws.merged_cells.ranges):          # tiêu đề "THỐNG KÊ SỐ LIỆU THÁNG" phủ tới cột Tổng NV
        if m.min_row == 1 and m.min_col == 1 and m.max_col == col - 1:
            ws.unmerge_cells(str(m))
            ws.merge_cells(start_row=1, start_column=1, end_row=m.max_row, end_column=col)
            break


def _to_number(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    if isinstance(v, str):
        m = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*", v)
        if m:
            return float(m.group(1).replace(",", "."))
    return None


def find_total_staff(ws, so_tuan):
    """
    Tổng NV để tính tỷ lệ vi phạm, lấy từ TEMPLATE (đổi số trong template là code tự nhận):
      1. ô số cạnh / dưới nhãn "Tổng NV" / "Tổng số NV" / "Tổng nhân viên"
      2. không có nhãn: ô ngay sau cột tuần cuối ở dòng 8 (tháng 4 tuần = G8 như trước)
      3. không có số: DEFAULT_TOTAL_STAFF
    Trả về (số NV, mô tả nguồn)
    """
    fixed = _to_number(read_config().get("kpi_total_staff"))
    if fixed and fixed > 0:
        return fixed, "cấu hình 'Tổng số NV' của task"
    label_re = re.compile(r"t[ổo]ng\s*(s[ốo]\s*)?(nv|nhân\s*viên)", re.IGNORECASE)
    for row in ws.iter_rows(min_row=1, max_row=15):
        for cell in row:
            if isinstance(cell.value, str) and label_re.search(cell.value):
                for r, c in ((cell.row, cell.column + 1), (cell.row, cell.column + 2), (cell.row + 1, cell.column),
                             (cell.row + 2, cell.column)):   # nhãn gộp 2 dòng (G3:G4), số ở G5
                    val = _to_number(ws.cell(row=r, column=c).value)
                    if val and val > 0:
                        return val, f"ô {ws.cell(row=r, column=c).coordinate} (cạnh nhãn '{cell.value.strip()}')"
    cand = ws.cell(row=8, column=3 + so_tuan)
    val = _to_number(cand.value)
    if val and val > 0:
        return val, f"ô {cand.coordinate}"
    return float(DEFAULT_TOTAL_STAFF), f"mặc định {DEFAULT_TOTAL_STAFF} (không tìm thấy trong template)"


# ==================== TUẦN CỦA THÁNG ====================
def calculate_weeks_for_target_month(target_month, target_year):
    """Tuần = Thứ 6 -> Thứ 5 (bỏ Chủ nhật), thuộc tháng chứa ngày Thứ 5; số tuần theo ISO"""
    if target_month == 1:
        search_date = datetime.date(target_year - 1, 12, 1)
    else:
        search_date = datetime.date(target_year, target_month - 1, 1)

    cur_fri = search_date
    while True:
        if cur_fri.weekday() == 4:
            cur_thu = cur_fri + datetime.timedelta(days=6)
            if cur_thu.month == target_month and cur_thu.year == target_year:
                break
        cur_fri += datetime.timedelta(days=1)

    weeks = []
    while True:
        cur_thu = cur_fri + datetime.timedelta(days=6)
        if cur_thu.month != target_month or cur_thu.year != target_year:
            break
        days = [
            cur_fri,                               # Thứ 6
            cur_fri + datetime.timedelta(days=1),  # Thứ 7
            cur_fri + datetime.timedelta(days=3),  # Thứ 2
            cur_fri + datetime.timedelta(days=4),  # Thứ 3
            cur_fri + datetime.timedelta(days=5),  # Thứ 4
            cur_thu                                # Thứ 5
        ]
        weeks.append({"week_num": cur_thu.isocalendar()[1], "start": cur_fri, "end": cur_thu, "days": days})
        cur_fri = cur_thu + datetime.timedelta(days=1)
    return weeks


# ==================== TÁCH SỐ LIỆU TỪ NỘI DUNG BÁO CÁO ====================
# Tiêu đề tin báo cáo: "Số liệu HTKH Phòng 1 ngày 29/09/2026 ..." / "Số liệu HTKH Phòng 1 Thứ 7 ngày 19/09/2026 ..."
TITLE_RE = re.compile(r"Số\s*liệu\s*HTKH\s*Phòng\s*1\s*(Thứ\s*7\s*)?ngày\s*(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", re.IGNORECASE)
TIME_ONLY_RE = re.compile(r"^\d{1,2}:\d{2}$")                # giờ gửi tin trên Vala (vd "09:29") = hết 1 tin
RATE_RE = re.compile(r"T[ỷỉyi]\s*l[ệe]\s*đáp\s*ứng\s*[:\-]?\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*%", re.IGNORECASE)
# Acc NV theo quy ước: Tên + chữ viết tắt in hoa + (chữ thường) - vd AnhLVb, HuyLV, ThuyTRT, AnhNHv
ACC_BEFORE_TON_RE = re.compile(r"\b([A-Z][a-zà-ỹ]+[A-Z]{2,5}[a-z]?)\b[^.\n;]{0,20}?\btồn\b(?!\s*tại)")
NO_BACKLOG_RE = re.compile(r"không\s*(để\s*)?tồn|ko\s*(để\s*)?tồn|xử\s*lý\s*hết", re.IGNORECASE)


def _title_date(m) -> datetime.date | None:
    try:
        return datetime.date(int(m.group(4)), int(m.group(3)), int(m.group(2)))
    except ValueError:
        return None


def extract_report_blocks(page_text: str):
    """
    Tách các tin báo cáo trong nội dung trang chat. 1 tin kết thúc ở: dòng giờ gửi (vd '09:29'),
    tiêu đề tin kế tiếp, sau dòng 'Số NV nghỉ phép', hoặc quá MAX_REPORT_LINES dòng -> không dính tin chat khác.
    Trả về (weekday_blocks {dd/mm/yyyy: nội dung}, saturday_titles {dd/mm/yyyy}, mọi ngày có tiêu đề)
    Cùng 1 ngày xuất hiện nhiều lần (gửi lại / sửa) -> lấy bản nằm dưới cùng (mới nhất).
    """
    weekday_blocks, saturday_titles, seen_dates = {}, set(), set()
    lines = [ln.strip() for ln in page_text.splitlines()]
    i = 0
    while i < len(lines):
        m = TITLE_RE.search(lines[i])
        if not m:
            i += 1
            continue
        d = _title_date(m)
        if not d:
            i += 1
            continue
        seen_dates.add(d)
        d_str = d.strftime("%d/%m/%Y")
        if m.group(1):          # tin "Thứ 7": số liệu nằm trong ẢNH gửi kèm
            saturday_titles.add(d_str)
            i += 1
            continue
        block = [lines[i]]
        j = i + 1
        while j < len(lines) and len(block) < MAX_REPORT_LINES:
            ln = lines[j]
            if TIME_ONLY_RE.match(ln) or TITLE_RE.search(ln):
                break
            if ln:
                block.append(ln)
            j += 1
            if re.match(r"-?\s*Số\s*NV\s*nghỉ\s*phép", ln, re.IGNORECASE):
                break
        weekday_blocks[d_str] = "\n".join(block)
        i = j
    return weekday_blocks, saturday_titles, seen_dates


def _bullets(text: str):
    """Chia nội dung thành các ý: [(dòng đầu ý bắt đầu bằng '-', [các dòng tiếp theo không có '-'])]"""
    items = []
    for ln in (x.strip() for x in text.splitlines()):
        if not ln:
            continue
        if ln.startswith("-"):
            items.append([ln.lstrip("-").strip(), []])
        elif items:
            items[-1][1].append(ln)
    return items


def parse_report_text(text: str) -> dict:
    """
    Tách số liệu 1 ngày từ nội dung báo cáo (tin ngày thường hoặc ô 'Nhận xét' của ảnh Thứ 7):
      - Tỷ lệ đáp ứng: đúng dòng '- Tỷ lệ đáp ứng: xx.xx%' (KHÔNG đoán từ số khác)
      - Giải trình: các dòng ngay dưới dòng tỷ lệ, chỉ lấy khi tỷ lệ < ngưỡng dùng chung (mặc định 95%)
      - Tồn việc: số NV (acc) bị nêu tên tồn ở ý 'Xử lý DSKH'
    """
    info = {"rate": None, "rate_comment": "", "violation": 0, "violation_reason": "", "warnings": []}

    m_rate = RATE_RE.search(text)
    if m_rate:
        try:
            info["rate"] = float(m_rate.group(1).replace(",", "."))
        except ValueError:
            pass
    if info["rate"] is None:
        info["warnings"].append("không đọc được dòng 'Tỷ lệ đáp ứng: xx%'")
    elif not (0 < info["rate"] <= 100):
        info["warnings"].append(f"tỷ lệ đọc được bất thường ({info['rate']}%)")

    dskh_text = ""
    thr = rate_ok_threshold()
    for head, more in _bullets(text):
        low = head.lower()
        if "đáp ứng" in low and info["rate"] is not None and info["rate"] < thr:
            info["rate_comment"] = "\n".join(more).strip() or f"Tỉ lệ {info['rate']}% (<{thr:g}%)"
        elif re.match(r"xử\s*lý\s*dskh", low):
            dskh_text = " ".join([head.split(":", 1)[-1].strip()] + more).strip()

    if dskh_text:
        accs = []
        for acc in ACC_BEFORE_TON_RE.findall(dskh_text):
            if acc not in accs:
                accs.append(acc)
        if accs:
            info["violation"] = len(accs)
            info["violation_reason"] = dskh_text
        elif re.search(r"\btồn\b(?!\s*tại)", dskh_text, re.IGNORECASE) and not NO_BACKLOG_RE.search(dskh_text):
            info["violation"] = 1
            info["violation_reason"] = dskh_text
            info["warnings"].append("có tồn việc nhưng không xác định được tên NV (tạm tính 1)")
    else:
        info["warnings"].append("không thấy dòng 'Xử lý DSKH'")
    return info


# ==================== ĐỌC ẢNH THỨ 7 BẰNG GEMINI ====================
SATURDAY_PROMPT = """Ảnh là bảng "SỐ LIỆU HTKH THỨ 7 TTKH/PHÒNG 1".
Trả về JSON đúng dạng: {"ngay": "<ngày ghi trong ảnh, dạng d/m/yyyy>", "nhan_xet": "<chép NGUYÊN VĂN toàn bộ nội dung ô Nhận xét>"}
Yêu cầu: giữ nguyên xuống dòng và dấu "-" ở đầu mỗi ý; không thêm, bớt, sửa hay suy diễn nội dung."""


def _img_mime(data: bytes) -> str:
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/png"


def read_saturday_image_gemini(img_bytes: bytes, log_callback, stop_event, pause_event):
    """Trả về (ngày đọc được, nội dung ô Nhận xét) hoặc raise nếu không đọc được"""
    from task_ra_soat_log_nkxl import (post_json_interruptible, http_error_from, classify_ai_error,
                                       get_gemini_model_code, get_gemini_fallback_models, parse_keys_list, live_secret)
    keys = parse_keys_list(live_secret("gemini_api_key", ""))
    if not keys:
        raise RuntimeError("chưa có Gemini API key trong Cài đặt chung")
    primary = get_gemini_model_code()
    models = [primary] + get_gemini_fallback_models(primary)
    payload = {
        "contents": [{"parts": [
            {"inlineData": {"mimeType": _img_mime(img_bytes), "data": base64.b64encode(img_bytes).decode("ascii")}},
            {"text": SATURDAY_PROMPT},
        ]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0},
    }
    last_err = ""
    dead_models = set()
    for round_no in range(3):
        for model in models:
            if model in dead_models:
                continue
            for k_idx, key in enumerate(keys, start=1):
                check_control(stop_event, pause_event)
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                try:
                    resp = post_json_interruptible(url, {"Content-Type": "application/json", "X-goog-api-key": key.strip()},
                                                   payload, stop_event, log_callback, label=model,
                                                   pause_event=pause_event, read_timeout=90)
                    if resp.status_code != 200:
                        raise http_error_from(resp)
                    parts = (resp.json().get("candidates") or [{}])[0].get("content", {}).get("parts", [])
                    raw = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
                    data = json.loads(raw)
                    return str(data.get("ngay", "")).strip(), str(data.get("nhan_xet", "")).strip()
                except InterruptedError:
                    raise
                except Exception as e:
                    last_err = f"{model} key #{k_idx}: {(str(e).splitlines() or ['?'])[0][:120]}"
                    kind = classify_ai_error(str(e))
                    if kind == "model_missing":
                        dead_models.add(model)
                        break
                    if kind == "overload":
                        break       # quá tải chung của model -> thử model khác
        if round_no < 2:
            log_callback(f"[OCR T7] Gemini chưa đọc được ({last_err}). Nghỉ {15 * (round_no + 1)}s rồi thử lại...")
            sleep_ctl(15 * (round_no + 1), stop_event, pause_event)
    raise RuntimeError(f"Gemini không đọc được ảnh ({last_err})")


def read_saturday_image_easyocr(img_bytes: bytes) -> str:
    """Dự phòng khi không có Gemini key: easyocr (tùy chọn, rất nặng - không có sẵn trong bản exe)"""
    import easyocr      # noqa: import tại chỗ để máy không cài easyocr vẫn chạy được phần còn lại
    reader = easyocr.Reader(['vi', 'en'], gpu=False)
    return "\n".join(reader.readtext(img_bytes, detail=0))


def _parse_dmy(text: str):
    m = re.search(r"(\d{1,2})\s*/\s*(\d{1,2})\s*/\s*(\d{4})", text or "")
    if not m:
        return None
    try:
        return datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


# ==================== LẤY DỮ LIỆU TRÊN VALA ====================
_FETCH_IMG_JS = """
var img = arguments[0], done = arguments[arguments.length - 1];
try {
  fetch(img.currentSrc || img.src, {credentials: 'include'})
    .then(function(r) { return r.blob(); })
    .then(function(b) { var fr = new FileReader(); fr.onload = function() { done(fr.result); }; fr.readAsDataURL(b); })
    .catch(function() { done(null); });
} catch (e) { done(null); }
"""

_SCROLL_UP_JS = """
var elements = document.querySelectorAll('*');
for (var i = 0; i < elements.length; i++) {
    var style = window.getComputedStyle(elements[i]);
    if ((style.overflowY === 'auto' || style.overflowY === 'scroll') && elements[i].scrollHeight > elements[i].clientHeight) {
        elements[i].dispatchEvent(new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: -700 }));
        elements[i].scrollTop = elements[i].scrollTop - 500;
    }
}
"""


def _is_login_page(driver) -> bool:
    url = (driver.current_url or "").lower()
    if any(k in url for k in ("login.do", "authenticationendpoint", "/login")):
        return True
    return bool(driver.find_elements(By.XPATH, "//input[@type='password']"))


def _login_vala(driver, vala_user, vala_pass, log_callback, stop_event, pause_event):
    """Chỉ điền tài khoản khi ĐANG ở trang đăng nhập (đã đăng nhập sẵn thì không gõ gì vào trang chat)"""
    if not _is_login_page(driver):
        return
    try:
        pw = driver.find_elements(By.XPATH, "//input[@type='password']")
        if pw and vala_user:
            user_inputs = pw[0].find_elements(By.XPATH, "./ancestor::form//input[@type='text' or @type='email' or @name='username' or @id='username']")
            if user_inputs:
                user_inputs[0].clear()
                user_inputs[0].send_keys(vala_user)
                pw[0].clear()
                pw[0].send_keys(vala_pass)
                btns = pw[0].find_elements(By.XPATH, "./ancestor::form//button[@type='submit'] | ./ancestor::form//input[@type='submit']")
                if btns:
                    btns[0].click()
                sleep_ctl(3, stop_event, pause_event)
    except (InterruptedError, KeyboardInterrupt):
        raise
    except Exception:
        pass

    if _is_login_page(driver):
        log_callback(f"[VALA] [⚠️ CẦN XÁC THỰC] Vui lòng đăng nhập / nhập mã OTP trên cửa sổ Chrome (chờ tối đa {OTP_WAIT_SEC // 60} phút)...")
        waited = 0
        while _is_login_page(driver):
            sleep_ctl(1, stop_event, pause_event)
            waited += 1
            if waited % 30 == 0:
                log_callback(f"    ... vẫn đang chờ đăng nhập Vala ({waited}s / {OTP_WAIT_SEC}s) ...")
            if waited >= OTP_WAIT_SEC:
                raise RuntimeError(f"Chưa đăng nhập Vala sau {OTP_WAIT_SEC // 60} phút. Chạy lại và nhập OTP kịp thời.")
        log_callback("[VALA] [+] Đã đăng nhập Vala.")


def _capture_saturday_image(driver, d_obj):
    """Ảnh báo cáo gửi ngay sau tin 'Số liệu HTKH Phòng 1 Thứ 7 ngày ...'. Ưu tiên tải ảnh GỐC (nét hơn ảnh thu nhỏ)."""
    variants = {d_obj.strftime("%d/%m/%Y"), f"{d_obj.day}/{d_obj.month}/{d_obj.year}", f"{d_obj.day:02d}/{d_obj.month:02d}/{d_obj.year}"}
    date_cond = " or ".join(f"contains(., '{v}')" for v in variants)
    xpath = (f"//*[contains(., 'Phòng 1') and contains(., 'Thứ 7') and ({date_cond})]"
             f"[not(*[contains(., 'Thứ 7') and ({date_cond})])]")       # phần tử sâu nhất chứa tiêu đề
    for title_el in reversed(driver.find_elements(By.XPATH, xpath)):   # tin dưới cùng = mới nhất
        for img in title_el.find_elements(By.XPATH, "./following::img")[:6]:
            try:
                if img.size.get("width", 0) <= 200 or img.size.get("height", 0) <= 70:
                    continue        # bỏ avatar / icon
                data_url = driver.execute_async_script(_FETCH_IMG_JS, img)
                if data_url and "," in data_url:
                    return base64.b64decode(data_url.split(",", 1)[1])
                return img.screenshot_as_png
            except Exception:
                continue
    return None


def crawl_vala_data(weeks, vala_user, vala_pass, log_callback, stop_event=None, pause_event=None):
    """Trả về (dữ liệu theo ngày {dd/mm/yyyy: info}, danh sách vấn đề cần kiểm tra)"""
    log_callback("[VALA] Khởi chạy Chrome...")
    profile_dir = chrome_profile_dir("vala")

    def _make_driver(hidden):
        opts = Options()
        opts.add_argument("--ignore-certificate-errors")
        opts.add_argument(f"--user-data-dir={profile_dir}")
        if hidden:
            opts.add_argument("--headless=new")
            for a in HIDDEN_WINDOW_ARGS:
                opts.add_argument(a)
        else:
            opts.add_argument("--start-maximized")
        try:
            return webdriver.Chrome(options=opts)
        except WebDriverException as e:
            if "user data directory is already in use" in str(e).lower():
                raise RuntimeError("Profile Chrome 'User Data PPC' đang bị một cửa sổ Chrome khác dùng. "
                                   "Đóng hết cửa sổ Chrome của lần chạy trước rồi chạy lại.") from e
            raise

    needed = {}
    for w in weeks:
        for d in w["days"]:
            needed[d.strftime("%d/%m/%Y")] = d
    weekday_needed = {k: v for k, v in needed.items() if v.weekday() != 5}
    saturday_needed = {k: v for k, v in needed.items() if v.weekday() == 5}
    earliest_date = weeks[0]["days"][0]

    texts, images = {}, {}
    problems = []

    if is_runtime_overridden():
        # PPC Web: Playwright + Chrome ẩn trên máy chủ, OTP Vala hỏi trên web của người chạy
        texts, images = _gather_playwright(weekday_needed, saturday_needed, earliest_date,
                                           vala_user, vala_pass, log_callback, stop_event, pause_event)
        return _process_collected(texts, images, weekday_needed, saturday_needed, problems,
                                  log_callback, stop_event, pause_event)

    hidden = chrome_hidden()
    driver = _make_driver(hidden)
    if hidden:
        try:
            driver.get(_vala_url())
            sleep_ctl(4, stop_event, pause_event)
            need_login = _is_login_page(driver)
        except BaseException:
            driver.quit()           # không để Chrome ẩn chạy ngầm khi lỗi / bấm Dừng
            raise
        if need_login:
            # Vala hết phiên -> cần OTP: mở lại Chrome HIỆN LÊN để người dùng nhập (profile chỉ mở được 1 lần)
            log_callback("[VALA] Vala cần đăng nhập lại (OTP) -> mở Chrome hiện lên để bạn nhập mã...")
            driver.quit()
            driver = _make_driver(False)

    try:
        driver.set_script_timeout(20)
        driver.get(_vala_url())
        sleep_ctl(4, stop_event, pause_event)
        _login_vala(driver, vala_user, vala_pass, log_callback, stop_event, pause_event)
        if "gid." not in (driver.current_url or ""):
            driver.get(_vala_url())        # đăng nhập xong có thể về trang chủ -> mở lại đúng nhóm chat
            sleep_ctl(4, stop_event, pause_event)

        log_callback("[VALA] Đang cuộn gom tin báo cáo ngày thường & ảnh Thứ 7...")
        last_sig, stale, passed_earliest = None, 0, 0
        stop_reason = f"đã cuộn tối đa {MAX_SCROLL_STEPS} lần"
        for _step in range(MAX_SCROLL_STEPS):
            check_control(stop_event, pause_event)
            page_text = driver.find_element(By.TAG_NAME, "body").text
            blocks, sat_titles, seen_dates = extract_report_blocks(page_text)

            for d_str in weekday_needed:
                if d_str not in texts and d_str in blocks:
                    texts[d_str] = blocks[d_str]
                    log_callback(f"[VALA] [Gom tin] {d_str}")
            for d_str, d_obj in saturday_needed.items():
                if d_str not in images and d_str in sat_titles:
                    img = _capture_saturday_image(driver, d_obj)
                    if img:
                        images[d_str] = img
                        log_callback(f"[VALA] [Gom ảnh T7] {d_str}")

            if len(texts) == len(weekday_needed) and len(images) == len(saturday_needed):
                stop_reason = "đã đủ dữ liệu mọi ngày"
                break
            # Đã thấy báo cáo của ngày CŨ HƠN ngày đầu tiên cần lấy -> đã cuộn qua hết khoảng cần
            if seen_dates and min(seen_dates) < earliest_date:
                passed_earliest += 1
                if passed_earliest >= 3:
                    stop_reason = f"đã cuộn qua ngày {earliest_date.strftime('%d/%m/%Y')}"
                    break
            sig = hashlib.md5(page_text.encode("utf-8", "ignore")).hexdigest()
            stale = stale + 1 if sig == last_sig else 0
            last_sig = sig
            if stale >= SCROLL_STALE_STEPS:
                stop_reason = "đã cuộn tới đầu nhóm chat"
                break
            driver.execute_script(_SCROLL_UP_JS)
            sleep_ctl(0.6, stop_event, pause_event)
        log_callback(f"[VALA] Dừng cuộn: {stop_reason}. Gom được {len(texts)}/{len(weekday_needed)} ngày thường, "
                     f"{len(images)}/{len(saturday_needed)} ảnh Thứ 7.")
    finally:
        try:
            driver.quit()
        except Exception:
            pass
    return _process_collected(texts, images, weekday_needed, saturday_needed, problems,
                              log_callback, stop_event, pause_event)


def _capture_saturday_image_pw(page, d_obj):
    """Bản Playwright của _capture_saturday_image (PPC Web)"""
    variants = {d_obj.strftime("%d/%m/%Y"), f"{d_obj.day}/{d_obj.month}/{d_obj.year}", f"{d_obj.day:02d}/{d_obj.month:02d}/{d_obj.year}"}
    date_cond = " or ".join(f"contains(., '{v}')" for v in variants)
    xpath = (f"//*[contains(., 'Phòng 1') and contains(., 'Thứ 7') and ({date_cond})]"
             f"[not(*[contains(., 'Thứ 7') and ({date_cond})])]")
    titles = page.locator(f"xpath={xpath}").all()
    for title_el in reversed(titles):
        for img in title_el.locator("xpath=./following::img").all()[:6]:
            try:
                box = img.bounding_box() or {}
                if box.get("width", 0) <= 200 or box.get("height", 0) <= 70:
                    continue
                data_url = img.evaluate(_FETCH_IMG_PW_JS)
                if data_url and "," in data_url:
                    return base64.b64decode(data_url.split(",", 1)[1])
                return img.screenshot(timeout=10000)
            except Exception:
                continue
    return None


_FETCH_IMG_PW_JS = """
async (img) => {
  try {
    const r = await fetch(img.currentSrc || img.src, {credentials: 'include'});
    const b = await r.blob();
    return await new Promise((res) => { const fr = new FileReader(); fr.onload = () => res(fr.result); fr.onerror = () => res(null); fr.readAsDataURL(b); });
  } catch (e) { return null; }
}
"""


def _gather_playwright(weekday_needed, saturday_needed, earliest_date, vala_user, vala_pass,
                       log_callback, stop_event, pause_event):
    """PPC Web: cuộn nhóm chat Vala bằng Playwright, gom tin báo cáo ngày thường + ảnh Thứ 7 -> (texts, images)"""
    from playwright.sync_api import sync_playwright
    from task_bao_cao_ngay import _vala_login, vala_restore_cookies

    texts, images = {}, {}
    with sync_playwright() as p:
        try:
            context = p.chromium.launch_persistent_context(
                chrome_profile_dir("vala"), channel="chrome", headless=True, args=HIDDEN_WINDOW_ARGS,
                ignore_https_errors=True, viewport={"width": 1600, "height": 1000})
        except Exception as e:
            if re.search(r"already in use|ProcessSingleton", str(e), re.IGNORECASE):
                raise RuntimeError("Profile Chrome Vala của bạn đang được lượt khác dùng (Báo cáo ngày / Task 8?). "
                                   "Chờ lượt đó xong rồi chạy lại.") from e
            raise
        try:
            vala_restore_cookies(context, "vala")
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(_vala_url(), timeout=45000, wait_until="domcontentloaded")
            sleep_ctl(4, stop_event, pause_event)
            _vala_login(page, vala_user, vala_pass, log_callback, stop_event, pause_event)
            # Sau đăng nhập SSO, Vala có thể quay về trang chủ (địa chỉ vẫn chứa 'gid.' trong tham số chuyển hướng)
            # -> luôn mở lại ĐÚNG nhóm chat rồi chờ tin nhắn hiện ra mới bắt đầu cuộn
            page.goto(_vala_url(), timeout=45000, wait_until="domcontentloaded")
            for _ in range(60):             # tối đa 30 giây
                check_control(stop_event, pause_event)
                try:
                    if re.search(r"\d{1,2}/\d{1,2}/\d{4}", page.locator("body").inner_text(timeout=3000)):
                        break
                except Exception:
                    pass
                sleep_ctl(0.5, stop_event, pause_event)
            else:
                log_callback("[VALA] [!] Nhóm chat chưa hiện tin nhắn nào sau 30 giây – vẫn thử cuộn.")

            log_callback("[VALA] Đang cuộn gom tin báo cáo ngày thường & ảnh Thứ 7...")
            last_sig, stale, passed_earliest = None, 0, 0
            stop_reason = f"đã cuộn tối đa {MAX_SCROLL_STEPS} lần"
            for _step in range(MAX_SCROLL_STEPS):
                check_control(stop_event, pause_event)
                page_text = page.locator("body").inner_text()
                blocks, sat_titles, seen_dates = extract_report_blocks(page_text)
                for d_str in weekday_needed:
                    if d_str not in texts and d_str in blocks:
                        texts[d_str] = blocks[d_str]
                        log_callback(f"[VALA] [Gom tin] {d_str}")
                for d_str, d_obj in saturday_needed.items():
                    if d_str not in images and d_str in sat_titles:
                        img = _capture_saturday_image_pw(page, d_obj)
                        if img:
                            images[d_str] = img
                            log_callback(f"[VALA] [Gom ảnh T7] {d_str}")
                if len(texts) == len(weekday_needed) and len(images) == len(saturday_needed):
                    stop_reason = "đã đủ dữ liệu mọi ngày"
                    break
                if seen_dates and min(seen_dates) < earliest_date:
                    passed_earliest += 1
                    if passed_earliest >= 3:
                        stop_reason = f"đã cuộn qua ngày {earliest_date.strftime('%d/%m/%Y')}"
                        break
                sig = hashlib.md5(page_text.encode("utf-8", "ignore")).hexdigest()
                stale = stale + 1 if sig == last_sig else 0
                last_sig = sig
                # Chưa thấy tin báo cáo nào thì kiên nhẫn hơn (Vala tải lịch sử chậm) trước khi kết luận "đã tới đầu nhóm"
                if stale >= (SCROLL_STALE_STEPS if seen_dates else SCROLL_STALE_STEPS * 4):
                    stop_reason = "đã cuộn tới đầu nhóm chat"
                    break
                page.evaluate("() => {" + _SCROLL_UP_JS + "}")
                sleep_ctl(0.6, stop_event, pause_event)
            log_callback(f"[VALA] Dừng cuộn: {stop_reason}. Gom được {len(texts)}/{len(weekday_needed)} ngày thường, "
                         f"{len(images)}/{len(saturday_needed)} ảnh Thứ 7.")
        finally:
            try:
                context.close()
            except Exception:
                pass
    return texts, images


def _process_collected(texts, images, weekday_needed, saturday_needed, problems, log_callback, stop_event, pause_event):
    """Đọc ảnh Thứ 7 (Gemini) + tách số liệu tin ngày thường -> (dữ liệu theo ngày, danh sách vấn đề)"""
    collected = {}

    # Ảnh Thứ 7: Gemini chép ô "Nhận xét" -> tách số bằng đúng quy tắc ngày thường
    for d_str, d_obj in sorted(saturday_needed.items(), key=lambda kv: kv[1]):
        check_control(stop_event, pause_event)
        if d_str not in images:
            collected[d_str] = {"missing": True}
            problems.append(f"{d_str} (Thứ 7): không tìm thấy ảnh báo cáo trên Vala")
            log_callback(f"[OCR T7] [-] Không có ảnh Thứ 7 {d_str} -> để trống.")
            continue
        try:
            try:
                read_date, nhan_xet = read_saturday_image_gemini(images[d_str], log_callback, stop_event, pause_event)
                engine = "Gemini"
            except InterruptedError:
                raise
            except Exception as e_gem:
                if "chưa có Gemini API key" not in str(e_gem):
                    raise
                log_callback("[OCR T7] Chưa có Gemini key -> thử easyocr (dự phòng)...")
                read_date, nhan_xet, engine = "", read_saturday_image_easyocr(images[d_str]), "easyocr"
            got_date = _parse_dmy(read_date)
            if got_date and got_date != d_obj:
                # Ảnh chụp được là của ngày khác -> không dùng (tránh ghi nhầm số liệu)
                raise RuntimeError(f"ảnh đọc ra ngày {got_date.strftime('%d/%m/%Y')} (không phải {d_str}) - có thể lấy nhầm ảnh")
            info = parse_report_text(nhan_xet)
            info["source"] = f"ảnh Thứ 7 ({engine})"
            collected[d_str] = info
            log_callback(f"[OCR T7] [+] {d_str}: tỷ lệ {info['rate']}% | tồn việc {info['violation']} NV ({engine})")
        except InterruptedError:
            raise
        except Exception as e:
            msg = (str(e).splitlines() or ["?"])[0][:200]
            collected[d_str] = {"missing": True}
            problems.append(f"{d_str} (Thứ 7): không đọc được ảnh - {msg}")
            log_callback(f"[OCR T7] [-] {d_str}: {msg}")

    for d_str, d_obj in sorted(weekday_needed.items(), key=lambda kv: kv[1]):
        if d_str not in texts:
            collected[d_str] = {"missing": True}
            problems.append(f"{d_str}: không tìm thấy tin báo cáo trên Vala")
            log_callback(f"[DATA] [-] Không có dữ liệu {d_str} -> để trống.")
            continue
        info = parse_report_text(texts[d_str])
        info["source"] = "tin nhắn"
        collected[d_str] = info
        log_callback(f"[DATA] [+] {d_str}: tỷ lệ {info['rate']}% | tồn việc {info['violation']} NV")

    for d_str, info in collected.items():
        for w in info.get("warnings", []):
            problems.append(f"{d_str}: {w}")
    return collected, problems


def collect_from_store(weeks, day_text, log_callback):
    """PPC Web: lấy nội dung báo cáo từng ngày từ tab Số liệu đầu ngày / Số liệu HTKH Thứ 7 (trang Lịch trực) thay vì Vala.
    day_text(date) -> (nội dung | None, tên nguồn). Tách số bằng đúng parse_report_text như tin Vala."""
    collected, problems = {}, []
    for w in weeks:
        for d in w["days"]:
            d_str = d.strftime("%d/%m/%Y")
            text, source = day_text(d)
            if not text:
                collected[d_str] = {"missing": True}
                problems.append(f"{d_str}: chưa có số liệu trên tab {source} (Lịch trực)")
                log_callback(f"[DATA] [-] Chưa có {d_str} trên tab {source} -> để trống.")
                continue
            info = parse_report_text(text)
            info["source"] = source
            collected[d_str] = info
            for warn in info["warnings"]:
                problems.append(f"{d_str}: {warn}")
            log_callback(f"[DATA] [+] {d_str}: tỷ lệ {info['rate']}% | tồn việc {info['violation']} NV ({source})")
    return collected, problems


def write_overtime(ws, weeks, overtime, log_callback):
    """Bảng 'TỔNG HỢP GIỜ LÀM THÊM' (J1:L3): acc ở J2; K2 = mỗi tuần có làm thêm 1 dòng, K3 = tổng.
    overtime(acc, tuần) -> số giờ | None (tab Chấm công chưa có tuần / NV). Trả về danh sách vấn đề."""
    acc = str(ws["J2"].value or "").strip()
    if not acc:
        return ["Bảng Tổng hợp giờ làm thêm: ô J2 trong template không có tên NV"]
    lines, total, problems = [], 0.0, []
    for w in weeks:
        hours = overtime(acc, w)
        if hours is None:
            problems.append(f"Tuần {w['week_num']}: tab Chấm công chưa có giờ làm thêm của {acc}")
        elif hours > 0:
            lines.append(f"Tuần {w['week_num']} làm thêm {hours:g} giờ")
            total += hours
    cell = safe_write_cell(ws, 2, 11, "\n".join(lines) or "Không làm thêm",
                           comment_text="⚠ " + "\n".join(problems) if problems else None)
    cell.alignment = Alignment(wrap_text=True, vertical="center")
    safe_write_cell(ws, 3, 11, f"{total:g} giờ").alignment = Alignment(vertical="center")
    log_callback(f"[KPI] Giờ làm thêm {acc}: " + ("; ".join(lines) or "không làm thêm") + f" | tổng {total:g} giờ")
    return problems


# ==================== LUỒNG CHÍNH ====================
def run_tao_bao_cao_kpi(target_month=None, target_year=None, vala_user=None, vala_pass=None, log_callback=print, stop_event=None, pause_event=None,
                        day_text=None, overtime=None, cham_cong=None):
    """Trả về số mục cần kiểm tra (ngày thiếu dữ liệu / đọc không chắc chắn). Lỗi nặng -> raise."""
    today = datetime.date.today()
    if not target_month:
        prev_month_day = today.replace(day=1) - datetime.timedelta(days=1)
        target_month, target_year = prev_month_day.month, prev_month_day.year

    weeks = calculate_weeks_for_target_month(target_month, target_year)
    so_tuan = len(weeks)
    log_callback(f"[KPI] Lập báo cáo: THÁNG {target_month:02d}/{target_year}")
    log_callback(f"[KPI] Tháng có {so_tuan} TUẦN (Từ Tuần {weeks[0]['week_num']} đến Tuần {weeks[-1]['week_num']}).")

    template_name = TEMPLATE_5_WEEKS if so_tuan >= 5 else TEMPLATE_4_WEEKS
    template_path = find_resource(os.path.join("template", template_name))
    if not os.path.exists(template_path):
        raise FileNotFoundError(f"Không tìm thấy template KPI ({so_tuan} tuần): {template_path}")
    log_callback(f"[KPI] Áp dụng template {so_tuan} tuần: {template_name}")
    wb = load_workbook(template_path)
    ws = wb.active

    tong_nv, tong_nv_src = find_total_staff(ws, so_tuan)
    log_callback(f"[KPI] Tổng NV dùng để tính tỷ lệ vi phạm: {tong_nv:g} (lấy từ {tong_nv_src})")

    if day_text:            # PPC Web: đọc tab Lịch trực, không vào Vala
        vala_data, problems = collect_from_store(weeks, day_text, log_callback)
        src = "tab Số liệu đầu ngày / Số liệu HTKH Thứ 7"
    else:
        vala_data, problems = crawl_vala_data(weeks, vala_user, vala_pass, log_callback, stop_event, pause_event)
        src = "Vala"
    if all(info.get("missing") for info in vala_data.values()):
        raise RuntimeError(f"Không lấy được dữ liệu ngày nào trên {src} (xem log phía trên).")

    # ==================== 1. GHI BẢNG CHI TIẾT ====================
    log_callback("[KPI] Ghi dữ liệu vào Bảng Chi Tiết...")
    start_detail_row = 16
    week_violation_counts, week_violation_comments = [], []

    for w_idx, w in enumerate(weeks):
        r_date = start_detail_row + (w_idx * 2)
        r_rate = r_date + 1
        if w_idx:
            ensure_detail_week_format(ws, r_date, log_callback=log_callback)
        safe_write_cell(ws, r_date, 1, f"Tuần {w['week_num']}")

        week_daily_violations, valid_rates = [], []
        week_total_violations = 0

        for d_idx, d_obj in enumerate(w["days"]):
            col = 2 + d_idx
            d_str = d_obj.strftime("%d/%m/%Y")
            safe_write_cell(ws, r_date, col, d_str)

            info = vala_data.get(d_str, {"missing": True})
            rate_val = info.get("rate")
            if info.get("missing"):
                # Đánh dấu ngay trong Excel để người xem biết ô trống là do THIẾU dữ liệu
                safe_write_cell(ws, r_rate, col, None, comment_text="⚠ Không lấy được số liệu ngày này - cần nhập tay.")
            elif rate_val is not None:
                notes = [info.get("rate_comment", "")] + [f"⚠ {x}" for x in info.get("warnings", [])]
                safe_write_cell(ws, r_rate, col, rate_val / 100.0, num_format='0.00%',
                                comment_text="\n".join(n for n in notes if n) or None)
                valid_rates.append(rate_val)
            else:
                safe_write_cell(ws, r_rate, col, None,
                                comment_text="⚠ " + "; ".join(info.get("warnings", ["không đọc được tỷ lệ"])) + " - cần kiểm tra tay.")

            v_count = info.get("violation", 0) or 0
            if v_count > 0:
                week_total_violations += v_count     # đếm theo LƯỢT: 1 NV tồn 3 ngày = 3
                week_daily_violations.append(f"- Ngày {d_str} ({v_count} NV): {info.get('violation_reason', '').strip()}")

        week_violation_counts.append(week_total_violations)
        week_violation_comments.append("\n".join(week_daily_violations) if week_daily_violations else None)

        safe_write_cell(ws, r_date, 8, f'=IFERROR(AVERAGE(B{r_rate}:G{r_rate}), "")', num_format='0.00%')
        calculated_avg = (sum(valid_rates) / len(valid_rates) / 100.0) if valid_rates else None
        safe_write_cell(ws, r_rate, 8, calculated_avg, num_format='0.00%')

    # ==================== 2. GHI BẢNG THỐNG KÊ TỔNG HỢP ====================
    log_callback("[KPI] Cập nhật Bảng Thống Kê Tổng Hợp...")
    safe_write_cell(ws, 1, 1, f"THỐNG KÊ SỐ LIỆU THÁNG {target_month:02d}/{target_year}")
    safe_write_cell(ws, 11, 1, f"Tỉ lệ đáp ứng điện thoại trung bình trong tháng {target_month:02d}/{target_year}")

    for w_idx, w in enumerate(weeks):
        col = 3 + w_idx
        r_bottom_date = start_detail_row + (w_idx * 2)
        if w_idx:
            ensure_summary_week_format(ws, col)
        safe_write_cell(ws, 3, col, f"Tuần {w['week_num']}")
        safe_write_cell(ws, 4, col, f"{w['start'].strftime('%d/%m')}-{w['end'].strftime('%d/%m')}")

        v_count = week_violation_counts[w_idx]
        safe_write_cell(ws, 5, col, v_count / tong_nv, num_format='0.00%')
        safe_write_cell(ws, 6, col, v_count, comment_text=week_violation_comments[w_idx])

        # Dòng 7-10: chỉ tiêu do người khác tính -> để 0
        safe_write_cell(ws, 7, col, 0.0, num_format='0.00%')
        safe_write_cell(ws, 8, col, 0)
        safe_write_cell(ws, 9, col, 0.0, num_format='0.00%')
        safe_write_cell(ws, 10, col, 0)

        safe_write_cell(ws, 11, col, f'=IFERROR(H{r_bottom_date}, "")', num_format='0.00%')
    ensure_total_staff_column(ws, 3 + len(weeks), tong_nv)
    if overtime:            # PPC Web: giờ làm thêm từ tab Chấm công (desktop để trống như cũ)
        problems += write_overtime(ws, weeks, overtime, log_callback)
    if cham_cong:           # PPC Web: thêm mỗi tuần 1 sheet 'Cham cong T<tuần>' (tab Chấm công + lịch trực đã chốt)
        problems += cham_cong(wb, weeks)

    # ==================== 3. XUẤT FILE EXCEL ====================
    out_file_path = save_output_file(
        wb.save, os.path.join(get_output_dir(), f"Bao_Cao_KPI_Thang_{target_month:02d}_{target_year}.xlsx"),
        lambda m: log_callback(f"[KPI] {m}"))

    log_callback(f"\n[+] TẠO BÁO CÁO KPI XONG: {out_file_path}")
    if problems:
        log_callback(f"[KPI] ⚠ Có {len(problems)} mục cần kiểm tra tay (đã ghi chú ⚠ vào ô tương ứng trong Excel):")
        for p in problems:
            log_callback(f"   • {p}")
    return len(problems)
