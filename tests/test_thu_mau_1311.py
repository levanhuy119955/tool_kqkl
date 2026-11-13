"""Thư mẫu CCS – cách nhận diện tiêu đề Mới (13/11/2026). Chạy: python -m pytest tests/test_thu_mau_1311.py -q"""
import json
import os
import subprocess
import sys
from pathlib import Path

from mail_ai import thu_mau

ROOT = Path(__file__).resolve().parents[1]
RMS = ("Trung tâm Chăm sóc khách hàng Bkav CA: Báo giá và hướng dẫn hoàn thiện thủ tục đăng ký dịch vụ chứng thực "
       "chữ ký số từ xa Bkav RemoteSigning")


def test_self_check():
    thu_mau._self_check()


def test_default_table_fixes_case_173732739():
    table = json.loads((ROOT / "mail_ai" / "thu_mau.default.json").read_text(encoding="utf-8"))
    assert len(table["works"]) == 70 and len(table["rows"]) >= 140
    row = thu_mau.match("Re: " + RMS, table)
    assert row and "MuaCKS" in row["labels"] and row["status"] == thu_mau.DUYET


def _run_core(tmp_path, mode, subject):
    """subject_rules đọc MAILAI_DATA_DIR / MAILAI_SUBJECT_MODE lúc import -> chạy tiến trình riêng"""
    (tmp_path / "thu_mau.json").write_text((ROOT / "mail_ai" / "thu_mau.default.json").read_text(encoding="utf-8"),
                                           encoding="utf-8")
    code = ("import json,sys; from mail_ai import subject_rules as s; r = s.match(sys.argv[1]); "
            "print(json.dumps({'labels': r and r['labels'], 'hint': s.hint(r)[:40]}, ensure_ascii=False))")
    env = {**os.environ, "MAILAI_DATA_DIR": str(tmp_path), "MAILAI_SUBJECT_MODE": mode, "PYTHONIOENCODING": "utf-8"}
    out = subprocess.run([sys.executable, "-c", code, subject], cwd=ROOT, env=env, capture_output=True, text=True,
                         encoding="utf-8", check=True).stdout
    return json.loads(out.strip().splitlines()[-1])


def test_switch_new_and_old(tmp_path):
    new = _run_core(tmp_path, "new", "RE: " + RMS)
    assert "MuaCKS" in new["labels"] and new["hint"].startswith("NGỮ CẢNH")
    old = _run_core(tmp_path, "old", "RE: " + RMS)     # cách cũ: bảng mẫu tiêu đề mặc định (đoạn chữ con)
    assert old["labels"] is not None


def test_new_subject_not_locked(tmp_path):
    table = {"works": ["64"], "rows": [{"subject": "Thư mới X của Bkav", "labels": ["KXL"], "status": "moi"}]}
    (tmp_path / "thu_mau.json").write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
    code = ("import json,sys; from mail_ai import subject_rules as s; r = s.match('Re: Thư mới X của Bkav'); "
            "print(json.dumps([r['labels'], r['_new'], s.outside(r, [{'category': 'MuaCKS'}])]))")
    env = {**os.environ, "MAILAI_DATA_DIR": str(tmp_path), "MAILAI_SUBJECT_MODE": "new", "PYTHONIOENCODING": "utf-8"}
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True,
                         encoding="utf-8", check=True).stdout
    assert json.loads(out.strip().splitlines()[-1]) == [[], True, []]   # tiêu đề Mới: không khóa nhóm, không chuyển NV
