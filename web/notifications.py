"""Stored, user-scoped notifications and real-time delivery."""

from datetime import datetime, timezone

from web import db


def notify(user_ids, kind, title, body="", link="", ref=None):
    recipients = sorted({int(user_id) for user_id in user_ids if user_id is not None})
    if not recipients:
        return []
    ref_type, ref_id = ref or ("", "")
    now = datetime.now(timezone.utc).isoformat()
    created = []
    with db.connect() as conn:
        for user_id in recipients:
            if kind == "user_pending" and ref_id:
                existing = conn.execute(
                    """SELECT id FROM notifications WHERE user_id = ? AND kind = ?
                       AND ref_type = ? AND ref_id = ? AND read_at IS NULL LIMIT 1""",
                    (user_id, kind, str(ref_type), str(ref_id)),
                ).fetchone()
                if existing:
                    continue
            cursor = conn.execute(
                """INSERT INTO notifications
                   (user_id, kind, title, body, link, created_at, ref_type, ref_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (user_id, kind, str(title)[:200], str(body)[:2000], str(link)[:500],
                 now, str(ref_type)[:80], str(ref_id)[:100]),
            )
            created.append((user_id, cursor.lastrowid))
    from web.runner.manager import run_manager

    for user_id, notification_id in created:
        run_manager.publish_user(
            user_id,
            {
                "type": "notification",
                "notification": {
                    "id": notification_id,
                    "kind": kind,
                    "title": str(title)[:200],
                    "body": str(body)[:2000],
                    "link": str(link)[:500],
                    "created_at": now,
                    "read_at": None,
                    "ref_type": str(ref_type),
                    "ref_id": str(ref_id),
                },
            },
        )
    return [notification_id for _user_id, notification_id in created]


def cleanup_read_notifications():
    with db.connect() as conn:
        return conn.execute(
            "DELETE FROM notifications WHERE read_at IS NOT NULL AND read_at < datetime('now', '-90 days')"
        ).rowcount


def list_notifications(user_id, unread=False, kind="", page=1, page_size=30):
    page = max(1, int(page))
    page_size = min(100, max(1, int(page_size)))
    conditions = ["user_id = ?"]
    args = [int(user_id)]
    if unread:
        conditions.append("read_at IS NULL")
    if kind:
        conditions.append("kind = ?")
        args.append(kind)
    conditions.append("kind != 'prompt_open'")
    where = " AND ".join(conditions)
    offset = (page - 1) * page_size
    with db.connect() as conn:
        total = conn.execute(
            f"SELECT COUNT(*) FROM notifications WHERE {where}", args
        ).fetchone()[0]
        rows = conn.execute(
            f"""SELECT id, kind, title, body, link, created_at, read_at, ref_type, ref_id
                FROM notifications WHERE {where}
                ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""",
            (*args, page_size, offset),
        ).fetchall()
        unread_count = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL AND kind != 'prompt_open'",
            (int(user_id),),
        ).fetchone()[0]
    return {"notifications": [dict(row) for row in rows], "total": total,
            "unread": unread_count, "page": page, "page_size": page_size}


def mark_read(user_id, notification_id):
    now = datetime.now(timezone.utc).isoformat()
    with db.connect() as conn:
        return conn.execute(
            "UPDATE notifications SET read_at = ? WHERE id = ? AND user_id = ? AND read_at IS NULL",
            (now, int(notification_id), int(user_id)),
        ).rowcount


def mark_all_read(user_id):
    now = datetime.now(timezone.utc).isoformat()
    with db.connect() as conn:
        return conn.execute(
            "UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL",
            (now, int(user_id)),
        ).rowcount
