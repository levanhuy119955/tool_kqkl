"""
Xuất cert VPN thủ công: từ file .p12 (tải tay khi gia hạn cert VPN bằng tay) -> .cer + .key (DES-CBC, giống KeyStore Explorer)
+ file mật khẩu Pass.txt (cùng tên với gói của task Gia hạn cert), nén thành .zip. Chuyển từ script riêng main_export_Cert_VPN.py.
"""
import os
import time
import zipfile
import warnings

warnings.filterwarnings("ignore")

from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.hazmat.primitives import serialization
from app_config import get_output_dir, fallback_note, is_runtime_overridden
# Dùng chung thuật toán .key DES-CBC, mật khẩu chung (keyring) và tên file Pass.txt với task Gia hạn cert (không giữ 2 bản code)
from task_gia_han_cert import export_openssl_des_cbc, cert_password, PASS_FILE_NAME

OUTPUT_SUBDIR = "Export_Cert_VPN"


def check_control(stop_event, pause_event):
    if stop_event and stop_event.is_set():
        raise InterruptedError("Người dùng đã dừng tiến trình.")
    while pause_event and not pause_event.is_set():
        if stop_event and stop_event.is_set():
            raise InterruptedError("Người dùng đã dừng tiến trình.")
        time.sleep(0.3)


def export_one_p12(p12_path, password, out_dir):
    """1 file .p12 -> <tên>.cer, <tên>.key, file mật khẩu và <tên>.zip chứa 3 file đó (mật khẩu đặt tên Pass.txt trong zip).
    Trả về đường dẫn .zip"""
    with open(p12_path, "rb") as f:
        p12_bytes = f.read()
    try:
        private_key, cert, _ = pkcs12.load_key_and_certificates(p12_bytes, password.encode("utf-8"))
    except ValueError:
        raise RuntimeError("mật khẩu file .p12 chưa khớp hoặc file .p12 hỏng")
    if cert is None:
        raise RuntimeError("file .p12 không có chứng thư (certificate)")
    if private_key is None:
        raise RuntimeError("file .p12 không có private key")

    base_name = os.path.splitext(os.path.basename(p12_path))[0]
    cer_path = os.path.join(out_dir, f"{base_name}.cer")
    key_path = os.path.join(out_dir, f"{base_name}.key")
    txt_path = os.path.join(out_dir, f"{base_name}_Pass.txt")    # ngoài zip giữ tên riêng để nhiều file không đè nhau
    zip_path = os.path.join(out_dir, f"{base_name}.zip")

    with open(cer_path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
    with open(key_path, "wb") as f:
        f.write(export_openssl_des_cbc(private_key, password))
    with open(txt_path, "w", encoding="utf-8") as f:
        f.write(password)

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
        zipf.write(cer_path, arcname=f"{base_name}.cer")
        zipf.write(key_path, arcname=f"{base_name}.key")
        zipf.write(txt_path, arcname=PASS_FILE_NAME)
    return zip_path


def run_export_cert_vpn(p12_files, password=None, log_callback=print, stop_event=None, pause_event=None):
    """password trống -> mật khẩu chung chứng thư số (keyring). Trả về (số file xuất được, số file lỗi)"""
    if not p12_files:
        raise ValueError("Chưa chọn file .p12 nào.")
    password = password or cert_password()
    out_dir = os.path.join(get_output_dir(refresh=True), OUTPUT_SUBDIR)
    os.makedirs(out_dir, exist_ok=True)
    log_callback(f"[Export Cert VPN] Xuất {len(p12_files)} file .p12 -> thư mục: {out_dir}")
    note = fallback_note(out_dir)
    if note:
        log_callback(f"[Export Cert VPN] {note}")

    ok, failed = 0, 0
    for idx, p12_path in enumerate(p12_files, start=1):
        check_control(stop_event, pause_event)
        name = os.path.basename(p12_path)
        if not os.path.exists(p12_path):
            log_callback(f"[Export Cert VPN] [{idx}/{len(p12_files)}] [-] Không thấy file: {p12_path}")
            failed += 1
            continue
        try:
            zip_path = export_one_p12(p12_path, password, out_dir)
            log_callback(f"[Export Cert VPN] [{idx}/{len(p12_files)}] [+] {name} (.cer + .key DES-CBC + {PASS_FILE_NAME}) -> {zip_path}")
            ok += 1
        except Exception as e:
            log_callback(f"[Export Cert VPN] [{idx}/{len(p12_files)}] [-] {name}: {e}")
            failed += 1

    log_callback(f"[Export Cert VPN] Hoàn tất: {ok} file thành công" + (f", {failed} file lỗi" if failed else "") + ".")
    if ok and not is_runtime_overridden():      # PPC Web: không mở cửa sổ Explorer trên máy chủ (file tải về từ web)
        try:
            os.startfile(out_dir)       # mở thư mục kết quả như script cũ
        except Exception:
            pass
    return ok, failed
