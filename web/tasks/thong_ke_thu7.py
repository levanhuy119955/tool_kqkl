"""Web adapter cho Task 2.1 – Số liệu HTKH Thứ 7 (task_thong_ke_thu7.run_thong_ke_thu7).

MySQL tổng đài (mật khẩu ở Cấu hình hệ thống) + CCS (tài khoản Bkav của người chạy) -> điền khối 'SỐ LIỆU HTKH THỨ 7'
trên Google Sheets (sheet ai có link đều sửa được), rồi tải file về kiểm tra lại.
"""

from datetime import date

import re

from web.tasks import (ConfigField, Param, RunResult, ScheduleSpec, TaskSpec, tldu_followup, vala_config_field,
                       vala_params, vala_recipients)


def _run(ctx):
    import task_thong_ke_thu7 as task
    from app_config import load_secret
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    day = ctx.params.get("day")
    if not isinstance(day, date):
        day = task.default_saturday()
    if day.weekday() != 5:
        raise ValueError(f"Ngày {day:%d/%m/%Y} không phải Thứ 7.")
    if day >= date.today():
        raise ValueError("Chỉ thống kê Thứ 7 đã qua (số liệu trong ngày chưa đủ).")
    password = load_secret("mysql_pass")
    if not password:
        raise ValueError("Chưa có mật khẩu MySQL tổng đài – quản trị đặt ở Quản trị → Cấu hình hệ thống.")
    mysql_cfg = {
        "host": ctx.cfg.get("mysql_host") or task.MYSQL_DEFAULT_HOST,
        "port": int(ctx.cfg.get("mysql_port") or task.MYSQL_DEFAULT_PORT),
        "user": ctx.cfg.get("mysql_user") or task.MYSQL_DEFAULT_USER,
        "password": password,
    }
    staff = [str(acc) for acc in (ctx.cfg.get("work59_all_accs") or []) if str(acc).strip()]
    seen = {"rate": ""}

    def log(text):
        # Bắt tỷ lệ cả ngày (TB 2 ca, Nhánh 1 + 2 – đúng số ghi ô Nhận xét) để quyết định tự gọi Kiểm tra tỷ lệ đáp ứng
        match = re.search(r"Tỷ lệ đáp ứng \(Nhánh 1 \+ 2, TB 2 ca\):\s*([\d.,]+%)", str(text))
        if match:
            seen["rate"] = match.group(1)
        ctx.log(text)

    problems = task.run_thong_ke_thu7(day, ctx.user_acc, ctx.user_pwd, mysql_cfg, staff,
                                      log_callback=log, stop_event=ctx.stop_event, pause_event=ctx.pause_event)
    for item in problems or []:
        ctx.log(f"[!] Cần kiểm tra: {item}")
    followups, note = tldu_followup(day, seen["rate"], f"Thứ 7 {day:%d/%m}")
    if note:
        ctx.log(note)
    # Chụp khung kết quả vừa điền (tải lại sheet, dựng ảnh bằng Chrome ẩn – không clipboard) -> file kết quả + gửi Vala
    from pathlib import Path

    from app_config import get_output_dir

    files = []
    image = Path(get_output_dir()) / f"So_lieu_Thu7_{day:%d_%m_%Y}.png"
    try:
        task.render_block_image(day, image, ctx.log)
        files.append(image.name)
    except Exception as exc:
        image = None
        problems = list(problems or []) + [f"Không chụp được ảnh khung kết quả: {str(exc).splitlines()[0][:200]}"]
        ctx.log(f"[!] Không chụp được ảnh khung kết quả: {exc}")
    if ctx.params.get("send_vala"):
        from task_bao_cao_ngay import send_via_vala

        caption = (f"Số liệu HTKH Thứ 7 ngày {day:%d/%m/%Y}"
                   + (f" – tỷ lệ đáp ứng {seen['rate']}" if seen["rate"] else "")
                   + f"\nChi tiết: {task._sheet_edit_url()}")
        try:
            send_via_vala(caption, ctx.user_acc, ctx.user_pwd, vala_recipients(ctx, "thu7_vala_recipients") or None,
                          ctx.log, ctx.stop_event, ctx.pause_event, image_path=str(image) if image else None)
        except (InterruptedError,):
            raise
        except Exception as exc:
            problems = list(problems or []) + [f"Chưa gửi được Vala: {str(exc).splitlines()[0][:200]}"]
            ctx.log(f"[!] Chưa gửi được Vala: {exc}")
    return RunResult(
        summary=f"Đã điền số liệu Thứ 7 {day:%d/%m/%Y} lên Google Sheets"
        + (f" · tỷ lệ {seen['rate']}" if seen["rate"] else "")
        + (f"; {len(problems)} mục cần kiểm tra" if problems else "")
        + f" · Sheet: {task._sheet_edit_url()}",
        problems=len(problems or []),
        files=files,
        followups=followups,
    )


TASK = TaskSpec(
    id="thong_ke_thu7",
    name="Số liệu HTKH Thứ 7",
    menu="Báo cáo",
    kind="report",
    services=("ccs", "mysql", "vala"),
    priority=30,
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("day", "Ngày Thứ 7", "date", "last_saturday",
              "Mặc định Thứ 7 gần nhất đã qua. Ví dụ: chạy thứ 2 ngày 19/10 thì lấy Thứ 7 17/10. "
              "Tool chèn khối mới trên cùng sheet 'SL HTKH' (khối ngày đó đã có thì chỉ điền lại số)."),
        *vala_params("Điền xong: chụp ảnh khung kết quả trên sheet, gửi qua Vala kèm tỷ lệ + link sheet."),
    ),
    run=_run,
    description="Đếm cuộc gọi 2 ca (MySQL) + Tổng XL, tồn việc (CCS) → điền khối Số liệu HTKH Thứ 7 trên Google Sheets.",
    config_schema=(
        ConfigField("thu7_sheet_url", "1. Link Google Sheets 'SL HTKH'", "text", "",
                    "File Google Sheets (ai có link đều sửa được) chứa khối 'SỐ LIỆU HTKH THỨ 7'. Để trống = file mặc định của Phòng 1. "
                    "Ví dụ: https://docs.google.com/spreadsheets/d/1-lPAKBCmz441ZCqR34908DBufGWKKwgn/edit#gid=133089200 "
                    "(mở sheet rồi copy địa chỉ trên thanh trình duyệt, nên mở đúng tab cần điền).",
                    category="Google Sheets"),
        ConfigField("thu7_sheet_tab", "2. Tên tab trong file", "text", "",
                    "Tên tab chứa khối Thứ 7. Để trống = 'SL HTKH'.", category="Google Sheets"),
        ConfigField("mysql_host", "3. MySQL tổng đài – máy chủ", "text", "",
                    "Để trống = dùng giá trị ở Quản trị → Cấu hình hệ thống (mặc định 10.3.45.15).",
                    category="MySQL tổng đài"),
        ConfigField("mysql_port", "4. MySQL – cổng", "number", 0,
                    "Để 0 = theo cấu hình hệ thống (mặc định 3306).", category="MySQL tổng đài"),
        ConfigField("mysql_user", "5. MySQL – tài khoản", "text", "",
                    "Để trống = theo cấu hình hệ thống (mặc định bkavca).", category="MySQL tổng đài"),
        ConfigField("mysql_pass", "6. MySQL – mật khẩu", "secret", "",
                    "Chỉ nhập khi khác mật khẩu ở cấu hình hệ thống. Lưu mã hóa, không hiển thị lại.",
                    category="MySQL tổng đài"),
        vala_config_field("thu7_vala_recipients"),
    ),
    schedule=ScheduleSpec(
        default_days=(0,), default_time="08:15",
        fixed_params={"day": "last_saturday"}, dedupe_params=("day",),
        skip_holidays=False, retry_count=2, retry_minutes=15,
        note="Thứ 2 hằng tuần điền số liệu Thứ 7 VỪA QUA lên Google Sheets (chạy sau Báo cáo đầu ngày 08:00). Ngày lễ vẫn chạy "
             "(chỉ điền số). Đã có lượt chạy xong cho Thứ 7 đó thì bỏ qua. Tỷ lệ cả ngày < ngưỡng -> tự gọi 'Kiểm tra tỷ lệ "
             "đáp ứng thấp' cho đúng Thứ 7 đó. Nên thử nút '▶ Chạy ngay 1 lượt' lúc máy chủ đang khóa màn hình để chắc chạy được.",
    ),
)
