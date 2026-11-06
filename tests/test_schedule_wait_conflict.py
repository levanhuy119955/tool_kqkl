"""Lịch task chạy liên tục gặp lượt chạy tay đang chạy lúc tới giờ: không đánh dấu 'đã chạy hôm nay', thông báo 1 lần,
vòng sau thử lại. Chạy: python -m pytest tests/test_schedule_wait_conflict.py -q"""
import contextlib
import types
from datetime import datetime

import pytest

from web import scheduler as sch
from web.runner import manager


@pytest.fixture
def box(monkeypatch):
    b = {"notes": [], "notify": [], "conflict": True}
    s = sch.Scheduler()

    def note(schedule, text, **fields):
        schedule["last_note"] = text
        schedule.update(fields)
        b["notes"].append((text, fields))

    def create_run(user, task, gid, params, **kw):
        if b["conflict"]:
            raise manager.ContinuousRunConflict("Đang chạy bởi anhnv từ 06/11/2026 07:30 (lượt #800).")
        return {"id": 801}

    monkeypatch.setattr(s, "_note", note)
    monkeypatch.setattr(s, "_notify_owner", lambda *a, **k: b["notify"].append(a[2]))
    monkeypatch.setattr(s, "_duplicate", lambda *a: None)
    monkeypatch.setattr(s, "_run_user", lambda conn, sc: ({"id": 1, "acc": "huylv", "pwd_enc": "x",
                                                            "need_pwd_update": 0}, "huylv"))
    monkeypatch.setattr(sch, "_can_use", lambda *a: True)
    monkeypatch.setattr(sch.db, "connect", lambda: contextlib.nullcontext(None))
    monkeypatch.setattr(sch.db, "audit", lambda *a: None)
    monkeypatch.setattr(manager.run_manager, "create_run", create_run)
    b["s"] = s
    return b


TASK = types.SimpleNamespace(id="xu_ly_mail_ai", name="Xử lý mail", services=("ccs", "ai"), kind="continuous",
                             schedule=types.SimpleNamespace(fixed_params={}))


def sched():
    return {"id": 6, "group_id": 1, "notify_accs": [], "params": {}, "last_note": "", "retry_count": 3, "retry_done": 0}


def test_waits_then_fires_when_manual_run_stops(box):
    sc = sched()
    box["s"].fire(TASK, sc, datetime(2026, 11, 9, 8, 0), reason="đúng giờ hẹn")
    box["s"].fire(TASK, sc, datetime(2026, 11, 9, 8, 0, 30), reason="đúng giờ hẹn")
    assert "last_fire_key" not in sc                       # chưa coi là đã chạy hôm nay
    assert len(box["notify"]) == 1                         # chỉ báo 1 lần
    box["conflict"] = False
    run = box["s"].fire(TASK, sc, datetime(2026, 11, 9, 9, 15), reason="đúng giờ hẹn")
    assert run["id"] == 801 and sc["last_fire_key"] == "2026-11-09"


def test_retry_conflict_keeps_old_behaviour(box):
    sc = sched()
    box["s"].fire(TASK, sc, datetime(2026, 11, 9, 10, 0), retry=True)
    assert sc["last_fire_key"] == "2026-11-09" and box["notify"] == []
