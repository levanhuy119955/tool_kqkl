import os
import queue

os.environ.setdefault("PPC_TEST_TASKS", "1")   # task demo chỉ bật cho test (chạy bằng unittest không qua conftest)
import json
import threading
import tempfile
import time
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
from itsdangerous import URLSafeTimedSerializer
from openpyxl import load_workbook
import pandas as pd
from cryptography.fernet import Fernet

from web import auth, config_store, db, notifications, security, settings
from web.runner.manager import ContinuousRunConflict, RunManager, run_manager
from web.runner.worker import _sanitize_log, _severity
from web.server import _event_loop_exception_handler, app
from web.tasks import RunContext, _run_thong_ke_loi, task_catalog


class WebRunnerIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="ppc-web-runner-tests-")
        root = Path(cls.temporary.name)
        cls.patches = [
            patch.object(settings, "DATA_ROOT", root),
            patch.object(settings, "DB_PATH", root / "test.db"),
            patch.object(settings, "RUNS_ROOT", root / "runs"),
            patch.object(settings, "MAX_CONCURRENT_RUNS", 6),
            patch.object(settings, "SECRET_KEY_PATH", root / "secret.key"),
        ]
        for item in cls.patches:
            item.start()
        db.initialize()
        security._serializer = URLSafeTimedSerializer("isolated-test-secret", salt="ppc-web-session")
        user_ids = {}
        with db.connect() as conn:
            group_id = conn.execute("SELECT id FROM groups LIMIT 1").fetchone()["id"]
            for acc, is_admin in (("RunnerAdmin", 1), ("RunnerOne", 1), ("RunnerTwo", 0)):
                now = datetime.now(timezone.utc).isoformat()
                cursor = conn.execute(
                    """INSERT INTO users
                       (acc, display_name, pwd_hash, pwd_salt, pwd_enc, is_admin, status, created_at)
                       VALUES (?, ?, '', '', '', ?, 'active', ?)""",
                    (acc, acc, is_admin, now),
                )
                user_id = cursor.lastrowid
                user_ids[acc] = user_id
                conn.execute(
                    "INSERT INTO group_members(group_id, user_id) VALUES (?, ?)",
                    (group_id, user_id),
                )
            cls.group_id = group_id
        for acc, user_id in user_ids.items():
            session_id, csrf = auth.create_session(user_id)
            setattr(cls, f"{acc}_cookie", security.sign_session(session_id))
            setattr(cls, f"{acc}_csrf", csrf)
            setattr(cls, f"{acc}_id", user_id)
        run_manager.start()
        cls.startup_handlers = app.router.on_startup
        cls.shutdown_handlers = app.router.on_shutdown
        app.router.on_startup = []
        app.router.on_shutdown = []
        cls.client = TestClient(app, base_url="https://testserver")
        cls.client.__enter__()
        cls.admin = cls._client_for("RunnerAdmin")
        cls.one = cls._client_for("RunnerOne")
        cls.two = cls._client_for("RunnerTwo")
        cls.additional_clients = []

    @classmethod
    def _client_for(cls, account):
        client = TestClient(app, base_url="https://testserver")
        client.headers["Cookie"] = f"{settings.COOKIE_NAME}={getattr(cls, f'{account}_cookie')}"
        return client

    @classmethod
    def tearDownClass(cls):
        for client in getattr(cls, "additional_clients", []):
            client.close()
        for client_name in ("admin", "one", "two"):
            client = getattr(cls, client_name, None)
            if client:
                client.close()
        if getattr(cls, "client", None):
            cls.client.__exit__(None, None, None)
        app.router.on_startup = cls.startup_handlers
        app.router.on_shutdown = cls.shutdown_handlers
        run_manager.shutdown()
        security._serializer = None
        for item in reversed(cls.patches):
            item.stop()
        cls.temporary.cleanup()

    def _start_demo(self, client, account, count=60):
        response = client.post(
            "/api/tasks/demo/runs",
            headers={"X-CSRF-Token": getattr(self, f"{account}_csrf")},
            json={"group_id": self.group_id, "params": {"count": count}},
        )
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()["run"]["id"]

    def _wait_for(self, predicate, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.05)
        return bool(predicate())

    def test_group_rename_and_delete(self):
        csrf = self.RunnerAdmin_csrf
        created = self.admin.post("/admin/groups", data={"name": "Nhóm tạm", "description": "", "csrf_token": csrf},
                                  follow_redirects=False)
        self.assertEqual(created.status_code, 303)
        with db.connect() as conn:
            gid = conn.execute("SELECT id FROM groups WHERE name = 'Nhóm tạm'").fetchone()["id"]
        renamed = self.admin.post(f"/admin/groups/{gid}/rename",
                                  data={"name": "Nhóm tạm 2", "description": "thử", "csrf_token": csrf}, follow_redirects=False)
        self.assertIn("group_renamed", renamed.headers["location"])
        wrong = self.admin.post(f"/admin/groups/{gid}/delete", data={"confirm_name": "sai tên", "csrf_token": csrf},
                                follow_redirects=False)
        self.assertIn("group_confirm", wrong.headers["location"])
        deleted = self.admin.post(f"/admin/groups/{gid}/delete", data={"confirm_name": "Nhóm tạm 2", "csrf_token": csrf},
                                  follow_redirects=False)
        self.assertIn("group_deleted", deleted.headers["location"])
        with db.connect() as conn:
            self.assertIsNone(conn.execute("SELECT 1 FROM groups WHERE id = ?", (gid,)).fetchone())
            self.assertIsNone(conn.execute("SELECT 1 FROM group_task_perms WHERE group_id = ?", (gid,)).fetchone())
        normal = self.one.post(f"/admin/groups/{self.group_id}/delete",
                               data={"confirm_name": "x", "csrf_token": self.RunnerOne_csrf}, follow_redirects=False)
        self.assertNotEqual(normal.headers.get("location", ""), "")      # RunnerOne cũng là quản trị trong bộ test

    def test_task_pages_and_registry_render(self):
        self.assertTrue(
            {"demo", "thong_ke_loi", "kiem_tra_tldu", "hau_kiem_icd", "chuyen_viec_59", "ra_soat_log_nkxl"}
            .issubset(set(task_catalog()))
        )
        visible = self.two.get("/api/tasks")
        self.assertEqual(visible.status_code, 200)
        self.assertNotIn("demo", {task["id"] for task in visible.json()["tasks"]})
        admin_tasks = self.admin.get("/api/tasks").json()["tasks"]
        self.assertNotIn("demo", {task["id"] for task in admin_tasks})     # 11/11: ẩn khỏi menu cả quản trị
        self.assertEqual(self.one.get("/").status_code, 200)
        task_page = self.one.get("/tasks/thong_ke_loi")
        self.assertEqual(task_page.status_code, 200)
        self.assertIn("data-download-log", task_page.text)
        self.assertIn("data-log-filter=\"warning\"", task_page.text)
        config_page = self.one.get("/tasks/thong_ke_loi?tab=config")
        self.assertEqual(config_page.status_code, 200)
        self.assertIn("data-config-editor", config_page.text)
        work59_config_page = self.admin.get("/tasks/chuyen_viec_59?tab=config")
        self.assertEqual(work59_config_page.status_code, 200)
        # Work 59 không có cấu hình riêng: mục dùng chung (Work 59, Nhân sự) nhúng ngay trong tab Cấu hình (từ 26/10)
        self.assertIn("Task này không có cấu hình riêng", work59_config_page.text)
        self.assertIn("data-common-config", work59_config_page.text)
        # trang ⚙ Cấu hình chung đã bỏ (26/10): link cũ chuyển sang tab Cấu hình của task dùng mục đó
        common_page = self.admin.get("/common-config?tab=pbx", follow_redirects=False)
        self.assertEqual(common_page.status_code, 303)
        self.assertIn("/tasks/cau_hinh_truc?tab=config", common_page.headers["location"])
        task7_config_page = self.admin.get("/tasks/ra_soat_log_nkxl?tab=config")
        self.assertEqual(task7_config_page.status_code, 200)
        self.assertIn("data-task7-editor", task7_config_page.text)      # trình sửa cấu hình chấm giống desktop
        self.assertIn('data-scoring="task7"', task7_config_page.text)
        task71_config_page = self.admin.get("/tasks/ra_soat_log_nkxl_71?tab=config")
        self.assertEqual(task71_config_page.status_code, 200)
        self.assertIn('data-scoring="task71"', task71_config_page.text)
        for task_id in ("ra_soat_log_nkxl_71", "kiem_tra_cert", "gia_han_cert", "bao_cao_kpi", "thong_ke_thu7"):
            self.assertEqual(self.admin.get(f"/tasks/{task_id}").status_code, 200, task_id)
        self.assertIn("<textarea", self.admin.get("/tasks/gia_han_cert").text)
        self.assertEqual(self.one.get("/tasks/thong_ke_loi?tab=history").status_code, 200)
        self.assertEqual(self.admin.get("/tasks/demo").status_code, 403)       # 11/11: demo ẩn khỏi web, cả quản trị
        admin_runs_page = self.admin.get("/admin?section=runs")
        self.assertEqual(admin_runs_page.status_code, 200)
        self.assertIn("data-download-log", admin_runs_page.text)
        stored_config = self.admin.get("/admin?section=settings")
        self.assertIn("6", stored_config.text)
        system_config = self.admin.get("/api/config/system/0/_system")
        self.assertEqual(system_config.status_code, 200, system_config.text)
        fields = {field["key"]: field for field in system_config.json()["fields"]}
        self.assertEqual(fields["run_hang_timeout_minutes"]["value"], 10)

    def test_task7_group_config_api_saves_only_selected_group_profile(self):
        task7_profile = {
            "id": "api-task7-profile",
            "task": "task7",
            "ten": "Hồ sơ API",
            "phien_ban": 2,
            "nhan_vien": [{"acc": "AnHV", "ext": "101", "bat": True, "so_log": 1, "sdt": ""}],
            "nguon": {"ca": "", "min_kb": 300, "max_kb": 1000, "chieu": "ca_hai"},
            "cot": [{"id": "c1", "ten": "Read only"}],
        }
        task71_profile = {"id": "api-task71-profile", "task": "task71", "cot": [{"id": "c7"}]}
        config_store.save_config(
            "group",
            str(self.group_id),
            "ra_soat_log_nkxl",
            self.RunnerAdmin_id,
            values={
                "cau_hinh_cham_profiles": [task7_profile, task71_profile],
                "cau_hinh_cham_active_id": task7_profile["id"],
            },
        )
        updated_profile = {
            **task7_profile,
            "nhan_vien": [{"acc": "AnHV", "ext": "101", "bat": True, "so_log": 3, "sdt": "0900000000"}],
            "cot": [{"id": "changed", "ten": "Client must not change columns"}],
        }
        response = self.admin.put(
            f"/api/config/group/{self.group_id}/ra_soat_log_nkxl",
            headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
            json={"values": {"cau_hinh_cham_profiles": [updated_profile, task71_profile]}},
        )
        self.assertEqual(response.status_code, 200, response.text)
        stored = config_store._entry("group", str(self.group_id), "ra_soat_log_nkxl")["data"]
        saved_profiles = stored["cau_hinh_cham_profiles"]
        saved_task7 = next(profile for profile in saved_profiles if profile.get("task") == "task7")
        saved_task71 = next(profile for profile in saved_profiles if profile.get("task") == "task71")
        self.assertEqual(saved_task7["phien_ban"], 3)
        self.assertEqual(saved_task7["nhan_vien"][0]["so_log"], 3)
        self.assertEqual(saved_task7["cot"], task7_profile["cot"])
        self.assertEqual(saved_task71, task71_profile)

    def test_notifications_are_private_and_require_csrf(self):
        notifications.notify(
            [self.RunnerOne_id], "run_finished", "Riêng tư", "Thông báo thử.",
            "/tasks/demo", ("run", "private-test"),
        )
        own = self.one.get("/api/notifications")
        other = self.two.get("/api/notifications")
        self.assertEqual(own.status_code, 200)
        self.assertEqual(other.status_code, 200)
        self.assertIn("Riêng tư", [item["title"] for item in own.json()["notifications"]])
        self.assertNotIn("Riêng tư", [item["title"] for item in other.json()["notifications"]])
        notification_id = next(
            item["id"] for item in own.json()["notifications"] if item["title"] == "Riêng tư"
        )
        denied = self.two.post(
            f"/api/notifications/{notification_id}/read",
            headers={"X-CSRF-Token": self.RunnerTwo_csrf},
        )
        self.assertEqual(denied.status_code, 404)
        no_csrf = self.one.post(f"/api/notifications/{notification_id}/read")
        self.assertEqual(no_csrf.status_code, 403)
        allowed = self.one.post(
            f"/api/notifications/{notification_id}/read",
            headers={"X-CSRF-Token": self.RunnerOne_csrf},
        )
        self.assertEqual(allowed.status_code, 200)

    def test_failed_run_notification_reaches_owner_and_admins_only(self):
        with db.connect() as conn:
            cursor = conn.execute(
                """INSERT INTO runs(user_id, group_id, task_id, status, created_at)
                   VALUES (?, ?, 'demo', 'running', ?)""",
                (self.RunnerTwo_id, self.group_id, datetime.now(timezone.utc).isoformat()),
            )
            run_id = cursor.lastrowid
        run_manager._set_terminal(run_id, "failed", "Lỗi thử nghiệm")
        for account in ("RunnerTwo", "RunnerAdmin", "RunnerOne"):
            rows = notifications.list_notifications(getattr(self, f"{account}_id"))["notifications"]
            self.assertTrue(any(row["kind"] == "run_failed" and row["ref_id"] == str(run_id) for row in rows))
        with db.connect() as conn:
            # Người ngoài nhóm: tự tạo nếu chưa có (không phụ thuộc thứ tự chạy các test khác)
            row = conn.execute("SELECT id FROM users WHERE acc = 'OutsiderX'").fetchone()
            if row:
                outsider_id = row["id"]
            else:
                outsider_id = conn.execute(
                    """INSERT INTO users
                       (acc, display_name, pwd_hash, pwd_salt, pwd_enc, is_admin, status, created_at)
                       VALUES ('OutsiderX', 'OutsiderX', '', '', '', 0, 'active', ?)""",
                    (datetime.now(timezone.utc).isoformat(),),
                ).lastrowid
        outsider = notifications.list_notifications(outsider_id)["notifications"]
        self.assertFalse(any(row["kind"] == "run_failed" and row["ref_id"] == str(run_id) for row in outsider))

    def test_new_pending_user_notifies_each_admin_once_then_is_approved(self):
        with patch("web.auth.verify_ccs_credentials", return_value=True), patch(
            "web.auth.security.encrypt_secret", return_value="encrypted"
        ):
            user, error = auth.authenticate("DatNVc", "valid-password", "127.0.0.1")
        self.assertIsNone(error)
        with db.connect() as conn:
            status = conn.execute("SELECT status FROM users WHERE id = ?", (user["id"],)).fetchone()["status"]
            admins = {
                row["id"] for row in conn.execute("SELECT id FROM users WHERE is_admin = 1").fetchall()
            }
        self.assertEqual(status, "pending")
        for admin_id in admins:
            rows = notifications.list_notifications(admin_id)["notifications"]
            matches = [row for row in rows if row["kind"] == "user_pending" and row["ref_id"] == str(user["id"])]
            self.assertEqual(len(matches), 1)
        normal = notifications.list_notifications(self.RunnerTwo_id)["notifications"]
        self.assertFalse(any(row["kind"] == "user_pending" and row["ref_id"] == str(user["id"]) for row in normal))
        with patch("web.auth.verify_ccs_credentials", return_value=True), patch(
            "web.auth.security.encrypt_secret", return_value="encrypted"
        ):
            auth.authenticate("DatNVc", "valid-password", "127.0.0.1")
        for admin_id in admins:
            rows = notifications.list_notifications(admin_id)["notifications"]
            matches = [row for row in rows if row["kind"] == "user_pending" and row["ref_id"] == str(user["id"])]
            self.assertEqual(len(matches), 1)
        with db.connect() as conn:
            conn.execute("UPDATE users SET status = 'active' WHERE id = ?", (user["id"],))
        notifications.notify(
            [user["id"]], "user_approved", "Bạn đã được cấp quyền PPC Web",
            "Bạn đã được thêm vào nhóm Nhóm kiểm thử.", "/", ("user", user["id"]),
        )
        approved = notifications.list_notifications(user["id"])["notifications"]
        self.assertEqual(approved[0]["kind"], "user_approved")

    def test_windows_pipe_reset_handler_ignores_only_targeted_callback(self):
        from web import server

        loop = MagicMock()
        reset = ConnectionResetError("connection reset")
        reset.winerror = 10054
        with patch.object(server.sys, "platform", "win32"):
            _event_loop_exception_handler(
                loop,
                {
                    "message": "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)",
                    "exception": reset,
                },
            )
            loop.default_exception_handler.assert_not_called()
            _event_loop_exception_handler(
                loop,
                {
                    "message": "Exception in callback _ProactorBasePipeTransport._call_connection_lost(None)",
                    "exception": ConnectionResetError("another reset"),
                },
            )
        self.assertEqual(loop.default_exception_handler.call_count, 1)
        _event_loop_exception_handler(loop, {"message": "unrelated", "exception": RuntimeError("failure")})
        self.assertEqual(loop.default_exception_handler.call_count, 2)

    def test_desktop_import_preview_never_returns_secret_values(self):
        from web import server
        from cryptography.fernet import Fernet

        plan = {
            "values": [],
            "secrets": [
                {
                    "scope": "system",
                    "scope_id": "0",
                    "task_id": "_system",
                    "key": "gemini_api_key",
                    "value": "must-not-reach-browser",
                    "source": "keyring · gemini_api_key",
                }
            ],
            "items": [{
                "item": "gemini_api_key",
                "scope": "Hệ thống",
                "task_id": "_system",
                "source": "keyring · gemini_api_key",
                "has_existing": False,
                "secret": True,
            }],
            "skipped": [],
        }
        with (
            patch.object(server, "_desktop_import_plan", return_value=plan),
            patch.object(security, "_fernet", Fernet(Fernet.generate_key())),
        ):
            preview = self.admin.post(
                "/api/admin/import-desktop-config/preview",
                headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
            )
            self.assertEqual(preview.status_code, 200, preview.text)
            self.assertNotIn("must-not-reach-browser", preview.text)
            result = self.admin.post(
                "/api/admin/import-desktop-config/confirm",
                headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
                json={"token": preview.json()["token"], "overwrite_existing": False},
            )
            self.assertEqual(result.status_code, 200, result.text)
            self.assertNotIn("must-not-reach-browser", result.text)
        with db.connect() as conn:
            encrypted = conn.execute(
                "SELECT value_enc FROM secrets WHERE scope = 'system' AND scope_id = '0' AND name = 'gemini_api_key'"
            ).fetchone()["value_enc"]
            conn.execute(
                "DELETE FROM secrets WHERE scope = 'system' AND scope_id = '0' AND name = 'gemini_api_key'"
            )
            conn.execute(
                "DELETE FROM config_entries WHERE scope = 'system' AND scope_id = '0' AND task_id = '_system'"
            )
            conn.execute(
                "DELETE FROM config_versions WHERE scope = 'system' AND scope_id = '0' AND task_id = '_system'"
            )
        self.assertNotEqual(encrypted, "must-not-reach-browser")
        self.assertNotEqual(encrypted, "must-not-reach-browser")
    def test_desktop_import_plan_reports_invalid_and_missing_values_without_writing(self):
        from web import server

        with tempfile.TemporaryDirectory(prefix="ppc-desktop-import-") as temporary:
            config_path = Path(temporary) / "PPC_Tool" / "config.json"
            config_path.parent.mkdir()
            original = {"ai_model": "Google Gemini", "mysql_port": "invalid", "ccs_pass": "must-not-import"}
            config_path.write_text(json.dumps(original), encoding="utf-8")
            with (
                patch.dict("os.environ", {"APPDATA": temporary}),
                patch.object(server.keyring, "get_password", return_value=None),
            ):
                plan = server._desktop_import_plan(self.group_id)

            system_values = {
                item["key"]: item["value"]
                for item in plan["values"]
                if item["scope"] == "system"
            }
            self.assertEqual(system_values["ai_model"], "Google Gemini")
            self.assertNotIn("mysql_port", system_values)
            skipped = {item["item"]: item["reason"] for item in plan["skipped"]}
            self.assertIn("đúng kiểu", skipped["mysql_port"])
            self.assertIn("Không nhập", skipped["ccs_pass"])
            self.assertNotIn("must-not-import", repr(plan))
            self.assertEqual(json.loads(config_path.read_text(encoding="utf-8")), original)
            self.assertFalse((config_path.parent / "cau_hinh_cham").exists())

    def test_worker_log_redacts_secrets_and_absolute_paths(self):
        saved = _sanitize_log("-> Đã lưu tại: C:\\Users\\Admin\\PPC\\report.xlsx")
        failed = _sanitize_log("[-] lỗi tại C:\\Users\\Admin\\PPC\\report.xlsx")
        secret = _sanitize_log("password=do-not-log token: abc123")
        self.assertEqual(saved, "-> Đã lưu tại: report.xlsx")
        self.assertNotIn("C:\\Users", failed)
        self.assertNotIn("abc123", secret)
        self.assertNotIn("do-not-log", secret)

    def test_worker_severity_matches_desktop_log_rules(self):
        self.assertEqual(_severity("Thống kê lỗi tháng"), "info")
        self.assertEqual(_severity("lỗi thường không có dấu nhận dạng"), "info")
        self.assertEqual(_severity("Lỗi"), "info")
        self.assertEqual(_severity("Lỗi: không thể kết nối"), "error")
        self.assertEqual(_severity("[CCS] Lỗi: không thể kết nối"), "error")
        self.assertEqual(_severity("[!] Cảnh báo"), "warning")
        self.assertEqual(_severity("[+] THÀNH CÔNG"), "success")
        self.assertEqual(_severity("[-] Cần kiểm tra"), "error")
        self.assertEqual(_severity("Traceback (most recent call last)"), "error")

    def test_task_catalog_loads_once_and_sqlite_uses_wal(self):
        from web import tasks

        task_catalog.cache_clear()
        try:
            with patch.object(tasks, "load_tasks", return_value={"cached": None}) as loader:
                self.assertIs(task_catalog(), task_catalog())
                loader.assert_called_once_with()
        finally:
            task_catalog.cache_clear()
        with db.connect() as conn:
            self.assertEqual(conn.execute("PRAGMA journal_mode").fetchone()[0].lower(), "wal")

    def test_config_precedence_lock_secrets_and_version_restore(self):
        task_id = "thong_ke_loi"
        with patch.object(security, "_fernet", Fernet(Fernet.generate_key())):
            config_store.save_config(
                "system", "0", task_id, self.RunnerAdmin_id,
                values={"google_sheet_url": "https://system.example/sheet"},
            )
            config_store.save_config(
                "group", self.group_id, task_id, self.RunnerAdmin_id,
                values={"google_sheet_url": "https://group.example/sheet"},
            )
            config_store.save_config(
                "user", self.RunnerOne_id, task_id, self.RunnerOne_id,
                values={"google_sheet_url": "https://user.example/sheet"},
                group_id=self.group_id,
            )
            effective = config_store.get_effective_config(
                self.RunnerOne_id, self.group_id, task_id
            )
            self.assertEqual(effective["config"]["google_sheet_url"], "https://user.example/sheet")
            config_store.save_config(
                "system", "0", task_id, self.RunnerAdmin_id,
                values={"google_sheet_url": "https://system.example/locked"},
                locked_keys=["google_sheet_url"],
            )
            locked = config_store.get_effective_config(self.RunnerOne_id, self.group_id, task_id)
            self.assertEqual(locked["config"]["google_sheet_url"], "https://system.example/locked")
            with self.assertRaises(PermissionError):
                config_store.save_config(
                    "user", self.RunnerOne_id, task_id, self.RunnerOne_id,
                    values={"google_sheet_url": "https://blocked.example"},
                    group_id=self.group_id,
                )
            config_store.save_config(
                "system", "0", task_id, self.RunnerAdmin_id,
                secrets={"google_service_account": "unit-test-secret"},
            )
            effective = config_store.get_effective_config(self.RunnerOne_id, self.group_id, task_id)
            self.assertNotIn("google_service_account", effective["secrets"])
            with db.connect() as conn:
                saved_secret = conn.execute(
                    "SELECT value_enc FROM secrets WHERE scope = 'system' AND scope_id = '0' AND name = 'google_service_account'"
                ).fetchone()["value_enc"]
            self.assertNotEqual(saved_secret, "unit-test-secret")
            self.assertEqual(security.decrypt_secret(saved_secret), "unit-test-secret")

        config_store.save_config(
            "system", "0", "config_history_test", self.RunnerAdmin_id,
            values={"endpoint": "first"},
        )
        config_store.save_config(
            "system", "0", "config_history_test", self.RunnerAdmin_id,
            values={"endpoint": "second"},
        )
        diff = config_store.compare_versions("system", "0", "config_history_test", 1, 2)
        self.assertEqual(diff, [{"key": "endpoint", "from": "first", "to": "second"}])
        restored = config_store.restore_version(
            "system", "0", "config_history_test", 1, self.RunnerAdmin_id
        )
        self.assertEqual(restored["data"]["endpoint"], "first")
        self.assertGreater(restored["version"], 2)
        with db.connect() as conn:
            conn.execute(
                """DELETE FROM config_entries
                   WHERE (scope = 'system' AND task_id IN (?, ?))
                      OR (scope IN ('group', 'user') AND task_id = ?)""",
                ("config_history_test", task_id, task_id),
            )
            conn.execute(
                """DELETE FROM config_versions
                   WHERE (scope = 'system' AND task_id IN (?, ?))
                      OR (scope IN ('group', 'user') AND task_id = ?)""",
                ("config_history_test", task_id, task_id),
            )
            conn.execute(
                "DELETE FROM secrets WHERE scope = 'system' AND scope_id = '0' AND name = 'google_service_account'"
            )

    def test_publish_caches_access_and_refreshes_after_thirty_seconds(self):
        manager = RunManager()
        manager._access_cache_refreshed_at = time.monotonic() - 31
        connection = MagicMock()
        connection.execute.side_effect = [
            MagicMock(fetchall=MagicMock(return_value=[{"id": 41, "user_id": 7}])),
            MagicMock(fetchall=MagicMock(return_value=[{"id": 9}])),
        ]
        database = MagicMock()
        database.__enter__.return_value = connection
        with patch("web.runner.manager.db.connect", return_value=database) as connect:
            manager._publish(41, {"type": "log"})
            connect.assert_called_once()
        self.assertEqual(manager._run_owners, {41: 7})
        self.assertEqual(manager._admin_ids, {9})
        with patch("web.runner.manager.db.connect") as connect:
            manager._publish(41, {"type": "log"})
            connect.assert_not_called()

    def test_last_log_timestamp_is_written_at_most_every_five_seconds(self):
        manager = RunManager()
        manager._last_log_db_update[23] = 10.0
        with (
            patch("web.runner.manager.time.monotonic", side_effect=[10.0, 14.9, 15.0]),
            patch.object(manager, "_update_run") as update,
        ):
            manager._touch_last_log(23)
            manager._touch_last_log(23)
            manager._touch_last_log(23)
        update.assert_called_once()
        self.assertEqual(update.call_args.args[0], 23)
        self.assertIn("last_log_at", update.call_args.kwargs)

    def test_dead_process_queue_is_drained_before_abnormal_exit(self):
        manager = RunManager()
        messages = queue.Queue()
        process = MagicMock()
        process.is_alive.return_value = False
        job = {
            "process": process,
            "messages": messages,
            "finished": False,
        }
        manager._jobs[51] = job
        producer = threading.Thread(
            target=lambda: (
                time.sleep(0.05),
                messages.put({"type": "log", "level": "info", "line": "late log"}),
                messages.put({"type": "finished", "status": "completed", "error": ""}),
            )
        )
        with (
            patch.object(manager, "_append_log") as append_log,
            patch.object(manager, "_touch_last_log"),
            patch.object(manager, "_set_terminal") as terminal,
            patch.object(manager, "get_run", return_value={"status": "completed"}),
            patch.object(manager, "_publish"),
        ):
            producer.start()
            manager._drain_process_events()
            producer.join(timeout=2)
        append_log.assert_called_once_with(51, "info", "late log")
        terminal.assert_called_once_with(51, "completed", "")
        self.assertNotIn(51, manager._jobs)

    def test_live_log_events_reuse_persisted_log_timestamp(self):
        manager = RunManager()
        messages = queue.Queue()
        messages.put({"type": "log", "level": "warning", "line": "watch this"})
        with (
            patch.object(
                manager,
                "_append_log",
                return_value={"at": "2026-10-17T04:00:00+00:00", "level": "warning", "text": "watch this"},
            ),
            patch.object(manager, "_touch_last_log"),
            patch.object(manager, "_publish") as publish,
        ):
            self.assertTrue(manager._drain_one_message(77, {}, messages, wait=False))
        publish.assert_called_once_with(
            77,
            {
                "type": "log",
                "level": "warning",
                "line": "watch this",
                "at": "2026-10-17T04:00:00+00:00",
                "text": "watch this",
            },
        )

    def test_hard_kill_and_join_run_outside_manager_lock(self):
        manager = RunManager()
        process = MagicMock()
        process.pid = 123
        process.join.side_effect = lambda **_kwargs: self.assertFalse(manager._lock._is_owned())
        manager._jobs[123] = {
            "process": process,
            "commands": MagicMock(),
            "hard_killing": False,
        }
        with (
            patch.object(manager, "get_run", return_value={"status": "running"}),
            patch.object(manager, "_update_run"),
            patch.object(
                manager,
                "_kill_process_tree",
                side_effect=lambda _pid: self.assertFalse(manager._lock._is_owned()),
            ) as kill,
            patch.object(manager, "_set_terminal") as terminal,
        ):
            manager.control(123, "kill")
        kill.assert_called_once_with(123)
        process.join.assert_called_once_with(timeout=2)
        terminal.assert_called_once()

        manager._jobs[124] = {
            "process": process,
            "stop_requested_at": time.monotonic() - settings.RUN_STOP_GRACE_SECONDS - 1,
            "hard_killing": False,
        }
        database = MagicMock()
        database.__enter__.return_value.execute.return_value.fetchall.return_value = []
        with (
            patch("web.runner.manager.db.connect", return_value=database),
            patch.object(
                manager,
                "_kill_process_tree",
                side_effect=lambda _pid: self.assertFalse(manager._lock._is_owned()),
            ) as kill,
            patch.object(manager, "_set_terminal"),
        ):
            manager._check_runs()
        kill.assert_called_once_with(123)
        process.join.assert_called_with(timeout=2)

    def test_authenticated_updates_websocket_receives_owner_run_events(self):
        with self.admin.websocket_connect("/ws/updates") as websocket:
            self.assertEqual(websocket.receive_json()["type"], "connected")
            run_id = self._start_demo(self.admin, "RunnerAdmin")
            message = websocket.receive_json()
            self.assertEqual(message["run_id"], run_id)
            self.assertEqual(message["type"], "status")
            self.assertEqual(message["status"], "queued")
            self.admin.post(
                f"/api/runs/{run_id}/stop",
                headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
            )
            self.assertTrue(self._wait_for(lambda: run_manager.get_run(run_id)["status"] == "stopped"))

    def test_continuous_task_is_exclusive_per_group(self):
        spec = replace(task_catalog()["demo"], kind="continuous")
        first = run_manager.create_run(
            {"id": self.RunnerAdmin_id, "acc": "RunnerAdmin"},
            spec,
            self.group_id,
            {"count": 60},
        )
        self.assertTrue(self._wait_for(lambda: len(run_manager.log_tail(first["id"])) >= 1))
        with self.assertRaises(ContinuousRunConflict) as raised:
            run_manager.create_run(
                {"id": self.RunnerOne_id, "acc": "RunnerOne"},
                spec,
                self.group_id,
                {"count": 60},
            )
        self.assertIn("RunnerAdmin", str(raised.exception))
        run_manager.control(first["id"], "stop")
        self.assertTrue(self._wait_for(lambda: run_manager.get_run(first["id"])["status"] == "stopped"))

    def test_hang_detection_and_restart_recovery(self):
        old = datetime.now(timezone.utc) - timedelta(minutes=20)
        with db.connect() as conn:
            cursor = conn.execute(
                """INSERT INTO runs
                   (user_id, group_id, task_id, status, created_at, started_at, last_log_at)
                   VALUES (?, ?, 'demo', 'running', ?, ?, ?)""",
                (
                    self.RunnerAdmin_id,
                    self.group_id,
                    old.isoformat(),
                    old.isoformat(),
                    old.isoformat(),
                ),
            )
            run_id = cursor.lastrowid
        isolated_manager = RunManager()
        isolated_manager._check_runs()
        self.assertTrue(isolated_manager.get_run(run_id)["suspected_hung"])
        isolated_manager.start()
        self.assertEqual(isolated_manager.get_run(run_id)["status"], "failed")
        self.assertEqual(isolated_manager.get_run(run_id)["error"], "Máy chủ khởi động lại")
        isolated_manager.shutdown()

    def test_concurrent_runs_are_private_and_controls_are_isolated(self):
        first = self._start_demo(self.admin, "RunnerAdmin")
        second = self._start_demo(self.one, "RunnerOne")
        self.assertTrue(self._wait_for(lambda: len(run_manager.log_tail(first)) >= 1))
        self.assertTrue(self._wait_for(lambda: len(run_manager.log_tail(second)) >= 1))

        self.assertEqual(self.two.get(f"/api/runs/{second}").status_code, 403)
        admin_run_ids = {run["id"] for run in self.admin.get("/api/runs").json()["runs"]}
        first_user_run_ids = {run["id"] for run in self.one.get("/api/runs").json()["runs"]}
        self.assertIn(first, admin_run_ids)
        self.assertNotIn(second, admin_run_ids)
        self.assertIn(second, first_user_run_ids)
        self.assertNotIn(first, first_user_run_ids)
        self.assertIn(
            second,
            [run["id"] for run in self.admin.get("/api/admin/runs").json()["runs"]],
        )

        pause = self.admin.post(
            f"/api/runs/{first}/pause",
            headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
        )
        self.assertEqual(pause.status_code, 200, pause.text)
        self.assertTrue(self._wait_for(lambda: run_manager.get_run(first)["status"] == "paused"))
        first_lines = len(run_manager.log_tail(first))
        second_lines = len(run_manager.log_tail(second))
        time.sleep(1.2)
        self.assertEqual(len(run_manager.log_tail(first)), first_lines)
        self.assertGreater(len(run_manager.log_tail(second)), second_lines)

        resume = self.admin.post(
            f"/api/runs/{first}/resume",
            headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
        )
        self.assertEqual(resume.status_code, 200, resume.text)
        self.assertTrue(self._wait_for(lambda: len(run_manager.log_tail(first)) > first_lines + 1))
        admin_stop = self.admin.post(
            f"/api/admin/runs/{second}/stop",
            headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
        )
        self.assertEqual(admin_stop.status_code, 200, admin_stop.text)
        owner_stop = self.admin.post(
            f"/api/runs/{first}/stop",
            headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
        )
        self.assertEqual(owner_stop.status_code, 200, owner_stop.text)
        self.assertTrue(self._wait_for(lambda: run_manager.get_run(first)["status"] == "stopped"))
        self.assertTrue(self._wait_for(lambda: run_manager.get_run(second)["status"] == "stopped"))

    def test_max_concurrency_queues_then_promotes_next_run(self):
        with patch.object(settings, "MAX_CONCURRENT_RUNS", 1):
            first = self._start_demo(self.admin, "RunnerAdmin")
            self.assertTrue(
                self._wait_for(lambda: run_manager.get_run(first)["status"] == "running")
            )
            second = self._start_demo(self.one, "RunnerOne")
            second_run = next(
                run
                for run in run_manager.list_runs(user_id=self.RunnerOne_id)["runs"]
                if run["id"] == second
            )
            self.assertEqual(second_run["status"], "queued")
            self.assertEqual(second_run["queue_position"], 1)
            self.assertTrue(self._wait_for(lambda: len(run_manager.log_tail(first)) > 0))
            self.admin.post(
                f"/api/runs/{first}/stop",
                headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
            )
            self.assertTrue(self._wait_for(lambda: run_manager.get_run(second)["status"] == "running"))
            self.assertTrue(self._wait_for(lambda: len(run_manager.log_tail(second)) > 0))
            self.admin.post(
                f"/api/runs/{second}/stop",
                headers={"X-CSRF-Token": self.RunnerAdmin_csrf},
            )
            self.assertTrue(self._wait_for(lambda: run_manager.get_run(second)["status"] == "stopped"))

    def test_result_download_checks_owner_and_rejects_paths(self):
        run_id = self._start_demo(self.one, "RunnerOne", count=1)
        self.assertTrue(self._wait_for(lambda: run_manager.get_run(run_id)["status"] == "completed", timeout=6))
        file_list = self.one.get(f"/api/runs/{run_id}/files")
        self.assertEqual(file_list.status_code, 200)
        self.assertEqual([item["name"] for item in file_list.json()["files"]], ["demo-result.txt"])
        download = self.one.get(f"/api/runs/{run_id}/files/demo-result.txt")
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download.content, b"1\r\n")
        self.assertEqual(self.two.get(f"/api/runs/{run_id}/files/demo-result.txt").status_code, 403)
        self.assertEqual(self.one.get(f"/api/runs/{run_id}/files/..%5Csecret.txt").status_code, 404)

    def test_monthly_report_uses_desktop_excel_logic_in_run_folder(self):
        import task_thong_ke_loi

        frame = pd.DataFrame(
            [{
                "Vấn đề": "Lỗi kiểm thử",
                "Ngày báo lỗi": "02/01/2025",
                "Nguyên nhân": "Nguồn kiểm thử",
                "Tần xuất": 1,
                "Trạng thái": "Mở",
            }]
        )
        with tempfile.TemporaryDirectory(prefix="ppc-web-excel-test-") as output:
            logs = []
            stop_event = threading.Event()
            pause_event = threading.Event()
            pause_event.set()
            context = RunContext(
                run_id=999,
                params={"month": datetime(2025, 1, 1).date()},
                cfg={},
                user_acc="RunnerAdmin",
                user_pwd="",
                log=logs.append,
                stop_event=stop_event,
                pause_event=pause_event,
                output_dir=output,
                ask_user=lambda *_args, **_kwargs: None,
            )
            with (
                patch.object(task_thong_ke_loi, "fetch_workbook", return_value=object()),
                patch.object(task_thong_ke_loi, "read_product_sheet", return_value=frame),
            ):
                import app_config

                app_config.set_runtime_overrides({}, {}, output, output)
                try:
                    result = _run_thong_ke_loi(context)
                finally:
                    app_config.clear_runtime_overrides()
            self.assertEqual(result.summary, "3 dòng, 0 mục cần kiểm tra")
            self.assertEqual(len(result.files), 1)
            workbook_path = Path(output) / result.files[0]
            workbook = load_workbook(workbook_path, read_only=True)
            try:
                self.assertEqual(workbook.sheetnames, ["CKS", "IVAN", "TVAN"])
                self.assertEqual(workbook["CKS"].cell(row=3, column=1).value, "Lỗi kiểm thử")
            finally:
                workbook.close()
            self.assertTrue(any("XUẤT BÁO CÁO THÀNH CÔNG" in line for line in logs))


if __name__ == "__main__":
    unittest.main()
