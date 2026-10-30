"""Che thông tin xác thực (mật khẩu, OTP, PIN...) trong nội dung mail TRƯỚC KHI gửi cho AI và trước khi ghi
log. Mail khách thường trích nguyên thông báo cấp tài khoản của Bkav, trong đó có sẵn mật khẩu dạng chữ thường.

Nguyên tắc: thà che thừa một token còn hơn lộ mật khẩu, nhưng KHÔNG được xóa câu mô tả vấn đề của khách
(vd "quên mật khẩu: không đăng nhập được" phải giữ nguyên để AI còn phân loại được) — nên chỉ che đúng 1 từ
đứng ngay sau từ khóa, và chỉ khi từ đó trông giống mật khẩu (có chữ số/ký hiệu, hoặc là từ cuối dòng)."""
import re
import unicodedata

MASK = "[ĐÃ ẨN]"

_KEYWORD = (
    r"(?:m[ậa]t\s*kh[ẩa]u|password|passwd|pass|pwd"
    r"|m[ãa]\s*pin|pin|m[ãa]\s*otp|otp"
    r"|m[ãa]\s*x[áa]c\s*(?:th[ựu]c|nh[ậa]n)|m[ãa]\s*b[ảa]o\s*m[ậa]t|m[ãa]\s*k[íi]ch\s*ho[ạa]t)"
)

# Khoảng trắng NGANG = mọi ký tự trắng trừ xuống dòng ([^\S\r\n]) — gồm cả NBSP (U+00A0) mà mail lấy từ
# trang web hay có; không dùng \s để không vượt sang dòng kế tiếp, và không dùng [ \t] vì sẽ BỎ SÓT NBSP.
_H = r"[^\S\r\n]"
# Có dấu phân cách: "Mật khẩu: 562606", "Mật khẩu đăng nhập = abc", "OTP: 123456"
_SEP_RE = re.compile(rf"\b({_KEYWORD})([^\n:=]{{0,25}}?{_H}*[:=]{_H}*)(\S+)([^\n]*)", re.IGNORECASE)
# Dạng văn xuôi: "mật khẩu là 562606"
_LA_RE = re.compile(rf"\b({_KEYWORD}{_H}+là{_H}+)(\S+)([^\n]*)", re.IGNORECASE)
# Ký tự vô hình (zero-width) chen giữa chữ làm hỏng khớp từ khóa
_ZERO_WIDTH_RE = re.compile("[​‌‍⁠﻿]")


def _looks_like_secret(token: str, end_of_line: bool) -> bool:
    core = token.strip(".,;:!?()[]\"'")
    if not core:
        return False
    if re.search(r"\d", core) or re.search(r"[^\w]", core):  # có chữ số hoặc ký hiệu (@ # $ - ...)
        return True
    return end_of_line  # toàn chữ cái: chỉ coi là mật khẩu nếu là từ cuối dòng ("Mật khẩu: abcdef")


def _sep_sub(m: re.Match) -> str:
    token, rest = m.group(3), m.group(4)
    secret = _looks_like_secret(token, end_of_line=not rest.strip())
    return f"{m.group(1)}{m.group(2)}{MASK if secret else token}{rest}"


def _la_sub(m: re.Match) -> str:
    token, rest = m.group(2), m.group(3)
    secret = _looks_like_secret(token, end_of_line=False)
    return f"{m.group(1)}{MASK if secret else token}{rest}"


def redact_sensitive(text: str) -> str:
    if not text:
        return text
    text = unicodedata.normalize("NFC", text)  # chữ có dấu dạng tổ hợp (NFD) vẫn khớp được từ khóa
    text = _ZERO_WIDTH_RE.sub("", text)
    text = _SEP_RE.sub(_sep_sub, text)
    return _LA_RE.sub(_la_sub, text)
