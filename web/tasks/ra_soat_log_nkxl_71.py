"""Web adapter cho Task 7.1 – chấm log từ file ghi âm người dùng tải lên (task_ra_soat_log_nkxl.run_ra_soat_log_manual).

Dùng chung hạ tầng chấm của Task 7: kho cấu hình chấm riêng (hồ sơ có task = "task71"), lịch sử chấm chung với Task 7.
Thông tin NV / SĐT / thời điểm gọi lấy theo tên file ghi âm của tổng đài (giữ nguyên tên file khi tải lên).
"""

from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec


def _parse_file_info(text, files, log):
    """Ô 'Thông tin file điền tay' (giống các ô NV / SĐT / ngày giờ của card 7.1 desktop):
    mỗi dòng 'tên file | acc NV | SĐT | dd/mm/yyyy HH:MM' (ô nào không biết thì để trống) -> {đường dẫn file: info}"""
    from datetime import datetime

    by_name = {Path(path).name.lower(): path for path in files}
    result = {}
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split("|")]
        path = by_name.get(parts[0].lower())
        if not path:
            log(f"[!] Dòng {number} ô thông tin file: không có file tên '{parts[0]}' trong các file đã chọn – bỏ qua.")
            continue
        info = {}
        if len(parts) > 1 and parts[1]:
            info["acc"] = parts[1]
        if len(parts) > 2 and parts[2]:
            info["phone"] = parts[2]
        if len(parts) > 3 and parts[3]:
            for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y"):
                try:
                    info["call_time"] = datetime.strptime(parts[3], fmt)
                    break
                except ValueError:
                    continue
            else:
                log(f"[!] Dòng {number}: ngày giờ '{parts[3]}' không đúng dạng dd/mm/yyyy HH:MM – bỏ qua ô này.")
        if info:
            result[path] = info
    return result


def _run(ctx):
    import task_ra_soat_log_nkxl as task
    from app_config import get_output_dir, load_secret
    from web.runner.bridge import check_pause_and_stop
    from web.tasks.ra_soat_log_nkxl import apply_ai_model

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    files = list(ctx.params.get("wav_files") or [])
    if not files:
        raise ValueError("Chưa chọn file ghi âm nào.")
    file_info = _parse_file_info(str(ctx.params.get("file_info") or ""), files, ctx.log)
    for path in files:
        acc, phone, when = task.parse_filename_info(Path(path).name)
        info = file_info.get(path, {})
        acc, phone = info.get("acc") or acc, info.get("phone") or phone
        when = info.get("call_time") or when
        ctx.log(f"[7.1] {Path(path).name}: NV {acc} | SĐT {phone}"
                + (f" | {when:%d/%m/%Y %H:%M}" if hasattr(when, "strftime") else " | giờ gọi: không rõ")
                + (" (điền tay)" if info else ""))
    result = task.run_ra_soat_log_manual(
        file_info=file_info,
        wav_files=files,
        ccs_user=ctx.user_acc,
        ccs_pass=ctx.user_pwd,
        gemini_api_key=load_secret("gemini_api_key"),
        openai_api_key=load_secret("openai_api_key"),
        ai_model_name=apply_ai_model(ctx),
        log_callback=ctx.log,
        stop_event=ctx.stop_event,
        pause_event=ctx.pause_event,
    )
    # File tải lên chỉ dùng cho lượt này: chấm xong thì xóa khỏi máy chủ
    for path in files:
        try:
            Path(path).unlink(missing_ok=True)
            Path(path).parent.rmdir()
        except OSError:
            pass
    output = Path(get_output_dir())
    out_files = [path.name for path in output.iterdir() if path.is_file()] if output.is_dir() else []
    if isinstance(result, tuple) and len(result) >= 3:
        problems = max(0, int(result[2] or 0))
        summary = f"{result[0]}/{len(files)} file đã chấm" + (f"; {problems} file AI lỗi" if problems else "")
    else:
        problems = 0
        summary = "Đã chấm xong các file ghi âm."
    return RunResult(summary=summary, problems=problems, files=out_files)


TASK = TaskSpec(
    id="ra_soat_log_nkxl_71",
    name="Đánh giá Log từ file ghi âm có sẵn",
    menu="Chấm log",
    kind="report",
    services=("ccs", "ai"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("wav_files", "File ghi âm", "files", None,
              "Chọn 1 hoặc nhiều file ghi âm (.wav, .mp3...), tối đa 100 MB / file. Giữ nguyên tên file tải từ tổng đài "
              "để tool bóc được máy lẻ NV, SĐT và giờ gọi – vd: 2025-10-01_09-15-30_0912345678_201.wav. "
              "Có SĐT thì tool tra thêm NKXL trên CCS bằng tài khoản của chính bạn.",
              options=(".wav", ".mp3", ".aac", ".ogg", ".flac"), maximum=100),
        Param("profile_id", "Cấu hình chấm", "profile", None,
              "Chọn bộ cấu hình chấm của nhóm (sửa ở tab Cấu hình chấm)."),
        Param("file_info", "Thông tin file điền tay (không bắt buộc)", "textarea", "",
              "Chỉ cần khi file đã bị đổi tên (vd log1.wav) nên tool không bóc được NV / SĐT / giờ gọi từ tên file. "
              "Mỗi dòng 1 file: tên file | acc NV | SĐT | dd/mm/yyyy HH:MM – ô không biết để trống. "
              "Ví dụ: log1.wav | ThanhTTb | 0978988803 | 18/09/2026 10:37. Log lượt chạy ghi rõ thông tin tool dùng cho từng file.",
              required=False, options=("log1.wav | ThanhTTb | 0978988803 | 18/09/2026 10:37",)),
    ),
    run=_run,
    description="Chấm các file ghi âm tự chọn theo cấu hình chấm 7.1 của nhóm, xuất Excel kết quả.",
    config_schema=(
        ConfigField("cau_hinh_cham_profiles", "Kho cấu hình chấm", "json", [],
                    "Các bộ cấu hình chấm của nhóm cho task này; cấu hình của task 'Rà soát Log cuộc gọi & NKXL' không bị thay đổi.", category="Cấu hình chấm"),
        ConfigField("cau_hinh_cham_active_id", "Cấu hình chấm mặc định", "text", "",
                    "Cấu hình chấm được chọn sẵn khi người trong nhóm mở task này.", category="Cấu hình chấm"),
        ConfigField("ai_model", "Mô hình AI", "select", "",
                    "Để trống = dùng mô hình AI của task 'Rà soát Log cuộc gọi & NKXL'.", category="AI"),
    ),
    config_ui="task7",
)
