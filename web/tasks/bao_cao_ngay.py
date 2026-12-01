"""Web adapter cho Task 2 – Báo cáo số liệu HTKH đầu ngày (task_bao_cao_ngay.run_bao_cao_ngay).

Tham số giống thẻ 2 của tool desktop: Ngày (mặc định hôm qua), Bàn giao Work 59, Gửi Vala (tới ai), Trực tối.
Acc ngắt buổi sáng / ca ngày + người nhận Vala ở tab Cấu hình (giống '⚙ Cài đặt acc' của desktop).
OTP Vala hỏi trên web của người chạy; dùng tài khoản Bkav của người chạy.
"""

from datetime import date, timedelta
from pathlib import Path

from web.tasks import (ConfigField, Param, RunResult, ScheduleSpec, TaskSpec, mysql_config, tldu_followup,
                       vala_config_field, vala_params, vala_recipients)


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
        from web.tasks import cau_hinh_truc as duty

        # sáng ngày làm việc sau T7/CN/lễ: trả % Work 59 ngày thường TRƯỚC khi bàn giao (lượt 06:45 làm rồi thì bỏ qua)
        try:
            for item in duty.restore_weekday_w59(ctx):
                ctx.log(f"[!] Cần kiểm tra: {item}")
        except Exception as exc:
            ctx.log(f"[!] Chưa trả lại được Work 59 ngày thường: {str(exc).splitlines()[0][:200]} – kiểm tra tay.")
        # T7/CN/lễ đã chốt lịch: chia hồ sơ cho người lịch đang cho nhận 59 (acc ca ngày có thể nghỉ, đã bị ngắt)
        try:
            receivers = duty.w59_receivers_now(ctx)
        except Exception as exc:
            receivers = None
            ctx.log(f"[!] Không đọc được lịch đã chốt hôm nay ({str(exc).splitlines()[0][:150]}) – chia cho Acc ca ngày.")
        if receivers is None and date.today().weekday() >= 5:
            ctx.log("[!] Thứ 7 / CN nhưng không dùng được lịch đã chốt hôm nay (chưa chốt, hoặc mục Work 59 của Tự động cấu "
                    "hình trực chưa Chạy thật) – chia hồ sơ cho Acc ca ngày như ngày thường.")
        if receivers:
            ctx.log(f"[Bàn giao 59] Hôm nay theo lịch đã chốt: chia hồ sơ cho người đang nhận Work 59: {', '.join(receivers)}.")
            # acc ca ngày không trực hôm nay (đã bị ngắt 0% ở mốc đầu ngày): hồ sơ đang giữ chia luôn cho người trực
            # (anh HuyLV chốt 11/11: chia đều cho nhóm Gọi lúc 08:00; hết ca để nguyên, không chuyển nữa)
            rec_low = {a.lower() for a in receivers}
            idle_day = [a for a in day if a.lower() not in rec_low and a.lower() not in {n.lower() for n in night}]
            if idle_day:
                ctx.log(f"[Bàn giao 59] Acc ca ngày không nhận 59 hôm nay: {', '.join(idle_day)} -> chia hồ sơ đang giữ "
                        f"cho {', '.join(receivers)}.")
                # mốc đầu ngày chưa ghi sổ % ngày thường (28/11: tổng đài lỗi, mốc 07:20 hỏng) -> ghi trước khi ngắt,
                # không thì lượt sau đọc thấy 0% và sáng ngày làm việc kế tiếp không trả
                with duty.state_tx(ctx.group_id) as st:
                    if st.get("w59_reset_day") != date.today().isoformat():
                        wk = st.get("w59_weekday") or {"accs": {}, "at": date.today().isoformat()}
                        have = {a.lower() for a in wk["accs"]}
                        new = [a for a in idle_day if a.lower() not in have]
                        # shortcut: chưa đọc % thật nên ghi 100% cho acc ca ngày; nếu có acc ca ngày % khác thì đọc CCS trước
                        wk["accs"].update({a: "100" for a in new})
                        wk["daily"] = list(wk.get("daily") or []) + new
                        if wk["accs"]:
                            st["w59_weekday"] = wk
                        if new:
                            ctx.log(f"[Bàn giao 59] Mốc đầu ngày chưa ghi % ngày thường → ghi {', '.join(new)} 100% "
                                    "để sáng ngày làm việc kế tiếp trả lại.")
                night = night + idle_day
            day = receivers
        elif receivers is not None:
            # shortcut: lúc này lịch chưa cho ai nhận 59 -> vẫn chia cho Acc ca ngày như cũ; nếu hay gặp thì đổi sang giữ hồ sơ
            ctx.log("[!] Lịch đã chốt hôm nay chưa cho ai nhận Work 59 lúc này – chia cho Acc ca ngày như cũ.")
        try:
            state = duty.load_state(ctx.group_id)
            # acc ca ngày + acc chờ trả % ngày thường không ngắt; người tool vừa mở HÔM NAY (mốc sáng T7) không ngắt
            skip = {n.lower() for n in night + day} | {a.lower() for a in (state.get("w59_weekday") or {}).get("accs") or {}}
            opened = state.get("w59_opened") or {}
            today_iso = date.today().isoformat()
            weekend_w59 = [a for a in opened.get("accs") or []
                           if a.lower() not in skip and (opened.get("days") or {}).get(a) != today_iso]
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
        mysql_cfg = mysql_config(ctx.cfg, mysql_password)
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
    if ctx.group_id is not None:        # tab Số liệu đầu ngày (Lịch trực) – task KPI tháng đọc ở đây thay vì Vala
        try:
            from web import ngay_store

            ngay_store.save_from_task(ctx.group_id, report_date, report, by=ctx.user_acc, log=ctx.log)
        except Exception as exc:
            ctx.log(f"[!] Cần kiểm tra: chưa lưu được lên tab Số liệu đầu ngày ({str(exc).splitlines()[0][:150]}).")
    ctx.log("[Báo cáo ngày] 📋 Nội dung báo cáo:")
    for line in str(report or "").splitlines():
        ctx.log(f"    {line}")
    for item in problems or []:
        ctx.log(f"[!] Cần kiểm tra: {item}")
    # chỉ giữ lại danh sách khi chính phần bàn giao 59 lỗi (lỗi tồn việc 'Work 59: cột TN ...' không tính)
    handover_errors = ("Chưa ngắt được nhận việc", "Lỗi ngắt nhận việc work 59", "Chưa chia hết hồ sơ work 59",
                       "Lỗi bàn giao Work 59", "Lỗi CCS")
    if weekend_w59 and not any(str(item).startswith(handover_errors) for item in problems or []):
        try:
            from web.tasks.cau_hinh_truc import state_tx

            # chỉ xóa acc VỪA bàn giao; acc bị bỏ qua (chờ trả % ngày thường, đang nhận theo lịch) giữ lại cho lượt sau
            # (trước 11/11 xóa mọi acc không mở hôm nay – kể cả acc chưa bàn giao)
            handed = {a.lower() for a in weekend_w59}
            with state_tx(ctx.group_id) as state:
                w = state.get("w59_opened") or {}
                w["accs"] = [a for a in w.get("accs") or [] if a.lower() not in handed]
                w["days"] = {a: d for a, d in (w.get("days") or {}).items() if a.lower() not in handed}
                if w["accs"]:
                    state["w59_opened"] = w
                else:
                    state.pop("w59_opened", None)
            ctx.log("[Bàn giao 59] Đã xử lý xong acc mở Work 59 cuối tuần / ca tối – xóa khỏi danh sách ghi nhớ.")
        except Exception as exc:
            ctx.log(f"[!] Chưa xóa được danh sách ghi nhớ Work 59 ({str(exc).splitlines()[0][:150]}) – lượt Báo cáo "
                    "sau sẽ ngắt + chia lại cho các acc này (vô hại, đã 0%).")
    first = next((line for line in str(report or "").splitlines() if line.strip()), "Đã lập báo cáo.")
    rate_line = next((line for line in str(report or "").splitlines() if "Tỷ lệ đáp ứng" in line), "")
    followups, note = tldu_followup(report_date, rate_line, f"ngày {report_date:%d/%m}")
    if note:
        ctx.log(note)
    try:            # Tự lấy số liệu sau lễ (nút ở Xếp lịch → Lịch trực Lễ mục 5): lượt đầu tiên sau đợt lễ đã chốt
        import json

        import task_xep_lich as xl

        due = xl.holiday_stats_due()
        if due:
            ctx.log(f"[↪] Đợt lễ '{due}' đã xong, chưa có số liệu → tự tạo lượt 'Xếp lịch trực' lấy số liệu sau lễ.")
            followups = list(followups) + [{
                "task_id": "xep_lich", "params": {"action": "hol_stats", "extra": json.dumps({"mode": "plan", "auto": due},
                                                                                              ensure_ascii=False)},
                "reason": f"Tự lấy số liệu sau lễ '{due}'", "dedupe": ["action", "extra"], "retry": 2}]
    except Exception as exc:
        ctx.log(f"[!] Không kiểm tra được việc tự lấy số liệu sau lễ ({str(exc).splitlines()[0][:150]}).")
    return RunResult(summary=first[:300], problems=len(problems or []), files=[output.name], followups=followups)


TASK = TaskSpec(
    id="bao_cao_ngay",
    name="Báo cáo số liệu HTKH đầu ngày",
    menu="Báo cáo",
    kind="report",
    services=("ccs", "vala", "mysql"),
    priority=20,                  # sau Lập kế hoạch / mốc trực (trả Work 59 ngày thường trước khi ngắt + chia)
    locks=("work59",),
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
        fixed_params={"report_date": "yesterday_skip_hol"}, dedupe_params=("report_date",),
        note="Mỗi lượt báo cáo cho HÔM QUA. Chủ nhật không chạy -> lượt Thứ 2 báo cáo Chủ nhật; hôm qua là ngày lễ -> báo "
             "cáo bù ngày làm việc trước lễ (số ngày lễ xem tab Lịch trực Lễ); số liệu Thứ 7 do task "
             "'Số liệu HTKH Thứ 7' (hẹn Thứ 2). Đã có người chạy tay xong cho cùng ngày thì lịch tự bỏ qua, không gửi trùng. Tỷ lệ < ngưỡng -> tự gọi 'Kiểm tra tỷ lệ đáp ứng thấp' cho đúng ngày báo cáo.",
    ),
)
