(() => {
  const help = {
    tooltips: {
      "config.scope": "Cấu hình có 3 tầng: Hệ thống (áp dụng cho tất cả) → Nhóm → Cá nhân. Khi chạy: có giá trị Cá nhân thì dùng; không có thì dùng của Nhóm; không có nữa thì dùng của Hệ thống.",
      "config.source": (element) => {
        const source = element.textContent.trim() || "Mặc định";
        return `Giá trị đang dùng lấy từ tầng ${source}.`;
      },
      "config.reset": "Xóa giá trị riêng ở tầng này để quay về dùng giá trị của tầng trên. Ví dụ: Nhóm đang đặt link B, bỏ ghi đè thì cả nhóm dùng lại link A của Hệ thống.",
      "config.lock": "Khóa cứng giá trị ở tầng này: tầng dưới (Nhóm/Cá nhân) không sửa được, ô hiện 🔒. Dùng cho mục quan trọng như khóa API, MySQL, link báo cáo chính thức.",
      "config.locked": (element) => {
        const text = element.textContent;
        const source = text.includes("Hệ thống") ? "Hệ thống" : "Nhóm";
        return `Quản trị đã khóa mục này ở tầng ${source}; muốn đổi hãy liên hệ quản trị.`;
      },
      "config.secret": "Giá trị được mã hóa, không bao giờ hiện lại. Bấm Đổi để nhập giá trị mới, Xóa để bỏ.",
      "config.save": "Lưu các thay đổi ở phạm vi đang chọn. Mỗi lần lưu tạo một phiên bản mới để có thể xem lại hoặc khôi phục.",
      "config.compare": "So sánh hai phiên bản đã chọn để xem mục nào đổi. So sánh chỉ xem, không sửa cấu hình.",
      "config.history": "Các phiên bản cũ được giữ lại. Khôi phục sẽ tạo phiên bản mới; lịch sử cũ vẫn còn nguyên.",
      "config.import": "Chuyển 1 lần các cài đặt của tool desktop trên máy chủ (config.json + mật khẩu đã lưu) sang web. Chỉ đọc, không sửa tool desktop; không nhập tài khoản CCS. Có màn xem trước trước khi lưu.",
      "config.import.existing": "Mục này đã có cấu hình trên web. Chọn ghi đè nếu muốn thay bằng dữ liệu từ tool desktop; nếu không chọn, mục hiện có được giữ nguyên.",
      "config.import.new": "Mục này chưa có cấu hình trên web; xác nhận sẽ thêm vào phạm vi được ghi bên cạnh.",
      "config.import.overwrite": "Nếu bật, mục đã có sẽ được thay bằng giá trị từ tool desktop. Nếu tắt, mục đã có được giữ nguyên.",
      "run.start": "Bắt đầu một lượt mới với thông số đã nhập. Lượt chỉ hiển thị cho bạn và quản trị.",
      "run.pause": "Tạm dừng lượt này: tool dừng sau khi xong bước đang làm (có thể chờ vài giây). Bấm Tiếp tục để chạy tiếp.",
      "run.resume": "Tiếp tục lượt đang tạm dừng; các lượt khác không bị ảnh hưởng.",
      "run.stop": "Dừng hẳn lượt này: tool dừng sau khi xong bước đang làm. Không dừng được thì quản trị dùng Ngắt cứng.",
      "run.kill": "Buộc tắt ngay tiến trình của lượt và trình duyệt đi kèm. Chỉ dùng khi Dừng hẳn không xử lý được.",
      "run.screenshot": "Chụp ảnh màn hình trình duyệt của lượt này ở bước kế tiếp (vài giây sau).",
      "prompt.answer": "Gửi câu trả lời này về đúng lượt đang chờ. Nội dung không được lưu trong lịch sử cấu hình hay log.",
      "prompt.open": "Mở các yêu cầu đang chờ bạn trả lời, chẳng hạn mã OTP hoặc xác nhận.",
      "run.log": "Mở log và kết quả của lượt này. Chỉ người chạy và quản trị được xem.",
      "run.file": "Tải file kết quả do lượt này tạo. Chỉ người chạy và quản trị được tải.",
      "log.copy": "Sao chép nội dung log đang được hiển thị vào bộ nhớ tạm.",
      "log.download": "Tải toàn bộ log của lượt này thành tệp văn bản.",
      "log.autoscroll": "Tự cuộn xuống cuối khi log có dòng mới. Bỏ chọn để đọc log cũ mà không bị kéo xuống.",
      "log.filter": (element) => {
        const filter = element.dataset.logFilter;
        return filter === "error" ? "Chỉ hiện các dòng báo lỗi." :
          filter === "warning" ? "Chỉ hiện các dòng cần lưu ý." :
            "Hiện mọi dòng log.";
      },
      "log.new": "Cuộn xuống cuối để xem các dòng log mới nhất.",
      "admin.lock": "Khóa tài khoản để người này không đăng nhập được. Mở khóa sẽ cho phép đăng nhập lại.",
      "admin.group": "Chọn nhóm sẽ thêm người dùng vào nhóm đó; quyền task của họ lấy từ nhóm (có thể đặt thêm quyền riêng ở mục 3 của khung chi tiết).",
      "admin.permission.use": "Cho phép thành viên nhóm mở và chạy task này.",
      "admin.permission.edit": "Sửa cấu hình = được mở tab Cấu hình. Xếp lịch, Kiểm tra tỷ lệ, Chấm log: sửa được cho cả nhóm; task khác: chỉ lưu được bản Cá nhân (chỉ lượt của mình dùng). Các mục dùng chung (Nhân sự, Ngày lễ, Work 59, Tổng đài...) nằm cuối tab Cấu hình của task dùng nó – có quyền Sửa cấu hình task đó là sửa được (đổi cho cả các task cùng dùng). Cần bật cả quyền Dùng.",
      "admin.run.stop": "Dừng hẳn lượt của người này (sau khi xong bước đang làm); lượt khác không bị ảnh hưởng.",
      "admin.run.kill": "Buộc tắt lượt của người này và trình duyệt đi kèm. Chỉ dùng nếu Dừng hẳn không được.",
      "generic.button": (element) => {
        const label = element.getAttribute("aria-label") || element.textContent.trim() || element.title;
        return label ? `Bấm để ${label.charAt(0).toLocaleLowerCase("vi")}${label.slice(1)}.` : "Bấm để thực hiện thao tác đang hiển thị.";
      },
      "generic.input": (element) => {
        const label = element.labels?.[0]?.textContent.trim() ||
          element.getAttribute("aria-label") ||
          element.placeholder ||
          element.name ||
          "giá trị này";
        return `Nhập ${label}.`;
      },
      "generic.checkbox": (element) => {
        const label = element.labels?.[0]?.textContent.trim() || element.getAttribute("aria-label") || "tùy chọn này";
        return `Bật / tắt: ${label}.`;
      },
      "generic.select": (element) => {
        const label = element.labels?.[0]?.textContent.trim() || element.getAttribute("aria-label") || "mục";
        return `Chọn ${label} để lọc hoặc xác định phạm vi thao tác.`;
      },
      "generic.status": (element) => {
        const raw = `${element.dataset.status || ""} ${element.className || ""} ${element.getAttribute("title") || ""} ${element.textContent.trim()}`.toLocaleLowerCase("vi");
        if (raw.includes("đợt") || raw.includes("sắp có")) return "Task này chưa được triển khai ở đợt hiện tại.";
        const labels = [
          ["suspected_hung", "Nghi treo"],
          ["running", "Đang chạy"],
          ["paused", "Tạm dừng"],
          ["queued", "Đang xếp hàng"],
          ["completed", "Hoàn tất"],
          ["failed", "Lỗi gần nhất"],
          ["stopped", "Đã dừng"],
          ["active", "Đang hoạt động"],
          ["locked", "Đã khóa"],
          ["pending", "Chờ cấp quyền"]
        ];
        const match = labels.find(([key]) => raw.includes(key));
        return `Trạng thái hiện tại: ${match ? match[1] : element.textContent.trim() || element.getAttribute("title") || "Chưa có trạng thái."}.`;
      },
    },
    topics: {
      overview: {
        title: "Tổng quan",
        paragraphs: [
          "Đây là nơi xem nhanh tình hình lượt chạy của bạn. Các nút ở từng lượt chỉ tác động đến lượt đó.",
          "4 ô số liệu bấm được: Đang chạy (cuộn tới danh sách lượt đang chạy), Chờ bạn nhập (mở 🔔 để nhập OTP / xác nhận), Xong hôm nay / Lỗi hôm nay (mở danh sách lượt, bấm vào lượt để xem log, tải file).",
          "Chọn một task ở menu bên trái (gom theo nhóm, bấm tên nhóm để mở / thu gọn) hoặc ở Truy cập nhanh."
        ]
      },
      task: {
        title: "Trang task",
        paragraphs: [
          "Tab Chạy: nhập tham số từ trên xuống (rê chuột vào ô để xem giải thích + ví dụ) rồi bấm ▶ Chạy. Lượt mới hiện ở 'Lượt của tôi' bên phải; bấm Xem log để theo dõi trực tiếp.",
          "Mỗi lượt độc lập: ⏸ Tạm dừng / ▶ Tiếp tục / ⏹ Dừng hẳn chỉ tác động lượt đó. Lượt đang xếp hàng có dòng ⏳ ghi lý do chờ (vd chờ lượt Vala khác của bạn). 🗑 xóa hẳn lượt đã xong (log, file, ảnh chụp); 'Xóa toàn bộ lượt đã xong' dọn cả danh sách.",
          "Khi task cần bạn trả lời (OTP Vala, xác nhận gia hạn cert, xác nhận ghi đè CCS…) chuông 🔔 sáng lên – mở và trả lời trong thời gian chờ.",
          "Task chạy bằng tài khoản Bkav của chính bạn (CCS / Vala). Lượt ⏰ hẹn giờ chạy bằng acc ở ô 'Chạy bằng' của lịch (trống = quản trị lưu lịch gần nhất); lượt ↪ tự gọi chạy bằng acc của lượt đã gọi nó. Log và file chỉ người chạy và quản trị xem được. Tab Cấu hình cần quyền 'Sửa cấu hình': Sửa cấu hình = được mở tab Cấu hình. Xếp lịch, Kiểm tra tỷ lệ, Chấm log: sửa được cho cả nhóm; task khác: chỉ lưu được bản Cá nhân (chỉ lượt của mình dùng). Các mục dùng chung (Nhân sự, Ngày lễ, Work 59, Tổng đài...) nằm cuối tab Cấu hình của task dùng nó – có quyền Sửa cấu hình task đó là sửa được (đổi cho cả các task cùng dùng)."
        ]
      },
      history: {
        title: "Lịch sử lượt chạy",
        paragraphs: ["Lọc theo ngày hoặc trạng thái rồi mở log để xem lại. Tệp kết quả tải từ chính lượt tương ứng. 🗑 xóa từng lượt / xóa toàn bộ lượt đã xong (không khôi phục được – tải file cần giữ trước)."]
      },
      // ---------- Hướng dẫn từng task (nút ? cạnh tên task) ----------
      "task.kiem_tra_cert": {
        title: "Kiểm tra hạn chứng thư số EJBCA (30 ngày)",
        paragraphs: [
          "Đăng nhập EJBCA bằng file .p12 đặt ở tab Cấu hình → Chứng thư số (dùng chung 3 task Chứng thư số), tìm các cert hết hạn trong 30 ngày, đọc ngày hết hạn từng cert rồi xuất file .txt.",
          "File kết quả dùng làm đầu vào cho task 'Tự động gia hạn chứng thư số'. Không có cert sắp hết hạn thì không xuất file."
        ],
        examples: [
          ["Lần đầu dùng", "tab Cấu hình → Chứng thư số → chọn file .p12 + mật khẩu → 💾 Lưu; rồi về task bấm ▶ Chạy"],
          ["Báo 'Không vào được trang quản trị EJBCA'", "File .p12 hết hạn / sai mật khẩu / máy chủ không tới được 10.3.10.137 – kiểm tra rồi chạy lại"]
        ]
      },
      "task.gia_han_cert": {
        title: "Tự động gia hạn chứng thư số",
        paragraphs: [
          "Với mỗi username: thêm End Entity mới (.1 → .2…), enroll lấy .p12, tách .cer + .key (DES-CBC) + Pass.txt, nén .zip; xong xóa username cũ trên EJBCA.",
          "Trước khi làm gì, tool hỏi xác nhận đúng danh sách ở 🔔 – chọn Không để hủy. Username mới đã tồn tại thì bỏ qua (tránh cấp trùng). Tải các .zip + Ket_qua_gia_han.txt ở lượt chạy."
        ],
        examples: [
          ["Gia hạn theo kết quả task Kiểm tra", "Chọn file Cert_Sap_Het_Han_30_Ngay_….txt (xóa bớt dòng nếu không gia hạn hết) → ▶ Chạy → 🔔 Có"],
          ["Gia hạn vài người", "Dán username vào ô 2, mỗi dòng 1 người, vd nguyenvana.1"]
        ]
      },
      "task.export_cert_vpn": {
        title: "Xuất cert VPN thủ công từ file .p12",
        paragraphs: ["Tải lên 1 hoặc nhiều file .p12 → mỗi file ra 1 gói .zip (.cer + .key DES-CBC + Pass.txt). Mật khẩu: ô 'Mật khẩu file .p12' (nếu nhập, không lưu lại) hoặc mật khẩu chung chứng thư số ở tab Cấu hình → Chứng thư số."],
        examples: [["File .p12 có mật khẩu khác", "Nhập ô 'Mật khẩu file .p12' – mật khẩu này cũng ghi vào Pass.txt"]]
      },
      "common": {
        title: "Mục dùng chung với task khác",
        paragraphs: [
          "Dữ liệu NHIỀU task cùng dùng chỉ lưu 1 chỗ nên không bao giờ lệch: hiện ở cuối tab Cấu hình của MỖI task dùng nó (phần '🔗 Dùng chung với task khác'). Sửa ở task nào cũng được – các task còn lại lấy giá trị mới từ lượt chạy tiếp theo. Mỗi nhóm (Phòng 1, Kinh doanh...) có 1 bộ riêng.",
          "Mỗi mục có dòng '🔗 Dùng chung với:' (bấm tên task để mở task đó) và ⓘ: di chuột vào để xem dùng cho task nào, để làm gì, liên kết với task nào.",
          "Tab Nhân sự: 1 bảng người dùng chung (acc, SML, phòng, việc làm được, Work 59, hậu kiểm, nghỉ dài ngày). Tab Ngày lễ & mục tiêu: ngày lễ, ngưỡng tỷ lệ đạt (dưới ngưỡng → tự gọi Kiểm tra tỷ lệ đáp ứng), cao điểm hóa đơn, giờ SQL theo loại ngày. Tab Work 59: danh sách acc, acc ngắt buổi sáng / ca ngày (bàn giao sáng), phân chia buổi tối. Tab Chứng thư số: .p12 đăng nhập EJBCA + mật khẩu (lưu mã hóa). Tab Tổng đài: server, tài khoản, hàng đợi 6801 / 6803, cấu hình bình thường để trả lại. Liên kết giữa các task + trạng thái tự động cấu hình trực: task Tự động cấu hình trực → tab 📅 Hôm nay & sắp tới.",
          "Quyền sửa: ai có quyền 'Sửa cấu hình' của task đó (quản trị cấp ở trang Quản trị). Không có quyền thì chỉ xem. Danh sách 'ai nghe hàng đợi' của Kiểm tra tỷ lệ và 'SML nghe ngày thường' của Tự động cấu hình trực là 2 danh sách RIÊNG của từng task (không dùng chung)."
        ],
        examples: [
          ["Thêm ngày nghỉ Tết năm sau", "Tab Ngày lễ & mục tiêu → thêm các dòng dd/mm/yyyy → 💾 Lưu (Ctrl+S)"],
          ["Thêm acc cần ngắt 59 buổi sáng", "Tab Work 59 → ô 1. Acc ngắt Work 59 buổi sáng tick acc → Lưu (Báo cáo đầu ngày sáng mai ngắt acc này)"],
          ["Chứng thư EJBCA hết hạn", "Tab Chứng thư số → chọn file .p12 mới + mật khẩu → Lưu"]
        ]
      },
      "task.cau_hinh_truc": {
        title: "Tự động cấu hình trực (tổng đài, ca chiều, Work 59)",
        paragraphs: [
          "Mỗi sáng (⏰ Hẹn giờ, mặc định 06:45): nếu hôm trước tool có đổi thì trả hàng đợi + giờ tổng đài về BÌNH THƯỜNG; đọc lịch trực CCS hôm nay tìm ca kéo dài; Thứ 7 / CN đọc lịch ĐÃ CHỐT ở Xếp lịch → lập các mốc chạy trước giờ ca N phút (xem ở tab 📅 Hôm nay & sắp tới).",
          "Buổi Thứ 7 / CN: SML người được phân Nghe → thêm vào 6801 + 6803 trên cả 2 server (voipca, voipcg); NV Phòng 1 làm buổi đó mà không Nghe → gỡ; KHÔNG đụng SML phòng khác. Buổi Chiều: thêm người Nghe vào dòng 'Ca trực 13h - 17h' trên CCS + mở nhận việc Work 59 (ghi lại để Báo cáo đầu ngày sáng Thứ 2 ngắt 0% và chia hồ sơ).",
          "Ca kéo dài (vd 21h–24h) có NV Phòng 1 hoặc Phòng 2: nới giờ dòng nhóm giờ của thứ đó tới giờ hết ca + thêm SML người trực vào 6801 / 6803. Sáng hôm sau trả lại.",
          "Rà soát định kỳ (tab Cấu hình, mặc định 30 phút, 0 = tắt): ngày tool có cấu hình, sau mốc đầu tiên cứ N phút đọc lại 2 server tới giờ đóng tổng đài; có ai sửa tay SML / giờ thì ghi log thay đổi (không sửa lại, không gửi 🔔). Xem ở tab 📅 Hôm nay & sắp tới hoặc log lượt 'Rà soát'.",
          "Chạy thật / chạy thử TỪNG PHẦN (tab Cấu hình → 'Chạy thật từng phần'): hàng đợi, giờ tổng đài, CCS ca chiều, Work 59 – không tick = chỉ ghi log sẽ đổi gì. Ô 'Chạy thử' ở tab Chạy tick = mọi phần chỉ ghi log. Mỗi việc chạy thật: Apply Config chờ tổng đài áp dụng xong (tối đa 60 giây), ~5 phút sau tự đọc lại 2 server kiểm tra. Server, tài khoản, cấu hình bình thường: tab Cấu hình → Tổng đài."
        ],
        examples: [
          ["Xem trước buổi Sáng Thứ 7", "Chạy tay: Thao tác = Cấu hình 1 buổi Thứ 7 / CN, Ngày = Thứ 7, Buổi = Sáng, tick Chạy thử → đọc log"],
          ["Trả lại ngay sau khi thử", "Thao tác = Trả tổng đài về như bình thường. Muốn ghi thật: bỏ tick 'Chạy thử' ở CẢ tab Chạy lẫn tab Cấu hình (Lưu)"],
          ["Lấy cấu hình ngày thường", "tab Cấu hình → Tổng đài → ⤓ Lấy từ tổng đài hiện tại → Dùng kết quả vừa lấy → Lưu"]
        ]
      },
      "task.bao_cao_ngay": {
        title: "Báo cáo số liệu HTKH đầu ngày",
        paragraphs: [
          "Bàn giao Work 59 (ngắt các acc ngắt buổi sáng về 0%, chia hồ sơ còn lại cho acc ca ngày), tồn việc 21h30 work 59 / 439, tỷ lệ đáp ứng (RPS + đối chiếu SQL), NV nghỉ (sheet nhân sự) → soạn báo cáo và gửi Vala.",
          "Acc ngắt buổi sáng / ca ngày đặt ở tab Cấu hình → Work 59; người nhận Vala ở tab Cấu hình. Gửi Vala dùng tài khoản của bạn; lần đầu (hoặc khi phiên SSO hết hạn) hỏi OTP ở 🔔. Nội dung báo cáo lưu ra file .txt ở lượt chạy."
        ],
        examples: [
          ["Chỉ muốn xem số, không bàn giao", "Bỏ tick 'Bàn giao Work 59'"],
          ["Gửi thử cho mình trước", "Ô 'Gửi tới' nhập acc của bạn"],
          ["Gửi nhiều nơi", "HuyLV; Nhóm trực HTKH Phòng 1 (cách nhau dấu ;)"]
        ]
      },
      "task.thong_ke_thu7": {
        title: "Số liệu HTKH Thứ 7",
        paragraphs: [
          "Đếm cuộc gọi 2 ca Sáng / Chiều (MySQL tổng đài), Tổng XL + tồn việc (CCS) → chèn khối mới trên cùng sheet 'SL HTKH' và điền số, NV Nghe / NV Gọi theo lịch Thứ 7 đã chốt ở Xếp lịch. Xong chụp ảnh khối số liệu, gửi Vala kèm tỷ lệ + link sheet (bỏ tick 'Gửi Vala' nếu không muốn gửi).",
          "Link sheet / tên tab / MySQL riêng đặt ở tab Cấu hình (trống = mặc định). Không chạy 2 lượt cùng lúc (dùng bộ nhớ tạm để copy khung)."
        ],
        examples: [["Chạy thứ 2 cho Thứ 7 vừa qua", "Giữ ngày mặc định → ▶ Chạy → mở sheet kiểm tra khối mới"]]
      },
      "task.kiem_tra_tldu": {
        title: "Kiểm tra tỷ lệ đáp ứng thấp",
        paragraphs: [
          "Tính tỷ lệ đáp ứng trong khung giờ, liệt kê cuộc chưa đáp ứng kèm nguyên nhân (NV bận, nghỉ giải lao, trôi chuông…), so tải với các ngày trước; xuất bảng chi tiết.",
          "Tab Cấu hình: giờ giải lao, giờ ca không có trên CCS, các tham số phân tích, người nhận Vala. Danh bạ SML, NV hành chính, ngày lễ, ngưỡng tỷ lệ, giờ SQL: phần dùng chung cuối tab Cấu hình. Ai NGHE CHÍNH hàng đợi nào (giải trình cuộc gọi nhỡ): tick riêng ở tab Danh bạ SML."
        ],
        examples: [["Xem sáng nay tới giờ", "Chọn hôm nay → tool tự tính tới giờ hiện tại"]]
      },
      "task.thong_ke_loi": {
        title: "Thống kê lỗi CKS, IVAN, TVAN theo tháng",
        paragraphs: ["Đọc sheet theo dõi lỗi (CKS / IVAN / TVAN), lọc các bản ghi của tháng đã chọn → xuất Excel. Dòng không đọc được ngày được cảnh báo trong log. Link sheet đặt ở tab Cấu hình."],
        examples: [["Thống kê tháng trước", "Giữ tháng mặc định → ▶ Chạy → tải Excel"]]
      },
      "task.bao_cao_kpi": {
        title: "Báo cáo KPI tháng",
        paragraphs: [
          "Cuộn nhóm chat Vala lấy tin báo cáo từng ngày (tỷ lệ đáp ứng, tồn việc) + đọc ảnh báo cáo Thứ 7 bằng Gemini → ghi vào template KPI 4 / 5 tuần (tuần = Thứ 6 → Thứ 5). Ô thiếu số liệu có ghi chú ⚠ trong Excel.",
          "Tab Cấu hình: link nhóm chat Vala (trống = nhóm Phòng 1), Tổng số NV làm mẫu số tỷ lệ vi phạm (0 = lấy từ template). OTP Vala hỏi ở 🔔 khi cần."
        ],
        examples: [["Lập KPI tháng trước", "Đầu tháng: giữ tháng mặc định → ▶ Chạy"], ["Tỷ lệ vi phạm sai", "Tab Cấu hình → nhập đúng Tổng số NV"]]
      },
      "task.hau_kiem_icd": {
        title: "Hậu kiểm trạng thái / tình huống KT ICD",
        paragraphs: ["Bốc ngẫu nhiên 6 NV trong danh sách hậu kiểm, lấy 5 ICD mỗi người trên CCS kèm NKXL, AI chấm tình huống đúng / sai → ghi file mẫu Excel. Ô 'Có' tô đỏ = AI chấm sai, rê chuột xem lý do. Danh sách NV: tab Cấu hình → Nhân sự, tick cột 'Hậu kiểm' (cần ít nhất 6 người)."]
      },
      "task.chuyen_viec_59": {
        title: "Mở nhận việc & phân chia hồ sơ Work 59",
        paragraphs: [
          "Chạy liên tục: mở nhận việc 100% cho acc Nguồn, mỗi chu kỳ chuyển hồ sơ mới sang các acc Đích (tối đa 1 hồ sơ / người / lượt). Mỗi nhóm chỉ 1 lượt chạy cùng lúc.",
          "Acc nguồn / đích, chu kỳ quét: tab Cấu hình → Work 59 (dùng chung với Báo cáo đầu ngày). Sửa khi đang chạy có tác dụng từ vòng quét sau. Bấm ⏹ Dừng hẳn để kết thúc."
        ]
      },
      "task.ra_soat_log_nkxl": {
        title: "Rà soát Log cuộc gọi & NKXL",
        paragraphs: [
          "Quét danh sách ghi âm của tháng, chọn cuộc đạt dung lượng cho từng NV theo chỉ tiêu, tra NKXL trên CCS, AI bóc băng và chấm theo cấu hình chấm của nhóm → Excel. Kết quả lưu ở tab Lịch sử chấm.",
          "Tab Cấu hình chấm: nhân viên + chỉ tiêu, cột chấm (prompt từng cột), thang xếp loại, phiên bản, 🧪 chấm thử 1 file trước khi chạy thật."
        ],
        examples: [["Chấm 1 ngày", "Ô 'Ngày cụ thể' nhập ngày, để 0 = cả tháng"]]
      },
      "task.ra_soat_log_nkxl_71": {
        title: "Đánh giá Log từ file ghi âm có sẵn",
        paragraphs: [
          "Tải lên file ghi âm (.wav / .mp3…), AI chấm theo cấu hình chấm 7.1 của nhóm (kho riêng, sửa ở tab Cấu hình chấm), có SĐT thì tra thêm NKXL trên CCS → Excel.",
          "Giữ nguyên tên file của tổng đài để tool bóc NV / SĐT / giờ gọi. File đã đổi tên thì điền ô 'Thông tin file điền tay': tên file | acc | SĐT | dd/mm/yyyy HH:MM."
        ],
        examples: [["File log1.wav đã đổi tên", "log1.wav | ThanhTTb | 0978988803 | 18/09/2026 10:37"]]
      },
      "task.gan_thu_chua_xac_dinh": {
        title: "Gán thư chưa xác định",
        paragraphs: [
          "Thư Chưa xác định = thư CCS không tự gán được vào hồ sơ KH (không ra hồ sơ nào, hoặc ra nhiều hồ sơ). Tool bỏ qua thư rác (không có chữ Việt có dấu, MST, SĐT hay tên sản phẩm Bkav – NV tự xóa), còn lại bóc MST / SĐT / email trong thư rồi tìm hồ sơ trong cửa sổ 'Hỗ trợ' (Tìm HSKH + Tìm Thông tin đăng ký).",
          "1 hồ sơ → gán luôn. Nhiều hồ sơ → mở từng hồ sơ chấm điểm (ICD đang mở, sản phẩm thư nhắc tới, số / tên khớp, nội dung giống ICD gần đây; ngang điểm → hồ sơ có ICD gần nhất). Không ra hồ sơ nào → tạo hồ sơ mới bằng email KH. Rồi bấm 'Gán thư & Chuyển' → thư sang Work 126 cho tool Mail AI.",
          "Mỗi thư chỉ xét 1 lần; thư lỗi thử lại tối đa 3 lượt. Log ghi từng bước + bảng điểm từng hồ sơ để kiểm tra lại."
        ],
        examples: [["Lần đầu dùng", "Giữ Chạy thử ở tab Cấu hình → chạy vài lượt → đọc log 'sẽ gán vào …' → đúng thì chuyển Chạy thật"], ["Sửa cấu hình xong muốn xét lại", "Tick 'Xét lại cả thư đã xét ở lượt trước'"]]
      },
      "task.vala_relay": {
        title: "Tiếp nhận chat Vala → chuyển hồ sơ cho NV",
        paragraphs: [
          "Chạy liên tục: theo dõi box chat Vala; tin có link hồ sơ CCS → tra NV xử lý chính → chuyển tiếp tin cho NV + like; tin chỉ có text → tra SĐT; có người reply nhắc gấp → nhắn riêng NV xử lý chính rồi like. Chạy song song được với Báo cáo đầu ngày / KPI.",
          "Chạy thử: chỉ ghi nhật ký 'sẽ làm gì'. 'Bắt đầu mới' (mặc định) = bỏ qua tin đang có, chỉ xử lý tin đăng sau lúc bấm Chạy; bỏ tick để xử lý bù tin lúc tool tắt. Tab 'Nhật ký chuyển & Thống kê' xem kết quả, tải CSV."
        ],
        examples: [["Lần đầu dùng", "Chạy thử + Bắt đầu mới → xem log vài lượt quét → Chạy thật"], ["Sáng bật lại sau khi tắt qua đêm", "Bỏ tick 'Bắt đầu mới' nếu muốn xử lý bù tin đêm qua"]]
      },
      "task.xep_lich": {
        title: "Xếp lịch trực Phòng 1",
        paragraphs: [
          "Tab Lập lịch tuần có 3 mục: 📅 Lịch tuần (Thứ 7 + CN tuần này, ca Thứ 2-6 tuần sau), 🎆 Lịch trực Lễ, 📊 Thống kê lượt trực. Tab Cấu hình NV & ca trực: nhóm Chẵn / Lẻ, phụ trách + mốc tuần, ca trực. Danh sách NV và việc làm được (Nghe / Gọi / Mail / Chat): tab Cấu hình → Nhân sự.",
          "Lịch tuần, từ trên xuống: 1. Chuẩn bị (nghỉ phép, đổi lịch Thứ 7, số người, 📥 Đọc lịch CCS để cân đối, 📊 Đề xuất số người) → 🎲 Xếp tự động → 2. Bản nháp (＋ / ✖ sửa từng ô; đỏ = trùng ca, vàng = ngoài danh sách ca) → 3. Kéo thả Thứ 7 – CN (kéo thẻ đổi ca, Ctrl = sao chép; việc chính, +Chat / +Mail ngay trên thẻ) → 4. Tải ảnh / Excel, ✔ Chốt lịch, ⬆ Nhập lên CCS.",
          "Nhập CCS có 2 chế độ: ➕ Chỉ thêm người (không xóa ai) hoặc ♻ Ghi đè (xóa người không có trong lịch mới; tool đọc bảng CCS và hỏi xác nhận danh sách người bị xóa ở 🔔 trước). Các bước cần CCS / MySQL chạy thành lượt chạy bằng tài khoản của bạn – xem log ở tab Lịch sử.",
          "Lịch trực Lễ: 📥 Import file kế hoạch .xlsx → sửa số người / 💡 Đề xuất → 🎲 Xếp lịch lễ → sửa → ảnh / chốt / nhập CCS; sau lễ 📈 Lấy số liệu (MySQL + CCS) để lần sau đề xuất chính xác hơn."
        ],
        examples: [
          ["Xếp lịch tuần sau", "Chọn tuần → 📥 Đọc lịch CCS → 🎲 Xếp tự động → kiểm tra → 🖼 Tải ảnh gửi NV → ✔ Chốt"],
          ["Một người xin đổi Thứ 7", "Đổi lịch Thứ 7: chọn người nghỉ (tuần này) + người làm thay (tuần kia) → ＋ Thêm → Xếp lại"],
          ["Cho 1 người làm cả ngày Thứ 7", "Mục 3: giữ Ctrl rồi kéo thẻ từ ca sáng sang ca chiều"],
          ["CCS đã có lịch cũ sai", "⬆ Nhập lên CCS → ♻ Ghi đè → xem danh sách người bị xóa ở 🔔 → Có"]
        ]
      },
      "admin.user": {
        title: "Quản trị · Chi tiết người dùng",
        paragraphs: [
          "1. Thao tác: Đặt / Bỏ quản trị (chỉ quản trị gốc HuyLV làm được), Xem lượt chạy (lọc sẵn theo người này), Bắt xác minh lại CCS (đăng xuất mọi nơi, lần sau đăng nhập phải đúng mật khẩu CCS hiện tại), Khóa / Mở khóa tài khoản.",
          "2. Nhóm: người dùng có quyền gộp của mọi nhóm họ thuộc. 3. Quyền theo task: mỗi ô Dùng / Sửa cấu hình chọn 'Theo nhóm → Có/Không' (mặc định), 'Riêng: luôn cho phép' hoặc 'Riêng: luôn chặn' – chỉ áp dụng cho người này. Cột Thực tế = quyền đang áp dụng.",
          "4. 10 lượt chạy gần nhất và 5. Nhật ký thao tác để tra cứu nhanh."
        ],
        examples: [
          ["Cả nhóm dùng KPI trừ 1 người", "Mở người đó → mục 3 → KPI → Dùng = Riêng: luôn chặn → 💾 Lưu quyền riêng"],
          ["1 người ngoài nhóm cần sửa cấu hình Xếp lịch", "Mục 3 → Xếp lịch → Dùng + Sửa cấu hình = Riêng: luôn cho phép"],
          ["NV vừa đổi mật khẩu CCS, task báo sai mật khẩu", "Bắt xác minh lại CCS → nhắc NV đăng nhập lại web"]
        ]
      },
      config: {
        title: "Cấu hình task",
        paragraphs: [
          "Sửa các ô từ trên xuống, xong bấm 💾 Lưu cấu hình ở chân trang (hoặc Ctrl+S). Dòng '● Có thay đổi chưa lưu' nhắc khi bạn chưa lưu; 'Hủy thay đổi' để quay lại bản đang dùng.",
          "Danh sách (vd danh sách acc): bấm ＋ Thêm để thêm dòng, ✖ để xóa, ô 🔍 để lọc nhanh. Ô viền đỏ = acc bị trùng.",
          "Quản trị mặc định sửa ở phạm vi Nhóm. Bật 'Chế độ nâng cao' để chọn phạm vi (Hệ thống / Nhóm / Cá nhân), xem giá trị đang lấy từ tầng nào, Bỏ ghi đè và Khóa cấp dưới. Người không phải quản trị chỉ lưu được tầng Cá nhân (trừ Xếp lịch, Kiểm tra tỷ lệ, Chấm log).",
          "Khi chạy: có giá trị Cá nhân thì dùng; không có thì dùng của Nhóm; không có nữa thì dùng của Hệ thống. Bí mật được mã hóa, không hiển thị lại. Mỗi lần Lưu là 1 phiên bản; xem / khôi phục ở 'Lịch sử phiên bản' cuối trang."
        ],
        examples: [
          ["Thêm NV vào danh sách hậu kiểm", "tab Cấu hình → Nhân sự → tick cột Hậu kiểm của người đó → 💾 Lưu"],
          ["Lỡ xóa nhầm", "Hủy thay đổi (nếu chưa lưu) hoặc Lịch sử phiên bản → Khôi phục bản trước"],
          ["Thử một link riêng", "Đặt link ở Cá nhân để chỉ lượt của bạn dùng link đó."],
          ["Muốn dùng lại như mọi người", "Chọn Bỏ ghi đè để quay về giá trị của Nhóm hoặc Hệ thống."],
          ["Không muốn ai tự đổi", "Quản trị bật Khóa cấp dưới ở tầng cần áp dụng."]
        ]
      },
      "admin.users": {
        title: "Quản trị · Người dùng",
        paragraphs: [
          "Lọc theo trạng thái (Chờ cấp quyền / Đang hoạt động / Đã khóa) và tìm theo acc. Người mới đăng nhập lần đầu ở trạng thái Chờ cấp quyền – thêm vào nhóm để kích hoạt.",
          "Bấm ⋮ ở cuối dòng để mở khung chi tiết: thao tác tài khoản, nhóm, quyền riêng theo task, 10 lượt chạy gần nhất, nhật ký. Mọi thay đổi chỉ áp dụng cho đúng người đang mở."
        ],
        examples: [["Cấp quyền cho NV mới", "⋮ → mục 2 Nhóm → tick nhóm → Lưu nhóm"], ["Chặn riêng 1 task", "⋮ → mục 3 → Riêng: luôn chặn → Lưu quyền riêng"]]
      },
      "admin.groups": {
        title: "Quản trị · Nhóm và quyền",
        paragraphs: [
          "Chọn nhóm, xem thành viên, rồi cấp quyền theo task cho CẢ NHÓM: Dùng = thấy task trong menu và chạy được; Sửa cấu hình = được mở tab Cấu hình. Xếp lịch, Kiểm tra tỷ lệ, Chấm log: sửa được cho cả nhóm; task khác: chỉ lưu được bản Cá nhân (chỉ lượt của mình dùng). Các mục dùng chung (Nhân sự, Ngày lễ, Work 59, Tổng đài...) nằm cuối tab Cấu hình của task dùng nó – có quyền Sửa cấu hình task đó là sửa được (đổi cho cả các task cùng dùng). (cần có quyền Dùng).",
          "Cần khác biệt cho 1 người: mở người đó ở Quản trị → Người dùng → ⋮ → mục 3 'Quyền theo task' để đặt quyền riêng."
        ]
      },
      "admin.settings": {
        title: "Quản trị · Cấu hình hệ thống",
        paragraphs: ["Cài đặt Hệ thống áp dụng mặc định cho mọi người. Khóa cấp dưới ngăn Nhóm và Cá nhân thay đổi mục đó. Bí mật không được gửi lại trình duyệt."]
      },
      "admin.runs": {
        title: "Quản trị · Lượt chạy",
        paragraphs: ["Quản trị xem được lượt của mọi người. Tạm dừng/dừng chỉ tác động tới lượt đã chọn; Ngắt cứng buộc tắt tiến trình và trình duyệt."]
      },
      "admin.audit": {
        title: "Quản trị · Nhật ký",
        paragraphs: ["Nhật ký ghi nhận các thay đổi và hoạt động quản trị; không dùng để lưu mật khẩu hay khóa bí mật."]
      },
      desktopImport: {
        title: "Nhập cấu hình từ tool desktop",
        paragraphs: ["Chỉ đọc cài đặt desktop trên máy chủ, không sửa file hoặc keyring của tool. Tài khoản CCS không được nhập. Hãy xem kỹ phạm vi và danh sách mục trước khi xác nhận."]
      },
      log: {
        title: "Log lượt chạy",
        paragraphs: ["Log cập nhật trực tiếp từ máy chủ. Lọc chỉ thay đổi nội dung đang thấy trên trình duyệt, không xóa log gốc. Tải log để lưu bản văn bản."]
      },
      prompts: {
        title: "Yêu cầu cần trả lời",
        paragraphs: [
          "Một số lượt cần bạn nhập OTP, xác nhận hoặc chọn một phương án để tiếp tục. Yêu cầu chỉ được trả lời bởi tài khoản đã chạy lượt.",
          "Nội dung câu trả lời chỉ truyền riêng tới tiến trình của lượt; máy chủ chỉ lưu trạng thái và thời điểm đã trả lời."
        ]
      }
    }
  };

  window.PPC_HELP_TEXTS = help;
})();
