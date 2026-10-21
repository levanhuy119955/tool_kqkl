"""
Xuất Excel kết quả Task 7 / 7.1 theo cấu hình chấm (thiết kế: THIET_KE_BO_CHAM.md mục 3.6, 3.8).
  - Sheet 'Chi tiết cuộc gọi': Acc | Link log | Bóc băng | <cột tự thêm của task> | <cột hệ thống đang bật>
  - Sheet 'Tổng hợp': thông tin lần chạy, theo NV, theo cột đánh giá, theo cột phân loại
  - Sheet 'Cần xem lại': lỗi nghiêm trọng / chưa đủ căn cứ / điểm thấp / AI lỗi
Dùng chung cho lúc chạy task (lưu đệm sau mỗi log) và lúc xuất lại từ Lịch sử chấm.
"""
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side

import cau_hinh_cham as ch

MAIN_SHEET, SUMMARY_SHEET, REVIEW_SHEET = "Chi tiết cuộc gọi", "Tổng hợp", "Cần xem lại"
FAIL_TEXT = "⚠ AI LỖI – CHƯA ĐÁNH GIÁ"

_THIN = Side(style="thin", color="000000")
BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)
HEAD_FILL = PatternFill(start_color="FFFF00", end_color="FFFF00", fill_type="solid")
HEAD_FONT = Font(name="Arial", size=11, bold=True)
BODY_FONT = Font(name="Times New Roman", size=11)
LINK_FONT = Font(name="Times New Roman", size=11, color="0563C1", underline="single")
FAIL_FILL = PatternFill(start_color="FDE2E1", end_color="FDE2E1", fill_type="solid")
TOTAL_FILL = PatternFill(start_color="DDEBF7", end_color="DDEBF7", fill_type="solid")


def _fill(hex_color):
    return PatternFill(start_color=hex_color, end_color=hex_color, fill_type="solid")


VERDICT_FILLS = {ch.DAT: _fill("C6EFCE"), ch.KHONG_DAT: _fill("FFC7CE"), ch.KHONG_PS: _fill("EDEDED"), ch.CHUA_DU: _fill("FFEB9C")}
GRADE_COLORS = ["C6EFCE", "E2F0D9", "FFF2CC", "FCE4D6", "F8CBAD"]
SERIOUS_FILL = _fill("F4B6B6")


def _clean(v):
    """Bỏ ký tự openpyxl không cho ghi, cắt theo giới hạn ô Excel"""
    return ILLEGAL_CHARACTERS_RE.sub("", v)[:32000] if isinstance(v, str) else v


def _grade_fill(cfg, grade):
    if not grade:
        return None
    if grade.startswith("KHÔNG ĐẠT - "):
        return SERIOUS_FILL
    names = [n for _, n in cfg.get("thang") or ch.DEFAULT_SCALE]
    if grade not in names:
        return None
    # Bậc cao nhất xanh, bậc thấp nhất (mốc 0) luôn đỏ nhạt; các bậc giữa vàng / cam theo thứ tự
    idx = names.index(grade)
    if idx == len(names) - 1:
        return _fill(GRADE_COLORS[-1])
    return _fill(GRADE_COLORS[min(idx, len(GRADE_COLORS) - 2)])


def output_columns(cfg: dict, task: str) -> list:
    """[(khóa, tiêu đề, độ rộng)] theo đúng thứ tự cột trong sheet chính"""
    cols = [("acc", "Acc", 14), ("link", "Link Log / Tên file", 36)]
    # Chiều gọi: cột ngắn, đặt cạnh Acc cho dễ lọc (các cột hệ thống khác nằm cuối bảng)
    if ch.sys_on(cfg, task, "chieu_goi"):
        cols.append((("sys", "chieu_goi"), "Chiều gọi", 11))
    cols.append(("transcript", "Bóc băng hội thoại (mốc thời gian ước tính)", 60))
    cols += [(("col", c["id"]), c["ten"], 40 if c["kieu"] != "phan_loai" else 22) for c in ch.task_columns(cfg, task)]
    widths = {"nkxl": 42, "link_ccs": 36, "diem": 9, "xep_loai": 18, "loi_tru": 30, "ket_luan": 42}
    cols += [(("sys", k), lab, widths[k]) for k, lab in ch.SYS_COLS if k != "chieu_goi" and ch.sys_on(cfg, task, k)]
    return cols


def _write_main(ws, cfg, task, rows):
    cols = output_columns(cfg, task)
    for j, (_, title, width) in enumerate(cols, start=1):
        cell = ws.cell(row=1, column=j, value=_clean(title))
        cell.fill, cell.font, cell.border = HEAD_FILL, HEAD_FONT, BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[cell.column_letter].width = width
    ws.freeze_panes = "A2"
    keys = [k for k, _, _ in cols]
    # Dòng AI lỗi: ghi lý do vào Kết luận chung (nếu bật), không thì vào cột tự thêm đầu tiên, không thì cột Bóc băng
    fail_key = ("sys", "ket_luan") if ("sys", "ket_luan") in keys else next(
        (k for k in keys if isinstance(k, tuple) and k[0] == "col"), "transcript")
    for i, row in enumerate(rows, start=2):
        failed = row.get("status") == "AI_FAIL"
        for j, key in enumerate(keys, start=1):
            fill = None
            if key == "acc":
                value = row.get("acc", "")
            elif key == "link":
                value = row.get("url", "")
            elif key == "transcript":
                value = row.get("transcript", "")
            elif key[0] == "col":
                r = (row.get("cols") or {}).get(key[1]) or {}
                value = r.get("text", "")
                fill = VERDICT_FILLS.get(r.get("ket_luan"))
            else:
                k = key[1]
                if k == "chieu_goi":
                    value = row.get("direction", "") or "Không rõ"
                elif k == "nkxl":
                    value = row.get("nkxl", "")
                elif k == "link_ccs":
                    value = row.get("ccs_link", "")
                elif k == "diem":
                    value = row.get("score")
                elif k == "xep_loai":
                    value = row.get("grade", "")
                    fill = _grade_fill(cfg, value)
                elif k == "loi_tru":
                    value = ch.errors_text(row)
                else:
                    value = row.get("ket_luan", "")
            if failed and key == fail_key:
                value = f"{FAIL_TEXT}\nLý do: {row.get('reason', '')}\nCần nghe file ghi âm và chấm thủ công."
            cell = ws.cell(row=i, column=j, value=_clean(value))
            cell.border = BORDER
            is_link = key in ("link", ("sys", "link_ccs")) and isinstance(value, str) and value.startswith("http")
            if is_link:
                cell.hyperlink = value
            cell.font = LINK_FONT if is_link else (Font(name="Times New Roman", size=11, bold=True)
                                                   if key in (("sys", "diem"), ("sys", "xep_loai")) else BODY_FONT)
            center = key in ("acc", ("sys", "diem"), ("sys", "xep_loai"), ("sys", "chieu_goi"))
            cell.alignment = Alignment(horizontal="center" if center else "left", vertical="top", wrap_text=True)
            if failed:
                cell.fill = FAIL_FILL
            elif fill:
                cell.fill = fill
    last_col = ws.cell(row=1, column=len(cols)).column_letter
    ws.auto_filter.ref = f"A1:{last_col}{max(1, len(rows) + 1)}"


def _row(ws, values, bold=False, fill=None, fills=None, wrap_last=True):
    # Lọc ký tự openpyxl không cho ghi (vd ký tự điều khiển trong dẫn chứng / lỗi AI) - không thì cả file Excel lỗi
    values = [_clean(v) for v in values]
    ws.append(values)
    r = ws.max_row
    for c in range(1, len(values) + 1):
        cell = ws.cell(row=r, column=c)
        cell.border = BORDER
        cell.font = HEAD_FONT if bold else BODY_FONT
        cell.alignment = Alignment(horizontal="left" if c == 1 or (wrap_last and c == len(values)) else "center",
                                   vertical="top", wrap_text=True)
        if fill:
            cell.fill = fill
        if fills and fills.get(c):
            cell.fill = fills[c]


def _title(ws, text):
    ws.append([_clean(text)])
    ws.cell(row=ws.max_row, column=1).font = Font(name="Arial", size=12, bold=True, color="1F4E79")


def _rate_fill(ok, total):
    if not total:
        return None
    rate = ok / total
    return _fill("C6EFCE") if rate >= 0.9 else _fill("FFEB9C") if rate >= 0.7 else _fill("FFC7CE")


def _write_summary(ws, cfg, task, rows, meta):
    ok_rows = [r for r in rows if r.get("status") == "OK"]
    eval_cols = [c for c in ch.task_columns(cfg, task) if c["kieu"] == "danh_gia"]
    class_cols = [c for c in ch.task_columns(cfg, task) if c["kieu"] == "phan_loai"]
    scoring = ch.has_scoring(cfg, task)
    grades = [n for _, n in cfg.get("thang") or ch.DEFAULT_SCALE]

    # 1. Thông tin lần chạy
    _title(ws, "1. THÔNG TIN LẦN CHẠY")
    info = [("Cấu hình chấm", f"{cfg.get('ten', '')} (phiên bản {cfg.get('phien_ban', '')})"),
            ("Task", ch.TASK_LABEL.get(task, task)), ("Kỳ chấm", meta.get("period", "")),
            ("Thời điểm chạy", meta.get("started_at", "")), ("Mô hình AI", meta.get("model", "")),
            ("Tổng số log", len(rows)), ("Log AI lỗi (chấm tay)", sum(1 for r in rows if r.get("status") == "AI_FAIL"))]
    if meta.get("cost_vnd"):
        info.append(("Chi phí AI ước tính", f"~{meta['cost_vnd']:,.0f} đ".replace(",", ".")))
    for k, v in info:
        _row(ws, [k, v], wrap_last=True)
    ws.append([])

    # 2. Theo nhân viên
    _title(ws, "2. THEO NHÂN VIÊN")
    head = ["Nhân viên", "Số log", "Chấm tay"]
    if scoring:
        head += ["Điểm TB", "Thấp nhất", "Cao nhất"] + grades + ["Lỗi nghiêm trọng"]
    head += [c["ten"] for c in eval_cols] + ["Lỗi hay gặp"]
    _row(ws, head, bold=True, fill=HEAD_FILL)

    def _stats(rs, label, total=False):
        okr = [r for r in rs if r.get("status") == "OK"]
        vals = [label, len(okr), sum(1 for r in rs if r.get("status") == "AI_FAIL")]
        fills = {}
        if scoring:
            scores = [r["score"] for r in okr if r.get("score") is not None]
            vals += [round(sum(scores) / len(scores), 1) if scores else "", min(scores) if scores else "",
                     max(scores) if scores else ""]
            vals += [sum(1 for r in okr if r.get("grade") == g) for g in grades]
            vals.append(sum(1 for r in okr if r.get("serious")))
        for c in eval_cols:
            verdicts = [((r.get("cols") or {}).get(c["id"]) or {}).get("ket_luan") for r in okr]
            n_ok, n_bad = verdicts.count(ch.DAT), verdicts.count(ch.KHONG_DAT)
            vals.append(f"{n_ok}/{n_ok + n_bad}" if n_ok + n_bad else "-")
            fills[len(vals)] = _rate_fill(n_ok, n_ok + n_bad)
        counts = {}
        for r in okr:
            for e in r.get("errors") or []:
                counts[e["ten"]] = counts.get(e["ten"], 0) + 1
        vals.append("\n".join(f"{k} ({v})" for k, v in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:3]))
        _row(ws, vals, bold=total, fill=TOTAL_FILL if total else None, fills=None if total else fills)

    by_acc = {}
    for r in rows:
        by_acc.setdefault(r.get("acc", ""), []).append(r)
    for acc in sorted(by_acc, key=lambda a: str(a).lower()):
        _stats(by_acc[acc], acc)
    _stats(rows, "TOÀN PHÒNG", total=True)
    ws.append([])

    # 3. Theo cột đánh giá
    if eval_cols:
        _title(ws, "3. THEO CỘT ĐÁNH GIÁ  (Tỷ lệ đạt = ĐẠT / (ĐẠT + KHÔNG ĐẠT), không tính KHÔNG PHÁT SINH và CHƯA ĐỦ CĂN CỨ)")
        _row(ws, ["Cột", "Điểm trừ", ch.DAT, ch.KHONG_DAT, ch.KHONG_PS, ch.CHUA_DU, "Tỷ lệ đạt", "NV mắc lỗi"],
             bold=True, fill=HEAD_FILL)
        for c in eval_cols:
            verdicts, bad_accs = [], []
            for r in ok_rows:
                v = ((r.get("cols") or {}).get(c["id"]) or {}).get("ket_luan")
                verdicts.append(v)
                if v == ch.KHONG_DAT:
                    bad_accs.append(r.get("acc", ""))
            n_ok, n_bad = verdicts.count(ch.DAT), verdicts.count(ch.KHONG_DAT)
            names = ", ".join(f"{a} ({bad_accs.count(a)})" for a in sorted(set(bad_accs), key=lambda x: str(x).lower()))
            _row(ws, [c["ten"] + (" ⚠ nghiêm trọng" if c.get("nghiem_trong") else ""),
                      f"-{c['diem_tru']}" if c.get("diem_tru") else "", n_ok, n_bad, verdicts.count(ch.KHONG_PS),
                      verdicts.count(ch.CHUA_DU), f"{n_ok * 100 // (n_ok + n_bad)}%" if n_ok + n_bad else "-", names],
                 fills={7: _rate_fill(n_ok, n_ok + n_bad)})
        ws.append([])

    # 4. Theo cột phân loại
    if class_cols:
        _title(ws, "4. THEO CỘT PHÂN LOẠI")
        for c in class_cols:
            counts = {}
            for r in ok_rows:
                v = ((r.get("cols") or {}).get(c["id"]) or {}).get("gia_tri") or ch.CHUA_DU
                counts[v] = counts.get(v, 0) + 1
            _row(ws, [c["ten"], "Số cuộc", "%"], bold=True, fill=HEAD_FILL, wrap_last=False)
            total = sum(counts.values())
            for v, n in sorted(counts.items(), key=lambda x: -x[1]):
                _row(ws, [v, n, f"{n * 100 // total}%" if total else ""], wrap_last=False)
            ws.append([])

    for col, w in zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", [24, 12, 12, 11, 11, 11] + [13] * 20):
        ws.column_dimensions[col].width = w


def review_reasons(cfg: dict, row: dict) -> list:
    """Lý do 1 cuộc cần quản lý nghe lại (rỗng = không cần)"""
    if row.get("status") == "AI_FAIL":
        return [f"AI lỗi - cần chấm tay: {row.get('reason', '')}"]
    out = []
    if row.get("serious"):
        c = next((c for c in cfg.get("cot") or [] if c["ten"] == row["serious"]), None)
        r = ((row.get("cols") or {}).get(c["id"]) or {}) if c else {}
        ev = r.get("dan_chung") or []
        proof = f" - [{ev[0][0]}] {ev[0][1]}" if ev else ""
        out.append(f"Lỗi nghiêm trọng: {row['serious']}{proof}")
    unsure = [c["ten"] for c in cfg.get("cot") or []
              if ((row.get("cols") or {}).get(c["id"]) or {}).get("ket_luan") == ch.CHUA_DU]
    if unsure:
        out.append("Chưa đủ căn cứ: " + ", ".join(unsure))
    limit = ch.low_score_limit(cfg)
    if row.get("score") is not None and limit is not None and row["score"] < limit and not row.get("serious"):
        out.append(f"Điểm thấp: {row['score']}/100 ({row.get('grade', '')})")
    return out


def _write_review(ws, cfg, task, rows):
    head = ["Nhân viên", "Link Log / Tên file", "Điểm", "Xếp loại", "Lý do", "Link hồ sơ CCS"]
    _row(ws, head, bold=True, fill=HEAD_FILL, wrap_last=False)
    n = 0
    for r in rows:
        reasons = review_reasons(cfg, r)
        if not reasons:
            continue
        n += 1
        _row(ws, [r.get("acc", ""), r.get("url", ""), r.get("score") if r.get("score") is not None else "",
                  r.get("grade", ""), "\n".join(reasons), r.get("ccs_link", "")], wrap_last=False,
             fill=FAIL_FILL if r.get("status") == "AI_FAIL" else None)
        for col in (2, 6):
            cell = ws.cell(row=ws.max_row, column=col)
            if isinstance(cell.value, str) and cell.value.startswith("http"):
                cell.hyperlink, cell.font = cell.value, LINK_FONT
    if not n:
        ws.append(["Không có cuộc nào cần xem lại."])
    for col, w in zip("ABCDEF", (16, 40, 8, 20, 60, 36)):
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "A2"


def build_workbook(cfg: dict, task: str, rows: list, meta: dict = None) -> Workbook:
    """Tạo file Excel kết quả (chưa lưu) - người gọi lưu bằng app_config.save_output_file(wb.save, path)"""
    cfg = ch.normalize(ch.snapshot_for_task(cfg, task))     # bản chụp cũ trong Lịch sử -> đúng cột như lúc chạy
    wb = Workbook()
    ws = wb.active
    ws.title = MAIN_SHEET
    _write_main(ws, cfg, task, rows)
    _write_summary(wb.create_sheet(SUMMARY_SHEET), cfg, task, rows, meta or {})
    _write_review(wb.create_sheet(REVIEW_SHEET), cfg, task, rows)
    return wb
