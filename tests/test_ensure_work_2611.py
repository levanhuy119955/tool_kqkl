"""Sửa 26/11: sau Ghi Lại ô đầu, CCS quay ô công việc về '304 Cấp mới Ivan' -> ô sau không thấy NV (AnhLVb Ca 4 24/11).
Chạy: python -m pytest tests/test_ensure_work_2611.py -q  tại thư mục tool_kqkl. Không mở trình duyệt, chỉ dùng đối tượng giả."""
import datetime

import pytest

import task_xep_lich as xl


class FakeSelect:
    def __init__(self, fl):
        self.fl = fl

    def get_attribute(self, _name):
        return self.fl.work

    def select_option(self, value):
        self.fl.work = value
        self.fl.selected.append(value)

    def wait_for(self, timeout=None):
        pass


class FakeFl:
    def __init__(self, work):
        self.work, self.selected = work, []

    def locator(self, _sel):
        return FakeSelect(self)


class FakePage:
    def wait_for_timeout(self, _ms):
        pass


def test_ensure_work_reselects_439():
    fl = FakeFl("304")
    assert xl._ensure_work(FakePage(), fl) is True
    assert fl.work == xl.WORK_ID == "439" and fl.selected == ["439"]


def test_ensure_work_keeps_439():
    fl = FakeFl("439")
    assert xl._ensure_work(FakePage(), fl) is False
    assert fl.selected == []


def test_push_one_reselects_work_and_week(monkeypatch):
    """Cùng tuần với ô trước nhưng công việc đã bị đổi -> chọn lại 439 VÀ chọn lại tuần"""
    weeks = []
    monkeypatch.setattr(xl, "_select_week", lambda page, fl, day: weeks.append(day))

    def stop(_page):            # dừng ngay sau bước chọn tuần (không cần giả cả cửa sổ CCS)
        raise RuntimeError("stop")
    monkeypatch.setattr(xl, "_frame", stop)
    day = datetime.date(2026, 11, 24)
    fl = FakeFl("304")
    ctx = {"page": FakePage(), "fl": fl, "week": xl.week_key(day)}
    with pytest.raises(RuntimeError):
        xl._push_one(ctx, {"date": day, "row": "Ca 4", "dist": "", "accs": ["AnhLVb"]}, print, None)
    assert fl.work == "439"
    assert weeks == [day] and ctx["week"] == xl.week_key(day)


def test_push_one_no_reselect_when_ok(monkeypatch):
    weeks = []
    monkeypatch.setattr(xl, "_select_week", lambda page, fl, day: weeks.append(day))
    monkeypatch.setattr(xl, "_frame", lambda _p: (_ for _ in ()).throw(RuntimeError("stop")))
    day = datetime.date(2026, 11, 24)
    fl = FakeFl("439")
    ctx = {"page": FakePage(), "fl": fl, "week": xl.week_key(day)}
    with pytest.raises(RuntimeError):
        xl._push_one(ctx, {"date": day, "row": "Ca 4", "dist": "", "accs": ["AnhLVb"]}, print, None)
    assert fl.selected == [] and weeks == []
