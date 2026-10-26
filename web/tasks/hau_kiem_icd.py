"""Web adapter for the desktop Task 5 workflow."""

from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec


def _run(ctx):
    import task_hau_kiem_icd
    from app_config import get_output_dir
    from web.runner.bridge import check_pause_and_stop

    month = ctx.params["month"]
    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    problems = task_hau_kiem_icd.run_hau_kiem_icd(
        target_month=month.month,
        target_year=month.year,
        ccs_user=ctx.user_acc,
        ccs_pass=ctx.user_pwd,
        log_callback=ctx.log,
        stop_event=ctx.stop_event,
        pause_event=ctx.pause_event,
    )
    files = [path.name for path in Path(get_output_dir()).iterdir() if path.is_file()]
    return RunResult(
        summary=f"{problems} mục cần kiểm tra" if problems else "Hoàn tất hậu kiểm.",
        problems=int(problems or 0),
        files=files,
    )


TASK = TaskSpec(
    id="hau_kiem_icd",
    name="Hậu kiểm trạng thái/tình huống KT ICD HTKH Phòng 1",
    menu="CCS",
    kind="report",
    services=("ccs", "ai"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("month", "Tháng hậu kiểm", "month_year", "last_month", "Mặc định là tháng trước."),
    ),
    run=_run,
    description="Lấy mẫu ICD từ CCS, đối chiếu tình huống bằng AI và xuất Excel để rà soát.",
    config_schema=(),       # NV hậu kiểm: ⚙ Cấu hình chung → Nhân sự (cột Hậu kiểm)
)
