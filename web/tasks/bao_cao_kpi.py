"""Web adapter cho Task 4 – Tự động lập Báo cáo KPI tháng (task_bao_cao_kpi.run_tao_bao_cao_kpi).

Từ 17/11 (anh HuyLV): web KHÔNG vào Vala nữa – ngày thường đọc tab 'Số liệu đầu ngày' (web.ngay_store, task Báo cáo
đầu ngày tự lưu), Thứ 7 đọc ô Nhận xét của tab 'Số liệu HTKH Thứ 7' (web.thu7_store). Desktop vẫn gom tin Vala.
"""

from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec


def _day_text(group_id, day):
    """-> (nội dung báo cáo | None, tên tab)"""
    if day.weekday() == 5:
        from web import thu7_store

        rec = thu7_store.load(group_id).get(day.isoformat())
        return ((rec or {}).get("note") or None), "Số liệu HTKH Thứ 7"
    from web import ngay_store

    return ngay_store.text_for(group_id, day), "Số liệu đầu ngày"


def _overtime(group_id):
    """-> overtime(acc, tuần KPI): tổng giờ làm thêm tuần đó trên tab Chấm công (Thứ 6 → Thứ 5, không gồm CN + lễ)"""
    from web import cham_cong_store as cc

    data = cc.load(group_id)

    def hours(acc, w):
        week = data.get(cc.week_key(w["end"]))
        if not week or acc.lower() not in {s["acc"].lower() for s in week.get("staff") or []}:
            return None
        real = next(s["acc"] for s in week["staff"] if s["acc"].lower() == acc.lower())
        return cc.ot_total(week, real)

    return hours


def _cham_cong(group_id, log):
    """-> hàm(workbook, tuần KPI): mỗi tuần 1 sheet 'Cham cong T<số tuần>', trả về [vấn đề]"""
    from app_config import read_config
    from web import cham_cong_store as cc

    def write(wb, weeks):
        keys = [cc.week_key(w["end"]) for w in weeks]
        pay = int(read_config().get("kpi_ca56_pay") or 200000)
        try:            # lỗi phần chấm công không được làm hỏng file KPI chính
            data, duty, problems = cc.load(group_id), cc.roster_duty(group_id, keys), []
            for key in keys:
                problems += cc.month_sheet(wb.create_sheet(f"Cham cong T{int(key[6:])}"), [key], data, duty, pay)
        except Exception as exc:
            log(f"[KPI] ⚠ Không lập được sheet Chấm công: {exc}")
            return [f"Sheet Chấm công lỗi: {exc}"]
        log(f"[KPI] Thêm {len(keys)} sheet Chấm công (mỗi tuần 1 sheet)" + (f", {len(problems)} mục cần kiểm tra" if problems else ""))
        return problems

    return write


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
    if ctx.group_id is None:
        raise ValueError("Chọn nhóm để chạy: số liệu lấy từ trang Lịch trực của nhóm.")
    if (month.year, month.month) == (today.year, today.month):
        ctx.log(f"[!] Tháng {month:%m/%Y} chưa kết thúc: các ngày từ hôm nay trở đi chưa có báo cáo nên sẽ để trống. "
                "KPI tháng thường lập vào đầu tháng sau.")
    problems = task.run_tao_bao_cao_kpi(
        target_month=month.month,
        target_year=month.year,
        vala_user=ctx.user_acc,
        vala_pass=ctx.user_pwd,
        log_callback=ctx.log,
        stop_event=ctx.stop_event,
        pause_event=ctx.pause_event,
        day_text=lambda d: _day_text(ctx.group_id, d),
        overtime=_overtime(ctx.group_id),
        cham_cong=_cham_cong(ctx.group_id, ctx.log),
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
    name="Tự động lập Báo cáo KPI tháng",
    menu="Báo cáo",
    kind="report",
    services=(),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("month", "Tháng báo cáo", "month_year", "last_month",
              "Mặc định tháng trước. Ví dụ: đầu tháng 11 chạy để lập KPI tháng 10. "
              "Tool đọc tab Số liệu đầu ngày + Số liệu HTKH Thứ 7 trên trang Lịch trực, ghi vào template KPI 4 / 5 tuần."),
    ),
    run=_run,
    description="Gom tỷ lệ đáp ứng & tồn việc từng ngày từ tab Số liệu đầu ngày / Số liệu HTKH Thứ 7, giờ làm thêm từng tuần "
                "từ tab Chấm công (Lịch trực) → file Excel KPI tháng + mỗi tuần 1 sheet Cham cong (chấm công, ca giảm trừ, làm thêm, trực Ca 5-6).",
    config_schema=(
        ConfigField("kpi_total_staff", "Tổng số NV (tính tỷ lệ vi phạm)", "number", 0,
                    "Số NV dùng làm mẫu số cho 'tỷ lệ vi phạm tồn việc' từng tuần. Để 0 = tự tìm ô 'Tổng NV' trong file mẫu "
                    "(không thấy thì dùng 20). Ví dụ: Phòng 1 có 22 NV thì nhập 22.",
                    category="Tính toán"),
        ConfigField("kpi_ca56_pay", "Tiền trực Ca 5-6 mỗi ngày (đ)", "number", 200000,
                    "Sheet 'Cham cong': cột Trực Ca 5-6 = số ngày Thứ 2-6 NV có tên ở Ca 5 / Ca 6 trong Lịch đã chốt × số tiền này.",
                    category="Tính toán"),
    ),
)
