# 01/12: Báo cáo đầu ngày hẹn giờ – sau ngày lễ báo cáo bù ngày làm việc trước lễ, không báo cáo ngày lễ
from datetime import date

from web import scheduler
from web.tasks import task_catalog

HOL = {date(2026, 11, 24), date(2027, 2, 5), date(2027, 2, 6), date(2027, 2, 7), date(2027, 2, 8)}


def _patch(monkeypatch):
    monkeypatch.setattr(scheduler, "is_holiday", lambda gid, d: d in HOL)


def test_report_day(monkeypatch):
    _patch(monkeypatch)
    f = scheduler.report_day_before
    assert f(1, date(2026, 11, 25)) == date(2026, 11, 23)     # T4 sau lễ T3 -> T2
    assert f(1, date(2026, 11, 26)) == date(2026, 11, 25)     # ngày thường = hôm qua
    assert f(1, date(2026, 11, 30)) == date(2026, 11, 29)     # T2 -> CN như cũ
    assert f(1, date(2026, 11, 28)) == date(2026, 11, 27)     # T7 -> T6
    assert f(1, date(2027, 2, 9)) == date(2027, 2, 4)         # Tết T6–T2 (qua T7) -> T5 trước Tết


def test_resolve_and_old_keyword(monkeypatch):
    _patch(monkeypatch)
    task = task_catalog()["bao_cao_ngay"]
    assert task.schedule.fixed_params["report_date"] == "yesterday_skip_hol"
    got = scheduler.resolve_params(task, {"report_date": "yesterday_skip_hol"}, date(2026, 11, 25), 1)
    assert got["report_date"] == "2026-11-23"
    # lượt cũ lưu 'yesterday' vẫn hiểu như trước (so trùng)
    assert scheduler.resolve_params(task, {"report_date": "yesterday"}, date(2026, 11, 25), 1)["report_date"] == "2026-11-24"
    # lượt đã lưu ngày cụ thể giữ nguyên
    assert scheduler.resolve_params(task, {"report_date": "2026-11-23"}, date(2026, 11, 25))["report_date"] == "2026-11-23"
