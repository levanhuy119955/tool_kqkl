"""Rà soát tổng đài bắt đầu từ giờ mở (log 11/11: ngày thường chỉ rà từ 12:50, bỏ trống ca sớm 07:30).
Chạy: python -m pytest tests/test_check_from_open.py -q  tại thư mục tool_kqkl. Chỉ dữ liệu giả."""
import datetime

from web.tasks.cau_hinh_truc import _build_checks

P = {"normal_rows": {"1": {"wday_start": "mon", "wday_finish": "fri", "hour_start": "7", "minute_start": "30",
                           "hour_finish": "20", "minute_finish": "59"},
                     "2": {"wday_start": "sat", "wday_finish": "sat", "hour_start": "7", "minute_start": "30",
                           "hour_finish": "19", "minute_finish": "59"}}}


def times(events, day):
    return [c["time"] for c in _build_checks(60, P, day, events)]


def test_weekday_starts_at_open():
    ev = [{"id": "ca:x", "time": "11:50"}, {"id": "ca59", "time": "16:45"}]
    t = times(ev, datetime.date(2026, 11, 11))
    assert t[0] == "07:30" and "08:30" in t and "11:30" in t and t[-1] == "20:30"


def test_weekend_session_before_open_keeps_old_rule():
    ev = [{"id": "ss:sang", "time": "07:00"}]
    assert times(ev, datetime.date(2026, 11, 14))[0] == "08:00"


def test_no_work_day():
    assert times([], datetime.date(2026, 11, 11))[0] == "07:30"


# ---------- Ca sớm (11/11): ca bắt đầu từ giờ mở tổng đài tới trước 08:00 ----------
from web.tasks.cau_hinh_truc import _early_rows, _early_targets  # noqa: E402

PQ = {**P, "queues": ["6801", "6803"], "p2_queues": [{"q": "6805", "add": False}, {"q": "6901", "add": True}]}
CCS = [{"label": "Ca 1 (24h - 5h)", "start": "00:00", "end": "05:00", "accs": ["A"]},
       {"label": "Ca 2 (5h - 8h)", "start": "05:00", "end": "08:00", "accs": ["TungNVe"]},
       {"label": "Ca 3 Plus (7h30 - 16h30)", "start": "07:30", "end": "16:30", "accs": ["ThuyTRT", "TanTN", "X"]},
       {"label": "Ca trực 9h30 - 18h30", "start": "09:30", "end": "18:30", "accs": ["QuynhTTNb"]}]
STAFF = [{"acc": "ThuyTRT", "sml": "3950", "dept": "p1"}, {"acc": "TanTN", "sml": "2935", "dept": "p2"}]


def test_early_rows_only_from_open_to_0800():
    assert [r["label"] for r in _early_rows(PQ, CCS, datetime.date(2026, 11, 11))] == ["Ca 3 Plus (7h30 - 16h30)"]


def test_early_targets_p1_p2():
    targets, notes = _early_targets(PQ, ["ThuyTRT", "TanTN", "X"], STAFF)
    assert targets == {"3950": ["6801", "6803", "6901"], "2935": ["6803"]}
    assert any(n.startswith("X:") for n in notes)


def test_checks_keep_0730_with_early_events():
    ev = [{"id": "early", "time": "07:00"}, {"id": "early_end", "time": "08:00"}, {"id": "ca:x", "time": "11:50"}]
    t = times(ev, datetime.date(2026, 11, 11))
    assert t[0] == "07:30" and "08:00" not in t
