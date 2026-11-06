"""Tổng quan v2 (05/11): biểu đồ nhỏ, tên rút gọn, Lịch hôm nay gộp lượt xong, bảng task.
Chạy: python -m pytest tests/test_home_view.py -q  (tại thư mục tool_kqkl). Không đọc CSDL / lịch thật."""
from datetime import datetime, timedelta

from web import home_view as hv


def test_spark_path_7_diem_va_duong_phang():
    p = hv._spark_path([0, 2, 4, 1, 0, 3, 5])
    assert len(p["xs"]) == 7 and p["xs"][0] == 0 and p["xs"][-1] == 200
    assert p["line"].startswith("M0.0 27") and p["area"].endswith("Z")
    flat = hv._spark_path([3] * 7)                      # toàn bằng nhau -> vẽ giữa khung, không chia 0
    assert "15.0" in flat["line"]


def test_short_bo_ngoac():
    assert hv._short("Tự động cấu hình trực (tổng đài, ca chiều, Work 59)") == "Tự động cấu hình trực"
    assert hv._short("kiểm tra SML Ca 4 (Từ thứ 2 - 6: 12h - 21h00)") == "kiểm tra SML Ca 4"


def _run(rid, status, hh, task="t1", **kw):
    at = datetime(2026, 11, 5, hh, 0, tzinfo=hv.VN).isoformat()
    return {"id": rid, "task_id": task, "status": status, "ended_at": at if status not in hv.ACTIVE else None,
            "started_at": at, "created_at": at, "summary": kw.get("summary", ""), "error": kw.get("error", "")}


def test_timeline_gop_luot_xong_tach_luot_loi():
    today = datetime(2026, 11, 5).date()
    now = datetime(2026, 11, 5, 12, 0, tzinfo=hv.VN)
    runs = [_run(5, "completed", 11), _run(4, "failed", 10, error="CCS lỗi"), _run(3, "completed", 9), _run(2, "running", 8, "t2")]
    later = [{"task_id": "t1", "name": "Task 1 – lượt 13:00 (x)", "at": datetime(2026, 11, 5, 13, 0), "left": "còn 1 giờ"},
             {"task_id": "t1", "name": "Task 1", "at": datetime(2026, 11, 6, 8, 0), "left": ""}]
    tl = hv._timeline(runs, later, {"t1": "Task 1", "t2": "Task 2"}, today, now)
    kinds = [(e["time"], e["kind"]) for e in tl["done"]]
    assert kinds == [("08:00", "going"), ("10:00", "err"), ("11:00", "ok")]      # 2 lượt xong gộp 1 dòng (lượt cuối 11:00)
    assert "2 lượt xong" in tl["done"][-1]["text"] and "CCS lỗi" in tl["done"][1]["text"]
    assert [e["title"] for e in tl["later"]] == ["Task 1 – lượt 13:00"]           # chỉ việc hôm nay, bỏ ngoặc


def test_task_rows_co_lich_chua_chay_va_lan_chay_toi(monkeypatch):
    from web import tasks

    monkeypatch.setattr(tasks, "task_catalog", lambda: {})
    today = datetime.now().date()
    cards = [{"task_id": "a", "name": "Task A", "state": "err", "items": [], "total": 0, "unit": "", "latest": "lỗi x",
              "runs": [{"status": "failed", "at": "09:00", "href": "/tasks/a?run=1"}]}]
    schedules = [{"task_id": "b", "enabled": False, "run_time": "08:00", "stop_time": ""},
                 {"task_id": "a", "enabled": True, "run_time": "08:00", "stop_time": "17:00"}]
    upcoming = [{"task_id": "a", "name": "Task A – lượt 10:00", "at": datetime.combine(today, datetime.min.time()) + timedelta(hours=23)}]
    rows = hv._task_rows(cards, schedules, upcoming, {"a": "Task A", "b": "Task B (x)"}, today)
    a, b = rows
    assert (a["task_id"], a["state"], a["schedule"], a["next"], a["next_what"]) == ("a", "err", "on", "23:00", "lượt 10:00")
    assert (b["name"], b["state"], b["schedule"], b.get("next")) == ("Task B", "idle", "off", None)
