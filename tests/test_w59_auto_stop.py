"""01/12: Work 59 – ô 'Hẹn giờ tắt' trên form Chạy.
Chạy: python -m pytest tests/test_w59_auto_stop.py -q  (tại thư mục tool_kqkl)."""
from datetime import datetime

import pytest

from web.tasks.chuyen_viec_59 import seconds_until


def test_seconds_until():
    now = datetime(2026, 12, 1, 8, 0)
    assert seconds_until("17:30", now) == 9.5 * 3600
    assert seconds_until("07:00", now) == 23 * 3600          # đã qua -> ngày mai
    with pytest.raises(ValueError):
        seconds_until("", now)
