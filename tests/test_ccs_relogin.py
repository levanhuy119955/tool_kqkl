"""09/11 bị CCS đá phiên giữa chừng: tự đăng nhập lại (tối đa 3 lần/trang, bỏ qua trang không phải CCS / lúc đang đăng nhập);
lượt hẹn giờ lỗi vì mất phiên được chạy lại thêm 1 lần sau 2 phút. Chạy: python -m pytest tests/test_ccs_relogin.py -q"""
import types

import ccs_common
from web import scheduler as sch
from web.runner import manager


class FakePage:
    def __init__(self, url="https://ccs3.bkav.com/Managements/x.aspx"):
        self.url, self.handlers = url, []
        self.locator = lambda sel: ("main", sel)
        self.frame_locator = lambda sel: types.SimpleNamespace(locator=lambda s: ("frame", s))

    def add_locator_handler(self, loc, handler, no_wait_after=False):
        self.handlers.append(handler)


def _setup(monkeypatch, url=None):
    page, logins, logs = FakePage(*([url] if url else [])), [], []
    monkeypatch.setattr(ccs_common, "open_ccs", lambda pg, log: None)
    ccs_common.keep_ccs_session(page, lambda: logins.append(1), logs.append)
    ccs_common.keep_ccs_session(page, lambda: logins.append(1), logs.append)      # gọi lần 2 không cài trùng
    return page, logins, logs


def test_relogin_when_kicked_max_3(monkeypatch):
    page, logins, logs = _setup(monkeypatch)
    assert len(page.handlers) == 2                                   # trang chính + khung pnlcontent
    for _ in range(5):
        page.handlers[0]()
    assert len(logins) == 3 and sum(ccs_common.CCS_KICK_MARK in x for x in logs) == 4   # 3 lần + 1 dòng 'thôi'


def test_skip_when_not_ccs_or_busy(monkeypatch):
    page, logins, _ = _setup(monkeypatch, "https://vala.bkav.com/login")
    page.handlers[0]()
    page.url = "https://ccs3.bkav.com/"
    ccs_common.ccs_login_busy(page, True)
    page.handlers[1]()
    assert logins == []


def test_failed_relogin_does_not_raise(monkeypatch):
    page, logs = FakePage(), []
    monkeypatch.setattr(ccs_common, "open_ccs", lambda pg, log: (_ for _ in ()).throw(RuntimeError("mạng lỗi")))
    ccs_common.keep_ccs_session(page, lambda: None, logs.append)
    page.handlers[0]()
    assert "không được" in logs[-1] and not page._ppc_keep["busy"]


def _plan(monkeypatch, kicked, done):
    text = f"{ccs_common.CCS_KICK_MARK} đăng nhập ..." if kicked else "Lỗi khác"
    monkeypatch.setattr(manager.run_manager, "log_tail", lambda rid, limit=0: [{"text": text}])
    return sch._retry_plan({"retry_count": 2, "retry_minutes": 10}, 5, done)


def test_kicked_run_gets_one_extra_retry_after_2_min(monkeypatch):
    assert _plan(monkeypatch, True, 2) == (True, 2)
    assert _plan(monkeypatch, True, 3) == (False, 2)
    assert _plan(monkeypatch, False, 2) == (False, 10)
    assert _plan(monkeypatch, False, 1) == (True, 10)
