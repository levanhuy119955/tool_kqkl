"""Phần đầu trang mỗi task: DÙNG ĐỂ LÀM GÌ · CHẠY THẾ NÀO · LIÊN KẾT với task / cấu hình khác.

Viết tập trung 1 chỗ cho mọi task để dễ rà cho thống nhất. Đổi luồng giữa các task thì sửa ở đây.
Đích liên kết: "task:<id>" (mở task, có thể kèm "?tab=..."), "cc:<tab>" (mục dùng chung, cuối tab Cấu hình của chính task), None = chỉ là chữ
(hệ thống ngoài: CCS, tổng đài, Vala, Google Sheets...).
"""

OVERVIEW = {
    "cau_hinh_truc": {
        "what": "Tự cấu hình trực Thứ 7 / CN (thêm / gỡ SML nghe 6801 + 6803 trên 2 server tổng đài, thêm người vào ca chiều "
                "CCS, mở Work 59) và ca kéo dài – ca trên lịch trực CCS kết thúc sau giờ đóng tổng đài của ngày đó (vd ca 21h–24h "
                "ngày thường, ca 20h–24h Thứ 7 / CN): nới giờ tổng đài + thêm SML người trực. Sáng hôm sau trả lại như cũ.",
        "run": "⏰ Mỗi sáng 06:45 tự xem hôm nay cần làm gì rồi tự chạy từng việc trước giờ ca 30 phút. "
               "Thứ 2-6: kiểm tra SML Ca 4 trước giờ ca. ✔ Chốt lại lịch → mốc Thứ 7 / CN tự cập nhật. Thứ 5 / Thứ 6 chiều: nhắc "
               "chốt lịch / báo trước kế hoạch qua Vala. Chạy thật / chạy thử theo từng phần (tab Cấu hình).",
        "inputs": [("task:xep_lich", "Xếp lịch trực – lịch Thứ 7 / CN đã ✔ Chốt (ai Nghe buổi nào)"),
                   (None, "Lịch trực CCS – ca kéo dài"),
                   ("cc:staff", "Nhân sự – SML, phòng"),
                   ("cc:pbx", "Tổng đài – tài khoản, SML nghe + giờ tổng đài ngày thường để trả lại")],
        "outputs": [("task:bao_cao_ngay", "Báo cáo đầu ngày – sáng Thứ 2 ngắt Work 59 các acc đã mở cuối tuần"),
                    ("task:cau_hinh_truc?tab=today", "📅 Hôm nay & sắp tới – mốc hôm nay, kết quả, việc chờ trả lại")],
    },
    "xep_lich": {
        "what": "Xếp lịch trực Thứ 7, Chủ nhật và ca trực Thứ 2–6 tuần sau cho Phòng 1; chốt lịch, xuất ảnh / Excel, nhập lên CCS.",
        "run": "Chạy tay mỗi tuần (thường Thứ 5): xếp → sửa tay → ✔ Chốt → Nhập lên CCS.",
        "inputs": [("cc:staff", "Nhân sự – NV Phòng 1 và việc làm được (Nghe / Gọi / Mail / Chat)"),
                   ("cc:le", "Ngày lễ, ngưỡng tỷ lệ đáp ứng – đề xuất số người Thứ 7"),
                   (None, "Lịch trực CCS các tuần trước – chia đều lượt trực")],
        "outputs": [("task:cau_hinh_truc", "Tự động cấu hình trực – dùng lịch đã chốt để cấu hình tổng đài / CCS / Work 59"),
                    ("task:thong_ke_thu7", "Số liệu HTKH Thứ 7 – lấy NV Nghe / Gọi"),
                    (None, "CCS – lịch trực được nhập lên")],
    },
    "bao_cao_ngay": {
        "what": "Báo cáo số liệu HTKH đầu ngày: bàn giao Work 59 (ngắt các acc ngắt buổi sáng, chia hồ sơ cho ca ngày), tồn việc 21h30, "
                "tỷ lệ đáp ứng hôm qua, NV nghỉ → gửi nhóm Vala.",
        "run": "⏰ Thứ 2 – Thứ 7 lúc 08:00 (báo cáo cho ngày hôm qua). Chạy tay được cho ngày bất kỳ đã qua.",
        "inputs": [("cc:work59", "Work 59 – acc ngắt buổi sáng, acc ca ngày"),
                   ("task:chuyen_viec_59", "Work 59 buổi tối – acc đã được mở nhận việc"),
                   ("task:cau_hinh_truc", "Tự động cấu hình trực – acc mở Work 59 cuối tuần (sáng Thứ 2)"),
                   ("cc:le", "Ngưỡng tỷ lệ đáp ứng, ngày lễ, giờ SQL")],
        "outputs": [("task:kiem_tra_tldu", "Kiểm tra tỷ lệ đáp ứng thấp – tự gọi khi tỷ lệ hôm qua dưới ngưỡng"),
                    (None, "Vala – tin báo cáo đầu ngày"),
                    ("task:bao_cao_kpi", "Báo cáo KPI tháng – đọc lại các tin này cuối tháng")],
    },
    "thong_ke_thu7": {
        "what": "Điền khối Số liệu HTKH Thứ 7 trên Google Sheets: cuộc gọi 2 ca (MySQL), tổng xử lý / tồn việc (CCS), NV Nghe / Gọi; "
                "chụp ảnh khối báo cáo gửi Vala.",
        "run": "⏰ Thứ 2 lúc 08:15 cho Thứ 7 vừa qua. Chạy tay được cho Thứ 7 bất kỳ.",
        "inputs": [("task:xep_lich", "Xếp lịch trực – NV Nghe / Gọi Thứ 7 theo lịch đã chốt"),
                   ("cc:work59", "Danh sách acc Work 59 – tổng xử lý, tồn việc"),
                   ("cc:le", "Ngưỡng tỷ lệ đáp ứng – ô Nhận xét")],
        "outputs": [("task:kiem_tra_tldu", "Kiểm tra tỷ lệ đáp ứng thấp – tự gọi khi tỷ lệ Thứ 7 dưới ngưỡng"),
                    (None, "Google Sheets + ảnh gửi Vala"),
                    ("task:bao_cao_kpi", "Báo cáo KPI tháng – đọc ảnh Thứ 7")],
    },
    "kiem_tra_tldu": {
        "what": "Tìm nguyên nhân tỷ lệ đáp ứng thấp của 1 ngày: đối chiếu cuộc gọi tổng đài (MySQL) với lịch trực CCS – ai vắng, "
                "giờ nào trôi cuộc gọi; xuất Excel chi tiết, gửi tóm tắt + file qua Vala.",
        "run": "Tự được gọi khi Báo cáo đầu ngày / Số liệu Thứ 7 thấy tỷ lệ dưới ngưỡng (↪). Chạy tay cho ngày bất kỳ.",
        "inputs": [("task:bao_cao_ngay", "Báo cáo đầu ngày – tự gọi khi tỷ lệ thấp"),
                   ("task:thong_ke_thu7", "Số liệu HTKH Thứ 7 – tự gọi khi tỷ lệ thấp"),
                   ("cc:staff", "Nhân sự – SML, NV hành chính"),
                   ("task:kiem_tra_tldu?tab=config", "Danh bạ SML – ai NGHE CHÍNH 6801 / 6803 (danh sách riêng của task này)"),
                   ("cc:le", "Ngày lễ, ngưỡng, giờ chạy SQL")],
        "outputs": [(None, "Excel chi tiết + tin Vala cho người được cấu hình")],
    },
    "chuyen_viec_59": {
        "what": "Buổi tối: mở nhận việc Work 59 cho acc nguồn (acc trực) và liên tục chia hồ sơ mới cho các acc đích.",
        "run": "Bấm Chạy buổi tối; chạy liên tục tới khi bấm ⏹ Dừng hẳn. Sửa phân chia lúc đang chạy → áp dụng từ vòng quét sau.",
        "inputs": [("cc:work59", "Work 59 – acc nguồn / đích, chu kỳ quét"),
                   ("cc:staff", "Nhân sự – cột Work 59")],
        "outputs": [("task:bao_cao_ngay", "Báo cáo đầu ngày – sáng hôm sau ngắt acc trực về 0% và chia hồ sơ còn lại")],
    },
    "vala_relay": {
        "what": "Theo dõi box chat Vala: tin có link hồ sơ CCS → tìm NV xử lý chính, chuyển tiếp cho NV + like; tin chỉ có text → "
                "tra SĐT; reply nhắc gấp → nhắn NV.",
        "run": "Chạy liên tục, mỗi nhóm 1 lượt. Xem kết quả ở tab Nhật ký chuyển & Thống kê.",
        "inputs": [(None, "Vala – box chat theo dõi"), (None, "CCS – NV xử lý chính của hồ sơ")],
        "outputs": [(None, "Vala – tin chuyển tiếp cho NV")],
    },
    "gan_thu_chua_xac_dinh": {
        "what": "Thư Chưa xác định (Work 126 – thư CCS không tự gán được vào hồ sơ KH): bỏ qua thư rác, tìm hồ sơ KH theo MST / "
                "SĐT / email trong thư (nhiều hồ sơ -> chấm điểm: ICD đang mở, sản phẩm, tên, ICD gần nhất; không ra -> tạo hồ sơ "
                "mới bằng email) rồi 'Gán thư & Chuyển' sang Work 126.",
        "run": "⏰ Tab Hẹn giờ: ngày, giờ bắt đầu, giờ kết thúc; giữa đó chạy lại mỗi N phút (tab Cấu hình). Mỗi thư chỉ xét 1 lần. "
               "Gán thư / Tạo hồ sơ mới: Chạy thử hoặc Chạy thật riêng (tab Cấu hình).",
        "inputs": [(None, "CCS – Quản lý thư → Thư Chưa xác định (Work 126, Thư thường)"), (None, "CCS – hồ sơ KH, ICD, NKXL")],
        "outputs": [(None, "CCS – thư được gán vào hồ sơ KH, chuyển sang Work 126 cho tool Mail AI xử lý tiếp"),
                    (None, "Vala – tin tổng kết mỗi lượt có thư được xử lý")],
    },
    "hau_kiem_icd": {
        "what": "Hậu kiểm ICD HTKH Phòng 1: lấy mẫu ICD trên CCS, dùng AI đối chiếu trạng thái / tình huống, xuất Excel để rà soát.",
        "run": "Chạy tay khi cần hậu kiểm.",
        "inputs": [("cc:staff", "Nhân sự – NV hậu kiểm (cột Hậu kiểm)"), (None, "CCS – ICD")],
        "outputs": [(None, "Excel kết quả hậu kiểm")],
    },
    "ra_soat_log_nkxl": {
        "what": "Chấm log cuộc gọi & NKXL của NV theo cấu hình chấm của nhóm (AI nghe ghi âm, so với nhật ký xử lý trên CCS) → Excel.",
        "run": "Chạy tay. Sửa cột chấm / prompt ở tab Cấu hình chấm; chấm thử 1 file trước bằng nút '🧪 Chấm thử 1 file' trong tab Cấu hình chấm.",
        "inputs": [("task:ra_soat_log_nkxl?tab=config", "Cấu hình chấm – NV, cột chấm, prompt"), (None, "CCS – log cuộc gọi, NKXL")],
        "outputs": [("task:ra_soat_log_nkxl?tab=scoring", "Lịch sử chấm – kết quả đã lưu, xuất lại Excel")],
    },
    "ra_soat_log_nkxl_71": {
        "what": "Chấm các file ghi âm bạn tự chọn (không lấy từ CCS) theo cấu hình chấm 7.1 của nhóm → Excel.",
        "run": "Chạy tay: tải file ghi âm lên rồi bấm ▶ Chạy.",
        "inputs": [("task:ra_soat_log_nkxl_71?tab=config", "Cấu hình chấm 7.1")],
        "outputs": [(None, "Excel kết quả chấm")],
    },
    "cham_thu_task7": {
        "what": "Chấm thử 1 file ghi âm theo cấu hình chấm đang sửa để xem prompt có đúng ý không (không tra CCS, không lưu lịch sử).",
        "run": "Chạy tay khi đang sửa cấu hình chấm.",
        "inputs": [("task:ra_soat_log_nkxl?tab=config", "Cấu hình chấm của Rà soát Log cuộc gọi & NKXL")],
        "outputs": [],
    },
    "kiem_tra_cert": {
        "what": "Liệt kê chứng thư số trên EJBCA sắp hết hạn trong 30 ngày, xuất file .txt.",
        "run": "Chạy tay (định kỳ).",
        "inputs": [("cc:cert", "Chứng thư số – chứng thư đăng nhập EJBCA + mật khẩu")],
        "outputs": [("task:gia_han_cert", "Gia hạn chứng thư số – dùng file .txt danh sách cần gia hạn")],
    },
    "gia_han_cert": {
        "what": "Gia hạn chứng thư số: cấp cert mới trên EJBCA, xuất .zip (.cer + .key + Pass.txt), xóa username cũ.",
        "run": "Chạy tay với danh sách từ Kiểm tra hạn chứng thư số.",
        "inputs": [("task:kiem_tra_cert", "Kiểm tra hạn chứng thư số – file .txt danh sách cert"),
                   ("cc:cert", "Chứng thư số – đăng nhập EJBCA, mật khẩu chung")],
        "outputs": [(None, "File .zip để tải về")],
    },
    "export_cert_vpn": {
        "what": "Tách file .p12 thành .cer + .key + Pass.txt (giống KeyStore Explorer), nén .zip để tải về.",
        "run": "Chạy tay: tải file .p12 lên rồi Chạy.",
        "inputs": [("cc:cert", "Chứng thư số – mật khẩu chung khi không nhập mật khẩu riêng")],
        "outputs": [(None, "File .zip để tải về")],
    },
    "thong_ke_loi": {
        "what": "Tổng hợp lỗi CKS, IVAN, TVAN trong tháng từ Google Sheets thành file Excel.",
        "run": "Chạy tay mỗi tháng.",
        "inputs": [(None, "Google Sheets – sheet ghi lỗi")],
        "outputs": [(None, "Excel thống kê")],
    },
    "bao_cao_kpi": {
        "what": "Lập báo cáo KPI tháng: đọc tỷ lệ đáp ứng & tồn việc từng ngày trong nhóm chat Vala (đọc cả ảnh Thứ 7) → Excel.",
        "run": "Chạy tay đầu tháng cho tháng trước (vd đầu tháng 11 lập KPI tháng 10).",
        "inputs": [("task:bao_cao_ngay", "Báo cáo đầu ngày – tin số liệu hằng ngày trên Vala"),
                   ("task:thong_ke_thu7", "Số liệu HTKH Thứ 7 – ảnh Thứ 7 trên Vala"),
                   ("cc:le", "Ngưỡng tỷ lệ đáp ứng")],
        "outputs": [(None, "Excel KPI tháng")],
    },
    "demo": {
        "what": "Task thử bộ chạy: đếm giây, ghi log nhiều mức, tạo file kết quả.",
        "run": "Chạy tay để kiểm tra hệ thống.",
        "inputs": [], "outputs": [],
    },
}

CC_TABS = {"staff": "Nhân sự", "le": "Ngày lễ & mục tiêu", "work59": "Work 59", "cert": "Chứng thư số", "pbx": "Tổng đài",
}


def for_task(task_id, group_id=None) -> dict | None:
    """{'what', 'run', 'inputs': [{href, text}], 'outputs': [...]} – href None = không bấm được"""
    item = OVERVIEW.get(task_id)
    if not item:
        return None

    def link(target, text):
        href = None
        if target and target.startswith("task:"):
            tid, _, query = target[5:].partition("?")
            href = f"/tasks/{tid}" + (f"?{query}" if query else "")
        elif target and target.startswith("cc:"):
            # mục dùng chung: nằm cuối tab Cấu hình của chính task này
            href = f"/tasks/{task_id}?tab=config" + (f"&group_id={group_id}" if group_id else "") + f"&cc={target[3:]}#common-config"
            text = f"tab Cấu hình → {text} (dùng chung)"
        return {"href": href, "text": text}

    return {"what": item["what"], "run": item["run"],
            "inputs": [link(t, x) for t, x in item.get("inputs") or []],
            "outputs": [link(t, x) for t, x in item.get("outputs") or []]}
