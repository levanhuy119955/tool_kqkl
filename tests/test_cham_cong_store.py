"""Chấm công theo tuần (web/cham_cong_store.py). Chạy: python -m pytest tests/test_cham_cong_store.py -q"""
import datetime
import io

import pytest

from web import cham_cong_store as cc, settings

W47 = "2026-W47"


@pytest.fixture(autouse=True)
def tmp_root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)


def test_week_key_friday_to_thursday():
    assert cc.week_key(datetime.date(2026, 11, 13)) == W47          # Thứ 6 đầu tuần
    assert cc.week_key(datetime.date(2026, 11, 19)) == W47          # Thứ 5 cuối tuần
    assert cc.week_key(datetime.date(2026, 11, 20)) == "2026-W48"
    assert cc.week_title(W47) == "Tuần 47/2026 (13/11 - 19/11)"
    assert cc.week_title("2026-W01") == "Tuần 1/2026 (26/12 - 01/01)"   # như sheet: tuần qua năm


def test_new_week_copies_staff_and_rota_only():
    w46 = cc.empty_week("2026-W46", [{"acc": "TuanTT", "group": "Nghe"}, {"acc": "OldNV", "group": "Gọi"}], {"t2": "TuanTT"})
    w46["cells"]["att"]["TuanTT"] = {"t6S": 1}
    cc.import_week(1, "2026-W46", w46)
    w = cc.ensure_week(1, W47, active=[{"acc": "NewNV", "group": "Chat"}, {"acc": "tuantt", "group": "Nghe"}], left=["OldNV"])
    assert [s["acc"] for s in w["staff"]] == ["TuanTT", "NewNV"]
    assert w["rota"] == {"t2": "TuanTT"} and w["cells"]["att"] == {}          # không điền sẵn
    assert cc.ensure_week(1, W47) is not None and len(cc.load(1)) == 2


def test_save_cells_totals_and_permissions():
    cc.import_week(1, W47, cc.empty_week(W47, [{"acc": "TuanTT", "group": "Nghe"}]))
    w = cc.save_changes(1, W47, [{"table": "att", "acc": "tuantt", "col": c, "value": 1} for c in cc.ATT_COLS[:4]]
                        + [{"table": "ot", "acc": "TuanTT", "col": "t2", "value": "0,5"},
                           {"table": "ot", "acc": "TuanTT", "col": "cn", "value": 4},
                           {"table": "ot", "acc": "TuanTT", "col": "le", "value": 8},
                           {"table": "ot_note", "acc": "TuanTT", "value": "trực KD 15/11"}], by="TuanTT", ip="10.0.0.5")
    assert cc.att_total(w, "TuanTT") == 4
    assert cc.ot_total(w, "TuanTT") == 0.5                # không gồm CN + lễ
    assert w["log"][-1]["by"] == "TuanTT" and w["log"][-1]["ip"] == "10.0.0.5"
    with pytest.raises(ValueError):                       # số lỗi: phải đăng nhập PPC
        cc.save_changes(1, W47, [{"table": "err", "acc": "TuanTT", "col": "n", "value": 2}], by="TuanTT")
    w = cc.save_changes(1, W47, [{"table": "err", "acc": "TuanTT", "col": "n", "value": 2}], by="HuyLV", logged_in=True)
    assert cc.fine(w, "TuanTT") == 60000


@pytest.mark.parametrize("bad", [
    {"table": "ot", "acc": "TuanTT", "col": "t2", "value": "-1"},
    {"table": "ot", "acc": "TuanTT", "col": "t2", "value": "0.3"},
    {"table": "att", "acc": "TuanTT", "col": "t6S", "value": 2},
    {"table": "att", "acc": "Khac", "col": "t6S", "value": 1},
    {"table": "xx", "acc": "TuanTT", "col": "t2", "value": 1}])
def test_rejects_bad_cells_and_saves_nothing(bad):
    cc.import_week(1, W47, cc.empty_week(W47, [{"acc": "TuanTT", "group": "Nghe"}]))
    with pytest.raises(ValueError):
        cc.save_changes(1, W47, [{"table": "ot", "acc": "TuanTT", "col": "t3", "value": 1}, bad], by="TuanTT")
    assert cc.load(1)[W47]["cells"]["ot"] == {}           # cả lô không lưu ô nào


def test_need_name_before_edit():
    cc.import_week(1, W47, cc.empty_week(W47, [{"acc": "TuanTT", "group": "Nghe"}]))
    with pytest.raises(ValueError):
        cc.save_changes(1, W47, [{"table": "ot", "acc": "TuanTT", "col": "t2", "value": 1}], by="")


def test_summary_and_excel():
    from openpyxl import load_workbook

    for key, h in (("2026-W46", 1), (W47, 2.5)):
        w = cc.empty_week(key, [{"acc": "TuanTT", "group": "Nghe"}])
        w["cells"]["ot"]["TuanTT"] = {"t2": h}
        cc.import_week(1, key, w)
    keys, rows = cc.summary(cc.load(1), "2026-W46", W47)
    assert keys == ["2026-W46", W47] and rows == {"TuanTT": {"2026-W46": 1, W47: 2.5}}
    ws = load_workbook(io.BytesIO(cc.summary_xlsx(cc.load(1), "2026-W46", W47))).active
    assert ws["B3"].value == "TuanTT" and ws["E3"].value == "=SUM(C3:D3)" and ws["E3"].border.left.style == "thin"
    wb = load_workbook(io.BytesIO(cc.week_xlsx(W47, cc.load(1)[W47])))
    assert wb.sheetnames == ["Chấm công", "Giờ làm thêm", "Làm thêm 17h", "Care chat"]
    assert "Tuần 47/2026 (13/11 - 19/11)" in wb["Chấm công"]["A1"].value and wb["Chấm công"]["B4"].value == "TuanTT"
    ot = wb["Giờ làm thêm"]
    assert ot["B3"].value == "TuanTT" and ot["F3"].value == 2.5 and ot["L3"].value == "=SUM(D3:I3)"


def test_staff_add_rename_delete(tmp_path, monkeypatch):
    from web import cham_cong_store as cc, settings

    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)
    cc.ensure_week(1, "2026-W47", [{"acc": "AnNV", "group": "Nghe"}])
    cc.save_changes(1, "2026-W47", [{"table": "ot", "acc": "AnNV", "col": "t6", "value": 2}], "AnNV")
    w = cc.save_changes(1, "2026-W47", [{"table": "staff", "acc": "BinhTT", "col": "add", "value": "Gọi"},
                                        {"table": "staff", "acc": "AnNV", "col": "rename", "value": "AnNVa"}], "AnNV")
    assert [s["acc"] for s in w["staff"]] == ["AnNVa", "BinhTT"] and w["cells"]["ot"]["AnNVa"] == {"t6": 2}
    with pytest.raises(ValueError):
        cc.save_changes(1, "2026-W47", [{"table": "staff", "acc": "x y", "col": "add"}], "AnNV")
    w = cc.save_changes(1, "2026-W47", [{"table": "staff", "acc": "BinhTT", "col": "del"}], "AnNV")
    assert [s["acc"] for s in w["staff"]] == ["AnNVa"]
    # tuần sau: không tự thêm lại người đã xóa dù vẫn trong bảng Nhân sự
    nxt = cc.ensure_week(1, "2026-W48", [{"acc": "BinhTT", "group": "Gọi"}])
    assert [s["acc"] for s in nxt["staff"]] == ["AnNVa"]


def test_thursday_creates_next_week(monkeypatch):
    from web import server

    monkeypatch.setattr(server, "_cc_staff", lambda gid: ([{"acc": "AnNV", "group": "Nghe"}], []))
    assert server.cc_prepare_weeks(1, datetime.date(2026, 11, 18)) == [W47]                # Thứ 4: chỉ tuần này
    assert server.cc_prepare_weeks(1, datetime.date(2026, 11, 19)) == [W47, "2026-W48"]    # Thứ 5: tạo sẵn tuần mới
    assert sorted(cc.load(1)) == [W47, "2026-W48"] and cc.load(1)["2026-W48"]["start"] == "2026-11-20"


def test_next_key_for_manual_new_week():
    assert cc.next_key({}, datetime.date(2026, 11, 16)) == W47
    assert cc.next_key({W47: {}, "2026-W46": {}}) == "2026-W48"
    assert cc.next_key({"2026-W53": {}}) == "2027-W01"
