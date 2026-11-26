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
    from web import server

    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(server, "_session", lambda request: None)     # trang công khai: không đăng nhập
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


def test_public_page_and_image_whitelist(gid, monkeypatch):
    from web import config_store, server

    monkeypatch.setattr(config_store, "_entry", lambda *a: {"data": {}})    # lịch cũ: không đọc CSDL thật

    today = datetime.date.today()
    nxt = today + datetime.timedelta(days=3)
    roster.publish_images(gid, "wnow", "week", "Tuần này", today.isoformat(), (today + datetime.timedelta(days=6)).isoformat(),
                          [("wnow_t7cn.png", "a", 1040)], _fake_render)
    roster.publish_images(gid, "wnext", "week", "Tuần sau", nxt.isoformat(), nxt.isoformat(),
                          [("wnext_t7cn.png", "b", 1040)], _fake_render)
    html = server.public_roster_page(None, gid).body.decode()
    # mục cũ (không parts) -> tiêu đề riêng từng ảnh theo ngày, không dùng nhãn chung
    assert f"Thứ 7 {today:%d/%m} – Chủ nhật" in html and "Đang áp dụng" in html and "Sắp tới" in html
    assert "wnext_t7cn.png" in html
    assert str(server.public_roster_image(gid, "wnow_t7cn.png").path).endswith("wnow_t7cn.png")
    (roster.publish_dir(gid) / "khac.png").write_bytes(b"x")
    for bad in ("khac.png", r"..\published.json", roster.PUBLISH_INDEX):
        with pytest.raises(HTTPException):
            server.public_roster_image(gid, bad)            # chỉ trả ảnh có trong mục lục


def test_parts_and_duty_from_roster_done(gid, monkeypatch):
    from web import config_store, server

    sat, sun = datetime.date(2026, 11, 14), datetime.date(2026, 11, 15)
    part = server._pub_part("w_t7cn.png", "t7cn", "T7 – CN", [sat, sun])
    assert part == {"file": "w_t7cn.png", "type": "t7cn", "title": "T7 – CN", "start": "2026-11-14", "end": "2026-11-15"}
    roster.publish_images(gid, "w", "week", "Tuần", sat.isoformat(), sun.isoformat(),
                          [("w_t7cn.png", "a", 1040)], _fake_render,
                          parts=[part, {**part, "file": "w_t2t6.png"}])                 # ảnh không vẽ -> bỏ part
    assert [p["file"] for p in roster.load_published(gid)["w"]["parts"]] == ["w_t7cn.png"]
    cfg = {"shifts": [{"id": "t7_som", "name": "Trực sớm Thứ 7 (7h30-11h30)", "kind": "early"},
                      {"id": "t7_sang", "name": "Thứ 7 hành chính sáng (8h-12h)", "kind": "am"},
                      {"id": "t7_ca4", "name": "Ca 4 Thứ 7 (12h-20h)", "kind": "ca4"}]}
    done = {"2026-11-14": {"t7_sang": ["AnhBTVd", "TaoDV"], "t7_som": ["AnhBTVd"], "t7_ca4": ["AnhLVb"], "_at": "x"},
            "2026-11-20": {"t7_ca4": ["Khac"]}}
    duty = server._pub_duty(cfg, done, "2026-11-14", "2026-11-15")
    assert duty == {"AnhBTVd": [["2026-11-14", "Trực sớm Thứ 7 (7h30-11h30)"]],     # trực sớm: không hiện thêm ca sáng
                    "TaoDV": [["2026-11-14", "Thứ 7 hành chính sáng (8h-12h)"]],
                    "AnhLVb": [["2026-11-14", "Ca 4 Thứ 7 (12h-20h)"]]}               # ngày ngoài ảnh (20/11) bị bỏ
    monkeypatch.setattr(config_store, "_entry", lambda *a: {"data": {"roster_done": done}})
    monkeypatch.setattr(server, "_pub_duty", lambda c, d, s_, e: duty if d is done else {})
    html = server.public_roster_page(None, gid).body.decode()
    assert '"AnhBTVd"' in html and "roster-data" in html and "</script>" in html


def test_old_entry_names_from_roster_done(gid, monkeypatch):
    """Lịch chốt trước 12/11 (mục lục không có parts) -> tên NV lấy từ roster_done để vẫn tìm được"""
    import json

    from web import config_store, server

    done = {"2026-11-14": {"t7_ca4": ["TaoDV"], "_at": "x", "_work": {}}, "2026-11-17": {"t26_som": ["AnhLVb"]},
            "2026-11-21": {"t7_ca4": ["Khac"]}}
    monkeypatch.setattr(config_store, "_entry", lambda *a: {"data": {"roster_done": done}})
    roster.publish_images(gid, "w20261109", "week", "Tuần cũ", "2026-11-14", "2026-11-20",
                          [("w20261109_t7cn.png", "a", 1040), ("w20261109_t2t6.png", "b", 1040)], _fake_render)
    html = server.public_roster_page(None, gid).body.decode()
    data = json.loads(html.split('type="application/json">')[1].split("</script>")[0].replace("<\\/", "</"))
    by_file = {x["file"]: x for x in data["items"]}
    assert list(by_file["w20261109_t7cn.png"]["duty"]) == ["TaoDV"]
    assert (by_file["w20261109_t7cn.png"]["start"], by_file["w20261109_t7cn.png"]["end"]) == ("2026-11-14", "2026-11-15")
    assert list(by_file["w20261109_t2t6.png"]["duty"]) == ["AnhLVb"]
    assert by_file["w20261109_t2t6.png"]["start"] == "2026-11-16"


def test_page_404_when_nothing_published(gid):
    from web import server

    with pytest.raises(HTTPException):
        server.public_roster_page(None, gid)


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


def test_republish_after_sync_picks_published_weeks(gid, monkeypatch):
    """Rà soát đồng bộ CCS đổi ngày Thứ 6 20/11/2026 -> vẽ lại ảnh tuần chốt từ Thứ 7 14/11 (đã có ảnh), có dòng ghi chú;
    ngày thuộc tuần chưa từng có ảnh -> bỏ qua"""
    import contextlib

    import task_xep_lich as xl
    from web import server

    roster.publish_images(gid, "w20261109", "week", "tuần", "2026-11-14", "2026-11-20", [("w20261109_t7cn.png", "a", 1040)],
                          _fake_render)
    calls = []
    monkeypatch.setattr(roster, "runtime", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(xl, "load_cfg", lambda: {})
    monkeypatch.setattr(xl, "load_done", lambda: {})
    monkeypatch.setattr(xl, "load_holiday_plan", lambda: {})
    monkeypatch.setattr(xl, "load_finalized", lambda cfg, base: ({"base": base}, {}, ""))
    monkeypatch.setattr(server, "_publish_week", lambda g, cfg, draft, work, monday, note="": calls.append((monday, draft["base"], note)) or True)
    out = server.republish_after_sync(1, gid, ["2026-11-20", "2026-12-02"])
    assert out == ["tuần 09/11"]
    assert calls[0][:2] == (datetime.date(2026, 11, 9), datetime.date(2026, 11, 13)) and calls[0][2].startswith("Cập nhật theo lịch CCS lúc")
    assert "⟳ x" in server._with_note("<body>A</body>", "x") and server._with_note("<body>A</body>", "") == "<body>A</body>"
