"""Tab Số liệu đầu ngày (web/ngay_store.py) + KPI đọc tab. Chạy: python -m pytest tests/test_ngay_store.py -q"""
import datetime
import sqlite3

import pytest

from web import ngay_store as st, settings

DAY = datetime.date(2026, 11, 13)
TEXT = "SỐ LIỆU HTKH PHÒNG 1 NGÀY 13/11/2026\n- Tỷ lệ đáp ứng: 93.50%\n  + Trôi 5 cuộc giờ trưa\n- Xử lý DSKH: TuanNV tồn 3 hồ sơ"


@pytest.fixture(autouse=True)
def tmp_root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(settings, "RUNS_ROOT", tmp_path / "runs")


def test_task_save_then_admin_edit_is_kept():
    st.save_from_task(1, DAY, TEXT, by="tool", log=lambda *_: None)
    assert st.text_for(1, DAY) == TEXT
    st.apply_edit(1, DAY.isoformat(), "sửa tay", "HuyLV")
    st.save_from_task(1, DAY, "lượt chạy lại", log=lambda *_: None)     # không ghi đè bản sửa tay
    assert st.text_for(1, DAY) == "sửa tay"
    assert [x["what"] for x in st.load(1)[DAY.isoformat()]["log"]] == ["Chạy task", "Sửa tay"]


def test_edit_rejects_future_and_empty():
    with pytest.raises(ValueError):
        st.apply_edit(1, datetime.date.today().isoformat(), "x", "HuyLV")
    with pytest.raises(ValueError):
        st.apply_edit(1, DAY.isoformat(), "  ", "HuyLV")


def test_backfill_from_runs(tmp_path, monkeypatch):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE runs (id INTEGER, task_id TEXT, group_id INTEGER, status TEXT)")
    conn.executemany("INSERT INTO runs VALUES (?,?,?,?)", [(5, "bao_cao_ngay", 1, "completed"),
                                                           (7, "bao_cao_ngay", 1, "completed"),
                                                           (8, "bao_cao_ngay", 1, "failed")])
    from web import db

    class _Ctx:
        def __enter__(self):
            return conn

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(db, "connect", lambda: _Ctx())
    for run_id, text in ((5, "bản cũ"), (7, "bản mới"), (8, "lượt lỗi")):
        folder = tmp_path / "runs" / str(run_id) / "files"
        folder.mkdir(parents=True)
        (folder / "Bao_cao_ngay_12_11_2026.txt").write_text(text, encoding="utf-8")
    st.save_from_task(1, DAY, TEXT, log=lambda *_: None)                 # ngày đã có -> giữ
    assert "1 ngày" in st.backfill_from_runs(1)
    assert st.text_for(1, datetime.date(2026, 11, 12)) == "bản mới"     # lượt sau cùng thắng, bỏ lượt lỗi
    assert st.text_for(1, DAY) == TEXT
    assert st.backfill_from_runs(1) == ""                               # chỉ chạy 1 lần


def test_kpi_collect_from_store():
    import task_bao_cao_kpi as kpi

    weeks = [{"days": [DAY, datetime.date(2026, 11, 14)]}]
    data, problems = kpi.collect_from_store(
        weeks, lambda d: (TEXT, "Số liệu đầu ngày") if d == DAY else (None, "Số liệu HTKH Thứ 7"), lambda *_: None)
    info = data["13/11/2026"]
    assert info["rate"] == 93.5 and info["violation"] == 1 and "Trôi" in info["rate_comment"]
    assert data["14/11/2026"] == {"missing": True}
    assert any("Số liệu HTKH Thứ 7" in p for p in problems)
