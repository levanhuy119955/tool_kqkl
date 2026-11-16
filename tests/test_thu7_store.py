"""Số liệu HTKH Thứ 7 lưu trên web (web/thu7_store.py). Chạy: python -m pytest tests/test_thu7_store.py -q"""
import datetime
import io

import pytest

from web import settings, thu7_store as st

SAT = datetime.date(2026, 11, 14)


@pytest.fixture(autouse=True)
def tmp_root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)


def task_values(xl_chieu=220, nv=None):
    return {"Sáng": {"total": 122, "cdu": 4, "nhay": 12, "du": 106, "xl": 160},
            "Chiều": {"total": 82, "cdu": 7, "nhay": 6, "du": 69, "xl": xl_chieu},
            "note": "- Tỷ lệ đáp ứng: 94.13%\n- Xử lý DSKH: hết\n- Không phát sinh vấn đề bất thường trong ngày làm việc.",
            "nv": nv, "helper": {(s, b): {"total": 1, "cdu": 0, "nhay": 0, "du": 1} for s in st.SHIFTS for b in st.BRANCHES}}


def test_derived_and_rate():
    rec = st.save_from_task(1, SAT, task_values(nv={"Sáng": (4, 2), "Chiều": (3, 2)}), by="HuyLV", log=lambda *_: None)
    d = st.derived(rec["shifts"]["Sáng"])
    assert d["rate"] == pytest.approx(106 / 110)
    assert d["tb_nghe"] == pytest.approx(106 / 4) and d["tb_xl"] == 80
    assert st.rate_text(st.day_rate(rec)) == f"{(106 / 110 + 69 / 76) / 2 * 100:.2f}%"
    assert st.load(1)[SAT.isoformat()]["updated_by"] == "HuyLV"


def test_rerun_keeps_manual_values_and_note():
    st.save_from_task(1, SAT, task_values(xl_chieu=None), log=lambda *_: None)
    st.apply_edit(1, SAT.isoformat(), {"shifts": {"Sáng": {"total": 122, "cdu": 4, "nhay": 12, "du": 106, "nv_nghe": "5",
                                                           "nv_goi": 2, "xl": 160},
                                                  "Chiều": {"total": 82, "cdu": 7, "nhay": 6, "du": 69, "xl": "300"}},
                                       "note": "- Tỷ lệ đáp ứng: 1%\n- Giải trình: mạng lỗi"}, by="TaoDV")
    rec = st.save_from_task(1, SAT, task_values(nv={"Sáng": (4, 2), "Chiều": (3, 2)}), log=lambda *_: None)
    assert rec["shifts"]["Sáng"]["nv_nghe"] == 5            # sửa tay giữ nguyên
    assert rec["shifts"]["Chiều"]["xl"] == 300
    assert rec["shifts"]["Chiều"]["nv_nghe"] == 3           # ô trống thì lấy số tool
    assert "Giải trình: mạng lỗi" in rec["note"]
    assert rec["note"].startswith("- Tỷ lệ đáp ứng: " + st.rate_text(st.day_rate(rec)))   # dòng tỷ lệ tự tính lại
    assert [x["by"] for x in rec["log"]] == ["", "TaoDV", ""]


def test_edit_validation():
    with pytest.raises(ValueError):
        st.apply_edit(1, "2026-11-13", {"shifts": {}}, by="x")          # không phải Thứ 7
    with pytest.raises(ValueError):
        st.apply_edit(1, SAT.isoformat(), {"shifts": {"Sáng": {"total": "-1"}}}, by="x")
    with pytest.raises(ValueError):
        st.apply_edit(1, SAT.isoformat(), {"shifts": {"Sáng": {"total": "abc"}}}, by="x")
    with pytest.raises(ValueError):
        st.apply_edit(1, SAT.isoformat(), {"shifts": {}, "note": "x" * 2001}, by="x")
    rec = st.apply_edit(1, SAT.isoformat(), {"shifts": {}, "note": ""}, by="x")   # tạo mới khi chưa có
    assert rec["log"][0]["what"].startswith("Tạo mới")


def test_html_escapes_note_and_xlsx_opens():
    from openpyxl import load_workbook

    rec = st.save_from_task(1, SAT, task_values(), log=lambda *_: None)
    rec["note"] = "<script>alert(1)</script>"
    out = st.block_html(SAT, rec)
    assert "<script>" not in out and "&lt;script&gt;" in out and "Ngày 14/11/2026" in out
    ws = load_workbook(io.BytesIO(st.to_xlsx([(SAT, rec), (SAT - datetime.timedelta(days=7), rec)]))).active
    assert ws["B3"].value == "Ngày 14/11/2026" and ws["B11"].value == "Ngày 7/11/2026"   # mới nhất trên cùng
    assert ws["C6"].value == 122 and ws["G6"].value.startswith("=IFERROR(F6/(F6+D6)")


def test_import_does_not_overwrite():
    st.save_from_task(1, SAT, task_values(), log=lambda *_: None)
    assert st.import_record(1, SAT, st._empty()) is False
    assert st.load(1)[SAT.isoformat()]["shifts"]["Sáng"]["total"] == 122
    assert st.import_record(1, SAT, st._empty(), overwrite=True) is True
