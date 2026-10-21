import os
import shutil
import ctypes
import time

def get_dir_size(path):
    total = 0
    try:
        for entry in os.scandir(path):
            try:
                if entry.is_file(follow_symlinks=False):
                    total += entry.stat().st_size
                elif entry.is_dir(follow_symlinks=False):
                    total += get_dir_size(entry.path)
            except Exception:
                continue
    except Exception:
        pass
    return total

def check_control_flow(stop_event, pause_event, log_callback):
    if stop_event and stop_event.is_set():
        raise InterruptedError("Người dùng đã hủy tiến trình.")
    if pause_event and not pause_event.is_set():
        log_callback("[CLEANER] ⏸ Tiến trình đang tạm dừng. Chờ tiếp tục...")
        while not pause_event.is_set():
            if stop_event and stop_event.is_set():
                raise InterruptedError("Người dùng đã hủy tiến trình.")
            time.sleep(0.5)
        log_callback("[CLEANER] ▶ Tiến trình tiếp tục dọn rác...")

def clean_folder_safe(folder_path, log_callback, stop_event=None, pause_event=None):
    deleted_bytes = 0
    if not os.path.exists(folder_path):
        return 0

    try:
        entries = os.listdir(folder_path)
    except Exception:
        return 0

    for item in entries:
        check_control_flow(stop_event, pause_event, log_callback)
        item_path = os.path.join(folder_path, item)
        try:
            if os.path.isfile(item_path) or os.path.islink(item_path):
                size = os.path.getsize(item_path)
                os.unlink(item_path)
                deleted_bytes += size
            elif os.path.isdir(item_path):
                size = get_dir_size(item_path)
                shutil.rmtree(item_path, ignore_errors=True)
                deleted_bytes += size
        except Exception:
            continue
            
    return deleted_bytes

def empty_recycle_bin():
    try:
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 7)
        return True
    except Exception:
        return False

def run_clean_system_junk(log_callback=print, stop_event=None, pause_event=None):
    log_callback("[CLEANER] Bắt đầu quét các vị trí rác hệ thống...")
    
    total_freed = 0
    local_app_data = os.environ.get('LOCALAPPDATA', '')
    user_temp = os.environ.get('TEMP', '')
    system_temp = os.path.join(os.environ.get('SystemRoot', 'C:\\Windows'), 'Temp')
    prefetch = os.path.join(os.environ.get('SystemRoot', 'C:\\Windows'), 'Prefetch')
    chrome_cache = os.path.join(local_app_data, r'Google\Chrome\User Data\Default\Cache\Cache_Data')

    targets = [
        ("User Temp (%TEMP%)", user_temp),
        ("Chrome Browser Cache", chrome_cache),
        ("Windows System Temp", system_temp),
        ("Windows Prefetch Cache", prefetch),
    ]

    for label, path in targets:
        check_control_flow(stop_event, pause_event, log_callback)
        if os.path.exists(path):
            log_callback(f"[CLEANER] Đang dọn dẹp: {label}...")
            freed = clean_folder_safe(path, log_callback, stop_event, pause_event)
            total_freed += freed
            log_callback(f"   -> Đã giải phóng: {freed / (1024 * 1024):.2f} MB")

    check_control_flow(stop_event, pause_event, log_callback)
    log_callback("[CLEANER] Đang làm sạch Thùng rác (Recycle Bin)...")
    if empty_recycle_bin():
        log_callback("   -> Thùng rác đã được làm trống thành công!")

    total_mb = total_freed / (1024 * 1024)
    if total_mb > 1024:
        log_callback(f"[CLEANER] [+] TỔNG KẾT: Đã dọn sạch {total_mb / 1024:.2f} GB dung lượng rác!")
    else:
        log_callback(f"[CLEANER] [+] TỔNG KẾT: Đã dọn sạch {total_mb:.2f} MB dung lượng rác!")