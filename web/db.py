"""Truy cập SQLite cho đăng nhập, phân quyền và nhật ký nền tảng."""

import sqlite3
from contextlib import contextmanager

from web import settings


@contextmanager
def connect():
    settings.DATA_ROOT.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def initialize():
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY,
                acc TEXT NOT NULL UNIQUE COLLATE NOCASE,
                display_name TEXT NOT NULL,
                pwd_hash TEXT NOT NULL,
                pwd_salt TEXT NOT NULL,
                pwd_enc TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'locked', 'pending')),
                need_pwd_update INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                last_login_at TEXT
            );
            CREATE TABLE IF NOT EXISTS groups (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE COLLATE NOCASE,
                description TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS group_members (
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                PRIMARY KEY (group_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS group_task_perms (
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                task_id TEXT NOT NULL,
                can_use INTEGER NOT NULL DEFAULT 0,
                can_edit_config INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (group_id, task_id)
            );
            CREATE TABLE IF NOT EXISTS secrets (
                scope TEXT NOT NULL,
                scope_id TEXT NOT NULL,
                name TEXT NOT NULL,
                value_enc TEXT NOT NULL,
                updated_by INTEGER REFERENCES users(id),
                updated_at TEXT NOT NULL,
                PRIMARY KEY (scope, scope_id, name)
            );
            CREATE TABLE IF NOT EXISTS config_entries (
                scope TEXT NOT NULL CHECK (scope IN ('system', 'group', 'user')),
                scope_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                data_json TEXT NOT NULL DEFAULT '{}',
                locked_keys_json TEXT NOT NULL DEFAULT '[]',
                version INTEGER NOT NULL DEFAULT 0,
                updated_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (scope, scope_id, task_id)
            );
            CREATE TABLE IF NOT EXISTS config_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                scope TEXT NOT NULL,
                scope_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                data_json TEXT NOT NULL,
                locked_keys_json TEXT NOT NULL DEFAULT '[]',
                changed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                changed_at TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                UNIQUE (scope, scope_id, task_id, version)
            );
            CREATE INDEX IF NOT EXISTS idx_config_versions_lookup
                ON config_versions(scope, scope_id, task_id, version DESC);
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                csrf_token TEXT NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS login_attempts (
                id INTEGER PRIMARY KEY,
                acc TEXT NOT NULL COLLATE NOCASE,
                ip TEXT NOT NULL,
                attempted_at REAL NOT NULL,
                succeeded INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_login_attempts_time
                ON login_attempts(acc, ip, attempted_at);
            CREATE TABLE IF NOT EXISTS audit (
                id INTEGER PRIMARY KEY,
                at TEXT NOT NULL,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                action TEXT NOT NULL,
                target TEXT NOT NULL DEFAULT '',
                detail TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id),
                group_id INTEGER REFERENCES groups(id) ON DELETE SET NULL,
                task_id TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN (
                    'queued', 'running', 'paused', 'stopping', 'completed', 'failed', 'stopped'
                )),
                params_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                started_at TEXT,
                ended_at TEXT,
                last_log_at TEXT,
                pid INTEGER,
                summary TEXT NOT NULL DEFAULT '',
                error TEXT NOT NULL DEFAULT '',
                problems INTEGER NOT NULL DEFAULT 0,
                suspected_hung INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_runs_queue ON runs(status, created_at, id);
            CREATE INDEX IF NOT EXISTS idx_runs_user_task ON runs(user_id, task_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_runs_group_task ON runs(group_id, task_id, status);
            CREATE TABLE IF NOT EXISTS prompts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL UNIQUE,
                run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK (kind IN ('otp', 'confirm', 'choice', 'text')),
                message TEXT NOT NULL,
                options_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK (status IN ('open', 'answered', 'expired', 'cancelled')),
                answered_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_prompts_user_status
                ON prompts(user_id, status, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_prompts_run_status
                ON prompts(run_id, status);
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL DEFAULT '',
                link TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                read_at TEXT,
                ref_type TEXT NOT NULL DEFAULT '',
                ref_id TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_notifications_user_created
                ON notifications(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_notifications_unread
                ON notifications(user_id, read_at, created_at DESC);
            CREATE TABLE IF NOT EXISTS scoring_profile_versions (
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                profile_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                config_json TEXT NOT NULL,
                changed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
                changed_at TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (group_id, profile_id, version)
            );
            CREATE INDEX IF NOT EXISTS idx_scoring_profile_versions
                ON scoring_profile_versions(group_id, profile_id, version DESC);
            -- Quyền RIÊNG từng người theo task (ghi đè quyền của nhóm): NULL = theo nhóm, 1 = cho phép, 0 = chặn
            CREATE TABLE IF NOT EXISTS user_task_perms (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                task_id TEXT NOT NULL,
                can_use INTEGER,
                can_edit_config INTEGER,
                PRIMARY KEY (user_id, task_id)
            );
            -- Quyền thực tế của 1 thành viên trong 1 nhóm = quyền nhóm, có quyền riêng của người đó thì lấy quyền riêng.
            -- Mọi chỗ kiểm tra quyền dùng view này (không đọc thẳng group_task_perms)
            DROP VIEW IF EXISTS member_task_perms;
            CREATE VIEW member_task_perms AS
                SELECT gm.user_id AS user_id, gm.group_id AS group_id, p.task_id AS task_id,
                       COALESCE(o.can_use, p.can_use) AS can_use,
                       CASE WHEN COALESCE(o.can_use, p.can_use) = 1
                            THEN COALESCE(o.can_edit_config, p.can_edit_config) ELSE 0 END AS can_edit_config,
                       p.can_use AS group_can_use, p.can_edit_config AS group_can_edit,
                       o.can_use AS own_can_use, o.can_edit_config AS own_can_edit
                FROM group_members gm
                JOIN group_task_perms p ON p.group_id = gm.group_id
                LEFT JOIN user_task_perms o ON o.user_id = gm.user_id AND o.task_id = p.task_id;
            """
        )
        run_columns = {
            row["name"] for row in conn.execute("PRAGMA table_info(runs)").fetchall()
        }
        if "waiting_prompt_id" not in run_columns:
            conn.execute("ALTER TABLE runs ADD COLUMN waiting_prompt_id INTEGER")
        # ⏰ Hẹn giờ: lượt tạo bởi lịch (schedule_id) + người được xem / tải file của lượt (share_json = [user_id])
        if "schedule_id" not in run_columns:
            conn.execute("ALTER TABLE runs ADD COLUMN schedule_id INTEGER")
        if "parent_run_id" not in run_columns:          # lượt tự gọi từ lượt khác (vd tỷ lệ thấp -> kiểm tra)
            conn.execute("ALTER TABLE runs ADD COLUMN parent_run_id INTEGER")
        if "share_json" not in run_columns:
            conn.execute("ALTER TABLE runs ADD COLUMN share_json TEXT NOT NULL DEFAULT '[]'")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS schedules (
                id INTEGER PRIMARY KEY,
                task_id TEXT NOT NULL,
                group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
                enabled INTEGER NOT NULL DEFAULT 0,
                days TEXT NOT NULL DEFAULT '[]',
                run_time TEXT NOT NULL DEFAULT '08:00',
                stop_time TEXT NOT NULL DEFAULT '',
                skip_holidays INTEGER NOT NULL DEFAULT 1,
                retry_count INTEGER NOT NULL DEFAULT 1,
                retry_minutes INTEGER NOT NULL DEFAULT 10,
                params_json TEXT NOT NULL DEFAULT '{}',
                run_as_acc TEXT NOT NULL DEFAULT '',
                notify_accs TEXT NOT NULL DEFAULT '[]',
                created_by INTEGER REFERENCES users(id),
                updated_by INTEGER REFERENCES users(id),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                last_fire_key TEXT NOT NULL DEFAULT '',
                last_run_id INTEGER,
                retry_done INTEGER NOT NULL DEFAULT 0,
                last_note TEXT NOT NULL DEFAULT '',
                paused_reason TEXT NOT NULL DEFAULT '',
                UNIQUE (task_id, group_id)
            )"""
        )
        conn.execute("CREATE TABLE IF NOT EXISTS scheduler_state (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        if not conn.execute("SELECT 1 FROM groups LIMIT 1").fetchone():
            group_id = conn.execute(
                "INSERT INTO groups(name, description, created_at) VALUES (?, ?, datetime('now'))",
                (settings.DEFAULT_GROUP, "Nhóm mặc định PPC Web"),
            ).lastrowid
            conn.executemany(
                """INSERT OR IGNORE INTO group_task_perms(group_id, task_id, can_use, can_edit_config)
                   VALUES (?, ?, 1, 1)""",
                ((group_id, task_id) for task_id, _, _ in settings.TASK_CATALOG),
            )
        existing_groups = conn.execute("SELECT id FROM groups").fetchall()
        conn.executemany(
            """INSERT OR IGNORE INTO group_task_perms(group_id, task_id, can_use, can_edit_config)
               VALUES (?, ?, 0, 0)""",
            (
                (group["id"], task_id)
                for group in existing_groups
                for task_id, _, _ in settings.TASK_CATALOG
            ),
        )
        conn.execute("DELETE FROM sessions WHERE julianday(expires_at) <= julianday('now')")
        conn.execute("DELETE FROM login_attempts WHERE attempted_at < strftime('%s','now') - 86400")


def audit(user_id, action, target="", detail=""):
    from datetime import datetime, timezone

    with connect() as conn:
        conn.execute(
            "INSERT INTO audit(at, user_id, action, target, detail) VALUES (?, ?, ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(), user_id, action, target, detail),
        )
