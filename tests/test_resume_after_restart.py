"""14/11: task liên tục – lượt chạy tay bị ngắt vì máy chủ khởi động lại trong giờ lịch -> sau retry_minutes lịch bật lại.
Chạy: python -m pytest tests/test_resume_after_restart.py -q  (dữ liệu giả, không DB thật)"""
import contextlib
import types
from datetime import datetime

import pytest

from web import scheduler as sch

TASK = types.SimpleNamespace(id="xu_ly_mail_ai", kind="continuous")
# 13:02 giờ VN = 06:02 UTC
RESTART = {"id": 1230, "status": "failed", "error": "Máy chủ khởi động lại", "ended_at": "2026-11-14T06:02:52+00:00"}


class Conn:
    def __init__(self, row):
        self.row = row

    def execute(self, *a):
        return types.SimpleNamespace(fetchone=lambda: self.row)


@pytest.fixture
def run(monkeypatch):
    def go(row, now, **sc):
        fired = []
        s = sch.Scheduler()
        monkeypatch.setattr(sch.db, "connect", lambda: contextlib.nullcontext(Conn(row)))
        monkeypatch.setattr(s, "fire", lambda *a, **k: fired.append(k.get("reason")))
        sched = {"days": [0, 1, 2, 3, 4, 5], "run_time": "08:00", "stop_time": "18:00", "retry_minutes": 5,
                 "group_id": 1, "last_run_id": 1220, **sc}
        s._maybe_resume(TASK, sched, now)
        return fired
    return go


def test_manual_run_killed_by_restart_resumes(run):
    assert run(RESTART, datetime(2026, 11, 14, 13, 3)) == []            # chưa đủ 5 phút
    assert len(run(RESTART, datetime(2026, 11, 14, 13, 8))) == 1


def test_user_stopped_not_resumed(run):
    assert run({**RESTART, "status": "stopped", "error": "Người dùng đã dừng tiến trình."},
               datetime(2026, 11, 14, 13, 8)) == []


def test_outside_hours_or_schedule_own_run(run):
    assert run(RESTART, datetime(2026, 11, 14, 18, 30)) == []           # quá giờ tắt
    assert run(RESTART, datetime(2026, 11, 14, 13, 8), last_run_id=1230) == []   # lượt của lịch: _maybe_retry lo
    assert run(RESTART, datetime(2026, 11, 15, 13, 8)) == []            # CN không có trong lịch
