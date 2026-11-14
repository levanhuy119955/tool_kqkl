"""14/11: Báo cáo đầu ngày T7 chia hồ sơ 59 cho Acc ca ngày (đã ngắt 0%) thay vì nhóm Gọi theo lịch – vì lượt Báo cáo
không được nạp Lịch đã chốt (roster_*). Chạy: python -m pytest tests/test_bao_cao_roster_inject.py -q (tại tool_kqkl)."""
import types

from web import config_store
from web.runner.manager import RunManager


def test_bao_cao_ngay_gets_roster(monkeypatch):
    base = {"bao_cao_ngay": {"x": 1}, "xep_lich": {"roster_done": {"d": 1}, "roster_cfg": {"c": 1}, "other": 2},
            "kiem_tra_tldu": {}}
    monkeypatch.setattr(config_store, "get_effective_config",
                        lambda uid, gid, tid: {"config": dict(base.get(tid, {})), "secrets": {}})
    eff = RunManager._build_run_config(None, 1, types.SimpleNamespace(id="bao_cao_ngay"), 1)
    assert eff["config"]["roster_done"] == {"d": 1} and eff["config"]["roster_cfg"] == {"c": 1}
    assert "other" not in eff["config"]
