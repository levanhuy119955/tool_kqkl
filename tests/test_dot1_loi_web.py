"""Đợt 1 – lõi web (báo cáo kiến trúc 11/11, BAO_CAO_KIEN_TRUC.md mục 2 H1–H5, M3–M4).
Chạy: python -m pytest tests/test_dot1_loi_web.py -q   (tại thư mục tool_kqkl; vài giây; CSDL tạm của pytest, không đụng
C:\\ProgramData\\PPC_Web, không mở trình duyệt / CCS)."""
import ast
import sys
import threading
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import app_config  # noqa: E402
from web import db, settings  # noqa: E402


@pytest.fixture
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DATA_ROOT", tmp_path)
    monkeypatch.setattr(settings, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(settings, "SECRET_KEY_PATH", tmp_path / "secret.key")
    db.initialize()
    return tmp_path


# ---------- H1: route Xếp lịch không chặn server ----------

def test_roster_routes_run_heavy_work_off_the_event_loop():
    """Mọi route async có 'with roster.runtime(...)' phải đặt khối đó trong hàm con chạy bằng asyncio.to_thread"""
    tree = ast.parse((ROOT / "web" / "server.py").read_text(encoding="utf-8"))
    bad = []
    for fn in tree.body:
        if not isinstance(fn, ast.AsyncFunctionDef):
            continue
        for st in fn.body:                       # chỉ xét câu lệnh trực tiếp của hàm async (không tính hàm con)
            for node in ast.walk(st):
                if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    break
                if isinstance(node, ast.With) and "roster.runtime" in ast.unparse(node.items[0].context_expr):
                    bad.append(f"{fn.name}:{node.lineno}")
    assert not bad, "roster.runtime chạy thẳng trong route async (chặn server): " + ", ".join(bad)


# ---------- H2: cấu hình Xếp lịch chỉ của luồng đang xử lý ----------

def test_scoped_overrides_invisible_to_other_threads(tmp_path):
    seen = {}

    def other_thread():
        seen["other"] = app_config._ov()

    with app_config.scoped_runtime_overrides({"roster_x": 1}, {}, tmp_path, tmp_path):
        assert app_config.read_config()["roster_x"] == 1
        t = threading.Thread(target=other_thread)
        t.start()
        t.join()
    assert seen["other"] is None                 # luồng khác của server không thấy cấu hình nhóm này
    assert app_config._ov() is None              # ra khỏi khối là hết


def test_worker_global_overrides_still_work(tmp_path):
    app_config.set_runtime_overrides({"k": "v"}, {}, tmp_path, tmp_path)
    try:
        assert app_config.read_config()["k"] == "v"
        with app_config.scoped_runtime_overrides({"k": "scoped"}, {}, tmp_path, tmp_path):
            assert app_config.read_config()["k"] == "scoped"
        assert app_config.read_config()["k"] == "v"
    finally:
        app_config.clear_runtime_overrides()


# ---------- H4: lưu cấu hình đồng thời không đè nhau ----------

def test_parallel_save_config_keeps_both_keys(temp_db):
    from web import config_store

    errors = []

    def saver(key):
        try:
            for i in range(15):
                config_store.save_config("group", "1", "cau_hinh_truc", None, values={f"{key}_{i}": i})
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=saver, args=(k,)) for k in ("a", "b", "c")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    assert not errors, errors
    data = config_store._entry("group", "1", "cau_hinh_truc")["data"]
    assert len(data) == 45                       # trước 11/11: 2 lần lưu chồng nhau làm mất khóa của nhau


# ---------- H5: khóa đăng nhập theo (tài khoản, máy) ----------

def test_lockout_by_account_and_ip(temp_db):
    from web import auth

    for _ in range(settings.LOGIN_FAILURE_LIMIT):
        auth._record_attempt("HuyLV", "10.0.0.9", False)
    assert auth.is_locked_out("HuyLV", "10.0.0.9")[0] is True      # máy gõ sai bị khóa
    assert auth.is_locked_out("HuyLV", "10.0.0.5")[0] is False     # HuyLV ở máy mình vẫn đăng nhập được


def test_lockout_ip_spraying_many_accounts(temp_db):
    from web import auth

    for i in range(settings.LOGIN_FAILURE_LIMIT * auth.IP_FAILURE_FACTOR):
        auth._record_attempt(f"acc{i}", "10.0.0.66", False)
    assert auth.is_locked_out("acc_moi", "10.0.0.66")[0] is True   # 1 máy thử nhiều tài khoản -> khóa máy đó
    assert auth.is_locked_out("acc_moi", "10.0.0.5")[0] is False


# ---------- M4: lỗi đọc ngày lễ không làm hẹn giờ chạy vào ngày lễ ----------

def test_holidays_read_error_keeps_last_list(monkeypatch):
    from web import common_config, scheduler

    monkeypatch.setattr(common_config, "load", lambda gid: {"holidays": ["2/9"]})
    assert scheduler._holidays(77) == ["2/9"]

    def boom(gid):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(common_config, "load", boom)
    assert scheduler._holidays(77) == ["2/9"]                    # trước 11/11: [] -> chạy cả ngày lễ


# ---------- C4 / M3 (bổ sung): không đổi hành vi khi không có gì để xóa ----------

def test_roster_patch_days_ignores_non_dict():
    from web.runner.manager import _roster_patch_days

    assert _roster_patch_days({}, {"2026-11-14": None}) == ({}, [])


def test_lockout_window_expires(temp_db, monkeypatch):
    from web import auth

    for _ in range(settings.LOGIN_FAILURE_LIMIT):
        auth._record_attempt("X", "1.1.1.1", False)
    future = time.time() + settings.LOGIN_LOCK_SECONDS + settings.LOGIN_FAILURE_WINDOW_SECONDS + 5
    monkeypatch.setattr(auth.time, "time", lambda: future)
    assert auth.is_locked_out("X", "1.1.1.1")[0] is False
