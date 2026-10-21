# THIẾT KẾ "CẤU HÌNH CHẤM" - RÀ SOÁT LOG CUỘC GỌI CHO NHIỀU PHÒNG BAN (Task 7 / 7.1)

> Bản 2 - 12/10/2026 (thay bản 09/10). Hướng mới theo trao đổi 12/10: **người dùng tự thêm cột đầu ra, mỗi cột có
> prompt / điều kiện riêng để AI đánh giá**. Bản nháp để duyệt, CHƯA code.
> Mục tiêu: gửi tool cho nhiều phòng ban (HTKT, Kinh doanh, Công nợ hồ sơ, Mời gia hạn...), mỗi phòng tự định nghĩa
> file Excel kết quả có những cột nào và AI chấm từng cột theo điều kiện gì - không phải sửa code, không build lại.

---

## 1. Đã chốt

| Nội dung | Quyết định |
|---|---|
| Đầu vào Task 7 / 7.1 | Giữ nguyên như hiện tại (quét voiprecord / chọn file, tra NKXL trên CCS) |
| Cột cố định | **Acc**, **Link log** (Task 7: link ghi âm; Task 7.1: tên file), **Bóc băng hội thoại** |
| Cột tự thêm | Nút **Thêm cột**: tên cột + prompt / điều kiện đánh giá (không bắt buộc) |
| Cột không có prompt | AI đóng vai **nhân viên hậu kiểm**, tự hiểu theo tên cột, tự phân loại / tự đánh giá |
| Kiểu cột | **Đánh giá** / **Phân loại** / **Nhận xét** (mục 3.3) |
| Kết luận cột Đánh giá | ĐẠT / KHÔNG ĐẠT / KHÔNG PHÁT SINH / **CHƯA ĐỦ CĂN CỨ** |
| Chống suy đoán | AI chỉ dựa vào nội dung nghe được; KHÔNG ĐẠT mà không có trích dẫn -> tool tự đổi thành CHƯA ĐỦ CĂN CỨ |
| Dẫn chứng | Trích nguyên văn + **mốc thời gian**: `[01:12] NV: "Chị để em nói đã"`; bóc băng cũng có mốc từng câu |
| Điểm | Mỗi cột Đánh giá có "Điểm trừ nếu KHÔNG ĐẠT" + ô "Lỗi nghiêm trọng"; Điểm = 100 - tổng trừ; không cột nào có điểm -> không có cột Điểm / Xếp loại |
| Cột hệ thống | Bật / tắt: NKXL (CCS), Link hồ sơ CCS, Điểm, Xếp loại, Lỗi trừ điểm, Kết luận chung |
| Task 7 và 7.1 | (Chốt lại 12/10) **Mỗi task chọn cấu hình riêng**, chạy độc lập; task dùng mọi cột đang **Bật** của cấu hình đã chọn (bỏ ô tick Task 7 / 7.1 từng cột, thay bằng ô Bật / Tắt) |
| Số cấu hình | **Nhiều cấu hình**, đặt tên, chọn qua lại trên card (vd "HTKT Phòng 1", "Gia hạn CKS") |
| Bối cảnh chung | Có ô **"Bối cảnh / quy định chung"** áp dụng cho mọi cột |
| Trình bày Excel | Mỗi cột 1 ô gộp: dòng đầu là kết luận (tô màu), sau đó nhận xét + dẫn chứng |
| Nhật ký các phòng | Mọi phòng ghi NKXL trên CCS -> dùng chung cách tra hiện tại |
| Chiều gọi | Kinh doanh, công nợ chủ yếu **gọi ra**; tên file `20260915_101332_4263_010961582629` (máy lẻ trước = gọi ra) |
| Bản gửi đi | Bản đầy đủ; máy mới không tự nạp danh sách NV Phòng 1 |
| Ai sửa cấu hình | Tool chỉ quản lý dùng -> không khóa PIN |
| Sheet tổng hợp | Đã chốt 12/10 - mục 3.8 (tự sinh theo cột; làm luôn ở đợt 1) |
| Gộp nhiều lần chạy trong tháng | **Chưa làm** - mỗi lần chạy 1 file riêng; cần thì yêu cầu sau |
| Lịch sử kết quả | Lưu lịch sử để tra cứu + xuất lại Excel (mục 3.9): giữ **12 tháng**, hiện dung lượng để người dùng tự xóa bớt; tra cứu **theo ngày (chính) + NV + SĐT + danh sách lần chạy** |

---

## 2. Khái niệm "Cấu hình chấm"

**Cấu hình chấm** = 1 bộ thiết lập đầy đủ để chấm 1 loại cuộc gọi, lưu thành 1 file `.cauhinh.json`:
- Mỗi máy có **nhiều cấu hình**; card Task 7 và card Task 7.1 **mỗi card có ô chọn cấu hình riêng** (chốt 12/10: 2 task chạy độc lập 2 loại cuộc gọi, vd Task 7 = "HTKT Phòng 1", Task 7.1 = "Hậu kiểm KD").
- Nút **Nhập / Xuất** để gửi cấu hình cho người khác / phòng khác (không chứa key, mật khẩu).
- Lưu tại `%APPDATA%\PPC_Tool\cau_hinh_cham\`; kèm theo tool có các cấu hình mẫu.

### 2.1. Một cấu hình gồm
```
1. Thông tin         tên, phòng ban, mô tả, phiên bản (tự tăng khi Lưu)
2. Nhân viên         acc, máy lẻ, số log, SĐT chỉ định (như bảng NV Task 7 hiện nay)
3. Nguồn cuộc gọi    chiều gọi (vào / ra / cả hai), ca làm, dung lượng file, có tra NKXL không
4. Bối cảnh chung    ô chữ: quy định / kiến thức áp dụng cho mọi cột
5. Danh sách cột     các cột tự thêm (tên, kiểu, prompt / điều kiện, điểm trừ, nghiêm trọng)
                     + ô Bật / Tắt từng cột (tắt = tạm không chấm, giữ prompt)
6. Cột hệ thống      bật / tắt NKXL, Link CCS, Điểm, Xếp loại, Lỗi trừ điểm, Kết luận chung
7. Chấm điểm         thang xếp loại (vd 90 / 75 / 60), tên xếp loại khi dính lỗi nghiêm trọng
```

---

## 3. Chi tiết

### 3.1. Bối cảnh chung (không bắt buộc)
Viết 1 lần, AI áp dụng cho mọi cột. Ví dụ Phòng 1:
> Các dịch vụ của Bkav: CKS, IVAN, TVAN, Hóa đơn điện tử, Hợp đồng điện tử.
> Quy chuẩn lời chào tổng đài: đầu cuộc "Em chào anh/chị..." hoặc "Alo Bkav xin nghe"; cuối cuộc "Em chào anh/chị".
> KH dùng dịch vụ của bên khác (vd Ban Cơ yếu): NV không bắt buộc tư vấn cách liên hệ bên đó.

**Tool tự thêm sẵn** (người dùng không cần viết, không sửa được): chỉ dựa vào nội dung nghe được; mọi kết luận KHÔNG ĐẠT
phải có trích dẫn + mốc thời gian; không rõ -> CHƯA ĐỦ CĂN CỨ; tình huống không xảy ra -> KHÔNG PHÁT SINH; không tự đặt
thêm yêu cầu ngoài điều kiện đã khai; bóc băng trước rồi mới đánh giá.

### 3.2. Cột tự thêm
| Trường | Ý nghĩa | Ví dụ |
|---|---|---|
| Tên cột | Tiêu đề cột Excel | "Thái độ" |
| Kiểu | Đánh giá / Phân loại / Nhận xét | Đánh giá |
| Prompt / điều kiện | Không bắt buộc. Trống -> AI tự đánh giá theo góc nhìn nhân viên hậu kiểm | "KHÔNG ĐẠT khi: cáu gắt, to tiếng, mỉa mai, chen lời KH, đổ lỗi cho KH. ĐẠT khi lịch sự, kiên nhẫn" |
| Giá trị (kiểu Phân loại) | Danh sách để chọn; trống -> AI tự ghi | CKS / IVAN / TVAN / Hóa đơn / Hợp đồng / Khác |
| Điểm trừ nếu KHÔNG ĐẠT | Chỉ kiểu Đánh giá; trống = không tính điểm | 30 |
| Lỗi nghiêm trọng | Tick -> dính lỗi này thì xếp loại "Không đạt - <tên cột>" dù điểm bao nhiêu | ✓ |
| Bật / Tắt | Tắt = tạm không chấm / không xuất cột (prompt vẫn giữ) | Bật |
| Thứ tự | Nút lên / xuống | |

### 3.3. Kiểu cột và kết quả AI trả về
| Kiểu | Kết quả trong ô Excel |
|---|---|
| **Đánh giá** | Dòng 1: **ĐẠT / KHÔNG ĐẠT / KHÔNG PHÁT SINH / CHƯA ĐỦ CĂN CỨ** (tô xanh / đỏ / xám / vàng). Sau đó: nhận xét ngắn; mỗi lỗi 1 dòng `Dẫn chứng: [01:12] NV: "Chị để em nói đã"`. Có điểm trừ thì ghi `(-30)` |
| **Phân loại** | Giá trị chọn (vd `IVAN`) + 1 dòng lý do ngắn |
| **Nhận xét** | Đoạn chữ ngắn, có trích dẫn khi nêu ý cụ thể |

Ví dụ ô "Thái độ":
```
KHÔNG ĐẠT (-30)
NV chen lời KH 2 lần khi KH đang trình bày lỗi.
Dẫn chứng: [01:12] NV: "Chị để em nói đã"
Dẫn chứng: [02:40] NV: "Không phải thế chị ơi"
```

### 3.4. Điểm và xếp loại
- `Điểm = max(0, 100 - tổng điểm trừ các cột KHÔNG ĐẠT)`; KHÔNG PHÁT SINH và CHƯA ĐỦ CĂN CỨ không trừ.
- Chỉ tính các cột **đang xuất ở task đó** (Task 7 và 7.1 có thể ra điểm khác nhau nếu chọn cột khác nhau).
- Thang xếp loại khai trong cấu hình (mặc định 90 XUẤT SẮC / 75 ĐẠT / 60 CẦN CẢI THIỆN / dưới 60 KHÔNG ĐẠT).
- Có cột "Lỗi nghiêm trọng" bị KHÔNG ĐẠT -> xếp loại `KHÔNG ĐẠT - <tên cột>` (vd "KHÔNG ĐẠT - Thái độ").
- Tool tự tính, không dùng điểm AI tự cộng -> chấm lại cùng 1 cuộc ra cùng điểm (nếu AI kết luận như nhau).

### 3.5. Cột hệ thống (tool tự điền, bật / tắt riêng cho Task 7 và 7.1)
NKXL (nội dung lấy từ CCS) · Link hồ sơ CCS · Điểm · Xếp loại · Lỗi trừ điểm (tên cột bị KHÔNG ĐẠT + điểm) · Kết luận chung (AI tóm tắt 1-2 câu).

### 3.6. Thứ tự cột trong file Excel
`Acc | Link log | Bóc băng | <các cột tự thêm theo thứ tự đã xếp> | <cột hệ thống đang bật>`
Dòng AI lỗi / chưa chấm: vẫn tô hồng, ghi "cần chấm tay" (như hiện tại).

### 3.8. Sheet tổng hợp (tự sinh theo cấu hình cột) - đã chốt 12/10
**Sheet "Tổng hợp"**:
1. Thông tin lần chạy: cấu hình + phiên bản, Task 7 / 7.1, kỳ chấm, thời điểm chạy, model AI, tổng log, số log chấm tay, chi phí ước tính.
2. Theo NV (+ dòng TOÀN PHÒNG): Số log · Chấm tay · Điểm TB / thấp / cao · số log mỗi xếp loại · Lỗi nghiêm trọng ·
   mỗi cột Đánh giá 1 cột dạng `đạt / có phát sinh` (vd `3/4`, tô màu theo tỷ lệ) · Lỗi hay gặp. Không cột nào tính điểm -> bỏ các cột điểm.
3. Theo cột đánh giá: Cột · Điểm trừ · ĐẠT · KHÔNG ĐẠT · KHÔNG PHÁT SINH · CHƯA ĐỦ CĂN CỨ · Tỷ lệ đạt · NV mắc lỗi.
   **Tỷ lệ đạt = ĐẠT / (ĐẠT + KHÔNG ĐẠT)** - không tính KHÔNG PHÁT SINH và CHƯA ĐỦ CĂN CỨ vào mẫu số.
4. Theo cột phân loại: mỗi cột 1 bảng nhỏ - giá trị · số cuộc · %.

**Sheet "Cần xem lại"**: NV · Link log · Điểm · Lý do · Link CCS. Lý do: lỗi nghiêm trọng (tên cột + dẫn chứng) / có cột
CHƯA ĐỦ CĂN CỨ / điểm dưới mức ĐẠT (xếp loại CẦN CẢI THIỆN trở xuống) / AI lỗi - chấm tay.

### 3.9. Lịch sử kết quả (tra cứu + xuất lại) - đã chốt 12/10
- Mỗi log chấm xong lưu ngay vào CSDL (SQLite) trong `%APPDATA%\PPC_Tool\` (chỉ chữ: thông tin cuộc gọi, NKXL, bóc băng,
  kết quả từng cột, điểm; KHÔNG lưu file ghi âm) + bản chụp cấu hình lúc chấm -> xuất lại ra đúng file như lần đầu.
- Ước tính ~10-15 KB / log (1.000 log / tháng ≈ 10-15 MB).
- Giữ **12 tháng** (tự xóa phần cũ hơn); cửa sổ hiện dung lượng đang dùng + nút xóa (theo lần chạy được chọn / cũ hơn N tháng).
- Cửa sổ "📜 Lịch sử chấm" (nút trên card Task 7):
  - bộ lọc **khoảng ngày** (mặc định 7 ngày gần nhất) + NV + SĐT + cấu hình + Task 7 / 7.1;
  - tab "Lần chạy": ngày giờ · task · cấu hình · số log · chấm tay -> **Xuất lại Excel** (đủ 3 sheet) / Xóa;
  - tab "Cuộc gọi": từng cuộc đã chấm (ngày gọi · NV · SĐT · điểm · xếp loại) -> xem chi tiết kết quả từng cột, mở link log / CCS;
    chọn nhiều cuộc -> xuất Excel các cuộc đã chọn.
- Gộp với lịch sử "đã chấm" (task7_reviewed.json, chuyển dữ liệu cũ sang) để không bốc lại cuộc đã chấm.

### 3.7. Khung kết quả AI (cố định trong code, tự sinh từ danh sách cột)
```json
{
  "transcript": "[00:03] NV: Alo Bkav xin nghe...\n[00:06] KH: ...",
  "cot": {
    "c1": {"ket_luan": "KHÔNG ĐẠT", "nhan_xet": "...", "dan_chung": [{"moc": "01:12", "trich": "NV: Chị để em nói đã"}]},
    "c2": {"gia_tri": "IVAN", "ly_do": "..."},
    "c3": {"nhan_xet": "..."}
  },
  "ket_luan_chung": "..."
}
```
Gemini: tool sinh cấu trúc ép buộc đúng các cột / giá trị cho phép. OpenAI: mô tả trong prompt + đọc JSON linh hoạt.

---

## 4. Giao diện

### 4.1. Card Task 7
`Cấu hình chấm: [HTKT Phòng 1 ▼]  [⚙ Sửa]  [＋ Tạo mới]  [📥 Nhập]  [📤 Xuất]` (thay nút "⚙ Cài đặt Log & NV" hiện tại).

### 4.2. Cửa sổ "Sửa cấu hình chấm" (mỗi tab có ❓ Hướng dẫn)
| Tab | Nội dung |
|---|---|
| 1. Thông tin | tên, phòng ban, mô tả |
| 2. Nhân viên | bảng NV như hiện tại + AI chấm song song |
| 3. Nguồn cuộc gọi | chiều gọi, ca, dung lượng, tra NKXL bật / tắt |
| 4. Bối cảnh chung | ô chữ lớn |
| 5. Cột đánh giá | bảng cột: Tên · Kiểu · Điểm trừ · Nghiêm trọng · ✓Task 7 · ✓Task 7.1 · [Sửa] [✖] [↑] [↓]; nút **＋ Thêm cột** -> hộp nhập tên, kiểu, prompt / điều kiện, giá trị, điểm trừ |
| 6. Cột hệ thống & điểm | bật / tắt cột hệ thống cho từng task; thang xếp loại |
| 7. Xem prompt | prompt đầy đủ sẽ gửi AI (để kiểm tra) + ước tính chi phí mỗi log |

Kiểm tra khi Lưu: tên cột không trùng / không trống; kiểu Phân loại có giá trị thì ≥ 2 giá trị; điểm trừ 1-100;
thang xếp loại giảm dần; mỗi task có ít nhất 1 cột (cột tự thêm hoặc cột hệ thống).

### 4.3. Task 7.1 (đầu vào giữ nguyên, bổ sung)
- Gộp 2 file của cùng 1 cuộc (`...629.wav` và `...629-..._OTXT.wav`).
- File đã đổi tên (vd `log.wav`): bảng `File | NV | SĐT KH | Ngày giờ` để điền tay; thiếu SĐT -> không tra NKXL, không coi là lỗi của NV.

---

## 5. Chuyển đổi cho Phòng 1 (không gián đoạn)
Lần đầu chạy bản mới (máy đã có cấu hình Task 7 cũ) -> tự tạo cấu hình **"HTKT Phòng 1"** từ cách chấm hiện tại:

| Cột | Kiểu | Điểm trừ | Nghiêm trọng | Điều kiện lấy từ |
|---|---|---|---|---|
| Thái độ | Đánh giá | 30 | ✓ | TD1 thái độ thiếu tôn trọng |
| Nhiệt tình | Đánh giá | 10 | | TD2 uể oải, thờ ơ |
| Để KH chờ im lặng | Đánh giá | 10 | | TD3 dead air |
| Đồng cảm khi KH bức xúc | Đánh giá | 5 | | TD4 |
| Lời chào đầu | Đánh giá | 5 | | GT1 + quy chuẩn lời chào |
| Lời chào kết thúc | Đánh giá | 5 | | GT2 |
| Remote bảo mật | Đánh giá | 10 | | GT3 |
| Chốt vấn đề | Đánh giá | 10 | | GT4 |
| Chuyên môn | Đánh giá | 20 | | CM1 / CM2 (gộp: sai chuyên môn -20, chưa tối ưu ghi nhận xét) |
| Dịch vụ phát sinh | Phân loại | | | CKS / IVAN / TVAN / Hóa đơn / Hợp đồng / Khác |
| NKXL đầy đủ | Đánh giá | 5 | | quy chuẩn NKXL 5 mục |
| NKXL đúng cuộc gọi | Đánh giá | 15 | | NK1 / NK3 |

Bối cảnh chung = quy chuẩn lời chào + danh sách dịch vụ + lưu ý KH dùng dịch vụ bên khác.
(Bảng trên là đề xuất - người dùng duyệt / sửa lại khi làm.)

---

## 6. Ví dụ cấu hình "Hậu kiểm Kinh doanh" (gọi ra) - mẫu để phòng KD sửa theo
Bối cảnh chung: bảng giá, chương trình khuyến mãi (kèm ngày hiệu lực), chính sách được / không được cam kết, kịch bản chuẩn.

| Cột | Kiểu | Điểm trừ | Nghiêm trọng |
|---|---|---|---|
| Chào hỏi, xưng danh, nêu mục đích | Đánh giá | 5 | |
| Khai thác nhu cầu | Đánh giá | 10 | |
| Tư vấn đúng sản phẩm / gói | Đánh giá | 15 | |
| Báo giá, chính sách đúng quy định | Đánh giá | 25 | ✓ |
| Xử lý từ chối | Đánh giá | 15 | |
| Giữ chân KH | Đánh giá | 15 | |
| Chốt bước tiếp theo | Đánh giá | 10 | |
| Giọng điệu nhẹ nhàng, không ép mua | Đánh giá | 30 | ✓ |
| Loại cuộc gọi | Phân loại | | (Chào mới / Gia hạn / Chăm sóc / Giữ chân / Báo giá / Khác) |
| Kết quả cuộc gọi | Phân loại | | (Chốt đơn / Hẹn gọi lại / Gửi báo giá / Phân vân / Từ chối) |
| Lý do KH từ chối / phân vân | Phân loại | | (Giá cao / Dùng đối thủ / Chưa có nhu cầu / Không hài lòng dịch vụ / Khác / Không có) |
| Nguy cơ mất KH | Phân loại | | (Cao / Trung bình / Thấp) |
| Đề xuất coaching | Nhận xét | | |

---

## 7. Chia đợt (bản 2)

| Đợt | Nội dung | Kết quả |
|---|---|---|
| **1. Cấu hình cột** | Nhiều cấu hình + chọn trên card + Nhập / Xuất; tab Thông tin / Nhân viên / Nguồn / Bối cảnh chung / **Cột đánh giá** / Cột hệ thống & điểm / Xem prompt; AI chấm theo danh sách cột (3 kiểu, 4 mức kết luận, dẫn chứng + mốc thời gian, bóc băng có mốc); Excel sinh cột theo cấu hình, chọn cột riêng cho Task 7 / 7.1; **sheet "Tổng hợp" + "Cần xem lại"** (mục 3.8); **lưu lịch sử kết quả + cửa sổ Lịch sử chấm / xuất lại** (mục 3.9); tự tạo cấu hình "HTKT Phòng 1" | Mỗi phòng tự thêm cột + điều kiện; Phòng 1 chạy tương đương hiện tại |
| **2. Hoàn thiện đầu vào / chấm thử** | Task 7.1: bảng NV / SĐT / ngày giờ ngay trên card (tự điền theo tên file, điền tay cho file đổi tên), gộp file trùng; lọc chiều gọi (gọi ra / vào) + cột Excel "Chiều gọi" + báo AI chiều gọi; **NV + ca / dung lượng / chiều gọi nằm trong từng cấu hình** (tab "Nhân viên & nguồn gọi", Xuất cấu hình không kèm NV); nút **🧪 Chấm thử 1 file** (NKXL dán tay, không bắt buộc) - chốt 12/10, đã code | Phòng gọi ra (KD, công nợ) dùng được; thử điều kiện cột dễ dàng |
| **3. Đóng gói** | Cấu hình mẫu KD / Công nợ / Gia hạn; **lịch sử phiên bản cấu hình** (đã code 12/10: 🕘 Phiên bản trong cửa sổ Sửa cấu hình - danh sách tự ghi thay đổi, 👁 Xem đầy đủ + tô màu chỗ khác bản đang dùng, ↩ Khôi phục thành phiên bản mới, giữ NV & nguồn gọi, 30 bản); máy mới không nạp NV Phòng 1; build | Gửi tool cho các phòng |

Mỗi đợt xong: chạy thử bằng python. Xong cả 3 đợt mới build exe.

---

## 8. Rủi ro / lưu ý
| Rủi ro | Xử lý |
|---|---|
| Cột không có điều kiện -> AI tự hiểu, có thể chấm chưa đúng ý phòng | Tab Xem prompt + Chấm thử; khuyến khích ghi vài dòng điều kiện |
| Nhiều cột -> câu trả lời AI dài, chậm và tốn hơn | Ước tính chi phí ở tab Xem prompt; mỗi cột nhận xét ngắn |
| Mốc thời gian do AI ước tính | Ghi chú "mốc thời gian ước tính, có thể lệch vài giây" ở đầu cột Bóc băng |
| Cấu hình đổi giữa tháng -> các file Excel khác cột nhau | File ghi tên + phiên bản cấu hình đã dùng |
| Model dự phòng không nhận cấu trúc ép buộc | Đã có: tự gửi lại không ép cấu trúc |
