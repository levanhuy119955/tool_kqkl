"""Tính toán cho 'Tự động cấu hình trực' (thiết kế THIET_KE_TU_DONG_TRUC_CUOI_TUAN.md) – không thao tác trình duyệt ở đây.

- Buổi Thứ 7 / Chủ nhật (Sáng / Chiều) theo lịch ĐÃ CHỐT của Xếp lịch: ai được phân Nghe -> SML cần có trong hàng đợi;
  NV Phòng 1 làm buổi đó mà không Nghe -> gỡ (KHÔNG đụng SML phòng khác).
- Ca kéo dài theo lịch trực CCS của ngày: ca kết thúc sau giờ tổng đài bình thường của thứ đó -> nới giờ nhóm giờ +
  thêm SML những người trực ca đó (cả Phòng 2) vào hàng đợi; sáng hôm sau trả lại như cũ.
"""

import datetime

import pbx

SESSIONS = {"sang": ("Sáng", ("early", "am")), "chieu": ("Chiều", ("pm", "ca4"))}
DAY_KIND = {5: "sat", 6: "sun"}


def _hm(minutes) -> str:
    minutes = max(0, min(int(minutes), 23 * 60 + 59))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _minutes(t) -> int:
    if isinstance(t, datetime.time):
        return t.hour * 60 + t.minute + (1 if t == datetime.time.max else 0)
    hh, mm = str(t).split(":")
    return int(hh) * 60 + int(mm)


def staff_index(staff_master) -> dict:
    """acc_lower -> người (bảng Nhân sự)"""
    return {str(p.get("acc", "")).lower(): p for p in staff_master or [] if p.get("acc")}


def session_plan(roster_cfg, draft_cells, work, day: datetime.date, staff_master) -> dict:
    """{'sang' / 'chieu': {label, start 'HH:MM', shifts:[ids], people:[acc], nghe:[acc], not_nghe_p1:[acc],
    pm_rows:[{row, dist, accs}]}} cho 1 ngày Thứ 7 / CN của lịch đã chốt. Ngày thường -> {}"""
    import task_xep_lich as xl

    kind = DAY_KIND.get(day.weekday())
    if not kind:
        return {}
    iso = day.isoformat()
    people = staff_index(staff_master)
    out = {}
    for key, (label, kinds) in SESSIONS.items():
        shifts = [s for s in roster_cfg.get("shifts", []) if s.get("days") == kind and s.get("kind") in kinds]
        accs, nghe, starts, pm_rows = [], [], [], []
        for s in shifts:
            cell = draft_cells.get((iso, s["id"])) or []
            if not cell:
                continue
            hours = xl.shift_hours(s)
            if hours:
                starts.append(hours[0])
            row_nghe = []
            for acc in cell:
                if acc.lower() not in {a.lower() for a in accs}:
                    accs.append(acc)
                primary = xl._work_of(work or {}, roster_cfg, acc, iso, s["id"])["primary"]
                if primary == "nghe":
                    row_nghe.append(acc)
                    if acc.lower() not in {a.lower() for a in nghe}:
                        nghe.append(acc)
            if key == "chieu" and s.get("kind") == "pm" and s.get("ccs_row") and row_nghe:
                pm_rows.append({"row": s["ccs_row"], "dist": s.get("ccs_dist") or "", "accs": row_nghe, "shift": s["name"]})
        if not accs:
            continue
        nghe_low = {a.lower() for a in nghe}
        not_nghe_p1 = [a for a in accs if a.lower() not in nghe_low and (people.get(a.lower()) or {}).get("dept", "p1") == "p1"]
        out[key] = {"label": label, "start": _hm(min(starts)) if starts else "", "shifts": [s["id"] for s in shifts],
                    "people": accs, "nghe": nghe, "not_nghe_p1": not_nghe_p1, "pm_rows": pm_rows}
    return out


def queue_target(current: list, add_smls: list, remove_smls: list, p1_smls: set, mode="add", nghe_smls=None) -> list:
    """Danh sách SML mới của 1 hàng đợi. mode 'add': thêm + gỡ remove_smls (chỉ SML Phòng 1).
    mode 'overwrite': phần Phòng 1 = đúng nghe_smls (gỡ mọi SML Phòng 1 khác), SML phòng khác giữ nguyên."""
    if mode == "overwrite":
        keep = [s for s in current if s not in p1_smls]
        wanted = list(dict.fromkeys(list(nghe_smls or add_smls)))
        return keep + [s for s in wanted if s not in keep]
    remove = {s for s in remove_smls if s in p1_smls}
    out = [s for s in current if s not in remove]
    out += [s for s in dict.fromkeys(add_smls) if s not in out]
    return out


def smls_of(accs, staff_master) -> list:
    people = staff_index(staff_master)
    out = []
    for acc in accs:
        sml = str((people.get(acc.lower()) or {}).get("sml") or "").strip()
        if sml and sml not in out:
            out.append(sml)
    return out


def extended_shifts(ccs_roster: list, normal_rows: dict, day: datetime.date, staff_master) -> list:
    """Ca trong lịch trực CCS kết thúc SAU giờ tổng đài bình thường của thứ đó.
    -> [{label, start 'HH:MM', end 'HH:MM', accs, p1:[acc], p2:[acc], row_id, normal_finish}]"""
    people = staff_index(staff_master)
    weekday = day.weekday()
    row_id = next((rid for rid, row in (normal_rows or {}).items() if pbx.row_covers(row, weekday)), None)
    if row_id is None:
        return []
    normal_finish = _minutes(pbx.row_time(normal_rows[row_id], "finish"))
    out = []
    for r in ccs_roster or []:
        end = _minutes(r["end"])
        # Giờ tổng đài 20:59 = tới trước 21:00 -> ca hết lúc 21:00 vẫn nằm trong giờ bình thường
        if end <= normal_finish + 1 or not r.get("accs"):
            continue
        p1 = [a for a in r["accs"] if (people.get(a.lower()) or {}).get("dept") == "p1"]
        p2 = [a for a in r["accs"] if (people.get(a.lower()) or {}).get("dept") == "p2"]
        if not p1 and not p2:
            continue                        # không có NV của cả 2 phòng -> không xử lý
        out.append({"label": r["label"], "start": _hm(_minutes(r["start"])), "end": _hm(end), "accs": list(r["accs"]),
                    "p1": p1, "p2": p2, "row_id": row_id, "normal_finish": _hm(normal_finish)})
    return out


WEEKDAY_NAMES = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")


def explain_extended(ccs_roster: list, normal_rows: dict, day: datetime.date, staff_master=None) -> list:
    """Các dòng log giải thích vì sao ngày 'day' có / không có ca kéo dài (giờ tổng đài bình thường vs các ca CCS)"""
    name = WEEKDAY_NAMES[day.weekday()]
    row = next((r for r in (normal_rows or {}).values() if pbx.row_covers(r, day.weekday())), None)
    if row is None:
        return [f"Giờ tổng đài bình thường: chưa có dòng nhóm giờ cho {name} (tab Cấu hình → Tổng đài) – không xét được."]
    finish = pbx.row_time(row, "finish")
    lines = [f"Giờ tổng đài bình thường {name}: {pbx.row_time(row, 'start')}–{finish}."]
    shifts = [r for r in ccs_roster or [] if r.get("accs")]
    if not shifts:
        return lines + ["Lịch trực CCS ngày này không có ca nào có người."]
    people = staff_index(staff_master)
    for r in sorted(shifts, key=lambda x: _minutes(x["end"])):
        end = _minutes(r["end"])
        over = end > _minutes(finish) + 1
        known = [a for a in r["accs"] if (people.get(a.lower()) or {}).get("dept") in ("p1", "p2")]
        if not over:
            tail = " → trong giờ tổng đài"
        elif known:
            tail = " → KÉO DÀI quá giờ tổng đài → sẽ nới giờ + thêm SML"
        else:
            tail = (" → KÉO DÀI nhưng KHÔNG xử lý: không ai trong ca có ở bảng Nhân sự (Phòng 1 / Phòng 2) "
                    "– nếu cần, thêm họ vào Nhân sự (tab Cấu hình, mục dùng chung) kèm SML")
        lines.append(f"   • {r['label']} {_hm(_minutes(r['start']))}–{_hm(end)}: {', '.join(r['accs'])}{tail}")
    return lines


def event_time(start_hm: str, minutes_before: int) -> str:
    return _hm(_minutes(start_hm) - int(minutes_before))
