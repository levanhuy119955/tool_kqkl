"""09/11 xếp hàng lượt chạy: ưu tiên (cấu hình trực -> báo cáo đầu ngày -> rà soát -> còn lại), khóa tài nguyên theo nhóm
(Work 59 / tổng đài, kể cả khác người chạy), giữ 1 chỗ cho lượt ưu tiên; bộ hẹn giờ gộp mốc rà soát bị lỡ và không chạy
lại lượt đã gửi Vala. Chạy: python -m pytest tests/test_run_priority_locks.py -q"""
import contextlib
import json
import types
from datetime import datetime

from web import scheduler as sch
from web.runner import manager
from web.tasks import task_catalog

CAT = task_catalog()


def run(rid, task, user=1, group=1, created="2026-11-09T01:12:21", **params):
    return {"id": rid, "task_id": task, "user_id": user, "group_id": group, "created_at": created,
            "params_json": json.dumps(params)}


def ids(rows):
    return [r["id"] for r in rows]


def test_plan_runs_before_daily_report_even_if_created_later():
    # lượt 824 (Báo cáo) tạo trước 825 (Lập kế hoạch) cùng 1 giây: Lập kế hoạch chạy, Báo cáo chờ (cùng Work 59)
    queued = [run(824, "bao_cao_ngay"), run(825, "cau_hinh_truc", created="2026-11-09T01:12:22")]
    assert ids(manager.pick_runs(queued, [], CAT, 6)) == [825]


def test_work59_lock_holds_across_different_users():
    active = [run(1, "cau_hinh_truc", user=1)]
    assert manager.pick_runs([run(2, "bao_cao_ngay", user=2)], active, CAT, 6) == []
    # nhóm khác thì không chặn
    assert ids(manager.pick_runs([run(3, "bao_cao_ngay", user=2, group=2)], active, CAT, 6)) == [3]


def test_two_duty_runs_never_parallel():
    assert manager.pick_runs([run(2, "cau_hinh_truc", user=2)], [run(1, "cau_hinh_truc", user=1)], CAT, 6) == []


def test_unrelated_task_runs_alongside():
    active = [run(1, "cau_hinh_truc", user=1)]
    assert ids(manager.pick_runs([run(2, "xu_ly_mail_ai", user=1)], active, CAT, 6)) == [2]


def test_quiet_review_after_daily_report():
    queued = [run(1, "cau_hinh_truc", user=1, _quiet=True), run(2, "bao_cao_ngay", user=2, created="2026-11-09T01:20:00")]
    assert ids(manager.pick_runs(queued, [], CAT, 6)) == [2]          # rà soát (cùng Work 59) chờ Báo cáo


def test_low_priority_keeps_last_slot_free():
    queued = [run(1, "xu_ly_mail_ai", user=1), run(2, "gan_thu_chua_xac_dinh", user=2)]
    assert ids(manager.pick_runs(queued, [], CAT, 1)) == []            # còn 1 chỗ: để dành mốc trực / báo cáo
    assert ids(manager.pick_runs(queued + [run(3, "cau_hinh_truc")], [], CAT, 1)) == [3]


def test_blocked_high_priority_reserves_its_lock():
    # lượt trực #2 chờ lượt trực #1 (tổng đài); Báo cáo #3 (Work 59) không được chen lên trước #2
    active = [run(1, "cau_hinh_truc", user=1)]
    queued = [run(2, "cau_hinh_truc", user=1), run(3, "bao_cao_ngay", user=2)]
    assert manager.pick_runs(queued, active, CAT, 6) == []


# ------------------------------------------------------------------ bộ hẹn giờ
def _sched_box(monkeypatch, events, fired=None):
    box = {"fired": [], "state": dict(fired or {})}
    s = sch.Scheduler()
    monkeypatch.setattr(s, "_event_state", lambda schedule, day, value=None: box["state"] if value is None
                        else box["state"].update(value) or value)
    monkeypatch.setattr(s, "_main_unsettled", lambda *a: False)
    monkeypatch.setattr(s, "_active_run_id", lambda *a: None)
    monkeypatch.setattr(s, "fire", lambda task, schedule, now, reason="", **k: box["fired"].append(reason) or {"id": 9})
    task = types.SimpleNamespace(id="cau_hinh_truc", schedule=types.SimpleNamespace(
        planner=lambda gid, day: events, skip_if_running=False))
    return s, task, box


def ev(eid, t):
    return {"id": eid, "time": t, "label": eid, "params": {}}


def test_missed_review_checks_are_merged_but_config_steps_all_run(monkeypatch):
    # server bật lại 09:00 Thứ 7: 2 mốc cấu hình đều chạy (theo thứ tự), 2 mốc rà soát lỡ -> chỉ chạy mốc mới nhất
    events = [ev("ss:m0730", "07:20"), ev("ss:m0800", "07:50"), ev("chk:08:20", "08:20"), ev("chk:08:50", "08:50"),
              ev("chk:10:20", "10:20")]
    s, task, box = _sched_box(monkeypatch, events)
    s._handle_events(task, {"id": 4, "group_id": 1, "retry_count": 3, "retry_minutes": 5}, datetime(2026, 11, 7, 9, 0))
    assert box["fired"] == ["mốc 07:20 – ss:m0730", "mốc 07:50 – ss:m0800", "mốc 08:50 – chk:08:50"]
    assert "gộp vào mốc 08:50" in box["state"]["chk:08:20"]["skipped"]
    assert "chk:10:20" not in box["state"]                         # chưa tới giờ


def test_no_retry_when_failed_run_already_sent_vala(monkeypatch):
    s, task, box = _sched_box(monkeypatch, [ev("chk:08:20", "08:20")],
                              fired={"chk:08:20": {"run": 532, "attempts": 1}})
    failed = {"id": 532, "status": "failed", "ended_at": "2026-11-03T01:00:00+00:00"}
    monkeypatch.setattr(manager.run_manager, "get_run", lambda rid: failed)
    monkeypatch.setattr(manager.run_manager, "log_tail",
                        lambda rid, limit=0: [{"text": "[VALA] [+] Đã gửi báo cáo cho HuyLV."}])
    s._handle_events(task, {"id": 4, "group_id": 1, "retry_count": 3, "retry_minutes": 5}, datetime(2026, 11, 3, 12, 0))
    assert box["fired"] == [] and "đã gửi Vala" in box["state"]["chk:08:20"]["skipped"]


def test_tick_creates_runs_in_priority_order(monkeypatch):
    rows = [{"id": 2, "task_id": "bao_cao_ngay"}, {"id": 5, "task_id": "gan_thu_chua_xac_dinh"},
            {"id": 4, "task_id": "cau_hinh_truc"}]
    seen = []
    s = sch.Scheduler()
    conn = types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(fetchall=lambda: rows))
    monkeypatch.setattr(sch.db, "connect", lambda: contextlib.nullcontext(conn))
    monkeypatch.setattr(s, "_heartbeat", lambda now=None: now)
    monkeypatch.setattr(manager, "maintenance_since", lambda: "")
    monkeypatch.setattr(sch, "_row_to_dict", lambda r: dict(r))
    monkeypatch.setattr(s, "_handle", lambda task, schedule, now: seen.append(schedule["task_id"]))
    s.tick(datetime(2026, 11, 9, 8, 12))
    assert seen == ["cau_hinh_truc", "bao_cao_ngay", "gan_thu_chua_xac_dinh"]
