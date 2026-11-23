"""Tổng hợp NS Phòng 1 lưu trên web (web/ns_store.py). Chạy: python -m pytest tests/test_ns_store.py -q"""
import datetime
import io

import pytest

from web import ns_store as st, settings

FRI, SAT, SUN, MON = (datetime.date(2026, 11, 13), datetime.date(2026, 11, 14), datetime.date(2026, 11, 15),
                      datetime.date(2026, 11, 16))
NO_HOL = lambda _g, _d: False   # noqa: E731


@pytest.fixture(autouse=True)
def tmp_root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)


def payload(nghe=6, nghi=1.5, off=None, kd=None):
    rows = {g: {"di_lam": 0} for g, _ in st.GROUPS}
    rows["nghe"] = {"di_lam": nghe, "p1_tc": 2, "nghi": nghi, "nghi_sinh": 2, "p2_tc": 1, "note": "ghi chú <b>"}
    return {"rows": rows, "off": off if off is not None else [{"acc": "PhuLV", "part": ""}, {"acc": "TuanTT", "part": "chiều"}],
            "kd": kd if kd is not None else ["PhuongDM"]}


def test_edit_totals_and_leave_info():
    rec = st.apply_edit(1, FRI.isoformat(), payload(), "HuyLV")
    assert st.row_total(rec["rows"]["nghe"]) == 6 + 2 + 1.5 + 2         # không cộng 'Phòng 2 sang tăng cường'
    tot = st.col_totals(rec)
    assert tot["nghi"] == 1.5 and tot["p2_tc"] == 1
    assert st.leave_info(rec) == (1.5, ["PhuLV", "TuanTT nghỉ chiều"], ["PhuongDM"])
    assert st.off_count(rec) == 1.5
    assert st.summary_note(rec) == "PhuLV nghỉ; TuanTT nghỉ chiều; PhuongDM tăng cường KD"
    assert "&lt;b&gt;" in st.table_html(FRI, rec)                        # ghi chú được escape
    assert rec["edited"] and st.load(1)[FRI.isoformat()]["updated_by"] == "HuyLV"


@pytest.mark.parametrize("bad", [{"rows": {"nghe": {"nghi": "-1"}}}, {"rows": {"nghe": {"nghi": "0.3"}}},
                                 {"off": [{"acc": "a b"}]}, {"off": [{"acc": "PhuLV", "part": "tối"}]}])
def test_edit_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        st.apply_edit(1, FRI.isoformat(), bad, "HuyLV")


def test_edit_rejects_sunday_and_future():
    with pytest.raises(ValueError):
        st.apply_edit(1, SUN.isoformat(), payload(), "x")
    with pytest.raises(ValueError):
        st.apply_edit(1, (datetime.date.today() + datetime.timedelta(days=1)).isoformat(), payload(), "x")


def test_copy_previous_day_skip_sunday_holiday():
    st.apply_edit(1, SAT.isoformat(), payload(nghe=9), "HuyLV")
    assert st.ensure_day(1, SUN, is_holiday=NO_HOL) is None
    assert st.ensure_day(1, MON, is_holiday=lambda _g, d: d == MON) is None
    rec = st.ensure_day(1, MON, is_holiday=NO_HOL, roster=lambda *_: None)
    assert rec["source"] == "copy" and not rec["edited"] and rec["rows"]["nghe"]["di_lam"] == 9
    assert rec["off"] == payload()["off"]
    st.apply_edit(1, MON.isoformat(), payload(nghe=3), "HuyLV")
    assert st.ensure_day(1, MON, is_holiday=NO_HOL)["rows"]["nghe"]["di_lam"] == 3     # đã có -> không copy đè


def test_monday_copies_friday_not_saturday():
    st.apply_edit(1, FRI.isoformat(), payload(nghe=12), "HuyLV")
    st.apply_edit(1, SAT.isoformat(), payload(nghe=4), "HuyLV")
    rec = st.ensure_day(1, MON, is_holiday=NO_HOL, roster=lambda *_: None)
    assert rec["rows"]["nghe"]["di_lam"] == 12 and "13/11" in rec["log"][-1]["what"]


def test_saturday_roster_sync_until_edited():
    st.apply_edit(1, FRI.isoformat(), payload(), "HuyLV")
    rows = st.empty_rows()
    rows["nghe"].update(di_lam=7, note="A, B")
    rec = st.ensure_day(1, SAT, is_holiday=NO_HOL, roster=lambda *_: rows)
    assert rec["source"] == "roster" and rec["rows"]["nghe"]["di_lam"] == 7 and rec["off"] == []
    rows2 = st.empty_rows()
    rows2["nghe"]["di_lam"] = 8                 # chốt lại lịch -> đồng bộ lại
    assert st.ensure_day(1, SAT, is_holiday=NO_HOL, roster=lambda *_: rows2)["rows"]["nghe"]["di_lam"] == 8
    st.apply_edit(1, SAT.isoformat(), payload(nghe=5), "HuyLV")     # sửa tay -> không đè nữa
    assert st.ensure_day(1, SAT, is_holiday=NO_HOL, roster=lambda *_: rows)["rows"]["nghe"]["di_lam"] == 5


def test_parse_notes():
    off, kd, rest = st.parse_notes("PhuLV, LongLQc nghỉ; TuanTT nghỉ chiều\nPhuongDM, ThanhTTb tăng cường KD; 7 nghe, 2 gọi + chat")
    assert off == [{"acc": "PhuLV", "part": ""}, {"acc": "LongLQc", "part": ""}, {"acc": "TuanTT", "part": "chiều"}]
    assert kd == ["PhuongDM", "ThanhTTb"] and rest == "7 nghe, 2 gọi + chat"


def test_xlsx_opens():
    from openpyxl import load_workbook

    rec = st.apply_edit(1, FRI.isoformat(), payload(), "HuyLV")
    ws = load_workbook(io.BytesIO(st.to_xlsx([(FRI, rec)]))).active
    assert ws["B2"].value == "Trưởng phòng" and ws["H4"].value == "=SUM(C4,E4:G4)" and ws["B11"].value == "Tổng NS"
    assert ws["F11"].value == "=SUM(F2:F10)" and "PhuLV nghỉ" in ws["I11"].value


def test_staffing_line_for_low_rate_report():
    rec = st.apply_edit(1, FRI.isoformat(), payload(nghe=5), "HuyLV")
    prev = st.apply_edit(1, SAT.isoformat(), payload(nghe=7), "HuyLV")
    line = st.staffing_line(rec, [prev, None])
    assert line == ("- Nhân sự Nghe HTKH: 5 người đi làm, ít hơn trung bình các ngày so sánh (7 người); 2 người Nghe đi "
                    "tăng cường; nghỉ: PhuLV, TuanTT nghỉ chiều; tăng cường KD: PhuongDM.")
    assert "(trung bình các ngày so sánh 5 người)" in st.staffing_line(rec, [rec])
    assert st.staffing_line(None, [prev]) == ""
