# THIẾT KẾ PPC WEB — bản 1 (17/10/2026)

Bản web của tool PPC (tool_kqkl): chạy máy chủ trên 1 máy Windows, mọi người mở bằng trình duyệt từ máy khác.
Tài liệu này để DUYỆT trước khi code. Mục **[CẦN CHỐT]** là chỗ còn chờ quyết định.

---

## 1. Các quyết định đã chốt

| # | Nội dung |
|---|---|
| 1 | Máy chủ chạy trên máy đang dùng; sau có thể chuyển sang máy khác (chép 1 thư mục là chạy). |
| 2 | Truy cập trong mạng nội bộ Bkav (và qua VPN). Mở ra Internet chỉ khi IT / bảo mật Bkav đồng ý. |
| 3 | Task chạy NGẦM trên máy chủ (trình duyệt ẩn); web hiện log trực tiếp, kết quả, file tải về. Có nút 📷 xem ảnh màn hình trình duyệt khi cần. |
| 4 | Bước cần người (OTP, chứng thư số .p12): web hiện hộp yêu cầu cho đúng người đang chạy, nhập / tải lên trên web, máy chủ nhận và chạy tiếp. |
| 5 | Giao diện 2 phần: TRÁI = menu task (có đèn trạng thái); PHẢI = chức năng chi tiết của task đang chọn. |
| 6 | Các task chạy ĐỘC LẬP, nhiều task cùng lúc; mỗi lượt có nút Chạy / Tạm dừng (Tiếp tục) / Dừng hẳn riêng. |
| 7 | Nhiều người dùng cùng lúc. Mỗi người CHỈ thấy giao diện, lượt chạy, log, kết quả của MÌNH. |
| 8 | Đăng nhập web bằng tài khoản Bkav (dùng chung cho CCS và Vala). Lần đầu máy chủ thử đăng nhập CCS, đúng thì tạo tài khoản web. Bất kỳ ai đăng nhập CCS được đều vào được. |
| 9 | Task cần CCS / Vala chạy bằng tài khoản của CHÍNH người bấm chạy. |
| 10 | Khóa AI (Gemini), MySQL tổng đài, Google Sheets: dùng CHUNG, cấu hình trên máy chủ. |
| 11 | HuyLV là quản trị: cấp quyền dùng task cho từng người / nhóm. Người mới chưa có quyền task nào. |
| 12 | Cấu hình 3 phạm vi: Hệ thống → Nhóm (phòng ban) → Cá nhân; nhóm là trung tâm phân quyền + cấu hình. Task dạng "cắm thêm" để mở rộng. |
| 13 | Quản trị XEM và DỪNG được lượt chạy của mọi người (hỗ trợ khi lỗi); người dùng thường chỉ thấy lượt của mình. |
| 14 | Chứng thư số EJBCA (.p12): 1 chứng thư DÙNG CHUNG của phòng (cấu hình Nhóm), thay được khi hết hạn. Chưa có / hết hạn / sai mật khẩu → web hiện hộp yêu cầu tải lên .p12 + mật khẩu (người có quyền Sửa cấu hình nhóm), lưu mã hóa, các lượt sau dùng lại. |
| 15 | Cổng web 8443 (HTTPS). |

---

## 2. Kiến trúc

```
Trình duyệt (máy khác)  ──HTTPS──►  Máy chủ web (Python)  ──►  Lượt chạy = 1 tiến trình con / lượt
                         ◄─WebSocket─  (log, trạng thái,          (gọi lại hàm task_*.py có sẵn,
                            hộp yêu cầu OTP/.p12)                  trình duyệt Chrome ẩn riêng)
                                        │
                                        ├─ SQLite: người dùng, nhóm, quyền, cấu hình, lượt chạy, nhật ký
                                        └─ Thư mục dữ liệu: log, file kết quả, ảnh chụp, profile trình duyệt
```

- **Ngôn ngữ / thư viện:** Python (dùng lại nguyên code task), FastAPI + Uvicorn (máy chủ web), WebSocket (log trực tiếp,
  trạng thái, hộp yêu cầu), giao diện HTML + JavaScript nhẹ (không cần cài thêm phần mềm build; thư viện JS để sẵn trong
  thư mục, không tải từ Internet).
- **Mỗi lượt chạy = 1 tiến trình Python riêng:** độc lập hoàn toàn (task này lỗi / treo không ảnh hưởng task khác).
  - Tạm dừng / Dừng hẳn: dùng đúng cơ chế `pause_event` / `stop_event` các task đã có (dừng ở điểm an toàn).
  - Treo không dừng được: máy chủ ngắt hẳn tiến trình + trình duyệt của lượt đó (như giám sát Mail AI).
  - Log: hàm `log_callback` của task gửi về máy chủ → đẩy lên đúng trình duyệt của người chạy.
  - Hộp yêu cầu: task gọi `hỏi_người_dùng("otp" | "file_p12", lời nhắn)` → chờ trả lời (có hạn chờ, mặc định 5 phút).
- **Số lượt chạy cùng lúc tối đa** (cấu hình hệ thống, mặc định 6): vượt thì lượt mới xếp hàng, web hiện vị trí chờ.
- **HTTPS:** lần đầu tự tạo chứng chỉ nội bộ (trình duyệt sẽ cảnh báo 1 lần, bấm chấp nhận). Cổng mặc định 8443.
  Bật tường lửa Windows cho cổng này: người dùng tự làm (tool hướng dẫn lệnh), tool không tự đổi cài đặt bảo mật.

### 2.1 Trình duyệt ẩn và tài khoản

| Dịch vụ | Profile trình duyệt | Chạy song song |
|---|---|---|
| CCS (đăng nhập bằng mật khẩu) | Profile tạm cho mỗi lượt, đăng nhập lại mỗi lượt | Thoải mái |
| Vala (cần OTP lần đầu) | Profile RIÊNG mỗi người, nhớ đăng nhập | Các lượt Vala của CÙNG 1 người xếp hàng (thường ngắn) |
| Google Sheets (task 2.1, tài khoản chung) | Profile hệ thống, đăng nhập Google 1 lần | Các lượt 2.1 xếp hàng |
| EJBCA (chứng thư số) | Nạp .p12 thẳng vào trình duyệt ẩn, KHÔNG cần hộp chọn chứng thư | Thoải mái |

Điểm phải kiểm chứng thực tế: CCS / Vala có cho 1 tài khoản đăng nhập nhiều phiên cùng lúc không (Vala từng báo
"không hỗ trợ nhiều tab"); nếu không, các lượt cùng tài khoản + cùng dịch vụ sẽ xếp hàng.

---

## 3. Người dùng, đăng nhập, phân quyền

- **Đăng nhập lần đầu:** acc + mật khẩu Bkav → máy chủ đăng nhập thử CCS (trình duyệt ẩn) → đúng thì tạo tài khoản web.
  Lưu: mật khẩu băm (để đăng nhập web nhanh) + bản MÃ HÓA (để trình duyệt ẩn điền khi chạy task; khóa giải mã nằm trong
  keyring của Windows máy chủ).
- **Các lần sau:** kiểm tra trên máy chủ, không chờ CCS. Phiên đăng nhập web hết hạn sau 12 giờ; sai mật khẩu nhiều lần
  thì khóa tạm.
- **Đổi mật khẩu Bkav:** task báo CCS sai mật khẩu → web yêu cầu người đó nhập lại (cập nhật cả 2 bản lưu).
- **Quản trị (HuyLV):** quản lý người dùng (danh sách, chờ cấp quyền, khóa / mở), nhóm, cấu hình hệ thống, nhật ký hoạt động.
- **Nhóm (phòng ban):** thành viên + task được dùng + quyền mỗi task: **Dùng** (chạy, xem lượt của mình) /
  **Sửa cấu hình nhóm**. Một người thuộc nhiều nhóm thì khi chạy chọn theo nhóm nào.
- **Tạo sẵn:** nhóm "Phòng 1 - HTKH" có toàn bộ task hiện tại; HuyLV = quản trị + thành viên nhóm này.
- Quản trị xem / dừng được mọi lượt chạy (trang Quản trị → Lượt chạy toàn hệ thống); người dùng thường chỉ thấy lượt của mình.

---

## 4. Cấu hình 3 phạm vi

Khi chạy, mỗi mục cấu hình lấy theo thứ tự **Cá nhân → Nhóm → Hệ thống** (cấp nào không đặt thì lấy cấp trên).
Cấp trên có thể **khóa** 1 mục để cấp dưới không ghi đè. Mọi lần sửa đều lưu **phiên bản** (ai, lúc nào, sửa gì; khôi phục được).

Phân bổ cấu hình hiện có của tool desktop (lần đầu tự nhập từ `%APPDATA%\PPC_Tool\config.json` + keyring, không phải nhập lại):

| Phạm vi | Mục |
|---|---|
| Hệ thống | Khóa Gemini / OpenAI, model AI, MySQL tổng đài, Google Sheets (ID / tài khoản), số lượt chạy tối đa, thư mục dữ liệu |
| Nhóm | NV Work 59 + ca / %, NV ca đêm / ngày (báo cáo ngày), nhân sự + lịch trực (2.2 / 2.3), cấu hình chấm Task 7 / 7.1, box + Work_Id + acc mặc định (Task 8), người nhận báo cáo Vala, file thống kê lỗi / hậu kiểm |
| Cá nhân | Tài khoản Bkav (mã hóa), giao diện sáng / tối, cỡ chữ |

Chứng thư số EJBCA (.p12 + mật khẩu, mã hóa) thuộc cấu hình **Nhóm**.

---

## 5. Giao diện

**Khung chung:** thanh trên (tên tool, thông báo 🔔 có số yêu cầu đang chờ, tài khoản: Tài khoản của tôi / Đăng xuất).

**Bên trái — menu task** (chỉ hiện task được cấp quyền), chia mục: Chứng thư số · Báo cáo · CCS · Chấm log · Lịch trực · Vala.
Mỗi task có đèn: ⚪ rảnh · 🟢 đang chạy · 🟡 tạm dừng · 🔵 chờ người nhập · 🔴 lỗi lần gần nhất (+ số lượt đang chạy).

**Bên phải — trang của task đang chọn**, các tab:
- **Chạy:** thông số (tháng / ngày / file tải lên...) → nút ▶ Chạy; danh sách **các lượt của tôi** (đang chạy / đã xong),
  mỗi lượt: ⏸ Tạm dừng · ▶ Tiếp tục · ⏹ Dừng hẳn · 📷 Xem màn hình; log trực tiếp có màu (lỗi / cần xử lý / thành công);
  kết quả + nút tải file; hộp yêu cầu OTP / .p12 hiện ngay trong trang (và nổi lên dù đang ở task khác).
- **Cấu hình:** chỉ hiện với người có quyền "Sửa cấu hình nhóm"; form tự sinh từ khai báo task, có tooltip, lịch sử phiên bản.
- **Lịch sử:** các lượt đã chạy của tôi (lọc theo ngày, tải lại kết quả).

**Trang khác:** Tổng quan của tôi (task đang chạy, yêu cầu chờ nhập, kết quả mới) · Tài khoản của tôi · Quản trị
(Người dùng, Nhóm & quyền, Cấu hình hệ thống, Lượt chạy toàn hệ thống, Nhật ký hoạt động).

**Task chạy liên tục / thao tác dữ liệu chung** (Chuyển việc 59, Task 8, nhập lịch lên CCS): mỗi NHÓM chỉ 1 lượt tại 1 thời
điểm (tránh làm trùng việc thật); bấm Chạy khi đang có lượt → báo "đang chạy (bởi ...)".

---

## 6. Khung task "cắm thêm"

Mỗi task khai báo 1 lần (file Python nhỏ cạnh code task):
- tên, mục menu, loại (Báo cáo / Liên tục), dịch vụ cần (CCS / Vala / Google / EJBCA / MySQL / AI);
- tham số chạy (kiểu: ngày, tháng, chọn, số, file tải lên...);
- các mục cấu hình (kiểu, mặc định, phạm vi, mô tả → tooltip);
- hàm chạy: nhận tham số + cấu hình đã ghép + tài khoản của người chạy + log / pause / stop / hỏi_người_dùng.

Web tự sinh menu, form, trang cấu hình, quyền. Thêm task mới chủ yếu viết phần xử lý. Màn hình đặc biệt (xếp lịch kéo thả,
sửa cấu hình chấm) làm riêng như phần bổ sung của task đó.

---

## 7. Danh sách task và việc cần làm để chạy trên web

| Task | Loại | Dịch vụ | Cần người | Việc phải sửa |
|---|---|---|---|---|
| 1. Kiểm tra hạn cert EJBCA | Báo cáo | EJBCA | .p12 | **Đổi Selenium → Playwright + nạp .p12** (bỏ bấm Enter vào hộp chọn cert của Windows) |
| Gia hạn cert | Báo cáo | EJBCA | .p12, file đầu vào | Như trên + tải file lên |
| Xuất cert VPN | Báo cáo | — | tải .p12 lên | Tải file lên, trả file về |
| 2. Báo cáo ngày | Báo cáo | CCS, Vala, MySQL, Google | OTP Vala (lần đầu) | Gắn tài khoản người chạy, hộp OTP |
| 2.1 Số liệu Thứ 7 | Báo cáo | CCS, MySQL, Google Sheets | — | Kiểm chứng chạy ẩn (gõ phím trong trình duyệt, cần profile Google hệ thống) |
| 2.2 Tỷ lệ đáp ứng | Báo cáo | MySQL, CCS | — | Ít |
| 2.3 Xếp lịch | Báo cáo + màn hình riêng | CCS, MySQL | — | **Làm lại giao diện xếp lịch trên web** (lớn) |
| 3. Thống kê lỗi | Báo cáo | Google / file | — | Ít |
| 4. KPI tháng | Báo cáo | Vala | OTP | **Đổi Selenium → Playwright** |
| 5. Hậu kiểm ICD | Báo cáo | CCS, AI | — | Ít |
| 6. Chuyển việc Work 59 | Liên tục | CCS | — | 1 lượt / nhóm |
| 7 / 7.1 Rà soát log & NKXL | Báo cáo | Tổng đài, CCS, AI | — (7.1: tải file ghi âm) | Chọn cấu hình chấm; tải file lên cho 7.1. Sửa cấu hình chấm + Lịch sử chấm: màn hình riêng |
| 8. Tiếp nhận chat Vala | Liên tục | Vala, CCS | OTP | 1 lượt / nhóm |
| Mail AI (project riêng) | Liên tục | CCS, AI | — | [Để sau] gộp trạng thái / điều khiển vào web |

---

## 8. Kế hoạch các đợt

- **Đợt 1 — Nền tảng + chạy các task dễ:** máy chủ web, HTTPS, đăng nhập bằng tài khoản Bkav, quản trị người dùng / nhóm /
  quyền, giao diện 2 phần, bộ chạy lượt (tiến trình riêng, Chạy / Tạm dừng / Dừng hẳn, log trực tiếp, xếp hàng, ngắt khi
  treo), hộp yêu cầu OTP / tải file, xem ảnh màn hình, tải kết quả, cấu hình 3 phạm vi + nhập từ tool desktop, nhật ký.
  Task: 2, 2.2, 3, 5, 6, 8, 7 (chạy bằng cấu hình chấm có sẵn).
- **Đợt 2 — Chứng thư số + tải file:** Task 1 / Gia hạn / KPI đổi sang Playwright (+ nạp .p12), Xuất cert VPN, 7.1, 2.1
  (kiểm chứng chạy ẩn). Form cấu hình cho các task còn lại.
- **Đợt 3 — Màn hình phức tạp:** sửa cấu hình chấm, lịch sử chấm, xếp lịch.
- **Đợt 4 (tùy chọn):** lịch chạy tự động trên web, gộp Mail AI, thông báo (Vala / email), chuyển sang CSDL máy chủ khi đông người.

Trong suốt quá trình, tool desktop vẫn dùng song song. Lưu ý: không chạy CÙNG LÚC task liên tục (Chuyển việc 59, Task 8)
trên cả desktop lẫn web — sẽ làm trùng việc.

---

## 9. Rủi ro / phải kiểm chứng

1. CCS / Vala: 1 tài khoản nhiều phiên đăng nhập cùng lúc.
2. EJBCA: nạp .p12 vào trình duyệt ẩn thay cho hộp chọn chứng thư.
3. Google Sheets (2.1) chạy ẩn.
4. Tài nguyên máy chủ: mỗi lượt kèm 1 trình duyệt ẩn (~300–500 MB RAM).
5. Bảo mật: mật khẩu Bkav lưu mã hóa trên máy chủ (người quản trị máy chủ về nguyên tắc giải mã được); chứng chỉ HTTPS nội bộ.

---

## 10. Câu hỏi còn mở

Không còn (đã chốt 17/10: quản trị xem / dừng mọi lượt; .p12 EJBCA dùng chung cấp Nhóm, tải lên khi web yêu cầu; cổng 8443).
