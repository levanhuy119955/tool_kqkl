"""Hỏi OTP qua Vala: nhận dạng câu trả lời (không mở Chrome / Vala)."""
from vala_otp_relay import TAG, classify


def test_confirm_answers():
    for text in ("OK", "ok.", " Oke ", "có", "gửi", "Đồng ý"):
        assert classify(text, "confirm") is True, text
    for text in ("bỏ", "Hủy", "không"):
        assert classify(text, "confirm") is False, text
    for text in ("okay đợi chút", "123456", "", f"{TAG} Lượt #5 cần đăng nhập CCS. Trả lời OK"):
        assert classify(text, "confirm") is None, text


def test_code_answers():
    assert classify("123456", "otp") == "123456"
    assert classify(" 123 456 ", "otp") == "123456"
    assert classify("1234", "otp") == "1234"
    assert classify("bỏ", "otp") is False
    for text in ("OK", "12", "123456789", "mã 123456", f"{TAG} Nhập mã OTP CCS"):
        assert classify(text, "otp") is None, text
