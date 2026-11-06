# Định nghĩa lại nhãn Mail AI – bản 2 (05/11/2026)

**Nguồn dữ liệu chính:** cách **PhuongDM** xử lý mail trên Work 126 từ 01/06 đến 05/11/2026, lấy từ CCS (Thống kê tình huống AC).
- Tổng cộng 13.250 hồ sơ.
- Với mỗi tình huống, mình đọc khoảng 20 hồ sơ mẫu, trải đều theo thời gian.
- Đọc từ nhật ký xử lý (NKXL), gồm tiêu đề, nội dung mail và Work cuối cùng của hồ sơ.

Bản 1 dựa trên nhãn AI tự chọn, giờ được thay bằng cách nhân viên thật làm.

## 1. Phát hiện chính

**64% số mail không chuyển Work nào cả.** Hai mã đóng có tạo ICD liên kết chiếm phần lớn:

| Mã đóng | Số hồ sơ | Tỷ lệ | Có ICD 136 trong mẫu | Ý nghĩa |
|---|---|---|---|---|
| **DXLMua** | 7.530 | 57% | 17/20 | Mail mua hoặc gia hạn, đã có NV kinh doanh đang theo → tạo ICD 136 cho NV đó rồi đóng |
| **CongNo** | 962 | 7% | 16/20 | Mail **thanh toán** (UNC, đã chuyển khoản), đã có NV kinh doanh đang theo → tạo ICD 136 cho NV đó rồi đóng |

Vì vậy các nhãn sản phẩm mà nhân viên chọn rất ít:
- GHPS chỉ 99 hồ sơ.
- MuaCKS 32, MuaeHD 20, MuaIvan 6.

Lý do là phần lớn các mail này đã đi theo đường ICD liên kết. Nhãn sản phẩm chỉ dùng khi **không có NV nào đang theo**.

👉 Bài học cho tool: **tìm đúng NV đang theo quan trọng hơn chọn đúng nhãn.**
- Vụ HTKD1 khiếu nại chính là trường hợp CongNo, tức thanh toán khi đã có NV theo, nhưng tool lại chuyển sang 236.
- Trên web, khoảng 120 mail CongNoCA thì chỉ **1 mail** được tạo ICD liên kết.
- Phần sửa cơ chế này làm ở bước sau.

## 2. Định nghĩa từng nhãn (theo cách PhuongDM làm)

Ghi chú: "→ Work" là nơi hồ sơ nằm cuối cùng trong các mẫu đã đọc.

### Nhóm thanh toán / hóa đơn

**CongNoCA – Khiếu nại thanh toán CA → Work 236** (997 hồ sơ)
- **Nhận:** khách **báo đã thanh toán** và **không có NV kinh doanh nào đang theo**:
  - gửi UNC, ảnh hoặc lệnh chuyển khoản;
  - viết "đã CK", "đã thanh toán, gia hạn giúp";
  - viết "chưa thấy giấy đề nghị thanh toán".
- Áp dụng cho **mọi sản phẩm**: CKS, TVAN, IVAN, eQLHĐ…
- Trả lời mẫu "Hướng dẫn thanh toán phí" mà chỉ có tệp đính kèm, không có chữ, cũng tính là CongNoCA.
- **Không nhận:** nếu **có NV đang theo** thì tạo ICD 136 rồi đóng bằng **CongNo**.

**CongNo – Thắc mắc công nợ → không chuyển Work; tạo ICD 136 cho NV đang theo, rồi đóng hồ sơ** (962 hồ sơ)
- Cùng loại mail như CongNoCA, nhưng **có NV kinh doanh đang xử lý**.
- Gồm cả khách trả lời các mẫu: "Thông báo kết quả đối chiếu công nợ", "Hóa đơn số … đã được phát hành", "Thông báo đơn hàng đang được chuyển đến".
- AI **không** chọn trực tiếp mã này. Bước ICD liên kết mới quyết định.

**MailMTCloi – Mail gửi MTC lỗi → Work 123** (718 hồ sơ)
- **Nhận:**
  - Thư hệ thống **"Thông báo gửi Mã tra cứu Hóa đơn … không thành công"** (khoảng 38%).
  - Khách **đòi xuất, gửi lại hoặc cộng thêm hóa đơn tài chính** (khoảng 54%): "xuất hóa đơn giúp", "chưa nhận được hóa đơn TVAN", "đã CK rồi xuất HĐ hôm nay luôn", "cộng hóa đơn cho chị".
- **Không nhận:** thư báo gửi không thành công kiểu Undelivered hay Returned to Sender. Nhân viên đóng loại này bằng **KXL**.
  - ⚠️ Hiện AI đang chuyển loại này sang Work 123: khoảng 42 mail.

**HOPDONG – Khiếu nại hợp đồng → Work 129** (121 hồ sơ)
- **Nhận:**
  - Hóa đơn Bkav đã xuất bị **sai thông tin, cần điều chỉnh** (địa chỉ, chuyển về công ty mẹ…).
  - Xin **gửi lại hóa đơn cũ** (của năm trước).
  - Hỏi tình trạng **hợp đồng hoặc bản cứng** đã gửi.
  - **Hoàn tiền thừa** (công văn trả lại tiền).
  - Hỏi về **thu hồi CKS**, chuyển nhượng hợp đồng.
  - Phàn nàn **giá**.
  - Phụ lục gia hạn **eContract**.
- **Không nhận:** xuất hóa đơn **lần đầu** → **MailMTCloi**.

### Nhóm kỹ thuật

**HTKT – Hỗ trợ kỹ thuật CKS / IVAN / BHXH → Work 59** (329 hồ sơ)
- **Nhận:**
  - BHXH: hồ sơ bị trả về, không tra cứu được C12, lệch số lao động, mã đơn vị mới.
  - IVAN: cấp lại mật khẩu.
  - Xin giấy chứng nhận CKS.
  - Hỏi "đã chuyển tiền gia hạn rồi sao còn báo gia hạn".
  - Khách để lại SĐT cho kỹ thuật gọi.

**eHDKT – Hỗ trợ kỹ thuật eHĐ → Work 418** (567 hồ sơ)
- **Nhận:**
  - Cấp **PartnerGUID**.
  - Nộp lại tờ khai 01/HĐĐT.
  - Hóa đơn máy tính tiền.
  - Hóa đơn không tra cứu được.
  - Gán sai MST trên hóa đơn **khách tự xuất**.
  - Không tải được hóa đơn đầu vào.
  - Đơn cập nhật thông tin eHĐ.

**HTKT_SuaMau – Sửa mẫu → Work 337** (884 hồ sơ)
- **Nhận:** logo (thêm, đổi, làm chìm, phóng to), số tài khoản hoặc SĐT trên mẫu, đổi loại mẫu. Khách gửi file logo kèm theo thư kỹ thuật.

**KTeQLHD – Hỗ trợ kỹ thuật eQLHĐ** (1 hồ sơ). Hiếm gặp. Tạm gộp vào eHDKT.

**DXLAC – Đã xử lý mail AC, kết thúc** (118 hồ sơ)
- **Nhận:** khách trả lời **thư kỹ thuật** để xác nhận đã xong hoặc cảm ơn, không phát sinh việc mới.

### Nhóm mua / gia hạn: chỉ dùng khi KHÔNG có NV đang theo

| Nhãn → Work | Số hồ sơ | Nhận |
|---|---|---|
| **GHPS** → 119 | 99 | Gia hạn **CKS**: chọn gói, gửi hồ sơ gia hạn, xin thông tin thanh toán |
| **GH_TVAN** → 150 | – | Gia hạn hoặc mua **TVAN** (kê khai thuế). Mã này không có trong danh sách của PhuongDM |
| **MuaCKS** → 64 / 151 | 32 | Muốn mua mới hoặc mua thêm CKS, xin báo giá, hỏi hồ sơ cần chuẩn bị, gửi đơn đăng ký mới |
| **CapLai** → 127 | 30 | Gửi đơn cấp lại CKS kèm ĐKKD và CCCD mới |
| **MuaeHD** → 314 | 20 | Xin báo giá hoặc mua hóa đơn, chọn gói số lượng, mua mẫu đặc thù |
| **Mua_eCT** → 553 | 8 | Mua thêm hoặc gia hạn chứng từ điện tử |
| **MuaIvan** → 298 / 300 | 6 | Mua phần mềm BHXH, xin báo giá mới, xin thông tin chuyển tiền |
| **Mua_eQLHD** → 589 | 3 | Báo giá hoặc mua dịch vụ hóa đơn đầu vào |
| **ChuaNhan** → 135 | 6 | **Giao token**: chưa nhận được, đổi địa chỉ giao, hỏi lịch giao của đơn vị chuyển phát |
| **DaiLy** → 131 | 3 | Muốn làm **CTV hoặc đại lý CA**, hợp tác bán CKS |
| **MuaDLeHD** → 358 | 2 | **Đại lý eHĐ**: đề xuất làm đại lý phân phối eHĐ, đại lý nhờ gia hạn hóa đơn mẫu cho khách |

**CXL_136 – Việc kinh doanh nhưng không tìm được NV → Work 136** (162 hồ sơ)
- Mail mua hoặc gia hạn (chọn gói eHĐ, eQLHĐ, IVAN, gửi hồ sơ gia hạn) mà NV ghi "**không chọn được ACC**". Nghĩa là biết đây là việc kinh doanh nhưng không xác định được NV nào đang theo.
- Hay gặp chữ ký CTV như "LamPP_CTV".
- AI hiện **chưa có** đường này, nên đang chuyển theo nhãn sản phẩm.

### Nhóm đóng hồ sơ

**KXL – Không xử lý → đóng** (639 hồ sơ)
- **Nhận:**
  - Cảm ơn, "đã thấy báo giá".
  - **Quảng cáo, mời hội thảo, chào hàng** (VINASA, ASOCIO, logistics…).
  - **Mail lừa đảo** gửi thẳng vào hòm thư ("Action Required: Customer ID Verification").
  - **Thư báo gửi không thành công** (Undelivered, 系统退信), **auto-reply**.
  - Nhà cung cấp gửi hóa đơn cho Bkav.
  - Trả lời mẫu thư mà **không có nội dung**.

**XTT – Thư không rõ nội dung hoặc không có thông tin** (12 hồ sơ)
- "Được gửi từ iPhone", "KH gửi thư không rõ nội dung", khách hỏi lại về giấy tờ mà thiếu thông tin. Hiếm gặp.

**Huy – Khách báo hủy dịch vụ CKS hoặc TVAN** (2 hồ sơ). Hiếm gặp.

**GiaMao – Cảnh báo giả mạo → Work 400:** PhuongDM **không dùng lần nào**. Mail lừa đảo gửi thẳng vào hòm thư đều đóng KXL. Đã chốt:
- **Giữ nhãn**, nhưng thu hẹp lại: chỉ dùng khi **khách báo hoặc hỏi** về một mail, SMS hay cuộc gọi giả danh Bkav.
- Mail lừa đảo gửi thẳng vào hòm thư ("Reset Password", "Sharepoint"…) → **KXL**.

## 3. Thay đổi so với cấu hình AI hiện tại

1. **MailMTCloi:**
   - Bỏ thư báo gửi không thành công kiểu Undelivered → **KXL**.
   - Thêm khách đòi xuất hoặc gửi lại hóa đơn → **MailMTCloi**.
2. **CongNoCA:** nhận "đã thanh toán" cho **mọi sản phẩm**, không chỉ CKS.
3. **HOPDONG:** thêm điều chỉnh hóa đơn, gửi lại hóa đơn cũ, hoàn tiền, phàn nàn giá, eContract.
4. **GHPS / GH_TVAN:** giữ nguyên. TVAN về Work 150, CKS về Work 119 (Q3).
5. **KXL:** thêm mail lừa đảo, quảng cáo, thư báo gửi không thành công.
6. Có thể thêm các nhãn **MuaDLeHD**, **Huy**, **XTT**. Ít hồ sơ nên làm sau cũng được.

## 4. Câu hỏi

**Q1 – ĐÃ CHỐT (05/11).** Mail "đã thanh toán, xuất hóa đơn giúp" chia như sau:
- Mail **chủ yếu báo đã trả tiền** (UNC, đã CK, gia hạn giúp) → **CongNoCA**.
- Mail **chủ yếu đòi hóa đơn** (xuất, gửi lại, chưa nhận được hóa đơn) → **MailMTCloi**.

**Q2 – ĐÃ CHỐT (05/11).**
- **Giữ nhãn GiaMao**, chỉ dùng khi khách báo hoặc hỏi về mail giả danh Bkav.
- Mail lừa đảo gửi thẳng vào hòm thư → **KXL**.

**Q3 – ĐÃ CHỐT (05/11).**
- Gia hạn **TVAN** → **GH_TVAN (Work 150)**.
- Gia hạn **CKS** → **GHPS (Work 119)**.
- Giữ nguyên như AI đang làm. GHPS **không** nhận TVAN.
