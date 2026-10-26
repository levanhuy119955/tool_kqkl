"""Web adapter for the continuous desktop Work 59 task."""

from web.tasks import Param, RunResult, TaskSpec


def _run(ctx):
    from task_chuyen_viec_59 import run_chuyen_viec_59
    from web.runner.bridge import check_pause_and_stop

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
    return RunResult(summary="Đã dừng chế độ giám sát Work 59.")


TASK = TaskSpec(
    id="chuyen_viec_59",
    name="Tự động mở nhận việc & phân chia hồ sơ Work 59",
    menu="CCS",
    kind="continuous",
    services=("ccs",),
    supports_pause=True,
    supports_screenshot=True,
    params=(),
    run=_run,
    description="Giám sát và phân chia việc CCS Work 59 liên tục cho nhóm đã chọn.",
    config_ui="",           # acc / nguồn / đích / chu kỳ: ⚙ Cấu hình chung → Work 59
)
