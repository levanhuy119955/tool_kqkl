"""Chẩn đoán vì sao lịch hẹn giờ tự tạm dừng (CHỈ ĐỌC DB + log lượt chạy).
Chạy trên server:  python tools\\chan_doan_lich.py [acc] [từ_ngày]   (mặc định huylv 2026-11-06)
"""
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
print("Python:", sys.executable)
acc = sys.argv[1] if len(sys.argv) > 1 else "huylv"
since = sys.argv[2] if len(sys.argv) > 2 else "2026-11-06"
root = Path(os.environ.get("PROGRAMDATA") or "") / "PPC_Web"
print("DB:", root / "ppc_web.db", "tồn tại" if (root / "ppc_web.db").exists() else "KHÔNG CÓ")
c = sqlite3.connect(f"file:{(root / 'ppc_web.db').as_posix()}?mode=ro", uri=True)
c.row_factory = sqlite3.Row

print("\n== Tài khoản")
u = c.execute("SELECT id, acc, status, need_pwd_update, length(pwd_enc) AS pwd_len, last_login_at FROM users WHERE acc = ?",
              (acc,)).fetchone()
print(dict(u) if u else f"không có user {acc}")

print("\n== Lịch")
for r in c.execute("SELECT id, task_id, enabled, paused_reason, last_note FROM schedules ORDER BY id"):
    print(dict(r))

print(f"\n== Nhật ký từ {since} (tạm dừng / bắt xác minh / đăng nhập)")
for r in c.execute("""SELECT at, user_id, action, target, substr(detail, 1, 200) AS detail FROM audit
                      WHERE at >= ? AND action IN ('schedule_paused', 'force_reverify', 'login') ORDER BY id""", (since,)):
    print(dict(r))

# cùng biểu thức worker.py dùng để bật cờ need_pwd_update
rx = re.compile(r"(?i)(sai|không đúng|không hợp lệ).{0,35}(mật khẩu|password)|(mật khẩu|password).{0,35}(sai|không đúng|invalid)")
print(f"\n== Dòng log lượt chạy làm bật cờ 'sai mật khẩu' (từ {since})")
found = 0
for r in c.execute("SELECT id, task_id, user_id, status FROM runs WHERE created_at >= ? ORDER BY id", (since,)):
    log = root / "runs" / str(r["id"]) / "log.txt"
    if not log.exists():
        continue
    for line in log.open(encoding="utf-8", errors="replace"):
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if rx.search(str(item.get("text", ""))):
            found += 1
            print(f"#{r['id']} {r['task_id']} user={r['user_id']} {str(item.get('at'))[:19]}: {str(item.get('text'))[:200]}")
print("(không có)" if not found else f"-> {found} dòng")
