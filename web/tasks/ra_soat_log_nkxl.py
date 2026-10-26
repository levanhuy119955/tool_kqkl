"""Web adapter for the desktop Task 7 CCS/VoIP review."""

from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec


def apply_ai_model(ctx):
    """Áp mô hình AI chọn ở tab Cấu hình cho lượt chạy; trả tên chế độ AI truyền cho hàm desktop (dùng chung Task 7.1)"""
    selected_model = str(ctx.cfg.get("ai_model") or "")
    provider_choice = selected_model.lower()
    if provider_choice in {"google gemini", "google gemini (ưu tiên)", "gemini"}:
        selected_model = str(ctx.cfg.get("gemini_model") or "gemini-3.5-flash")
    elif provider_choice in {"openai", "openai (ưu tiên)"}:
        selected_model = str(ctx.cfg.get("openai_model") or "gpt-4o-audio-preview")
    openai_models = ctx.cfg.get("available_openai_audio_models")
    is_openai_model = (
        "gpt" in selected_model.lower()
        or isinstance(openai_models, list) and selected_model in openai_models
        or selected_model == ctx.cfg.get("openai_model")
    )
    if selected_model:
        from app_config import update_runtime_config

        update_runtime_config(
            {"openai_model" if is_openai_model else "gemini_model": selected_model}
        )
    return "OpenAI (ưu tiên)" if is_openai_model else "Google Gemini (ưu tiên)"


def _run(ctx):
    import cau_hinh_cham as scoring
    import task_ra_soat_log_nkxl as task
    from app_config import get_output_dir, load_secret
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    profile = scoring.load_active("task7")
    staff_map = scoring.staff_ext_map(profile)
    targets = {
        account: value
        for account, value in scoring.staff_targets(profile).items()
        if value.get("enabled", False) and account in staff_map
    }
    if not targets:
        raise ValueError(f"Cấu hình chấm “{profile['ten']}” chưa bật nhân viên nào.")
    source = profile["nguon"]
    month = ctx.params["month"]
    day = int(ctx.params["day"] or 0) or None
    ai_mode = apply_ai_model(ctx)
    result = task.run_ra_soat_log_nkxl(
        target_year=month.year,
        target_month=month.month,
        target_day=day,
        user_targets=targets,
        min_log_size_kb=source["min_kb"],
        max_log_size_kb=source["max_kb"],
        shift=source["ca"] or "Cả ngày (07h30 - 18h00)",
        direction=source["chieu"],
        ccs_user=ctx.user_acc,
        ccs_pass=ctx.user_pwd,
        gemini_api_key=load_secret("gemini_api_key"),
        openai_api_key=load_secret("openai_api_key"),
        ai_model_name=ai_mode,
        log_callback=ctx.log,
        stop_event=ctx.stop_event,
        pause_event=ctx.pause_event,
    )
    files = [path.name for path in Path(get_output_dir()).iterdir() if path.is_file()]
    if isinstance(result, tuple) and len(result) >= 3:
        problems = max(0, int(result[2] or 0))
        summary = f"{result[0]} cuộc đã rà soát; {problems} mục cần chấm/rà soát thủ công."
    else:
        problems = 0
        summary = "Đã hoàn tất rà soát log và NKXL."
    return RunResult(summary=summary, problems=problems, files=files)


TASK = TaskSpec(
    id="ra_soat_log_nkxl",
    name="Rà soát Log cuộc gọi & NKXL",
    menu="Chấm log",
    kind="report",
    services=("ccs", "ai"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("month", "Tháng rà soát", "month_year", "last_month", "Chọn tháng cần rà soát."),
        Param("day", "Ngày cụ thể (không bắt buộc)", "number", 0, "Để 0 để rà soát cả tháng.", minimum=0, maximum=31, required=False),
        Param("profile_id", "Cấu hình chấm", "profile", None, "Chọn cấu hình chấm thuộc kho của nhóm."),
    ),
    run=_run,
    description="Rà soát log cuộc gọi và NKXL theo cấu hình chấm riêng của nhóm.",
    config_schema=(
        ConfigField(
            "cau_hinh_cham_profiles",
            "Kho cấu hình chấm",
            "json",
            [],
            "Danh sách hồ sơ chấm riêng của nhóm; cấu hình của task 'Đánh giá Log từ file ghi âm' không bị thay đổi.",
            category="Cấu hình chấm",
        ),
        ConfigField(
            "cau_hinh_cham_active_id",
            "Cấu hình chấm mặc định",
            "text",
            "",
            "Cấu hình chấm được chọn sẵn khi người trong nhóm mở task này.",
            category="Cấu hình chấm",
        ),
        ConfigField(
            "ai_model",
            "Mô hình AI",
            "select",
            "",
            "Chọn một model đã khai báo trong Cấu hình hệ thống.",
            category="AI",
        ),
    ),
    config_ui="task7",
)
