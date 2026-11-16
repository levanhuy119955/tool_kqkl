"""Nhập 1 lần các tab 'Tuần WWYYYY' của Google Sheet 'Chấm công' vào tab Chấm công của trang /lich-truc.
Máy chủ web tự gọi import_all() lần đầu mở tab (web/sheet_import.py); chạy tay trên máy chủ, trong thư mục tool_kqkl:
    python tools/import_cham_cong_sheet.py --group 1 --dry-run
    python tools/import_cham_cong_sheet.py --group 1 [--overwrite] [--file Cham_cong.xlsx]
Ghi chú (comment) ở ô giờ làm thêm / care chat được gom thành ghi chú của dòng: 'Thứ 6: trực KD 12/9; ...'.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

SHEET_ID = "1oIOHmGemFuvQfRMFh4CsGLSlJZWCSOWn5gwLKn-U8Zw"
ALIASES = {"giangntld": "GiangNTLb"}        # tên gõ sai trên Sheet -> tên đúng (cùng 1 NV – anh HuyLV 16/11)


def _text(v) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        try:
            v = float(str(v).strip().replace(",", "."))
        except (TypeError, ValueError):
            return None
    v = round(float(v) * 4) / 4
    return int(v) if v.is_integer() else v


def parse_week(ws, key) -> dict:
    """1 tab tuần -> bản ghi tuần (web/cham_cong_store.py)"""
    from web import cham_cong_store as cc

    week = cc.empty_week(key)
    staff, groups = [], {}

    def add(acc, group=""):
        acc = _text(acc)
        acc = ALIASES.get(acc.lower(), acc)
        if not re.fullmatch(r"[\w.\-]{2,40}", acc):
            return None
        hit = next((s for s in staff if s.lower() == acc.lower()), None)
        if not hit:
            staff.append(acc)
            hit = acc
        if group and not groups.get(hit):
            groups[hit] = _text(group)
        return hit

    rows = list(ws.iter_rows(min_row=1, max_row=min(ws.max_row, 200), max_col=min(ws.max_column, 30)))
    # 1. Chấm công: dòng 4.. tới dòng trống / tiêu đề kế tiếp; C..N = T6 S/C ... T5 S/C (đúng thứ tự cc.ATT_COLS)
    r = 3
    while r < len(rows) and _text(rows[r][1].value) and _text(rows[r][0].value).upper() != "STT":
        acc = add(rows[r][1].value)
        if acc:
            for j, col in enumerate(cc.ATT_COLS):
                v = _num(rows[r][2 + j].value) if 2 + j < len(rows[r]) else None
                if v in (0, 1):
                    week["cells"]["att"].setdefault(acc, {})[col] = v
        r += 1
    # Lịch làm thêm 17h: dòng 3 có 'Thứ 2'..'Thứ 6', tên ở các dòng dưới
    rota_cols = {c: d for c, cell in enumerate(rows[2]) for d, label in cc.ROTA_DAYS if _text(cell.value) == label} if len(rows) > 2 else {}
    for c, d in rota_cols.items():
        names = [_text(rows[i][c].value) for i in range(3, min(len(rows), 12)) if _text(rows[i][c].value)]
        if names:
            week["rota"][d] = ", ".join(names)
    # 2 + 3. Giờ làm thêm, care chat: dòng tiêu đề 'STT | ACC | Nhóm | Thứ 6 ...'
    labels = {l: k for k, l in cc.OT_LABELS.items()}
    section = "ot"
    for i, row in enumerate(rows):
        if _text(row[0].value).lower() == "giờ care chat":
            section = "chat"
        if not (_text(row[1].value).upper() == "ACC" and _text(row[2].value) == "Nhóm"):
            continue
        cols = {c: _text(cell.value) for c, cell in enumerate(row) if _text(cell.value)}
        for rr in rows[i + 1:]:
            if not _text(rr[1].value):
                break
            acc = add(rr[1].value, rr[2].value)
            if not acc:
                continue
            notes = []
            for c, head in cols.items():
                cell = rr[c] if c < len(rr) else None
                if cell is None:
                    continue
                key_col = labels.get(head)
                if key_col and (section == "ot" or key_col in cc.DAY_KEYS):
                    v = _num(cell.value)
                    if v:
                        week["cells"][section].setdefault(acc, {})[key_col] = v
                    if cell.comment and _text(cell.comment.text):
                        notes.append(f"{head}: {_text(cell.comment.text)}")
                elif section == "ot" and head == "Số lỗi":
                    v = _num(cell.value)
                    if v:
                        week["cells"]["err"].setdefault(acc, {})["n"] = int(v)
                elif section == "ot" and head == "Lý do" and _text(cell.value):
                    week["notes"]["err"][acc] = _text(cell.value)[:cc.NOTE_MAX]
            if notes:
                week["notes"][section][acc] = "; ".join(notes)[:cc.NOTE_MAX]
        section = "chat" if section == "ot" else section
    week["staff"] = [{"acc": a, "group": groups.get(a, "")} for a in staff]
    return week


def parse_workbook(wb) -> dict:
    out = {}
    for ws in wb.worksheets:
        m = re.fullmatch(r"Tuần\s*(\d{1,2})(\d{4})", ws.title.strip())
        if m:
            key = f"{m.group(2)}-W{int(m.group(1)):02d}"
            out[key] = parse_week(ws, key)
    return out


def import_all(group, file=None, overwrite=False, dry_run=False, log=print):
    """-> (số tuần đã ghi, số tuần đọc được)"""
    import warnings
    from io import BytesIO

    import requests
    from openpyxl import load_workbook

    from web import cham_cong_store as cc

    if file:
        content = Path(file).read_bytes()
    else:
        res = requests.get(f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=xlsx", timeout=120)
        if res.status_code != 200 or res.content[:2] != b"PK":
            raise RuntimeError(f"Không tải được Google Sheet Chấm công (HTTP {res.status_code}) – link còn chia sẻ không?")
        content = res.content
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb = load_workbook(BytesIO(content))
    weeks = parse_workbook(wb)
    log(f"Đọc được {len(weeks)} tuần.")
    added = 0
    for key in sorted(weeks):
        w = weeks[key]
        if dry_run:
            ot = sum(cc.ot_total(w, s["acc"]) for s in w["staff"])
            log(f"  {cc.week_title(key)}: {len(w['staff'])} NV, {sum(cc.att_total(w, s['acc']) for s in w['staff']):g} buổi công, "
                f"{ot:g} giờ làm thêm")
        elif cc.import_week(group, key, w, overwrite):
            added += 1
    return added, len(weeks)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--group", type=int, required=True)
    ap.add_argument("--file")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--overwrite", action="store_true")
    args = ap.parse_args()
    added, total = import_all(args.group, args.file, args.overwrite, args.dry_run)
    if not args.dry_run:
        print(f"Đã ghi {added}/{total} tuần (tuần đã có trên web thì bỏ qua).")


if __name__ == "__main__":
    main()
