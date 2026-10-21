import os
import re
import time
import datetime
import warnings
import pandas as pd
import requests
from io import StringIO, BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from app_config import get_output_dir, save_output_file

# File Google Sheets thống kê lỗi (chia sẻ công khai "bất kỳ ai có link đều xem được")
GOOGLE_SHEET_URL = "https://docs.google.com/spreadsheets/d/1OnBme_2zLS9VgumqCHkIrD20B2Y2ynvUclUn-TuT5Ts/edit?gid=0#gid=0"
PRODUCTS = ["CKS", "IVAN", "TVAN"]
REPORT_COLS = 5         # Vấn đề | Ngày báo lỗi | Nguyên nhân | Tần xuất | Trạng thái

_DATE_PATTERNS = [
    (re.compile(r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})"), "dmy"),     # 11/03/2025, 11-03-2025
    (re.compile(r"(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})"), "ymd"),     # 2025-03-11
    (re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2})\b"), "dmy2"),          # 11/03/25
]


def check_control(stop_event, pause_event):
    if stop_event and stop_event.is_set():
        raise InterruptedError("Người dùng đã dừng tiến trình.")
    while pause_event and not pause_event.is_set():
        if stop_event and stop_event.is_set():
            raise InterruptedError("Người dùng đã dừng tiến trình.")
        time.sleep(0.3)


def cell_dates(value) -> list:
    """Mọi ngày (date) đọc được trong 1 ô: ô kiểu ngày thật hoặc chữ dạng dd/mm/yyyy (có thể nhiều ngày)"""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    if isinstance(value, (datetime.datetime, pd.Timestamp)):
        return [value.date()]
    if isinstance(value, datetime.date):
        return [value]
    text = str(value)
    found = []
    for pattern, kind in _DATE_PATTERNS:
        for a, b, c in pattern.findall(text):
            try:
                if kind == "dmy":
                    found.append(datetime.date(int(c), int(b), int(a)))
                elif kind == "ymd":
                    found.append(datetime.date(int(a), int(b), int(c)))
                else:
                    found.append(datetime.date(2000 + int(c), int(b), int(a)))
            except ValueError:
                continue
        if found:
            break
    return found


def display_value(value):
    """Giá trị ghi ra Excel: ngày -> dd/mm/yyyy, ô trống -> ''"""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, (datetime.datetime, pd.Timestamp, datetime.date)):
        return value.strftime("%d/%m/%Y")
    return str(value).strip() if isinstance(value, str) else value


def format_excel_sheet(ws, title_text):
    """Căn chỉnh form chuẩn báo cáo: Cỡ chữ 13, tự co giãn dòng, không che chữ"""
    header_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    header_font = Font(name="Segoe UI", size=13, bold=True, color="FFFFFF")
    data_font = Font(name="Segoe UI", size=13)

    thin_border = Border(
        left=Side(style='thin', color='B0C4DE'),
        right=Side(style='thin', color='B0C4DE'),
        top=Side(style='thin', color='B0C4DE'),
        bottom=Side(style='thin', color='B0C4DE')
    )

    # Dòng 1: Tiêu đề lớn
    ws.insert_rows(1)
    ws.merge_cells("A1:E1")
    title_cell = ws["A1"]
    title_cell.value = title_text
    title_cell.font = Font(name="Segoe UI", size=16, bold=True, color="1F4E79")
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 42

    # Dòng 2: Header 5 cột chính
    ws.row_dimensions[2].height = 32
    for col_idx in range(1, 6):
        cell = ws.cell(row=2, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Định dạng các dòng dữ liệu
    for row in ws.iter_rows(min_row=3, max_row=ws.max_row, min_col=1, max_col=5):
        for idx, cell in enumerate(row, start=1):
            cell.font = data_font
            cell.border = thin_border
            if idx in (1, 3):
                cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    col_widths = {1: 65, 2: 18, 3: 50, 4: 16, 5: 16}
    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def _sheet_id(sheet_url):
    m = re.search(r'/spreadsheets/d/([a-zA-Z0-9-_]+)', sheet_url)
    return m.group(1) if m else None


def fetch_workbook(sheet_url, log_callback):
    """
    Tải NGUYÊN file Google Sheets dạng .xlsx (1 lần cho cả 3 sheet): giữ đúng giá trị từng ô,
    ô ngày giữ nguyên là ngày -> không lệch ngày/tháng và không mất ô như khi tải CSV. Lỗi -> None
    """
    sheet_id = _sheet_id(sheet_url)
    if not sheet_id:
        log_callback("[-] Link Google Sheet không hợp lệ!")
        return None
    url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx"
    try:
        res = requests.get(url, timeout=60)
        if res.status_code == 200 and res.content[:2] == b"PK":      # file .xlsx là file zip
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                return pd.ExcelFile(BytesIO(res.content), engine="openpyxl")
        log_callback(f"   [!] Không tải được file Google Sheets dạng Excel (HTTP {res.status_code}) -> thử cách tải từng sheet.")
    except Exception as e:
        log_callback(f"   [!] Lỗi tải file Google Sheets: {str(e)[:120]} -> thử cách tải từng sheet.")
    return None


def fetch_sheet_csv(sheet_url, sheet_name, log_callback):
    """Dự phòng: tải 1 sheet dạng CSV (Google tự đoán kiểu cột, ô khác kiểu có thể bị trả rỗng)"""
    sheet_id = _sheet_id(sheet_url)
    csv_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/gviz/tq?tqx=out:csv&headers=1&sheet={requests.utils.quote(sheet_name)}"
    try:
        res = requests.get(csv_url, timeout=30)
        if res.status_code == 200 and "text/csv" in res.headers.get("Content-Type", ""):
            return pd.read_csv(StringIO(res.text), dtype=str)
        log_callback(f"   [!] Không tải được Sheet {sheet_name} (HTTP {res.status_code}). Kiểm tra link còn chia sẻ quyền Xem.")
    except Exception as e:
        log_callback(f"[-] Lỗi kết nối Google Sheets: {e}")
    return None


def read_product_sheet(book, sheet_name, log_callback, sheet_url=None):
    if book is not None:
        if sheet_name not in book.sheet_names:
            log_callback(f"   [!] File Google Sheets không có sheet '{sheet_name}' (đang có: {', '.join(book.sheet_names)}).")
            return None
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return book.parse(sheet_name, dtype=object)
    log_callback("   [i] Đang dùng cách tải dự phòng (CSV) - ô ngày khác kiểu với đa số có thể bị bỏ trống.")
    return fetch_sheet_csv(sheet_url or GOOGLE_SHEET_URL, sheet_name, log_callback)


def pick_date_column(columns):
    """Ưu tiên cột 'Ngày báo lỗi', không có mới lấy cột đầu tiên có chữ 'Ngày'"""
    for c in columns:
        if "ngày báo" in c.lower():
            return c
    return next((c for c in columns if "ngày" in c.lower()), None)


def run_thong_ke_loi_thang(
    target_month=None,
    target_year=None,
    log_callback=print,
    stop_event=None,
    pause_event=None,
    sheet_url=None,
):
    """
    Lọc các dòng lỗi CKS / IVAN / TVAN có ngày báo lỗi thuộc tháng, chép sang file Excel.
    Trả về (số dòng đã xuất, số mục cần kiểm tra: sheet tải lỗi + dòng bỏ qua do không đọc được ngày).
    """
    if target_month is None or target_year is None:
        prev_month = datetime.date.today().replace(day=1) - datetime.timedelta(days=1)
        target_month, target_year = prev_month.month, prev_month.year
    target_month, target_year = int(target_month), int(target_year)

    log_callback(f"[THỐNG KÊ] Lọc dữ liệu theo yêu cầu: THÁNG {target_month:02d}/{target_year}")
    check_control(stop_event, pause_event)
    log_callback("[THỐNG KÊ] Đang tải file Google Sheets...")
    book = fetch_workbook(sheet_url or GOOGLE_SHEET_URL, log_callback)

    wb = Workbook()
    wb.remove(wb.active)
    total_rows, failed_sheets, skipped_total = 0, [], 0

    for prod_name in PRODUCTS:
        check_control(stop_event, pause_event)
        log_callback(f"\n[THỐNG KÊ] Đang xử lý Sheet: {prod_name}...")
        df = read_product_sheet(book, prod_name, log_callback, sheet_url)
        if df is None:
            failed_sheets.append(prod_name)
            continue

        df.columns = [str(c).strip() for c in df.columns]
        df = df.loc[:, [not c.startswith("Unnamed") for c in df.columns]]
        df = df.dropna(how="all")
        if len(df.columns) > REPORT_COLS:
            extra = [c for c in df.columns[REPORT_COLS:] if df[c].notna().any()]
            if extra:
                log_callback(f"   [!] Sheet có thêm cột ngoài 5 cột báo cáo, KHÔNG được chép: {', '.join(extra)}")
            df = df.iloc[:, :REPORT_COLS]

        date_col = pick_date_column(df.columns)
        if not date_col:
            log_callback(f"[-] Không tìm thấy cột ngày báo lỗi trong Sheet {prod_name} (các cột: {', '.join(df.columns)}). Bỏ qua.")
            failed_sheets.append(prod_name)
            continue

        keep, no_date = [], []
        for idx, val in df[date_col].items():
            dates = cell_dates(val)
            if not dates:
                no_date.append(idx)
            elif any(d.month == target_month and d.year == target_year for d in dates):
                keep.append(idx)
        filtered_df = df.loc[keep]
        log_callback(f"   -> Tìm thấy {len(filtered_df)} bản ghi lỗi thuộc Tháng {target_month:02d}/{target_year}.")

        if no_date:
            # Dòng có nội dung nhưng ô ngày trống / ghi không đọc được -> không biết thuộc tháng nào, báo để kiểm tra tay
            skipped_total += len(no_date)
            first_col = df.columns[0]
            samples = [str(df.at[i, first_col])[:60] for i in no_date[:3]]
            log_callback(f"   [!] {len(no_date)} dòng có ô '{date_col}' trống hoặc không đọc được ngày -> không đưa vào báo cáo. "
                         f"Ví dụ: {' | '.join(samples)}")

        if filtered_df.empty:
            continue

        ws = wb.create_sheet(title=prod_name)
        ws.append(list(filtered_df.columns))
        for row in filtered_df.itertuples(index=False):
            ws.append([display_value(v) for v in row])
        format_excel_sheet(ws, f"BẢNG THỐNG KÊ VẤN ĐỀ LỖI {prod_name} - THÁNG {target_month:02d}/{target_year}")
        total_rows += len(filtered_df)

    if len(failed_sheets) == len(PRODUCTS):
        raise RuntimeError("Không đọc được sheet nào từ Google Sheets (kiểm tra mạng / link còn chia sẻ công khai).")

    if total_rows:
        base = f"Thong ke loi phoi hop CKS_IVAN_TVAN tren cac box {target_month:02d}_{target_year}"
        out_file_path = save_output_file(wb.save, os.path.join(get_output_dir(), base + ".xlsx"), log_callback)
        log_callback(f"\n[+] XUẤT BÁO CÁO THÀNH CÔNG! ({total_rows} dòng)")
        log_callback(f"   -> Đã lưu tại: {out_file_path}")
    else:
        log_callback(f"\n[!] Không có dữ liệu lỗi nào trong Tháng {target_month:02d}/{target_year}. Không xuất file.")

    if failed_sheets:
        log_callback(f"[!] Không đọc được sheet: {', '.join(failed_sheets)}.")
    return total_rows, len(failed_sheets) + skipped_total
