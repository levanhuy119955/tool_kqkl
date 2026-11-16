"""Tự nhập Google Sheet lần đầu mở tab (web/sheet_import.py). Chạy: python -m pytest tests/test_sheet_import.py -q"""
import json
import threading

from web import sheet_import as si


def run_sync(monkeypatch, tmp_path, run):
    started = []

    class SyncThread:                       # chạy luôn trong test thay vì luồng nền
        def __init__(self, target, **_):
            self.target = target

        def start(self):
            started.append(1)
            self.target()
    monkeypatch.setattr(threading, "Thread", SyncThread)
    monkeypatch.setattr(si, "_importer", lambda kind: (lambda gid: tmp_path, run))
    return started


def test_imports_once_then_silent(monkeypatch, tmp_path):
    started = run_sync(monkeypatch, tmp_path, lambda gid: "ghi 5 Thứ 7")
    assert "Đang nhập" in si.status_text("thu7", 1)
    assert json.loads((tmp_path / "sheet_import.json").read_text(encoding="utf-8"))["ok"] is True
    assert si.status_text("thu7", 1) == "" and len(started) == 1


def test_failure_waits_before_retry(monkeypatch, tmp_path):
    def boom(gid):
        raise RuntimeError("HTTP 403")
    started = run_sync(monkeypatch, tmp_path, boom)
    si.status_text("ns", 1)
    assert "HTTP 403" in si.status_text("ns", 1) and len(started) == 1


def test_other_groups_never_import(monkeypatch, tmp_path):
    started = run_sync(monkeypatch, tmp_path, lambda gid: "x")
    assert si.status_text("thu7", 2) == "" and not started
