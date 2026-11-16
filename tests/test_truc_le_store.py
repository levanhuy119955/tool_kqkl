"""Đăng ký trực lễ (web/truc_le_store.py). Chạy: python -m pytest tests/test_truc_le_store.py -q"""
import pytest

from web import settings, truc_le_store as dk


@pytest.fixture(autouse=True)
def tmp_root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)


def test_open_register_lock():
    with pytest.raises(ValueError):                       # NV không tạo được danh sách
        dk.apply(1, "create", value="Trực Tết 2027")
    lid = dk.apply(1, "create", value="Trực Tết 2027", manager=True)["lists"][0]["id"]
    dk.apply(1, "add", lid, "TuanTT", ip="10.0.0.5")
    with pytest.raises(ValueError):                       # trùng (không phân biệt hoa thường)
        dk.apply(1, "add", lid, "tuantt")
    with pytest.raises(ValueError):                       # acc sai dạng
        dk.apply(1, "add", lid, "Tuấn T T")
    with pytest.raises(ValueError):                       # NV không khóa được
        dk.apply(1, "lock", lid)
    data = dk.apply(1, "lock", lid, manager=True)
    assert data["lists"][0]["open"] is False and [n["acc"] for n in data["lists"][0]["names"]] == ["TuanTT"]
    with pytest.raises(ValueError):                       # đã khóa: NV không đăng ký / bỏ tên được
        dk.apply(1, "add", lid, "AnNV")
    with pytest.raises(ValueError):
        dk.apply(1, "remove", lid, "TuanTT")
    data = dk.apply(1, "remove", lid, "TuanTT", manager=True)    # người quản lý vẫn sửa được
    assert data["lists"][0]["names"] == [] and data["log"][0]["ip"] == ""
    dk.apply(1, "title", lid, "Trực 30/4", manager=True)
    assert dk.load(1)["lists"][0]["title"] == "Trực 30/4"
    assert dk.apply(1, "delete", lid, manager=True)["lists"] == []
