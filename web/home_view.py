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
    for schedule in scheduler_module.list_schedules():
        if schedule["task_id"] not in task_names or (group_ids is not None and schedule["group_id"] not in group_ids):
            continue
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
    }
    return {"attention": attention, "result_cards": cards, "upcoming": upcoming[:10], "disabled_schedules": disabled,
            "counts": counts, "active_ids": [r["id"] for r in runs if r["status"] in ACTIVE]}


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
