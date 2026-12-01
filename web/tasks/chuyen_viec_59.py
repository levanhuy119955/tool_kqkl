"""Web adapter for the continuous desktop Work 59 task."""

import datetime
import threading

from web.tasks import Param, RunResult, TaskSpec


def seconds_until(stop_hhmm: str, now: datetime.datetime) -> float:
    """Số giây tới giờ tắt; giờ đã qua hôm nay -> giờ đó ngày mai"""
    at = datetime.datetime.combine(now.date(), datetime.datetime.strptime(stop_hhmm.strip(), "%H:%M").time())
    if at <= now:
        at += datetime.timedelta(days=1)
    return (at - now).total_seconds()


def _run(ctx):
    from task_chuyen_viec_59 import run_chuyen_viec_59
    from web.runner.bridge import check_pause_and_stop

    timer = None
    if ctx.params.get("auto_stop"):
        stop_at = str(ctx.params.get("stop_time") or "").strip()
        try:
            wait = seconds_until(stop_at, datetime.datetime.now())
        except ValueError:
            raise ValueError("Hẹn giờ tắt: chọn giờ tắt dạng HH:MM.") from None

        def _stop():
            ctx.log(f"Tới giờ tắt {stop_at} – dừng giám sát Work 59.")
            ctx.stop_event.set()

        timer = threading.Timer(wait, _stop)
        timer.daemon = True
        timer.start()
        end = datetime.datetime.now() + datetime.timedelta(seconds=wait)
        ctx.log(f"Hẹn giờ tắt lúc {end:%H:%M %d/%m}.")
    try:
        check_pause_and_stop(ctx.stop_event, ctx.pause_event)
        config = ctx.cfg.get("work59_config")
        run_chuyen_viec_59(
            ccs_user=ctx.user_acc,
            ccs_pass=ctx.user_pwd,
            config=config if isinstance(config, dict) else None,
            log_callback=ctx.log,
            stop_event=ctx.stop_event,
            pause_event=ctx.pause_event,
        )
    finally:
        if timer:
            timer.cancel()
    return RunResult(summary="Đã dừng chế độ giám sát Work 59.")


TASK = TaskSpec(
    id="chuyen_viec_59",
    name="Tự động mở nhận việc & phân chia hồ sơ Work 59",
    menu="CCS",
    kind="continuous",
    services=("ccs",),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("auto_stop", "Hẹn giờ tắt", "bool", False, "Tick = tới giờ tắt bên dưới thì tự dừng. Không tick = chạy mãi."),
        Param("stop_time", "Giờ tắt", "time", "17:30",
              "Giờ đã qua thì tắt vào giờ đó ngày mai. Chỉ dùng khi tick 'Hẹn giờ tắt'.", required=False),
    ),
    run=_run,
    description="Giám sát và phân chia việc CCS Work 59 liên tục cho nhóm đã chọn.",
    config_ui="",           # acc / nguồn / đích / chu kỳ: ⚙ Cấu hình chung → Work 59
)
