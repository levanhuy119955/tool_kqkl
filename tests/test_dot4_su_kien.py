"""Đợt 4 – sự kiện WebSocket + khung log. Chạy: python -m pytest tests/test_dot4_su_kien.py -q
(không mở trình duyệt / server thật; JS chỉ kiểm bằng node --check)."""
import asyncio
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from web.runner.manager import RunManager  # noqa: E402


class _Loop:
    """Giả event loop: chạy ngay hàm được gửi sang"""
    def call_soon_threadsafe(self, fn, *args):
        fn(*args)


def _manager(admin_ids=(1,)):
    m = RunManager()
    m._refresh_access_cache = lambda: None
    m._admin_ids = set(admin_ids)
    return m


def test_log_lines_not_sent_to_update_channel():
    m = _manager()
    run_q, user_q = asyncio.Queue(maxsize=250), asyncio.Queue(maxsize=250)
    m._subscribers[7] = {(_Loop(), run_q)}               # tab đang xem log lượt #7
    m._user_subscribers[1] = {(_Loop(), user_q)}         # kênh chung /ws/updates của admin
    m._publish(7, {"type": "log", "text": "dòng 1"})
    m._publish(7, {"type": "status", "status": "completed"})
    assert run_q.qsize() == 2                            # người đang xem log vẫn nhận đủ
    assert user_q.qsize() == 1 and user_q.get_nowait()["type"] == "status"


def test_full_queue_keeps_status_and_prompt():
    q = asyncio.Queue(maxsize=3)
    for i in range(3):
        RunManager._enqueue_event(q, {"type": "log", "text": str(i)})
    RunManager._enqueue_event(q, {"type": "log", "text": "thừa"})          # đầy: bỏ dòng log mới
    RunManager._enqueue_event(q, {"type": "prompt", "prompt": {}})          # sự kiện quan trọng vẫn vào
    RunManager._enqueue_event(q, {"type": "status", "status": "completed"})
    types = [q.get_nowait()["type"] for _ in range(q.qsize())]
    assert types == ["log", "prompt", "status"]


@pytest.mark.skipif(not shutil.which("node"), reason="chưa cài node")
@pytest.mark.parametrize("name", ["app.js", "task7_editor.js"])
def test_js_syntax(name):
    subprocess.run(["node", "--check", str(ROOT / "web" / "static" / name)], check=True)


def test_log_counter_not_recounting_all_lines():
    src = (ROOT / "web" / "static" / "app.js").read_text(encoding="utf-8")
    assert 'querySelectorAll(".log-line").length' not in src  # đếm lại toàn bộ dòng sau mỗi dòng = chậm dần
