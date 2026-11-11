"""Đợt 3 – Rà soát không đăng nhập CCS nhiều lần chỉ để đọc lại cùng lịch trực.
Chạy: python -m pytest tests/test_dot3_rasoat_1_phien.py -q   (không mở trình duyệt / CCS – đọc lịch CCS được thay giả)."""
import datetime
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import task_kiem_tra_tldu  # noqa: E402
from web.tasks import cau_hinh_truc as duty  # noqa: E402

DAY = datetime.date(2026, 11, 14)


def _setup(monkeypatch):
    calls = []

    def fetch(day, user, pwd, log, stop):
        calls.append(day)
        return [{"label": "Ca 4", "start": "12:00", "end": "20:00", "accs": ["LongLQc"]}]

    monkeypatch.setattr(task_kiem_tra_tldu, "fetch_ccs_roster", fetch)
    monkeypatch.setattr(duty, "_staff", lambda ctx: [])
    ctx = types.SimpleNamespace(user_acc="u", user_pwd="p", log=lambda *a: None, stop_event=None)
    return ctx, calls


def test_same_day_read_once_per_run(monkeypatch):
    ctx, calls = _setup(monkeypatch)
    first = duty._ccs_roster(ctx, DAY)
    first[0]["accs"].append("SuaTrongBoNho")          # người gọi sửa danh sách trả về không làm bẩn bản nhớ
    second = duty._ccs_roster(ctx, DAY)
    assert calls == [DAY]                               # trước 11/11: mỗi lần gọi = 1 lần mở Chrome + đăng nhập CCS
    assert second[0]["accs"] == ["LongLQc"]


def test_other_day_and_after_ccs_write_read_again(monkeypatch):
    ctx, calls = _setup(monkeypatch)
    duty._ccs_roster(ctx, DAY)
    duty._ccs_roster(ctx, DAY + datetime.timedelta(days=1))
    duty._ccs_roster_changed(ctx)                       # tool vừa ghi lịch lên CCS
    duty._ccs_roster(ctx, DAY)
    assert calls == [DAY, DAY + datetime.timedelta(days=1), DAY]


def test_new_run_reads_fresh(monkeypatch):
    ctx, calls = _setup(monkeypatch)
    duty._ccs_roster(ctx, DAY)
    ctx2 = types.SimpleNamespace(user_acc="u", user_pwd="p", log=lambda *a: None, stop_event=None)
    duty._ccs_roster(ctx2, DAY)                         # lượt khác (ctx khác) không dùng bản nhớ của lượt trước
    assert calls == [DAY, DAY]
