"""Bảng lịch trực trong tab Đăng ký trực (web/truc_le_store.apply_table / table_xlsx).
Chạy: python -m pytest tests/test_bang_truc_le.py -q"""
import pytest

from web import settings, truc_le_store as dk


@pytest.fixture(autouse=True)
def tmp_root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)


def _list_with_dates():
    lid = dk.apply(1, "create", value="Trực ngày văn hóa 24/11/2026", manager=True)["lists"][0]["id"]
    dk.apply(1, "add", lid, "DungNgTP")
    dk.apply(1, "dates", lid, "2026-11-24|2026-11-24", manager=True)
    return lid


def test_create_save_final_delete():
    lid = dk.apply(1, "create", value="Chưa có ngày", manager=True)["lists"][0]["id"]
    with pytest.raises(ValueError):                       # chưa đặt ngày -> chưa tạo được cột
        dk.apply_table(1, "t_create", lid)
    lid = _list_with_dates()
    tb = dk.apply_table(1, "t_create", lid)["lists"][0]["table"]
    assert tb["title"] == "Trực ngày văn hóa 24/11/2026" and tb["days"] == ["2026-11-24"]
    assert [len(s["rows"]) for s in tb["shifts"]] == [5, 1, 2]
    tb["shifts"][0]["rows"][0] = ["DungNgTP"]
    tb["shifts"][1]["rows"][0] = ["AnhLVb", "thừa cột bị cắt"]
    tb = dk.apply_table(1, "t_save", lid, tb)["lists"][0]["table"]
    assert tb["shifts"][1]["rows"][0] == ["AnhLVb"]
    dk.apply_table(1, "t_final", lid)
    with pytest.raises(ValueError):                       # đã chốt: không sửa / xóa bảng / xóa danh sách
        dk.apply_table(1, "t_save", lid, tb)
    with pytest.raises(ValueError):
        dk.apply_table(1, "t_delete", lid)
    with pytest.raises(ValueError):
        dk.apply_table(1, "delete", lid)
    dk.apply_table(1, "t_unfinal", lid)                   # Bỏ chốt -> xóa được
    assert "table" not in dk.apply_table(1, "t_delete", lid)["lists"][0]
    dk.apply_table(1, "t_create", lid)
    assert all(x["id"] != lid for x in dk.apply_table(1, "delete", lid)["lists"])


def test_bad_table_rejected():
    lid = _list_with_dates()
    tb = dk.apply_table(1, "t_create", lid)["lists"][0]["table"]
    for bad in ({**tb, "title": " "}, {**tb, "days": ["2026-11-24", "2026-11-24"]}, {**tb, "days": ["24/11"]},
                {**tb, "shifts": []}, {**tb, "shifts": [{"name": "Ca 3", "rows": []}]}):
        with pytest.raises(ValueError):
            dk.apply_table(1, "t_save", lid, bad)


def test_xlsx_imports_into_holiday_tab(tmp_path):
    """Excel xuất ra phải đọc được bằng import Lịch trực lễ (dạng ĐÃ XẾP TÊN)"""
    import task_xep_lich as xl

    lid = _list_with_dates()
    tb = dk.apply_table(1, "t_create", lid)["lists"][0]["table"]
    tb["shifts"][0]["rows"][0], tb["shifts"][0]["rows"][1] = ["DungNgTP"], ["VuNTe"]
    tb["shifts"][1]["rows"][0] = ["AnhLVb"]
    tb["shifts"][2]["rows"][0] = ["TaoDV"]
    tb = dk.apply_table(1, "t_save", lid, tb)["lists"][0]["table"]
    path = tmp_path / "bang.xlsx"
    path.write_bytes(dk.table_xlsx(tb))
    blocks = xl.parse_holiday_file(str(path))
    assert len(blocks) == 1 and blocks[0]["mode"] == "assigned"
    names = blocks[0]["days"][0]["names"]
    assert blocks[0]["days"][0]["date"] == "2026-11-24"
    assert names[xl.HOL_CA1_ID] == ["DungNgTP", "VuNTe"] and names[xl.HOL_CA2_ID] == ["AnhLVb"]
    assert names[xl.HOL_RESERVE_ID] == ["TaoDV"]


def test_columns_sorted_by_date():
    """Cột lộn thứ tự (vd thêm lại ngày đã xóa) -> lưu theo thứ tự ngày, tên đi theo cột"""
    lid = _list_with_dates()
    tb = dk.apply_table(1, "t_create", lid)["lists"][0]["table"]
    tb["days"] = ["2026-11-26", "2026-11-24", "2026-11-25"]
    for s in tb["shifts"]:
        s["rows"] = [["", "", ""] for _ in s["rows"]]
    tb["shifts"][0]["rows"][0] = ["C26", "A24", "B25"]
    tb = dk.apply_table(1, "t_save", lid, tb)["lists"][0]["table"]
    assert tb["days"] == ["2026-11-24", "2026-11-25", "2026-11-26"]
    assert tb["shifts"][0]["rows"][0] == ["A24", "B25", "C26"]


def test_title_dates():
    assert dk.title_dates("Trực lễ ngày văn hóa 24/11/2026") == ("2026-11-24", "2026-11-24")
    assert dk.title_dates("Trực lễ văn hóa 2025 từ 24/11 - 26/11/2026") == ("2026-11-24", "2026-11-26")
    assert dk.title_dates("Trực 24 – 26/11/2026") == ("2026-11-24", "2026-11-26")
    assert dk.title_dates("Trực Tết 30/12 đến 02/01/2027") == ("2026-12-30", "2027-01-02")
    assert dk.title_dates("Trực Tết 2027") is None
    assert dk.title_dates("Sai 31/02/2026") is None
    lid = dk.apply(1, "create", value="Trực lễ 24/11/2026", manager=True)["lists"][0]["id"]
    lst = dk.apply(1, "title", lid, "Trực lễ từ 24/11 - 26/11/2026", manager=True)["lists"][0]
    assert (lst["from"], lst["to"]) == ("2026-11-24", "2026-11-26")


def test_create_table_uses_title_dates():
    """Danh sách cũ có 'Ngày trực' 10–16/11 nhưng tiêu đề ghi 24/11/2026 -> bảng chỉ 1 cột 24/11, Ngày trực sửa theo"""
    lid = dk.apply(1, "create", value="Ngày lễ văn hóa", manager=True)["lists"][0]["id"]
    dk.apply(1, "dates", lid, "2026-11-10|2026-11-16", manager=True)
    dk.apply(1, "title", lid, "Ngày lễ văn hóa", manager=True)
    data = dk.load(1)
    data["lists"][0]["title"] = "Ngày lễ văn hóa 24/11/2026"      # như danh sách tạo trước khi có đọc ngày từ tiêu đề
    dk._write(1, data)
    lst = dk.apply_table(1, "t_create", lid)["lists"][0]
    assert lst["table"]["days"] == ["2026-11-24"] and (lst["from"], lst["to"]) == ("2026-11-24", "2026-11-24")


def _push_env(monkeypatch, tmp_path, plan=None, finalized=False):
    """Giả lập Lịch trực lễ (không đụng cấu hình thật): ghi kế hoạch vào dict 'saved'"""
    import contextlib

    import task_xep_lich as xl
    from web import roster, server

    saved = {"plan": plan}
    monkeypatch.setattr(roster, "runtime", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(roster, "data_dir", lambda gid: tmp_path)
    monkeypatch.setattr(xl, "load_holiday_finalized", lambda p: ({}, "", {}) if finalized else None)
    monkeypatch.setattr(xl, "load_holiday_plan", lambda: saved["plan"] or {})
    monkeypatch.setattr(xl, "save_holiday_plan", lambda p: saved.update(plan=p))
    monkeypatch.setattr(xl, "sync_holidays", lambda dates: [])
    monkeypatch.setattr(server.db, "audit", lambda *a, **k: None)
    lid = _list_with_dates()
    tb = dk.apply_table(1, "t_create", lid)["lists"][0]["table"]
    tb["shifts"][0]["rows"][0] = ["DungNgTP"]
    tb["shifts"][1]["rows"][0] = ["AnhLVb"]
    tb = dk.apply_table(1, "t_save", lid, tb)["lists"][0]["table"]
    return server, xl, saved, tb


def test_push_to_holiday_plan(monkeypatch, tmp_path):
    server, xl, saved, tb = _push_env(monkeypatch, tmp_path)
    msg = server._dk_push_holiday({"id": 1}, 1, tb, False)
    assert "Lịch trực lễ (nháp)" in msg
    plan = saved["plan"]
    assert plan["mode"] == "assigned" and plan["title"] == tb["title"] and [x["date"] for x in plan["days"]] == ["2026-11-24"]
    assert plan["days"][0]["names"][xl.HOL_CA1_ID] == ["DungNgTP"] and plan["days"][0]["names"][xl.HOL_CA2_ID] == ["AnhLVb"]


def test_push_blocked_when_finalized(monkeypatch, tmp_path):
    server, _xl, saved, tb = _push_env(monkeypatch, tmp_path, finalized=True)
    with pytest.raises(ValueError):
        server._dk_push_holiday({"id": 1}, 1, tb, False)
    assert saved["plan"] is None


def test_push_asks_before_replacing_other_period(monkeypatch, tmp_path):
    from fastapi import HTTPException

    other = {"title": "Trực Tết", "mode": "count", "days": [{"date": "2099-02-10"}]}
    server, _xl, saved, tb = _push_env(monkeypatch, tmp_path, plan=other)
    with pytest.raises(HTTPException) as e:
        server._dk_push_holiday({"id": 1}, 1, tb, False)
    assert e.value.status_code == 409 and saved["plan"] is other
    server._dk_push_holiday({"id": 1}, 1, tb, True)                   # bấm đồng ý thay
    assert saved["plan"]["title"] == tb["title"]


def test_push_same_days_replaces_without_asking(monkeypatch, tmp_path):
    same = {"title": "bản cũ", "mode": "assigned", "days": [{"date": "2026-11-24"}]}
    server, _xl, saved, tb = _push_env(monkeypatch, tmp_path, plan=same)
    server._dk_push_holiday({"id": 1}, 1, tb, False)
    assert saved["plan"]["title"] == tb["title"]


def test_push_empty_table_rejected(monkeypatch, tmp_path):
    server, _xl, _saved, _tb = _push_env(monkeypatch, tmp_path)
    lid = dk.apply(1, "create", value="Trống 25/11/2026", manager=True)["lists"][0]["id"]
    empty = dk.apply_table(1, "t_create", lid)["lists"][0]["table"]
    with pytest.raises(ValueError):
        server._dk_push_holiday({"id": 1}, 1, empty, False)
