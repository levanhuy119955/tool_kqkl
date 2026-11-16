"""Web adapter cho Task 2.1 – Số liệu HTKH Thứ 7 (task_thong_ke_thu7.run_thong_ke_thu7).

MySQL tổng đài (mật khẩu ở Cấu hình hệ thống) + CCS (tài khoản Bkav của người chạy) -> lưu số liệu vào tab
'Số liệu HTKH Thứ 7' của trang /lich-truc/<nhóm> (web.thu7_store; bỏ Google Sheets từ 16/11).
"""

from datetime import date

import re

from web.tasks import (ConfigField, Param, RunResult, ScheduleSpec, TaskSpec, mysql_config, tldu_followup, vala_config_field,
                       vala_params, vala_recipients)


def page_url(group_id) -> str:
    """Link tab Số liệu HTKH Thứ 7 cho caption Vala.
    shortcut: lấy IP LAN của máy chủ + cổng cấu hình (settings.PORT); máy chủ đổi sang cổng dự phòng thì link sai cổng"""
    import socket

    from web import settings

    host = "localhost"
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.connect(("192.0.2.1", 80))
            host = probe.getsockname()[0]
        finally:
            probe.close()
    except OSError:
        pass
    return f"https://{host}:{settings.PORT}/lich-truc/{group_id}/so-lieu-thu7"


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
    mysql_cfg = mysql_config(ctx.cfg, password)
    staff = [str(acc) for acc in (ctx.cfg.get("work59_all_accs") or []) if str(acc).strip()]
    seen = {"rate": ""}

    def log(text):
        # Bắt tỷ lệ cả ngày (TB 2 ca, Nhánh 1 + 2 – đúng số ghi ô Nhận xét) để quyết định tự gọi Kiểm tra tỷ lệ đáp ứng
        match = re.search(r"Tỷ lệ đáp ứng \(Nhánh 1 \+ 2, TB 2 ca\):\s*([\d.,]+%)", str(text))
        if match:
            seen["rate"] = match.group(1)
        ctx.log(text)

    from web import thu7_store

    if not ctx.group_id:
        raise ValueError("Lượt chạy không gắn nhóm – không biết lưu số liệu vào trang của nhóm nào.")

    def save(d, values):
        thu7_store.save_from_task(ctx.group_id, d, values, by=ctx.user_acc, log=ctx.log)
        ctx.log(f"[Thứ 7] [+] Đã lưu số liệu Thứ 7 {d:%d/%m/%Y} lên trang: {page_url(ctx.group_id)}")

    problems = task.run_thong_ke_thu7(day, ctx.user_acc, ctx.user_pwd, mysql_cfg, staff,
                                      log_callback=log, stop_event=ctx.stop_event, pause_event=ctx.pause_event, save=save)
    for item in problems or []:
        ctx.log(f"[!] Cần kiểm tra: {item}")
    followups, note = tldu_followup(day, seen["rate"], f"Thứ 7 {day:%d/%m}")
    if note:
        ctx.log(note)
    # Ảnh bảng vừa lưu (Chrome ẩn) -> file kết quả + gửi Vala
    from pathlib import Path

    from app_config import get_output_dir

    files = []
    image = Path(get_output_dir()) / f"So_lieu_Thu7_{day:%d_%m_%Y}.png"
    try:
        thu7_store.render_png(day, thu7_store.load(ctx.group_id)[day.isoformat()], image)
        files.append(image.name)
    except Exception as exc:
        image = None
        problems = list(problems or []) + [f"Không chụp được ảnh bảng số liệu: {str(exc).splitlines()[0][:200]}"]
        ctx.log(f"[!] Không chụp được ảnh bảng số liệu: {exc}")
    if ctx.params.get("send_vala"):
        from task_bao_cao_ngay import send_via_vala

        caption = (f"Số liệu HTKH Thứ 7 ngày {day:%d/%m/%Y}"
                   + (f" – tỷ lệ đáp ứng {seen['rate']}" if seen["rate"] else "")
                   + f"\nChi tiết: {page_url(ctx.group_id)}")
        try:
            send_via_vala(caption, ctx.user_acc, ctx.user_pwd, vala_recipients(ctx, "thu7_vala_recipients") or None,
                          ctx.log, ctx.stop_event, ctx.pause_event, image_path=str(image) if image else None)
        except (InterruptedError,):
            raise
        except Exception as exc:
            problems = list(problems or []) + [f"Chưa gửi được Vala: {str(exc).splitlines()[0][:200]}"]
            ctx.log(f"[!] Chưa gửi được Vala: {exc}")
    return RunResult(
        summary=f"Đã lưu số liệu Thứ 7 {day:%d/%m/%Y} lên trang Số liệu HTKH Thứ 7"
        + (f" · tỷ lệ {seen['rate']}" if seen["rate"] else "")
        + (f"; {len(problems)} mục cần kiểm tra" if problems else "")
        + f" · {page_url(ctx.group_id)}",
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
              "Lưu vào tab 'Số liệu HTKH Thứ 7' của trang /lich-truc (Thứ 7 đó đã có thì cập nhật số; NV Nghe / NV Gọi / "
              "Tổng XL / Nhận xét đã sửa tay thì giữ)."),
        *vala_params("Lưu xong: gửi ảnh bảng số liệu qua Vala kèm tỷ lệ + link trang."),
    ),
    run=_run,
    description="Đếm cuộc gọi 2 ca (MySQL) + Tổng XL, tồn việc (CCS) → lưu bảng Số liệu HTKH Thứ 7 lên trang /lich-truc (sửa / tải ảnh / Excel ở đó).",
    config_schema=(
        ConfigField("mysql_host", "1. MySQL tổng đài – máy chủ", "text", "",
                    "Để trống = dùng giá trị ở Quản trị → Cấu hình hệ thống (mặc định 10.3.45.15).",
                    category="MySQL tổng đài"),
        ConfigField("mysql_port", "2. MySQL – cổng", "number", 0,
                    "Để 0 = theo cấu hình hệ thống (mặc định 3306).", category="MySQL tổng đài"),
        ConfigField("mysql_user", "3. MySQL – tài khoản", "text", "",
                    "Để trống = theo cấu hình hệ thống (mặc định bkavca).", category="MySQL tổng đài"),
        ConfigField("mysql_pass", "4. MySQL – mật khẩu", "secret", "",
                    "Chỉ nhập khi khác mật khẩu ở cấu hình hệ thống. Lưu mã hóa, không hiển thị lại.",
                    category="MySQL tổng đài"),
        vala_config_field("thu7_vala_recipients"),
    ),
    schedule=ScheduleSpec(
        default_days=(0,), default_time="08:15",
        fixed_params={"day": "last_saturday"}, dedupe_params=("day",),
        skip_holidays=False, retry_count=2, retry_minutes=15,
        note="Thứ 2 hằng tuần lưu số liệu Thứ 7 VỪA QUA lên trang /lich-truc (chạy sau Báo cáo đầu ngày 08:00). Ngày lễ vẫn chạy "
             "(chỉ điền số). Đã có lượt chạy xong cho Thứ 7 đó thì bỏ qua. Tỷ lệ cả ngày < ngưỡng -> tự gọi 'Kiểm tra tỷ lệ "
             "đáp ứng thấp' cho đúng Thứ 7 đó. Nên thử nút '▶ Chạy ngay 1 lượt' lúc máy chủ đang khóa màn hình để chắc chạy được.",
    ),
)
