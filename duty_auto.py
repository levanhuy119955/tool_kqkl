"""Tính toán cho 'Tự động cấu hình trực' (thiết kế THIET_KE_TU_DONG_TRUC_CUOI_TUAN.md) – không thao tác trình duyệt ở đây.

- Buổi Thứ 7 / Chủ nhật (Sáng / Chiều) theo lịch ĐÃ CHỐT của Xếp lịch: ai được phân Nghe -> SML cần có trong hàng đợi;
  NV Phòng 1 làm buổi đó mà không Nghe -> gỡ (KHÔNG đụng SML phòng khác).
- Ca kéo dài theo lịch trực CCS của ngày: ca kết thúc sau giờ tổng đài bình thường của thứ đó -> nới giờ nhóm giờ +
  thêm SML những người trực ca đó (cả Phòng 2) vào hàng đợi; sáng hôm sau trả lại như cũ.
"""

import datetime

import pbx

SESSIONS = {"sang": ("Sáng", ("early", "am")), "ca4": ("Ca 4", ("ca4",)), "chieu": ("Chiều", ("pm",)),
            "sau_chieu": ("Sau ca Chiều", ())}
DAY_KIND = {5: "sat", 6: "sun"}


def roster_kind(roster_cfg, draft_cells, day: datetime.date) -> str:
    """'hol' nếu lịch đã chốt ngày đó là lịch trực lễ (có người ở ca ngày lễ), không thì sat / sun / '' (Thứ 2-6)"""
    iso = day.isoformat()
    if any(s.get("days") == "hol" and draft_cells.get((iso, s["id"])) for s in roster_cfg.get("shifts", [])):
        return "hol"
    return DAY_KIND.get(day.weekday(), "")


def holiday_hours(roster_cfg, draft_cells, day: datetime.date):
    """Giờ mở tổng đài ngày lễ theo giờ các ca có người: (giờ bắt đầu sớm nhất, giờ hết muộn nhất – 1 phút) 'HH:MM'
    (ca hết 21:00 -> 20:59 như giờ tổng đài thường). Không có ca nào đọc được giờ -> None"""
    import task_xep_lich as xl

    iso, spans = day.isoformat(), []
    for s in roster_cfg.get("shifts", []):
        if s.get("days") == "hol" and draft_cells.get((iso, s["id"])):
            h = xl.shift_hours(s)
            if h:
                spans.append(h)
    if not spans:
        return None
    return _hm(min(a for a, _ in spans)), _hm(min(max(b for _, b in spans), 24 * 60) - 1)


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
    """Các mốc tự cấu hình 1 ngày Thứ 7 / CN / ngày lễ theo lịch ĐÃ CHỐT – tính theo THỜI GIAN, không theo loại ngày
    (anh HuyLV chốt 27/10): tại mỗi thời điểm có ca bắt đầu / hết, xét những ai ĐANG trực lúc đó + việc được phân:
      - ca bắt đầu: người Nghe -> thêm vào hàng đợi; NV Phòng 1 của ca đó không Nghe -> gỡ; ca Chiều (loại pm) -> thêm
        người Nghe vào dòng ca trên CCS
      - Work 59 (chốt 03/11, mọi ca): có nhóm Gọi đi đang trực -> mở cho nhóm Gọi (Phòng 1), nhóm Nghe KHÔNG nhận (ai
        đang mở thì ngắt); không có nhóm Gọi -> nhóm Nghe Phòng 1 vừa Nghe vừa nhận 59
      - chỉ còn 1 người trực -> người đó vừa Nghe vừa nhận Work 59 (kể cả được phân Gọi đi)
      - hết ca giữa ngày -> ngắt nhận việc mới (0%) ngay ở mốc hết ca; ca cuối ngày (không có mốc hết ca) giữ tới sáng
        hôm sau. Hồ sơ đang giữ luôn để Báo cáo đầu ngày chia (acc ca ngày không ngắt, không chia)
    Ca tối (loại evening, thường hết sau giờ đóng tổng đài) chỉ tính vào 'ai đang trực'; hàng đợi + Work 59 của ca tối do
    mục 4 / 4a (lịch trực CCS) làm.
    -> {mã mốc 'mHHMM': {label, start 'HH:MM' (thời điểm), when, legacy ('sang'/'ca4'/'chieu'/'sau_chieu'), shifts:[id ca
       bắt đầu], people:[đang trực], nghe:[cần có trong hàng đợi], not_nghe_p1:[gỡ], w59:[mở mới], w59_close:[ngắt], goi_pm:[Gọi đi đang trực
       khi có người Nghe chưa mở được], add_only, lone, pm_rows:[{row, dist, accs, shift}], hol}}. Thứ 2-6 -> {}"""
    import task_xep_lich as xl

    kind = roster_kind(roster_cfg, draft_cells, day)
    if not kind:
        return {}
    hol = kind == "hol"
    iso = day.isoformat()
    people = staff_index(staff_master)

    def p1(accs):
        return [a for a in accs if (people.get(a.lower()) or {}).get("dept", "p1") == "p1"]

    def uniq(accs):
        seen, out = set(), []
        for a in accs:
            if a.lower() not in seen:
                seen.add(a.lower())
                out.append(a)
        return out

    entries = []
    for s in roster_cfg.get("shifts", []):
        cell = draft_cells.get((iso, s["id"])) or [] if s.get("days") == kind else []
        hours = (xl.shift_hours(s) or xl.BAND_HOURS.get(s.get("kind"))) if cell else None
        if not hours:
            continue
        roles = {acc: xl._work_of(work or {}, roster_cfg, acc, iso, s["id"])["primary"] for acc in cell}
        entries.append({"shift": s, "start": hours[0], "end": hours[1], "roles": roles,
                        # loại 'Tối' mà bắt đầu trước 17h (vd Ca 4 lễ 12h-21h bị đặt Tối) vẫn là ca ngày (anh HuyLV 18/11)
                        "evening": s.get("kind") == "evening" and hours[0] >= 17 * 60, "name": s.get("name") or s["id"]})
    day_entries = [e for e in entries if not e["evening"]]
    all_accs = uniq(a for e in entries for a in e["roles"])
    if not day_entries:
        return {}
    last = max(e["end"] for e in day_entries)
    points = sorted({e["start"] for e in day_entries} | {e["end"] for e in entries if e["end"] < last})
    legacy_of = {"early": "sang", "am": "sang", "ca4": "ca4", "pm": "chieu"}
    role_name = {"nghe": "Nghe", "goi": "Gọi đi", "mail": "Mail", "chat": "Chat"}
    opened, queued, lone_added, out = set(), set(), set(), {}
    for t in points:
        here = [e for e in entries if e["start"] <= t < e["end"]]
        if not here and not opened:
            continue
        starting = [e for e in here if e["start"] == t and not e["evening"]]
        accs = uniq(a for e in here for a in e["roles"])
        day_accs = uniq(a for e in here if not e["evening"] for a in e["roles"])
        nghe = uniq(a for e in here if not e["evening"] for a, r in e["roles"].items() if r == "nghe")
        goi = uniq(a for e in here for a, r in e["roles"].items() if r == "goi")
        lone = len(accs) == 1 and bool(day_accs)
        close, back = [], []
        if lone:
            want, blocked = p1(day_accs), []
            nghe = uniq(nghe + day_accs)
            roles = {r for e in here for x, r in e["roles"].items() if x == day_accs[0]}
            why = "chỉ 1 người trực"
            rule = (f"Chỉ 1 người đang trực ({day_accs[0]}) → vừa Nghe vừa nhận Work 59"
                    + (f" (dù được phân {', '.join(role_name.get(r, r) for r in sorted(roles))})" if "nghe" not in roles else ""))
        elif goi:
            # Có nhóm Gọi đi đang trực (mọi ca, sáng hay chiều) -> nhóm Gọi nhận Work 59, nhóm Nghe KHÔNG nhận: ai đang mở
            # mà không thuộc nhóm Gọi thì ngắt (anh HuyLV chốt 03/11)
            want, blocked = p1(goi), []
            goi_low = {a.lower() for a in goi}
            close = [a for a in sorted(opened) if a.lower() not in goi_low]
            close = [next((x for x in all_accs if x.lower() == a), a) for a in close]
            why = f"có nhóm Gọi đi: {', '.join(goi)}"
            rule = (f"Có nhóm Gọi đi đang trực ({', '.join(goi)}) → mở Work 59 cho nhóm Gọi: {', '.join(want) or 'không có'}"
                    "; nhóm Nghe không nhận 59" + (f"; ngắt người đang mở: {', '.join(close)}" if close else ""))
        elif not here:
            want, blocked, why, rule = [], [], "không ai trực", "Không ai đang trực"
        else:
            want, blocked = p1(nghe), []
            why = "không ai Gọi đi"
            rule = (f"Không ai được phân Gọi đi → mở Work 59 cho cả nhóm Nghe Phòng 1 đang trực: "
                    f"{', '.join(want) or 'không có'}")
        # Hết ca giữa ngày -> ngắt nhận việc MỚI (0%) ngay ở mốc hết ca, không đợi sáng hôm sau; danh sách đang giữ vẫn để
        # Báo cáo đầu ngày chia (acc ca ngày không ngắt – xử lý ở bước ghi CCS). Ca cuối ngày không có mốc hết ca -> sáng
        # hôm sau ngắt như cũ (anh HuyLV chốt 03/11)
        on_duty = {a.lower() for a in accs} if here else set()
        closing = {a.lower() for a in close}
        gone = [next((x for x in all_accs if x.lower() == a), a) for a in sorted(opened)
                if a not in on_duty and a not in closing]
        if gone:
            close = close + gone
            rule += f"; hết ca → ngắt nhận việc mới: {', '.join(gone)}"
        if not lone and lone_added:
            # trước đó chỉ 1 người (không phải Nghe) được thêm vào hàng đợi -> giờ có người khác -> trả về đúng việc được phân
            back = [a for a in all_accs if a.lower() in lone_added and a.lower() not in {x.lower() for x in nghe}]
            lone_added.clear()
        new = [a for a in want if a.lower() not in opened]
        if new and any(a.lower() in opened for a in want):
            rule += f" (đã mở từ trước: {', '.join(a for a in want if a.lower() in opened)})"
        lone_add = lone and not starting and any(a.lower() not in queued for a in day_accs)   # 1 người Gọi -> thêm Nghe
        if not starting and not new and not lone_add and not close and not back:
            continue
        opened.update(a.lower() for a in new)
        opened.difference_update(a.lower() for a in close)
        if lone:
            lone_added.update(a.lower() for a in day_accs if a.lower() not in
                              {x.lower() for e in here for x, r in e["roles"].items() if r == "nghe"})
        queued.update(a.lower() for a in nghe)
        nghe_low = {a.lower() for a in nghe}
        not_nghe = p1(uniq([a for e in starting for a in e["roles"] if a.lower() not in nghe_low] + back))
        present = [{"acc": a, "shift": e["name"], "role": role_name.get(r, r or "?"), "evening": e["evening"]}
                   for e in here for a, r in e["roles"].items()]
        ending = [e for e in entries if e["end"] == t]
        if starting:
            label = ", ".join(uniq(e["name"] for e in starting))
            when = f"ca bắt đầu {_hm(t)}"
            legacy = next((legacy_of[e["shift"].get("kind")] for e in starting if e["shift"].get("kind") in legacy_of),
                          "sang" if t < 12 * 60 else "ca4" if t < 13 * 60 else "chieu")
        else:
            label = "Hết " + ", ".join(uniq(e["name"] for e in ending))
            when = (f"{', '.join(uniq(e['name'] for e in ending))} hết {_hm(t)}, còn "
                    f"{', '.join(uniq(e['name'] for e in here)) or 'không ai'}")
            legacy = "sau_chieu"
        pm_rows = []
        for e in starting:
            if e["shift"].get("kind") == "pm" and e["shift"].get("ccs_row"):
                row_people = list(uniq(e["roles"].keys()))
                if row_people:
                    pm_rows.append({"row": e["shift"]["ccs_row"], "dist": e["shift"].get("ccs_dist") or "",
                                    "accs": row_people, "shift": e["shift"]["name"]})
        out[f"m{t // 60:02d}{t % 60:02d}"] = {
            "label": label, "start": _hm(t), "when": when, "legacy": legacy,
            "shifts": [e["shift"]["id"] for e in starting], "people": accs, "nghe": nghe, "not_nghe_p1": not_nghe,
            "w59": new, "w59_close": close, "goi_pm": blocked if not new else [], "add_only": not starting, "lone": lone,
            "pm_rows": pm_rows, "hol": hol, "present": present, "rule": rule, "why": why, "back": back}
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
    -> [{label, start 'HH:MM', end 'HH:MM', accs, p1:[acc], p2:[acc], unknown:[acc], row_id, normal_finish}]
    unknown = acc không có trong Nhân sự (không biết phòng -> không thêm, chỉ báo)"""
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
        unknown = [a for a in r["accs"] if a.lower() not in people]
        if not p1 and not p2:
            continue                        # không có NV của cả 2 phòng -> không xử lý
        out.append({"label": r["label"], "start": _hm(_minutes(r["start"])), "end": _hm(end), "accs": list(r["accs"]),
                    "p1": p1, "p2": p2, "unknown": unknown, "row_id": row_id, "normal_finish": _hm(normal_finish)})
    return out


def p2_on_duty(ccs_roster: list, at_hm: str, staff_master) -> list:
    """Người Phòng 2 (Nhân sự dept p2) đang trong ca lúc at_hm theo lịch trực CCS – ngày lễ thêm SML vào hàng đợi tràn
    (anh HuyLV 18/11). shortcut: chỉ xét tại các mốc của lịch lễ Phòng 1; ca P2 bắt đầu giờ khác thì vào ở mốc kế tiếp"""
    people, t, out = staff_index(staff_master), _minutes(at_hm), []
    for r in ccs_roster or []:
        if _minutes(r["start"]) <= t < _minutes(r["end"]):
            out += [a for a in r.get("accs") or [] if (people.get(a.lower()) or {}).get("dept") == "p2" and a not in out]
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


def roster_sync_diff(shifts, fin_cells: dict, expected: dict, ccs: dict, staff_master, fin_rows: set,
                     tolerate: dict = None) -> list:
    """So lịch ĐÃ CHỐT 1 ngày với lịch CCS theo từng dòng ca CCS (anh HuyLV chốt 03/11, THIET_KE §7.16).
    shifts: các ca của ngày (cấu hình Xếp lịch); fin_cells: {shift_id: [acc]} lịch đã chốt; expected: {dòng CCS: [acc]}
    người ĐÁNG RA có trên CCS theo lịch đã chốt (như lúc Nhập CCS); ccs: {dòng CCS: [acc]} đang có trên CCS;
    fin_rows: các dòng lấy LỊCH ĐÃ CHỐT làm chuẩn (Thứ 7 hành chính, ngày lễ) – dòng khác lấy CCS làm chuẩn;
    tolerate: {dòng: [acc]} có trên CCS cũng không tính là thừa (vd người Gọi đi sáng cả ngày, chưa tới mốc ca Chiều).
    Chỉ người Phòng 1 (Nhân sự) được đồng bộ; Phòng 2 trên dòng dùng chung không đụng; acc ngoài Nhân sự chỉ báo.
    -> [{row, dir: 'to_ccs' | 'to_fin', ...}]
       to_ccs: add (thiếu trên CCS), extra (Phòng 1 thừa trên CCS), want (đủ danh sách Phòng 1), keep (không phải Phòng 1)
       to_fin: sid (ca nhận người mới), add (có trên CCS, chưa có lịch đã chốt), remove [(sid, acc)] (không còn trên CCS)
       unknown: acc trên CCS không có trong Nhân sự"""
    people = staff_index(staff_master)
    tolerate = tolerate or {}

    def is_p1(a):
        x = people.get(str(a).lower())
        return x is not None and x.get("dept", "p1") == "p1"

    low = lambda xs: {str(x).lower() for x in xs}
    by_row = {}
    for s in shifts:
        if s.get("ccs_row") and s.get("push", True):
            by_row.setdefault(s["ccs_row"], []).append(s["id"])
    out = []
    for row, sids in by_row.items():
        on_ccs = list(ccs.get(row) or [])
        ccs_p1 = [a for a in on_ccs if is_p1(a)]
        unknown = [a for a in on_ccs if str(a).lower() not in people]
        if row in fin_rows:
            want = list(expected.get(row) or [])
            add = [a for a in want if a.lower() not in low(on_ccs)]
            ok = low(want) | low(tolerate.get(row) or [])
            extra = [a for a in ccs_p1 if a.lower() not in ok]
            keep = [a for a in on_ccs if not is_p1(a) or a.lower() in low(tolerate.get(row) or [])]
            if add or extra or unknown:
                out.append({"row": row, "dir": "to_ccs", "add": add, "extra": extra, "want": want, "keep": keep,
                            "unknown": unknown})
        else:
            fin = [(sid, a) for sid in sids for a in fin_cells.get(sid) or []]
            add = [a for a in ccs_p1 if a.lower() not in low(a2 for _, a2 in fin)]
            remove = [(sid, a) for sid, a in fin if a.lower() not in low(on_ccs)]
            if add or remove or unknown:
                out.append({"row": row, "dir": "to_fin", "sid": sids[0], "add": add, "remove": remove, "unknown": unknown})
    return out
