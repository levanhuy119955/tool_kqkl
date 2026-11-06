"""Work 59 T7/CN/lễ: người lịch cho nhận ở mốc đầu ngày vẫn được ghi % ngày thường (log CN 08/11: VuNTe mở 07:50,
hết ca 16:00 bị ngắt 0% -> trước đây Thứ 2 không ai trả). Chạy: python -m pytest tests/test_w59_keep_daily.py -q"""
import datetime
import types

from tests.test_w59_weekend_reset import ctx, fake  # noqa: F401  (fixture CCS / state giả)

PAGE = types.SimpleNamespace(frame_locator=lambda *_: None)
SUN, MON = datetime.date(2026, 11, 8), datetime.date(2026, 11, 9)


def _cfg(c, daily, night=()):
    c.cfg.update({"daily_day_accs": daily, "daily_night_accs": list(night)})
    return c


def test_kept_then_cut_midday_is_restored_monday(fake, monkeypatch):
    from web.tasks import cau_hinh_truc as duty
    monkeypatch.setattr(duty, "_w59_candidates", lambda c: ["VuNTe", "PhuLV", "X"])
    c = _cfg(ctx(["VuNTe", "PhuLV"]), ["VuNTe", "PhuLV"])
    fake["ccs"] = {"VuNTe": "100", "PhuLV": "100", "X": "0"}
    # 07:50 mốc đầu: lịch cho VuNTe nhận -> không ngắt nhưng vẫn ghi %; PhuLV nghỉ -> ngắt + ghi
    assert duty._w59_reset(c, PAGE, SUN, ["VuNTe"], True, "mục 3") == []
    assert fake["ccs"] == {"VuNTe": "100", "PhuLV": "0", "X": "0"}
    assert fake["state"]["w59_weekday"]["accs"] == {"VuNTe": "100", "PhuLV": "100"}
    # 15:50 hết ca giữa ngày -> ngắt VuNTe
    duty._close_w59(c, PAGE, ["VuNTe"], True, "mục 3", keep_daily=False)
    assert fake["ccs"]["VuNTe"] == "0"
    # sáng Thứ 2 -> trả cả hai
    assert duty.restore_weekday_w59(c, MON) == []
    assert fake["ccs"] == {"VuNTe": "100", "PhuLV": "100", "X": "0"}
    assert "w59_weekday" not in fake["state"]


def test_kept_all_day_counts_as_restored_not_manual(fake, monkeypatch):
    from web.tasks import cau_hinh_truc as duty
    monkeypatch.setattr(duty, "_w59_candidates", lambda c: ["AnhLVb"])
    c = _cfg(ctx([]), [])
    fake["ccs"] = {"AnhLVb": "100"}                 # acc ngày thường đang nhận, không phải acc ca ngày
    duty._w59_reset(c, PAGE, SUN, ["AnhLVb"], True, "mục 3")
    duty._open_w59(c, PAGE, ["AnhLVb"], True, "mục 3")       # tool mở -> vào w59_opened
    assert "AnhLVb" in fake["state"]["w59_opened"]["accs"]
    fake["set"].clear()
    assert duty.restore_weekday_w59(c, MON) == []
    assert fake["set"] == []                                        # đang đúng 100% -> không đặt lại
    # bỏ khỏi w59_opened -> Báo cáo đầu ngày không ngắt nhầm người vốn nhận việc ngày thường
    assert "w59_opened" not in fake["state"] and "w59_weekday" not in fake["state"]


def test_night_and_tool_opened_not_recorded(fake, monkeypatch):
    from web.tasks import cau_hinh_truc as duty
    monkeypatch.setattr(duty, "_w59_candidates", lambda c: ["Dem", "Moi"])
    c = _cfg(ctx([]), [], night=["Dem"])
    fake["state"] = {"w59_opened": {"accs": ["Moi"], "days": {"Moi": "2026-11-06"}}}
    fake["ccs"] = {"Dem": "100", "Moi": "100"}
    duty._w59_reset(c, PAGE, SUN, ["Dem", "Moi"], True, "mục 3")
    assert "w59_weekday" not in fake["state"]


def test_saturday_record_not_overwritten_sunday(fake, monkeypatch):
    from web.tasks import cau_hinh_truc as duty
    monkeypatch.setattr(duty, "_w59_candidates", lambda c: ["VuNTe"])
    c = _cfg(ctx(["VuNTe"]), ["VuNTe"])
    fake["state"] = {"w59_weekday": {"accs": {"VuNTe": "60"}, "at": "2026-11-07", "daily": ["VuNTe"]}}
    fake["ccs"] = {"VuNTe": "100"}                  # T7 tool mở 100%
    duty._w59_reset(c, PAGE, SUN, ["VuNTe"], True, "mục 3")
    assert fake["state"]["w59_weekday"]["accs"] == {"VuNTe": "60"}


def test_review_cuts_daily_acc_on_weekend_only(fake, monkeypatch):
    from web.tasks import cau_hinh_truc as duty
    c = _cfg(ctx(["VuNTe"]), ["VuNTe"])
    assert duty._off_day(c, SUN) and not duty._off_day(c, MON)
    fake["ccs"] = {"VuNTe": "100"}
    duty._w59_review(c, SUN, ["VuNTe"], [])
    assert fake["ccs"]["VuNTe"] == "0"              # CN: lịch đã chốt bỏ VuNTe -> ngắt cả acc ca ngày
    fake["ccs"] = {"VuNTe": "100"}
    duty._w59_review(c, MON, ["VuNTe"], [])
    assert fake["ccs"]["VuNTe"] == "100"            # ngày thường: acc ca ngày không ngắt
