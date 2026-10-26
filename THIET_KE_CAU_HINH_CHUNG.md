# THIẾT KẾ – Cấu hình chung & liên kết giữa các task (PPC Web)

> Bản đề xuất 23/10/2026 – **anh HuyLV duyệt 23/10** (gộp 1 bảng Nhân sự; thứ tự A → B → C; mọi mục phải có tooltip 'dùng cho task nào, liên kết ra sao').
> **Đợt A: ĐÃ CODE 23/10** (chưa chạy trên server thật) – trang /common-config, tab Ngày lễ & mục tiêu, Work 59, Chứng thư số, Liên kết; tự chuyển dữ liệu cũ khi khởi động. Giờ các ca không xếp trên CCS VẪN ở task Kiểm tra tỷ lệ (chỉ task đó dùng).
> Nguyên tắc: **cái gì nhiều task dùng → để 1 chỗ chung, sửa 1 lần**; cái gì chỉ 1 task dùng → để ngay trong task đó.
> **Không bao giờ phải vào task A để cấu hình cho task B.**

## 1. Hiện trạng (rà soát 23/10)

| Dữ liệu | Đang nằm ở | Task khác cũng dùng | Vấn đề |
|---|---|---|---|
| Danh bạ SML (acc, tên, SML, tick hàng đợi 6801/6803) | Kiểm tra tỷ lệ → Danh bạ SML | Báo cáo ngày (trực tối), Xếp lịch (số liệu lễ), **tự động trực cuối tuần (mới)** | phải vào task Kiểm tra tỷ lệ để sửa |
| NV + nhóm việc (Nghe / Gọi / Chat / Mail), Chẵn / Lẻ, phụ trách | Xếp lịch → NV & ca trực | Số liệu Thứ 7 (NV Nghe / Gọi), **tự động trực cuối tuần** | trùng người với Danh bạ SML |
| Danh sách acc Work 59 | Work 59 → Cấu hình | Báo cáo ngày, Số liệu Thứ 7, Xếp lịch | phải vào task Work 59 |
| Acc trực đêm / acc ca ngày (bàn giao 59) | Báo cáo ngày → Cấu hình | **tự động trực cuối tuần** (chuyển việc 59 sáng Thứ 2) | |
| NV hậu kiểm | Hậu kiểm → Cấu hình | – | lại 1 danh sách người nữa |
| Ngày lễ | Kiểm tra tỷ lệ → Ngày lễ | Báo cáo ngày, Xếp lịch, **⏰ hẹn giờ (bỏ qua ngày lễ)** | phải vào task Kiểm tra tỷ lệ |
| Ngưỡng tỷ lệ đạt 95% | Kiểm tra tỷ lệ → Nâng cao | Báo cáo ngày, Thứ 7, KPI, Xếp lịch, **tự gọi kiểm tra** | như trên |
| Giờ ca, giờ SQL theo loại ngày | Kiểm tra tỷ lệ → Giờ ca & SQL | Báo cáo ngày (tỷ lệ SQL) | |
| Chứng thư đăng nhập EJBCA + mật khẩu cert | đặt ở task cert nào cũng được | 3 task cert | không rõ đặt ở đâu |
| MySQL, khóa AI | Quản trị → Cấu hình hệ thống (+ Số liệu Thứ 7 cho đè) | nhiều task | ổn |
| Người nhận Vala | riêng từng task | – | ổn (mỗi báo cáo gửi người khác nhau) |
| **Mới:** đăng nhập trang tổng đài, máy chủ voipca / voipcg, hàng đợi 6801 / 6803, SML nghe ngày thường | chưa có | Xếp lịch (tự động cuối tuần), sau này có thể Kiểm tra tỷ lệ | |
| **Mới:** acc đã mở Work 59 cuối tuần | chưa có | Xếp lịch ghi → Báo cáo ngày đọc sáng Thứ 2 | liên kết giữa 2 task |

## 2. Đề xuất: 3 tầng cấu hình

### Tầng 1 – Hệ thống (chỉ quản trị) – *Quản trị → Cấu hình hệ thống* (đã có, bổ sung)
AI (khóa, model) · MySQL tổng đài · **Máy chủ** (thêm): danh sách CCS, rps, EJBCA, **voipca / voipcg** · máy chủ web (số lượt chạy, OTP...).

### Tầng 2 – **⚙ Cấu hình chung của nhóm** (MỚI – 1 trang riêng trên menu, quản trị + người có quyền "Sửa cấu hình nhóm")
Mỗi nhóm (Phòng 1, Kinh doanh...) 1 bộ. Các tab:

| Tab | Nội dung | Task dùng |
|---|---|---|
| **1. Nhân sự** | **1 bảng người duy nhất**: Acc · Họ tên · SML · Phòng (mình / khác) · Nhóm việc (Nghe / Gọi / Chat / Mail) · Hàng đợi (6801 / 6803) · Hành chính T2-6 · Trong Work 59 · Hậu kiểm. Lọc, tìm, thêm từ CCS / tổng đài | Kiểm tra tỷ lệ, Xếp lịch, Báo cáo ngày, Thứ 7, Work 59, Hậu kiểm, tự động cuối tuần |
| **2. Ngày lễ & mục tiêu** | Ngày lễ · Ngưỡng tỷ lệ đạt · Giờ ca không xếp trên CCS · Giờ SQL theo loại ngày + trực tối | Mọi báo cáo tỷ lệ, ⏰ hẹn giờ, Xếp lịch |
| **3. Work 59** | Acc trực đêm (ngắt 0% buổi sáng) · Acc ca ngày (nhận hồ sơ còn lại) · cấu hình phân chia buổi tối (nguồn / đích, chu kỳ) | Work 59, Báo cáo ngày, tự động cuối tuần |
| **4. Tổng đài** | Tài khoản trang admin tổng đài (mã hóa) · hàng đợi chính / tràn (6801 / 6803) · **SML nghe ngày thường** cho từng hàng đợi (nút "Lấy từ tổng đài hiện tại") | tự động cuối tuần, (sau này) Kiểm tra tỷ lệ |
| **5. Chứng thư số** | Chứng thư đăng nhập EJBCA (.p12) + mật khẩu · mật khẩu chung cert | 3 task cert |
| **6. Liên kết & trạng thái** (chỉ xem) | Các dữ liệu task này ghi cho task kia dùng: "acc đang mở Work 59 cuối tuần: …(Xếp lịch ghi 25/10 12:30, Báo cáo ngày sẽ ngắt sáng Thứ 2)", lịch Thứ 7 đã chốt, lần cấu hình tổng đài gần nhất (đã thêm / gỡ gì) | để anh biết tool đang "nhớ" gì giữa các task |

### Tầng 3 – Riêng từng task – tab *Cấu hình* của task (chỉ còn phần đặc thù)

| Task | Còn lại trong task |
|---|---|
| Báo cáo đầu ngày | Gửi Vala (người nhận) |
| Số liệu HTKH Thứ 7 | Google Sheets (link, tab) · Gửi Vala |
| Kiểm tra tỷ lệ đáp ứng | Giải lao từng NV · tham số phân tích (trôi, gom mốc, so tải...) · SML lạ · Gửi Vala |
| Xếp lịch | Ca trực (dòng CCS, số người), Chẵn / Lẻ, phụ trách, mốc luân phiên, đổi lịch, nghỉ phép, lễ · **Tự động trực cuối tuần**: bật / tắt từng bước (tổng đài, ca chiều CCS, Work 59), chế độ Thêm / Ghi đè, chạy trước giờ ca (30 phút), chạy thử · Gửi Vala |
| KPI · Thống kê lỗi · Tiếp nhận chat Vala · Rà soát log / Đánh giá log | như hiện nay |

**Trong tab Cấu hình của mỗi task**, phía trên có ô **"Đang dùng cấu hình chung"** liệt kê ngắn gọn (vd "Nhân sự: 16 NV · Ngày lễ: 18 ngày · Ngưỡng 95% · Work 59: 1 trực đêm / 4 ca ngày") kèm nút **"✏ Sửa ở Cấu hình chung → tab …"** – thấy ngay task đang lấy gì, sửa ở đâu.

## 3. Liên kết giữa các task (sau khi làm)

```
Cấu hình chung (Nhân sự, Ngày lễ, Work 59, Tổng đài) ──► mọi task đọc
Xếp lịch (lịch Thứ 7 / CN đã chốt + phân việc)
   ├─► Số liệu HTKH Thứ 7 (NV Nghe / Gọi)
   └─► Tự động trực cuối tuần ──► ghi "acc đã mở Work 59" ──► Báo cáo đầu ngày (Thứ 2 ngắt + chuyển việc)
Báo cáo đầu ngày / Số liệu Thứ 7 ── tỷ lệ < ngưỡng ──► Kiểm tra tỷ lệ đáp ứng (tự gọi)
```

## 4. Chuyển đổi dữ liệu (không mất gì)
- Lần đầu mở bản mới: tool **tự gộp** Danh bạ SML + NV Xếp lịch + acc Work 59 + NV hậu kiểm thành bảng Nhân sự (khớp theo acc), chuyển ngày lễ / ngưỡng / giờ ca / Work 59 / cert sang Cấu hình chung. Có **bản xem trước** những gì sẽ gộp + **phiên bản cấu hình** để quay lại.
- Task chưa đổi xong vẫn đọc được (tool giữ khóa cũ trong thời gian chuyển).
- Cấu hình chấm (Rà soát log) giữ kho NV riêng theo từng bộ chấm (chấm cả phòng khác) – thêm nút "lấy NV từ Nhân sự".

## 5. Thứ tự làm đề xuất
1. **Đợt A:** trang ⚙ Cấu hình chung (tab 2 Ngày lễ & mục tiêu, 3 Work 59, 5 Chứng thư số, 6 Liên kết) + ô "Đang dùng cấu hình chung" trong các task + chuyển đổi dữ liệu.
2. **Đợt B:** tab 1 **Nhân sự** gộp 1 bảng (phần lớn nhất) + các task đọc từ đây.
3. **Đợt C:** tab 4 **Tổng đài** + **tự động trực cuối tuần** trong Xếp lịch (cần code click tổng đài) + liên kết Work 59 sang Báo cáo ngày.


## 6. Quy tắc liên kết giữa các mục cấu hình (anh HuyLV yêu cầu 23/10)
- Mục A lấy dữ liệu từ mục B → ở A luôn có **nút / link "↗ … B"** dẫn thẳng tới đúng tab / đúng nhóm của B để xem / sửa.
- **Bấm thường = chuyển sang B; Ctrl + chuột trái (hoặc chuột giữa) = mở B ở tab mới** → dùng thẻ link thật (`<a href>`), không dùng nút JS.
- Tooltip của link ghi "Mở … (Ctrl + bấm = mở tab mới)". Link mang theo `group_id` để mở đúng nhóm.
- Đã áp dụng (Đợt A): chip "Dùng cho" → tab Cấu hình của task; tab trên trang Cấu hình chung; ô "Đang dùng cấu hình chung" → "↗ Sửa ở Cấu hình chung"; ghi chú trong Kiểm tra tỷ lệ.

## 7. Đợt B – bảng Nhân sự (duyệt 23/10)
Cột: Acc · Họ tên · SML · Phòng (Phòng 1 / Phòng 2 / khác) · Hàng đợi 6801 / 6803 · Hành chính T2-6 · Nhóm việc (Nghe / Gọi / Chat / Mail) ·
Work 59 · Hậu kiểm · (đề xuất) Đang làm / Đã nghỉ. Chẵn / Lẻ + phụ trách GIỮ ở Xếp lịch (chỉ Xếp lịch dùng) – tab NV Xếp lịch lấy người
từ Nhân sự + link "↗ Sửa ở Nhân sự". Cấu hình chấm giữ NV riêng + nút "Lấy NV từ Nhân sự". Lần đầu: gộp tự động + bảng xem trước.

> **Đợt B: ĐÃ CODE 23/10** (chưa chạy trên server thật): khóa `staff_master` ở tầng chung; `apply_staff` dựng lại tldu_staff (chỉ người có SML), work59_all_accs, hau_kiem_staff, roster_cfg.staff (giữ Chẵn/Lẻ) mỗi lần đọc cấu hình; trạng thái Đang làm / Nghỉ dài ngày (từ–đến) / Đã nghỉ việc. Còn: nút 'Lấy NV từ Nhân sự' trong Cấu hình chấm.
