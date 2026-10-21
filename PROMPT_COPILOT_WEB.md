# PROMPT GIAO VIỆC: XÂY DỰNG "PPC WEB" (bản web của tool PPC / tool_kqkl)

> Dán toàn bộ nội dung file này cho AI lập trình. Làm theo đúng thứ tự các bước ở mục 13, mỗi bước xong DỪNG LẠI để người dùng
> chạy thử rồi mới làm bước kế tiếp.

---

## 0. Vai trò và cách làm việc

Bạn là lập trình viên Python làm việc trong repo `tool_kqkl` (Windows 10/11). Nhiệm vụ: xây bản WEB cho tool desktop hiện có,
chạy máy chủ trên 1 máy Windows, mọi người dùng trình duyệt truy cập từ máy khác trong mạng nội bộ.

Quy tắc bắt buộc:
1. **Đọc trước khi code:** `THIET_KE_WEB.md` (thiết kế đã được duyệt — nguồn sự thật), và các file liệt kê ở mục 2.
2. **Không làm hỏng tool desktop.** Tool desktop (`main_app_v2.py`) vẫn phải chạy y như cũ. Mọi thay đổi vào file dùng chung
   (`app_config.py`, `task_*.py`, `ccs_common.py`...) phải TƯƠNG THÍCH NGƯỢC: không truyền gì thêm thì hành vi giữ nguyên.
3. **Dùng lại code task có sẵn** (`task_*.py`), không viết lại logic nghiệp vụ. Chỉ thêm "điểm móc" tối thiểu khi cần (mục 7).
4. **Không bao giờ** ghi mật khẩu / khóa API / OTP / nội dung file .p12 ra log, ra file text, ra commit, ra console.
5. Không xóa file / dữ liệu người dùng. Không tự đổi cài đặt bảo mật Windows (tường lửa, antivirus): chỉ in hướng dẫn lệnh để
   người dùng tự chạy.
6. Giao diện và chú thích code bằng **tiếng Việt**, theo phong cách code hiện có (chú thích ngắn, giải thích "vì sao").
   Mọi nút / ô nhập trên web có **tooltip** (thuộc tính `title`) giải thích rõ; mỗi trang có nút "?" mở hướng dẫn chi tiết.
7. Không dùng CDN / tài nguyên Internet cho giao diện: mọi file JS / CSS / font để sẵn trong repo (mạng nội bộ có thể chặn Internet).
8. Hạn chế thư viện mới. Được phép: `fastapi`, `uvicorn[standard]`, `jinja2`, `python-multipart`, `cryptography`,
   `itsdangerous`. Muốn thêm thư viện khác: hỏi trước.
9. Khi chưa chắc về nghiệp vụ hoặc cấu trúc trang CCS / Vala / EJBCA: HỎI LẠI, không đoán rồi làm thật.
10. Mỗi bước: liệt kê file đã tạo / sửa, lệnh cài đặt, lệnh chạy, và các bước người dùng cần kiểm tra.

---

## 1. Mục tiêu và các quyết định đã chốt (tóm tắt — chi tiết trong THIET_KE_WEB.md)

- Máy chủ web chạy trên 1 máy Windows (hiện là máy của quản trị, sau có thể chuyển máy: chép 1 thư mục là chạy).
- Truy cập trong mạng nội bộ Bkav + VPN. HTTPS, cổng **8443**, chứng chỉ tự tạo.
- Task chạy **ngầm** trên máy chủ (trình duyệt ẩn / headless). Web hiện log trực tiếp, kết quả, file tải về, nút 📷 xem ảnh
  màn hình trình duyệt ẩn của lượt đang chạy.
- Bước cần người (OTP Vala / CCS, chứng thư số .p12 EJBCA): web hiện **hộp yêu cầu** cho đúng người (OTP: người chạy; .p12:
  người có quyền sửa cấu hình nhóm), nhập / tải lên trên web, máy chủ nhận và lượt chạy tiếp tục. Quá 5 phút không trả lời → lượt
  dừng, báo rõ lý do.
- Giao diện 2 phần: **TRÁI** menu task (đèn trạng thái), **PHẢI** chi tiết task đang chọn (tab Chạy / Cấu hình / Lịch sử).
- Nhiều task chạy cùng lúc, ĐỘC LẬP; **mỗi lượt chạy** có nút **Chạy / Tạm dừng (Tiếp tục) / Dừng hẳn** riêng.
- Nhiều người dùng cùng lúc. Mỗi người CHỈ thấy lượt chạy / log / kết quả của mình. **Quản trị xem và dừng được mọi lượt.**
- Đăng nhập web = **tài khoản Bkav** (dùng chung cho CCS và Vala). Lần đầu: máy chủ đăng nhập thử CCS bằng trình duyệt ẩn, đúng
  thì tạo tài khoản web. **Bất kỳ ai đăng nhập CCS được đều vào được web**, nhưng **chưa có quyền task nào** cho tới khi quản trị cấp.
- Task cần CCS / Vala chạy bằng **tài khoản của chính người bấm chạy**.
- Dùng chung trên máy chủ (cấu hình Hệ thống): khóa AI (Gemini / OpenAI), MySQL tổng đài, Google Sheets.
- Chứng thư số EJBCA (.p12 + mật khẩu): **1 chứng thư dùng chung của nhóm** (cấu hình Nhóm), thay được khi hết hạn; thiếu / hết
  hạn / sai mật khẩu → hộp yêu cầu tải lên.
- Quản trị: tài khoản **HuyLV**. Nhóm (phòng ban) là trung tâm phân quyền + cấu hình. Tạo sẵn nhóm **"Phòng 1 - HTKH"** có toàn bộ
  task; HuyLV là quản trị + thành viên nhóm này.
- Cấu hình 3 phạm vi: **Hệ thống → Nhóm → Cá nhân** (mục 6).
- Task dạng **"cắm thêm"** (plugin) để sau này thêm task mới dễ (mục 8).
- Task **liên tục / thao tác dữ liệu chung** (Chuyển việc Work 59, Task 8 Vala, nhập lịch lên CCS): **mỗi nhóm chỉ 1 lượt** tại
  1 thời điểm (tránh làm trùng việc thật). Task **báo cáo**: chạy nhiều lượt song song được.

---

## 2. Code hiện có cần đọc

| File | Nội dung |
|---|---|
| `THIET_KE_WEB.md` | Thiết kế đã duyệt |
| `main_app_v2.py` | Tool desktop. Hàm `run_execution_flow(...)` cho biết CÁCH GỌI từng task (tham số lấy từ đâu). Đọc kỹ để dựng tham số đúng |
| `app_config.py` | `get_data_dir()` (= `%APPDATA%\PPC_Tool`), `read_config()` / `update_config()` (`config.json`), `load_secret()` / `save_secret()` (keyring service `PPC_OPS_TOOL`, các khóa `ccs_pass`, `gemini_api_key`, `openai_api_key`, `mysql_pass`, `cert_password`), `get_output_dir()`, `chrome_hidden()` / `HIDDEN_WINDOW_ARGS` |
| `ccs_common.py` | Mở CCS với địa chỉ dự phòng ccs3 / ccs2 / ccs |
| `task_chuyen_viec_59.py` | `login_ccs`, `check_pause_and_stop` (ném `InterruptedError` khi Dừng), `BrowserClosedError`; `run_chuyen_viec_59(ccs_user, ccs_pass, config=None, log_callback, stop_event, pause_event)` — chạy LIÊN TỤC |
| `task_bao_cao_ngay.py` | `run_bao_cao_ngay(report_date, ccs_user, ccs_pass, staff_accs, night_accs, day_accs, do_handover, send_vala, vala_recipient, log_callback, stop_event, pause_event, mysql_cfg, sql_ca3)` → (báo cáo, vấn đề). Đăng nhập Vala: `_vala_login` (đang CHỜ người nhập OTP trên Chrome hiện lên) — đây là chỗ cần móc hộp OTP. Profile Chrome cứng `VALA_PROFILE_DIR = ...\Chrome\User Data PPC` |
| `task_kiem_tra_tldu.py` | `run_kiem_tra_tldu(day, sql_from, sql_to, evening_forced, check_even_if_ok, mysql_cfg, ccs_user, ccs_pass, log_callback, stop_event)` — KHÔNG có pause_event |
| `task_thong_ke_loi.py` | `run_thong_ke_loi_thang(target_month, target_year, log_callback, stop_event, pause_event)` |
| `task_hau_kiem_icd.py` | `run_hau_kiem_icd(target_month, target_year, ccs_user, ccs_pass, log_callback, stop_event, pause_event)`; profile cứng `User Data PPC Playwright` |
| `task_ra_soat_log_nkxl.py` + `cau_hinh_cham.py` + `lich_su_cham.py` + `cau_hinh_excel.py` | Task 7 / 7.1 (chấm log bằng AI theo "cấu hình chấm"; kho cấu hình RIÊNG cho task7 / task71) |
| `task_vala_relay.py` | Task 8: `run_vala_relay(ccs_user, ccs_pass, cfg=None, log_callback, stop_event, pause_event, once=False)` — LIÊN TỤC; profile Vala dùng chung `VALA_PROFILE_DIR` |
| `task_check_cert.py`, `ejbca_common.py`, `task_gia_han_cert.py`, `task_bao_cao_kpi.py` | Dùng **Selenium**; EJBCA còn dùng `pyautogui` bấm Enter vào hộp chọn chứng thư của Windows → **KHÔNG làm ở Đợt 1** |
| `task_thong_ke_thu7.py` | Task 2.1, gõ phím TRONG trình duyệt (Playwright) vào Google Sheets → Đợt 2 |
| `task_export_cert_vpn.py` | Xuất cert VPN từ .p12 → Đợt 2 |

Tìm thêm mọi chỗ mở trình duyệt: tìm `launch_persistent_context`, `User Data PPC`, `chromium.launch`, `webdriver`.

---

## 3. Công nghệ và cấu trúc thư mục

- Python (dùng đúng bản Python đang chạy tool; kiểm tra `python --version`). FastAPI + Uvicorn (HTTPS), Jinja2 (HTML phía máy chủ)
  + JavaScript thuần (không cần bước build), WebSocket cho log / trạng thái / hộp yêu cầu. SQLite (thư viện chuẩn `sqlite3`).
- Mã hóa bí mật: `cryptography` (Fernet). Khóa chính lưu trong keyring Windows (service `PPC_WEB`); không có keyring → file
  `web_data\secret.key` + cảnh báo trong log máy chủ.
- Băm mật khẩu đăng nhập web: `hashlib.scrypt` (thư viện chuẩn) + salt.

```
tool_kqkl\
  web\
    server.py            # khởi động: python -m web.server  (hoặc run_web.bat)
    settings.py          # cổng, đường dẫn web_data, số lượt chạy tối đa...
    db.py                # SQLite + tạo bảng + nâng cấp cấu trúc
    security.py          # băm mật khẩu, mã hóa bí mật, phiên đăng nhập, tạo chứng chỉ HTTPS
    auth.py              # đăng nhập (thử CCS lần đầu), đăng xuất, khóa tạm khi sai nhiều lần
    permissions.py       # nhóm, quyền task (Dùng / Sửa cấu hình nhóm), quản trị
    config_store.py      # cấu hình 3 phạm vi + khóa + phiên bản + nhập từ tool desktop
    runner\
      manager.py         # hàng đợi, giới hạn lượt chạy, 1 lượt/nhóm cho task liên tục, khởi / dừng tiến trình con
      worker.py          # chạy TRONG tiến trình con: dựng môi trường, gọi task, chuyển log, nhận lệnh
      bridge.py          # cầu nối trong tiến trình con: ask_user(), ảnh chụp màn hình, kiểm tra tạm dừng
    tasks\               # khai báo task "cắm thêm" (mục 8), mỗi task 1 file nhỏ
      __init__.py        # tự nạp mọi khai báo trong thư mục
      bao_cao_ngay.py ... vala_relay.py
    routes\              # API + trang
    templates\           # HTML (Jinja2)
    static\              # CSS, JS, icon (để sẵn, không CDN)
  run_web.bat            # chạy máy chủ (ghi log máy chủ ra web_data\logs\server.log)
web_data\ (mặc định: %PROGRAMDATA%\PPC_Web hoặc cấu hình trong settings) — KHÔNG đưa vào git
  ppc_web.db, secret.key (nếu không có keyring), tls\cert.pem key.pem,
  runs\<run_id>\log.txt, files\..., shots\...
  profiles\<acc>\vala\, profiles\_system\google\, profiles\_tmp\<run_id>\
```

---

## 4. Cơ sở dữ liệu (SQLite) — gợi ý tối thiểu

- `users(id, acc UNIQUE, display_name, pwd_hash, pwd_salt, pwd_enc, is_admin, status[active|locked|pending], need_pwd_update, created_at, last_login_at)`
- `groups(id, name UNIQUE, description, created_at)`
- `group_members(group_id, user_id, PRIMARY KEY(group_id, user_id))`
- `group_task_perms(group_id, task_id, can_use, can_edit_config, PRIMARY KEY(group_id, task_id))`
- `configs(id, scope[system|group|user], scope_id, task_id['*' = chung], data_json, locked_keys_json, version, updated_by, updated_at, UNIQUE(scope, scope_id, task_id))`
- `config_versions(config_id, version, data_json, changed_by, changed_at, note)`
- `secrets(scope, scope_id, name, value_enc, updated_by, updated_at, PRIMARY KEY(scope, scope_id, name))`
  (mật khẩu Bkav của người dùng, khóa AI, mật khẩu MySQL, file .p12 + mật khẩu .p12 của nhóm...)
- `runs(id, task_id, user_id, group_id, params_json, status[queued|running|paused|waiting_input|done|failed|stopped], queued_at, started_at, ended_at, summary, error, run_dir)`
- `prompts(id, run_id, kind[otp|file_p12|text], message, target[run_owner|group_editors], status[open|answered|expired|cancelled], created_at, answered_by, answered_at)`
- `audit(id, at, user_id, action, target, detail)` — đăng nhập, chạy / dừng task, sửa cấu hình, cấp quyền... (KHÔNG chứa bí mật)

---

## 5. Đăng nhập, phiên, quyền

- **Đăng nhập:** form acc + mật khẩu Bkav.
  - Chưa có tài khoản web, hoặc `need_pwd_update`: máy chủ mở trình duyệt ẩn (profile tạm), đăng nhập CCS bằng `ccs_common.open_ccs`
    + logic giống `task_chuyen_viec_59.login_ccs` (chờ thấy menu CCS). Thành công → tạo / cập nhật user: `pwd_hash` (đăng nhập
    nhanh lần sau) + `pwd_enc` (mã hóa, để trình duyệt ẩn điền khi chạy task). Thất bại → báo "sai tài khoản / mật khẩu
    hoặc CCS không vào được". CCS lỗi mạng → báo rõ, không tạo tài khoản.
  - Đã có: so `pwd_hash`. Khớp → vào. Không khớp → thử lại CCS (có thể người dùng vừa đổi mật khẩu Bkav), khớp CCS thì cập nhật cả 2.
  - Sai 5 lần trong 15 phút → khóa tạm 15 phút. Ghi audit.
- **Phiên:** cookie HttpOnly + Secure + SameSite=Lax, hết hạn 12 giờ. Mọi thao tác thay đổi (POST) có chống CSRF.
- **Người mới:** status `active` nhưng không thuộc nhóm nào → trang báo "Tài khoản chưa được cấp quyền, liên hệ quản trị"; quản trị
  thấy trong mục "Chờ cấp quyền".
- **Quyền task:** người dùng được dùng task nếu thuộc ÍT NHẤT 1 nhóm có `can_use` task đó. Thuộc nhiều nhóm cùng được dùng → khi
  chạy chọn nhóm (quyết định cấu hình nhóm nào được dùng). `can_edit_config` → thấy tab Cấu hình của task cho nhóm đó.
- **Quản trị (is_admin):** mọi quyền; trang Quản trị; xem / dừng mọi lượt chạy. Lần chạy đầu tiên máy chủ: `HuyLV` là quản trị
  (cho phép sửa trong `settings.py`).
- **Cách ly:** API nào trả lượt chạy / log / file / hộp yêu cầu đều kiểm tra chủ sở hữu (hoặc quản trị). Tải file kết quả cũng kiểm
  tra quyền (không lộ đường dẫn thật).

---

## 6. Cấu hình 3 phạm vi

- Giá trị khi chạy = **Cá nhân → Nhóm (đã chọn) → Hệ thống**: cấp nào không đặt thì lấy cấp trên. Cấp trên khóa 1 mục
  (`locked_keys`) thì cấp dưới không ghi đè được (giao diện hiện ổ khóa, không cho sửa).
- Mỗi lần lưu tăng `version`, lưu `config_versions` + ghi chú tự động "sửa mục A, B"; trang Cấu hình có "Lịch sử phiên bản" + khôi phục.
- **Nhập từ tool desktop (1 lần, nút trong trang Quản trị):** đọc `%APPDATA%\PPC_Tool\config.json` + keyring `PPC_OPS_TOOL`
  của máy chủ → phân bổ:
  - Hệ thống: khóa Gemini / OpenAI (+ danh sách model / fallback), cấu hình MySQL (+ mật khẩu), Google Sheets.
  - Nhóm "Phòng 1 - HTKH": `work59_config` + danh sách acc Work 59, NV ca đêm / ngày báo cáo ngày, người nhận Vala báo cáo ngày,
    cấu hình Task 8 (`vala_relay`), dữ liệu 2.2 / 2.3, cấu hình chấm Task 7 / 7.1 (thư mục `cau_hinh_cham`), mật khẩu chứng thư
    (`cert_password`).
  - KHÔNG nhập `ccs_user` / `ccs_pass` của máy (mỗi người dùng tài khoản của mình).
- Bí mật (mật khẩu, khóa API, .p12) lưu trong bảng `secrets` (mã hóa), KHÔNG lưu trong `data_json`.

---

## 7. Bộ chạy lượt (quan trọng nhất)

### 7.1 Mỗi lượt = 1 tiến trình con riêng
- `manager.py` tạo tiến trình con (`multiprocessing` kiểu spawn hoặc `subprocess` chạy `python -m web.runner.worker`), truyền
  qua kênh 2 chiều (pipe / socket nội bộ): mã lượt, task, tham số, cấu hình ĐÃ GHÉP, bí mật cần thiết (chỉ trong bộ nhớ).
- Tiến trình con chạy task trong luồng chính; 1 luồng phụ nghe lệnh từ máy chủ: `pause`, `resume`, `stop`, `screenshot`,
  `prompt_answer`. `pause` / `stop` set đúng `threading.Event` truyền vào task (`pause_event` mặc định ĐANG set = chạy; `pause`
  → clear; `resume` → set; `stop` → set `stop_event` + set `pause_event`). Các task đã có `check_pause_and_stop` nên tự dừng ở
  điểm an toàn.
- Task KHÔNG có `pause_event` (vd `run_kiem_tra_tldu`): khai báo `supports_pause=False` → web ẩn / mờ nút Tạm dừng (tooltip giải thích).
- **Dừng hẳn:** gửi `stop`; sau 20 giây chưa thoát → máy chủ ngắt cứng cây tiến trình (`taskkill /PID <pid> /T /F`, kèm trình
  duyệt). Lượt treo (không có log mới quá N phút, cấu hình hệ thống, mặc định 10) → báo "nghi treo" + nút Dừng hẳn.
- Log: `log_callback` của task gửi từng dòng về máy chủ → ghi `runs\<id>\log.txt` + đẩy WebSocket tới đúng người (và quản trị
  đang xem). Mở lại trang → nạp lại 500 dòng cuối. Tô màu như tool desktop (lỗi đỏ, cần xử lý tay / cảnh báo cam, thành công xanh lá,
  thông tin xanh dương — xem `main_app_v2.log_level`).
- Kết quả: hàm task trả về gì thì gửi về dạng tóm tắt; file kết quả ghi vào `runs\<id>\files\` (xem 7.3) → danh sách tải về.

### 7.2 Móc cầu nối (bridge) trong tiến trình con — sửa code dùng chung TỐI THIỂU, tương thích ngược
- `app_config.py`: thêm `set_runtime_overrides(config: dict, secrets: dict, data_dir: str, output_dir: str)`. Khi có
  override: `read_config()` trả `config` đã ghép (không đọc file desktop), `update_config()` ghi vào bản trong bộ nhớ (hoặc
  file của lượt), `load_secret(name)` lấy từ `secrets`, `get_output_dir()` = `output_dir`, `chrome_hidden()` = True. KHÔNG có
  override → y như cũ (desktop không đổi).
- Profile Chrome cứng (`User Data PPC`, `User Data PPC Playwright`, `User Data PPC Relay`...): đổi thành hàm
  `app_config.chrome_profile_dir(name)` trả đường dẫn cũ khi chạy desktop; khi có override trả thư mục web theo quy tắc:
  - Vala: `profiles\<acc người chạy>\vala` (nhớ đăng nhập, mỗi người 1 profile). 2 lượt Vala của CÙNG người → xếp hàng (profile
    không mở 2 lần được).
  - CCS / khác: `profiles\_tmp\<run_id>` (xóa khi lượt xong).
  - Google (2.1): `profiles\_system\google`.
- `bridge.ask_user(kind, message, timeout=300)` → gửi yêu cầu về máy chủ, chờ trả lời; hết hạn → ném lỗi rõ ràng. Không có cầu
  nối (desktop) → trả `None` để code giữ hành vi cũ.
- **OTP Vala:** sửa `task_bao_cao_ngay._vala_login` (và chỗ tương tự trong `task_vala_relay`): sau khi bấm "Xác thực bằng SMS",
  NẾU có cầu nối → `ask_user("otp", "Nhập mã OTP Vala gửi về điện thoại của bạn")` → điền ô có nhãn "Nhập mã OTP"
  (`page.get_by_role("textbox", name="Nhập mã OTP")`) → bấm nút "Tiếp theo" → chờ rời trang đăng nhập; sai mã → hỏi lại tối đa 3 lần.
  Không có cầu nối → giữ nguyên vòng chờ người nhập tay như hiện tại.
- **Ảnh chụp màn hình:** cầu nối tự ghi nhận các `page` Playwright được tạo (vá `BrowserContext.new_page`,
  `launch_persistent_context` trong tiến trình con). API Playwright đồng bộ chỉ dùng được ở luồng chạy task → lệnh `screenshot`
  chỉ đặt cờ; ảnh được chụp ở lần `log_callback` / `check_pause_and_stop` kế tiếp (gọi `bridge.poll()` trong đó) → lưu
  `runs\<id>\shots\*.png` → hiện trên web. Lượt lỗi: tự chụp 1 ảnh lúc lỗi.

### 7.3 Hàng đợi và giới hạn
- Số lượt chạy cùng lúc tối đa (cấu hình Hệ thống, mặc định 6) → vượt thì `queued`, web hiện vị trí chờ.
- Task loại **Liên tục** (`exclusive_per_group=True`): mỗi nhóm 1 lượt đang chạy / xếp hàng; bấm Chạy khi đang có → báo
  "Đang chạy bởi <acc> từ <giờ>" (người cùng nhóm KHÔNG xem được log của lượt đó, chỉ biết đang có; quản trị xem / dừng được).
- Tài nguyên dùng chung không mở song song được (profile Vala của 1 người, profile Google hệ thống): xếp hàng theo "khóa tài nguyên",
  web hiện "chờ tài nguyên ...".
- Khởi động lại máy chủ: lượt đang chạy dở → đánh dấu `failed` (lý do "máy chủ khởi động lại"), không tự chạy lại.

---

## 8. Khung task "cắm thêm"

Mỗi task 1 file trong `web\tasks\`, ví dụ:

```python
TASK = TaskSpec(
    id="thong_ke_loi",
    name="3. Thống kê lỗi tháng",
    menu="Báo cáo",                       # mục trên menu trái
    kind="report",                        # "report" (chạy song song được) | "continuous" (1 lượt / nhóm)
    services=["google"],                  # ccs | vala | google | ejbca | mysql | ai
    supports_pause=True,
    params=[                              # form tab Chạy (tự sinh)
        Param("month", "Tháng", type="month_year", default="last_month", help="Tháng cần thống kê"),
    ],
    config=[                              # form tab Cấu hình (tự sinh), kèm phạm vi
        Cfg("source_sheet_id", "File nguồn (Google Sheets ID)", type="text", scope="group", help="..."),
    ],
    run=run,                              # def run(ctx) -> RunResult
)

def run(ctx):
    # ctx.params, ctx.cfg (đã ghép 3 phạm vi), ctx.user_acc, ctx.user_pwd (chỉ khi services cần), ctx.log(...),
    # ctx.stop_event, ctx.pause_event, ctx.ask_user(...), ctx.output_dir
    from task_thong_ke_loi import run_thong_ke_loi_thang
    rows, problems = run_thong_ke_loi_thang(ctx.params["month"].month, ctx.params["month"].year,
                                            log_callback=ctx.log, stop_event=ctx.stop_event, pause_event=ctx.pause_event)
    return RunResult(summary=f"{rows} dòng, {problems} mục cần kiểm tra", problems=problems)
```

Web tự sinh: menu (theo quyền), form tham số, trang cấu hình, đèn trạng thái. Màn hình đặc biệt (xếp lịch, sửa cấu hình chấm)
về sau gắn như "trang bổ sung" của task, không phá khung.

---

## 9. API và WebSocket (gợi ý)

- `POST /login`, `POST /logout`, `GET /me`
- `GET /api/tasks` (task được dùng + trạng thái + số lượt của tôi), `GET /api/tasks/{id}` (khai báo form)
- `POST /api/tasks/{id}/runs` (tham số + nhóm), `GET /api/runs?mine=1`, `GET /api/runs/{rid}`, `GET /api/runs/{rid}/log?tail=500`
- `POST /api/runs/{rid}/pause|resume|stop|kill|screenshot`
- `GET /api/runs/{rid}/files`, `GET /api/runs/{rid}/files/{fid}` (tải về, kiểm tra quyền)
- `GET /api/prompts?open=1`, `POST /api/prompts/{pid}/answer` (OTP / tải .p12 + mật khẩu — multipart)
- `GET/PUT /api/config/{scope}/{scope_id}/{task_id}`, `GET /api/config/.../versions`, `POST .../restore/{ver}`
- Quản trị: `/api/admin/users`, `/api/admin/groups`, `/api/admin/perms`, `/api/admin/runs`, `/api/admin/audit`,
  `POST /api/admin/import-desktop-config`
- `WS /ws`: máy chủ đẩy `{type: "log"|"status"|"prompt"|"prompt_closed"|"shot"|"result", run_id, ...}` — CHỈ cho người có quyền xem lượt đó.

---

## 10. Giao diện

- **Thanh trên:** tên "PPC Web", 🔔 số yêu cầu đang chờ (bấm → danh sách, trả lời ngay), tài khoản (Tài khoản của tôi / Đăng xuất),
  nút sáng / tối.
- **Trái — menu:** chỉ task được dùng, chia mục (Chứng thư số · Báo cáo · CCS · Chấm log · Lịch trực · Vala). Mỗi task: đèn ⚪ rảnh /
  🟢 đang chạy / 🟡 tạm dừng / 🔵 chờ nhập / 🔴 lỗi lần gần nhất + số lượt đang chạy của tôi. Cuối menu: Tổng quan, Quản trị (nếu là
  quản trị).
- **Phải — trang task:** tiêu đề + mô tả ngắn; tab:
  - **Chạy:** form tham số (+ chọn nhóm nếu thuộc nhiều nhóm) → ▶ Chạy. Danh sách lượt của tôi (đang chạy trên cùng): mỗi lượt có
    trạng thái, thời gian, ⏸ / ▶ / ⏹ / 📷; bấm vào lượt → khung log trực tiếp (tự cuộn, có ô tắt tự cuộn) + kết quả + file tải về
    + ảnh chụp. Hộp yêu cầu OTP / .p12 hiện ngay trên lượt đó (và nổi lên dù đang ở trang khác).
  - **Cấu hình:** (chỉ khi có quyền) form tự sinh, ghi rõ giá trị đang lấy từ phạm vi nào, ổ khóa với mục bị khóa, Lưu → phiên bản mới.
  - **Lịch sử:** lượt đã chạy của tôi, lọc ngày / trạng thái, tải lại file.
- **Tổng quan:** lượt đang chạy của tôi, yêu cầu đang chờ, kết quả mới nhất.
- **Tài khoản của tôi:** thông tin, nút "Kiểm tra lại đăng nhập CCS", cập nhật mật khẩu Bkav, đăng xuất mọi phiên.
- **Quản trị:** Người dùng (Chờ cấp quyền / Đang hoạt động / Khóa; gán nhóm), Nhóm & quyền (bảng task × [Dùng, Sửa cấu hình]),
  Cấu hình hệ thống (khóa AI, MySQL, Google Sheets, số lượt tối đa, ngưỡng treo), Lượt chạy toàn hệ thống (xem / dừng), Nhật ký
  hoạt động, Nhập cấu hình từ tool desktop.
- Giao diện gọn, chữ rõ, chạy tốt ở màn hình 1366px và điện thoại (menu trái thu thành nút ☰). Màu chủ đạo xanh Bkav `#1F6CB5`.

---

## 11. Bảo mật

- HTTPS: lần đầu tự tạo chứng chỉ (SAN gồm tên máy + các IP LAN), lưu `web_data\tls\`. In hướng dẫn: trình duyệt sẽ cảnh báo
  1 lần; lệnh mở tường lửa cho cổng 8443 để người dùng TỰ chạy (quyền quản trị Windows).
- Bí mật mã hóa Fernet; không bao giờ trả bí mật về trình duyệt (form chỉ hiện "đã lưu ••••", có nút thay mới).
- Không log tham số chứa mật khẩu / OTP; lọc chuỗi giống mật khẩu khỏi log task (tham khảo `Mail AI\redact.py` nếu có).
- Giới hạn kích thước tải lên (.p12 ≤ 1 MB; file ghi âm cho Đợt 2 ≤ 100 MB/file); kiểm tra đuôi file.
- Mọi đường dẫn file tải về / tải lên phải nằm trong `web_data` (chống `..`).

---

## 12. Các task và đợt

| Task | Hàm | Loại | Dịch vụ | Đợt |
|---|---|---|---|---|
| 2. Báo cáo ngày | `run_bao_cao_ngay` | report | CCS, Vala, MySQL, Google | 1 |
| 2.2 Kiểm tra tỷ lệ đáp ứng | `run_kiem_tra_tldu` | report (không tạm dừng) | MySQL, CCS | 1 |
| 3. Thống kê lỗi tháng | `run_thong_ke_loi_thang` | report | Google / file | 1 |
| 5. Hậu kiểm ICD | `run_hau_kiem_icd` | report | CCS, AI | 1 |
| 6. Chuyển việc Work 59 | `run_chuyen_viec_59` | continuous | CCS | 1 |
| 7. Rà soát log & NKXL | `run_ra_soat_log_nkxl` | report | tổng đài, CCS, AI | 1 (chọn cấu hình chấm có sẵn của nhóm) |
| 8. Tiếp nhận chat Vala | `run_vala_relay` | continuous | Vala, CCS | 1 |
| 1. Kiểm tra hạn cert EJBCA, Gia hạn cert, 4. KPI | Selenium → đổi sang Playwright + nạp .p12 | report | EJBCA / Vala | 2 |
| Xuất cert VPN, 7.1 chấm file tải lên | tải file lên | report | — / AI | 2 |
| 2.1 Số liệu Thứ 7 | `run_thong_ke_thu7` | report | CCS, MySQL, Google (profile hệ thống) | 2 |
| Màn hình sửa cấu hình chấm, Lịch sử chấm, Xếp lịch 2.3 | làm lại trên web | — | — | 3 |

Tham số mỗi task: dựng ĐÚNG như `main_app_v2.run_execution_flow` đang dựng (đọc kỹ), chỉ thay nguồn: tài khoản người chạy, cấu hình đã ghép.

---

## 13. Kế hoạch ĐỢT 1 — làm lần lượt, mỗi bước DỪNG cho người dùng thử

**Bước 1.1 — Khung máy chủ + đăng nhập + quản trị người dùng**
- `web\server.py`, `settings.py`, `db.py`, `security.py`, `auth.py`, `permissions.py`, trang đăng nhập, trang chờ cấp quyền,
  trang Quản trị (Người dùng, Nhóm & quyền), HTTPS tự tạo chứng chỉ, `run_web.bat`, `requirements_web.txt`.
- Đạt khi: mở `https://<máy>:8443` từ máy khác; HuyLV đăng nhập (xác minh qua CCS) → là quản trị; tài khoản khác đăng nhập →
  "chưa được cấp quyền"; quản trị gán vào nhóm "Phòng 1 - HTKH" → người đó thấy menu.

**Bước 1.2 — Bộ chạy lượt + giao diện 2 phần với 1 task thử**
- `runner\manager.py`, `worker.py`, `bridge.py`, WebSocket, giao diện trái / phải, tab Chạy / Lịch sử, hàng đợi, Tạm dừng /
  Tiếp tục / Dừng hẳn / ngắt cứng, log trực tiếp có màu, tải file.
- Task thử: 1 task giả `demo` (đếm 1..60, mỗi giây 1 dòng log, tạo 1 file kết quả, có `check_pause_and_stop`) + **3. Thống kê lỗi tháng**.
- Đạt khi: 2 người chạy demo cùng lúc, mỗi người chỉ thấy lượt của mình; Tạm dừng / Tiếp tục / Dừng hẳn từng lượt đúng; quản trị
  thấy và dừng được lượt của người khác.

**Bước 1.3 — Cấu hình 3 phạm vi + nhập từ desktop + móc app_config**
- `config_store.py`, tab Cấu hình tự sinh, phiên bản + khôi phục, trang Cấu hình hệ thống, nhập cấu hình desktop;
  `app_config.set_runtime_overrides` + `chrome_profile_dir` (TƯƠNG THÍCH NGƯỢC — chạy thử tool desktop sau khi sửa).
- Đạt khi: tool desktop vẫn chạy bình thường; trên web cấu hình nhóm / cá nhân ghép đúng, sửa có phiên bản.

**Bước 1.4 — Hộp yêu cầu + ảnh chụp + các task CCS**
- `bridge.ask_user`, giao diện hộp yêu cầu (🔔), ảnh chụp màn hình; gắn task 2.2, 5, 6 (continuous, 1 lượt / nhóm), 7.
- Đạt khi: chạy được bằng tài khoản người chạy, log / kết quả đúng như desktop; 📷 hiện ảnh trình duyệt ẩn.

**Bước 1.5 — Các task Vala + OTP**
- Móc OTP trong `_vala_login` (và Task 8), profile Vala theo người; gắn task 2 (Báo cáo ngày) và 8 (Task 8).
- Đạt khi: lần đầu web hỏi OTP, nhập xong chạy tiếp; lần sau không hỏi lại; 2 lượt Vala của cùng người tự xếp hàng.

Sau Đợt 1: viết `HUONG_DAN_WEB.md` (cài đặt, chạy, mở tường lửa, thêm task mới) và DỪNG chờ duyệt Đợt 2.

---

## 14. KHÔNG làm trong Đợt 1

- Không đổi Selenium → Playwright (Đợt 2). Không làm 2.1, 7.1, xuất cert VPN, giao diện xếp lịch / sửa cấu hình chấm / lịch sử chấm.
- Không gộp project "Mail AI".
- Không mở ra Internet, không tự cấu hình tường lửa / router.
- Không xóa / đổi tên chức năng nào của tool desktop.

---

## 15. Những điểm phải kiểm chứng thực tế (báo lại kết quả cho người dùng)

1. 1 tài khoản Bkav đăng nhập CCS / Vala nhiều phiên cùng lúc có bị đá phiên không → nếu có, xếp hàng các lượt cùng tài khoản + dịch vụ.
2. Mỗi lượt kèm 1 trình duyệt ẩn (~300–500 MB RAM): đo thực tế, đề xuất số lượt tối đa phù hợp máy chủ.
3. Đăng nhập lần đầu qua CCS mất bao lâu; có cần hiện "Đang xác minh tài khoản với CCS..." (có).
