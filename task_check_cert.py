import os
import re
import time
import datetime
import urllib.parse
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from app_config import get_output_dir, save_output_file
from ejbca_common import EJBCA_BASE, EXPIRE_WITHIN_DAYS, MAX_PAGES, start_auto_enter


def switch_to_content_frame_if_exists(driver):
    driver.switch_to.default_content()
    frames = driver.find_elements(By.TAG_NAME, "frame") + driver.find_elements(By.TAG_NAME, "iframe")
    for frame in frames:
        name_or_id = frame.get_attribute("name") or frame.get_attribute("id") or ""
        if any(keyword in name_or_id.lower() for keyword in ["content", "main", "body", "basefrm"]):
            driver.switch_to.frame(frame)
            return True
    return False


def check_control_flow(stop_event, pause_event, log_callback):
    """Kiểm tra xem người dùng có bấm Dừng hoặc Tạm dừng không"""
    if stop_event and stop_event.is_set():
        raise InterruptedError("Người dùng đã hủy tiến trình.")

    if pause_event and not pause_event.is_set():
        log_callback("[EJBCA] ⏸ Tiến trình đang tạm dừng. Chờ bạn bấm Tiếp tục...")
        while not pause_event.is_set():
            if stop_event and stop_event.is_set():
                raise InterruptedError("Người dùng đã hủy tiến trình.")
            time.sleep(0.5)
        log_callback("[EJBCA] ▶ Tiến trình tiếp tục chạy...")


def _find_next_button(driver):
    """Nút sang trang kết quả tiếp theo (EJBCA chia trang khi danh sách dài). Không có -> None"""
    xpath = ("//input[(@type='submit' or @type='button') and "
             "(contains(translate(@value,'NEXT','next'),'next') or contains(translate(@name,'NEXT','next'),'next'))]"
             " | //a[contains(translate(normalize-space(.),'NEXT','next'),'next')]")
    for el in driver.find_elements(By.XPATH, xpath):
        try:
            if el.is_displayed() and el.is_enabled():
                return el
        except Exception:
            continue
    return None


def _collect_usernames_all_pages(driver, stop_event, pause_event, log_callback) -> list:
    """Đọc username ở MỌI trang kết quả (không chỉ trang đầu)"""
    usernames, seen = [], set()
    for page_no in range(1, MAX_PAGES + 1):
        check_control_flow(stop_event, pause_event, log_callback)
        switch_to_content_frame_if_exists(driver)
        cells = driver.find_elements(By.XPATH, "//tr[td//input[@type='checkbox']]/td[2]")
        page_users = [c.text.strip() for c in cells if c.text.strip()]
        new_users = [u for u in page_users if u not in seen]
        if page_no > 1 and not new_users:
            break           # trang mới không có ai mới -> đã hết (hoặc nút Next không đổi trang)
        for u in new_users:
            seen.add(u)
            usernames.append(u)
        if page_no > 1 or len(page_users) > 0:
            log_callback(f"[EJBCA] Trang {page_no}: {len(page_users)} dòng.")
        btn_next = _find_next_button(driver)
        if not btn_next:
            break
        btn_next.click()
        time.sleep(2.5)
    return usernames


def _days_left(valid_to: str):
    m = re.match(r"(\d{4}-\d{2}-\d{2})", valid_to or "")
    if not m:
        return None
    try:
        return (datetime.datetime.strptime(m.group(1), "%Y-%m-%d").date() - datetime.date.today()).days
    except ValueError:
        return None


def run_check_cert_ejbca(log_callback=print, stop_event=None, pause_event=None):
    target_url = f"{EJBCA_BASE}/ra/listendentities.jsp"
    base_view_cert_url = f"{EJBCA_BASE}/viewcertificate.xhtml?username="

    # File kết quả có NGÀY trong tên + dòng thời gian tạo ở đầu -> không nhầm với file của lần chạy trước
    now = datetime.datetime.now()
    file_path = os.path.join(get_output_dir(), f"Cert_Sap_Het_Han_{EXPIRE_WITHIN_DAYS}_Ngay_{now.strftime('%Y%m%d_%H%M')}.txt")

    chrome_options = Options()
    chrome_options.add_argument("--ignore-certificate-errors")
    chrome_options.add_argument("--ignore-ssl-errors")
    chrome_options.add_argument("--start-maximized")

    log_callback("[EJBCA] Đang mở Chrome...")
    driver = webdriver.Chrome(options=chrome_options)
    login_done = None

    try:
        check_control_flow(stop_event, pause_event, log_callback)

        login_done = start_auto_enter(stop_event)   # tự chọn chứng thư đăng nhập (chỉ khi Chrome đang được chọn)

        log_callback("[EJBCA] Đang kết nối tới EJBCA...")
        driver.get(target_url)
        login_done.set()        # trang đã mở -> ngừng tự nhấn Enter
        time.sleep(3)
        check_control_flow(stop_event, pause_event, log_callback)

        switch_to_content_frame_if_exists(driver)

        input_xpath = "//input[contains(@name, 'expiring') or contains(@name, 'days')] | //*[contains(text(), 'expiring within')]/following::input[1]"
        wait = WebDriverWait(driver, 15)
        days_input = wait.until(EC.presence_of_element_located((By.XPATH, input_xpath)))
        days_input.clear()
        days_input.send_keys(str(EXPIRE_WITHIN_DAYS))

        search_btn = days_input.find_element(By.XPATH, "./following::input[@value='Search'][1] | ./following-sibling::input[@value='Search'][1]")
        search_btn.click()
        log_callback(f"[EJBCA] Đang tìm kiếm cert hết hạn trong {EXPIRE_WITHIN_DAYS} ngày...")
        time.sleep(4)

        usernames = _collect_usernames_all_pages(driver, stop_event, pause_event, log_callback)

        results = []
        if usernames:
            log_callback(f"[EJBCA] Tìm thấy {len(usernames)} cert. Bắt đầu đọc...")
        for index, user in enumerate(usernames, start=1):
            check_control_flow(stop_event, pause_event, log_callback)
            try:
                driver.get(base_view_cert_url + urllib.parse.quote(user))
                time.sleep(1.5)

                page_text = driver.find_element(By.TAG_NAME, "body").text
                from_match = re.search(r"Valid from\s+([0-9\-]+ [0-9:]+(\+[0-9:]+)?)", page_text)
                to_match = re.search(r"Valid to\s+([0-9\-]+ [0-9:]+(\+[0-9:]+)?)", page_text)

                valid_from = from_match.group(1) if from_match else "N/A"
                valid_to = to_match.group(1) if to_match else "N/A"
                days = _days_left(valid_to)

                log_callback(f"[EJBCA] [{index}/{len(usernames)}] {user} -> Hạn: {valid_to}"
                             + (f" (còn {days} ngày)" if days is not None else ""))
                results.append({"Username": user, "Valid from": valid_from, "Valid to": valid_to,
                                "Days": "" if days is None else str(days)})
            except Exception as e:
                log_callback(f"[EJBCA] Lỗi đọc user {user}: {e}")

        # Chỉ xuất file khi có cert sắp hết hạn (task Gia hạn không tự đọc file này, tên file có ngày giờ -> không lo dùng nhầm file cũ)
        if not results:
            if usernames:
                log_callback(f"[EJBCA] [!] Tìm thấy {len(usernames)} cert nhưng không đọc được hạn của cert nào (xem lỗi phía trên) -> không xuất file.")
            else:
                log_callback(f"[EJBCA] => Không có cert nào hết hạn trong {EXPIRE_WITHIN_DAYS} ngày. Không xuất file.")
            return

        def _write(path):
            with open(path, "w", encoding="utf-8") as f:
                f.write(f"# Tạo lúc: {now.strftime('%d/%m/%Y %H:%M')} | Cert hết hạn trong {EXPIRE_WITHIN_DAYS} ngày | {len(results)} cert\n")
                f.write(f"{'Username':<30} | {'Valid from':<28} | {'Valid to':<28} | Còn (ngày)\n")
                f.write("-" * 105 + "\n")
                for item in results:
                    f.write(f"{item['Username']:<30} | {item['Valid from']:<28} | {item['Valid to']:<28} | {item['Days']}\n")
        file_path = save_output_file(_write, file_path, lambda m: log_callback(f"[EJBCA] {m}"))

        log_callback(f"[EJBCA] [+] Đã lưu {len(results)} cert tại: {file_path}")
        log_callback("[EJBCA] 👉 Kiểm tra file này, rồi chọn nó bằng nút '📂 File danh sách' của task Gia hạn cert nếu muốn gia hạn.")

    finally:
        if login_done:
            login_done.set()
        driver.quit()
