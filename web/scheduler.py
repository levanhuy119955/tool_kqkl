"""Hẹn giờ chạy task tự động (⏰).

- Mỗi task có khai báo `TaskSpec.schedule` được đặt TỐI ĐA 1 lịch cho mỗi nhóm (bảng `schedules`, UNIQUE task + nhóm).
- Chỉ QUẢN TRỊ tạo / sửa / bật / tắt lịch; mỗi lần đổi đều ghi nhật ký và báo 🔔 cho quản trị gốc (HuyLV).
- Lượt hẹn giờ chạy bằng tài khoản ở ô "Chạy bằng tài khoản" (trống = quản trị lưu lịch gần nhất) – giống như người đó
  tự bấm Chạy: dùng mật khẩu Bkav đã xác minh, profile Chrome / Vala của người đó.
- Vòng kiểm tra mỗi 30 giây (giờ máy server): tới giờ -> tạo lượt; lỗi -> tự chạy lại sau N phút (tối đa M lần);
  bỏ qua ngày lễ (danh sách ngày lễ của cấu hình Kiểm tra tỷ lệ đáp ứng); đã có lượt chạy xong cho cùng ngày dữ liệu
  (vd người khác bấm tay) -> bỏ qua, không gửi trùng. Server tắt lúc tới giờ -> bật lại trong 3 tiếng vẫn chạy bù.
- Chạy xong: báo 🔔 kèm file kết quả cho những người ở ô "Gửi file kết quả cho" (họ được tải file của lượt đó).
"""

import json
import logging
import re
import threading
from datetime import date, datetime, timedelta, timezone

from web import config_store, db, settings

logger = logging.getLogger("ppc_web.scheduler")

CHECK_SECONDS = 30
NS_DAILY_HOUR = 6           # giờ tool tạo bảng Tổng hợp NS Phòng 1 của ngày (anh HuyLV 16/11)
EVENT_HOLD_MAX = timedelta(minutes=45)  # mốc trong ngày chờ lượt chính (06:45 + 2 lần chạy lại 10') tối đa chừng này
SUPERSEDE_KINDS = {"chk", "ver"}       # mốc chỉ đọc: lỡ nhiều mốc cùng loại thì chỉ chạy mốc mới nhất
VALA_SENT_RE = re.compile(r"\[VALA\] \[\+\] Đã gửi")   # lượt đã gửi Vala xong thì không tự chạy lại (khỏi gửi trùng)
GRACE = timedelta(hours=3)           # server tắt đúng giờ hẹn: bật lại trong khoảng này thì vẫn chạy bù
WEEKDAY_LABELS = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")
TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")
MAX_NOTIFY = 30


class ScheduleError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now()             # giờ máy server (đặt giờ Việt Nam) – cùng cách worker tính "hôm qua"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------- mất mạng ra ngoài (28/11: web vẫn vào được, mọi lượt timeout tổng đài / CCS, phải khởi động lại máy) ----------
NET_HOSTS = ("voipca.bkav.com", "voipcg.bkav.com", "ccs3.bkav.com", "vala.bkav.com")
NET_CHECK_SECONDS = 300
NET_ALERT_AFTER = timedelta(minutes=10)


def _net_reachable() -> list:
    """host kết nối được (TCP 443, 5 giây / host)"""
    import socket

    ok = []
    for host in NET_HOSTS:
        try:
            socket.create_connection((host, 443), timeout=5).close()
            ok.append(host)
        except OSError:
            pass
    return ok


def _state(key, value=...):
    """đọc (value bỏ trống) / ghi (None = xoá) khóa trong scheduler_state"""
    with db.connect() as conn:
        if value is ...:
            row = conn.execute("SELECT value FROM scheduler_state WHERE key = ?", (key,)).fetchone()
            return row["value"] if row else None
        if value is None:
            conn.execute("DELETE FROM scheduler_state WHERE key = ?", (key,))
        else:
            conn.execute("INSERT OR REPLACE INTO scheduler_state(key, value) VALUES (?, ?)", (key, value))


def net_check(now: datetime | None = None, reachable=None):
    """Mỗi 5 phút: tất cả NET_HOSTS không kết nối được -> ghi lúc bắt đầu mất mạng; có lại -> ghi lần mất mạng gần nhất
    (chỉ khi kéo dài >= NET_ALERT_AFTER, chập chờn 1 lượt thì bỏ qua)"""
    now = now or _now()
    ok = _net_reachable() if reachable is None else reachable
    since = _state("net_down_since")
    if ok:
        if since:
            if now - datetime.fromisoformat(since) >= NET_ALERT_AFTER:
                _state("net_last_outage", json.dumps({"from": since, "to": now.isoformat(timespec="seconds")}))
                logger.warning("Có lại mạng ra ngoài (mất từ %s)", since)
                _notify_outage(datetime.fromisoformat(since), now)
            _state("net_down_since", None)
    elif not since:
        _state("net_down_since", now.isoformat(timespec="seconds"))
        logger.warning("Không kết nối được %s", ", ".join(NET_HOSTS))


def _notify_outage(start: datetime, end: datetime):
    """🔔 cho quản trị gốc = lịch sử các lần mất mạng (băng đỏ chỉ hiện trong ngày)"""
    from web import notifications

    try:
        with db.connect() as conn:
            ids = root_admin_ids(conn)
        notifications.notify(ids, "net_outage", f"🌐 Mất mạng ngoài {start:%H:%M %d/%m} – {end:%H:%M %d/%m}",
                             f"Server không kết nối được {', '.join(NET_HOSTS)} từ {start:%H:%M %d/%m} đến "
                             f"{end:%H:%M %d/%m} – kiểm tra các mốc trực / lượt chạy trong khoảng này.")
    except Exception:
        logger.exception("Không gửi được 🔔 mất mạng")


def net_alert(now: datetime | None = None) -> str:
    """Câu cảnh báo cho Quản trị (băng đỏ đầu trang) – rỗng nếu không có gì"""
    now = now or _now()
    fmt = "%H:%M %d/%m"
    since = _state("net_down_since")
    if since and now - datetime.fromisoformat(since) >= NET_ALERT_AFTER:
        return (f"Server KHÔNG ra được mạng ngoài từ {datetime.fromisoformat(since).strftime(fmt)} "
                f"({', '.join(NET_HOSTS)} đều không kết nối được) – mốc trực / lượt chạy tổng đài, CCS, Vala đang lỗi. "
                "Kiểm tra mạng máy server, cần thì khởi động lại máy.")
    last = _state("net_last_outage")
    if last:
        last = json.loads(last)
        end = datetime.fromisoformat(last["to"])
        if end.date() == now.date():  # chỉ trong ngày; ngày sau xem lại ở 🔔 Thông báo
            return (f"Server đã mất mạng ngoài từ {datetime.fromisoformat(last['from']).strftime(fmt)} đến "
                    f"{end.strftime(fmt)} – kiểm tra các mốc trực / lượt chạy trong khoảng này.")
    return ""


def _parse_time(text):
    match = TIME_RE.match(str(text or "").strip())
    if not match:
        return None
    return datetime.strptime(f"{int(match.group(1)):02d}:{match.group(2)}", "%H:%M").time()


def _local_date(iso_text) -> date | None:
    try:
        moment = datetime.fromisoformat(str(iso_text).replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo:
        moment = moment.astimezone().replace(tzinfo=None)
    return moment.date()


# ------------------------------------------------------------------ tham số
def report_day_before(group_id, today: date) -> date:
    """Từ khóa 'yesterday_skip_hol' (Báo cáo đầu ngày, anh HuyLV chốt 01/12): hôm qua, lùi qua ngày lễ – lượt sau lễ báo
    cáo bù ngày làm việc trước lễ (ngày lễ lấy số ở tab Lịch trực lễ). Lùi qua cả Thứ 7: số Thứ 7 do task Số liệu HTKH
    Thứ 7 lo. Hôm qua không phải lễ / Thứ 7 -> đúng như 'yesterday'"""
    day = today - timedelta(days=1)
    for _ in range(31):         # chặn vòng lặp nếu danh sách lễ lỗi
        if day.weekday() != 5 and not is_holiday(group_id, day):
            return day
        day -= timedelta(days=1)
    return today - timedelta(days=1)


def resolve_params(task, params, today: date, group_id=None) -> dict:
    """Đổi các giá trị tương đối ('yesterday', 'last_saturday', 'last_month'...) thành ngày cụ thể theo `today`
    – cùng quy tắc với worker (_parse_params) để so trùng và hiện 'lượt tới sẽ báo cáo ngày ...'.
    'yesterday_skip_hol' cần group_id (ngày lễ theo nhóm); lượt hẹn giờ đổi nó ra ngày cụ thể trước khi tạo (fire)"""
    out = {}
    for param in task.params:
        value = (params or {}).get(param.id, param.default)
        if param.type == "date" and isinstance(value, str):
            if value in ("", "today"):
                value = today
            elif value == "yesterday":
                value = today - timedelta(days=1)
            elif value == "yesterday_skip_hol":
                value = report_day_before(group_id, today)
            elif value == "last_saturday":
                value = today - timedelta(days=(today.weekday() - 5) % 7 or 7)
            else:
                try:
                    value = date.fromisoformat(value)
                except ValueError:
                    pass
        elif param.type == "month_year" and value == "last_month":
            value = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1).strftime("%Y-%m")
        out[param.id] = value.isoformat() if isinstance(value, date) else value
    return out


def editable_params(task):
    """Tham số chỉnh được trong lịch: bỏ file / mật khẩu (lịch không tải file, không lưu mật khẩu) và tham số cố định"""
    fixed = task.schedule.fixed_params if task.schedule else {}
    return [p for p in task.params if p.type not in ("files", "password") and p.id not in fixed]


def param_label(task, param_id, value) -> str:
    param = next((p for p in task.params if p.id == param_id), None)
    label = param.label if param else param_id
    if isinstance(value, bool):
        value = "có" if value else "không"
    return f"{label}: {value if value not in ('', None) else '(trống)'}"


# ------------------------------------------------------------------ đọc / ghi lịch
def _row_to_dict(row):
    if not row:
        return None
    item = dict(row)
    for key, default in (("days", []), ("params_json", {}), ("notify_accs", [])):
        try:
            item[key] = json.loads(item.get(key) or json.dumps(default))
        except json.JSONDecodeError:
            item[key] = default
    item["params"] = item.pop("params_json")
    item["enabled"] = bool(item["enabled"])
    item["skip_holidays"] = bool(item["skip_holidays"])
    return item


def get_schedule(task_id, group_id):
    with db.connect() as conn:
        row = conn.execute(
            """SELECT s.*, u.acc AS updated_by_acc FROM schedules s LEFT JOIN users u ON u.id = s.updated_by
               WHERE s.task_id = ? AND s.group_id = ?""",
            (task_id, group_id),
        ).fetchone()
    return _row_to_dict(row)


def list_schedules():
    from web.tasks import task_catalog

    catalog = task_catalog()
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT s.*, u.acc AS updated_by_acc, g.name AS group_name, r.status AS last_run_status
               FROM schedules s LEFT JOIN users u ON u.id = s.updated_by
               LEFT JOIN groups g ON g.id = s.group_id LEFT JOIN runs r ON r.id = s.last_run_id
               ORDER BY s.task_id, g.name"""
        ).fetchall()
    out = []
    for row in rows:
        item = _row_to_dict(row)
        task = catalog.get(item["task_id"])
        item["task_name"] = task.name if task else item["task_id"]
        item["next_run"] = next_run_text(item, task)
        out.append(item)
    return out


def default_schedule(task, group_id):
    spec = task.schedule
    return {
        "id": None, "task_id": task.id, "group_id": group_id, "enabled": False,
        "days": list(spec.default_days), "run_time": spec.default_time, "stop_time": spec.default_stop_time,
        "skip_holidays": spec.skip_holidays, "retry_count": spec.retry_count, "retry_minutes": spec.retry_minutes,
        "params": {p.id: p.default for p in editable_params(task)}, "run_as_acc": "", "notify_accs": [],
        "updated_by_acc": "", "updated_at": "", "last_run_id": None, "last_note": "", "last_fire_key": "",
    }


def _user_by_acc(conn, acc):
    return conn.execute(
        "SELECT * FROM users WHERE acc = ? COLLATE NOCASE AND status = 'active'", (str(acc).strip(),)
    ).fetchone()


def _can_use(conn, user_row, group_id, task_id) -> bool:
    if user_row["is_admin"]:
        return True
    row = conn.execute(
        "SELECT can_use FROM member_task_perms WHERE user_id = ? AND group_id = ? AND task_id = ?",
        (user_row["id"], group_id, task_id),
    ).fetchone()
    return bool(row and row["can_use"])


def root_admin_ids(conn) -> set:
    return {row["id"] for row in conn.execute(
        "SELECT id FROM users WHERE acc = ? COLLATE NOCASE AND status = 'active'", (settings.BOOTSTRAP_ADMIN,)
    ).fetchall()}


def save_schedule(task, group_id, data, admin):
    """Kiểm tra + lưu lịch (chỉ quản trị gọi). Trả về (lịch đã lưu, danh sách thay đổi)"""
    from web import notifications

    if not task.schedule:
        raise ScheduleError("Task này chưa hỗ trợ hẹn giờ.")
    if not isinstance(data, dict):
        raise ScheduleError("Dữ liệu lịch không hợp lệ.")
    spec = task.schedule
    enabled = bool(data.get("enabled"))
    try:
        days = sorted({int(d) for d in data.get("days") or []})
    except (TypeError, ValueError) as exc:
        raise ScheduleError("Ngày chạy không hợp lệ.") from exc
    if any(d < 0 or d > 6 for d in days):
        raise ScheduleError("Ngày chạy không hợp lệ.")
    if enabled and not days:
        raise ScheduleError("Chọn ít nhất 1 ngày chạy trong tuần.")
    run_time = str(data.get("run_time") or "").strip()
    if not _parse_time(run_time):
        raise ScheduleError("Giờ chạy phải dạng HH:MM, vd 08:00.")
    stop_time = str(data.get("stop_time") or "").strip()
    if task.kind == "continuous":
        if enabled and not _parse_time(stop_time):
            raise ScheduleError("Task chạy liên tục cần giờ tắt dạng HH:MM, vd 21:30.")
        if stop_time and _parse_time(stop_time) <= _parse_time(run_time):
            raise ScheduleError("Giờ tắt phải sau giờ chạy (trong cùng ngày).")
    elif spec.end_time_help:
        if stop_time and not _parse_time(stop_time):
            raise ScheduleError("Giờ kết thúc phải dạng HH:MM, vd 17:30.")
        if stop_time and _parse_time(stop_time) <= _parse_time(run_time):
            raise ScheduleError("Giờ kết thúc phải sau giờ bắt đầu (trong cùng ngày).")
    else:
        stop_time = ""
    try:
        retry_count = int(data.get("retry_count", spec.retry_count))
        retry_minutes = int(data.get("retry_minutes", spec.retry_minutes))
    except (TypeError, ValueError) as exc:
        raise ScheduleError("Số lần / số phút chạy lại phải là số.") from exc
    if not 0 <= retry_count <= 3:
        raise ScheduleError("Chạy lại khi lỗi: 0 - 3 lần.")
    if not 5 <= retry_minutes <= 120:
        raise ScheduleError("Chạy lại sau 5 - 120 phút.")
    raw_params = data.get("params") if isinstance(data.get("params"), dict) else {}
    params = {}
    for param in editable_params(task):
        value = raw_params.get(param.id, param.default)
        if param.type == "bool":
            value = bool(value)
        elif param.type == "number":
            try:
                value = int(value)
            except (TypeError, ValueError) as exc:
                raise ScheduleError(f"{param.label} phải là số.") from exc
        elif value is None:
            value = ""
        else:
            value = str(value).strip()[:500]
            if param.type == "select" and param.options and value not in param.options:
                raise ScheduleError(f"{param.label}: giá trị không hợp lệ.")
        params[param.id] = value
    run_as_acc = str(data.get("run_as_acc") or "").strip()
    notify_accs = data.get("notify_accs") or []
    if isinstance(notify_accs, str):
        notify_accs = re.split(r"[;,\s]+", notify_accs)
    notify_accs = [str(a).strip() for a in notify_accs if str(a).strip()]
    with db.connect() as conn:
        if run_as_acc:
            row = _user_by_acc(conn, run_as_acc)
            if not row:
                raise ScheduleError(f"Không có tài khoản đang hoạt động '{run_as_acc}' trên web "
                                    "(người đó phải đăng nhập web ít nhất 1 lần).")
            if not _can_use(conn, row, group_id, task.id):
                raise ScheduleError(f"{row['acc']} chưa có quyền dùng task này trong nhóm - cấp quyền trước.")
            run_as_acc = row["acc"]
        clean_notify = []
        for acc in notify_accs[:MAX_NOTIFY]:
            row = _user_by_acc(conn, acc)
            if not row:
                raise ScheduleError(f"Gửi file kết quả cho: không có tài khoản '{acc}' trên web "
                                    "(người đó phải đăng nhập web ít nhất 1 lần).")
            if row["acc"] not in clean_notify:
                clean_notify.append(row["acc"])
        old = get_schedule(task.id, group_id)
        now = _utc_now()
        values = (int(enabled), json.dumps(days), run_time, stop_time, int(bool(data.get("skip_holidays", True))),
                  retry_count, retry_minutes, json.dumps(params, ensure_ascii=False), run_as_acc,
                  json.dumps(clean_notify), admin["id"], now)
        if old:
            conn.execute(
                """UPDATE schedules SET enabled = ?, days = ?, run_time = ?, stop_time = ?, skip_holidays = ?,
                   retry_count = ?, retry_minutes = ?, params_json = ?, run_as_acc = ?, notify_accs = ?,
                   updated_by = ?, updated_at = ?, paused_reason = '' WHERE id = ?""",
                (*values, old["id"]),
            )
        else:
            conn.execute(
                """INSERT INTO schedules (enabled, days, run_time, stop_time, skip_holidays, retry_count,
                   retry_minutes, params_json, run_as_acc, notify_accs, updated_by, updated_at,
                   task_id, group_id, created_by, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (*values, task.id, group_id, admin["id"], now),
            )
        group = conn.execute("SELECT name FROM groups WHERE id = ?", (group_id,)).fetchone()
        roots = root_admin_ids(conn)
        run_as_row = _user_by_acc(conn, run_as_acc) if run_as_acc else None
    saved = get_schedule(task.id, group_id)
    changes = describe_changes(task, old, saved)
    group_name = group["name"] if group else str(group_id)
    detail = f"{task.name} · nhóm {group_name}: " + ("; ".join(changes) if changes else "lưu lại, không đổi gì")
    db.audit(admin["id"], "schedule_saved", task.id, detail[:900])
    if changes:
        notifications.notify(
            roots - {admin["id"]} if roots - {admin["id"]} else set(),
            "schedule_changed", f"⏰ {admin['acc']} vừa đổi lịch hẹn giờ: {task.name}",
            detail[:1500], f"/tasks/{task.id}?tab=schedule&group_id={group_id}", ("schedule", saved["id"]),
        )
        if run_as_row and run_as_row["id"] != admin["id"] and (not old or old.get("run_as_acc") != run_as_acc):
            notifications.notify(
                {run_as_row["id"]}, "schedule_changed", f"⏰ Lịch hẹn giờ '{task.name}' sẽ chạy bằng tài khoản của bạn",
                f"{admin['acc']} đặt lịch {task.name} (nhóm {group_name}) chạy bằng tài khoản {run_as_acc}: "
                "đăng nhập CCS / Vala và gửi tin dưới tên bạn. Đổi mật khẩu Bkav thì cần đăng nhập web lại 1 lần.",
                f"/tasks/{task.id}?tab=schedule&group_id={group_id}", ("schedule", saved["id"]),
            )
    return saved, changes


def describe_changes(task, old, new) -> list:
    def days_text(days):
        return ", ".join(WEEKDAY_LABELS[d] for d in days) or "(chưa chọn)"

    if not old:
        return ["tạo lịch mới" + (" (BẬT)" if new["enabled"] else " (đang tắt)") +
                f": {days_text(new['days'])} lúc {new['run_time']}"]
    out = []
    if old["enabled"] != new["enabled"]:
        out.append("BẬT lịch" if new["enabled"] else "TẮT lịch")
    if old["days"] != new["days"]:
        out.append(f"ngày chạy {days_text(old['days'])} → {days_text(new['days'])}")
    for key, label in (("run_time", "giờ chạy"), ("stop_time", "giờ tắt"), ("retry_count", "số lần chạy lại"),
                       ("retry_minutes", "chạy lại sau (phút)"), ("run_as_acc", "chạy bằng tài khoản")):
        if str(old.get(key) or "") != str(new.get(key) or ""):
            out.append(f"{label} '{old.get(key) or 'mặc định'}' → '{new.get(key) or 'mặc định'}'")
    if old["skip_holidays"] != new["skip_holidays"]:
        out.append("bỏ qua ngày lễ: " + ("có" if new["skip_holidays"] else "không"))
    if old["notify_accs"] != new["notify_accs"]:
        out.append("gửi file cho: " + (", ".join(new["notify_accs"]) or "(không ai)"))
    for key in set(old["params"]) | set(new["params"]):
        if old["params"].get(key) != new["params"].get(key):
            out.append(param_label(task, key, new["params"].get(key)))
    return out


# ------------------------------------------------------------------ ngày lễ / lần chạy tới
def _holidays(group_id) -> list:
    """Ngày lễ của nhóm: ⚙ Cấu hình chung (tầng chung của nhóm → hệ thống → mặc định)"""
    from web import common_config

    try:
        days = common_config.load(group_id)["holidays"]
        _HOLIDAY_CACHE[group_id] = days
        return days
    except Exception:
        # đọc lỗi (CSDL đang khóa...) -> dùng danh sách đọc được lần trước + ghi log; trước 11/11 trả [] im lặng
        # -> lượt hẹn giờ 'bỏ qua ngày lễ' vẫn chạy vào ngày lễ (M4 báo cáo kiến trúc)
        logger.exception("Không đọc được ngày lễ nhóm %s – dùng danh sách lần trước.", group_id)
        return _HOLIDAY_CACHE.get(group_id, [])


_HOLIDAY_CACHE = {}


def is_holiday(group_id, day: date) -> bool:
    for item in _holidays(group_id):
        match = re.match(r"^\s*(\d{1,2})/(\d{1,2})(?:/(\d{4}))?\s*$", item)
        if match and int(match.group(1)) == day.day and int(match.group(2)) == day.month \
                and (not match.group(3) or int(match.group(3)) == day.year):
            return True
    return False


def next_fire(schedule, after: datetime | None = None):
    """Lần chạy kế tiếp (datetime) trong 21 ngày tới; None nếu lịch tắt / chưa chọn ngày"""
    if not schedule or not schedule.get("enabled") or not schedule.get("days"):
        return None
    at = _parse_time(schedule.get("run_time"))
    if not at:
        return None
    now = after or _now()
    for offset in range(0, 22):
        day = now.date() + timedelta(days=offset)
        if day.weekday() not in schedule["days"]:
            continue
        moment = datetime.combine(day, at)
        if offset == 0 and (moment <= now or schedule.get("last_fire_key") == day.isoformat()):
            continue
        if schedule.get("skip_holidays") and is_holiday(schedule["group_id"], day):
            continue
        return moment
    return None


def next_run_text(schedule, task=None) -> str:
    moment = next_fire(schedule)
    if not moment:
        return "Lịch đang tắt" if not (schedule or {}).get("enabled") else "Không có lần chạy trong 3 tuần tới"
    text = f"{WEEKDAY_LABELS[moment.weekday()]} {moment:%d/%m/%Y %H:%M}"
    if task:
        resolved = resolve_params(task, {**schedule.get("params", {}), **task.schedule.fixed_params}, moment.date(),
                                  schedule.get("group_id"))
        for pid in task.schedule.dedupe_params:
            value = resolved.get(pid)
            try:
                value = date.fromisoformat(value).strftime("%d/%m/%Y")
            except (TypeError, ValueError):
                pass
            text += f" → {param_label(task, pid, value)}"
    return text


# ------------------------------------------------------------------ dùng chung (hẹn giờ + lượt tự gọi)
def find_completed_run(task, group_id, params, keys, today: date | None = None, days: int = 3):
    """Lượt cùng task, cùng nhóm đã chạy XONG trong `days` ngày qua cho cùng giá trị các tham số `keys`
    (đổi 'hôm qua' / 'today'... ra ngày theo ngày lượt đó chạy). Không có keys -> None"""
    if not keys:
        return None
    today = today or _now().date()
    wanted = resolve_params(task, params, today, group_id)
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT r.id, r.params_json, r.created_at, r.started_at, u.acc FROM runs r
               JOIN users u ON u.id = r.user_id
               WHERE r.task_id = ? AND r.group_id IS ? AND r.status = 'completed' AND r.created_at >= ?
               ORDER BY r.id DESC""",
            (task.id, group_id, since),
        ).fetchall()
    for row in rows:
        try:
            got_params = json.loads(row["params_json"] or "{}")
        except json.JSONDecodeError:
            continue
        ran_on = _local_date(row["started_at"] or row["created_at"]) or today
        got = resolve_params(task, got_params, ran_on, group_id)
        if all(got.get(k) == wanted.get(k) for k in keys):
            return row
    return None


def notify_shared_files(run, task_name, link_for=None):
    """🔔 kèm nút tải file kết quả cho những người được chia sẻ lượt (trừ người chạy – họ đã có 🔔 hoàn tất)"""
    from web import notifications
    from web.runner.manager import run_manager

    share_ids = set(run.get("share_user_ids") or []) - {run["user_id"]}
    files = run_manager.files(run["id"])
    if not share_ids or not files:
        return
    if link_for is None:
        link_for = {}
        with db.connect() as conn:
            for uid in share_ids:
                user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
                ok = user and _can_use(conn, user, run["group_id"], run["task_id"])
                link_for[uid] = f"/tasks/{run['task_id']}?run={run['id']}" if ok else ""
    names = ", ".join(f["name"] for f in files[:5]) + (" ..." if len(files) > 5 else "")
    for uid in share_ids:
        notifications.notify(
            {uid}, "run_files", f"📎 {task_name} · lượt #{run['id']} – file kết quả",
            f"{run.get('summary') or 'Đã chạy xong.'} · File: {names}",
            link_for.get(uid, ""), ("run", run["id"]),
        )


def upcoming(minutes: int = 30, now: datetime | None = None) -> list:
    """Việc hẹn giờ sẽ chạy trong N phút tới (lượt chính + mốc trong ngày) -> [(giờ, tên task, nhãn)] – để biết lúc nào
    khởi động lại server không làm lỡ mốc"""
    from web.tasks import task_catalog

    now = now or _now()
    end = now + timedelta(minutes=minutes)
    catalog = task_catalog()
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM schedules WHERE enabled = 1").fetchall()
    out = []
    for row in rows:
        schedule = _row_to_dict(row)
        task = catalog.get(schedule["task_id"])
        if not task or not task.schedule:
            continue
        at = _parse_time(schedule["run_time"])
        if at and now.weekday() in schedule["days"] and now <= datetime.combine(now.date(), at) <= end:
            out.append((schedule["run_time"], task.name, "lượt chính"))
        for ev in (task.schedule.planner(schedule["group_id"], now.date()) or []) if task.schedule.planner else []:
            at = _parse_time(ev.get("time"))
            if at and now <= datetime.combine(now.date(), at) <= end:
                out.append((ev["time"], task.name, ev.get("label", ev.get("id", ""))))
    return sorted(out)


def _last_run_bad_pwd(conn, schedule_id) -> bool:
    """Lượt gần nhất của lịch lỗi vì sai mật khẩu Bkav (worker ghi lỗi này) -> xác nhận cờ 'đăng nhập lại' là thật"""
    row = conn.execute("SELECT status, error FROM runs WHERE schedule_id = ? ORDER BY id DESC LIMIT 1",
                       (schedule_id,)).fetchone()
    return bool(row and row["status"] == "failed" and str(row["error"] or "").startswith("Mật khẩu Bkav đã thay đổi"))


def paused_schedules(group_id) -> list:
    """[(tên task, lý do)] các lịch của nhóm bị TỰ tạm dừng (có paused_reason) mà chưa ai bật lại"""
    from web.tasks import task_catalog

    catalog = task_catalog()
    with db.connect() as conn:
        rows = conn.execute("SELECT task_id, paused_reason FROM schedules WHERE group_id IS ? AND enabled = 0 "
                            "AND COALESCE(paused_reason, '') != '' ORDER BY id", (group_id,)).fetchall()
    return [(getattr(catalog.get(r["task_id"]), "name", r["task_id"]), r["paused_reason"]) for r in rows]


def _sent_vala(run_id) -> bool:
    """Log lượt có dòng gửi Vala thành công (vd lượt bị ngắt vì khởi động lại SAU khi đã gửi báo cáo)"""
    from web.runner.manager import run_manager

    return any(VALA_SENT_RE.search(str(line.get("text", ""))) for line in run_manager.log_tail(run_id, 5000))


def _kicked(run_id) -> bool:
    """Lượt bị CCS đá phiên giữa chừng (ccs_common.keep_ccs_session ghi dấu vào log)"""
    from ccs_common import CCS_KICK_MARK
    from web.runner.manager import run_manager

    return any(CCS_KICK_MARK in str(line.get("text", "")) for line in run_manager.log_tail(run_id, 5000))


def _retry_plan(schedule, run_id, done):
    """(được chạy lại?, số phút chờ). Lỗi vì mất phiên CCS: thêm 1 lần ngoài số lần thử lại, chờ tối đa 2 phút"""
    kicked = _kicked(run_id)
    limit = schedule["retry_count"] + (1 if kicked else 0)
    return done < limit, (min(schedule["retry_minutes"], 2) if kicked else schedule["retry_minutes"])


# ------------------------------------------------------------------ vòng hẹn giờ
class Scheduler:
    def __init__(self):
        self._thread = None
        self._stop = threading.Event()
        self._lock = threading.Lock()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="ppc-scheduler", daemon=True)
        self._thread.start()
        # luồng riêng: kiểm tra mạng có thể mất ~20 giây, không làm trễ vòng hẹn giờ
        threading.Thread(target=self._net_loop, name="ppc-netcheck", daemon=True).start()

    def _net_loop(self):
        while not self._stop.wait(NET_CHECK_SECONDS):
            try:
                net_check()
            except Exception:
                logger.exception("Net check failed")

    def shutdown(self):
        self._stop.set()

    def _loop(self):
        self._stop.wait(10)                       # chờ bộ chạy khởi động xong
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:                     # không để 1 lỗi làm chết vòng hẹn giờ
                logger.exception("Scheduler tick failed")
            self._stop.wait(CHECK_SECONDS)

    def tick(self, now: datetime | None = None):
        from web.tasks import task_catalog

        from web.runner.manager import maintenance_since

        now = now or _now()
        catalog = task_catalog()
        previous = self._heartbeat()
        if maintenance_since():
            return              # chuẩn bị khởi động lại: không tạo lượt; bật lại server thì mốc / lịch lỡ chạy bù như thường
        self._ns_daily(now)
        with db.connect() as conn:
            rows = conn.execute("SELECT * FROM schedules WHERE enabled = 1").fetchall()
        # tạo lượt theo mức ưu tiên của task (server bật lại -> Lập kế hoạch tạo trước Báo cáo đầu ngày); bộ chạy cũng xếp theo mức này
        rows = sorted(rows, key=lambda r: (getattr(catalog.get(r["task_id"]), "priority", 50), r["id"]))
        for row in rows:
            schedule = _row_to_dict(row)
            task = catalog.get(schedule["task_id"])
            if not task or not task.schedule:
                continue
            with self._lock:
                if previous and previous.date() < now.date():
                    self._report_missed_days(task, schedule, previous, now)
                self._handle(task, schedule, now)
        self._heartbeat(now)

    def _ns_daily(self, now):
        """Từ 06:00 mỗi ngày (1 lần / ngày): tạo bảng Tổng hợp NS Phòng 1 hôm nay cho mọi nhóm đã có bảng (copy ngày trước;
        Thứ 7 theo lịch đã chốt; CN / lễ bỏ qua) – có trước Báo cáo đầu ngày. Thứ 5: tạo sẵn tuần Chấm công mới.
        Lỗi không ảnh hưởng hẹn giờ"""
        if now.hour < NS_DAILY_HOUR or getattr(self, "_ns_day", None) == now.date():
            return
        self._ns_day = now.date()
        from web import ns_store

        with db.connect() as conn:
            group_ids = [row["id"] for row in conn.execute("SELECT id FROM groups").fetchall()]
        for group_id in group_ids:
            try:
                if ns_store.load(group_id):         # nhóm chưa dùng tab này -> không tạo
                    ns_store.ensure_day(group_id, now.date(), by="tool")
            except Exception:
                logger.exception("Không tạo được bảng nhân sự ngày %s (nhóm %s)", now.date(), group_id)
        if now.weekday() == 3:      # Thứ 5: tạo sẵn tuần Chấm công mới (Thứ 6 -> Thứ 5) cho nhóm đã dùng tab Chấm công
            from web import cham_cong_store, server

            for group_id in group_ids:
                try:
                    if cham_cong_store.load(group_id):
                        server.cc_prepare_weeks(group_id, now.date())
                except Exception:
                    logger.exception("Không tạo được tuần Chấm công mới (nhóm %s)", group_id)

    def _heartbeat(self, now: datetime | None = None):
        """Lần kiểm tra gần nhất của vòng hẹn giờ (giờ server). now -> ghi; không truyền -> đọc (None nếu chưa có)"""
        with db.connect() as conn:
            if now is not None:
                conn.execute("INSERT OR REPLACE INTO scheduler_state(key, value) VALUES ('last_tick', ?)",
                             (now.isoformat(timespec="seconds"),))
                return now
            row = conn.execute("SELECT value FROM scheduler_state WHERE key = 'last_tick'").fetchone()
        try:
            return datetime.fromisoformat(row["value"]) if row else None
        except ValueError:
            return None

    def _report_missed_days(self, task, schedule, previous, now):
        """Server tắt qua ngày (lần kiểm tra trước ở ngày cũ): các ngày lẽ ra phải chạy mà server không chạy lúc tới giờ
        -> KHÔNG chạy bù, gửi 1 🔔 tổng hợp để quản trị quyết định chạy tay. (Hôm nay vẫn theo luật chạy bù trong 3 tiếng.)"""
        at = _parse_time(schedule["run_time"])
        if not at:
            return
        try:
            saved_at = datetime.fromisoformat(str(schedule.get("updated_at")).replace("Z", "+00:00"))
            saved_at = saved_at.astimezone().replace(tzinfo=None) if saved_at.tzinfo else saved_at
        except ValueError:
            saved_at = previous
        missed = []
        day = previous.date()
        while day < now.date():
            moment = datetime.combine(day, at)
            if (day.weekday() in schedule["days"] and moment > previous and moment > saved_at
                    and schedule.get("last_fire_key") != day.isoformat()
                    and not (schedule["skip_holidays"] and is_holiday(schedule["group_id"], day))):
                missed.append(day)
            day += timedelta(days=1)
        if not missed:
            return
        names = ", ".join(f"{WEEKDAY_LABELS[d.weekday()]} {d:%d/%m}" for d in missed)
        down_from = f"{previous:%H:%M %d/%m}"
        note = f"LỠ LỊCH (server tắt từ khoảng {down_from}): {names} – không chạy bù."
        self._note(schedule, note)
        db.audit(schedule.get("updated_by"), "schedule_missed", task.id, note[:900])
        self._notify_owner(
            schedule, task, f"⏰ Lỡ lịch {task.name}: {names}",
            f"Server không chạy lúc tới giờ hẹn {schedule['run_time']} các ngày: {names} (lần kiểm tra cuối trước khi "
            f"tắt: {down_from}). Lịch KHÔNG tự chạy bù các ngày này – cần thì vào task bấm Chạy tay, chọn đúng ngày.",
        )

    def _note(self, schedule, note, **fields):
        sets = ", ".join(f"{key} = ?" for key in fields)
        with db.connect() as conn:
            conn.execute(
                f"UPDATE schedules SET last_note = ?{', ' + sets if sets else ''} WHERE id = ?",
                (note[:500], *fields.values(), schedule["id"]),
            )

    def _notify_owner(self, schedule, task, title, body, kind="schedule_note"):
        from web import notifications

        with db.connect() as conn:
            ids = root_admin_ids(conn)
            if schedule.get("updated_by"):
                ids.add(schedule["updated_by"])
        notifications.notify(ids, kind, title, body[:1500],
                             f"/tasks/{task.id}?tab=schedule&group_id={schedule['group_id']}", ("schedule", schedule["id"]))

    def _handle(self, task, schedule, now):
        # lượt chính trước (vd Lập kế hoạch 06:45 trả tổng đài về mặc định), mốc trong ngày sau
        self._handle_main(task, schedule, now)
        if task.schedule.planner:
            try:
                self._handle_events(task, schedule, now)
            except Exception:
                logger.exception("Planner events failed for schedule %s", schedule["id"])

    @staticmethod
    def _main_unsettled(schedule, now) -> bool:
        """Lượt chính hôm nay còn chờ / chạy / sắp chạy lại sau lỗi -> mốc trong ngày chờ nó xong, không chạy chồng"""
        from web.runner.manager import run_manager

        with db.connect() as conn:
            fresh = _row_to_dict(conn.execute("SELECT * FROM schedules WHERE id = ?", (schedule["id"],)).fetchone())
        if not fresh or fresh.get("last_fire_key") != now.date().isoformat() or not fresh.get("last_run_id"):
            return False
        run = run_manager.get_run(fresh["last_run_id"])
        if not run:
            return False
        if run["status"] in ("queued", "running", "paused", "stopping", "waiting_input"):
            return True
        return run["status"] == "failed" and _retry_plan(fresh, run["id"], fresh["retry_done"])[0]

    def _event_state(self, schedule, day, value=None):
        key = f"events:{schedule['id']}:{day.isoformat()}"
        with db.connect() as conn:
            if value is not None:
                conn.execute("INSERT OR REPLACE INTO scheduler_state(key, value) VALUES (?, ?)",
                             (key, json.dumps(value, ensure_ascii=False)))
                return value
            row = conn.execute("SELECT value FROM scheduler_state WHERE key = ?", (key,)).fetchone()
        try:
            return json.loads(row["value"]) if row else {}
        except (TypeError, ValueError):
            return {}

    @staticmethod
    def _active_run_id(task, schedule):
        """lượt của task + nhóm này đang chờ / chạy / tạm dừng (nếu có)"""
        with db.connect() as conn:
            row = conn.execute(
                """SELECT id FROM runs WHERE task_id = ? AND group_id = ?
                   AND status IN ('queued','running','paused','stopping','waiting_input') ORDER BY id LIMIT 1""",
                (task.id, schedule["group_id"]),
            ).fetchone()
        return row["id"] if row else None

    def _handle_events(self, task, schedule, now):
        """Mốc trong ngày do task lập (vd Tự động cấu hình trực: trước giờ ca 30 phút). Tới giờ -> tạo lượt; lỗi -> chạy lại
        sau retry_minutes (tối đa retry_count lần); quá 2 tiếng mà server không chạy -> bỏ (đã quá giờ ca)"""
        from web.runner.manager import run_manager

        today = now.date()
        events = task.schedule.planner(schedule["group_id"], today) or []
        if not events:
            return
        fired = self._event_state(schedule, today)
        changed = False
        hold = None
        # Server không chạy qua nhiều mốc CHỈ ĐỌC cùng loại (rà soát 'chk:', kiểm tra lại 'ver:'): chỉ chạy mốc mới nhất,
        # các mốc cũ hơn ghi 'gộp'. Mốc cấu hình (thêm / gỡ SML, ghi dòng ca CCS, Work 59) vẫn chạy đủ theo thứ tự.
        latest = {}
        for ev in events:
            at = _parse_time(ev.get("time"))
            kind = str(ev.get("id", "")).split(":", 1)[0]
            if at and kind in SUPERSEDE_KINDS and ev["id"] not in fired and datetime.combine(today, at) <= now:
                if kind not in latest or ev["time"] > latest[kind]["time"]:
                    latest[kind] = ev
        for ev in events:
            kind = str(ev.get("id", "")).split(":", 1)[0]
            if kind in latest and ev is not latest[kind] and ev["id"] not in fired and ev.get("time", "") < latest[kind]["time"]:
                fired[ev["id"]] = {"skipped": f"gộp vào mốc {latest[kind]['time']} (server không chạy lúc tới giờ)"}
                changed = True
        for ev in events:
            at = _parse_time(ev.get("time"))
            if not at:
                continue
            moment = datetime.combine(today, at)
            info = fired.get(ev["id"])
            if info is None:
                if now < moment:
                    continue
                if hold is None:
                    hold = self._main_unsettled(schedule, now)
                if hold and now - moment <= EVENT_HOLD_MAX:
                    continue                      # chờ lượt chính (tối đa EVENT_HOLD_MAX), rồi chạy mốc dù lượt chính chưa xong
                if now - moment > timedelta(hours=2):
                    fired[ev["id"]] = {"skipped": "quá giờ (server không chạy lúc tới mốc)"}
                    changed = True
                    continue
                busy = self._active_run_id(task, schedule) if task.schedule.skip_if_running else None
                if busy:
                    # lượt quét lặp (vd Gán thư mỗi 15 phút): lượt trước chưa xong -> bỏ mốc này, không xếp hàng chồng
                    fired[ev["id"]] = {"skipped": f"lượt #{busy} trước đó chưa xong"}
                    changed = True
                    continue
                run = self.fire(task, schedule, now, reason=f"mốc {ev['time']} – {ev.get('label', ev['id'])}",
                                params_override=ev.get("params") or {}, event=True)
                fired[ev["id"]] = {"run": run["id"] if run else None, "attempts": 1}
                changed = True
                continue
            run_id = info.get("run")
            if not run_id or info.get("attempts", 1) > schedule["retry_count"] + 1:
                continue
            run = run_manager.get_run(run_id)
            if not run or run["status"] != "failed":
                continue
            allowed, wait = _retry_plan(schedule, run_id, info.get("attempts", 1) - 1)
            if not allowed:
                continue
            try:
                ended = datetime.fromisoformat(str(run.get("ended_at")).replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
            except ValueError:
                continue
            if now < ended + timedelta(minutes=wait):
                continue
            if _sent_vala(run_id):
                fired[ev["id"]] = {**info, "attempts": schedule["retry_count"] + 1,
                                   "skipped": f"không chạy lại – lượt #{run_id} đã gửi Vala trước khi lỗi"}
                changed = True
                continue
            new = self.fire(task, schedule, now, reason=f"chạy lại mốc {ev['time']} (lần {info['attempts']})",
                            params_override=ev.get("params") or {}, event=True)
            fired[ev["id"]] = {"run": new["id"] if new else None, "attempts": info.get("attempts", 1) + 1}
            changed = True
        if changed:
            self._event_state(schedule, today, fired)

    def _handle_main(self, task, schedule, now):
        today = now.date()
        key = today.isoformat()
        at = _parse_time(schedule["run_time"])
        if not at:
            return
        # Task liên tục: tới giờ tắt -> dừng MỌI lượt của task trong nhóm bắt đầu trước giờ tắt hôm nay (cả lượt chạy tay:
        # 09/11 lượt Mail AI chạy tay #787 chạy xuyên T7 / CN vì trước đây chỉ lượt do lịch bật mới bị tắt)
        if task.kind == "continuous" and schedule.get("stop_time") and now.time() >= _parse_time(schedule["stop_time"]):
            self._stop_overtime(task, schedule, now)
            if schedule.get("last_fire_key") == key:
                return
        if schedule.get("last_fire_key") == key:
            self._maybe_retry(task, schedule, now)
            self._maybe_resume(task, schedule, now)
            return
        if today.weekday() not in schedule["days"]:
            return
        fire_at = datetime.combine(today, at)
        if now < fire_at:
            return
        if task.kind == "continuous" and schedule.get("stop_time") and now.time() >= _parse_time(schedule["stop_time"]):
            self._note(schedule, f"{today:%d/%m}: server bật lại sau giờ tắt - không chạy.", last_fire_key=key)
            return
        if now - fire_at > GRACE and task.kind != "continuous":
            self._note(schedule, f"{today:%d/%m}: LỠ LỊCH (server không chạy lúc {schedule['run_time']}).",
                       last_fire_key=key)
            self._notify_owner(schedule, task, f"⏰ Lỡ lịch: {task.name} ngày {today:%d/%m/%Y}",
                               f"Lúc {schedule['run_time']} server không chạy (tắt / khởi động lại) và đã quá "
                               f"{int(GRACE.total_seconds() // 3600)} tiếng -> không chạy bù. Bấm Chạy tay nếu cần.")
            return
        if schedule["skip_holidays"] and is_holiday(schedule["group_id"], today):
            self._note(schedule, f"{today:%d/%m}: ngày lễ - không chạy.", last_fire_key=key)
            return
        self.fire(task, schedule, now, reason="đúng giờ hẹn")

    def _stop_overtime(self, task, schedule, now):
        """Dừng lượt (hẹn giờ hoặc chạy tay) của task liên tục trong nhóm, tạo TRƯỚC giờ tắt hôm nay"""
        from web.runner.manager import run_manager

        cutoff = datetime.combine(now.date(), _parse_time(schedule["stop_time"]))
        with db.connect() as conn:
            rows = conn.execute(
                """SELECT id, created_at FROM runs WHERE task_id = ? AND group_id IS ?
                   AND status IN ('queued','running','paused','waiting_input')""",
                (task.id, schedule["group_id"]),
            ).fetchall()
        for row in rows:
            try:
                created = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
                created = created.astimezone().replace(tzinfo=None) if created.tzinfo else created
            except ValueError:
                continue
            if created >= cutoff:
                continue                          # bật tay SAU giờ tắt hôm nay: để chạy (tới giờ tắt hôm sau)
            try:
                run_manager.control(row["id"], "stop")
                self._note(schedule, f"Đã tắt lượt #{row['id']} lúc {now:%H:%M} theo giờ tắt {schedule['stop_time']}.")
            except (KeyError, ValueError):
                pass

    def _maybe_resume(self, task, schedule, now):
        """Task liên tục (anh HuyLV 14/11): lượt mới nhất của task trong nhóm – kể cả lượt chạy tay – bị ngắt vì máy chủ khởi
        động lại trong giờ lịch -> sau retry_minutes bật lại 1 lượt theo lịch. Lượt người dùng bấm Dừng thì không"""
        if task.kind != "continuous" or now.weekday() not in schedule["days"] or now.time() < _parse_time(schedule["run_time"]):
            return
        if schedule.get("stop_time") and now.time() >= _parse_time(schedule["stop_time"]):
            return
        with db.connect() as conn:
            run = conn.execute("SELECT id, status, error, ended_at FROM runs WHERE task_id = ? AND group_id IS ? "
                               "ORDER BY id DESC LIMIT 1", (task.id, schedule["group_id"])).fetchone()
        from web.runner.manager import interrupted_by_restart

        if not run or not interrupted_by_restart(run["status"], run["error"]):
            return
        # lượt của lịch bị ngắt cứng (failed): _maybe_retry lo; tự dừng khi chuẩn bị khởi động lại (stopped): _maybe_retry
        # không xét lượt 'stopped' -> bật lại ở đây
        if run["id"] == schedule.get("last_run_id") and run["status"] == "failed":
            return
        try:
            ended = datetime.fromisoformat(str(run["ended_at"]).replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
        except ValueError:
            return
        if ended.date() != now.date() or now < ended + timedelta(minutes=schedule["retry_minutes"]):
            return
        self.fire(task, schedule, now, reason=f"bật lại sau khi máy chủ khởi động lại (lượt #{run['id']} bị ngắt)", retry=True)

    def _maybe_retry(self, task, schedule, now):
        from web.runner.manager import run_manager

        if not schedule.get("last_run_id") or schedule["retry_done"] > schedule["retry_count"]:
            return
        run = run_manager.get_run(schedule["last_run_id"])
        if not run or run["status"] != "failed":
            return
        allowed, wait = _retry_plan(schedule, run["id"], schedule["retry_done"])
        if not allowed:
            return
        ended = run.get("ended_at")
        try:
            ended_at = datetime.fromisoformat(str(ended).replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
        except ValueError:
            return
        if now < ended_at + timedelta(minutes=wait):
            return
        if _sent_vala(run["id"]):
            self._note(schedule, f"{now:%d/%m %H:%M}: không chạy lại lượt #{run['id']} – lượt đó đã gửi Vala trước khi lỗi "
                                 "(tránh gửi trùng). Cần thì bấm Chạy tay.", retry_done=schedule["retry_count"] + 1)
            return
        self.fire(task, schedule, now, reason=f"chạy lại lần {schedule['retry_done'] + 1}/{schedule['retry_count']} "
                                              f"sau lỗi lượt #{run['id']}" + (" (mất phiên CCS)" if _kicked(run["id"]) else ""),
                  retry=True)

    def _run_user(self, conn, schedule):
        if schedule.get("run_as_acc"):
            return _user_by_acc(conn, schedule["run_as_acc"]), schedule["run_as_acc"]
        row = conn.execute("SELECT * FROM users WHERE id = ? AND status = 'active'",
                           (schedule.get("updated_by"),)).fetchone()
        return row, (row["acc"] if row else "người lưu lịch")

    def _pause(self, task, schedule, reason):
        with db.connect() as conn:
            conn.execute("UPDATE schedules SET enabled = 0, paused_reason = ?, last_note = ? WHERE id = ?",
                         (reason[:500], f"TỰ TẠM DỪNG: {reason}"[:500], schedule["id"]))
        db.audit(schedule.get("updated_by"), "schedule_paused", task.id, reason[:900])
        self._notify_owner(schedule, task, f"⏰ Lịch '{task.name}' đã TỰ TẠM DỪNG", reason, kind="run_failed")

    def _duplicate(self, task, schedule, now):
        """Lượt đã chạy XONG (tay hoặc hẹn giờ) cho cùng dữ liệu (vd cùng ngày báo cáo) trong 3 ngày qua"""
        return find_completed_run(task, schedule["group_id"], {**schedule["params"], **task.schedule.fixed_params},
                                  task.schedule.dedupe_params, now.date())

    def fire(self, task, schedule, now=None, reason="", retry=False, manual_by=None, params_override=None, event=False):
        """Tạo lượt cho lịch. manual_by = quản trị bấm 'Chạy ngay 1 lượt' (không so trùng, không tính là lượt của ngày)"""
        from web.runner.manager import ContinuousRunConflict, run_manager

        now = now or _now()
        key = now.date().isoformat()
        if not manual_by and not event:
            dup = self._duplicate(task, schedule, now)
            if dup:
                note = (f"{now:%d/%m %H:%M}: bỏ qua - đã có lượt #{dup['id']} ({dup['acc']}) chạy xong cho cùng dữ liệu.")
                # retry_done = hết lượt chạy lại: không thì lần "chạy lại sau lỗi" kế tiếp lại gặp trùng -> 🔔 mỗi 30 giây
                self._note(schedule, note, last_fire_key=key, retry_done=schedule["retry_count"] + 1)
                self._notify_owner(schedule, task, f"⏰ {task.name}: không chạy vì đã có người chạy", note)
                return None
        with db.connect() as conn:
            user, acc = self._run_user(conn, schedule)
            if not user:
                self._pause(task, schedule, f"Tài khoản chạy lịch '{acc}' không còn hoạt động trên web.")
                return None
            if not _can_use(conn, user, schedule["group_id"], task.id):
                self._pause(task, schedule, f"Tài khoản {user['acc']} không còn quyền dùng task trong nhóm.")
                return None
            needs_pwd = "ccs" in task.services or "vala" in task.services
            if needs_pwd and (not user["pwd_enc"] or user["need_pwd_update"]):
                keep = (user["pwd_enc"] and getattr(task.schedule, "keep_on_reverify", False)
                        and not _last_run_bad_pwd(conn, schedule["id"]))
                if not keep:
                    self._pause(task, schedule, f"Tài khoản {user['acc']} cần đăng nhập web lại (mật khẩu Bkav đã đổi "
                                                "hoặc bị yêu cầu xác minh lại) – đăng nhập xong thì bật lại lịch.")
                    return None
                mark = f"{now:%d/%m}: VẪN CHẠY"
                if not str(schedule.get("last_note") or "").startswith(mark):
                    self._notify_owner(schedule, task, f"⏰ {task.name}: tài khoản {user['acc']} bị đánh dấu phải đăng nhập lại",
                                       "Lịch này không được lỡ nên VẪN chạy bằng mật khẩu đã lưu. Nếu lượt báo sai mật khẩu "
                                       "thì lịch mới tạm dừng. Đăng nhập lại web bằng tài khoản đó để xóa cờ.")
                    self._note(schedule, f"{mark} dù {user['acc']} bị đánh dấu phải đăng nhập lại (lịch không được lỡ).")
            share_ids = sorted({row["id"] for acc_name in schedule["notify_accs"]
                                for row in [_user_by_acc(conn, acc_name)] if row})
        params = {**schedule["params"], **task.schedule.fixed_params, **(params_override or {})}
        # từ khóa ngày cần lịch lễ của nhóm -> đổi ra ngày cụ thể ở đây (tiến trình lượt chạy không đọc lịch lễ)
        params = {k: (report_day_before(schedule["group_id"], now.date()).isoformat() if v == "yesterday_skip_hol" else v)
                  for k, v in params.items()}
        try:
            run = run_manager.create_run(dict(user), task, schedule["group_id"], params,
                                         schedule_id=schedule["id"], share_user_ids=share_ids)
        except ContinuousRunConflict as exc:
            if retry or manual_by or event:
                self._note(schedule, f"{now:%d/%m %H:%M}: không bật được - {exc}", last_fire_key=key)
                return None
            # lượt chính của ngày gặp lượt chạy tay: KHÔNG đánh dấu đã chạy -> mỗi vòng kiểm tra thử lại, lượt kia dừng là tự bật
            mark = f"{now:%d/%m}: CHỜ"
            if not str(schedule.get("last_note") or "").startswith(mark):
                self._notify_owner(schedule, task, f"⏰ {task.name}: chưa bật được – đang có lượt khác",
                                   f"{exc} Lượt đó dừng thì lịch tự bật (trước giờ tắt).")
            self._note(schedule, f"{mark} lượt đang chạy dừng thì tự bật - {exc}")
            return None
        except ValueError as exc:
            self._pause(task, schedule, str(exc))
            return None
        who = f" (quản trị {manual_by} bấm Chạy ngay 1 lượt)" if manual_by else ""
        note = f"{now:%d/%m %H:%M}: tạo lượt #{run['id']} bằng {user['acc']} - {reason}{who}."
        if manual_by or event:
            self._note(schedule, note)          # chạy thử / mốc trong ngày: không tính là lượt chính của ngày
        elif retry:
            self._note(schedule, note, last_run_id=run["id"], retry_done=schedule["retry_done"] + 1)
        else:
            self._note(schedule, note, last_fire_key=key, last_run_id=run["id"], retry_done=0)
        db.audit(user["id"], "schedule_fired", task.id, note[:900])
        return run

    def run_finished(self, run, status):
        """Gọi từ bộ chạy khi 1 lượt CÓ schedule_id kết thúc: gửi 🔔 file kết quả + báo sắp chạy lại nếu lỗi"""
        from web import notifications
        from web.runner.manager import run_manager
        from web.tasks import task_catalog

        task = task_catalog().get(run["task_id"])
        task_name = task.name if task else run["task_id"]
        with db.connect() as conn:
            row = conn.execute("SELECT * FROM schedules WHERE id = ?", (run["schedule_id"],)).fetchone()
            schedule = _row_to_dict(row)
            if not schedule:
                return
            share_ids = set(run.get("share_user_ids") or [])
            link_for = {}
            for uid in share_ids:
                user = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
                if user and _can_use(conn, user, run["group_id"], run["task_id"]):
                    link_for[uid] = f"/tasks/{run['task_id']}?run={run['id']}"
                else:
                    link_for[uid] = ""          # không có quyền task: tải file ngay trong thông báo
        if status == "completed":
            notify_shared_files(run, task_name, link_for)
        elif status == "failed" and schedule["enabled"] and schedule.get("last_run_id") == run["id"] \
                and _retry_plan(schedule, run["id"], schedule["retry_done"])[0]:
            at = _now() + timedelta(minutes=_retry_plan(schedule, run["id"], schedule["retry_done"])[1])
            note = (f"Lượt #{run['id']} lỗi -> tự chạy lại khoảng {at:%H:%M} "
                    f"(lần {schedule['retry_done'] + 1}/{schedule['retry_count']}).")
            self._note(schedule, note)
            self._notify_owner(schedule, task, f"⏰ {task_name}: lỗi, sẽ tự chạy lại lúc {at:%H:%M}",
                               f"{note} Lỗi: {(run.get('error') or '')[:600]}")


scheduler = Scheduler()
