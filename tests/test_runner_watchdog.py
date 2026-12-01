"""01/12: watchdog báo khi vòng lặp chạy lượt bị kẹt (lượt mãi 'Đang chờ dòng log đầu tiên').
Chạy: python -m pytest tests/test_runner_watchdog.py -q  (tại thư mục tool_kqkl). Không đụng DB thật."""
import contextlib

from web import notifications
from web.runner import manager


def test_stuck_then_recover(monkeypatch):
    sent = []
    monkeypatch.setattr(notifications, "notify", lambda ids, kind, title, body="", *a, **k: sent.append(kind))

    @contextlib.contextmanager
    def fake_connect():
        class Conn:
            def execute(self, *a):
                class R:
                    def fetchall(self):
                        return [{"id": 1}]
                return R()
        yield Conn()

    monkeypatch.setattr(manager.db, "connect", fake_connect)
    rm = manager.RunManager()
    rm._heartbeat = 1000.0
    rm._watchdog_tick(1000.0 + 60)
    assert rm.loop_alert() == "" and sent == []                  # 1 phút: chưa báo
    rm._watchdog_tick(1000.0 + 200)
    assert "KẸT" in rm.loop_alert() and sent == ["runner_stuck"]
    rm._watchdog_tick(1000.0 + 300)
    assert sent == ["runner_stuck"]                              # chỉ báo 1 lần
    rm._heartbeat = 1000.0 + 299                                 # vòng lặp chạy lại
    rm._watchdog_tick(1000.0 + 300)
    assert rm.loop_alert() == ""
