"""Web adapter cho Task 8 – Tiếp nhận chat Vala → chuyển hồ sơ cho NV (task_vala_relay.py, chạy LIÊN TỤC).

Dùng tài khoản Bkav của người bấm Chạy (Vala + CCS). OTP Vala hỏi trên web (task_bao_cao_ngay._vala_web_otp).
Nhật ký chuyển / trạng thái tin đã xử lý nằm ở thư mục dữ liệu lâu dài của nhóm (get_persistent_data_dir).
"""

from web.tasks import ConfigField, Param, RunResult, TaskSpec

MODE_DRY = "Chạy thử (chỉ ghi log, KHÔNG chuyển, KHÔNG like)"
MODE_REAL = "Chạy thật (chuyển tiếp cho NV + bấm like)"


def _run(ctx):
    import task_vala_relay as relay
    from app_config import update_config
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    mode = "real" if ctx.params.get("mode") == MODE_REAL else "dry"
    update_config({"vala_relay_run_mode": mode})       # chỉ trong bộ nhớ của lượt này
    cfg = relay.load_cfg()
    once = bool(ctx.params.get("once"))
    fresh = bool(ctx.params.get("fresh_start"))
    ctx.log(f"[Task 8] Tài khoản Vala / CCS: {ctx.user_acc} · {'CHẠY THỬ' if mode == 'dry' else 'CHẠY THẬT'}"
            + (" · quét 1 lượt rồi dừng" if once else " · theo dõi liên tục tới khi bấm Dừng hẳn")
            + (" · bắt đầu mới: bỏ qua các tin đang có" if fresh else " · xử lý cả tin đăng lúc tool tắt"))
    relay.run_vala_relay(ctx.user_acc, ctx.user_pwd, cfg, ctx.log, ctx.stop_event, ctx.pause_event, once=once,
                         fresh_start=fresh)
    return RunResult(summary="Đã quét xong 1 lượt." if once else "Đã dừng theo dõi Vala.")


TASK = TaskSpec(
    id="vala_relay",
    name="Tiếp nhận chat Vala -> chuyển hồ sơ cho NV",
    menu="Vala",
    kind="continuous",
    services=("ccs", "vala"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("mode", "Chế độ chạy", "select", MODE_DRY,
              "Chạy thử: chỉ ghi nhật ký 'sẽ làm gì', không chuyển, không like – nên chạy thử trước. "
              "Chạy thật: chuyển tiếp tin cho NV XLC và bấm like.",
              options=(MODE_DRY, MODE_REAL)),
        Param("fresh_start", "Bắt đầu mới: bỏ qua các tin đang có trong box", "bool", True,
              "Tick (mặc định): chỉ xử lý tin đăng SAU lúc bấm Chạy – các tin cũ (vd từ 17h hôm qua khi tool tắt) bị bỏ qua. "
              "Bỏ tick: xử lý bù cả các tin đăng trong lúc tool tắt mà chưa xử lý (tránh sót hồ sơ qua đêm).",
              required=False),
        Param("once", "Chỉ quét 1 lượt rồi dừng", "bool", False,
              "Tick để quét các box 1 lần rồi tự dừng (giống nút 'Quét 1 lượt rồi dừng' của desktop). Không tick = theo dõi liên tục."),
    ),
    run=_run,
    description="Theo dõi box chat Vala: tin có link hồ sơ CCS → chuyển tiếp cho NV xử lý chính + like; tin chỉ có text → tra SĐT; "
                "reply nhắc gấp → nhắn NV. Mỗi nhóm 1 lượt chạy liên tục.",
    config_schema=(
        ConfigField("vala_relay", "Cấu hình Task 8", "json", {}, category="Task 8"),
    ),
    config_ui="vala_relay",
)
