"""Web adapter for the desktop Task 2.2 workflow."""

from datetime import date
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec


def _run(ctx):
    import task_kiem_tra_tldu as task
    from app_config import get_output_dir, load_secret
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    mysql_password = load_secret("mysql_pass")
    if not mysql_password:
        raise ValueError("Chưa cấu hình mật khẩu MySQL trong Quản trị → Cấu hình hệ thống.")
    mysql_cfg = {
        "host": ctx.cfg.get("mysql_host") or "10.3.45.15",
        "port": int(ctx.cfg.get("mysql_port") or 3306),
        "user": ctx.cfg.get("mysql_user") or "bkavca",
        "password": mysql_password,
    }
    summary, problems, output_file = task.run_kiem_tra_tldu(
        day=ctx.params["day"],
        sql_from=ctx.params["sql_from"],
        sql_to=ctx.params["sql_to"],
        evening_forced=ctx.params["evening_forced"],
        check_even_if_ok=ctx.params["check_even_if_ok"],
        mysql_cfg=mysql_cfg,
        ccs_user=ctx.user_acc,
        ccs_pass=ctx.user_pwd,
        log_callback=ctx.log,
        stop_event=ctx.stop_event,
    )
    files = [Path(output_file).name] if output_file else []
    if not files:
        files = [path.name for path in Path(get_output_dir()).iterdir() if path.is_file()]
    return RunResult(
        summary=summary[:1000],
        problems=len(problems),
        files=files,
    )


TASK = TaskSpec(
    id="kiem_tra_tldu",
    name="Kiểm tra tỷ lệ đáp ứng thấp",
    menu="Báo cáo",
    kind="report",
    services=("ccs", "mysql"),
    supports_pause=False,
    supports_screenshot=True,
    params=(
        # "today" -> trang Chạy tự điền ngày hôm nay mỗi lần mở (trước đây lấy ngày lúc khởi động máy chủ)
        Param("day", "Ngày kiểm tra", "date", "today", "Chọn ngày cần phân tích. Ví dụ: hôm nay để xem tỷ lệ tính tới giờ hiện tại."),
        Param("sql_from", "Giờ bắt đầu SQL", "time", "07:30", "Mặc định là 07:30."),
        Param("sql_to", "Giờ kết thúc SQL", "time", "20:59", "Mặc định là 20:59."),
        Param("evening_forced", "Tính cả trực tối", "bool", False, "Mở rộng khung SQL đến 23:59."),
        Param("check_even_if_ok", "Kiểm tra chi tiết dù đạt", "bool", False, "Vẫn xuất chi tiết khi tỷ lệ đạt mục tiêu."),
    ),
    run=_run,
    description="Đối chiếu tỷ lệ đáp ứng với lịch trực CCS và dữ liệu tổng đài MySQL; xuất Excel chi tiết.",
    config_schema=(
        ConfigField("tldu_staff", "Danh bạ nhân viên / SML", "json", [], category="Task 2.2"),
        ConfigField("tldu_shift_hours", "Giờ ca", "json", {}, category="Task 2.2"),
        ConfigField("tldu_holidays", "Ngày nghỉ", "list", [], category="Task 2.2"),
        ConfigField("tldu_params", "Tham số phân tích", "json", {}, category="Task 2.2"),
        ConfigField("tldu_breaks", "Giờ nghỉ", "json", {}, category="Task 2.2"),
        ConfigField("tldu_unknown_smls", "SML chưa nhận diện", "json", [], category="Task 2.2"),
    ),
    persist_keys=("tldu_unknown_smls",),
    config_ui="tldu",       # giao diện riêng: web/static/tldu_editor.js (giống "⚙ Cài đặt 2.2" của tool desktop)
)
