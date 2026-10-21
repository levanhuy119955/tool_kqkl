"""
Hướng dẫn các cửa sổ cấu hình của tool chính (nút '❓ Hướng dẫn' ở góc trên bên phải mỗi cửa sổ cài đặt).
Cách viết nội dung: '# ' = tiêu đề lớn, '## ' = tiêu đề nhỏ, dòng bắt đầu 'VD' / '➜' = ví dụ (tô màu), '⚠' = lưu ý.
Mỗi mục theo khung: Để làm gì -> Có những gì -> Các bước thao tác -> Ví dụ thực tế -> Lưu ý.
"""

TOPICS = [
    "Cài đặt chung",
    "2.2 - Danh bạ SML", "2.2 - Lịch trực", "2.2 - Giải lao", "2.2 - Giờ ca & SQL", "2.2 - Ngày lễ", "2.2 - Nâng cao",
    "Cài đặt dùng chung giữa các task",
    "MySQL tổng đài",
    "Task 7 - Rà soát log",
    "Cấu hình chấm - Thông tin", "Cấu hình chấm - Bối cảnh chung", "Cấu hình chấm - Cột đánh giá",
    "Cấu hình chấm - Cột hệ thống & điểm", "Cấu hình chấm - Xem prompt",
    "Lịch sử chấm",
    "Work 59 - Phân công",
    "Bàn giao Work 59 sáng",
    "Sửa danh sách acc",
    "Hậu kiểm ICD - Danh sách NV",
]

SUMMARY = {
    "Cài đặt chung": "Tài khoản CCS / Vala, mật khẩu cert, AI chấm log, API key, thư mục lưu file, Chrome ẩn, kiểm tra kết nối.",
    "2.2 - Danh bạ SML": "Ai nghe máy lẻ (SML) nào, thuộc queue 6801 / 6803.",
    "2.2 - Lịch trực": "Tick người làm Hành chính thứ 2-6 (ca không có trên CCS).",
    "2.2 - Giải lao": "Giờ nghỉ giữa ca của từng NV để không bị tính là 'không online'.",
    "2.2 - Giờ ca & SQL": "Giờ ca hành chính / sáng thứ 7 và khung giờ lấy cuộc gọi theo loại ngày.",
    "2.2 - Ngày lễ": "Danh sách ngày nghỉ lễ (dùng chung cho Task 2, 2.2, 2.3).",
    "2.2 - Nâng cao": "Ngưỡng tỷ lệ đạt (dùng chung cả tool), số giây trôi cuộc gọi, độ lệch giờ nghỉ...",
    "Cài đặt dùng chung giữa các task": "Cài đặt nào sửa 1 chỗ mà nhiều task cùng đổi theo.",
    "MySQL tổng đài": "Kết nối cơ sở dữ liệu tổng đài để đếm cuộc gọi (Task 2, 2.1, 2.2, 2.3).",
    "Task 7 - Rà soát log": "NV, số log, ca, dung lượng file, chiều gọi của cấu hình chấm đang chọn.",
    "Cấu hình chấm - Thông tin": "Tên, phòng ban, mô tả của cấu hình chấm.",
    "Cấu hình chấm - Nhân viên & nguồn gọi": "Danh sách NV và ca / dung lượng / chiều gọi riêng của cấu hình.",
    "Cấu hình chấm - Bối cảnh chung": "Quy định / kiến thức dùng chung cho mọi cột đánh giá.",
    "Cấu hình chấm - Cột đánh giá": "Tự thêm cột: tên, kiểu, prompt / điều kiện, điểm trừ, lỗi nghiêm trọng, Bật / Tắt.",
    "Cấu hình chấm - Cột hệ thống & điểm": "Bật / tắt cột tool tự điền (NKXL, link CCS, điểm...) và thang xếp loại.",
    "Cấu hình chấm - Xem prompt": "Xem toàn bộ prompt sẽ gửi AI và ước tính độ dài.",
    "Lịch sử chấm": "Tra cứu kết quả đã chấm theo ngày / NV / SĐT, xuất lại Excel, xóa lịch sử cũ.",
    "Cấu hình chấm - Lịch sử phiên bản": "Xem lại các bản đã lưu của cấu hình, so với bản đang dùng, khôi phục bản cũ.",
    "Work 59 - Phân công": "Acc mở nhận việc (Nguồn) và acc nhận hồ sơ chuyển đến (Đích).",
    "Bàn giao Work 59 sáng": "Acc trực đêm (ngắt về 0%) và acc ca ngày (nhận hồ sơ còn lại).",
    "Sửa danh sách acc": "Thêm / sửa / xóa acc trong danh sách dùng chung.",
    "Hậu kiểm ICD - Danh sách NV": "Danh sách NV để tool bốc ngẫu nhiên 6 người hậu kiểm.",
}

HELP = {}

HELP["Cài đặt chung"] = """# ⚙ CÀI ĐẶT CHUNG HỆ THỐNG

## Để làm gì?
Khai 1 lần các thông tin mà gần như mọi task đều cần: tài khoản đăng nhập CCS / Vala, mật khẩu chứng thư số, khóa AI để chấm log, nơi lưu file kết quả. Chưa khai thì các task báo lỗi 'chưa có tài khoản / mật khẩu' và không chạy.

## Có những gì?
1. Tài khoản nội bộ Bkav: acc + mật khẩu đăng nhập CCS và Vala (mọi task CCS / Vala dùng chung).
   Mật khẩu chung chứng thư số: dùng cho 1.1 Gia hạn cert (mở .p12, mã hóa .key, ghi Pass.txt trong file zip) và là mật khẩu mặc định của 1.2 Xuất cert VPN.
2. Mô hình AI chấm log (Task 7): chọn Gemini hay OpenAI, và tên model cụ thể.
3. Danh sách Gemini API key: nhiều key thì tool tự xoay vòng (key này hết hạn mức thì dùng key khác).
4. Danh sách OpenAI API key: dùng cho GPT-4o Audio hoặc làm dự phòng.
5. Tùy chọn nâng cao Task 7: có bỏ qua cuộc gọi không ghi NKXL không; model Gemini dự phòng khi model chính quá tải.
6. Thư mục lưu báo cáo: mọi file Excel / ảnh / zip của các task lưu ở đây (để trống = Desktop).
7. Chạy Chrome ẩn: tick = tool chạy ngầm, không chiếm màn hình.
8. Kiểm tra kết nối: thử đăng nhập CCS và thử từng API key bằng giá trị ĐANG GÕ (chưa cần Lưu).

## Các bước thao tác (lần đầu dùng tool)
1. Bấm ⚙ CÀI ĐẶT CHUNG ở tool chính.
2. Mục 1: gõ acc + mật khẩu CCS; gõ mật khẩu chung chứng thư số.
3. Mục 3 / 4: dán API key (mỗi key 1 dòng, hoặc cách nhau dấu phẩy).
4. Mục 6: bấm 📂 chọn thư mục lưu file (hoặc để trống).
5. Mục 8: bấm 🔌 Kiểm tra kết nối -> chờ kết quả: CCS ✅ và mỗi key ✅ / ❌.
6. Bấm 💾 Lưu Cài Đặt.

## Ví dụ thực tế
VD: Đổi mật khẩu CCS định kỳ -> mở Cài đặt chung, sửa ô Mật khẩu, bấm 🔌 Kiểm tra kết nối thấy 'CCS ✅' -> 💾 Lưu. Mọi task (2, 2.1, 2.3, Work 59...) dùng ngay mật khẩu mới.
VD: Key Gemini báo hết hạn mức -> mục 3 bấm 👁 Hiện / sửa key, thêm key mới xuống dòng cuối -> 🔌 Kiểm tra -> 💾 Lưu. Tool tự xoay sang key còn dùng được.
VD: Muốn xem tool đang làm gì trên CCS (để kiểm tra lỗi) -> bỏ tick mục 7 'Chạy Chrome ẩn' -> Lưu -> chạy lại task.

## Lưu ý
⚠ Mật khẩu và API key cất trong Windows Credential Manager (dòng chữ xanh 🔒), không nằm trong file config.json.
⚠ Bấm 🔌 Kiểm tra kết nối (mục 8) thì 2 ô chọn model ở mục 2 được nạp đúng các model mà key của bạn dùng được.
⚠ Task gia hạn cert (EJBCA) luôn hiện Chrome vì cần chọn chứng thư số; Vala cần nhập OTP thì tool tự hiện Chrome.
⚠ Thư mục lưu (mục 6) bị chặn ghi (phần mềm diệt virus / Windows 'Controlled folder access' không cho PPC_Tool.exe ghi vào Desktop, Documents...) thì tool tự lưu tạm vào %LOCALAPPDATA%\\PPC_Tool\\Ketqua và báo dòng [!] vàng đầu log. Cách xử lý: cho phép PPC_Tool.exe trong phần mềm bảo vệ, hoặc chọn thư mục khác ở mục 6 (vd D:\\Ketqua_tool).
VD: Log báo 'Không ghi được file vào thư mục lưu báo cáo: C:\\Users\\...\\Desktop\\Ketqua_tool' -> file vẫn có, bấm 📂 ở dòng đó để mở thư mục dự phòng.
"""

HELP["2.2 - Danh bạ SML"] = """# 2.2 - TAB DANH BẠ SML

## Để làm gì?
Task 2.2 đọc cuộc gọi trong MySQL tổng đài, mà tổng đài chỉ biết SỐ MÁY LẺ (SML) chứ không biết tên người. Danh bạ này cho tool biết SML nào là của ai, người đó nghe queue nào -> tool ghép với lịch trực CCS để giải thích vì sao cuộc gọi bị nhỡ (NV không online, đang giải lao, trôi cuộc gọi...).

## Có những gì?
• Acc: viết ĐÚNG như trên lịch làm việc CCS (vd AnhLVb) để tool ghép được lịch trực.
• Tên: chỉ để dễ nhìn.
• SML: số máy lẻ, chỉ gồm chữ số (vd 7601). Người chưa có SML thì tool bỏ qua.
• Queue 6801 (queue chính, thường Phòng 1) / Queue 6803 (queue chặn / tràn, cuộc gọi đổ sang sau 45 giây). Tick được cả 2. Không tick queue nào = tool bỏ qua người đó.
• Ô 🔍 Tìm: lọc nhanh theo acc / tên / SML.
• ＋ Thêm người: thêm 1 dòng trống ở cuối.
• ＋ Thêm SML lạ (lần chạy gần nhất): thêm các SML mà tổng đài đã đổ chuông nhưng chưa có trong danh bạ.
• ✖ ở cuối dòng: xóa người đó.

## Các bước thao tác
1. Card 2.2 -> ⚙ Cài đặt -> tab Danh bạ SML.
2. Có NV mới: bấm ＋ Thêm người -> gõ acc, tên, SML -> tick queue.
3. NV đổi máy lẻ: gõ tìm acc -> sửa ô SML.
4. NV nghỉ việc: tìm acc -> bấm ✖.
5. Sau mỗi lần chạy 2.2 nếu log báo 'SML lạ': bấm ＋ Thêm SML lạ -> điền acc cho từng dòng -> tick queue.
6. Bấm 💾 Lưu Cài Đặt (ở cuối cửa sổ - lưu chung cả 6 tab).

## Ví dụ thực tế
VD: NV mới HoaNTb dùng máy lẻ 7625, nghe queue chính -> ＋ Thêm người: Acc = HoaNTb, Tên = Nguyễn Thị Hoa, SML = 7625, tick 6801 -> Lưu.
VD: Chạy 2.2 ngày 08/10 log báo 'SML lạ: 7690' -> mở Cài đặt, bấm ＋ Thêm SML lạ -> dòng mới có SML 7690 -> hỏi ra là của LongLQb -> gõ acc LongLQb, tick 6801 -> Lưu -> chạy lại 2.2 thì cuộc nhỡ ở 7690 được giải thích đúng người.

## Lưu ý
⚠ Acc trùng 2 dòng hoặc SML có chữ thì tool không cho Lưu.
⚠ Danh bạ này cũng dùng ở Task 2 (nhận biết hôm đó có NV trực tối để kéo giờ SQL) và Số liệu đợt lễ 2.3 (đếm TB nghe theo SML) - sửa 1 lần dùng chung.
"""

HELP["2.2 - Lịch trực"] = """# 2.2 - TAB LỊCH TRỰC

## Để làm gì?
Để biết lúc cuộc gọi bị nhỡ, ai ĐANG TRONG CA. Hầu hết các ca tool tự đọc từ 'Lịch làm việc' trên CCS; riêng ca HÀNH CHÍNH thứ 2-6 không được xếp trên CCS nên phải tick ở đây.

## Có những gì?
• Danh sách người lấy từ tab Danh bạ SML (chữ vàng = chưa có SML hoặc chưa tick queue -> bị bỏ qua).
• Cột 'Hành chính (Thứ 2-6)': tick = NV làm hành chính thứ 2-6 (giờ ở tab Giờ ca & SQL, mặc định 08:00-17:00).
• Ô tìm + lọc theo queue, nút ☑ Tick tất cả đang hiện / ☐ Bỏ tick tất cả đang hiện.

## Tool hiểu lịch thế nào?
1. Ca 4, Ca 5, Ca 6, Ca 3 Plus, ca thứ 7 / CN / lễ: đọc từ CCS theo ngày kiểm tra.
2. Hôm đó NV có ca CCS chồng giờ hành chính (vd Ca 3 Plus 7h30-16h30) -> dùng giờ CCS.
3. Thứ 7: NV không có trên CCS nhưng có nghe / gọi -> coi là làm ca sáng 8h-12h.
4. NV cả ngày không nghe / bận / gọi cuộc nào -> coi là nghỉ.

## Các bước thao tác
1. Tab Lịch trực -> gõ tìm hoặc lọc queue 6801.
2. Tick những người làm hành chính.
3. 💾 Lưu Cài Đặt.

## Ví dụ thực tế
VD: Phòng 1 có 20 NV, tất cả làm hành chính trừ 2 người chỉ trực ca tối -> lọc 'Queue 6801' -> ☑ Tick tất cả đang hiện -> bỏ tick 2 người kia -> Lưu.
VD: Ngày 08/10 AnhLVb trực Ca 4 (12h-21h) trên CCS dù được tick Hành chính -> tool dùng giờ 12h-21h của CCS cho hôm đó, cuộc nhỡ lúc 9h không bị tính là lỗi của AnhLVb.

## Lưu ý
⚠ Người mới thêm ở tab Danh bạ SML hiện ngay ở tab này (không cần Lưu trước).
"""

HELP["2.2 - Giải lao"] = """# 2.2 - TAB GIẢI LAO

## Để làm gì?
Khi tổng đài đổ chuông tới NV đang trong ca mà máy không online, tool kiểm tra xem lúc đó có phải giờ giải lao của NV không. Đúng giờ nghỉ (± vài phút) thì ghi 'đang giờ giải lao' thay vì 'không online'.

## Có những gì?
• Mỗi CỘT là 1 'ca nghỉ' (vd Hành chính Tập đoàn, Sáng, Chiều...). Dòng 'Giờ mặc định của cột' = giờ nghỉ chung của cột.
• Mỗi DÒNG là 1 NV. Tick ô của NV ở cột nào -> giờ nghỉ của cột đó áp dụng cho NV đó MỌI NGÀY.
• Tick xong ô giờ tự điền giờ mặc định của cột; sửa riêng cho từng người được.
• NV không tick cột nào -> nghỉ theo cột 'Hành chính Tập đoàn'.
• ＋ Thêm ca nghỉ: thêm cột mới; ✖ cạnh tên cột: xóa cột.
• Lăn chuột để cuộn dọc, giữ Shift + lăn chuột để cuộn ngang.

## Cú pháp giờ nghỉ
Nhiều khoảng cách nhau dấu chấm phẩy: 09:05-09:20; 14:05-14:20 (gõ 9h05 - 9h20 cũng được).

## Các bước thao tác
1. Tab Giải lao -> xem cột 'Hành chính Tập đoàn' đã đúng giờ nghỉ chung của công ty chưa.
2. NV nào nghỉ theo lịch riêng: tick ô của NV ở cột phù hợp -> sửa giờ trong ô.
3. Cần kiểu nghỉ mới: ＋ Thêm ca nghỉ -> đặt tên -> nhập giờ mặc định ở dòng thứ 2 -> tick cho NV.
4. 💾 Lưu Cài Đặt.

## Ví dụ thực tế
VD: Công ty nghỉ 09:30-09:45; 15:00-15:15 -> dòng 'Giờ mặc định' cột Hành chính Tập đoàn gõ: 09:30-09:45; 15:00-15:15.
VD: PhuLV nghỉ sáng sớm hơn mọi người (9h05-9h20) và chiều 14h05-14h20 -> tick ô PhuLV ở cột 'Sáng', gõ 09:05-09:20; 14:05-14:20.
➜ Kết quả: 9h10 tổng đài quét tới PhuLV mà máy không online -> báo cáo ghi 'đang giờ giải lao', không bị tính lỗi.

## Lưu ý
⚠ Đã tick mà để trống giờ thì tool không cho Lưu.
⚠ Độ xê dịch cho phép (mặc định ± 5 phút) sửa ở tab Nâng cao.
"""

HELP["2.2 - Giờ ca & SQL"] = """# 2.2 - TAB GIỜ CA & SQL

## Để làm gì?
1. Khai giờ của các ca KHÔNG có trên CCS (Hành chính thứ 2-6, ca sáng Thứ 7).
2. Khai khung giờ lấy cuộc gọi trong MySQL theo từng loại ngày - khung này dùng để tính tỷ lệ đáp ứng và tìm cuộc nhỡ.

## Có những gì?
• Giờ ca không xếp trên CCS: mỗi dòng 1 ca, giờ bắt đầu -> giờ kết thúc (HH:MM, 24:00 = hết ngày).
• Giờ chạy SQL mặc định: Thứ 2-6, Thứ 7, Chủ nhật, Ngày lễ. Giờ kết thúc tính cả phút đó: 20:59 = tới trước 21:00.
• 'Có trực tối (sau 21h): SQL tới': ngày CCS có NV trực ca kết thúc sau 21h (hoặc tick 'Trực tối' trên card) thì khung giờ kéo tới giờ này.

## Các bước thao tác
1. Tab Giờ ca & SQL -> sửa ô giờ cần đổi.
2. 💾 Lưu Cài Đặt -> ô 'Giờ SQL' trên card 2.2 tự điền theo giờ mới.

## Ví dụ thực tế
VD: Từ tháng sau Thứ 7 trực tới 17h thay vì 12h -> sửa dòng 'Thứ 7' của SQL: 08:00 -> 16:59.
VD: Ngày 08/10 có 2 NV trực Ca 3 tới 22h -> tool tự kéo SQL tới giờ ở ô 'Có trực tối' (vd 21:59) mà không cần sửa tay.

## Lưu ý
⚠ Giờ SQL này dùng chung cho tỷ lệ đáp ứng của Task 2 (báo cáo đầu ngày) - đổi ở đây là Task 2 đổi theo.
⚠ Các ca khác (Ca 4, Ca 5, Ca 3 Plus...) lấy giờ từ tên ca trên CCS, vd 'Ca 4 (Từ thứ 2 - 6: 12h - 21h00)' -> 12:00-21:00. Không cần khai ở đây.
"""

HELP["2.2 - Ngày lễ"] = """# 2.2 - TAB NGÀY LỄ

## Để làm gì?
Cho tool biết ngày nào là ngày nghỉ lễ để:
• 2.2: dùng khung giờ SQL 'Ngày lễ'; so tải với cùng thứ các tuần trước thay vì ngày thường; tính hạn kê khai thuế (ngày 20 rơi vào ngày nghỉ thì được lùi hạn -> nêu lý do cao điểm trong đoạn gửi sếp).
• Task 2: ngày lễ thì tỷ lệ đáp ứng lấy theo khung giờ SQL 'Ngày lễ'.
• 2.3 Xếp lịch: tuần có ngày lễ thì tab Xếp lịch tự bỏ qua ngày đó (xếp ở tab Lịch trực Lễ).

## Có những gì?
Một ô chữ, mỗi dòng 1 ngày:
• dd/mm = năm nào cũng nghỉ (lễ dương lịch).
• dd/mm/yyyy = chỉ riêng năm đó (Tết Nguyên đán, Giỗ Tổ, ngày nghỉ bù...).

## Các bước thao tác
1. Đầu năm (hoặc khi có thông báo nghỉ lễ): mở tab Ngày lễ.
2. Thêm các ngày âm lịch / nghỉ bù của năm mới dạng dd/mm/yyyy, mỗi ngày 1 dòng.
3. 💾 Lưu Cài Đặt.

## Ví dụ thực tế
VD: Lễ cố định:
➜ 01/01
➜ 30/04
➜ 01/05
➜ 02/09
VD: Tết Nguyên đán 2027 nghỉ 05/02 - 09/02 -> thêm 5 dòng: 05/02/2027, 06/02/2027, 07/02/2027, 08/02/2027, 09/02/2027.
VD: Năm nay nghỉ bù thứ 2 ngày 01/09 -> thêm dòng 01/09/2026.

## Lưu ý
⚠ Dòng sai dạng (vd 30-4 hoặc 30/4/26) thì tool báo lỗi, không lưu.
⚠ Danh sách này DÙNG CHUNG cho Task 2, 2.2 và 2.3 (xem mục 'Cài đặt dùng chung giữa các task').
"""

HELP["2.2 - Nâng cao"] = """# 2.2 - TAB NÂNG CAO

## Để làm gì?
Các con số chỉnh độ 'khắt khe' của tool khi kết luận nguyên nhân cuộc gọi nhỡ. Bình thường KHÔNG cần sửa; chỉ sửa khi quy định thay đổi.

## Có những gì?
• Ngưỡng tỷ lệ đạt (%): tỷ lệ đáp ứng ≥ ngưỡng là đạt. Mặc định 95. ⚠ DÙNG CHUNG cả tool (Task 2, 2.1, 2.2, KPI, Đề xuất số người 2.3).
• Trôi cuộc gọi: chuông reo quá (giây): đổ chuông lâu hơn số giây này mà NV không nhấc = trôi cuộc gọi (lỗi nặng). Mặc định 13.
• Giờ giải lao: cho xê dịch ± (phút): nghỉ sớm / muộn trong khoảng này vẫn tính 'đang giải lao'. Mặc định 5.
• Ca hành chính: cho online muộn tối đa (phút đầu ca): vd 8h00-8h05 chưa online -> ghi 'vừa vào ca'. Ca trên CCS không được lùi. Mặc định 5.
• SML cần kiểm tra: không online liên tục ≥ (phút): trong ca mà máy không online lâu hơn -> ghi 'Cần check Acc - SML'. Mặc định 120.
• Tra từng cuộc: số phút TRƯỚC / SAU giờ nhỡ: khoảng thời gian lấy dữ liệu khi tra 1 cuộc nhỡ theo SĐT.
• Gom 1 mốc nếu các cuộc nhỡ cách nhau ≤ (phút): gom cuộc nhỡ gần nhau thành 1 mốc để so tải.
• So tải thứ 2-6: số ngày làm việc trước / So tải thứ 7 / CN / lễ: số tuần trước.
• Cao điểm xuất hóa đơn: số ngày cuối tháng (nêu trong đoạn gửi sếp; 2.3 cũng dùng để đề xuất thêm người).

## Các bước thao tác
1. Tab Nâng cao -> rê chuột lên tên dòng để xem giải thích chi tiết.
2. Sửa số -> 💾 Lưu Cài Đặt.

## Ví dụ thực tế
VD: Quy định mới: đạt khi tỷ lệ ≥ 97% -> sửa Ngưỡng = 97 -> Lưu. Từ lần chạy sau: Task 2 cảnh báo giải trình khi < 97%, 2.1 ghi nhận xét theo 97%, KPI lấy dòng giải trình theo 97%, 2.3 đề xuất số người để đạt 97%.
VD: Cuộc gọi đổ chuông 15 giây NV không nhấc: với mốc 13 giây -> 'trôi cuộc gọi'; đổ 8 giây rồi KH tắt -> 'KH ngắt sớm, NV chưa kịp nghe'.

## Lưu ý
⚠ Không được nhập số âm. Ngưỡng nhận số thập phân (vd 95.5), các ô khác là số nguyên.
"""

HELP["Cài đặt dùng chung giữa các task"] = """# CÀI ĐẶT DÙNG CHUNG GIỮA CÁC TASK

## Để làm gì?
Một số cài đặt nằm trong cửa sổ của 1 task nhưng nhiều task khác cũng đọc. Sửa 1 chỗ là tất cả đổi theo - không phải khai lại nhiều nơi.

## Bảng tra nhanh
• Tài khoản + mật khẩu CCS / Vala (⚙ Cài đặt chung) -> mọi task CCS / Vala.
• Mật khẩu chung chứng thư số (⚙ Cài đặt chung) -> 1.1 Gia hạn cert, 1.2 Xuất cert VPN.
• Thư mục lưu báo cáo (⚙ Cài đặt chung) -> mọi task xuất file.
• Kết nối MySQL (card 2.1 -> ⚙ Cài đặt MySQL) -> Task 2, 2.1, 2.2, Số liệu đợt lễ 2.3.
• Ngưỡng tỷ lệ đạt (2.2 -> Nâng cao) -> Task 2, 2.1, 2.2, KPI, Đề xuất số người 2.3.
• Ngày lễ (2.2 -> Ngày lễ) -> Task 2 (khung giờ SQL ngày lễ), 2.2 (khung giờ, so tải, hạn thuế), 2.3 (bỏ qua ngày lễ khi xếp tuần).
• Giờ SQL theo loại ngày (2.2 -> Giờ ca & SQL) -> 2.2 và tỷ lệ đáp ứng Task 2.
• Danh bạ SML (2.2 -> Danh bạ SML) -> 2.2, Task 2 (nhận biết có NV trực tối), Số liệu đợt lễ 2.3.
• Cao điểm xuất hóa đơn (2.2 -> Nâng cao) -> 2.2 và Đề xuất số người 2.3.
• Danh sách acc Work 59 (✏ Sửa danh sách acc) -> Work 59 (task 6) và Bàn giao Work 59 sáng (task 2).

## Ví dụ thực tế
VD: Thêm ngày nghỉ bù 01/09/2026 ở 2.2 -> Ngày lễ: Task 2 và 2.2 tính tỷ lệ ngày đó theo khung giờ ngày lễ, 2.3 tự không xếp ngày đó vào lịch tuần.

## Lưu ý
⚠ Dự kiến sau này chuyển các cài đặt dùng chung (ngưỡng, ngày lễ, ngày hóa đơn) sang ⚙ Cài đặt chung cho dễ tìm.
"""

HELP["MySQL tổng đài"] = """# ⚙ KẾT NỐI MYSQL TỔNG ĐÀI

## Để làm gì?
Tool đếm cuộc gọi (gọi đến, nghe, nhỡ, theo giờ...) trực tiếp từ cơ sở dữ liệu MySQL của tổng đài. Cửa sổ này khai địa chỉ + tài khoản để tool kết nối.

## Có những gì?
• Máy chủ (Server Host), Cổng (Port, thường 3306), Tài khoản (Username): đã điền sẵn giá trị mặc định của tổng đài.
• Mật khẩu (Password): xin quản trị tổng đài; cất trong Windows Credential Manager.
• 🔌 Kiểm tra kết nối: thử kết nối bằng giá trị đang gõ (chưa cần Lưu).
• 💾 Lưu.

## Các bước thao tác
1. Card 2.1 -> ⚙ Cài đặt MySQL.
2. Gõ mật khẩu (các ô khác giữ nguyên nếu không có thay đổi).
3. Bấm 🔌 Kiểm tra kết nối -> thấy '✅ Kết nối thành công (MySQL ...)'.
4. Bấm 💾 Lưu.

## Ví dụ thực tế
VD: Chạy 2.1 báo 'Access denied' -> mật khẩu MySQL đã bị đổi -> mở cửa sổ này, gõ mật khẩu mới -> 🔌 Kiểm tra ✅ -> Lưu -> chạy lại.
VD: Báo 'Can't connect' / timeout -> kiểm tra mạng nội bộ / VPN đã vào được chưa rồi Kiểm tra lại.

## Lưu ý
⚠ Kết nối này dùng chung cho Task 2, 2.1, 2.2 và Số liệu đợt lễ của 2.3.
⚠ Tool chỉ ĐỌC dữ liệu tổng đài, không ghi / sửa gì.
"""

HELP["Task 7 - Rà soát log"] = """# ⚙ CẤU HÌNH TASK 7 - RÀ SOÁT LOG & NKXL

## Để làm gì?
Task 7 tải file ghi âm cuộc gọi của NV, cho AI nghe và chấm theo tiêu chí, đối chiếu với Nhật ký xử lý (NKXL). Cửa sổ này chọn: lấy cuộc gọi ca nào, file dài cỡ nào, chiều gọi nào, của những NV nào, mỗi người bao nhiêu cuộc.
Mọi mục (trừ 'AI chấm song song') là của RIÊNG cấu hình chấm đang chọn - mỗi phòng / mỗi cấu hình có danh sách NV riêng. Mở từ card Task 7 = sửa cấu hình đang chọn cho Task 7; mở từ tab 'Nhân viên & nguồn gọi' trong cửa sổ Sửa cấu hình = sửa cấu hình đang mở (bấm Lưu cấu hình mới ghi lại).

## Có những gì?
• Ca làm việc: Cả ngày (07h30-18h00), Ca sáng (07h30-12h00), Ca chiều (13h00-17h00), Ngoài giờ (từ 17h00) - chỉ lấy cuộc gọi trong khung giờ này.
• Dung lượng Min / Max (KB): chỉ lấy file ghi âm trong khoảng này. File quá nhỏ = cuộc quá ngắn, không đủ nội dung; quá lớn = cuộc rất dài, AI chấm lâu / tốn.
• Chiều gọi: Cả hai / Chỉ KH gọi vào / Chỉ NV gọi ra - nhận theo tên file (máy lẻ đứng trước = gọi ra). Phòng Kinh doanh, Công nợ chủ yếu gọi ra.
• AI chấm song song (1-3, mặc định 2): số cuộc AI chấm cùng lúc; trong lúc AI chấm, tool tra NKXL trên CCS cho cuộc tiếp theo -> nhanh hơn, không đổi chất lượng. Key hay báo HTTP 429 thì đặt 1.
• Bảng nhân viên:
   - Ô tick: tick = rà soát NV này lần chạy tới.
   - Nhân viên (acc) + Máy lẻ: tool nhận ra cuộc gọi của ai qua máy lẻ (máy lẻ không được trùng giữa 2 người).
   - Số log: số cuộc lấy của NV đó (trống = 1).
   - SĐT chỉ định: muốn chấm đúng cuộc gọi với 1 khách hàng thì gõ SĐT; trống = lấy ngẫu nhiên.
• 🔍 Tìm, ➕ Thêm nhân viên, Chọn hết / Bỏ hết, ✖ xóa dòng.

## Các bước thao tác
1. Card 7 -> ⚙ Cài đặt Log & NV.
2. Chọn Ca làm việc; để Min / Max mặc định (300 - 1000 KB) nếu không có yêu cầu khác.
3. Bấm Bỏ hết -> tick những NV cần rà soát đợt này.
4. Điền Số log / SĐT chỉ định nếu cần.
5. 💾 Lưu NV & nguồn gọi -> về tool chính chọn ngày / tháng và chạy.

## Ví dụ thực tế
VD: Kiểm tra 3 NV mới, mỗi người 2 cuộc ca sáng -> Ca sáng; Bỏ hết; tick HoaNTb, LongLQb, PhuLV; Số log = 2 -> Lưu.
VD: KH 0912 345 678 phản ánh NV ChienMTc tư vấn sai -> tick ChienMTc, SĐT chỉ định = 0912345678, Số log = 1 -> tool chỉ lấy cuộc gọi của ChienMTc với số đó.
VD: NV mới vào: ➕ Thêm nhân viên -> acc HoaNTb, máy lẻ 3028 -> Lưu.

## Task 7.1 - chấm file ghi âm chọn tay
Để làm gì: chấm những file ghi âm anh / chị có sẵn trên máy (KH phản ánh, file phòng khác gửi...), không cần quét voiprecord.
1. Card 7.1: chọn Cấu hình chấm cho 7.1 (riêng, độc lập với Task 7).
2. 📂 Chọn file ghi âm -> mỗi file 1 dòng: NV · SĐT KH · Ngày giờ gọi · Chiều.
   - File đúng tên tổng đài: tool tự điền, sửa được nếu sai.
   - File đã đổi tên (vd log.wav): tự chọn / gõ NV, SĐT, ngày giờ (dd/mm/yyyy hh:mm). Đều không bắt buộc.
   - Trống SĐT -> không tra NKXL trên CCS, AI không tính thiếu NKXL là lỗi NV. Trống NV -> Excel ghi 'Không rõ'.
   - Chọn cả 2 file của cùng 1 cuộc gọi (bản '-..._OTXT') -> tool tự bỏ 1 bản.
3. Tick card 7.1 -> BẮT ĐẦU. Ô SĐT / ngày giờ sai định dạng thì tool báo, không chạy.

## Chấm theo cột nào?
Các cột đánh giá, prompt / điều kiện, điểm trừ nằm trong Cấu hình chấm (ô chọn ngay dưới dòng Task 7 trên card, nút ⚙ Sửa). Cửa sổ này chọn NV, ca, dung lượng, chiều gọi của cấu hình đó.

## File kết quả Excel
• 'Chi tiết cuộc gọi': Acc · Link log · Chiều gọi · Bóc băng (có mốc thời gian) · các cột đánh giá của cấu hình · các cột hệ thống đang bật.
• 'Tổng hợp': thông tin lần chạy, theo NV, theo từng cột đánh giá (tỷ lệ đạt), theo từng cột phân loại.
• 'Cần xem lại': cuộc có lỗi nghiêm trọng / chưa đủ căn cứ / điểm thấp / AI lỗi.
• Hết key / model AI giữa chừng hoặc bấm Dừng: file vẫn được lưu - cuộc chưa chấm ghi dòng hồng 'cần chấm tay'.
• Mọi kết quả còn lưu trong 📜 Lịch sử chấm 12 tháng để tra cứu / xuất lại.

## Lưu ý
⚠ Ô bị tô đỏ khi Lưu: acc trống / trùng, máy lẻ không phải 3-6 chữ số hoặc trùng người khác, SĐT không phải 10-11 số.
⚠ Thêm / sửa / xóa chỉ có hiệu lực sau khi bấm Lưu; xóa NV thì tool hỏi xác nhận.
⚠ Cuộc gọi đã chấm ở lần chạy trước không bị bốc lại (tool nhớ 12 tháng). Muốn chấm lại đúng 1 cuộc: điền SĐT chỉ định.
⚠ Task 7.1 nhận file .wav, .mp3, .aac, .ogg, .flac (OpenAI chỉ đọc .wav / .mp3, các định dạng khác cần Gemini key).
⚠ Model AI và API key sửa ở ⚙ Cài đặt chung (mục 2-5).
"""

HELP["Cấu hình chấm - Thông tin"] = """# CẤU HÌNH CHẤM - TỔNG QUAN & TAB THÔNG TIN

## Để làm gì?
Cấu hình chấm quyết định file Excel kết quả của Task 7 / 7.1 có những cột nào và AI chấm từng cột theo điều kiện gì. Mỗi phòng / mỗi loại cuộc gọi có thể có 1 cấu hình riêng (vd "HTKT Phòng 1", "Gia hạn CKS", "Hậu kiểm Kinh doanh") và chọn ở ô "Cấu hình chấm". Card Task 7 và card Task 7.1 mỗi card có ô chọn RIÊNG, chạy độc lập (vd Task 7 tự quét log Phòng 1 theo "HTKT Phòng 1", Task 7.1 chấm file phòng Kinh doanh gửi sang theo "Hậu kiểm Kinh doanh").

## Các tab
1. Thông tin: tên, phòng ban (ghi vào prompt: "nhân viên hậu kiểm của ..."), mô tả.
2. Nhân viên & nguồn gọi: danh sách NV, ca, dung lượng, chiều gọi của riêng cấu hình.
3. Bối cảnh chung: quy định / kiến thức dùng chung cho mọi cột.
4. Cột đánh giá: các cột bạn tự thêm, mỗi cột 1 prompt / điều kiện.
5. Cột hệ thống & điểm: cột tool tự điền + thang xếp loại.
6. Xem prompt: prompt đầy đủ sẽ gửi AI + 🧪 Chấm thử 1 file.

## Các bước tạo cấu hình cho 1 phòng mới
1. Card Task 7 (hoặc 7.1) -> ＋ Mới -> chọn "Không" (cấu hình trống) hoặc "Có" (sao chép cấu hình đang chọn). Lưu xong cấu hình mới được chọn luôn cho card vừa bấm.
2. Tab Thông tin: đặt tên, phòng ban.
3. Tab Bối cảnh chung: dán bảng giá / quy chuẩn / kịch bản của phòng.
4. Tab Cột đánh giá: ＋ Thêm cột cho từng tiêu chí.
5. Tab Xem prompt: đọc lại prompt -> 💾 Lưu cấu hình.
6. Chọn cấu hình đó ở card Task 7 và / hoặc card Task 7.1 rồi chạy.

## Ví dụ thực tế
VD: Phòng Kinh doanh: ＋ Mới (trống) -> tên "Hậu kiểm Kinh doanh" -> bối cảnh: bảng giá tháng 10 -> cột: Báo giá đúng (Đánh giá, -25, nghiêm trọng), Giữ chân KH (Đánh giá, -15), Kết quả cuộc gọi (Phân loại: Chốt đơn; Hẹn gọi lại; Từ chối)...
VD: Gửi cấu hình cho phòng khác: 📤 Xuất -> gửi file .cauhinh.json qua Vala -> bên kia bấm 📥 Nhập.

## Lưu ý
⚠ Mỗi lần Lưu phiên bản tăng 1; file Excel và Lịch sử chấm ghi tên + phiên bản cấu hình đã dùng. Các bản cũ xem / so sánh / khôi phục ở nút 🕘 Phiên bản (dưới cùng cửa sổ Sửa cấu hình).
⚠ Nếu 2 card cùng chọn 1 cấu hình thì sửa cấu hình đó là đổi cho cả 2 task (tab Thông tin có ghi "Đang được chọn ở: ...").
⚠ Task nào chọn cấu hình thì chấm MỌI cột đang Bật của cấu hình đó. Muốn 7.1 chấm cột khác Task 7 -> tạo cấu hình khác cho 7.1 (＋ Mới -> sao chép rồi bật / tắt cột).
⚠ Danh sách NV, ca, dung lượng, chiều gọi là của riêng từng cấu hình (tab Nhân viên & nguồn gọi).
"""

HELP["Cấu hình chấm - Nhân viên & nguồn gọi"] = """# CẤU HÌNH CHẤM - NHÂN VIÊN & NGUỒN GỌI

## Để làm gì?
Mỗi cấu hình chấm tự mang theo danh sách NV và cách lấy cuộc gọi của nó. Chọn cấu hình nào trên card là tool tự quét đúng NV, ca, dung lượng, chiều gọi của cấu hình đó và chấm bằng cột của cấu hình đó - đổi phòng / loại cuộc gọi không phải sửa lại danh sách NV.

VD:
  "HTKT Phòng 1": NV Phòng 1 (ThanhTTb, AnhBTVd...) · Cả ngày · 200-400 KB · Cả hai chiều · 13 cột HTKT
  "Hậu kiểm KD":  NV phòng Kinh doanh · Ca sáng · 300-1000 KB · Chỉ NV gọi ra · các cột KD

## Có những gì?
• Nhân viên: acc, máy lẻ (tool nhận cuộc gọi của ai qua máy lẻ), tick rà soát, số log, SĐT chỉ định.
• Ca làm việc, dung lượng file Min / Max.
• Chiều gọi: Cả hai / Chỉ KH gọi vào / Chỉ NV gọi ra (nhận theo tên file: máy lẻ đứng trước = gọi ra).
• Tab này hiện tóm tắt; nút ✏ Sửa danh sách NV & nguồn gọi mở bảng để sửa.

## Các bước thao tác
1. Card Task 7 -> chọn cấu hình -> ⚙ Sửa -> tab "Nhân viên & nguồn gọi" -> ✏ Sửa danh sách NV & nguồn gọi.
   (Hoặc nhanh hơn: nút "⚙ Cài đặt Log & NV" trên card Task 7 = sửa thẳng cấu hình đang chọn cho Task 7.)
2. Chọn Ca, Dung lượng, Chiều gọi.
3. ➕ Thêm nhân viên: acc + máy lẻ; tick những NV cần rà soát đợt này, số log, SĐT chỉ định nếu cần.
4. Mở từ cửa sổ Sửa cấu hình: bấm "✔ Xong" rồi 💾 Lưu cấu hình. Mở từ card: bấm "💾 Lưu NV & nguồn gọi" là lưu luôn.

## Dùng ở đâu?
➜ Task 7: quét đúng NV / ca / dung lượng / chiều gọi của cấu hình chọn cho Task 7.
➜ Task 7.1: nhận NV theo máy lẻ trong tên file, và là danh sách để chọn ở cột NV trên card 7.1.
➜ Lần đầu mở bản mới: danh sách NV, ca, dung lượng Task 7 cũ tự chuyển vào cấu hình đang chọn cho Task 7 (thường là HTKT Phòng 1); cấu hình khác bắt đầu với danh sách NV trống.

## Lưu ý
⚠ 📤 Xuất cấu hình gửi phòng khác KHÔNG kèm danh sách NV (bên nhận tự thêm NV của họ).
⚠ Nút '⚙ Cài đặt Log & NV' trên card Task 7 mở thẳng bảng này của cấu hình đang chọn cho Task 7.
⚠ 'AI chấm song song' là cài đặt chung của máy, không theo cấu hình.
"""

HELP["Cấu hình chấm - Bối cảnh chung"] = """# CẤU HÌNH CHẤM - BỐI CẢNH CHUNG

## Để làm gì?
Viết 1 lần các quy định / kiến thức mà nhiều cột cùng cần, AI áp dụng khi chấm mọi cột - không phải chép lại vào từng cột.

## Nên viết gì?
• Quy chuẩn lời chào / kết thúc cuộc gọi.
• Danh sách sản phẩm, dịch vụ; bảng giá, chương trình khuyến mãi (ghi rõ ngày hiệu lực).
• Quy chuẩn ghi nhật ký (NKXL phải có những mục nào).
• Các lưu ý nghiệp vụ (việc gì NV không bắt buộc làm, trường hợp nào không tính lỗi).

## Tool đã tự thêm sẵn (không cần viết)
➜ Chỉ dựa vào nội dung nghe được, không suy đoán.
➜ KHÔNG ĐẠT phải có dẫn chứng: mốc thời gian + trích nguyên văn câu nói.
➜ Không rõ -> CHƯA ĐỦ CĂN CỨ; tình huống không xảy ra -> KHÔNG PHÁT SINH.
➜ Không tự đặt thêm yêu cầu ngoài điều kiện đã khai.

## Ví dụ thực tế
VD: "KH dùng dịch vụ của bên khác (vd chữ ký số Ban Cơ yếu): NV không bắt buộc tư vấn cách liên hệ bên đó." -> cột Chuyên môn và cột Chốt vấn đề đều không trừ điểm cho trường hợp này.

## Lưu ý
⚠ Bối cảnh càng dài, prompt càng dài -> mỗi log tốn thêm chi phí (xem tab Xem prompt).
"""

HELP["Cấu hình chấm - Cột đánh giá"] = """# CẤU HÌNH CHẤM - CỘT ĐÁNH GIÁ

## Để làm gì?
Mỗi cột = 1 cột trong file Excel kết quả, AI chấm theo prompt / điều kiện của riêng cột đó. Cột cố định luôn có: Acc, Link log, Bóc băng.

## Có những gì?
• Tên cột: tiêu đề cột Excel.
• Kiểu:
   - Đánh giá: ĐẠT / KHÔNG ĐẠT / KHÔNG PHÁT SINH / CHƯA ĐỦ CĂN CỨ + nhận xét + dẫn chứng có mốc thời gian (ô tô màu xanh / đỏ / xám / vàng).
   - Phân loại: chọn 1 giá trị trong danh sách bạn khai (để trống danh sách thì AI tự ghi).
   - Nhận xét: đoạn chữ tự do (vd đề xuất coaching).
• Prompt / điều kiện: không bắt buộc - để trống thì AI tự đánh giá theo góc nhìn nhân viên hậu kiểm dựa vào tên cột.
• Điểm trừ nếu KHÔNG ĐẠT (chỉ kiểu Đánh giá): trống = không tính điểm.
• Lỗi nghiêm trọng: dính lỗi này thì xếp loại "KHÔNG ĐẠT - <tên cột>" dù còn bao nhiêu điểm.
• Bật / Tắt: tắt = tạm không chấm / không xuất cột đó (prompt vẫn giữ, bật lại lúc nào cũng được). Cột tắt hiện chữ mờ.
• ✎ Sửa, ↑ ↓ đổi thứ tự cột trong Excel, ✖ xóa.

## Các bước thao tác
1. ＋ Thêm cột -> nhập tên, chọn kiểu.
2. Viết vài dòng điều kiện: khi nào KHÔNG ĐẠT, khi nào ĐẠT, khi nào KHÔNG PHÁT SINH.
3. Nhập điểm trừ (nếu tính điểm), tick Lỗi nghiêm trọng nếu cần.
4. 💾 Lưu cột -> 💾 Lưu cấu hình.

## Ví dụ thực tế
VD: Cột "Thái độ" (Đánh giá, -30, nghiêm trọng): "KHÔNG ĐẠT khi NV cáu gắt, to tiếng, chen lời KH, đổ lỗi cho KH. ĐẠT khi lịch sự, kiên nhẫn."
➜ Kết quả trong Excel: KHÔNG ĐẠT (-30) / NV chen lời KH 2 lần. / Dẫn chứng: [01:12] NV: "Chị để em nói đã"
VD: Cột "Remote bảo mật" (Đánh giá, -10): "Chỉ xét khi NV remote máy KH: phải xin phép trước. Không remote -> KHÔNG PHÁT SINH."
VD: Cột "Dịch vụ phát sinh" (Phân loại): CKS; IVAN; TVAN; Hóa đơn điện tử; Khác.

## Lưu ý
⚠ Điểm = 100 - tổng điểm trừ các cột KHÔNG ĐẠT; KHÔNG PHÁT SINH và CHƯA ĐỦ CĂN CỨ không trừ.
⚠ AI kết luận KHÔNG ĐẠT mà không có trích dẫn -> tool tự đổi thành CHƯA ĐỦ CĂN CỨ.
⚠ Nhiều cột -> câu trả lời AI dài hơn, chậm và tốn hơn.
"""

HELP["Cấu hình chấm - Cột hệ thống & điểm"] = """# CẤU HÌNH CHẤM - CỘT HỆ THỐNG & ĐIỂM

## Có những gì?
• Cột hệ thống (tool tự điền, không cần prompt), bật / tắt từng cột:
   - NKXL (CCS): nội dung nhật ký tool lấy được trên CCS. Tra CCS bị lỗi (CCS chậm / lỗi trang) thì tool tự thử lại 1 lần; vẫn lỗi thì ô ghi '⚠ Lỗi tra cứu CCS - chưa lấy được NKXL, cần tự kiểm tra trên CCS' và AI KHÔNG tính lỗi NKXL cho NV ở cuộc đó.
   - Link hồ sơ CCS: bấm mở thẳng hồ sơ.
   - Điểm, Xếp loại: tool tự tính từ điểm trừ của các cột.
   - Lỗi trừ điểm: tên các cột KHÔNG ĐẠT + điểm trừ.
   - Kết luận chung: AI tóm tắt 1-2 câu.
• Thang xếp loại: mỗi dòng "từ điểm" + "tên xếp loại", phải có 1 mốc 0 điểm. ＋ Thêm mốc / ✖ xóa mốc (2-10 mốc); thêm ở cuối cũng được, khi Lưu tool tự sắp từ cao xuống thấp.

## Ví dụ thực tế
VD: Thang mặc định: 90 XUẤT SẮC · 75 ĐẠT · 60 CẦN CẢI THIỆN · 0 KHÔNG ĐẠT -> 85 điểm = ĐẠT.
VD: Phòng chỉ cần Đạt / Không đạt: 80 ĐẠT · 0 KHÔNG ĐẠT.

## Lưu ý
⚠ Sheet 'Cần xem lại' liệt kê cuộc có điểm dưới mốc của bậc thứ 2 (thang mặc định: dưới 75). Thang chỉ 2 mốc (vd 80 ĐẠT · 0 KHÔNG ĐẠT): mọi cuộc dưới mốc trên cùng (dưới 80) đều vào 'Cần xem lại'.
"""

HELP["Cấu hình chấm - Xem prompt"] = """# CẤU HÌNH CHẤM - XEM PROMPT & CHẤM THỬ

## Để làm gì?
• Xem prompt: xem nguyên văn prompt tool sẽ gửi AI cho mỗi cuộc gọi (phòng ban, bối cảnh chung, các cột đang Bật, quy tắc cố định, cấu trúc kết quả) để kiểm tra trước khi chạy thật.
• 🧪 Chấm thử 1 file: cho AI chấm ngay 1 file ghi âm theo cấu hình ĐANG SỬA (chưa cần Lưu) để xem từng cột chấm có đúng ý không, trước khi chạy hàng loạt.

## Có những gì?
• Prompt TỰ CẬP NHẬT mỗi khi mở tab này (không cần bấm gì): sửa ở tab khác rồi quay lại là thấy prompt mới.
• Số ký tự / token cạnh nút: độ dài prompt, càng dài mỗi log càng tốn (chưa tính phần ghi âm ~32 token / giây).
• Nút 🧪 Chấm thử 1 file: mở cửa sổ chấm thử.

## Các bước chấm thử
1. Bấm 🧪 Chấm thử 1 file (cấu hình đang có lỗi như trùng tên cột thì tool báo để sửa trước).
2. 📂 Chọn file ghi âm trên máy -> NV / SĐT / ngày giờ tự điền theo tên file (sửa được, đều không bắt buộc).
3. Muốn chấm cả các cột về NKXL: dán nội dung NKXL vào ô NKXL (chấm thử không tự tra CCS). Để trống thì AI không tính thiếu NKXL là lỗi NV.
4. Bấm ▶ Chấm thử -> xem tiến trình, rồi kết quả: điểm, xếp loại, lỗi trừ điểm, từng cột (kết luận + nhận xét + dẫn chứng có mốc thời gian), kết luận chung, bóc băng, chi phí.
5. Cột nào chấm chưa đúng ý: Đóng -> tab Cột đánh giá -> ✎ Sửa prompt cột đó -> quay lại chấm thử. Ưng ý rồi mới 💾 Lưu cấu hình.

## Ví dụ thực tế
VD: Cột "Lời chào đầu" hay bị KHÔNG ĐẠT oan vì NV chào "Alo Bkav xin nghe" -> thêm vào Bối cảnh chung: "Lời chào hợp lệ gồm cả 'Alo Bkav xin nghe'" -> chấm thử lại đúng file đó -> ĐẠT -> Lưu.
VD: Tạo cấu hình mới cho phòng KD: thêm cột -> chấm thử 2-3 file gọi ra điển hình -> chỉnh điều kiện -> Lưu -> mới chạy Task 7 cả tháng.

## Lưu ý
⚠ Prompt hiển thị dùng dữ liệu mẫu cho NKXL / NV / SĐT; khi chạy thật tool chèn dữ liệu của từng cuộc gọi.
⚠ Chấm thử dùng đúng API key / model như khi chạy thật và có tính phí như 1 log; không ghi Excel, không ghi Lịch sử chấm.
⚠ ⏹ Hủy để dừng giữa chừng (lượt AI đang gửi dở có thể vẫn bị tính phí).
"""

HELP["Cấu hình chấm - Lịch sử phiên bản"] = """# 🕘 LỊCH SỬ PHIÊN BẢN CẤU HÌNH

## Để làm gì?
Mỗi lần bấm 💾 Lưu cấu hình, tool tự giữ lại 1 bản đầy đủ của cấu hình. Sửa prompt mà AI chấm tệ hơn, xóa nhầm cột, đổi điểm trừ rồi muốn quay lại... -> mở danh sách phiên bản, xem bản cũ trông thế nào, thấy đúng thì khôi phục.

## Có những gì?
• Danh sách phiên bản (mới nhất trên cùng), mỗi dòng:
   - Phiên bản: v1, v2... (dòng 'đang dùng' = bản tool đang chấm).
   - Lưu lúc: thời điểm bấm Lưu.
   - Thay đổi so với bản trước: tool TỰ GHI - thêm / xóa / sửa cột nào (sửa prompt, đổi điểm trừ, bật / tắt...), sửa Bối cảnh chung (+/- bao nhiêu dòng), đổi thang xếp loại, cột hệ thống, NV, chiều gọi...
   - 👁 Xem và ↩ Khôi phục.
• Cửa sổ 👁 Xem 1 phiên bản (chỉ xem, không sửa) - luôn SO SÁNH với 1 bản khác:
   - Xem bản CŨ -> mặc định so với bản ĐANG DÙNG (biết khôi phục bản này thì thay đổi gì).
   - Xem bản ĐANG DÙNG -> mặc định so với bản LIỀN TRƯỚC (biết lần lưu gần nhất đã sửa gì).
   - Ô "So sánh với" (góc trên bên phải): đổi sang phiên bản bất kỳ để so.
   - Dòng tóm tắt "Thay đổi từ vA → vB: ..." (luôn viết theo chiều bản cũ -> bản mới).
   - Bảng cột đánh giá đầy đủ (Bật, Tên, Kiểu, Điểm trừ, Nghiêm trọng, Prompt đầy đủ), tô màu:
       🟨 Có sửa - ô khác nhau có thêm dòng "(vX: giá trị ở bản so sánh)"; prompt có sửa thì hiện cả 2 bản để so.
       🟩 Chỉ có ở bản đang xem (bản so sánh không có cột đó).
       🟦 Chỉ có ở bản so sánh (bản đang xem không có cột đó).
   - Bối cảnh chung (khác bản so sánh thì hiện 2 khung cạnh nhau).
   - Cột hệ thống, thang xếp loại, NV & nguồn gọi lúc lưu - dòng chữ vàng = khác bản so sánh.
   - Dải "Ghi chú màu" ở cuối cửa sổ (luôn hiện, cạnh nút Khôi phục) - rê chuột vào từng màu để xem giải thích.
   - Nút ↩ Khôi phục bản này.

## Các bước thao tác
1. Card Task 7 / 7.1 -> chọn cấu hình -> ⚙ Sửa -> nút 🕘 Phiên bản (dưới cùng cửa sổ, cạnh 💾 Lưu cấu hình).
2. Đọc cột "Thay đổi so với bản trước" để tìm bản cần quay lại.
3. Bấm 👁 Xem bản đó -> xem tóm tắt + các ô tô màu để chắc chắn đúng bản (muốn so với bản khác: đổi ô "So sánh với").
4. Bấm ↩ Khôi phục (trong cửa sổ Xem hoặc ngay ở danh sách) -> xác nhận.
5. Cửa sổ Sửa cấu hình tự đóng; bấm ⚙ Sửa lại để xem / sửa tiếp bản vừa khôi phục.

## Ví dụ thực tế
VD: Hôm qua (v6) sửa prompt cột "Chuyên môn" cho chặt hơn, hôm nay AI chấm KHÔNG ĐẠT oan nhiều -> 🕘 Phiên bản -> dòng v6 ghi 'Cột "Chuyên môn": sửa prompt / điều kiện' -> 👁 Xem v5 -> thấy prompt cũ và prompt mới cạnh nhau -> ↩ Khôi phục v5 -> tool tạo v7 có nội dung giống v5.
VD: Lỡ xóa cột "NKXL đầy đủ" -> 👁 Xem bản trước đó -> cột hiện màu 🟩 'Chỉ có ở bản này' -> ↩ Khôi phục.

## Lưu ý
⚠ Khôi phục KHÔNG xóa bản nào: bản cũ được chép thành phiên bản MỚI -> lỡ khôi phục nhầm vẫn quay lại được.
⚠ Khôi phục giữ nguyên danh sách NV & nguồn gọi hiện tại (chỉ quay lại cách chấm: cột, prompt, bối cảnh, điểm, cột hệ thống, thang).
⚠ Thay đổi chưa Lưu trong cửa sổ Sửa cấu hình sẽ mất khi khôi phục -> Lưu trước nếu cần.
⚠ Giữ 30 bản gần nhất mỗi cấu hình; xóa cấu hình thì lịch sử phiên bản của nó cũng bị xóa.
⚠ Sửa NV & nguồn gọi từ nút '⚙ Cài đặt Log & NV' trên card không tạo phiên bản mới (không đổi cách chấm).
⚠ Phiên bản chỉ lưu trên máy này, không đi kèm khi 📤 Xuất cấu hình. Lịch sử chấm vẫn xuất lại Excel đúng phiên bản lúc chạy.
"""

HELP["Lịch sử chấm"] = """# 📜 LỊCH SỬ CHẤM

## Để làm gì?
Mỗi lần chạy Task 7 / 7.1, tool tự lưu kết quả từng cuộc (chỉ lưu chữ, không lưu file ghi âm) cùng bản chụp cấu hình chấm lúc đó. Cửa sổ này để tra cứu lại và xuất lại file Excel giống hệt lần đầu, kể cả khi đã sửa cấu hình sau đó.

## Có những gì?
• Bộ lọc: Từ ngày / Đến ngày (mặc định 7 ngày gần nhất), NV, SĐT, Task, lọc theo ngày chấm hay ngày gọi.
• Tab Lần chạy: mỗi lần chạy 1 dòng -> 📤 Xuất lại Excel (tạo file mới từ lịch sử, đủ 3 sheet), 📂 Mở file gốc (mở đúng file đã xuất lúc chạy, giữ cả chỉnh sửa tay; chỉ hiện khi file còn ở chỗ cũ), 🗑 xóa.
• Tab Cuộc gọi: từng cuộc đã chấm -> 👁 Xem chi tiết từng cột; tick nhiều cuộc -> 📤 Xuất Excel các cuộc đã chọn.
• Phân trang: mỗi trang 100 dòng, ◀ Trang trước / Trang sau ▶ ở dưới bảng. Cuộc đã tick vẫn giữ khi chuyển trang; "Chọn hết" chọn mọi trang.
• Mở từ card Task 7 / 7.1 thì ô Task lọc sẵn theo task đó (đổi sang "Tất cả task" để xem cả 2).
• Chân cửa sổ: dung lượng đang dùng, xóa lịch sử cũ hơn N tháng.

## Ví dụ thực tế
VD: Sếp hỏi lại kết quả chấm tuần trước: đặt Từ ngày - Đến ngày -> 🔍 Tìm -> tab Lần chạy -> 📤 Xuất lại Excel.
VD: Xem lại mọi cuộc của ThuyTRT trong tháng: NV = ThuyTRT, khoảng ngày cả tháng -> tab Cuộc gọi.

## Lưu ý
⚠ Tự xóa lịch sử cũ hơn 12 tháng. Khoảng 10-15 KB / cuộc (1.000 cuộc ≈ 10-15 MB).
⚠ Xuất nhiều cuộc cùng lúc chỉ được khi các cuộc cùng task và cùng phiên bản cấu hình (vì cột giống nhau).
"""

HELP["Work 59 - Phân công"] = """# ⚙ CẤU HÌNH PHÂN CÔNG WORK 59 (task 6)

## Để làm gì?
Task 6 chạy liên tục trên CCS: mở nhận việc (100%) cho acc NGUỒN, rồi cứ mỗi chu kỳ quét hàng đợi Work 59 ('Gọi HTKT CKS (59)') và chia đều hồ sơ của acc Nguồn cho các acc ĐÍCH theo vòng. Cửa sổ này chọn ai là Nguồn, ai là Đích.

## Có những gì?
• ✏ Sửa danh sách acc: thêm / bớt acc trong danh sách (dùng chung với Bàn giao Work 59 sáng).
• Ô 1 - Acc MỞ NHẬN VIỆC (Nguồn): acc được bật nhận việc 100%, hồ sơ đổ về acc này rồi tool chuyển đi.
• Ô 2 - Acc NHẬN VIỆC CHUYỂN ĐẾN (Đích): các acc nhận hồ sơ, chia lần lượt từng người.
• Ô 🔍 tìm ở mỗi ô.
• Chu kỳ quét (giây) sửa trên card: ô 'Quét mỗi [..] giây'.

## Các bước thao tác
1. Card 6 -> ⚙ Cài đặt Acc.
2. Thiếu acc trong danh sách: ✏ Sửa danh sách acc -> thêm -> Lưu danh sách.
3. Ô 1: tick acc Nguồn (thường người trực tối).
4. Ô 2: tick các acc Đích (người đang làm ca).
5. 💾 Lưu Cấu Hình -> tick card 6 -> chạy.

## Ví dụ thực tế
VD: Tối nay AnhLVb trực, hồ sơ chia cho AnhNHv, ChienMTc, PhuLV -> Ô 1 tick AnhLVb; Ô 2 tick 3 người kia -> Lưu.
➜ Kết quả: 7 hồ sơ mới vào AnhLVb -> AnhNHv nhận hồ sơ 1, 4, 7; ChienMTc 2, 5; PhuLV 3, 6. Chu kỳ sau chia tiếp từ người kế tiếp.
VD: Giữa chừng PhuLV về sớm -> mở cửa sổ này, bỏ tick PhuLV ở ô 2 -> Lưu. Task đang chạy tự đọc cấu hình mới ở chu kỳ sau, không cần dừng.

## Lưu ý
⚠ Một acc không được vừa là Nguồn vừa là Đích (tool không cho Lưu).
⚠ Xóa 1 acc khỏi danh sách thì acc đó cũng tự bị bỏ tick ở cả Work 59 và Bàn giao sáng.
"""

HELP["Bàn giao Work 59 sáng"] = """# ⚙ BÀN GIAO WORK 59 BUỔI SÁNG (trong task 2)

## Để làm gì?
Đầu ngày, khi tick 'Bàn giao Work 59' trên card 2, tool:
1. Ngắt nhận việc (đặt 0%) cho các acc TRỰC ĐÊM - để hồ sơ mới không đổ về người vừa hết ca.
2. Chia đều hồ sơ Work 59 còn tồn của acc trực đêm cho các acc CA NGÀY.
Cửa sổ này chọn ai trực đêm, ai ca ngày.

## Có những gì?
• ✏ Sửa danh sách acc (dùng chung với Work 59 task 6).
• Ô 1 - Acc TRỰC ĐÊM (ngắt về 0%).
• Ô 2 - Acc CA NGÀY (nhận hồ sơ còn lại).

## Các bước thao tác
1. Card 2 -> ⚙ Cài đặt acc.
2. Ô 1 tick người trực đêm qua; Ô 2 tick người làm ca ngày hôm nay.
3. 💾 Lưu Cấu Hình.
4. Trên card 2 tick 'Bàn giao Work 59' -> chạy task 2.

## Ví dụ thực tế
VD: Đêm qua AnhLVb trực, sáng nay còn tồn 5 hồ sơ; ca ngày có AnhNHv, ChienMTc -> Ô 1 tick AnhLVb; Ô 2 tick AnhNHv, ChienMTc -> Lưu -> chạy task 2.
➜ Kết quả: AnhLVb về 0% nhận việc; 5 hồ sơ tồn chia lần lượt: AnhNHv nhận 3, ChienMTc nhận 2. Log ghi 'Xong: đã chuyển 5 hồ sơ'.

## Lưu ý
⚠ Ngắt 0% làm TRƯỚC, sau đó mới chia; ngắt lỗi thì tool vẫn chia và báo 'kiểm tra tay trên CCS'.
⚠ Một acc chỉ được ở 1 bên.
"""

HELP["Sửa danh sách acc"] = """# ✏ SỬA DANH SÁCH ACC

## Để làm gì?
Quản lý danh sách acc hiện trong các ô tick (Work 59, Bàn giao sáng...). Thêm người mới, sửa acc gõ sai, xóa người nghỉ.

## Có những gì?
• Ô 'Nhập acc mới rồi Enter...' + ➕ Thêm.
• Mỗi dòng 1 acc: sửa trực tiếp trong ô; ✖ để xóa.
• Dòng đếm số acc (và số tối thiểu cần có, nếu có).
• 💾 Lưu danh sách.

## Các bước thao tác
1. Gõ acc mới vào ô trên cùng -> Enter (thêm được liên tục).
2. Sửa / xóa các dòng cần thay đổi.
3. 💾 Lưu danh sách -> có xóa acc thì tool hỏi xác nhận.

## Ví dụ thực tế
VD: NV mới HoaNTb vào nhóm xử lý Work 59 -> gõ HoaNTb -> Enter -> Lưu danh sách -> quay lại cửa sổ trước thấy HoaNTb ở cả 2 ô tick.
VD: Gõ nhầm 'ChienMTC' -> sửa thành 'ChienMTc' -> Lưu.

## Lưu ý
⚠ Acc chỉ gồm chữ không dấu, số và dấu _ . - (không có khoảng trắng); acc trùng thì tô đỏ, không lưu.
⚠ Viết đúng hoa / thường như trên CCS để tool tìm đúng người.
"""

HELP["Hậu kiểm ICD - Danh sách NV"] = """# ✏ DANH SÁCH NV HẬU KIỂM ICD (task 5)

## Để làm gì?
Mỗi lần chạy task 5, tool bốc NGẪU NHIÊN 6 NV trong danh sách này, chia 3 nhóm x 2 người để hậu kiểm trạng thái / tình huống KT ICD. Danh sách này là 'bể' để bốc.

## Có những gì?
• Ô nhập acc mới + ➕ Thêm; mỗi dòng 1 acc, ✖ để xóa.
• Dòng đếm: số acc hiện có (cần ít nhất 6).

## Các bước thao tác
1. Card 5 -> ⚙ Cài đặt NV.
2. Thêm người mới vào nhóm hậu kiểm, xóa người đã chuyển bộ phận.
3. 💾 Lưu danh sách.

## Ví dụ thực tế
VD: Danh sách có 10 NV -> lần chạy này tool bốc ngẫu nhiên 6 người, vd nhóm 1: AnhNHv + PhuLV, nhóm 2: ChienMTc + HoaNTb, nhóm 3: LongLQb + AnhLVb.
VD: Chỉ còn 5 NV -> tool không cho Lưu ('Cần ít nhất 6 acc'), phải thêm người.

## Lưu ý
⚠ Acc chỉ gồm chữ không dấu, số và dấu _ . - ; không trùng.
"""
