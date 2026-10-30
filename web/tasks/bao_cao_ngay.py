"""Web adapter cho Task 2 – Báo cáo số liệu HTKH đầu ngày (task_bao_cao_ngay.run_bao_cao_ngay).

Tham số giống thẻ 2 của tool desktop: Ngày (mặc định hôm qua), Bàn giao Work 59, Gửi Vala (tới ai), Trực tối.
Acc ngắt buổi sáng / ca ngày + người nhận Vala ở tab Cấu hình (giống '⚙ Cài đặt acc' của desktop).
OTP Vala hỏi trên web của người chạy; dùng tài khoản Bkav của người chạy.
"""

from datetime import date, timedelta
from pathlib import Path

from web.tasks import (ConfigField, Param, RunResult, ScheduleSpec, TaskSpec, tldu_followup, vala_config_field,
                       vala_params, vala_recipients)


def _run(ctx):
    import task_bao_cao_ngay as task
    from app_config import get_output_dir, load_secret
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    report_date = ctx.params.get("report_date")          # worker đã đổi sang date (mặc định hôm qua)
    if not isinstance(report_date, date):
        report_date = date.today() - timedelta(days=1)
    if report_date >= date.today():
        raise ValueError("Ngày báo cáo phải là ngày đã qua (mặc định là hôm qua).")
    night = [str(acc) for acc in (ctx.cfg.get("daily_night_accs") or []) if str(acc).strip()]
    day = [str(acc) for acc in (ctx.cfg.get("daily_day_accs") or []) if str(acc).strip()]
    handover = bool(ctx.params.get("handover"))
    weekend_w59 = []
    if handover and ctx.group_id is not None:
        try:
            from web.tasks.cau_hinh_truc import load_state

            # acc ca ngày (nhận việc 59 hằng ngày) không bao giờ bị ngắt dù cuối tuần có được mở
            skip = {n.lower() for n in night + day}
            weekend_w59 = [a for a in (load_state(ctx.group_id).get("w59_opened") or {}).get("accs") or []
                           if a.lower() not in skip]
        except Exception:
            weekend_w59 = []
        if weekend_w59:
            ctx.log(f"[Bàn giao 59] Acc được mở Work 59 cuối tuần / ca tối (Tự động cấu hình trực): {', '.join(weekend_w59)} "
                    "-> ngắt 0% + chia hồ sơ cùng các acc ngắt buổi sáng.")
            night = night + weekend_w59
    if handover and (not night or not day):
        raise ValueError("Chưa chọn acc ngắt buổi sáng / acc ca ngày ở tab Cấu hình → Work 59, hoặc bỏ tick 'Bàn giao Work 59'.")
    mysql_cfg = None
    mysql_password = load_secret("mysql_pass")
    if mysql_password:
        mysql_cfg = {
            "host": ctx.cfg.get("mysql_host") or "10.3.45.15",
            "port": int(ctx.cfg.get("mysql_port") or 3306),
            "user": ctx.cfg.get("mysql_user") or "bkavca",
            "password": mysql_password,
        }
    else:
        ctx.log("[!] Chưa có mật khẩu MySQL (Quản trị → Cấu hình hệ thống) – tỷ lệ đáp ứng sẽ không tính được.")
    recipients = vala_recipients(ctx, "daily_vala_recipients")
    report, problems = task.run_bao_cao_ngay(
        report_date, ctx.user_acc, ctx.user_pwd,
        [str(acc) for acc in (ctx.cfg.get("work59_all_accs") or [])], night, day,
        do_handover=handover, send_vala=bool(ctx.params.get("send_vala")), vala_recipient=recipients or None,
        log_callback=ctx.log, stop_event=ctx.stop_event, pause_event=ctx.pause_event,
        mysql_cfg=mysql_cfg, sql_ca3=bool(ctx.params.get("sql_ca3")),
    )
    # Lưu nội dung báo cáo ra file để tải / copy (desktop copy vào clipboard)
    output = Path(get_output_dir()) / f"Bao_cao_ngay_{report_date:%d_%m_%Y}.txt"
    output.write_text(report or "", encoding="utf-8")
    ctx.log("[Báo cáo ngày] 📋 Nội dung báo cáo:")
    for line in str(report or "").splitlines():
        ctx.log(f"    {line}")
    for item in problems or []:
        ctx.log(f"[!] Cần kiểm tra: {item}")
    if weekend_w59 and not any("Work 59" in str(item) or "work 59" in str(item) for item in problems or []):
        try:
            from web.tasks.cau_hinh_truc import load_state, save_state

            state = load_state(ctx.group_id)
            state.pop("w59_opened", None)
            save_state(ctx.group_id, state)
            ctx.log("[Bàn giao 59] Đã xử lý xong acc mở Work 59 cuối tuần / ca tối – xóa khỏi danh sách ghi nhớ.")
        except Exception:
            pass
    first = next((line for line in str(report or "").splitlines() if line.strip()), "Đã lập báo cáo.")
    rate_line = next((line for line in str(report or "").splitlines() if "Tỷ lệ đáp ứng" in line), "")
    followups, note = tldu_followup(report_date, rate_line, f"ngày {report_date:%d/%m}")
    if note:
        ctx.log(note)
    return RunResult(summary=first[:300], problems=len(problems or []), files=[output.name], followups=followups)


TASK = TaskSpec(
    id="bao_cao_ngay",
    name="Báo cáo số liệu HTKH đầu ngày",
    menu="Báo cáo",
    kind="report",
    services=("ccs", "vala", "mysql"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("report_date", "Ngày báo cáo", "date", "yesterday", "Mặc định là hôm qua. Ví dụ: chạy sáng 20/10 thì báo cáo ngày 19/10."),
        Param("handover", "Bàn giao Work 59", "bool", True,
              "Ngắt 59 các acc ở mục 'Acc ngắt Work 59 buổi sáng' về 0% rồi chia hồ sơ còn lại cho acc ca ngày (acc chọn ở tab Cấu hình → Work 59)."),
        *vala_params("Gửi nội dung báo cáo qua Vala (lần đầu web sẽ hỏi mã OTP gửi về điện thoại của bạn)."),
        Param("sql_ca3", "Trực tối (sau 21h)", "bool", False,
              "Tỷ lệ đáp ứng tính bằng SQL tới 23:59 thay vì giờ thường. Không cần tick: tool tự đọc lịch trực CCS; chỉ tick để ép khi CCS không đọc được."),
    ),
    run=_run,
    description="Ngắt 59 acc trực → chia việc ca ngày; tồn việc 21h30 (59, 439), tỷ lệ đáp ứng, NV nghỉ (Sheets) → gửi Vala.",
    config_schema=(
        vala_config_field("daily_vala_recipients"),
    ),
    config_ui="",           # acc ngắt buổi sáng / ca ngày: tab Cấu hình → Work 59
    schedule=ScheduleSpec(
        default_days=(0, 1, 2, 3, 4, 5), default_time="08:00",
        fixed_params={"report_date": "yesterday"}, dedupe_params=("report_date",),
        note="Mỗi lượt báo cáo cho HÔM QUA. Chủ nhật không chạy -> lượt Thứ 2 báo cáo Chủ nhật; số liệu Thứ 7 do task "
             "'Số liệu HTKH Thứ 7' (hẹn Thứ 2). Đã có người chạy tay xong cho cùng ngày thì lịch tự bỏ qua, không gửi trùng. Tỷ lệ < ngưỡng -> tự gọi 'Kiểm tra tỷ lệ đáp ứng thấp' cho đúng ngày báo cáo.",
    ),
)
