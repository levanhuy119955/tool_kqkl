"""Web adapter cho Task 1.1 – Tự động gia hạn chứng thư số EJBCA (task_gia_han_cert.run_gia_han_cert).

Desktop bắt chọn file danh sách bằng tay; web bắt DÁN danh sách username (hoặc nguyên nội dung file kết quả task 1)
rồi hỏi xác nhận đúng danh sách trước khi cấp cert mới & xóa username cũ trên EJBCA.
"""

from pathlib import Path

from web.tasks import Param, RunResult, TaskSpec
from web.tasks.kiem_tra_cert import LOGIN_CONFIG


def _run(ctx):
    import task_gia_han_cert as task
    from app_config import get_output_dir

    text = str(ctx.params.get("usernames") or "")
    # File danh sách tải lên (thường là file .txt kết quả task 1) -> gộp với phần dán tay (nếu có)
    for path in ctx.params.get("list_file") or []:
        raw = Path(path).read_bytes()
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = raw.decode("cp1258", errors="replace")
        ctx.log(f"[GIA HẠN CERT] Đọc file danh sách {Path(path).name}")
        text = f"{content}\n{text}"
        try:
            Path(path).unlink(missing_ok=True)
            Path(path).parent.rmdir()
        except OSError:
            pass
    output = Path(get_output_dir())
    list_file = output / "Danh_sach_gia_han.txt"
    list_file.write_text(text + "\n", encoding="utf-8")
    names = task.read_renew_list(str(list_file))
    if not names:
        raise ValueError("Danh sách gia hạn trống – chọn file .txt tải về từ task 'Kiểm tra hạn chứng thư số', hoặc dán username (mỗi dòng 1 người).")
    preview = ", ".join(names[:15]) + (f"… (+{len(names) - 15})" if len(names) > 15 else "")
    answer = ctx.ask_user(
        "confirm",
        f"Gia hạn {len(names)} cert trên EJBCA: {preview}. Tool sẽ cấp cert mới (.1 → .2…) và XÓA username cũ. Tiếp tục?",
        timeout=600,
    )
    if answer is not True:
        ctx.log("[GIA HẠN CERT] Đã hủy theo lựa chọn của bạn – chưa gia hạn cert nào.")
        return RunResult(summary="Đã hủy, chưa gia hạn cert nào")

    before = {path.name for path in output.iterdir() if path.is_dir()}
    ok_count, problems = task.run_gia_han_cert(str(list_file), ctx.log, ctx.stop_event, ctx.pause_event)
    files = ["Danh_sach_gia_han.txt"]
    # Đưa các gói .zip + báo cáo từ thư mục Cert_Gia_Han_<giờ> lên thư mục file kết quả để tải về
    for folder in output.iterdir():
        if folder.is_dir() and folder.name not in before and folder.name.startswith("Cert_Gia_Han_"):
            for item in sorted(folder.iterdir()):
                if item.is_file():
                    (output / item.name).write_bytes(item.read_bytes())
                    files.append(item.name)
    return RunResult(
        summary=f"Gia hạn thành công {ok_count}/{len(names)} cert" + (f"; {problems} mục cần kiểm tra" if problems else ""),
        problems=problems,
        files=files,
    )


TASK = TaskSpec(
    id="gia_han_cert",
    name="Tự động gia hạn chứng thư số (EJBCA & Gen Cert)",
    menu="Chứng thư số",
    kind="report",
    services=("ejbca",),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("list_file", "1. File danh sách (.txt)", "files", None,
              "Chọn file Cert_Sap_Het_Han_30_Ngay_….txt tải về từ task 'Kiểm tra hạn chứng thư số' (sửa bớt dòng trong file nếu không gia hạn hết). "
              "Tool tự bỏ dòng tiêu đề / dòng kẻ, lấy cột Username.",
              required=False, options=(".txt",), maximum=1),
        Param("usernames", "2. Hoặc dán username (không bắt buộc)", "textarea", "",
              "Mỗi dòng 1 username; dùng khi không có file, hoặc thêm người ngoài file. "
              "Ví dụ: nguyenvana.1 → cert mới nguyenvana.2. Trước khi gia hạn tool hỏi xác nhận đúng danh sách ở 🔔.",
              required=False, options=("nguyenvana.1\ntranthib",)),
    ),
    run=_run,
    description="Cấp cert mới (Add End Entity + Enroll), xuất .zip (.cer + .key + Pass.txt) rồi xóa username cũ trên EJBCA.",
    config_schema=(),       # chứng thư đăng nhập EJBCA + mật khẩu: ⚙ Cấu hình chung → Chứng thư số
)
