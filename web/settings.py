"""Cấu hình nền tảng PPC Web."""

import os
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
DATA_ROOT = Path(os.environ.get("PROGRAMDATA") or (Path.home() / "AppData" / "Local")) / "PPC_Web"
DB_PATH = DATA_ROOT / "ppc_web.db"
TLS_DIR = DATA_ROOT / "tls"
CERT_PATH = TLS_DIR / "cert.pem"
KEY_PATH = TLS_DIR / "key.pem"
SECRET_KEY_PATH = DATA_ROOT / "secret.key"
LOG_DIR = DATA_ROOT / "logs"
SERVER_LOG_PATH = LOG_DIR / "server.log"

HOST = "0.0.0.0"
DEFAULT_PORT = 8443
# Cổng cố định do người dùng chọn: file C:\ProgramData\PPC_Web\port.txt (chỉ chứa số cổng) hoặc biến môi trường PPC_WEB_PORT
PORT_FILE = DATA_ROOT / "port.txt"
# Cổng chính bị phần mềm khác chiếm (vd BkavCA Signer Plugin cũng dùng 8443) -> thử lần lượt các cổng dự phòng này
FALLBACK_PORTS = (9443, 8444, 10443, 18443)


def _configured_port() -> int:
    raw = os.environ.get("PPC_WEB_PORT", "").strip()
    if not raw:
        try:
            raw = PORT_FILE.read_text(encoding="utf-8").strip()
        except OSError:
            raw = ""
    try:
        value = int(raw)
        return value if 1 <= value <= 65535 else DEFAULT_PORT
    except ValueError:
        return DEFAULT_PORT


PORT = _configured_port()
SESSION_MAX_AGE_SECONDS = 12 * 60 * 60
LOGIN_FAILURE_LIMIT = 5
LOGIN_FAILURE_WINDOW_SECONDS = 15 * 60
LOGIN_LOCK_SECONDS = 15 * 60
CCS_LOGIN_TIMEOUT_SECONDS = 30
COOKIE_NAME = "ppc_web_session"
KEYRING_SERVICE = "PPC_WEB"
BOOTSTRAP_ADMIN = "HuyLV"
DEFAULT_GROUP = "Phòng 1 - HTKH"
# Set PPC_WEB_MAX_CONCURRENT_RUNS or PPC_WEB_RUN_HANG_TIMEOUT_MINUTES before starting the server.
MAX_CONCURRENT_RUNS = max(1, int(os.environ.get("PPC_WEB_MAX_CONCURRENT_RUNS", "6")))
RUN_HANG_TIMEOUT_MINUTES = max(1, int(os.environ.get("PPC_WEB_RUN_HANG_TIMEOUT_MINUTES", "10")))
RUN_STOP_GRACE_SECONDS = 20
RUNS_ROOT = DATA_ROOT / "runs"
RUN_LOG_TAIL = 500

# Danh mục giữ cùng thứ tự nhóm trong thiết kế; tính năng chạy được mở theo từng bước.
TASK_CATALOG = (
    # Tên task KHÔNG kèm số thứ tự kiểu desktop (1.1, 2.3...): task đã gom theo nhóm (Loại) ở menu trái
    ("kiem_tra_cert", "Kiểm tra hạn chứng thư số EJBCA (30 ngày)", "Chứng thư số"),
    ("gia_han_cert", "Tự động gia hạn chứng thư số (EJBCA & Gen Cert)", "Chứng thư số"),
    ("export_cert_vpn", "Xuất cert VPN thủ công từ file .p12", "Chứng thư số"),
    ("bao_cao_ngay", "Báo cáo số liệu HTKH đầu ngày", "Báo cáo"),
    ("thong_ke_thu7", "Số liệu HTKH Thứ 7", "Báo cáo"),
    ("kiem_tra_tldu", "Kiểm tra tỷ lệ đáp ứng thấp", "Báo cáo"),
    ("tong_ket_mail", "Tổng kết xử lý mail gửi phụ trách", "Báo cáo"),
    ("ra_soat_tvan_ivan", "Rà soát TVAN / IVAN", "Báo cáo"),
    ("thong_ke_loi", "Thống kê lỗi CKS, IVAN, TVAN theo tháng", "Báo cáo"),
    ("bao_cao_kpi", "Tự động lập Báo cáo KPI tháng (Vala & OCR Thứ 7)", "Báo cáo"),
    ("hau_kiem_icd", "Hậu kiểm trạng thái/tình huống KT ICD HTKH Phòng 1", "CCS"),
    ("chuyen_viec_59", "Tự động mở nhận việc & phân chia hồ sơ Work 59", "CCS"),
    ("gan_thu_chua_xac_dinh", "Gán thư chưa xác định", "CCS"),
    ("xu_ly_mail_ai", "Xử lý mail tự động (AI)", "CCS"),
    ("ra_soat_log_nkxl", "Rà soát Log cuộc gọi & NKXL", "Chấm log"),
    ("ra_soat_log_nkxl_71", "Đánh giá Log từ file ghi âm có sẵn", "Chấm log"),
    ("xep_lich", "Xếp lịch trực Phòng 1", "Lịch trực"),
    ("cau_hinh_truc", "Tự động cấu hình trực (tổng đài, ca chiều, Work 59)", "Lịch trực"),
    ("vala_relay", "Tiếp nhận chat Vala -> chuyển hồ sơ cho NV", "Vala"),
)

# Task KHÔNG hiện ở menu trái, ai đăng nhập web cũng dùng được (không cần cấp quyền):
# giu_phien mở từ menu tài khoản (🔑 Đăng nhập lại CCS / Vala) và Quản trị → Phiên đăng nhập
OPEN_TASKS = {"giu_phien"}

TASK_PHASES = {
    "cau_hinh_truc": 1,
    "bao_cao_ngay": 1,
    "kiem_tra_tldu": 1,
    "thong_ke_loi": 1,
    "hau_kiem_icd": 1,
    "chuyen_viec_59": 1,
    "ra_soat_log_nkxl": 1,
    "vala_relay": 1,
    "gan_thu_chua_xac_dinh": 1,
    "xu_ly_mail_ai": 1,
    "tong_ket_mail": 1,
    "ra_soat_tvan_ivan": 1,
    "giu_phien": 1,
    "kiem_tra_cert": 2,
    "gia_han_cert": 2,
    "bao_cao_kpi": 2,
    "export_cert_vpn": 2,
    "thong_ke_thu7": 2,
    "ra_soat_log_nkxl_71": 2,
    "xep_lich": 3,
}
