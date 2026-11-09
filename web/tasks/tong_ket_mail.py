"""Tổng kết 2 task mail (Gán thư chưa xác định + Xử lý mail tự động) trong ngày -> gửi box chat Vala của phụ trách.

Đọc nhật ký từng thư / hồ sơ mà 2 task ghi sẵn (cùng nguồn với tab 📊 Tổng kết), không vào CCS.
Hẹn giờ: lượt chính lúc 'Giờ chạy' (mặc định 12:00) + các giờ ở ô 'Giờ gửi thêm' (mặc định 16:55).
"""

import datetime
import re

from web.tasks import ConfigField, RunResult, ScheduleSpec, TaskSpec, vala_config_field, vala_params, vala_recipients

TASK_ID = "tong_ket_mail"
RECIPIENTS_KEY = "tkm_vala_recipients"
MANUAL = ("no_info", "ambiguous", "low_score")


def _group_dir(group_id, task_id):
    from web import settings
    return settings.DATA_ROOT / "groups" / str(int(group_id)) / task_id


def _today(entries, day):
    iso = day.isoformat()
    return [e for e in entries if str(e.get("at", ""))[:10] == iso]


def _pct(part, whole):
    return f"{round(100 * part / whole)}%" if whole else "–"


def build_message(day, now_hm, gtx, mai) -> str:
    """gtx / mai: các dòng nhật ký CỦA NGÀY day"""
    lines = [f"📊 TỔNG KẾT XỬ LÝ MAIL {day:%d/%m/%Y} (tính tới {now_hm})", ""]

    # 1) Gán thư chưa xác định
    c = {"assigned": 0, "created": 0, "manual": 0, "error": 0, "dry": 0, "spam": 0}
    for e in gtx:
        r = e.get("result", "")
        c["manual" if r in MANUAL else r if r in c else "error"] += 1
    handled = c["assigned"] + c["created"] + c["manual"] + c["error"]
    done = c["assigned"] + c["created"]
    lines.append(f"1. Gán thư chưa xác định: {handled} thư")
    lines.append(f"   - Tool gán được: {done} ({_pct(done, handled)})" + (f", trong đó tạo hồ sơ mới: {c['created']}" if c["created"] else ""))
    lines.append(f"   - Cần NV gán tay: {c['manual']}")
    if c["error"]:
        lines.append(f"   - Lỗi (thử lại lượt sau): {c['error']}")
    if c["spam"]:
        lines.append(f"   - Thư rác bỏ qua: {c['spam']}")
    if c["dry"]:
        lines.append(f"   - Chạy thử (chưa gán thật): {c['dry']}")
    lines.append("")

    # 2) Xử lý mail tự động (AI)
    k = {"done": 0, "nv": 0, "wait": 0, "error": 0, "dry": 0, "skip": 0}
    reasons = {}
    for e in mai:
        kind = e.get("kind") if e.get("kind") in k else "error"
        k[kind] += 1
        if kind in ("nv", "wait"):
            # cùng cách gom lý do với tab 📊 Tổng kết (server.api_mail_ai_summary)
            why = re.sub(r"^(Chuyển NV \S*|Để NV xử lý):\s*", "", e.get("result", ""))
            why = re.sub(r"[\d.,]+", "…", why.split(":")[0].split("(")[0]).strip()[:60] or "khác"
            reasons[why] = reasons.get(why, 0) + 1
    total = k["done"] + k["nv"] + k["wait"] + k["error"]
    lines.append(f"2. Xử lý mail tự động (AI): {total} hồ sơ")
    lines.append(f"   - AI xử lý xong: {k['done']} ({_pct(k['done'], total)})")
    lines.append(f"   - Chuyển NV: {k['nv'] + k['wait']} ({_pct(k['nv'] + k['wait'], total)})")
    if k["error"]:
        lines.append(f"   - Lỗi: {k['error']}")
    if k["dry"]:
        lines.append(f"   - Chạy thử (chưa làm thật): {k['dry']}")
    top = sorted(reasons.items(), key=lambda x: -x[1])[:3]
    if top:
        lines.append("   - Lý do chuyển NV nhiều nhất: " + "; ".join(f"{why} ({n})" for why, n in top))
    return "\n".join(lines)


def _run(ctx):
    import task_gan_thu as g
    from web.tasks.xu_ly_mail_ai import JOURNAL_FILE

    if ctx.group_id is None:
        raise ValueError("Chọn nhóm (phòng ban) để lấy số liệu.")
    now = datetime.datetime.now()
    day = now.date()
    message = build_message(
        day, now.strftime("%H:%M"),
        _today(g.read_journal(_group_dir(ctx.group_id, "gan_thu_chua_xac_dinh") / g.JOURNAL_FILE), day),
        _today(g.read_journal(_group_dir(ctx.group_id, "xu_ly_mail_ai") / JOURNAL_FILE), day))
    ctx.log("[Tổng kết] 📋 Nội dung:")
    for line in message.splitlines():
        ctx.log(f"    {line}")
    if ctx.params.get("send_vala"):
        from task_bao_cao_ngay import send_via_vala
        send_via_vala(message, ctx.user_acc, ctx.user_pwd, vala_recipients(ctx, RECIPIENTS_KEY) or None,
                      ctx.log, ctx.stop_event, ctx.pause_event)
    return RunResult(summary=message.splitlines()[0][:300])


def planner(group_id, today) -> list:
    """Mốc gửi thêm trong ngày (ô 'Giờ gửi thêm'), theo ngày / ngày lễ của tab Hẹn giờ. Chỉ mốc tương lai + mốc vừa qua
    gần nhất -> server tắt một lúc rồi bật lại không gửi dồn"""
    from web import config_store
    from web import scheduler as sch

    try:
        s = sch.get_schedule(TASK_ID, group_id) or {}
        cfg = config_store.get_effective_config(None, group_id, TASK_ID)["config"]
    except Exception:
        return []
    if today.weekday() not in (s.get("days") or [0, 1, 2, 3, 4]):
        return []
    if s.get("skip_holidays", True):
        try:
            if sch.is_holiday(group_id, today):
                return []
        except Exception:
            pass
    times = []
    for raw in re.split(r"[;,\s]+", str(cfg.get("tkm_extra_times", "16:55"))):
        try:
            times.append(datetime.datetime.strptime(raw, "%H:%M").strftime("%H:%M"))
        except ValueError:
            continue
    times = sorted(set(times))
    now = datetime.datetime.now()
    if today == now.date():
        past = [x for x in times if x <= now.strftime("%H:%M")]
        times = past[-1:] + [x for x in times if x > now.strftime("%H:%M")]
    return [{"id": f"tkm:{today.isoformat()}:{x}", "time": x, "label": f"gửi {x}", "params": {}} for x in times]


TASK = TaskSpec(
    id=TASK_ID,
    name="Tổng kết xử lý mail gửi phụ trách",
    menu="Báo cáo",
    kind="report",
    services=("vala",),
    supports_pause=False,
    params=(*vala_params("Gửi tổng kết qua Vala (bỏ tick = chỉ xem nội dung trong log)."),),
    run=_run,
    description="Số liệu trong ngày của Gán thư chưa xác định + Xử lý mail tự động (AI) → gửi box chat Vala của phụ trách.",
    config_schema=(
        vala_config_field(RECIPIENTS_KEY),
        ConfigField("tkm_extra_times", "Giờ gửi thêm trong ngày", "text", "16:55",
                    "Ngoài 'Giờ chạy' ở tab Hẹn giờ (12:00), gửi thêm vào các giờ này. Dạng HH:MM, nhiều giờ cách nhau "
                    "dấu ; (vd 16:55). Để trống = chỉ gửi 1 lần.", category="Lịch gửi"),
    ),
    schedule=ScheduleSpec(
        default_days=(0, 1, 2, 3, 4), default_time="12:00", planner=planner, skip_if_running=True,
        fixed_params={"send_vala": True},
        note="Gửi lúc 'Giờ chạy' (12:00) và các giờ ở tab Cấu hình → 'Giờ gửi thêm trong ngày' (16:55). "
             "Số liệu tính từ 00:00 tới lúc gửi. Người nhận: tab Cấu hình → 'Người nhận Vala' (đúng tên box chat).",
    ),
)
