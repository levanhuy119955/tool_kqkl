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

## 12. ICD liên kết bản 2 (chốt với anh HuyLV ngày 05/11/2026; trừ mục 12.4 đã làm, các mục khác CHƯA code)

### 12.1 Điều kiện để nhận một ICD cũ là "đã có NV đang theo khách"
Cả 4 điều kiện phải đúng:
1. ICD **đang mở**, và nằm ở **Work trong danh sách của nhãn**.
   - Danh sách này là ô "Tìm ICD đang mở của khách ở các Work", do NV điền lại.
2. **Người giữ ICD là NV của chính Work đó**, và không phải tài khoản Kho.
   - Cách kiểm tra: mở popup "Tạo ICD", chọn Work của ICD cũ, đọc danh sách "Chọn người xử lý", rồi đóng popup KHÔNG Lưu.
   - Danh sách của mỗi Work được nhớ trong lượt chạy, khoảng 1 giờ đọc lại một lần.
3. Đúng MST (mst_guard).
4. Mô tả KHÔNG chứa từ trong danh sách loại trừ (vd "thu hồi").

Bỏ hẳn từ khóa làm điều kiện bắt buộc. **Không** giới hạn tuổi của ICD.

### 12.2 Tìm ở hồ sơ khác
Chỉ chạy khi hồ sơ đang chứa mail không có ICD nào đạt 12.1.
1. **Lấy thông tin nhận diện TỪ MAIL** (không lấy từ hồ sơ hiện tại): MST, email người gửi, SĐT, tên công ty.
2. **Tìm HSKH theo các thông tin đó**, tối đa khoảng 5 hồ sơ.
3. **So khớp lớp hồ sơ:** hồ sơ đạt khi trùng MST, HOẶC trùng email cộng thêm SĐT hoặc tên công ty. Không bắt buộc phải có MST.
4. **So khớp lớp ICD:** ICD phải đạt 12.1, VÀ mô tả hoặc NKXL của ICD phải nhắc tới MST / SĐT / email có trong mail.
5. **Quyết định:**
   - Đúng 1 ICD → nối vào ICD đó.
   - Từ 2 ICD trở lên, thuộc các NV khác nhau → chuyển NV xử lý chung, kèm danh sách các ICD tìm được.
   - Không có ICD nào → chuyển Work của nhãn như bình thường.
6. Ban đầu **chạy thử (chỉ ghi log)**; anh xem đúng rồi mới bật chạy thật.

### 12.3 Tạo ICD liên kết
- **Work:** lấy theo cấu hình "Work giao cho NV đang giữ ICD cũ" (136).
- **Người nhận:** người giữ ICD cũ. Người này phải có trong danh sách người xử lý của Work 136; không có thì chuyển NV xử lý chung.
- **Nơi tạo ICD:**
  - ICD cũ ở cùng hồ sơ → tạo trên hồ sơ đó.
  - ICD cũ ở **hồ sơ khác** → tạo ICD 136 **trên hồ sơ có ICD cũ** (hồ sơ đúng). NKXL ở hồ sơ chứa mail phải ghi rõ: "đã tạo ICD 136 cho NV X ở hồ sơ <link hồ sơ đó>".
- **Đóng hồ sơ mail** bằng mã đóng của nhãn: DXLMua; riêng CongNoCA đóng bằng **CongNo** (358). Mã CongNoCA có Work 236, nên nếu đóng bằng mã đó thì hồ sơ gốc bị chuyển sang 236 — lỗi đã gặp 5 lần.

### 12.4 Đã làm (05/11)
- Mọi ICD 136, ở mọi nhãn, có dòng đầu mô tả là `Link thư: .../MailContent.aspx?Mail_Id=..&Incident_Id=..` (`queue_runner.with_mail_link`).
- Cấu hình phiên bản 26: CongNoCA đóng bằng CongNo.
- Tab Cấu hình: đổi tên ô thành "Tìm ICD đang mở của khách ở các Work".
- **Đợt 1 (code 05/11, chưa test thật):**
  - `find_related_open_icd`:
    - Có Work thì không xét từ khóa. Để trống Work thì vẫn bắt buộc từ khóa.
    - Thêm tham số `staff_of`: NV giữ ICD phải có trong danh sách NV của Work của ICD đó. Không đọc được danh sách thì bỏ qua điều kiện này (có log).
  - `get_work_staff`: đọc từ popup "Tạo ICD", đóng không Lưu, nhớ 1 giờ cho mỗi Work.
  - Test: `tests/test_mail_ai_link_v2.py`.
- **Đợt 2 (code 05/11, chưa test thật).**
  - **Module mới `mail_ai/ho_so_khac.py`:**
    - Trích MST / email / SĐT từ mail bằng `task_gan_thu.extract_info`.
    - Tra HSKH: MST tra ở CA + eHoaDon, rồi email người gửi, rồi SĐT.
    - So khớp hồ sơ: `pure_profile_match`.
    - Đọc ICD của hồ sơ kia ở một tab riêng. Mở Support.aspx không kèm mã ICD; nếu không đọc được thì lấy một mã ICD ở trang DetailCustomer rồi mở lại.
    - Chọn ICD bằng `find_related_open_icd` (có kiểm tra NV của Work).
    - ICD phải nhắc MST / SĐT / email của mail (`icd_mentions`, đọc thêm NKXL qua CopyIncidentProcess).
  - **Trong `queue_runner`:**
    - `get_mail_content` trả thêm `sender` / `sender_name`.
    - `link_other_profile` chỉ chạy khi hồ sơ mail không có ICD phù hợp.
    - Khi Bật và chạy thật:
      - mở hồ sơ kia, tạo ICD 136 (mô tả = link thư + "Thư nằm ở hồ sơ: link" + nội dung);
      - quay về hồ sơ mail; NKXL ghi thêm "Đã tạo ICD 136 cho X ở hồ sơ khác: link";
      - đóng hồ sơ mail bằng mã đóng của nhãn.
    - Nhiều NV → chuyển NV xử lý chung.
  - **Cấu hình `mai_link_other_profiles`** (tab Cấu hình → Nhãn & ICD liên kết): Tắt / **Chỉ ghi log (mặc định)** / Bật.
    - Ở mức ghi log, kết quả trên web có thêm "[thử hồ sơ khác: sẽ nối cho X …]".

### 12.5 Còn chờ
- Danh sách Work cho từng nhãn: KHÔNG cần NV điền file. Giữ cấu hình hiện có; anh HuyLV tự rà lại và bổ sung Work trên tab Cấu hình.
- Chưa kiểm tra popup "Tạo ICD" có dùng được khi mở hồ sơ khác (hồ sơ không chứa mail) hay không.

### 12.6 Cập nhật 19/11/2026 (anh HuyLV chốt)
- **Ưu tiên NV gửi thư** (`nguoi_gui.py`): đọc chữ ký trong phần trích thư Bkav (họ tên + Staff ID).
  - Staff ID là số = User_Id trên CCS, khớp chính xác. Mã dạng `#HT80` thì khớp theo tên.
  - Áp dụng cho **yêu cầu chính**, xét **mọi Work**. Work chưa có trong cấu hình thì ghi log `[CẢNH BÁO ICD liên kết]`.
  - Yêu cầu phụ đi theo Work cấu hình của nhãn, không ưu tiên người gửi.
- **Nhiều NV khác nhau cùng có ICD phù hợp** (thay dòng 6 "lấy ICD mới nhất"):
  1. Chọn ICD có mô tả / NKXL nhắc MST / SĐT / email của thư.
  2. Vẫn còn nhiều NV thì AI đọc NKXL (đã che dữ liệu nhạy cảm) để chọn ICD đúng việc (`classify.pick_icd`).
  3. Vẫn không chắc:
     - Yêu cầu chính → chuyển NV xử lý chung, không tìm sang hồ sơ khác.
     - Yêu cầu phụ → tạo ICD phụ về Work của nhãn.
  - Một NV giữ nhiều ICD thì vẫn lấy ICD mới nhất.

## 13. Nhận diện nhãn theo Thư mẫu CCS (trao đổi với anh HuyLV 13/11/2026 – CHƯA code, chờ duyệt)

### 13.1 Vì sao làm lại
- Hồ sơ 173732739: tiêu đề khớp mẫu ngắn "…Báo giá và hướng dẫn hoàn thiện thủ tục đăng ký dịch vụ" (nhóm Kinh doanh - thanh toán, không có MuaCKS). Thực tế cả 19 thư mẫu mang tiêu đề này đều là báo giá **mua mới CKS/HSM/RMS** → AI chọn đúng MuaCKS nhưng bị chuyển NV oan.
- Bảng "Mẫu tiêu đề thư Bkav" (29/10) lập từ log, so **một đoạn chữ con**: mẫu ngắn ăn trùm mẫu cụ thể, và 71/139 tiêu đề thư mẫu không khớp mẫu nào.
- CCS có sẵn nguồn chuẩn: **Quản lý thư → Thư mẫu** (`Managements/Mail/SampleMail.aspx?TypeSample=1&F=43`), lọc theo Work. Đọc thử 13/11: 70 Work, 325 thư mẫu, 147 tiêu đề (file `Desktop\thu_mau_ccs_1311.json`).

### 13.2 Phát hiện từ dữ liệu
- Một thư mẫu gắn vào **nhiều Work** (vd mẫu "01_USB_Báo giá MM CKS DN" ở 7 Work, cả MM lẫn GH, Công nợ) → Work của thư mẫu KHÔNG quyết định nhãn.
- **Tiêu đề** đủ phân biệt mua mới / gia hạn / cấp lại / kỹ thuật / thanh toán… (trừ 2 tiêu đề báo giá eChungtu, eContract dùng chung cho MM và GH).
- Một tiêu đề vẫn có **nhiều nhãn** (khách trả lời thư báo giá có thể đồng ý mua, hỏi thanh toán, hoặc cảm ơn) → giữ cấu trúc "nhóm nhãn" như hiện nay.
- Thư kỹ thuật dùng tiêu đề chung ("Thư hỗ trợ kỹ thuật từ Trung tâm Khách hàng Bkav" – 35 mẫu). Nhóm nhãn kỹ thuật: HTKT (CKS/BHXH/IVAN/TVAN → Work 59), eHDKT (hóa đơn điện tử → Work 418), HTKT_SuaMau (sửa mẫu hóa đơn → Work 337), DXLAC, KXL. AI đọc nội dung để chọn sản phẩm.

### 13.3 Cấu hình: gộp còn **1 mục "Thư mẫu & nhãn"** (thay hẳn "Mẫu tiêu đề thư Bkav")
Yêu cầu của anh: đơn giản, dễ dùng, ít ô cấu hình, mỗi chỗ có tooltip ⓘ giải thích kèm ví dụ.

Một màn hình duy nhất, từ trên xuống:
1. **Dòng "Work lấy thư mẫu"** – ô gõ số Work, cách nhau dấu phẩy (mặc định 70 Work đã đọc 13/11). Bên cạnh là nút **[Lấy thư mẫu từ CCS]**.
2. **Bảng tiêu đề thư mẫu** – mỗi dòng 1 tiêu đề: tiêu đề · nhóm nhãn (chọn nhiều) · trạng thái (Đã duyệt / Mới) · nút ▸ xem các mẫu và Work. Ô tìm kiếm trên bảng.

Bỏ so với bản hiện tại: ô "bộ phận gửi" (thay bằng tình huống tool tự suy, chỉ để hiển thị), các mẫu cũ dạng đoạn chữ con (147 tiêu đề mới đã phủ hết 20 mẫu cũ), bảng ánh xạ tình huống → nhãn (nằm trong code, chỉ dùng để gợi ý; anh vẫn duyệt từng gợi ý).
Dữ liệu đọc từ CCS lưu file `thu_mau_ccs.json` trong thư mục dữ liệu task (không phải ô cấu hình).

### 13.4 So khớp khi xử lý mail
1. Bỏ tiền tố trả lời/chuyển tiếp lặp lại (Re:, RE:, Fwd:, FW:, TL:, Trả lời:…), bỏ dấu, chữ thường, gộp khoảng trắng, bỏ dấu chấm cuối.
2. **Khớp nguyên văn** với tiêu đề trong bảng:
   - Dòng **Đã duyệt**: AI chỉ chọn yêu cầu chính trong nhóm nhãn; chọn ngoài nhóm → chuyển NV (như hiện nay).
   - Dòng **Mới**: chỉ báo cho AI biết tình huống + sản phẩm, KHÔNG khóa nhóm.
3. Không khớp → AI tự chọn như thư khách tự gửi.

### 13.5 Nút "Lấy thư mẫu từ CCS" (chạy tay)
- Tool dùng tài khoản CCS của task, đọc lần lượt từng Work trong dòng "Work lấy thư mẫu" (chỉ đọc, ~1–2 phút cho 70 Work).
- Nếu task đang chạy liên tục: làm ở khoảng nghỉ giữa 2 lần quét hàng đợi (dùng chung trình duyệt đã đăng nhập, tránh 2 phiên cùng tài khoản đá nhau). Kiểm tra lại khi code.
- Kết quả hiện ngay dưới nút, dạng **bảng ngắn**, chia 3 mức:

| Thay đổi | Xử lý |
|---|---|
| Mẫu mới, tiêu đề **đã có** trong bảng | Tự thêm vào danh sách mẫu, nhãn giữ nguyên. Chỉ báo "+3 mẫu vào tiêu đề có sẵn". |
| Tiêu đề mới, tool nhận ra tình huống + sản phẩm | Dòng mới kèm nhãn gợi ý + nút **[Cập nhật]**; có nút **[Cập nhật tất cả]** |
| Tiêu đề mới tool không nhận ra / tình huống chưa có nhãn | Dòng mới, nhãn để trống, anh chọn nhãn → **[Lưu]** |
| Mẫu không còn trên CCS | Báo "đã gỡ trên CCS", không tự xóa dòng |
| Work đọc ra 0 mẫu / lỗi | Báo kèm gợi ý: kiểm tra số Work hoặc bỏ khỏi danh sách |

- Gợi ý dùng **quy tắc từ khóa** trên tiêu đề + tên mẫu (không gọi AI): "Báo giá… đăng ký / MM" → mua mới, "gia hạn / thời hạn sử dụng / GH" → gia hạn, "cấp lại" → cấp lại, "Thư hỗ trợ kỹ thuật" → kỹ thuật, "chuyển khoản / thanh toán" → công nợ…; sản phẩm theo "eHoadon / IVAN / TVAN / RemoteSigning…".
- Không có gì mới → 1 dòng: "Không có thư mẫu mới – vẫn N mẫu / M tiêu đề như lần lấy trước (thời điểm)". Tab Nhật ký chỉ ghi 1 câu tóm tắt.

### 13.5b Tooltip ⓘ (nội dung dự kiến)
| Chỗ | Tooltip |
|---|---|
| Work lấy thư mẫu | "Các Work trên CCS (Quản lý thư → Thư mẫu) mà tool đọc để lấy tiêu đề thư Bkav gửi khách. Thêm Work: gõ thêm số rồi bấm Lấy thư mẫu. Ví dụ: 64, 131, 59, 418, 337" |
| Nút Lấy thư mẫu | "Đọc lại thư mẫu trên CCS (chỉ đọc, không sửa gì). Mẫu mới thuộc tiêu đề đã có → tự thêm. Tiêu đề mới → hiện để anh duyệt nhãn. Mất khoảng 1–2 phút." |
| Cột Tiêu đề | "Tiêu đề thư Bkav gửi khách. Khách trả lời → thư có 'Re: <tiêu đề>' → tool nhận ra khách đang trả lời thư nào. Ví dụ: 'Re: Trung tâm CSKH Bkav CA: Báo giá và hướng dẫn hoàn thiện thủ tục đăng ký dịch vụ chứng thực chữ ký số từ xa Bkav RemoteSigning'" |
| Cột Nhóm nhãn | "Các nhãn AI được chọn khi khách trả lời thư này. Chọn đủ các khả năng khách hay trả lời. Ví dụ thư báo giá mua CKS: MuaCKS (khách đồng ý mua), CongNoCA (hỏi chuyển khoản), KXL (cảm ơn). AI chọn nhãn ngoài nhóm → chuyển NV." |
| Trạng thái | "Đã duyệt: AI bị giới hạn trong nhóm nhãn. Mới: tiêu đề vừa lấy từ CCS, chưa duyệt – AI tự chọn nhãn, chỉ được báo tình huống/sản phẩm." |
| Nút ▸ mẫu | "Các thư mẫu CCS dùng tiêu đề này và Work chứa chúng. Ví dụ: '01_RMS_Báo giá MM CKS DN_Bản ĐK' – Work 64, 131" |

### 13.6 Dữ liệu ban đầu (nạp khi code xong)
- 147 tiêu đề đọc 13/11, nhóm nhãn theo `Desktop\phan_loai_tieu_de_thu_mau_1311.csv`, trạng thái Đã duyệt, trừ các chỉnh của NV dưới đây.
- NV chọn (file `tinh_huong_chua_co_nhan_1311.csv`, 13/11):
  - 7 tiêu đề **Chuyển nhượng** + 12 tiêu đề **Dừng / thu hồi / tạm ngừng / hoàn trả thiết bị / hủy HĐ** → **HOPDONG** (Work 129, nhãn đã có).
  - 6 tiêu đề **Hồ sơ** (gửi / bổ sung / ký hồ sơ điện tử, thông tin tài khoản và địa chỉ chuyển phát) → NV ghi "CongNo" Work 237. **Không thêm nhãn mới** (anh HuyLV 13/11: bộ nhãn hiện tại đủ, 1 nhãn dùng cho nhiều tình huống) → dùng nhãn công nợ có sẵn (chờ anh chốt CongNoCA Work 236 hay sửa Work).
  - 29 tiêu đề còn lại (khác, AIBooks, eContract, Bkav Pro, mua mới TVAN, thanh toán chung): giữ nhóm nhãn tool gợi ý.
  - Mỗi nhóm luôn có KXL (khách cảm ơn / đã xong).
- **Giữ nguyên bộ nhãn hiện có**, không thêm nhãn. Trường hợp tool không chắc (AI conf thấp, ngoài nhóm, không có nhãn phù hợp) → chuyển NV theo luồng hiện tại.

### 13.7 Gợi ý trong log xử lý mail (`💡 Gợi ý:`)
| Tình huống | Gợi ý |
|---|---|
| Yêu cầu chính ngoài nhóm của tiêu đề đã duyệt | "Nếu AI đúng: thêm <nhãn> vào nhóm của tiêu đề '…' (Cấu hình → Tiêu đề thư mẫu)" |
| Tiêu đề có dạng thư Bkav ("Trung tâm … Bkav", "Thư hỗ trợ …") nhưng không có trong bảng | "Tiêu đề chưa có trong bảng thư mẫu: bấm Lấy thư mẫu, hoặc thêm Work chứa mẫu này" |
| Tiêu đề chưa duyệt | "Tiêu đề '…' chưa duyệt nhãn – AI đã tự chọn; duyệt để khóa nhóm" |
| AI chưa chắc / không có nhãn phù hợp | "Có thể thiếu nhãn cho tình huống '…' – cân nhắc thêm nhãn" |
| Nhãn chưa có Work / chuyển Work lỗi | "Nhãn X chưa có Work / Work sai – kiểm tra mục Nhãn" |
- Tab Tổng kết đếm gợi ý lặp lại (vd "12 ca ngoài nhóm cùng tiêu đề '…'") để biết sửa chỗ nào trước.

### 13.8 Không làm (lần này)
- Tự lấy thư mẫu định kỳ (anh chọn chạy tay).
- Dùng AI để gợi ý nhãn cho tiêu đề mới.
- So nội dung thư Bkav được trích trong thư khách với nội dung từng mẫu (để biết chính xác mẫu nào) – để sau, nếu tiêu đề chung vẫn gây sai nhiều.

### 13.9 Còn chờ trước khi code
- 6 tiêu đề Hồ sơ: dùng CongNoCA (Work 236) hay Work 237 – anh chốt.
- Anh duyệt mục 13.3–13.7.

### 13.10 Đã code (13/11/2026 – chưa commit, chưa chạy trên CCS thật)
- **Nút bật qua lại** (anh chốt): ô "Cách nhận diện tiêu đề thư Bkav" = **Cũ** (mặc định, y như trước) / **Mới**. Hai bảng giữ nguyên, đổi lúc nào cũng được; lượt đang chạy áp dụng khi chạy lại lượt.
- Các mục cấu hình khác của task giữ nguyên.
- `mail_ai/thu_mau.py` (khớp tiêu đề, gợi ý nhãn, so thay đổi) + `mail_ai/thu_mau.default.json` (70 Work, 140 tiêu đề sau khi gộp hoa/thường – dấu chấm).
- `subject_rules.py`: MAILAI_SUBJECT_MODE=new -> dùng bảng thư mẫu; tiêu đề "Mới" không khóa nhóm.
- Lấy thư mẫu = lượt phụ của task (`_side`, tài khoản CCS người bấm, chạy được khi task đang chạy liên tục): API `POST /api/mail-ai/groups/{g}/thu-mau/fetch`, kết quả `thu_mau_ccs.json` -> `GET …/thu-mau/report`.
- Log 💡 Gợi ý: ngoài nhóm, tiêu đề Bkav chưa có trong bảng, tiêu đề Mới, AI ngập ngừng, nhãn thiếu mã trạng thái.
- Đổi chế độ -> dấu vân tay prompt đổi -> các mail chưa xử lý được AI phân loại lại 1 lần.
- Test: `tests/test_thu_mau_1311.py`.
