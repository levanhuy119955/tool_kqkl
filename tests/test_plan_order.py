"""Thứ tự lượt Lập kế hoạch 06:45 (trả tổng đài về mặc định) với các mốc trong ngày (06/11).
Chạy: python -m pytest tests/test_plan_order.py -q  (tại thư mục tool_kqkl). Không mở trình duyệt / tổng đài / CCS."""
import datetime
import types

import pytest

from web import scheduler as sch
from web.tasks import cau_hinh_truc as t

DAY = datetime.date(2026, 11, 7)


class Stop(BaseException):
    pass


def plan_step1(monkeypatch, ran):
    calls, logs = [], []
    state = {"pending_restore": {"what": ["ca tối"]}, "tool_done": {"day": DAY.isoformat(), "items": {}, "ran": ran}}
    monkeypatch.setattr(t, "load_state", lambda gid: state)
    monkeypatch.setattr(t, "_restore", lambda *a, **k: calls.append(1) or "ok")
    monkeypatch.setattr(t, "restore_weekday_w59", lambda ctx, day: [])
    monkeypatch.setattr(t, "_day_roster", lambda ctx, day: (_ for _ in ()).throw(Stop()))
    ctx = types.SimpleNamespace(group_id=1, cfg={"duty_restore_manual": t.RESTORE_MANUAL_OPTIONS[1]}, log=logs.append)
    with pytest.raises(Stop):
        t._plan(ctx, {}, {"restore": "real"}, DAY)
    return calls, "\n".join(logs)


def test_chua_co_moc_chay_thi_tra_ve_mac_dinh(monkeypatch):
    calls, _ = plan_step1(monkeypatch, ran=[])
    assert calls == [1]


def test_da_co_moc_chay_that_thi_khong_tra(monkeypatch):
    calls, log = plan_step1(monkeypatch, ran=["ss:m0730"])
    assert calls == [] and "KHÔNG trả về mặc định" in log


# --- bộ hẹn giờ: mốc chờ lượt chính ---
class FakeSched(sch.Scheduler):
    def __init__(self, unsettled):
        self.unsettled, self.fired, self.state = unsettled, [], {}

    def _main_unsettled(self, schedule, now):
        return self.unsettled

    def _event_state(self, schedule, day, value=None):
        if value is not None:
            self.state = value
        return self.state

    def fire(self, task, schedule, now=None, **kw):
        self.fired.append(now)
        return {"id": 1}


def run_events(unsettled, now_hm):
    s = FakeSched(unsettled)
    task = types.SimpleNamespace(schedule=types.SimpleNamespace(
        planner=lambda gid, d: [{"id": "m0730", "time": "07:20"}], skip_if_running=False))
    now = datetime.datetime.combine(DAY, datetime.time(*now_hm))
    s._handle_events(task, {"id": 1, "group_id": 1, "retry_count": 2, "retry_minutes": 10}, now)
    return s.fired


def test_luot_chinh_xong_thi_moc_chay():
    assert len(run_events(False, (7, 20))) == 1


def test_luot_chinh_chua_xong_thi_moc_cho():
    assert run_events(True, (7, 25)) == []


def test_cho_qua_gioi_han_thi_moc_van_chay():
    assert len(run_events(True, (8, 10))) == 1
