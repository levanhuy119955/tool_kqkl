"""Cờ 'mật khẩu Bkav sai' chỉ xét lỗi làm dừng lượt, không xét dòng log (lỗi 06/11: tóm tắt mail khách tắt hết lịch)."""
import inspect

from web.runner import worker


def test_regex_still_catches_login_error():
    assert worker._BAD_PWD_RE.search("Tên đăng nhập hoặc mật khẩu không đúng.")


def test_log_callback_no_longer_flags():
    src = inspect.getsource(worker)
    body = src.split("def log_callback", 1)[1].split("\n\n", 1)[0]
    assert "credentials_invalid" not in body
