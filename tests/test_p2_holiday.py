"""Ngày lễ: SML Phòng 2 đang trực theo lịch CCS lúc mốc -> hàng đợi tràn (anh HuyLV 18/11)"""
import duty_auto

STAFF = [{"acc": "AnhLVb", "dept": "p1", "sml": "3001"},
         {"acc": "ThuyTTx", "dept": "p2", "sml": "3101"},
         {"acc": "DuongPS", "dept": "p2", "sml": "3102"}]
CCS = [{"label": "Ca 3", "start": "08:00", "end": "17:00", "accs": ["ThuyTTx", "AnhLVb", "LaNguoiLa"]},
       {"label": "Ca 4", "start": "12:00", "end": "21:00", "accs": ["DuongPS"]}]


def test_p2_on_duty_by_time():
    assert duty_auto.p2_on_duty(CCS, "08:00", STAFF) == ["ThuyTTx"]
    assert duty_auto.p2_on_duty(CCS, "12:00", STAFF) == ["ThuyTTx", "DuongPS"]
    assert duty_auto.p2_on_duty(CCS, "17:00", STAFF) == ["DuongPS"]     # Ca 3 hết đúng 17:00
    assert duty_auto.p2_on_duty(CCS, "21:00", STAFF) == []
    assert duty_auto.p2_on_duty([], "08:00", STAFF) == []


def test_weekly_on_holidays():
    import task_xep_lich as xl
    cfg = {"shifts": [{"id": "sat_am", "name": "Sáng T7", "days": "sat"},
                      {"id": "le_ca3", "name": "Ca 3 lễ", "days": "hol"}]}
    cells = {("2026-11-21", "sat_am"): ["AnhLVb"], ("2026-11-21", "le_ca3"): ["TaoDV"],
             ("2026-11-28", "sat_am"): ["LongLQc"], ("2026-11-21", "x"): ["Ai"]}
    out = xl.weekly_on_holidays(cfg, cells, holidays=["21/11"])
    assert len(out) == 1 and "Sáng T7: AnhLVb" in out[0]
    assert xl.weekly_on_holidays(cfg, {("2026-11-21", "sat_am"): []}, holidays=["21/11"]) == []


def test_gan_thu_latest_per_day():
    import task_gan_thu as g
    e = [{"at": "2026-11-17T10:00", "mail_id": "A", "result": "error"},
         {"at": "2026-11-18T10:00", "mail_id": "A", "result": "error"},
         {"at": "2026-11-18T10:15", "mail_id": "B", "result": "spam"},
         {"at": "2026-11-18T10:30", "mail_id": "A", "result": "assigned"}]
    out = g.latest_per_day(e)
    assert [(x["at"][:10], x["mail_id"], x["result"]) for x in out] == [
        ("2026-11-17", "A", "error"), ("2026-11-18", "B", "spam"), ("2026-11-18", "A", "assigned")]


def test_holiday_ca4_evening_kind_still_day_shift():
    """Ca 4 lễ 12h-21h bị đặt loại 'Tối' vẫn phải có mốc 12h + 17h (log chạy thử 18/11 thiếu 2 mốc)"""
    import datetime
    cfg = {"shifts": [
        {"id": "le_ca3", "name": "Ngày lễ - Ca 3 (8h-17h)", "kind": "other", "days": "hol", "ccs_row": "Ca 3 (8h - 17h00)"},
        {"id": "le_ca4", "name": "Ngày lễ - Ca 4 (12h-21h)", "kind": "evening", "days": "hol",
         "ccs_row": "Ca 4 (Từ thứ 2 - 6: 12h - 21h00)"}]}
    iso = "2026-11-24"
    cells = {(iso, "le_ca3"): ["DungNgTP", "VuNTe"], (iso, "le_ca4"): ["AnhLVb"]}
    work = {("dungngtp", iso, "le_ca3"): {"primary": "nghe", "extras": []},
            ("vunte", iso, "le_ca3"): {"primary": "goi", "extras": []},
            ("anhlvb", iso, "le_ca4"): {"primary": "nghe", "extras": []}}
    staff = [{"acc": a, "dept": "p1", "sml": str(i)} for i, a in enumerate(["DungNgTP", "VuNTe", "AnhLVb"])]
    plan = duty_auto.session_plan(cfg, cells, work, datetime.date(2026, 11, 24), staff)
    assert sorted(plan) == ["m0800", "m1200", "m1700"]
    assert "AnhLVb" in plan["m1200"]["nghe"]
    assert plan["m1700"]["lone"] and plan["m1700"]["w59"] == ["AnhLVb"] and plan["m1700"]["w59_close"] == ["VuNTe"]
