"""11/11: Báo cáo đầu ngày T7 – acc ca ngày không trực -> hồ sơ đang giữ chia cho người lịch cho nhận 59 (nhóm Gọi).
Chạy: python -m pytest tests/test_w59_weekend_idle_day.py -q  (tại thư mục tool_kqkl). Không mở trình duyệt / CCS."""
import contextlib
import sys
import threading
import types
from datetime import date

import pytest

from web.tasks import bao_cao_ngay as bc
from web.tasks import cau_hinh_truc as duty


def _run(monkeypatch, receivers, store=None):
    store = {} if store is None else store

    @contextlib.contextmanager
    def fake_tx(_gid):
        yield store

    monkeypatch.setattr(duty, "state_tx", fake_tx)
    go = threading.Event()
    go.set()    # pause_event set = đang chạy
    got = {}

    def fake_run(_d, _u, _p, _all, night, day, **_kw):
        got["night"], got["day"] = night, day
        raise RuntimeError("stop")       # chỉ cần xem tham số truyền vào

    monkeypatch.setitem(sys.modules, "task_bao_cao_ngay", types.SimpleNamespace(run_bao_cao_ngay=fake_run))
    monkeypatch.setattr(duty, "restore_weekday_w59", lambda ctx: [])
    monkeypatch.setattr(duty, "w59_receivers_now", lambda ctx: receivers)
    monkeypatch.setattr(duty, "load_state", lambda gid: {"w59_opened": {"accs": ["AnhLVb"], "days": {"AnhLVb": "2020-01-03"}}})
    monkeypatch.setattr("app_config.load_secret", lambda k: "")
    ctx = types.SimpleNamespace(
        group_id=1, params={"report_date": date(2020, 1, 3), "handover": True}, log=lambda *_: None,
        stop_event=threading.Event(), pause_event=go, user_acc="x", user_pwd="y",
        cfg={"daily_night_accs": ["DemA"], "daily_day_accs": ["AnhNHv", "HungNHH", "VuNTe", "PhuLV"]})
    with pytest.raises(RuntimeError):
        bc._run(ctx)
    return got


def test_idle_day_accs_go_to_goi_group(monkeypatch):
    got = _run(monkeypatch, ["AnhLVb", "PhuLV"])
    assert got["day"] == ["AnhLVb", "PhuLV"]
    # acc ca ngày không trực -> nguồn; PhuLV đang nhận 59 hôm nay -> không phải nguồn; AnhLVb (đêm T6, nay Gọi) giữ nguyên
    assert set(got["night"]) == {"DemA", "AnhNHv", "HungNHH", "VuNTe"}


def test_idle_day_recorded_when_reset_not_done(monkeypatch):
    # 28/11: mốc 07:20 lỗi -> Báo cáo ngắt acc ca ngày phải ghi sổ trước, giữ % đã có
    store = {"w59_weekday": {"accs": {"HungNHH": "50"}, "at": "x"}}
    _run(monkeypatch, ["AnhLVb", "PhuLV"], store)
    assert store["w59_weekday"]["accs"] == {"HungNHH": "50", "AnhNHv": "100", "VuNTe": "100"}
    assert store["w59_weekday"]["daily"] == ["AnhNHv", "VuNTe"]


def test_idle_day_not_recorded_when_reset_done(monkeypatch):
    store = {"w59_reset_day": date.today().isoformat()}
    _run(monkeypatch, ["AnhLVb"], store)
    assert "w59_weekday" not in store


def test_weekday_unchanged(monkeypatch):
    got = _run(monkeypatch, None)
    assert got["day"] == ["AnhNHv", "HungNHH", "VuNTe", "PhuLV"]
    assert got["night"] == ["DemA", "AnhLVb"]
