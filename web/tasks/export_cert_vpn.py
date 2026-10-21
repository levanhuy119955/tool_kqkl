"""Web adapter cho Task 1.2 – Xuất cert VPN thủ công từ file .p12 (task_export_cert_vpn.run_export_cert_vpn).

Người dùng tải lên 1 hoặc nhiều file .p12; mật khẩu = mật khẩu chung chứng thư số của nhóm (cert_password, nhập từ tool desktop
hoặc đặt ở tab Cấu hình). Kết quả: mỗi file 1 gói .zip (.cer + .key DES-CBC + Pass.txt) để tải về.
"""

from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec


def _run(ctx):
    import task_export_cert_vpn as task
    from app_config import get_output_dir, load_secret

    files = list(ctx.params.get("p12_files") or [])
    # Ô "Mật khẩu file .p12" trên tab Chạy (nếu nhập) ưu tiên hơn mật khẩu chung ở tab Cấu hình
    password = load_secret("param_p12_password") or load_secret("cert_password")
    if not password:
        raise ValueError("Chưa có mật khẩu: nhập ô 'Mật khẩu file .p12' khi chạy, hoặc quản trị đặt "
                         "'Mật khẩu chung chứng thư số' ở tab Cấu hình của task này.")
    if load_secret("param_p12_password"):
        ctx.log("[i] Dùng mật khẩu nhập riêng cho lượt này (không lưu lại).")
    ok, failed = task.run_export_cert_vpn(files, password, ctx.log, ctx.stop_event, ctx.pause_event)
    output = Path(get_output_dir()) / task.OUTPUT_SUBDIR
    zips = sorted(path.name for path in output.glob("*.zip")) if output.is_dir() else []
    # Đưa các gói .zip lên thư mục file kết quả của lượt để tải về
    for name in zips:
        (Path(get_output_dir()) / name).write_bytes((output / name).read_bytes())
    return RunResult(summary=f"{ok} file xuất được" + (f", {failed} file lỗi" if failed else ""), problems=failed, files=zips)


TASK = TaskSpec(
    id="export_cert_vpn",
    name="Xuất cert VPN thủ công từ file .p12",
    menu="Chứng thư số",
    kind="report",
    services=("ejbca",),
    supports_pause=True,
    params=(
        Param("p12_files", "File .p12", "files", None,
              "Chọn 1 hoặc nhiều file .p12 tải về khi gia hạn cert VPN bằng tay (tối đa 5 MB / file). "
              "Mỗi file xuất ra 1 gói .zip gồm .cer + .key (DES-CBC) + Pass.txt.",
              options=(".p12", ".pfx"), maximum=5),
        Param("p12_password", "Mật khẩu file .p12 (không bắt buộc)", "password", "",
              "Chỉ nhập khi file .p12 có mật khẩu KHÁC mật khẩu chung chứng thư số. Để trống = dùng mật khẩu ở tab Cấu hình. "
              "Mật khẩu này cũng được ghi vào Pass.txt trong gói .zip; không lưu lại trên máy chủ.",
              required=False),
    ),
    run=_run,
    description="Từ file .p12 → .cer + .key (DES-CBC, giống KeyStore Explorer) + Pass.txt, nén thành .zip để tải về.",
    config_schema=(
        ConfigField("cert_password", "Mật khẩu chung chứng thư số", "secret", "",
                    "Mật khẩu của các file .p12 / .key (dùng chung task Gia hạn cert). Lưu mã hóa, không hiển thị lại.",
                    category="Chứng thư số"),
    ),
)
