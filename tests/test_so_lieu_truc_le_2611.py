"""Tab Số liệu trực Lễ (26/11): ĐƯ / XL theo người + tự lấy số liệu sau lễ.
Chạy: python -m pytest tests/test_so_lieu_truc_le_2611.py -q  tại thư mục tool_kqkl. Không đụng MySQL / CCS thật."""
import datetime

import task_xep_lich as xl


def test_chan_ext():
    assert xl.chan_ext("SIP/1234-0000abcd") == "1234"
    assert xl.chan_ext("PJSIP/2201-00000012") == "2201"
    assert xl.chan_ext("Local/1234@from-queue-00001;1") == "1234"
    assert xl.chan_ext("") == "" and xl.chan_ext(None) == ""
    assert xl.chan_ext("DAHDI/i1/0912345678-1") == ""       # trung kế, không phải máy lẻ


class FakeCur:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, sql, args):
        self.sql = sql

    def fetchall(self):
        out, self.rows = self.rows, []          # chỉ nhánh đầu có dữ liệu
        return out


def test_count_branches_per_ext():
    t = datetime.datetime(2026, 11, 24, 9, 5)
    rows = [{"calldate": t, "dcontext": "ext-queues", "dstchannel": "SIP/1234-01", "dst": "6801"},
            {"calldate": t, "dcontext": "ext-queues", "dstchannel": "SIP/1234-02", "dst": "6801"},
            {"calldate": t, "dcontext": "ext-queues", "dstchannel": "Local/2201@from-queue-1;1", "dst": "6801"}]
    import task_thong_ke_thu7 as t7
    br, hourly, per_ext = xl._count_branches(FakeCur(rows), t7.BRANCH_SQL, t, t)
    assert per_ext == {"1234": 2, "2201": 1}
    assert sum(b["du"] for b in br.values()) == 3 and hourly["9"]["du"] == 3


def test_build_period_people(monkeypatch):
    monkeypatch.setattr(xl, "_sml_map", lambda: {"huylv": "1234", "p2acc": "2201"})
    cfg = {"staff": [{"acc": "HuyLV"}], "shifts": []}
    iso = "2026-11-24"
    calls = {iso: {"branches": {}, "hourly": {}, "queues": "6801, 6803", "du_ext": {"1234": 5, "2201": 2, "9999": 1}}}
    monkeypatch.setattr(xl, "holiday_day_staff", lambda *a: {"nghe": ["HuyLV"], "goi": [], "khac": []})
    p = xl.build_holiday_period(cfg, "Lễ", [{"date": iso, "lunar": ""}], {}, {}, calls, {iso: 10}, "test",
                                xl_by={iso: {"VuNTe": 7}})
    rec = p["days"][0]
    assert rec["du_by"] == {"HuyLV": 5, "p2acc": 2, "SML 9999": 1}
    assert rec["xl_by"] == {"VuNTe": 7}
    # gọi kiểu cũ (desktop, không có xl_by / du_ext) vẫn chạy
    calls[iso].pop("du_ext")
    p = xl.build_holiday_period(cfg, "Lễ", [{"date": iso, "lunar": ""}], {}, {}, calls, {iso: 10}, "test")
    assert p["days"][0]["du_by"] == {} and p["days"][0]["xl_by"] == {}


def test_holiday_stats_due(monkeypatch):
    conf = {xl.HOLSTATS_AUTO_KEY: True}
    plan = {"title": "Lễ 24/11", "days": [{"date": "2026-11-24"}]}
    stats = {}
    monkeypatch.setattr(xl, "read_config", lambda: conf)
    monkeypatch.setattr(xl, "load_holiday_plan", lambda: plan)
    monkeypatch.setattr(xl, "load_holiday_stats", lambda: stats)
    monkeypatch.setattr(xl, "load_holiday_finalized", lambda p: ({}, "", {}))
    d25 = datetime.date(2026, 11, 25)
    assert xl.holiday_stats_due(d25) == "Lễ 24/11"
    assert xl.holiday_stats_due(datetime.date(2026, 11, 24)) == ""        # đang trong đợt
    stats["2026-11-24_2026-11-24"] = {}
    assert xl.holiday_stats_due(d25) == ""                                  # đã có số liệu
    stats.clear()
    conf[xl.HOLSTATS_AUTO_KEY] = False
    assert xl.holiday_stats_due(d25) == ""                                  # đang Tắt
    conf[xl.HOLSTATS_AUTO_KEY] = True
    monkeypatch.setattr(xl, "load_holiday_finalized", lambda p: None)
    assert xl.holiday_stats_due(d25) == ""                                  # chưa chốt


def test_public_periods(monkeypatch):
    """Trang /lich-truc/<nhóm>/so-lieu-truc-le: đọc số liệu đã lưu, phân loại lễ, đổi tên nhánh -> đầu số"""
    from web import common_config, config_store, server

    br = {"total": 10, "cdu": 1, "nhay": 1, "du": 8, "unknown": 0}
    stats = {
        "a": {"title": "Quốc khánh 2/9/2025 · 01/09 - 02/09/2025", "name": "Quốc khánh 2/9/2025",
              "days": [{"date": "2025-09-02", "branches": {"Nhánh 2": br, "Nhánh 1": br}, "hourly": {"9": br},
                        "nghe": ["HuyLV"], "goi": [], "xl": 5}]},
        "b": {"title": "Ngày văn hóa 24/11/2026", "days": [{"date": "2026-11-24", "branches": {"Nhánh 2": br},
                                                         "nghe": [], "goi": ["VuNTe"], "xl": None,
                                                         "du_by": {"HuyLV": 8}, "xl_by": {"VuNTe": 3}}]},
        "rong": {"title": "x", "days": []},
    }
    monkeypatch.setattr(config_store, "_entry", lambda *a: {"data": {"roster_holiday_stats": stats}})
    monkeypatch.setattr(common_config, "load", lambda g: {"staff": [{"acc": "HuyLV", "name": "Lê Văn Huy"}], "rate": {"threshold": 96}})
    periods, names, threshold = server._hol_public_periods(1)
    assert [p["id"] for p in periods] == ["b", "a"]                   # mới nhất trước, đợt rỗng bỏ
    assert periods[1]["kind"] == "Quốc khánh 2/9" and periods[0]["kind"] == "Lễ khác"
    assert periods[1]["year"] == 2025 and set(periods[1]["days"][0]["br"]) == {"19001854", "1900545414"}
    assert periods[0]["days"][0]["du_by"] == {"HuyLV": 8} and periods[1]["days"][0]["du_by"] is None
    assert names == {"huylv": "Lê Văn Huy"} and threshold == 96
    assert server._hol_kind({"title": "Tết Nguyên đán 2026 · 14/02 - 22/02/2026"}) == "Tết Nguyên đán"
    assert server._hol_kind({"name": "Tết Dương lịch 2027"}) == "Tết Dương lịch"
