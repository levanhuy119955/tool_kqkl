"""Task 1 lượt/nhóm: người cùng nhóm có quyền dùng task XEM được lượt người khác, quyền sửa cấu hình mới dừng được,
xóa lượt chỉ chủ lượt / quản trị. Chạy: python -m pytest tests/test_group_run_access.py -q"""
import contextlib
import types

import pytest

from web import server

OWNER, ADMIN, USER = {"id": 1, "is_admin": 0}, {"id": 9, "is_admin": 1}, {"id": 2, "is_admin": 0}
RUN = {"id": 800, "user_id": 1, "group_id": 1, "task_id": "xu_ly_mail_ai", "share_user_ids": []}


def _perm(monkeypatch, row, kind="continuous", single=False):
    conn = types.SimpleNamespace(execute=lambda *a: types.SimpleNamespace(fetchone=lambda: row))
    monkeypatch.setattr(server.db, "connect", lambda: contextlib.nullcontext(conn))
    monkeypatch.setattr(server, "task_catalog", lambda: {"xu_ly_mail_ai": types.SimpleNamespace(kind=kind, one_at_a_time=kind == "continuous" or single)})


@pytest.mark.parametrize("row,view,control", [
    (None, False, False),                                   # không có quyền task trong nhóm
    ({"can_use": 1, "can_edit_config": 0}, True, False),   # chỉ dùng -> chỉ xem
    ({"can_use": 1, "can_edit_config": 1}, True, True),    # có quyền sửa -> dừng được
    ({"can_use": 0, "can_edit_config": 1}, False, False),
])
def test_member_of_group(monkeypatch, row, view, control):
    _perm(monkeypatch, row)
    assert server._can_see_run(USER, RUN) is view
    assert server._can_see_run(USER, RUN, "control") is control
    assert server._can_see_run(USER, RUN, "own") is False          # không ai ngoài chủ / quản trị xóa được


def test_normal_task_stays_private(monkeypatch):
    _perm(monkeypatch, {"can_use": 1, "can_edit_config": 1}, kind="once")
    assert server._can_see_run(USER, RUN) is False


def test_single_run_report_task_is_shared(monkeypatch):
    _perm(monkeypatch, {"can_use": 1, "can_edit_config": 0}, kind="report", single=True)     # vd Gán thư chưa xác định
    assert server._can_see_run(USER, RUN) is True and server._can_see_run(USER, RUN, "control") is False


def test_catalog_flags():
    from web.tasks import task_catalog
    one = sorted(t for t, s in task_catalog().items() if s.one_at_a_time)
    assert one == ["chuyen_viec_59", "gan_thu_chua_xac_dinh", "vala_relay", "xu_ly_mail_ai"]


def test_owner_and_admin_unchanged(monkeypatch):
    _perm(monkeypatch, None)
    for who in (OWNER, ADMIN):
        assert all(server._can_see_run(who, RUN, need) for need in ("view", "control", "own"))
