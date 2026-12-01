"""30/11: cảnh báo Quản trị khi server không ra được mạng ngoài (28/11 phải khởi động lại máy).
Chạy: python -m pytest tests/test_net_alert.py -q  (tại thư mục tool_kqkl). Không kết nối mạng, không đụng DB thật."""
from datetime import datetime, timedelta

from web import scheduler as sch

T0 = datetime(2026, 11, 28, 6, 0)


def _fake_state(monkeypatch):
    store = {}

    def fake(key, value=...):
        if value is ...:
            return store.get(key)
        if value is None:
            store.pop(key, None)
        else:
            store[key] = value

    monkeypatch.setattr(sch, "_state", fake)
    store_notes = store.setdefault("_notes", [])
    monkeypatch.setattr(sch, "_notify_outage", lambda start, end: store_notes.append((start, end)))
    return store


def test_outage_alert_and_recovery(monkeypatch):
    store = _fake_state(monkeypatch)
    sch.net_check(T0, reachable=[])
    assert sch.net_alert(T0 + timedelta(minutes=5)) == ""                 # chưa đủ 10 phút
    sch.net_check(T0 + timedelta(minutes=5), reachable=[])               # vẫn mất: giữ mốc bắt đầu
    assert "KHÔNG ra được mạng ngoài từ 06:00 28/11" in sch.net_alert(T0 + timedelta(minutes=10))
    sch.net_check(T0 + timedelta(hours=6), reachable=["vala.bkav.com"])  # 1 host thông là có mạng
    msg = sch.net_alert(T0 + timedelta(hours=7))
    assert "đã mất mạng ngoài từ 06:00 28/11 đến 12:00 28/11" in msg
    assert store["_notes"] == [(T0, T0 + timedelta(hours=6))]            # 1 🔔 lưu lịch sử
    assert sch.net_alert(T0 + timedelta(hours=17, minutes=59)) != ""     # 23:59 cùng ngày vẫn hiện
    assert sch.net_alert(T0 + timedelta(hours=18)) == ""                 # sang ngày sau thì thôi


def test_short_blip_ignored(monkeypatch):
    store = _fake_state(monkeypatch)
    sch.net_check(T0, reachable=[])
    sch.net_check(T0 + timedelta(minutes=5), reachable=sch.NET_HOSTS)
    assert store == {"_notes": []} and sch.net_alert(T0 + timedelta(minutes=6)) == ""
