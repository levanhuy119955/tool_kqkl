"""Nhập 1 lần các khối 'SỐ LIỆU HTKH THỨ 7' cũ từ Google Sheet 'SL HTKH' vào tab Số liệu HTKH Thứ 7 của trang /lich-truc.

Chạy trên MÁY CHỦ web (để ghi đúng C:\\ProgramData\\PPC_Web), trong thư mục tool_kqkl:
    python tools/import_thu7_sheet.py --group 1 --dry-run     (xem trước, không ghi)
    python tools/import_thu7_sheet.py --group 1               (ghi; Thứ 7 đã có trên web thì bỏ qua)
    python tools/import_thu7_sheet.py --group 1 --overwrite   (ghi đè cả Thứ 7 đã có)
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

COLS = {"tổng gọi": "total", "tổng cđư": "cdu", "tổng nháy": "nhay", "tổng đư": "du",
        "nv nghe": "nv_nghe", "nv gọi": "nv_goi", "tổng xl": "xl"}


def to_int(v):
    """Ô số trên sheet -> int; trống / chữ -> None"""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(round(v))
    try:
        return int(round(float(str(v).strip().replace(",", "."))))
    except ValueError:
        return None


def block_record(ws, blk) -> dict:
    from web import thu7_store as st

    rec = st._empty()
    for s in st.SHIFTS:
        r = blk["rows"][s]
        for key, field in COLS.items():
            if key in blk["cols"]:
                rec["shifts"][s][field] = to_int(ws.cell(r, blk["cols"][key]).value)
    if blk["helper"]:
        for idx, (row, label) in enumerate(blk["helper"]["rows"]):
            s, b = ("Sáng" if idx < 2 else "Chiều"), ("Nhánh 2" if "2" in str(label) else "Nhánh 1")
            rec["helper"][s][b] = {f: to_int(ws.cell(row, blk["helper"]["cols"][k]).value)
                                   for k, f in (("tổng gọi", "total"), ("tổng cđư", "cdu"), ("tổng nháy", "nhay"), ("tổng đư", "du"))}
    rec["note"] = str(blk.get("note_text") or "").replace("\r\n", "\n").strip()
    rec["note_edited"] = True           # nhận xét cũ do người viết -> lần chạy task sau không ghi đè
    return rec


def import_all(group, overwrite=False, dry_run=False, log=print):
    """-> (số Thứ 7 đã ghi, số bỏ qua vì đã có, [lỗi]). Máy chủ web cũng gọi hàm này (tự nhập lần đầu mở tab)"""
    import task_thong_ke_thu7 as task
    from web import thu7_store

    ws = task.download_sheet(data_only=True)
    titles = [c.row for row in ws.iter_rows() for c in row if task.BLOCK_TITLE.lower() in task._norm(c.value)]
    log(f"Sheet '{ws.title}': {len(titles)} khối.")
    seen, added, skipped, failed = set(), 0, 0, []
    for row in titles:
        try:
            blk = task.locate_top_block(ws, start_row=row)
        except Exception as exc:
            failed.append(f"dòng {row}: {str(exc).splitlines()[0]}")
            continue
        day = blk["date"]
        if not day or day.weekday() != 5 or day in seen:
            failed.append(f"dòng {row}: ngày {day} không phải Thứ 7 hoặc trùng khối trên")
            continue
        seen.add(day)
        rec = block_record(ws, blk)
        sh = rec["shifts"]
        log(f"  {day:%d/%m/%Y}: Sáng {sh['Sáng']} | Chiều {sh['Chiều']}")
        if dry_run:
            continue
        if thu7_store.import_record(group, day, rec, overwrite=overwrite):
            added += 1
        else:
            skipped += 1
    return added, skipped, failed


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group", type=int, required=True, help="Mã nhóm (số trong link /lich-truc/<số>)")
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    added, skipped, failed = import_all(args.group, args.overwrite, args.dry_run)
    print(f"Xong: ghi {added}, bỏ qua (đã có) {skipped}, lỗi {len(failed)}" + (" (chạy thử, chưa ghi)" if args.dry_run else ""))
    for f in failed:
        print("  [!] " + f)


if __name__ == "__main__":
    main()
