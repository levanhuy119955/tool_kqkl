"""Đợt 0 – an toàn dữ liệu (báo cáo kiến trúc 11/11, BAO_CAO_KIEN_TRUC.md).
Chạy: python -m pytest tests/test_dot0_an_toan.py -q   (tại thư mục tool_kqkl; ~10 giây; không mở trình duyệt / CCS /
tổng đài; mọi file ghi vào thư mục tạm của pytest, không đụng C:\\ProgramData\\PPC_Web)."""
import json
import multiprocessing
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from web import settings  # noqa: E402
from web.tasks import cau_hinh_truc as duty  # noqa: E402


@pytest.fixture
def data_root(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)
    return tmp_path


# ---------- C1: state.json khóa + ghi nguyên tử ----------

def _bump_many(root, n):
    from web import settings as s
    from web.tasks import cau_hinh_truc as d

    s.DATA_ROOT = Path(root)
    for _ in range(n):
        with d.state_tx(1) as st:
            st["count"] = st.get("count", 0) + 1


def test_parallel_processes_do_not_lose_updates(data_root):
    ctx = multiprocessing.get_context("spawn")
    procs = [ctx.Process(target=_bump_many, args=(str(data_root), 40)) for _ in range(4)]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
        assert p.exitcode == 0
    assert duty.load_state(1)["count"] == 160          # trước 11/11: đọc-sửa-ghi chồng nhau làm mất bớt
    folder = duty.state_dir(1)
    assert not list(folder.glob("*.tmp"))                # không còn file tạm sót


def test_corrupt_state_falls_back_to_backup(data_root):
    duty.save_state(1, {"pending_restore": {"what": ["a"]}})
    duty.save_state(1, {"pending_restore": {"what": ["a"]}, "plan": {}})      # lần 2 -> có .bak = bản lần 1
    (duty.state_dir(1) / duty.STATE_FILE).write_text("{hỏng", encoding="utf-8")
    assert duty.load_state(1) == {"pending_restore": {"what": ["a"]}}         # không còn trả {} im lặng


def test_tx_error_writes_nothing(data_root):
    duty.save_state(1, {"keep": 1})
    with pytest.raises(RuntimeError):
        with duty.state_tx(1) as st:
            st["keep"] = 2
            raise RuntimeError("giữa chừng")
    assert duty.load_state(1) == {"keep": 1}


def test_nested_tx_same_thread_does_not_deadlock(data_root):
    with duty.state_tx(1) as outer:
        outer["a"] = 1
        with duty.state_tx(1) as inner:                 # vd _ledger_add gọi bên trong 1 khối khác
            inner["b"] = 2
    assert duty.load_state(1) == {"a": 1, "b": 2}       # khối lồng dùng chung bản đang sửa -> không mất phần nào


# ---------- C2: ghi sổ TRƯỚC khi đổi CCS ----------

def _ctx(cfg):
    return types.SimpleNamespace(group_id=1, cfg=cfg, log=lambda *a: None, stop_event=None, pause_event=None)


PAGE = types.SimpleNamespace(frame_locator=lambda *_: None)


def test_w59_reset_records_weekday_before_cut(data_root, monkeypatch):
    import datetime

    import task_chuyen_viec_59

    def receiving(page, frame, accs, log, stop, pause, percent="100"):
        if percent is None:
            return {a: "100" for a in accs}
        raise InterruptedError("Người dùng đã dừng tiến trình.")     # bấm Dừng đúng lúc đang ngắt

    monkeypatch.setattr(task_chuyen_viec_59, "enable_receiving", receiving)
    monkeypatch.setattr(duty, "_w59_candidates", lambda ctx: ["VuNTe", "HungNHH"])
    with pytest.raises(InterruptedError):
        duty._w59_reset(_ctx({"daily_day_accs": ["VuNTe", "HungNHH"]}), PAGE, datetime.date(2026, 11, 14), [], True, "mục 3")
    wk = duty.load_state(1)["w59_weekday"]
    assert wk["accs"] == {"VuNTe": "100", "HungNHH": "100"}           # Thứ 2 vẫn trả lại được
    assert "w59_reset_day" not in duty.load_state(1)                    # chưa ngắt xong -> mốc sau ngắt lại


def test_open_w59_records_before_open(data_root, monkeypatch):
    import task_chuyen_viec_59

    def receiving(*a, **k):
        raise InterruptedError("Người dùng đã dừng tiến trình.")

    monkeypatch.setattr(task_chuyen_viec_59, "enable_receiving", receiving)
    with pytest.raises(InterruptedError):
        duty._open_w59(_ctx({"daily_day_accs": ["PhuLV"]}), PAGE, ["AnhLVb", "PhuLV"], True, "mục 3")
    assert duty.load_state(1)["w59_opened"]["accs"] == ["AnhLVb"]       # acc ca ngày không ghi (như cũ)


# ---------- C3: Rà soát không đè lịch vừa ✔ Chốt ----------

def test_roster_patch_skips_refinalized_days():
    from web.runner.manager import _roster_patch_days

    done = {"2026-11-14": {"_at": "14:05 11/11/2026", "s1": ["A"]}, "2026-11-15": {"_at": "09:00 11/11/2026"}}
    patch = {"2026-11-14": {"_at": "09:00 11/11/2026", "s1": []},       # lượt đọc bản cũ, anh chốt lại lúc 14:05
             "2026-11-15": {"_at": "09:00 11/11/2026", "s1": ["B"]},
             "2026-11-16": {"_at": "09:00 11/11/2026"}}
    apply, stale = _roster_patch_days(done, patch)
    assert stale == ["2026-11-14"]
    assert set(apply) == {"2026-11-15", "2026-11-16"}


# ---------- C4: lượt xếp hàng sau khởi động lại có đủ cấu hình ----------

def test_build_run_config_merges_shared_keys(monkeypatch):
    from web import config_store
    from web.runner.manager import RunManager

    base = {"cau_hinh_truc": {"duty_x": 1}, "xep_lich": {"roster_done": {"d": 1}, "other": 2}}
    monkeypatch.setattr(config_store, "get_effective_config",
                        lambda uid, gid, tid: {"config": dict(base.get(tid, {})), "secrets": {}})
    task = types.SimpleNamespace(id="cau_hinh_truc")
    eff = RunManager._build_run_config(None, 1, task, 1)
    assert eff["config"] == {"duty_x": 1, "roster_done": {"d": 1}}    # có Lịch đã chốt, không kéo khóa lạ


def test_state_file_is_valid_json_after_save(data_root):
    duty.save_state(1, {"x": "Thứ 7"})
    raw = (duty.state_dir(1) / duty.STATE_FILE).read_text(encoding="utf-8")
    assert json.loads(raw) == {"x": "Thứ 7"}
