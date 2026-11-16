"""Nhập 1 lần bảng nhân sự cũ từ Google Sheet 'TH NS PHONG 1' (tab Sheet1) vào tab Tổng hợp NS Phòng 1 của trang /lich-truc.

Chạy trên MÁY CHỦ web (để ghi đúng C:\\ProgramData\\PPC_Web), trong thư mục tool_kqkl:
    python tools/import_ns_sheet.py --group 1 --dry-run     (xem trước, không ghi)
    python tools/import_ns_sheet.py --group 1               (ghi 365 ngày gần nhất; ngày đã có trên web thì bỏ qua)
    python tools/import_ns_sheet.py --group 1 --days 730 --overwrite
Ghi chú kiểu 'PhuLV, LongLQc nghỉ' / 'TuanTT nghỉ chiều' / '... tăng cường KD' được tách thành người nghỉ / tăng cường KD;
phần còn lại giữ nguyên ở ô ghi chú của dòng đó.
"""
import argparse
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SHEET_ID = "1F4dUuo0fWljYC2KijfQnm6MwOTCCfAYt"


def to_num(v):
    if isinstance(v, bool) or v in (None, ""):
        return 0
    try:
        x = float(str(v).strip().replace(",", ".")) if not isinstance(v, (int, float)) else float(v)
    except ValueError:
        return 0
    x = round(x * 2) / 2
    return int(x) if x.is_integer() else x


def parse_sheet(ws, since):
    """-> {ngày ISO: rec} các ngày >= since. Mỗi ngày: ô A có ngày, các dòng nhóm ở cột B tới dòng 'Tổng NS'"""
    from web import ns_store as st

    labels = {label.lower(): g for g, label in st.GROUPS}
    out, day, rec, notes = {}, None, None, []

    def finish():
        if day and rec and day >= since:
            off, kd = [], []
            for g, text in notes:
                o, k, rest = st.parse_notes(text)
                off += [x for x in o if x["acc"].lower() not in {y["acc"].lower() for y in off}]
                kd += [x for x in k if x.lower() not in {y.lower() for y in kd}]
                if g:
                    rec["rows"][g]["note"] = rest[:st.NOTE_MAX]
            out[day.isoformat()] = {**rec, "off": off, "kd": kd}

    for row in ws.iter_rows(min_row=2, max_col=9, values_only=True):
        a, b = row[0], str(row[1] or "").strip()
        if isinstance(a, (datetime.date, datetime.datetime)):
            finish()
            day = a.date() if isinstance(a, datetime.datetime) else a
            rec, notes = {"rows": st.empty_rows()}, []
        if rec is None:
            continue
        g = labels.get(b.lower())
        if g:
            for k, (c, _) in enumerate(st.COLS):
                rec["rows"][g][c] = to_num(row[2 + k])
        if str(row[8] or "").strip():
            notes.append((g, str(row[8]).strip()))      # ghi chú dòng Tổng NS (g = None): chỉ lấy người nghỉ / KD
    finish()
    return out


def import_all(group, days=365, file=None, overwrite=False, dry_run=False, log=print):
    """-> (số ngày đã ghi, số ngày đọc được). Máy chủ web cũng gọi hàm này (tự nhập lần đầu mở tab)"""
    import warnings
    from io import BytesIO

    import requests
    from openpyxl import load_workbook

    from web import ns_store as st

    if file:
        content = Path(file).read_bytes()
    else:
        res = requests.get(f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx", timeout=120)
        if res.status_code != 200 or res.content[:2] != b"PK":
            raise RuntimeError(f"Không tải được Google Sheet (HTTP {res.status_code}) – link còn chia sẻ công khai?")
        content = res.content
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(BytesIO(content), data_only=True)
    ws = wb["Sheet1"] if "Sheet1" in wb.sheetnames else wb.worksheets[0]
    since = datetime.date.today() - datetime.timedelta(days=days)
    data = parse_sheet(ws, since)
    log(f"Đọc được {len(data)} ngày từ {since:%d/%m/%Y}.")
    added = 0
    for iso in sorted(data):
        rec = data[iso]
        tot = st.col_totals(rec)
        line = (f"{iso}: đi làm {st._fmt(tot['di_lam'])}, nghỉ {st._fmt(tot['nghi'])}, Tổng NS {st._fmt(tot['total'])}"
                + (f" | {st.summary_note(rec)}" if st.summary_note(rec) else ""))
        if dry_run:
            log("  " + line)
        elif st.import_record(group, iso, rec, overwrite=overwrite):
            added += 1
    return added, len(data)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group", type=int, required=True, help="Mã nhóm (trang /lich-truc/<mã>), Phòng 1 = 1")
    ap.add_argument("--days", type=int, default=365, help="Nhập bao nhiêu ngày gần nhất (mặc định 365)")
    ap.add_argument("--file", help="Dùng file .xlsx đã tải sẵn thay vì tải từ Google")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    try:
        added, total = import_all(args.group, args.days, args.file, args.overwrite, args.dry_run)
    except RuntimeError as exc:
        sys.exit(str(exc))
    if not args.dry_run:
        print(f"Đã ghi {added} ngày (bỏ qua {total - added} ngày đã có trên web).")


if __name__ == "__main__":
    main()
