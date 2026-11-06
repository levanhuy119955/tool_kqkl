"""Ô 5a 'Trả lại cả phần sửa tay' (05/11): bước 1 lượt lập kế hoạch sáng + sổ ghi tool đã đổi gì.
Chạy: python -m pytest tests/test_restore_manual.py -q  (tại thư mục tool_kqkl). Không mở trình duyệt / tổng đài / CCS."""
import datetime
import types

import pytest

from web.tasks import cau_hinh_truc as t


class Stop(BaseException):      # dừng _plan ngay sau bước 1 (không bị 'except Exception' nuốt)
    pass


def run_step1(monkeypatch, *, force, pending, journal=None, restore="real", replan=False):
    calls, logs = [], []
    state = {**({"pending_restore": pending} if pending else {}), **({"tool_changes": journal} if journal else {})}
    monkeypatch.setattr(t, "load_state", lambda gid: state)
    monkeypatch.setattr(t, "_restore", lambda ctx, p, steps, reason="", only_tool=False: calls.append((reason, only_tool)) or "ok")
    monkeypatch.setattr(t, "_day_roster", lambda ctx, day: (_ for _ in ()).throw(Stop()))
    cfg = {"duty_restore_manual": t.RESTORE_MANUAL_OPTIONS[1 if force else 0]}
    ctx = types.SimpleNamespace(group_id=1, cfg=cfg, log=logs.append)
    with pytest.raises(Stop):
        t._plan(ctx, {}, {"restore": restore}, datetime.date(2026, 11, 5), replan=replan)
    return calls, "\n".join(logs)


def test_tat_khong_pending_khong_tra(monkeypatch):
    calls, log = run_step1(monkeypatch, force=False, pending=None)
    assert calls == [] and "Không có gì cần trả lại" in log


def test_bat_khong_pending_van_tra_toan_bo(monkeypatch):
    calls, log = run_step1(monkeypatch, force=True, pending=None)
    assert len(calls) == 1 and "sửa tay" in calls[0][0] and calls[0][1] is False
    assert "⚠" in log                                 # dòng tô vàng


def test_bat_co_pending_tra_1_lan_ghi_ca_2_ly_do(monkeypatch):
    calls, _ = run_step1(monkeypatch, force=True, pending={"what": ["ca tối"]})
    assert len(calls) == 1 and "ca tối" in calls[0][0] and "sửa tay" in calls[0][0] and calls[0][1] is False


def test_tat_co_pending_chi_tra_phan_tool(monkeypatch):
    calls, log = run_step1(monkeypatch, force=False, pending={"what": ["ca tối"]})
    assert len(calls) == 1 and calls[0][1] is True and "TẮT" in log


def test_tat_chi_co_so_ghi_ra_soat_van_tra(monkeypatch):
    calls, _ = run_step1(monkeypatch, force=False, pending=None, journal={"x": {"rows": ["1"]}})
    assert len(calls) == 1 and calls[0][1] is True and "rà soát" in calls[0][0]


def test_muc5_tat_thi_khong_tra(monkeypatch):
    calls, log = run_step1(monkeypatch, force=True, pending=None, restore="off")
    assert calls == [] and "[!]" in log


def test_lap_lai_giua_ngay_khong_tra(monkeypatch):
    calls, _ = run_step1(monkeypatch, force=True, pending={"what": ["ca tối"]}, replan=True)
    assert calls == []


def test_so_ghi_triet_tieu_va_dong_gio(monkeypatch):
    state = {}
    monkeypatch.setattr(t, "load_state", lambda gid: state)
    monkeypatch.setattr(t, "save_state", lambda gid, s: None)
    t._journal(1, "https://voipca/", "queue", "6803", ["D"], ["C"])       # tool thay C bằng D
    t._journal(1, "https://voipca", "queue", "6803", ["X"], [])           # tool thêm X ...
    t._journal(1, "https://voipca", "queue", "6803", [], ["X"])           # ... rồi gỡ X -> triệt tiêu
    t._journal(1, "https://voipca", "rows", "tg", ["5"], [])
    srv = state["tool_changes"]["https://voipca"]
    assert srv["queues"]["6803"] == {"added": ["D"], "removed": ["C"]} and srv["rows"] == ["5"]


def test_undo_chi_tra_phan_tool_giu_sua_tay():
    normal = ["A", "B", "C"]
    current = ["A", "B", "D", "E"]                     # tool: -C +D ; người sửa tay: +E
    assert t._undo_tool(current, {"added": ["D"], "removed": ["C"]}, normal) == ["A", "B", "E", "C"]
    # tool thêm người vốn có trong mặc định -> giữ; tool gỡ người ngoài mặc định -> không thêm lại
    assert t._undo_tool(["A", "B"], {"added": ["A"], "removed": ["Z"]}, normal) == ["A", "B"]
