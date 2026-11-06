"""Tab "📅 Hôm nay & sắp tới" của task Tự động cấu hình trực + dòng "Hôm nay" ở tab ⏰ Hẹn giờ của mọi task.

Ghép 3 nguồn: kế hoạch trong state.json của task (mốc trong ngày), trạng thái bộ hẹn giờ (scheduler_state
'events:<lịch>:<ngày>' = mốc nào đã tạo lượt nào) và bảng runs (kết quả từng lượt). Chỉ đọc – không chạy gì.
"""

import datetime
import json

from web import config_store, db
from web import scheduler as scheduler_module

TASK_ID = "cau_hinh_truc"
WEEKDAYS = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")
KIND_LABEL = {"ss": "Buổi Thứ 7 / CN", "ext": "Ca kéo dài", "ca": "Ca 4", "ca59": "Work 59 Ca 4", "hol": "Ngày lễ",
              "chk": "Rà soát", "ver": "Kiểm tra lại",
              "pre": "Báo trước", "plan": "Lập kế hoạch"}


def _day_label(day) -> str:
    return f"{WEEKDAYS[day.weekday()]} {day:%d/%m}"


def _runs(ids) -> dict:
    ids = [int(x) for x in ids if x]
    if not ids:
        return {}
    with db.connect() as conn:
        rows = conn.execute(
            f"""SELECT r.id, r.status, r.summary, r.error, r.problems, r.created_at, r.ended_at, u.acc AS user_acc
                FROM runs r JOIN users u ON u.id = r.user_id WHERE r.id IN ({','.join('?' * len(ids))})""", ids).fetchall()
    out = {}
    for row in rows:
        item = dict(row)
        item["at"] = _local_hm(item.get("created_at"))
        item["ended"] = _local_hm(item.get("ended_at"))
        out[item["id"]] = item
    return out


def _local_hm(value) -> str:
    try:
        moment = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if moment.tzinfo:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment.strftime("%H:%M")


def _fired(schedule, day) -> dict:
    if not schedule:
        return {}
    with db.connect() as conn:
        row = conn.execute("SELECT value FROM scheduler_state WHERE key = ?",
                           (f"events:{schedule['id']}:{day.isoformat()}",)).fetchone()
    try:
        return json.loads(row["value"]) if row else {}
    except (TypeError, ValueError):
        return {}


def mark_fired(schedule, day, event_id, run_id, by):
    """Bấm 'Chạy ngay' 1 mốc: ghi như bộ hẹn giờ đã chạy mốc đó (tới giờ không chạy lại lần nữa)"""
    fired = _fired(schedule, day)
    fired[event_id] = {"run": run_id, "attempts": 1, "manual": by}
    with db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO scheduler_state(key, value) VALUES (?, ?)",
                     (f"events:{schedule['id']}:{day.isoformat()}", json.dumps(fired, ensure_ascii=False)))


def _status(ev, info, run, now, enabled) -> tuple:
    """(mã trạng thái, chữ) của 1 mốc: wait / due / running / done / warn / failed / skipped / missed / off"""
    hm = now.strftime("%H:%M")
    if info and info.get("skipped"):
        return "skipped", f"Bỏ qua – {info['skipped']}"
    if run:
        st = run["status"]
        if st in ("queued", "running", "paused", "stopping", "waiting_input"):
            return "running", "Đang chạy"
        if st == "completed":
            return ("warn", f"Xong – {run['problems']} mục cần kiểm tra") if run.get("problems") else ("done", "Xong")
        if st == "failed":
            return "failed", "Lỗi" + (f" (đã chạy {info.get('attempts', 1)} lần)" if info and info.get("attempts", 1) > 1 else "")
        return "skipped", "Đã dừng"
    if not enabled:
        return "off", "Lịch đang TẮT – không tự chạy"
    if ev["time"] > hm:
        mins = int((datetime.datetime.combine(now.date(), datetime.time.fromisoformat(ev["time"])) - now).total_seconds() // 60)
        return "wait", f"Sắp chạy (còn {mins // 60} giờ {mins % 60} phút)" if mins >= 60 else f"Sắp chạy (còn {mins} phút)"
    late = (now - datetime.datetime.combine(now.date(), datetime.time.fromisoformat(ev["time"]))).total_seconds()
    if late > 2 * 3600:
        return "missed", "Không chạy (quá 2 tiếng – máy chủ không chạy lúc tới giờ?)"
    return "due", "Tới giờ – đang tạo lượt"


def _event_row(ev, info, runs, now, enabled) -> dict:
    run = runs.get((info or {}).get("run"))
    code, text = _status(ev, info, run, now, enabled)
    kind = ev["id"].split(":")[0]
    return {"id": ev["id"], "kind": kind, "kind_label": KIND_LABEL.get(kind, ""), "time": ev["time"],
            "label": ev.get("label", ev["id"]), "status": code, "status_text": text,
            "manual": (info or {}).get("manual", ""),
            "run": {k: run.get(k) for k in ("id", "status", "summary", "error", "problems", "at", "ended", "user_acc")}
            if run else None}


def _sessions_from_roster(user_id, group_id, days, cfg) -> dict:
    """{iso: [mốc buổi]} các ngày Thứ 7 / CN theo lịch ĐÃ CHỐT (None = chưa chốt)"""
    import duty_auto
    import task_xep_lich as xl
    from web import roster
    from web.tasks import cau_hinh_truc as duty

    out, at = {}, {}
    staff = [x for x in cfg.get("staff_master") or [] if isinstance(x, dict)]
    before = int(cfg.get("duty_minutes_before") or 30)
    with roster.runtime(user_id, group_id, "Xem kế hoạch Tự động cấu hình trực"):
        rcfg = xl.load_cfg()
        done = xl.load_done()
        for day in days:
            rec = done.get(day.isoformat())
            if not rec or not any(not k.startswith("_") and v for k, v in rec.items()):
                out[day.isoformat()] = None
                continue
            kind = xl.day_kind(day)
            cells = {(day.isoformat(), s["id"]): list(rec.get(s["id"], [])) for s in rcfg["shifts"]
                     if s["days"] in (kind, "hol")}
            work = {xl.work_key(a, day.isoformat(), sid): xl._saved_work(w)
                    for sid, m in (rec.get("_work") or {}).items() for a, w in m.items()}
            sessions = duty_auto.session_plan(rcfg, cells, work, day, staff)
            out[day.isoformat()] = [{**e, "nghe": sessions[e["id"][3:]]["nghe"]}
                                    for e in duty._session_events(sessions, day, before)]
            at[day.isoformat()] = rec.get("_at", "")
    return {"events": out, "at": at}


def today_view(user, group_id, now=None) -> dict:
    from web.tasks import cau_hinh_truc as duty

    now = now or datetime.datetime.now()
    today = now.date()
    cfg = config_store.get_effective_config(user["id"], group_id, TASK_ID)["config"]
    ctx_like = type("C", (), {"params": {}, "cfg": cfg})()
    modes = duty._steps(ctx_like)
    state = duty.load_state(group_id)
    schedule = scheduler_module.get_schedule(TASK_ID, group_id)
    enabled = bool(schedule and schedule["enabled"])
    plan = (state.get("plan") or {}).get(today.isoformat()) or {}
    events = list(plan.get("events") or [])
    pre = duty.preview_event(group_id, today, cfg)
    if pre:
        events.append(pre)
    fired = _fired(schedule, today)
    runs = _runs([v.get("run") for v in fired.values()] + ([schedule.get("last_run_id")] if schedule else []))

    rows = []
    # Lượt chính của lịch: lập kế hoạch buổi sáng
    if schedule:
        main = {"id": "plan", "time": schedule["run_time"], "label": "Lập kế hoạch hôm nay (trả lại như cũ nếu hôm trước có đổi, "
                "đọc lịch CCS + lịch đã chốt, lập các mốc)"}
        info = {"run": schedule.get("last_run_id")} if schedule.get("last_fire_key") == today.isoformat() else None
        if today.weekday() not in schedule["days"]:
            info = {"skipped": "hôm nay không có trong ngày chạy của lịch"}
        rows.append(_event_row(main, info, runs, now, enabled))
    checks = [e for e in events if e["id"].startswith("chk:")]
    for ev in sorted((e for e in events if not e["id"].startswith("chk:")), key=lambda e: e["time"]):
        rows.append(_event_row(ev, fired.get(ev["id"]), runs, now, enabled))
    check_rows = [_event_row(ev, fired.get(ev["id"]), runs, now, enabled) for ev in checks]
    check_info = {
        "total": len(checks), "done": sum(1 for r in check_rows if r["status"] in ("done", "warn")),
        "failed": [r for r in check_rows if r["status"] == "failed"],
        "next": next((r["time"] for r in check_rows if r["status"] == "wait"), ""),
        # lượt rà soát có mục cần kiểm tra (lịch đổi, 2 server lệch, tự sửa…) – trước chỉ hiện 'sửa tay' nên các mục này bị ẩn
        # từng lượt rà soát đã chạy (mới nhất trước): tóm tắt dễ đọc + dòng chi tiết + link log
        "runs": [{"time": r["time"], "status": r["status"], "run": r["run"]["id"],
                  "text": r["run"]["error"] or r["run"]["summary"] or "",
                  **{k: v for k, v in ((state.get("check_detail") or {}).get(str(r["run"]["id"])) or {}).items()
                     if k in ("head", "lines", "still", "dry")}}
                 for r in reversed(check_rows) if r["run"] and r["status"] in ("done", "warn", "failed")],
        "first": checks[0]["time"] if checks else "", "last": checks[-1]["time"] if checks else "",
    }

    # 7 ngày tới
    days = [today + datetime.timedelta(days=i) for i in range(1, 8)]
    weekend = [d for d in [today] + days if d.weekday() >= 5]
    try:
        roster_info = _sessions_from_roster(user["id"], group_id, weekend, cfg)
    except Exception as exc:
        roster_info = {"events": {}, "at": {}, "error": str(exc).splitlines()[0][:200]}
    upcoming = []
    for d in days:
        items, notes = [], []
        if schedule and d.weekday() in schedule["days"]:
            items.append({"time": schedule["run_time"], "label": "Lập kế hoạch (trả lại như cũ nếu có, đọc lịch CCS: ca kéo dài"
                          + (", Ca 4" if d.weekday() < 5 else "") + ")"})
        if d.weekday() >= 5:
            evs = roster_info["events"].get(d.isoformat())
            if evs is None and d.isoformat() in roster_info["events"]:
                notes.append("⚠ Lịch CHƯA ✔ Chốt ở Xếp lịch – chưa chốt thì không tự cấu hình buổi Sáng / Chiều")
            for e in evs or []:
                items.append({"time": e["time"], "label": f"{e['label']} – Nghe: {', '.join(e['nghe']) or 'không ai'}"})
            if roster_info["at"].get(d.isoformat()):
                notes.append(f"Lịch đã chốt lúc {roster_info['at'][d.isoformat()]}")
        p = duty.preview_event(group_id, d, cfg)
        if p:
            items.append({"time": p["time"], "label": p["label"]})
        if d.weekday() == 0:
            notes.append("Báo cáo đầu ngày ngắt Work 59 các acc được mở cuối tuần (nếu có)")
        upcoming.append({"day": d.isoformat(), "label": _day_label(d), "items": sorted(items, key=lambda x: x["time"]),
                         "notes": notes})
    today_roster = None
    if today.weekday() >= 5:
        evs = roster_info["events"].get(today.isoformat())
        today_roster = ("chưa ✔ Chốt" if evs is None and today.isoformat() in roster_info["events"]
                        else f"đã chốt lúc {roster_info['at'].get(today.isoformat(), '?')}")
    return {
        "day": today.isoformat(), "day_label": f"{_day_label(today)}/{today:%Y}", "now": now.strftime("%H:%M"),
        "modes": modes, "steps": {k: v[0] for k, v in duty.STEPS.items()}, "mode_text": duty._mode_text(modes),
        "schedule": {"exists": bool(schedule), "enabled": enabled, "run_time": (schedule or {}).get("run_time", ""),
                     "note": (schedule or {}).get("last_note", "")},
        "plan_made_at": plan.get("made_at", ""), "synced_at": plan.get("synced_at", ""),
        "today_roster": today_roster, "roster_error": roster_info.get("error", ""),
        "events": rows, "checks": check_info, "upcoming": upcoming,
        "pending": state.get("pending_restore"), "w59_opened": state.get("w59_opened"),
        "can_run": bool(user["is_admin"]),
    }


def find_event(group_id, day, event_id):
    from web.tasks import cau_hinh_truc as duty

    plan = (duty.load_state(group_id).get("plan") or {}).get(day.isoformat()) or {}
    events = list(plan.get("events") or [])
    pre = duty.preview_event(group_id, day)
    if pre:
        events.append(pre)
    return next((e for e in events if e["id"] == event_id), None)


def schedule_today(task, saved, now=None) -> dict | None:
    """Dòng 'Hôm nay' ở tab ⏰ Hẹn giờ: hôm nay lịch chạy chưa, kết quả thế nào (+ số mốc trong ngày nếu task có)"""
    if not saved:
        return None
    now = now or datetime.datetime.now()
    today = now.date()
    out = {"status": "", "text": "", "run": None, "events": None}
    run = None
    if saved.get("last_fire_key") == today.isoformat() and saved.get("last_run_id"):
        run = _runs([saved["last_run_id"]]).get(saved["last_run_id"])
    if not saved["enabled"]:
        out.update(status="off", text="Lịch đang TẮT – hôm nay không tự chạy.")
    elif run:
        code, text = _status({"time": saved["run_time"]}, {"run": run["id"]}, run, now, True)
        out.update(status=code, text=f"{text} – lượt #{run['id']} lúc {run['at']}"
                   + (f", xong {run['ended']}" if run.get("ended") else ""), run=run)
    elif today.weekday() not in saved["days"]:
        out.update(status="skipped", text=f"Hôm nay ({WEEKDAYS[today.weekday()]}) không có trong ngày chạy.")
    elif saved.get("last_fire_key") == today.isoformat():
        out.update(status="skipped", text=saved.get("last_note") or "Hôm nay không chạy.")
    elif saved["run_time"] > now.strftime("%H:%M"):
        out.update(status="wait", text=f"Sẽ chạy lúc {saved['run_time']}.")
    else:
        out.update(status="due", text=f"Đã qua giờ {saved['run_time']} – đang chờ bộ hẹn giờ tạo lượt.")
    if task.schedule.planner:
        events = [e for e in task.schedule.planner(saved["group_id"], today) or [] if not e["id"].startswith("chk:")]
        fired = _fired(saved, today)
        runs = _runs([v.get("run") for v in fired.values()])
        rows = [_event_row(e, fired.get(e["id"]), runs, now, saved["enabled"]) for e in events]
        out["events"] = {
            "total": len(rows), "done": sum(1 for r in rows if r["status"] == "done"),
            "warn": sum(1 for r in rows if r["status"] in ("warn", "failed", "missed")),
            "wait": sum(1 for r in rows if r["status"] in ("wait", "due", "running")),
            "next": next((f"{r['time']} {r['label']}" for r in sorted(rows, key=lambda r: r["time"])
                          if r["status"] == "wait"), ""),
        }
    return out
