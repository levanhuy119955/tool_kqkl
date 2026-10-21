"""Web adapter for the continuous desktop Work 59 task."""

from web.tasks import ConfigField, Param, RunResult, TaskSpec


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
    config_schema=(
        ConfigField(
            "work59_config",
            "Cấu hình phân chia Work 59",
            "json",
            {"source_users": ["AnhLVb"], "target_users": ["AnhNHv", "ChienMTc", "PhuLV"], "interval_seconds": 60},
            "Tài khoản hai bên phải khác nhau; chu kỳ quét từ 10 đến 3600 giây như tool desktop.",
            category="Work 59",
        ),
        ConfigField(
            "work59_all_accs",
            "Danh sách tài khoản Work 59",
            "json",
            [
                "AnhNHv", "ChienMTc", "PhuLV", "HungNHH", "AnhBTVd", "ThanhTTb",
                "GiangNTLb", "ThuyTRT", "TuanTT", "VuNTe", "LongLQc", "DungNGTp",
                "DiepLTd", "TaoDV", "AnhLVb", "HuyLV",
            ],
            "Danh sách CCS dùng để chọn tài khoản nguồn và đích.",
            category="Work 59",
        ),
    ),
    config_ui="work59",
)
