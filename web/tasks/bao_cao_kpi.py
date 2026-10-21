"""Web adapter cho Task 4 – Tự động lập Báo cáo KPI tháng (task_bao_cao_kpi.run_tao_bao_cao_kpi).

Desktop gom tin Vala bằng Selenium; web dùng Playwright + Chrome ẩn trên máy chủ (task_bao_cao_kpi._gather_playwright),
đăng nhập Vala bằng tài khoản Bkav của người chạy, OTP hỏi trên web. Ảnh báo cáo Thứ 7 đọc bằng Gemini (key ở Cấu hình hệ thống).
"""

from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec


def _run(ctx):
    import task_bao_cao_kpi as task
    from app_config import get_output_dir
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    month = ctx.params["month"]
    from datetime import date
    today = date.today()
    if (month.year, month.month) > (today.year, today.month):
        raise ValueError(f"Tháng {month:%m/%Y} chưa tới – chọn tháng đã qua (thường là tháng trước).")
    if (month.year, month.month) == (today.year, today.month):
        ctx.log(f"[!] Tháng {month:%m/%Y} chưa kết thúc: các ngày từ hôm nay trở đi chưa có báo cáo trên Vala nên sẽ để trống. "
                "KPI tháng thường lập vào đầu tháng sau.")
    problems = task.run_tao_bao_cao_kpi(
        target_month=month.month,
        target_year=month.year,
        vala_user=ctx.user_acc,
        vala_pass=ctx.user_pwd,
        log_callback=ctx.log,
        stop_event=ctx.stop_event,
        pause_event=ctx.pause_event,
    )
    files = [path.name for path in Path(get_output_dir()).iterdir() if path.is_file()]
    problems = max(0, int(problems or 0))
    return RunResult(
        summary=f"Đã lập báo cáo KPI tháng {month:%m/%Y}" + (f"; {problems} ô cần kiểm tra tay (có ghi chú ⚠ trong Excel)" if problems else ""),
        problems=problems,
        files=files,
    )


TASK = TaskSpec(
    id="bao_cao_kpi",
    name="Tự động lập Báo cáo KPI tháng (Vala & OCR Thứ 7)",
    menu="Báo cáo",
    kind="report",
    services=("vala", "ai"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("month", "Tháng báo cáo", "month_year", "last_month",
              "Mặc định tháng trước. Ví dụ: đầu tháng 11 chạy để lập KPI tháng 10. "
              "Tool cuộn nhóm chat Vala lấy tin báo cáo từng ngày + đọc ảnh Thứ 7, ghi vào template KPI 4 / 5 tuần."),
    ),
    run=_run,
    description="Gom tỷ lệ đáp ứng & tồn việc từng ngày trên nhóm chat Vala (đọc cả ảnh Thứ 7) → file Excel KPI tháng.",
    config_schema=(
        ConfigField("kpi_vala_url", "1. Link nhóm chat Vala chứa báo cáo ngày", "text", "",
                    "Nhóm chat có tin 'Số liệu HTKH Phòng 1 ngày …' và ảnh Thứ 7. Để trống = nhóm mặc định của Phòng 1. "
                    "Ví dụ: https://vala.bkav.com/messenger/gid.353286830018566/ (mở nhóm trên Vala rồi copy địa chỉ).",
                    category="Nguồn dữ liệu"),
        ConfigField("kpi_total_staff", "2. Tổng số NV (tính tỷ lệ vi phạm)", "number", 0,
                    "Số NV dùng làm mẫu số cho 'tỷ lệ vi phạm tồn việc' từng tuần. Để 0 = tự tìm ô 'Tổng NV' trong file mẫu "
                    "(không thấy thì dùng 20). Ví dụ: Phòng 1 có 22 NV thì nhập 22.",
                    category="Tính toán"),
    ),
)
