# Thiết kế task "Xử lý mail tự động" (PPC Web)

Bản 1 – 28/10/2026. Chuyển tool desktop **Mail AI** (`Desktop\Mail AI`) thành một task của PPC Web. Nội dung chốt cùng anh HuyLV; chạy thử xong sẽ chỉnh.

## 1. Mục tiêu và phạm vi

- AI đọc mail trong hàng đợi **Work 126** (Xử lý mail TTKH/CA), phân loại theo nhãn nghiệp vụ, rồi tự xử lý hồ sơ trên CCS. Trường hợp không tự xử lý được thì chuyển cho NV.
- **Bản web độc lập với bản desktop**: có code, cấu hình, trạng thái và log riêng. Bản desktop giữ nguyên và vẫn chạy bình thường. Khi bản web test xong và anh HuyLV thấy ổn thì mới chuyển sang chạy bản web.
- **Gọn hơn bản desktop.** Không làm các phần sau:
  - Thống kê độ chính xác AI so với NV (`feedback_review.py`, `feedback_corrections.csv`);
  - Thống kê chi phí / token AI (`token_usage.csv`, `chi_phi_AI_VND.html`);
  - Bộ test phân loại bằng mail mẫu (`run_classification_test.py`);
  - Task Scheduler, file `.bat`, file `.vbs`, supervisor, giao diện desktop. Web đã có sẵn các phần tương đương.

## 2. Tài khoản và AI

| Mục | Cách làm |
|---|---|
| Tài khoản CCS | Ô cấu hình **riêng của task**: tài khoản đang chạy tool, mật khẩu cất trong keyring. **Không** dùng tài khoản đăng nhập web. Làm giống ô "Tài khoản xử lý thư" của task Gán thư. |
| AI | Dùng **API key trả phí dùng chung của web** (Gemini / OpenAI ở Cấu hình hệ thống). Chọn nhà cung cấp và model ở tab Cấu hình. Không dùng key Gemini miễn phí. |
| Bảo mật mail | Giữ như desktop: che mật khẩu / OTP / PIN trước khi gửi AI và trước khi ghi log (`redact`). Log chỉ giữ ~1.500 ký tự nội dung. |

## 3. Luồng xử lý một hồ sơ

Giữ nguyên quy tắc nghiệp vụ đã chạy ổn ở bản desktop (README Mail AI, mục "Quy tắc nghiệp vụ"):

1. Đọc mail của Incident (`MailContent.aspx`) rồi che dữ liệu nhạy cảm.
2. **AI phân loại.** Một mail có thể ra nhiều yêu cầu. Kết quả được nhớ (cache) theo (Incident, mail), nên mỗi mail chỉ gọi AI một lần.
3. Quyết định với yêu cầu chính:

   | Tình huống | Xử lý |
   |---|---|
   | Độ tin cậy dưới ngưỡng | Chuyển NV |
   | Nhãn chưa có mã trạng thái | Chuyển NV |
   | Nhóm mua / gia hạn / công nợ, khách đã có ICD cùng loại **đang mở** | Tạo **ICD liên kết** (Work 136, gán NV đang giữ ICD cũ). Đóng hồ sơ gốc bằng DXLMua (CongNoCA thì đóng bằng CongNoCA). |
   | Còn lại | Đóng hồ sơ theo nhãn AI |

4. **Yêu cầu phụ** (mail nhiều yêu cầu): mỗi yêu cầu tạo thêm 1 ICD theo Work của nhãn, để trống người xử lý.
5. **Cập nhật thư + đóng hồ sơ trong một lần Ghi lại:**
   - cập nhật từng thư chưa xử lý (thư rác hệ thống cũng cập nhật);
   - dán nội dung thư chính vào NKXL;
   - chọn trạng thái → Ghi lại → Xác nhận.
6. Trước khi đụng bất cứ thứ gì, kiểm tra trước (`precheck`):
   - hồ sơ do tài khoản đang chạy giữ;
   - không còn thư thật khác;
   - đọc được thư, đủ ô trên trang;
   - nội dung không dài hơn giới hạn NKXL.

   Không đạt điều kiện nào thì chuyển NV, không làm gì thêm.
7. **Thử lại / chuyển NV:**
   - Lỗi giữa chừng (bấm quá thời gian, CCS từ chối…) mà **chưa tạo ICD** thì lượt sau thử lại, tối đa N lần. Hết lượt thử thì chuyển NV.
   - **Đã tạo ICD** rồi mới lỗi thì chuyển NV ngay, tránh tạo ICD trùng.
   - Chuyển NV: tick hồ sơ trong hàng đợi 126 → "Chuyển ICD" → chọn tài khoản (chia vòng tròn nếu nhiều NV).

> Bản web giữ quy tắc của desktop, cộng thêm các sửa ở **mục 9** (anh HuyLV duyệt 28/10).

## 4. Cách chạy

- **Dạng task chạy liên tục** (như Vala relay): đăng nhập CCS một lần, quét hàng đợi rồi nghỉ N phút, lặp lại cho tới giờ kết thúc. Bỏ hẳn kiểu mở trình duyệt mỗi 3 phút và giới hạn 10 phút một lượt.
- Không vào được CCS (mạng, DNS) hoặc AI lỗi tạm thời thì đợi rồi thử lại ở vòng quét sau, **không dừng task**. Lỗi kéo dài quá X phút thì gửi 1 thông báo 🔔.
- Tạm dừng / Dừng bằng nút chung của web. Đang làm dở 1 hồ sơ thì làm xong hồ sơ đó rồi mới dừng.

**Tham số khi bấm Chạy:**

| Tham số | Ý nghĩa |
|---|---|
| Chế độ | **Chạy thử** (chỉ đọc + phân loại + ghi "sẽ làm gì", không ghi gì lên CCS) / **Chạy thật** |
| Chỉ xử lý 1 Incident | Nhập mã Incident để thử chạy thật trên đúng 1 hồ sơ |
| Chỉ quét 1 vòng rồi dừng | Để thử nhanh |

## 5. Hẹn giờ và cấu hình (form chung của web)

- **Tab ⏰ Hẹn giờ:** dùng đúng form chung (ngày trong tuần, giờ bắt đầu, chạy lại khi lỗi…), thêm **giờ kết thúc** cho task chạy liên tục. Ví dụ 08:00 → 18:00, thứ 2 đến thứ 7.
- **Tab Cấu hình** (quản trị sửa, theo nhóm):

  | Nhóm | Mục |
  |---|---|
  | Tài khoản | Tài khoản CCS chạy tool + mật khẩu (keyring) |
  | AI | Nhà cung cấp, model, ngưỡng độ tin cậy (mặc định 0,9) |
  | Chạy | Chu kỳ quét (phút), số lần thử lại khi lỗi, bật/tắt Cập nhật thư, kiểm tra người giữ hồ sơ |
  | Chuyển NV | Danh sách tài khoản nhận (chia vòng tròn), phòng (vd 80 = AC1) |
  | Nhãn | 19 nhãn: tên, mô tả cho AI, mã trạng thái xử lý, Work tạo ICD. Lấy sẵn từ `categories.json` của desktop. |
  | ICD liên kết | Nhãn áp dụng, từ khóa nhận ICD cũ, Work ICD cũ, Work ICD liên kết, trạng thái đóng. Lấy sẵn từ `link_rules.json`. |

## 6. Log, tổng kết, thông báo

- **Log mỗi lượt:** mỗi hồ sơ một khung (như task Gán thư), ghi đủ các bước: thư → AI chọn nhãn gì, độ tin cậy, lý do → làm gì trên CCS → kết quả. Dòng kết quả `=>` dùng chung nhãn thành công / cần lưu ý / lỗi.
- **Tab 📊 Tổng kết** (theo ngày, xem được từng hồ sơ). Các ô **tách riêng**, không gộp như ô "Đã xử lý" của desktop:
  - **AI xử lý xong** (trong đó: ICD liên kết, đóng theo nhãn);
  - **Chuyển NV**, chia theo lý do: AI chưa chắc / nhãn chưa có mã / nhiều thư / cập nhật thư lỗi / khác;
  - **Lỗi** đang chờ thử lại;
  - **Chạy thử**.
- **Thông báo 🔔:** lỗi kéo dài; hồ sơ chuyển NV thất bại (cần người xử lý).

## 7. Dữ liệu (trong `C:\ProgramData\PPC_Web`, tách khỏi thư mục Desktop\Mail AI)

- Trạng thái theo hồ sơ: đã xử lý, số lần thử, đã chuyển NV, đã tạo ICD. Dùng để chống làm trùng.
- Cache phân loại AI: 14 ngày, tự bỏ khi đổi nhãn hoặc prompt.
- Nhật ký từng hồ sơ cho tab Tổng kết.

## 8. Kiểm thử trước khi anh chạy

1. **CCS giả lập** (như e2e của task Gán thư): hàng đợi 126, trang mail, Cập nhật thư, Tạo ICD, Chuyển ICD, các lỗi thường gặp (bấm quá thời gian, CCS từ chối, mất mạng). Thay AI bằng một bộ trả kết quả cố định.
2. Anh **chạy thử trên CCS thật** vài ngày. Đối chiếu kết quả với bản desktop cùng ngày: cùng hồ sơ thì nhãn và việc định làm phải khớp.
3. **Chạy thật 1 Incident**, rồi bật hẳn. Lúc đó tắt lịch của bản desktop, để 2 bản không cùng xử lý một hàng đợi.

## 9. Sửa so với desktop (đã làm trong bản web, 28/10/2026)

Số liệu lấy từ log desktop 21–28/10. Ngày 28/10 có ~40% hồ sơ phải chuyển NV: AI chưa chắc 29, cập nhật thư lỗi 2 lần 20, nhiều thư 16, nhãn chưa có mã 8.

| # | Vấn đề ở desktop | Bản web |
|---|---|---|
| 1 | CCS từ chối Ghi lại vì lý do thử lại vẫn y nguyên ("chưa thực hiện Xác minh Số điện thoại": 29 lần; "đã bị đóng hoặc chuyển cho NV khác"), vẫn thử lại thêm 1 lần | **Không thử lại**, chuyển NV ngay, ghi rõ lý do |
| 2 | Lỗi nhiều nhất (44 lần): bước "cập nhật thư chính" hết giờ chờ vì ô chọn thư không có trên trang | Thư không còn trong danh sách chưa xử lý thì coi là **đã cập nhật**, làm tiếp. Lúc lỗi tự **chụp màn hình** vào file của lượt chạy để tìm nguyên nhân. |
| 3 | Chỉ dựa vào độ tự tin AI tự chấm (8/10 ca sai có ≥ 0,95) | Thêm **ngưỡng riêng theo nhãn** (tab Cấu hình). Đặt 101% thì nhãn đó luôn chuyển NV. |
| 4 | Hồ sơ người khác giữ (không chuyển được) bị mở lại ở **mọi** lượt | Nhớ lại, **60 phút** sau mới xem lại |
| 5 | Hồ sơ kẹt chỉ quét ở mục "Trong ngày", kẹt từ hôm trước thì không thấy nữa | **Chưa làm**: cần anh gửi codegen bộ lọc hàng đợi (mục nào hiện hồ sơ của các ngày trước) |
| 6 | ICD liên kết lấy dòng khớp **đầu tiên** trong bảng, có thể giao NV giữ ICD cũ hơn | Lấy ICD khớp **mới nhất** |
| 7 | Hồ sơ nhiều thư: cứ còn thư thật khác là chuyển NV (16 hồ sơ/ngày) | Theo luồng anh HuyLV (29/10), xem **mục 9a** |
| 8 | ICD tạo cho yêu cầu phụ chỉ ghi lý do của AI | Ghi **lý do + nội dung thư** (cắt theo giới hạn ô mô tả) |

### 9a. Hồ sơ nhiều thư (luồng anh HuyLV mô tả 29/10/2026)

Trên CCS, mỗi thư khách gửi là 1 ICD. Nhưng mở ICD nào cũng thấy mọi thư chưa xử lý của khách, và phải **cập nhật hết thư** thì CCS mới cho đóng ICD đang mở.

Ví dụ khách gửi thư A rồi thư B, sinh ra ICD-A và ICD-B. Tool mở ICD-A, AI phân loại thư B:

| Thư B | Ở ICD-A | Sau đó |
|---|---|---|
| **Cùng vấn đề** với thư A (bổ sung thông tin, nhắc lại; thư cảm ơn / trả lời tự động AI xếp KXL cũng tính vào đây) | Xử lý như bình thường, cập nhật hết thư. NKXL ghi đủ nội dung các thư. Đóng ICD-A. | **Đóng trùng ICD-B bằng KXL**, NKXL "Đã xử lý chung ở ICD A" |
| **Khác yêu cầu** | Chuyển luôn yêu cầu của thư B theo Work nhãn của nó: tạo ICD như mail nhiều yêu cầu, ghi nội dung thư B; ICD liên kết nếu khớp quy tắc. Cập nhật hết thư, đóng ICD-A. | Đóng trùng ICD-B bằng KXL |
| AI **chưa chắc** | Chuyển cả hồ sơ cho NV, không đụng gì | – |

**Tìm ICD-B:** trong Danh sách ICD của khách, lấy các ICD đang mở ở Work 126 (trừ ICD-A). Mở từng ICD xem link "Mail KH gửi" trỏ tới thư nào; trỏ đúng thư B thì đó là ICD-B.
- ICD-B do người khác giữ, hoặc không thấy: không đụng vào, ghi log.
- ICD-B đã đóng trùng thì khi tới lượt trong hàng đợi, tool bỏ qua.

**Lớp chặn:** tool nhớ thư nào đã xử lý chung ở ICD nào (14 ngày). Gặp **hồ sơ kẹt** (thư đã cập nhật, hồ sơ chưa đóng) có thư nằm trong danh sách đã nhớ thì đóng trùng KXL, thay vì chuyển NV như desktop.

## 10. Điểm cần lưu ý

- **Không chạy thật cả 2 bản cùng lúc** trên cùng hàng đợi 126: hai bản sẽ tranh nhau xử lý một hồ sơ. Chạy thử bản web thì không sao vì chỉ đọc.
- Nếu bản web và bản desktop dùng **cùng tài khoản CCS** cùng lúc, CCS có thể đá phiên đăng nhập của nhau. Khi chạy thử song song, nên cho bản web dùng tài khoản khác, hoặc kiểm tra xem CCS có cho đăng nhập 2 nơi không.

## 11. Quyết định của anh HuyLV (30/10/2026)

- **KH chưa xác minh SĐT** (CCS chặn Ghi lại): tool bấm "Xác minh giữ SĐT" cho **tất cả** các số trong khung "Xác minh Thông tin Số điện thoại di động" rồi Ghi lại lần nữa. Vẫn bị chặn thì chuyển NV (có ảnh chụp lúc CCS từ chối).
- **Người giữ ICD cũ không có trong danh sách chọn người xử lý** (vd tài khoản CA-12T): giữ như hiện tại, **chuyển NV**.
- **KH gửi nhiều thư gia hạn (nhiều hồ sơ) khi đã có ICD cũ**: **mỗi thư một ICD liên kết**, NV tự gộp (không gộp tự động).
- ICD khác gắn **đúng thư đã xử lý** (cùng 1 thư, 2 ICD): đóng trùng bằng KXL, không tạo ICD liên kết lần nữa.
- Phiên CCS hết hạn sau ~35–45 phút: tool đăng nhập lại mỗi 30 phút; không mở được trang hàng đợi thì báo lỗi, không coi là hàng đợi trống.
