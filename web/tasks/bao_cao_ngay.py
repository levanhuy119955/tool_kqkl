"""Web adapter cho Task 2 – Báo cáo số liệu HTKH đầu ngày (task_bao_cao_ngay.run_bao_cao_ngay).

Tham số giống thẻ 2 của tool desktop: Ngày (mặc định hôm qua), Bàn giao Work 59, Gửi Vala (tới ai), Trực tối.
Acc trực đêm / ca ngày + người nhận Vala ở tab Cấu hình (giống '⚙ Cài đặt acc' của desktop).
OTP Vala hỏi trên web của người chạy; dùng tài khoản Bkav của người chạy.
"""

from datetime import date, timedelta
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec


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
    if handover and (not night or not day):
        raise ValueError("Chưa chọn acc trực đêm / acc ca ngày ở tab Cấu hình, hoặc bỏ tick 'Bàn giao Work 59'.")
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
    recipients = str(ctx.params.get("vala_to") or ctx.cfg.get("daily_vala_recipients") or "").strip()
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
    first = next((line for line in str(report or "").splitlines() if line.strip()), "Đã lập báo cáo.")
    return RunResult(summary=first[:300], problems=len(problems or []), files=[output.name])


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
              "Ngắt 59 các acc trực đêm về 0% rồi chia hồ sơ còn lại cho acc ca ngày (chọn acc ở tab Cấu hình)."),
        Param("send_vala", "Gửi Vala", "bool", True, "Gửi nội dung báo cáo qua Vala (lần đầu web sẽ hỏi mã OTP gửi về điện thoại của bạn)."),
        Param("vala_to", "Gửi tới (để trống = theo cấu hình)", "text", "",
              "Acc (vd HuyLV) hoặc ĐÚNG tên nhóm chat Vala; nhiều người cách nhau dấu ; (vd: HuyLV; Nhóm trực HTKH Phòng 1). "
              "Để trống = dùng 'Người nhận Vala' ở tab Cấu hình; cấu hình cũng trống = gửi cho chính bạn.", required=False),
        Param("sql_ca3", "Trực tối (sau 21h)", "bool", False,
              "Tỷ lệ đáp ứng tính bằng SQL tới 23:59 thay vì giờ thường. Không cần tick: tool tự đọc lịch trực CCS; chỉ tick để ép khi CCS không đọc được."),
    ),
    run=_run,
    description="Ngắt 59 acc trực → chia việc ca ngày; tồn việc 21h30 (59, 439), tỷ lệ đáp ứng, NV nghỉ (Sheets) → gửi Vala.",
    config_schema=(
        ConfigField("daily_night_accs", "1. Acc TRỰC ĐÊM (ngắt về 0%)", "list", [],
                    "Các acc trực đêm: sáng tool ngắt nhận việc Work 59 về 0%. Ví dụ: AnhLVb.", category="Bàn giao Work 59"),
        ConfigField("daily_day_accs", "2. Acc CA NGÀY (nhận hồ sơ còn lại)", "list", [],
                    "Các acc ca ngày nhận hồ sơ Work 59 còn lại sau khi ngắt acc trực đêm. Ví dụ: TuanTT.", category="Bàn giao Work 59"),
        ConfigField("daily_vala_recipients", "Người nhận Vala", "text", "",
                    "Acc hoặc ĐÚNG tên nhóm chat Vala, nhiều người cách nhau dấu ; (vd: HuyLV; Nhóm trực HTKH Phòng 1). "
                    "Để trống = gửi cho chính người chạy.", category="Gửi Vala"),
    ),
    config_ui="daily",
)
