# Thiết kế task "Gán thư chưa xác định" (PPC Web)

Bản 1 – 27/10/2026. Nội dung chốt cùng anh HuyLV; chạy thử xong sẽ chỉnh.

## 1. Mục tiêu

**Thư chưa xác định** là thư mà hệ thống CCS không tự gán được vào hồ sơ KH (HSKH). Có 2 trường hợp:
- **(a)** không bóc được thông tin nào hoặc không ra hồ sơ nào;
- **(b)** ra **nhiều hơn 1** hồ sơ.

Tool tìm đúng HSKH dựa trên hòm thư, người gửi, tiêu đề và nội dung, rồi **gán thư vào hồ sơ đó** bằng nút "Gán thư & Chuyển". Thư sau đó sang Work 126 để tool Mail AI xử lý tiếp. Với một thư, việc của tool này dừng ở bước gán.

## 2. Nguồn thư

CCS → menu **Quản lý thư → Thư Chưa xác định**. Chọn Lọc thư = **Xử lý mail TTKH (126)** và **Thư thường**. Duyệt hết các trang, đặt page size 50 để đỡ phải chuyển trang.

- Bấm vào một dòng thì khung dưới (`MailDetail.aspx`) hiện các mục: Gửi từ, Hòm thư, Tiêu đề, file đính kèm, nội dung.
- Link **Hỗ trợ** mở cửa sổ gán `SearchAndMergeCustomerForA.aspx?Mail_Id=…`. **Mail_Id** dùng làm khóa chống xử lý trùng.

## 3. Lọc thư rác (bỏ qua, không đụng gì)

Thư được **xử lý** nếu có ít nhất một trong các dấu hiệu sau:
- tiêu đề hoặc nội dung có chữ tiếng Việt có dấu;
- có MST hoặc SĐT Việt Nam;
- tiêu đề có tên sản phẩm Bkav (Bkav CA, eHoaDon, eChungTu, TVAN, IVAN, AIBooks, RMS, eQLHĐ…).

Không có dấu hiệu nào thì coi là **thư rác**: bỏ qua và chỉ ghi log tiêu đề. Nhân viên tự xóa sau.

## 4. Bóc thông tin (dùng quy tắc, không dùng AI)

| Thông tin | Cách bóc |
|---|---|
| MST | 10 số hoặc 10 số `-` 3 số. Ưu tiên số đứng sau chữ "MST" / "mã số thuế". |
| SĐT | Di động hoặc cố định VN (0… / +84…). Chuẩn hóa bỏ dấu chấm, khoảng trắng, gạch. |
| Email | Hòm thư người gửi và các email trong nội dung hoặc chữ ký. Loại email @bkav.com. |
| Họ tên, địa chỉ | Lấy từ chữ ký. Nếu không có thì lấy tên hiển thị ở "Gửi từ". |

Mọi ứng viên đều phải được **tra lại trên CCS**, nên bóc thừa cũng không sao: kết quả tra sẽ lọc lại.

## 5. Tra hồ sơ (theo thứ tự ưu tiên)

1. **MST**: tìm theo thông tin SP (MST/MNS/CMT).
2. **SĐT**: tìm theo thông tin KH.
3. **Email**: chỉ dùng khi thư không có MST và SĐT.

Kết quả:
- **Ra 1 hồ sơ**: chọn hồ sơ đó.
- **Ra nhiều hồ sơ**: mở từng hồ sơ (`DetailCustomer.aspx`), đọc danh sách sản phẩm, ICD (mô tả, ngày tạo, trạng thái, Work) và NKXL, rồi **chấm điểm**:
  - có ICD **đang mở**: điểm cao nhất;
  - sản phẩm của hồ sơ hoặc ICD gần nhất trùng sản phẩm nhắc trong thư: điểm cao;
  - họ tên hoặc địa chỉ trong chữ ký khớp hồ sơ: cộng điểm;
  - ICD hoặc NKXL gần đây nhất: cộng điểm.

  Chọn hồ sơ điểm cao nhất. **Ngang điểm thì chọn hồ sơ có ICD gần nhất.**
- **Không ra hồ sơ nào**: tạo hồ sơ mới (mục 7).

## 6. Gán thư

1. Mở cửa sổ **Hỗ trợ** của thư.
2. Chọn **Tìm HSKH** và tìm theo đúng thông tin đã dùng ở mục 5.
3. Chọn dòng của hồ sơ đã chọn, bấm **"Gán thư & Chuyển"**.
4. Kiểm tra thông báo "Đã gán thư cho Khách hàng thành công".

Danh sách thư **không tự tải lại**, nên tool nhớ các Mail_Id đã xử lý trong lượt để không làm lại. Hết lượt thì bấm lại "Thư Chưa xác định" để làm mới.

## 7. Tạo hồ sơ mới (khi không tìm ra hồ sơ nào)

1. Vào Tìm kiếm → "Tìm HSKH theo thông tin KH" → chọn Email → bấm **Tạo HSKH**.
2. Điền **email KH** và **Họ tên**. Tên lấy theo thứ tự: chữ ký → tên hiển thị ở "Gửi từ" → phần trước @ của email.
3. Xử lý hộp thoại:
   - "Bạn chưa nhập họ tên…": bấm OK rồi điền tên.
   - Các cảnh báo (tên một từ, không dấu, chưa viết hoa…): luôn bấm **OK**.
4. Tạo xong CCS không báo gì. Tool **tìm lại theo email và tên** để kiểm tra: không ra hồ sơ thì báo lỗi.
5. Gán thư vào hồ sơ mới như mục 6.

## 8. Cấu hình

| Ô | Mặc định | Ghi chú |
|---|---|---|
| Tài khoản CCS xử lý thư | trống | Trống thì dùng tài khoản người chạy. Mật khẩu lưu mã hóa. |
| Chế độ gán thư | Chạy thử | Chạy thử: tìm và chấm điểm đầy đủ, ghi log "sẽ gán vào …", **không bấm Gán**. |
| Chế độ tạo hồ sơ mới | Chạy thử | Tách riêng vì khó hoàn tác hơn gán. |
| Hẹn giờ | 15 phút/lượt, giờ hành chính | Dùng bộ hẹn giờ chung. |
| Người nhận Vala | trống | Gửi tin tổng kết mỗi lượt có kết quả, gửi kèm người chạy. |

## 9. Log và Vala

**Log** ghi từng thư theo các bước:
- tiêu đề, người gửi (che bớt);
- rác hay xử lý, và lý do;
- thông tin bóc được;
- mỗi lần tra ra mấy hồ sơ;
- bảng điểm từng hồ sơ;
- hồ sơ được chọn và lý do;
- gán OK hay lỗi.

**Vala tổng kết** ghi số thư đã gán, số hồ sơ tạo mới, số thư rác bỏ qua, các thư lỗi hoặc cần xem lại, và mã lượt chạy.

## 10. Đã chốt thêm (27/10)

- Trong cửa sổ gán, tool tìm với **cả 2 lựa chọn**: "Tìm HSKH" rồi "Tìm Thông tin đăng ký", gộp kết quả. Trước khi bấm Tìm kiếm, tool kiểm tra lại lựa chọn đang tick, vì trang tải lại có thể làm mất lựa chọn.
- Ô "Công việc" để nguyên: bấm "Gán thư & Chuyển" thì thư luôn sang W126.
- Cột TT của ICD: `unlock.png` ("ICD đang mở") là đang mở, `lock.png` ("ICD đã đóng") là đã đóng.
- Mỗi thư chỉ xét 1 lần (lưu theo Mail_Id ở `gan_thu_state.json`). Thư LỖI được thử lại tối đa 3 lượt. Tham số "Xét lại cả thư đã xét" để xét lại tất cả.
- Hai lượt không chạy chồng nhau: nếu lượt trước chưa xong, lượt sau tự bỏ qua.

## 10b. Lỗi, điểm thấp, nhắn NV xử lý tay (27/10)

- **Lỗi hoặc timeout**:
  - Trong lượt: tool đóng tab phụ, mở lại danh sách đúng trang rồi thử lại thư đó 1 lần. Không mở lại được thì đăng nhập CCS lại từ đầu.
  - Vẫn lỗi: các lượt sau thử tiếp, tối đa 3 lượt.
- **Ngưỡng điểm** (`gtx_min_score`, mặc định 30): khi ra nhiều hồ sơ mà điểm cao nhất vẫn dưới ngưỡng thì **không gán**.
- **Nhắn NV xử lý tay** (`gtx_manual_recipients`):
  - Áp dụng cho thư không tìm được, không phân định được, điểm thấp, hoặc lỗi sau 3 lượt.
  - Tin Vala gồm tiêu đề, người gửi, ngày nhận và lý do bằng lời dễ hiểu.
  - Mỗi thư chỉ nhắn 1 lần; Chạy thử không nhắn.
  - Thư Chưa xác định không chuyển cho NV trên CCS được, nên phải nhắn qua Vala.
- **Hai loại tin Vala**:
  - "Người nhận tin TỔNG KẾT" (quản trị) nhận tin tổng kết sau mỗi lượt.
  - "Người nhận DANH SÁCH THƯ CẦN XỬ LÝ TAY" (NV) nhận danh sách thư cần gán tay.
  - Tin gửi từ acc Vala của người chạy.

## 11. Code

- `task_gan_thu.py`: phần lô-gíc (bóc thông tin, lọc rác, chấm điểm, chọn tên) và lớp `Ccs` (thao tác trang).
- `web/tasks/gan_thu_chua_xac_dinh.py`: tab Chạy, tab Cấu hình (ô `gtx_*`), mốc hẹn giờ mỗi N phút, Vala tổng kết.
- Dùng lại các hàm của Task 8 (`task_vala_relay.py`): đọc bảng ICD và NKXL, nhận biết ICD đóng/mở.
