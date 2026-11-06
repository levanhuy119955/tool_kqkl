# THIẾT KẾ – Tự động cấu hình trực Thứ 7 / Chủ nhật (task Xếp lịch trực Phòng 1)

> Ghi nhận 23/10/2026 theo mô tả của anh HuyLV. **ĐÃ CODE 23/10 (Đợt C)** – task `cau_hinh_truc`, `pbx.py`, `duty_auto.py`, tab Tổng đài; mặc định CHẠY THỬ; đã thử trên trang tổng đài giả + bản sao CSDL, chưa chạy với tổng đài thật.
> Chạy trên PPC Web (bộ hẹn giờ ⏰), dựa vào lịch Thứ 7 / Chủ nhật đã **✔ Chốt** trong task Xếp lịch.

## 1. Việc anh đang làm tay
1. **Thứ 5:** xếp lịch Thứ 7 + Chủ nhật → ✔ Chốt lịch → Nhập lên CCS (tool đã có).
2. **Trước giờ ca Thứ 7 / Chủ nhật:** xem trong lịch đã chốt ai được phân **Nghe** → vào 2 server tổng đài thêm SML vào hàng đợi.
3. **NV sáng Gọi, chiều Nghe:** vào CCS thêm vào **ca Chiều thứ 7 (13h-17h)** + cấu hình SML nghe trước giờ làm buổi chiều.
4. **Ca chiều:** NV nhóm **Nghe** làm ca đó → **mở nhận việc Work 59** để tiếp nhận hồ sơ (Chat / Mail thì KHÔNG mở).
5. **Sáng Thứ 2:** đưa hàng đợi về cấu hình ngày thường (hành chính).

## 2. Tool sẽ tự làm

| Thời điểm | Việc |
|---|---|
| **Trước giờ bắt đầu ca 30 phút** – buổi Sáng và buổi Chiều, **cả Thứ 7 và Chủ nhật** (giờ ca lấy từ cấu hình ca của Xếp lịch) | **Tổng đài:** người được phân **Nghe** buổi đó → thêm SML vào **6801 + 6803** trên **voipca + voipcg** (4 hàng đợi). Người **Phòng 1** đang có trong hàng đợi nhưng buổi đó **không Nghe** (Gọi / Chat / Mail / không làm) → **gỡ ra**. **Tuyệt đối không đụng SML của phòng khác** (6803 có SML Phòng 2) – chỉ gỡ SML của NV Phòng 1 có trong danh sách NV Xếp lịch |
| Trước giờ ca **Chiều** 30 phút | **CCS:** người làm buổi sáng (ca Gọi) mà chiều Nghe → thêm vào dòng **ca Chiều thứ 7 (13h-17h)** (KHÔNG làm lúc Nhập lịch hôm Thứ 5) |
| Trước giờ ca **Chiều** | **Work 59:** người Nghe ca chiều → **mở nhận việc** (Phân công làm việc). Buổi sáng chỉ nghe máy, KHÔNG mở nhận việc. Chat / Mail không mở |
| **Sáng Thứ 2** | **Tổng đài:** trả 4 hàng đợi về **danh sách SML nghe ngày thường** (mục cấu hình riêng – mục 3) |
| **Sáng Thứ 2** – trong lượt **Báo cáo đầu ngày** | **Work 59:** những acc đã được mở nhận việc 59 cuối tuần (tool ghi lại khi mở) → **ngắt về 0%** + **chuyển hồ sơ 59 còn lại** của họ cho các acc ca ngày đã cấu hình (như bước Bàn giao Work 59 với acc trực đêm). Xong thì xóa danh sách ghi lại |

- **Chế độ:** mặc định **Thêm** (giữ người khác đang có trong hàng đợi, vd SML Phòng 2 ở 6803); có nút / tùy chọn **Ghi đè** (thay toàn bộ danh sách hàng đợi bằng người Nghe của buổi) để dùng khi cần.
- **Lỗi:** tự chạy lại (vd 3 lần, cách 5 phút – vẫn phải xong trước giờ ca) + 🔔 báo quản trị cấu hình lịch, kèm ảnh lỗi.
- **An toàn:** trước khi sửa, lưu lại danh sách SML hiện tại của từng hàng đợi (file kết quả của lượt) để khôi phục tay khi cần;
  có **chạy thử** (chỉ liệt kê sẽ thêm / gỡ gì, không bấm lưu) để duyệt lần đầu.
- **Kết quả:** 🔔 + (tùy chọn) gửi Vala theo form "Gửi Vala" dùng chung: "Đã cấu hình nghe T7 25/10 buổi Sáng: thêm …, gỡ …".
- **Điều kiện:** lịch Thứ 7 / CN **chưa chốt** → không làm gì, 🔔 nhắc chốt lịch.

## 3. Danh sách SML nghe ngày thường (khôi phục sáng Thứ 2)
Không dùng chung tab "Lịch trực → hành chính (2-6)" của Kiểm tra tỷ lệ đáp ứng (bên đó không gồm NV trực ca 12h-20h59
và dùng cho mục đích khác) → **tạo mục cấu hình riêng trong Xếp lịch**: "Hàng đợi ngày thường" – danh sách SML cho từng
hàng đợi 6801 / 6803 (giống nhau trên 2 server), có nút **"Lấy từ tổng đài hiện tại"** để chụp nhanh cấu hình đang chạy.

## 4. Nguồn dữ liệu
- Người Nghe / Gọi / Chat / Mail từng buổi: **bảng phân việc** của lịch đã chốt (`staff_by_session` – cùng nguồn với cột NV Nghe / NV Gọi của Số liệu Thứ 7).
- SML của từng người: **Danh bạ SML** (cấu hình Kiểm tra tỷ lệ đáp ứng).
- Giờ ca: cấu hình ca của Xếp lịch (tab NV & ca trực).
- Trang tổng đài: `https://voipca.bkav.com/admin/config.php?display=queues&extdisplay=6801` (6803 tương tự), `https://voipcg.bkav.com/...`.

## 5. Còn chờ / cần chốt
- [ ] **Code click** cấu hình hàng đợi trên tổng đài: đăng nhập, mở hàng đợi, thêm / gỡ 1 SML, lưu + Apply Config (voipca; voipcg nếu khác).
- [ ] Đăng nhập tổng đài bằng tài khoản nào (acc riêng của trang admin tổng đài?) → lưu dạng bí mật mã hóa trong cấu hình nhóm.
- [x] Chỉ gỡ SML NV Phòng 1 (23/10). Ngắt Work 59: sáng Thứ 2 qua Báo cáo đầu ngày (23/10). Thêm ca Chiều CCS: trước ca chiều 30 phút (23/10).

## 6. Bổ sung 23/10 (sau code click tổng đài)

### 6.1 Trang tổng đài (FreePBX) – theo code click
- 2 server `voipca.bkav.com`, `voipcg.bkav.com`, **cùng 1 tài khoản** quản trị (lưu mã hóa ở ⚙ Cấu hình chung → Tổng đài;
  **không ghi mật khẩu vào code / tài liệu**).
- Đăng nhập: `/admin/config.php` → `#login_admin` → username / password → Continue.
- **Hàng đợi:** Applications → Queues → link `6801:1854-nhanh-…` (tràn: `6803:1854-nhanh-2-tran`) → ô danh sách thành viên,
  mỗi dòng 1 SML (gõ `7601` là đủ, Submit xong tổng đài tự đổi thành `7601,0`) → **Submit Changes** → **Apply Config**.
- **Giờ tổng đài:** Applications → Time Groups → **`1854-082018 <213>`** (`display=timegroups&extdisplay=213`) → các dòng
  [giờ bắt đầu – giờ kết thúc] × [thứ bắt đầu – thứ kết thúc], ô chọn `times[<id>][hour_start|minute_start|hour_finish|minute_finish]`
  → **Submit** → **Apply Config**. Hiện có: T2→… 07:30–20:59 · Thứ 7 07:30–19:59 · 1 dòng 08:00–19:59 (Chủ nhật?).
- Hàng đợi Phòng 2: **6805** (chính), **6901** (`:1854-nhanh-1-2`). **Bây giờ KHÔNG đụng**; sau này thêm nhóm Phòng 2 chạy tương tự.

### 6.2 Tự cấu hình giờ tổng đài (Time Groups) theo lịch trực CCS
- Tool đọc **lịch trực CCS của ngày** đó: có ca trực **kéo dài hơn giờ tổng đài bình thường** của thứ đó (vd ca 21h–24h ngày thường,
  Thứ 7 sau 19:59) → sửa dòng Time Group của thứ đó cho phủ tới giờ hết ca kéo dài. **Sang ngày hôm sau trả lại như cũ.**
- ~~Ca kéo dài chỉ có NV Phòng 2 → không xử lý~~ → **Sửa 23/10:** ca kéo dài chỉ có NV **Phòng 2** (Phòng 1 không có ai) → tool **vẫn sửa giờ tổng đài** + **thêm SML NV Phòng 2 vào 6801 + 6803** (sau này Phòng 2 cũng dùng web). Hôm sau trả lại cả 2.
- Ngày hôm sau khi chạy: kiểm tra lịch trực; nếu ca kéo dài **không có NV của cả 2 phòng** → chỉnh Time Group về như cũ.
- Sau này có cấu hình nhóm Phòng 2 thì áp dụng luôn cho Phòng 2.

### 6.3 Hai phòng nghe chung 2 server
- Ngày Phòng 2 xếp NV trực ca kéo dài (vd 21h–24h) trên CCS mà **Phòng 1 không có ai** → tool thêm **SML của NV Phòng 2 đó vào
  6801 + 6803** (hàng đợi Phòng 1) để nghe cho cả 2 bên.

### 6.4 Chốt 23/10
- **Giờ chạy:** nới giờ tổng đài + thêm SML (cả Phòng 2) **trước giờ bắt đầu ca kéo dài 30 phút** (ca 21h → 20:30); **trả lại như cũ
  07:00 sáng hôm sau** (trước giờ mở tổng đài) – theo đề xuất, anh chưa phản đối.
- **Dòng giờ dùng chung nhiều ngày:** cách nào cũng được, miễn hôm sau kiểm tra **không có lịch kéo dài thì cấu hình lại như bình thường**
  → chọn: sửa thẳng dòng của thứ đó, sáng hôm sau trả lại theo "giờ tổng đài bình thường" đã lưu.
- **Giờ tổng đài bình thường + SML nghe ngày thường:** lưu ở ⚙ Cấu hình chung → tab **Tổng đài**, nút **"Lấy từ tổng đài hiện tại"**.
- **Làm giống nhau trên cả 2 server** voipca + voipcg.

## 7. Chốt 26/10 – đợt cải tiến sau khi chạy thử

### 7.1 Apply Config phải chờ xong
- Bấm Apply Config → chờ hộp **"Reloading"** hiện rồi **tắt** (tối đa **60 giây**) → tải lại trang, nút đỏ Apply Config **không còn** = xong.
- Không đạt → bấm lại 1 lần; vẫn không đạt → lượt **Lỗi** + 🔔 "voipca chưa Apply Config – vào bấm tay", **vẫn làm tiếp server còn lại**.
- Chỉ đóng trình duyệt sau khi đã xác nhận.

### 7.2 Ca 4 Thứ 2–6 (12h–21h)
- Người Ca 4 lấy từ **lịch trực CCS** hôm đó (chuẩn nhất), **đối chiếu lịch đã chốt** ở Xếp lịch: lệch → làm theo CCS + ⚠ ghi log / 🔔.
- Thường đã có sẵn trong hàng đợi → **trước ca 30'** kiểm tra 6801 / 6803 trên 2 server; thiếu thì **thêm** (chế độ Thêm, không gỡ ai).
- Người tool thêm mà không có trong "SML nghe ngày thường" → sáng hôm sau lượt trả về bình thường tự gỡ.

### 7.3 Đồng bộ ngay với lịch đã chốt
- Bỏ kiểu "chụp kế hoạch 1 lần lúc 06:45".
- Bấm ✔ Chốt / chốt lại ở Xếp lịch → tính lại ngay các mốc **chưa tới giờ của hôm nay** + **các ngày sắp tới**; ngày đã qua / mốc đã chạy giữ nguyên.
- Ngay trước khi chạy 1 mốc: đọc lại lịch đã chốt + CCS lần nữa (đổi phút chót vẫn đúng).
- Thứ 7 / CN chưa có lịch đã chốt: không đụng hàng đợi buổi Sáng / Chiều, ca kéo dài vẫn xử lý theo CCS; nhắc chốt từ trước (7.5).

### 7.4 Tab "📅 Hôm nay & sắp tới" (thay tab Liên kết & trạng thái của Cấu hình chung)
- Đặt trong task Tự động cấu hình trực. Đầu trang: ngày, Chạy thử bật/tắt, lịch đã chốt lúc nào.
- Mỗi mốc 1 dòng: giờ · trạng thái (⏳ sắp chạy / ▶ đang chạy / ✔ xong / ⚠ cảnh báo / ✖ lỗi / ⏭ bỏ qua) · tóm tắt kết quả
  (vd "+5 −2 SML · 2 server ✔ Apply") · link log · nút chạy ngay.
- Rà soát: chỉ hiện dòng khi có người sửa tay; còn lại gộp "N lượt rà soát – không ai sửa tay".
- Thu gọn: 7 ngày tới · đang chờ trả lại · acc Work 59 đang mở cuối tuần · liên kết với task khác.
- Tab Hẹn giờ của các task khác: thêm dòng "Hôm nay" (giờ chạy, trạng thái, kết quả lượt gần nhất).

### 7.5 Thêm
1. **Báo trước:** ~16:00 Thứ 6 chạy thử kế hoạch Thứ 7 / CN, gửi Vala tóm tắt (thêm / gỡ ai). Lịch chưa chốt → nhắc từ Thứ 5 / Thứ 6.
2. **Kiểm tra sau mỗi việc:** ~5' sau mỗi mốc đọc lại hàng đợi 2 server, khác kế hoạch → 🔔 ngay.
3. **Chạy thật từng phần:** thay 1 ô Chạy thử bằng bật thật riêng: hàng đợi / nới giờ tổng đài / CCS ca chiều / Work 59.

### 7.6 Bỏ trang Cấu hình chung (cách 2 – dữ liệu không lệch)
- Mỗi mục vẫn **lưu 1 chỗ**, nhưng hiện + sửa ngay trong tab Cấu hình của từng task dùng nó (chỉ phần task đó cần),
  kèm dòng "🔗 Dùng chung với: … – sửa ở đây là đổi cho cả các task đó".
- Mục chỉ 1 task dùng → về hẳn task đó: Tổng đài → Tự động cấu hình trực; acc trực đêm / ca ngày → Báo cáo đầu ngày;
  phân chia hồ sơ buổi tối → Chuyển việc 59; Chứng thư số → 3 task chứng thư.
- **Quyền sửa:** ai có quyền sửa cấu hình task đó thì sửa được phần dùng chung hiện trong task (không chỉ admin).

### 7.7 Danh sách "ai nghe hàng đợi" – TÁCH RIÊNG 2 task (chốt 26/10, thay phương án gộp)
- **Tự động cấu hình trực:** bảng "SML nghe ngày thường" 6801 / 6803 lấy bằng nút "Lấy từ tổng đài hiện tại" (đúng từng SML
  trên tổng đài, dùng để trả về bình thường). Nằm ở tab Cấu hình của task này; hiện tên / phòng / lúc lấy.
  Thứ tự: giữ thứ tự đang có trên tổng đài, người thêm vào xếp cuối (thứ tự không quá quan trọng).
- **Kiểm tra tỷ lệ:** cột "Nghe hàng đợi 6801 / 6803" chuyển từ Nhân sự về tab Cấu hình của task này – chỉ tick người
  NGHE CHÍNH, dùng để giải trình; không ảnh hưởng tổng đài.
- **Nhân sự** bỏ cột hàng đợi. Lý do: 26/10 phát hiện 14 NV Phòng 2 tick 6803 trong Nhân sự nhưng không có trên tổng đài
  (thực tế chỉ một số người Phòng 2 nghe chính) – dữ liệu cũ giữ nguyên, anh tự bỏ tick ở Kiểm tra tỷ lệ.

### 7.8 Đã code 26/10 (4 đợt) – thử trên tổng đài giả + máy chủ thử (bản sao CSDL), CHƯA thử tổng đài thật
- Đợt 1: pbx.apply_config chờ 'Reloading' (APPLY_TIMEOUT 60s, bấm lại 1 lần, server lỗi -> làm tiếp, cuối lượt Lỗi);
  kiểm tra lại ~5' sau mỗi việc chạy thật (mốc ver:, action verify, _quiet – có vấn đề thì 🔔); chạy thật từng phần
  duty_real_queues / timegroup / ccs / w59 (chưa lưu -> theo ô Chạy thử cũ duty_dry_run).
- Đợt 2: ✔ Chốt lịch -> resync_sessions (hôm nay chỉ mốc chưa tới giờ); Ca 4 Thứ 2-6 (action shift, duty_wd_ca4);
  báo trước Thứ 5 (nhắc nếu chưa chốt) / Thứ 6 (Vala kế hoạch) lúc duty_preview_time (16:00), người nhận duty_vala_recipients.
- Đợt 3: tab 📅 Hôm nay & sắp tới (mặc định khi mở task; web/duty_view.py + static/duty_today.js), dòng "Hôm nay" ở ⏰ Hẹn giờ.
- Đợt 4: bỏ trang ⚙ Cấu hình chung (link cũ tự chuyển), phần dùng chung cuối tab Cấu hình từng task (sửa = quyền Sửa cấu hình
  task đó, chỉ lưu mục task đó dùng); 'ai nghe chính hàng đợi' của Kiểm tra tỷ lệ = tldu_listen_queues (chép từ Nhân sự lúc
  khởi động lần đầu), Nhân sự bỏ cột hàng đợi.

### 7.9 Gộp "Các bước" + "Chạy thật từng phần" (chốt 26/10)
- Tab Cấu hình chỉ còn 1 nhóm "Việc tool làm": mỗi mục 1 ô chọn Tắt (tự làm tay) / Chạy thử (chỉ ghi log) / Chạy thật,
  tên mục ghi rõ ngày / ca áp dụng: 1 hàng đợi Sáng/Chiều (CHỈ T7, CN) · 1a cách đổi Thêm / Ghi đè · 2 CCS ca Chiều (CHỈ
  chiều T7, CN) · 3 Work 59 (CHỈ chiều T7, CN) · 4 ca tối nới giờ + SML (MỌI ngày có ca tối) · 5 trả lại (MỌI sáng) ·
  6 Ca 4 (CHỈ T2–T6). Khóa duty_step_ss|ccs|w59|ext|restore|ca4.
- Cấu hình cũ (duty_queues… + duty_real_…) tự chuyển lúc khởi động (migrate_steps); mục 5 thành Chạy thật nếu trước đó có
  phần nào chạy thật. Có mục Chạy thật mà mục 5 không Chạy thật -> log cảnh báo. Bấm tay 1 mục đang Tắt -> chỉ chạy thử.
- Thêm mục 4a (duty_step_ext59, mặc định Chạy thử): ca tối mở nhận việc Work 59 100% cho người trực PHÒNG 1 (Phòng 2 không),
  cùng lượt với mục 4 (bước 3/3, sau phần tổng đài; lỗi CCS chỉ báo, không hỏng phần tổng đài). Ghi vào w59_opened (trừ acc
  ca ngày) -> sáng hôm sau Báo cáo đầu ngày (08:00 T2–T7) ngắt 0% + chia hồ sơ cho acc ca ngày; ca tối Thứ 7 -> Thứ 2 xử lý.

### 7.10 Tách mốc Ca 4 khỏi ca Chiều + quy tắc Work 59 khi có Gọi đi (chốt 27/10)
- Thứ 7 / CN: 3 mốc riêng, mỗi mốc trước giờ ca N phút: Sáng (7h30) · Ca 4 (12h) · Chiều (13h). Trước đây Ca 4 gộp vào
  Chiều -> mốc Chiều chạy 11:30, gỡ người ca Sáng (vd ThanhTTb) + thêm ca chiều CCS + mở Work 59 khi ca Sáng còn làm.
- Mốc Ca 4: CHỈ THÊM người Nghe Ca 4 (kể cả chế độ Ghi đè), mở Work 59 cho người Nghe Ca 4 Phòng 1.
- Mốc Chiều: gỡ NV Phòng 1 ca Chiều không Nghe, hàng đợi giữ người Nghe Ca 4, thêm ca chiều CCS, mở Work 59 người Nghe ca Chiều.
- Work 59: buổi chiều hôm đó (ca Chiều + Ca 4) có người được phân Gọi đi -> KHÔNG mở cho nhóm Nghe; không ai Gọi đi mới mở.

### 7.11 Mốc "Sau ca Chiều" + chỉ còn 1 người trực (chốt 27/10)
- Ca Chiều hết (17h) thì người Gọi đi ca Chiều cũng hết ca, chỉ còn Ca 4 (12h-20h) -> mốc mới "Sau ca Chiều" trước giờ hết
  ca Chiều N phút (vd 16:30): mở Work 59 cho người Nghe Ca 4 (Phòng 1). Hàng đợi chỉ thêm, không gỡ ai.
  Không tạo mốc khi: buổi chiều không ai Gọi đi (đã mở từ mốc Ca 4) · Ca 4 còn người Gọi đi (trừ khi Ca 4 chỉ 1 người).
- Nguyên tắc: lúc nào chỉ còn 1 người trực thì người đó vừa Nghe vừa nhận Work 59, kể cả được phân Gọi đi.
  Áp dụng: sau ca Chiều Ca 4 chỉ 1 người; ngày không có ca Chiều mà Ca 4 chỉ 1 người (mốc Ca 4).
  Ca tối kéo dài: mục 4 + 4a đã thêm SML + mở Work 59 cho mọi người Phòng 1 trực ca tối.
- Ca tối: acc trên lịch CCS chưa có trong Nhân sự -> log + 🔔 báo "chưa có trong Nhân sự" (trước đây bỏ qua im lặng).

### 7.12 Ngày lễ tự động (chốt 27/10)
- Ngày có lịch trực lễ đã ✔ Chốt (Xếp lịch → Lịch trực Lễ), kể cả lễ rơi vào Thứ 7 / CN. Nhóm riêng ở tab Cấu hình "Ngày lễ":
  L1 hàng đợi theo ca lễ · L2 giờ tổng đài theo giờ ca · L3 Work 59 · ô "Ngày Tết: cả 9201/9202". Chưa lưu = Chạy thử.
  Dùng chung: server tổng đài, số phút chạy trước, mục 4 ca kéo dài, mục 5 trả lại buổi sáng.
- Mốc: giờ tổng đài (trước giờ mở N phút) · Ca 3 lễ 8h (thêm Nghe, gỡ NV Phòng 1 không Nghe; Ca 3 không ai Gọi đi ->
  mở Work 59 cả nhóm Nghe Ca 3, có người Gọi đi thì không mở – anh HuyLV chốt 27/10) · Ca 4 lễ 12h (chỉ thêm, Work 59 người Nghe Ca 4) · Sau Ca 3 lễ 17h (Work 59 Ca 4 khi Ca 3 có người Gọi đi).
  Luật Gọi đi tính người Gọi ở Ca 3 + Ca 4 lễ; luật chỉ còn 1 người -> Nghe + Work 59.
- Giờ tổng đài = ca sớm nhất bắt đầu → ca muộn nhất hết − 1 phút (8h + 21h -> 08:00–20:59), sửa dòng nhóm giờ của thứ đó.
- Tết Nguyên đán (âm lịch tháng Chạp / Giêng hoặc tên đợt có "Nguyên đán"): thêm/gỡ SML trên cả 6801, 6803 + hàng đợi Tết.
  Trước lần sửa đầu, tool lưu danh sách đang có của hàng đợi Tết; mục 5 sáng hôm sau trả đúng danh sách đó.
- ✔ Chốt lịch lễ -> tính lại ngay các mốc ngày lễ (như chốt lịch tuần).
- Nhập CCS (lịch tuần + lịch lễ): bỏ qua ngày đã qua, ghi chú trong bảng xem trước.

### 7.13 Ca xếp thêm (loại 'khác') Thứ 7 / CN vào mốc theo giờ bắt đầu (27/10)
- Vd Trực kỹ thuật CN 8h-16h, Ca 3 Thứ 7: bắt đầu trước 12h -> mốc Sáng · 12h -> mốc Ca 4 · từ 13h -> mốc Chiều
  (trước đây không có mốc nào -> người Nghe không được thêm vào hàng đợi). Ca tối kéo dài vẫn theo mục 4.
- Không có ca Chiều mà ca sáng còn làm sau 12h (Trực kỹ thuật CN tới 16h): Ca 4 chưa tính "chỉ còn 1 người"; người Gọi đi
  ca sáng chặn Work 59 tới khi hết ca; hết ca sáng -> mốc "Sau ca Sáng" mở Work 59 người Nghe Ca 4 (1 người: Nghe + 59).

### 7.14 Tính mốc theo THỜI GIAN, không theo loại ngày (anh HuyLV chốt 27/10 – thay 7.10 / 7.11 / 7.13)
- Thứ 7 / CN / ngày lễ (lịch đã chốt): mỗi lúc có ca bắt đầu hoặc hết là 1 mốc (trước N phút), mã 'mHHMM'.
  Giờ ca = dòng ca CCS của ca ở tab Ca trực (không đọc được thì theo tên ca, rồi theo loại ca).
- Tại mốc: ai ĐANG trực + việc được phân. Ca bắt đầu: thêm người Nghe, gỡ NV Phòng 1 của ca đó không Nghe, ca Chiều thêm
  người Nghe lên dòng ca CCS. Work 59: lúc đó không ai đang trực được phân Gọi đi -> mở cho người Nghe Phòng 1 đang trực;
  có người Gọi đi -> chưa mở, tới lúc người Gọi đi hết ca thì mốc đó mở. Chỉ còn 1 người -> Nghe + Work 59.
  Có người Gọi đi vào ca -> NGẮT (0%) Work 59 cả nhóm đang được mở (kể cả người đã hết ca); người Gọi đi hết ca -> mở
  lại. Không ai Gọi đi -> mở cho toàn bộ nhóm Nghe. Acc ca ngày không bị ngắt. Ghi lại w59_opened vẫn giữ -> sáng ngày
  làm việc kế tiếp Báo cáo đầu ngày ngắt + chia hồ sơ. Người được thêm Nghe vì chỉ còn 1 mình (vd đang Gọi đi) -> có
  người khác vào ca thì trả về đúng việc (gỡ khỏi hàng đợi).
  Ca tối (loại evening) chỉ tính "ai đang trực"; hàng đợi / Work 59 ca tối theo mục 4 / 4a.
- Ca không nhập CCS (vd Thứ 7 hành chính sáng 8h-12h) lấy giờ theo TÊN ca (dòng CCS có thể là của ca khác).
- Log mỗi mốc: từng người đang trực (ca, việc được phân) + câu "Quy tắc Work 59" giải thích vì sao mở / ngắt / không mở.
- Test (scratchpad): test_timeline.py (các trường hợp), test_e2e_day.py (Thứ 7 trọn ngày trên tổng đài giả),
  test_e2e_tet.py (ngày Tết: giờ + 4 hàng đợi + trả lại).
- Thứ 2-6: chưa áp dụng (giờ hành chính cả phòng đi làm, lịch trực không có người làm hành chính -> không biết ai Gọi đi).

### 7.15 Work 59 theo ca + sửa lỗi 03/11 (anh HuyLV chốt 03/11 – thay phần Work 59 của 7.14)
- **Mọi ca:** có nhóm Gọi đi đang trực → mở Work 59 cho **nhóm Gọi** (Phòng 1), nhóm Nghe **không** nhận (ai đang mở thì
  ngắt). Không có nhóm Gọi → nhóm Nghe vừa Nghe vừa nhận 59. Chỉ còn 1 người trực → Nghe + 59 (giữ như cũ).
- **Hết ca giữa ngày** → ngắt nhận việc **mới** (0%) ngay ở mốc hết ca. **Ca cuối ngày** (Ca 4 20h, ca tối 24h) không
  ngắt lúc hết ca → sáng hôm sau Báo cáo đầu ngày ngắt.
- Hồ sơ 59 đang giữ: NV phải xử lý hết; tool không chia giữa ngày. Sáng ngày làm việc kế tiếp Báo cáo đầu ngày chia
  hồ sơ của người **không** thuộc acc nhận 59 hằng ngày; acc hằng ngày không ngắt, không chia.
- CCS ca Chiều: mốc ca Chiều đưa **mọi người** của ca Chiều lên dòng CCS (cả Gọi đi bị giữ lại lúc Nhập CCS Thứ 5).
- Giờ tổng đài: FreePBX tạo lại mọi dòng (mã mới) mỗi lần Submit nhóm giờ, 2 server khác mã → tool tìm dòng theo thứ
  áp dụng, không theo mã; không thấy đúng 1 dòng → Lỗi; lưu xong đọc lại kiểm tra (log 505/509 báo 'đã đúng' sai).

### 7.16 Rà soát = đồng bộ Lịch đã chốt ↔ Lịch CCS + rà soát tổng đài (anh HuyLV chốt 03/11 – A + B đã code 03/11, chưa thử thật)
**A. Đồng bộ lịch (mỗi lượt rà soát, mọi ngày từ hôm nay trở đi trong lịch đã chốt / lịch CCS):**

| Ca | Chuẩn | Lệch -> |
|---|---|---|
| Thứ 7: Trực sớm AC 7h30-11h30, Sáng HC, Chiều 13h-17h (ca có phân Nghe/Gọi/Mail/Chat) | Lịch đã chốt | sửa CCS |
| Ngày lễ (lịch trực lễ đã chốt) | Lịch đã chốt | sửa CCS |
| Ca 4 12h-20h, ca tối kéo dài, Thứ 2-6, Chủ nhật | Lịch CCS | sửa lịch đã chốt + lập lại mốc còn lại |

- Sửa CCS: tùy chọn **Chỉ thêm** (CCS thừa người -> chỉ cảnh báo) / **Ghi đè** (gỡ người thừa khỏi CCS). Không đẩy sớm người
  Gọi đi sáng làm cả ngày lên ca Chiều trước mốc ca Chiều.
- Sửa lịch đã chốt: người mới từ CCS phân mặc định **Nghe** + **bôi vàng** "phân việc mặc định – xem lại" ở Lịch đã chốt;
  lưu lịch sử "đồng bộ từ CCS lúc hh:mm: thêm / bớt ai".
- Chỉ người Phòng 1 (Nhân sự); Phòng 2 trên dòng dùng chung không đụng; acc ngoài Nhân sự chỉ báo. Ca không có dòng CCS bỏ qua.
- Có thay đổi -> log + Vala (người nhận như cấu hình hiện tại) + 🔔; lịch đổi -> lập lại các mốc chưa tới giờ (như ✔ Chốt).

**B. Rà soát tổng đài (giữ + thêm):** so lần đọc trước ("có người sửa tay") + so **trạng thái đúng theo lịch** lúc đó
("đang lệch so với lịch": hàng đợi, giờ nới / trả); so voipca ↔ voipcg; phát hiện lưu mà chưa Apply Config; ô **Rà soát tổng đài: tự sửa tổng đài cho khớp lịch trực** Bật / Tắt (mặc định Tắt = chỉ báo; chuẩn = lịch
SAU khi đồng bộ ở A; chỉ sửa tổng đài – hàng đợi thiếu thì thêm, thừa chỉ gỡ khi 1a Ghi đè; giờ chưa nới / chưa trả thì sửa –
không bao giờ sửa lịch theo tổng đài); chống báo lặp (báo lần đầu + khi hết lệch); nhắc 'Lấy từ tổng đài hiện tại' khi
tổng đài khác danh sách bình thường kéo dài.
- Code A (03/11): mục 7 duty_step_sync (Tắt / Chạy thử / Chạy thật, mặc định Chạy thử) + 7a duty_sync_ccs_mode
  (Chỉ thêm / Ghi đè); cau_hinh_truc._sync_rosters (đọc 'Lịch làm việc' các tuần có ngày đã chốt trong 21 ngày tới, quy nhãn
  dòng theo xl.norm), duty_auto.roster_sync_diff (thuần logic); lịch hôm nay đổi -> _plan(replan=True) (không trả lại, mốc
  đã qua giữ, mốc ca tối mới đang trong ca chạy bù); rà soát chạy cả ngày không có mốc việc (từ giờ mở tổng đài);
  _work 'auto' -> Xếp lịch bôi vàng (đổi việc / chốt lại thì hết); _sync ghi chú hiện ở khung cảnh báo Xếp lịch.
  Test: tests/test_fix_0311.py mục 6.
- Mục đích (anh HuyLV 03/11): rà soát = người HẬU KIỂM định kỳ giữa Lịch đã chốt, CCS và tổng đài để cập nhật kịp thời lịch
  SẮP TỚI. Ca / lịch ĐÃ QUA -> chỉ ghi log dòng ⚠ (vàng), không đồng bộ, không gửi Vala / 🔔 (tránh báo lặp mỗi lượt).
- Code B (03/11): _expected_now (tổng đài ĐÁNG RA lúc này: mốc T7/CN/lễ đang hiệu lực – Nghe phải có, NV Phòng 1 đang
  trực không Nghe không được có; Ca 4 T2-6 đang trực; ca kéo dài đã tới mốc – SML P1 + P2, giờ tới hết ca; giờ ca lễ),
  _deviations (lệch từng server), so voipca ↔ voipcg, chưa Apply Config (đã có), ô duty_check_autofix (mặc định Tắt;
  Bật -> _autofix: thêm thiếu, gỡ người không Nghe chỉ khi 1a Ghi đè, đặt giờ), chống báo lặp state['alerts'] (báo lệch mới
  + hết lệch; còn lệch chỉ log), nhắc 'Lấy từ tổng đài hiện tại' khi T2-6 khác danh sách bình thường >= 2 ngày.
  Lưu ý: ca kéo dài thêm SML cả Phòng 1 + Phòng 2 có trong Nhân sự (code từ 26/10). Test: tests/test_fix_0311.py mục 7.

### 7.17 Work 59 T7/CN/lễ chỉ theo lịch đã chốt + tránh xung đột Báo cáo đầu ngày (anh HuyLV chốt 06/11 – đã code, chưa thử thật)
- Mốc đầu tiên trong ngày T7/CN/lễ (state `w59_reset_day`): đọc thật % Work 59 acc Phòng 1 (Work 59 – tất cả acc + Acc ca
  ngày); ai đang nhận mà lịch không cho nhận -> ngắt 0%, kể cả acc ca ngày. % ngày thường ghi `w59_weekday` (trừ acc trực
  đêm, acc tool tự mở). Các mốc sau ngắt cả acc ca ngày (`_close_w59(keep_daily=False)`).
- Sáng ngày làm việc kế tiếp: `restore_weekday_w59` trả đúng % cũ + bỏ khỏi `w59_opened`; gọi ở lượt lập kế hoạch 06:45 VÀ
  Báo cáo đầu ngày trước bàn giao (ai chạy trước làm, chạy lại không sao).
- Báo cáo đầu ngày 08:00 Thứ 7: chia hồ sơ cho người lịch đang cho nhận 59 (`w59_receivers_now`, chỉ khi mục 3 Chạy thật);
  không ngắt người tool mở trong chính hôm đó (`w59_opened.days`). Test: tests/test_w59_weekend_reset.py.
- Trả lại Thứ 2 (chốt 06/11, A + B): (A) lúc ngắt có trong ô Acc ca ngày (`w59_weekday.daily`) mà nay đã bỏ ra -> giữ 0%;
  (B) đọc lại % trước, ai đã có người đặt % tay (khác 0) -> giữ nguyên; chỉ trả ai còn 0%. Người bật tay (không ở ô) vẫn trả.
  Hoãn (C): rà soát cuối tuần đọc % 59 thật, lệch lịch -> báo Vala.
