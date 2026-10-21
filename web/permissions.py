"""Kiểm tra quyền và thao tác quản trị người dùng, nhóm."""

from web import db, settings


def user_groups(user_id):
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT g.id, g.name FROM groups g
               JOIN group_members gm ON gm.group_id = g.id WHERE gm.user_id = ?
               ORDER BY g.name""",
            (user_id,),
        ).fetchall()
    return [dict(row) for row in rows]


def task_menu(user_id, is_admin=False, task_statuses=None):
    if not settings.TASK_CATALOG:
        return []
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT DISTINCT p.task_id FROM member_task_perms p
               WHERE p.user_id = ? AND p.can_use = 1""",
            (user_id,),
        ).fetchall()
    granted = {row["task_id"] for row in rows}
    if is_admin:
        granted.update(task_id for task_id, _, _ in settings.TASK_CATALOG)
    from web.tasks import task_catalog

    implementations = task_catalog()
    categories = {}
    for task_id, name, menu in settings.TASK_CATALOG:
        if task_id not in granted or (task_id == "demo" and not is_admin):
            continue
        spec = implementations.get(task_id)
        if spec and spec.admin_only and not is_admin:
            continue
        status = (task_statuses or {}).get(task_id, "idle")
        categories.setdefault(menu, []).append(
            {
                "id": task_id,
                "name": spec.name if spec else name,
                "phase": settings.TASK_PHASES[task_id],
                "available": spec is not None,
                "status": status,
                "supports_pause": spec.supports_pause if spec else False,
            }
        )
    if is_admin:
        categories.setdefault("Báo cáo", []).append(
            {
                "id": "demo",
                "name": implementations["demo"].name,
                "phase": 1,
                "available": True,
                "status": (task_statuses or {}).get("demo", "idle"),
                "supports_pause": True,
            }
        )
    return [{"name": name, "tasks": tasks} for name, tasks in categories.items()]


def require_admin(user):
    if not user or not user["is_admin"]:
        from fastapi import HTTPException

        raise HTTPException(status_code=403, detail="Bạn không có quyền quản trị.")


def list_users():
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT u.id, u.acc, u.display_name, u.is_admin, u.status, u.created_at,
                      u.last_login_at,
                      GROUP_CONCAT(g.name, ', ') AS group_names
               FROM users u
               LEFT JOIN group_members gm ON gm.user_id = u.id
               LEFT JOIN groups g ON g.id = gm.group_id
               GROUP BY u.id ORDER BY u.acc COLLATE NOCASE"""
        ).fetchall()
        permission_rows = conn.execute(
               """SELECT p.user_id, p.task_id,
                         MAX(p.group_can_use) AS group_use, MAX(p.group_can_edit * p.group_can_use) AS group_edit,
                         MAX(p.can_use) AS eff_use, MAX(p.can_edit_config) AS eff_edit,
                         GROUP_CONCAT(CASE WHEN p.group_can_use = 1 THEN g.id || ':' || g.name END, '|') AS via_groups
                  FROM member_task_perms p
                  JOIN groups g ON g.id = p.group_id
                  GROUP BY p.user_id, p.task_id"""
        ).fetchall()
        own_rows = conn.execute("SELECT user_id, task_id, can_use, can_edit_config FROM user_task_perms").fetchall()
        run_rows = conn.execute(
               """WITH ranked AS (
                      SELECT id, user_id, task_id, status, created_at,
                             ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY id DESC) AS position
                      FROM runs
                  )
                  SELECT id, user_id, task_id, status, created_at FROM ranked WHERE position <= 10
                  ORDER BY user_id, id DESC"""
        ).fetchall()
        audit_rows = conn.execute(
               """WITH ranked AS (
                      SELECT user_id, at, action,
                             ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY id DESC) AS position
                      FROM audit
                  )
                  SELECT user_id, at, action FROM ranked WHERE position <= 10
                  ORDER BY user_id, at DESC"""
        ).fetchall()
    users_by_id = {row["id"]: dict(row) for row in rows}
    task_names = {task_id: name for task_id, name, _menu in settings.TASK_CATALOG}
    perms = {(row["user_id"], row["task_id"]): row for row in permission_rows}
    own = {(row["user_id"], row["task_id"]): row for row in own_rows}
    status_labels = {"queued": "Đang chờ", "running": "Đang chạy", "paused": "Tạm dừng", "stopping": "Đang dừng",
                     "completed": "Hoàn tất", "failed": "Lỗi", "stopped": "Đã dừng"}
    for user in users_by_id.values():
        user["effective_tasks"] = []
        user["recent_audit"] = []
        user["recent_runs"] = []
        # Bảng quyền theo đúng thứ tự menu (nhóm Loại -> task): quyền nhóm, quyền riêng, quyền thực tế
        user["task_perms"] = []
        for task_id, name, menu in settings.TASK_CATALOG:
            row = perms.get((user["id"], task_id))
            mine = own.get((user["id"], task_id))
            own_use = mine["can_use"] if mine else None
            own_edit = mine["can_edit_config"] if mine else None
            group_use = bool(row and row["group_use"])
            group_edit = bool(row and row["group_edit"])
            eff_use = bool(row and row["eff_use"])
            eff_edit = bool(row and row["eff_edit"])
            item = {
                "id": task_id, "name": name, "menu": menu,
                "group_use": group_use, "group_edit": group_edit,
                "own_use": own_use, "own_edit": own_edit,
                "use": eff_use, "edit": eff_edit,
                # Nhóm nào đang cấp quyền Dùng (để bấm sang sửa quyền nhóm)
                "via_groups": [
                    {"id": int(part.split(":", 1)[0]), "name": part.split(":", 1)[1]}
                    for part in str((row["via_groups"] if row else "") or "").split("|") if ":" in part
                ],
            }
            user["task_perms"].append(item)
            if eff_use:
                user["effective_tasks"].append({"name": name, "can_edit_config": eff_edit, "via_groups": item["via_groups"]})
    for row in run_rows:
        if row["user_id"] in users_by_id:
            users_by_id[row["user_id"]]["recent_runs"].append({
                "id": row["id"], "task": task_names.get(row["task_id"], row["task_id"]), "task_id": row["task_id"],
                "status": row["status"], "status_label": status_labels.get(row["status"], row["status"]),
                "created_at": row["created_at"],
            })
    audit_labels = {
        "login": "Đăng nhập",
        "logout": "Đăng xuất",
        "create_group": "Tạo nhóm",
        "update_membership": "Cập nhật nhóm",
        "update_user_status": "Cập nhật trạng thái",
        "update_group_permissions": "Cập nhật quyền task",
        "update_user_permissions": "Cập nhật quyền riêng",
        "set_admin": "Đổi vai trò quản trị",
        "force_reverify": "Bắt xác minh lại CCS",
    }
    for row in audit_rows:
        label = audit_labels.get(row["action"])
        if label and row["user_id"] in users_by_id:
               users_by_id[row["user_id"]]["recent_audit"].append(
                   {"at": row["at"], "label": label}
               )
    return list(users_by_id.values())


def list_groups():
    with db.connect() as conn:
        groups = conn.execute("SELECT id, name, description FROM groups ORDER BY name").fetchall()
        memberships = conn.execute(
            "SELECT group_id, user_id FROM group_members"
        ).fetchall()
        permissions_rows = conn.execute(
            "SELECT group_id, task_id, can_use, can_edit_config FROM group_task_perms"
        ).fetchall()
    members_by_group = {}
    for row in memberships:
        members_by_group.setdefault(row["group_id"], set()).add(row["user_id"])
    permissions_by_group = {}
    for row in permissions_rows:
        permissions_by_group.setdefault(row["group_id"], {})[row["task_id"]] = {
            "can_use": bool(row["can_use"]),
            "can_edit_config": bool(row["can_edit_config"]),
        }
    return [
        {
            **dict(group),
            "member_ids": members_by_group.get(group["id"], set()),
            "permissions": permissions_by_group.get(group["id"], {}),
        }
        for group in groups
    ]
