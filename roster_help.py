"""
Hướng dẫn sử dụng task 2.3 Xếp lịch trực Phòng 1 (nút '❓ Hướng dẫn' trên thanh tab của cửa sổ xếp lịch).
Cách viết nội dung: '# ' = tiêu đề lớn, '## ' = tiêu đề nhỏ, dòng bắt đầu 'VD' / '➜' = ví dụ (tô màu), '⚠' = lưu ý.
"""

TOPICS = ["Quy trình chung", "Xếp lịch", "Kéo thả T7-CN", "Phân việc T7-CN", "Lịch trực Lễ", "Thống kê", "NV Phòng 1", "Ca trực"]

SUMMARY = {
    "Quy trình chung": "Cấu hình 1 lần (NV Phòng 1, Ca trực) -> mỗi tuần: Xếp lịch -> sửa -> Xuất ảnh gửi NV -> Nhập CCS -> Chốt. "
                       "Đợt lễ: tab Lịch trực Lễ. Bấm để xem chi tiết + ví dụ.",
    "Xếp lịch": "Chọn tuần -> khai nghỉ phép / đổi lịch -> (Đề xuất số người) -> 🎲 Xếp tự động -> sửa -> 🖼 Xuất ảnh -> "
                "⬆ Nhập CCS -> ✔ Chốt lịch. Bấm để xem chi tiết + ví dụ.",
    "Kéo thả T7-CN": "Kéo tên sang ca khác = chuyển ca; giữ Ctrl khi thả = thêm (làm cả 2 ca); ✖ = bỏ; chọn việc chính và "
                     "+Chat / +Mail ngay trên thẻ. Bấm để xem chi tiết + ví dụ.",
    "Phân việc T7-CN": "Mỗi người trong mỗi ca Thứ 7 / CN: việc chính (dòng trên ảnh) + kiêm Chat / Mail. Bấm để xem chi tiết.",
    "Lịch trực Lễ": "Import file của phòng (số lượng hoặc đã xếp tên) -> Xếp -> Ảnh -> Nhập CCS -> Chốt; sau lễ: 📈 Số liệu đợt lễ. "
                    "Bấm để xem chi tiết + ví dụ.",
    "Thống kê": "Đọc lịch CCS N tuần trước -> đếm mỗi NV đã làm mỗi ca bao nhiêu lần. Bấm để xem chi tiết.",
    "NV Phòng 1": "Danh sách NV, nhóm Chẵn / Lẻ đi Thứ 7, việc làm được (Nghe / Gọi / Mail / Chat), phụ trách, mốc luân phiên.",
    "Ca trực": "Mỗi ca: ngày áp dụng, loại ca, dòng ca CCS, ca bộ chia việc, số người, ai được xếp. Bấm để xem chi tiết + ví dụ.",
}

HELP = {}

HELP["Quy trình chung"] = """# QUY TRÌNH CHUNG - XẾP LỊCH TRỰC PHÒNG 1

## 1. Cấu hình (làm 1 lần, sửa khi có thay đổi)
1. Tab NV Phòng 1: danh sách NV, mỗi người thuộc nhóm Chẵn hay Lẻ (đi làm Thứ 7 xen kẽ), làm được việc gì (Nghe / Gọi đi / Mail / Chat), 2 người phụ trách, mốc luân phiên.
2. Tab Ca trực: các ca cần xếp (Thứ 7, Chủ nhật, Thứ 2-6, Ngày lễ), mỗi ca chọn dòng ca CCS + ca bộ chia việc + số người + tick những ai được xếp.
3. Bấm 💾 Lưu cấu hình.
⚠ Tài khoản CCS lấy ở ⚙ CÀI ĐẶT CHUNG của tool chính; mật khẩu MySQL ở card 2.1 > ⚙ Cài đặt MySQL.

## 2. Mỗi tuần (thường làm giữa tuần, trước Thứ 7)
1. Tab Xếp lịch: chọn tuần cần xếp.
2. Khai nghỉ phép, đổi lịch Thứ 7 (nếu có).
3. (Tuỳ chọn) 📊 Đề xuất số người -> Áp dụng.
4. 🎲 Xếp tự động.
5. Sửa ở tab Kéo thả T7-CN (đổi người, việc chính, +Chat / +Mail).
6. 🖼 Xuất ảnh T7-CN -> 📋 Copy ảnh -> dán vào nhóm Vala / Zalo gửi NV.
7. ⬆ Nhập lên CCS -> tool ghi xong tự bấm 'Gửi thông báo tới Acs' (chờ + thử lại; không được thì báo để bấm tay).
8. ✔ Chốt lịch (bấm sau cùng; sửa lại thì chốt lại).
VD: hôm nay Thứ 4 08/10/2026 -> chọn tuần 05/10 - 11/10 -> tool xếp Thứ 7 10/10, Chủ nhật 11/10 và ca trực Thứ 2-6 từ 12/10 đến 16/10.

## 3. Sau Thứ 7
Chạy task 2.1 'Số liệu HTKH Thứ 7' ở tool chính như thường: ô NV Nghe / NV Gọi tự điền theo lịch đã ✔ Chốt (thực tế khác thì sửa tay trên sheet).

## 4. Đợt lễ
Dùng tab Lịch trực Lễ (xem mục 'Lịch trực Lễ'). Ngày lễ rơi vào tuần đang xếp thì tab Xếp lịch tự bỏ qua ngày đó.

## 5. Mẹo
➜ Rê chuột lên bất kỳ chữ / nút nào để xem giải thích ngắn.
➜ Thanh trên cùng cho biết thao tác đang chạy, bao lâu, đang chờ gì; chữ vàng 'đang chờ phản hồi' = CCS / MySQL đang xử lý, chưa phải treo.
➜ Mở lại cửa sổ: tuần đã chốt thì tool tự nạp lại lịch đã chốt (không phải xếp lại).
"""

HELP["Xếp lịch"] = """# TAB XẾP LỊCH

## Tool xếp những gì?
Chọn 1 tuần ở ô 'Tuần xếp lịch' -> tool xếp 3 phần:
1. Thứ 7 của tuần đó: nhóm Chẵn / Lẻ đến lượt (đã tính đổi lịch), phụ trách không bị xếp ca.
2. Chủ nhật của tuần đó: xoay vòng theo danh sách ca (người làm CN tuần trước nhường người kế tiếp).
3. Ca trực Thứ 2 - Thứ 6 của tuần LIỀN SAU: chọn ngẫu nhiên trong danh sách ca.
VD: chọn 'Tuần 41 · 05/10 – 11/10/2026' -> Thứ 7 10/10, CN 11/10 và Thứ 2-6 từ 12/10 đến 16/10.

## Thứ 7 xếp thế nào?
1. Xếp đủ số người các ca riêng trước: Trực sớm -> Ca 4 / tối -> Chiều 13h-17h (ai làm ca ít hơn mấy tuần gần đây dễ được chọn hơn).
2. Ai còn lại làm hành chính sáng 8h-12h (không nhập CCS).
3. Sáng còn thiếu so với số cần -> lấy thêm người ca Chiều làm cả ngày (nhãn 'cả ngày' trên ảnh).
4. Người buổi SÁNG làm Gọi đi mà làm cả ngày -> KHÔNG nhập ca chiều lên CCS (để CCS vẫn chia việc gọi đi buổi sáng); ảnh có nhãn 'PT xếp ca chiều' + dòng nhắc đỏ để phụ trách tự xếp cuối buổi sáng.

## Nghỉ phép
Chọn ngày + NV -> ＋ Thêm (lưu luôn). Người nghỉ ngày nào thì không được xếp ca nào ngày đó. Khai TRƯỚC khi bấm Xếp tự động (khai sau thì xếp lại).
VD: ThuyTRT xin nghỉ Thứ 7 10/10 -> chọn 'Thứ 7 10/10' + ThuyTRT -> ＋ Thêm -> 🎲 Xếp tự động.

## Đổi lịch Thứ 7 (2 người đổi lượt cho nhau)
Chọn tuần -> NV hay Phụ trách -> người đến lượt (nghỉ) -> người nhóm kia (làm thay) -> ＋ Thêm. Tuần LIỀN SAU tool tự trả lượt.
VD: tuần 40 (Thứ 7 03/10, nhóm Chẵn) AnhBTVd nghỉ, HungNHH (nhóm Lẻ) làm thay -> tuần 41 (10/10, nhóm Lẻ) tool tự cho HungNHH nghỉ, AnhBTVd làm lại. Kết quả: mỗi người có 1 lần làm 2 Thứ 7 liền nhau, tổng số Thứ 7 vẫn bằng nhau.

## Số người lần này
Mặc định theo tab Ca trực, sửa ở đây chỉ cho lần xếp này. 'Thứ 7 hành chính sáng' là số TỐI THIỂU buổi sáng (tính cả người trực sớm).

## 📊 Đề xuất số người
Dựa vào 3 Thứ 7 ngày thường gần nhất (MySQL) + NV Nghe trên Google Sheet 2.1 -> đề xuất NV Nghe / Gọi / Chat / Mail từng buổi để tỷ lệ đáp ứng ≥ 95%. Thứ 7 sát hạn kê khai / cuối tháng thì nhân mức tăng học từ các lần cùng loại; không đủ dữ liệu thì ghi 'chưa xác định được' (không đoán). Bấm Áp dụng để điền vào ô số người.
VD: đề xuất 'Sáng: 5 Nghe + 1 Gọi + 1 Chat (làm chính) + 1 Mail (làm chính)' -> Áp dụng -> ô hành chính sáng = 8.

## Tăng cường cả bộ phận
Tick khi Thứ 7 tải cao: nhóm tuần này -> trực sớm / Ca 4 như thường, còn lại TẤT CẢ vào ca Chiều (cả ngày, nhập CCS); nhóm nghỉ -> đi buổi sáng (nhãn 'tăng cường', không nhập CCS). Ai xin không đi thì bỏ ở tab Kéo thả.

## Các nút
➜ 🎲 Xếp tự động: tạo bản nháp mới (bấm lại = xếp lại từ đầu, mất phần đã sửa).
➜ 📂 Mở lịch đã chốt: nạp lại lịch đã chốt để sửa / xuất ảnh / nhập CCS.
➜ 🖼 Xuất ảnh T7-CN / 📋 Copy ảnh: ảnh gửi NV (mỗi lần xuất 1 file mới kèm giờ).
➜ 📄 Xuất Excel: bảng nháp ra Excel.
➜ ⬆ Nhập lên CCS: chỉ THÊM người, không xóa; NV / ô lỗi thì ghi log và làm tiếp; cuối log có 'DANH SÁCH CẦN KIỂM TRA TAY'. Mỗi ô ~2 giây.
➜ ✔ Chốt lịch: lưu lịch chính thức (task 2.1 lấy NV Nghe / Gọi, các lần xếp sau dựa vào để cân đối). Bấm SAU CÙNG.
➜ ⏹ Dừng: dừng thao tác đang chạy với CCS sau bước hiện tại.
⚠ Bảng nháp sửa tay được trực tiếp trong từng ô (mỗi NV 1 dòng).
## Bảng lịch tuần (bản nháp)
➜ Bảng có kẻ ô. Hàng tiêu đề (các ngày) và cột tên ca được GHIM: cuộn xuống / sang ngang vẫn thấy để đối chiếu. Lăn chuột = cuộn dọc, Shift + lăn = cuộn ngang.
➜ Sửa NV trong ô: gõ trực tiếp (mỗi NV 1 dòng) HOẶC bấm nút ▾ ở góc ô để chọn từ danh sách (tick thêm / bỏ; danh sách trực của ca đứng đầu, có ô lọc theo acc).
➜ Cảnh báo ngay khi sửa: viền + dòng ĐỎ = NV trùng ca cùng ngày hoặc acc không có trong danh sách NV Phòng 1 (gõ sai?); viền + dòng VÀNG = NV không thuộc danh sách trực của ca này (chỉ nhắc, vẫn xếp được). Dòng ghi chú dưới bảng liệt kê các cảnh báo.
➜ Góc ô ghi số người của ô; dòng ca tự cao thêm khi ô có nhiều NV.
"""

HELP["Kéo thả T7-CN"] = """# TAB KÉO THẢ T7-CN

Mỗi cột = 1 ca của Thứ 7 / Chủ nhật, tiêu đề ghi (đang có / cần). Mỗi thẻ NV gồm:
1. ⠿ Tên: giữ chuột trái kéo sang cột khác.
2. [Nghe ▾]: việc chính trong ca (chỉ có các việc NV được tick ở tab NV Phòng 1).
3. [+Chat] [+Mail]: bật / tắt kiêm (tím = đang kiêm; mờ = NV chưa được tick việc đó).
4. ✖: bỏ người khỏi ca.

## Kéo thả
➜ Thả vào ca khác = CHUYỂN ca (bỏ khỏi ca cũ).
➜ Giữ Ctrl khi thả = THÊM vào ca mới, vẫn giữ ca cũ (vd làm cả ngày sáng + chiều).
➜ Thả vào '🗑 Bỏ khỏi ca' hoặc bấm ✖ = bỏ khỏi ca.
➜ Ô chọn + nút ＋ cuối mỗi cột: thêm người không cần kéo (gõ được cả acc ngoài danh sách).
VD 1: chuyển TaoDV từ Trực sớm sang Ca 4 -> kéo tên TaoDV từ cột Trực sớm thả vào cột Ca 4.
VD 2: cho ChienMTc làm cả ngày -> giữ Ctrl, kéo ChienMTc từ cột hành chính sáng thả vào cột Chiều.

## Cột đặc biệt (Thứ 7)
➜ 'Nhóm đi làm chưa có ca': người đến lượt nhưng chưa có ca (thường do nghỉ phép / vừa bị bỏ) - kéo vào ca để xếp.
➜ 'Ngoài nhóm tuần này': NV không đến lượt - kéo vào ca nếu cần tăng cường (sẽ có nhãn 'tăng cường' trên ảnh).

## Cảnh báo
⚠ Thẻ viền đỏ '⚠ trùng ca' = 1 người có 2 ca trùng giờ cùng ngày. Chỉ được kiêm: trực sớm + hành chính sáng, trực sớm + chiều, sáng + chiều.
⚠ Thêm người đã có trong ca -> tool chặn; trùng giờ ca khác -> tool hỏi lại.
Sửa xong sang tab Xếp lịch bấm 🖼 Xuất ảnh để vẽ lại (sửa ở đây có hiệu lực ngay, không cần lưu).
"""

HELP["Phân việc T7-CN"] = """# TAB PHÂN VIỆC T7-CN

Mỗi dòng = 1 người trong 1 ca Thứ 7 / CN (người làm 2 ca có 2 dòng, phân việc riêng từng ca).
➜ Việc chính: dòng hiện trên ảnh (Nghe / Gọi đi / Mail / Chat) - chỉ chọn được việc NV được tick ở tab NV Phòng 1.
➜ + Mail / + Chat: kiêm thêm (nhãn '+ mail' / '+ chat' cạnh tên trên ảnh).

## Các nút
➜ ↻ Cập nhật theo bảng nháp: sau khi sửa tên trong bảng nháp; giữ phần đã chọn, người mới lấy việc theo cấu hình.
➜ 🎲 Chọn lại người kiêm Chat / Mail: giữ việc chính, chọn lại ngẫu nhiên người kiêm cho đủ số của ca (chỉ người có tick Chat / Mail).
➜ ↺ Lấy lại theo cấu hình NV: bỏ hết phần đã sửa (việc chính + kiêm), không đổi người trong ca.

## Quy tắc quan trọng
⚠ Người làm cả ngày Thứ 7 mà dòng ca SÁNG chọn 'Gọi đi' -> ca Chiều của họ KHÔNG nhập lên CCS, ảnh có nhãn 'PT xếp ca chiều'.
VD: VuNTe sáng Gọi đi, chiều Nghe -> tool không nhập ca chiều cho VuNTe; phụ trách tự xếp trên CCS cuối buổi sáng.
⚠ Task 2.1 đếm NV Nghe / NV Gọi theo việc chính ở đây (người làm chính Chat / Mail không tính).
"""

HELP["Lịch trực Lễ"] = """# TAB LỊCH TRỰC LỄ

## A. Chuẩn bị (1 lần)
1. Tab Ca trực: 2 ca 'Ngày lễ - Ca 3 (8h-17h)' và 'Ngày lễ - Ca 4 (12h-21h)' -> chọn 'Ca làm việc cho bộ chia việc', tick những NV được trực lễ -> 💾 Lưu.
2. Ca 3 nhập dòng CCS 'Ca 3 (8h - 17h00)', Ca 4 nhập 'Ca 4 (Từ thứ 2 - 6: 12h - 21h00)' - dùng cả khi lễ rơi vào Thứ 7 / CN.

## B. Xếp lịch một đợt lễ
1. 📥 Import file trực lễ của phòng (.xlsx). File có nhiều đợt -> chọn đợt. Tool tự nhận 2 loại file:
   ➜ File SỐ LƯỢNG (cột Phòng / Ca làm việc / số người): tool tự chọn người.
   ➜ File ĐÃ XẾP TÊN (cột Ca làm việc / tên acc từng ngày): tool lấy đúng tên trong file.
2. Kiểm tra bảng SỐ NGƯỜI (file số lượng thì sửa được). (Tuỳ chọn) 💡 Đề xuất số người -> Áp dụng.
3. 🎲 Xếp lịch lễ -> sửa tay ở bảng nháp + phân việc (Nghe / Gọi / +Chat / +Mail).
4. 🖼 Xuất ảnh lịch lễ -> 📋 Copy gửi NV.
5. ⬆ Nhập lên CCS -> tool tự bấm 'Gửi thông báo tới Acs' sau khi ghi; vào CCS kiểm tra lại.
6. ✔ Chốt lịch lễ.
VD: file 2/9/2026 ghi 'Ca 3' ngày 29/08: DungNgTP, VuNTe, ThuyTrT, DiepLTd; 'Ca 4': AnhLVb -> Import -> 🎲 -> tool lấy đúng 5 người này.

## Quy tắc đọc file
➜ Nhãn ca: 'Ca 1' hoặc 'Ca 3 (8h - 17h00)' = Ca 3; 'Ca 2' hoặc 'Ca 4 (...)' = Ca 4; 'Dự Phòng' = chỉ hiện trên bảng / ảnh, KHÔNG nhập CCS.
➜ Ô có ghi giờ: bắt đầu từ 8h -> Ca 3, kết thúc từ 21h -> Ca 4.
VD: 'AnhLVb 08h00 - 21h00' -> nhập cả Ca 3 và Ca 4; 'AnhLVb 08h00 - 17h00' -> chỉ Ca 3.
➜ Ô gộp '1' trải cả Phòng 1 + Phòng 2 = 2 phòng chung 1 người -> Phòng 1 xếp, làm Ca 3.
➜ Số dạng '10(Huyđộng7)' -> lấy 10. Màu ô bỏ qua.
➜ Ngày gõ nhầm năm (vd 01/09/2025 trong đợt 2026) tự hiểu theo đợt, log báo để kiểm tra.
➜ Acc không có ở tab NV Phòng 1 (vd gõ nhầm LongLQb): cảnh báo nhưng vẫn giữ; nhập CCS lỗi NV đó thì bỏ qua và làm tiếp.
⚠ Import xong, các ngày của đợt tự thêm vào danh sách ngày lễ (card 2.2 > ⚙ Cài đặt > tab Ngày lễ) -> task 2 / 2.2 / xếp lịch tuần đều biết là ngày lễ.

## C. Sau lễ: số liệu báo cáo + lưu để năm sau đề xuất
1. 📈 Số liệu đợt lễ: SQL 08:00-21:00 từng ngày (2 nhánh 19001854 / 1900545414 + Tổng), NV Nghe / NV gọi cả ngày theo việc chính (tính cả Ca 4), Tổng xử lý (CCS mốc 21h30) -> LƯU + xuất Excel theo mẫu báo cáo (sheet Số liệu, Nhân sự, Theo giờ).
2. 📑 Số liệu đã lưu: xem lại / xuất lại Excel / xóa đợt lưu nhầm.
➜ Số cuộc là TOÀN TỔNG ĐÀI 2 đầu số (hàng đợi 6801 + 6803) - giống báo cáo Thứ 7. NV chỉ tính người ở tab NV Phòng 1 (CCS xếp chung 2 phòng, người Phòng 2 bị loại và ghi log).
➜ Ngày 0 cuộc vào 6801 / 6803 (vd mùng 1 - mùng 5 Tết tổng đài chuyển hàng đợi khác): log ghi cuộc gọi hôm đó đi vào dst / dcontext nào -> điền số hàng đợi đó vào ô 'Hàng đợi dự phòng ngày lễ' -> bấm 📈 lại.
VD: log '17/02: 0 cuộc vào 6801 / 6803. Cuộc gọi đi vào: dst=6900 (ext-queues): 35' -> điền 6900 -> 📈 lại -> 17/02 có số liệu.
➜ Mặc định ô này là 9201, 9202 (hàng đợi các ngày Tết, 2 phòng nghe chung).
➜ Ngày chạy hàng đợi Tết: KH cúp ở lời chào / menu Tết (ivr-93, ivr-95, app-blackhole) tính là Nháy - cùng luật với lời chào ngày thường.
➜ Ngày 2 phòng nghe chung: NV Nghe đếm CHUNG cả người Phòng 2 có trên lịch CCS hôm đó, cột Ghi chú ghi 'Nghe chung hàng đợi 9201, 9202 với Phòng 2: KienNTq - 3047'.

## D. Tạo số liệu cho các đợt lễ ĐÃ QUA (làm 1 lần)
Để năm sau có số 'cùng kỳ' mà đề xuất:
1. 📥 Import file của đợt cũ (chỉ để tool biết các ngày + ngày âm lịch; KHÔNG bấm Xếp / Nhập CCS).
2. 📈 Số liệu đợt lễ -> tool đọc lịch CCS (ai đã trực), chạy SQL, đọc Tổng xử lý, lưu lại.
3. Đợt cũ không có file (vd 30/4 - 1/5): 🗄 Đợt cũ (nhập ngày) -> gõ từ ngày, đến ngày.
VD: Import Lich_truc_le.xlsx, chọn đợt 13/02 -> 22/02/2026 -> 📈 -> có số liệu Tết 2026 để đề xuất cho Tết 2027.

## E. 💡 Đề xuất số người (trước đợt lễ mới)
Tải = số cuộc ngày cùng kỳ các năm trước (Tết so theo ngày ÂM LỊCH, lễ cố định so theo ngày dương); năng lực 1 NV = mức cao nhất từng đạt ≥ 95%.
Kết quả mỗi ngày: Ca 3 = NV Nghe + 1-2 NV gọi; Ca 4 = 1 NV Nghe. Chưa đủ số liệu -> 'chưa đề xuất'.
VD: mùng 2 Tết năm trước 120 cuộc, năng lực 40 cuộc/NV -> 3 NV Nghe cả ngày => Ca 3: 2 Nghe + 1 gọi, Ca 4: 1.
"""

HELP["Thống kê"] = """# TAB THỐNG KÊ

Nhập số tuần (vd 8) -> 🔄 Đọc lịch CCS: tool đọc trang 'Lịch làm việc' các tuần TRƯỚC tuần đang chọn ở tab Xếp lịch (chỉ đọc, không ghi gì).
Bảng: mỗi dòng 1 NV, cột chia nhóm THỨ 7 / CHỦ NHẬT / THỨ 2 - 6, mỗi ca 1 cột + cột Tổng mỗi nhóm.
➜ Số = số lần (ngày) NV đã làm ca đó; '·' = 0.
➜ Rê chuột lên tên ca để xem tên đầy đủ + dòng ca CCS.
VD: AnhLVb cột 'Ca 4 Thứ 2-6' = 38 trong 8 tuần -> gần như ngày nào cũng làm Ca 4; nên tick thêm người khác cho ca này ở tab Ca trực nếu muốn chia đều.
⚠ Ca không nhập CCS (hành chính sáng Thứ 7) không có trong thống kê này.
⚠ Log cảnh báo nếu 2 ca cùng ngày trùng dòng CCS (số bị đếm 2 lần) -> xóa ca thừa ở tab Ca trực.
"""

HELP["NV Phòng 1"] = """# TAB NV PHÒNG 1

## Các cột
➜ Acc: viết ĐÚNG như trên CCS (vd AnhLVb) - dùng để tìm NV khi nhập CCS và đọc lịch cũ.
➜ Đi làm Thứ 7: Chẵn / Lẻ (2 nhóm thay nhau đi Thứ 7); '–' = không đi Thứ 7 theo luân phiên.
➜ Nghe / Gọi đi / Mail / Chat: NV LÀM ĐƯỢC việc gì.
   • Việc chính mặc định = việc đầu tiên được tick theo thứ tự Nghe > Gọi đi > Mail > Chat.
   • Tab Kéo thả / Phân việc chỉ cho chọn các việc đã tick.
   • Tool tự chọn người kiêm Chat / Mail chỉ trong số người có tick Chat / Mail.
VD: ThuyTRT tick Nghe + Mail -> việc chính Nghe, có thể được chọn kiêm '+ mail', không bao giờ bị giao Chat.

## Người phụ trách
2 người luân phiên Chẵn / Lẻ như NV, tên in trên tiêu đề ảnh; KHÔNG bị xếp vào ca nào.

## Mốc luân phiên Thứ 7
1 ngày Thứ 7 đã biết nhóm nào đi làm -> các tuần trước / sau tự xen kẽ đều (kể cả năm có 53 tuần).
VD: mốc 03/10/2026 = nhóm Chẵn -> 10/10 Lẻ, 17/10 Chẵn, 24/10 Lẻ...
⚠ Sửa xong nhớ bấm 💾 Lưu cấu hình.
"""

HELP["Ca trực"] = """# TAB CA TRỰC

Bên trái: danh sách ca tool cần xếp (KHÔNG phải mọi dòng ca trên CCS - ca nào phòng không xếp thì không cần thêm). Bấm 1 ca để sửa bên phải.

## Các ô
➜ Ngày áp dụng: Thứ 2-6 (tuần sau, chọn ngẫu nhiên), Thứ 7 (theo nhóm Chẵn / Lẻ, cân đối), Chủ nhật (xoay vòng), Ngày lễ (theo file ở tab Lịch trực Lễ).
➜ Loại ca: quyết định dải trên ảnh (Trực sớm / Sáng / Chiều / Ca 4 / Tối) + thứ tự xếp Thứ 7 + ca nào được kiêm cùng ngày.
➜ Dòng ca trên bảng CCS: tên dòng ở cột 'Ca làm việc' trên CCS (để biết nhập vào ô nào). Giờ ghi trong dòng này dùng cho ảnh.
➜ Ca làm việc cho bộ chia việc: lựa chọn trong cửa sổ Phân công của CCS - phải đúng thì CCS mới chia việc.
➜ Số người mặc định (0 = không xếp); Số người kiêm Chat / Mail (chỉ Thứ 7 / CN / Ngày lễ).
➜ Nhập ca này lên CCS: bỏ tick với ca chỉ để trên ảnh (vd hành chính sáng Thứ 7).
➜ Danh sách NV: tick ai được xếp vào ca này (Chủ nhật: thứ tự = thứ tự xoay vòng). 'acc ngoài danh sách' để thêm NV phòng khác vào riêng ca này.

## 🔄 Lấy danh sách ca từ CCS
Đọc tên các dòng ca + lựa chọn ca bộ chia việc trên CCS (công việc 439) vào 2 ô chọn (sắp xếp theo tên, log liệt kê đủ). Không tự tạo ca. Bấm 💾 Lưu để giữ.

## VD: thêm ca 'Ca 3 (8h - 17h00)' cho Thứ 2-6
1. ＋ Thêm ca -> Tên: 'Ca 3 Thứ 2-6 (8h-17h)'.
2. Ngày áp dụng: Thứ 2-6; Loại ca: Khác.
3. Dòng ca CCS: gõ '8h - 17' vào ô 🔍 rồi chọn 'Ca 3 (8h - 17h00)'; chọn ca bộ chia việc tương ứng.
4. Số người: 1; tick những NV được làm ca này -> 💾 Lưu cấu hình.

## Cảnh báo tool tự báo trong log
⚠ Tên ca ghi giờ khác dòng CCS (vd tên '(8h-12h)' mà dòng CCS 08h - 16h) -> sửa tên cho đúng.
⚠ 2 ca cùng ngày trùng dòng CCS -> lúc xếp / nhập CCS thành 2 ca -> xóa ca thừa.
"""
