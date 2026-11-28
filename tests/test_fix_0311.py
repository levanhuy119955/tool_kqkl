"""Test các sửa lỗi 03/11 (chạy: python -m pytest tests/test_fix_0311.py -q  tại thư mục tool_kqkl).
Không mở trình duyệt, không đụng tổng đài / CCS / MySQL thật – chỉ dùng dữ liệu giả."""
import datetime
import re

import pytest

import pbx


# ---------- 1. Giờ tổng đài: tìm dòng theo NGÀY áp dụng, không theo mã dòng (log 505, 509) ----------
NORMAL = {  # danh sách bình thường đã lưu (mã cũ 3013-3015)
    "3013": {"wday_start": "mon", "wday_finish": "fri", "hour_start": "7", "minute_start": "30", "hour_finish": "20", "minute_finish": "59"},
    "3014": {"wday_start": "sat", "wday_finish": "sat", "hour_start": "7", "minute_start": "30", "hour_finish": "19", "minute_finish": "59"},
    "3015": {"wday_start": "sun", "wday_finish": "sun", "hour_start": "8", "minute_start": "0", "hour_finish": "19", "minute_finish": "59"},
}


def renumber(rows, start):
    """Như FreePBX: mỗi lần Submit nhóm giờ, mọi dòng được tạo lại với mã mới"""
    return {str(start + i): dict(r) for i, r in enumerate(rows.values())}


class FakePage:
    """Trang tổng đài giả: chỉ đủ cho write_timegroup (chọn ô + bấm Submit)"""

    def __init__(self, rows, next_id=5000):
        self.rows, self.pending, self.next_id = rows, {}, next_id

    def evaluate(self, js, args=None):
        name, value = args
        rid, key = re.match(r"times\[(\d+)\]\[(\w+)\]", name).groups()
        if rid not in self.rows:
            return False
        self.pending.setdefault(rid, {})[key] = str(int(value))
        return True

    def get_by_role(self, *a, **k):
        page = self

        class Btn:
            def click(self):
                for rid, f in page.pending.items():
                    page.rows[rid].update(f)
                page.pending = {}
                page.rows = renumber(page.rows, page.next_id)
                page.next_id += 100
        return Btn()

    def wait_for_timeout(self, ms):
        pass


def session(rows):
    page = FakePage(rows)
    s = pbx.PbxSession(page, "https://voipcg.bkav.com", "u", "p", log=lambda m: None)
    s.read_timegroup = lambda gid: {k: dict(v) for k, v in page.rows.items()}
    return s, page


def test_row_sig_ignores_row_id_and_time():
    a = NORMAL["3013"]
    b = {**a, "hour_finish": "23"}
    assert pbx.row_sig(a) == pbx.row_sig(b)
    assert pbx.row_sig(a) != pbx.row_sig(NORMAL["3014"])


def test_row_sig_saved_row_matches_live_row_with_full_ranges():
    # log 536: cấu hình đã lưu không có ngày / tháng, tổng đài trả ngày 1–31 + tháng '-' -> vẫn là cùng 1 dòng
    saved = {"hour_start": "7", "minute_start": "30", "hour_finish": "20", "minute_finish": "59",
             "wday_start": "mon", "wday_finish": "fri"}
    live = {**saved, "mday_start": "1", "mday_finish": "31", "month_start": "-", "month_finish": "-"}
    assert pbx.match_row({"3026": live}, saved) == ["3026"]
    assert pbx.row_sig({**saved, "month_start": "jan", "month_finish": "dec"}) == pbx.row_sig(saved)
    assert pbx.row_sig({**saved, "mday_start": "1", "mday_finish": "15"}) != pbx.row_sig(saved)


def test_extend_finds_row_when_server_ids_differ():
    """Server đang có mã 9001-9003 (khác mã đã lưu) -> vẫn nới đúng dòng Thứ 2–6 tới 23:59"""
    s, page = session(renumber(NORMAL, 9001))
    assert s.write_timegroup("213", {"3013": {"hour_finish": "23", "minute_finish": "59"}}, NORMAL) is True
    mon = next(r for r in page.rows.values() if r["wday_start"] == "mon")
    assert (mon["hour_finish"], mon["minute_finish"]) == ("23", "59")
    sat = next(r for r in page.rows.values() if r["wday_start"] == "sat")
    assert sat["hour_finish"] == "19"          # dòng khác không bị đụng


def test_restore_after_extend_even_though_ids_changed_by_submit():
    """Hôm trước tool nới (Submit -> mã mới), sáng nay trả lại theo danh sách mã cũ -> phải trả được"""
    s, page = session(renumber(NORMAL, 9001))
    s.write_timegroup("213", {"3013": {"hour_finish": "23", "minute_finish": "59"}}, NORMAL)
    restore = {rid: {k: r[k] for k in ("hour_start", "minute_start", "hour_finish", "minute_finish")} for rid, r in NORMAL.items()}
    assert s.write_timegroup("213", restore, NORMAL) is True
    mon = next(r for r in page.rows.values() if r["wday_start"] == "mon")
    assert (mon["hour_finish"], mon["minute_finish"]) == ("20", "59")


def test_already_correct_reports_no_change():
    s, page = session(renumber(NORMAL, 9001))
    assert s.write_timegroup("213", {"3013": {"hour_finish": "20", "minute_finish": "59"}}, NORMAL) is False


def test_missing_weekday_row_raises_instead_of_silent_ok():
    """Tổng đài không còn dòng Thứ 2–6 (bị xóa / đổi thành Thứ 2–5) -> báo lỗi, KHÔNG được báo 'đã đúng'"""
    rows = renumber(NORMAL, 9001)
    next(r for r in rows.values() if r["wday_start"] == "mon")["wday_finish"] = "thu"
    s, page = session(rows)
    with pytest.raises(RuntimeError, match="tìm thấy 0"):
        s.write_timegroup("213", {"3013": {"hour_finish": "23", "minute_finish": "59"}}, NORMAL)


def test_two_rows_same_weekday_raises():
    rows = renumber(NORMAL, 9001)
    rows["9999"] = dict(NORMAL["3013"])
    s, page = session(rows)
    with pytest.raises(RuntimeError, match="tìm thấy 2"):
        s.write_timegroup("213", {"3013": {"hour_finish": "23", "minute_finish": "59"}}, NORMAL)


# ---------- 2. Thứ 7: cuộc gọi sau 20:00 (trực tối) phải vào tổng + danh sách nhỡ (log 445) ----------
def test_saturday_evening_counted_but_not_in_average(monkeypatch):
    import task_kiem_tra_tldu as t

    day = datetime.date(2026, 10, 31)
    at = lambda h, m: datetime.datetime.combine(day, datetime.time(h, m))
    fake = {  # (từ, tới) -> số liệu giả
        (at(7, 30), at(12, 0)): dict(total=203, du=194, cdu=4, nhay=5),
        (at(12, 0), at(20, 0)): dict(total=219, du=183, cdu=21, nhay=15),
        (at(20, 0), at(23, 59)): dict(total=6, du=4, cdu=2, nhay=0),
    }

    def fake_sql_rate(cur, a, b, branches=None):
        d = dict(fake.get((a, b), dict(total=0, du=0, cdu=0, nhay=0)), unknown=0)
        d["rate"] = d["du"] * 100.0 / (d["du"] + d["cdu"]) if d["du"] + d["cdu"] else None
        d["times"] = []
        return d

    monkeypatch.setattr(t, "sql_rate", fake_sql_rate)
    res = t.sat_rate(None, at(7, 30), at(23, 59))
    assert res["cdu"] == 27                      # 4 + 21 + 2 (trước đây 25)
    assert res["total"] == 428
    avg2 = (194 * 100 / 198 + 183 * 100 / 204) / 2
    assert res["rate"] == pytest.approx(avg2)    # trung bình CHỈ 2 ca như sheet 2.1
    assert res["scope"] == "Nhánh 1 + 2, TB 2 ca"
    assert [p.get("extra", False) for p in res["parts"]] == [False, False, True]


def test_saturday_default_window_unchanged(monkeypatch):
    """Khung mặc định 07:30-20:00: không có phần ngoài ca, số như cũ"""
    import task_kiem_tra_tldu as t

    day = datetime.date(2026, 10, 31)
    calls = []
    monkeypatch.setattr(t, "sql_rate", lambda cur, a, b, br=None: calls.append((a, b)) or
                        dict(total=10, du=9, cdu=1, nhay=0, unknown=0, rate=90.0, times=[]))
    res = t.sat_rate(None, datetime.datetime.combine(day, datetime.time(7, 30)), datetime.datetime.combine(day, datetime.time(20, 0)))
    assert len(calls) == 2 and len(res["parts"]) == 2


# ---------- 3. Lỗi Vala không được bị hiểu là 'mật khẩu Bkav sai' (log 434, 436, 510) ----------
def test_vala_error_text_does_not_trigger_password_flag():
    from web.runner.worker import _BAD_PWD_RE     # đúng biểu thức web dùng để đánh dấu 'mật khẩu sai'

    src = open("task_bao_cao_ngay.py", encoding="utf-8").read()
    # thông báo (26/11: '{label} chưa chuyển sang bước nhập OTP (...' viết trên 2 dòng f-string nối nhau)
    m = re.search(r'raise RuntimeError\(f"\{label\} (chưa chuyển sang bước nhập OTP[^"]*)"\s*f"([^"]*)"', src)
    assert m, "không thấy thông báo lỗi bước OTP Vala trong task_bao_cao_ngay.py"
    assert not _BAD_PWD_RE.search("Vala " + m.group(1) + m.group(2))


# ---------- 4. Work 59 Thứ 7 theo ca (anh HuyLV chốt 03/11) ----------
def _sat_plan(cells_roles):
    """cells_roles: {shift_id: {acc: việc}} -> session_plan Thứ 7 31/10/2026"""
    import task_xep_lich
    from duty_auto import session_plan

    day = datetime.date(2026, 10, 31)
    shifts = {
        "t7_early": ("Trực sớm (7h30-11h30)", "early", "AC (Thứ 7: 7h30-11h30)"),
        "t7_sang": ("Sáng Thứ 7 (8h-12h)", "am", ""),
        "t7_ca4": ("Ca 4 Thứ 7 (12h-20h)", "ca4", "Ca 4 (Thứ 7, CN: 12h - 20h)"),
        "t7_chieu": ("Chiều Thứ 7 (13h-17h)", "pm", "Ca trực 13h - 17h"),
    }
    cfg = {"shifts": [{"id": i, "name": n, "days": "sat", "kind": k, "ccs_row": r, "ccs_dist": r, "count": 1, "push": bool(r)}
                      for i, (n, k, r) in shifts.items() if i in cells_roles]}
    accs = {a for roles in cells_roles.values() for a in roles}
    staff = [{"acc": a, "dept": "p1", "sml": str(1000 + i)} for i, a in enumerate(sorted(accs))]
    work = {task_xep_lich.work_key(a, day.isoformat(), sid): {"primary": r, "extras": []}
            for sid, roles in cells_roles.items() for a, r in roles.items()}
    cells = {(day.isoformat(), sid): list(roles) for sid, roles in cells_roles.items()}
    return session_plan(cfg, cells, work, day, staff)


def test_w59_afternoon_goi_group_gets_59_nghe_does_not():
    """Chiều có nhóm Gọi -> mở 59 cho nhóm Gọi (trước đây chiều không mở cho ai), nhóm Nghe không nhận"""
    plan = _sat_plan({"t7_chieu": {"PhuLV": "goi", "VuNTe": "goi", "TaoDV": "nghe"}})
    m = plan["m1300"]
    assert sorted(m["w59"]) == ["PhuLV", "VuNTe"]
    assert "TaoDV" not in m["w59"] and m["goi_pm"] == []


def test_w59_no_goi_group_nghe_takes_59():
    plan = _sat_plan({"t7_chieu": {"TaoDV": "nghe", "TuanTT": "nghe"}})
    assert sorted(plan["m1300"]["w59"]) == ["TaoDV", "TuanTT"]


def test_w59_morning_goi_only_morning_is_cut_at_shift_end():
    """Sáng Gọi chỉ làm buổi sáng -> mở lúc 8h, NGẮT ở mốc 12h (hết ca sáng), không đợi sáng Thứ 2"""
    plan = _sat_plan({"t7_sang": {"AnhNHv": "goi", "TaoDV": "nghe"}, "t7_ca4": {"AnhLVb": "nghe"}})
    assert plan["m0800"]["w59"] == ["AnhNHv"]
    assert "AnhNHv" in plan["m1200"]["w59_close"]
    assert plan["m1200"]["w59"] == ["AnhLVb"]          # còn 1 người -> Nghe + 59


def test_w59_morning_goi_afternoon_nghe_with_other_goi_is_cut():
    """Sáng Gọi, chiều Nghe, chiều có người khác Gọi -> 12h hết ca sáng (12h-13h không ai trực) ngắt; 13h AnhNHv là Nghe
    nên không mở lại, mở cho người Gọi chiều"""
    plan = _sat_plan({"t7_sang": {"AnhNHv": "goi", "TaoDV": "nghe"},
                      "t7_chieu": {"AnhNHv": "nghe", "PhuLV": "goi", "TaoDV": "nghe"}})
    assert "AnhNHv" in plan["m1200"]["w59_close"]
    assert plan["m1300"]["w59"] == ["PhuLV"]


def test_w59_last_shift_of_day_not_cut_until_next_morning():
    """Ca 4 hết 20h = ca cuối ngày -> không có mốc ngắt 20h (sáng hôm sau Báo cáo đầu ngày ngắt + chia)"""
    plan = _sat_plan({"t7_chieu": {"TaoDV": "nghe"}, "t7_ca4": {"AnhLVb": "nghe"}})
    assert "m2000" not in plan
    assert all("AnhLVb" not in m["w59_close"] for m in plan.values())


# ---------- 5. Không câu báo lỗi / log nào được 'đoán' sai mật khẩu (web sẽ đánh cả lượt là 'Mật khẩu Bkav đã thay đổi') ----------
def test_no_guessing_message_triggers_password_flag():
    import pathlib

    pattern = re.compile(r"(?i)(sai|không đúng|không hợp lệ).{0,35}(mật khẩu|password)|(mật khẩu|password).{0,35}(sai|không đúng|invalid)")
    bad = []
    for f in pathlib.Path(".").rglob("*.py"):
        if any(part in ("build", "dist", "tests", "tools", "_backup", ".venv") for part in f.parts) or f.name == "worker.py":
            continue
        for n, line in enumerate(f.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            code = line.split("#")[0]
            if ("RuntimeError(" in code or "log" in code) and pattern.search(code):
                bad.append(f"{f}:{n}: {line.strip()[:120]}")
    assert not bad, "\n".join(bad)


# ---------- 6. Đồng bộ Lịch đã chốt ↔ Lịch CCS (THIET_KE §7.16) ----------
STAFF = [{"acc": "AnhLVb", "dept": "p1"}, {"acc": "TaoDV", "dept": "p1"}, {"acc": "PhuLV", "dept": "p1"},
         {"acc": "SoiNQ", "dept": "p2"}]
SAT_PM = {"id": "t7_chieu", "kind": "pm", "ccs_row": "Ca trực 13h - 17h", "push": True}
CA5 = {"id": "wd_ca5", "kind": "evening", "ccs_row": "Ca 5 (21h - 24h)", "push": True}


def test_sync_ccs_standard_adds_new_p1_to_finalized_and_ignores_p2():
    from duty_auto import roster_sync_diff

    d = roster_sync_diff([CA5], {"wd_ca5": ["AnhLVb"]}, {}, {"Ca 5 (21h - 24h)": ["AnhLVb", "TaoDV", "SoiNQ"]},
                         STAFF, fin_rows=set())
    assert d == [{"row": "Ca 5 (21h - 24h)", "dir": "to_fin", "sid": "wd_ca5", "add": ["TaoDV"], "remove": [], "unknown": []}]


def test_sync_ccs_standard_removes_person_not_on_ccs():
    from duty_auto import roster_sync_diff

    d = roster_sync_diff([CA5], {"wd_ca5": ["AnhLVb", "TaoDV"]}, {}, {"Ca 5 (21h - 24h)": ["AnhLVb"]}, STAFF, fin_rows=set())
    assert d[0]["remove"] == [("wd_ca5", "TaoDV")] and d[0]["add"] == []


def test_sync_finalized_standard_pushes_missing_and_flags_extra_keeps_p2():
    from duty_auto import roster_sync_diff

    d = roster_sync_diff([SAT_PM], {"t7_chieu": ["TaoDV", "PhuLV"]}, {"Ca trực 13h - 17h": ["TaoDV", "PhuLV"]},
                         {"Ca trực 13h - 17h": ["TaoDV", "AnhLVb", "SoiNQ"]}, STAFF, fin_rows={"Ca trực 13h - 17h"})[0]
    assert d["dir"] == "to_ccs" and d["add"] == ["PhuLV"] and d["extra"] == ["AnhLVb"]
    assert "SoiNQ" in d["keep"] and "AnhLVb" not in d["keep"]     # Ghi đè không bao giờ gỡ Phòng 2


def test_sync_tolerates_morning_goi_before_afternoon_milestone():
    from duty_auto import roster_sync_diff

    d = roster_sync_diff([SAT_PM], {"t7_chieu": ["TaoDV", "PhuLV"]}, {"Ca trực 13h - 17h": ["TaoDV"]},
                         {"Ca trực 13h - 17h": ["TaoDV", "PhuLV"]}, STAFF, fin_rows={"Ca trực 13h - 17h"},
                         tolerate={"Ca trực 13h - 17h": ["PhuLV"]})
    assert d == []       # PhuLV (Gọi đi sáng cả ngày) đã có sẵn trên CCS -> không coi là thừa


def test_sync_unknown_acc_only_reported():
    from duty_auto import roster_sync_diff

    d = roster_sync_diff([CA5], {"wd_ca5": ["AnhLVb"]}, {}, {"Ca 5 (21h - 24h)": ["AnhLVb", "DaiLTb"]}, STAFF, fin_rows=set())
    assert d[0]["unknown"] == ["DaiLTb"] and d[0]["add"] == []


# ---------- 7. Rà soát tổng đài so với lịch (Đợt 2) ----------
def _exp(have=None, absent=None, hours=None):
    row = ("3013", NORMAL["3013"])
    return {"have": have or {}, "absent": absent or {}, "hours": hours, "row": row, "names": {"7601": "AnhLVb", "3945": "TaoDV"}}


def test_deviation_missing_sml_and_hours_not_extended():
    from web.tasks.cau_hinh_truc import _deviations

    seen = {"queues": {"6801": ["3293"]}, "rows": renumber(NORMAL, 9001)}
    exp = _exp(have={"6801": {"7601": "ca kéo dài Ca 5"}}, hours=("07:30", "23:59", "ca kéo dài Ca 5"))
    texts = [t for _, t in _deviations(exp, seen, {})]
    assert any("THIẾU" in t and "AnhLVb" in t for t in texts)
    assert any("đang 07:30–20:59, đáng ra 07:30–23:59" in t for t in texts)


def test_deviation_none_when_matching():
    from web.tasks.cau_hinh_truc import _deviations

    rows = renumber(NORMAL, 9001)
    next(r for r in rows.values() if r["wday_start"] == "mon").update(hour_finish="23", minute_finish="59")
    seen = {"queues": {"6801": ["3293", "7601"]}, "rows": rows}
    exp = _exp(have={"6801": {"7601": "x"}}, hours=("07:30", "23:59", "x"))
    assert _deviations(exp, seen, {}) == []


def test_deviation_non_nghe_still_in_queue():
    from web.tasks.cau_hinh_truc import _deviations

    seen = {"queues": {"6801": ["3945"]}, "rows": {}}
    exp = _exp(absent={"6801": {"3945": "mốc 13:00 – đang trực nhưng không được phân Nghe"}})
    exp["hours"] = None
    assert any("CÒN" in t and "TaoDV" in t for _, t in _deviations(exp, seen, {}))


# ---------- 8. Người bị bỏ khỏi ca kéo dài (tool đã làm thật) -> gỡ SML + ngắt Work 59 ----------
def test_deviation_dropped_ext_sml_reported():
    from web.tasks.cau_hinh_truc import _deviations

    seen = {"queues": {"6801": ["3293", "7601"]}, "rows": {}}
    exp = _exp()
    exp["drop"] = {"6801": {"7601": "Ca 5: AnhLVb đã bỏ khỏi lịch CCS – SML tool thêm lúc ca kéo dài"}}
    texts = [t for _, t in _deviations(exp, seen, {})]
    assert any("CÒN" in t and "AnhLVb" in t and "đã bỏ khỏi lịch CCS" in t for t in texts)
    seen["queues"]["6801"] = ["3293"]          # đã gỡ -> hết lệch
    assert _deviations(exp, seen, {}) == []


def test_autofix_removes_dropped_sml_even_in_add_mode(monkeypatch):
    import web.tasks.cau_hinh_truc as m

    class Server:
        name = "voipca"
        queues = {"6801": ["3293", "7601"], "6901": ["7601", "5555"]}
        written = {}

        def read_queue(self, q):
            return list(self.queues[q])

        def write_queue(self, q, target):
            self.written[q] = target
            return True

    srv = Server()
    monkeypatch.setattr(m, "_for_each_server", lambda ctx, p, rq, rt, fn: fn(srv))
    monkeypatch.setattr(m, "_day_pbx", lambda ctx, p, day, hol: {"queues": ["6801"]})
    p = {"queues": ["6801"], "p2_queues": [{"q": "6901", "add": True}], "p1_smls": {"7601", "3293"}, "timegroup": ""}
    monkeypatch.setattr(m, "_all_queues", lambda p: ["6801", "6901"])
    exp = _exp()
    exp["drop"] = {"6801": {"7601": "x"}, "6901": {"7601": "x"}}
    done = m._autofix(None, p, exp, real=False)
    assert srv.written == {"6801": ["3293"], "6901": ["5555"]}
    assert len(done) == 2 and all("SẼ" in x for x in done)
    # 28/11: NV Phòng 1 đang trực mà không Nghe -> tự sửa gỡ (mục 1a 'Thêm', như mốc buổi)
    srv.queues, srv.written = {"6801": ["3293", "3945"], "6901": ["5555"]}, {}
    p["p1_smls"] = {"7601", "3293", "3945"}
    exp = _exp(absent={"6801": {"3945": "mốc 08:00 – đang trực nhưng không được phân Nghe"}})
    m._autofix(None, p, exp, real=False)
    assert srv.written == {"6801": ["3293"]}


def _ledger_env(monkeypatch, ledger=None):
    import web.tasks.cau_hinh_truc as m

    store = {"s": {"tool_done": ledger} if ledger else {}}
    monkeypatch.setattr(m, "load_state", lambda gid: store["s"])
    monkeypatch.setattr(m, "save_state", lambda gid, s: store.__setitem__("s", s))
    return m, store


def test_ledger_add_merges_smls_and_marks_cut(monkeypatch):
    m, store = _ledger_env(monkeypatch)
    day = datetime.date(2026, 11, 3)
    m._ledger_add(1, day, ran=["ext:Ca 5"], items=[{"acc": "AnhLVb", "src": "ccs", "row": "Ca 5", "end": "23:59",
                                                   "smls": ["7601"], "w59": True}])
    m._ledger_add(1, day, ran=["ext:Ca 5"], items=[{"acc": "AnhLVb", "src": "ccs", "row": "Ca 5", "end": "23:59",
                                                   "smls": ["7601"]}], cut=["anhlvb"])
    led = store["s"]["tool_done"]
    it = led["items"]["ccs:Ca 5:anhlvb"]
    assert led["ran"] == ["ext:Ca 5"] and it["smls"] == ["7601"]
    assert it["w59"] is True and it["cut"] is True
    m._ledger_add(1, datetime.date(2026, 11, 4), ran=["ca4w59"])       # sang ngày khác -> sổ mới
    assert store["s"]["tool_done"]["ran"] == ["ca4w59"] and store["s"]["tool_done"]["items"] == {}


def test_failed_accs_word_boundary():
    from web.tasks.cau_hinh_truc import _failed_accs

    probs = ["Chưa mở được nhận việc Work 59 cho AnhLVb – kiểm tra tay."]
    assert _failed_accs(["AnhLV", "AnhLVb"], probs) == {"anhlvb"}


def test_expected_now_dropped_and_new_person_in_extended_shift(monkeypatch):
    """Mốc ca kéo dài đã chạy (AnhLVb: SML 7601 + Work 59). Sau đó CCS: bỏ AnhLVb, thêm NewAcc ->
    gỡ 7601 + ngắt 59 AnhLVb; NewAcc phải có SML + mở bù 59; giờ vẫn nới tới 23:59"""
    import types

    led = {"day": "2026-11-02", "ran": ["ext:Ca 5"], "items": {"ccs:Ca 5:anhlvb": {
        "acc": "AnhLVb", "src": "ccs", "row": "Ca 5", "end": "23:59", "smls": ["7601"], "w59": True}}}
    m, _store = _ledger_env(monkeypatch, led)
    staff = [{"acc": "AnhLVb", "dept": "p1", "sml": "7601"}, {"acc": "NewAcc", "dept": "p1", "sml": "1111"}]
    monkeypatch.setattr(m, "_staff", lambda ctx: staff)
    monkeypatch.setattr(m, "_day_roster", lambda ctx, day: None)
    monkeypatch.setattr(m, "_day_pbx", lambda ctx, p, day, hol: p)
    monkeypatch.setattr(m, "_ccs_roster", lambda ctx, day: [{"label": "Ca 5", "start": "21:00", "end": "23:59",
                                                             "accs": ["NewAcc"]}])
    monkeypatch.setattr(m, "step_mode", lambda cfg, key: "real")
    ctx = types.SimpleNamespace(cfg={"duty_minutes_before": 10}, group_id=1, log=lambda *a, **k: None)
    p = {"normal_rows": NORMAL, "queues": ["6801"], "p2_queues": [], "p1_smls": {"7601", "1111"},
         "normal_queues": {"6801": ["3293"]}}
    exp = m._expected_now(ctx, p, datetime.date(2026, 11, 2), datetime.datetime(2026, 11, 2, 14, 0))
    assert "7601" in exp["drop"]["6801"]
    assert "1111" in exp["have"]["6801"]
    assert [d["acc"] for d in exp["cut59"]] == ["AnhLVb"]
    assert [d["acc"] for d in exp["open59"]] == ["NewAcc"]
    assert exp["hours"][1] == "23:59"


def test_expected_now_ccs_unreadable_no_conclusion(monkeypatch):
    import types

    led = {"day": "2026-11-02", "ran": ["ext:Ca 5"], "items": {"ccs:Ca 5:anhlvb": {
        "acc": "AnhLVb", "src": "ccs", "row": "Ca 5", "end": "23:59", "smls": ["7601"], "w59": True}}}
    m, _store = _ledger_env(monkeypatch, led)
    monkeypatch.setattr(m, "_staff", lambda ctx: [{"acc": "AnhLVb", "dept": "p1", "sml": "7601"}])
    monkeypatch.setattr(m, "_day_roster", lambda ctx, day: None)
    monkeypatch.setattr(m, "_day_pbx", lambda ctx, p, day, hol: p)

    def boom(ctx, day):
        raise RuntimeError("CCS lỗi")

    monkeypatch.setattr(m, "_ccs_roster", boom)
    ctx = types.SimpleNamespace(cfg={"duty_minutes_before": 10}, group_id=1, log=lambda *a, **k: None)
    p = {"normal_rows": NORMAL, "queues": ["6801"], "p2_queues": [], "p1_smls": {"7601"}, "normal_queues": {"6801": []}}
    exp = m._expected_now(ctx, p, datetime.date(2026, 11, 2), datetime.datetime(2026, 11, 2, 22, 0))
    assert exp["ccs_ok"] is False and exp["drop"] == {} and exp["cut59"] == []


# ---------- 9. Gửi thông báo tới Acs sau khi ghi lịch CCS: chờ + thử lại
def test_send_acs_retries_then_ok(monkeypatch):
    import task_xep_lich as xl

    calls = []
    answers = iter(["chờ 180 giây chưa thấy", "ok"])
    monkeypatch.setattr(xl, "_open_create_page", lambda page, log: "fl")
    monkeypatch.setattr(xl, "_select_week", lambda page, fl, day: None)
    monkeypatch.setattr(xl, "_page_alive", lambda page: True)
    monkeypatch.setattr(xl.time, "sleep", lambda s: None)
    monkeypatch.setattr(xl, "_acs_once", lambda page, stop: calls.append(1) or next(answers))
    days = [datetime.date(2026, 11, 7), datetime.date(2026, 11, 8)]      # cùng 1 tuần -> bấm 1 tuần
    errors = xl.send_acs({"page": object()}, days, lambda *a, **k: None)
    assert errors == {} and len(calls) == 2


def test_send_acs_gives_up_after_tries(monkeypatch):
    import task_xep_lich as xl

    monkeypatch.setattr(xl, "_open_create_page", lambda page, log: "fl")
    monkeypatch.setattr(xl, "_select_week", lambda page, fl, day: None)
    monkeypatch.setattr(xl, "_page_alive", lambda page: True)
    monkeypatch.setattr(xl.time, "sleep", lambda s: None)

    def hang(page, stop):
        raise TimeoutError("CCS treo")

    monkeypatch.setattr(xl, "_acs_once", hang)
    errors = xl.send_acs({"page": object()}, [datetime.date(2026, 11, 7)], lambda *a, **k: None)
    assert list(errors.values()) == ["CCS treo"]


# ---------- 10. Xử lý mail AI: không thấy ICD riêng của thư phụ -> không bắt NV kiểm tra
def test_mail_outcome_dup_not_found_is_not_todo():
    from web.tasks.xu_ly_mail_ai import outcome

    rows = [{"category": "CongNoCA", "confidence": 0.95, "applied": "CAP_NHAT_THU_OK",
             "reasoning": "cập nhật 2 thư, chuyển sang Work 236 – Công nợ CA (trạng thái CongNoCA)"},
            {"applied": "DONG_TRUNG_KHONG_THAY", "reasoning": "không thấy ICD đang mở của thư 1"}]
    kind, text, _label = outcome(rows, dry=False)
    assert text.startswith("AI xử lý xong") and "Cần NV" not in text
    rows[1] = {"applied": "DONG_TRUNG_LOI", "reasoning": "đóng trùng ICD 9 lỗi: x – NV đóng tay"}
    assert "NV còn phải đóng trùng ICD của thư phụ" in outcome(rows, dry=False)[1]
