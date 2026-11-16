"""Giữ phiên đăng nhập CCS / Vala: trạng thái phiên, giờ báo, mốc lịch, file cookie (không mở Chrome / CCS / Vala)."""
import datetime
import json

from web.tasks import giu_phien as gp

T0 = datetime.datetime(2026, 11, 16, 8, 0)


def h(n):
    return T0 + datetime.timedelta(hours=n)


def test_alive_then_dead_reports_lifetime_once():
    st = {}
    assert gp.update_status(st, "HuyLV", "ccs", True, h(0)) is None
    assert gp.update_status(st, "HuyLV", "ccs", True, h(2)) is None
    msg = gp.update_status(st, "HuyLV", "ccs", False, h(4))
    assert "đã hết" in msg and "2.0–4.0" in msg
    assert st["HuyLV"]["ccs"]["lifetimes_h"] == ["2.0–4.0"]
    assert gp.update_status(st, "HuyLV", "ccs", False, h(6)) is None        # chỉ báo 1 lần
    assert gp.update_status(st, "HuyLV", "ccs", True, h(8)) is None         # đăng nhập lại -> đếm lại từ đầu
    assert st["HuyLV"]["ccs"]["first_ok"] == h(8).isoformat() and st["HuyLV"]["ccs"]["notified"] is False


def test_never_alive():
    st = {}
    assert "chưa từng" in gp.update_status(st, "A", "vala", False, h(0))


def test_work_hours():
    assert gp.in_work_hours(datetime.datetime(2026, 11, 20, 16, 0))          # thứ 6 16:00
    assert not gp.in_work_hours(datetime.datetime(2026, 11, 20, 18, 0))
    assert not gp.in_work_hours(datetime.datetime(2026, 11, 22, 10, 0))      # chủ nhật


def test_planner_every_two_hours_future_day():
    marks = gp.planner(1, datetime.date.today() + datetime.timedelta(days=1))
    assert [m["time"] for m in marks] == [f"{x:02d}:00" for x in range(2, 24, 2)]
    assert all(m["params"]["mode"] == gp.MODE_ALL for m in marks)


def test_cookie_file_roundtrip(tmp_path):
    import ccs_common

    path = tmp_path / "acc" / "ccs_cookies.json"
    ccs_common.write_cookie_file(str(path), [{"name": "a", "value": "1", "domain": "ccs3.bkav.com", "path": "/"},
                                             {"name": "x", "value": "2", "domain": "google.com", "path": "/"}])
    assert [c["name"] for c in ccs_common.read_cookie_file(path)] == ["a"]       # chỉ giữ cookie *.bkav.com
    path.write_text("hỏng", encoding="utf-8")
    assert ccs_common.read_cookie_file(path) == []
    assert ccs_common.read_cookie_file(tmp_path / "khong_co.json") == []
    json.dumps(gp.KINDS)


def test_overview_states(tmp_path):
    import json
    from web.tasks import giu_phien
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "ccs_cookies.json").write_text("[]", encoding="utf-8")
    (tmp_path / "b").mkdir()                       # không có cookie -> không hiện
    (tmp_path / giu_phien.STATUS_FILE).write_text(json.dumps(
        {"a": {"vala": {"alive": False, "dead_at": "2026-11-16T02:00:00", "lifetimes_h": ["5.0-7.0"]}}}), encoding="utf-8")
    rows = giu_phien.overview(tmp_path)
    assert [r["acc"] for r in rows] == ["a"]
    assert rows[0]["ccs"]["state"] == "unchecked"
    assert rows[0]["vala"]["state"] == "dead" and rows[0]["vala"]["dead_at"] == "2026-11-16 02:00"
    assert giu_phien.overview(tmp_path / "missing") == []
