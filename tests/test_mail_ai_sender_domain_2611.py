"""Mail lừa đảo giả báo thanh toán (26/11): AI nhận thêm TÊN MIỀN người gửi (không nhận địa chỉ email) + quy tắc trong prompt.
Chạy: python -m pytest tests/test_mail_ai_sender_domain_2611.py -q  tại thư mục tool_kqkl. Không gọi AI thật."""
from mail_ai import classify, classify_prompt


def test_sender_domain():
    assert classify.sender_domain('"NGUYỄN THỊ HƯƠNG" [mara@jonmarier.com]') == "@jonmarier.com"
    assert classify.sender_domain("Abc@Mail.Jollibee.com.vn") == "@mail.jollibee.com.vn"
    assert classify.sender_domain("") == "" and classify.sender_domain(None) == ""


def test_user_text_has_domain_not_address(monkeypatch):
    sent = []
    monkeypatch.setattr(classify, "_system_prompt", "x")
    monkeypatch.setattr(classify, "_order", lambda: ["gemini"])
    monkeypatch.setattr(classify, "_cfg", {"gemini_keys": ["k"]}, raising=False)
    monkeypatch.setattr(classify, "_call", lambda provider, text: sent.append(text) or {"requests": []})
    try:
        classify.classify_email("RE: Remittance Advice", "Kindly update payment", sender='"A" [mara@jonmarier.com]')
    except Exception:
        pass        # phần xử lý kết quả sau _call không phải việc của test này
    assert sent and "Tên miền email người gửi: @jonmarier.com" in sent[0]
    assert "mara@" not in sent[0]


def test_prompt_has_fake_remittance_rule():
    assert "GIẢ BÁO THANH TOÁN" in classify_prompt.DISAMBIGUATION_NOTES
    assert ".gz" in classify_prompt.DISAMBIGUATION_NOTES


FAKE = """Danh sách tệp gắn kèm
74192793-Payment__INVIV-07943.gz [20.08 KB]
Good Day bkavca,

Enclosed   payment   slip of INV:IV-07943 for your information.
Kindly update   payment   accordingly.

Jollibee Vietnam Co., Ltd
E-mail:   huong.nguyenthi@jollibee.com.vn
"""


def test_scam_signals_fake_remittance():
    sig = classify.scam_signals('"NGUYỄN THỊ HƯƠNG" [mara@jonmarier.com]', FAKE)
    assert len(sig) == 3
    assert ".gz" in sig[0] and "@jonmarier.com" in sig[1] and "@jollibee.com.vn" in sig[1] and "bkavca" in sig[2]
    assert "mara@" not in " ".join(sig) and "huong.nguyenthi@" not in " ".join(sig)     # không lộ email khách


def test_scam_signals_real_customer():
    body = ("Danh sách tệp gắn kèm\nUNC_thanh_toan.pdf [120 KB]\nKính gửi Bkav,\nCông ty đã chuyển khoản phí gia hạn CKS, MST 0101234567.\n"
            "Trân trọng\nKế toán - abc@congtyabc.vn\n> Từ: hotro@bkav.com")
    assert classify.scam_signals("ketoan@congtyabc.vn", body) == []
    # khách dùng email cá nhân: chỉ 1 dấu hiệu (tên miền), không có tệp nguy hiểm / lời chào chung
    assert len(classify.scam_signals("ketoan.abc@gmail.com", body)) == 1
    # tên miền con cùng tổ chức không tính là lệch
    assert classify.scam_signals("x@mail.congtyabc.vn", body) == []


def test_signals_reach_ai(monkeypatch):
    sent = []
    monkeypatch.setattr(classify, "_system_prompt", "x")
    monkeypatch.setattr(classify, "_order", lambda: ["gemini"])
    monkeypatch.setattr(classify, "_cfg", {"gemini_keys": ["k"]}, raising=False)
    monkeypatch.setattr(classify, "_call", lambda provider, text: sent.append(text) or {"requests": []})
    try:
        classify.classify_email("RE: Remittance Advice", FAKE, sender="mara@jonmarier.com")
    except Exception:
        pass
    assert "DẤU HIỆU NGHI LỪA ĐẢO DO TOOL PHÁT HIỆN" in sent[0] and ".gz" in sent[0]
