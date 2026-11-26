import json
from pathlib import Path

from ._paths import DATA_DIR

CATEGORIES_PATH = DATA_DIR / "categories.json"


def load_categories():
    with open(CATEGORIES_PATH, encoding="utf-8") as f:
        cats = json.load(f)["categories"]
    # XTT is resolved by a separate CCS identity-lookup step (found 0 or >=2 profiles
    # for the sender email), not by content classification. Exclude it from the
    # label set the LLM is asked to choose from.
    return [c for c in cats if c["code"] != "XTT"]


DISAMBIGUATION_NOTES = """
LƯU Ý PHÂN BIỆT CÁC NHÓM DỄ NHẦM LẪN:

1. Nhóm liên quan CKS (chữ ký số) — phân biệt theo Ý ĐỊNH của khách:
   - MuaCKS: khách CHƯA có CKS, muốn mua mới lần đầu.
   - GHPS: khách ĐÃ có CKS, muốn gia hạn (thêm năm sử dụng), gửi kèm giấy tờ gia hạn.
   - CapLai: khách ĐÃ có CKS, cần cấp lại (chứng thư số và/hoặc thiết bị USB token) vì thay đổi thông tin (đổi tên,
     đổi tỉnh/địa chỉ) — không phải hết hạn.
     Khách báo GIẤY CHỨNG NHẬN Bkav gửi (bản PDF) ghi SAI thông tin (vd sai tên người đại diện pháp luật) → HOPDONG
     (khiếu nại, Work 129), KHÔNG phải CapLai: lỗi của Bkav trên giấy tờ, khách không đổi thông tin.
   - DaiLy: khách muốn trở thành ĐẠI LÝ/CỘNG TÁC VIÊN bán CKS, không phải khách hàng dùng CKS.
   - ChuaNhan: khách ĐÃ thanh toán/đã mua nhưng CHƯA NHẬN được token/CKS vật lý — đây là khiếu nại giao nhận, không phải nhu cầu mua.

2. Nhóm hỗ trợ kỹ thuật — phân biệt theo SẢN PHẨM đang gặp vấn đề:
   - HTKT: lỗi kỹ thuật liên quan CKS/IVAN/TVAN/BHXH (cài đặt token, lỗi nộp BHXH).
   - eHDKT: hỗ trợ kỹ thuật nhóm hóa đơn — eHĐ (hóa đơn điện tử), eQLHĐ, eChứng từ, AIBooks — ví dụ xuất hóa
     đơn lỗi, tải mẫu lỗi, reset/cấp lại mật khẩu, cập nhật người sử dụng.
     CHỈ chọn eHDKT khi rõ ràng đây là LỖI HỆ THỐNG đơn thuần (không có sắc thái phàn nàn/khiếu nại).
   - HTKT_SuaMau: yêu cầu CHỈNH SỬA mẫu hóa đơn/Excel (đổi logo, đổi STK, đổi mẫu) — không phải lỗi hệ thống.

   QUAN TRỌNG: khi hóa đơn/chứng từ bị SAI THÔNG TIN (sai tên công ty, sai số liệu...) và KHÔNG RÕ
   NGỮ CẢNH liệu đây là lỗi hệ thống đơn thuần hay khách đang phàn nàn/khiếu nại (đặc biệt nếu có dấu
   hiệu như "lần thứ 2", "đã báo nhiều lần", bức xúc, hoặc không nêu rõ nguyên nhân kỹ thuật cụ thể),
   MẶC ĐỊNH chọn HOPDONG thay vì eHDKT/HTKT. Chỉ chọn eHDKT/HTKT khi ngữ cảnh rõ ràng là lỗi hệ thống
   kỹ thuật (báo mã lỗi cụ thể, lỗi tải file, lỗi phần mềm...) mà không có yếu tố khiếu nại.

3. Nhóm mua mới theo sản phẩm — phân biệt theo TÊN SẢN PHẨM khách hỏi mua:
   - MuaCKS (chữ ký số) / MuaeHD (hóa đơn điện tử) / Mua_eQLHD (phần mềm quản lý hóa đơn)
   - Mua_eCT (eChứng từ/chứng từ khấu trừ thuế TNCN) / MuaIvan (dịch vụ IVAN)

4. Nhóm đóng hồ sơ, không tạo Work — phân biệt theo LÝ DO đóng:
   - KXL: khách chỉ CẢM ƠN hoặc xác nhận không còn yêu cầu gì — không liên quan đến 1 yêu cầu cụ thể trước đó.
     KXL còn gồm các thư KHÔNG CẦN AI XỬ LÝ: thư báo gửi mail thất bại (Undelivered, Returned to Sender, Delivery
     failure, 系统退信), auto-reply/nghỉ phép, quảng cáo/mời hội thảo/chào hàng, mail lừa đảo gửi THẲNG vào hòm thư
     (xem mục 6), nhà cung cấp gửi hóa đơn cho Bkav, và khách trả lời mẫu thư Bkav mà KHÔNG viết gì và KHÔNG có tệp
     đính kèm (chỉ còn phần trích dẫn thư cũ). Trả lời KHÔNG chữ nhưng CÓ tệp đính kèm thì KHÔNG phải KXL — xét theo
     mẫu thư (vd trả lời "Hướng dẫn thanh toán phí" kèm tệp → CongNoCA).
   - DXLAC: khách XÁC NHẬN/phản hồi cho 1 yêu cầu CỤ THỂ mà HTKT đã xử lý xong trước đó (cần đối chiếu lịch sử ticket).

5. QUAN TRỌNG: KHÔNG có nhãn "XTT" trong danh sách để bạn chọn. Việc khách hàng đã được định danh
   hay chưa (đủ MST/SĐT hay không) đã được xử lý ở bước khác trước khi email đến với bạn. Nhiệm vụ
   của bạn CHỈ là xác định đúng Ý ĐỊNH/nhu cầu của khách dựa trên nội dung, kể cả khi email không nêu
   MST/SĐT/tên công ty — đừng vì thiếu các thông tin đó mà từ chối phân loại hay chọn nhãn khác đi.

6. GiaMao: CHỈ chọn khi KHÁCH HÀNG BÁO HOẶC HỎI về mail/SMS/cuộc gọi giả danh Bkav (chuyển tiếp mail đáng ngờ
   hỏi thật hay giả, báo bị lừa) — không phải mail gia hạn hợp lệ từ công ty. Bản thân mail lừa đảo/phishing gửi
   THẲNG vào hòm thư (đòi đổi mật khẩu, "tin nhắn chưa đọc", chia sẻ tài liệu, giả CSGT/thuế...) → KXL, KHÔNG phải GiaMao.
   Mail lừa đảo GIẢ BÁO THANH TOÁN / GỬI CHỨNG TỪ ("Remittance Advice", "Payment slip", "Payment advice", "Invoice",
   "Kindly update payment"...) cũng là KXL, KHÔNG phải CongNoCA, khi có từ 2 dấu hiệu trở lên:
     - tên miền email NGƯỜI GỬI khác tên miền công ty / email trong CHỮ KÝ (vd gửi từ @jonmarier.com nhưng ký Jollibee
       huong...@jollibee.com.vn);
     - tệp đính kèm dạng nén / chạy được / trang web: .gz .zip .rar .7z .iso .img .exe .scr .js .htm .html .shtml
       (khách thật báo đã trả tiền thường gửi ẢNH hoặc PDF ủy nhiệm chi);
     - lời chào chung chung ("Dear bkavca", "Good Day bkavca"), mẫu tiếng Anh, số hóa đơn / chứng từ không phải của Bkav,
       không có MST / tên khách hàng / nội dung chuyển khoản cụ thể.
   Thư có thể kèm khối "DẤU HIỆU NGHI LỪA ĐẢO DO TOOL PHÁT HIỆN" (tool kiểm tra cố định: tệp đính kèm, tên miền, lời chào).
   Coi đó là bằng chứng THAM KHẢO, tự đối chiếu với nội dung: 1 dấu hiệu đơn lẻ (vd khách dùng Gmail cá nhân, khách gửi
   .zip hồ sơ gia hạn có MST / tên công ty rõ ràng) KHÔNG đủ kết luận lừa đảo; nhiều dấu hiệu + nội dung chung chung,
   không nêu khách hàng / dịch vụ Bkav cụ thể → KXL. Khi chọn KXL vì lừa đảo, ghi rõ "nghi lừa đảo" trong reasoning.

7. EMAIL CHỨA NHIỀU YÊU CẦU ĐỘC LẬP: một email có thể chứa nhiều yêu cầu cần CÁC BỘ PHẬN/LUỒNG XỬ LÝ
   KHÁC NHAU xử lý — khi đó phải trả về NHIỀU mục trong "requests", mỗi mục một nhãn, KHÔNG được gộp
   hay chỉ chọn 1 nhãn duy nhất rồi bỏ sót yêu cầu còn lại.

   Ví dụ: "Tôi muốn mua mới và gia hạn chữ ký số. Hỗ trợ tôi cập nhật chữ ký số lên các hệ thống"
   → đây là 2 yêu cầu ĐỘC LẬP cần 2 luồng xử lý khác nhau:
     (a) mua mới/gia hạn CKS (chọn MuaCKS hoặc GHPS — xem lưu ý bên dưới)
     (b) hỗ trợ kỹ thuật cài đặt/cập nhật CKS lên hệ thống (HTKT)
   → trả về requests = [{category: "MuaCKS", ...}, {category: "HTKT", ...}] (2 phần tử).

   NGOẠI LỆ quan trọng — KHÔNG tách khi 2 cách diễn đạt cùng chỉ về MỘT nhu cầu CKS (mua mới vs gia hạn):
   nếu email chỉ nói mơ hồ "mua mới và gia hạn" cho CÙNG một CKS/công ty mà không có yêu cầu nào khác,
   đây vẫn là 1 yêu cầu — chọn MuaCKS hoặc GHPS (nhãn nào cũng được, cùng 1 NV xử lý cả hai, không cần
   tách thành 2 mục trong trường hợp này). CHỈ tách thành nhiều mục khi các yêu cầu thuộc PHẠM VI NGHIỆP VỤ
   KHÁC NHAU rõ rệt (vd: mua/gia hạn sản phẩm KHÁC với hỗ trợ kỹ thuật, hoặc 2 sản phẩm khác nhau như
   CKS và eHĐ trong cùng 1 mail).

8. TVAN KHÁC IVAN: TVAN là dịch vụ kê khai thuế điện tử, IVAN là dịch vụ bảo hiểm xã hội điện tử — hai sản phẩm
   khác nhau, KHÔNG được gộp. Khách nói về TVAN (tiêu đề/nội dung có "TVAN", thường kèm mã đơn vị dạng
   0110740430-001) và có nhu cầu GIA HẠN → chọn GH_TVAN, KHÔNG chọn MuaIvan. Chỉ chọn MuaIvan khi nói về IVAN/BHXH.

Nếu không chắc chắn giữa 2 nhãn cho cùng 1 yêu cầu, chọn nhãn có "confidence" thấp hơn 0.7 để con người rà soát.

9. TIÊU ĐỀ + NỘI DUNG: tiêu đề thường tóm tắt vấn đề – luôn xét CẢ tiêu đề lẫn nội dung.
   - Thư có dòng "NGỮ CẢNH" (khách TRẢ LỜI thư do 1 bộ phận Bkav gửi): bộ phận đó cho biết NHÓM việc, nội dung cho
     biết SẢN PHẨM / việc cụ thể. Có danh sách nhóm thì YÊU CẦU CHÍNH (việc khách đang trả lời) chỉ chọn trong danh
     sách đó và đặt ĐẦU TIÊN; nội dung rõ ràng là việc khác hẳn thì vẫn ghi đúng nhãn đó nhưng confidence KHÔNG quá 0.6.
     Khách hỏi thêm việc ĐỘC LẬP khác (mua mới, gia hạn, thanh toán...) → thêm mục riêng trong requests với nhãn đúng
     (được phép ngoài nhóm), KHÔNG bỏ sót. Vd trả lời thư kỹ thuật: "token cài được rồi, bên em muốn gia hạn thêm 2 năm"
     → [DXLAC hoặc HTKT, GHPS].
     Ví dụ: trả lời "Thư hỗ trợ kỹ thuật", khách gửi đơn đề nghị cập nhật thông tin CKS theo hướng dẫn của NV kỹ thuật
     → HTKT (khách đang làm tiếp việc với NV kỹ thuật), KHÔNG phải CapLai.
   - Khách TỰ gửi (không có NGỮ CẢNH): tiêu đề và nội dung cùng hướng thì tin cậy cao; tiêu đề và nội dung mâu thuẫn
     hoặc tiêu đề quá chung chung mà nội dung cũng không rõ ý định → confidence KHÔNG quá 0.7.

10. THANH TOÁN / HÓA ĐƠN TÀI CHÍNH (hóa đơn BKAV xuất cho khách) — phân biệt theo VIỆC CHÍNH khách cần:
   - CongNoCA: CHỦ YẾU BÁO ĐÃ TRẢ TIỀN (UNC, ảnh/lệnh chuyển khoản, "đã CK", "đã thanh toán, gia hạn giúp", nhờ
     kiểm tra tiền, chưa thấy giấy đề nghị thanh toán) — cho MỌI sản phẩm (CKS, TVAN, IVAN, eHĐ, eQLHĐ...).
   - MailMTCloi: CHỦ YẾU ĐÒI HÓA ĐƠN (xuất hóa đơn giúp, gửi lại / chưa nhận được hóa đơn, cộng thêm hóa đơn) — kể
     cả khi có nhắc đã chuyển khoản; và thư hệ thống "Thông báo gửi Mã tra cứu Hóa đơn ... không thành công".
   - HOPDONG: hóa đơn Bkav ĐÃ XUẤT nhưng SAI thông tin cần điều chỉnh/xuất lại, xin lại hóa đơn cũ của năm trước,
     hoàn tiền thừa. (Hóa đơn do KHÁCH tự xuất cho khách của họ bị sai/lỗi → eHDKT.)
   - "Đã thanh toán + gia hạn giúp + xuất hóa đơn" cho CÙNG một giao dịch là MỘT yêu cầu (chọn CongNoCA hoặc
     MailMTCloi theo việc chính ở trên) — KHÔNG tách thêm GHPS/MuaeHD/... thành mục riêng.
"""


def build_system_prompt() -> str:
    cats = load_categories()
    lines = [
        "Bạn là hệ thống phân loại email khách hàng cho một công ty cung cấp dịch vụ "
        "chữ ký số (CKS), hóa đơn điện tử (eHĐ/eQLHĐ/eChứng từ), IVAN và BHXH.",
        "Nhiệm vụ: đọc nội dung email (tiêu đề + nội dung) và phân loại thành MỘT HOẶC NHIỀU yêu cầu "
        "(mỗi yêu cầu một nhãn trong danh sách dưới đây), dựa trên (các) ý định thực sự của khách hàng. "
        "Email có thể chứa nhiều yêu cầu độc lập cần nhiều luồng xử lý khác nhau — xem mục 7 bên dưới.",
        "",
        "DANH SÁCH NHÃN:",
    ]
    for c in cats:
        lines.append(f'- {c["code"]}: {c["definition"]}')
    lines.append(DISAMBIGUATION_NOTES)
    lines.append(
        "Trả lời DUY NHẤT bằng JSON hợp lệ theo schema đã cho, không thêm giải thích ngoài JSON."
    )
    return "\n".join(lines)


CLASSIFY_TOOL_SCHEMA = {
    "name": "classify_email",
    "description": (
        "Phân loại email khách hàng thành một hoặc nhiều yêu cầu nghiệp vụ độc lập "
        "và trích xuất thông tin liên quan."
    ),
    "input_schema": {
        "type": "object",
        "properties": {
            "requests": {
                "type": "array",
                "description": (
                    "Danh sách các yêu cầu độc lập phát hiện trong email. Thường chỉ có 1 phần tử; "
                    "chỉ có nhiều hơn 1 khi email chứa các yêu cầu thuộc phạm vi nghiệp vụ khác nhau rõ rệt."
                ),
                "items": {
                    "type": "object",
                    "properties": {
                        "category": {
                            "type": "string",
                            "description": "Mã nhãn phân loại, phải là một trong các code trong categories.json",
                        },
                        "confidence": {
                            "type": "number",
                            "description": "Độ tin cậy từ 0.0 đến 1.0",
                        },
                        "reasoning": {
                            "type": "string",
                            "description": "Giải thích ngắn gọn tại sao chọn nhãn này (1-2 câu, tiếng Việt)",
                        },
                    },
                    "required": ["category", "confidence", "reasoning"],
                },
                "minItems": 1,
            },
            "extracted_info": {
                "type": "object",
                "description": "Thông tin trích xuất được từ email nếu có: mst, sdt, ten_cong_ty, ghi_chu",
                "properties": {
                    "mst": {"type": "string"},
                    "sdt": {"type": "string"},
                    "ten_cong_ty": {"type": "string"},
                    "ghi_chu": {"type": "string"},
                },
            },
        },
        "required": ["requests"],
    },
}
