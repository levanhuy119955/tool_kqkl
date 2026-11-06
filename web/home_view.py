"""Trang Tổng quan: Cần xử lý ngay · Kết quả hôm nay theo task · Đang chạy & sắp chạy.

Chỉ đọc. Lượt chạy: chỉ lấy lượt đang chạy + lượt có hoạt động hôm nay (không đọc cả lịch sử). Số liệu từng task:
đếm dòng log Thành công / Cần kiểm tra / Lỗi của hôm nay (đọc nối tiếp log.txt, nhớ vị trí đã đọc); riêng Xử lý mail
tự động lấy theo nhật ký từng hồ sơ (mail_ai_log.jsonl) – đúng số liệu nghiệp vụ.
"""

import json
import re
import threading
from datetime import datetime, timedelta, timezone

from web import db, settings
from web import scheduler as scheduler_module

VN = timezone(timedelta(hours=7))
ACTIVE = ("queued", "running", "paused", "stopping")
LEVELS = (("success", "Thành công", "ok"), ("warning", "Cần kiểm tra", "chk"), ("error", "Lỗi", "err"))
MAIL_AI = "xu_ly_mail_ai"
MAIL_AI_KINDS = (("done", "AI xử lý xong", "ok"), ("nv", "Chuyển NV", "chk"), ("wait", "Để NV", "chk"),
                 ("error", "Lỗi", "err"), ("dry", "Chạy thử", "info"))
WEEKDAYS = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "CN")

_log_cache = {}          # run_id -> {"offset": byte đã đọc, "days": {ngày: {level: số}}}
_log_lock = threading.Lock()


def _local(iso_text):
    try:
        return datetime.fromisoformat(str(iso_text).replace("Z", "+00:00")).astimezone(VN)
    except (TypeError, ValueError):
        return None


def today_runs(user_id) -> list:
    """lượt của người dùng đang chạy / tạo / kết thúc hôm nay (giờ VN), mới nhất trước"""
    start = datetime.now(VN).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    since = start.isoformat()
    with db.connect() as conn:
        rows = conn.execute(
            f"""SELECT r.*, u.acc AS user_acc FROM runs r JOIN users u ON u.id = r.user_id
                WHERE r.user_id = ? AND (r.status IN ({",".join("?" * len(ACTIVE))})
                      OR r.created_at >= ? OR r.ended_at >= ? OR r.last_log_at >= ?)
                ORDER BY r.created_at DESC, r.id DESC""",
            (user_id, *ACTIVE, since, since, since),
        ).fetchall()
    return [dict(row) for row in rows]


def group_active_runs(user_id) -> list:
    """lượt NGƯỜI KHÁC đang chạy / xếp hàng của task chạy 1-1, trong nhóm mình có quyền dùng task đó (trang task cũng hiện)"""
    from web.tasks import task_catalog

    single = [t for t, spec in task_catalog().items() if spec.one_at_a_time]
    if not single:
        return []
    with db.connect() as conn:
        rows = conn.execute(
            f"""SELECT r.*, u.acc AS user_acc FROM runs r JOIN users u ON u.id = r.user_id
                WHERE r.user_id != ? AND r.status IN ({",".join("?" * len(ACTIVE))})
                  AND r.task_id IN ({",".join("?" * len(single))})
                  AND EXISTS (SELECT 1 FROM member_task_perms p WHERE p.user_id = ? AND p.group_id = r.group_id
                              AND p.task_id = r.task_id AND p.can_use = 1)
                ORDER BY r.created_at DESC, r.id DESC""",
            (user_id, *ACTIVE, *single, user_id),
        ).fetchall()
    return [dict(row) for row in rows]


def _log_counts(run_id, day) -> dict:
    """số dòng log theo mức (success / warning / error) của 1 lượt trong ngày `day` (giờ VN)"""
    path = settings.RUNS_ROOT / str(int(run_id)) / "log.txt"
    with _log_lock:
        cache = _log_cache.setdefault(run_id, {"offset": 0, "days": {}})
        try:
            size = path.stat().st_size
            if size < cache["offset"]:
                cache.update(offset=0, days={})
            if size > cache["offset"]:
                with open(path, "rb") as stream:
                    stream.seek(cache["offset"])
                    chunk = stream.read()
                end = chunk.rfind(b"\n") + 1          # chỉ đọc dòng đã ghi trọn
                for raw in chunk[:end].splitlines():
                    try:
                        record = json.loads(raw)
                    except ValueError:
                        continue
                    level = record.get("level")
                    if level not in ("success", "warning", "error"):
                        continue
                    at = _local(record.get("at"))
                    if at:
                        days = cache["days"].setdefault(at.date().isoformat(), {})
                        days[level] = days.get(level, 0) + 1
                cache["offset"] += end
        except OSError:
            pass
        return dict(cache["days"].get(day.isoformat(), {}))


def _mail_ai_counts(run_ids, day) -> dict:
    """số hồ sơ theo loại kết quả trong ngày, từ nhật ký Mail AI của mọi nhóm (chỉ các lượt `run_ids`)"""
    counts = {}
    root = settings.DATA_ROOT / "groups"
    prefix = day.isoformat()
    for path in root.glob(f"*/{MAIL_AI}/mail_ai_log.jsonl"):
        try:
            with open(path, "rb") as stream:
                stream.seek(0, 2)
                stream.seek(max(0, stream.tell() - 4_000_000))   # nhật ký chỉ ghi nối -> hôm nay nằm ở cuối
                lines = stream.read().splitlines()
        except OSError:
            continue
        for raw in lines:
            try:
                entry = json.loads(raw)
            except ValueError:
                continue
            if str(entry.get("at", "")).startswith(prefix) and entry.get("run") in run_ids:
                kind = entry.get("kind") or "error"
                counts[kind] = counts.get(kind, 0) + 1
    return counts


def _run_link(run):
    return f"/tasks/{run['task_id']}?tab=history&run={run['id']}"


def build(user, task_names: dict) -> dict:
    """dữ liệu cho home.html. task_names: {task_id: tên} các task người dùng được dùng"""
    now = datetime.now(VN)
    today = now.date()
    runs = today_runs(user["id"])
    attention, results = [], {}
    for run in runs:
        task_id = run["task_id"]
        name = task_names.get(task_id, task_id)
        waiting = run["status"] == "running" and run.get("waiting_prompt_id")
        ended = _local(run.get("ended_at"))
        # lượt lỗi mà sau đó task đã chạy xong lượt khác -> không còn cần xử lý (vẫn tính vào ô "Lỗi hôm nay")
        fixed = any(r["task_id"] == task_id and r["status"] == "completed" and r["id"] > run["id"] for r in runs)
        if run["status"] == "failed" and ended and ended.date() == today and not fixed:
            attention.append({"kind": "err", "title": f"#{run['id']} · {name} lỗi lúc {ended:%H:%M}",
                              "text": (run.get("error") or run.get("summary") or "Không rõ lý do")[:240],
                              "href": _run_link(run), "action": "Xem log"})
        elif run.get("suspected_hung") and run["status"] in ACTIVE:
            attention.append({"kind": "chk", "title": f"#{run['id']} · {name} có thể đang treo",
                              "text": "Lâu không có log mới. Mở log kiểm tra, cần thì Dừng rồi chạy lại.",
                              "href": f"/tasks/{task_id}?run={run['id']}", "action": "Mở log"})
        elif waiting:
            attention.append({"kind": "chk", "title": f"#{run['id']} · {name} đang chờ bạn nhập",
                              "text": "Mở 🔔 để nhập mã / trả lời thì lượt mới chạy tiếp.", "prompt": True,
                              "action": "Mở 🔔"})

        card = results.setdefault(task_id, {"task_id": task_id, "name": name, "runs": [], "counts": {},
                                            "href": f"/tasks/{task_id}?tab=history"})
        card["runs"].append({"id": run["id"], "status": "waiting_input" if waiting else run["status"],
                             "href": _run_link(run), "summary": run.get("summary") or run.get("error") or "",
                             "at": (ended or _local(run.get("started_at") or run.get("created_at")) or now).strftime("%H:%M")})
        if task_id != MAIL_AI:
            for level, value in _log_counts(run["id"], today).items():
                card["counts"][level] = card["counts"].get(level, 0) + value

    # task 1-1 người khác đang chạy: dòng task hiện 'Đang chạy' (không tính log / lỗi của người đó vào số liệu của mình)
    for run in group_active_runs(user["id"]):
        task_id = run["task_id"]
        if task_id not in task_names:
            continue
        card = results.setdefault(task_id, {"task_id": task_id, "name": task_names[task_id], "runs": [], "counts": {},
                                            "href": f"/tasks/{task_id}?tab=history"})
        card["runs"].insert(0, {"id": run["id"], "status": run["status"], "href": f"/tasks/{task_id}?run={run['id']}",
                                "summary": f"Đang chạy bởi {run['user_acc']}",
                                "at": (_local(run.get("started_at") or run.get("created_at")) or now).strftime("%H:%M")})

    cards = []
    for card in results.values():
        if card["task_id"] == MAIL_AI:
            raw = _mail_ai_counts({r["id"] for r in card["runs"]}, today)
            items = [(label, raw.get(key, 0), tone) for key, label, tone in MAIL_AI_KINDS]
            card["href"] = f"/tasks/{MAIL_AI}?tab=maisum"
            card["unit"] = "hồ sơ"
        else:
            items = [(label, card["counts"].get(key, 0), tone) for key, label, tone in LEVELS]
            card["unit"] = "dòng log"
        card["items"] = [{"label": label, "value": value, "tone": tone} for label, value, tone in items if value]
        card["total"] = sum(i["value"] for i in card["items"])
        statuses = [r["status"] for r in card["runs"]]
        card["state"] = ("err" if "failed" in statuses[:1] else "run" if any(s in ACTIVE or s == "waiting_input"
                                                                           for s in statuses) else "ok")
        card["latest"] = next((r["summary"] for r in card["runs"] if r["summary"]), "")
        cards.append(card)
    cards.sort(key=lambda c: ({"err": 0, "run": 1, "ok": 2}[c["state"]], c["name"]))

    upcoming, disabled = [], []
    group_ids = None if user["is_admin"] else {g["id"] for g in _user_groups(user["id"])}
    schedules = [s for s in scheduler_module.list_schedules()
                 if s["task_id"] in task_names and (group_ids is None or s["group_id"] in group_ids)]
    for schedule in schedules:
        item = {"task_id": schedule["task_id"], "name": task_names[schedule["task_id"]],
                "group": schedule.get("group_name") or "", "href": f"/tasks/{schedule['task_id']}?tab=schedule"}
        moment = scheduler_module.next_fire(schedule) if schedule["enabled"] else None
        if not schedule["enabled"]:
            disabled.append(item)
        elif moment:
            minutes = int((moment - datetime.now()).total_seconds() // 60)   # next_fire: giờ máy server
            item["when"] = (f"{moment:%H:%M} hôm nay" if moment.date() == today
                            else f"{WEEKDAYS[moment.weekday()]} {moment:%d/%m %H:%M}")
            item["left"] = (f"còn {minutes} phút" if minutes < 60 else f"còn {minutes // 60} giờ {minutes % 60} phút"
                            if minutes < 24 * 60 else "")
            item["at"] = moment
            upcoming.append(item)
        if schedule["enabled"]:
            upcoming += _today_events(schedule, item)
    upcoming.sort(key=lambda x: x["at"])

    counts = {
        "running": sum(r["status"] in ("running", "paused", "stopping") and not r.get("waiting_prompt_id") for r in runs),
        "waiting": sum(r["status"] == "running" and bool(r.get("waiting_prompt_id")) for r in runs),
        "completed": sum(1 for r in runs if r["status"] == "completed" and r.get("ended_at")
                         and (_local(r["ended_at"]) or now).date() == today),
        "failed": sum(1 for r in runs if r["status"] == "failed" and r.get("ended_at")
                      and (_local(r["ended_at"]) or now).date() == today),
        "paused": sum(r["status"] == "paused" for r in runs),
    }
    spark = _spark(user["id"], today)
    return {"attention": attention, "result_cards": cards, "upcoming": upcoming[:10], "disabled_schedules": disabled,
            "counts": counts, "active_ids": [r["id"] for r in runs if r["status"] in ACTIVE],
            "spark": spark, "task_rows": _task_rows(cards, schedules, upcoming, task_names, today),
            "timeline": _timeline(runs, upcoming, task_names, today, now),
            "week": _week(user, schedules, task_names, today), "now_hm": now.strftime("%H:%M"),
            "many_groups": len({s["group_id"] for s in schedules}) > 1}


# ------------------------------------------------------------------ Tổng quan: biểu đồ nhỏ, bảng task, lịch
RUN_TEXT = {"completed": "Xong", "failed": "Lỗi", "running": "Đang chạy từ", "queued": "Đang xếp hàng", "paused": "Tạm dừng",
            "stopping": "Đang dừng", "stopped": "Đã dừng", "waiting_input": "Chờ bạn nhập"}
RESULT_TAB = {MAIL_AI: "maisum", "gan_thu_chua_xac_dinh": "gtxsum"}


def _short(text) -> str:
    """bỏ phần trong ngoặc cho gọn: 'Tự động cấu hình trực (tổng đài, ca chiều, Work 59)' -> 'Tự động cấu hình trực'"""
    return re.sub(r"\s*\([^)]*\)", "", str(text or "")).strip()


def _spark(user_id, today) -> dict:
    """số lượt Xong / Lỗi mỗi ngày trong 7 ngày gần nhất (giờ VN) + đường vẽ sẵn cho ô số liệu"""
    days = [today - timedelta(days=i) for i in range(6, -1, -1)]
    since = datetime.combine(days[0], datetime.min.time(), VN).astimezone(timezone.utc).isoformat()
    with db.connect() as conn:
        rows = conn.execute("SELECT status, ended_at FROM runs WHERE user_id = ? AND status IN ('completed', 'failed') "
                            "AND ended_at >= ?", (user_id, since)).fetchall()
    index = {d: i for i, d in enumerate(days)}
    values = {"completed": [0] * 7, "failed": [0] * 7}
    by_now = {"completed": 0, "failed": 0}               # hôm qua tính tới đúng giờ này -> so sánh công bằng
    now_time = datetime.now(VN).time()
    for row in rows:
        at = _local(row["ended_at"])
        if at and at.date() in index:
            values[row["status"]][index[at.date()]] += 1
            if at.date() == days[-2] and at.time() <= now_time:
                by_now[row["status"]] += 1
    out = {"days": [f"{d:%d/%m}" for d in days]}
    for key, vals in values.items():
        out[key] = {"values": vals, "delta": vals[-1] - by_now[key], **_spark_path(vals)}
    return out


def _spark_path(values, width=200, height=30) -> dict:
    """đường + vùng tô của biểu đồ nhỏ (khung width x height, chừa 3px trên dưới) + tọa độ x từng ngày"""
    top, low = max(values), min(values)
    xs = [round(i * width / (len(values) - 1), 1) for i in range(len(values))]
    ys = [round(height - 3 - (v - low) / ((top - low) or 1) * (height - 6), 1) if top != low else height / 2 for v in values]
    line = " ".join(f"{'L' if i else 'M'}{x} {y}" for i, (x, y) in enumerate(zip(xs, ys)))
    return {"line": line, "area": f"{line} L{width} {height} L0 {height}Z", "xs": xs, "step": round(width / (len(values) - 1), 1)}


def _task_rows(cards, schedules, upcoming, task_names, today) -> list:
    """1 dòng / task: lượt gần nhất, kết quả hôm nay, lần chạy tới, hẹn giờ bật / tắt. Gồm task đã chạy hôm nay + task có lịch"""
    rows = {}
    for card in cards:
        last = card["runs"][0]
        rows[card["task_id"]] = {
            "task_id": card["task_id"], "name": card["name"], "state": card["state"], "items": card["items"],
            "total": card["total"], "unit": card["unit"], "runs": len(card["runs"]), "note": card["latest"],
            "last": f"{RUN_TEXT.get(last['status'], last['status'])} {last['at']}", "last_href": last["href"]}
    for schedule in schedules:
        row = rows.setdefault(schedule["task_id"], {
            "task_id": schedule["task_id"], "name": task_names[schedule["task_id"]], "state": "idle", "items": [],
            "total": 0, "unit": "", "runs": 0, "note": "", "last": "Chưa chạy hôm nay", "last_href": ""})
        row["schedule"] = "on" if schedule["enabled"] or row.get("schedule") == "on" else "off"
        if schedule.get("stop_time"):
            row["window"] = f"{schedule['run_time']}–{schedule['stop_time']}"
    for item in upcoming:                                   # đã xếp theo giờ -> lần đầu gặp = lần chạy tới
        row = rows.get(item["task_id"])
        if row and "next" not in row:
            when = item["at"]
            row["next"] = when.strftime("%H:%M") if when.date() == today else (
                f"Mai {when:%H:%M}" if when.date() == today + timedelta(days=1) else f"{WEEKDAYS[when.weekday()]} {when:%H:%M}")
            row["next_what"] = item["name"].split(" – ", 1)[1] if " – " in item["name"] else (
                f"chạy lặp {row['window']}" if row.get("window") else "")
    from web.tasks import task_catalog

    catalog = task_catalog()
    for row in rows.values():
        tid = row["task_id"]
        spec = catalog.get(tid)
        row["full"], row["name"] = row["name"], _short(row["name"])
        row["next_what"] = _short(row.get("next_what", ""))
        row["has_config"] = bool(spec and (spec.config_schema or spec.config_ui))
        row["href"] = f"/tasks/{tid}" + ("?tab=today" if tid == "cau_hinh_truc" else "")
        row["result_href"] = f"/tasks/{tid}?tab={RESULT_TAB.get(tid, 'history')}"
    return sorted(rows.values(), key=lambda r: ({"err": 0, "run": 1, "ok": 2, "idle": 3}[r["state"]], r["name"]))


def _timeline(runs, upcoming, task_names, today, now) -> dict:
    """Lịch hôm nay: việc đã chạy (lỗi + đang chạy từng lượt; lượt xong gộp 1 dòng / task) rồi vạch 'bây giờ' rồi việc sắp chạy"""
    done, latest_ok, ok_count = [], {}, {}
    for run in runs:                                        # mới nhất trước
        at = _local(run.get("ended_at") or run.get("started_at") or run.get("created_at"))
        if not at or at.date() != today:
            continue
        name = task_names.get(run["task_id"], run["task_id"])
        waiting = run["status"] == "running" and run.get("waiting_prompt_id")
        if run["status"] == "completed":
            ok_count[run["task_id"]] = ok_count.get(run["task_id"], 0) + 1
            latest_ok.setdefault(run["task_id"], (at, run, name))
            continue
        kind = "err" if run["status"] == "failed" else "going" if run["status"] in ACTIVE else "ok"
        text = ("chờ bạn nhập (🔔)" if waiting else RUN_TEXT.get(run["status"], run["status"]).replace(" từ", "").lower()) + \
            (f" – {(run.get('error') or run.get('summary') or '')[:90]}" if run["status"] == "failed" else "")
        done.append({"at": at, "time": at.strftime("%H:%M"), "kind": kind, "title": f"{_short(name)} #{run['id']}", "text": text,
                     "href": f"/tasks/{run['task_id']}?run={run['id']}" if kind == "going" else _run_link(run)})
    for tid, (at, run, name) in latest_ok.items():
        n = ok_count[tid]
        done.append({"at": at, "time": at.strftime("%H:%M"), "kind": "ok", "title": _short(name),
                     "text": (f"{n} lượt xong · lượt cuối #{run['id']}" if n > 1 else f"xong #{run['id']}")
                     + (f" – {run['summary'][:80]}" if run.get("summary") else ""), "href": _run_link(run)})
    done.sort(key=lambda x: x["at"])
    later = [{"time": i["at"].strftime("%H:%M"), "title": _short(i["name"]), "text": i.get("left", ""),
              "href": f"/tasks/{i['task_id']}" + ("?tab=today" if i["task_id"] == "cau_hinh_truc" else "")}
             for i in upcoming if i["at"].date() == today]
    # khung Lịch hôm nay cuộn được (tự cuộn tới vạch 'bây giờ') -> hiện nhiều dòng hơn
    return {"done": done[-30:], "hidden": max(0, len(done) - 30), "later": later[:20], "now": now.strftime("%H:%M")}


_week_cache = {}


def _week(user, schedules, task_names, today) -> list:
    """7 ngày tới: lượt hẹn giờ từng task + mốc cấu hình trực Thứ 7 / CN theo lịch đã chốt. Nhớ 5 phút (đọc lịch chốt)"""
    key = (user["id"], today, tuple((s["id"], s["enabled"], s.get("updated_at")) for s in schedules))
    hit = _week_cache.get(user["id"])
    if hit and hit[0] == key and (datetime.now() - hit[1]).total_seconds() < 300:
        return hit[2]
    days = [today + timedelta(days=i) for i in range(1, 8)]
    out = [{"iso": d.isoformat(), "dow": ("T2", "T3", "T4", "T5", "T6", "T7", "CN")[d.weekday()], "date": f"{d:%d/%m}",
            "weekend": d.weekday() >= 5, "items": [], "holiday": False} for d in days]
    duty = None
    for s in schedules:
        if not s["enabled"]:
            continue
        name = task_names[s["task_id"]]
        for day, cell in zip(days, out):
            if day.weekday() not in (s.get("days") or []):
                continue
            if scheduler_module.is_holiday(s["group_id"], day):
                cell["holiday"] = True
                if s.get("skip_holidays"):
                    continue
            if s["task_id"] == "cau_hinh_truc":
                duty = s
                label, href = "Lập kế hoạch trực", f"/tasks/{s['task_id']}?tab=today"
            else:
                label, href = _short(name), f"/tasks/{s['task_id']}"
            cell["items"].append({"time": s["run_time"], "end": s.get("stop_time") or "", "label": label, "href": href, "kind": ""})
    if duty:
        _duty_week(user, duty, days, out)
    for cell in out:
        cell["items"].sort(key=lambda x: x["time"])
    _week_cache[user["id"]] = (key, datetime.now(), out)
    return out


def _duty_week(user, schedule, days, out):
    """mốc buổi Thứ 7 / CN theo lịch đã chốt (chưa chốt -> cảnh báo) + mốc báo trước kế hoạch Thứ 5 / Thứ 6"""
    from web import config_store, duty_view
    from web.tasks import cau_hinh_truc as duty

    href = "/tasks/cau_hinh_truc?tab=today"
    try:
        cfg = config_store.get_effective_config(user["id"], schedule["group_id"], duty.TASK_ID)["config"]
        weekend = [d for d in days if d.weekday() >= 5]
        roster_info = duty_view._sessions_from_roster(user["id"], schedule["group_id"], weekend, cfg) if weekend else {"events": {}}
    except Exception:                                      # đọc lịch chốt lỗi không làm hỏng trang Tổng quan
        return
    for day, cell in zip(days, out):
        if day.weekday() >= 5 and day.isoformat() in roster_info["events"]:
            events = roster_info["events"][day.isoformat()]
            if events is None:
                cell["items"].append({"time": "", "end": "", "label": "⚠ Lịch trực chưa chốt", "href": "/tasks/xep_lich",
                                      "kind": "warn"})
            for e in events or []:
                label = re.sub(r"\s*\(.*\)$", "", str(e.get("label") or "")).replace("mốc ", "")
                cell["items"].append({"time": e["time"], "end": "", "label": label, "href": href, "kind": "duty"})
        pre = duty.preview_event(schedule["group_id"], day, cfg)
        if pre:
            cell["items"].append({"time": pre["time"], "end": "", "label": pre["label"].split(" (")[0], "href": href,
                                  "kind": "duty"})


def _left(minutes) -> str:
    return f"còn {minutes} phút" if minutes < 60 else f"còn {minutes // 60} giờ {minutes % 60} phút"


def _today_events(schedule, base) -> list:
    """các mốc còn lại HÔM NAY của task có lập mốc trong ngày; việc lặp lại (Rà soát, lượt mỗi 15 phút) chỉ lấy lần kế tiếp"""
    from web import duty_view
    from web.tasks import task_catalog

    task = task_catalog().get(schedule["task_id"])
    if not task or not task.schedule or not task.schedule.planner:
        return []
    now = datetime.now()                                   # giờ máy server, như bộ hẹn giờ
    try:
        events = task.schedule.planner(schedule["group_id"], now.date()) or []
    except Exception:                                      # lập mốc lỗi không làm hỏng trang Tổng quan
        return []
    fired = duty_view._fired(schedule, now.date())
    out, seen = [], set()
    for ev in sorted(events, key=lambda e: e.get("time") or ""):
        try:
            hh, mm = (int(x) for x in str(ev.get("time")).split(":"))
        except ValueError:
            continue
        moment = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if moment <= now or ev["id"] in fired:
            continue
        kind = re.sub(r"[\d:]+", "", str(ev.get("label") or ev["id"])).strip()   # việc lặp lại (rà soát, lượt mỗi 15') -> lần kế tiếp
        if kind in seen:
            continue
        seen.add(kind)
        minutes = int((moment - now).total_seconds() // 60)
        out.append({**base, "name": f"{base['name']} – {ev.get('label') or ev['id']}", "when": f"{moment:%H:%M} hôm nay",
                    "left": _left(minutes), "at": moment})
    return out


def _user_groups(user_id):
    from web import permissions

    return permissions.user_groups(user_id)
