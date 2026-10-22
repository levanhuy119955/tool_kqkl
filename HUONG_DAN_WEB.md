# PPC Web – Hướng dẫn cài đặt, chạy và quản trị

PPC Web là bản chạy trên máy chủ của tool PPC (tool_kqkl). Các task chạy **ẩn trên máy chủ**; người dùng mở trình duyệt để
bấm Chạy, xem log trực tiếp, trả lời yêu cầu (OTP Vala…), tải file kết quả. Mỗi người chỉ thấy lượt chạy của mình; quản trị
(HuyLV) thấy và dừng được mọi lượt.

---

## 1. Cài đặt trên máy chủ (1 lần)

1. Cài **Python 3.12 trở lên** (đang dùng 3.14) và **Google Chrome** (Playwright chạy Chrome có sẵn của máy).
2. Mở PowerShell tại thư mục `tool_kqkl`, cài thư viện:
   ```
   python -m pip install -r requirements_web.txt
   python -m playwright install chromium
   ```
   (Tool desktop dùng chung các file task, nên máy đang chạy được tool desktop thường đã có đủ.)
3. Chạy server: bấm đúp **`run_web.bat`**. Lần đầu server tự tạo:
   - thư mục dữ liệu `C:\ProgramData\PPC_Web\` (CSDL `ppc_web.db`, chứng chỉ HTTPS, log, file kết quả từng lượt);
   - khóa mã hóa bí mật lưu trong Windows Credential Manager (dịch vụ `PPC_WEB`) – **không xóa mục này**, mất khóa là
     không giải mã được mật khẩu đã lưu.
4. Mở trình duyệt trên chính máy chủ: `https://localhost:8443`. Trình duyệt sẽ cảnh báo chứng chỉ tự ký **1 lần** →
   chọn *Nâng cao → Vẫn tiếp tục*.

### Cho máy khác truy cập (mạng nội bộ / VPN)
- Người dùng mở `https://<tên-máy-chủ hoặc IP>:8443`.
- Cần mở cổng 8443 trên tường lửa Windows của máy chủ – **chỉ làm khi IT đồng ý**, chạy PowerShell quyền quản trị:
  ```
  New-NetFirewallRule -DisplayName "PPC Web 8443" -Direction Inbound -Protocol TCP -LocalPort 8443 -Action Allow
  ```
- Không mở ra Internet.

### Tắt / khởi động lại
- Tắt: đóng cửa sổ `run_web.bat` (hoặc Ctrl+C). Lượt đang chạy bị đánh dấu "máy chủ khởi động lại", không tự chạy lại.
- Sửa code / cập nhật: tắt rồi chạy lại `run_web.bat`; trên trình duyệt nhấn **Ctrl + F5** để tải giao diện mới.

---

## 2. Đăng nhập và cấp quyền

### Đăng nhập
- Đăng nhập bằng **tài khoản Bkav** của chính mình. Lần đầu web xác minh bằng cách đăng nhập CCS ẩn.
- **CCS sập / không vào được**: web tự xác minh qua trang đăng nhập SSO của Vala (điền tài khoản + mật khẩu, thấy sang
  bước OTP là đúng mật khẩu; **không gửi SMS**). CCS trả lời *sai mật khẩu* thì vẫn từ chối như thường.
- **Mọi task CCS / Vala chạy bằng tài khoản của người bấm Chạy** (mật khẩu lưu mã hóa lúc đăng nhập). Đổi mật khẩu Bkav
  → đăng xuất rồi đăng nhập lại web.

### Cấp quyền (quản trị)
- Tài khoản mới ở trạng thái **Chờ cấp quyền** → quản trị nhận thông báo ở 🔔 (và số đỏ ở menu Quản trị).
- **Quyền theo nhóm**: Quản trị → *Nhóm và quyền* → chọn nhóm → tick **Dùng** (thấy task, chạy được) / **Sửa cấu hình**
  (sửa tab Cấu hình của nhóm) cho từng task. Áp dụng cho cả nhóm.
- **Quyền riêng từng người**: Quản trị → *Người dùng* → ⋮ ở dòng người đó → mục **3. Quyền theo task**: mỗi ô chọn
  *Theo nhóm → Có/Không* (mặc định) · *Riêng: luôn cho phép* · *Riêng: luôn chặn* → 💾 Lưu quyền riêng. Cột *Thực tế* là
  quyền đang áp dụng. Người dùng vẫn phải thuộc ít nhất 1 nhóm.
- Khung ⋮ còn có: **Xem lượt chạy** (lọc sẵn theo người đó), **Bắt xác minh lại CCS** (đăng xuất mọi nơi, lần sau phải
  đăng nhập đúng mật khẩu CCS hiện tại – dùng khi NV đổi mật khẩu CCS / nghi lộ mật khẩu), **Khóa / Mở khóa**.
- **Quản trị**: thấy mọi task, xem / dừng lượt của mọi người, sửa cấu hình Hệ thống / mọi nhóm, cấp quyền. Chỉ **quản trị
  gốc HuyLV** được *Đặt / Bỏ quản trị* cho người khác; HuyLV luôn là quản trị, không ai tự bỏ được quyền của chính mình.

---

## 3. Nhập cấu hình từ tool desktop (1 lần, trên máy chủ)

**Quản trị → Cấu hình hệ thống → Nhập cấu hình từ tool desktop**: đọc `%APPDATA%\PPC_Tool\config.json` + mật khẩu đã lưu của
tool desktop **trên máy chủ** (server phải chạy bằng đúng tài khoản Windows đang dùng tool desktop).

- Xem trước → kiểm tra → **Xác nhận**. Mục đã có trên web: tick "Ghi đè" nếu muốn thay.
- Được nhập: khóa AI, MySQL, Google Sheets (Hệ thống); acc Work 59, bàn giao Work 59, người nhận Vala, cấu hình Tiếp nhận
  chat Vala, cài đặt Kiểm tra tỷ lệ đáp ứng, danh sách NV hậu kiểm, cấu hình chấm (Rà soát log / Đánh giá log từ file),
  mật khẩu chứng thư, dữ liệu Xếp lịch (NV, ca, lịch đã chốt, nghỉ phép, đổi lịch, kế hoạch & số liệu lễ) (Nhóm); lịch sử
  chấm, nhật ký và bộ nhớ "tin đã xử lý" của Tiếp nhận chat Vala (chỉ khi web chưa có).
- Không nhập: tài khoản CCS của máy (mỗi người tự đăng nhập), tùy chọn chỉ dành cho desktop (thư mục lưu file, ẩn Chrome,
  giao diện).
- Tool desktop **không bị sửa gì**; sau khi nhập, sửa trên web không ảnh hưởng desktop và ngược lại.

---

## 4. Dùng hằng ngày

### Giao diện chung
- **Menu trái**: task gom theo nhóm (Chứng thư số, Báo cáo, CCS, Chấm log, Lịch trực, Vala) – bấm tên nhóm để mở / thu gọn;
  danh sách dài có thanh cuộn. Tên task không còn số thứ tự kiểu desktop – khi trao đổi gọi theo *tên task + nhóm*.
- **Nút ? cạnh tên task**: hướng dẫn riêng task đó (làm gì, các bước, ví dụ). Rê chuột vào nút / ô bất kỳ để xem tooltip.
- **Tổng quan**: 4 ô số liệu bấm được – Đang chạy, Chờ bạn nhập (mở 🔔), Xong hôm nay, Lỗi hôm nay (mở danh sách lượt).
- **Tab Chạy**: nhập tham số → ▶ Chạy. Log hiện trực tiếp (đỏ = lỗi, cam = cần lưu ý, xanh = thành công). Mỗi lượt có
  ⏸ Tạm dừng / ▶ Tiếp tục / ⏹ Dừng hẳn; 📷 chụp màn hình trình duyệt ẩn; tải file kết quả.
  - Lượt **đang xếp hàng** có dòng ⏳ ghi lý do (vd đang chờ lượt Vala khác của chính bạn – hồ sơ Chrome Vala chỉ mở 1 lần).
  - 🗑 xóa hẳn 1 lượt đã xong; **Xóa toàn bộ lượt đã xong** dọn cả danh sách của bạn trong task (không khôi phục được).
- **🔔 Chuông**: yêu cầu cần trả lời (OTP Vala, xác nhận gia hạn cert, xác nhận ghi đè CCS…) và thông báo (lượt xong / lỗi,
  được cấp quyền…).
- **Tab Cấu hình**: giống các hộp cài đặt của desktop. Sửa → 💾 Lưu (Ctrl+S). Mỗi lần lưu là 1 phiên bản, khôi phục được.
  Quản trị tick *Chế độ nâng cao* để chọn phạm vi Hệ thống / Nhóm / Cá nhân và khóa mục quan trọng.

### Vala (Báo cáo ngày, KPI, Tiếp nhận chat Vala)
- Đăng nhập Vala bằng tài khoản của người chạy; khi cần OTP (lần đầu / phiên SSO hết hạn) web hỏi ở 🔔. Phiên đăng nhập
  được giữ lại (hồ sơ Chrome cố định theo từng người), lần sau không phải nhập OTP lại.
- *Tiếp nhận chat Vala* có hồ sơ Chrome riêng nên chạy song song với Báo cáo ngày / KPI được (lần đầu hỏi OTP riêng 1 lần).

### Ghi chú theo task (chi tiết + ví dụ: bấm ? cạnh tên task)
| Nhóm · Task | Lưu ý chính |
|---|---|
| Chứng thư số · Kiểm tra hạn / Gia hạn / Xuất cert VPN | Quản trị tải **file .p12 đăng nhập EJBCA** + mật khẩu ở tab Cấu hình (đặt 1 lần, dùng chung). Gia hạn: chọn file .txt kết quả Kiểm tra (hoặc dán username) → xác nhận ở 🔔. Xuất cert VPN: có ô mật khẩu .p12 riêng (không lưu) |
| Báo cáo · Báo cáo ngày | Acc trực đêm / ca ngày, người nhận Vala ở tab Cấu hình; bỏ tick Bàn giao Work 59 nếu chỉ xem số |
| Báo cáo · Số liệu HTKH Thứ 7 | Link sheet / MySQL riêng ở tab Cấu hình (trống = mặc định). Điền sheet bằng Chrome thật đặt ngoài màn hình máy chủ – không chạy 2 lượt cùng lúc |
| Báo cáo · KPI tháng | Tab Cấu hình: link nhóm chat Vala, **Tổng số NV** (mẫu số tỷ lệ vi phạm). Chọn tháng đã qua |
| Chấm log · Rà soát log / Đánh giá log từ file | Tab Cấu hình chấm (kho cấu hình riêng mỗi task, 🧪 chấm thử) + Lịch sử chấm. Đánh giá từ file: giữ tên file tổng đài, file đổi tên thì điền ô *Thông tin file điền tay* |
| CCS · Work 59 / Vala · Tiếp nhận chat Vala | Chạy liên tục, mỗi nhóm 1 lượt. Tiếp nhận chat Vala: nên Chạy thử trước; *Bắt đầu mới* = bỏ qua tin đang có |
| Lịch trực · Xếp lịch trực Phòng 1 | Xem mục 4.1 |

### 4.1 Xếp lịch trực Phòng 1
- **Tab Cấu hình NV & ca trực**: NV Phòng 1 (nhóm Thứ 7 Chẵn / Lẻ, việc làm được Nghe / Gọi / Mail / Chat), phụ trách + mốc
  tuần, ca trực (dòng ca CCS, ca bộ chia việc, số người, danh sách NV – thứ tự = xoay vòng Chủ nhật); 🔄 Lấy danh sách ca từ CCS.
- **Tab Lập lịch tuần → 📅 Lịch tuần**, làm từ trên xuống:
  1. *Chuẩn bị*: chọn tuần, nghỉ phép, đổi lịch Thứ 7 (lưu ngay cho cả nhóm), bảng *Số người lần này* (dòng vàng = khác mặc
     định), 📥 Đọc lịch CCS (cân đối theo lịch cũ), 📊 Đề xuất số người (MySQL + sheet Thứ 7) → **🎲 Xếp tự động**.
  2. *Bản nháp* ca × ngày: ＋ / ✖ từng ô; đỏ = trùng ca, vàng = ngoài danh sách ca; 📂 Mở lịch đã chốt.
  3. *Kéo thả Thứ 7 – CN*: kéo thẻ tên sang ca khác (giữ **Ctrl** khi thả = sao chép, vd làm cả ngày), kéo từ / về cột
     *Nhóm đi làm chưa có ca*, *Ngoài nhóm*, *🗑 Bỏ khỏi ca*; trên thẻ chọn việc chính, bật / tắt +Chat / +Mail.
  4. 🖼 Tải ảnh Thứ 7 – CN · 📄 Excel · **✔ Chốt lịch** · **⬆ Nhập lên CCS**.
- **Nhập lên CCS** – chọn chế độ:
  - **➕ Chỉ thêm người**: thêm người còn thiếu, không xóa ai trên CCS.
  - **♻ Ghi đè**: xóa người đang có trong ô mà không có trong lịch mới rồi thêm người mới (ô CCS giống hệt lịch). Trước khi
    xóa, lượt chạy đọc bảng CCS và hỏi xác nhận danh sách người bị xóa ở 🔔. Lần đầu nên thử 1 tuần ít ô rồi xem lại CCS.
  - Nút "Gửi thông báo tới Acs" trên CCS người dùng tự bấm.
- **🎆 Lịch trực Lễ**: 📥 Import file kế hoạch .xlsx (tự thêm ngày lễ vào danh sách dùng chung) → sửa số người / 💡 Đề xuất
  → 🎲 Xếp lịch lễ → sửa bản nháp, phân việc → 🖼 Ảnh · ✔ Chốt · ⬆ Nhập CCS. Sau lễ: 📈 Lấy số liệu (đợt đang mở hoặc đợt
  cũ theo khoảng ngày) → lưu để lần sau đề xuất, xuất Excel.
- **📊 Thống kê lượt trực**: đọc lịch CCS N tuần → số lượt mỗi NV làm từng ca (tham khảo khi sửa tay).
- Các bước cần CCS / MySQL chạy thành **lượt chạy** bằng tài khoản người bấm: có dòng trạng thái tại chỗ, log đầy đủ ở tab
  Lịch sử.

---

## 5. Sự cố thường gặp

| Hiện tượng | Cách xử lý |
|---|---|
| Bấm `run_web.bat` báo **CỔNG 8443 ĐANG BỊ PHẦN MỀM KHÁC CHIẾM** | Thường do plugin ký số **BkavCA Signer Plugin** (cũng dùng 8443) bật trước. Web tự chuyển sang cổng dự phòng (9443, 8444…) và in địa chỉ mới + lệnh mở tường lửa cho cổng đó. Muốn cố định 1 cổng: tạo file `C:\ProgramData\PPC_Web\port.txt` chỉ chứa số cổng (vd `9443`). Muốn quay về 8443: tắt phần mềm đang chiếm rồi chạy lại |
| Không vào được `https://…:8443` từ máy khác | Kiểm tra server đang chạy, tường lửa cổng 8443 (mục 1), đúng tên máy / IP |
| Lượt báo "Không tìm thấy mật khẩu CCS đã xác minh" | Đăng xuất rồi đăng nhập lại web |
| Lượt "nghi treo" (không có log mới quá N phút) | Dừng hẳn; không được thì Ngắt cứng (quản trị / lượt nghi treo) |
| Lượt Vala nằm "Đang chờ" lâu | Xem dòng ⏳ trên thẻ lượt: bạn đang có lượt Vala khác chạy (hồ sơ Vala chỉ mở 1 lần) – chờ hoặc dừng lượt kia |
| Hỏi OTP Vala nhưng điện thoại không nhận tin | Xem log: nếu báo "Vala chưa gửi OTP" kèm mô tả trang thì gửi dòng log đó cho người phát triển |
| Tiếp nhận chat Vala xử lý cả tin cũ | Tick *Bắt đầu mới* khi Chạy (hoặc tab Nhật ký → Quên các tin đã xử lý khi task đã dừng) |
| NV vừa đổi mật khẩu CCS, task báo sai mật khẩu | NV đăng xuất / đăng nhập lại web; hoặc quản trị bấm *Bắt xác minh lại CCS* |
| Không thấy task trong menu | Kiểm tra quyền: Quản trị → Người dùng → ⋮ → mục 3 cột *Thực tế* |
| Không thấy giao diện mới sau khi cập nhật | Ctrl + F5 |
| Kiểm tra hạn / Gia hạn cert báo "Không vào được trang quản trị EJBCA" | File .p12 đăng nhập hết hạn / sai mật khẩu / máy chủ không tới được 10.3.10.137 |
| Kiểm tra hạn / Gia hạn cert báo "Playwright quá cũ" | Trên máy chủ chạy `python -m pip install -U playwright` rồi khởi động lại web |
| Cần xem lỗi máy chủ | `C:\ProgramData\PPC_Web\logs\server.log`; log từng lượt ở `runs\<số lượt>\log.txt` |

Sao lưu: chép cả thư mục `C:\ProgramData\PPC_Web\` (khi server đã tắt) **và** giữ mục `PPC_WEB` trong Credential Manager.

---

## 6. Thêm task mới (cho người phát triển)

1. Viết hàm chạy trong file `task_xxx.py` như tool desktop (nhận `log_callback`, `stop_event`, `pause_event`; dùng
   `app_config.read_config()`, `load_secret()`, `get_output_dir()`, `chrome_profile_dir()` – tự động đúng khi chạy trên web).
2. Tạo `web/tasks/<id>.py` khai báo `TASK = TaskSpec(...)`: `id` (trùng mục trong `web/settings.py` → `TASK_CATALOG`), tên,
   menu, `kind` (`report` / `continuous`), `services` (`ccs`, `vala`, `mysql`, `ai`, `google`…), `params` (form tab Chạy),
   `config_schema` (form tab Cấu hình), `run=_run`. Xem mẫu `web/tasks/thong_ke_loi.py`.
3. `_run(ctx)`: dùng `ctx.params`, `ctx.cfg`, `ctx.user_acc` / `ctx.user_pwd`, `ctx.log`, `ctx.stop_event`, `ctx.pause_event`;
   cần hỏi người dùng thì `from web.runner.bridge import ask_user`; trả `RunResult(summary, problems, files)`.
4. Khởi động lại server; quản trị cấp quyền task cho nhóm.
