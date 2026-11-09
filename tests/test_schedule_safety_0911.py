"""09/11 đợt 2: lượt chờ OTP nhả khóa Work 59 / tổng đài; sai mật khẩu tài khoản phụ không khóa người chạy; lịch Cấu hình trực
không tự dừng vì cờ 'đăng nhập lại' (chỉ dừng khi lượt gần nhất báo sai mật khẩu); lượt chạy tay của task liên tục tắt theo
giờ tắt; 'Chuẩn bị khởi động lại' chặn tạo lượt. Chạy: python -m pytest tests/test_schedule_safety_0911.py -q"""
import contextlib
import json
import types
from datetime import datetime

from web import scheduler as sch
from web.runner import manager, worker
from web.tasks import task_catalog

CAT = task_catalog()


def run(rid, task, user=1, group=1, waiting=None):
    return {"id": rid, "task_id": task, "user_id": user, "group_id": group, "created_at": "2026-11-07T01:00:00",
            "params_json": json.dumps({}), "waiting_prompt_id": waiting}


def test_run_waiting_for_otp_releases_work59():
    active = [run(1, "bao_cao_ngay", user=2, waiting=77)]               # Báo cáo đang chờ OTP Vala
    assert [r["id"] for r in manager.pick_runs([run(2, "cau_hinh_truc", user=1)], active, CAT, 6)] == [2]
    active[0]["waiting_prompt_id"] = None                                 # chưa tới bước OTP -> vẫn chặn
    assert manager.pick_runs([run(2, "cau_hinh_truc", user=1)], active, CAT, 6) == []


def test_secondary_account_error_does_not_flag_runner():
    cfg = {"mai_ccs_user": "AI_XL_Mail"}
    assert worker._other_account("Tên đăng nhập hoặc mật khẩu không đúng (AI_XL_Mail)", cfg, "huylv") == "AI_XL_Mail"
    assert worker._other_account("Tên đăng nhập hoặc mật khẩu không đúng", cfg, "huylv") == ""
    assert worker._other_account("mật khẩu không đúng huylv", {"mai_ccs_user": "huylv"}, "huylv") == ""


# ------------------------------------------------------------------ lịch không dừng vì cờ 'đăng nhập lại'
def _fire_box(monkeypatch, bad_pwd_last):
    box = {"paused": [], "runs": []}
    s = sch.Scheduler()
    monkeypatch.setattr(s, "_note", lambda schedule, text, **f: schedule.update(last_note=text, **f))
    monkeypatch.setattr(s, "_notify_owner", lambda *a, **k: None)
    monkeypatch.setattr(s, "_pause", lambda task, schedule, reason: box["paused"].append(reason))
    monkeypatch.setattr(s, "_duplicate", lambda *a: None)
    monkeypatch.setattr(s, "_run_user", lambda conn, sc: ({"id": 1, "acc": "huylv", "pwd_enc": "x",
                                                            "need_pwd_update": 1}, "huylv"))
    monkeypatch.setattr(sch, "_can_use", lambda *a: True)
    monkeypatch.setattr(sch, "_last_run_bad_pwd", lambda conn, sid: bad_pwd_last)
    monkeypatch.setattr(sch.db, "connect", lambda: contextlib.nullcontext(None))
    monkeypatch.setattr(sch.db, "audit", lambda *a: None)
    monkeypatch.setattr(manager.run_manager, "create_run", lambda *a, **k: box["runs"].append(1) or {"id": 900})
    return s, box


def _task(keep):
    return types.SimpleNamespace(id="cau_hinh_truc", name="Cấu hình trực", services=("ccs", "pbx", "vala"),
                                 kind="report", schedule=types.SimpleNamespace(fixed_params={}, keep_on_reverify=keep))


def _sc():
    return {"id": 4, "group_id": 1, "notify_accs": [], "params": {}, "last_note": "", "retry_count": 2, "retry_done": 0}


def test_duty_schedule_keeps_running_on_reverify_flag(monkeypatch):
    s, box = _fire_box(monkeypatch, bad_pwd_last=False)
    assert s.fire(_task(True), _sc(), datetime(2026, 11, 7, 7, 20), event=True)["id"] == 900
    assert box["paused"] == []


def test_duty_schedule_pauses_when_last_run_confirmed_bad_password(monkeypatch):
    s, box = _fire_box(monkeypatch, bad_pwd_last=True)
    assert s.fire(_task(True), _sc(), datetime(2026, 11, 7, 7, 20), event=True) is None and box["paused"]


def test_other_schedules_still_pause(monkeypatch):
    s, box = _fire_box(monkeypatch, bad_pwd_last=False)
    assert s.fire(_task(False), _sc(), datetime(2026, 11, 7, 8, 0)) is None and box["paused"]


# ------------------------------------------------------------------ giờ tắt cho cả lượt chạy tay
def test_manual_continuous_run_stopped_at_stop_time(monkeypatch):
    rows = [{"id": 787, "created_at": "2026-11-06T09:56:45+00:00"},      # chạy tay 16:56 T6 -> tắt
            {"id": 900, "created_at": "2026-11-06T11:00:00+00:00"}]      # bật tay 18:00 (sau giờ tắt) -> để chạy
    stopped = []
    conn = types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(fetchall=lambda: rows))
    monkeypatch.setattr(sch.db, "connect", lambda: contextlib.nullcontext(conn))
    monkeypatch.setattr(manager.run_manager, "control", lambda rid, action: stopped.append(rid))
    s = sch.Scheduler()
    monkeypatch.setattr(s, "_note", lambda *a, **k: None)
    task = types.SimpleNamespace(id="xu_ly_mail_ai")
    s._stop_overtime(task, {"group_id": 1, "stop_time": "17:30"}, datetime(2026, 11, 6, 17, 30))
    assert stopped == [787]                                              # máy server giờ VN (+7)


def test_maintenance_blocks_new_runs(monkeypatch):
    s = sch.Scheduler()
    handled = []
    monkeypatch.setattr(manager, "maintenance_since", lambda: "08:00 09/11")
    monkeypatch.setattr(s, "_heartbeat", lambda now=None: now)
    monkeypatch.setattr(s, "_handle", lambda *a: handled.append(a))
    s.tick(datetime(2026, 11, 9, 8, 5))
    assert handled == []
