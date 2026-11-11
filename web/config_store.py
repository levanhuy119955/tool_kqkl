"""Lưu cấu hình phân tầng và bí mật đã mã hóa cho PPC Web."""

import json
from datetime import datetime, timedelta, timezone

from web import db, security, settings

SYSTEM_SCOPE_ID = "0"
GLOBAL_TASK_ID = "_system"


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def _decode_json(value, fallback):
    try:
        decoded = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return fallback
    return decoded


def _scope_id(scope, scope_id):
    if scope == "system":
        return SYSTEM_SCOPE_ID
    if scope not in {"group", "user"}:
        raise ValueError("Phạm vi cấu hình không hợp lệ.")
    try:
        value = str(int(scope_id))
    except (TypeError, ValueError) as exc:
        raise ValueError("Mã phạm vi cấu hình không hợp lệ.") from exc
    if int(value) <= 0:
        raise ValueError("Mã phạm vi cấu hình không hợp lệ.")
    return value


def _entry(scope, scope_id, task_id):
    with db.connect() as conn:
        row = conn.execute(
            """SELECT data_json, locked_keys_json, version, updated_at
               FROM config_entries WHERE scope = ? AND scope_id = ? AND task_id = ?""",
            (scope, _scope_id(scope, scope_id), task_id),
        ).fetchone()
    if not row:
        return {"data": {}, "locked_keys": [], "version": 0, "updated_at": ""}
    return {
        "data": _decode_json(row["data_json"], {}),
        "locked_keys": _decode_json(row["locked_keys_json"], []),
        "version": row["version"],
        "updated_at": row["updated_at"],
    }


def _layers(user_id, group_id, task_id):
    layers = [("system", SYSTEM_SCOPE_ID, GLOBAL_TASK_ID), ("system", SYSTEM_SCOPE_ID, task_id)]
    if group_id is not None:
        group = str(int(group_id))
        layers.extend([("group", group, GLOBAL_TASK_ID), ("group", group, task_id)])
    if user_id is not None:
        user = str(int(user_id))
        layers.extend([("user", user, GLOBAL_TASK_ID), ("user", user, task_id)])
    return layers


def _locked_by_higher(scope, scope_id, task_id, group_id=None):
    if scope == "system":
        return {}
    system_entries = [_entry("system", SYSTEM_SCOPE_ID, GLOBAL_TASK_ID)]
    if task_id != GLOBAL_TASK_ID:
        system_entries.append(_entry("system", SYSTEM_SCOPE_ID, task_id))
    locked = {}
    for entry in system_entries:
        for key in entry["locked_keys"]:
            locked[key] = "Hệ thống"
    if scope == "user" and group_id is not None:
        group_entries = [_entry("group", group_id, GLOBAL_TASK_ID)]
        if task_id != GLOBAL_TASK_ID:
            group_entries.append(_entry("group", group_id, task_id))
        for entry in group_entries:
            for key in entry["locked_keys"]:
                locked.setdefault(key, "Nhóm")
    return locked


def get_effective_config(user_id, group_id, task_id):
    values = {}
    sources = {}
    secret_records = {}
    locked = {}
    locked_rank = {}
    scope_rank = {"system": 0, "group": 1, "user": 2}
    layers = _layers(user_id, group_id, task_id)
    with db.connect() as conn:
        for scope, scope_id, layer_task in layers:
            row = conn.execute(
                """SELECT data_json, locked_keys_json FROM config_entries
                   WHERE scope = ? AND scope_id = ? AND task_id = ?""",
                (scope, scope_id, layer_task),
            ).fetchone()
            if not row:
                continue
            data = _decode_json(row["data_json"], {})
            label = {"system": "Hệ thống", "group": "Nhóm", "user": "Cá nhân"}[scope]
            for key, value in data.items():
                if locked_rank.get(key, scope_rank[scope]) < scope_rank[scope]:
                    continue
                values[key] = value
                sources[key] = label
            secret_rows = conn.execute(
                """SELECT name, value_enc, updated_at FROM secrets
                   WHERE scope = ? AND scope_id = ?""",
                (scope, scope_id),
            ).fetchall()
            for secret_row in secret_rows:
                if locked_rank.get(secret_row["name"], scope_rank[scope]) < scope_rank[scope]:
                    continue
                secret_records[secret_row["name"]] = (
                    secret_row["value_enc"],
                    scope,
                    scope_id,
                    label,
                    secret_row["updated_at"],
                )
            for key in _decode_json(row["locked_keys_json"], []):
                if key not in locked_rank or scope_rank[scope] < locked_rank[key]:
                    locked[key] = label
                    locked_rank[key] = scope_rank[scope]
    secrets = {}
    secret_sources = {}
    secret_metadata = {}
    from web.tasks import task_catalog

    task = task_catalog().get(task_id)
    allowed_secrets = {
        field.key for field in (task.config_schema if task else ()) if field.type == "secret"
    }
    services = set(task.services if task else ())
    service_secrets = {
        "ai": {"gemini_api_key", "openai_api_key"},
        "mysql": {"mysql_pass"},
        "ejbca": {"cert_password", "ejbca_login_p12", "ejbca_login_password"},     # ⚙ Cấu hình chung → Chứng thư số
        "pbx": {"pbx_password"},                                                    # ⚙ Cấu hình chung → Tổng đài
    }
    for service in services:
        allowed_secrets.update(service_secrets.get(service, set()))
    for name, (encrypted, _scope, _scope_id_value, _label, updated_at) in secret_records.items():
        if name in allowed_secrets:
            secrets[name] = security.decrypt_secret(encrypted)
            secret_sources[name] = _label
            try:
                changed = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
                date_label = changed.astimezone(timezone(timedelta(hours=7))).strftime("%d/%m %H:%M")
            except ValueError:
                date_label = ""
            secret_metadata[name] = {
                "set": True,
                "label": f"●●●● đã đặt (cập nhật {date_label})",
                "source": _label,
            }
    if values.get("staff_master"):
        from web import common_config

        common_config.apply_staff(values)        # ⚙ Cấu hình chung → Nhân sự: dựng lại danh bạ SML, acc Work 59, NV hậu kiểm, NV Xếp lịch
    return {
        "config": values,
        "secrets": secrets,
        "sources": sources,
        "secret_sources": secret_sources,
        "secret_metadata": secret_metadata,
        "locked": locked,
    }


def system_config():
    data = _entry("system", SYSTEM_SCOPE_ID, GLOBAL_TASK_ID)["data"]
    return {
        "max_concurrent_runs": max(1, int(data.get("max_concurrent_runs", settings.MAX_CONCURRENT_RUNS))),
        "run_hang_timeout_minutes": max(1, int(data.get("run_hang_timeout_minutes", settings.RUN_HANG_TIMEOUT_MINUTES))),
        "otp_timeout_seconds": max(1, int(data.get("otp_timeout_seconds", 300))),
    }


def get_scope_config(scope, scope_id, task_id, schema=(), group_id=None):
    scope_id = _scope_id(scope, scope_id)
    entry = _entry(scope, scope_id, task_id)
    locked_by = _locked_by_higher(scope, scope_id, task_id, group_id)
    result = []
    with db.connect() as conn:
        for field in schema:
            key = field["key"]
            secret = field.get("type") == "secret"
            value = None if secret else entry["data"].get(key, field.get("default"))
            if secret:
                row = conn.execute(
                    "SELECT updated_at FROM secrets WHERE scope = ? AND scope_id = ? AND name = ?",
                    (scope, scope_id, key),
                ).fetchone()
                updated_label = ""
                if row:
                    try:
                        changed = datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00"))
                        updated_label = changed.astimezone(timezone(timedelta(hours=7))).strftime("%d/%m %H:%M")
                    except ValueError:
                        updated_label = ""
                secret_state = {
                    "set": bool(row),
                    "updated_at": row["updated_at"] if row else "",
                    "label": f"●●●● đã đặt (cập nhật {updated_label})" if row else "",
                }
            else:
                secret_state = None
            result.append(
                {
                    **field,
                    "value": value,
                    "secret": secret_state,
                    "has_override": secret_state["set"] if secret_state else key in entry["data"],
                    "locked": key in locked_by,
                    "locked_by": locked_by.get(key, ""),
                    "locked_here": key in entry["locked_keys"],
                    "version": entry["version"],
                }
            )
    return {"scope": scope, "scope_id": scope_id, "task_id": task_id, "version": entry["version"], "fields": result}


def save_config(
    scope,
    scope_id,
    task_id,
    actor_id,
    values=None,
    secrets=None,
    remove_keys=(),
    locked_keys=None,
    group_id=None,
    note_prefix="",
):
    scope_id = _scope_id(scope, scope_id)
    values = dict(values or {})
    secrets = dict(secrets or {})
    remove_keys = set(remove_keys or ())
    changed_keys = set(values) | set(secrets) | remove_keys
    locked = _locked_by_higher(scope, scope_id, task_id, group_id)
    blocked = sorted(key for key in changed_keys if key in locked)
    if blocked:
        key = blocked[0]
        raise PermissionError(f"Mục “{key}” đang bị khóa ở phạm vi {locked[key]}.")

    updated_at = utc_now()
    existing_secret_names = _secret_names(scope, scope_id)
    descriptions = [f"sửa mục {key}" for key in sorted(set(values) | remove_keys)]
    descriptions.extend(f"đổi bí mật {key}" for key in sorted(secrets))
    descriptions.extend(f"xóa bí mật {key}" for key in sorted(remove_keys & existing_secret_names))
    note = note_prefix.strip()
    summary = ", ".join(descriptions)
    if note and summary:
        note = f"{note}: {summary}"
    elif summary:
        note = summary
    elif not note:
        note = "cập nhật khóa phạm vi"

    with db.connect() as conn:
        # đọc bản hiện tại + ghi trong CÙNG 1 giao dịch ghi: 2 người (hoặc lượt chạy lưu persist_keys) lưu cùng lúc
        # không đè mất phần của nhau (trước 11/11 đọc ở kết nối khác rồi mới ghi – H4 báo cáo kiến trúc)
        conn.execute("BEGIN IMMEDIATE")
        current = _entry_or_empty(conn, scope, scope_id, task_id)
        new_data = dict(current["data"])
        new_data.update(values)
        for key in remove_keys:
            new_data.pop(key, None)
        new_locked = current["locked_keys"] if locked_keys is None else sorted(set(locked_keys))
        conn.execute(
            """INSERT OR IGNORE INTO config_versions
               (scope, scope_id, task_id, version, data_json, locked_keys_json, changed_by, changed_at, note)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                scope,
                scope_id,
                task_id,
                current["version"],
                json.dumps(current["data"], ensure_ascii=False),
                json.dumps(current["locked_keys"], ensure_ascii=False),
                actor_id,
                updated_at,
                "Trạng thái trước lần cập nhật",
            ),
        )
        conn.execute(
            """INSERT INTO config_entries
               (scope, scope_id, task_id, data_json, locked_keys_json, version, updated_by, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(scope, scope_id, task_id) DO UPDATE SET
                 data_json = excluded.data_json,
                 locked_keys_json = excluded.locked_keys_json,
                 version = excluded.version,
                 updated_by = excluded.updated_by,
                 updated_at = excluded.updated_at""",
            (
                scope,
                scope_id,
                task_id,
                json.dumps(new_data, ensure_ascii=False),
                json.dumps(new_locked, ensure_ascii=False),
                current["version"] + 1,
                actor_id,
                updated_at,
            ),
        )
        for name, value in secrets.items():
            if not isinstance(value, str):
                raise ValueError(f"Bí mật “{name}” phải là chuỗi.")
            if value:
                conn.execute(
                    """INSERT INTO secrets(scope, scope_id, name, value_enc, updated_by, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?)
                       ON CONFLICT(scope, scope_id, name) DO UPDATE SET
                         value_enc = excluded.value_enc,
                         updated_by = excluded.updated_by,
                         updated_at = excluded.updated_at""",
                    (scope, scope_id, name, security.encrypt_secret(value), actor_id, updated_at),
                )
        for name in remove_keys:
            conn.execute(
                "DELETE FROM secrets WHERE scope = ? AND scope_id = ? AND name = ?",
                (scope, scope_id, name),
            )
        conn.execute(
            """UPDATE config_versions SET note = ?
               WHERE scope = ? AND scope_id = ? AND task_id = ? AND version = ?""",
            (note, scope, scope_id, task_id, current["version"]),
        )
        entry = _entry_from_connection(conn, scope, scope_id, task_id)
    if actor_id is not None:
        db.audit(actor_id, "config_saved", f"{scope}:{scope_id}:{task_id}", note)
    return entry


def _entry_or_empty(conn, scope, scope_id, task_id):
    """Như _entry nhưng trên kết nối đang có (trong giao dịch); chưa có dòng -> bản rỗng version 0"""
    row = conn.execute(
        "SELECT 1 FROM config_entries WHERE scope = ? AND scope_id = ? AND task_id = ?", (scope, scope_id, task_id)
    ).fetchone()
    if not row:
        return {"data": {}, "locked_keys": [], "version": 0, "updated_at": ""}
    return _entry_from_connection(conn, scope, scope_id, task_id)


def _entry_from_connection(conn, scope, scope_id, task_id):
    row = conn.execute(
        """SELECT data_json, locked_keys_json, version, updated_at
           FROM config_entries WHERE scope = ? AND scope_id = ? AND task_id = ?""",
        (scope, scope_id, task_id),
    ).fetchone()
    return {
        "data": _decode_json(row["data_json"], {}),
        "locked_keys": _decode_json(row["locked_keys_json"], []),
        "version": row["version"],
        "updated_at": row["updated_at"],
    }


def _secret_names(scope, scope_id):
    with db.connect() as conn:
        return {
            row["name"]
            for row in conn.execute(
                "SELECT name FROM secrets WHERE scope = ? AND scope_id = ?",
                (scope, scope_id),
            ).fetchall()
        }


def versions(scope, scope_id, task_id):
    scope_id = _scope_id(scope, scope_id)
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT v.version, v.changed_at, v.note, u.acc AS changed_by
               FROM config_versions v LEFT JOIN users u ON u.id = v.changed_by
               WHERE v.scope = ? AND v.scope_id = ? AND v.task_id = ?
               ORDER BY v.version DESC""",
            (scope, scope_id, task_id),
        ).fetchall()
    return [dict(row) for row in rows]


def _version_data(scope, scope_id, task_id, version):
    current = _entry(scope, scope_id, task_id)
    if current["version"] == version:
        return {"data": current["data"], "locked_keys": current["locked_keys"]}
    with db.connect() as conn:
        row = conn.execute(
            """SELECT data_json, locked_keys_json FROM config_versions
               WHERE scope = ? AND scope_id = ? AND task_id = ? AND version = ?""",
            (scope, _scope_id(scope, scope_id), task_id, version),
        ).fetchone()
    if not row:
        raise KeyError("Không tìm thấy phiên bản cấu hình.")
    return {
        "data": _decode_json(row["data_json"], {}),
        "locked_keys": _decode_json(row["locked_keys_json"], []),
    }


def compare_versions(scope, scope_id, task_id, first_version, second_version):
    first = _version_data(scope, scope_id, task_id, int(first_version))["data"]
    second = _version_data(scope, scope_id, task_id, int(second_version))["data"]
    return [
        {"key": key, "from": first.get(key), "to": second.get(key)}
        for key in sorted(set(first) | set(second))
        if first.get(key) != second.get(key)
    ]


def restore_version(scope, scope_id, task_id, version, actor_id, group_id=None):
    snapshot = _version_data(scope, scope_id, task_id, int(version))
    return save_config(
        scope,
        scope_id,
        task_id,
        actor_id,
        values=snapshot["data"],
        remove_keys=set(_entry(scope, scope_id, task_id)["data"]) - set(snapshot["data"]),
        locked_keys=snapshot["locked_keys"],
        group_id=group_id,
        note_prefix=f"Khôi phục từ phiên bản {int(version)}",
    )


def secret_status(scope, scope_id, name):
    scope_id = _scope_id(scope, scope_id)
    with db.connect() as conn:
        row = conn.execute(
            "SELECT updated_at FROM secrets WHERE scope = ? AND scope_id = ? AND name = ?",
            (scope, scope_id, name),
        ).fetchone()
    if not row:
        return {"set": False, "updated_at": ""}
    try:
        updated = datetime.fromisoformat(row["updated_at"].replace("Z", "+00:00"))
        date_label = updated.astimezone(timezone(timedelta(hours=7))).strftime("%d/%m %H:%M")
    except ValueError:
        date_label = ""
    return {"set": True, "updated_at": row["updated_at"], "label": f"●●●● đã đặt (cập nhật {date_label})"}
