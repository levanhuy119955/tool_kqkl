"""Web adapter cho Task 1 – Kiểm tra hạn chứng thư số EJBCA (bản desktop: task_check_cert dùng Selenium + tự nhấn Enter).

Trên máy chủ: Playwright + Chrome ẩn, đăng nhập EJBCA bằng 'Chứng thư đăng nhập EJBCA (.p12)' của nhóm (tab Cấu hình).
Kết quả giữ đúng định dạng file desktop (Cert_Sap_Het_Han_30_Ngay_*.txt) để dán sang task 1.1 Gia hạn cert.
"""

import datetime
import re
import time
import urllib.parse
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec

LOGIN_CONFIG = (
    ConfigField("ejbca_login_p12", "Chứng thư đăng nhập EJBCA (.p12)", "secret", "",
                "File .p12 của tài khoản quản trị EJBCA (cái Chrome desktop vẫn hỏi chọn khi mở EJBCA). "
                "Bấm chọn file để tải lên – lưu mã hóa, không ai tải lại được.",
                options=(".p12", ".pfx"), category="Đăng nhập EJBCA"),
    ConfigField("ejbca_login_password", "Mật khẩu chứng thư đăng nhập EJBCA", "secret", "",
                "Mật khẩu mở file .p12 ở trên. Để trống = dùng 'Mật khẩu chung chứng thư số'.",
                category="Đăng nhập EJBCA"),
    ConfigField("cert_password", "Mật khẩu chung chứng thư số", "secret", "",
                "Mật khẩu enroll cert mới, mã hóa .key và ghi Pass.txt (dùng chung task 1.1, 1.2).",
                category="Chứng thư số"),
)


def _days_left(valid_to):
    match = re.match(r"(\d{4}-\d{2}-\d{2})", valid_to or "")
    if not match:
        return None
    try:
        return (datetime.datetime.strptime(match.group(1), "%Y-%m-%d").date() - datetime.date.today()).days
    except ValueError:
        return None


def _run(ctx):
    from playwright.sync_api import sync_playwright

    from app_config import get_output_dir
    from ejbca_common import EJBCA_BASE, EXPIRE_WITHIN_DAYS, ensure_ejbca_admin, web_login_context_kwargs
    from task_gia_han_cert import _list_all_usernames, check_control_flow

    def log(message):
        ctx.log(f"[EJBCA] {message}")

    login_kwargs = web_login_context_kwargs()
    now = datetime.datetime.now()
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            context = browser.new_context(ignore_https_errors=True, **login_kwargs)
            page = context.new_page()
            log("Đang kết nối tới EJBCA bằng chứng thư đăng nhập của nhóm...")
            page.goto(f"{EJBCA_BASE}/", wait_until="domcontentloaded", timeout=60000)
            ensure_ejbca_admin(page)
            log(f"Đang tìm cert hết hạn trong {EXPIRE_WITHIN_DAYS} ngày...")
            usernames = sorted(_list_all_usernames(page, ctx.stop_event, ctx.pause_event, ctx.log))
            if usernames:
                log(f"Tìm thấy {len(usernames)} cert. Bắt đầu đọc hạn...")
            for index, user in enumerate(usernames, start=1):
                check_control_flow(ctx.stop_event, ctx.pause_event, ctx.log)
                try:
                    page.goto(f"{EJBCA_BASE}/viewcertificate.xhtml?username={urllib.parse.quote(user)}",
                              wait_until="domcontentloaded", timeout=30000)
                    time.sleep(1)
                    text = page.locator("body").inner_text()
                    from_match = re.search(r"Valid from\s+([0-9\-]+ [0-9:]+(\+[0-9:]+)?)", text)
                    to_match = re.search(r"Valid to\s+([0-9\-]+ [0-9:]+(\+[0-9:]+)?)", text)
                    valid_from = from_match.group(1) if from_match else "N/A"
                    valid_to = to_match.group(1) if to_match else "N/A"
                    days = _days_left(valid_to)
                    log(f"[{index}/{len(usernames)}] {user} -> Hạn: {valid_to}"
                        + (f" (còn {days} ngày)" if days is not None else ""))
                    results.append((user, valid_from, valid_to, "" if days is None else str(days)))
                except InterruptedError:
                    raise
                except Exception as exc:
                    log(f"Lỗi đọc user {user}: {(str(exc).splitlines() or ['?'])[0][:200]}")
        finally:
            browser.close()

    if not results:
        log(f"=> Không có cert nào hết hạn trong {EXPIRE_WITHIN_DAYS} ngày (hoặc không đọc được hạn). Không xuất file.")
        return RunResult(summary=f"Không có cert hết hạn trong {EXPIRE_WITHIN_DAYS} ngày")
    name = f"Cert_Sap_Het_Han_{EXPIRE_WITHIN_DAYS}_Ngay_{now:%Y%m%d_%H%M}.txt"
    with (Path(get_output_dir()) / name).open("w", encoding="utf-8") as stream:
        stream.write(f"# Tạo lúc: {now:%d/%m/%Y %H:%M} | Cert hết hạn trong {EXPIRE_WITHIN_DAYS} ngày | {len(results)} cert\n")
        stream.write(f"{'Username':<30} | {'Valid from':<28} | {'Valid to':<28} | Còn (ngày)\n")
        stream.write("-" * 105 + "\n")
        for user, valid_from, valid_to, days in results:
            stream.write(f"{user:<30} | {valid_from:<28} | {valid_to:<28} | {days}\n")
    log(f"[+] Đã lưu {len(results)} cert vào {name}.")
    log("👉 Tải file .txt này về, rồi chọn nó ở ô '1. File danh sách' của task 'Tự động gia hạn chứng thư số'.")
    return RunResult(summary=f"{len(results)} cert sắp hết hạn: {', '.join(r[0] for r in results[:5])}"
                     + ("…" if len(results) > 5 else ""), files=[name])


TASK = TaskSpec(
    id="kiem_tra_cert",
    name="Kiểm tra hạn chứng thư số EJBCA (30 ngày)",
    menu="Chứng thư số",
    kind="report",
    services=("ejbca",),
    supports_pause=True,
    supports_screenshot=True,
    params=(),
    run=_run,
    description="Liệt kê các cert EJBCA hết hạn trong 30 ngày tới, xuất file .txt để chuyển sang task Gia hạn.",
    config_schema=(),       # chứng thư đăng nhập EJBCA + mật khẩu: ⚙ Cấu hình chung → Chứng thư số
)
