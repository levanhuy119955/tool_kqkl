import json
import queue
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from web import config_store, db, settings
from web.runner import bridge
from web.runner.manager import RunManager
from web.runner.worker import _listen_commands, run_worker
from web.server import _group_scoring_profiles, _task7_profiles_for_write
from web.tasks import RunResult, TaskSpec


def _password_echo(context):
    context.log(context.user_pwd)
    return RunResult(summary=context.user_pwd)


class Step14Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="ppc-step14-tests-")
        cls.root = Path(cls.temporary.name)
        cls.patches = [
            patch.object(settings, "DATA_ROOT", cls.root),
            patch.object(settings, "DB_PATH", cls.root / "test.db"),
            patch.object(settings, "RUNS_ROOT", cls.root / "runs"),
        ]
        for item in cls.patches:
            item.start()
        db.initialize()
        now = datetime.now(timezone.utc).isoformat()
        with db.connect() as conn:
            cls.group_id = conn.execute("SELECT id FROM groups LIMIT 1").fetchone()["id"]
            ids = {}
            for acc in ("PromptOwner", "OtherUser"):
                cursor = conn.execute(
                    """INSERT INTO users
                       (acc, display_name, pwd_hash, pwd_salt, pwd_enc, created_at)
                       VALUES (?, ?, '', '', '', ?)""",
                    (acc, acc, now),
                )
                ids[acc] = cursor.lastrowid
            cls.user_id = ids["PromptOwner"]
            cls.other_id = ids["OtherUser"]
        settings.RUNS_ROOT.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        bridge.configure(None, threading.Event(), threading.Event(), cls.root / "shots")
        for item in reversed(cls.patches):
            item.stop()
        cls.temporary.cleanup()

    def test_bridge_prompt_answer_timeout_and_stop(self):
        messages = queue.Queue()
        stop = threading.Event()
        pause = threading.Event()
        pause.set()
        bridge.configure(messages, stop, pause, self.root / "bridge-shots")
        answered = []
        worker = threading.Thread(
            target=lambda: answered.append(bridge.ask_user("otp", "Nhập OTP", timeout=3))
        )
        worker.start()
        request = messages.get(timeout=2)
        bridge.handle_command(
            {"type": "prompt_answer", "request_id": request["request_id"], "answer": "123456"}
        )
        worker.join(timeout=2)
        self.assertEqual(answered, ["123456"])

        errors = []
        worker = threading.Thread(
            target=lambda: self._capture_error(errors, lambda: bridge.ask_user("text", "Ghi chú", timeout=1))
        )
        worker.start()
        expired_request = messages.get(timeout=2)
        worker.join(timeout=3)
        self.assertEqual(errors, ["Hết thời gian chờ người dùng trả lời."])
        expired_event = messages.get(timeout=1)
        self.assertEqual(expired_event["request_id"], expired_request["request_id"])
        self.assertEqual(expired_event["type"], "prompt_expired")

        stopped = []
        worker = threading.Thread(
            target=lambda: self._capture_error(stopped, lambda: bridge.ask_user("confirm", "Tiếp tục?", timeout=5))
        )
        worker.start()
        messages.get(timeout=2)
        stop.set()
        worker.join(timeout=2)
        self.assertEqual(stopped, ["Đã hủy yêu cầu do lượt chạy bị dừng."])

    @staticmethod
    def _capture_error(output, operation):
        try:
            operation()
        except (InterruptedError, TimeoutError) as exc:
            output.append(str(exc))

    def test_prompt_storage_never_persists_answer_and_checks_owner(self):
        manager = RunManager()
        commands = queue.Queue()
        with db.connect() as conn:
            cursor = conn.execute(
                """INSERT INTO runs (user_id, group_id, task_id, status, created_at)
                   VALUES (?, ?, 'demo', 'running', ?)""",
                (self.user_id, self.group_id, datetime.now(timezone.utc).isoformat()),
            )
            run_id = cursor.lastrowid
        manager._jobs[run_id] = {"commands": commands}
        manager._create_prompt(
            run_id,
            {
                "request_id": "test-prompt-token",
                "kind": "choice",
                "message": "Chọn phương án",
                "options": ["A", "B"],
                "timeout": 60,
            },
        )
        prompt = manager.open_prompts(self.user_id)[0]
        self.assertEqual(manager.open_prompts(self.other_id), [])
        with self.assertRaises(PermissionError):
            manager.answer_prompt(prompt["id"], self.other_id, "A")
        manager.answer_prompt(prompt["id"], self.user_id, "B")
        command = commands.get_nowait()
        self.assertEqual(command["answer"], "B")
        with db.connect() as conn:
            saved = conn.execute("SELECT status, answered_at FROM prompts WHERE id = ?", (prompt["id"],)).fetchone()
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(prompts)")}
        self.assertEqual(saved["status"], "answered")
        self.assertTrue(saved["answered_at"])
        self.assertNotIn("answer", columns)
        manager._jobs.clear()

    def test_worker_redacts_user_password_from_log_result_and_run_file(self):
        secret = "never-store-this-password"
        messages = queue.Queue()
        commands = queue.Queue()
        task = TaskSpec(
            id="password_test",
            name="password test",
            menu="test",
            kind="report",
            services=("ccs",),
            supports_pause=False,
            params=(),
            run=_password_echo,
        )
        run_id = 50001
        output_dir = self.root / "worker-files"
        data_dir = self.root / "worker-data"
        with patch("web.runner.worker.task_catalog", return_value={task.id: task}):
            run_worker(
                run_id, task.id, {}, "PromptOwner", str(output_dir), {}, {}, str(data_dir),
                messages, commands, secret, self.group_id, self.user_id, str(self.root / "groups"),
            )
        received = []
        while not messages.empty():
            received.append(messages.get_nowait())
        self.assertTrue(received)
        payload = json.dumps(received, ensure_ascii=False)
        self.assertNotIn(secret, payload)
        run_dir = settings.RUNS_ROOT / str(run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        manager = RunManager()
        for item in received:
            if item["type"] == "log":
                manager._append_log(run_id, item["level"], item["line"])
        with db.connect() as conn:
            cursor = conn.execute(
                """INSERT INTO runs (user_id, group_id, task_id, status, params_json, created_at)
                   VALUES (?, ?, ?, 'completed', '{}', ?)""",
                (self.user_id, self.group_id, task.id, datetime.now(timezone.utc).isoformat()),
            )
            self.assertNotIn(secret, json.dumps(dict(conn.execute("SELECT * FROM runs WHERE id = ?", (cursor.lastrowid,)).fetchone())))
        self.assertNotIn(secret, (run_dir / "log.txt").read_text(encoding="utf-8"))

    def test_persist_keys_are_allowlisted_and_versioned_in_group_scope(self):
        manager = RunManager()
        with db.connect() as conn:
            cursor = conn.execute(
                """INSERT INTO runs (user_id, group_id, task_id, status, created_at)
                   VALUES (?, ?, 'test_persist', 'completed', ?)""",
                (self.user_id, self.group_id, datetime.now(timezone.utc).isoformat()),
            )
            run_id = cursor.lastrowid
        spec = type("Spec", (), {"persist_keys": ("state",)})()
        with patch("web.runner.manager.task_catalog", return_value={"test_persist": spec}):
            manager._persist_task_state(run_id, {"state": {"done": [1]}, "not_allowed": "secret"})
        effective = config_store.get_effective_config(self.user_id, self.group_id, "test_persist")
        self.assertEqual(effective["config"]["state"], {"done": [1]})
        self.assertNotIn("not_allowed", effective["config"])
        versions = config_store.versions("group", str(self.group_id), "test_persist")
        self.assertIn("tự lưu bởi lượt", versions[0]["note"])

    def test_task7_group_profile_is_used_without_creating_desktop_defaults(self):
        import app_config
        from web.runner.worker import _stage_scoring_profiles

        run_data = self.root / "profile-run-data"
        group_data = self.root / "groups" / str(self.group_id) / "ra_soat_log_nkxl"
        default_profile = {
            "id": "group-task7-default",
            "task": "task7",
            "ten": "Hồ sơ mặc định",
            "cot": [],
            "nhan_vien": [],
            "nguon": {"min_kb": 300, "max_kb": 1000, "ca": "", "chieu": "ca_hai"},
        }
        selected_profile = {
            **default_profile,
            "id": "group-task7-selected",
            "ten": "Hồ sơ được chọn",
            "cot": [{"id": "c1", "ten": "Cột của hồ sơ đã chọn"}],
        }
        cfg = {
            "cau_hinh_cham_profiles": [default_profile, selected_profile],
            "cau_hinh_cham_active_id": default_profile["id"],
        }
        _stage_scoring_profiles(
            "ra_soat_log_nkxl", {"profile_id": selected_profile["id"]}, cfg, run_data
        )
        self.assertEqual(cfg["task7_active_profile"], selected_profile["id"])
        app_config.set_runtime_overrides(cfg, {}, str(run_data), str(self.root / "files"))
        app_config._runtime_overrides["config"]["_ppc_group_data_dir"] = str(group_data)
        try:
            import cau_hinh_cham

            active = cau_hinh_cham.load_active("task7")
            self.assertEqual(active["ten"], "Hồ sơ được chọn")
            staged = list((run_data / "cau_hinh_cham").glob("*.cauhinh.json"))
            self.assertEqual(len(staged), 1)
            self.assertEqual(json.loads(staged[0].read_text(encoding="utf-8"))["id"], selected_profile["id"])
        finally:
            app_config.clear_runtime_overrides()

    def test_task7_profile_listing_uses_group_scope_only(self):
        user_profile = {"id": "personal-task7", "task": "task7", "ten": "Cá nhân"}
        group_profile = {"id": "group-task7", "task": "task7", "ten": "Nhóm"}
        config_store.save_config(
            "user", str(self.user_id), "ra_soat_log_nkxl", self.user_id,
            values={"cau_hinh_cham_profiles": [user_profile]},
        )
        self.assertEqual(_group_scoring_profiles(self.group_id), [])
        config_store.save_config(
            "group", str(self.group_id), "ra_soat_log_nkxl", self.user_id,
            values={"cau_hinh_cham_profiles": [group_profile]},
        )
        self.assertEqual(_group_scoring_profiles(self.group_id), [group_profile])

    def test_playwright_hooks_track_new_and_persistent_context_pages(self):
        import sys
        import types

        page = object()
        context = type("FakeContextInstance", (), {"pages": [page]})()

        class FakeBrowserContext:
            def new_page(self):
                return page

        class FakeBrowserType:
            def launch_persistent_context(self, *_args, **_kwargs):
                return context

        original_new_page = FakeBrowserContext.new_page
        original_launch = FakeBrowserType.launch_persistent_context
        package = types.ModuleType("playwright")
        package.__path__ = []
        sync_api = types.ModuleType("playwright.sync_api")
        sync_api.BrowserContext = FakeBrowserContext
        sync_api.BrowserType = FakeBrowserType
        try:
            bridge.configure(queue.Queue(), threading.Event(), threading.Event(), self.root / "shots")
            with patch.dict(sys.modules, {"playwright": package, "playwright.sync_api": sync_api}):
                self.assertTrue(bridge.install_playwright_hooks())
                browser_context = FakeBrowserContext()
                self.assertIs(browser_context.new_page(), page)
                self.assertIs(FakeBrowserType().launch_persistent_context("profile"), context)
                self.assertEqual(bridge._pages, [page, page])
        finally:
            FakeBrowserContext.new_page = original_new_page
            FakeBrowserType.launch_persistent_context = original_launch
            bridge.configure(None, None, None, self.root / "shots", screenshots_enabled=False)

    def test_task7_group_save_versions_selected_profile_and_preserves_task71(self):
        scope_id = str(900000 + int(time.time() * 1000) % 90000)
        task_id = "ra_soat_log_nkxl"
        task7 = {
            "id": "team-profile",
            "task": "task7",
            "ten": "Task 7 nhóm",
            "phien_ban": 3,
            "nhan_vien": [{"acc": "AnHV", "ext": "101", "bat": True, "so_log": 2, "sdt": ""}],
            "nguon": {"ca": "", "min_kb": 300, "max_kb": 1000, "chieu": "ca_hai"},
            "cot": [{"id": "c1", "ten": "Không được sửa ở Đợt 1.4"}],
        }
        task71 = {"id": "separate-task71", "task": "task71", "cot": [{"id": "c9"}]}
        config_store.save_config(
            "group", scope_id, task_id, self.user_id,
            values={"cau_hinh_cham_profiles": [task7, task71]},
        )
        updated = {
            **task7,
            "nhan_vien": [{"acc": "AnHV", "ext": "101", "bat": True, "so_log": 4, "sdt": "0912345678"}],
            "nguon": {"ca": "Ca sáng (07h30 - 12h00)", "min_kb": 320, "max_kb": 1100, "chieu": "goi_vao"},
            "cot": [{"id": "malicious", "ten": "ignore"}],
        }
        values = {"cau_hinh_cham_profiles": [updated, task71]}
        _task7_profiles_for_write("group", scope_id, values)
        saved = config_store.save_config("group", scope_id, task_id, self.user_id, values=values)
        profiles = saved["data"]["cau_hinh_cham_profiles"]
        saved_task7 = next(profile for profile in profiles if profile["task"] == "task7")
        saved_task71 = next(profile for profile in profiles if profile["task"] == "task71")
        self.assertEqual(saved_task7["phien_ban"], 4)
        self.assertEqual(saved_task7["cot"], task7["cot"])
        self.assertEqual(saved_task7["nhan_vien"][0]["so_log"], 4)
        self.assertEqual(saved_task71, task71)
        self.assertEqual(saved["version"], 2)

    def test_live_work59_config_is_sent_and_applied_inside_worker(self):
        import app_config

        manager = RunManager()
        command_queue = queue.Queue()
        run_config = {
            "source_users": ["AnHV"],
            "target_users": ["BinhHV"],
            "interval_seconds": 45,
        }
        config_store.save_config(
            "group", str(self.group_id), "chuyen_viec_59", self.user_id,
            values={
                "work59_config": run_config,
                "work59_all_accs": ["AnHV", "BinhHV"],
            },
        )
        with db.connect() as conn:
            cursor = conn.execute(
                """INSERT INTO runs (user_id, group_id, task_id, status, created_at)
                   VALUES (?, ?, 'chuyen_viec_59', 'running', ?)""",
                (self.user_id, self.group_id, datetime.now(timezone.utc).isoformat()),
            )
            run_id = cursor.lastrowid
        manager._jobs[run_id] = {"commands": command_queue}
        applied = manager.apply_live_task_config("chuyen_viec_59", "group", str(self.group_id))
        self.assertEqual(applied, [run_id])
        update = command_queue.get_nowait()
        self.assertEqual(update["type"], "config_update")
        self.assertEqual(update["config"]["work59_config"], run_config)

        app_config.set_runtime_overrides({}, {}, str(self.root / "runtime-data"), str(self.root / "runtime-files"))
        stop_event = threading.Event()
        pause_event = threading.Event()
        worker_listener = threading.Thread(
            target=_listen_commands,
            args=(command_queue, stop_event, pause_event),
            daemon=True,
        )
        try:
            worker_listener.start()
            command_queue.put(update)
            deadline = time.monotonic() + 2
            while app_config.read_config().get("work59_config") != run_config and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(app_config.read_config()["work59_config"], run_config)
            command_queue.put("stop")
            worker_listener.join(timeout=2)
        finally:
            stop_event.set()
            worker_listener.join(timeout=1)
            app_config.clear_runtime_overrides()
            manager._jobs.clear()
            with db.connect() as conn:
                conn.execute("UPDATE runs SET status = 'failed' WHERE id = ?", (run_id,))
