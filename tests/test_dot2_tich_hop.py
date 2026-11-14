"""Đợt 2 – gom tích hợp (phần an toàn). Chạy: python -m pytest tests/test_dot2_tich_hop.py -q
(tại thư mục tool_kqkl; không mở trình duyệt / CCS / MySQL thật – Playwright được thay bằng bản giả)."""
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def test_mysql_config_defaults_and_overrides():
    from web.tasks import mysql_config

    assert mysql_config({}, "pw") == {"host": "10.3.45.15", "port": 3306, "user": "bkavca", "password": "pw"}
    got = mysql_config({"mysql_host": "1.2.3.4", "mysql_port": "3307", "mysql_user": "u"}, "x")
    assert got == {"host": "1.2.3.4", "port": 3307, "user": "u", "password": "x"}


class _Locator:
    def __init__(self, fail=False):
        self.fail = fail

    def fill(self, *_):
        pass

    def click(self, *_):
        pass

    def wait_for(self, **_):
        if self.fail:
            raise TimeoutError("không thấy menu Tìm kiếm")


def _fake_playwright(monkeypatch, login_ok):
    import task_ra_soat_log_nkxl as t

    closed = []
    page = types.SimpleNamespace(get_by_role=lambda role, name, exact=False: _Locator(fail=(name == "Tìm kiếm" and not login_ok)))
    context = types.SimpleNamespace(new_page=lambda: page, close=lambda: closed.append("context"))
    browser = types.SimpleNamespace(new_context=lambda **_: context, close=lambda: closed.append("browser"))
    pw = types.SimpleNamespace(chromium=types.SimpleNamespace(launch=lambda **_: browser), stop=lambda: closed.append("pw"))
    monkeypatch.setattr(t, "sync_playwright", lambda: types.SimpleNamespace(start=lambda: pw))
    monkeypatch.setattr(t, "open_ccs", lambda page, log: "https://ccs3.bkav.com")
    monkeypatch.setattr(t, "keep_ccs_session", lambda *_a, **_k: None)     # trang giả không có add_locator_handler
    return t, closed, page


def test_start_ccs_session_ok(monkeypatch):
    t, closed, page = _fake_playwright(monkeypatch, login_ok=True)
    pw, browser, context, got_page, host = t._start_ccs_session("u", "p", lambda *_: None)
    assert got_page is page and host == "https://ccs3.bkav.com" and closed == []


def test_start_ccs_session_failure_closes_browser(monkeypatch):
    t, closed, _ = _fake_playwright(monkeypatch, login_ok=False)
    with pytest.raises(RuntimeError, match="Đăng nhập CCS"):
        t._start_ccs_session("u", "p", lambda *_: None)
    assert closed == ["browser", "pw"]          # không để Chrome mồ côi khi đăng nhập lỗi
