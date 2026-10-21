"""
Lịch sử kết quả chấm Task 7 / 7.1 (thiết kế: THIET_KE_BO_CHAM.md mục 3.9).

SQLite tại %APPDATA%\\PPC_Tool\\lich_su_cham.db - chỉ lưu chữ (thông tin cuộc gọi, NKXL, bóc băng, kết quả từng cột, điểm),
KHÔNG lưu file ghi âm. Mỗi lần chạy lưu kèm bản chụp cấu hình chấm lúc đó -> xuất lại Excel ra đúng như lần đầu.
Giữ 12 tháng (tự xóa phần cũ hơn), cửa sổ Lịch sử chấm hiện dung lượng và cho xóa bớt.
Lỗi ghi lịch sử không bao giờ làm hỏng việc chấm (nơi gọi bọc try).
"""
import os
import json
import sqlite3
import datetime
import threading

from app_config import get_persistent_data_dir

DB_NAME = "lich_su_cham.db"
KEEP_MONTHS = 12
_LOCK = threading.Lock()
_READY = set()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,           -- 'YYYY-MM-DD HH:MM:SS'
    task TEXT NOT NULL,                 -- task7 | task71
    profile_id TEXT, profile_name TEXT, profile_version INTEGER,
    profile_json TEXT,                  -- bản chụp cấu hình chấm lúc chạy
    period TEXT, model TEXT,
    excel_path TEXT, n_logs INTEGER DEFAULT 0, n_fail INTEGER DEFAULT 0, cost_vnd REAL DEFAULT 0,
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    url TEXT, acc TEXT, phone TEXT,
    call_time TEXT,                     -- 'YYYY-MM-DD HH:MM:SS' (có thể rỗng)
    evaluated_at TEXT NOT NULL,
    status TEXT,                        -- OK | AI_FAIL
    score INTEGER, grade TEXT,
    row_json TEXT NOT NULL              -- toàn bộ dòng kết quả (để xuất lại Excel)
);
CREATE INDEX IF NOT EXISTS ix_calls_run ON calls(run_id);
CREATE INDEX IF NOT EXISTS ix_calls_eval ON calls(evaluated_at);
CREATE INDEX IF NOT EXISTS ix_calls_time ON calls(call_time);
CREATE INDEX IF NOT EXISTS ix_calls_acc ON calls(acc);
CREATE INDEX IF NOT EXISTS ix_calls_phone ON calls(phone);
CREATE INDEX IF NOT EXISTS ix_calls_url ON calls(url);
CREATE INDEX IF NOT EXISTS ix_runs_started ON runs(started_at);
"""


def db_path(data_dir=None) -> str:
    return os.path.join(os.fspath(data_dir) if data_dir else get_persistent_data_dir(), DB_NAME)


def _conn(db_file=None) -> sqlite3.Connection:
    path = os.fspath(db_file) if db_file else db_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path, timeout=15)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA journal_mode = WAL")
    if path not in _READY:
        con.executescript(_SCHEMA)
        con.commit()
        _READY.add(path)
    return con


def _now() -> str:
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _dt_text(v) -> str:
    if isinstance(v, datetime.datetime):
        return v.strftime("%Y-%m-%d %H:%M:%S")
    return str(v or "")


# ==================== GHI ====================
def start_run(task: str, profile: dict, period: str = "", model: str = "", db_file=None) -> int:
    with _LOCK:
        con = _conn(db_file)
        try:
            cur = con.execute(
                "INSERT INTO runs (started_at, task, profile_id, profile_name, profile_version, profile_json, period, model) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (_now(), task, profile.get("id"), profile.get("ten"), int(profile.get("phien_ban") or 0),
                 json.dumps(profile, ensure_ascii=False), period, model))
            con.commit()
            return cur.lastrowid
        finally:
            con.close()


def add_call(run_id: int, row: dict, db_file=None) -> int:
    data = dict(row)
    data["call_time"] = _dt_text(data.get("call_time"))
    with _LOCK:
        con = _conn(db_file)
        try:
            cur = con.execute(
                "INSERT INTO calls (run_id, url, acc, phone, call_time, evaluated_at, status, score, grade, row_json) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, data.get("url"), data.get("acc"), data.get("phone"), data["call_time"], _now(),
                 data.get("status"), data.get("score"), data.get("grade"), json.dumps(data, ensure_ascii=False, default=str)))
            con.commit()
            return cur.lastrowid
        finally:
            con.close()


def finish_run(run_id: int, excel_path: str = None, cost_vnd: float = None, db_file=None):
    with _LOCK:
        con = _conn(db_file)
        try:
            n = con.execute("SELECT COUNT(*), SUM(CASE WHEN status = 'AI_FAIL' THEN 1 ELSE 0 END) FROM calls WHERE run_id = ?",
                            (run_id,)).fetchone()
            sets, vals = ["n_logs = ?", "n_fail = ?", "finished_at = ?"], [n[0] or 0, n[1] or 0, _now()]
            if excel_path is not None:
                sets.append("excel_path = ?")
                vals.append(excel_path)
            if cost_vnd is not None:
                sets.append("cost_vnd = ?")
                vals.append(float(cost_vnd))
            con.execute(f"UPDATE runs SET {', '.join(sets)} WHERE id = ?", vals + [run_id])
            con.commit()
        finally:
            con.close()


def set_excel_path(run_id: int, path: str, db_file=None):
    with _LOCK:
        con = _conn(db_file)
        try:
            con.execute("UPDATE runs SET excel_path = ? WHERE id = ?", (path, run_id))
            con.commit()
        finally:
            con.close()


# ==================== ĐỌC ====================
def _date_range(date_from: datetime.date, date_to: datetime.date):
    a = f"{date_from:%Y-%m-%d} 00:00:00" if date_from else "0000-00-00"
    b = f"{date_to:%Y-%m-%d} 23:59:59" if date_to else "9999-12-31"
    return a, b


def list_runs(date_from=None, date_to=None, task=None, acc=None, phone=None, limit=5000, db_file=None) -> list:
    """Các lần chạy (mới nhất trước). acc / phone: chỉ lần chạy có cuộc gọi của NV / SĐT đó"""
    a, b = _date_range(date_from, date_to)
    sql = ("SELECT id, started_at, finished_at, task, profile_id, profile_name, profile_version, period, model, excel_path, n_logs, "
           "n_fail, cost_vnd FROM runs WHERE started_at BETWEEN ? AND ?")
    args = [a, b]
    if task:
        sql += " AND task = ?"
        args.append(task)
    if acc:
        sql += " AND id IN (SELECT run_id FROM calls WHERE acc LIKE ?)"
        args.append(f"%{acc}%")
    if phone:
        sql += " AND id IN (SELECT run_id FROM calls WHERE phone LIKE ?)"
        args.append(f"%{phone}%")
    sql += " ORDER BY started_at DESC LIMIT ?"
    args.append(limit)
    con = _conn(db_file)
    try:
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def list_calls(date_from=None, date_to=None, by="eval", task=None, acc=None, phone=None, limit=20000, db_file=None) -> list:
    """Các cuộc đã chấm (chỉ các trường để hiện danh sách, nhẹ - giao diện tự phân trang). by: 'eval' lọc theo ngày chấm,
    'call' lọc theo ngày gọi"""
    a, b = _date_range(date_from, date_to)
    col = "c.call_time" if by == "call" else "c.evaluated_at"
    sql = ("SELECT c.id, c.run_id, c.url, c.acc, c.phone, c.call_time, c.evaluated_at, c.status, c.score, c.grade, "
           "r.task, r.profile_id, r.profile_name, r.profile_version FROM calls c JOIN runs r ON r.id = c.run_id "
           f"WHERE ({col} BETWEEN ? AND ?")
    args = [a, b]
    if by == "call":
        # Cuộc không có ngày gọi (file 7.1 đổi tên, không điền giờ): lọc theo ngày gọi thì xét theo ngày chấm
        sql += " OR (COALESCE(c.call_time, '') = '' AND c.evaluated_at BETWEEN ? AND ?)"
        args += [a, b]
    sql += ")"
    if task:
        sql += " AND r.task = ?"
        args.append(task)
    if acc:
        sql += " AND c.acc LIKE ?"
        args.append(f"%{acc}%")
    if phone:
        sql += " AND c.phone LIKE ?"
        args.append(f"%{phone}%")
    sql += f" ORDER BY {col} DESC LIMIT ?"
    args.append(limit)
    con = _conn(db_file)
    try:
        return [dict(r) for r in con.execute(sql, args).fetchall()]
    finally:
        con.close()


def get_run(run_id: int, db_file=None):
    """(thông tin lần chạy, cấu hình đã chụp, các dòng kết quả theo thứ tự chấm)"""
    con = _conn(db_file)
    try:
        run = con.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not run:
            raise KeyError(f"Không thấy lần chạy #{run_id}")
        rows = [json.loads(r["row_json"]) for r in
                con.execute("SELECT row_json FROM calls WHERE run_id = ? ORDER BY id", (run_id,)).fetchall()]
        run = dict(run)
        return run, json.loads(run.pop("profile_json") or "{}"), rows
    finally:
        con.close()


def get_calls(call_ids, db_file=None) -> list:
    """[(dòng kết quả, task, cấu hình đã chụp của lần chạy)] theo thứ tự id"""
    ids = [int(x) for x in call_ids]
    if not ids:
        return []
    con = _conn(db_file)
    try:
        ph = ",".join("?" * len(ids))
        out = []
        for r in con.execute(f"SELECT c.row_json, r.task, r.profile_json, r.profile_id, r.profile_version FROM calls c "
                             f"JOIN runs r ON r.id = c.run_id WHERE c.id IN ({ph}) ORDER BY c.id", ids).fetchall():
            out.append((json.loads(r["row_json"]), r["task"], json.loads(r["profile_json"] or "{}"),
                        (r["profile_id"], r["profile_version"])))
        return out
    finally:
        con.close()


def reviewed_urls(db_file=None) -> set:
    """Link ghi âm đã chấm xong (để Task 7 không bốc lại)"""
    con = _conn(db_file)
    try:
        return {r[0] for r in con.execute("SELECT DISTINCT url FROM calls WHERE status = 'OK' AND url LIKE 'http%'").fetchall()}
    finally:
        con.close()


def count_reviewed_month(year: int, month: int, db_file=None) -> int:
    con = _conn(db_file)
    try:
        return con.execute("SELECT COUNT(DISTINCT url) FROM calls WHERE status = 'OK' AND url LIKE 'http%' AND call_time LIKE ?",
                           (f"{year:04d}-{month:02d}-%",)).fetchone()[0] or 0
    finally:
        con.close()


# ==================== DỌN DẸP ====================
def delete_runs(run_ids, db_file=None):
    ids = [int(x) for x in run_ids]
    if not ids:
        return
    with _LOCK:
        con = _conn(db_file)
        try:
            ph = ",".join("?" * len(ids))
            con.execute(f"DELETE FROM calls WHERE run_id IN ({ph})", ids)
            con.execute(f"DELETE FROM runs WHERE id IN ({ph})", ids)
            con.commit()
            con.execute("VACUUM")
        finally:
            con.close()


def delete_older_than(months: int, db_file=None) -> int:
    """Xóa các lần chạy cũ hơn N tháng. Trả về số lần chạy đã xóa"""
    # Lùi đúng N tháng theo lịch (12 tháng = cùng ngày năm trước), không phải N x 30 ngày
    today = datetime.date.today()
    total = today.year * 12 + (today.month - 1) - int(months)
    y, m = divmod(total, 12)
    m += 1
    last_day = (datetime.date(y + (m == 12), m % 12 + 1, 1) - datetime.timedelta(days=1)).day
    cutoff = datetime.date(y, m, min(today.day, last_day)).strftime("%Y-%m-%d")
    con = _conn(db_file)
    try:
        ids = [r[0] for r in con.execute("SELECT id FROM runs WHERE started_at < ?", (cutoff,)).fetchall()]
    finally:
        con.close()
    delete_runs(ids, db_file=db_file)
    return len(ids)


def prune(db_file=None) -> int:
    """Gọi đầu mỗi lần chạy: tự xóa lịch sử quá KEEP_MONTHS tháng"""
    try:
        return delete_older_than(KEEP_MONTHS, db_file=db_file)
    except Exception:
        return 0


def db_size_bytes(db_file=None) -> int:
    try:
        return os.path.getsize(os.fspath(db_file) if db_file else db_path())
    except OSError:
        return 0
