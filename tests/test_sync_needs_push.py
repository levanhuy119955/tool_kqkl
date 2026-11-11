"""11/11: Rà soát chỉ sửa Lịch đã chốt theo CCS khi ngày đó đã 'Nhập lên CCS' sau lần ✔ Chốt gần nhất.
Chạy: python -m pytest tests/test_sync_needs_push.py -q  (tại thư mục tool_kqkl). Không mở trình duyệt / CCS."""
import datetime
import json

from web import settings
from web.tasks import cau_hinh_truc as duty
from web.tasks import xep_lich


def test_pushed_since_final(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)
    folder = tmp_path / "groups" / "1" / "xep_lich"
    folder.mkdir(parents=True)
    rec = {"_at": "12:00 11/11/2026"}
    assert not duty._pushed_since_final(1, "2026-11-14", rec)            # chưa nhập bao giờ
    (folder / "roster_pushed.json").write_text(json.dumps({"2026-11-14": "2026-11-10T09:00"}), encoding="utf-8")
    assert not duty._pushed_since_final(1, "2026-11-14", rec)            # nhập trước lần chốt
    item = {"date": datetime.date(2026, 11, 14)}
    bad = {"date": datetime.date(2026, 11, 15)}
    xep_lich._mark_pushed(folder, [(item, "ok"), (bad, "ok"), (bad, "LỖI abc")])
    assert duty._pushed_since_final(1, "2026-11-14", rec)                # nhập sau lần chốt
    assert not duty._pushed_since_final(1, "2026-11-15", rec)            # có ô lỗi -> chưa tính là đã nhập
    assert not duty._pushed_since_final(1, "2026-11-14", {})   # thiếu _at
