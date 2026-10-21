"""
Điểm vào của bản DEMO chỉ có Task 7 / 7.1 (Rà soát Log & NKXL).
Đóng gói: .\build.bat log   (code các task khác không được đưa vào gói)
"""
import app_edition

app_edition.EDITION = "log"     # phải đặt TRƯỚC khi import giao diện

from main_app_v2 import ModernPPCTool, _report_startup_crash  # noqa: E402

if __name__ == "__main__":
    try:
        app = ModernPPCTool()
        app.mainloop()
    except Exception:
        _report_startup_crash()
