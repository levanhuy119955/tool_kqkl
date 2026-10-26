"""Web adapter for the desktop Task 2.2 workflow."""

from datetime import date
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec, vala_config_field, vala_params, vala_recipients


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
    sql_from, sql_to = ctx.params["sql_from"], ctx.params["sql_to"]
    if str(sql_from).strip().lower() in ("", "auto") or str(sql_to).strip().lower() in ("", "auto"):
        # Lượt tự gọi / hẹn giờ: khung giờ mặc định theo loại ngày (thường / T7 / CN / lễ); tool tự kéo tới 23:59 nếu có trực tối
        sql_from, sql_to = task.default_sql_window(ctx.params["day"], False, task.load_params(), task.load_holidays())
        ctx.log(f"[TLĐƯ] Khung giờ SQL tự động theo loại ngày: {sql_from} -> {sql_to}")
    summary, problems, output_file = task.run_kiem_tra_tldu(
        day=ctx.params["day"],
        sql_from=sql_from,
        sql_to=sql_to,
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
    if ctx.params.get("send_vala"):
        # Gửi đoạn tổng quan (+ mục cần kiểm tra) rồi file Excel chi tiết qua Vala cho người nhận cấu hình
        from task_bao_cao_ngay import send_via_vala

        day = ctx.params["day"]
        lines = [f"Kiểm tra tỷ lệ đáp ứng thấp ngày {day:%d/%m/%Y}:", str(summary or "").strip()]
        if problems:
            lines.append("Mục cần kiểm tra:")
            lines += [f"- {item}" for item in problems[:8]]
            if len(problems) > 8:
                lines.append(f"- ... và {len(problems) - 8} mục khác (xem file Excel)")
        excel = [str(Path(get_output_dir()) / name) for name in files if name.lower().endswith((".xlsx", ".xls"))]
        try:
            send_via_vala("\n".join(line for line in lines if line), ctx.user_acc, ctx.user_pwd,
                          vala_recipients(ctx, "tldu_vala_recipients") or None, ctx.log,
                          ctx.stop_event, ctx.pause_event, files=excel[:1])
        except InterruptedError:
            raise
        except Exception as exc:
            problems = list(problems) + [f"Chưa gửi được Vala: {str(exc).splitlines()[0][:200]}"]
            ctx.log(f"[!] Chưa gửi được Vala: {exc}")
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
    services=("ccs", "mysql", "vala"),
    supports_pause=False,
    supports_screenshot=True,
    params=(
        # "today" -> trang Chạy tự điền ngày hôm nay mỗi lần mở (trước đây lấy ngày lúc khởi động máy chủ)
        Param("day", "Ngày kiểm tra", "date", "today", "Chọn ngày cần phân tích. Ví dụ: hôm nay để xem tỷ lệ tính tới giờ hiện tại."),
        Param("sql_from", "Giờ bắt đầu SQL", "time", "07:30",
              "Khung giờ lấy cuộc gọi. Thứ 2-6 thường 07:30; Thứ 7 / CN / lễ sửa theo tab Cấu hình → Ngày lễ & mục tiêu (giờ chạy SQL)."),
        Param("sql_to", "Giờ kết thúc SQL", "time", "20:59",
              "Thứ 2-6 thường 20:59. Lịch CCS có ca trực sau 21h thì tool tự kéo tới giờ 'trực tối'."),
        Param("evening_forced", "Tính cả trực tối", "bool", False,
              "Ép kéo giờ kết thúc tới giờ 'trực tối' ở tab Cấu hình → Ngày lễ & mục tiêu (vd 23:59). Thường không cần tick: tool tự kéo khi lịch CCS có ca sau 21h."),
        Param("check_even_if_ok", "Kiểm tra chi tiết dù đạt", "bool", False, "Vẫn xuất chi tiết khi tỷ lệ đạt mục tiêu."),
        *vala_params("Chạy xong gửi đoạn tổng quan + file Excel chi tiết qua Vala. Bấm tay mặc định KHÔNG gửi; "
                     "lượt tự gọi (Báo cáo đầu ngày / Số liệu Thứ 7 tỷ lệ thấp) luôn gửi.", default=False),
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
        vala_config_field("tldu_vala_recipients"),
    ),
    persist_keys=("tldu_unknown_smls",),
    config_ui="tldu",       # giao diện riêng: web/static/tldu_editor.js (giống "⚙ Cài đặt 2.2" của tool desktop)
)
