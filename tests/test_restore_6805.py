"""14/11: ô 'Trả lại cả phần sửa tay' Bật -> 6805 (hàng đợi chính P2) cũng trả phần Phòng 1: gỡ SML P1 thêm tay, giữ SML P2.
Chạy: python -m pytest tests/test_restore_6805.py -q  (tại thư mục tool_kqkl). Chỉ dữ liệu giả."""
import types

import web.tasks.cau_hinh_truc as m


class FakeSrv:
    name = base = "voipca"

    def __init__(self, queues):
        self.queues, self.written = queues, {}

    def read_queue(self, q):
        return list(self.queues.get(q, []))

    def write_queue(self, q, smls):
        self.written[q] = list(smls)


def _run(monkeypatch, queues, only_tool=False):
    srv = FakeSrv(queues)
    monkeypatch.setattr(m, "_check_pbx", lambda *a, **k: None)
    monkeypatch.setattr(m, "_real", lambda steps, key: False)
    monkeypatch.setattr(m, "_title", lambda *a, **k: None)
    monkeypatch.setattr(m, "_remember", lambda *a, **k: None)
    monkeypatch.setattr(m, "load_state", lambda gid: {})
    monkeypatch.setattr(m, "_for_each_server", lambda ctx, p, real, apply, work, record=True: work(srv))
    ctx = types.SimpleNamespace(cfg={}, group_id=1, log=lambda *a, **k: None)
    p = {"queues": ["6801"], "p2_queues": [{"q": "6805", "add": False}, {"q": "6901", "add": True}],
         "p1_smls": {"7601", "3297"}, "normal_queues": {"6801": ["7601", "3297"], "6901": ["9001", "7601", "3297"]},
         "timegroup": "", "normal_rows": {}, "servers": ["voipca"]}
    m._restore(ctx, p, {}, only_tool=only_tool)
    return srv.written


def test_6805_drops_manual_p1_keeps_p2(monkeypatch):
    w = _run(monkeypatch, {"6801": ["7601", "3297"], "6805": ["5001", "7601", "3297", "5002"],
                           "6901": ["9001", "7601", "3297"]})
    assert w["6805"] == ["5001", "5002"]


def test_6805_without_p1_unchanged(monkeypatch):
    w = _run(monkeypatch, {"6801": ["7601"], "6805": ["5001", "5002"], "6901": ["9001"]})
    assert w["6805"] == ["5001", "5002"]
    assert w["6901"] == ["9001", "7601", "3297"]
