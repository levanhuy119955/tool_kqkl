"""Persistent run queue with an isolated spawned process for every run."""

import asyncio
import json
import logging
import multiprocessing
import os
import queue
import re
import subprocess
import threading
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.fernet import InvalidToken

from web import config_store, db, security, settings
from web.runner.worker import run_worker
from web.tasks import task_catalog

logger = logging.getLogger("ppc_web.runner")
FOLLOWUP_RETRY_SECONDS = 15 * 60     # lượt tự gọi bị lỗi -> chạy lại sau 15 phút
ACTIVE_STATUSES = ("running", "paused", "stopping")
TERMINAL_STATUSES = ("completed", "failed", "stopped")
CERT_TASK_IDS = ("kiem_tra_cert", "gia_han_cert", "export_cert_vpn")
VALA_RELAY_TASK_ID = "vala_relay"
# Dấu hiệu "không tìm thấy phần tử trên trang" trong dòng log lỗi -> nghi Vala / CCS / EJBCA đổi giao diện
UI_CHANGE_RE = re.compile(
    r"không thấy (ô|nút|dòng|cột|bảng|menu|link)|không tìm thấy (ô|nút|phần tử)|không điền được form|"
    r"Locator\.(click|fill|wait_for)|waiting for (locator|get_by)|Timeout \d+ms exceeded",
    re.IGNORECASE,
)


def _vala_lock_key(catalog, task_id):
    """Profile Chrome Vala mà task dùng: 'relay' (Task 8, profile riêng) / 'vala' (báo cáo ngày, KPI...) / None.
    Mỗi người chỉ chạy 1 lượt cùng lúc trên MỖI profile (Chrome không mở 1 profile 2 lần)."""
    task = catalog.get(task_id)
    if not task or "vala" not in task.services:
        return None
    return "relay" if task_id == VALA_RELAY_TASK_ID else "vala"
CERT_SHARED_SECRETS = ("ejbca_login_p12", "ejbca_login_password", "cert_password")
LOW_PRIORITY = 50           # mức mặc định (Gán thư, Mail AI, chạy tay...): không được chiếm chỗ chạy cuối cùng


def _run_priority(catalog, row) -> int:
    """Mức ưu tiên của 1 lượt (nhỏ chạy trước). Lượt rà soát định kỳ (_quiet) của task mốc giờ xếp sau Báo cáo đầu ngày."""
    task = catalog.get(row["task_id"])
    level = task.priority if task else LOW_PRIORITY
    try:
        quiet = bool(json.loads(row["params_json"] or "{}").get("_quiet"))
    except (TypeError, ValueError, KeyError, IndexError):
        quiet = False
    return max(level, 30) if quiet else level


def _run_locks(catalog, row) -> set:
    """Khóa 1 lượt giữ khi chạy: Chrome Vala của người chạy + tài nguyên dùng chung của nhóm (TaskSpec.locks).
    Lượt đang CHỜ NHẬP (OTP Vala) chỉ giữ Chrome Vala: Báo cáo đầu ngày / Cấu hình trực chỉ hỏi OTP ở bước gửi Vala cuối
    lượt, sau khi đã làm xong Work 59 / tổng đài -> không để 1 OTP chưa ai nhập chặn mốc trực."""
    keys = set()
    vala = _vala_lock_key(catalog, row["task_id"])
    if vala:
        keys.add(("vala", row["user_id"], vala))
    if "waiting_prompt_id" in row.keys() and row["waiting_prompt_id"]:
        return keys
    task = catalog.get(row["task_id"])
    for resource in (task.locks if task else ()):
        keys.add(("res", row["group_id"], resource))
    return keys


MAINTENANCE_MAX = timedelta(minutes=30)     # quên không khởi động lại -> tự hết, lịch chạy lại bình thường
RESTART_ERROR = "Máy chủ khởi động lại"
# task liên tục (Mail AI) tự dừng khi bật 'Chuẩn bị khởi động lại' -> lịch tự bật lại như lượt bị ngắt vì khởi động lại
MAINT_STOP_ERROR = "Dừng để khởi động lại máy chủ"


def interrupted_by_restart(status, error) -> bool:
    """lượt bị ngắt vì máy chủ khởi động lại (tắt cứng, hoặc tự dừng khi chuẩn bị khởi động lại) -> lịch bật lại"""
    return (status, error) in (("failed", RESTART_ERROR), ("stopped", MAINT_STOP_ERROR))


def maintenance_since() -> str:
    """Quản trị bấm 'Chuẩn bị khởi động lại': từ lúc đó không tạo / chạy lượt mới -> 'HH:MM dd/mm' ('' = không bật)"""
    with db.connect() as conn:
        row = conn.execute("SELECT value FROM scheduler_state WHERE key = 'maintenance'").fetchone()
    if not row:
        return ""
    try:
        since = datetime.fromisoformat(row["value"])
    except ValueError:
        since = datetime.now()
    if datetime.now() - since > MAINTENANCE_MAX:
        set_maintenance(False)
        return ""
    return f"{since:%H:%M %d/%m}"


def set_maintenance(on: bool):
    with db.connect() as conn:
        if on:
            conn.execute("INSERT OR REPLACE INTO scheduler_state(key, value) VALUES ('maintenance', ?)",
                         (datetime.now().isoformat(timespec="seconds"),))
        else:
            conn.execute("DELETE FROM scheduler_state WHERE key = 'maintenance'")


def pick_runs(queued, active, catalog, available) -> list:
    """Chọn lượt đang xếp hàng được chạy ngay: theo mức ưu tiên rồi giờ tạo; bỏ qua lượt trùng khóa với lượt đang chạy.
    Lượt ưu tiên cao bị chặn vẫn GIỮ CHỖ khóa của nó (lượt thấp hơn cùng tài nguyên không được chen lên trước).
    Lượt mức thấp không lấy chỗ chạy cuối cùng -> mốc cấu hình trực / báo cáo luôn còn chỗ."""
    busy = set()
    for item in active:
        busy |= _run_locks(catalog, item)
    order = sorted(queued, key=lambda r: (_run_priority(catalog, r), r["created_at"] or "", r["id"]))
    picked = []
    for row in order:
        if len(picked) >= available:
            break
        keys = _run_locks(catalog, row)
        blocked = bool(keys & busy)
        busy |= keys
        if blocked:
            continue                                    # giữ trong hàng đợi, vòng sau thử lại
        if _run_priority(catalog, row) >= LOW_PRIORITY and available - len(picked) <= 1 \
                and settings.MAX_CONCURRENT_RUNS > 1:
            continue
        picked.append(row)
    return picked


def _roster_patch_days(done: dict, patch: dict) -> tuple:
    """Ngày nào được ghi bản đồng bộ của lượt Rà soát vào Lịch đã chốt: chỉ khi ngày đó KHÔNG bị ✔ Chốt lại trong lúc lượt
    chạy ('_at' – lúc chốt – vẫn như bản lượt đã đọc). -> ({ngày: bản ghi}, [ngày bỏ qua]) (C3 – báo cáo kiến trúc 11/11)"""
    apply, stale = {}, []
    for day, rec in patch.items():
        if not isinstance(rec, dict):
            continue
        cur = done.get(day)
        if isinstance(cur, dict) and cur.get("_at") != rec.get("_at"):
            stale.append(day)
        else:
            apply[day] = rec
    return apply, stale


def utc_now():
    return datetime.now(timezone.utc).isoformat()


class ContinuousRunConflict(Exception):
    pass


class RunManager:
    def __init__(self):
        self._lock = threading.RLock()
        self._thread = None
        self._stopping = threading.Event()
        self._wake = threading.Event()
        self._jobs = {}
        self._publisher = None
        self._access_cache_lock = threading.Lock()
        self._run_owners = {}
        self._ui_alerted = set()        # lượt đã gửi cảnh báo "giao diện có thể đã thay đổi" (mỗi lượt 1 lần)
        self._admin_ids = set()
        self._access_cache_refreshed_at = 0.0
        self._last_log_db_update = {}
        self._run_configs = {}
        self._run_credentials = {}
        self._subscribers = {}
        self._user_subscribers = {}
        self._subscriber_lock = threading.RLock()
        self._context = multiprocessing.get_context("spawn")
        self._heartbeat = time.monotonic()  # vòng lặp chạy lượt cập nhật mỗi vòng; watchdog thấy cũ -> báo treo
        self._loop_stuck_since = None
        self._watchdog = None

    def set_publisher(self, publisher):
        self._publisher = publisher

    def start(self):
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            db.initialize()
            settings.RUNS_ROOT.mkdir(parents=True, exist_ok=True)
            with db.connect() as conn:
                interrupted = conn.execute(
                    "SELECT id FROM runs WHERE status IN ('running', 'paused', 'stopping')"
                ).fetchall()
                conn.execute(
                    """UPDATE runs SET status = 'failed', ended_at = ?, pid = NULL,
                       error = ?, suspected_hung = 0
                       WHERE status IN ('running', 'paused', 'stopping')""",
                    (utc_now(), RESTART_ERROR),
                )
                conn.execute(
                    """UPDATE prompts SET status = 'cancelled'
                       WHERE status = 'open' AND run_id IN (
                           SELECT id FROM runs WHERE status = 'failed'
                       )"""
                )
            set_maintenance(False)          # đã khởi động lại xong -> hết chế độ chuẩn bị khởi động lại
            for row in interrupted:
                self._append_log(row["id"], "warning", "Lượt bị đánh dấu lỗi do máy chủ khởi động lại.")
                self._publish(row["id"], {"type": "status", "status": "failed"})
            self._refresh_access_cache(force=True)
            self._stopping.clear()
            self._thread = threading.Thread(target=self._run_loop, name="ppc-run-manager", daemon=True)
            self._heartbeat = time.monotonic()
            self._thread.start()
            if not (self._watchdog and self._watchdog.is_alive()):
                self._watchdog = threading.Thread(target=self._watchdog_loop, name="ppc-run-watchdog", daemon=True)
                self._watchdog.start()

    LOOP_STUCK_SECONDS = 120

    def _watchdog_loop(self):
        """01/12: lượt bấm chạy mà mãi 'Đang chờ dòng log đầu tiên' = vòng lặp chạy lượt bị kẹt (cũng là chỗ báo lượt
        treo nên không ai báo). Thread riêng: kẹt > 2 phút -> ghi stack mọi thread vào server.log + 🔔 quản trị + băng đỏ."""
        while not self._stopping.wait(30):
            try:
                self._watchdog_tick(time.monotonic())
            except Exception:
                logger.exception("Run watchdog failed.")

    def _watchdog_tick(self, now_mono):
        stale = now_mono - self._heartbeat > self.LOOP_STUCK_SECONDS
        if stale and not self._loop_stuck_since:
            self._loop_stuck_since = datetime.now() - timedelta(seconds=now_mono - self._heartbeat)
            import sys
            import traceback

            names = {t.ident: t.name for t in threading.enumerate()}
            dump = "\n".join(f"--- {names.get(ident, ident)}\n" + "".join(traceback.format_stack(frame))
                             for ident, frame in sys._current_frames().items())
            logger.error("Vòng lặp chạy lượt KẸT từ %s – stack các thread:\n%s",
                         self._loop_stuck_since.strftime("%H:%M:%S"), dump)
            from web import notifications

            with db.connect() as conn:
                admin_ids = [r["id"] for r in conn.execute(
                    "SELECT id FROM users WHERE is_admin = 1 AND status = 'active'").fetchall()]
            notifications.notify(admin_ids, "runner_stuck",
                                 f"⚠ Bộ chạy lượt bị kẹt từ {self._loop_stuck_since:%H:%M %d/%m}",
                                 "Lượt mới không khởi chạy được, lượt đang chạy không nhận log. "
                                 "Khởi động lại server web; stack đã ghi vào server.log để tìm nguyên nhân.")
        elif not stale and self._loop_stuck_since:
            logger.warning("Vòng lặp chạy lượt chạy lại bình thường (kẹt từ %s)", self._loop_stuck_since)
            self._loop_stuck_since = None

    def loop_alert(self) -> str:
        """Câu cho băng đỏ đầu trang – rỗng nếu bình thường"""
        if not self._loop_stuck_since:
            return ""
        return (f"Bộ chạy lượt của server bị KẸT từ {self._loop_stuck_since:%H:%M %d/%m}: bấm chạy sẽ chỉ hiện "
                "'Đang chờ dòng log đầu tiên'. Báo quản trị khởi động lại server web.")

    def stop_continuous_for_maintenance(self) -> list:
        """Bật 'Chuẩn bị khởi động lại': lượt task liên tục (Mail AI) không bao giờ tự xong -> bảo dừng; task dừng ở chỗ an
        toàn (xong hồ sơ đang làm), chờ tối đa stop_grace_seconds. Trả về các lượt đã bảo dừng"""
        with self._lock:
            ids = [run_id for run_id, job in self._jobs.items()
                   if job.get("continuous") and not job.get("stop_requested_at") and not job.get("finished")]
        stopped = []
        for run_id in ids:
            try:
                self.control(run_id, "stop")
            except (KeyError, ValueError):
                continue
            with self._lock:
                job = self._jobs.get(run_id)
                if job:
                    job["maint_stop"] = True
            self._append_log(run_id, "warning", "Quản trị bật 'Chuẩn bị khởi động lại' -> dừng sau khi xong việc đang "
                                                "làm; khởi động lại server xong lịch tự bật lại.")
            stopped.append(run_id)
        return stopped

    def shutdown(self):
        self._stopping.set()
        self._wake.set()
        with self._lock:
            jobs = list(self._jobs.items())
        for run_id, job in jobs:
            try:
                job["commands"].put_nowait("stop")
                job["stop_requested_at"] = time.monotonic()
            except (queue.Full, OSError, ValueError):
                logger.exception("Could not send stop command to run %s during shutdown.", run_id)
        deadline = time.monotonic() + settings.RUN_STOP_GRACE_SECONDS
        for run_id, job in jobs:
            process = job["process"]
            process.join(timeout=max(0, deadline - time.monotonic()))
            if process.is_alive():
                self._kill_process_tree(process.pid)
                process.join(timeout=2)
                self._set_terminal(run_id, "stopped", "Máy chủ đang tắt.")
        thread = self._thread
        if thread and thread.is_alive():
            thread.join(timeout=3)
        with self._lock:
            self._jobs.clear()
            self._thread = None
        self._run_configs.clear()
        self._run_credentials.clear()

    def _build_run_config(self, user_id, task, group_id, extra_secrets=None) -> dict:
        """Cấu hình + bí mật đầy đủ của 1 lượt (gộp khóa dùng chung từ task khác). Dùng cho cả create_run lẫn lượt còn
        xếp hàng sau khi khởi động lại server -> 2 đường không còn lệch nhau (C4 – báo cáo kiến trúc 11/11)"""
        effective = config_store.get_effective_config(user_id, group_id, task.id)
        if extra_secrets:
            effective["secrets"].update(extra_secrets)      # chỉ trong bộ nhớ của lượt, không ghi CSDL
        if task.id in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71") and group_id is not None:
            group_config = config_store._entry("group", str(group_id), task.id)["data"]
            effective["config"]["cau_hinh_cham_profiles"] = group_config.get("cau_hinh_cham_profiles", [])
            effective["config"]["cau_hinh_cham_active_id"] = group_config.get("cau_hinh_cham_active_id", "")
        if task.id in ("bao_cao_ngay", "thong_ke_thu7", "bao_cao_kpi", "xep_lich"):
            # Như desktop: các báo cáo tỷ lệ đáp ứng dùng chung Danh bạ SML, ngưỡng tỷ lệ đạt, giờ SQL... của cài đặt 2.2
            tldu_config = config_store.get_effective_config(user_id, group_id, "kiem_tra_tldu")["config"]
            for key, value in tldu_config.items():
                if key.startswith("tldu_") and key not in effective["config"]:
                    effective["config"][key] = value
            if "tldu_staff" in tldu_config:
                # danh bạ SML dựng theo 'ai nghe hàng đợi' riêng của Kiểm tra tỷ lệ (không theo cột cũ của Nhân sự)
                effective["config"]["tldu_staff"] = tldu_config["tldu_staff"]
        if task.id in ("cau_hinh_truc", "thong_ke_thu7", "bao_cao_ngay"):
            # Lịch đã chốt (roster_done + roster_cfg) của Xếp lịch: Tự động cấu hình trực / NV Nghe – Gọi của Số liệu Thứ 7 /
            # Báo cáo đầu ngày T7-CN-lễ chia hồ sơ 59 cho người lịch cho nhận (thiếu -> lặng lẽ chia cho Acc ca ngày, T7 14/11)
            roster_config = config_store.get_effective_config(user_id, group_id, "xep_lich")["config"]
            for key, value in roster_config.items():
                if key.startswith("roster_") and key not in effective["config"]:
                    effective["config"][key] = value
        if task.id == "cham_thu_task7" or (task.id == "ra_soat_log_nkxl_71" and not effective["config"].get("ai_model")):
            # Chấm thử (và 7.1 chưa chọn mô hình riêng) dùng đúng mô hình AI mà task 7 của nhóm đang dùng
            task7_config = config_store.get_effective_config(user_id, group_id, "ra_soat_log_nkxl")["config"]
            if task7_config.get("ai_model"):
                effective["config"]["ai_model"] = task7_config["ai_model"]
        if task.id in CERT_TASK_IDS:
            # Như desktop: chứng thư đăng nhập EJBCA + mật khẩu chung chứng thư số đặt 1 lần, dùng chung 3 task 1 / 1.1 / 1.2
            for other_id in CERT_TASK_IDS:
                if other_id == task.id:
                    continue
                other_secrets = config_store.get_effective_config(user_id, group_id, other_id)["secrets"]
                for key in CERT_SHARED_SECRETS:
                    if not effective["secrets"].get(key) and other_secrets.get(key):
                        effective["secrets"][key] = other_secrets[key]
        return effective

    def create_run(self, user, task, group_id, params, extra_secrets=None, schedule_id=None, share_user_ids=None,
                   parent_run_id=None):
        self.start()
        effective = self._build_run_config(user["id"], task, group_id, extra_secrets)
        user_pwd = ""
        if "ccs" in task.services or "vala" in task.services:
            with db.connect() as conn:
                credential = conn.execute("SELECT pwd_enc FROM users WHERE id = ?", (user["id"],)).fetchone()
            if not credential or not credential["pwd_enc"]:
                raise ValueError("Không tìm thấy mật khẩu CCS đã xác minh. Hãy đăng nhập lại.")
            user_pwd = security.decrypt_secret(credential["pwd_enc"])
        with db.connect() as conn:
            # lượt phụ ("_side": vd Lấy thư mẫu của Mail AI – chỉ đọc, tài khoản người bấm) không tính là lượt của hàng đợi
            if task.one_at_a_time and not params.get("_side"):
                conn.execute("BEGIN IMMEDIATE")
                row = conn.execute(
                    """SELECT r.id, r.user_id, r.started_at, r.created_at, u.acc
                       FROM runs r JOIN users u ON u.id = r.user_id
                       WHERE r.task_id = ? AND r.group_id IS ? AND r.status IN
                       ('queued', 'running', 'paused', 'stopping')
                       AND r.params_json NOT LIKE '%"_side": true%'
                       ORDER BY r.created_at LIMIT 1""",
                    (task.id, group_id),
                ).fetchone()
                if row:
                    when = row["started_at"] or row["created_at"]
                    try:
                        when = datetime.fromisoformat(when.replace("Z", "+00:00")).astimezone(
                            timezone(timedelta(hours=7))
                        ).strftime("%d/%m/%Y %H:%M")
                    except ValueError:
                        when = "không rõ thời điểm"
                    raise ContinuousRunConflict(
                        f"Đang chạy bởi {row['acc']} từ {when} (lượt #{row['id']})."
                    )
            cursor = conn.execute(
                """INSERT INTO runs
                   (user_id, group_id, task_id, status, params_json, created_at, schedule_id, share_json,
                    parent_run_id)
                   VALUES (?, ?, ?, 'queued', ?, ?, ?, ?, ?)""",
                (
                    user["id"],
                    group_id,
                    task.id,
                    json.dumps(params, ensure_ascii=False),
                    utc_now(),
                    schedule_id,
                    json.dumps(sorted({int(x) for x in share_user_ids or []})),
                    parent_run_id,
                ),
            )
            run_id = cursor.lastrowid
            # gán TRƯỚC khi khối with commit: vòng lặp 0,25 s chỉ thấy lượt sau commit -> luôn có cấu hình đầy đủ
            self._run_configs[run_id] = (effective["config"], effective["secrets"])
            if user_pwd:
                self._run_credentials[run_id] = user_pwd
        with self._access_cache_lock:
            self._run_owners[run_id] = user["id"]
        run_directory = self._run_dir(run_id)
        (run_directory / "files").mkdir(parents=True, exist_ok=True)
        (run_directory / "data").mkdir(parents=True, exist_ok=True)
        (run_directory / "shots").mkdir(parents=True, exist_ok=True)
        (run_directory / "log.txt").touch(exist_ok=True)
        db.audit(user["id"], "run_queued", task.id, f"Lượt #{run_id}")
        self._wake.set()
        self._publish(run_id, {"type": "status", "status": "queued"})
        return self._serialize(self._fetch_row(run_id), self._queue_positions().get(run_id))

    def get_run(self, run_id):
        with db.connect() as conn:
            row = conn.execute(
                """SELECT r.*, u.acc AS user_acc, g.name AS group_name
                   FROM runs r JOIN users u ON u.id = r.user_id
                   LEFT JOIN groups g ON g.id = r.group_id WHERE r.id = ?""",
                (run_id,),
            ).fetchone()
        return self._serialize(row) if row else None

    def list_runs(self, user_id=None, status="", task_id="", user_query=""):
        query = """SELECT r.*, u.acc AS user_acc, g.name AS group_name
                   FROM runs r JOIN users u ON u.id = r.user_id
                   LEFT JOIN groups g ON g.id = r.group_id WHERE 1 = 1"""
        params = []
        if user_id is not None:
            query += " AND r.user_id = ?"
            params.append(user_id)
        if status:
            if status == "waiting_input":
                query += " AND r.status = 'running' AND r.waiting_prompt_id IS NOT NULL"
            else:
                query += " AND r.status = ?"
                params.append(status)
                if status == "running":
                    query += " AND r.waiting_prompt_id IS NULL"
        if task_id:
            query += " AND r.task_id = ?"
            params.append(task_id)
        if user_query:
            query += " AND u.acc LIKE ?"
            params.append(f"%{user_query}%")
        query += (
            " ORDER BY r.suspected_hung DESC, "
            "CASE WHEN r.status IN ('queued','running','paused','stopping') THEN 0 ELSE 1 END, "
            "r.created_at DESC, r.id DESC"
        )
        with db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            totals_query = """SELECT
                    SUM(CASE WHEN status IN ('running','paused','stopping') THEN 1 ELSE 0 END) AS active,
                    SUM(CASE WHEN status = 'queued' THEN 1 ELSE 0 END) AS queued
                   FROM runs"""
            total_params = ()
            if user_id is not None:
                totals_query += " WHERE user_id = ?"
                total_params = (user_id,)
            totals = conn.execute(totals_query, total_params).fetchone()
        queue_positions = self._queue_positions()
        return {
            "runs": [
                self._serialize(row, queue_positions.get(row["id"]))
                for row in rows
            ],
            "active": int(totals["active"] or 0),
            "maximum": settings.MAX_CONCURRENT_RUNS,
            "queued": int(totals["queued"] or 0),
        }

    def task_statuses(self, user_id):
        tasks = task_catalog()
        by_task = {}
        # task 1 lượt/nhóm: lượt người khác đang chạy trong nhóm mình được dùng task cũng hiện 'đang chạy'
        shared = [t for t, spec in tasks.items() if spec.one_at_a_time]
        with db.connect() as conn:
            rows = conn.execute(
                f"""SELECT task_id, status, suspected_hung, waiting_prompt_id, created_at
                   FROM runs r WHERE (user_id = ? AND (status IN ('running','queued','paused','stopping')
                        OR id IN (SELECT MAX(id) FROM runs WHERE user_id = ? GROUP BY task_id)))
                     OR (status IN ('running','queued','paused','stopping')
                         AND task_id IN ({','.join('?' * len(shared)) or "''"})
                         AND EXISTS (SELECT 1 FROM member_task_perms p WHERE p.user_id = ? AND p.group_id = r.group_id
                                     AND p.task_id = r.task_id AND p.can_use = 1))
                   ORDER BY created_at DESC, id DESC""",
                (user_id, user_id, *shared, user_id),
            ).fetchall()
        for row in rows:
            by_task.setdefault(row["task_id"], []).append(row)
        output = {}
        for task_id in tasks:
            runs = by_task.get(task_id, [])
            active = next(
                (run for run in runs if run["status"] in {"running", "queued", "paused", "stopping"}),
                None,
            )
            if active:
                output[task_id] = (
                    "waiting_input" if active["waiting_prompt_id"]
                    else "suspected_hung" if active["suspected_hung"]
                    else active["status"]
                )
            elif runs and runs[0]["status"] == "failed":
                output[task_id] = "failed"
            else:
                output[task_id] = "idle"
        return output

    def control(self, run_id, action):
        if action not in {"pause", "resume", "stop", "kill"}:
            raise ValueError("Thao tác không hợp lệ.")
        with self._lock:
            run = self.get_run(run_id)
            if not run:
                raise KeyError("Không tìm thấy lượt chạy.")
            if action == "pause" and run["status"] != "running":
                raise ValueError("Chỉ có thể tạm dừng lượt đang chạy.")
            if action == "resume" and run["status"] != "paused":
                raise ValueError("Chỉ có thể tiếp tục lượt đang tạm dừng.")
            if action in {"stop", "kill"} and run["status"] not in {
                "queued", "running", "paused", "stopping", "waiting_input"
            }:
                raise ValueError("Lượt chạy đã kết thúc.")
            if action == "stop" and run["status"] == "queued":
                self._set_terminal(run_id, "stopped", "Đã hủy khi còn trong hàng đợi.")
                self._run_configs.pop(run_id, None)
                self._run_credentials.pop(run_id, None)
                return self.get_run(run_id)
            job = self._jobs.get(run_id)
            if not job:
                raise ValueError("Lượt chạy không còn tiến trình điều khiển được.")
            if action == "kill":
                if job.get("hard_killing"):
                    raise ValueError("Lượt chạy đang được ngắt cứng.")
                job["hard_killing"] = True
                self._update_run(run_id, status="stopping")
            else:
                job["commands"].put(action)
                if action == "stop":
                    job["stop_requested_at"] = time.monotonic()
                    self._update_run(run_id, status="stopping")
                elif action == "pause":
                    self._update_run(run_id, status="paused")
                elif action == "resume":
                    self._update_run(run_id, status="running", suspected_hung=0)
                status = {
                    "pause": "paused",
                    "resume": "running",
                    "stop": "stopping",
                }[action]
                self._publish(run_id, {"type": "status", "status": status})
                self._wake.set()
                return self.get_run(run_id)
        if action == "kill":
            self._kill_process_tree(job["process"].pid)
            job["process"].join(timeout=2)
            self._set_terminal(run_id, "stopped", "Đã ngắt cứng theo yêu cầu.")
            with self._lock:
                if self._jobs.get(run_id) is job:
                    self._jobs.pop(run_id, None)
            with self._access_cache_lock:
                self._last_log_db_update.pop(run_id, None)
            return self.get_run(run_id)

    def log_tail(self, run_id, limit=settings.RUN_LOG_TAIL):
        log_path = self._run_dir(run_id) / "log.txt"
        if not log_path.is_file():
            return []
        with log_path.open("r", encoding="utf-8", errors="replace") as stream:
            lines = deque(stream, maxlen=max(1, min(limit, 5000)))
        output = []
        for line in lines:
            try:
                output.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return output

    def _discard_if_scheduled(self, run_id):
        """task báo lượt không có gì đáng xem (RunResult.discard) -> CHỈ lượt do hẹn giờ tạo thì xóa khỏi danh sách"""
        try:
            with db.connect() as conn:
                row = conn.execute("SELECT schedule_id FROM runs WHERE id = ?", (run_id,)).fetchone()
            if row and row["schedule_id"]:
                self.delete_runs([run_id])
        except Exception:
            logger.exception("Không tự xóa được lượt rỗng %s", run_id)

    def delete_runs(self, run_ids):
        """Xóa hẳn các lượt ĐÃ KẾT THÚC (dòng CSDL + log + file kết quả + ảnh chụp). Lượt đang chạy / xếp hàng bị bỏ qua.
        Trả về danh sách mã lượt đã xóa."""
        import shutil

        ids = sorted({int(run_id) for run_id in run_ids})
        if not ids:
            return []
        marks = ",".join("?" for _ in ids)
        with db.connect() as conn:
            rows = conn.execute(
                f"SELECT id FROM runs WHERE id IN ({marks}) AND status IN ('completed','failed','stopped')",
                tuple(ids),
            ).fetchall()
            deletable = [row["id"] for row in rows]
            if deletable:
                done_marks = ",".join("?" for _ in deletable)
                conn.execute(f"DELETE FROM prompts WHERE run_id IN ({done_marks})", tuple(deletable))
                conn.execute(f"DELETE FROM runs WHERE id IN ({done_marks})", tuple(deletable))
        for run_id in deletable:
            self._run_configs.pop(run_id, None)
            self._run_credentials.pop(run_id, None)
            with self._access_cache_lock:
                self._run_owners.pop(run_id, None)
            shutil.rmtree(self._run_dir(run_id), ignore_errors=True)
        return deletable

    def files(self, run_id):
        folder = self._run_dir(run_id) / "files"
        if not folder.exists():
            return []
        return [
            {"id": path.name, "name": path.name, "size": path.stat().st_size}
            for path in folder.iterdir()
            if path.is_file() and not path.is_symlink() and path.name not in {"log.txt"}
        ]

    def shots(self, run_id):
        folder = self._run_dir(run_id) / "shots"
        if not folder.exists():
            return []
        return [
            {"id": path.name, "name": path.name}
            for path in sorted(folder.iterdir())
            if path.is_file() and not path.is_symlink() and path.suffix.lower() == ".png"
        ]

    def shot_path(self, run_id, shot_id):
        if Path(shot_id).name != shot_id or shot_id in {"", ".", ".."}:
            return None
        root = (self._run_dir(run_id) / "shots").resolve()
        candidate = (root / shot_id).resolve()
        if candidate.parent != root or not candidate.is_file() or candidate.suffix.lower() != ".png":
            return None
        return candidate

    def request_screenshot(self, run_id):
        with self._lock:
            job = self._jobs.get(run_id)
            if not job:
                raise ValueError("Lượt chạy không còn hoạt động.")
            if not job.get("supports_screenshot"):
                raise ValueError("Task này chưa hỗ trợ chụp ảnh màn hình.")
            job["commands"].put({"type": "screenshot"})
        return True

    # Task chạy liên tục đọc lại cấu hình mỗi vòng (như desktop): sửa cấu hình khi đang chạy -> đẩy xuống lượt đang chạy
    LIVE_CONFIG_KEYS = {
        "chuyen_viec_59": (("work59_config", "work59_all_accs"), "Work 59"),
        "vala_relay": (("vala_relay",), "chuyển hồ sơ Vala"),
    }

    def apply_live_task_config(self, task_id, scope, scope_id):
        if task_id not in self.LIVE_CONFIG_KEYS:
            return []
        live_keys, live_label = self.LIVE_CONFIG_KEYS[task_id]
        with db.connect() as conn:
            if scope == "group":
                rows = conn.execute(
                    """SELECT id, user_id, group_id FROM runs
                       WHERE task_id = ? AND group_id = ?
                       AND status IN ('running', 'paused')""",
                    (task_id, int(scope_id)),
                ).fetchall()
            elif scope == "user":
                rows = conn.execute(
                    """SELECT id, user_id, group_id FROM runs
                       WHERE task_id = ? AND user_id = ?
                       AND status IN ('running', 'paused')""",
                    (task_id, int(scope_id)),
                ).fetchall()
            elif scope == "system":
                rows = conn.execute(
                    """SELECT id, user_id, group_id FROM runs
                       WHERE task_id = ? AND status IN ('running', 'paused')""",
                    (task_id,),
                ).fetchall()
            else:
                return []
        applied = []
        with self._lock:
            for row in rows:
                job = self._jobs.get(row["id"])
                if not job:
                    continue
                effective = config_store.get_effective_config(
                    row["user_id"], row["group_id"], task_id
                )
                live_config = {
                    key: effective["config"][key]
                    for key in live_keys
                    if key in effective["config"]
                }
                job["commands"].put({"type": "config_update", "config": live_config})
                applied.append(row["id"])
                from web import notifications

                notifications.notify(
                    [row["user_id"]], "config_changed_live",
                    f"Cấu hình {live_label} đã áp dụng cho lượt #{row['id']}",
                    "Cấu hình mới sẽ được dùng từ vòng xử lý tiếp theo.",
                    f"/tasks/{task_id}?run={row['id']}", ("run", row["id"]),
                )
        return applied

    def open_prompts(self, user_id=None):
        query = """SELECT p.id, p.run_id, p.user_id, u.acc AS user_acc, p.kind,
                          p.message, p.options_json, p.created_at, p.expires_at, r.task_id
                   FROM prompts p JOIN runs r ON r.id = p.run_id
                   JOIN users u ON u.id = p.user_id
                   WHERE p.status = 'open' AND julianday(p.expires_at) > julianday('now')"""
        params = []
        if user_id is not None:
            query += " AND p.user_id = ?"
            params.append(user_id)
        query += " ORDER BY p.created_at DESC"
        with db.connect() as conn:
            rows = conn.execute(query, params).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            try:
                item["options"] = json.loads(item.pop("options_json"))
            except (TypeError, json.JSONDecodeError):
                item["options"] = []
                item.pop("options_json", None)
            output.append(item)
        return output

    def answer_prompt(self, prompt_id, user_id, answer):
        with db.connect() as conn:
            prompt = conn.execute(
                """SELECT id, request_id, run_id, user_id, kind, options_json, expires_at
                   FROM prompts WHERE id = ? AND status = 'open'""",
                (prompt_id,),
            ).fetchone()
        if not prompt:
            raise ValueError("Yêu cầu này đã được trả lời hoặc hết hạn.")
        if prompt["user_id"] != user_id:
            raise PermissionError("Chỉ người chạy mới được trả lời yêu cầu này.")
        with self._lock:
            job = self._jobs.get(prompt["run_id"])
            if not job:
                raise ValueError("Lượt chạy không còn hoạt động.")
        if datetime.fromisoformat(prompt["expires_at"].replace("Z", "+00:00")) <= datetime.now(timezone.utc):
            self._close_prompt(prompt_id, prompt["run_id"], "expired")
            raise ValueError("Yêu cầu đã hết thời gian chờ.")
        value = self._validate_prompt_answer(prompt["kind"], answer, prompt["options_json"])
        with db.connect() as conn:
            updated = conn.execute(
                """UPDATE prompts SET status = 'answered', answered_at = ?
                   WHERE id = ? AND status = 'open'""",
                (utc_now(), prompt_id),
            ).rowcount
            if not updated:
                raise ValueError("Yêu cầu này vừa được xử lý.")
            conn.execute("UPDATE runs SET waiting_prompt_id = NULL WHERE id = ?", (prompt["run_id"],))
        with self._lock:
            if self._jobs.get(prompt["run_id"]) is not job:
                raise ValueError("Lượt chạy không còn hoạt động.")
            job["commands"].put(
                {"type": "prompt_answer", "request_id": prompt["request_id"], "answer": value}
            )
        self._publish(prompt["run_id"], {"type": "prompt_closed", "prompt_id": prompt_id})
        self._publish(prompt["run_id"], {"type": "status", "status": "running"})
        return True

    @staticmethod
    def _validate_prompt_answer(kind, answer, options_json):
        if kind == "confirm":
            if answer not in (True, False):
                raise ValueError("Chọn Có hoặc Không.")
            return answer
        value = str(answer or "").strip()
        if kind == "otp":
            if not re.fullmatch(r"\d{4,8}", value):
                raise ValueError("Mã OTP phải có từ 4 đến 8 chữ số.")
        elif kind == "choice":
            try:
                options = json.loads(options_json)
            except (TypeError, json.JSONDecodeError):
                options = []
            if value not in options:
                raise ValueError("Hãy chọn một mục trong danh sách.")
        elif kind == "text" and (not value or len(value) > 1000):
            raise ValueError("Câu trả lời phải có từ 1 đến 1000 ký tự.")
        return value

    def _close_prompt(self, prompt_id, run_id, status):
        with db.connect() as conn:
            conn.execute("UPDATE prompts SET status = ? WHERE id = ? AND status = 'open'", (status, prompt_id))
            conn.execute(
                """UPDATE notifications SET read_at = ?
                   WHERE ref_type = 'prompt' AND ref_id = ? AND kind = 'prompt_open'
                     AND read_at IS NULL""",
                (utc_now(), str(prompt_id)),
            )
            conn.execute("UPDATE runs SET waiting_prompt_id = NULL WHERE id = ? AND waiting_prompt_id = ?", (run_id, prompt_id))
        self._publish(run_id, {"type": "prompt_closed", "prompt_id": prompt_id})
        run = self.get_run(run_id)
        if run and run["status"] == "running":
            self._publish(run_id, {"type": "status", "status": "running"})

    def file_path(self, run_id, file_id):
        if Path(file_id).name != file_id or file_id in {"", ".", ".."}:
            return None
        root = (self._run_dir(run_id) / "files").resolve()
        candidate = (root / file_id).resolve()
        if candidate.parent != root or not candidate.is_file():
            return None
        return candidate

    def subscribe(self, run_id, loop, subscriber_queue):
        with self._subscriber_lock:
            self._subscribers.setdefault(run_id, set()).add((loop, subscriber_queue))

    def unsubscribe(self, run_id, subscriber_queue):
        with self._subscriber_lock:
            subscribers = self._subscribers.get(run_id, set())
            self._subscribers[run_id] = {
                item for item in subscribers if item[1] is not subscriber_queue
            }
            if not self._subscribers[run_id]:
                self._subscribers.pop(run_id, None)

    def subscribe_user(self, user_id, loop, subscriber_queue):
        with self._subscriber_lock:
            self._user_subscribers.setdefault(user_id, set()).add((loop, subscriber_queue))

    def unsubscribe_user(self, user_id, subscriber_queue):
        with self._subscriber_lock:
            subscribers = self._user_subscribers.get(user_id, set())
            self._user_subscribers[user_id] = {
                item for item in subscribers if item[1] is not subscriber_queue
            }
            if not self._user_subscribers[user_id]:
                self._user_subscribers.pop(user_id, None)

    def _drop_closed_subscriber(self, subscriber_queue):
        with self._subscriber_lock:
            for subscriptions in (self._subscribers, self._user_subscribers):
                for key, subscribers in list(subscriptions.items()):
                    remaining = {
                        item for item in subscribers if item[1] is not subscriber_queue
                    }
                    if remaining:
                        subscriptions[key] = remaining
                    else:
                        subscriptions.pop(key, None)

    def _run_loop(self):
        while not self._stopping.is_set():
            self._heartbeat = time.monotonic()
            try:
                self._drain_process_events()
                self._check_runs()
                self._start_queued()
            except Exception:
                logger.exception("Run manager iteration failed.")
            self._wake.wait(0.25)
            self._wake.clear()
        self._drain_process_events()

    def _drain_process_events(self):
        with self._lock:
            items = list(self._jobs.items())
        for run_id, job in items:
            messages = job["messages"]
            while self._drain_one_message(run_id, job, messages, wait=False):
                pass
            process = job["process"]
            if not process.is_alive() and not job["finished"]:
                while self._drain_one_message(run_id, job, messages, wait=True):
                    pass
            if job["finished"] and not process.is_alive():
                process.join(timeout=0)
                with self._lock:
                    if self._jobs.get(run_id) is job:
                        self._jobs.pop(run_id, None)
                with self._access_cache_lock:
                    self._last_log_db_update.pop(run_id, None)
                run = self.get_run(run_id)
                if run:
                    self._publish(run_id, {"type": "status", "status": run["status"]})
                if job.get("discard_pending"):
                    self._discard_if_scheduled(run_id)
            elif not process.is_alive() and not job["finished"] and not job.get("hard_killing"):
                self._set_terminal(run_id, "failed", "Tiến trình kết thúc bất thường.")
                with self._lock:
                    if self._jobs.get(run_id) is job:
                        self._jobs.pop(run_id, None)
                with self._access_cache_lock:
                    self._last_log_db_update.pop(run_id, None)

    def _drain_one_message(self, run_id, job, messages, wait):
        try:
            message = messages.get(timeout=1) if wait else messages.get_nowait()
        except queue.Empty:
            return False
        if message["type"] == "log":
            record = self._append_log(run_id, message["level"], message["line"])
            self._touch_last_log(run_id)
            if message.get("level") == "error" and UI_CHANGE_RE.search(record["text"]):
                self._alert_ui_change(run_id, record["text"])
            self._publish(
                run_id,
                {
                    **message,
                    "at": record["at"],
                    "text": record["text"],
                },
            )
        elif message["type"] == "result":
            self._update_run(
                run_id,
                summary=message["summary"],
                problems=message["problems"],
            )
            job["followups"] = message.get("followups") or []
            job["discard"] = bool(message.get("discard"))
            self._publish(run_id, {key: value for key, value in message.items() if key not in ("followups", "discard")})
        elif message["type"] == "finished":
            status = message["status"]
            error = MAINT_STOP_ERROR if job.get("maint_stop") and status == "stopped" else message.get("error", "")
            self._set_terminal(run_id, status, error)
            job["finished"] = True
            if status == "completed" and job.get("followups"):
                self._spawn_followups(run_id, job["followups"])
            if status == "completed" and job.get("discard"):
                job["discard_pending"] = True   # xóa khi tiến trình con đã thoát hẳn (M3: rmtree lúc worker còn ghi)
        elif message["type"] == "prompt_request":
            self._create_prompt(run_id, message)
        elif message["type"] in {"prompt_cancelled", "prompt_expired"}:
            with db.connect() as conn:
                prompt = conn.execute(
                    "SELECT id FROM prompts WHERE request_id = ? AND run_id = ? AND status = 'open'",
                    (message.get("request_id"), run_id),
                ).fetchone()
            if prompt:
                status = "expired" if message["type"] == "prompt_expired" else "cancelled"
                self._close_prompt(prompt["id"], run_id, status)
        elif message["type"] == "persist":
            self._persist_task_state(run_id, message.get("values", {}))
        elif message["type"] == "credentials_invalid":
            run = self._fetch_row(run_id)
            if run:
                with db.connect() as conn:
                    conn.execute("UPDATE users SET need_pwd_update = 1 WHERE id = ?", (run["user_id"],))
        elif message["type"] == "screenshot":
            self._publish(run_id, {"type": "screenshot", "name": message.get("name", "")})
        elif message["type"] == "screenshot_error":
            record = self._append_log(run_id, "warning", "Không chụp được ảnh màn hình Playwright.")
            self._touch_last_log(run_id)
            self._publish(run_id, {"type": "log", **record})
        return True

    def _persist_task_state(self, run_id, values):
        if not isinstance(values, dict) or not values:
            return
        run = self._fetch_row(run_id)
        if not run or run["group_id"] is None:
            return
        task = task_catalog().get(run["task_id"])
        if not task:
            return
        allowed = set(task.persist_keys)
        patch = values.get("roster_done_sync") if "roster_done_sync" in allowed else None
        if isinstance(patch, dict) and patch:
            self._persist_roster_days(run_id, run["group_id"], patch)
        safe_values = {key: value for key, value in values.items() if key in allowed and key != "roster_done_sync"}
        if not safe_values:
            return
        try:
            config_store.save_config(
                "group",
                str(run["group_id"]),
                run["task_id"],
                None,
                values=safe_values,
                note_prefix=f"tự lưu bởi lượt #{run_id}",
            )
        except Exception:
            logger.exception("Could not persist task state for run %s.", run_id)
            self._append_log(run_id, "warning", "Không lưu được trạng thái task vào cấu hình nhóm.")

    def _persist_roster_days(self, run_id, group_id, patch):
        """Rà soát (Tự động cấu hình trực) sửa Lịch đã chốt theo CCS: chỉ ghi đè các NGÀY lượt đó đã đổi vào roster_done của
        Xếp lịch (cấu hình nhóm, có lịch sử phiên bản) – ngày khác giữ nguyên, tránh ghi đè lịch vừa ✔ Chốt trong lúc chạy"""
        from web import roster

        try:
            with roster._LOCK:
                done = dict(config_store._entry("group", str(group_id), roster.TASK_ID)["data"].get("roster_done") or {})
                apply, stale = _roster_patch_days(done, patch)
                for day in stale:
                    self._append_log(run_id, "warning", f"Lịch đã chốt ngày {day} vừa được ✔ Chốt lại trong lúc lượt "
                                     "chạy – KHÔNG ghi bản đồng bộ cũ đè lên (lượt Rà soát sau sẽ so lại).")
                if apply:
                    done.update(apply)
                    config_store.save_config("group", str(group_id), roster.TASK_ID, None, values={"roster_done": done},
                                             note_prefix=f"đồng bộ từ CCS – lượt #{run_id}")
        except Exception:
            logger.exception("Could not persist synced roster for run %s.", run_id)
            self._append_log(run_id, "warning", "Không lưu được Lịch đã chốt (đồng bộ từ CCS) vào Xếp lịch.")
            return
        if apply:
            # trang xem lịch cho NV (/lich-truc): vẽ lại ảnh tuần / đợt lễ có ngày vừa đổi (anh HuyLV 16/11)
            try:
                from web import server

                run = self._fetch_row(run_id)
                redrawn = server.republish_after_sync(run["user_id"] if run else None, group_id, list(apply))
                if redrawn:
                    self._append_log(run_id, "info", "Trang xem lịch cho NV: đang vẽ lại ảnh " + ", ".join(redrawn)
                                     + " theo lịch CCS mới.")
            except Exception:
                logger.exception("Could not republish roster images for run %s.", run_id)
                self._append_log(run_id, "warning", "Không vẽ lại được ảnh trang xem lịch cho NV (lịch đã lưu bình thường).")

    def _create_prompt(self, run_id, message):
        kind = message.get("kind")
        if kind not in {"otp", "confirm", "choice", "text"}:
            self._append_log(run_id, "error", "Không thể tạo yêu cầu: loại yêu cầu không hợp lệ.")
            return
        run = self._fetch_row(run_id)
        if not run:
            return
        created_at = datetime.now(timezone.utc)
        timeout = max(1, min(int(message.get("timeout", 300)), 3600))
        expires_at = created_at + timedelta(seconds=timeout)
        options = message.get("options") if isinstance(message.get("options"), list) else []
        with db.connect() as conn:
            cursor = conn.execute(
                """INSERT INTO prompts
                   (request_id, run_id, user_id, kind, message, options_json, created_at, expires_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(message.get("request_id", "")),
                    run_id,
                    run["user_id"],
                    kind,
                    str(message.get("message", ""))[:1000],
                    json.dumps(options, ensure_ascii=False),
                    created_at.isoformat(),
                    expires_at.isoformat(),
                ),
            )
            prompt_id = cursor.lastrowid
            conn.execute("UPDATE runs SET waiting_prompt_id = ? WHERE id = ?", (prompt_id, run_id))
        self._publish(
            run_id,
            {
                "type": "prompt",
                "prompt": {
                    "id": prompt_id,
                    "run_id": run_id,
                    "user_acc": run["user_acc"],
                    "kind": kind,
                    "message": str(message.get("message", ""))[:1000],
                    "options": options,
                    "created_at": created_at.isoformat(),
                    "expires_at": expires_at.isoformat(),
                },
            },
        )
        from web import notifications

        notifications.notify(
            [run["user_id"]], "prompt_open",
            f"Cần trả lời yêu cầu cho lượt #{run_id}",
            str(message.get("message", ""))[:1000],
            f"/tasks/{run['task_id']}?run={run_id}", ("prompt", prompt_id),
        )
        self._publish(run_id, {"type": "status", "status": "waiting_input"})

    def _touch_last_log(self, run_id):
        now = time.monotonic()
        with self._access_cache_lock:
            last_update = self._last_log_db_update.get(run_id, 0.0)
            if now - last_update < 5:
                return
            self._last_log_db_update[run_id] = now
        self._update_run(run_id, last_log_at=utc_now(), suspected_hung=0)

    def _refresh_access_cache(self, force=False):
        now = time.monotonic()
        with self._access_cache_lock:
            if not force and now - self._access_cache_refreshed_at < 30:
                return
            self._access_cache_refreshed_at = now
        try:
            with db.connect() as conn:
                owners = {
                    row["id"]: row["user_id"]
                    for row in conn.execute("SELECT id, user_id FROM runs").fetchall()
                }
                admins = {
                    row["id"]
                    for row in conn.execute("SELECT id FROM users WHERE is_admin = 1").fetchall()
                }
        except Exception:
            logger.exception("Could not refresh run event access cache.")
            return
        with self._access_cache_lock:
            self._run_owners.update(owners)
            self._admin_ids = admins

    def _check_runs(self):
        now = time.monotonic()
        with self._lock:
            pending_kills = []
            for run_id, job in self._jobs.items():
                stop_requested_at = job.get("stop_requested_at")
                grace = job.get("stop_grace") or settings.RUN_STOP_GRACE_SECONDS
                if (
                    stop_requested_at
                    and now - stop_requested_at > grace
                    and not job.get("hard_killing")
                ):
                    job["hard_killing"] = True
                    pending_kills.append((run_id, job, grace))
        for run_id, job, grace in pending_kills:
            self._kill_process_tree(job["process"].pid)
            job["process"].join(timeout=2)
            self._set_terminal(run_id, "stopped", MAINT_STOP_ERROR if job.get("maint_stop")
                               else f"Đã ngắt cứng sau {grace} giây chờ dừng.")
            with self._lock:
                if self._jobs.get(run_id) is job:
                    self._jobs.pop(run_id, None)
            with self._access_cache_lock:
                self._last_log_db_update.pop(run_id, None)
        deadline = settings.RUN_HANG_TIMEOUT_MINUTES * 60
        with db.connect() as conn:
            stale = conn.execute(
                """SELECT id FROM runs
                   WHERE status = 'running' AND suspected_hung = 0
                   AND waiting_prompt_id IS NULL
                   AND julianday('now') - julianday(COALESCE(last_log_at, started_at))
                       > (? / 86400.0)""",
                (deadline,),
            ).fetchall()
        for row in stale:
            self._update_run(row["id"], suspected_hung=1)
            self._publish(row["id"], {"type": "status", "status": "suspected_hung"})
            run = self.get_run(row["id"])
            if run:
                from web import notifications

                task = task_catalog().get(run["task_id"])
                task_name = task.name if task else run["task_id"]
                with db.connect() as conn:
                    admin_ids = [
                        item["id"] for item in conn.execute(
                            "SELECT id FROM users WHERE is_admin = 1 AND status = 'active'"
                        ).fetchall()
                    ]
                notifications.notify(
                    {run["user_id"], *admin_ids}, "run_hung",
                    f"{task_name} · Lượt #{row['id']} có dấu hiệu bị treo",
                    "Lượt không có dòng log mới quá thời hạn cấu hình.",
                    f"/tasks/{run['task_id']}?run={row['id']}", ("run", row["id"]),
                )

    def _start_queued(self):
        with self._lock:
            self._start_queued_locked()

    def _start_queued_locked(self):
        if maintenance_since():
            return                  # đang chuẩn bị khởi động lại: lượt mới giữ trong hàng đợi, bật lại server thì chạy
        with db.connect() as conn:
            rows = conn.execute(
                """SELECT r.id, r.user_id, r.group_id, r.task_id, r.params_json, r.created_at, u.acc
                   FROM runs r JOIN users u ON u.id = r.user_id
                   WHERE r.status = 'queued' ORDER BY r.created_at, r.id"""
            ).fetchall()
            active = conn.execute(
                "SELECT COUNT(*) AS count FROM runs WHERE status IN ('running','paused','stopping')"
            ).fetchone()["count"]
        available = max(0, settings.MAX_CONCURRENT_RUNS - active)
        # Khóa: Chrome Vala của 1 người chỉ mở được 1 lần + tài nguyên chung của nhóm (Work 59, tổng đài) -> pick_runs
        with db.connect() as conn:
            active_rows = conn.execute(
                """SELECT user_id, group_id, task_id, params_json, waiting_prompt_id FROM runs
                   WHERE status IN ('running','paused','stopping','waiting_input')"""
            ).fetchall()
        catalog = task_catalog()
        started = 0
        for row in pick_runs(rows, active_rows, catalog, available):
            run_id = row["id"]
            if self._stopping.is_set():
                return
            directory = self._run_dir(run_id)
            output_dir = directory / "files"
            output_dir.mkdir(parents=True, exist_ok=True)
            data_dir = directory / "data"
            data_dir.mkdir(parents=True, exist_ok=True)
            message_queue = self._context.Queue()
            command_queue = self._context.Queue()
            run_config = self._run_configs.get(run_id)
            if run_config is None:
                # lượt còn xếp hàng từ trước khi khởi động lại server: dựng cấu hình ĐÚNG như create_run (C4)
                task = task_catalog()[row["task_id"]]
                effective = self._build_run_config(row["user_id"], task, row["group_id"])
                run_config = (effective["config"], effective["secrets"])
                self._run_configs[run_id] = run_config
                if any(param.type == "password" for param in task.params):
                    self._append_log(run_id, "warning", "Server đã khởi động lại khi lượt đang chờ: mật khẩu nhập tay "
                                     "của lượt (chỉ giữ trong bộ nhớ) không còn – nếu lượt báo thiếu mật khẩu thì chạy lại.")
                if "ccs" in task.services or "vala" in task.services:
                    with db.connect() as conn:
                        credential = conn.execute(
                            "SELECT pwd_enc FROM users WHERE id = ?", (row["user_id"],)
                        ).fetchone()
                    if not credential or not credential["pwd_enc"]:
                        self._set_terminal(run_id, "failed", "Không tìm thấy mật khẩu CCS đã xác minh. Hãy đăng nhập lại.")
                        self._run_configs.pop(run_id, None)
                        continue
                    try:
                        self._run_credentials[run_id] = security.decrypt_secret(credential["pwd_enc"])
                    except (InvalidToken, UnicodeError, ValueError):
                        logger.exception("Could not decrypt queued-run credentials for run %s.", run_id)
                        self._set_terminal(run_id, "failed", "Không giải mã được mật khẩu CCS. Hãy đăng nhập lại.")
                        self._run_configs.pop(run_id, None)
                        continue
            cfg, secret_values = run_config
            started += 1
            process = self._context.Process(
                target=run_worker,
                args=(
                    run_id,
                    row["task_id"],
                    json.loads(row["params_json"]),
                    row["acc"],
                    str(output_dir),
                    cfg,
                    secret_values,
                    str(data_dir),
                    message_queue,
                    command_queue,
                    self._run_credentials.get(run_id, ""),
                    row["group_id"],
                    row["user_id"],
                    # Task 7.1 dùng chung thư mục dữ liệu (lịch sử chấm) với Task 7, giống desktop
                    str(settings.DATA_ROOT / "groups" / str(row["group_id"] or "ungrouped")
                        / ("ra_soat_log_nkxl" if row["task_id"] == "ra_soat_log_nkxl_71" else row["task_id"])),
                ),
                name=f"ppc-run-{run_id}",
            )
            try:
                process.start()
            except Exception as exc:
                self._set_terminal(run_id, "failed", f"Không khởi chạy được tiến trình: {type(exc).__name__}")
                self._run_configs.pop(run_id, None)
                self._run_credentials.pop(run_id, None)
                logger.exception("Could not launch worker process for run %s.", run_id)
                continue
            self._jobs[run_id] = {
                "process": process,
                "messages": message_queue,
                "commands": command_queue,
                "supports_screenshot": task_catalog()[row["task_id"]].supports_screenshot,
                "continuous": task_catalog()[row["task_id"]].kind == "continuous",
                "stop_grace": task_catalog()[row["task_id"]].stop_grace_seconds or settings.RUN_STOP_GRACE_SECONDS,
                "stop_requested_at": None,
                "finished": False,
            }
            self._run_configs.pop(run_id, None)
            self._run_credentials.pop(run_id, None)
            self._update_run(run_id, status="running", started_at=utc_now(), last_log_at=utc_now(), pid=process.pid)
            with self._access_cache_lock:
                self._last_log_db_update[run_id] = time.monotonic()
            self._publish(run_id, {"type": "status", "status": "running"})

    def _queue_positions(self):
        with db.connect() as conn:
            rows = conn.execute(
                "SELECT id FROM runs WHERE status = 'queued' ORDER BY created_at, id"
            ).fetchall()
        return {row["id"]: index for index, row in enumerate(rows, 1)}

    def _queue_reason(self, item):
        """Vì sao lượt đang xếp hàng (hiện trên thẻ lượt chạy để người dùng biết đang chờ gì)"""
        catalog = task_catalog()
        with db.connect() as conn:
            active = conn.execute(
                """SELECT id, user_id, group_id, task_id, status, waiting_prompt_id FROM runs
                   WHERE status IN ('running','paused','stopping','waiting_input') ORDER BY id"""
            ).fetchall()
        task = catalog.get(item.get("task_id"))
        mine = set(task.locks if task else ())
        for row in active:
            other = catalog.get(row["task_id"])
            shared = mine & set(other.locks if other else ())
            if shared and row["group_id"] == item.get("group_id") and not row["waiting_prompt_id"]:
                what = {"work59": "% nhận việc Work 59", "pbx": "tổng đài"}
                return (f"Chờ lượt #{row['id']} ({other.name}) xong – cùng sửa "
                        f"{', '.join(what.get(x, x) for x in sorted(shared))}, không chạy song song để khỏi đè nhau.")
        lock = _vala_lock_key(catalog, item.get("task_id"))
        if lock:
            blocker = next((row for row in active if row["user_id"] == item.get("user_id")
                            and _vala_lock_key(catalog, row["task_id"]) == lock), None)
            if blocker:
                return (f"Chờ lượt #{blocker['id']} ({catalog[blocker['task_id']].name}) của cùng tài khoản xong – "
                        "Chrome Vala của 1 người chỉ mở được 1 lần. Muốn chạy ngay: Dừng hẳn lượt đó.")
        since = maintenance_since()
        if since:
            return (f"Quản trị bật 'Chuẩn bị khởi động lại' từ {since}: lượt mới giữ trong hàng đợi, "
                    "chạy khi server bật lại (hoặc tự hết sau 30 phút).")
        # cùng cách đếm với _start_queued_locked / pick_runs
        running = sum(1 for row in active if row["status"] != "waiting_input")
        if running >= settings.MAX_CONCURRENT_RUNS:
            return f"Máy chủ đang chạy đủ {settings.MAX_CONCURRENT_RUNS} lượt cùng lúc – tự chạy khi có lượt xong."
        if (task.priority if task else LOW_PRIORITY) >= LOW_PRIORITY and settings.MAX_CONCURRENT_RUNS > 1 \
                and settings.MAX_CONCURRENT_RUNS - running <= 1:
            return (f"Máy chủ đang chạy {running}/{settings.MAX_CONCURRENT_RUNS} lượt (gồm lượt của người khác); "
                    "chỗ cuối cùng để dành cho mốc trực / báo cáo – tự chạy khi có lượt xong.")
        return "Đang chờ tới lượt (vài giây)."

    def _serialize(self, row, queue_position=None):
        if not row:
            return None
        item = dict(row)
        try:
            item["params"] = json.loads(item.pop("params_json"))
        except (TypeError, json.JSONDecodeError):
            item["params"] = {}
            item.pop("params_json", None)
        item.pop("pid", None)
        try:
            item["share_user_ids"] = [int(x) for x in json.loads(item.pop("share_json", None) or "[]")]
        except (TypeError, ValueError, json.JSONDecodeError):
            item["share_user_ids"] = []
        item["queue_position"] = queue_position
        if item.get("status") == "queued":
            item["queue_reason"] = self._queue_reason(item)
        item["suspected_hung"] = bool(item["suspected_hung"])
        if item.get("waiting_prompt_id") and item["status"] == "running":
            item["status"] = "waiting_input"
        return item

    def _run_dir(self, run_id):
        return settings.RUNS_ROOT / str(int(run_id))

    def _fetch_row(self, run_id):
        with db.connect() as conn:
            return conn.execute(
                """SELECT r.*, u.acc AS user_acc, g.name AS group_name
                   FROM runs r JOIN users u ON u.id = r.user_id
                   LEFT JOIN groups g ON g.id = r.group_id WHERE r.id = ?""",
                (run_id,),
            ).fetchone()

    def _alert_ui_change(self, run_id, text):
        """Dòng log lỗi kiểu 'không thấy ô / nút … trên trang' = rất có thể Vala / CCS / EJBCA vừa đổi giao diện ->
        báo ngay ở 🔔 cho người chạy + quản trị (mỗi lượt 1 lần), kèm gợi ý xem ảnh chụp lỗi trong file kết quả"""
        if run_id in self._ui_alerted:
            return
        self._ui_alerted.add(run_id)
        try:
            from web import notifications

            run = self._fetch_row(run_id)
            if not run:
                return
            task = task_catalog().get(run["task_id"])
            site = next((name for key, name in (("vala", "Vala"), ("ccs", "CCS"), ("ejbca", "EJBCA"), ("sheet", "Google Sheets"))
                         if key in text.lower()), "trang web")
            with db.connect() as conn:
                admins = [row["id"] for row in conn.execute(
                    "SELECT id FROM users WHERE is_admin = 1 AND status = 'active'").fetchall()]
            notifications.notify(
                sorted({run["user_id"], *admins}), "ui_changed",
                f"⚠ Có thể giao diện {site} đã thay đổi – {task.name if task else run['task_id']} · Lượt #{run_id}",
                f"Tool không tìm thấy phần tử cần bấm: {text[:300]}. Xem ảnh 'Anh_loi_…' trong file kết quả của lượt (nếu có) "
                "và báo người phát triển để cập nhật tool.",
                f"/tasks/{run['task_id']}?tab=history&run={run_id}", ("run", run_id),
            )
        except Exception:
            logger.exception("Could not send UI-change alert for run %s.", run_id)

    def _append_log(self, run_id, level, message):
        run_directory = self._run_dir(run_id)
        run_directory.mkdir(parents=True, exist_ok=True)
        record = {"at": utc_now(), "level": level, "text": str(message)[:4000]}
        with (run_directory / "log.txt").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def _update_run(self, run_id, **fields):
        allowed = {
            "status", "started_at", "ended_at", "last_log_at", "pid", "summary", "error",
            "problems", "suspected_hung",
        }
        if not fields or not set(fields).issubset(allowed):
            raise ValueError("Cập nhật lượt chứa trường không được phép.")
        setters = ", ".join(f"{name} = ?" for name in fields)
        with db.connect() as conn:
            conn.execute(
                f"UPDATE runs SET {setters} WHERE id = ?",
                (*fields.values(), run_id),
            )

    def _set_terminal(self, run_id, status, error=""):
        if status not in TERMINAL_STATUSES:
            raise ValueError(f"Trạng thái kết thúc không hợp lệ: {status}")
        run = self.get_run(run_id)
        was_terminal = bool(run and run["status"] in TERMINAL_STATUSES)
        self._update_run(
            run_id,
            status=status,
            ended_at=utc_now(),
            pid=None,
            error=str(error)[:1000],
            suspected_hung=0,
        )
        with db.connect() as conn:
            prompts = conn.execute(
                "SELECT id FROM prompts WHERE run_id = ? AND status = 'open'", (run_id,)
            ).fetchall()
            conn.execute(
                """UPDATE prompts SET status = 'cancelled'
                   WHERE run_id = ? AND status = 'open'""",
                (run_id,),
            )
            conn.execute(
                """UPDATE notifications SET read_at = ?
                   WHERE ref_type = 'prompt' AND kind = 'prompt_open'
                     AND read_at IS NULL AND ref_id IN (
                       SELECT CAST(id AS TEXT) FROM prompts WHERE run_id = ?
                     )""",
                (utc_now(), run_id),
            )
            conn.execute("UPDATE runs SET waiting_prompt_id = NULL WHERE id = ?", (run_id,))
        for prompt in prompts:
            self._publish(run_id, {"type": "prompt_closed", "prompt_id": prompt["id"]})
        self._publish(run_id, {"type": "status", "status": status, "error": str(error)[:1000]})
        # Chấm thử task 7: người dùng đang xem kết quả ngay trong hộp chấm thử -> không gửi thông báo
        if run and not was_terminal and run["task_id"] != "cham_thu_task7":
            from web import notifications

            task = task_catalog().get(run["task_id"])
            task_name = task.name if task else run["task_id"]
            kind = {
                "completed": "run_finished",
                "failed": "run_failed",
                "stopped": "run_stopped",
            }[status]
            title = {
                "completed": f"{task_name} · Lượt #{run_id} đã hoàn tất",
                "failed": f"{task_name} · Lượt #{run_id} gặp lỗi",
                "stopped": f"{task_name} · Lượt #{run_id} đã dừng",
            }[status]
            body = str(error or run.get("summary") or "Lượt chạy đã kết thúc.")[:1000]
            recipients = {run["user_id"]}
            if status == "failed":
                with db.connect() as conn:
                    recipients.update(
                        row["id"] for row in conn.execute(
                            "SELECT id FROM users WHERE is_admin = 1 AND status = 'active'"
                        ).fetchall()
                    )
            if run.get("schedule_id"):
                title = "⏰ " + title
            elif run.get("parent_run_id"):
                title = f"↪ {title} (tự gọi từ lượt #{run['parent_run_id']})"
                if status == "failed":
                    left = self._retry_followup(run)
                    if left:
                        body = f"{body} · Tự chạy lại sau {FOLLOWUP_RETRY_SECONDS // 60} phút (còn {left} lần)."
            # Lượt "lặng" (vd rà soát định kỳ, kiểm tra sau mỗi việc): xong mà không có mục cần kiểm tra -> không 🔔
            quiet = (status == "completed" and bool((run.get("params") or {}).get("_quiet"))
                     and not (self.get_run(run_id) or {}).get("problems"))
            if not quiet:
                notifications.notify(
                    recipients, kind, title, body,
                    f"/tasks/{run['task_id']}?run={run_id}", ("run", run_id),
                )
            if not run.get("schedule_id") and status == "completed" and run.get("share_user_ids"):
                try:
                    from web.scheduler import notify_shared_files

                    notify_shared_files({**run, "summary": self.get_run(run_id).get("summary")}, task_name)
                except Exception:
                    logger.exception("Shared-file notification failed for run %s", run_id)
            if run.get("schedule_id"):
                try:
                    from web.scheduler import scheduler

                    scheduler.run_finished({**run, "summary": self.get_run(run_id).get("summary"),
                                            "error": str(error or "")}, status)
                except Exception:
                    logger.exception("Scheduler post-run hook failed for run %s", run_id)

    # ------------------------------------------------------------------ lượt tự gọi (followup)
    def _spawn_followups(self, source_run_id, items):
        for item in items:
            try:
                self._create_followup(source_run_id, item, retry_of=None)
            except Exception:
                logger.exception("Không tạo được lượt tự gọi từ lượt %s", source_run_id)
                self._append_log(source_run_id, "error",
                                 f"[↪] Không tạo được lượt tự gọi {item.get('task_id')} – xem server.log.")

    def _create_followup(self, source_run_id, item, retry_of=None):
        """Tạo lượt tự gọi (cùng tài khoản, nhóm, người nhận file với lượt nguồn). Đã có lượt cùng task chạy XONG cho
        cùng giá trị các tham số item['dedupe'] -> bỏ qua. Trả về lượt mới hoặc None"""
        from web import scheduler as scheduler_module

        catalog = task_catalog()
        task = catalog.get(item.get("task_id"))
        source = self.get_run(source_run_id)
        if not task or not source:
            return None
        params = dict(item.get("params") or {})
        params.setdefault("_retry_left", int(item.get("retry", 2)))
        params["_from_run"] = source_run_id
        dup = scheduler_module.find_completed_run(task, source["group_id"], params, list(item.get("dedupe") or []))
        if dup:
            self._append_log(source_run_id, "info",
                             f"[↪] {item.get('reason', '')} → KHÔNG tạo lượt {task.name}: đã có lượt #{dup['id']} "
                             f"({dup['acc']}) chạy xong cho cùng ngày.")
            return None
        with db.connect() as conn:
            user = conn.execute("SELECT * FROM users WHERE id = ? AND status = 'active'", (source["user_id"],)).fetchone()
        if not user:
            return None
        run = self.create_run(dict(user), task, source["group_id"], params,
                              share_user_ids=source.get("share_user_ids") or [], parent_run_id=source_run_id)
        what = f"chạy lại sau lỗi lượt #{retry_of}" if retry_of else item.get("reason", "")
        self._append_log(source_run_id, "warning", f"[↪] {what} → đã tạo lượt #{run['id']} · {task.name}.")
        db.audit(source["user_id"], "run_followup", task.id, f"Lượt #{run['id']} từ lượt #{source_run_id}: {what}"[:900])
        return run

    def _retry_followup(self, run):
        """Lượt tự gọi bị lỗi (vd MySQL timeout) -> 15 phút sau tạo lại, tối đa _retry_left lần"""
        params = dict(run.get("params") or {})
        left = int(params.get("_retry_left") or 0)
        if left <= 0 or not run.get("parent_run_id"):
            return None
        params["_retry_left"] = left - 1
        item = {"task_id": run["task_id"], "params": params, "dedupe": ["day"], "retry": left - 1}
        source_id = run["parent_run_id"]

        def again():
            try:
                self._create_followup(source_id, item, retry_of=run["id"])
            except Exception:
                logger.exception("Không tạo lại được lượt tự gọi sau lỗi lượt %s", run["id"])

        timer = threading.Timer(FOLLOWUP_RETRY_SECONDS, again)
        timer.daemon = True
        timer.start()
        return left

    def _kill_process_tree(self, pid):
        if not pid:
            return
        if os.name == "nt":
            completed = subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if completed.returncode not in (0, 128):
                logger.warning("taskkill returned %s for process %s.", completed.returncode, pid)
        else:
            try:
                os.kill(pid, 9)
            except ProcessLookupError:
                pass

    def _publish(self, run_id, payload):
        if self._publisher:
            self._publisher(run_id, payload)
        event = {"run_id": run_id, **payload}
        self._refresh_access_cache()
        with self._access_cache_lock:
            owner_id = self._run_owners.get(run_id)
            authorized_user_ids = set(self._admin_ids)
            if owner_id is not None:
                authorized_user_ids.add(owner_id)
        with self._subscriber_lock:
            subscribers = set(self._subscribers.get(run_id, ()))
            # kênh chung /ws/updates (mọi tab của admin / chủ lượt) chỉ dùng trạng thái, hỏi OTP, thông báo – KHÔNG gửi
            # từng dòng log (trang bỏ qua; trước 11/11 mỗi tab admin nhận mọi dòng log của mọi lượt – M6 báo cáo kiến trúc)
            if payload.get("type") != "log":
                for user_id in authorized_user_ids:
                    subscribers.update(self._user_subscribers.get(user_id, ()))
        for loop, subscriber_queue in subscribers:
            try:
                loop.call_soon_threadsafe(self._enqueue_event, subscriber_queue, event)
            except RuntimeError:
                self._drop_closed_subscriber(subscriber_queue)

    def publish_user(self, user_id, payload):
        with self._subscriber_lock:
            subscribers = set(self._user_subscribers.get(int(user_id), ()))
        for loop, subscriber_queue in subscribers:
            try:
                loop.call_soon_threadsafe(self._enqueue_event, subscriber_queue, payload)
            except RuntimeError:
                self._drop_closed_subscriber(subscriber_queue)

    @staticmethod
    def _enqueue_event(subscriber_queue, payload):
        if subscriber_queue.full():
            if payload.get("type") == "log":
                return      # hàng đợi đầy: bỏ dòng log trực tiếp (log.txt vẫn đủ), không đẩy rơi sự kiện 'xong' / hỏi OTP
            try:
                subscriber_queue.get_nowait()
            except (queue.Empty, asyncio.QueueEmpty):
                pass
        try:
            subscriber_queue.put_nowait(payload)
        except queue.Full:
            logger.warning("Dropped a WebSocket event because the subscriber queue is full.")


run_manager = RunManager()
