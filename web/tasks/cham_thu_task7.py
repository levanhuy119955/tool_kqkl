"""Chấm thử 1 file ghi âm theo cấu hình chấm Task 7 ĐANG SỬA (giống nút 🧪 Chấm thử của tool desktop).

Task ẩn (không có trên menu): tạo từ trình sửa cấu hình chấm qua /api/task7/groups/<nhóm>/test-run. Không tra CCS, không ghi
Excel / lịch sử; file ghi âm tải lên bị xóa ngay khi chấm xong (kể cả lỗi / hủy).
"""

import json
import os
from datetime import datetime

from web.tasks import Param, RunResult, TaskSpec


def _log_block(log, text):
    # Mỗi dòng log tối đa ~4000 ký tự -> in từng dòng để bóc băng dài không bị cắt
    for line in str(text or "").splitlines() or [""]:
        log(line)


def _run(ctx):
    import cau_hinh_cham as scoring
    from task_ra_soat_log_nkxl import test_evaluate_file

    path = str(ctx.params.get("file_path") or "")
    try:
        if not path or not os.path.isfile(path):
            raise RuntimeError("Không tìm thấy file ghi âm đã tải lên (có thể đã quá hạn). Hãy tải lại file.")
        profile = scoring.normalize(json.loads(ctx.params.get("profile_json") or "{}"))
        call_time = None
        raw_time = str(ctx.params.get("call_time") or "").strip()
        if raw_time:
            for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y"):
                try:
                    call_time = datetime.strptime(raw_time, fmt)
                    break
                except ValueError:
                    continue
        ctx.log(f"▶ Chấm thử: {ctx.params.get('file_name') or os.path.basename(path)} — cấu hình '{profile['ten']}' (bản đang sửa)")
        ev, usage = test_evaluate_file(
            profile, path,
            str(ctx.params.get("acc") or ""), str(ctx.params.get("phone") or ""), call_time,
            str(ctx.params.get("nkxl") or ""),
            log_cb=ctx.log, stop_event=ctx.stop_event,
        )
        ctx.log("=" * 60)
        ctx.log(f"[+] KẾT QUẢ CHẤM THỬ - cấu hình '{profile['ten']}' (bản đang sửa)")
        if ev.get("direction"):
            ctx.log(f"Chiều gọi: {ev['direction']}")
        if ev.get("score") is not None or ev.get("grade"):
            ctx.log(f"ĐIỂM: {ev.get('score', '')}    XẾP LOẠI: {ev.get('grade', '')}")
            _log_block(ctx.log, scoring.errors_text(ev))
        for column in scoring.task_columns(profile):
            item = (ev.get("cols") or {}).get(column["id"])
            if item:
                ctx.log("")
                ctx.log(f"■ {column['ten']} ({scoring.KIEU_LABEL[column['kieu']]})")
                _log_block(ctx.log, item.get("text", ""))
        if ev.get("ket_luan"):
            ctx.log("")
            ctx.log("■ Kết luận chung")
            _log_block(ctx.log, ev["ket_luan"])
        ctx.log("")
        ctx.log("■ Bóc băng hội thoại")
        _log_block(ctx.log, ev.get("transcript", ""))
        cost = float((usage or {}).get("cost_vnd") or 0)
        ctx.log("")
        ctx.log(f"Chi phí ước tính lần chấm thử: ~{cost:,.0f} đ".replace(",", "."))
        summary = f"Điểm {ev.get('score', '—')} · {ev.get('grade', '') or 'không xếp loại'}"
        return RunResult(summary=summary)
    finally:
        try:
            if path and os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass


TASK = TaskSpec(
    id="cham_thu_task7",
    name="Chấm thử cấu hình Task 7",
    menu="Chấm log",
    kind="report",
    services=("ai",),
    supports_pause=False,
    params=(
        Param("file_path", "File ghi âm", "text", "", required=True),
        Param("file_name", "Tên file", "text", "", required=False),
        Param("profile_json", "Cấu hình đang sửa", "text", "{}", required=True),
        Param("acc", "NV", "text", "", required=False),
        Param("phone", "SĐT KH", "text", "", required=False),
        Param("call_time", "Ngày giờ gọi", "text", "", required=False),
        Param("nkxl", "NKXL", "text", "", required=False),
    ),
    run=_run,
    description="Chấm thử 1 file ghi âm theo cấu hình chấm đang sửa (không tra CCS, không ghi lịch sử).",
)
