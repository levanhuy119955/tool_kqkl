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


# (ngày, loại đang đặt 05/11, tên ca, dòng ca CCS, nhập CCS) – cấu hình thật của nhóm
REAL_SHIFTS = [
    ("sat", "am", "Thứ 7 hành chính sáng (8h-12h)", "AC (Thứ 7: 7h30-11h30)", False),
    ("sat", "early", "Trực sớm Thứ 7 (7h30-11h30)", "AC (Thứ 7: 7h30-11h30)", True),
    ("sat", "pm", "Chiều Thứ 7 (13h-17h)", "Ca trực 13h - 17h", True),
    ("sat", "ca4", "Ca 4 Thứ 7 (12h-20h)", "Ca 4 (Thứ 7, CN: 12h - 20h)", True),
    ("sun", "ca4", "Chủ nhật 12h-20h", "Ca 4 (Thứ 7, CN: 12h - 20h)", True),
    ("sun", "evening", "Chủ nhật tối (20h-24h)", "Ca 5 (Thứ 7, CN: 20h00 - 24h)", True),
    ("wd", "early", "Trực sớm Thứ 2-6 (Ca 3 Plus)", "Ca 3 Plus (7h30 - 16h30)", True),
    ("wd", "ca4", "Ca 4 Thứ 2-6 (12h-21h)", "Ca 4 (Từ thứ 2 - 6: 12h - 21h00)", True),
    ("wd", "other", "Ca trực 9h30-18h30", "Ca trực 9h30 - 18h30", True),
    ("wd", "evening", "Ca 5 Thứ 2-6 (21h-24h)", "Ca 5 (Từ thứ 2 - 6: 21h00 - 24h)", True),
    ("wd", "evening", "Ca 6 (16h-24h)", "Ca 6 (Từ thứ 2 - CN: 16h00 - 24h00)", True),
    ("sun", "other", "Trực kỹ thuật (CN: 08h - 16h)", "Trực kỹ thuật (CN: 08h - 16h)", True),
    ("wd", "other", "Ca 3 (8h - 17h00)", "Ca 3 (8h - 17h00)", True),
    ("hol", "other", "Ngày lễ - Ca 3 (8h-17h)", "Ca 3 (8h - 17h00)", True),
    ("hol", "ca4", "Ngày lễ - Ca 4 (12h-21h)", "Ca 4 (Từ thứ 2 - 6: 12h - 21h00)", True),   # đang đặt Tối -> Ca 4
    ("sat", "evening", "Ca 5 (Thứ 7, CN: 20h00 - 24h)", "Ca 5 (Thứ 7, CN: 20h00 - 24h)", True),
]


def test_kind_from_hours_matches_real_config():
    import task_xep_lich as xl
    for days, want, name, row, push in REAL_SHIFTS:
        got = xl.kind_from_hours({"name": name, "ccs_row": row, "push": push}, "??")
        assert got == want, (name, got, want)
    assert xl.kind_from_hours({"name": "Ca lạ", "ccs_row": "", "push": True}, "pm") == "pm"   # không có giờ -> giữ cũ


def test_clean_cfg_overrides_manual_kind():
    import task_xep_lich as xl
    raw = {"shifts": [{"id": "le_ca4", "name": "Ngày lễ - Ca 4 (12h-21h)", "days": "hol", "kind": "evening",
                       "ccs_row": "Ca 4 (Từ thứ 2 - 6: 12h - 21h00)"}]}
    assert next(s for s in xl.clean_cfg(raw)["shifts"] if s["id"] == "le_ca4")["kind"] == "ca4"


def test_unfinalize_holiday(monkeypatch):
    import datetime
    import task_kiem_tra_tldu as tl
    import task_xep_lich as xl
    done = {"2026-11-23": {"le_ca3": ["TaoDV"], "le_ca4": ["AnhLVb"], "_work": {"le_ca3": {"TaoDV": {}}}, "_at": "x"},
            "2026-11-24": {"le_ca3": ["TaoDV"], "_at": "y"},
            "2026-11-21": {"le_reserve": ["A"], "sat_am": ["B"], "_at": "z"}}
    saved, hols = {}, ["23/11/2026", "24/11/2026", "21/11", "02/09"]
    monkeypatch.setattr(xl, "load_done", lambda: done)
    monkeypatch.setattr(xl, "update_config", lambda v: saved.update(v))
    monkeypatch.setattr(tl, "load_holidays", lambda: list(hols))
    monkeypatch.setattr(tl, "save_holidays", lambda v: saved.update(hol=v))
    res = xl.unfinalize_holiday([datetime.date(2026, 11, 23), datetime.date(2026, 11, 21)])
    assert res == {"removed": ["2026-11-23", "2026-11-21"], "holidays": ["23/11/2026"]}
    out = saved[xl.DONE_KEY]
    assert "2026-11-23" not in out                                  # không còn ca nào -> xóa hẳn ngày
    assert out["2026-11-24"]["le_ca3"] == ["TaoDV"]                 # đợt khác giữ nguyên
    assert out["2026-11-21"] == {"sat_am": ["B"], "_at": "z"}       # ca lịch tuần giữ, chỉ bỏ ca lễ
    assert saved["hol"] == ["24/11/2026", "21/11", "02/09"]         # ngày lễ cố định dd/mm giữ
