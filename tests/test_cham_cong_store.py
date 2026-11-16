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
    assert cc.ot_total(w, "TuanTT") == 12.5               # gồm cả CN + lễ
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
    assert ws["A2"].value == "TuanTT" and ws["D2"].value == "=SUM(B2:C2)"
    ws = load_workbook(io.BytesIO(cc.week_xlsx(W47, cc.load(1)[W47]))).active
    assert ws["C1"].value == "Tuần 47/2026 (13/11 - 19/11)" and ws["B4"].value == "TuanTT"
