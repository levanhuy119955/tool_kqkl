"""
Phiên bản đóng gói của tool:
  - "full": đầy đủ mọi task (main_app_v2.py)
  - "log" : chỉ Task 7 / 7.1 Rà soát Log & NKXL (bản demo) - main_log_demo.py đặt EDITION = "log" trước khi mở giao diện
"""
EDITION = "full"


def is_log_only() -> bool:
    return EDITION == "log"
