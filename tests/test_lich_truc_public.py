"""Trang xem lịch cho NV /lich-truc (công khai). Chạy: python -m pytest tests/test_lich_truc_public.py -q
(không mở Chrome – hàm vẽ ảnh được thay giả)."""
import datetime
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import HTTPException  # noqa: E402

from web import roster, settings  # noqa: E402


def _fake_render(html, path, width):
    Path(path).write_bytes(b"PNG" + html.encode())


@pytest.fixture
def gid(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)
    return 7


def test_publish_overwrite_and_prune(gid):
    today = datetime.date.today()
    old = (today - datetime.timedelta(days=500)).isoformat()
    roster.publish_images(gid, "wold", "week", "cũ", old, old, [("wold_t7cn.png", "a", 1040)], _fake_render)
    roster.publish_images(gid, "w1", "week", "tuần", today.isoformat(), today.isoformat(),
                          [("w1_t7cn.png", "x", 1040)], _fake_render)
    roster.publish_images(gid, "w1", "week", "tuần", today.isoformat(), today.isoformat(),
                          [("w1_t7cn.png", "y", 1040)], _fake_render)       # chốt lại -> ghi đè
    index = roster.load_published(gid)
    folder = roster.publish_dir(gid)
    assert list(index) == ["w1"] and not (folder / "wold_t7cn.png").exists()   # mục quá ~13 tháng bị dọn
    assert (folder / "w1_t7cn.png").read_bytes() == b"PNGy"
    assert not list(folder.glob("*.tmp*"))


def test_public_page_and_image_whitelist(gid):
    from web import server

    today = datetime.date.today()
    nxt = today + datetime.timedelta(days=3)
    roster.publish_images(gid, "wnow", "week", "Tuần này", today.isoformat(), (today + datetime.timedelta(days=6)).isoformat(),
                          [("wnow_t7cn.png", "a", 1040)], _fake_render)
    roster.publish_images(gid, "wnext", "week", "Tuần sau", nxt.isoformat(), nxt.isoformat(),
                          [("wnext_t7cn.png", "b", 1040)], _fake_render)
    html = server.public_roster_page(gid).body.decode()
    assert "Tuần này" in html and "đang áp dụng" in html and "sắp tới" in html and "wnext_t7cn.png" in html
    assert str(server.public_roster_image(gid, "wnow_t7cn.png").path).endswith("wnow_t7cn.png")
    (roster.publish_dir(gid) / "khac.png").write_bytes(b"x")
    for bad in ("khac.png", "..\published.json", roster.PUBLISH_INDEX):
        with pytest.raises(HTTPException):
            server.public_roster_image(gid, bad)            # chỉ trả ảnh có trong mục lục


def test_page_404_when_nothing_published(gid):
    from web import server

    with pytest.raises(HTTPException):
        server.public_roster_page(gid)


def test_rechot_unchanged_keeps_finalize_time(monkeypatch):
    import task_xep_lich as xl

    store = {}
    monkeypatch.setattr(xl, "read_config", lambda: store)
    monkeypatch.setattr(xl, "update_config", lambda v: store.update(v))
    day = (datetime.date.today() + datetime.timedelta(days=3)).isoformat()
    xl.save_done({(day, "pm"): ["TaoDV"]})
    store[xl.DONE_KEY][day]["_at"] = "08:00 01/01/2026"
    xl.save_done({(day, "pm"): ["TaoDV"]})                      # chốt lại y nguyên (để vẽ ảnh /lich-truc)
    assert store[xl.DONE_KEY][day]["_at"] == "08:00 01/01/2026"
    xl.save_done({(day, "pm"): ["TaoDV", "AnhLVb"]})            # có đổi -> lúc chốt mới
    assert store[xl.DONE_KEY][day]["_at"] != "08:00 01/01/2026"
