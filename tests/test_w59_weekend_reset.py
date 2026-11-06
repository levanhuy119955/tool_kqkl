"""Work 59 T7/CN/lễ theo lịch đã chốt (06/11): ai được nhận 59 sau từng mốc – dùng cho ngắt đầu ngày + Báo cáo 08:00 T7.
Dữ liệu mô phỏng log 715 (T7 07/11/2026). Chạy: python -m pytest tests/test_w59_weekend_reset.py -q"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from web.tasks.cau_hinh_truc import _w59_open_after  # noqa: E402

PLANS = {
    "m0730": {"start": "07:30", "w59": ["DiepLTd"], "w59_close": []},
    "m0800": {"start": "08:00", "w59": ["VuNTe"], "w59_close": ["DiepLTd"]},
    "m1200": {"start": "12:00", "w59": ["HungNHH"], "w59_close": ["VuNTe"]},
    "m1300": {"start": "13:00", "w59": ["AnhNHv", "VuNTe"], "w59_close": []},
    "m1700": {"start": "17:00", "w59": [], "w59_close": ["AnhNHv", "VuNTe"]},
}


def low(accs):
    return sorted(a.lower() for a in accs)


def test_after_each_milestone():
    assert low(_w59_open_after(PLANS, key="m0730")) == ["diepltd"]
    assert low(_w59_open_after(PLANS, key="m0800")) == ["vunte"]
    assert low(_w59_open_after(PLANS, key="m1300")) == ["anhnhv", "hungnhh", "vunte"]
    assert low(_w59_open_after(PLANS, key="m1700")) == ["hungnhh"]


def test_bao_cao_0800_uses_milestones_already_run():
    # mốc chạy sớm 10 phút: 08:00 thì mốc 08:00 (chạy 07:50) đã chạy -> chỉ VuNTe nhận, không phải acc ca ngày nghỉ
    assert low(_w59_open_after(PLANS, upto="08:00", before=10)) == ["vunte"]
    assert low(_w59_open_after(PLANS, upto="07:45", before=10)) == ["diepltd"]
    assert _w59_open_after(PLANS, upto="07:00", before=10) == []


def test_goi_pm_blocks_open():
    plans = {"m0800": {"start": "08:00", "w59": ["AnhNHv"], "w59_close": [], "goi_pm": ["VuNTe"]}}
    assert _w59_open_after(plans, key="m0800") == []


# ---- Sáng Thứ 2 trả lại (A: đã bỏ khỏi Acc ca ngày -> giữ 0%; B: đã có người đặt % tay -> giữ nguyên) ----
import datetime  # noqa: E402
import types  # noqa: E402
from contextlib import contextmanager  # noqa: E402

import pytest  # noqa: E402


@pytest.fixture
def fake(monkeypatch):
    import playwright.sync_api
    import task_chuyen_viec_59
    import task_xep_lich
    import web.scheduler
    from web.tasks import cau_hinh_truc as duty

    box = {"state": {}, "ccs": {}, "set": []}

    def receiving(page, frame, accs, log, stop, pause, percent="100"):
        if percent is None:
            return {a: box["ccs"].get(a) for a in accs}
        for a in accs:
            box["ccs"][a] = str(percent)
            box["set"].append((a, str(percent)))
        return {a: True for a in accs}

    @contextmanager
    def pw():
        yield None

    page = types.SimpleNamespace(frame_locator=lambda *_: None)
    monkeypatch.setattr(duty, "load_state", lambda gid: box["state"])
    monkeypatch.setattr(duty, "save_state", lambda gid, st: box.__setitem__("state", st))
    monkeypatch.setattr(task_chuyen_viec_59, "enable_receiving", receiving)
    monkeypatch.setattr(task_xep_lich, "open_ccs_session",
                        lambda *a, **k: (types.SimpleNamespace(close=lambda: None), page))
    monkeypatch.setattr(playwright.sync_api, "sync_playwright", pw)
    monkeypatch.setattr(web.scheduler, "is_holiday", lambda gid, d: False)
    return box


def ctx(daily):
    return types.SimpleNamespace(group_id=1, cfg={"daily_day_accs": daily}, log=lambda *a: None,
                                 user_acc="x", user_pwd="y", stop_event=None, pause_event=None)


MON = datetime.date(2026, 11, 9)


def test_restore_normal(fake):
    from web.tasks.cau_hinh_truc import restore_weekday_w59
    fake["state"] = {"w59_weekday": {"accs": {"PhuLV": "100", "AnhNHv": "100"}, "at": "2026-11-07",
                                     "daily": ["PhuLV", "AnhNHv"]},
                     "w59_opened": {"accs": ["AnhNHv"], "days": {"AnhNHv": "2026-11-07"}}}
    fake["ccs"] = {"PhuLV": "0", "AnhNHv": "0"}
    assert restore_weekday_w59(ctx(["PhuLV", "AnhNHv"]), MON) == []
    assert fake["ccs"] == {"PhuLV": "100", "AnhNHv": "100"}
    assert "w59_weekday" not in fake["state"] and "w59_opened" not in fake["state"]


def test_restore_A_removed_from_daily_stays_0(fake):
    from web.tasks.cau_hinh_truc import restore_weekday_w59
    fake["state"] = {"w59_weekday": {"accs": {"PhuLV": "100", "VuNTe": "100"}, "at": "2026-11-07",
                                     "daily": ["PhuLV", "VuNTe"]}}
    fake["ccs"] = {"PhuLV": "0", "VuNTe": "0"}
    assert restore_weekday_w59(ctx(["VuNTe"]), MON) == []
    assert fake["ccs"] == {"PhuLV": "0", "VuNTe": "100"}
    assert "w59_weekday" not in fake["state"]


def test_restore_B_manual_percent_kept(fake):
    from web.tasks.cau_hinh_truc import restore_weekday_w59
    fake["state"] = {"w59_weekday": {"accs": {"HungNHH": "100", "X": "50"}, "at": "2026-11-07", "daily": ["HungNHH"]}}
    fake["ccs"] = {"HungNHH": "30", "X": "0"}
    assert restore_weekday_w59(ctx(["HungNHH"]), MON) == []
    assert fake["ccs"] == {"HungNHH": "30", "X": "50"}          # bật tay (không ở ô) vẫn trả; người đã đặt tay giữ nguyên
    assert "w59_weekday" not in fake["state"]


def test_restore_waits_for_working_day(fake):
    from web.tasks.cau_hinh_truc import restore_weekday_w59
    fake["state"] = {"w59_weekday": {"accs": {"PhuLV": "100"}, "at": "2026-11-07", "daily": ["PhuLV"]}}
    assert restore_weekday_w59(ctx(["PhuLV"]), datetime.date(2026, 11, 8)) == []      # Chủ nhật: chưa trả
    assert fake["set"] == []
