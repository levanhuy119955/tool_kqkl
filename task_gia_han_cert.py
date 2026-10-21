import os
import re
import time
import zipfile
import hashlib
import base64
import datetime
import warnings

warnings.filterwarnings("ignore")

from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.hazmat.primitives import serialization
from playwright.sync_api import sync_playwright
from app_config import get_output_dir, load_secret, can_write_dir, fallback_note
from ejbca_common import EJBCA_BASE, EXPIRE_WITHIN_DAYS, MAX_PAGES, start_auto_enter, web_login_context_kwargs, ensure_ejbca_admin

MAX_DELETE_ROUNDS = 10          # số lần tìm-lại-rồi-xóa tối đa ở bước xóa username cũ
PASS_FILE_NAME = "Pass.txt"     # file mật khẩu trong gói zip (dùng chung task 1.1 Gia hạn cert và 1.2 Xuất cert VPN)


def cert_password() -> str:
    """Mật khẩu dùng chung cho mọi cert (yêu cầu nghiệp vụ): mật khẩu enroll trên EJBCA, mở .p12, mã hóa .key, ghi Pass.txt.
    Cất trong keyring ('Mật khẩu chung chứng thư số' ở ⚙ CÀI ĐẶT CHUNG), KHÔNG ghi trong code. Chưa nhập -> báo lỗi"""
    pwd = load_secret("cert_password")
    if not pwd:
        raise RuntimeError("Chưa có 'Mật khẩu chung chứng thư số' - nhập ở ⚙ CÀI ĐẶT CHUNG của tool rồi chạy lại.")
    return pwd


def read_renew_list(input_file_path: str) -> list:
    """
    Đọc danh sách username cần gia hạn từ file (định dạng file kết quả của task Kiểm tra hạn cert):
    bỏ dòng trống, dòng '#...', dòng tiêu đề 'Username', dòng kẻ '---'; lấy cột đầu (trước dấu |), bỏ trùng.
    """
    names = []
    with open(input_file_path, "r", encoding="utf-8-sig") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith(("#", "Username", "-")):
                continue
            name = s.split("|")[0].strip()
            if name and name not in names:
                names.append(name)
    return names

# ==================== BẢNG MÃ HÓA DES-CBC CHUẨN OPENSSL ====================
_IP = [
    58, 50, 42, 34, 26, 18, 10, 2, 60, 52, 44, 36, 28, 20, 12, 4,
    62, 54, 46, 38, 30, 22, 14, 6, 64, 56, 48, 40, 32, 24, 16, 8,
    57, 49, 41, 33, 25, 17, 9, 1, 59, 51, 43, 35, 27, 19, 11, 3,
    61, 53, 45, 37, 29, 21, 13, 5, 63, 55, 47, 39, 31, 23, 15, 7
]
_FP = [
    40, 8, 48, 16, 56, 24, 64, 32, 39, 7, 47, 15, 55, 23, 63, 31,
    38, 6, 46, 14, 54, 22, 62, 30, 37, 5, 45, 13, 53, 21, 61, 29,
    36, 4, 44, 12, 52, 20, 60, 28, 35, 3, 43, 11, 51, 19, 59, 27,
    34, 2, 42, 10, 50, 18, 58, 26, 33, 1, 41, 9, 49, 17, 57, 25
]
_PC1 = [
    57, 49, 41, 33, 25, 17, 9, 1, 58, 50, 42, 34, 26, 18,
    10, 2, 59, 51, 43, 35, 27, 19, 11, 3, 60, 52, 44, 36,
    63, 55, 47, 39, 31, 23, 15, 7, 62, 54, 46, 38, 30, 22,
    14, 6, 61, 53, 45, 37, 29, 21, 13, 5, 28, 20, 12, 4
]
_PC2 = [
    14, 17, 11, 24, 1, 5, 3, 28, 15, 6, 21, 10,
    23, 19, 12, 4, 26, 8, 16, 7, 27, 20, 13, 2,
    41, 52, 31, 37, 47, 55, 30, 40, 51, 45, 33, 48,
    44, 49, 39, 56, 34, 53, 46, 42, 50, 36, 29, 32
]
_SHIFTS = [1, 1, 2, 2, 2, 2, 2, 2, 1, 2, 2, 2, 2, 2, 2, 1]
_E = [
    32, 1, 2, 3, 4, 5, 4, 5, 6, 7, 8, 9,
    8, 9, 10, 11, 12, 13, 12, 13, 14, 15, 16, 17,
    16, 17, 18, 19, 20, 21, 20, 21, 22, 23, 24, 25,
    24, 25, 26, 27, 28, 29, 28, 29, 30, 31, 32, 1
]
_P = [
    16, 7, 20, 21, 29, 12, 28, 17, 1, 15, 23, 26, 5, 18, 31, 10,
    2, 8, 24, 14, 32, 27, 3, 9, 19, 13, 30, 6, 22, 11, 4, 25
]
_S_BOXES = [
    [14, 4, 13, 1, 2, 15, 11, 8, 3, 10, 6, 12, 5, 9, 0, 7,
     0, 15, 7, 4, 14, 2, 13, 1, 10, 6, 12, 11, 9, 5, 3, 8,
     4, 1, 14, 8, 13, 6, 2, 11, 15, 12, 9, 7, 3, 10, 5, 0,
     15, 12, 8, 2, 4, 9, 1, 7, 5, 11, 3, 14, 10, 0, 6, 13],
    [15, 1, 8, 14, 6, 11, 3, 4, 9, 7, 2, 13, 12, 0, 5, 10,
     3, 13, 4, 7, 15, 2, 8, 14, 12, 0, 1, 10, 6, 9, 11, 5,
     0, 14, 7, 11, 10, 4, 13, 1, 5, 8, 12, 6, 9, 3, 2, 15,
     13, 8, 10, 1, 3, 15, 4, 2, 11, 6, 7, 12, 0, 5, 14, 9],
    [10, 0, 9, 14, 6, 3, 15, 5, 1, 13, 12, 7, 11, 4, 2, 8,
     13, 7, 0, 9, 3, 4, 6, 10, 2, 8, 5, 14, 12, 11, 15, 1,
     13, 6, 4, 9, 8, 15, 3, 0, 11, 1, 2, 12, 5, 10, 14, 7,
     1, 10, 13, 0, 6, 9, 8, 7, 4, 15, 14, 3, 11, 5, 2, 12],
    [7, 13, 14, 3, 0, 6, 9, 10, 1, 2, 8, 5, 11, 12, 4, 15,
     13, 8, 11, 5, 6, 15, 0, 3, 4, 7, 2, 12, 1, 10, 14, 9,
     10, 6, 9, 0, 12, 11, 7, 13, 15, 1, 3, 14, 5, 2, 8, 4,
     3, 15, 0, 6, 10, 1, 13, 8, 9, 4, 5, 11, 12, 7, 2, 14],
    [2, 12, 4, 1, 7, 10, 11, 6, 8, 5, 3, 15, 13, 0, 14, 9,
     14, 11, 2, 12, 4, 7, 13, 1, 5, 0, 15, 10, 3, 9, 8, 6,
     4, 2, 1, 11, 10, 13, 7, 8, 15, 9, 12, 5, 6, 3, 0, 14,
     11, 8, 12, 7, 1, 14, 2, 13, 6, 15, 0, 9, 10, 4, 5, 3],
    [12, 1, 10, 15, 9, 2, 6, 8, 0, 13, 3, 4, 14, 7, 5, 11,
     10, 15, 4, 2, 7, 12, 9, 5, 6, 1, 13, 14, 0, 11, 3, 8,
     9, 14, 15, 5, 2, 8, 12, 3, 7, 0, 4, 10, 1, 13, 11, 6,
     4, 3, 2, 12, 9, 5, 15, 10, 11, 14, 1, 7, 6, 0, 8, 13],
    [4, 11, 2, 14, 15, 0, 8, 13, 3, 12, 9, 7, 5, 10, 6, 1,
     13, 0, 11, 7, 4, 9, 1, 10, 14, 3, 5, 12, 2, 15, 8, 6,
     1, 4, 11, 13, 12, 3, 7, 14, 10, 15, 6, 8, 0, 5, 9, 2,
     6, 11, 13, 8, 1, 4, 10, 7, 9, 5, 0, 15, 14, 2, 3, 12],
    [13, 2, 8, 4, 6, 15, 11, 1, 10, 9, 3, 14, 5, 0, 12, 7,
     1, 15, 13, 8, 10, 3, 7, 4, 12, 5, 6, 11, 0, 14, 9, 2,
     7, 11, 4, 1, 9, 12, 14, 2, 0, 6, 10, 13, 15, 3, 5, 8,
     2, 1, 14, 7, 4, 10, 8, 13, 15, 12, 9, 0, 3, 5, 6, 11]
]

def _permute(block, table, input_len=64):
    res = 0
    for i, p in enumerate(table):
        if (block >> (input_len - p)) & 1:
            res |= (1 << (len(table) - 1 - i))
    return res

def _generate_subkeys(key_bytes):
    key_int = int.from_bytes(key_bytes, "big")
    cd = _permute(key_int, _PC1, input_len=64)
    c = (cd >> 28) & 0x0FFFFFFF
    d = cd & 0x0FFFFFFF
    subkeys = []
    for shift in _SHIFTS:
        c = ((c << shift) & 0x0FFFFFFF) | (c >> (28 - shift))
        d = ((d << shift) & 0x0FFFFFFF) | (d >> (28 - shift))
        joined = (c << 28) | d
        subkeys.append(_permute(joined, _PC2, input_len=56))
    return subkeys

def _des_encrypt_block(block_bytes, subkeys):
    block = int.from_bytes(block_bytes, "big")
    block = _permute(block, _IP, input_len=64)
    l = (block >> 32) & 0xFFFFFFFF
    r = block & 0xFFFFFFFF
    for k in subkeys:
        er = _permute(r, _E, input_len=32)
        x = er ^ k
        s_out = 0
        for i in range(8):
            chunk = (x >> (42 - 6 * i)) & 0x3F
            row = ((chunk & 0x20) >> 4) | (chunk & 1)
            col = (chunk >> 1) & 0x0F
            s_out = (s_out << 4) | _S_BOXES[i][row * 16 + col]
        f = _permute(s_out, _P, input_len=32)
        l, r = r, l ^ f
    pre_out = (r << 32) | l
    return _permute(pre_out, _FP, input_len=64).to_bytes(8, "big")

def export_openssl_des_cbc(private_key, password_str):
    pem_unencrypted = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption()
    )
    b64_lines = [line for line in pem_unencrypted.splitlines() if not line.startswith(b"-----")]
    der_bytes = base64.b64decode(b"".join(b64_lines))

    iv = os.urandom(8)
    iv_hex = iv.hex().upper()

    pwd_bytes = password_str.encode("utf-8")
    derived_key = hashlib.md5(pwd_bytes + iv).digest()[:8]

    pad_len = 8 - (len(der_bytes) % 8)
    padded_data = der_bytes + bytes([pad_len] * pad_len)

    subkeys = _generate_subkeys(derived_key)
    ciphertext = bytearray()
    prev = iv
    for i in range(0, len(padded_data), 8):
        block = padded_data[i:i+8]
        xored = bytes(a ^ b for a, b in zip(block, prev))
        enc_block = _des_encrypt_block(xored, subkeys)
        ciphertext.extend(enc_block)
        prev = enc_block

    b64 = base64.b64encode(ciphertext).decode("ascii")
    lines = [b64[i:i+64] for i in range(0, len(b64), 64)]
    
    pem_key = (
        "-----BEGIN RSA PRIVATE KEY-----\n"
        "Proc-Type: 4,ENCRYPTED\n"
        f"DEK-Info: DES-CBC,{iv_hex}\n\n"
        + "\n".join(lines) + "\n"
        "-----END RSA PRIVATE KEY-----\n"
    )
    return pem_key.encode("utf-8")

# ==================== ĐIỀU KHIỂN TIẾN TRÌNH ====================
def check_control_flow(stop_event, pause_event, log_callback):
    if stop_event and stop_event.is_set():
        raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
    if pause_event and not pause_event.is_set():
        log_callback("[GIA HẠN CERT] ⏸ Tiến trình đang tạm dừng. Chờ tiếp tục...")
        while not pause_event.is_set():
            if stop_event and stop_event.is_set():
                raise InterruptedError("Tiến trình đã bị dừng bởi người dùng.")
            time.sleep(0.5)
        log_callback("[GIA HẠN CERT] ▶ Tiến trình tiếp tục chạy...")

def generate_new_username(old_user):
    m = re.search(r'\.(\d+)$', old_user)
    if m:
        curr_ver = int(m.group(1))
        return re.sub(r'\.\d+$', f'.{curr_ver + 1}', old_user)
    return f"{old_user}.1"

def calculate_cert_validity():
    now = datetime.datetime.now()
    start_str = now.strftime("%Y-%m-%d %H:%M:%S+07:00")
    try:
        end_dt = now.replace(year=now.year + 3)
    except ValueError:
        end_dt = now.replace(year=now.year + 3, day=28)
    end_str = end_dt.strftime("%Y-%m-%d %H:%M:%S+07:00")
    return start_str, end_str

# ==================== CÁC BƯỚC TRÊN EJBCA ====================
def _add_end_entity(page, new_u, start_time_str, end_time_str) -> str:
    """
    Thêm End Entity. Trả về:
      "ok"            : EJBCA báo thêm thành công
      "ok_unconfirmed": không thấy thông báo thành công lẫn lỗi (giữ cách hiểu cũ: coi như thành công)
      "exists"        : username đã tồn tại
      chuỗi khác      : nội dung lỗi EJBCA báo
    """
    page.goto(f"{EJBCA_BASE}/", wait_until="domcontentloaded")
    page.get_by_role("link", name="Add End Entity").click()
    time.sleep(1)

    pwd = cert_password()
    page.get_by_role("textbox", name="Identifier, string formated").fill(new_u)
    page.locator("input[name=\"textfieldpassword\"]").fill(pwd)
    page.locator("input[name=\"textfieldconfirmpassword\"]").fill(pwd)
    page.locator("input[name=\"textfieldsubjectdn0\"]").fill(new_u)
    page.locator("input[name=\"textfieldstarttime\"]").fill(start_time_str)
    page.locator("input[name=\"textfieldendtime\"]").fill(end_time_str)
    page.get_by_role("button", name="Add").click()
    time.sleep(1.5)

    text = page.locator("body").inner_text()
    low = text.lower()
    if "already exists" in low or "đã tồn tại" in low:
        return "exists"
    if any(k in low for k in ("added successfully", "successfully added", "added succesfully", "thành công")):
        return "ok"
    m_err = re.search(r"(error|lỗi|invalid|không hợp lệ|exception|failed)[^\n]{0,160}", text, re.IGNORECASE)
    if m_err:
        return f"EJBCA báo lỗi khi thêm End Entity: {m_err.group(0).strip()}"
    return "ok_unconfirmed"


def _enroll_and_package(page, new_u, out_dir, log_callback) -> str:
    """Public Web -> Create Browser Certificate -> tải .p12 -> tách .cer + .key (DES-CBC) + Pass.txt -> nén .zip"""
    page_public = None
    temp_p12_path = os.path.join(out_dir, f"{new_u}.p12")
    temp_cer_path = os.path.join(out_dir, f"{new_u}.cer")
    temp_key_path = os.path.join(out_dir, f"{new_u}.key")
    temp_pass_path = os.path.join(out_dir, f"{new_u}_Pass.txt")
    final_zip_path = os.path.join(out_dir, f"{new_u}.zip")
    pwd = cert_password()
    try:
        with page.expect_popup() as popup_info:
            page.get_by_role("link", name="Public Web").click()
        page_public = popup_info.value
        time.sleep(1)

        page_public.get_by_role("link", name="Create Browser Certificate").click()
        time.sleep(1)
        page_public.get_by_role("textbox", name="Username").fill(new_u)
        page_public.locator("#textfieldpassword").fill(pwd)
        page_public.get_by_role("button", name="OK").click()
        time.sleep(1.5)

        with page_public.expect_download(timeout=60000) as download_info:
            page_public.get_by_role("button", name="Enroll").click()
        download_info.value.save_as(temp_p12_path)
        log_callback(f"   [+] Đã tải file .p12 của {new_u}")

        with open(temp_p12_path, "rb") as f_p12:
            private_key, cert, _ = pkcs12.load_key_and_certificates(f_p12.read(), pwd.encode("utf-8"))
        if not cert or not private_key:
            raise RuntimeError(f"Không đọc được cặp khóa từ file .p12 của {new_u}")

        with open(temp_cer_path, "wb") as f_cer:
            f_cer.write(cert.public_bytes(serialization.Encoding.PEM))
        with open(temp_key_path, "wb") as f_key:
            f_key.write(export_openssl_des_cbc(private_key, pwd))
        with open(temp_pass_path, "w", encoding="utf-8") as f_txt:
            f_txt.write(pwd)

        with zipfile.ZipFile(final_zip_path, "w", zipfile.ZIP_DEFLATED) as zipf:
            zipf.write(temp_cer_path, arcname=f"{new_u}.cer")
            zipf.write(temp_key_path, arcname=f"{new_u}.key")
            zipf.write(temp_pass_path, arcname=PASS_FILE_NAME)
        return final_zip_path
    finally:
        if page_public:
            try:
                page_public.close()
            except Exception:
                pass
        for p_tmp in (temp_p12_path, temp_cer_path, temp_key_path, temp_pass_path):
            try:
                if os.path.exists(p_tmp):
                    os.remove(p_tmp)
            except Exception:
                pass


def _find_next_button(page):
    """Nút sang trang kết quả tiếp theo (EJBCA chia trang khi danh sách dài). Không có -> None"""
    cands = page.locator("input[value*='next' i], input[name*='next' i], a:has-text('Next')")
    for i in range(cands.count()):
        btn = cands.nth(i)
        try:
            if btn.is_visible() and btn.is_enabled():
                return btn
        except Exception:
            continue
    return None


def _search_expiring(page):
    page.goto(f"{EJBCA_BASE}/", wait_until="domcontentloaded")
    page.get_by_role("link", name="Search End Entities").click()
    time.sleep(1)
    page.locator("input[name=\"textfielddays\"]").fill(str(EXPIRE_WITHIN_DAYS))
    page.locator("input[name=\"buttonlistexpired\"]").click()
    time.sleep(2)


def _rows_on_page(page):
    """[(username, checkbox)] của trang kết quả hiện tại. Bảng EJBCA: cột 0 checkbox, cột 1 username."""
    result = []
    for r in page.locator("tr").all():
        tds = r.locator("td").all()
        if len(tds) >= 2:
            cb = tds[0].locator("input[type=\"checkbox\"]")
            if cb.count() > 0:
                result.append((tds[1].inner_text().strip(), cb.first))
    return result


def _list_all_usernames(page, stop_event, pause_event, log_callback) -> set:
    """Mọi username trong danh sách sắp hết hạn, đọc qua MỌI trang"""
    _search_expiring(page)
    names, prev_page = set(), None
    for _ in range(MAX_PAGES):
        check_control_flow(stop_event, pause_event, log_callback)
        page_names = [n for n, _cb in _rows_on_page(page)]
        if page_names == prev_page:
            break       # bấm Next nhưng trang không đổi -> đã hết
        names.update(page_names)
        prev_page = page_names
        btn_next = _find_next_button(page)
        if not btn_next:
            break
        btn_next.click()
        time.sleep(2)
    return names


def _delete_old_users(page, targets: list, log_callback, stop_event, pause_event) -> dict:
    """
    Xóa các username cũ (đã gia hạn xong) trên EJBCA, tìm qua MỌI trang kết quả rồi KIỂM TRA LẠI.
    Trả về {username: "ĐÃ XÓA" | "CHƯA XÓA ĐƯỢC" | "KHÔNG THẤY TRÊN DANH SÁCH"}
    """
    def _accept_dialog(d):
        log_callback(f"   [EJBCA xác nhận] {d.message}")
        d.accept()
    page.on("dialog", _accept_dialog)

    remaining, seen = set(targets), set()
    for _round in range(MAX_DELETE_ROUNDS):
        if not remaining:
            break
        _search_expiring(page)
        deleted_this_round = False
        prev_page = None
        for _ in range(MAX_PAGES):
            check_control_flow(stop_event, pause_event, log_callback)
            rows = _rows_on_page(page)
            page_names = [n for n, _cb in rows]
            if page_names == prev_page:
                break
            prev_page = page_names
            to_check = [(n, cb) for n, cb in rows if n in remaining]
            if to_check:
                for n, cb in to_check:
                    seen.add(n)
                    if not cb.is_checked():
                        cb.check()
                    log_callback(f"   • Đã tích chọn xóa: {n}")
                btn_del = page.locator("input[value='Delete Selected']")
                if btn_del.count() > 0:
                    btn_del.first.click()
                else:
                    page.get_by_role("button", name="Delete Selected").click()
                time.sleep(3)
                try:
                    page.wait_for_load_state("networkidle", timeout=15000)
                except Exception:
                    pass
                remaining -= {n for n, _cb in to_check}
                deleted_this_round = True
                break       # danh sách tải lại sau khi xóa -> tìm lại từ trang 1
            btn_next = _find_next_button(page)
            if not btn_next:
                break
            btn_next.click()
            time.sleep(2)
        if not deleted_this_round:
            break           # đã duyệt hết các trang, không còn ai cần xóa trên danh sách

    # Kiểm tra lại: tìm lại danh sách để chắc chắn đã xóa thật
    still_listed = _list_all_usernames(page, stop_event, pause_event, log_callback)
    status = {}
    for u in targets:
        if u in still_listed:
            status[u] = "CHƯA XÓA ĐƯỢC"
        elif u in seen:
            status[u] = "ĐÃ XÓA"
        else:
            status[u] = "KHÔNG THẤY TRÊN DANH SÁCH"
    return status


# ==================== LUỒNG THỰC THI CHÍNH ====================
def run_gia_han_cert(input_file_path=None, log_callback=print, stop_event=None, pause_event=None):
    """Trả về (số cert gia hạn thành công, số cert bị lỗi / bỏ qua / chưa xóa được username cũ)"""
    log_callback("[GIA HẠN CERT] 🚀 Bắt đầu tiến trình Tự động gia hạn Chứng thư số EJBCA...")

    # BẮT BUỘC chọn file bằng tay: không tự lấy file của task Kiểm tra cert (tránh gia hạn nhầm theo danh sách cũ)
    if not input_file_path:
        raise FileNotFoundError("Chưa chọn file danh sách cert cần gia hạn. Bấm '📂 File danh sách' trên card Gia hạn cert, "
                                "kiểm tra lại nội dung file rồi chạy.")
    if not os.path.exists(input_file_path):
        raise FileNotFoundError(f"Không tìm thấy file danh sách đã chọn: {input_file_path}")

    log_callback(f"[GIA HẠN CERT] Đang đọc file: {input_file_path}")
    old_usernames = read_renew_list(input_file_path)
    if not old_usernames:
        log_callback("[GIA HẠN CERT] => File danh sách trống, không có cert nào cần gia hạn.")
        return 0, 0
    log_callback(f"[GIA HẠN CERT] Đã nạp {len(old_usernames)} cert cần gia hạn: {', '.join(old_usernames)}")

    timestamp_folder = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    out_dir = os.path.join(get_output_dir(refresh=True), f"Cert_Gia_Han_{timestamp_folder}")
    os.makedirs(out_dir, exist_ok=True)
    # Cấp cert xong mà không ghi được file .p12 / .zip là mất cert -> kiểm tra ghi được TRƯỚC khi gia hạn cert nào
    if not can_write_dir(out_dir, refresh=True):
        raise RuntimeError(f"Không ghi được file vào {out_dir} (bị chặn quyền ghi) -> chưa gia hạn cert nào. "
                           "Cho phép tool trong phần mềm diệt virus hoặc đổi thư mục lưu ở ⚙ Cài đặt chung mục 6.")
    note = fallback_note(out_dir)
    if note:
        log_callback(f"[GIA HẠN CERT] {note}")

    report = []         # [old, new, trạng thái, chi tiết] cho từng cert
    renewed = []        # username CŨ đã gia hạn xong (cần xóa trên EJBCA)
    delete_status = {}
    start_time_str, end_time_str = calculate_cert_validity()

    log_callback("\n[GIA HẠN CERT] Khởi động trình duyệt Chrome qua Playwright...")
    with sync_playwright() as p:
        # Desktop: hiện Chrome để chọn chứng thư trong hộp thoại Windows. Web: Chrome ẩn, đăng nhập bằng .p12 của nhóm
        login_kwargs = web_login_context_kwargs()
        browser = p.chromium.launch(channel="chrome", headless=bool(login_kwargs))
        context = browser.new_context(ignore_https_errors=True, accept_downloads=True, **login_kwargs)
        page = context.new_page()
        login_done = None
        interrupted = False

        try:
            log_callback("[GIA HẠN CERT] Đang kết nối tới EJBCA Admin (tự động xác nhận Cert)...")
            login_done = start_auto_enter(stop_event)
            page.goto(f"{EJBCA_BASE}/", wait_until="domcontentloaded", timeout=60000)
            login_done.set()    # đã vào được EJBCA -> ngừng tự nhấn Enter
            time.sleep(2)
            if login_kwargs:
                ensure_ejbca_admin(page)

            for idx, old_u in enumerate(old_usernames, start=1):
                check_control_flow(stop_event, pause_event, log_callback)
                new_u = generate_new_username(old_u)
                log_callback(f"\n[{idx}/{len(old_usernames)}] Đang gia hạn: {old_u} ➔ {new_u}...")
                try:
                    add_status = _add_end_entity(page, new_u, start_time_str, end_time_str)
                    if add_status == "exists":
                        # Username mới đã có = rất có thể người này ĐÃ được gia hạn ở lần chạy trước.
                        # KHÔNG tự tăng số (.3, .4...) để tránh cấp trùng cert.
                        log_callback(f"   [!] '{new_u}' đã tồn tại trên EJBCA -> có thể {old_u} đã được gia hạn trước đó. "
                                     f"BỎ QUA để tránh cấp trùng, hãy kiểm tra tay trên EJBCA.")
                        report.append([old_u, new_u, "BỎ QUA", "Username mới đã tồn tại - có thể đã gia hạn trước đó, kiểm tra tay"])
                        continue
                    if add_status not in ("ok", "ok_unconfirmed"):
                        raise RuntimeError(add_status)
                    log_callback(f"   [+] Đã Add End Entity: {new_u}"
                                 + (" (không thấy thông báo thành công rõ ràng, tiếp tục bước tải cert)" if add_status == "ok_unconfirmed" else ""))

                    zip_path = _enroll_and_package(page, new_u, out_dir, log_callback)
                    log_callback(f"   [🎉] Đã đóng gói thành công: {os.path.basename(zip_path)}")
                    renewed.append(old_u)
                    report.append([old_u, new_u, "OK", os.path.basename(zip_path)])
                except InterruptedError:
                    raise
                except Exception as e_one:
                    # Lỗi riêng 1 cert: ghi lại rồi làm tiếp các cert khác (không bỏ cả lượt)
                    msg = (str(e_one).splitlines() or ["?"])[0][:200]
                    log_callback(f"   [-] Lỗi khi gia hạn {old_u}: {msg}")
                    report.append([old_u, new_u, "LỖI", msg])

        except InterruptedError:
            interrupted = True
            raise
        finally:
            if login_done:
                login_done.set()
            try:
                # Xóa username cũ của những cert ĐÃ gia hạn xong, kể cả khi có cert khác bị lỗi.
                # Người dùng bấm Dừng thì không tự xóa, chỉ liệt kê để xóa tay.
                if renewed and not interrupted:
                    log_callback(f"\n[GIA HẠN CERT] 🧹 Xóa {len(renewed)} username cũ trên EJBCA (duyệt mọi trang kết quả)...")
                    try:
                        delete_status = _delete_old_users(page, renewed, log_callback, stop_event, pause_event)
                        for u, st in delete_status.items():
                            log_callback(f"   • {u}: {st}")
                    except InterruptedError:
                        log_callback(f"[!] Đã dừng giữa lúc xóa. Cần kiểm tra / xóa tay: {', '.join(renewed)}")
                        raise
                    except Exception as e_del:
                        log_callback(f"[-] Lỗi khi xóa username cũ: {(str(e_del).splitlines() or ['?'])[0][:200]}. "
                                     f"Cần xóa tay: {', '.join(renewed)}")
                        delete_status = {u: "LỖI KHI XÓA - XÓA TAY" for u in renewed}
                elif renewed:
                    log_callback(f"[!] Đã dừng: các username cũ sau đã gia hạn xong nhưng CHƯA xóa, cần xóa tay trên EJBCA: {', '.join(renewed)}")
                    delete_status = {u: "CHƯA XÓA (đã dừng) - XÓA TAY" for u in renewed}
            finally:
                _write_report(out_dir, input_file_path, report, delete_status, log_callback)
                for obj in (context, browser):
                    try:
                        obj.close()
                    except Exception:
                        pass

    ok_count = sum(1 for r in report if r[2] == "OK")
    problems = sum(1 for r in report if r[2] != "OK") + sum(1 for st in delete_status.values() if st != "ĐÃ XÓA")
    log_callback(f"\n[GIA HẠN CERT] ✅ HOÀN TẤT: gia hạn thành công {ok_count}/{len(old_usernames)} chứng thư"
                 + (f", {problems} mục cần kiểm tra (xem file Ket_qua_gia_han.txt)" if problems else "") + ".")
    log_callback(f"[GIA HẠN CERT] 📁 File .zip và báo cáo lưu tại: {out_dir}")
    return ok_count, problems


def _write_report(out_dir, input_file_path, report, delete_status, log_callback):
    """Ket_qua_gia_han.txt: trạng thái từng cert + trạng thái xóa username cũ, để đối soát / xử lý tay"""
    path = os.path.join(out_dir, "Ket_qua_gia_han.txt")
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"# Gia hạn lúc: {datetime.datetime.now().strftime('%d/%m/%Y %H:%M')} | File danh sách: {input_file_path}\n")
            f.write(f"{'Username cũ':<28} | {'Username mới':<28} | {'Trạng thái':<8} | {'Xóa username cũ':<28} | Chi tiết\n")
            f.write("-" * 140 + "\n")
            for old_u, new_u, st, detail in report:
                f.write(f"{old_u:<28} | {new_u:<28} | {st:<8} | {delete_status.get(old_u, ''):<28} | {detail}\n")
    except Exception as e_rep:
        log_callback(f"[!] Không ghi được file báo cáo: {e_rep}")