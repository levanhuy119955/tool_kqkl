"""Điểm vào máy chủ PPC Web."""

import base64
import binascii
import copy
import asyncio
import io
import json
import logging
import os
import re
import secrets
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import keyring
import uvicorn
from fastapi import FastAPI, Form, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from uvicorn.config import LOGGING_CONFIG

from web import auth, common_config, config_store, db, duty_view, home_view, notifications, permissions, security, settings, task_overview
from web import scheduler as scheduler_module
from web.scheduler import scheduler
from web.runner.manager import ContinuousRunConflict, run_manager
from web.tasks import task_catalog

app = FastAPI(title="PPC Web", docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
templates = Jinja2Templates(directory=Path(__file__).parent / "templates")
_HERO_IMG_DIR = Path(__file__).parent / "static" / "heroes_img"


def _hero_imgs() -> dict:
    """Ảnh nhân vật linh vật có sẵn: {tên file không đuôi: mtime} (đuôi _L = ảnh quay trái, _goc = bản gốc bỏ qua)."""
    try:
        return {p.stem: int(p.stat().st_mtime) for p in _HERO_IMG_DIR.glob("*.png") if not p.stem.endswith("_goc")}
    except OSError:
        return {}


templates.env.globals["hero_imgs"] = _hero_imgs
# số phiên bản file /static (CSS / JS) = lúc khởi động server: pull + khởi động lại -> trình duyệt tự tải bản mới, khỏi Ctrl+F5
templates.env.globals["asset_v"] = str(int(time.time()))


def _event_loop_exception_handler(loop, context):
    exception = context.get("exception")
    message = str(context.get("message", ""))
    if (
        sys.platform == "win32"
        and isinstance(exception, ConnectionResetError)
        and getattr(exception, "winerror", None) == 10054
        and "_ProactorBasePipeTransport._call_connection_lost" in message
    ):
        return
    loop.default_exception_handler(context)


def _avatar_initials(account):
    account = str(account or "").strip()
    if not account:
        return ""
    uppercase = [character for character in account[1:] if character.isupper()]
    return (account[0] + "".join(uppercase[:1])).upper()


def _format_vietnam_datetime(value):
    if not value:
        return "—"
    try:
        timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        logging.getLogger("ppc_web").warning("Bỏ qua giá trị thời gian không hợp lệ khi hiển thị.")
        return "—"
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M")


def _vietnam_date(value):
    try:
        timestamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone(timedelta(hours=7))).date().isoformat()


templates.env.filters["avatar_initials"] = _avatar_initials
templates.env.filters["vn_datetime"] = _format_vietnam_datetime

ADMIN_NOTICES = {
    "group_created": "Đã tạo nhóm mới. Quyền task của nhóm đang tắt theo mặc định.",
    "group_renamed": "Đã đổi tên / mô tả nhóm.",
    "group_deleted": "Đã xóa nhóm (thành viên, quyền, cấu hình, lịch hẹn giờ của nhóm). Lịch sử lượt chạy vẫn giữ.",
    "membership_updated": "Đã cập nhật nhóm cho người dùng.",
    "user_locked": "Đã khóa tài khoản người dùng.",
    "user_unlocked": "Đã mở khóa tài khoản người dùng.",
    "permissions_saved": "Đã lưu quyền task cho nhóm.",
    "user_permissions_updated": "Đã lưu quyền riêng của người dùng.",
    "admin_set": "Đã đặt người dùng làm quản trị.",
    "admin_unset": "Đã bỏ quyền quản trị của người dùng.",
    "user_reverify": "Đã đăng xuất người dùng; lần đăng nhập sau phải đúng mật khẩu CCS hiện tại.",
}
ADMIN_ERRORS = {
    "conflict": "Tên nhóm đã tồn tại. Hãy chọn tên khác.",
    "group_busy": "Nhóm đang có lượt chạy / xếp hàng – dừng hoặc chờ xong rồi mới xóa được.",
    "group_confirm": "Gõ đúng tên nhóm vào ô xác nhận rồi mới xóa được.",
    "group_last": "Không xóa được nhóm cuối cùng – cần ít nhất 1 nhóm.",
    "not_found": "Không tìm thấy người dùng hoặc nhóm cần cập nhật. Tải lại trang và thử lại.",
    "invalid": "Dữ liệu không hợp lệ. Kiểm tra lại lựa chọn rồi thử lại.",
    "csrf_expired": "Phiên biểu mẫu đã hết hạn. Tải lại trang rồi thử lại.",
    "invalid_form": "Thiếu hoặc sai định dạng dữ liệu biểu mẫu. Kiểm tra lại rồi thử lại.",
    "unexpected": "Không lưu được do lỗi máy chủ. Hãy xem nhật ký máy chủ hoặc liên hệ quản trị.",
}

SYSTEM_CONFIG_SCHEMA = (
    {"key": "ai_model", "label": "AI ưu tiên", "type": "select", "default": "Google Gemini", "options": ["Google Gemini", "OpenAI"], "category": "AI"},
    {"key": "gemini_api_key", "label": "Gemini API key", "type": "secret", "help": "Mật khẩu không bao giờ được gửi lại trình duyệt.", "category": "AI"},
    {"key": "openai_api_key", "label": "OpenAI API key", "type": "secret", "help": "Mật khẩu không bao giờ được gửi lại trình duyệt.", "category": "AI"},
    {"key": "gemini_model", "label": "Model Gemini", "type": "text", "default": "", "category": "AI"},
    {"key": "openai_model", "label": "Model OpenAI", "type": "text", "default": "", "category": "AI"},
    {"key": "available_gemini_models", "label": "Danh sách model Gemini", "type": "list", "default": [], "category": "AI"},
    {"key": "available_openai_audio_models", "label": "Danh sách model OpenAI", "type": "list", "default": [], "category": "AI"},
    {"key": "gemini_fallback_models", "label": "Model dự phòng Gemini", "type": "list", "default": [], "category": "AI"},
    {"key": "mysql_host", "label": "Máy chủ MySQL", "type": "text", "default": "", "category": "MySQL"},
    {"key": "mysql_port", "label": "Cổng MySQL", "type": "number", "default": 3306, "category": "MySQL"},
    {"key": "mysql_user", "label": "Tài khoản MySQL", "type": "text", "default": "", "category": "MySQL"},
    {"key": "mysql_pass", "label": "Mật khẩu MySQL", "type": "secret", "category": "MySQL"},
    {"key": "google_service_account", "label": "Khóa dịch vụ Google", "type": "secret", "category": "Google Sheets"},
    {"key": "max_concurrent_runs", "label": "Số lượt chạy đồng thời tối đa", "type": "number", "default": 6, "category": "Máy chủ"},
    {"key": "run_hang_timeout_minutes", "label": "Số phút nghi treo", "type": "number", "default": 10, "category": "Máy chủ"},
)
_DESKTOP_IMPORT_PLANS = {}


def _cleanup_desktop_import_plans():
    now = time.monotonic()
    for token, staged in list(_DESKTOP_IMPORT_PLANS.items()):
        if staged.get("expires_at", 0) <= now:
            _DESKTOP_IMPORT_PLANS.pop(token, None)
_DESKTOP_GROUP_KEYS = {
    "work59_config": ("_system", "work59_config"),
    "work59_all_accs": ("_system", "work59_all_accs"),
    "daily_night_accs": ("_system", "daily_night_accs"),
    "daily_day_accs": ("_system", "daily_day_accs"),
    "vala_relay": ("vala_relay", "vala_relay"),
    "task7_config": ("ra_soat_log_nkxl", "task7_config"),
    "task7_ext_map": ("ra_soat_log_nkxl", "task7_ext_map"),
    "tldu_staff": ("kiem_tra_tldu", "tldu_staff"),
    "tldu_shift_hours": ("kiem_tra_tldu", "tldu_shift_hours"),
    "tldu_holidays": ("_system", "tldu_holidays"),
    "tldu_params": ("kiem_tra_tldu", "tldu_params"),
    "tldu_breaks": ("kiem_tra_tldu", "tldu_breaks"),
    "tldu_unknown_smls": ("kiem_tra_tldu", "tldu_unknown_smls"),
    "roster_cfg": ("xep_lich", "roster_cfg"),
    "roster_leave": ("xep_lich", "roster_leave"),
    "roster_swaps": ("xep_lich", "roster_swaps"),
    "roster_done": ("xep_lich", "roster_done"),
    "roster_sat_calls": ("xep_lich", "roster_sat_calls"),
    "roster_holiday": ("xep_lich", "roster_holiday"),
    "roster_holiday_stats": ("xep_lich", "roster_holiday_stats"),
    "roster_holiday_queues": ("xep_lich", "roster_holiday_queues"),
    "skip_no_nkxl": ("_system", "skip_no_nkxl"),
    "hau_kiem_staff": ("hau_kiem_icd", "hau_kiem_staff"),
    "daily_vala_recipients": ("bao_cao_ngay", "daily_vala_recipients"),
}
_DESKTOP_SYSTEM_KEYS = {
    "ai_model",
    "gemini_model",
    "openai_model",
    "available_gemini_models",
    "available_openai_audio_models",
    "gemini_fallback_models",
    "mysql_host",
    "mysql_port",
    "mysql_user",
}
_DESKTOP_SECRET_TARGETS = {
    "gemini_api_key": ("system", "0"),
    "openai_api_key": ("system", "0"),
    "mysql_pass": ("system", "0"),
    "cert_password": ("group", ""),
    "google_service_account": ("system", "0"),
}


@app.on_event("startup")
def startup():
    asyncio.get_running_loop().set_exception_handler(_event_loop_exception_handler)
    security.initialize()
    db.initialize()
    notifications.cleanup_read_notifications()
    _apply_system_config()
    security.ensure_tls_certificate()
    try:
        moved = common_config.migrate_all()
        if moved:
            logging.getLogger("ppc_web").info("Chuyển sang Cấu hình chung: %s", moved)
        listen = common_config.migrate_listen_queues()
        if listen:
            logging.getLogger("ppc_web").info("Tách 'ai nghe hàng đợi' của Kiểm tra tỷ lệ khỏi Nhân sự: nhóm %s", listen)
        from web.tasks import cau_hinh_truc

        steps = cau_hinh_truc.migrate_steps()
        if steps:
            logging.getLogger("ppc_web").info("Tự động cấu hình trực: gộp ô bật/tắt + chạy thật thành 1 ô / mục: %s", steps)
    except Exception:
        logging.getLogger("ppc_web").exception("Không chuyển được cấu hình sang Cấu hình chung")
    run_manager.start()
    scheduler.start()
    logging.getLogger("ppc_web").info("PPC Web is ready at https://<computer-name-or-IP>:%s", settings.PORT)
    logging.getLogger("ppc_web").info(
        "If approved by IT, open the firewall manually in elevated PowerShell: %s", _firewall_command(settings.PORT)
    )


def _apply_system_config():
    values = config_store.system_config()
    settings.MAX_CONCURRENT_RUNS = values["max_concurrent_runs"]
    settings.RUN_HANG_TIMEOUT_MINUTES = values["run_hang_timeout_minutes"]


@app.on_event("shutdown")
def shutdown():
    scheduler.shutdown()
    run_manager.shutdown()


def _session(request):
    signed = request.cookies.get(settings.COOKIE_NAME, "")
    session_id = security.unsign_session(signed, settings.SESSION_MAX_AGE_SECONDS)
    return auth.get_session(session_id)


def _render(request, name, **context):
    user_session = _session(request)
    if user_session:
        context["nav_tasks"] = permissions.task_menu(
            user_session["id"],
            bool(user_session["is_admin"]),
            run_manager.task_statuses(user_session["id"]),
        )
        context["loop_alert"] = run_manager.loop_alert()
        if user_session["is_admin"]:
            with db.connect() as conn:
                context["pending_user_count"] = conn.execute(
                    "SELECT COUNT(*) FROM users WHERE status = 'pending'"
                ).fetchone()[0]
            try:
                context["net_alert"] = scheduler_module.net_alert()
            except Exception:
                logging.getLogger("ppc_web").exception("Could not read net alert")
    return templates.TemplateResponse(
        request=request,
        name=name,
        context={
            "request": request,
            "user": user_session,
            **context,
        },
    )


def _require_login(request):
    user = _session(request)
    if not user:
        raise HTTPException(status_code=303, headers={"Location": "/login"})
    return user


def _require_api_user(request):
    user = _session(request)
    if not user:
        raise HTTPException(status_code=401, detail="Phiên đăng nhập đã hết hạn.")
    return user


async def _require_api_csrf(request, user):
    token = request.headers.get("X-CSRF-Token", "")
    _require_csrf(user, token)


def _allowed_task(user, task_id):
    tasks = task_catalog()
    task = tasks.get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task chưa được triển khai.")
    if task.admin_only and not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Task chỉ dành cho quản trị.")
    if user["is_admin"] or task_id in settings.OPEN_TASKS:
        return task
    with db.connect() as conn:
        granted = conn.execute(
            """SELECT 1 FROM member_task_perms p
               WHERE p.user_id = ? AND p.task_id = ? AND p.can_use = 1 LIMIT 1""",
            (user["id"], task_id),
        ).fetchone()
    if not granted:
        raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền sử dụng task này.")
    return task


def _menu_entry(user, task_id):
    """Mục menu của task (None = không được xem). Task trong OPEN_TASKS không ở menu nhưng ai cũng mở được"""
    statuses = run_manager.task_statuses(user["id"])
    entry = next((task for category in permissions.task_menu(user["id"], bool(user["is_admin"]), statuses)
                  for task in category["tasks"] if task["id"] == task_id), None)
    spec = task_catalog().get(task_id)
    if not entry and spec and task_id in settings.OPEN_TASKS:
        entry = {"id": task_id, "name": spec.name, "phase": 1, "available": True,
                 "status": statuses.get(task_id, "idle"), "supports_pause": spec.supports_pause}
    return entry


def _task_json(task):
    return {
        "id": task.id,
        "name": task.name,
        "menu": task.menu,
        "kind": task.kind,
        "supports_pause": task.supports_pause,
        "supports_screenshot": task.supports_screenshot,
        "description": task.description,
        "config_ui": task.config_ui,
        "config_schema": [
            {
                "key": field.key,
                "label": field.label,
                "type": field.type,
                "default": field.default,
                "help": field.help,
                "options": list(field.options),
                "category": field.category,
            }
            for field in task.config_schema
        ],
        "params": [
            {
                "id": param.id,
                "label": param.label,
                "type": param.type,
                "default": param.default,
                "help": param.help,
                "required": param.required,
                "minimum": param.minimum,
                "maximum": param.maximum,
                "options": list(param.options),
            }
            for param in task.params
        ],
    }


def _desktop_import_plan(group_id):
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise ValueError("Máy chủ chưa có biến APPDATA; không thể đọc cấu hình desktop.")
    config_path = Path(appdata) / "PPC_Tool" / "config.json"
    if not config_path.is_file():
        raise FileNotFoundError("Không tìm thấy %APPDATA%\\PPC_Tool\\config.json trên máy chủ.")
    try:
        desktop_config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Không đọc được config.json của tool desktop.") from exc
    if not isinstance(desktop_config, dict):
        raise ValueError("Cấu hình desktop không đúng định dạng object.")

    values = []
    secrets = []
    skipped = []
    for key in sorted(_DESKTOP_SYSTEM_KEYS):
        if key in desktop_config:
            try:
                clean_value, _ = _validate_config_values(
                    SYSTEM_CONFIG_SCHEMA, {key: desktop_config[key]}, {}
                )
            except HTTPException:
                skipped.append(
                    {
                        "item": key,
                        "reason": "Giá trị trong config.json không đúng kiểu cấu hình; không nhập.",
                    }
                )
                continue
            values.append(
                {
                    "scope": "system",
                    "scope_id": "0",
                    "task_id": "_system",
                    "key": key,
                    "value": clean_value[key],
                    "source": f"config.json · {key}",
                }
            )
    for key, (task_id, target_key) in _DESKTOP_GROUP_KEYS.items():
        if key in desktop_config:
            values.append(
                {
                    "scope": "group",
                    "scope_id": str(group_id),
                    "task_id": task_id,
                    "key": target_key,
                    "value": desktop_config[key],
                    "source": f"config.json · {key}",
                }
            )
    for key, (scope, scope_id) in _DESKTOP_SECRET_TARGETS.items():
        value = desktop_config.get(key, "")
        if not value:
            try:
                value = keyring.get_password("PPC_OPS_TOOL", key) or ""
            except keyring.errors.KeyringError:
                skipped.append(
                    {
                        "item": key,
                        "reason": "Không đọc được mục này từ keyring trên máy chủ.",
                    }
                )
                continue
        if value:
            secrets.append(
                {
                    "scope": scope,
                    "scope_id": str(group_id) if scope == "group" else scope_id,
                    "task_id": "_system",
                    "key": key,
                    "value": value,
                    "source": f"keyring/config.json · {key}",
                }
            )
        else:
            skipped.append(
                {
                    "item": key,
                    "reason": "Không có giá trị trong config.json hoặc keyring trên máy chủ.",
                }
            )
    ignored_user_secrets = {"ccs_user", "ccs_pass"}
    for key in sorted(ignored_user_secrets.intersection(desktop_config)):
        skipped.append({"item": key, "reason": "Không nhập thông tin đăng nhập CCS của máy; người dùng tự xác minh tài khoản."})

    profile_root = Path(appdata) / "PPC_Tool" / "cau_hinh_cham"
    profiles_by_task = {"task7": [], "task71": []}
    if profile_root.is_dir():
        for path in sorted(profile_root.glob("*.json")):
            try:
                profile = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                skipped.append({"item": f"cau_hinh_cham/{path.name}", "reason": "Tệp hồ sơ không đọc được hoặc JSON lỗi."})
                continue
            if not isinstance(profile, dict):
                skipped.append({"item": f"cau_hinh_cham/{path.name}", "reason": "Hồ sơ không phải object JSON."})
                continue
            owner = profile.get("task") if profile.get("task") in profiles_by_task else "task7"
            profiles_by_task[owner].append(profile)
    for task_key, task_id in (("task7", "ra_soat_log_nkxl"), ("task71", "ra_soat_log_nkxl_71")):
        if profiles_by_task[task_key]:
            values.append(
                {
                    "scope": "group",
                    "scope_id": str(group_id),
                    "task_id": task_id,
                    "key": "cau_hinh_cham_profiles",
                    "value": profiles_by_task[task_key],
                    "source": f"cau_hinh_cham · kho {task_key} ({len(profiles_by_task[task_key])} hồ sơ)",
                }
            )
        active_id = desktop_config.get(f"{task_key}_active_profile")
        if active_id:
            values.append(
                {
                    "scope": "group",
                    "scope_id": str(group_id),
                    "task_id": task_id,
                    "key": "cau_hinh_cham_active_id",
                    "value": active_id,
                    "source": f"config.json · {task_key}_active_profile",
                }
            )

    imported_keys = _DESKTOP_SYSTEM_KEYS | set(_DESKTOP_GROUP_KEYS) | set(_DESKTOP_SECRET_TARGETS) | ignored_user_secrets
    imported_keys.update({"task7_active_profile", "task71_active_profile"})
    desktop_only = {
        "output_dir": "Thư mục lưu file của tool desktop; web lưu file kết quả theo từng lượt chạy.",
        "chrome_hidden": "Tùy chọn ẩn / hiện Chrome của tool desktop; web luôn chạy trình duyệt ẩn.",
        "ui_theme": "Giao diện sáng / tối của tool desktop; web có nút chế độ tối riêng.",
        "ui_scale": "Cỡ chữ giao diện tool desktop.",
        "task7_ai_state": "Trạng thái xoay vòng API key của lần chạy desktop gần nhất; web tự tạo lại.",
        "cauhinh_staff_migrated": "Cờ chuyển đổi nội bộ của tool desktop.",
        "cauhinh_tach_task": "Cờ chuyển đổi nội bộ của tool desktop.",
        "cauhinh_tach_v2": "Cờ chuyển đổi nội bộ của tool desktop.",
    }
    for key in sorted(set(desktop_config) - imported_keys):
        skipped.append({"item": key, "reason": desktop_only.get(key, "Mục này chưa có ánh xạ nhập an toàn.")})

    # Lịch sử chấm Task 7 của desktop -> lịch sử chấm của nhóm trên web (để không chấm trùng các cuộc đã chấm trên desktop)
    history = None
    desktop_history = Path(appdata) / "PPC_Tool" / "lich_su_cham.db"
    if desktop_history.is_file():
        import sqlite3

        target_history = settings.DATA_ROOT / "groups" / str(group_id) / "ra_soat_log_nkxl" / "lich_su_cham.db"
        try:
            with sqlite3.connect(f"file:{desktop_history}?mode=ro", uri=True, timeout=10) as source_conn:
                source_runs = source_conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
                source_calls = source_conn.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        except sqlite3.Error:
            source_runs = source_calls = 0
        target_runs = 0
        if target_history.is_file():
            try:
                with sqlite3.connect(target_history, timeout=10) as target_conn:
                    target_runs = target_conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            except sqlite3.Error:
                target_runs = 0
        if source_runs:
            history = {"source": str(desktop_history), "target": str(target_history), "runs": source_runs,
                       "calls": source_calls, "target_runs": target_runs}

    items = []
    for item in values:
        existing = config_store._entry(item["scope"], item["scope_id"], item["task_id"])["data"]
        items.append(
            {
                "item": item["key"],
                "scope": {"system": "Hệ thống", "group": "Nhóm"}[item["scope"]],
                "task_id": item["task_id"],
                "source": item["source"],
                "has_existing": item["key"] in existing,
                "secret": False,
            }
        )
    for item in secrets:
        status = config_store.secret_status(item["scope"], item["scope_id"], item["key"])
        items.append(
            {
                "item": item["key"],
                "scope": {"system": "Hệ thống", "group": "Nhóm"}[item["scope"]],
                "task_id": "_system",
                "source": item["source"],
                "has_existing": status["set"],
                "secret": True,
            }
        )
    # File dữ liệu của task (không phải cấu hình) chép nguyên sang thư mục dữ liệu lâu dài của nhóm, chỉ khi web chưa có
    data_files = []
    for name, task_id, label in (
        ("vala_relay_log.csv", "vala_relay", "Nhật ký chuyển Task 8"),
        ("vala_relay_state.json", "vala_relay", "Bộ nhớ tin đã xử lý Task 8"),
    ):
        source = Path(appdata) / "PPC_Tool" / name
        if source.is_file():
            target = settings.DATA_ROOT / "groups" / str(group_id) / task_id / name
            data_files.append({"source": str(source), "target": str(target), "label": label, "exists": target.is_file()})
            items.append({"item": f"{name} ({label})", "scope": "Nhóm", "task_id": task_id,
                          "source": f"{name} · {source.stat().st_size // 1024} KB", "has_existing": target.is_file(), "secret": False})
    if history:
        items.append(
            {
                "item": "lich_su_cham (Lịch sử chấm Task 7 / 7.1)",
                "scope": "Nhóm",
                "task_id": "ra_soat_log_nkxl",
                "source": f"lich_su_cham.db · {history['runs']} lần chạy, {history['calls']} cuộc gọi",
                "has_existing": bool(history["target_runs"]),
                "secret": False,
            }
        )
    return {"values": values, "secrets": secrets, "items": items, "skipped": skipped, "history": history,
            "data_files": data_files}


def _config_schema(task_id):
    if task_id == "_system":
        schema = [dict(field) for field in SYSTEM_CONFIG_SCHEMA]
        defaults = {
            "max_concurrent_runs": settings.MAX_CONCURRENT_RUNS,
            "run_hang_timeout_minutes": settings.RUN_HANG_TIMEOUT_MINUTES,
        }
        for field in schema:
            if field["key"] in defaults:
                field["default"] = defaults[field["key"]]
        return schema
    task = task_catalog().get(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="Task chưa có cấu hình khai báo.")
    schema = [
        {
            "key": field.key,
            "label": field.label,
            "type": field.type,
            "default": field.default,
            "help": field.help,
            "options": list(field.options),
            "category": field.category,
        }
        for field in task.config_schema
    ]
    if task_id in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71"):
        system = config_store.get_effective_config(None, None, "_system")["config"]
        models = []
        for key in (
            "gemini_model",
            "openai_model",
            "available_gemini_models",
            "available_openai_audio_models",
            "gemini_fallback_models",
        ):
            value = system.get(key)
            candidates = value if isinstance(value, list) else [value]
            for candidate in candidates:
                if isinstance(candidate, str) and candidate.strip() and candidate not in models:
                    models.append(candidate.strip())
        default_model = (
            system.get("openai_model")
            if "openai" in str(system.get("ai_model", "")).lower()
            else system.get("gemini_model")
        )
        for field in schema:
            if field["key"] == "ai_model":
                field["options"] = models or [""]
                field["default"] = default_model if default_model in models else (models[0] if models else "")
    return schema


def _task7_profiles_for_write(scope, scope_id, values):
    if "cau_hinh_cham_profiles" not in values:
        return
    if scope != "group":
        raise HTTPException(status_code=400, detail="Hồ sơ chấm Task 7 chỉ được lưu ở phạm vi Nhóm.")
    raw = values["cau_hinh_cham_profiles"]
    if not isinstance(raw, list):
        raise HTTPException(status_code=400, detail="Kho cấu hình chấm phải là danh sách.")
    current = config_store._entry("group", scope_id, "ra_soat_log_nkxl")["data"].get(
        "cau_hinh_cham_profiles", []
    )
    if not isinstance(current, list):
        current = []
    current_task7 = {
        str(item["id"]): item
        for item in current
        if isinstance(item, dict)
        and item.get("id")
        and item.get("task") in (None, "", "task7")
    }
    submitted = {}
    for profile in raw:
        if not isinstance(profile, dict):
            raise HTTPException(status_code=400, detail="Hồ sơ chấm không hợp lệ.")
        profile_id = str(profile.get("id") or "")
        if profile_id in submitted:
            raise HTTPException(status_code=400, detail="Mã hồ sơ chấm bị trùng.")
        if profile_id in current_task7:
            submitted[profile_id] = profile
    if set(submitted) != set(current_task7):
        raise HTTPException(status_code=400, detail="Không thể thêm, xóa hoặc thay mã hồ sơ trong biểu mẫu này.")

    replacements = {}
    for profile_id, old_profile in current_task7.items():
        candidate = submitted[profile_id]
        staff = candidate.get("nhan_vien")
        source = candidate.get("nguon")
        if not isinstance(staff, list) or not isinstance(source, dict):
            raise HTTPException(status_code=400, detail="Nhân viên hoặc nguồn log không hợp lệ.")
        clean_staff = []
        seen_accounts = set()
        seen_extensions = set()
        for row in staff:
            if not isinstance(row, dict):
                raise HTTPException(status_code=400, detail="Một dòng nhân viên không hợp lệ.")
            account = str(row.get("acc") or "").strip()
            extension = str(row.get("ext") or "").strip()
            if not account or not re.fullmatch(r"[A-Za-z0-9_.-]+", account):
                raise HTTPException(status_code=400, detail="Tài khoản CCS chỉ được có chữ, số, dấu gạch ngang, chấm hoặc gạch dưới.")
            if account.casefold() in seen_accounts:
                raise HTTPException(status_code=400, detail=f"Tài khoản {account} bị trùng.")
            if extension and extension.casefold() in seen_extensions:
                raise HTTPException(status_code=400, detail=f"Máy lẻ {extension} bị trùng.")
            seen_accounts.add(account.casefold())
            if extension:
                seen_extensions.add(extension.casefold())
            try:
                count = int(row.get("so_log", 1))
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"Số log của {account} không hợp lệ.") from exc
            if count < 1 or count > 1000:
                raise HTTPException(status_code=400, detail=f"Số log của {account} phải từ 1 đến 1000.")
            clean_staff.append(
                {
                    "acc": account,
                    "ext": extension,
                    "bat": bool(row.get("bat", True)),
                    "so_log": count,
                    "sdt": str(row.get("sdt") or "").strip()[:40],
                }
            )
        try:
            min_kb = int(source.get("min_kb", 300))
            max_kb = int(source.get("max_kb", 1000))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Dung lượng log phải là số nguyên.") from exc
        direction = source.get("chieu", "ca_hai")
        shift = str(source.get("ca") or "")
        if min_kb < 0 or max_kb < min_kb or max_kb > 100000:
            raise HTTPException(status_code=400, detail="Dung lượng tối đa phải lớn hơn hoặc bằng tối thiểu (tối đa 100000 KB).")
        if direction not in {"ca_hai", "goi_vao", "goi_ra"}:
            raise HTTPException(status_code=400, detail="Chiều gọi không hợp lệ.")
        if shift not in {
            "", "Cả ngày (07h30 - 18h00)", "Ca sáng (07h30 - 12h00)",
            "Ca chiều (13h00 - 17h00)", "Ngoài giờ (Từ 17h00)",
        }:
            raise HTTPException(status_code=400, detail="Ca làm việc không hợp lệ.")
        clean_profile = copy.deepcopy(old_profile)
        clean_profile["task"] = "task7"
        clean_profile["nhan_vien"] = clean_staff
        clean_profile["nguon"] = {
            "ca": shift,
            "min_kb": min_kb,
            "max_kb": max_kb,
            "chieu": direction,
        }
        if clean_profile["nhan_vien"] != old_profile.get("nhan_vien", []) or clean_profile["nguon"] != old_profile.get("nguon", {}):
            try:
                old_version = int(old_profile.get("phien_ban") or 0)
            except (TypeError, ValueError):
                old_version = 0
            clean_profile["phien_ban"] = old_version + 1
        replacements[profile_id] = clean_profile
    merged_profiles = []
    for item in current:
        if isinstance(item, dict) and str(item.get("id") or "") in replacements:
            merged_profiles.append(replacements[str(item["id"])])
        else:
            merged_profiles.append(copy.deepcopy(item))
    values["cau_hinh_cham_profiles"] = merged_profiles
    if "cau_hinh_cham_active_id" in values:
        active_id = str(values["cau_hinh_cham_active_id"] or "")
        if active_id and active_id not in current_task7:
            raise HTTPException(status_code=400, detail="Cấu hình mặc định phải là hồ sơ Task 7 của nhóm.")


# Task 7 và Task 7.1 dùng chung trình sửa cấu hình chấm / lịch sử chấm, mỗi task 1 KHO cấu hình riêng (giống desktop)
SCORING_KINDS = {
    "task7": {"task_id": "ra_soat_log_nkxl", "owners": (None, "", "task7"), "label": "Task 7"},
    "task71": {"task_id": "ra_soat_log_nkxl_71", "owners": ("task71",), "label": "Task 7.1"},
}


def _scoring(kind):
    if kind not in SCORING_KINDS:
        raise HTTPException(status_code=400, detail="Loại cấu hình chấm không hợp lệ.")
    return SCORING_KINDS[kind]


def _task7_group_access(user, group_id, edit=False, kind="task7"):
    spec = _scoring(kind)
    with db.connect() as conn:
        group = conn.execute("SELECT id, name FROM groups WHERE id = ?", (group_id,)).fetchone()
        if not group:
            raise HTTPException(status_code=404, detail="Không tìm thấy nhóm.")
        if user["is_admin"]:
            return dict(group)
        permission = conn.execute(
            """SELECT p.can_use, p.can_edit_config FROM member_task_perms p
               WHERE p.user_id = ? AND p.group_id = ? AND p.task_id = ?""",
            (user["id"], group_id, spec["task_id"]),
        ).fetchone()
    if not permission or not permission["can_use"]:
        raise HTTPException(status_code=403, detail=f"Bạn chưa được cấp quyền xem cấu hình {spec['label']} của nhóm.")
    if edit and not permission["can_edit_config"]:
        raise HTTPException(status_code=403, detail=f"Bạn chưa được cấp quyền sửa cấu hình {spec['label']} của nhóm.")
    return dict(group)


def _task7_group_profiles(group_id, kind="task7"):
    spec = _scoring(kind)
    entry = config_store._entry("group", str(group_id), spec["task_id"])
    raw = entry["data"].get("cau_hinh_cham_profiles", [])
    profiles = [
        copy.deepcopy(profile) for profile in raw
        if isinstance(profile, dict) and profile.get("task") in spec["owners"]
    ] if isinstance(raw, list) else []
    return entry, profiles


def _task7_profile_id(name, profiles, group_id, kind="task7"):
    from cau_hinh_cham import _slug

    # Mã cấu hình 7.1 có hậu tố riêng: phiên bản lưu theo (nhóm, mã) nên không được trùng mã cấu hình Task 7
    base = f"{_slug(name)}_{group_id}" + ("_71" if kind == "task71" else "")
    existing = {str(profile.get("id")) for profile in profiles}
    candidate = base
    suffix = 2
    while candidate in existing:
        candidate = f"{base}_{suffix}"
        suffix += 1
    return candidate


def _task7_store_profiles(group_id, actor_id, profiles, active_id, note, kind="task7"):
    spec = _scoring(kind)
    entry, _all_profiles = _task7_group_profiles(group_id, kind)
    untouched_profiles = [
        copy.deepcopy(profile) for profile in entry["data"].get("cau_hinh_cham_profiles", [])
        if isinstance(profile, dict) and profile.get("task") not in spec["owners"]
    ] if isinstance(entry["data"].get("cau_hinh_cham_profiles"), list) else []
    merged = [*profiles, *untouched_profiles]
    config_store.save_config(
        "group", str(group_id), spec["task_id"], actor_id,
        values={
            "cau_hinh_cham_profiles": merged,
            "cau_hinh_cham_active_id": active_id,
        },
        note_prefix=note,
    )


def _task7_record_profile_version(group_id, profile, actor_id, note):
    changed_at = datetime.now(timezone.utc).isoformat()
    with db.connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO scoring_profile_versions
               (group_id, profile_id, version, config_json, changed_by, changed_at, note)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (group_id, str(profile["id"]), int(profile.get("phien_ban") or 0),
             json.dumps(profile, ensure_ascii=False), actor_id, changed_at, note),
        )


def _task7_save_profile(group_id, actor_id, profiles, current, candidate, note_prefix="", kind="task7"):
    import cau_hinh_cham as scoring

    candidate = scoring.normalize(candidate)
    candidate["id"] = str(current["id"])
    candidate["task"] = kind
    candidate["phien_ban"] = int(current.get("phien_ban") or 0)
    names = [
        str(profile.get("ten") or "") for profile in profiles
        if str(profile.get("id")) != str(current["id"])
    ]
    errors = scoring.validate(candidate, names)
    if errors:
        raise HTTPException(status_code=400, detail={"message": "Cấu hình chưa hợp lệ.", "errors": errors})
    old = scoring.normalize(current)
    if not any(
        version["phien_ban"] == int(old.get("phien_ban") or 0)
        for version in _task7_profile_versions(group_id, str(current["id"]))
    ):
        _task7_record_profile_version(
            group_id, old, actor_id, "Bản trước khi bật lịch sử phiên bản"
        )
    candidate["phien_ban"] = int(old.get("phien_ban") or 0) + 1
    candidate["sua_luc"] = datetime.now(timezone.utc).isoformat()
    with db.connect() as conn:
        editor = conn.execute("SELECT acc FROM users WHERE id = ?", (actor_id,)).fetchone()
    candidate["sua_boi"] = editor["acc"] if editor else ""
    note = "; ".join(scoring.diff_summary(old, candidate))
    if note_prefix:
        note = f"{note_prefix}: {note}"
    _task7_record_profile_version(group_id, candidate, actor_id, note)
    for index, profile in enumerate(profiles):
        if str(profile.get("id")) == str(current["id"]):
            profiles[index] = candidate
            break
    entry, _ = _task7_group_profiles(group_id, kind)
    active_id = str(entry["data"].get("cau_hinh_cham_active_id") or "")
    _task7_store_profiles(group_id, actor_id, profiles, active_id, note, kind)
    return candidate, note


def _task7_profile_versions(group_id, profile_id):
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT v.version AS phien_ban, v.changed_at AS luu_luc,
                      v.note AS ghi_chu, v.config_json, u.acc AS changed_by
               FROM scoring_profile_versions v
               LEFT JOIN users u ON u.id = v.changed_by
               WHERE v.group_id = ? AND v.profile_id = ?
               ORDER BY v.version DESC""",
            (group_id, profile_id),
        ).fetchall()
    return [dict(row) for row in rows]


def _validate_work59_config(scope, scope_id, group_id, values):
    if scope == "group":
        effective = config_store.get_effective_config(None, int(scope_id), "chuyen_viec_59")["config"]
    elif scope == "user":
        effective = config_store.get_effective_config(int(scope_id), group_id, "chuyen_viec_59")["config"]
    else:
        effective = config_store.get_effective_config(None, None, "chuyen_viec_59")["config"]
    defaults = {
        field.key: field.default for field in task_catalog()["chuyen_viec_59"].config_schema
    }
    defaults.update(effective)
    all_accounts = values.get("work59_all_accs", defaults["work59_all_accs"])
    config = values.get("work59_config", defaults["work59_config"])
    if not isinstance(all_accounts, list) or any(not isinstance(account, str) for account in all_accounts):
        raise HTTPException(status_code=400, detail="Danh sách tài khoản Work 59 phải là danh sách chữ.")
    normalized_accounts = [account.strip() for account in all_accounts]
    if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", account) for account in normalized_accounts):
        raise HTTPException(status_code=400, detail="Tài khoản CCS chỉ được có chữ, số, dấu gạch ngang, chấm hoặc gạch dưới.")
    if len({account.casefold() for account in normalized_accounts}) != len(normalized_accounts):
        raise HTTPException(status_code=400, detail="Danh sách tài khoản Work 59 bị trùng.")
    if not isinstance(config, dict):
        raise HTTPException(status_code=400, detail="Cấu hình phân chia Work 59 phải là object.")
    sources = config.get("source_users", [])
    targets = config.get("target_users", [])
    if (
        not isinstance(sources, list) or not isinstance(targets, list)
        or any(not isinstance(account, str) for account in [*sources, *targets])
    ):
        raise HTTPException(status_code=400, detail="Danh sách tài khoản nguồn/đích không hợp lệ.")
    if not sources or not targets:
        raise HTTPException(status_code=400, detail="Cần chọn ít nhất một tài khoản nguồn và một tài khoản đích.")
    if len(set(sources)) != len(sources) or len(set(targets)) != len(targets):
        raise HTTPException(status_code=400, detail="Danh sách tài khoản nguồn hoặc đích bị trùng.")
    if set(sources) & set(targets):
        raise HTTPException(status_code=400, detail="Một tài khoản không thể cùng là nguồn và đích.")
    if not set(sources + targets).issubset(normalized_accounts):
        raise HTTPException(status_code=400, detail="Mọi tài khoản nguồn/đích phải có trong danh sách Work 59.")
    try:
        interval = int(config.get("interval_seconds", 60))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Chu kỳ quét phải là số nguyên.") from exc
    if interval < 10 or interval > 3600:
        raise HTTPException(status_code=400, detail="Chu kỳ quét phải từ 10 đến 3600 giây.")


def _validate_config_values(schema, values, secret_values):
    if not isinstance(values, dict) or not isinstance(secret_values, dict):
        raise HTTPException(status_code=400, detail="Dữ liệu cấu hình phải là object.")
    fields = {field["key"]: field for field in schema}
    if set(values) - set(fields) or set(secret_values) - set(fields):
        raise HTTPException(status_code=400, detail="Có mục không thuộc cấu hình này.")
    clean_values = {}
    clean_secrets = {}
    for key, value in values.items():
        field = fields[key]
        kind = field["type"]
        if kind == "secret":
            raise HTTPException(status_code=400, detail="Bí mật phải gửi riêng và không được trả về.")
        if kind == "number":
            if type(value) is not int or value < 0:
                raise HTTPException(status_code=400, detail=f"{field['label']} phải là số nguyên không âm.")
        elif kind == "bool":
            if type(value) is not bool:
                raise HTTPException(status_code=400, detail=f"{field['label']} phải là đúng/sai.")
        elif kind == "select" and value not in field.get("options", []):
            raise HTTPException(status_code=400, detail=f"Giá trị {field['label']} không hợp lệ.")
        elif kind == "list" and (
            not isinstance(value, list) or any(not isinstance(item, str) for item in value)
        ):
            raise HTTPException(status_code=400, detail=f"{field['label']} phải là danh sách chữ.")
        elif kind == "json" and not isinstance(value, (dict, list)):
            raise HTTPException(status_code=400, detail=f"{field['label']} phải là JSON dạng danh sách hoặc object.")
        elif kind in {"text", "select"} and not isinstance(value, str):
            raise HTTPException(status_code=400, detail=f"{field['label']} phải là chữ.")
        clean_values[key] = value
    for key, value in secret_values.items():
        if fields[key]["type"] != "secret" or not isinstance(value, str) or len(value) > 60000:
            raise HTTPException(status_code=400, detail=f"Bí mật {fields[key]['label']} không hợp lệ.")
        if fields[key].get("options"):     # bí mật dạng file (vd .p12): phải là base64 hợp lệ
            try:
                base64.b64decode(value, validate=True)
            except (ValueError, binascii.Error) as exc:
                raise HTTPException(status_code=400, detail=f"File {fields[key]['label']} không đọc được, hãy chọn lại.") from exc
        clean_secrets[key] = value
    return clean_values, clean_secrets

UPLOAD_ROOT = settings.DATA_ROOT / "uploads" / "runs"


def _upload_files_for(user_id, tokens):
    """Mã file đã tải lên (của CHÍNH người dùng) -> đường dẫn file trên máy chủ"""
    paths = []
    for token in tokens:
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{32}", token):
            raise HTTPException(status_code=400, detail="Mã file tải lên không hợp lệ.")
        folder = UPLOAD_ROOT / f"u{int(user_id)}" / token
        files = [path for path in folder.iterdir() if path.is_file()] if folder.is_dir() else []
        if len(files) != 1:
            raise HTTPException(status_code=400, detail="File tải lên đã hết hạn hoặc không tồn tại – hãy chọn lại file.")
        paths.append(str(files[0]))
    return paths


@app.post("/api/uploads")
async def api_upload_run_file(request: Request):
    """Tải 1 file cho tham số kiểu 'files' của task (vd .p12, file ghi âm). Trả mã file để gửi kèm khi bấm Chạy."""
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    form = await request.form()
    task = _allowed_task(user, str(form.get("task_id") or ""))
    param = next((item for item in task.params if item.id == str(form.get("param_id") or "") and item.type == "files"), None)
    if not param:
        raise HTTPException(status_code=400, detail="Task này không nhận file cho tham số đã chọn.")
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read") or not getattr(upload, "filename", ""):
        raise HTTPException(status_code=400, detail="Chưa chọn file.")
    name = re.sub(r"[^\w.\- ()]", "_", Path(str(upload.filename)).name).strip()[:150] or "file"
    allowed = [str(item).lower() for item in param.options]
    if allowed and Path(name).suffix.lower() not in allowed:
        raise HTTPException(status_code=400, detail=f"Chỉ nhận file {', '.join(allowed)}.")
    limit = int(param.maximum or 100) * 1024 * 1024
    user_root = UPLOAD_ROOT / f"u{int(user['id'])}"
    user_root.mkdir(parents=True, exist_ok=True)
    for old in user_root.iterdir():         # dọn file tải lên quá 2 ngày (lượt đã chạy xong / bỏ dở)
        try:
            if old.is_dir() and time.time() - old.stat().st_mtime > 2 * 86400:
                import shutil
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass
    token = uuid.uuid4().hex
    folder = user_root / token
    folder.mkdir()
    target = folder / name
    written = 0
    try:
        with target.open("wb") as stream:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > limit:
                    raise HTTPException(status_code=413, detail=f"File '{name}' quá lớn (tối đa {param.maximum or 100} MB).")
                stream.write(chunk)
    except HTTPException:
        target.unlink(missing_ok=True)
        folder.rmdir()
        raise
    if written == 0:
        target.unlink(missing_ok=True)
        folder.rmdir()
        raise HTTPException(status_code=400, detail=f"File '{name}' rỗng.")
    return {"token": token, "name": name, "size": written}


def _validate_run_params(task, payload, user=None):
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Tham số lượt chạy không hợp lệ.")
    allowed = {param.id for param in task.params}
    if set(payload) - allowed:
        raise HTTPException(status_code=400, detail="Có tham số không thuộc task này.")
    validated = {}
    for param in task.params:
        value = payload.get(param.id, param.default)
        if param.type == "files":
            tokens = value if isinstance(value, list) else []
            if not tokens and param.required:
                raise HTTPException(status_code=400, detail=f"Chưa chọn file: {param.label}.")
            if len(tokens) > 500:
                raise HTTPException(status_code=400, detail="Tối đa 500 file mỗi lượt.")
            validated[param.id] = _upload_files_for(user["id"], tokens) if tokens and user else []
            continue
        if value is None and param.required:
            raise HTTPException(status_code=400, detail=f"Thiếu tham số: {param.label}.")
        if param.type == "number":
            try:
                value = int(value)
            except (TypeError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"{param.label} phải là số nguyên.") from exc
            if param.minimum is not None and value < param.minimum:
                raise HTTPException(status_code=400, detail=f"{param.label} nhỏ hơn giới hạn cho phép.")
            if param.maximum is not None and value > param.maximum:
                raise HTTPException(status_code=400, detail=f"{param.label} vượt giới hạn cho phép.")
        elif param.type == "month_year":
            if value == "last_month":
                value = "last_month"
            elif not isinstance(value, str):
                raise HTTPException(status_code=400, detail=f"{param.label} không hợp lệ.")
            else:
                try:
                    parsed = datetime.strptime(value, "%Y-%m")
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=f"{param.label} không hợp lệ.") from exc
                if parsed.year < 2000 or parsed.year > datetime.now().year + 1:
                    raise HTTPException(status_code=400, detail=f"{param.label} nằm ngoài phạm vi.")
        elif isinstance(value, str):
            value = value.strip()
            if len(value) > (20000 if param.type == "textarea" else 500):
                raise HTTPException(status_code=400, detail=f"{param.label} quá dài.")
            if param.required and not value and param.type == "textarea":
                raise HTTPException(status_code=400, detail=f"Chưa nhập: {param.label}.")
        validated[param.id] = value
    return validated


def _group_scoring_profiles(group_id, kind="task7"):
    if group_id is None:
        return []
    spec = SCORING_KINDS[kind]
    group_config = config_store._entry("group", str(group_id), spec["task_id"])["data"]
    raw_profiles = group_config.get("cau_hinh_cham_profiles", [])
    if not isinstance(raw_profiles, list):
        return []
    return [
        profile for profile in raw_profiles
        if isinstance(profile, dict)
        and profile.get("id")
        and profile.get("task") in spec["owners"]
    ]


def _group_run_perm(user, run):
    """Task chỉ chạy 1 lượt/nhóm (continuous): người có quyền dùng task trong nhóm của lượt được XEM; có quyền sửa cấu hình
    -> được Dừng / Tạm dừng. -> None | 'view' | 'edit'"""
    task = task_catalog().get(run["task_id"])
    if not task or not task.one_at_a_time or run.get("group_id") is None:
        return None
    with db.connect() as conn:
        perm = conn.execute(
            "SELECT can_use, can_edit_config FROM member_task_perms WHERE user_id = ? AND group_id = ? AND task_id = ?",
            (user["id"], run["group_id"], run["task_id"]),
        ).fetchone()
    if not perm or not perm["can_use"]:
        return None
    return "edit" if perm["can_edit_config"] else "view"


def _can_see_run(user, run, need="view") -> bool:
    """need: 'view' (log, file) · 'control' (dừng / tạm dừng / chụp ảnh) · 'own' (xóa lượt)"""
    if run["user_id"] == user["id"] or user["is_admin"] or user["id"] in (run.get("share_user_ids") or []):
        return True
    if need == "own":
        return False
    perm = _group_run_perm(user, run)
    return perm == "edit" if need == "control" else perm is not None


def _group_active_runs(user, spec, groups) -> list:
    """Lượt đang chạy / xếp hàng của NGƯỜI KHÁC cho task 1 lượt/nhóm, trong các nhóm user được dùng task – để mọi người
    thấy 'đang chạy bởi ai' mà không phải bấm Chạy mới biết"""
    if not spec or not spec.one_at_a_time or not groups:
        return []
    gids = [int(g["id"]) for g in groups]
    with db.connect() as conn:
        ids = [row["id"] for row in conn.execute(
            f"""SELECT id FROM runs WHERE task_id = ? AND user_id != ? AND status IN
                ('queued', 'running', 'paused', 'stopping') AND group_id IN ({','.join('?' * len(gids))})
                ORDER BY created_at""", (spec.id, user["id"], *gids)).fetchall()]
    out = []
    for run in filter(None, map(run_manager.get_run, ids)):
        if _can_see_run(user, run):
            run = _run_json(run)
            run["can_control"] = _can_see_run(user, run, "control")
            out.append(run)
    return out


def _run_access(user, run_id, need="view"):
    run = run_manager.get_run(run_id)
    if not run:
        raise HTTPException(status_code=404, detail="Không tìm thấy lượt chạy.")
    if not _can_see_run(user, run, need):
        raise HTTPException(status_code=403, detail="Bạn không có quyền xem lượt chạy này." if need == "view" else
                            "Bạn chỉ được xem lượt này – cần quyền sửa cấu hình task để dừng / tạm dừng.")
    return run


def _run_json(run, queue_position=None):
    tasks = task_catalog()
    task = tasks.get(run["task_id"])
    run["task_name"] = task.name if task else run["task_id"]
    run["supports_pause"] = task.supports_pause if task else False
    run["supports_screenshot"] = task.supports_screenshot if task else False
    run["scheduled"] = bool(run.get("schedule_id"))
    run["followup_of"] = run.get("parent_run_id")
    run["quiet"] = bool((run.get("params") or {}).get("_quiet"))     # lượt rà soát định kỳ (Tự động cấu hình trực)
    run["status_label"] = {
        "queued": "Đang xếp hàng",
        "running": "Đang chạy",
        "waiting_input": "Chờ nhập",
        "paused": "Tạm dừng",
        "stopping": "Đang dừng",
        "completed": "Hoàn tất",
        "failed": "Lỗi",
        "stopped": "Đã dừng",
    }.get(run["status"], run["status"])
    if queue_position is not None:
        run["queue_position"] = queue_position
    run["params_summary"] = _params_summary(run.get("params", {}))
    return run


def _params_summary(params):
    hidden_params = {"profile_json", "file_path", "nkxl"}      # tham số nội bộ / dài (chấm thử task 7) không hiện ra danh sách
    shown = []
    for key, value in (params or {}).items():
        if key in hidden_params or str(key).startswith("_"):     # "_retry_left", "_from_run": tham số nội bộ
            continue
        if isinstance(value, list):         # file tải lên: chỉ hiện số file + tên, không lộ đường dẫn máy chủ
            names = [Path(str(item)).name for item in value]
            text = f"{len(names)} file" + (f" ({', '.join(names[:3])}{'…' if len(names) > 3 else ''})" if names else "")
            shown.append(f"{key}: {text}")
            continue
        text = str(value)
        shown.append(f"{key}: {text[:80]}{'…' if len(text) > 80 else ''}")
    return ", ".join(shown) or "Không có tham số"


def _require_csrf(user, token):
    if not token or not secrets.compare_digest(user["csrf_token"], token):
        raise HTTPException(status_code=403, detail="Phiên biểu mẫu hết hạn. Vui lòng tải lại trang.")


def _admin_form_redirect(kind, section="users", group_id=None):
    query = f"section={section}&{kind}"
    if group_id is not None:
        query += f"&group_id={group_id}"
    return RedirectResponse(f"/admin?{query}", status_code=303)


def _admin_error_redirect(request, error):
    section = request.query_params.get("section", "users")
    if section not in {"users", "groups", "settings", "runs", "audit"}:
        section = "users"
    try:
        group_id = int(request.query_params.get("group_id", ""))
    except ValueError:
        group_id = None
    return _admin_form_redirect(f"error={error}", section, group_id)


@app.exception_handler(HTTPException)
async def handle_http_error(request: Request, exc: HTTPException):
    if request.method == "POST" and request.url.path.startswith("/admin/"):
        current_user = _session(request)
        if current_user and current_user["is_admin"]:
            if exc.status_code == 409:
                return _admin_error_redirect(request, "conflict")
            if exc.status_code == 404:
                return _admin_error_redirect(request, "not_found")
            if exc.status_code == 400:
                return _admin_error_redirect(request, "invalid")
            if exc.status_code == 403:
                return _admin_error_redirect(request, "csrf_expired")
    return await http_exception_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def handle_invalid_form(request: Request, exc: RequestValidationError):
    if request.method == "POST" and request.url.path.startswith("/admin/"):
        current_user = _session(request)
        if current_user and current_user["is_admin"]:
            return _admin_error_redirect(request, "invalid_form")
    return HTMLResponse("Dữ liệu yêu cầu không hợp lệ.", status_code=422)


@app.exception_handler(Exception)
async def handle_server_error(request: Request, exc: Exception):
    logging.getLogger("ppc_web").exception("Lỗi máy chủ khi xử lý %s %s", request.method, request.url.path)
    if request.method == "POST" and request.url.path.startswith("/admin/"):
        current_user = _session(request)
        if current_user and current_user["is_admin"]:
            return _admin_error_redirect(request, "unexpected")
    return HTMLResponse(
        "Đã xảy ra lỗi máy chủ. Vui lòng thử lại hoặc liên hệ quản trị.",
        status_code=500,
    )


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = _session(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    if user["status"] == "pending":
        return _render(request, "pending_access.html")
    groups = permissions.user_groups(user["id"])
    tasks = permissions.task_menu(user["id"], bool(user["is_admin"]), run_manager.task_statuses(user["id"]))
    task_names = {t["id"]: t["name"] for category in tasks for t in category["tasks"]}
    view = home_view.build(user, task_names)
    # lượt đang chạy / xếp hàng: chỉ đọc các lượt này, không đọc cả lịch sử
    positions = run_manager._queue_positions()
    current = [run_manager._serialize(row, positions.get(row["id"])) for row in home_view.today_runs(user["id"])
               if row["status"] in home_view.ACTIVE]
    # task chạy 1-1: lượt người khác trong nhóm đang chạy cũng hiện (bấm mở log – chỉ xem, quyền sửa mới dừng được)
    others = [run_manager._serialize(row, positions.get(row["id"])) for row in home_view.group_active_runs(user["id"])
              if row["task_id"] in task_names]
    current += [{**run, "by": run["user_acc"]} for run in others]
    current.sort(key=lambda r: (not r["suspected_hung"], r["created_at"]))
    task_specs = task_catalog()
    for run in current:
        run["task_name"] = task_specs[run["task_id"]].name if run["task_id"] in task_specs else run["task_id"]
        run["supports_pause"] = task_specs[run["task_id"]].supports_pause if run["task_id"] in task_specs else False
        run["status_label"] = {
            "queued": f"Vị trí chờ {run['queue_position']}",
            "running": "Đang chạy",
            "paused": "Tạm dừng",
            "stopping": "Đang dừng",
            "waiting_input": "Chờ bạn nhập (🔔)" if not run.get("by") else "Chờ nhập",
        }[run["status"]]
        if run.get("by"):
            run["status_label"] += f" bởi {run['by']}"
        if run["suspected_hung"]:
            run["status_label"] = "Nghi treo · cần kiểm tra"
        run["params_summary"] = _params_summary(run["params"])
        start = run.get("started_at") or run.get("created_at")
        run["elapsed"] = "Đang tính"
        if start:
            try:
                seconds = max(0, int((datetime.now(timezone.utc) - datetime.fromisoformat(start.replace("Z", "+00:00"))).total_seconds()))
                run["elapsed"] = f"{seconds // 60} phút {seconds % 60} giây"
                run["elapsed_s"] = seconds          # hoạt hình đẩy đá: tải lại trang không đưa cậu bé về vạch xuất phát
            except ValueError:
                pass
    # lịch hẹn giờ đang TỰ tạm dừng (của nhóm người này) -> băng đỏ đầu trang tới khi có người bật lại
    paused = []
    for group in groups or []:
        try:
            paused += [{"name": name, "why": why} for name, why in scheduler_module.paused_schedules(group["id"])]
        except Exception:  # noqa: BLE001 – không để lỗi đọc lịch làm hỏng trang chủ
            logging.getLogger("ppc_web").exception("Could not read paused schedules")
    return _render(
        request,
        "home.html",
        groups=groups,
        tasks=tasks,
        running_runs=current,
        paused_schedules=paused,
        **view,
    )


@app.get("/notifications", response_class=HTMLResponse)
def notifications_page(request: Request, kind: str = "", page: int = 1):
    user = _require_login(request)
    if kind and not re.fullmatch(r"[a-z_]{1,40}", kind):
        raise HTTPException(status_code=400, detail="Bộ lọc thông báo không hợp lệ.")
    page = max(1, page)
    data = notifications.list_notifications(user["id"], kind=kind, page=page, page_size=30)
    return _render(request, "notifications.html", **data, selected_kind=kind)


@app.get("/tasks/{task_id}", response_class=HTMLResponse)
def task_page(request: Request, task_id: str, tab: str = ""):
    user = _require_login(request)
    if not tab:
        # Tự động cấu hình trực: mở thẳng "Hôm nay & sắp tới" (link 🔔 ?run= vẫn mở tab Chạy để xem log lượt đó)
        tab = "today" if task_id == "cau_hinh_truc" and not request.query_params.get("run") else "run"
    tab = tab if tab in {"run", "history", "config", "scoring", "relaylog", "schedule", "today", "gtxsum", "maisum"} else "run"
    if (tab == "scoring" and task_id not in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71")) \
            or (tab == "relaylog" and task_id != "vala_relay") or (tab == "today" and task_id != "cau_hinh_truc") \
            or (tab == "gtxsum" and task_id != "gan_thu_chua_xac_dinh") or (tab == "maisum" and task_id != "xu_ly_mail_ai"):
        tab = "run"
    entry = _menu_entry(user, task_id)
    if not entry:
        raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền xem task này.")
    spec = task_catalog().get(task_id)
    # Xếp lịch trực: tab 'Lập lịch tuần' là bảng xếp lịch, không có khung log -> link 🔔 / 'Xem' (?run=) mở tab Lịch sử
    if tab == "run" and request.query_params.get("run") and spec and spec.config_ui == "roster":
        tab = "history"
    if tab == "schedule" and not (spec and spec.schedule):
        tab = "run"
    if tab == "config" and spec and not user["is_admin"]:
        with db.connect() as conn:
            can_edit = conn.execute(
                """SELECT 1 FROM member_task_perms p
                   WHERE p.user_id = ? AND p.task_id = ?
                     AND (p.can_edit_config = 1 OR (? IN ('ra_soat_log_nkxl', 'ra_soat_log_nkxl_71') AND p.can_use = 1))
                   LIMIT 1""",
                (user["id"], task_id, task_id),
            ).fetchone()
        if not can_edit:
            raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền cấu hình task này.")
    groups = permissions.user_groups(user["id"])
    if user["is_admin"] and not groups:
        groups = [{"id": group["id"], "name": group["name"]} for group in permissions.list_groups()]
    config_groups = groups
    if task_id in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71") and tab == "config":
        if user["is_admin"]:
            # Chỉ cần mã + tên (list_groups có member_ids kiểu set, không đưa được vào JSON của trang)
            config_groups = [{"id": group["id"], "name": group["name"]} for group in permissions.list_groups()]
        else:
            with db.connect() as conn:
                editable_groups = conn.execute(
                    """SELECT g.id, g.name FROM groups g
                       JOIN member_task_perms p ON p.group_id = g.id
                       WHERE p.user_id = ? AND p.task_id = ? AND p.can_use = 1
                       ORDER BY g.name""",
                    (user["id"], task_id),
                ).fetchall()
            config_groups = [dict(group) for group in editable_groups]
    if spec and not user["is_admin"] and task_id not in settings.OPEN_TASKS:
        with db.connect() as conn:
            permitted_groups = conn.execute(
                """SELECT g.id, g.name FROM groups g
                   JOIN member_task_perms p ON p.group_id = g.id
                   WHERE p.user_id = ? AND p.task_id = ? AND p.can_use = 1
                   ORDER BY g.name""",
                (user["id"], task_id),
            ).fetchall()
        groups = [dict(group) for group in permitted_groups]
    run_data = run_manager.list_runs(user_id=user["id"])
    task_runs = [_run_json(run) for run in run_data["runs"] if run["task_id"] == task_id]
    for run in task_runs:
        run["created_vn_date"] = _vietnam_date(run["created_at"])
    files_by_run = {run["id"]: run_manager.files(run["id"]) for run in task_runs}
    group_runs = _group_active_runs(user, spec, groups)
    form_defaults = {}
    if spec:
        for param in spec.params:
            if param.type == "month_year" and param.default == "last_month":
                today = datetime.now()
                first_day = today.replace(day=1)
                previous_month = first_day - timedelta(days=1)
                form_defaults[param.id] = previous_month.strftime("%Y-%m")
            elif param.type == "date" and param.default in ("yesterday", "today"):
                offset = 1 if param.default == "yesterday" else 0
                form_defaults[param.id] = (datetime.now() - timedelta(days=offset)).strftime("%Y-%m-%d")
            elif param.type == "date" and param.default == "last_saturday":
                today = datetime.now()
                form_defaults[param.id] = (today - timedelta(days=(today.weekday() - 5) % 7 or 7)).strftime("%Y-%m-%d")
            elif param.type == "date" and param.default in ("last_21", "prev_month_end"):
                from web.tasks import date_keyword
                form_defaults[param.id] = date_keyword(param.default, datetime.now().date()).strftime("%Y-%m-%d")
    profile_options = []
    if task_id in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71") and groups:
        profile_options = [
            {"id": str(profile["id"]), "name": str(profile.get("ten") or profile["id"])}
            for profile in _group_scoring_profiles(groups[0]["id"], "task71" if task_id.endswith("_71") else "task7")
        ]
        active_id = config_store._entry("group", str(groups[0]["id"]), task_id)["data"].get("cau_hinh_cham_active_id")
        if active_id:
            form_defaults["profile_id"] = str(active_id)
    return _render(
        request,
        "task.html",
        task=spec,
        task_entry=entry,
        groups=groups,
        selected_tab=tab,
        task_runs=task_runs,
        group_runs=group_runs,
        files_by_run=files_by_run,
        form_defaults=form_defaults,
        profile_options=profile_options,
        config_groups=config_groups,
        schedule_groups=_schedule_groups(user, task_id) if tab == "schedule" else [],
        common_used=bool(spec and _common_used(task_id)),
        common_usage=common_config.summary_for_task(task_id, config_groups[0]["id"] if config_groups else None)
        if tab == "config" else [],
        common_group_id=config_groups[0]["id"] if config_groups else None,
        overview=task_overview.for_task(task_id, config_groups[0]["id"] if config_groups else None),
    )


@app.get("/api/tasks")
def api_tasks(request: Request):
    user = _require_api_user(request)
    statuses = run_manager.task_statuses(user["id"])
    categories = permissions.task_menu(user["id"], bool(user["is_admin"]), statuses)
    entries = [task for category in categories for task in category["tasks"]]
    catalog = task_catalog()
    run_counts = {}
    for run in run_manager.list_runs(user_id=user["id"])["runs"]:
        run_counts[run["task_id"]] = run_counts.get(run["task_id"], 0) + 1
    return {
        "tasks": [
            {
                **entry,
                "run_count": run_counts.get(entry["id"], 0),
                "kind": catalog[entry["id"]].kind if entry["id"] in catalog else None,
                "description": catalog[entry["id"]].description if entry["id"] in catalog else "",
            }
            for entry in entries
        ]
    }


@app.get("/api/tasks/{task_id}")
def api_task(request: Request, task_id: str):
    user = _require_api_user(request)
    entry = _menu_entry(user, task_id)
    if not entry:
        raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền xem task này.")
    spec = task_catalog().get(task_id)
    return {"task": _task_json(spec) if spec else {**entry, "description": "Task chưa được triển khai ở đợt này.", "params": []}}


def _authorize_config_scope(user, scope, scope_id, task_id, group_id, for_edit=False):
    schema = _config_schema(task_id)
    if not schema:
        raise HTTPException(status_code=404, detail="Task này chưa khai báo mục cấu hình.")
    if task_id == "_system":
        permissions.require_admin(user)
    if scope == "system":
        if scope_id not in {"0", "global"}:
            raise HTTPException(status_code=400, detail="Mã phạm vi Hệ thống không hợp lệ.")
        normalized_id = "0"
        permissions.require_admin(user)
    elif scope == "group":
        try:
            normalized_id = str(int(scope_id))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Mã nhóm không hợp lệ.") from exc
        if not user["is_admin"]:
            if task_id not in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71"):
                raise HTTPException(status_code=403, detail="Chỉ quản trị được sửa cấu hình Nhóm.")
            with db.connect() as conn:
                permitted = conn.execute(
                    """SELECT 1 FROM member_task_perms p
                       WHERE p.group_id = ? AND p.user_id = ? AND p.task_id = ?
                         AND p.can_use = 1 AND (? = 0 OR p.can_edit_config = 1)""",
                    (normalized_id, user["id"], task_id, int(for_edit)),
                ).fetchone()
            if not permitted:
                raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền xem hoặc sửa cấu hình Task 7 của nhóm.")
        with db.connect() as conn:
            exists = conn.execute("SELECT 1 FROM groups WHERE id = ?", (normalized_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Không tìm thấy nhóm.")
    elif scope == "user":
        try:
            normalized_id = str(int(scope_id))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Mã người dùng không hợp lệ.") from exc
        if not user["is_admin"] and normalized_id != str(user["id"]):
            raise HTTPException(status_code=403, detail="Chỉ được xem cấu hình cá nhân của mình.")
        with db.connect() as conn:
            exists = conn.execute("SELECT 1 FROM users WHERE id = ?", (normalized_id,)).fetchone()
        if not exists:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
    else:
        raise HTTPException(status_code=400, detail="Phạm vi cấu hình không hợp lệ.")
    if group_id is not None and scope != "group":
        if not user["is_admin"]:
            with db.connect() as conn:
                member = conn.execute(
                    "SELECT 1 FROM group_members WHERE group_id = ? AND user_id = ?",
                    (group_id, user["id"]),
                ).fetchone()
            if not member:
                raise HTTPException(status_code=403, detail="Bạn không thuộc nhóm cấu hình này.")
    return normalized_id, schema


@app.get("/api/config/{scope}/{scope_id}/{task_id}")
def api_get_config(request: Request, scope: str, scope_id: str, task_id: str, group_id: int | None = None):
    user = _require_api_user(request)
    normalized_id, schema = _authorize_config_scope(user, scope, scope_id, task_id, group_id)
    data = config_store.get_scope_config(scope, normalized_id, task_id, schema, group_id)
    if scope == "user":
        effective_group = group_id
        if effective_group is None:
            memberships = permissions.user_groups(user["id"])
            effective_group = memberships[0]["id"] if memberships else None
        effective = config_store.get_effective_config(user["id"], effective_group, task_id)
    elif scope == "group":
        effective = config_store.get_effective_config(None, int(normalized_id), task_id)
    else:
        effective = config_store.get_effective_config(None, None, task_id)
    if scope in {"user", "group", "system"}:
        data["effective"] = effective["config"]
        data["sources"] = {**effective["sources"], **effective["secret_sources"]}
        data["effective_secrets"] = effective["secret_metadata"]
        data["locked_keys"] = effective["locked"]
    return data


@app.put("/api/config/{scope}/{scope_id}/{task_id}")
async def api_save_config(request: Request, scope: str, scope_id: str, task_id: str, group_id: int | None = None):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    normalized_id, schema = _authorize_config_scope(user, scope, scope_id, task_id, group_id, for_edit=True)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu cấu hình không phải JSON hợp lệ.") from exc
    values, secret_values = _validate_config_values(
        schema,
        payload.get("values", {}),
        payload.get("secrets", {}),
    )
    if task_id == "ra_soat_log_nkxl":
        if "cau_hinh_cham_active_id" in values:
            if scope != "group":
                raise HTTPException(status_code=400, detail="Cấu hình mặc định Task 7 chỉ được đặt ở phạm vi Nhóm.")
            current_profiles = config_store._entry("group", normalized_id, task_id)["data"].get(
                "cau_hinh_cham_profiles", []
            )
            allowed_ids = {
                str(profile["id"])
                for profile in current_profiles if isinstance(profile, dict) and profile.get("id")
                and profile.get("task") in (None, "", "task7")
            } if isinstance(current_profiles, list) else set()
            active_id = str(values["cau_hinh_cham_active_id"] or "")
            if active_id and active_id not in allowed_ids:
                raise HTTPException(status_code=400, detail="Cấu hình mặc định phải là hồ sơ Task 7 của nhóm.")
        _task7_profiles_for_write(scope, normalized_id, values)
    elif task_id == "ra_soat_log_nkxl_71":
        # Kho cấu hình 7.1 chỉ sửa qua tab "Cấu hình chấm" (có kiểm tra + lịch sử phiên bản); ở đây chỉ đổi mô hình AI
        if "cau_hinh_cham_profiles" in values or "cau_hinh_cham_active_id" in values:
            raise HTTPException(status_code=400, detail="Sửa cấu hình chấm Task 7.1 ở tab Cấu hình chấm.")
    elif task_id == "chuyen_viec_59":
        memberships = permissions.user_groups(user["id"])
        context_group_id = group_id
        if context_group_id is None and memberships:
            context_group_id = memberships[0]["id"]
        _validate_work59_config(scope, normalized_id, context_group_id, values)
    elif task_id == "hau_kiem_icd" and "hau_kiem_staff" in values:
        staff = [str(item).strip() for item in values["hau_kiem_staff"] if str(item).strip()]
        if any(not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", item) for item in staff):
            raise HTTPException(status_code=400, detail="Acc hậu kiểm chỉ gồm chữ, số, dấu . _ - (vd TuanTT).")
        if len({item.casefold() for item in staff}) != len(staff):
            raise HTTPException(status_code=400, detail="Danh sách NV hậu kiểm có acc bị trùng.")
        if len(staff) < 6:
            raise HTTPException(status_code=400, detail="Cần ít nhất 6 NV (mỗi lần chạy bốc ngẫu nhiên 6 người).")
        values["hau_kiem_staff"] = staff
    remove_keys = payload.get("remove_keys", [])
    if not isinstance(remove_keys, list) or any(not isinstance(key, str) for key in remove_keys):
        raise HTTPException(status_code=400, detail="Danh sách bỏ ghi đè/xóa bí mật không hợp lệ.")
    known = {field["key"] for field in schema}
    if not set(remove_keys).issubset(known):
        raise HTTPException(status_code=400, detail="Có mục bỏ ghi đè không thuộc cấu hình này.")
    locked_keys = payload.get("locked_keys")
    if locked_keys is not None:
        permissions.require_admin(user)
        if not isinstance(locked_keys, list) or any(key not in known for key in locked_keys):
            raise HTTPException(status_code=400, detail="Danh sách mục khóa không hợp lệ.")
    try:
        saved = config_store.save_config(
            scope,
            normalized_id,
            task_id,
            user["id"],
            values=values,
            secrets=secret_values,
            remove_keys=remove_keys,
            locked_keys=locked_keys,
            group_id=group_id,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if task_id == "_system":
        _apply_system_config()
    applied_runs = run_manager.apply_live_task_config(task_id, scope, normalized_id)
    notice = "Đã lưu cấu hình và tạo phiên bản mới."
    if applied_runs:
        notice += " Đã áp dụng cho lượt đang chạy " + ", ".join(f"#{run_id}" for run_id in applied_runs) + "."
    return {"version": saved["version"], "notice": notice, "applied_runs": applied_runs}


@app.get("/api/config/{scope}/{scope_id}/{task_id}/versions")
def api_config_versions(request: Request, scope: str, scope_id: str, task_id: str, group_id: int | None = None):
    user = _require_api_user(request)
    normalized_id, _schema = _authorize_config_scope(user, scope, scope_id, task_id, group_id)
    return {"versions": config_store.versions(scope, normalized_id, task_id)}


@app.get("/api/config/{scope}/{scope_id}/{task_id}/compare")
def api_compare_config_versions(
    request: Request,
    scope: str,
    scope_id: str,
    task_id: str,
    first: int,
    second: int,
    group_id: int | None = None,
):
    user = _require_api_user(request)
    normalized_id, _schema = _authorize_config_scope(user, scope, scope_id, task_id, group_id)
    try:
        changes = config_store.compare_versions(scope, normalized_id, task_id, first, second)
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"changes": changes}


@app.post("/api/config/{scope}/{scope_id}/{task_id}/restore/{version}")
def api_restore_config_version(
    request: Request,
    scope: str,
    scope_id: str,
    task_id: str,
    version: int,
    group_id: int | None = None,
):
    user = _require_api_user(request)
    _require_csrf(user, request.headers.get("X-CSRF-Token", ""))
    normalized_id, _schema = _authorize_config_scope(user, scope, scope_id, task_id, group_id)
    try:
        saved = config_store.restore_version(
            scope, normalized_id, task_id, version, user["id"], group_id=group_id
        )
    except (KeyError, PermissionError, ValueError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"version": saved["version"], "notice": "Đã khôi phục và tạo phiên bản mới."}


@app.post("/api/admin/import-desktop-config/preview")
async def api_preview_desktop_config(request: Request):
    user = _require_api_user(request)
    permissions.require_admin(user)
    await _require_api_csrf(request, user)
    _cleanup_desktop_import_plans()
    with db.connect() as conn:
        group = conn.execute("SELECT id FROM groups WHERE name = ?", (settings.DEFAULT_GROUP,)).fetchone()
    if not group:
        raise HTTPException(status_code=409, detail=f"Không tìm thấy nhóm “{settings.DEFAULT_GROUP}”.")
    try:
        plan = _desktop_import_plan(group["id"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    token = uuid.uuid4().hex
    _DESKTOP_IMPORT_PLANS[token] = {
        "user_id": user["id"],
        "expires_at": time.monotonic() + 600,
        "plan": plan,
    }
    return {
        "token": token,
        "items": plan["items"],
        "skipped": plan["skipped"],
        "overwrite_confirmation_required": any(item["has_existing"] for item in plan["items"]),
    }


@app.post("/api/admin/import-desktop-config/confirm")
async def api_confirm_desktop_config(request: Request):
    user = _require_api_user(request)
    permissions.require_admin(user)
    await _require_api_csrf(request, user)
    _cleanup_desktop_import_plans()
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Yêu cầu xác nhận không hợp lệ.") from exc
    token = payload.get("token")
    overwrite = payload.get("overwrite_existing", False)
    if not isinstance(token, str) or type(overwrite) is not bool:
        raise HTTPException(status_code=400, detail="Lựa chọn nhập cấu hình không hợp lệ.")
    staged = _DESKTOP_IMPORT_PLANS.get(token)
    if not staged or staged["user_id"] != user["id"] or staged["expires_at"] < time.monotonic():
        _DESKTOP_IMPORT_PLANS.pop(token, None)
        raise HTTPException(status_code=410, detail="Bản xem trước đã hết hạn. Hãy tạo bản xem trước mới.")
    plan = staged["plan"]
    grouped_values = {}
    grouped_secrets = {}
    imported = 0
    skipped_existing = []
    for item in plan["values"]:
        location = (item["scope"], item["scope_id"], item["task_id"])
        grouped_values.setdefault(location, {})
        current = config_store._entry(*location)
        if item["key"] in current["data"] and not overwrite:
            skipped_existing.append(item["key"])
            continue
        grouped_values[location][item["key"]] = item["value"]
        imported += 1
    for item in plan["secrets"]:
        if config_store.secret_status(item["scope"], item["scope_id"], item["key"])["set"] and not overwrite:
            skipped_existing.append(item["key"])
            continue
        location = (item["scope"], item["scope_id"], item["task_id"])
        grouped_secrets.setdefault(location, {})
        grouped_secrets[location][item["key"]] = item["value"]
        imported += 1
    try:
        for (scope, scope_id, task_id), values in grouped_values.items():
            config_store.save_config(
                scope, scope_id, task_id, user["id"], values=values, note_prefix="Nhập cấu hình desktop"
            )
        for (scope, scope_id, task_id), secrets_to_store in grouped_secrets.items():
            config_store.save_config(
                scope,
                scope_id,
                task_id,
                user["id"],
                secrets=secrets_to_store,
                note_prefix="Nhập bí mật desktop",
            )
    except Exception as exc:
        logging.getLogger("ppc_web").exception("Lỗi lưu cấu hình nhập từ desktop.")
        raise HTTPException(status_code=500, detail="Không lưu được một phần cấu hình nhập. Hãy kiểm tra lịch sử phiên bản.") from exc
    history = plan.get("history")
    history_note = ""
    if history:
        if history["target_runs"]:
            # Nhóm đã có lịch sử chấm trên web: không ghi đè (tránh mất kết quả chấm trên web)
            skipped_existing.append("lich_su_cham")
            history_note = " Lịch sử chấm: nhóm đã có dữ liệu trên web nên giữ nguyên."
        else:
            import sqlite3

            target = Path(history["target"])
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with sqlite3.connect(f"file:{history['source']}?mode=ro", uri=True, timeout=15) as source_conn, \
                        sqlite3.connect(target, timeout=15) as target_conn:
                    source_conn.backup(target_conn)
                imported += 1
                history_note = f" Lịch sử chấm: đã chép {history['runs']} lần chạy, {history['calls']} cuộc gọi."
            except sqlite3.Error:
                logging.getLogger("ppc_web").exception("Không chép được lịch sử chấm desktop.")
                history_note = " Lịch sử chấm: không chép được (xem server.log)."
    import shutil

    for data_file in plan.get("data_files") or []:
        target = Path(data_file["target"])
        if target.is_file() and not overwrite:
            skipped_existing.append(target.name)
            continue
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(data_file["source"], target)
            imported += 1
            history_note += f" {data_file['label']}: đã chép."
        except OSError:
            logging.getLogger("ppc_web").exception("Không chép được %s", data_file["source"])
            history_note += f" {data_file['label']}: không chép được (xem server.log)."
    del _DESKTOP_IMPORT_PLANS[token]
    _apply_system_config()
    db.audit(
        user["id"],
        "desktop_config_imported",
        "PPC_Tool",
        f"Đã nhập {imported} mục; bỏ qua {len(plan['skipped']) + len(skipped_existing)} mục.",
    )
    return {
        "notice": f"Đã nhập {imported} mục cấu hình.{history_note}",
        "imported": imported,
        "skipped": len(plan["skipped"]) + len(skipped_existing),
    }


@app.post("/api/tasks/{task_id}/runs")
async def api_create_run(request: Request, task_id: str):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    task = _allowed_task(user, task_id)
    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu lượt chạy không phải JSON hợp lệ.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Dữ liệu lượt chạy không hợp lệ.")
    params = _validate_run_params(task, payload.get("params", {}), user)
    group_id = payload.get("group_id")
    memberships = permissions.user_groups(user["id"])
    available_groups = memberships
    if user["is_admin"]:
        available_groups = permissions.list_groups()
    if group_id is None:
        if len(available_groups) == 1:
            group_id = available_groups[0]["id"]
        elif len(available_groups) > 1:
            raise HTTPException(status_code=400, detail="Hãy chọn nhóm dùng cho lượt chạy.")
    elif type(group_id) is not int or not any(group["id"] == group_id for group in available_groups):
        raise HTTPException(status_code=400, detail="Nhóm không hợp lệ.")
    if group_id is not None and not user["is_admin"] and task_id not in settings.OPEN_TASKS:
        with db.connect() as conn:
            permission = conn.execute(
                """SELECT can_use FROM member_task_perms
                   WHERE user_id = ? AND group_id = ? AND task_id = ?""",
                (user["id"], group_id, task_id),
            ).fetchone()
        if not permission or not permission["can_use"]:
            raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền dùng task này trong nhóm đã chọn.")
    if task.kind == "continuous" and group_id is None:
        raise HTTPException(status_code=400, detail="Task liên tục cần thuộc một nhóm.")
    if task_id in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71"):
        kind = "task71" if task_id.endswith("_71") else "task7"
        label = SCORING_KINDS[kind]["label"]
        if group_id is None:
            raise HTTPException(status_code=400, detail=f"{label} cần chọn nhóm có cấu hình chấm.")
        profiles = _group_scoring_profiles(group_id, kind)
        if not any(str(profile["id"]) == str(params.get("profile_id")) for profile in profiles):
            raise HTTPException(status_code=400, detail=f"Chọn cấu hình chấm {label} đang có trong kho của nhóm.")
    # Tham số kiểu "password" (vd mật khẩu .p12 riêng của 1.2): KHÔNG lưu vào CSDL / danh sách lượt,
    # chỉ đưa vào bí mật trong bộ nhớ của lượt (worker đọc bằng load_secret("param_<id>"))
    run_secrets = {}
    for param in task.params:
        if param.type == "password":
            value = params.pop(param.id, "") or ""
            if value:
                run_secrets[f"param_{param.id}"] = value
    try:
        run = run_manager.create_run(user, task, group_id, params, extra_secrets=run_secrets)
    except ContinuousRunConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return JSONResponse({"run": _run_json(run)}, status_code=202)


def _schedule_groups(user, task_id):
    """Nhóm xem được lịch: quản trị = mọi nhóm (nhóm mình là thành viên xếp trước, chọn sẵn); người dùng = nhóm được dùng task"""
    if user["is_admin"]:
        own = {group["id"] for group in permissions.user_groups(user["id"])}
        groups = [{"id": group["id"], "name": group["name"]} for group in permissions.list_groups()]
        return sorted(groups, key=lambda group: (group["id"] not in own, group["name"].casefold()))
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT g.id, g.name FROM groups g JOIN member_task_perms p ON p.group_id = g.id
               WHERE p.user_id = ? AND p.task_id = ? AND p.can_use = 1 ORDER BY g.name""",
            (user["id"], task_id),
        ).fetchall()
    return [dict(row) for row in rows]


def _schedule_target(request, user, task_id, group_id):
    task = _allowed_task(user, task_id)
    if not task.schedule:
        raise HTTPException(status_code=404, detail="Task này chưa hỗ trợ hẹn giờ.")
    if not any(group["id"] == group_id for group in _schedule_groups(user, task_id)):
        raise HTTPException(status_code=403, detail="Bạn không xem được lịch của nhóm này.")
    return task


def _schedule_run_as(saved, user) -> str:
    """Acc thật sự dùng khi lịch chạy: ô 'Chạy bằng', trống = người lưu lịch gần nhất (chưa lưu = người đang xem)"""
    if saved and saved.get("run_as_acc"):
        return saved["run_as_acc"]
    if saved and saved.get("updated_by"):
        with db.connect() as conn:
            row = conn.execute("SELECT acc FROM users WHERE id = ?", (saved["updated_by"],)).fetchone()
        if row:
            return row["acc"]
    return user["acc"]


def _schedule_payload(task, group_id, user):
    saved = scheduler_module.get_schedule(task.id, group_id)
    schedule = saved or scheduler_module.default_schedule(task, group_id)
    recent = []
    if saved:
        with db.connect() as conn:
            rows = conn.execute(
                """SELECT r.id, r.status, r.created_at, r.summary, r.error, r.waiting_prompt_id, u.acc AS user_acc
                   FROM runs r JOIN users u ON u.id = r.user_id
                   WHERE r.schedule_id = ? ORDER BY r.id DESC LIMIT 10""",
                (saved["id"],),
            ).fetchall()
        recent = [{**dict(row), "created_vn": _vietnam_datetime_text(row["created_at"])} for row in rows]
    labels = task.schedule.fixed_labels or {}
    fixed = [scheduler_module.param_label(task, key, labels[key] if key in labels else
                                          {"yesterday": "hôm qua", "yesterday_skip_hol": "hôm qua (sau lễ: bù ngày trước lễ)", "today": "hôm nay", "last_saturday": "Thứ 7 vừa rồi",
                                           "last_month": "tháng trước"}.get(value, value))
             for key, value in task.schedule.fixed_params.items() if not (key in labels and labels[key] is None)]
    return {
        "schedule": schedule,
        "saved": bool(saved),
        "can_edit": bool(user["is_admin"]),
        "next_run": scheduler_module.next_run_text(schedule, task) if saved else "Chưa lưu lịch",
        "task": {
            "id": task.id, "name": task.name, "kind": task.kind, "note": task.schedule.note, "fixed": fixed,
            "end_time_help": task.schedule.end_time_help, "default_end": task.schedule.default_stop_time,
            "params": [
                {"id": p.id, "label": p.label, "type": p.type, "default": p.default, "help": p.help,
                 "options": list(p.options)}
                for p in scheduler_module.editable_params(task)
            ],
        },
        "recent_runs": recent,
        "today": duty_view.schedule_today(task, saved),
        "run_as_effective": _schedule_run_as(saved, user),
        "weekdays": list(scheduler_module.WEEKDAY_LABELS),
    }


def _vietnam_datetime_text(value):
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value or "")
    if moment.tzinfo:
        moment = moment.astimezone(timezone(timedelta(hours=7)))
    return moment.strftime("%d/%m/%Y %H:%M")


# ==================== ⚙ Cấu hình chung của nhóm ====================
def _common_used(task_id):
    return any(tid == task_id for item in common_config.ITEMS for tid, _ in item["used_by"])


def _common_groups(user):
    """Nhóm xem được Cấu hình chung (quản trị: mọi nhóm; người dùng: nhóm mình là thành viên).
    CHỈ QUẢN TRỊ được sửa – người khác xem để biết đang cấu hình thế nào (anh HuyLV chốt 23/10)."""
    if user["is_admin"]:
        own = {group["id"] for group in permissions.user_groups(user["id"])}
        groups = [{"id": g["id"], "name": g["name"], "can_edit": True} for g in permissions.list_groups()]
        return sorted(groups, key=lambda g: (g["id"] not in own, g["name"].casefold()))
    return [{"id": g["id"], "name": g["name"], "can_edit": False} for g in permissions.user_groups(user["id"])]


def _common_access(user, group_id, edit=False):
    group = next((g for g in _common_groups(user) if g["id"] == group_id), None)
    if not group:
        raise HTTPException(status_code=403, detail="Bạn không thuộc nhóm này.")
    if edit and not group["can_edit"]:
        raise HTTPException(status_code=403, detail="Bạn chưa có quyền sửa cấu hình của nhóm này.")
    return group


def _common_links(group_id):
    """Tab Liên kết & trạng thái: các task tự chạy / tự gọi nhau + dữ liệu ghi cho nhau dùng (chỉ xem)"""
    catalog = task_catalog()
    schedules = [s for s in scheduler_module.list_schedules() if s["group_id"] == group_id]
    return {
        "schedules": [{"task": s["task_name"], "task_id": s["task_id"], "enabled": s["enabled"],
                       "next_run": s["next_run"], "last_note": s.get("last_note", "")} for s in schedules],
        "flows": [
            {"from": catalog["bao_cao_ngay"].name, "from_id": "bao_cao_ngay", "to": catalog["kiem_tra_tldu"].name, "to_id": "kiem_tra_tldu",
             "when": "tỷ lệ đáp ứng ngày báo cáo < ngưỡng (tab Ngày lễ & mục tiêu)", "kind": "↪ tự gọi"},
            {"from": catalog["thong_ke_thu7"].name, "from_id": "thong_ke_thu7", "to": catalog["kiem_tra_tldu"].name, "to_id": "kiem_tra_tldu",
             "when": "tỷ lệ cả ngày Thứ 7 < ngưỡng", "kind": "↪ tự gọi"},
            {"from": catalog["chuyen_viec_59"].name, "from_id": "chuyen_viec_59", "to": catalog["bao_cao_ngay"].name, "to_id": "bao_cao_ngay",
             "when": "buổi tối mở nhận việc 59 cho acc nguồn → sáng hôm sau ngắt các acc ngắt buổi sáng về 0% + chia hồ sơ cho acc CA NGÀY",
             "kind": "bàn giao"},
            {"from": catalog["xep_lich"].name, "from_id": "xep_lich", "to": catalog["thong_ke_thu7"].name, "to_id": "thong_ke_thu7",
             "when": "lịch Thứ 7 đã chốt → cột NV Nghe / NV Gọi", "kind": "dữ liệu"},
            {"from": catalog["xep_lich"].name, "from_id": "xep_lich", "to": catalog["cau_hinh_truc"].name, "to_id": "cau_hinh_truc",
             "when": "lịch Thứ 7 / CN đã chốt (phân việc Nghe) → cấu hình SML nghe 6801 / 6803, ca Chiều CCS, mở Work 59",
             "kind": "dữ liệu"},
            {"from": catalog["cau_hinh_truc"].name, "from_id": "cau_hinh_truc", "to": catalog["bao_cao_ngay"].name, "to_id": "bao_cao_ngay",
             "when": "acc được mở Work 59 cuối tuần → sáng Thứ 2 ngắt 0% + chia hồ sơ cho acc ca ngày", "kind": "bàn giao"},
        ],
        "duty": _duty_state(group_id),
    }


def _duty_state(group_id):
    from datetime import date

    from web.tasks.cau_hinh_truc import load_state

    state = load_state(group_id)
    plan = (state.get("plan") or {}).get(date.today().isoformat()) or {}
    return {"pending": state.get("pending_restore"), "w59_opened": state.get("w59_opened"),
            "today": plan.get("events") or [], "made_at": plan.get("made_at", ""), "dry_run": plan.get("dry_run"),
            "changes": [c for c in state.get("watch_changes") or [] if c.get("day") == date.today().isoformat()]}


@app.get("/common-config")
def common_config_page(request: Request):
    """Trang ⚙ Cấu hình chung đã bỏ (26/10/2026): mỗi mục nằm trong tab Cấu hình của các task dùng nó.
    Link cũ (?tab=pbx...) -> mở tab Cấu hình của 1 task dùng mục đó"""
    _require_login(request)
    target = {"pbx": "cau_hinh_truc", "work59": "bao_cao_ngay", "cert": "gia_han_cert", "le": "kiem_tra_tldu",
              "links": "cau_hinh_truc"}.get(request.query_params.get("tab", ""), "kiem_tra_tldu")
    tab = "today" if request.query_params.get("tab") == "links" else "config"
    group = request.query_params.get("group_id", "")
    return RedirectResponse(f"/tasks/{target}?tab={tab}" + (f"&group_id={group}" if group.isdigit() else ""), status_code=303)


def _common_task_access(user, group_id, task_id, edit=False) -> dict:
    """Phần dùng chung trong tab Cấu hình của 1 task: xem = được dùng task trong nhóm; sửa = quyền Sửa cấu hình task đó"""
    if task_id not in task_catalog() or not common_config.task_items(task_id):
        raise HTTPException(status_code=404, detail="Task này không dùng mục dùng chung nào.")
    group, can_edit = _task_group_access(user, group_id, task_id, edit=edit)
    return {**group, "can_edit": can_edit}


@app.get("/api/common-config/{group_id}")
def api_common_config(request: Request, group_id: int, task_id: str = ""):
    user = _require_api_user(request)
    group = _common_task_access(user, group_id, task_id) if task_id else _common_access(user, group_id)
    data = common_config.load(group_id)
    if not data["staff_saved"]:
        data["staff_draft"] = common_config.draft_from_legacy(group_id)
    return {"values": data, "items": common_config.items_for_ui(),
            "staff_meta": {"depts": common_config.DEPTS, "statuses": common_config.STATUSES,
                           "groups": common_config.WORK_GROUPS, "queues": common_config.QUEUES},
            "tabs": [{"id": t, "label": label, "help": help_text}
                     for t, label, help_text in (common_config.task_tabs(task_id) if task_id else common_config.TABS)],
            "can_edit": group["can_edit"], "group": group}


@app.post("/api/common-config/{group_id}/pbx-snapshot")
async def api_common_pbx_snapshot(request: Request, group_id: int, task_id: str = ""):
    """Nút 'Lấy từ tổng đài hiện tại': tạo lượt Tự động cấu hình trực (action snapshot) bằng tài khoản người bấm"""
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    if task_id:
        _common_task_access(user, group_id, task_id, edit=True)
    else:
        _common_access(user, group_id, edit=True)
    task = task_catalog()["cau_hinh_truc"]
    try:
        run = run_manager.create_run(user, task, group_id, {"action": "Lấy cấu hình hiện tại của tổng đài", "day": "today",
                                                              "session": "Sáng", "shift": "", "dry_run": True})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({"run": _run_json(run)}, status_code=202)


@app.get("/api/common-config/{group_id}/pbx-snapshot")
def api_common_pbx_snapshot_read(request: Request, group_id: int, task_id: str = ""):
    user = _require_api_user(request)
    if task_id:
        _common_task_access(user, group_id, task_id)
    else:
        _common_access(user, group_id)
    from web.tasks.cau_hinh_truc import SNAPSHOT_FILE, state_dir

    try:
        return json.loads((state_dir(group_id) / SNAPSHOT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Chưa có kết quả lấy cấu hình – bấm 'Lấy từ tổng đài hiện tại' trước.") from exc


@app.put("/api/common-config/{group_id}")
async def api_common_config_save(request: Request, group_id: int, task_id: str = ""):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    if task_id:
        _common_task_access(user, group_id, task_id, edit=True)
    else:
        _common_access(user, group_id, edit=True)
    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu không phải JSON hợp lệ.") from exc
    try:
        data, changed = common_config.save(group_id, payload, user, task_id=task_id or None)
    except common_config.CommonConfigError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return {"values": data, "notice": ("Đã lưu phần dùng chung – các task cùng dùng lấy giá trị mới từ lượt chạy sau."
                                       if changed else "Không có gì thay đổi."),
            "changed": changed}


@app.get("/api/schedules")
def api_schedules(request: Request):
    user = _require_api_user(request)
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Chỉ quản trị xem danh sách mọi lịch hẹn giờ.")
    return {"schedules": scheduler_module.list_schedules()}


@app.get("/api/schedules/{task_id}")
def api_schedule(request: Request, task_id: str, group_id: int):
    user = _require_api_user(request)
    task = _schedule_target(request, user, task_id, group_id)
    return _schedule_payload(task, group_id, user)


@app.put("/api/schedules/{task_id}")
async def api_schedule_save(request: Request, task_id: str, group_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Chỉ quản trị được tạo / sửa lịch hẹn giờ.")
    task = _schedule_target(request, user, task_id, group_id)
    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu lịch không phải JSON hợp lệ.") from exc
    try:
        _, changes = scheduler_module.save_schedule(task, group_id, payload, user)
    except scheduler_module.ScheduleError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    data = _schedule_payload(task, group_id, user)
    data["notice"] = "Đã lưu lịch hẹn giờ." + (f" Thay đổi: {'; '.join(changes)}." if changes else "")
    warning = _schedule_config_warning(task, group_id, user, data["schedule"])
    if warning:
        data["notice"] += f" ⚠ {warning}"
        data["warning"] = warning
    return data


def _schedule_config_warning(task, group_id, user, schedule):
    """Cảnh báo sớm lúc lưu lịch: nhóm chưa có cấu hình mà lượt chạy chắc chắn cần (khỏi đợi tới giờ mới lỗi)"""
    if task.id == "bao_cao_ngay" and schedule["params"].get("handover"):
        config = config_store.get_effective_config(user["id"], group_id, task.id)["config"]
        if not config.get("daily_night_accs") or not config.get("daily_day_accs"):
            return ("Nhóm này chưa chọn acc ngắt buổi sáng / acc ca ngày ở tab Cấu hình → Work 59 – lượt chạy sẽ lỗi. "
                    "Chọn đúng nhóm, nhờ quản trị chọn acc, hoặc tắt 'Bàn giao Work 59'.")
    return ""


@app.post("/api/schedules/{task_id}/run-now")
async def api_schedule_run_now(request: Request, task_id: str, group_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Chỉ quản trị được bấm Chạy ngay 1 lượt.")
    task = _schedule_target(request, user, task_id, group_id)
    schedule = scheduler_module.get_schedule(task_id, group_id)
    if not schedule:
        raise HTTPException(status_code=400, detail="Bấm Lưu lịch trước rồi mới chạy ngay được.")
    run = scheduler.fire(task, schedule, reason="bấm Chạy ngay 1 lượt", manual_by=user["acc"])
    if not run:
        latest = scheduler_module.get_schedule(task_id, group_id)
        raise HTTPException(status_code=400, detail=latest.get("last_note") or "Không tạo được lượt.")
    db.audit(user["id"], "schedule_run_now", task_id, f"Lượt #{run['id']}")
    return JSONResponse({"run": _run_json(run), "notice": f"Đã tạo lượt #{run['id']} theo lịch."}, status_code=202)


@app.get("/api/duty/groups/{group_id}/today")
def api_duty_today(request: Request, group_id: int):
    """Tab 📅 Hôm nay & sắp tới (Tự động cấu hình trực): các mốc hôm nay + trạng thái / kết quả, 7 ngày tới"""
    user = _require_api_user(request)
    _task_group_access(user, group_id, "cau_hinh_truc")
    data = duty_view.today_view(user, group_id)
    data["links"] = [f for f in _common_links(group_id)["flows"] if "cau_hinh_truc" in (f["from_id"], f["to_id"])]
    return data


@app.post("/api/duty/groups/{group_id}/run-event")
async def api_duty_run_event(request: Request, group_id: int):
    """Bấm '▶ Chạy ngay' 1 mốc hôm nay: tạo lượt như bộ hẹn giờ (tài khoản của lịch), tới giờ không chạy lại"""
    from datetime import date

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Chỉ quản trị được chạy ngay 1 mốc.")
    payload = await _roster_payload(request)
    task = task_catalog()["cau_hinh_truc"]
    schedule = scheduler_module.get_schedule(task.id, group_id)
    if not schedule:
        raise HTTPException(status_code=400, detail="Chưa lưu lịch ⏰ Hẹn giờ của task này cho nhóm.")
    today = date.today()
    event = duty_view.find_event(group_id, today, str(payload.get("event_id") or ""))
    if not event:
        raise HTTPException(status_code=404, detail="Không còn mốc này trong kế hoạch hôm nay – tải lại trang.")
    run = scheduler.fire(task, schedule, reason=f"bấm Chạy ngay mốc {event['time']} – {event.get('label', '')}",
                         manual_by=user["acc"], params_override=event.get("params") or {}, event=True)
    if not run:
        latest = scheduler_module.get_schedule(task.id, group_id)
        raise HTTPException(status_code=400, detail=latest.get("last_note") or "Không tạo được lượt.")
    duty_view.mark_fired(schedule, today, event["id"], run["id"], user["acc"])
    db.audit(user["id"], "duty_run_event", task.id, f"Mốc {event['id']} -> lượt #{run['id']}")
    return JSONResponse({"run": _run_json(run), "notice": f"Đã tạo lượt #{run['id']} cho mốc {event['time']}."},
                        status_code=202)


@app.get("/api/tasks/{task_id}/profiles")
def api_task_profiles(request: Request, task_id: str, group_id: int):
    user = _require_api_user(request)
    _allowed_task(user, task_id)
    if task_id not in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71"):
        raise HTTPException(status_code=404, detail="Task này không có danh sách cấu hình chấm.")
    if user["is_admin"]:
        groups = permissions.list_groups()
    else:
        groups = permissions.user_groups(user["id"])
    if not any(group["id"] == group_id for group in groups):
        raise HTTPException(status_code=403, detail="Bạn không thuộc nhóm đã chọn.")
    with db.connect() as conn:
        permission = conn.execute(
            "SELECT can_use FROM member_task_perms WHERE user_id = ? AND group_id = ? AND task_id = ?",
            (user["id"], group_id, task_id),
        ).fetchone()
    if not user["is_admin"] and (not permission or not permission["can_use"]):
        raise HTTPException(status_code=403, detail="Nhóm chưa được cấp quyền dùng task này.")
    profiles = _group_scoring_profiles(group_id, "task71" if task_id.endswith("_71") else "task7")
    return {
        "profiles": [{"id": str(profile["id"]), "name": str(profile.get("ten") or profile["id"])} for profile in profiles],
        "active_id": config_store._entry("group", str(group_id), task_id)["data"].get("cau_hinh_cham_active_id", ""),
    }


@app.get("/api/task7/groups/{group_id}/profiles")
def api_task7_profiles(request: Request, group_id: int, scoring: str = "task7"):
    user = _require_api_user(request)
    spec = _scoring(scoring)
    group = _task7_group_access(user, group_id, kind=scoring)
    entry, profiles = _task7_group_profiles(group_id, scoring)
    with db.connect() as conn:
        metadata = conn.execute(
            """SELECT u.acc, e.updated_at FROM config_entries e
               LEFT JOIN users u ON u.id = e.updated_by
               WHERE e.scope = 'group' AND e.scope_id = ? AND e.task_id = ?""",
            (str(group_id), spec["task_id"]),
        ).fetchone()
        can_edit = bool(user["is_admin"])
        if not user["is_admin"]:
            permission = conn.execute(
                """SELECT can_edit_config FROM member_task_perms
                   WHERE user_id = ? AND group_id = ? AND task_id = ?""",
                (user["id"], group_id, spec["task_id"]),
            ).fetchone()
            can_edit = bool(permission and permission["can_edit_config"])
    editor = metadata["acc"] if metadata else ""
    active_id = str(entry["data"].get("cau_hinh_cham_active_id") or "")
    return {
        "group": group,
        "active_id": active_id,
        "can_edit": can_edit,
        "profiles": [
            {
                **profile,
                "enabled_columns": sum(bool(col.get("bat", True)) for col in profile.get("cot", [])),
                "staff_count": len(profile.get("nhan_vien", [])),
                "last_editor": profile.get("sua_boi") or editor,
                "updated_at": profile.get("sua_luc") or (metadata["updated_at"] if metadata else entry.get("updated_at", "")),
                "is_default": str(profile.get("id")) == active_id,
            }
            for profile in profiles
        ],
    }


@app.post("/api/task7/groups/{group_id}/profiles")
async def api_task7_profile_action(request: Request, group_id: int, scoring: str = "task7"):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    kind = scoring
    label = _scoring(kind)["label"]
    _task7_group_access(user, group_id, edit=True, kind=kind)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu hồ sơ không phải JSON hợp lệ.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Thao tác hồ sơ không hợp lệ.")
    action = payload.get("action")
    entry, profiles = _task7_group_profiles(group_id, kind)
    active_id = str(entry["data"].get("cau_hinh_cham_active_id") or "")
    import cau_hinh_cham as scoring

    if action == "default":
        profile_id = str(payload.get("profile_id") or "")
        if profile_id not in {str(item.get("id")) for item in profiles}:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy hồ sơ {label} trong nhóm.")
        _task7_store_profiles(group_id, user["id"], profiles, profile_id, f"Đổi cấu hình mặc định {label}", kind)
        return {"notice": "Đã đặt hồ sơ làm mặc định của nhóm."}

    if action in {"create", "clone", "import"}:
        if action == "create":
            profile = scoring.default_htkt_profile()
        elif action == "clone":
            source = next((item for item in profiles if str(item.get("id")) == str(payload.get("profile_id"))), None)
            if not source:
                raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ cần nhân bản.")
            profile = copy.deepcopy(source)
            profile["ten"] = f"{profile.get('ten', 'Cấu hình')} (Bản sao)"
        else:
            profile = payload.get("profile")
            if not isinstance(profile, dict) or not isinstance(profile.get("cot"), list):
                raise HTTPException(status_code=400, detail="JSON nhập vào không phải hồ sơ cấu hình chấm.")
            profile = scoring.normalize(profile)
        if action in {"create", "clone"}:
            names = {str(item.get("ten") or "").strip().casefold() for item in profiles}
            original = profile["ten"]
            suffix = 2
            while profile["ten"].strip().casefold() in names:
                profile["ten"] = f"{original} ({suffix})"
                suffix += 1
        else:
            names = {str(item.get("ten") or "").strip().casefold() for item in profiles}
            if profile["ten"].strip().casefold() in names:
                raise HTTPException(status_code=409, detail=f"Tên cấu hình “{profile['ten']}” đã có trong nhóm.")
        profile["id"] = _task7_profile_id(profile["ten"], profiles, group_id, kind)
        profile["task"] = kind
        profile["phien_ban"] = 1
        errors = scoring.validate(profile, [item["ten"] for item in profiles])
        if errors:
            raise HTTPException(status_code=400, detail={"message": "Cấu hình chưa hợp lệ.", "errors": errors})
        profile["sua_luc"] = datetime.now(timezone.utc).isoformat()
        profile["sua_boi"] = user["acc"]
        profiles.append(profile)
        new_active = profile["id"] if not active_id else active_id
        note = {"create": f"Tạo cấu hình {label}", "clone": f"Nhân bản cấu hình {label}", "import": f"Nhập JSON {label}"}[action]
        _task7_record_profile_version(group_id, profile, user["id"], note)
        _task7_store_profiles(group_id, user["id"], profiles, new_active, note, kind)
        return {"profile": profile, "notice": f"Đã {note[0].lower() + note[1:]} “{profile['ten']}”."}

    profile_id = str(payload.get("profile_id") or "")
    current = next((item for item in profiles if str(item.get("id")) == profile_id), None)
    if not current:
        raise HTTPException(status_code=404, detail=f"Không tìm thấy hồ sơ {label} trong nhóm.")
    if action == "delete":
        if profile_id == active_id:
            raise HTTPException(status_code=409, detail="Không thể xóa cấu hình mặc định của nhóm.")
        profiles.remove(current)
        with db.connect() as conn:
            conn.execute(
                "DELETE FROM scoring_profile_versions WHERE group_id = ? AND profile_id = ?",
                (group_id, profile_id),
            )
        _task7_store_profiles(group_id, user["id"], profiles, active_id, f"Xóa cấu hình {label}", kind)
        return {"notice": f"Đã xóa cấu hình “{current.get('ten', '')}”."}
    if action == "rename":
        candidate = copy.deepcopy(current)
        candidate["ten"] = str(payload.get("name") or "").strip()
        if not candidate["ten"]:
            raise HTTPException(status_code=400, detail="Tên cấu hình không được để trống.")
        updated, note = _task7_save_profile(group_id, user["id"], profiles, current, candidate, "Đổi tên", kind)
        return {"profile": updated, "notice": f"Đã đổi tên cấu hình. Phiên bản {updated['phien_ban']}."}
    raise HTTPException(status_code=400, detail="Thao tác hồ sơ không được hỗ trợ.")


@app.get("/api/task7/groups/{group_id}/profiles/{profile_id}/export")
def api_task7_profile_export(request: Request, group_id: int, profile_id: str, scoring: str = "task7"):
    user = _require_api_user(request)
    _task7_group_access(user, group_id, kind=scoring)
    _entry, profiles = _task7_group_profiles(group_id, scoring)
    profile = next((item for item in profiles if str(item.get("id")) == profile_id), None)
    if not profile:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ Task 7.")
    import cau_hinh_cham as scoring

    exported = scoring.normalize(profile)
    exported["nhan_vien"] = []
    return JSONResponse(exported, headers={"Content-Disposition": f'attachment; filename="{profile_id}.cauhinh.json"'})


@app.put("/api/task7/groups/{group_id}/profiles/{profile_id}")
async def api_task7_profile_save(request: Request, group_id: int, profile_id: str, scoring: str = "task7"):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task7_group_access(user, group_id, edit=True, kind=scoring)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu hồ sơ không phải JSON hợp lệ.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("profile"), dict):
        raise HTTPException(status_code=400, detail="Thiếu dữ liệu hồ sơ.")
    _entry, profiles = _task7_group_profiles(group_id, scoring)
    current = next((item for item in profiles if str(item.get("id")) == profile_id), None)
    if not current:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ cấu hình chấm.")
    updated, note = _task7_save_profile(
        group_id, user["id"], profiles, current, payload["profile"], kind=scoring
    )
    return {"profile": updated, "notice": f"Đã lưu phiên bản {updated['phien_ban']}. {note}"}


@app.get("/api/task7/groups/{group_id}/profiles/{profile_id}/versions")
def api_task7_profile_versions(request: Request, group_id: int, profile_id: str, scoring: str = "task7"):
    user = _require_api_user(request)
    _task7_group_access(user, group_id, kind=scoring)
    _entry, profiles = _task7_group_profiles(group_id, scoring)
    if not any(str(item.get("id")) == profile_id for item in profiles):
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ Task 7.")
    versions = _task7_profile_versions(group_id, profile_id)
    return {"versions": [{key: item[key] for key in ("phien_ban", "luu_luc", "ghi_chu", "changed_by")} for item in versions]}


@app.get("/api/task7/groups/{group_id}/profiles/{profile_id}/versions/{version}")
def api_task7_profile_version(request: Request, group_id: int, profile_id: str, version: int, scoring: str = "task7"):
    user = _require_api_user(request)
    _task7_group_access(user, group_id, kind=scoring)
    with db.connect() as conn:
        row = conn.execute(
            """SELECT config_json FROM scoring_profile_versions
               WHERE group_id = ? AND profile_id = ? AND version = ?""",
            (group_id, profile_id, version),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên bản cấu hình.")
    return {"profile": json.loads(row["config_json"])}


@app.get("/api/task7/groups/{group_id}/profiles/{profile_id}/compare")
def api_task7_profile_compare(request: Request, group_id: int, profile_id: str, first: int, second: int, scoring: str = "task7"):
    user = _require_api_user(request)
    _task7_group_access(user, group_id, kind=scoring)
    versions = {
        item["phien_ban"]: json.loads(item["config_json"])
        for item in _task7_profile_versions(group_id, profile_id)
    }
    if first not in versions or second not in versions:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên bản cần so sánh.")
    import cau_hinh_cham as scoring

    return {"columns": scoring.compare_columns(versions[first], versions[second]),
            "summary": scoring.diff_summary(versions[first], versions[second])}


@app.post("/api/task7/groups/{group_id}/profiles/{profile_id}/versions/{version}/restore")
async def api_task7_profile_restore(request: Request, group_id: int, profile_id: str, version: int, scoring: str = "task7"):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task7_group_access(user, group_id, edit=True, kind=scoring)
    with db.connect() as conn:
        row = conn.execute(
            """SELECT config_json FROM scoring_profile_versions
               WHERE group_id = ? AND profile_id = ? AND version = ?""",
            (group_id, profile_id, version),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên bản cấu hình.")
    entry, profiles = _task7_group_profiles(group_id, scoring)
    current = next((item for item in profiles if str(item.get("id")) == profile_id), None)
    if not current:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ cấu hình chấm.")
    old = json.loads(row["config_json"])
    restored = copy.deepcopy(old)
    restored["nhan_vien"] = current.get("nhan_vien", [])
    restored["nguon"] = current.get("nguon", {})
    updated, note = _task7_save_profile(
        group_id, user["id"], profiles, current, restored, f"Khôi phục từ v{version}", scoring
    )
    return {"profile": updated, "notice": f"Đã khôi phục thành phiên bản {updated['phien_ban']}. {note}"}


@app.post("/api/task7/groups/{group_id}/profiles/{profile_id}/preview")
async def api_task7_profile_preview(request: Request, group_id: int, profile_id: str, scoring: str = "task7"):
    user = _require_api_user(request)
    _task7_group_access(user, group_id, kind=scoring)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu xem trước không hợp lệ.") from exc
    if not isinstance(payload, dict) or not isinstance(payload.get("profile"), dict):
        raise HTTPException(status_code=400, detail="Thiếu cấu hình cần xem trước.")
    import cau_hinh_cham as scoring

    kind = request.query_params.get("scoring", "task7")
    _scoring(kind)
    profile = scoring.normalize(payload["profile"])
    profile["id"] = profile_id
    profile["task"] = kind
    try:
        return {
            "prompt": scoring.build_prompt(profile, kind),
            "schema": scoring.build_schema(profile, kind),
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Không tạo được prompt từ cấu hình: {exc}") from exc


def _task_group_access(user, group_id, task_id, edit=False):
    """Quyền xem / sửa cấu hình NHÓM của 1 task (quản trị: mọi nhóm; người khác: thành viên nhóm có quyền Dùng / Sửa cấu hình)."""
    with db.connect() as conn:
        group = conn.execute("SELECT id, name FROM groups WHERE id = ?", (group_id,)).fetchone()
        if not group:
            raise HTTPException(status_code=404, detail="Không tìm thấy nhóm.")
        if user["is_admin"]:
            return dict(group), True
        permission = conn.execute(
            """SELECT p.can_use, p.can_edit_config FROM member_task_perms p
               WHERE p.user_id = ? AND p.group_id = ? AND p.task_id = ?""",
            (user["id"], group_id, task_id),
        ).fetchone()
    if not permission or not permission["can_use"]:
        raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền dùng task này trong nhóm.")
    can_edit = bool(permission["can_edit_config"])
    if edit and not can_edit:
        raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền sửa cấu hình nhóm của task này.")
    return dict(group), can_edit


# ==================== Xếp lịch trực Phòng 1 (giống cửa sổ xếp lịch của tool desktop) ====================
def _roster_base(value):
    try:
        day = datetime.strptime(str(value or ""), "%Y-%m-%d").date()
    except ValueError:
        day = datetime.now().date()
    return day - timedelta(days=day.weekday())


async def _roster_payload(request):
    try:
        payload = await request.json()
    except (json.JSONDecodeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu không phải JSON hợp lệ.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Dữ liệu không hợp lệ.")
    return payload


def _roster_checks(cfg, cells):
    """Ô đỏ (trùng ca không được phép / acc lạ) + ô vàng (acc không có trong danh sách của ca) – giống _validate_cells desktop"""
    import task_xep_lich as xl

    known = {s["acc"].lower() for s in cfg["staff"]} | {x["acc"].lower() for x in cfg["leads"]}
    shifts = {s["id"]: s for s in cfg["shifts"]}
    conflicts = [{"acc": acc, "date": d_iso, "a": a, "b": b} for acc, d_iso, a, b in xl.find_conflicts(cfg, cells)]
    unknown, offlist = [], []
    for (d_iso, sid), accs in cells.items():
        shift = shifts.get(sid)
        listed = {a.lower() for a in (shift or {}).get("staff", [])}
        for acc in accs:
            key = f"{d_iso}|{sid}"
            if acc.lower() not in known:
                unknown.append({"cell": key, "acc": acc})
            elif shift and listed and acc.lower() not in listed:
                offlist.append({"cell": key, "acc": acc})
    return {"conflicts": conflicts, "unknown": unknown, "offlist": offlist}


def _roster_draft_and_work(payload, base):
    from web import roster

    draft = roster.draft_from_json(payload.get("draft"), base)
    return draft, roster.work_from_json(payload.get("work"))


@app.get("/api/roster/groups/{group_id}/state")
def api_roster_state(request: Request, group_id: int, base: str = ""):
    """Toàn bộ dữ liệu cho bảng xếp lịch của 1 tuần: cấu hình, nhóm Thứ 7, nghỉ phép, đổi lịch, lịch đã chốt"""
    import task_kiem_tra_tldu as tl
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    _group, can_edit = _task_group_access(user, group_id, roster.TASK_ID)
    monday = _roster_base(base)
    with roster.runtime(user["id"], group_id, "Cập nhật danh sách ca từ CCS"):
        fetched = roster.apply_fetched_options()
        cfg = xl.load_cfg()
        swaps = xl.load_swaps()
        dates = xl.plan_dates(monday)
        group, swap_notes = xl.sat_group(cfg, swaps, dates["sat"])
        lead, lead_note = xl.sat_lead(cfg, swaps, dates["sat"])
        finalized = xl.load_finalized(cfg, monday, swaps)
        holidays = tl.load_holidays()
        hol_days = [d.isoformat() for d in dates["all"] if tl.is_holiday(d, holidays)]
        state = {
            "can_edit": can_edit,
            "base": monday.isoformat(),
            "weeks": roster.week_options(),
            "latest_finalized": roster.latest_finalized(),
            "dates": roster.dates_to_json(dates),
            "day_labels": {d.isoformat(): xl.fmt_day(d) for d in dates["all"]},
            "holiday_dates": hol_days,
            "cfg": cfg,
            "labels": {"groups": xl.GROUPS, "days": xl.DAY_KINDS, "kinds": xl.KINDS, "parity": xl.PARITY_LABEL},
            "sat_am_id": xl.SAT_AM_ID,
            "info": {"parity": xl.parity_of(dates["sat"], cfg), "lead": lead, "lead_note": lead_note,
                     "group": [a for a in group if a.lower() not in {x["acc"].lower() for x in cfg["leads"]}],
                     "swap_notes": swap_notes, "week_key": xl.week_key(dates["sat"])},
            "leave": xl.load_leave(),
            "swaps": swaps,
            "finalized": None,
            "hours_mismatch": xl.hours_mismatch(cfg),
            "fetched_options": fetched,
            "staff_from_common": common_config.load(group_id)["staff_saved"],
        }
        if finalized:
            draft, work, at = finalized
            state["finalized"] = {"draft": roster.draft_to_json(draft), "work": roster.work_to_json(work), "at": at}
    history = roster.load_history(group_id)
    state["history"] = ({k: history.get(k) for k in ("base", "weeks", "at", "by")} | {"days": len(history["history"])}
                        if history else None)
    suggest = roster.load_json_file(group_id, roster.SUGGEST_FILE)
    state["suggest"] = suggest if suggest and suggest.get("sat") == state["dates"]["sat"] else None
    return state


@app.put("/api/roster/groups/{group_id}/cfg")
async def api_roster_save_cfg(request: Request, group_id: int):
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID, edit=True)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        raw = payload.get("cfg")
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="Cấu hình không hợp lệ.")
        accs = [str(s.get("acc", "")).strip().lower() for s in raw.get("staff") or [] if isinstance(s, dict)]
        dup = sorted({a for a in accs if a and accs.count(a) > 1})
        if dup:
            raise HTTPException(status_code=400, detail="Trùng acc trong danh sách NV: " + ", ".join(dup))
        with roster.runtime(user["id"], group_id, "Sửa cấu hình xếp lịch"):
            xl.save_cfg(raw)
            cfg = xl.load_cfg()
            mismatch = xl.hours_mismatch(cfg)
        return {"cfg": cfg, "hours_mismatch": mismatch, "notice": "Đã lưu cấu hình xếp lịch của nhóm."}

    return await asyncio.to_thread(_work)


@app.put("/api/roster/groups/{group_id}/leave")
async def api_roster_save_leave(request: Request, group_id: int):
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        raw = payload.get("leave")
        if not isinstance(raw, dict):
            raise HTTPException(status_code=400, detail="Danh sách nghỉ phép không hợp lệ.")
        leave = {}
        for d_iso, accs in raw.items():
            try:
                datetime.strptime(str(d_iso), "%Y-%m-%d")
            except ValueError:
                continue
            clean = sorted({str(a).strip() for a in (accs or []) if str(a).strip()}, key=str.lower)
            if clean:
                leave[str(d_iso)] = clean
        with roster.runtime(user["id"], group_id, "Khai báo nghỉ phép"):
            xl.save_leave(leave)
            saved = xl.load_leave()
        return {"leave": saved}

    return await asyncio.to_thread(_work)


@app.put("/api/roster/groups/{group_id}/swaps")
async def api_roster_save_swaps(request: Request, group_id: int):
    """Đổi lịch Thứ 7 của 1 tuần: [{kind: staff|lead, off: acc đến lượt nghỉ, on: acc tuần kia làm thay}]"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        week = str(payload.get("week") or "")
        if not re.fullmatch(r"\d{4}-W\d{2}", week):
            raise HTTPException(status_code=400, detail="Tuần không hợp lệ.")
        with roster.runtime(user["id"], group_id, "Khai báo đổi lịch Thứ 7"):
            cfg = xl.load_cfg()
            sat = xl.sat_of_week(week)
            lines = []
            for item in payload.get("swaps") or []:
                if not isinstance(item, dict):
                    continue
                prefix = "PT: " if item.get("kind") == "lead" else ""
                lines.append(f"{prefix}{str(item.get('off') or '').strip()} > {str(item.get('on') or '').strip()}")
            swaps, errors = xl.parse_swaps("\n".join(lines), cfg, sat)
            if errors:
                raise HTTPException(status_code=400, detail={"message": "Đổi lịch chưa hợp lệ.", "errors": errors})
            xl.save_week_swaps(week, swaps)
            saved = xl.load_swaps()
        return {"swaps": saved}

    return await asyncio.to_thread(_work)


@app.post("/api/roster/groups/{group_id}/schedule")
async def api_roster_schedule(request: Request, group_id: int):
    """🎲 Xếp tự động (giống do_schedule desktop) – dùng lịch CCS đã đọc (nếu có) để cân đối"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        monday = _roster_base(payload.get("base"))
        counts = {}
        for sid, value in (payload.get("counts") or {}).items():
            try:
                counts[str(sid)] = max(0, min(50, int(value)))
            except (TypeError, ValueError):
                continue
        history_data = roster.load_history(group_id) if payload.get("use_history", True) else None
        history = history_data["history"] if history_data else None
        weeks = int(history_data.get("weeks") or 4) if history_data else 4
        with roster.runtime(user["id"], group_id):
            cfg = xl.load_cfg()
            dates = xl.plan_dates(monday)
            leave_raw = xl.load_leave()
            leave = {d.isoformat(): {a.lower() for a in leave_raw.get(d.isoformat(), [])} for d in dates["all"]}
            draft = xl.schedule(cfg, xl.load_swaps(), monday, leave, counts, history,
                                done=xl.load_done(), weeks=weeks, boost=bool(payload.get("boost")))
            # Đề xuất số người đã áp dụng: ca Thứ 7 đủ người có n người làm CHÍNH Chat / Mail {shift_id: {chat, mail}}
            main = {}
            for sid, want in (payload.get("main") or {}).items():
                if isinstance(want, dict):
                    main[str(sid)] = {g: max(0, int(want.get(g) or 0)) for g in ("chat", "mail")}
            work, extra_warn = xl.assign_extras(cfg, draft, draft["cells"], main=main or None)
            checks = _roster_checks(cfg, draft["cells"])
        notes = []
        if history_data is None:
            notes.append("Chưa đọc lịch CCS các tuần trước – xếp Chủ nhật từ đầu danh sách và chưa cân đối theo lịch cũ. "
                         "Bấm '📥 Đọc lịch CCS' rồi xếp lại để cân đối.")
        elif history_data.get("base") != monday.isoformat():
            notes.append(f"Lịch CCS đã đọc là của tuần {history_data.get('base')} (lúc {history_data.get('at')}) – "
                         "khác tuần đang xếp, nên đọc lại.")
        return {"draft": roster.draft_to_json(draft), "work": roster.work_to_json(work),
                "warnings": notes + draft["warnings"] + extra_warn, "checks": checks}

    return await asyncio.to_thread(_work)


@app.post("/api/roster/groups/{group_id}/check")
async def api_roster_check(request: Request, group_id: int):
    """Kiểm tra bản nháp sau khi sửa tay: trùng ca, acc lạ, người ngoài danh sách ca + NV Nghe / Gọi từng buổi Thứ 7"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        monday = _roster_base(payload.get("base"))
        draft, work = _roster_draft_and_work(payload, monday)
        with roster.runtime(user["id"], group_id):
            cfg = xl.load_cfg()
            checks = _roster_checks(cfg, draft["cells"])
            checks["sessions"] = xl.staff_by_session(cfg, draft["cells"], work, draft["dates"]["sat"].isoformat())
        return checks

    return await asyncio.to_thread(_work)


@app.post("/api/roster/groups/{group_id}/work")
async def api_roster_work(request: Request, group_id: int):
    """Phân việc T7 / CN: keep=true giữ việc đã sửa, chỉ chọn lại người kiêm Chat / Mail; keep=false lấy lại theo cấu hình"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        monday = _roster_base(payload.get("base"))
        draft, work = _roster_draft_and_work(payload, monday)
        with roster.runtime(user["id"], group_id):
            cfg = xl.load_cfg()
            keep = {k: {"primary": v["primary"], "extras": []} for k, v in work.items()} if payload.get("keep") else {}
            new_work, warnings = xl.assign_extras(cfg, draft, draft["cells"], keep=keep)
        return {"work": roster.work_to_json(new_work), "warnings": warnings}

    return await asyncio.to_thread(_work)


@app.post("/api/roster/groups/{group_id}/finalize")
async def api_roster_finalize(request: Request, group_id: int):
    """✔ Chốt lịch: lưu bản nháp + phân việc (để cân đối lần sau, task Số liệu Thứ 7 đếm NV Nghe / Gọi)"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        monday = _roster_base(payload.get("base"))
        draft, work = _roster_draft_and_work(payload, monday)
        if not any(draft["cells"].values()):
            raise HTTPException(status_code=400, detail="Bản nháp trống – xếp tự động hoặc điền tay trước khi chốt.")
        with roster.runtime(user["id"], group_id, f"Chốt lịch tuần {monday:%d/%m/%Y}"):
            cfg = xl.load_cfg()
            overlap = xl.roster_overlap(cfg, draft["cells"], hol=False)
            if overlap:         # chặn cứng, không có 'Vẫn chốt' (anh HuyLV 23/11)
                raise HTTPException(status_code=400, detail={"message": (
                    "Không chốt được: các ngày sau đã có trong Lịch trực Lễ đã chốt. Kiểm tra lại – nếu muốn xếp lịch thường "
                    "thì vào tab Lịch trực Lễ bấm 🗑 Bỏ chốt đợt lễ trước, hoặc bỏ người ở các ngày này khỏi bản nháp tuần."),
                    "errors": overlap})
            conflicts = xl.find_conflicts(cfg, draft["cells"])
            on_hol = xl.weekly_on_holidays(cfg, draft["cells"])
            if (conflicts or on_hol) and not payload.get("force"):
                raise HTTPException(status_code=409, detail={"message": " ".join(x for x in (
                    "Bản nháp còn người trùng ca." if conflicts else "",
                    "Bản nháp có người xếp vào ngày lễ (ngày lễ nên xếp ở tab Lịch trực Lễ)." if on_hol else "") if x),
                    "errors": [f"{acc} ngày {d_iso}: {a} + {b}" for acc, d_iso, a, b in conflicts] + on_hol})
            boost = {draft["dates"]["sat"].isoformat()} if draft["boost"] else set()
            xl.save_done(draft["cells"], work, boost_dates=boost)
            sessions = xl.staff_by_session(cfg, draft["cells"], work, draft["dates"]["sat"].isoformat())
            duty_lines = _duty_resync(user, group_id, cfg, draft, work)
            published = _publish_week(group_id, cfg, draft, work, monday)
        db.audit(user["id"], "roster_finalize", str(group_id), f"Chốt lịch tuần {monday:%d/%m/%Y}")
        notice = f"Đã chốt lịch tuần {monday:%d/%m/%Y}."
        if published:
            notice += f" Ảnh lịch đang cập nhật ở trang xem lịch cho NV: /lich-truc/{group_id}"
        if duty_lines:
            notice += " Tự động cấu hình trực đã cập nhật mốc: " + " · ".join(duty_lines)
        return {"notice": notice, "sessions": sessions}

    return await asyncio.to_thread(_work)


def _publish_later(group_id, key, kind, label, sort, end, images, parts=None):
    """Vẽ ảnh lịch đã chốt cho trang /lich-truc ở luồng riêng (Chrome mất vài giây – nút Chốt không phải chờ)"""
    import threading
    from web import roster

    def _go():
        try:
            roster.publish_images(group_id, key, kind, label, sort, end, images, render=_roster_render_png, parts=parts)
        except Exception:
            logging.getLogger("ppc_web").exception("Không vẽ được ảnh lịch cho trang /lich-truc (%s)", key)

    threading.Thread(target=_go, daemon=True, name=f"roster-publish-{key}").start()
    return True


def _with_note(html, note):
    """Thêm 1 dòng ghi chú cuối ảnh lịch (vd 'Cập nhật theo lịch CCS lúc …')"""
    import html as h

    if not note:
        return html
    tag = ('<div style="margin:6px 14px 10px;font:600 13px/1.4 system-ui,\'Segoe UI\',Arial,sans-serif;color:#b45309">'
           f'⟳ {h.escape(note)}</div>')
    return html.replace("</body>", tag + "</body>", 1)


def _publish_week(group_id, cfg, draft, work, monday, note="") -> bool:
    """(Trong roster.runtime) ✔ Chốt lịch tuần -> ảnh Thứ 7 – CN + ảnh ca Thứ 2 – 6 (như 2 nút Tải ảnh). Lỗi không hỏng việc chốt"""
    import task_xep_lich as xl

    try:
        d = draft["dates"]
        key = f"w{monday:%Y%m%d}"
        images = [(f"{key}_t7cn.png", _with_note(xl.build_image_html(cfg, draft, draft["cells"], work), note), 1040)]
        html_wd = xl.build_weekday_image_html(cfg, draft, draft["cells"])
        if html_wd:
            images.append((f"{key}_t2t6.png", _with_note(html_wd, note), 1040))
        label = (f"T7 {d['sat']:%d/%m} – CN {d['sun']:%d/%m} · T2–T6 {d['wd'][0]:%d/%m}–{d['wd'][-1]:%d/%m/%Y}")
        wk_end = [d["sat"], d["sun"]]
        parts = [_pub_part(f"{key}_t7cn.png", "t7cn", f"Thứ 7 {d['sat']:%d/%m} – Chủ nhật {d['sun']:%d/%m/%Y}", wk_end),
                 _pub_part(f"{key}_t2t6.png", "t2t6",
                           f"Ca ngày thường Thứ 2 {d['wd'][0]:%d/%m} – Thứ 6 {d['wd'][-1]:%d/%m/%Y}", d["wd"])]
        return _publish_later(group_id, key, "week", label, d["sat"].isoformat(), d["wd"][-1].isoformat(), images, parts)
    except Exception:
        logging.getLogger("ppc_web").exception("Không dựng được ảnh lịch tuần cho trang /lich-truc")
        return False


def _publish_holiday(group_id, cfg, plan, cells, work, note="") -> bool:
    """(Trong roster.runtime) ✔ Chốt lịch lễ -> ảnh lịch lễ cho trang /lich-truc"""
    import task_xep_lich as xl

    try:
        html, width = xl.build_holiday_image_html(cfg, plan, cells, work)
        html = _with_note(html, note)
        d0 = plan["days"][0]["date"]
        key = f"le{d0.replace('-', '')}"
        label = f"Lịch trực lễ {plan.get('title', '')}".strip()
        days = sorted(datetime.fromisoformat(x["date"]).date() for x in plan["days"])
        part = _pub_part(f"{key}.png", "le", label, days)
        return _publish_later(group_id, key, "le", label, d0, days[-1].isoformat(),
                              [(f"{key}.png", html, width)], [part])
    except Exception:
        logging.getLogger("ppc_web").exception("Không dựng được ảnh lịch lễ cho trang /lich-truc")
        return False


def republish_after_sync(user_id, group_id, days) -> list:
    """Rà soát (Tự động cấu hình trực) vừa ghi Lịch đã chốt theo CCS cho các ngày 'days' -> vẽ lại ảnh trên trang /lich-truc
    của tuần / đợt lễ chứa các ngày đó (chỉ mục ĐÃ có ảnh – chưa từng ✔ Chốt thì bỏ qua), ghi 'Cập nhật theo lịch CCS lúc …'.
    -> [mục đã vẽ lại]. Chạy trong máy chủ (runner/manager.py); lỗi không ảnh hưởng việc lưu lịch"""
    import task_xep_lich as xl
    from web import roster

    index = roster.load_published(group_id)
    note = f"Cập nhật theo lịch CCS lúc {datetime.now():%H:%M %d/%m/%Y}"
    out = []
    with roster.runtime(user_id, group_id, "Vẽ lại ảnh lịch sau đồng bộ CCS"):
        cfg = xl.load_cfg()
        done = xl.load_done()
        mondays = {}
        for d_iso in sorted(set(days)):
            d = datetime.fromisoformat(d_iso).date()
            base = d if d.weekday() >= 5 else d - timedelta(days=7)      # Thứ 2-6 thuộc lịch chốt cùng Thứ 7 tuần trước
            monday = base - timedelta(days=base.weekday())
            if f"w{monday:%Y%m%d}" in index:
                mondays[monday] = base
        for monday, base in sorted(mondays.items()):
            fin = xl.load_finalized(cfg, base)
            if fin and _publish_week(group_id, cfg, fin[0], fin[1], monday, note):
                out.append(f"tuần {monday:%d/%m}")
        plan = xl.load_holiday_plan() or {}
        hol_days = [x["date"] for x in plan.get("days") or []]
        if hol_days and set(days) & set(hol_days) and f"le{hol_days[0].replace('-', '')}" in index:
            cells, work = {}, {}
            for d_iso in hol_days:
                rec = done.get(d_iso) or {}
                for sid, accs in rec.items():
                    if not str(sid).startswith("_") and isinstance(accs, list):
                        cells[(d_iso, sid)] = list(accs)
                for sid, m in (rec.get("_work") or {}).items():
                    for a, w in m.items():
                        work[xl.work_key(a, d_iso, sid)] = xl._saved_work(w)
            if _publish_holiday(group_id, cfg, plan, cells, work, note):
                out.append(f"lịch lễ {plan.get('title', '')}".strip())
    return out


def _pub_part(file, kind, title, days) -> dict:
    """Mô tả 1 ảnh lịch cho trang /lich-truc (loại + ngày đầu / cuối để lọc). Ai trực ca nào: trang tự lấy từ Lịch đã chốt"""
    return {"file": file, "type": kind, "title": title, "start": days[0].isoformat(), "end": days[-1].isoformat()}


_PUB_KIND_ORDER = {"early": 0, "am": 1, "pm": 2, "ca4": 3, "evening": 4}


def _pub_duty(cfg, done, start, end) -> dict:
    """Ai trực ca nào trong [start, end] theo Lịch đã chốt (roster_done): {acc: [[ngày ISO, tên ca]]}, theo ngày + giờ ca.
    Người trực sớm cũng nằm trong ca hành chính sáng cùng ngày (để đếm người) -> chỉ hiện ca trực sớm, như ảnh lịch"""
    import task_xep_lich as xl

    shifts = {s["id"]: s for s in cfg.get("shifts") or []}
    duty = {}
    d0, d1 = datetime.fromisoformat(start).date(), datetime.fromisoformat(end).date()
    for i in range((d1 - d0).days + 1):
        d_iso = (d0 + timedelta(days=i)).isoformat()
        rec = {sid: accs for sid, accs in (done.get(d_iso) or {}).items()
               if not str(sid).startswith("_") and isinstance(accs, list)}
        kind = lambda sid: (shifts.get(sid) or {}).get("kind")
        early = {a.lower() for sid, accs in rec.items() if kind(sid) == "early" for a in accs}
        for sid in sorted(rec, key=lambda x: (_PUB_KIND_ORDER.get(kind(x), 5), x)):
            name = "Dự phòng" if sid == xl.HOL_RESERVE_ID else (shifts.get(sid) or {}).get("name", sid)
            for acc in rec[sid]:
                if not (kind(sid) == "am" and acc.lower() in early):
                    duty.setdefault(acc, []).append([d_iso, name])
    return duty


def _duty_resync(user, group_id, roster_cfg, draft, work) -> list:
    """(Trong roster.runtime) ✔ Chốt lịch -> tính lại ngay mốc buổi Thứ 7 / CN của Tự động cấu hình trực
    (hôm nay chỉ mốc chưa tới giờ; ngày đã qua bỏ qua). Lỗi không làm hỏng việc chốt lịch"""
    import duty_auto
    from web.tasks import cau_hinh_truc

    try:
        cfg = config_store.get_effective_config(user["id"], group_id, cau_hinh_truc.TASK_ID)["config"]
        staff = [x for x in cfg.get("staff_master") or [] if isinstance(x, dict)]
        by_day = {}
        for day in (draft["dates"]["sat"], draft["dates"]["sun"]):
            cells = {k: v for k, v in draft["cells"].items() if k[0] == day.isoformat()}
            by_day[day.isoformat()] = duty_auto.session_plan(roster_cfg, cells, work, day, staff)
        return cau_hinh_truc.resync_sessions(group_id, by_day, cfg)
    except Exception:
        logging.getLogger("ppc_web").exception("Không cập nhật được mốc Tự động cấu hình trực sau khi chốt lịch")
        return ["[!] chưa cập nhật được (xem server.log) – bấm Chạy tay 'Lập kế hoạch hôm nay' nếu chốt lịch cho hôm nay"]


def _duty_resync_holiday(user, group_id, roster_cfg, plan, cells, work) -> list:
    """(Trong roster.runtime) ✔ Chốt lịch trực lễ -> tính lại ngay mốc ngày lễ của Tự động cấu hình trực"""
    import duty_auto
    from web.tasks import cau_hinh_truc

    try:
        cfg = config_store.get_effective_config(user["id"], group_id, cau_hinh_truc.TASK_ID)["config"]
        staff = [x for x in cfg.get("staff_master") or [] if isinstance(x, dict)]
        by_day, rosters = {}, {}
        for x in plan.get("days") or []:
            day = datetime.fromisoformat(x["date"]).date()
            day_cells = {k: v for k, v in cells.items() if k[0] == x["date"]}
            by_day[x["date"]] = duty_auto.session_plan(roster_cfg, day_cells, work, day, staff)
            if by_day[x["date"]]:
                rosters[x["date"]] = (roster_cfg, day_cells, work)
        return cau_hinh_truc.resync_sessions(group_id, by_day, cfg, rosters=rosters)
    except Exception:
        logging.getLogger("ppc_web").exception("Không cập nhật được mốc Tự động cấu hình trực sau khi chốt lịch lễ")
        return ["[!] chưa cập nhật được (xem server.log)"]


@app.post("/api/roster/groups/{group_id}/export/{kind}")
async def api_roster_export(request: Request, group_id: int, kind: str):
    """📄 Excel / 🖼 Ảnh Thứ 7 - CN (image) / 🖼 Ảnh ca Thứ 2-6 (image_wd) của bản nháp đang xem (tải về)"""
    import task_xep_lich as xl
    from web import roster

    if kind not in {"excel", "image", "image_wd"}:
        raise HTTPException(status_code=404, detail="Không có kiểu xuất này.")
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    monday = _roster_base(payload.get("base"))
    draft, work = _roster_draft_and_work(payload, monday)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    sat = draft["dates"]["sat"]
    def _build():     # đọc cấu hình + dựng Excel / HTML trong khóa roster -> luồng phụ
        path = html = None
        with roster.runtime(user["id"], group_id):
            cfg = xl.load_cfg()
            if kind == "excel":
                path = str(roster.export_dir(group_id) / f"Lich_truc_{sat:%Y%m%d}_{stamp}.xlsx")
                xl.export_excel(cfg, draft, draft["cells"], path)
            elif kind == "image_wd":
                html = xl.build_weekday_image_html(cfg, draft, draft["cells"])
                if not html:
                    raise HTTPException(status_code=400, detail="Bản nháp chưa có ai ở các ca Thứ 2 – Thứ 6.")
            else:
                html = xl.build_image_html(cfg, draft, draft["cells"], work)
        return path, html

    path, html = await asyncio.to_thread(_build)
    if kind in ("image", "image_wd"):
        # Vẽ ảnh ngoài khóa (Chrome mất vài giây) – không dùng dữ liệu cấu hình nữa
        name = (f"Lich_truc_T2_T6_{draft['dates']['wd'][0]:%Y%m%d}" if kind == "image_wd"
                else f"Lich_truc_T7_CN_{sat:%Y%m%d}")
        path = str(roster.export_dir(group_id) / f"{name}_{stamp}.png")
        await asyncio.to_thread(_roster_render_png, html, path)
    for old in roster.export_dir(group_id).iterdir():        # dọn file xuất quá 2 ngày
        try:
            if old.is_file() and time.time() - old.stat().st_mtime > 2 * 86400:
                old.unlink()
        except OSError:
            pass
    media = "image/png" if kind != "excel" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return FileResponse(path, filename=Path(path).name, media_type=media)


def _roster_render_png(html, path, width=1040):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport={"width": int(width or 1040), "height": 900}, device_scale_factor=2)
            page.set_content(html, wait_until="load")
            Path(path).write_bytes(page.locator("#roster").screenshot())
        finally:
            browser.close()


def _drop_past_items(items) -> tuple:
    """Nhập CCS: bỏ các ô của ngày ĐÃ QUA (trước hôm nay) – lịch quá khứ không ghi lên CCS (tránh sửa lịch đã làm,
    lệch số liệu / đối chiếu). Hôm nay vẫn nhập. -> (ô còn lại, câu ghi chú hoặc '')"""
    import task_xep_lich as xl

    today = datetime.now().date()
    past = sorted({it["date"] for it in items if it["date"] < today})
    if not past:
        return items, ""
    return ([it for it in items if it["date"] >= today],
            f"Bỏ qua ngày đã qua (không nhập lịch quá khứ lên CCS): {', '.join(f'{xl.fmt_day(d)}/{d.year}' for d in past)}.")


@app.post("/api/roster/groups/{group_id}/push-preview")
async def api_roster_push_preview(request: Request, group_id: int):
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        monday = _roster_base(payload.get("base"))
        draft, work = _roster_draft_and_work(payload, monday)
        with roster.runtime(user["id"], group_id):
            cfg = xl.load_cfg()
            items, notes = xl.push_items(cfg, draft["cells"], work)
            items, past_note = _drop_past_items(items)
            notes = ([past_note] if past_note else []) + list(notes)
            conflicts = xl.find_conflicts(cfg, draft["cells"])
        preview = [{"date": it["date"].isoformat(), "day": xl.fmt_day(it["date"]), "row": it["row"], "dist": it["dist"],
                    "accs": it["accs"], "shift": it["shift"]} for it in sorted(items, key=lambda x: (x["date"], x["row"]))]
        return {"items": preview, "notes": notes,
                "conflicts": [f"{acc} ngày {d_iso}: {a} + {b}" for acc, d_iso, a, b in conflicts]}

    return await asyncio.to_thread(_work)


@app.post("/api/roster/groups/{group_id}/push")
async def api_roster_push(request: Request, group_id: int):
    """⬆ Nhập lên CCS: ghi danh sách ô cần nhập rồi tạo lượt chạy 'push' (Chrome ẩn, tài khoản của người bấm)"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        monday = _roster_base(payload.get("base"))
        draft, work = _roster_draft_and_work(payload, monday)
        with roster.runtime(user["id"], group_id):
            cfg = xl.load_cfg()
            items, _notes = xl.push_items(cfg, draft["cells"], work)
            items, past_note = _drop_past_items(items)
        if not items:
            raise HTTPException(status_code=400, detail="Không có ô nào cần nhập lên CCS." + (f" {past_note}" if past_note else ""))
        plan = {"label": f"tuần {monday:%d/%m/%Y}", "by": user["acc"], "at": datetime.now().isoformat(),
                "replace": bool(payload.get("replace")),
                "items": [dict(it, date=it["date"].isoformat()) for it in items]}
        (roster.data_dir(group_id) / roster.PUSH_PLAN_FILE).write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        task = task_catalog()[roster.TASK_ID]
        try:
            run = run_manager.create_run(user, task, group_id, {"action": "push", "base": monday.isoformat(), "weeks": 4})
        except ContinuousRunConflict as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return JSONResponse({"run": _run_json(run)}, status_code=202)

    return await asyncio.to_thread(_work)


@app.post("/api/roster/groups/{group_id}/ccs/{action}")
async def api_roster_ccs(request: Request, group_id: int, action: str):
    """📥 Đọc lịch CCS các tuần trước / 🔄 Lấy danh sách ca từ CCS -> lượt chạy (tài khoản của người bấm)"""
    from web import roster

    if action not in {"read_history", "fetch_options", "suggest", "hol_stats"}:
        raise HTTPException(status_code=404, detail="Không có thao tác này.")
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID, edit=(action == "fetch_options"))
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        monday = _roster_base(payload.get("base"))
        try:
            weeks = max(1, min(26, int(payload.get("weeks") or 4)))
        except (TypeError, ValueError):
            weeks = 4
        extra = json.dumps(payload.get("extra") or {}, ensure_ascii=False)
        if len(extra) > 20000:
            raise HTTPException(status_code=400, detail="Dữ liệu kèm theo quá dài.")
        task = task_catalog()[roster.TASK_ID]
        run = run_manager.create_run(user, task, group_id, {"action": action, "base": monday.isoformat(), "weeks": weeks,
                                                            "extra": extra})
        return JSONResponse({"run": _run_json(run)}, status_code=202)

    return await asyncio.to_thread(_work)


# ---------- Xếp lịch: Thống kê số lượt mỗi NV làm từng ca (từ lịch CCS đã đọc) ----------
@app.get("/api/roster/groups/{group_id}/stats")
def api_roster_stats(request: Request, group_id: int):
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    _task_group_access(user, group_id, roster.TASK_ID)
    history = roster.load_history(group_id)
    with roster.runtime(user["id"], group_id):
        cfg = xl.load_cfg()
        stats = dict(xl.history_stats(cfg, history["history"])) if history else {}
    groups = []
    for dk, label in (("sat", "Thứ 7"), ("sun", "Chủ nhật"), ("wd", "Thứ 2 - 6")):
        shifts = [{"id": s["id"], "name": s["name"], "row": s["ccs_row"]} for s in cfg["shifts"] if s["days"] == dk and s["ccs_row"]]
        if shifts:
            groups.append({"label": label, "shifts": shifts})
    seen, dup = {}, []
    for s in cfg["shifts"]:
        if s["ccs_row"]:
            seen.setdefault((s["days"], xl.norm(s["ccs_row"])), []).append(s["name"])
    for (dk, _row), names in seen.items():
        if len(names) > 1:
            dup.append(f"{xl.DAY_LABEL[dk]}: {len(names)} ca cùng dòng CCS ({' / '.join(names)}) – thống kê đếm trùng, "
                       "xếp lịch và nhập CCS cũng coi là 2 ca. Xóa ca thừa ở tab Cấu hình nếu không cố ý.")
    days = sorted(history["history"]) if history else []
    return {"history": ({k: history.get(k) for k in ("base", "weeks", "at", "by")} if history else None),
            "from": days[0] if days else "", "to": days[-1] if days else "",
            "groups": groups, "staff": [s["acc"] for s in cfg["staff"]],
            "rows": {acc: stats.get(acc, {}) for acc in (s["acc"] for s in cfg["staff"])}, "duplicates": dup}


# ---------- Xếp lịch: Lịch trực Lễ (giống tab 'Lịch trực Lễ' desktop) ----------
def _holiday_view(cfg, plan, finalized=None):
    import task_xep_lich as xl
    from web import roster

    shifts = {s["id"]: s for s in cfg["shifts"]}
    view = {
        "plan": plan or None,
        "rows": [{"id": xl.HOL_CA1_ID, "name": shifts.get(xl.HOL_CA1_ID, {}).get("name", "Ca 3")},
                 {"id": xl.HOL_CA2_ID, "name": shifts.get(xl.HOL_CA2_ID, {}).get("name", "Ca 4")},
                 {"id": xl.HOL_RESERVE_ID, "name": "Dự phòng (không nhập CCS)"}],
        "day_labels": {x["date"]: xl.fmt_day(datetime.strptime(x["date"], "%Y-%m-%d").date())
                       for x in (plan or {}).get("days", [])},
        "finalized": None,
    }
    if finalized:
        cells, at, work = finalized
        view["finalized"] = {"cells": roster.cells_to_json(cells), "work": roster.work_to_json(work), "at": at}
    # ngày lễ mà Lịch đã chốt còn ca lịch tuần (chốt lịch tuần trước khi biết là lễ) -> cảnh báo ở tab Lịch trực Lễ
    done = xl.load_done()
    view["stale"] = xl.weekly_on_holidays(cfg, {
        (x["date"], sid): v for x in (plan or {}).get("days", [])
        for sid, v in (done.get(x["date"]) or {}).items() if not sid.startswith("_") and isinstance(v, list)})
    return view


@app.get("/api/roster/groups/{group_id}/holiday")
def api_roster_holiday(request: Request, group_id: int):
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    _task_group_access(user, group_id, roster.TASK_ID)
    with roster.runtime(user["id"], group_id):
        cfg = xl.load_cfg()
        plan = xl.load_holiday_plan()
        finalized = xl.load_holiday_finalized(plan) if plan and plan.get("days") else None
        view = _holiday_view(cfg, plan, finalized)
        stats = xl.load_holiday_stats()
        view["queues"] = xl.load_holiday_queues()
        view["stats_auto"] = bool(xl.read_config().get(xl.HOLSTATS_AUTO_KEY))
    periods = []
    for pid, period in sorted(stats.items(), reverse=True):
        if not period.get("days"):
            continue
        rows = []
        for rec in period["days"]:
            t = xl._day_totals(rec)
            n1, n2, x_ = xl.day_nghe(rec), len(rec.get("goi") or []), rec.get("xl")
            rows.append({"date": rec["date"], "lunar": rec.get("lunar", ""), "total": t["total"], "cdu": t["cdu"],
                         "nhay": t["nhay"], "du": t["du"], "rate": t["rate"], "nghe": n1, "goi": n2, "xl": x_,
                         "nghe_list": rec.get("nghe") or [], "goi_list": rec.get("goi") or [],
                         "note": xl.day_note(rec) if rec.get("p2") else ""})
        periods.append({"id": pid, "title": period.get("title", pid), "run_at": period.get("run_at", ""),
                        "staff_source": period.get("staff_source", ""), "days": rows})
    view["periods"] = periods
    return view


@app.post("/api/roster/groups/{group_id}/holiday/import")
async def api_roster_holiday_import(request: Request, group_id: int):
    """📥 Import file kế hoạch trực lễ (.xlsx): trả các đợt đọc được để chọn"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    form = await request.form()
    upload = form.get("file")
    if upload is None or not getattr(upload, "filename", ""):
        raise HTTPException(status_code=400, detail="Chưa chọn file.")
    name = Path(str(upload.filename)).name
    if Path(name).suffix.lower() not in {".xlsx", ".xlsm"}:
        raise HTTPException(status_code=400, detail="Chỉ nhận file .xlsx / .xlsm (file .xls cũ: mở bằng Excel, Save As .xlsx).")
    data = await upload.read()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File quá lớn (tối đa 20 MB).")
    target = roster.data_dir(group_id) / f"_holiday_import_{uuid.uuid4().hex}{Path(name).suffix.lower()}"
    target.write_bytes(data)
    try:
        blocks = await asyncio.to_thread(xl.parse_holiday_file, str(target))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Không đọc được file: {(str(exc).splitlines() or ['?'])[0][:200]}") from exc
    finally:
        target.unlink(missing_ok=True)
    if not blocks:
        raise HTTPException(status_code=400, detail="Không thấy bảng kế hoạch nào (ô 'Phòng' + các cột ngày + dòng 'Phòng 1' / 'Ca 1').")
    return {"source": name, "blocks": json.loads(json.dumps(blocks, ensure_ascii=False, default=str))}


def _holiday_drop(user, group_id, cfg, plan, dates) -> str:
    """(Trong roster.runtime) Bỏ chốt các ngày của 1 đợt lễ: ca lễ khỏi Lịch đã chốt, ảnh /lich-truc của đợt, ngày khỏi
    danh sách ngày lễ, mốc Tự động cấu hình trực đã lập -> câu thông báo"""
    import task_xep_lich as xl
    from web import roster
    from web.tasks import cau_hinh_truc

    res = xl.unfinalize_holiday(dates)
    first = min(datetime.strptime(x["date"], "%Y-%m-%d").date() for x in plan["days"])
    gone = roster.unpublish(group_id, f"le{first:%Y%m%d}")
    try:                # rosters rỗng -> các ngày này không còn mốc ngày lễ (ss / hol)
        dcfg = config_store.get_effective_config(user["id"], group_id, cau_hinh_truc.TASK_ID)["config"]
        cau_hinh_truc.resync_sessions(group_id, {d.isoformat(): {} for d in dates}, dcfg,
                                      rosters={d.isoformat(): (cfg, {}, {}) for d in dates})
    except Exception:
        logging.getLogger("ppc_web").exception("Bỏ chốt đợt lễ: chưa xóa được mốc Tự động cấu hình trực")
    db.audit(user["id"], "roster_holiday_unfinalize", str(group_id),
             f"Bỏ chốt đợt lễ {plan.get('title', '')}: {', '.join(d.isoformat() for d in dates)}")
    return (f"Đã bỏ chốt đợt lễ {plan.get('title', '')}: "
            + (f"xóa ca lễ ngày {', '.join(res['removed'])} khỏi Lịch đã chốt" if res["removed"]
               else "Lịch đã chốt không có ca lễ của đợt này")
            + (" · gỡ ảnh ở trang /lich-truc" if gone else "")
            + (f" · bỏ khỏi danh sách ngày lễ: {', '.join(res['holidays'])}" if res["holidays"] else "")
            + " · xóa các mốc ngày lễ đã lập cho các ngày này.")


@app.post("/api/roster/groups/{group_id}/holiday/use")
async def api_roster_holiday_use(request: Request, group_id: int):
    """Chọn 1 đợt trong file vừa import làm kế hoạch trực lễ đang dùng (+ thêm các ngày vào danh sách ngày lễ)"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        block = payload.get("block")
        if not isinstance(block, dict) or not isinstance(block.get("days"), list) or not block["days"]:
            raise HTTPException(status_code=400, detail="Đợt lễ không hợp lệ.")
        try:
            dates = [datetime.strptime(str(x["date"]), "%Y-%m-%d").date() for x in block["days"]]
        except (KeyError, TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="Ngày trong đợt lễ không hợp lệ.") from exc
        plan = {"title": str(block.get("title") or ""), "source": str(payload.get("source") or "")[:200],
                "days": block["days"], "mode": "assigned" if block.get("mode") == "assigned" else "count"}
        with roster.runtime(user["id"], group_id, f"Import kế hoạch trực lễ {plan['title']}"):
            dropped = ""
            old = xl.load_holiday_plan()
            if payload.get("replace_old") and old and old.get("days"):
                # file mới THAY đợt đang mở (chốt nhầm, vd sai ngày): bỏ chốt các ngày cũ chưa qua mà đợt mới không có
                new_days = {d.isoformat() for d in dates}
                stale = sorted(d for d in (datetime.strptime(x["date"], "%Y-%m-%d").date() for x in old["days"])
                               if d.isoformat() not in new_days and d >= datetime.now().date())
                if stale:
                    dropped = _holiday_drop(user, group_id, xl.load_cfg(), old, stale)
            xl.save_holiday_plan(plan)
            added = xl.sync_holidays(dates)
            cfg = xl.load_cfg()
            plan = xl.load_holiday_plan()
            view = _holiday_view(cfg, plan, xl.load_holiday_finalized(plan))
        view["added_holidays"] = added
        view["dropped"] = dropped
        view["notes"] = [str(n) for n in block.get("notes") or []]
        return view

    return await asyncio.to_thread(_work)


@app.post("/api/roster/groups/{group_id}/holiday/schedule")
async def api_roster_holiday_schedule(request: Request, group_id: int):
    """🎲 Xếp lịch lễ theo số người từng ngày (lưu số đã sửa vào kế hoạch)"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        counts = payload.get("counts") or {}
        with roster.runtime(user["id"], group_id, "Xếp lịch trực lễ"):
            cfg = xl.load_cfg()
            plan = xl.load_holiday_plan()
            if not plan or not plan.get("days"):
                raise HTTPException(status_code=400, detail="Chưa có kế hoạch trực lễ – import file trước.")
            if plan.get("mode") != "assigned":
                for x in plan["days"]:
                    for key in ("ca1", "ca2"):
                        raw = (counts.get(x["date"]) or {}).get(key)
                        if raw is not None:
                            try:
                                x[key] = max(0, min(50, int(raw)))
                            except (TypeError, ValueError):
                                raise HTTPException(status_code=400, detail=f"Ngày {x['date']} – {key.upper()}: '{raw}' không phải số.")
                xl.save_holiday_plan(plan)
            leave = {k: {a.lower() for a in v} for k, v in xl.load_leave().items()}
            draft = xl.schedule_holiday(cfg, plan, leave, done=xl.load_done())
            days = {x["date"] for x in plan["days"]}
            work, warns = xl.assign_extras(cfg, None, draft["cells"], {}, days=days)
        return {"cells": roster.cells_to_json(draft["cells"]), "work": roster.work_to_json(work),
                "warnings": list(draft["warnings"]) + list(warns), "plan": plan}

    return await asyncio.to_thread(_work)


def _holiday_cells_work(payload):
    from web import roster

    return roster.cells_from_json(payload.get("cells")), roster.work_from_json(payload.get("work"))


def _holiday_dup(plan, cells):
    import task_xep_lich as xl

    dup = []
    for x in plan.get("days", []):
        a = {v.lower() for v in cells.get((x["date"], xl.HOL_CA1_ID), [])}
        b = {v.lower() for v in cells.get((x["date"], xl.HOL_CA2_ID), [])}
        ok = {v.lower() for v in ((x.get("names") or {}).get("both") or [])}
        dup += [f"{x['date']}: {v}" for v in sorted((a & b) - ok)]
    return dup


@app.post("/api/roster/groups/{group_id}/holiday/{action}")
async def api_roster_holiday_action(request: Request, group_id: int, action: str):
    """Lịch lễ: work (chọn lại người kiêm) / check (trùng ca) / finalize (chốt) / suggest (đề xuất số người) /
    push-preview / push (nhập CCS) / image (ảnh)"""
    import task_xep_lich as xl
    from web import roster

    if action not in {"work", "check", "finalize", "suggest", "push-preview", "push", "image", "queues", "unfinalize", "auto"}:
        raise HTTPException(status_code=404, detail="Không có thao tác này.")
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    payload = await _roster_payload(request)
    def _work():      # việc nặng đồng bộ (khóa roster, task_xep_lich) -> luồng phụ, server không đứng
        cells, work = _holiday_cells_work(payload)
        with roster.runtime(user["id"], group_id, "Lịch trực lễ"):
            cfg = xl.load_cfg()
            plan = xl.load_holiday_plan()
            if not plan or not plan.get("days"):
                raise HTTPException(status_code=400, detail="Chưa có kế hoạch trực lễ – import file trước.")
            days = {x["date"] for x in plan["days"]}
            cells = {k: v for k, v in cells.items() if k[0] in days}
            if action == "unfinalize":
                # 🗑 Bỏ chốt đợt lễ đang mở: xóa ca lễ khỏi Lịch đã chốt + ảnh /lich-truc + ngày khỏi danh sách ngày lễ
                dates = sorted(datetime.strptime(x["date"], "%Y-%m-%d").date() for x in plan["days"])
                return {"notice": _holiday_drop(user, group_id, cfg, plan, dates)}
            if action == "auto":         # 🔁 tự lấy số liệu sau lễ (Báo cáo đầu ngày tạo lượt) – anh HuyLV 26/11
                xl.update_config({xl.HOLSTATS_AUTO_KEY: bool(payload.get("on"))})
                return {"auto": bool(xl.read_config().get(xl.HOLSTATS_AUTO_KEY))}
            if action == "queues":
                queues = [str(q).strip() for q in payload.get("queues") or [] if re.fullmatch(r"\d+", str(q).strip())]
                xl.save_holiday_queues(queues)
                return {"queues": xl.load_holiday_queues()}
            if action == "suggest":
                sug, lines = xl.suggest_holiday_counts(cfg, plan)
                return {"suggest": sug, "lines": lines, "can_apply": bool(sug) and any(sug.values()) and plan.get("mode") != "assigned"}
            if action == "work":
                keep = {k: {"primary": v["primary"], "extras": []} for k, v in work.items()} if payload.get("keep") else {}
                new_work, warns = xl.assign_extras(cfg, None, cells, keep, days=days)
                return {"work": roster.work_to_json(new_work), "warnings": warns}
            dup = _holiday_dup(plan, cells)
            if action == "check":
                return {"duplicates": dup}
            if action == "finalize":
                overlap = xl.roster_overlap(cfg, cells, hol=True)
                if overlap:     # chặn cứng, không có 'Vẫn chốt' (anh HuyLV 23/11)
                    raise HTTPException(status_code=400, detail={"message": (
                        "Không chốt được: các ngày sau đã có lịch thường / Thứ 7 / CN đã chốt. Kiểm tra lại – nếu muốn xếp lịch "
                        "lễ thì vào Xếp lịch tuần, bỏ hết người ở các ngày này rồi ✔ Chốt lại tuần đó trước."),
                        "errors": overlap})
                if dup and not payload.get("force"):
                    raise HTTPException(status_code=409, detail={"message": "Có người làm cả 2 ca lễ cùng ngày (trùng giờ 12h-17h).", "errors": dup})
                xl.save_done(cells, work)
                n = sum(len(v) for (d, s), v in cells.items() if s != xl.HOL_RESERVE_ID)
                notice = f"Đã chốt lịch trực lễ {plan.get('title', '')} ({n} lượt, kèm phân việc)."
                if _publish_holiday(group_id, cfg, plan, cells, work):
                    notice += f" Ảnh lịch lễ đang cập nhật ở trang xem lịch cho NV: /lich-truc/{group_id}"
                duty_lines = _duty_resync_holiday(user, group_id, cfg, plan, cells, work)
                if duty_lines:
                    notice += " Tự động cấu hình trực đã cập nhật mốc: " + " · ".join(duty_lines)
                return {"notice": notice}
            if action in {"push-preview", "push"}:
                items, notes = xl.holiday_push_items(cfg, cells)
                items, past_note = _drop_past_items(items)
                notes = ([past_note] if past_note else []) + list(notes)
            if action == "image":
                html, width = xl.build_holiday_image_html(cfg, plan, cells, work)
        if action == "push-preview":
            return {"items": [{"date": it["date"].isoformat(), "day": xl.fmt_day(it["date"]), "row": it["row"], "dist": it["dist"],
                               "accs": it["accs"], "shift": it["shift"]} for it in sorted(items, key=lambda x: (x["date"], x["row"]))],
                    "notes": notes, "conflicts": dup}
        if action == "push":
            if not items:
                raise HTTPException(status_code=400, detail="Không có ô nào cần nhập lên CCS. " + " ".join(notes[:1]))
            plan_file = {"label": f"lịch trực lễ {plan.get('title', '')}", "by": user["acc"], "at": datetime.now().isoformat(),
                         "replace": bool(payload.get("replace")),
                         "items": [dict(it, date=it["date"].isoformat()) for it in items]}
            (roster.data_dir(group_id) / roster.PUSH_PLAN_FILE).write_text(json.dumps(plan_file, ensure_ascii=False), encoding="utf-8")
            run = run_manager.create_run(user, task_catalog()[roster.TASK_ID], group_id,
                                         {"action": "push", "base": "", "weeks": 4, "extra": "{}"})
            return JSONResponse({"run": _run_json(run)}, status_code=202)
        return ("image", html, width, plan)

    res = await asyncio.to_thread(_work)
    if not (isinstance(res, tuple) and res[:1] == ("image",)):
        return res
    _, html, width, plan = res
    # image
    d0 = plan["days"][0]["date"].replace("-", "")
    path = str(roster.export_dir(group_id) / f"Lich_truc_Le_{d0}_{datetime.now():%H%M%S}.png")
    await asyncio.to_thread(_roster_render_png, html, path, width)
    return FileResponse(path, filename=Path(path).name, media_type="image/png")


@app.get("/api/roster/groups/{group_id}/holiday/stats/{period_id}/excel")
def api_roster_holiday_stats_excel(request: Request, group_id: int, period_id: str):
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    _task_group_access(user, group_id, roster.TASK_ID)
    with roster.runtime(user["id"], group_id):
        period = xl.load_holiday_stats().get(period_id)
        if not period:
            raise HTTPException(status_code=404, detail="Không tìm thấy số liệu đợt lễ này.")
        path = str(roster.export_dir(group_id) / f"So_lieu_truc_le_{period_id.replace('-', '')}_{datetime.now():%H%M%S}.xlsx")
        path = xl.export_holiday_report(period, path)
    return FileResponse(path, filename=Path(path).name,
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


@app.delete("/api/roster/groups/{group_id}/holiday/stats/{period_id}")
async def api_roster_holiday_stats_delete(request: Request, group_id: int, period_id: str):
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, roster.TASK_ID)
    def _work():
        with roster.runtime(user["id"], group_id, "Xóa số liệu đợt lễ"):
            if period_id not in xl.load_holiday_stats():
                raise HTTPException(status_code=404, detail="Không tìm thấy số liệu đợt lễ này.")
            xl.delete_holiday_period(period_id)

    await asyncio.to_thread(_work)
    return {"notice": "Đã xóa số liệu đợt lễ."}


# ==================== Task 2.2 – Cài đặt (giống cửa sổ "⚙ Cài đặt 2.2" của tool desktop) ====================
TLDU_TASK_ID = "kiem_tra_tldu"
TLDU_ADVANCED_PARAMS = (       # chỉ tham số riêng của Kiểm tra tỷ lệ (ngưỡng, cao điểm hóa đơn: ⚙ Cấu hình chung)
    "troi_sec", "break_tolerance_min", "hc_grace_min", "offline_alert_min",
    "lookup_before_min", "lookup_after_min", "cluster_gap_min", "compare_days", "compare_weeks",
)


def _tldu_settings(group_id):
    import task_kiem_tra_tldu as tl

    config = config_store.get_effective_config(None, int(group_id), TLDU_TASK_ID)["config"]
    raw_staff = config.get(tl.STAFF_KEY)
    staff = tl.clean_staff(raw_staff) if isinstance(raw_staff, list) else []
    if not staff:
        try:
            staff = tl.default_staff()
        except Exception:  # noqa: BLE001 - danh bạ mặc định lấy từ dữ liệu desktop; lỗi thì để trống
            staff = []
    saved_hours = config.get(tl.SHIFT_HOURS_KEY) if isinstance(config.get(tl.SHIFT_HOURS_KEY), dict) else {}
    hours = {}
    for key, _name, start, end in tl.SHIFT_DEFS:
        value = saved_hours.get(key)
        valid = isinstance(value, list) and len(value) == 2 and value != tl._OLD_DEFAULT_HOURS.get(key)
        hours[key] = [value[0], value[1]] if valid else [start, end]
    raw_holidays = config.get(tl.HOLIDAYS_KEY)
    holidays = [str(item).strip() for item in raw_holidays if str(item).strip()] if isinstance(raw_holidays, list) \
        else list(tl.DEFAULT_HOLIDAYS)
    params = dict(tl.DEFAULT_PARAMS)
    if isinstance(config.get(tl.PARAMS_KEY), dict):
        params.update({key: value for key, value in config[tl.PARAMS_KEY].items() if key in tl.DEFAULT_PARAMS})
    raw_breaks = config.get(tl.BREAKS_KEY)
    breaks = tl.clean_breaks(raw_breaks) if isinstance(raw_breaks, dict) else tl.default_breaks()
    raw_unknown = config.get(tl.UNKNOWN_SML_KEY)
    unknown = [item for item in raw_unknown if isinstance(item, dict) and str(item.get("sml", "")).strip().isdigit()] \
        if isinstance(raw_unknown, list) else []
    return {
        "staff": staff, "hours": hours, "holidays": holidays, "params": params, "breaks": breaks, "unknown_smls": unknown,
        "staff_from_common": bool(config.get(common_config.STAFF_KEY)),
        "vala_recipients": str(config.get("tldu_vala_recipients") or ""),
        "queues": list(tl.QUEUES), "hc_key": tl.HC_KEY, "tapdoan_col": tl.TAPDOAN_COL,
        "shift_defs": [{"key": key, "name": name, "start": start, "end": end} for key, name, start, end in tl.SHIFT_DEFS],
    }


@app.get("/api/tldu/groups/{group_id}/settings")
def api_tldu_settings(request: Request, group_id: int):
    user = _require_api_user(request)
    group, can_edit = _task_group_access(user, group_id, TLDU_TASK_ID)
    entry = config_store._entry("group", str(group_id), TLDU_TASK_ID)
    return {**_tldu_settings(group_id), "group": group, "can_edit": can_edit, "version": entry["version"]}


@app.put("/api/tldu/groups/{group_id}/settings")
async def api_tldu_save_settings(request: Request, group_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, TLDU_TASK_ID, edit=True)
    import task_kiem_tra_tldu as tl

    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Dữ liệu cài đặt không phải JSON hợp lệ.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Dữ liệu cài đặt không hợp lệ.")
    errors = []
    # Danh bạ SML
    raw_staff = payload.get("staff") if isinstance(payload.get("staff"), list) else []
    seen = set()
    for person in raw_staff:
        if not isinstance(person, dict):
            continue
        acc = str(person.get("acc") or "").strip()
        if not acc:
            continue
        if acc.lower() in seen:
            errors.append(f"Acc '{acc}' bị khai 2 lần trong danh bạ.")
        seen.add(acc.lower())
        sml = str(person.get("sml") or "").strip()
        if sml and not sml.isdigit():
            errors.append(f"SML của '{acc}' phải là số (vd 7601).")
    staff = tl.clean_staff(raw_staff)
    # Giờ ca & SQL
    current = _tldu_settings(group_id)
    hours, params = {}, dict(current["params"])
    raw_hours = payload.get("hours") if isinstance(payload.get("hours"), dict) else {}
    for key, name, start, end in tl.SHIFT_DEFS:
        pair = raw_hours.get(key) if isinstance(raw_hours.get(key), list) and len(raw_hours.get(key)) == 2 else [start, end]
        try:
            tl.parse_hhmm(pair[0])
            tl.parse_hhmm(pair[1])
            hours[key] = [str(pair[0]).strip(), str(pair[1]).strip()]
        except ValueError as exc:
            errors.append(f"Giờ ca '{name}': {exc}")
    raw_params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    # Giờ SQL theo loại ngày, ngưỡng tỷ lệ đạt, cao điểm hóa đơn, ngày lễ: ⚙ Cấu hình chung của nhóm (không lưu ở đây)
    for key in TLDU_ADVANCED_PARAMS:
        try:
            value = float(str(raw_params.get(key, params[key])).strip().replace(",", "."))
            if value < 0:
                raise ValueError("không được âm")
            params[key] = value if key == "threshold" else int(value)
        except (TypeError, ValueError) as exc:
            errors.append(f"Nâng cao – '{key}': {exc if str(exc) == 'không được âm' else 'phải là số'}")
    # Giải lao
    raw_breaks = payload.get("breaks") if isinstance(payload.get("breaks"), dict) else {}
    keep = {person["acc"].lower() for person in staff}
    breaks = tl.clean_breaks({
        "columns": raw_breaks.get("columns") or [],
        "staff": {acc: cells for acc, cells in (raw_breaks.get("staff") or {}).items() if str(acc).strip().lower() in keep},
    })
    names = {column["id"]: column["name"] for column in breaks["columns"]}
    display = {person["acc"].lower(): person["acc"] for person in staff}
    for column in breaks["columns"]:
        try:
            tl.parse_break_times(column["default"])
        except ValueError as exc:
            errors.append(f"Giờ mặc định cột '{column['name']}': {exc}")
    for acc, cells in breaks["staff"].items():
        for column_id, text in cells.items():
            if not text.strip():
                errors.append(f"{display.get(acc, acc)} – '{names.get(column_id, column_id)}': đã tick nhưng chưa nhập giờ")
                continue
            try:
                tl.parse_break_times(text)
            except ValueError as exc:
                errors.append(f"{display.get(acc, acc)} – '{names.get(column_id, column_id)}': {exc}")
    if errors:
        raise HTTPException(status_code=400, detail={"message": "Cài đặt chưa hợp lệ – sửa các mục sau rồi Lưu lại.",
                                                     "errors": errors[:40]})
    saved = config_store.save_config(
        "group", str(group_id), TLDU_TASK_ID, user["id"],
        # Có bảng Nhân sự: danh bạ dựng từ Nhân sự, ở đây chỉ lưu 'ai nghe chính hàng đợi nào' (danh sách riêng của task này)
        values={**({common_config.LISTEN_KEY: {p["acc"].lower(): list(p["queues"]) for p in staff if p["queues"]}}
                   if current.get("staff_from_common") else {tl.STAFF_KEY: staff}), tl.SHIFT_HOURS_KEY: hours,
                tl.PARAMS_KEY: {k: v for k, v in params.items() if k not in common_config.RATE_FIELDS},
                tl.BREAKS_KEY: breaks,
                "tldu_vala_recipients": str(payload.get("vala_recipients") or "").strip()[:500]},
        note_prefix="Cài đặt 2.2",
    )
    no_sml = sum(1 for person in staff if not person["sml"])
    return {"version": saved["version"],
            "notice": f"Đã lưu cài đặt 2.2: {len(staff)} người trong danh bạ" + (f" ({no_sml} người chưa có SML)." if no_sml else ".")}


# ==================== Gán thư chưa xác định – tab 📊 Tổng kết (đọc nhật ký từng thư gan_thu_log.jsonl) ====================
def _gtx_dir(group_id):
    return settings.DATA_ROOT / "groups" / str(int(group_id)) / "gan_thu_chua_xac_dinh"


@app.get("/api/gan-thu/groups/{group_id}/summary")
def api_gan_thu_summary(request: Request, group_id: int, date_from: str = "", date_to: str = "", result: str = "",
                        show_spam: bool = False, hide_dry: bool = False):
    user = _require_api_user(request)
    _task_group_access(user, group_id, "gan_thu_chua_xac_dinh")
    import task_gan_thu as g
    from web.tasks.gan_thu_chua_xac_dinh import MAX_ATTEMPTS, RESULT_LABEL

    start, end = _vala_relay_days(date_from, date_to)
    entries = g.read_journal(_gtx_dir(group_id) / g.JOURNAL_FILE)

    def in_range(entry):
        try:
            day = datetime.fromisoformat(entry.get("at", "")).date()
        except ValueError:
            return False
        return not ((start and day < start) or (end and day > end))

    picked = [e for e in entries if in_range(e)]
    kinds = ("assigned", "created", "dry", "manual", "error", "spam")

    def kind(entry):
        r = entry.get("result", "")
        if r in ("no_info", "ambiguous", "low_score") or (r == "error" and entry.get("attempts", 1) >= MAX_ATTEMPTS):
            return "manual"                 # lỗi hết lượt thử -> đã nhắn NV xử lý tay
        return r if r in kinds else "error"

    totals = {k: 0 for k in kinds}
    by_day, runs = {}, {e.get("run") for e in picked}
    for e in g.latest_per_day(picked):      # số liệu: mỗi thư 1 lần / ngày theo kết quả mới nhất; bảng chi tiết giữ mọi lượt
        k = kind(e)
        totals[k] += 1
        day = e.get("at", "")[:10]
        by_day.setdefault(day, {k2: 0 for k2 in kinds})[k] += 1
    rows = []
    for e in reversed(picked):              # mới nhất lên đầu
        if len(rows) >= 2000:
            break
        if e.get("result") == "spam" and not show_spam:
            continue
        if hide_dry and e.get("result") == "dry":
            continue
        if result and kind(e) != result:
            continue
        rows.append({**e, "label": RESULT_LABEL.get(e.get("result"), e.get("result", "")), "kind": kind(e)})
    # thư đang chờ NV xử lý tay: trạng thái MỚI NHẤT của từng thư (không lọc ngày) – đã nhắn hay chưa
    try:
        state = json.loads((_gtx_dir(group_id) / g.STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    pending = []
    for mid, m in (state.get("mails") or {}).items():
        r = m.get("result")
        if r in ("no_info", "ambiguous", "low_score") or (r == "error" and m.get("attempts", 1) >= MAX_ATTEMPTS):
            pending.append({"mail_id": mid, "subject": m.get("subject", ""), "sender": m.get("sender", ""),
                            "recv": m.get("recv", ""), "label": RESULT_LABEL.get(r, r), "note": m.get("note", ""),
                            "at": m.get("at", ""), "notified": m.get("notified") or ""})
    pending.sort(key=lambda x: x["at"], reverse=True)
    last = entries[-1] if entries else None
    return {
        "totals": totals, "runs": len(runs),
        "by_day": [{"day": d, **v} for d, v in sorted(by_day.items(), reverse=True)],
        "rows": rows, "pending": pending[:300],
        "last": {"at": last.get("at", ""), "run": last.get("run")} if last else None,
        "results": [["assigned", "Đã gán"], ["created", "Tạo HS mới + gán"], ["manual", "Cần NV xử lý tay"],
                    ["error", "Lỗi (đang thử lại)"], ["dry", "Chạy thử"], ["spam", "Thư rác"]],
    }


# ==================== Xử lý mail tự động – tab 📊 Tổng kết (đọc nhật ký từng hồ sơ mail_ai_log.jsonl) ====================
@app.post("/api/mail-ai/groups/{group_id}/thu-mau/fetch")
async def api_mail_ai_thu_mau_fetch(request: Request, group_id: int):
    """Nút 'Lấy thư mẫu từ CCS': lượt phụ của task Mail AI (chỉ đọc, tài khoản CCS người bấm), chạy được cả khi task
    đang chạy liên tục. Kết quả: thu_mau_ccs.json -> GET .../thu-mau/report"""
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, "xu_ly_mail_ai", edit=True)
    task = task_catalog()["xu_ly_mail_ai"]
    try:
        run = await asyncio.to_thread(run_manager.create_run, user, task, group_id, {"action": "lay_thu_mau", "_side": True})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse({"run": _run_json(run)}, status_code=202)


@app.get("/api/mail-ai/groups/{group_id}/thu-mau/report")
def api_mail_ai_thu_mau_report(request: Request, group_id: int):
    user = _require_api_user(request)
    _task_group_access(user, group_id, "xu_ly_mail_ai")
    from web.tasks.xu_ly_mail_ai import THU_MAU_FILE

    path = settings.DATA_ROOT / "groups" / str(int(group_id)) / "xu_ly_mail_ai" / THU_MAU_FILE
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@app.get("/api/mail-ai/groups/{group_id}/summary")
def api_mail_ai_summary(request: Request, group_id: int, date_from: str = "", date_to: str = "", kind: str = "",
                        hide_dry: bool = False):
    user = _require_api_user(request)
    _task_group_access(user, group_id, "xu_ly_mail_ai")
    import task_gan_thu as g
    from web.tasks.xu_ly_mail_ai import JOURNAL_FILE, KINDS

    start, end = _vala_relay_days(date_from, date_to)
    entries = g.read_journal(settings.DATA_ROOT / "groups" / str(int(group_id)) / "xu_ly_mail_ai" / JOURNAL_FILE)

    def in_range(entry):
        try:
            day = datetime.fromisoformat(entry.get("at", "")).date()
        except ValueError:
            return False
        return not ((start and day < start) or (end and day > end))

    picked = [e for e in entries if in_range(e)]
    totals = {k: 0 for k in KINDS}
    by_day, runs, nv_reasons = {}, {e.get("run") for e in picked}, {}
    for e in g.latest_per_day(picked, "incident"):    # mỗi hồ sơ 1 lần / ngày theo kết quả mới nhất; bảng chi tiết giữ mọi lượt
        k = e.get("kind") if e.get("kind") in KINDS else "error"
        totals[k] += 1
        by_day.setdefault(e.get("at", "")[:10], {k2: 0 for k2 in KINDS})[k] += 1
        if k in ("nv", "wait"):
            from web.tasks.tong_ket_mail import reason_key
            why = reason_key(e.get("result", ""))
            nv_reasons[why] = nv_reasons.get(why, 0) + 1
    rows = []
    for e in reversed(picked):
        if len(rows) >= 2000:
            break
        if (hide_dry and e.get("kind") == "dry") or (kind and e.get("kind") != kind):
            continue
        rows.append({**e, "label": KINDS.get(e.get("kind"), e.get("kind", ""))})
    last = entries[-1] if entries else None
    return {"totals": totals, "runs": len(runs),
            "by_day": [{"day": d, **v} for d, v in sorted(by_day.items(), reverse=True)],
            "nv_reasons": sorted(nv_reasons.items(), key=lambda x: -x[1])[:12], "rows": rows,
            "last": {"at": last.get("at", ""), "run": last.get("run")} if last else None,
            "kinds": [[k, v] for k, v in KINDS.items()]}


# ==================== Task 8 – Nhật ký chuyển & Thống kê (giống tab của cửa sổ Task 8 trên desktop) ====================
def _vala_relay_dir(group_id):
    directory = settings.DATA_ROOT / "groups" / str(group_id) / "vala_relay"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _vala_relay_rows(group_id):
    import csv

    path = _vala_relay_dir(group_id) / "vala_relay_log.csv"
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            return [dict(row) for row in csv.DictReader(stream)]
    except OSError:
        return []


def _vala_relay_days(date_from, date_to):
    def parse(value):
        value = (value or "").strip()
        if not value:
            return None
        try:
            return datetime.strptime(value, "%Y-%m-%d").date()
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Ngày lọc phải đúng dạng YYYY-MM-DD.") from exc
    return parse(date_from), parse(date_to)


@app.get("/api/vala-relay/groups/{group_id}/log")
def api_vala_relay_log(request: Request, group_id: int, date_from: str = "", date_to: str = "", result: str = "", hide_dry: bool = False):
    user = _require_api_user(request)
    _task_group_access(user, group_id, "vala_relay")
    import task_vala_relay as relay

    start, end = _vala_relay_days(date_from, date_to)
    rows = []
    for row in reversed(_vala_relay_rows(group_id)):        # mới nhất lên đầu
        if len(rows) >= 2000:
            break
        outcome = row.get("Kết quả", "")
        if outcome == relay._R_LIKE_ONLY_OLD:
            outcome = relay.R_LIKE_ONLY
            row["Kết quả"] = outcome
        if result and outcome != result:
            continue
        if hide_dry and outcome == relay.R_DRY:
            continue
        if start or end:
            moment = relay.parse_dt(row.get("Thời gian", ""))
            if not moment or (start and moment.date() < start) or (end and moment.date() > end):
                continue
        rows.append({column: row.get(column, "") for column in relay.LOG_COLS})
    return {"columns": relay.LOG_COLS, "rows": rows,
            "results": [relay.R_FORWARD, relay.R_LIKE_ONLY, relay.R_ERROR, relay.R_DRY]}


@app.get("/api/vala-relay/groups/{group_id}/stats")
def api_vala_relay_stats(request: Request, group_id: int, date_from: str = "", date_to: str = ""):
    user = _require_api_user(request)
    _task_group_access(user, group_id, "vala_relay")
    import task_vala_relay as relay

    start, end = _vala_relay_days(date_from, date_to)
    stats = relay.compute_stats(_vala_relay_rows(group_id), start, end)
    by_day = sorted(stats["by_day"].items(), key=lambda item: datetime.strptime(item[0], "%d/%m/%Y"), reverse=True)
    return {
        "total": {"forward": stats["total"][relay.R_FORWARD], "like": stats["total"][relay.R_LIKE_ONLY], "error": stats["total"][relay.R_ERROR]},
        "by_day": [{"day": day, "forward": value[relay.R_FORWARD], "like": value[relay.R_LIKE_ONLY], "error": value[relay.R_ERROR]}
                   for day, value in by_day],
        "by_acc": [{"acc": acc, "count": count} for acc, count in sorted(stats["by_acc"].items(), key=lambda item: -item[1])],
    }


@app.get("/api/vala-relay/groups/{group_id}/log.csv")
def api_vala_relay_csv(request: Request, group_id: int):
    user = _require_api_user(request)
    _task_group_access(user, group_id, "vala_relay")
    path = _vala_relay_dir(group_id) / "vala_relay_log.csv"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Chưa có nhật ký nào.")
    return FileResponse(path, media_type="text/csv", filename=f"Nhat_ky_Task8_nhom_{group_id}.csv")


@app.post("/api/vala-relay/groups/{group_id}/forget")
async def api_vala_relay_forget(request: Request, group_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _task_group_access(user, group_id, "vala_relay", edit=True)
    with db.connect() as conn:
        running = conn.execute(
            """SELECT id FROM runs WHERE task_id = 'vala_relay' AND group_id = ?
               AND status IN ('queued','running','paused','stopping')""",
            (group_id,),
        ).fetchone()
    if running:
        # Lượt đang chạy giữ bộ nhớ trong RAM và sẽ ghi đè lại file -> phải dừng trước
        raise HTTPException(status_code=409, detail=f"Task 8 đang chạy (lượt #{running['id']}) – Dừng hẳn lượt đó rồi mới quên các tin đã xử lý.")
    state = _vala_relay_dir(group_id) / "vala_relay_state.json"
    state.unlink(missing_ok=True)
    db.audit(user["id"], "vala_relay_forget", str(group_id), "Quên các tin đã xử lý (Task 8)")
    return {"notice": "Đã xóa bộ nhớ 'tin nào đã xử lý'. Lần chạy thật sau sẽ coi các box như mới."}


TASK7_TEST_AUDIO_EXT = {".wav", ".mp3", ".aac", ".ogg", ".flac"}
TASK7_TEST_MAX_BYTES = 100 * 1024 * 1024


@app.post("/api/task7/groups/{group_id}/test-run")
async def api_task7_test_run(request: Request, group_id: int):
    """🧪 Chấm thử 1 file ghi âm theo cấu hình ĐANG SỬA (chưa cần lưu) — tạo 1 lượt ẩn 'cham_thu_task7'."""
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    kind = request.query_params.get("scoring", "task7")
    _task7_group_access(user, group_id, kind=kind)
    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read") or not getattr(upload, "filename", ""):
        raise HTTPException(status_code=400, detail="Chọn 1 file ghi âm để chấm thử.")
    original_name = Path(str(upload.filename)).name[:200]
    extension = Path(original_name).suffix.lower()
    if extension not in TASK7_TEST_AUDIO_EXT:
        raise HTTPException(status_code=400, detail="Chỉ nhận file .wav, .mp3, .aac, .ogg, .flac (OpenAI chỉ đọc .wav / .mp3).")
    try:
        profile = json.loads(str(form.get("profile") or ""))
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Thiếu cấu hình chấm cần thử.") from exc
    if not isinstance(profile, dict):
        raise HTTPException(status_code=400, detail="Cấu hình chấm không hợp lệ.")
    import cau_hinh_cham as scoring

    profile = scoring.normalize(profile)
    profile["task"] = kind
    errors = scoring.validate(profile, [])
    if errors:
        raise HTTPException(status_code=400, detail={"message": "Cấu hình chưa hợp lệ – sửa rồi chấm thử lại.", "errors": errors})
    call_time = str(form.get("call_time") or "").strip()[:20]
    if call_time:
        parsed = None
        for fmt in ("%d/%m/%Y %H:%M", "%d/%m/%Y"):
            try:
                parsed = datetime.strptime(call_time, fmt)
                break
            except ValueError:
                continue
        if parsed is None:
            raise HTTPException(status_code=400, detail="Ngày giờ gọi phải có dạng dd/mm/yyyy hh:mm (hoặc để trống).")
    upload_dir = settings.DATA_ROOT / "uploads" / "task7_test"
    upload_dir.mkdir(parents=True, exist_ok=True)
    # Dọn file chấm thử bị bỏ lại quá 1 ngày (lượt bị ngắt cứng trước khi kịp xóa)
    for old_file in upload_dir.iterdir():
        try:
            if old_file.is_file() and time.time() - old_file.stat().st_mtime > 86400:
                old_file.unlink()
        except OSError:
            pass
    target = upload_dir / f"{uuid.uuid4().hex}{extension}"
    written = 0
    try:
        with target.open("wb") as stream:
            while True:
                chunk = await upload.read(1024 * 1024)
                if not chunk:
                    break
                written += len(chunk)
                if written > TASK7_TEST_MAX_BYTES:
                    raise HTTPException(status_code=413, detail="File ghi âm quá lớn (tối đa 100 MB).")
                stream.write(chunk)
    except HTTPException:
        target.unlink(missing_ok=True)
        raise
    if written == 0:
        target.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="File ghi âm rỗng.")
    params = {
        "file_path": str(target),
        "file_name": original_name,
        "profile_json": json.dumps(profile, ensure_ascii=False),
        "acc": str(form.get("acc") or "").strip()[:80],
        "phone": str(form.get("phone") or "").strip()[:40],
        "call_time": call_time,
        "nkxl": str(form.get("nkxl") or "").strip()[:20000],
    }
    try:
        run = run_manager.create_run(user, task_catalog()["cham_thu_task7"], group_id, params)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return JSONResponse({"run": _run_json(run)}, status_code=202)


def _task7_history_db_file(group_id):
    directory = settings.DATA_ROOT / "groups" / str(group_id) / "ra_soat_log_nkxl"
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "lich_su_cham.db"


def _task7_history_access(user, group_id, edit=False, kind="task7"):
    """Lịch sử chấm Task 7 và 7.1 dùng CHUNG 1 file CSDL của nhóm (như desktop, mỗi lần chạy ghi rõ task), lọc theo task"""
    _task7_group_access(user, group_id, edit=edit, kind=kind)
    return _task7_history_db_file(group_id)


def _history_kind(request):
    kind = request.query_params.get("scoring", "task7")
    _scoring(kind)
    return kind


def _history_dates(date_from, date_to):
    from datetime import date

    try:
        start = date.fromisoformat(date_from) if date_from else None
        end = date.fromisoformat(date_to) if date_to else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Ngày lọc phải đúng dạng YYYY-MM-DD.") from exc
    if start and end and start > end:
        raise HTTPException(status_code=400, detail="Ngày bắt đầu không được sau ngày kết thúc.")
    return start, end


@app.get("/api/task7/groups/{group_id}/history")
def api_task7_history(
    request: Request,
    group_id: int,
    tab: str = "runs",
    date_from: str = "",
    date_to: str = "",
    by: str = "eval",
    acc: str = "",
    phone: str = "",
    page: int = 1,
    page_size: int = 25,
    sort: str = "",
    order: str = "desc",
):
    user = _require_api_user(request)
    kind = _history_kind(request)
    history_db = _task7_history_access(user, group_id, kind=kind)
    if tab not in {"runs", "calls"} or by not in {"eval", "call"} or order not in {"asc", "desc"}:
        raise HTTPException(status_code=400, detail="Bộ lọc lịch sử không hợp lệ.")
    start, end = _history_dates(date_from, date_to)
    page = max(1, page)
    page_size = min(100, max(1, page_size))
    import lich_su_cham as history

    if tab == "runs":
        rows = history.list_runs(start, end, task=kind, acc=acc or None,
                                 phone=phone or None, limit=20000, db_file=history_db)
        sort_keys = {
            "started_at": "started_at", "period": "period", "profile_name": "profile_name",
            "profile_version": "profile_version", "model": "model", "n_logs": "n_logs",
            "n_fail": "n_fail", "cost_vnd": "cost_vnd", "finished_at": "finished_at",
        }
        key = sort_keys.get(sort, "started_at")
    else:
        rows = history.list_calls(start, end, by=by, task=kind, acc=acc or None,
                                  phone=phone or None, limit=20000, db_file=history_db)
        sort_keys = {
            "acc": "acc", "phone": "phone", "call_time": "call_time",
            "evaluated_at": "evaluated_at", "score": "score", "grade": "grade", "status": "status",
        }
        key = sort_keys.get(sort, "evaluated_at")
    rows.sort(key=lambda item: (item.get(key) is None, item.get(key) or ""), reverse=order == "desc")
    total = len(rows)
    begin = (page - 1) * page_size
    return {
        "rows": rows[begin:begin + page_size],
        "total": total,
        "page": page,
        "page_size": page_size,
        "db_size_bytes": history.db_size_bytes(history_db),
        "keep_months": history.KEEP_MONTHS,
        "can_delete_old": bool(user["is_admin"]),
    }


@app.get("/api/task7/groups/{group_id}/history/runs/{run_id}")
def api_task7_history_run(request: Request, group_id: int, run_id: int):
    user = _require_api_user(request)
    kind = _history_kind(request)
    history_db = _task7_history_access(user, group_id, kind=kind)
    import lich_su_cham as history

    try:
        run, profile, rows = history.get_run(run_id, db_file=history_db)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy lần chạy lịch sử.") from exc
    if run["task"] != kind:
        raise HTTPException(status_code=404, detail="Lần chạy này không thuộc task đang xem.")
    return {"run": run, "profile": profile, "rows": rows}


@app.get("/api/task7/groups/{group_id}/history/calls/{call_id}")
def api_task7_history_call(request: Request, group_id: int, call_id: int):
    user = _require_api_user(request)
    kind = _history_kind(request)
    history_db = _task7_history_access(user, group_id, kind=kind)
    import lich_su_cham as history

    result = history.get_calls([call_id], db_file=history_db)
    if not result or result[0][1] != kind:
        raise HTTPException(status_code=404, detail="Không tìm thấy cuộc gọi trong lịch sử của task đang xem.")
    row, task, profile, version = result[0]
    import cau_hinh_cham as scoring

    # Nội dung chi tiết giống cửa sổ "Xem" của Lịch sử chấm trên desktop (cau_hinh_ui._view_call)
    snapshot = scoring.normalize(scoring.snapshot_for_task(profile, task))
    sections = []
    if row.get("status") == "AI_FAIL":
        sections.append({"title": "⚠ AI lỗi - chưa đánh giá", "text": str(row.get("reason") or ""), "kind": "error"})
    if row.get("score") is not None or row.get("grade"):
        sections.append({"title": "Điểm & xếp loại",
                         "text": f"Điểm: {row.get('score', '')}    Xếp loại: {row.get('grade', '')}\n{scoring.errors_text(row)}".strip(),
                         "kind": "score"})
    for column in scoring.task_columns(snapshot, task):
        item = (row.get("cols") or {}).get(column["id"])
        if item:
            sections.append({"title": column["ten"], "text": str(item.get("text") or ""), "kind": "column"})
    if row.get("ket_luan"):
        sections.append({"title": "Kết luận chung", "text": str(row["ket_luan"]), "kind": "column"})
    if row.get("nkxl"):
        sections.append({"title": "NKXL (CCS)", "text": str(row["nkxl"]), "kind": "nkxl"})
    sections.append({"title": "Bóc băng hội thoại", "text": str(row.get("transcript") or ""), "kind": "transcript"})
    return {
        "call": row, "task": task, "profile_version": version,
        "profile_name": snapshot.get("ten", ""), "profile_phien_ban": snapshot.get("phien_ban", ""),
        "sections": sections,
    }


@app.get("/api/task7/groups/{group_id}/history/runs/{run_id}/export")
def api_task7_history_export_run(request: Request, group_id: int, run_id: int):
    user = _require_api_user(request)
    kind = _history_kind(request)
    history_db = _task7_history_access(user, group_id, kind=kind)
    import cau_hinh_excel
    import cau_hinh_cham as scoring
    import lich_su_cham as history

    try:
        run, profile, rows = history.get_run(run_id, db_file=history_db)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy lần chạy lịch sử.") from exc
    if run["task"] != kind:
        raise HTTPException(status_code=404, detail="Lần chạy này không thuộc task đang xem.")
    meta = {
        "started_at": run.get("started_at", ""),
        "period": run.get("period") or "",
        "model": run.get("model") or "",
        "cost_vnd": run.get("cost_vnd"),
    }
    workbook = cau_hinh_excel.build_workbook(
        scoring.normalize(scoring.snapshot_for_task(profile, kind)), kind, rows, meta
    )
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    prefix = "Task7_1" if kind == "task71" else "Task7"
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{prefix}_run_{run_id}.xlsx"'},
    )


@app.post("/api/task7/groups/{group_id}/history/runs/{run_id}/delete")
async def api_task7_history_delete_run(request: Request, group_id: int, run_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    kind = _history_kind(request)
    history_db = _task7_history_access(user, group_id, edit=user["is_admin"], kind=kind)
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Chỉ quản trị được xóa lịch sử chấm.")
    import lich_su_cham as history

    try:
        run, _profile, _rows = history.get_run(run_id, db_file=history_db)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Không tìm thấy lần chạy lịch sử.") from exc
    if run["task"] != kind:
        raise HTTPException(status_code=404, detail="Lần chạy này không thuộc task đang xem.")
    history.delete_runs([run_id], db_file=history_db)
    return {"notice": f"Đã xóa lần chạy lịch sử #{run_id}."}


@app.post("/api/task7/groups/{group_id}/history/export-calls")
async def api_task7_history_export_calls(request: Request, group_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    kind = _history_kind(request)
    history_db = _task7_history_access(user, group_id, kind=kind)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Danh sách cuộc gọi không hợp lệ.") from exc
    ids = payload.get("call_ids") if isinstance(payload, dict) else None
    if not isinstance(ids, list) or not ids or len(ids) > 1000 or any(type(item) is not int for item in ids):
        raise HTTPException(status_code=400, detail="Chọn từ 1 đến 1000 cuộc gọi để xuất.")
    import cau_hinh_cham as scoring
    import cau_hinh_excel
    import lich_su_cham as history

    items = history.get_calls(ids, db_file=history_db)
    if len(items) != len(set(ids)) or any(task != kind for _row, task, _profile, _version in items):
        raise HTTPException(status_code=400, detail="Có cuộc gọi không thuộc lịch sử của task đang xem.")
    cols_key = lambda profile: json.dumps(
        {
            "cot": [(col["id"], col["ten"], col["kieu"], col.get("bat", True))
                    for col in scoring.normalize(scoring.snapshot_for_task(profile, kind))["cot"]],
            "sys": scoring.normalize(profile)["cot_he_thong"],
            "thang": scoring.normalize(profile)["thang"],
        },
        sort_keys=True, ensure_ascii=False,
    )
    if len({cols_key(profile) for _row, _task, profile, _version in items}) > 1:
        raise HTTPException(status_code=400, detail="Chọn các cuộc cùng bộ cột chấm để xuất chung.")
    profile = items[0][2]
    workbook = cau_hinh_excel.build_workbook(
        scoring.normalize(scoring.snapshot_for_task(profile, kind)), kind,
        [row for row, _task, _profile, _version in items],
        {"started_at": datetime.now(timezone(timedelta(hours=7))).strftime("%d/%m/%Y %H:%M"),
         "period": f"{len(items)} cuộc chọn từ Lịch sử chấm", "model": ""},
    )
    output = io.BytesIO()
    workbook.save(output)
    output.seek(0)
    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="Task7_cuoc_da_chon.xlsx"'},
    )


@app.post("/api/task7/groups/{group_id}/history/prune")
async def api_task7_history_prune(request: Request, group_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    permissions.require_admin(user)
    history_db = _task7_history_access(user, group_id, edit=True, kind=_history_kind(request))
    try:
        payload = await request.json()
        months = int(payload.get("months", 12))
    except (ValueError, TypeError, json.JSONDecodeError, AttributeError) as exc:
        raise HTTPException(status_code=400, detail="Số tháng cần xóa không hợp lệ.") from exc
    if months < 1 or months > 120:
        raise HTTPException(status_code=400, detail="Chọn từ 1 đến 120 tháng.")
    import lich_su_cham as history

    deleted = history.delete_older_than(months, db_file=history_db)
    return {"deleted": deleted, "notice": f"Đã xóa {deleted} lần chạy cũ hơn {months} tháng."}


@app.get("/api/runs")
def api_runs(request: Request):
    user = _require_api_user(request)
    run_data = run_manager.list_runs(user_id=user["id"])
    runs = [_run_json(run) for run in run_data["runs"]]
    return {"runs": runs, "active": run_data["active"], "maximum": run_data["maximum"], "queued": run_data["queued"]}


@app.get("/api/runs/{run_id}")
def api_run(request: Request, run_id: int):
    user = _require_api_user(request)
    run = _run_access(user, run_id)
    return {"run": _run_json(run), "files": run_manager.files(run_id)}


@app.get("/api/runs/{run_id}/log")
def api_run_log(request: Request, run_id: int, tail: int = settings.RUN_LOG_TAIL):
    user = _require_api_user(request)
    _run_access(user, run_id)
    return {"lines": run_manager.log_tail(run_id, tail)}


@app.get("/api/runs/{run_id}/files")
def api_run_files(request: Request, run_id: int):
    user = _require_api_user(request)
    _run_access(user, run_id)
    return {"files": run_manager.files(run_id)}


@app.get("/api/runs/{run_id}/shots")
def api_run_shots(request: Request, run_id: int):
    user = _require_api_user(request)
    _run_access(user, run_id)
    return {"shots": run_manager.shots(run_id)}


@app.get("/api/runs/{run_id}/shots/{shot_id}")
def api_run_shot(request: Request, run_id: int, shot_id: str):
    user = _require_api_user(request)
    _run_access(user, run_id)
    path = run_manager.shot_path(run_id, shot_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh chụp.")
    return FileResponse(path, filename=path.name, media_type="image/png")


@app.post("/api/runs/{run_id}/screenshot")
def api_request_run_screenshot(request: Request, run_id: int):
    user = _require_api_user(request)
    _require_csrf(user, request.headers.get("X-CSRF-Token", ""))
    run = _run_access(user, run_id, "control")
    task = task_catalog().get(run["task_id"])
    if not task or not task.supports_screenshot:
        raise HTTPException(status_code=400, detail="Task này chưa hỗ trợ chụp ảnh màn hình.")
    try:
        run_manager.request_screenshot(run_id)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"notice": "Đã yêu cầu chụp ảnh ở điểm an toàn tiếp theo."}


@app.get("/api/prompts")
def api_prompts(request: Request, open: bool = False):
    user = _require_api_user(request)
    if not open:
        return {"prompts": []}
    return {"prompts": run_manager.open_prompts(None if user["is_admin"] else user["id"])}


@app.get("/api/notifications")
def api_notifications(
    request: Request, unread: int = 0, kind: str = "", page: int = 1
):
    user = _require_api_user(request)
    if unread not in (0, 1) or page < 1 or kind and not re.fullmatch(r"[a-z_]{1,40}", kind):
        raise HTTPException(status_code=400, detail="Bộ lọc thông báo không hợp lệ.")
    result = notifications.list_notifications(user["id"], bool(unread), kind, page)
    if user["is_admin"]:
        with db.connect() as conn:
            result["pending_users"] = conn.execute(
                "SELECT COUNT(*) FROM users WHERE status = 'pending'"
            ).fetchone()[0]
    else:
        result["pending_users"] = 0
    return result


@app.post("/api/notifications/{notification_id}/read")
async def api_notification_read(request: Request, notification_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    with db.connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM notifications WHERE id = ? AND user_id = ?",
            (notification_id, user["id"]),
        ).fetchone()
    if not exists:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")
    notifications.mark_read(user["id"], notification_id)
    return {"notice": "Đã đánh dấu thông báo đã đọc."}


@app.post("/api/notifications/read-all")
async def api_notifications_read_all(request: Request):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    count = notifications.mark_all_read(user["id"])
    return {"notice": "Đã đánh dấu tất cả thông báo đã đọc.", "updated": count}


@app.post("/api/prompts/{prompt_id}/answer")
async def api_answer_prompt(request: Request, prompt_id: int):
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    try:
        payload = await request.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=400, detail="Câu trả lời không hợp lệ.") from exc
    if not isinstance(payload, dict) or "answer" not in payload:
        raise HTTPException(status_code=400, detail="Thiếu câu trả lời.")
    try:
        run_manager.answer_prompt(prompt_id, user["id"], payload["answer"])
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"notice": "Đã gửi câu trả lời."}


@app.get("/api/runs/{run_id}/files/{file_id}")
def api_download_run_file(request: Request, run_id: int, file_id: str, inline: int = 0):
    user = _require_api_user(request)
    _run_access(user, run_id)
    path = run_manager.file_path(run_id, file_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy file kết quả.")
    if inline and path.suffix.lower() in {".png", ".jpg", ".jpeg"}:
        # Ảnh (vd ảnh chụp lỗi Anh_loi_….png): xem ngay trên trình duyệt / trong thông báo, không bắt tải về
        return FileResponse(path, media_type="image/jpeg" if path.suffix.lower() != ".png" else "image/png",
                            headers={"Cache-Control": "private, max-age=3600"})
    return FileResponse(path, filename=path.name, media_type="application/octet-stream")


@app.delete("/api/runs/{run_id}")
def api_delete_run(request: Request, run_id: int):
    """Xóa 1 lượt đã kết thúc của chính mình (quản trị xóa được lượt của mọi người): log, file kết quả, ảnh chụp"""
    user = _require_api_user(request)
    _require_csrf(user, request.headers.get("X-CSRF-Token", ""))
    run = _run_access(user, run_id, "own")
    if run["status"] not in {"completed", "failed", "stopped"}:
        raise HTTPException(status_code=409, detail="Lượt đang chạy / xếp hàng – Dừng hẳn trước rồi mới xóa.")
    deleted = run_manager.delete_runs([run_id])
    db.audit(user["id"], "delete_runs", run["task_id"], f"Lượt #{run_id}")
    return {"deleted": deleted, "notice": f"Đã xóa lượt #{run_id}."}


@app.post("/api/tasks/{task_id}/runs/clear")
def api_clear_task_runs(request: Request, task_id: str):
    """Xóa TOÀN BỘ lượt đã kết thúc của chính người dùng trong 1 task (lượt đang chạy / xếp hàng được giữ lại)"""
    user = _require_api_user(request)
    _require_csrf(user, request.headers.get("X-CSRF-Token", ""))
    if task_id not in task_catalog():
        raise HTTPException(status_code=404, detail="Không tìm thấy task.")
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT id FROM runs WHERE user_id = ? AND task_id = ?
               AND status IN ('completed','failed','stopped')""",
            (user["id"], task_id),
        ).fetchall()
    deleted = run_manager.delete_runs([row["id"] for row in rows])
    db.audit(user["id"], "delete_runs", task_id, f"Xóa toàn bộ {len(deleted)} lượt")
    return {"deleted": deleted, "notice": f"Đã xóa {len(deleted)} lượt đã kết thúc." if deleted else "Không có lượt đã kết thúc nào để xóa."}


@app.post("/api/runs/{run_id}/{action}")
def api_control_run(request: Request, run_id: int, action: str):
    user = _require_api_user(request)
    _require_csrf(user, request.headers.get("X-CSRF-Token", ""))
    run = _run_access(user, run_id, "control")
    if action not in {"pause", "resume", "stop", "kill"}:
        raise HTTPException(status_code=404, detail="Thao tác không tồn tại.")
    spec = task_catalog().get(run["task_id"])
    if action == "pause" and spec and not spec.supports_pause:
        raise HTTPException(status_code=400, detail="Task này không hỗ trợ tạm dừng.")
    if action == "kill" and not user["is_admin"] and not run["suspected_hung"]:
        raise HTTPException(status_code=403, detail="Chỉ quản trị hoặc lượt nghi treo mới được ngắt cứng.")
    try:
        changed = run_manager.control(run_id, action)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"run": _run_json(changed)}


@app.get("/api/admin/runs")
def api_admin_runs(
    request: Request,
    status: str = "",
    task_id: str = "",
    user_query: str = "",
):
    user = _require_api_user(request)
    permissions.require_admin(user)
    if status and status not in {"queued", "running", "waiting_input", "paused", "stopping", "completed", "failed", "stopped"}:
        raise HTTPException(status_code=400, detail="Trạng thái lọc không hợp lệ.")
    if task_id and task_id not in task_catalog():
        raise HTTPException(status_code=400, detail="Task lọc không hợp lệ.")
    data = run_manager.list_runs(status=status, task_id=task_id, user_query=user_query.strip()[:100])
    data["runs"] = [_run_json(run) for run in data["runs"]]
    return data


@app.get("/api/admin/maintenance")
def api_admin_maintenance_status(request: Request):
    """Chuẩn bị khởi động lại: đang bật chưa, còn lượt nào đang chạy, việc hẹn giờ nào sắp tới (30 phút)"""
    from web.runner.manager import maintenance_since

    user = _require_api_user(request)
    permissions.require_admin(user)
    with db.connect() as conn:
        active = conn.execute(
            """SELECT r.id, r.task_id, r.status, u.acc FROM runs r JOIN users u ON u.id = r.user_id
               WHERE r.status IN ('running','paused','stopping','waiting_input') ORDER BY r.id"""
        ).fetchall()
    names = task_catalog()
    soon = scheduler_module.upcoming(30)
    return {
        "since": maintenance_since(),
        "active": [{"id": r["id"], "task": getattr(names.get(r["task_id"]), "name", r["task_id"]), "acc": r["acc"],
                    "status": r["status"]} for r in active],
        "upcoming": [{"time": t, "task": name, "label": label} for t, name, label in soon],
        "safe": not active and not soon,
    }


@app.post("/api/admin/maintenance")
async def api_admin_maintenance_set(request: Request):
    from web.runner.manager import set_maintenance

    user = _require_api_user(request)
    permissions.require_admin(user)
    _require_csrf(user, request.headers.get("X-CSRF-Token", ""))
    data = await request.json()
    set_maintenance(bool(data.get("on")))
    stopped = run_manager.stop_continuous_for_maintenance() if data.get("on") else []
    db.audit(user["id"], "maintenance", "", ("bật" if data.get("on") else "tắt")
             + (f" – bảo dừng lượt liên tục {', '.join(f'#{i}' for i in stopped)}" if stopped else ""))
    return api_admin_maintenance_status(request)


@app.post("/api/admin/runs/{run_id}/{action}")
def api_admin_control_run(request: Request, run_id: int, action: str):
    user = _require_api_user(request)
    permissions.require_admin(user)
    _require_csrf(user, request.headers.get("X-CSRF-Token", ""))
    target_run = _run_access(user, run_id)
    if action not in {"pause", "resume", "stop", "kill"}:
        raise HTTPException(status_code=404, detail="Thao tác không tồn tại.")
    try:
        run = run_manager.control(run_id, action)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if action in {"stop", "kill"} and target_run["user_id"] != user["id"]:
        notifications.notify(
            [target_run["user_id"]], "admin_stopped_run",
            f"Quản trị {user['acc']} đã dừng lượt #{run_id}",
            "Quản trị đã yêu cầu dừng lượt chạy của bạn.",
            f"/tasks/{target_run['task_id']}?run={run_id}", ("run", run_id),
        )
    return {"run": _run_json(run)}


@app.websocket("/ws")
async def websocket_run(websocket: WebSocket, run_id: int):
    user = _session(websocket)
    run = run_manager.get_run(run_id)
    if not user or not run or not _can_see_run(user, run):
        await websocket.close(code=4403)
        return
    await websocket.accept()
    subscriber_queue = asyncio.Queue(maxsize=250)
    loop = asyncio.get_running_loop()
    run_manager.subscribe(run_id, loop, subscriber_queue)
    try:
        await websocket.send_json({"type": "connected", "run_id": run_id})
        while True:
            try:
                message = await asyncio.wait_for(subscriber_queue.get(), timeout=20)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "heartbeat"})
            else:
                await websocket.send_json({"run_id": run_id, **message})
    except WebSocketDisconnect:
        pass
    finally:
        run_manager.unsubscribe(run_id, subscriber_queue)


@app.websocket("/ws/updates")
async def websocket_updates(websocket: WebSocket):
    user = _session(websocket)
    if not user:
        await websocket.close(code=4403)
        return
    await websocket.accept()
    subscriber_queue = asyncio.Queue(maxsize=250)
    run_manager.subscribe_user(user["id"], asyncio.get_running_loop(), subscriber_queue)
    try:
        await websocket.send_json({"type": "connected"})
        while True:
            try:
                message = await asyncio.wait_for(subscriber_queue.get(), timeout=20)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "heartbeat"})
            else:
                await websocket.send_json(message)
    except WebSocketDisconnect:
        pass
    finally:
        run_manager.unsubscribe_user(user["id"], subscriber_queue)


# ---------- Trang xem lịch trực cho NV: CÔNG KHAI, không đăng nhập (anh HuyLV 11/11 – tin ảnh lịch trôi mất trong box Vala) ----------
def _published_groups() -> list:
    with db.connect() as conn:
        groups = [dict(r) for r in conn.execute("SELECT id, name FROM groups ORDER BY id").fetchall()]
    from web import roster

    return [g for g in groups if (settings.DATA_ROOT / "groups" / str(g["id"]) / roster.TASK_ID / "published"
                                  / roster.PUBLISH_INDEX).is_file()]


@app.get("/lich-truc", response_class=HTMLResponse)
def public_roster_home():
    groups = _published_groups()
    if len(groups) == 1:
        return RedirectResponse(f"/lich-truc/{groups[0]['id']}", status_code=303)
    import html as h

    items = "".join(f'<li><a href="/lich-truc/{g["id"]}">{h.escape(g["name"])}</a></li>' for g in groups)
    return HTMLResponse(_public_roster_page("Lịch trực", f"<ul class='weeks'>{items or '<li>Chưa có lịch nào.</li>'}</ul>"))


@app.get("/lich-truc/{group_id}", response_class=HTMLResponse)
def public_roster_page(request: Request, group_id: int, k: str = ""):
    """Kho ảnh lịch đã chốt (T7–CN, ca ngày thường, lễ): lọc loại / thời gian, tìm theo tên NV (lọc ở trình duyệt).
    ?k=<mã> mở thẳng 1 lịch (link cũ)"""
    import json

    from web import roster

    index = roster.load_published(group_id)
    if not index:
        raise HTTPException(status_code=404, detail="Chưa có lịch trực nào được chốt.")
    items = []
    import task_xep_lich as xl

    gdata = config_store._entry("group", str(group_id), roster.TASK_ID)["data"]
    cfg, done = xl.clean_cfg(gdata.get(xl.CFG_KEY)), gdata.get(xl.DONE_KEY) or {}
    for key, v in index.items():
        parts = v.get("parts")
        if not parts:                   # lịch chốt trước 12/11: mục lục chỉ có tên file
            parts = []
            for f in v.get("files") or []:
                kind = "le" if v.get("kind") == "le" else "t2t6" if f.endswith("_t2t6.png") else "t7cn"
                start = v.get("sort", "")
                if kind == "t2t6":          # mục tuần cũ: sort = Thứ 7, end = Thứ 6 tuần sau
                    start = (datetime.fromisoformat(v.get("end", "")).date() - timedelta(days=4)).isoformat()
                end = (datetime.fromisoformat(start).date() + timedelta(days=1)).isoformat() if kind == "t7cn"                     else v.get("end", "")
                s, e = datetime.fromisoformat(start), datetime.fromisoformat(end)
                title = (f"Thứ 7 {s:%d/%m} – Chủ nhật {e:%d/%m/%Y}" if kind == "t7cn" else
                         f"Ca ngày thường Thứ 2 {s:%d/%m} – Thứ 6 {e:%d/%m/%Y}" if kind == "t2t6" else v.get("label", key))
                parts.append({"file": f, "type": kind, "title": title, "start": start, "end": end})
        for p in parts:
            items.append({**p, "key": key, "at": v.get("at", ""), "duty": _pub_duty(cfg, done, p["start"], p["end"]),
                          "src": f"/lich-truc/{group_id}/anh/{p['file']}?v={v.get('at', '')}"})
    items.sort(key=lambda x: (x["start"], x["type"]), reverse=True)
    user = _session(request)
    data = json.dumps({"items": items, "today": datetime.now().date().isoformat(), "k": k,
                       "can_delete": bool(user and user["is_admin"]),
                       "csrf": user["csrf_token"] if user else "", "base": f"/lich-truc/{group_id}"},
                      ensure_ascii=False).replace("</", "<\\/")
    return HTMLResponse(_public_roster_page(
        "Lịch trực Phòng 1", _PUBLIC_ROSTER_BODY, f'<script id="roster-data" type="application/json">{data}</script>'
        + _PUBLIC_ROSTER_JS, group_id=group_id, request=request))


@app.post("/lich-truc/{group_id}/xoa/{key}")
async def public_roster_delete(request: Request, group_id: int, key: str):
    """🗑 Xóa lịch lễ xếp nhầm ngay trên trang Lịch trực (anh HuyLV 19/11): bỏ chốt các ngày (Lịch đã chốt, danh sách
    ngày lễ, mốc Tự động cấu hình trực) + gỡ ảnh. Chỉ quản trị web. Lịch tuần: Chốt lại là ghi đè"""
    import task_xep_lich as xl
    from web import roster

    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    if not user["is_admin"]:            # chỉ quản trị web (anh HuyLV 19/11)
        raise HTTPException(status_code=403, detail="Chỉ quản trị web mới xóa được lịch.")

    def _work():
        item = roster.load_published(group_id).get(key)
        if not item:
            raise HTTPException(status_code=404, detail="Không còn lịch này (có thể đã xóa).")
        if item.get("kind") != "le":
            raise HTTPException(status_code=400, detail="Chỉ xóa được lịch lễ – lịch tuần thì sửa rồi ✔ Chốt lại ở Xếp lịch.")
        d0 = datetime.fromisoformat(str(item.get("sort"))).date()
        d1 = datetime.fromisoformat(str(item.get("end") or item.get("sort"))).date()
        dates = [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]
        plan = {"title": str(item.get("label") or key).replace("Lịch trực lễ ", "", 1),
                "days": [{"date": d.isoformat()} for d in dates]}
        with roster.runtime(user["id"], group_id, f"Xóa lịch lễ {plan['title']}"):
            return {"notice": _holiday_drop(user, group_id, xl.load_cfg(), plan, dates)}

    return await asyncio.to_thread(_work)


@app.get("/lich-truc/{group_id}/anh/{name}")
def public_roster_image(group_id: int, name: str):
    from web import roster

    index = roster.load_published(group_id)
    if not any(name in (v.get("files") or []) for v in index.values()):     # chỉ ảnh có trong mục lục (không đọc file khác)
        raise HTTPException(status_code=404, detail="Không có ảnh này.")
    return FileResponse(roster.publish_dir(group_id) / name, media_type="image/png",
                        headers={"Cache-Control": "public, max-age=300"})


# ---------- Tab "Số liệu HTKH Thứ 7" (thay Google Sheet 'SL HTKH' – anh HuyLV 16/11): ai cũng xem / tải ảnh / Excel,
# sửa: người đăng nhập PPC là quản trị hoặc có quyền dùng task Số liệu HTKH Thứ 7 trong nhóm ----------
def _thu7_group(group_id):
    with db.connect() as conn:
        group = conn.execute("SELECT id, name FROM groups WHERE id = ?", (group_id,)).fetchone()
    if not group:
        raise HTTPException(status_code=404, detail="Không có nhóm này.")
    return dict(group)


def _thu7_can_edit(user, group_id, task_id="thong_ke_thu7") -> bool:
    if not user:
        return False
    if user["is_admin"]:
        return True
    with db.connect() as conn:
        return conn.execute(
            "SELECT 1 FROM member_task_perms WHERE user_id = ? AND group_id = ? AND task_id = ? AND can_use = 1 LIMIT 1",
            (user["id"], group_id, task_id)).fetchone() is not None


def _sheet_import_note(kind, group_id) -> str:
    """Lần đầu mở tab: tự nhập dữ liệu cũ từ Google Sheet (chạy nền) – lỗi không làm hỏng trang"""
    try:
        from web import sheet_import

        return sheet_import.status_text(kind, group_id)
    except Exception:
        logging.getLogger("ppc_web").exception("Không bắt đầu được việc nhập Google Sheet (%s)", kind)
        return ""


@app.get("/lich-truc/{group_id}/so-lieu-thu7", response_class=HTMLResponse)
def public_thu7_page(request: Request, group_id: int):
    import json

    from web import thu7_store

    _thu7_group(group_id)
    user = _session(request)
    items = []
    for day_iso, rec in sorted(thu7_store.load(group_id).items(), reverse=True):
        day = datetime.fromisoformat(day_iso).date()
        items.append({"day": day_iso, "title": f"Thứ 7 {day:%d/%m/%Y}", "html": thu7_store.block_html(day, rec),
                      "helper": thu7_store.helper_html(rec), "rate": thu7_store.rate_text(thu7_store.day_rate(rec)),
                      "meta": f"Cập nhật {rec.get('updated_at', '')}" + (f" · {rec['updated_by']}" if rec.get("updated_by") else ""),
                      "log": (rec.get("log") or [])[-10:][::-1], "shifts": rec["shifts"], "note": rec.get("note") or ""})
    data = json.dumps({"items": items, "can_edit": _thu7_can_edit(user, group_id), "logged_in": bool(user),
                       "csrf": user["csrf_token"] if user else "", "fields": thu7_store.FIELD_LABELS,
                       "base": f"/lich-truc/{group_id}/so-lieu-thu7"}, ensure_ascii=False).replace("</", "<\\/")
    return HTMLResponse(_public_roster_page(
        "Số liệu HTKH Thứ 7", _THU7_BODY, f'<script id="thu7-data" type="application/json">{data}</script>' + _THU7_JS,
        group_id=group_id, active="thu7", request=request, sub=" · ".join(filter(None, (
            "Số liệu hỗ trợ khách hàng ngày Thứ 7 · tool tự lưu sáng Thứ 2, sửa tay được", _sheet_import_note("thu7", group_id))))))


@app.post("/lich-truc/{group_id}/so-lieu-thu7/{day}")
async def public_thu7_save(request: Request, group_id: int, day: str):
    from web import thu7_store

    _thu7_group(group_id)
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    if not _thu7_can_edit(user, group_id):
        raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền dùng task Số liệu HTKH Thứ 7 của nhóm này.")
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu gửi lên không hợp lệ.")
        thu7_store.apply_edit(group_id, day, payload, user["acc"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"ok": True}


@app.get("/lich-truc/{group_id}/so-lieu-thu7/{name}")
def public_thu7_file(group_id: int, name: str):
    """{ngày}.png = ảnh bảng, {ngày}.xlsx = Excel 1 Thứ 7, tat-ca.xlsx = Excel mọi Thứ 7"""
    from fastapi.responses import Response

    from web import thu7_store

    _thu7_group(group_id)
    data = thu7_store.load(group_id)
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if name == "tat-ca.xlsx":
        items = [(datetime.fromisoformat(k).date(), v) for k, v in data.items()]
        return Response(thu7_store.to_xlsx(items), media_type=xlsx,
                        headers={"Content-Disposition": 'attachment; filename="So_lieu_HTKH_Thu7.xlsx"'})
    stem, _dot, ext = name.rpartition(".")
    if stem not in data or ext not in ("png", "xlsx"):
        raise HTTPException(status_code=404, detail="Không có số liệu Thứ 7 này.")
    day = datetime.fromisoformat(stem).date()
    filename = f"So_lieu_Thu7_{day:%d_%m_%Y}.{ext}"
    if ext == "xlsx":
        return Response(thu7_store.to_xlsx([(day, data[stem])]), media_type=xlsx,
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    return FileResponse(thu7_store.cached_png(group_id, stem), media_type="image/png", filename=filename,
                        headers={"Cache-Control": "no-cache"})


# ---------- Tab "Số liệu trực Lễ" (anh HuyLV 26/11): số liệu các đợt lễ đã lưu ở Xếp lịch → Lịch trực Lễ mục 5.
# Ai cũng XEM (không sửa): lọc năm / loại lễ / tên NV, theo giờ, theo người, so cùng đợt năm trước – vẽ ở truc_le.js ----------
_HOL_KINDS = (("Tết Dương lịch", ("dương lịch", "01/01")), ("Tết Nguyên đán", ("tết",)),
              ("Giỗ Tổ Hùng Vương", ("giỗ", "hùng")), ("30/4 - 1/5", ("30/4", "1/5")), ("Quốc khánh 2/9", ("2/9", "quốc khánh")))


def _hol_kind(period) -> str:
    text = f"{period.get('name') or ''} {period.get('title') or ''}".lower()
    return next((k for k, keys in _HOL_KINDS if any(x in text for x in keys)), "Lễ khác")


def _hol_public_periods(group_id) -> tuple:
    import task_xep_lich as xl
    from web import common_config, roster

    gdata = config_store._entry("group", str(group_id), roster.TASK_ID)["data"]
    stats = gdata.get(xl.HOLSTATS_KEY) if isinstance(gdata.get(xl.HOLSTATS_KEY), dict) else {}
    out = []
    for pid, p in stats.items():
        days = [r for r in p.get("days") or [] if isinstance(r, dict) and r.get("date")]
        if not days:
            continue
        rows = []
        for r in days:
            br = {xl.BRANCH_PHONE.get(b, b): {k: int(v.get(k) or 0) for k in ("total", "cdu", "nhay", "du")}
                  for b, v in (r.get("branches") or {}).items()}
            rows.append({"date": r["date"], "lunar": r.get("lunar", ""), "queues": r.get("queues", ""), "br": br,
                         "hourly": {h: {k: int(v.get(k) or 0) for k in ("total", "cdu", "nhay", "du")}
                                    for h, v in (r.get("hourly") or {}).items()},
                         "nghe": list(r.get("nghe") or []), "goi": list(r.get("goi") or []),
                         "p2": [x.get("acc", "") for x in r.get("p2") or [] if isinstance(x, dict)],
                         "xl": r.get("xl"), "du_by": r.get("du_by"), "xl_by": r.get("xl_by")})
        rows.sort(key=lambda x: x["date"])
        out.append({"id": pid, "title": p.get("title") or pid, "kind": _hol_kind(p), "year": int(rows[-1]["date"][:4]),
                    "run_at": p.get("run_at", ""), "staff_source": p.get("staff_source", ""), "days": rows})
    out.sort(key=lambda x: x["days"][0]["date"], reverse=True)
    try:
        cc = common_config.load(group_id)
        names = {p["acc"].lower(): p["name"] for p in cc["staff"] if p.get("acc") and p.get("name")}
        threshold = float(cc["rate"].get("threshold") or 95)
    except Exception:
        names, threshold = {}, 95.0
    return out, names, threshold


@app.get("/lich-truc/{group_id}/so-lieu-truc-le", response_class=HTMLResponse)
def public_hol_stats_page(request: Request, group_id: int):
    import json

    _thu7_group(group_id)
    periods, names, threshold = _hol_public_periods(group_id)
    user = _session(request)
    data = json.dumps({"periods": periods, "names": names, "threshold": threshold, "me": user["acc"] if user else "",
                       "base": f"/lich-truc/{group_id}/so-lieu-truc-le"}, ensure_ascii=False).replace("</", "<\\/")
    return HTMLResponse(_public_roster_page(
        "Số liệu trực Lễ", '<div id="hl-root"></div>',
        f'<script id="hl-data" type="application/json">{data}</script>'
        '<link rel="stylesheet" href="/static/truc_le.css?v=4"><script src="/static/truc_le.js?v=3"></script>',
        group_id=group_id, active="le", request=request,
        sub="Cuộc gọi, tỷ lệ đáp ứng, xử lý của từng đợt lễ · theo giờ · theo người · so với năm trước"))


@app.get("/lich-truc/{group_id}/so-lieu-truc-le/{pid}.xlsx")
def public_hol_stats_excel(group_id: int, pid: str):
    import tempfile

    from fastapi.responses import Response

    import task_xep_lich as xl
    from web import roster

    _thu7_group(group_id)
    stats = config_store._entry("group", str(group_id), roster.TASK_ID)["data"].get(xl.HOLSTATS_KEY) or {}
    period = stats.get(pid) if isinstance(stats, dict) else None
    if not period:
        raise HTTPException(status_code=404, detail="Không có số liệu đợt lễ này.")
    with tempfile.TemporaryDirectory() as tmp:
        path = xl.export_holiday_report(period, str(Path(tmp) / "So_lieu_truc_le.xlsx"))
        body = Path(path).read_bytes()
    return Response(body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="So_lieu_truc_le_{pid}.xlsx"'})


# ---------- Tab "Số liệu đầu ngày" (anh HuyLV 17/11): nội dung tin Báo cáo đầu ngày từng ngày – task Báo cáo đầu ngày tự
# lưu, task KPI tháng đọc ở đây thay vì Vala. Chỉ Quản trị (admin web) xem / sửa ----------
_WEEKDAY_VI = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật")


def _ngay_admin(user):
    if not user or not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Tab Số liệu đầu ngày chỉ dành cho Quản trị.")
    return user


@app.get("/lich-truc/{group_id}/so-lieu-dau-ngay", response_class=HTMLResponse)
def public_ngay_page(request: Request, group_id: int):
    import json

    from web import ngay_store

    _thu7_group(group_id)
    user = _session(request)
    if not user:
        return RedirectResponse("/login", status_code=303)
    _ngay_admin(user)
    try:
        note = ngay_store.backfill_from_runs(group_id)      # lần đầu: lấy các lượt Báo cáo đầu ngày cũ trên máy chủ
    except Exception:
        logging.getLogger("ppc_web").exception("Không lấy được số liệu đầu ngày từ lượt cũ (nhóm %s)", group_id)
        note = "⚠ Chưa lấy được số liệu từ các lượt cũ (xem server.log)"
    items = []
    for day_iso, rec in sorted(ngay_store.load(group_id).items(), reverse=True):
        day = datetime.fromisoformat(day_iso).date()
        items.append({"day": day_iso, "title": f"{_WEEKDAY_VI[day.weekday()]} {day:%d/%m/%Y}", "text": rec.get("text") or "",
                      "edited": bool(rec.get("edited")),
                      "meta": f"Cập nhật {rec.get('updated_at', '')}" + (f" · {rec['updated_by']}" if rec.get("updated_by") else ""),
                      "log": (rec.get("log") or [])[-10:][::-1]})
    data = json.dumps({"items": items, "csrf": user["csrf_token"], "base": f"/lich-truc/{group_id}/so-lieu-dau-ngay"},
                      ensure_ascii=False).replace("</", "<\\/")
    return HTMLResponse(_public_roster_page(
        "Số liệu đầu ngày", _NGAY_BODY, f'<script id="ngay-data" type="application/json">{data}</script>' + _NGAY_JS,
        group_id=group_id, active="ngay", request=request, sub=" · ".join(filter(None, (
            "Nội dung tin Báo cáo số liệu HTKH đầu ngày · tool tự lưu mỗi lượt · Báo cáo KPI tháng đọc ở đây · chỉ Quản trị thấy", note)))))


@app.post("/lich-truc/{group_id}/so-lieu-dau-ngay/{day}")
async def public_ngay_save(request: Request, group_id: int, day: str):
    from web import ngay_store

    _thu7_group(group_id)
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    _ngay_admin(user)
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu gửi lên không hợp lệ.")
        ngay_store.apply_edit(group_id, day, payload.get("text"), user["acc"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"ok": True}


# ---------- Tab "Tổng hợp NS Phòng 1" (thay Google Sheet 'TH NS PHONG 1' – anh HuyLV 16/11): ai cũng xem / tải ảnh / Excel,
# sửa: người đăng nhập PPC là quản trị hoặc có quyền dùng task Báo cáo đầu ngày trong nhóm (task đọc bảng này) ----------
_NS_TASK = "bao_cao_ngay"


def _ns_staff_names(group_id) -> list:
    """Gợi ý tên khi chọn người nghỉ / tăng cường KD: acc trong bảng Nhân sự chung (trừ người đã nghỉ việc)"""
    from web import common_config

    try:
        data = {**config_store._entry("system", config_store.SYSTEM_SCOPE_ID, common_config.COMMON_TASK)["data"],
                **config_store._entry("group", str(group_id), common_config.COMMON_TASK)["data"]}
        return sorted({str(p.get("acc")).strip() for p in data.get(common_config.STAFF_KEY) or []
                       if isinstance(p, dict) and str(p.get("acc") or "").strip() and p.get("status") != "left"},
                      key=str.lower)
    except Exception:
        return []


@app.get("/lich-truc/{group_id}/tong-hop-ns", response_class=HTMLResponse)
def public_ns_page(request: Request, group_id: int, m: str = ""):
    """?m=YYYY-MM: tháng đang xem (mặc định tháng của ngày mới nhất)"""
    import json

    from web import ns_store

    _thu7_group(group_id)
    try:
        ns_store.ensure_day(group_id, datetime.now().date(), by="tool")     # bộ hẹn giờ chưa kịp tạo (06:00) -> tạo luôn
    except Exception:
        logging.getLogger("ppc_web").exception("Không tự tạo được bảng nhân sự hôm nay")
    user = _session(request)
    data = ns_store.load(group_id)
    months = sorted({k[:7] for k in data}, reverse=True)
    month = m if m in months else (months[0] if months else "")
    items = []
    for day_iso in sorted((k for k in data if k.startswith(month)), reverse=True):
        rec, day = data[day_iso], datetime.fromisoformat(day_iso).date()
        items.append({"day": day_iso, "title": f"{['Thứ 2', 'Thứ 3', 'Thứ 4', 'Thứ 5', 'Thứ 6', 'Thứ 7', 'CN'][day.weekday()]}"
                      f" {day:%d/%m/%Y}", "html": ns_store.table_html(day, rec), "rows": rec["rows"],
                      "off": rec.get("off") or [], "kd": rec.get("kd") or [], "source": rec.get("source", ""),
                      "edited": bool(rec.get("edited")),
                      "meta": f"Cập nhật {rec.get('updated_at', '')}" + (f" · {rec['updated_by']}" if rec.get("updated_by") else ""),
                      "log": (rec.get("log") or [])[-10:][::-1]})
    can_edit = _thu7_can_edit(user, group_id, _NS_TASK)
    payload = json.dumps({"items": items, "months": months, "month": month, "can_edit": can_edit, "logged_in": bool(user),
                          "csrf": user["csrf_token"] if user else "", "groups": ns_store.GROUPS, "cols": ns_store.COLS,
                          "total_cols": ns_store.TOTAL_COLS, "names": _ns_staff_names(group_id) if can_edit else [],
                          "today": datetime.now().date().isoformat(), "base": f"/lich-truc/{group_id}/tong-hop-ns"},
                         ensure_ascii=False).replace("</", "<\\/")
    return HTMLResponse(_public_roster_page(
        "Tổng hợp NS Phòng 1", _NS_BODY, f'<script id="ns-data" type="application/json">{payload}</script>' + _NS_JS,
        group_id=group_id, active="ns", request=request,
        sub=" · ".join(filter(None, ("Nhân sự Phòng 1 theo ngày · tool tự tạo bảng mỗi ngày làm việc (Thứ 7 theo lịch đã chốt), "
                                     "sửa tay được", _sheet_import_note("ns", group_id))))))


@app.post("/lich-truc/{group_id}/tong-hop-ns/{day}")
async def public_ns_save(request: Request, group_id: int, day: str):
    from web import ns_store

    _thu7_group(group_id)
    user = _require_api_user(request)
    await _require_api_csrf(request, user)
    if not _thu7_can_edit(user, group_id, _NS_TASK):
        raise HTTPException(status_code=403, detail="Bạn chưa được cấp quyền dùng task Báo cáo đầu ngày của nhóm này.")
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu gửi lên không hợp lệ.")
        ns_store.apply_edit(group_id, day, payload, user["acc"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"ok": True}


@app.get("/lich-truc/{group_id}/tong-hop-ns/{name}")
def public_ns_file(group_id: int, name: str):
    """{ngày}.png = ảnh bảng, {ngày}.xlsx = Excel 1 ngày, thang-YYYY-MM.xlsx = cả tháng, tat-ca.xlsx = mọi ngày"""
    from fastapi.responses import Response

    from web import ns_store

    _thu7_group(group_id)
    data = ns_store.load(group_id)
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

    def excel(keys, filename):
        items = [(datetime.fromisoformat(k).date(), data[k]) for k in keys]
        return Response(ns_store.to_xlsx(items), media_type=xlsx,
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})
    if name == "tat-ca.xlsx":
        return excel(list(data), "Tong_hop_NS_Phong1.xlsx")
    month = re.fullmatch(r"thang-(\d{4}-\d{2})\.xlsx", name)
    if month:
        return excel([k for k in data if k.startswith(month.group(1))], f"Tong_hop_NS_{month.group(1)}.xlsx")
    stem, _dot, ext = name.rpartition(".")
    if stem not in data or ext not in ("png", "xlsx"):
        raise HTTPException(status_code=404, detail="Không có bảng nhân sự ngày này.")
    day = datetime.fromisoformat(stem).date()
    if ext == "xlsx":
        return excel([stem], f"Tong_hop_NS_{day:%d_%m_%Y}.xlsx")
    return FileResponse(ns_store.cached_png(group_id, stem), media_type="image/png",
                        filename=f"Tong_hop_NS_{day:%d_%m_%Y}.png", headers={"Cache-Control": "no-cache"})


# ---------- Tab "Chấm công" (thay Google Sheet 'Chấm công' – anh HuyLV 16/11): mọi NV xem + chấm công / giờ làm thêm / care chat
# KHÔNG cần đăng nhập (tự chọn 'Tôi là …', ghi lịch sử); Số lỗi + lý do: chỉ người đăng nhập PPC ----------
def _cc_staff(group_id):
    """NV Phòng 1 đang làm ([{acc, group}]) + acc đã nghỉ việc – từ bảng Nhân sự chung (để tạo tuần mới)"""
    from web import cham_cong_store as cc, common_config

    try:
        data = {**config_store._entry("system", config_store.SYSTEM_SCOPE_ID, common_config.COMMON_TASK)["data"],
                **config_store._entry("group", str(group_id), common_config.COMMON_TASK)["data"]}
        people = [p for p in data.get(common_config.STAFF_KEY) or [] if isinstance(p, dict) and str(p.get("acc") or "").strip()]
    except Exception:
        return [], []
    active = [{"acc": str(p["acc"]).strip(), "group": cc.WORK_LABEL.get((p.get("groups") or [""])[0], "")}
              for p in people if p.get("status") != "left" and p.get("dept", "p1") == "p1"]
    return active, [str(p["acc"]).strip() for p in people if p.get("status") == "left"]


def cc_prepare_weeks(group_id, day=None) -> list:
    """Tạo tuần Chấm công hiện tại + từ Thứ 5: tạo sẵn tuần mới (bắt đầu Thứ 6 hôm sau) để NV chấm ngay sáng Thứ 6
    (anh HuyLV 16/11). Gọi khi mở tab + hẹn giờ 06:00 Thứ 5 (web/scheduler.py) -> [khóa tuần]"""
    from web import cham_cong_store as cc

    day = day or datetime.now().date()
    keys = [cc.week_key(day)]
    if day.weekday() == 3:
        keys.append(cc.week_key(day + timedelta(days=1)))
    active, left = _cc_staff(group_id)
    for key in keys:
        cc.ensure_week(group_id, key, active, left)
    return keys


def _cc_week_json(week):
    if not week:
        return None
    return {**week, "log": [{k: v for k, v in x.items() if k != "ip"} for x in week.get("log") or []]}    # không lộ IP


@app.get("/lich-truc/{group_id}/cham-cong", response_class=HTMLResponse)
def public_cc_page(request: Request, group_id: int, w: str = "", view: str = "", a: str = "", b: str = ""):
    import json

    from web import cham_cong_store as cc

    _thu7_group(group_id)
    user = _session(request)
    note = _sheet_import_note("cc", group_id)
    today_key = cc.week_key(datetime.now().date())
    if not note:            # đang nhập dữ liệu cũ thì chưa tạo tuần mới (kẻo tuần này trên Sheet bị bỏ qua)
        cc_prepare_weeks(group_id)
    data = cc.load(group_id)
    keys = sorted(data, reverse=True)
    key = w if w in data else (today_key if today_key in data else (keys[0] if keys else ""))
    summary = None
    if view == "tong" and keys:
        b = b if b in data else keys[0]
        a = a if a in data and a <= b else (keys[min(3, len(keys) - 1)] if keys[min(3, len(keys) - 1)] <= b else b)
        s_keys, rows = cc.summary(data, a, b)
        summary = {"keys": s_keys, "rows": rows}
    payload = json.dumps({
        "keys": [[k, cc.week_title(k)] for k in keys], "key": key, "today_key": today_key, "week": _cc_week_json(data.get(key)),
        "view": view, "a": a, "b": b, "summary": summary, "logged_in": bool(user), "csrf": user["csrf_token"] if user else "",
        "user_acc": user["acc"] if user else "", "is_admin": bool(user and user["is_admin"]), "days": cc.DAYS, "att_cols": cc.ATT_COLS,
        "ot_cols": [[c, cc.OT_LABELS[c]] for c in cc.OT_COLS], "rota_days": cc.ROTA_DAYS, "fine": cc.FINE,
        "base": f"/lich-truc/{group_id}/cham-cong"}, ensure_ascii=False).replace("</", "<\\/")
    return HTMLResponse(_public_roster_page(
        "Chấm công Phòng 1", _CC_BODY, f'<script id="cc-data" type="application/json">{payload}</script>' + _CC_JS,
        group_id=group_id, active="cc", request=request, sub=" · ".join(filter(None, (
            "Chấm công, giờ làm thêm, care chat theo tuần (Thứ 6 → Thứ 5) · mọi NV tự sửa, lưu ngay từng ô", note)))))


@app.post("/lich-truc/{group_id}/cham-cong-tuan-moi")
def public_cc_new_week(request: Request, group_id: int):
    """Nút '+ Tạo tuần mới' (chỉ Quản trị, đúng mã CSRF): tạo tuần kế tiếp tuần mới nhất đã có (tối đa 4 tuần tới)"""
    from web import cham_cong_store as cc

    _thu7_group(group_id)
    user = _session(request)
    token = request.headers.get("X-CSRF-Token", "")
    if not (user and user["is_admin"] and token and secrets.compare_digest(user["csrf_token"], token)):
        raise HTTPException(status_code=403, detail="Chỉ Quản trị (đăng nhập PPC) được tạo tuần mới.")
    key = cc.next_key(cc.load(group_id))
    if cc.week_start(key) > datetime.now().date() + timedelta(days=28):
        raise HTTPException(status_code=400, detail=f"Đã có tuần tới {cc.week_title(max(cc.load(group_id)))} – không tạo trước quá 4 tuần.")
    active, left = _cc_staff(group_id)
    cc.ensure_week(group_id, key, active, left)
    return {"ok": True, "key": key, "title": cc.week_title(key)}


@app.post("/lich-truc/{group_id}/cham-cong/{key}")
async def public_cc_save(request: Request, group_id: int, key: str):
    """Không cần đăng nhập. Người đăng nhập PPC (đúng mã CSRF) mới sửa được Số lỗi / lý do"""
    from web import cham_cong_store as cc

    _thu7_group(group_id)
    user = _session(request)
    token = request.headers.get("X-CSRF-Token", "")
    logged_in = bool(user and token and secrets.compare_digest(user["csrf_token"], token))
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu gửi lên không hợp lệ.")
        week = cc.save_changes(group_id, key, payload.get("changes"), payload.get("by"),
                               request.client.host if request.client else "", logged_in)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"ok": True, "week": _cc_week_json(week)}


@app.get("/lich-truc/{group_id}/cham-cong/{name}")
def public_cc_file(group_id: int, name: str, a: str = "", b: str = ""):
    """{tuần}.json = số liệu tuần (tải lại khi người khác sửa), {tuần}.xlsx = Excel tuần, tong.xlsx?a=&b= = tổng giờ làm thêm"""
    from fastapi.responses import Response

    from web import cham_cong_store as cc

    _thu7_group(group_id)
    data = cc.load(group_id)
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    if name == "tong.xlsx":
        if a not in data or b not in data:
            raise HTTPException(status_code=404, detail="Chọn tuần bắt đầu / kết thúc.")
        return Response(cc.summary_xlsx(data, a, b), media_type=xlsx,
                        headers={"Content-Disposition": f'attachment; filename="Tong_gio_lam_them_{a}_{b}.xlsx"'})
    stem, _dot, ext = name.rpartition(".")
    if stem not in data or ext not in ("json", "xlsx"):
        raise HTTPException(status_code=404, detail="Không có tuần này.")
    if ext == "json":
        return _cc_week_json(data[stem])
    return Response(cc.week_xlsx(stem, data[stem]), media_type=xlsx,
                    headers={"Content-Disposition": f'attachment; filename="Cham_cong_{stem}.xlsx"'})


# ---------- Tab "Đăng ký trực" (trực lễ / Tết – anh HuyLV 16/11): mỗi danh sách 1 cột acc, tiêu đề tự đặt;
# người quản lý (đăng nhập PPC, quyền Xếp lịch trực) tạo / Mở / Khóa; NV không cần đăng nhập, điền khi đang Mở ----------
def _dk_manager(request, group_id, check_csrf=False) -> bool:
    user = _session(request)
    if check_csrf:
        token = request.headers.get("X-CSRF-Token", "")
        if not (user and token and secrets.compare_digest(user["csrf_token"], token)):
            return False
    return _thu7_can_edit(user, group_id, "xep_lich")


def _dk_admin(request, check_csrf=False) -> bool:
    """Bảng lịch trực + xóa hẳn danh sách: CHỈ admin web (anh HuyLV 19/11)"""
    user = _session(request)
    if check_csrf:
        token = request.headers.get("X-CSRF-Token", "")
        if not (user and token and secrets.compare_digest(user["csrf_token"], token)):
            return False
    return bool(user and user["is_admin"])


def _dk_json(data, manager=False, admin=False):
    """Không gửi lịch sử (có IP) ra trang công khai; NV không thấy danh sách / bảng lịch trực đã lưu trữ"""
    out = []
    for x in data["lists"]:
        if not (manager or not x.get("archived")):
            continue
        if x.get("table") and x["table"].get("archived") and not admin:
            x = {k: v for k, v in x.items() if k != "table"}
        out.append(x)
    return {"lists": out}


@app.get("/lich-truc/{group_id}/dang-ky-truc", response_class=HTMLResponse)
def public_dk_page(request: Request, group_id: int):
    import json

    from web import truc_le_store as dk

    _thu7_group(group_id)
    user = _session(request)
    manager, admin = _dk_manager(request, group_id), _dk_admin(request)
    payload = json.dumps({
        "data": _dk_json(dk.load(group_id), manager, admin), "manager": manager, "admin": admin, "csrf": user["csrf_token"] if user else "",
        "staff": [s["acc"] for s in _cc_staff(group_id)[0]], "base": f"/lich-truc/{group_id}/dang-ky-truc"},
        ensure_ascii=False).replace("</", "<\\/")
    return HTMLResponse(_public_roster_page(
        "Đăng ký trực lễ", _DK_BODY, f'<script id="dk-data" type="application/json">{payload}</script>' + _DK_JS,
        group_id=group_id, active="dk", request=request, sub="Danh sách đang Mở: gõ acc của bạn rồi bấm Đăng ký · đã Khóa thì không đăng ký thêm được · dữ liệu được giữ để xếp lịch trực Lễ"))


@app.post("/lich-truc/{group_id}/dang-ky-truc")
async def public_dk_save(request: Request, group_id: int):
    from web import truc_le_store as dk

    _thu7_group(group_id)
    try:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu gửi lên không hợp lệ.")
        list_id = payload.get("id")
        list_id = list_id if isinstance(list_id, int) else None
        op, ip = str(payload.get("op") or ""), request.client.host if request.client else ""
        manager = _dk_manager(request, group_id, check_csrf=True)
        admin = _dk_admin(request, check_csrf=True)
        pushed = ""
        if op == "delete" or op.startswith("t_"):
            if not admin:
                raise ValueError("Chỉ Quản trị web (đăng nhập PPC) được sửa bảng lịch trực / xóa hẳn danh sách.")
            if op == "t_final":         # Chốt = đưa sang Lịch trực lễ (nháp) TRƯỚC, đưa không được thì không chốt
                tb = dk.find_table(group_id, list_id)
                if not tb or tb.get("final") or tb.get("archived"):
                    raise ValueError("Bảng không có / đã chốt / đã lưu trữ – tải lại trang.")
                value = payload.get("value") if isinstance(payload.get("value"), dict) else {}
                pushed = await asyncio.to_thread(_dk_push_holiday, _session(request), group_id, tb, bool(value.get("replace")))
            data = dk.apply_table(group_id, op, list_id, payload.get("value"), ip)
        else:
            data = dk.apply(group_id, op, list_id, payload.get("value"), manager, ip)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    return {"ok": True, "data": _dk_json(data, manager, admin), "pushed": pushed}


def _dk_push_holiday(user, group_id, tb, replace_ok) -> str:
    """✔ Chốt bảng Đăng ký trực -> kế hoạch 'đã xếp tên' của tab Lịch trực lễ (NHÁP – phân việc + Chốt bên đó), anh HuyLV 19/11.
    Đi đúng đường import file: xuất Excel của bảng rồi đọc bằng parse_holiday_file. Chặn nếu các ngày đã chốt bên Lịch trực lễ;
    đang có đợt KHÁC chưa trực xong -> 409 hỏi lại (replace_ok=True mới thay). -> câu thông báo"""
    import task_xep_lich as xl
    from web import roster, truc_le_store as dk

    tmp = roster.data_dir(group_id) / f"_dk_push_{uuid.uuid4().hex}.xlsx"
    tmp.write_bytes(dk.table_xlsx(tb))
    try:
        blocks = xl.parse_holiday_file(str(tmp))
    finally:
        tmp.unlink(missing_ok=True)
    block = blocks[0] if len(blocks) == 1 else None
    if not block or block.get("mode") != "assigned":
        raise ValueError("Bảng chưa có tên NV nào (hoặc tên ca không nhận ra: cần 'Ca 3…', 'Ca 4…', 'Dự phòng') – chưa chốt được.")
    days = block["days"]
    new_days = {x["date"] for x in days}
    with roster.runtime(user["id"], group_id, f"Đưa bảng lịch trực '{tb['title']}' sang Lịch trực lễ"):
        if xl.load_holiday_finalized({"days": days}):
            raise ValueError("Bên Lịch trực lễ đã CHỐT các ngày này – bỏ chốt bên đó trước rồi mới chốt lại bảng.")
        old = xl.load_holiday_plan()
        old_days = {x["date"] for x in (old or {}).get("days") or []}
        today = datetime.now().date().isoformat()
        if old_days and not (old_days & new_days) and max(old_days) >= today and not replace_ok:
            raise HTTPException(status_code=409, detail=f"Lịch trực lễ đang có đợt '{old.get('title', '')}' chưa trực xong"
                                                        f" – thay bằng bảng '{tb['title']}'? (lịch đã chốt của đợt cũ vẫn giữ)")
        xl.save_holiday_plan({"title": tb["title"], "source": f"Bảng Đăng ký trực '{tb['title']}'"[:200],
                              "days": days, "mode": "assigned"})
        added = xl.sync_holidays([datetime.strptime(x["date"], "%Y-%m-%d").date() for x in days])
    db.audit(user["id"], "dk_push_holiday", str(group_id), f"Bảng '{tb['title']}' -> Lịch trực lễ (nháp): {', '.join(sorted(new_days))}")
    return ("Đã đưa sang Lịch trực lễ (nháp) – vào task Xếp lịch trực → 🎆 Lịch trực Lễ để phân việc và chốt."
            + (f" Thêm ngày lễ: {', '.join(added)}." if added else "")
            + (f" Lưu ý: {'; '.join(block.get('notes') or [])}." if block.get("notes") else ""))


@app.get("/lich-truc/{group_id}/dang-ky-truc/bang/{name}")
def public_dk_table_file(request: Request, group_id: int, name: str):
    """{id danh sách}.png = ảnh bảng lịch trực, {id}.xlsx = Excel đúng mẫu lịch trực lễ (import vào Lịch trực lễ được)"""
    from fastapi.responses import Response

    from web import truc_le_store as dk

    _thu7_group(group_id)
    stem, _dot, ext = name.rpartition(".")
    tb = dk.find_table(group_id, int(stem)) if stem.isdigit() and ext in ("png", "xlsx") else None
    if not tb or (tb.get("archived") and not _dk_admin(request)):
        raise HTTPException(status_code=404, detail="Không có bảng lịch trực này.")
    fname = f"Lich_truc_{tb['days'][0]}_{datetime.now():%H%M%S}.{ext}"
    if ext == "xlsx":
        return Response(dk.table_xlsx(tb), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        headers={"Content-Disposition": f'attachment; filename="{fname}"'})
    try:
        path = dk.cached_png(group_id, int(stem))
    except Exception as exc:
        logging.getLogger("ppc_web").exception("Không dựng được ảnh bảng lịch trực")
        raise HTTPException(status_code=500, detail=f"Không dựng được ảnh: {(str(exc).splitlines() or ['?'])[0][:200]}") from exc
    return FileResponse(path, media_type="image/png", filename=fname, headers={"Cache-Control": "no-cache"})


def _public_roster_page(title, content, script="", group_id=None, active="lich",
                        sub="Ảnh lịch trực đã chốt · tự cập nhật mỗi lần chốt lịch", request=None) -> str:
    tabs = ""
    if group_id is not None:        # thanh tab: Lịch trực | Số liệu HTKH Thứ 7 (anh HuyLV 16/11)
        links = (("lich", f"/lich-truc/{group_id}", "Lịch trực"), ("thu7", f"/lich-truc/{group_id}/so-lieu-thu7", "Số liệu HTKH Thứ 7"),
                 ("le", f"/lich-truc/{group_id}/so-lieu-truc-le", "Số liệu trực Lễ"),
                 ("ns", f"/lich-truc/{group_id}/tong-hop-ns", "Tổng hợp NS Phòng 1"),
                 ("cc", f"/lich-truc/{group_id}/cham-cong", "Chấm công"),
                 ("dk", f"/lich-truc/{group_id}/dang-ky-truc", "Đăng ký trực"))
        user = _session(request) if request is not None else None
        if user and user["is_admin"]:     # tab Số liệu đầu ngày: chỉ Quản trị (anh HuyLV 17/11)
            links += (("ngay", f"/lich-truc/{group_id}/so-lieu-dau-ngay", "Số liệu đầu ngày"),)
        tabs = '<nav class="tabs">' + "".join(
            f'<a href="{href}"' + (' aria-current="page"' if key == active else "") + f">{text}</a>"
            for key, href, text in links) + "</nav>"
    return (f'<!doctype html><html lang="vi"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>'
            f'{_THEME_HEAD}<style>{_PUBLIC_ROSTER_CSS}</style></head><body><main><header class="top"><h1>{title}</h1>'
            f'<p class="sub">{sub}</p>{_THEME_BTN}</header>{tabs}'
            f'{content}</main>{script}</body></html>')


_THEME_HEAD = """<script>(function () { var t = "";
  try { t = localStorage.getItem("ppc-web-theme") || ""; } catch (e) {}
  if (t !== "light" && t !== "dark") t = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  document.documentElement.dataset.theme = t; })();</script>"""
_THEME_BTN = """<button class="theme-tg" type="button" id="theme-tg" aria-label="Đổi giao diện sáng / tối"></button>
<script>(function () { var b = document.getElementById("theme-tg"), r = document.documentElement;
  var show = function () { var d = r.dataset.theme === "dark"; b.textContent = d ? "☀ Nền sáng" : "🌙 Nền tối"; b.setAttribute("aria-pressed", String(d)); };
  b.onclick = function () { r.dataset.theme = r.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("ppc-web-theme", r.dataset.theme); } catch (e) {} show(); };
  show(); })();
// Chrome download manager rejects the self-signed HTTPS cert ("Check internet connection") -> fetch + blob like the main web
document.addEventListener("click", async function (e) {
  var a = e.target.closest && e.target.closest("a[download]");
  if (!a || !a.href || a.href.indexOf(location.origin + "/") !== 0 || e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  try {
    var r = await fetch(a.href, {credentials: "same-origin"});
    if (!r.ok) { var t = ""; try { t = (await r.json()).detail || ""; } catch (x) {} throw new Error(t || ("HTTP " + r.status)); }
    var m = /filename="?([^";]+)"?/.exec(r.headers.get("Content-Disposition") || "");
    var u = URL.createObjectURL(await r.blob()), l = document.createElement("a");
    l.href = u; l.download = (m && m[1]) || a.getAttribute("download") || decodeURIComponent(a.pathname.split("/").pop());
    document.body.appendChild(l); l.click(); l.remove(); setTimeout(function () { URL.revokeObjectURL(u); }, 30000);
  } catch (err) { alert("Không tải được file: " + err.message); }
});</script>"""


_PUBLIC_ROSTER_CSS = """
:root { --bg:#f4f6f9; --fg:#1d2330; --muted:#667085; --card:#fff; --line:#e3e6eb; --accent:#0c447c; --accent-soft:#e6f1fb;
  --link:#1a5fd0; --now-bg:#dcfce7; --now-fg:#166534; --next-bg:#dbeafe; --next-fg:#1e40af; --past-bg:#eef0f3; --past-fg:#667085;
  --hit:#fff4cc; --shadow:0 1px 2px rgba(16,24,40,.06),0 2px 8px rgba(16,24,40,.05); }
:root[data-theme="dark"] { color-scheme:dark; --bg:#14171c; --fg:#e7eaf0; --muted:#98a2b3; --card:#1d2128; --line:#2c323c;
  --accent:#9cc3f0; --accent-soft:#1f2c3d; --link:#7fb0ff; --now-bg:#173d27; --now-fg:#86efac; --next-bg:#1b2c4d; --next-fg:#93c5fd;
  --past-bg:#262b33; --past-fg:#98a2b3; --hit:#3d3418; --shadow:none; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:15px/1.5 system-ui, "Segoe UI", Arial, sans-serif; }
main { max-width:1180px; margin:0 auto; padding:16px; }
a { color:var(--link); }
.top { position:relative; padding-right:130px; }
.top h1 { font-size:24px; margin:4px 0 0; color:var(--accent); }
.theme-tg { position:absolute; top:6px; right:0; border:1px solid var(--line); background:var(--card); color:var(--fg);
  border-radius:999px; padding:5px 12px; font:inherit; font-size:13px; cursor:pointer; }
.theme-tg:hover { border-color:var(--accent); }
.sub { margin:0 0 12px; color:var(--muted); font-size:13.5px; }
.weeks li { margin:4px 0; }
.bar { position:sticky; top:0; z-index:5; background:var(--bg); padding:10px 0; display:flex; flex-wrap:wrap; gap:8px 12px;
  align-items:center; border-bottom:1px solid var(--line); }
.search { flex:1 1 260px; display:flex; align-items:center; gap:6px; background:var(--card); border:1px solid var(--line);
  border-radius:10px; padding:0 10px; }
.search:focus-within { border-color:var(--accent); }
.search input { flex:1; min-width:0; border:0; outline:0; background:transparent; color:var(--fg); font:inherit; padding:9px 0; }
.search button { border:0; background:none; color:var(--muted); font-size:18px; cursor:pointer; padding:0 2px; }
.chips { display:flex; flex-wrap:wrap; gap:6px; }
.chip { border:1px solid var(--line); background:var(--card); color:var(--fg); border-radius:999px; padding:6px 13px;
  font:inherit; font-size:14px; cursor:pointer; }
.chip[aria-pressed="true"] { background:var(--accent); border-color:var(--accent); color:var(--card); }
select { border:1px solid var(--line); background:var(--card); color:var(--fg); border-radius:10px; padding:8px 10px; font:inherit; }
.count { color:var(--muted); font-size:13.5px; margin:10px 0 4px; }
.mine { background:var(--card); border:1px solid var(--line); border-left:4px solid var(--accent); border-radius:10px;
  padding:10px 14px; margin:10px 0 14px; box-shadow:var(--shadow); }
.mine-head { display:flex; flex-wrap:wrap; align-items:baseline; gap:4px 12px; margin-bottom:10px; }
.mine h2 { font-size:17px; margin:0; }
.mine-sum { color:var(--muted); font-size:13.5px; }
.days { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(100%, 300px), 1fr)); gap:8px; }
.day { display:flex; gap:12px; align-items:flex-start; padding:9px 12px; border:1px solid var(--line); border-radius:10px;
  background:var(--bg); }
.day.today { border-color:var(--now-fg); background:var(--now-bg); }
.day.past { opacity:.6; }
.dtile { flex:0 0 46px; text-align:center; border-radius:8px; background:var(--accent); color:var(--card); padding:3px 0 4px; line-height:1.15; }
.dtile b { display:block; font-size:19px; } .dtile small { font-size:11px; }
.day.past .dtile { background:var(--muted); }
.dinfo { min-width:0; flex:1; }
.dw { font-weight:600; font-size:14px; display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
.shift { font-size:13.5px; margin-top:2px; }
.shift .who { font-weight:600; color:var(--accent); margin-right:4px; }
.mine details { margin-top:10px; }
.mine summary { cursor:pointer; color:var(--link); font-size:13.5px; margin-bottom:8px; }
.grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(min(100%, 520px), 1fr)); gap:16px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px; overflow:hidden; box-shadow:var(--shadow);
  display:flex; flex-direction:column; }
.card.big { grid-column:1 / -1; }
.card header { padding:10px 14px 8px; display:flex; flex-wrap:wrap; gap:4px 8px; align-items:center; }
.card h3 { font-size:16px; margin:0; flex:1 1 auto; }
.meta { width:100%; color:var(--muted); font-size:12.5px; }
.tag { font-size:12px; font-weight:600; padding:2px 9px; border-radius:999px; white-space:nowrap; }
.t-type { background:var(--accent-soft); color:var(--accent); }
.t-now { background:var(--now-bg); color:var(--now-fg); } .t-next { background:var(--next-bg); color:var(--next-fg); }
.t-past { background:var(--past-bg); color:var(--past-fg); }
.hits { margin:0 14px 10px; display:flex; flex-wrap:wrap; gap:6px; align-items:center; font-size:13px; }
.hits .who { font-weight:600; }
.pill { background:var(--hit); border-radius:999px; padding:2px 10px; }
.shot { display:block; border-top:1px solid var(--line); background:#fff; cursor:zoom-in; padding:0; border-left:0; border-right:0;
  border-bottom:0; width:100%; }
.card:not(.big) .shot { max-height:340px; overflow:hidden; position:relative; }
.card:not(.big) .shot::after { content:"Bấm để xem đủ"; position:absolute; left:0; right:0; bottom:0; padding:22px 0 8px;
  background:linear-gradient(transparent, rgba(255,255,255,.95)); color:#0c447c; font-size:13px; font-weight:600; }
.shot img { display:block; width:100%; height:auto; margin:0 auto; }
.card footer { padding:8px 14px; display:flex; gap:14px; font-size:13.5px; border-top:1px solid var(--line); }
.empty { text-align:center; color:var(--muted); padding:40px 10px; }
dialog { padding:0; border:0; max-width:100vw; max-height:100vh; width:100vw; height:100vh; background:rgba(10,12,16,.92); }
dialog::backdrop { background:rgba(10,12,16,.6); }
.lb-top { position:sticky; top:0; display:flex; gap:12px; align-items:center; padding:10px 14px; color:#fff; background:rgba(10,12,16,.85); }
.lb-top span { flex:1; font-weight:600; }
.lb-top a, .lb-top button { color:#fff; background:rgba(255,255,255,.12); border:0; border-radius:8px; padding:6px 12px;
  font:inherit; font-size:14px; cursor:pointer; text-decoration:none; }
.lb-body { overflow:auto; height:calc(100vh - 52px); padding:12px; }
.lb-body img { display:block; margin:0 auto; max-width:100%; height:auto; background:#fff; border-radius:6px; cursor:zoom-in; }
.lb-body img.full { max-width:none; cursor:zoom-out; }
@media (max-width:600px) { .top h1 { font-size:20px; } .bar { position:static; } }
.tabs { display:flex; gap:4px; border-bottom:2px solid var(--line); margin:0 0 4px; overflow-x:auto; }
.tabs a { padding:8px 16px; text-decoration:none; color:var(--muted); font-weight:600; border-bottom:3px solid transparent;
  margin-bottom:-2px; white-space:nowrap; }
.tabs a[aria-current="page"] { color:var(--accent); border-bottom-color:var(--accent); }
.btn { border:1px solid var(--line); background:var(--card); color:var(--link); border-radius:8px; padding:6px 12px;
  font:inherit; font-size:14px; cursor:pointer; text-decoration:none; }
.btn.primary { background:var(--accent); border-color:var(--accent); color:var(--card); }
.t7list { display:flex; flex-direction:column; gap:16px; }
.t7wrap { overflow-x:auto; padding:10px 14px; border-top:1px solid var(--line); background:#fff; }
.t7more { padding:6px 14px 10px; font-size:13.5px; }
.t7more summary { cursor:pointer; color:var(--link); }
.t7more ul { margin:6px 0; padding-left:18px; color:var(--muted); }
dialog.edit { width:min(760px, 100vw); height:auto; max-height:100vh; background:var(--card); color:var(--fg);
  border-radius:12px; padding:16px; }
dialog.edit h2 { margin:0 0 10px; font-size:18px; }
.egrid { display:grid; grid-template-columns:auto repeat(2, minmax(0, 1fr)); gap:6px 10px; align-items:center; }
.egrid b { font-size:13.5px; }
.egrid input, dialog.edit textarea, dialog.edit input[type=date] { width:100%; border:1px solid var(--line); border-radius:8px;
  padding:6px 8px; background:var(--bg); color:var(--fg); font:inherit; }
dialog.edit textarea { min-height:110px; margin-top:4px; }
.eact { display:flex; gap:8px; justify-content:flex-end; margin-top:12px; align-items:center; }
.eerr { color:#d92d20; flex:1; font-size:13.5px; }
dialog.ns-ed { width:min(1100px, 100vw); }
.nswrap { overflow-x:auto; }
.nsgrid { border-collapse:collapse; font-size:13.5px; }
.nsgrid th, .nsgrid td { border:1px solid var(--line); padding:3px 5px; text-align:center; }
.nsgrid th { background:var(--accent-soft); font-weight:600; font-size:12.5px; }
.nsgrid tr[data-g] th { text-align:left; white-space:nowrap; }
.nsgrid input { width:64px; border:1px solid var(--line); border-radius:6px; padding:4px; background:var(--bg); color:var(--fg);
  font:inherit; text-align:center; }
.nsgrid input[data-c=note] { width:220px; text-align:left; }
.nsgrid .rt, .nsgrid tr.tot td { font-weight:700; }
.pick { border:1px solid var(--line); border-radius:10px; margin:10px 0 0; padding:6px 10px 8px; }
.pick legend { font-weight:600; font-size:14px; padding:0 4px; }
.pick-row { display:flex; flex-wrap:wrap; gap:6px; }
.pick-row input, .pick-row select { flex:1 1 160px; border:1px solid var(--line); border-radius:8px; padding:6px 8px;
  background:var(--bg); color:var(--fg); font:inherit; }
.pick-row select { flex:0 0 auto; }
.chipset { display:flex; flex-wrap:wrap; gap:6px; margin-top:6px; }
.pchip { display:inline-flex; align-items:center; gap:4px; background:var(--accent-soft); color:var(--accent); border-radius:999px;
  padding:3px 4px 3px 11px; font-size:13.5px; font-weight:600; }
.pchip button { border:0; background:none; color:inherit; cursor:pointer; font-size:16px; line-height:1; padding:0 5px; }
.hint { margin:6px 0 0; font-size:13px; color:var(--now-fg); }
.hint.warn { color:#b54708; }
.me-pick { display:flex; align-items:center; gap:6px; font-size:14px; color:var(--muted); }
.me-pick select { font-weight:600; color:var(--fg); }
.ccst { font-size:13px; color:var(--now-fg); } .ccst.bad { color:#d92d20; }
.seg { display:inline-flex; flex-wrap:wrap; gap:2px; margin:12px 0 6px; padding:3px; background:var(--accent-soft); border-radius:10px; }
.seg button { border:0; background:transparent; color:var(--accent); border-radius:8px; padding:6px 14px; font:inherit;
  font-size:14px; font-weight:600; cursor:pointer; }
.seg button[aria-pressed="true"] { background:var(--card); box-shadow:var(--shadow); }
#pane .hint { color:var(--muted); font-size:13px; margin:4px 0 8px; }
.ccsec { margin:16px 0 6px; font-size:15px; }
.ccwrap { --grid:#c9d0da; overflow:auto; max-height:72vh; border:1px solid var(--grid); border-radius:8px; background:var(--card);
  margin-bottom:8px; width:max-content; max-width:100%; }
:root[data-theme="dark"] .ccwrap { --grid:#3b4350; }
.ccg { border-collapse:separate; border-spacing:0; font-size:13.5px; }
.ccg th, .ccg td { border-right:1px solid var(--grid); border-bottom:1px solid var(--grid); padding:0; height:32px;
  text-align:center; white-space:nowrap; background:var(--card); }
.ccg tr > :last-child { border-right:0; }
.ccg tr:last-child > * { border-bottom:0; }
.ccg tr.hd th { position:sticky; top:0; z-index:2; background:var(--accent-soft); color:var(--fg); font-size:12.5px;
  font-weight:700; padding:5px 8px; height:auto; }
.ccg tr.hd th small { display:block; font-weight:400; font-size:11px; color:var(--muted); }
.ccg tr.hd2 th { top:41px; padding:3px 6px; }
.ccg .de { border-right:2px solid var(--grid); }
.ccg .nm { position:sticky; left:0; z-index:1; text-align:left; font-weight:600; padding:0 10px; min-width:110px; }
.ccg tr.hd th.nm { z-index:3; }
.ccg .stt { color:var(--muted); min-width:34px; padding:0 6px; }
.ccg tbody tr:hover > * { background:var(--bg); }
.ccg tr.mine > * { background:var(--hit) !important; }
.ccg .you { margin-left:6px; font-size:11px; background:var(--accent); color:var(--card); border-radius:999px; padding:1px 7px; }
.ccg .grp { color:var(--muted); font-size:12.5px; padding:0 8px; text-align:left; }
.ccg .tot { font-weight:700; color:var(--accent); padding:0 10px; }
.ccg .txt { text-align:left; color:var(--muted); font-size:12.5px; padding:0 8px; }
.ccg input { width:56px; height:32px; border:0; border-radius:0; padding:0 4px; background:transparent; color:var(--fg);
  font:inherit; text-align:center; -moz-appearance:textfield; }
.ccg input::-webkit-inner-spin-button, .ccg input::-webkit-outer-spin-button { -webkit-appearance:none; margin:0; }
.ccg input:focus { outline:2px solid var(--accent); outline-offset:-2px; background:var(--card); }
.ccg td.nt input { width:240px; text-align:left; padding:0 8px; }
.ccg td.wide input { width:170px; text-align:left; padding:0 8px; }
.ccg input:disabled { cursor:not-allowed; }
.ck { display:block; width:100%; min-width:34px; height:32px; border:0; border-radius:0; background:transparent; color:var(--fg);
  font:inherit; font-weight:700; cursor:pointer; }
.ck:hover { background:var(--accent-soft); }
.ck.v1 { background:var(--now-bg); color:var(--now-fg); }
.ck.v0 { background:#fde2e1; color:#b42318; }
.mini { margin-left:8px; border:1px solid var(--line); background:var(--card); color:var(--link); border-radius:6px; font-size:12px;
  padding:2px 8px; cursor:pointer; }
.del { border:0; background:transparent; color:#d92d20; cursor:pointer; padding:0 12px; height:32px; font:inherit; font-size:13px; }
.add-btn { border:0; background:var(--accent); color:var(--card); cursor:pointer; padding:0 14px; height:32px; font:inherit; font-weight:600; }
.ccg tr.addrow > * { background:var(--bg); }
.ccg.rt td { vertical-align:top; text-align:left; padding:4px 6px; min-width:150px; height:auto; }
.rn { display:flex; justify-content:space-between; align-items:center; gap:8px; padding:3px 6px; border-radius:6px; }
.rn:hover { background:var(--accent-soft); }
.rn button { border:0; background:transparent; color:var(--muted); cursor:pointer; font-size:15px; line-height:1; padding:0 2px; }
.rn button:hover { color:#d92d20; }
.ccg.rt select { width:100%; margin-top:4px; border:1px dashed var(--grid); border-radius:6px; background:transparent;
  color:var(--link); font:inherit; font-size:12.5px; padding:3px 4px; cursor:pointer; }
#dk-new[hidden] { display:none; }
.dkcard { margin:14px 0 22px; }
.dkhead { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-bottom:6px; }
.dkgap { flex:1; }
.dkbadge { border-radius:999px; padding:2px 10px; font-size:12.5px; font-weight:700; }
.dkbadge.on { background:var(--now-bg); color:var(--now-fg); } .dkbadge.off { background:var(--past-bg); color:var(--past-fg); }
.dkcount { color:var(--muted); font-size:13px; }
.dkdates { display:flex; align-items:center; gap:6px; color:var(--muted); font-size:13px; }
.dkdates input { border:1px solid var(--line); border-radius:8px; padding:4px 6px; background:var(--card); color:var(--fg); font:inherit; font-size:13px; }
.ccg th.dktt { min-width:260px; font-size:14px; }
.ccg input.dkti { width:100%; min-width:240px; font-weight:700; text-align:center; background:var(--card); border:1px dashed var(--grid); border-radius:6px; height:30px; }
.ccg td.dkacc { text-align:left; padding:0 12px; } .ccg td.dkacc small { color:var(--muted); margin-left:10px; font-size:11.5px; }
#dk-new input { border:1px solid var(--line); border-radius:8px; padding:7px 10px; background:var(--card); color:var(--fg); font:inherit; min-width:min(540px, 100%); }
.bt { margin-top:10px; border:1px solid var(--line); border-radius:12px; padding:10px 12px; background:var(--card); }
.bt .dkhead b { font-size:14.5px; }
.bt table { border-collapse:collapse; font-size:14px; }
.bt th, .bt td { border:1px solid var(--grid, var(--line)); padding:3px 6px; text-align:center; font-weight:700; }
.bt thead th, .bt .bttitle { background:#ffff00; color:#000; }
.bt td.btlab { text-align:left; min-width:200px; }
.bt td.btv { min-width:130px; height:30px; }
.bt td.btv.warn { background:var(--hit); }
.bt input { width:100%; min-width:110px; border:1px dashed var(--line); border-radius:6px; padding:3px 5px; background:transparent;
  color:inherit; font:inherit; text-align:center; }
.bt thead input { color:#000; border-color:#a3a300; }
.bt .x { border:0; background:none; color:var(--muted); cursor:pointer; padding:0 3px; font-size:13px; }
.bt .btwarn { color:#b42318; font-size:13px; margin:6px 0 0; } .bt .btnote { color:var(--muted); font-size:13px; margin:6px 0 0; }
:root[data-theme="dark"] .bt .btwarn { color:#fda29b; }
.dkbadge.wait { background:var(--next-bg); color:var(--next-fg); }
.rota { display:flex; flex-wrap:wrap; gap:6px 10px; align-items:center; margin:4px 0 6px; font-size:13.5px; }
.rota select { border:1px solid var(--line); border-radius:8px; padding:4px 8px; background:var(--card); color:var(--fg); font:inherit; }
/* ---- chuyển động nhẹ (anh HuyLV 16/11): chuyển tab mờ dần (trình duyệt hỗ trợ), nút / ô đổi màu êm, hộp thoại hiện dần ---- */
@view-transition { navigation:auto; }
header.top { view-transition-name:ppc-top; } nav.tabs { view-transition-name:ppc-tabs; }
::view-transition-old(root), ::view-transition-new(root) { animation-duration:.18s; }
html { scroll-behavior:smooth; }
body { transition:background-color .25s ease, color .25s ease; }
a, button, .btn, .chip, .tabs a, .seg button, select, input, .ck, .card, .rn, .theme-tg, .del, .add-btn {
  transition:background-color .15s ease, color .15s ease, border-color .15s ease, box-shadow .15s ease, transform .15s ease, opacity .15s ease; }
.btn:active, .seg button:active, .add-btn:active, .ck:active, .theme-tg:active { transform:scale(.97); }
.ccg tbody tr > * { transition:background-color .12s ease; }
@keyframes ppc-in { from { opacity:0; transform:translateY(4px); } to { opacity:1; transform:none; } }
@keyframes ppc-fade { from { opacity:0; } to { opacity:1; } }
@supports not (view-transition-name:none) { main { animation:ppc-fade .2s ease; } }   /* trình duyệt cũ: trang mới hiện dần */
dialog[open] { animation:ppc-fade .18s ease; }
dialog[open]::backdrop { animation:ppc-fade .18s ease; }
dialog.edit[open] { animation:ppc-in .2s ease; }
.ccst { transition:opacity .2s ease; }
/* ---- giao diện chuẩn product (28/11): đầu trang dạng banner, tab dạng viên trượt, thẻ nổi khi rê chuột,
   thẻ hiện lần lượt, ảnh có khung chờ, xem ảnh phóng mở mượt. Chỉ ghi đè ở đây, khối trên giữ nguyên ---- */
:root { /* đúng bảng màu web chính (static/style.css: :root + lớp GIAO DIỆN MỚI 28/10) */
  --bg:#f3f5f8; --fg:#1e293b; --muted:#475569; --card:#ffffff; --line:#e2e7ee; --accent:#1f6cb5; --accent-soft:#e8f1fb;
  --link:#1f6cb5; --now-bg:#dcfce7; --now-fg:#166534; --next-bg:#e8f1fb; --next-fg:#1f6cb5; --past-bg:#eef2f6; --past-fg:#475569;
  --hit:#fef3c7; --accent-2:#1f6cb5; --ring:0 0 0 3px rgba(31,108,181,.28); --radius:14px; --ease:cubic-bezier(.22,1,.36,1);
  --shadow:0 1px 2px rgba(15,23,42,.06),0 1px 3px rgba(15,23,42,.05); --shadow-hi:0 6px 18px -6px rgba(15,23,42,.16),0 2px 6px rgba(15,23,42,.06);
  --hero:linear-gradient(120deg,#1f6cb5 0%,#0ea5a4 100%); --skel:#eef2f6; --skel-hi:#f8fafc; }
:root[data-theme="dark"] { --bg:#171b20; --fg:#e7ebef; --muted:#a7b0b9; --card:#20262d; --line:#353d46; --accent:#69a8e1;
  --accent-soft:#1c3449; --link:#77b7e9; --now-bg:#20382a; --now-fg:#75c391; --next-bg:#203448; --next-fg:#77b7e9;
  --past-bg:#252c34; --past-fg:#a7b0b9; --hit:#3a301d; --accent-2:#69a8e1; --ring:0 0 0 3px rgba(105,168,225,.35);
  --shadow:0 1px 2px rgba(0,0,0,.35); --shadow-hi:0 8px 22px -8px rgba(0,0,0,.6);
  --hero:linear-gradient(120deg,#1b5d9c 0%,#0e8a89 100%); --skel:#252c34; --skel-hi:#2c343d; }
body { font:15px/1.55 "Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Roboto,Arial,sans-serif;
  -webkit-font-smoothing:antialiased; font-variant-numeric:tabular-nums; }
main { padding:20px 16px 48px; }
:focus-visible { outline:none; box-shadow:var(--ring); border-radius:8px; }
.top { padding:22px 150px 22px 24px; margin-bottom:14px; border-radius:18px; background:var(--hero); color:#fff;
  box-shadow:var(--shadow); overflow:hidden; isolation:isolate; }
.top::after { content:""; position:absolute; z-index:-1; right:-60px; top:-80px; width:280px; height:280px; border-radius:50%;
  background:radial-gradient(circle,rgba(255,255,255,.18),transparent 65%); }
.top h1 { color:#fff; font-size:26px; font-weight:700; letter-spacing:-.01em; margin:0; display:flex; align-items:center; gap:12px; }
.top h1::before { content:"📅"; display:grid; place-items:center; flex:0 0 42px; height:42px; border-radius:12px; font-size:22px;
  background:rgba(255,255,255,.16); box-shadow:inset 0 0 0 1px rgba(255,255,255,.22); }
.top .sub { color:rgba(255,255,255,.82); margin:6px 0 0 54px; }
.theme-tg { top:50%; right:20px; transform:translateY(-50%); background:rgba(255,255,255,.14); color:#fff;
  border-color:rgba(255,255,255,.28); backdrop-filter:blur(6px); padding:7px 14px; }
.theme-tg:hover { background:rgba(255,255,255,.24); border-color:rgba(255,255,255,.5); }
.theme-tg:active { transform:translateY(-50%) scale(.96); }
.tabs { gap:4px; border:1px solid var(--line); border-radius:12px; padding:4px; margin:0 0 12px; background:var(--card);
  box-shadow:var(--shadow); scrollbar-width:none; }
.tabs::-webkit-scrollbar { display:none; }
.tabs a { border:0; margin:0; padding:8px 14px; border-radius:9px; font-size:14px; color:var(--muted); }
.tabs a:hover { color:var(--fg); background:var(--bg); }
.tabs a[aria-current="page"] { color:#fff; background:var(--accent-2); box-shadow:0 2px 8px rgba(31,108,181,.3);
  view-transition-name:ppc-tab-on; }
:root[data-theme="dark"] .tabs a[aria-current="page"] { color:#0b1220; }
::view-transition-group(ppc-tab-on) { animation-duration:.32s; animation-timing-function:var(--ease); }
.bar { top:0; margin:0 -16px; padding:10px 16px; border-bottom:0; background:color-mix(in srgb, var(--bg) 82%, transparent);
  backdrop-filter:saturate(1.6) blur(10px); }
@supports (animation-timeline: scroll()) {
  @keyframes ppc-stuck { from { box-shadow:none; } to { box-shadow:0 1px 0 var(--line),0 8px 18px -12px rgba(16,24,40,.25); } }
  .bar { animation:ppc-stuck linear both; animation-timeline:scroll(); animation-range:0 120px; }
}
.search { border-radius:12px; padding:0 12px; min-height:42px; box-shadow:var(--shadow); }
.search:focus-within { border-color:var(--accent-2); box-shadow:var(--ring); }
.search button { width:26px; height:26px; border-radius:50%; display:grid; place-items:center; font-size:16px; }
.search button:hover { background:var(--bg); color:var(--fg); }
.search button[hidden] { display:none; }
.chips { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:3px; gap:2px; box-shadow:var(--shadow); }
.chip { border:0; background:transparent; color:var(--muted); font-weight:600; padding:6px 13px; border-radius:9px; }
.chip:hover { color:var(--fg); background:var(--bg); }
.chip[aria-pressed="true"] { background:var(--accent-soft); color:var(--accent); }
select { border-radius:12px; padding:9px 12px; min-height:42px; box-shadow:var(--shadow); cursor:pointer; }
select:hover { border-color:color-mix(in srgb, var(--accent-2) 45%, var(--line)); }
select:focus-visible { border-color:var(--accent-2); }
.count { font-weight:500; }
.btn { border-radius:10px; padding:7px 14px; font-weight:600; }
.btn:hover { border-color:var(--accent-2); background:var(--accent-soft); }
.btn.primary:hover { background:var(--accent-2); border-color:var(--accent-2); color:#fff; filter:brightness(1.05); }
section.mine { border:1px solid var(--line); border-radius:var(--radius); padding:16px 18px; position:relative; overflow:hidden;
  background:linear-gradient(135deg, var(--accent-soft), var(--card) 55%); animation:ppc-rise .35s var(--ease) both; }
section.mine::before { content:""; position:absolute; inset:0 auto 0 0; width:4px; background:var(--hero); }
.day { background:var(--card); border-radius:12px; transition:transform .18s var(--ease), box-shadow .18s var(--ease); }
.day:hover { transform:translateY(-1px); box-shadow:var(--shadow); }
.dtile { border-radius:10px; background:var(--hero); color:#fff; box-shadow:0 2px 6px rgba(31,108,181,.25); }
.card { border-radius:var(--radius); box-shadow:var(--shadow); transition:transform .22s var(--ease), box-shadow .22s var(--ease),
  border-color .22s ease; }
.card:hover { transform:translateY(-2px); box-shadow:var(--shadow-hi); border-color:color-mix(in srgb, var(--accent-2) 30%, var(--line)); }
.card header { padding:14px 16px 10px; gap:6px 8px; }
.card h3 { font-size:16.5px; letter-spacing:-.005em; }
.card footer { padding:10px 16px; gap:8px; align-items:center; background:color-mix(in srgb, var(--bg) 45%, var(--card)); }
.card footer a { text-decoration:none; font-weight:600; padding:5px 10px; border-radius:8px; }
.card footer a:hover { background:var(--accent-soft); }
.tag { padding:3px 10px; letter-spacing:.01em; }
.t-now { display:inline-flex; align-items:center; gap:6px; }
.t-now::before { content:""; width:7px; height:7px; border-radius:50%; background:currentColor; animation:ppc-pulse 1.8s ease-out infinite; }
@keyframes ppc-pulse { 0% { box-shadow:0 0 0 0 color-mix(in srgb, currentColor 55%, transparent); }
  100% { box-shadow:0 0 0 7px transparent; } }
.pill { font-weight:500; }
.hits { margin:0 16px 12px; }
.shot { background:linear-gradient(100deg, var(--skel) 30%, var(--skel-hi) 50%, var(--skel) 70%) 0 0/300% 100%;
  animation:ppc-shimmer 1.3s linear infinite; min-height:160px; }
.shot.loaded { animation:none; background:#fff; min-height:0; }
.shot img { opacity:0; transition:opacity .35s ease, transform .5s var(--ease); }
.shot.loaded img { opacity:1; }
.card:hover .shot.loaded img { transform:scale(1.008); }
@keyframes ppc-shimmer { to { background-position:-150% 0; } }
.card:not(.big) .shot::after { content:"🔍 Bấm để xem đủ"; left:50%; right:auto; bottom:12px; transform:translate(-50%,4px);
  padding:6px 14px; border-radius:999px; background:rgba(12,20,36,.78); color:#fff; font-size:12.5px; opacity:.0;
  transition:opacity .2s ease, transform .2s var(--ease); backdrop-filter:blur(4px); }
.card:not(.big) .shot::before { content:""; position:absolute; z-index:1; inset:auto 0 0 0; height:70px; pointer-events:none;
  background:linear-gradient(transparent, rgba(255,255,255,.96)); }
.card:not(.big) .shot::after { z-index:2; }
.card:not(.big):hover .shot::after, .card:not(.big) .shot:focus-visible::after { opacity:1; transform:translate(-50%,0); }
@media (hover:none) { .card:not(.big) .shot::after { opacity:1; transform:translate(-50%,0); } }
@keyframes ppc-rise { from { opacity:0; transform:translateY(10px); } to { opacity:1; transform:none; } }
.grid.intro > .card { animation:ppc-rise .45s var(--ease) both; animation-delay:calc(var(--i, 0) * 55ms); }
.grid.swap > * { animation:ppc-fade .2s ease both; }
.empty { border:1px dashed var(--line); border-radius:var(--radius); background:var(--card); }
dialog#lb { background:rgba(8,10,14,.86); backdrop-filter:blur(8px); }
dialog#lb[open] { animation:ppc-fade .2s ease; }
dialog#lb[open] .lb-body img { animation:ppc-zoom .3s var(--ease); }
dialog#lb.closing { animation:ppc-fade .16s ease reverse forwards; }
@keyframes ppc-zoom { from { opacity:0; transform:scale(.96); } to { opacity:1; transform:none; } }
.lb-top { background:rgba(8,10,14,.6); backdrop-filter:blur(10px); border-bottom:1px solid rgba(255,255,255,.08); }
.lb-top a, .lb-top button { border-radius:10px; padding:7px 14px; font-weight:600; }
.lb-top a:hover, .lb-top button:hover { background:rgba(255,255,255,.22); }
.lb-body img { border-radius:10px; box-shadow:0 20px 60px rgba(0,0,0,.5); transition:max-width .25s var(--ease); }
dialog.edit { border-radius:16px; box-shadow:var(--shadow-hi); padding:20px; }
dialog.edit::backdrop { background:rgba(10,14,22,.45); backdrop-filter:blur(3px); }
dialog.edit[open] { animation:ppc-zoom .22s var(--ease); }
/* ---- các tab khác (28/11, chỉ CSS): Thứ 7 / NS / Số liệu đầu ngày (thẻ .t7list), Chấm công (.seg, .ccwrap), Đăng ký (.dkcard) ---- */
.t7list { gap:18px; }
.t7list > .card { animation:ppc-rise .45s var(--ease) both; }
.t7list > .card:nth-child(2) { animation-delay:.05s; } .t7list > .card:nth-child(3) { animation-delay:.1s; }
.t7list > .card:nth-child(4) { animation-delay:.15s; } .t7list > .card:nth-child(n+5) { animation-delay:.2s; }
.t7list > .card:hover { transform:none; }           /* thẻ chứa bảng nhập liệu: không nhảy khi rê chuột */
.t7list > .card > pre { padding:0 16px; line-height:1.6; }
.t7wrap { border-top-color:var(--line); }
.t7more { padding:8px 16px 12px; }
.t7more summary { list-style:none; display:inline-flex; align-items:center; gap:6px; font-weight:600; padding:4px 10px 4px 6px;
  border-radius:8px; }
.t7more summary::-webkit-details-marker { display:none; }
.t7more summary::before { content:"▸"; display:inline-block; transition:transform .2s var(--ease); }
.t7more[open] summary::before { transform:rotate(90deg); }
.t7more summary:hover { background:var(--accent-soft); }
.t7more[open] > :not(summary) { animation:ppc-rise .25s var(--ease) both; }
section.mine details > summary { font-weight:600; }
.card footer .btn { padding:5px 12px; }
.seg { background:var(--card); border:1px solid var(--line); border-radius:12px; padding:4px; gap:4px; box-shadow:var(--shadow); }
.seg button { color:var(--muted); border-radius:9px; padding:7px 14px; }
.seg button:hover { color:var(--fg); background:var(--bg); }
.seg button[aria-pressed="true"] { background:var(--accent-soft); color:var(--accent); box-shadow:none; }
#pane { animation:ppc-fade .2s ease both; }
.ccsec { font-size:15.5px; font-weight:700; letter-spacing:-.005em; }
.ccwrap { border-radius:var(--radius); box-shadow:var(--shadow); animation:ppc-rise .35s var(--ease) both; }
.ccg tr.hd th { background:var(--accent-soft); color:var(--accent); }
.ccg .you { background:var(--accent); }
.ck.v0 { background:#fef2f2; color:#b42318; }
:root[data-theme="dark"] .ck.v0 { background:#412523; color:#ef8580; }
.me-pick select { min-height:38px; }
.ccst { font-weight:600; }
.ccst.bad { color:#b42318; } :root[data-theme="dark"] .ccst.bad { color:#ef8580; }
.bar .btn { min-height:38px; display:inline-flex; align-items:center; gap:6px; }
#wk-prev, #wk-next { min-width:38px; justify-content:center; padding:0 10px; }
.dkcard { background:var(--card); border:1px solid var(--line); border-radius:var(--radius); padding:14px 16px; box-shadow:var(--shadow);
  animation:ppc-rise .4s var(--ease) both; }
.dkcard + .dkcard { animation-delay:.06s; }
.dkcard { min-width:0; overflow-x:auto; }
.dkdates { flex-wrap:wrap; } .dkdates input { min-width:0; flex:1 1 120px; }
@media (max-width:600px) { .dkcard { padding:12px 10px; } }
.dkhead b, .dkhead strong { font-size:15px; }
.dkbadge.on::before { content:"●"; margin-right:5px; font-size:9px; vertical-align:2px; animation:ppc-pulse 1.8s ease-out infinite;
  border-radius:50%; }
#dk-new input { min-height:40px; border-radius:12px; }
#dk-new input:focus { border-color:var(--accent-2); box-shadow:var(--ring); outline:none; }
.bt { border-radius:12px; }
dialog.edit h2 { font-size:19px; letter-spacing:-.01em; }
dialog.edit textarea:focus, .egrid input:focus, .nsgrid input:focus, .pick-row input:focus, .pick-row select:focus {
  outline:none; border-color:var(--accent-2); box-shadow:var(--ring); }
.pick { border-radius:12px; }
@media (max-width:600px) {
  .top { padding:16px 16px 54px; border-radius:14px; } .top h1 { font-size:20px; } .top h1::before { flex-basis:36px; height:36px; font-size:18px; }
  .top .sub { margin-left:0; } .theme-tg { top:auto; bottom:12px; right:auto; left:16px; transform:none; }
  .theme-tg:active { transform:scale(.96); }
  .bar { margin:0; padding:10px 0; } .chips { width:100%; overflow-x:auto; flex-wrap:nowrap; } .chip { white-space:nowrap; }
  select { flex:1 1 140px; }
}
@media (prefers-reduced-motion: reduce) {
  @view-transition { navigation:none; }
  *, *::before, *::after, ::view-transition-group(*) { animation:none !important; transition:none !important; scroll-behavior:auto !important; }
}
"""

_THU7_BODY = """
<div class="bar"><span class="count" id="count"></span><span style="flex:1"></span>
  <span id="acts"></span><a class="btn" id="all-xlsx" download>⬇ Xuất Excel tất cả</a></div>
<div class="t7list" id="list"></div>
<dialog class="edit" id="ed" aria-labelledby="ed-title"><form id="ed-form" method="dialog" novalidate>
  <h2 id="ed-title"></h2>
  <label id="ed-day-row" hidden>Ngày Thứ 7 <input type="date" id="ed-day"></label>
  <div class="egrid" id="ed-grid"></div>
  <label>Nhận xét<textarea id="ed-note" maxlength="2000"></textarea></label>
  <p class="sub">Tỉ lệ, TB Nghe, TB XL và dòng "- Tỷ lệ đáp ứng:" tự tính lại khi lưu.</p>
  <div class="eact"><span class="eerr" id="ed-err" role="alert"></span>
    <button class="btn" type="button" id="ed-cancel">Hủy</button><button class="btn primary" type="submit" id="ed-save">Lưu</button></div>
</form></dialog>
"""

_THU7_JS = """<script>
(() => {
  const D = JSON.parse(document.getElementById("thu7-data").textContent);
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const SHIFTS = ["Sáng", "Chiều"], FIELDS = Object.keys(D.fields);
  $("count").textContent = `${D.items.length} ngày Thứ 7`;
  $("all-xlsx").href = D.base + "/tat-ca.xlsx";
  if (!D.items.length) $("all-xlsx").hidden = true;
  if (D.can_edit) {
    const add = el("button", "btn", "+ Thêm Thứ 7"); add.type = "button"; add.onclick = () => openEd(null);
    $("acts").append(add);
  } else if (!D.logged_in) {
    const a = el("a", "btn", "Đăng nhập để sửa"); a.href = "/login"; $("acts").append(a);
  }
  const list = $("list");
  if (!D.items.length) list.append(el("p", "empty", "Chưa có số liệu Thứ 7 nào."));
  D.items.forEach((x) => {
    const card = el("article", "card");
    const head = el("header");
    head.append(el("h3", "", x.title));
    if (x.rate) head.append(el("span", "tag t-type", "Tỷ lệ đáp ứng " + x.rate));
    head.append(el("span", "meta", x.meta));
    const wrap = el("div", "t7wrap"); wrap.innerHTML = x.html;      // bảng dựng sẵn ở máy chủ (đã escape)
    const more = el("details", "t7more");
    more.append(el("summary", "", "Bảng đối chiếu Nhánh 2 / Nhánh 1 · lịch sử sửa"));
    const hw = el("div", "t7wrap"); hw.innerHTML = x.helper;
    const ul = el("ul"); x.log.forEach((l) => ul.append(el("li", "", `${l.at} · ${l.by || "tool"} · ${l.what}`)));
    more.append(hw, ul);
    const foot = el("footer");
    const png = el("a", "", "⬇ Tải ảnh"); png.href = `${D.base}/${x.day}.png`; png.download = "";
    const xl = el("a", "", "⬇ Xuất Excel"); xl.href = `${D.base}/${x.day}.xlsx`; xl.download = "";
    foot.append(png, xl);
    if (D.can_edit) { const b = el("button", "btn", "✎ Sửa"); b.type = "button"; b.onclick = () => openEd(x); foot.append(b); }
    card.append(head, wrap, more, foot);
    list.append(card);
  });

  // hộp sửa: mỗi ca 1 cột, mỗi số 1 dòng
  const grid = $("ed-grid");
  grid.append(el("span"), ...SHIFTS.map((s) => el("b", "", s)));
  FIELDS.forEach((f) => {
    grid.append(el("label", "", D.fields[f]));
    SHIFTS.forEach((s) => { const i = el("input"); i.type = "number"; i.min = "0"; i.step = "1"; i.dataset.s = s; i.dataset.f = f;
      i.setAttribute("aria-label", `${s} ${D.fields[f]}`); grid.append(i); });
  });
  let cur = null;
  const openEd = (x) => {
    cur = x;
    $("ed-title").textContent = x ? "Sửa số liệu " + x.title : "Thêm số liệu Thứ 7";
    $("ed-day-row").hidden = !!x;
    $("ed-day").value = "";
    grid.querySelectorAll("input").forEach((i) => { const v = x ? x.shifts[i.dataset.s][i.dataset.f] : null; i.value = v == null ? "" : v; });
    $("ed-note").value = x ? x.note : "- Tỷ lệ đáp ứng:\\n- Xử lý DSKH:\\n- Không phát sinh vấn đề bất thường trong ngày làm việc.";
    $("ed-err").textContent = "";
    $("ed").showModal();
  };
  $("ed-cancel").onclick = () => $("ed").close();
  $("ed-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const day = cur ? cur.day : $("ed-day").value;
    if (!day) { $("ed-err").textContent = "Chọn ngày Thứ 7."; return; }
    const shifts = {};
    SHIFTS.forEach((s) => { shifts[s] = {}; });
    grid.querySelectorAll("input").forEach((i) => { shifts[i.dataset.s][i.dataset.f] = i.value === "" ? null : i.value; });
    $("ed-save").disabled = true;
    try {
      const r = await fetch(`${D.base}/${day}`, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": D.csrf },
        body: JSON.stringify({ shifts, note: $("ed-note").value }) });
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.detail || `Lỗi ${r.status}`); }
      location.reload();
    } catch (err) { $("ed-err").textContent = err.message; }
    finally { $("ed-save").disabled = false; }
  });
})();
</script>"""

_NGAY_BODY = """
<div class="bar"><span class="count" id="count"></span><span style="flex:1"></span><span id="acts"></span></div>
<div class="t7list" id="list"></div>
<dialog class="edit" id="ed" aria-labelledby="ed-title"><form id="ed-form" method="dialog">
  <h2 id="ed-title"></h2>
  <label id="ed-day-row" hidden>Ngày báo cáo <input type="date" id="ed-day"></label>
  <label>Nội dung báo cáo<textarea id="ed-text" maxlength="8000" rows="16"></textarea></label>
  <p class="sub">Báo cáo KPI tháng đọc dòng "- Tỷ lệ đáp ứng: x%", giải trình ngay dưới và dòng "- Xử lý DSKH". Đã sửa tay thì lượt task sau không ghi đè.</p>
  <div class="eact"><span class="eerr" id="ed-err" role="alert"></span>
    <button class="btn" type="button" id="ed-cancel">Hủy</button><button class="btn primary" type="submit" id="ed-save">Lưu</button></div>
</form></dialog>
"""

_NGAY_JS = """<script>
(() => {
  const D = JSON.parse(document.getElementById("ngay-data").textContent);
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  $("count").textContent = `${D.items.length} ngày`;
  const add = el("button", "btn", "+ Thêm ngày"); add.type = "button"; add.onclick = () => openEd(null);
  $("acts").append(add);
  const list = $("list");
  if (!D.items.length) list.append(el("p", "empty", "Chưa có số liệu ngày nào."));
  D.items.forEach((x) => {
    const card = el("article", "card");
    const head = el("header");
    head.append(el("h3", "", x.title));
    if (x.edited) head.append(el("span", "tag t-type", "Đã sửa tay"));
    head.append(el("span", "meta", x.meta));
    const pre = el("pre", "", x.text); pre.style.cssText = "white-space:pre-wrap;margin:8px 0;font:inherit";
    const more = el("details", "t7more");
    more.append(el("summary", "", "Lịch sử sửa"));
    const ul = el("ul"); x.log.forEach((l) => ul.append(el("li", "", `${l.at} · ${l.by || "tool"} · ${l.what}`)));
    more.append(ul);
    const foot = el("footer");
    const b = el("button", "btn", "✎ Sửa"); b.type = "button"; b.onclick = () => openEd(x); foot.append(b);
    card.append(head, pre, more, foot);
    list.append(card);
  });
  let cur = null;
  const openEd = (x) => {
    cur = x;
    $("ed-title").textContent = x ? "Sửa báo cáo " + x.title : "Thêm báo cáo 1 ngày";
    $("ed-day-row").hidden = !!x;
    $("ed-day").value = "";
    $("ed-text").value = x ? x.text : "";
    $("ed-err").textContent = "";
    $("ed").showModal();
  };
  $("ed-cancel").onclick = () => $("ed").close();
  $("ed-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const day = cur ? cur.day : $("ed-day").value;
    if (!day) { $("ed-err").textContent = "Chọn ngày báo cáo."; return; }
    $("ed-save").disabled = true;
    try {
      const r = await fetch(`${D.base}/${day}`, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": D.csrf },
        body: JSON.stringify({ text: $("ed-text").value }) });
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.detail || `Lỗi ${r.status}`); }
      location.reload();
    } catch (err) { $("ed-err").textContent = err.message; }
    finally { $("ed-save").disabled = false; }
  });
})();
</script>"""

_NS_BODY = """
<div class="bar"><select id="month" aria-label="Tháng"></select><span class="count" id="count"></span><span style="flex:1"></span>
  <span id="acts"></span><a class="btn" id="m-xlsx" download>⬇ Excel tháng</a><a class="btn" id="all-xlsx" download>⬇ Excel tất cả</a></div>
<div class="t7list" id="list"></div>
<dialog class="edit ns-ed" id="ed" aria-labelledby="ed-title"><form id="ed-form" method="dialog" novalidate>
  <h2 id="ed-title"></h2>
  <label id="ed-day-row" hidden>Ngày <input type="date" id="ed-day"></label>
  <div class="nswrap"><table class="nsgrid" id="ed-grid"></table></div>
  <fieldset class="pick"><legend>Người nghỉ</legend>
    <div class="pick-row"><input id="off-name" list="ns-names" placeholder="Gõ acc, vd PhuLV" aria-label="Acc người nghỉ" autocomplete="off">
      <select id="off-part" aria-label="Nghỉ buổi"><option value="">Cả ngày</option><option value="sáng">Sáng</option><option value="chiều">Chiều</option></select>
      <button class="btn" type="button" id="off-add">+ Thêm</button></div>
    <div class="chipset" id="off-list"></div><p class="hint" id="off-hint"></p></fieldset>
  <fieldset class="pick"><legend>Tăng cường kinh doanh</legend>
    <div class="pick-row"><input id="kd-name" list="ns-names" placeholder="Gõ acc" aria-label="Acc tăng cường kinh doanh" autocomplete="off">
      <button class="btn" type="button" id="kd-add">+ Thêm</button></div>
    <div class="chipset" id="kd-list"></div></fieldset>
  <datalist id="ns-names"></datalist>
  <div class="eact"><span class="eerr" id="ed-err" role="alert"></span>
    <button class="btn" type="button" id="ed-paste" hidden>📥 Dán</button>
    <button class="btn" type="button" id="ed-cancel">Hủy</button><button class="btn primary" type="submit" id="ed-save">Lưu</button></div>
</form></dialog>
"""

_NS_JS = """<script>
(() => {
  const D = JSON.parse(document.getElementById("ns-data").textContent);
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const num = (v) => { const x = parseFloat(String(v ?? "").replace(",", ".")); return isNaN(x) ? 0 : x; };
  const fmt = (x) => String(Math.round(x * 100) / 100).replace(".", ",");
  const ym = (m) => `Tháng ${Number(m.slice(5))}/${m.slice(0, 4)}`;
  $("month").append(...D.months.map((m) => { const o = el("option", "", ym(m)); o.value = m; return o; }));
  $("month").value = D.month;
  $("month").hidden = !D.months.length;
  $("month").onchange = () => { location.search = "?m=" + $("month").value; };
  $("count").textContent = D.items.length ? `${D.items.length} ngày` : "";
  $("m-xlsx").href = `${D.base}/thang-${D.month}.xlsx`;
  $("all-xlsx").href = `${D.base}/tat-ca.xlsx`;
  $("m-xlsx").hidden = $("all-xlsx").hidden = !D.items.length;
  if (D.can_edit) {
    const add = el("button", "btn", "+ Thêm ngày"); add.type = "button"; add.onclick = () => openEd(null); $("acts").append(add);
  } else if (!D.logged_in) {
    const a = el("a", "btn", "Đăng nhập để sửa"); a.href = "/login"; $("acts").append(a);
  }
  $("ns-names").append(...D.names.map((n) => { const o = el("option"); o.value = n; return o; }));
  // bộ nhớ Copy/Dán giữa các ngày: lưu localStorage để còn khi đổi tháng (trang tải lại)
  const CLIP_KEY = "ns-clip-" + D.base;
  const clip = {
    get: () => { try { return JSON.parse(localStorage.getItem(CLIP_KEY) || "null"); } catch (e) { return null; } },
    set: (x) => { try { localStorage.setItem(CLIP_KEY, JSON.stringify({ day: x.day, title: x.title, rows: x.rows, off: x.off, kd: x.kd })); }
                  catch (e) {} mem = x; },
  };
  let mem = null;
  const SRC = { copy: ["Tool copy từ ngày trước – cần xem lại", "t-next"], roster: ["Theo lịch Thứ 7 đã chốt", "t-now"],
    import: ["Nhập từ Google Sheet", "t-past"] };
  const list = $("list");
  if (!D.items.length) list.append(el("p", "empty", "Chưa có bảng nhân sự nào."));
  D.items.forEach((x) => {
    const card = el("article", "card" + (x.day === D.today ? " big" : ""));
    const head = el("header");
    head.append(el("h3", "", x.title + (x.day === D.today ? " · hôm nay" : "")));
    const src = !x.edited && SRC[x.source];
    if (src) head.append(el("span", "tag " + src[1], src[0]));
    head.append(el("span", "meta", x.meta));
    const wrap = el("div", "t7wrap"); wrap.innerHTML = x.html;      // bảng dựng sẵn ở máy chủ (đã escape)
    const foot = el("footer");
    const png = el("a", "", "⬇ Tải ảnh"); png.href = `${D.base}/${x.day}.png`; png.download = "";
    const xl = el("a", "", "⬇ Excel"); xl.href = `${D.base}/${x.day}.xlsx`; xl.download = "";
    foot.append(png, xl);
    if (D.can_edit) {
      const b = el("button", "btn", "✎ Sửa"); b.type = "button"; b.onclick = () => openEd(x);
      const c = el("button", "btn", "📋 Copy"); c.type = "button"; c.title = "Chép số liệu ngày này để dán sang ngày khác (nút Dán trong hộp Sửa)";
      c.onclick = () => { clip.set(x); c.textContent = "✔ Đã copy"; setTimeout(() => { c.textContent = "📋 Copy"; }, 1500); };
      foot.append(b, c);
    }
    const more = el("details", "t7more");
    more.append(el("summary", "", "Lịch sử sửa"));
    const ul = el("ul"); x.log.forEach((l) => ul.append(el("li", "", `${l.at} · ${l.by || "tool"} · ${l.what}`)));
    more.append(ul);
    card.append(head, wrap, foot, more);
    list.append(card);
  });

  // ----- hộp sửa: bảng ô số (bước 0,5) + ghi chú từng dòng; chọn tên người nghỉ / tăng cường KD -----
  const grid = $("ed-grid");
  const hr = el("tr");
  hr.append(el("th", "", "Nhóm việc"), ...D.cols.map(([, l]) => el("th", "", l)), el("th", "", "Tổng NS"), el("th", "", "Ghi chú"));
  grid.append(hr);
  const tot = {};
  D.groups.forEach(([g, label]) => {
    const tr = el("tr"); tr.dataset.g = g;
    tr.append(el("th", "", label));
    D.cols.forEach(([c, cl]) => {
      const td = el("td"), i = el("input"); i.type = "number"; i.min = "0"; i.step = "0.5"; i.inputMode = "decimal";
      i.dataset.c = c; i.setAttribute("aria-label", `${label} – ${cl}`); td.append(i); tr.append(td);
    });
    tr.append(el("td", "rt"));
    const td = el("td"), n = el("input"); n.dataset.c = "note"; n.maxLength = 300; n.setAttribute("aria-label", `${label} – ghi chú`);
    td.append(n); tr.append(td);
    grid.append(tr);
  });
  const ft = el("tr", "tot"); ft.append(el("th", "", "Tổng NS"));
  [...D.cols.map(([c]) => c), "total"].forEach((c) => { tot[c] = el("td"); ft.append(tot[c]); });
  ft.append(el("td"));
  grid.append(ft);
  let off = [], kd = [], cur = null;
  const recalc = () => {
    const sums = { total: 0 };
    D.cols.forEach(([c]) => { sums[c] = 0; });
    grid.querySelectorAll("tr[data-g]").forEach((tr) => {
      let rowSum = 0;
      tr.querySelectorAll("input[type=number]").forEach((i) => { const v = num(i.value); sums[i.dataset.c] += v;
        if (D.total_cols.includes(i.dataset.c)) rowSum += v; });
      tr.querySelector(".rt").textContent = fmt(rowSum); sums.total += rowSum;
    });
    Object.entries(tot).forEach(([c, td]) => { td.textContent = fmt(sums[c]); });
    const picked = off.reduce((a, o) => a + (o.part ? 0.5 : 1), 0);
    const h = $("off-hint");
    h.textContent = off.length || sums.nghi ? `Đã chọn ${fmt(picked)} người nghỉ · cột NS nghỉ (dòng Tổng NS) = ${fmt(sums.nghi)}`
      + (picked !== sums.nghi ? " – chưa khớp, kiểm tra lại số NS nghỉ từng nhóm." : " ✔") : "";
    h.classList.toggle("warn", picked !== sums.nghi);
  };
  grid.addEventListener("input", recalc);
  const chips = (box, arr, label) => {
    box.replaceChildren(...arr.map((o, k) => {
      const c = el("span", "pchip", label(o));
      const x = el("button", "", "×"); x.type = "button"; x.setAttribute("aria-label", "Bỏ " + label(o));
      x.onclick = () => { arr.splice(k, 1); draw(); };
      c.append(x); return c;
    }));
  };
  const draw = () => {
    chips($("off-list"), off, (o) => o.acc + (o.part ? ` (nghỉ ${o.part})` : ""));
    chips($("kd-list"), kd, (a) => a);
    recalc();
  };
  const addName = (input, push) => {
    const acc = input.value.trim();
    if (!acc) return;
    if (!/^[\\w.\\-]{1,40}$/.test(acc)) { $("ed-err").textContent = `Tên '${acc}' không hợp lệ.`; return; }
    $("ed-err").textContent = "";
    push(acc); input.value = ""; input.focus(); draw();
  };
  const addOff = () => addName($("off-name"), (acc) => {
    off = off.filter((o) => o.acc.toLowerCase() !== acc.toLowerCase()); off.push({ acc, part: $("off-part").value }); });
  const addKd = () => addName($("kd-name"), (acc) => { if (!kd.some((a) => a.toLowerCase() === acc.toLowerCase())) kd.push(acc); });
  $("off-add").onclick = addOff; $("kd-add").onclick = addKd;
  $("off-name").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addOff(); } });
  $("kd-name").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); addKd(); } });

  const latest = D.items[0];
  const fill = (src) => {
    grid.querySelectorAll("tr[data-g]").forEach((tr) => {
      const row = (src && src.rows && src.rows[tr.dataset.g]) || {};
      tr.querySelectorAll("input").forEach((i) => { const v = row[i.dataset.c]; i.value = v == null ? (i.dataset.c === "note" ? "" : 0) : v; });
    });
    off = src ? (src.off || []).map((o) => ({ ...o })) : []; kd = src ? [...(src.kd || [])] : [];
    draw();
  };
  const openEd = (x) => {
    cur = x;
    $("ed-title").textContent = x ? "Sửa bảng nhân sự " + x.title : "Thêm bảng nhân sự";
    $("ed-day-row").hidden = !!x;
    $("ed-day").value = x ? "" : D.today;
    $("ed-err").textContent = "";
    fill(x || latest);                  // thêm ngày mới: điền sẵn số của ngày mới nhất đang xem
    const c = clip.get() || mem;
    $("ed-paste").hidden = !c || (x && c.day === x.day);
    if (c) $("ed-paste").textContent = `📥 Dán số liệu ${c.title}`;
    $("ed").showModal();
  };
  $("ed-paste").onclick = () => {
    const c = clip.get() || mem;
    if (!c) return;
    fill(c);
    $("ed-err").textContent = `Đã dán từ ${c.title} – kiểm tra rồi bấm Lưu.`;
  };
  $("ed-cancel").onclick = () => $("ed").close();
  $("ed-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const day = cur ? cur.day : $("ed-day").value;
    if (!day) { $("ed-err").textContent = "Chọn ngày."; return; }
    const rows = {};
    grid.querySelectorAll("tr[data-g]").forEach((tr) => {
      rows[tr.dataset.g] = {};
      tr.querySelectorAll("input").forEach((i) => { rows[tr.dataset.g][i.dataset.c] = i.value; });
    });
    $("ed-save").disabled = true;
    try {
      const r = await fetch(`${D.base}/${day}`, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": D.csrf },
        body: JSON.stringify({ rows, off, kd }) });
      if (!r.ok) { const j = await r.json().catch(() => ({})); throw new Error(j.detail || `Lỗi ${r.status}`); }
      location.search = "?m=" + day.slice(0, 7);
    } catch (err) { $("ed-err").textContent = err.message; }
    finally { $("ed-save").disabled = false; }
  });
})();
</script>"""

_CC_BODY = """
<div class="bar"><button class="btn" type="button" id="wk-prev" aria-label="Tuần trước">◀</button>
  <select id="wk" aria-label="Tuần"></select><button class="btn" type="button" id="wk-next" aria-label="Tuần sau">▶</button>
  <label class="me-pick">Tôi là <select id="me" aria-label="Tôi là"><option value="">– chọn tên –</option></select></label>
  <span class="ccst" id="st" role="status" aria-live="polite"></span><span style="flex:1"></span>
  <button class="btn" type="button" id="wk-new" hidden>+ Tạo tuần mới</button>
  <button class="btn" type="button" id="cc-copy" title="Chép bảng đang xem để dán (Ctrl+V) vào Excel">📋 Copy</button>
  <a class="btn" id="wk-xlsx" download>⬇ Excel tuần</a></div>
<nav class="seg" id="seg" aria-label="Bảng"></nav>
<section id="pane"></section>
<details class="t7more" id="logbox"><summary>Lịch sử sửa tuần này</summary><ul id="log"></ul></details>
"""

_CC_JS = """<script>
(() => {
  const D = JSON.parse(document.getElementById("cc-data").textContent);
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const fmt = (x) => String(Math.round(x * 100) / 100).replace(".", ",");
  const ME_KEY = "cc-me-" + D.base, TAB_KEY = "cc-tab";
  const store = { get: (k) => { try { return localStorage.getItem(k) || ""; } catch (e) { return ""; } },
                  set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) {} } };
  let W = D.week, tab = D.view === "tong" ? "tong" : (store.get(TAB_KEY) || "att");
  if (!["att", "ot", "chat", "tong", "nv"].includes(tab)) tab = "att";

  // ----- tuần, tôi là -----
  $("wk").append(...D.keys.map(([k, t]) => { const o = el("option", "", t + (k === D.today_key ? " · tuần này" : "")); o.value = k; return o; }));
  $("wk").value = D.key;
  const go = (k) => { if (k) location.search = "?w=" + k; };
  $("wk").onchange = () => go($("wk").value);
  const idx = D.keys.findIndex(([k]) => k === D.key);
  $("wk-prev").disabled = idx < 0 || idx >= D.keys.length - 1; $("wk-next").disabled = idx <= 0;
  $("wk-prev").onclick = () => go((D.keys[idx + 1] || [])[0]); $("wk-next").onclick = () => go((D.keys[idx - 1] || [])[0]);
  $("wk-xlsx").href = `${D.base}/${D.key}.xlsx`;
  if (D.is_admin) {           // chỉ Quản trị: tạo tay tuần kế tiếp tuần mới nhất
    $("wk-new").hidden = false;
    $("wk-new").onclick = async () => {
      if (!confirm("Tạo tuần kế tiếp tuần mới nhất? (chép danh sách NV + lịch 17h từ tuần trước, các ô để trống)")) return;
      try {
        const r = await fetch(`${D.base}-tuan-moi`, { method: "POST", headers: { "X-CSRF-Token": D.csrf } });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.detail || `Lỗi ${r.status}`);
        go(j.key);
      } catch (err) { $("st").textContent = err.message; $("st").classList.add("bad"); }
    };
  }
  $("wk-xlsx").hidden = !D.key;
  const fillMe = () => {
    const cur = $("me").value || store.get(ME_KEY) || D.user_acc;
    $("me").replaceChildren($("me").options[0], ...(W ? W.staff : []).map((s) => { const o = el("option", "", s.acc); o.value = s.acc; return o; }));
    $("me").value = (W && W.staff.some((s) => s.acc === cur)) ? cur : "";
  };
  $("me").onchange = () => { store.set(ME_KEY, $("me").value); render(); };
  const me = () => $("me").value;

  // ----- lưu từng ô -----
  const status = (text, bad) => { $("st").textContent = text; $("st").classList.toggle("bad", !!bad); };
  const save = async (changes) => {
    if (!me()) { status("Chọn 'Tôi là …' trước khi sửa.", true); $("me").focus(); return false; }
    status("Đang lưu…");
    try {
      const r = await fetch(`${D.base}/${D.key}`, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": D.csrf },
        body: JSON.stringify({ by: me(), changes }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || `Lỗi ${r.status}`);
      W = j.week; status("Đã lưu ✓"); drawLog(); totals(); return true;
    } catch (err) { status(err.message, true); return false; }
  };

  // ----- bảng -----
  const dates = (() => { const s = new Date(W ? W.start + "T00:00:00" : Date.now()), o = {};
    D.days.forEach(([k, , off]) => { const d = new Date(s); d.setDate(d.getDate() + off);
      o[k] = `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`; }); return o; })();
  const rows = () => { const list = [...W.staff]; const i = list.findIndex((s) => s.acc === me());
    if (i > 0) list.unshift(...list.splice(i, 1)); return list; };      // dòng của tôi lên đầu
  const cell = (t, acc, c) => ((W.cells[t] || {})[acc] || {})[c];
  const sum = (o) => Object.values(o || {}).reduce((a, v) => a + (Number(v) || 0), 0);
  const dayHead = (k) => { const th = el("th", "", k.toUpperCase()); th.append(el("small", "", dates[k] || "")); return th; };
  const nameCell = (s) => { const th = el("th", "nm", s.acc); th.scope = "row"; if (s.acc === me()) th.append(el("span", "you", "bạn")); return th; };
  const numInput = (t, acc, c, label, disabled) => {
    const i = el("input"); i.type = "number"; i.min = "0"; i.step = "0.25"; i.inputMode = "decimal";
    const v = cell(t, acc, c); i.value = v == null ? "" : v; i.setAttribute("aria-label", `${acc} – ${label}`);
    if (disabled) { i.disabled = true; i.title = "Đăng nhập PPC để sửa"; }
    i.onchange = async () => { if (!(await save([{ table: t, acc, col: c, value: i.value }]))) { const v2 = cell(t, acc, c); i.value = v2 == null ? "" : v2; } };
    return i;
  };
  const noteInput = (part, acc, disabled) => {
    const i = el("input", "note"); i.maxLength = 500; i.value = (W.notes[part] || {})[acc] || "";
    i.setAttribute("aria-label", `${acc} – ${part === "err" ? "lý do lỗi" : "ghi chú"}`);
    if (disabled) { i.disabled = true; i.title = "Đăng nhập PPC để sửa"; }
    i.onchange = async () => { if (!(await save([{ table: part + "_note", acc, col: "", value: i.value }]))) i.value = (W.notes[part] || {})[acc] || ""; };
    return i;
  };
  const totals = () => document.querySelectorAll("[data-tot]").forEach((td) => {
    const [t, acc] = td.dataset.tot.split("|");
    if (t === "att") td.textContent = fmt(Object.values(W.cells.att[acc] || {}).filter((v) => v === 1).length);
    else if (t === "fine") td.textContent = ((((W.cells.err[acc] || {}).n) || 0) * D.fine).toLocaleString("vi-VN");
    else if (t === "ot") td.textContent = fmt(D.days.reduce((a, [k]) => a + (Number((W.cells.ot[acc] || {})[k]) || 0), 0));   // không gồm CN, lễ
    else td.textContent = fmt(sum(W.cells[t][acc]));
  });
  const totCell = (t, acc) => { const td = el("td", "tot"); td.dataset.tot = `${t}|${acc}`; return td; };
  const table = (heads) => { const tb = el("table", "ccg"); const tw = el("div", "ccwrap"); tw.append(tb); tb.append(...heads); return [tw, tb]; };

  const drawAtt = (pane) => {
    const h1 = el("tr", "hd"), h2 = el("tr", "hd hd2");
    h1.append(Object.assign(el("th", "stt", "STT"), { rowSpan: 2 }), Object.assign(el("th", "nm", "NV"), { rowSpan: 2 }));
    D.days.forEach(([k]) => { const th = dayHead(k); th.colSpan = 2; th.classList.add("de"); h1.append(th); h2.append(el("th", "", "Sáng"), el("th", "de", "Chiều")); });
    h1.append(Object.assign(el("th", "", "Tổng"), { rowSpan: 2 }));
    const [tw, tb] = table([h1, h2]);
    rows().forEach((s, n) => {
      const tr = el("tr", s.acc === me() ? "mine" : ""); const th = nameCell(s);
      tr.append(el("td", "stt", n + 1));
      const all = el("button", "mini", "✓ cả tuần"); all.type = "button"; all.title = "Chấm 1 cho cả 12 buổi";
      all.onclick = async () => { if (await save(D.att_cols.map((c) => ({ table: "att", acc: s.acc, col: c, value: 1 })))) render(); };
      if (s.acc === me()) th.append(all);
      tr.append(th);
      D.att_cols.forEach((c) => {
        const td = el("td", c.endsWith("C") ? "de" : ""), b = el("button", "ck"); b.type = "button";
        const show = () => { const v = cell("att", s.acc, c); b.textContent = v == null ? "" : v; b.className = "ck v" + (v == null ? "x" : v);
          b.setAttribute("aria-label", `${s.acc} ${c.slice(0, 2).toUpperCase()} ${c.endsWith("S") ? "sáng" : "chiều"}: ${v == null ? "trống" : v}`); };
        b.onclick = async () => { const v = cell("att", s.acc, c); if (await save([{ table: "att", acc: s.acc, col: c, value: v === 1 ? 0 : 1 }])) show(); };
        show(); td.append(b); tr.append(td);
      });
      tr.append(totCell("att", s.acc)); tb.append(tr);
    });
    pane.append(el("p", "hint", "Bấm ô để chấm: 1 = đi làm, 0 = nghỉ (bấm lại để đổi)."), tw);
  };

  const drawOt = (pane) => {
    const h = el("tr", "hd"); h.append(el("th", "stt", "STT"), el("th", "nm", "NV"), el("th", "", "Nhóm"));
    D.ot_cols.forEach(([c, l]) => h.append(D.days.some(([k]) => k === c) ? dayHead(c) : el("th", "", c === "le" ? "Lễ" : l)));
    const showErr = D.logged_in || Object.values(W.cells.err).some((r) => r && r.n);
    h.append(Object.assign(el("th", "", "Tổng"), { title: "Không gồm CN và lễ" }));
    if (showErr) ["Số lỗi", "Tiền phạt", "Lý do lỗi"].forEach((x) => h.append(el("th", "", x)));
    h.append(Object.assign(el("th", "", "Ghi chú"), { title: "vd: trực KD 12/11 13h–17h" }));
    const [tw, tb] = table([h]);
    rows().forEach((s, n) => {
      const tr = el("tr", s.acc === me() ? "mine" : ""); tr.append(el("td", "stt", n + 1), nameCell(s), el("td", "grp", s.group || ""));
      D.ot_cols.forEach(([c, l]) => { const td = el("td"); td.append(numInput("ot", s.acc, c, l)); tr.append(td); });
      tr.append(totCell("ot", s.acc));
      const otNote = () => { const r2 = el("td", "nt"); r2.append(noteInput("ot", s.acc)); tr.append(r2); tb.append(tr); };
      if (!showErr) { otNote(); return; }
      if (!D.logged_in) {
        tr.append(el("td", "", cell("err", s.acc, "n") || ""), totCell("fine", s.acc), el("td", "txt", (W.notes.err || {})[s.acc] || ""));
        otNote(); return;
      }
      const e = el("td"), i = el("input"); i.type = "number"; i.min = "0"; i.step = "1"; const ev = cell("err", s.acc, "n"); i.value = ev == null ? "" : ev;
      i.setAttribute("aria-label", `${s.acc} – số lỗi`);
      if (!D.logged_in) { i.disabled = true; i.title = "Đăng nhập PPC để sửa"; }
      i.onchange = async () => { if (!(await save([{ table: "err", acc: s.acc, col: "n", value: i.value }]))) { const v = cell("err", s.acc, "n"); i.value = v == null ? "" : v; } };
      e.append(i); tr.append(e, totCell("fine", s.acc));
      const r1 = el("td", "nt"); r1.append(noteInput("err", s.acc)); tr.append(r1); otNote();
    });
    pane.append(el("h3", "ccsec", "Giờ làm thêm"), el("p", "hint", "Bấm vào ô để nhập số giờ (lẻ 0,25). Tổng không gồm CN và lễ (tính riêng)."
      + (showErr ? ` Số lỗi, lý do: người đăng nhập PPC nhập; phạt = lỗi × ${D.fine.toLocaleString("vi-VN")}đ.` : "")), tw);
    drawRota(pane);
  };

  // lịch làm thêm 17h00 – 17h30: bảng Thứ 2 → Thứ 6, mỗi ô là danh sách NV (× bỏ, chọn để thêm)
  const drawRota = (pane) => {
    const names = (k) => (W.rota[k] || "").split(",").map((x) => x.trim()).filter(Boolean);
    const h = el("tr", "hd"); h.append(...D.rota_days.map(([, l]) => el("th", "", l)));
    const tr = el("tr");
    D.rota_days.forEach(([k, l]) => {
      const td = el("td"), list = names(k);
      const put = async (next) => { if (await save([{ table: "rota", acc: "", col: k, value: next.join(", ") }])) drawRota(pane); };
      list.forEach((nm) => { const r = el("div", "rn"); r.append(el("span", "", nm));
        const x = el("button", "", "×"); x.type = "button"; x.title = `Bỏ ${nm} khỏi ${l}`; x.setAttribute("aria-label", x.title);
        x.onclick = () => put(list.filter((y) => y !== nm)); r.append(x); td.append(r); });
      const sel = el("select"); sel.setAttribute("aria-label", `Thêm NV làm thêm ${l}`);
      const first = el("option", "", "+ thêm NV"); first.value = "";
      sel.append(first, ...W.staff.filter((s) => !list.includes(s.acc)).map((s) => { const o = el("option", "", s.acc); o.value = s.acc; return o; }));
      sel.onchange = () => { if (sel.value) put([...list, sel.value]); };
      td.append(sel); tr.append(td);
    });
    const tb = el("table", "ccg rt"); tb.append(h, tr); const tw = el("div", "ccwrap"); tw.append(tb);
    const box = el("div"); box.id = "rota-box"; box.append(el("h3", "ccsec", "Làm thêm 17h00 – 17h30"), tw);
    const old = $("rota-box"); if (old) old.replaceWith(box); else pane.append(box);
  };

  const drawChat = (pane) => {
    const h = el("tr", "hd"); h.append(el("th", "stt", "STT"), el("th", "nm", "NV"), el("th", "", "Nhóm"));
    D.days.forEach(([k]) => h.append(dayHead(k)));
    h.append(el("th", "", "Tổng"), el("th", "", "Ghi chú"));
    const [tw, tb] = table([h]);
    rows().forEach((s, n) => {
      const tr = el("tr", s.acc === me() ? "mine" : ""); tr.append(el("td", "stt", n + 1), nameCell(s), el("td", "grp", s.group || ""));
      D.days.forEach(([k, l]) => { const td = el("td"); td.append(numInput("chat", s.acc, k, "care chat " + l)); tr.append(td); });
      const nt = el("td", "nt"); nt.append(noteInput("chat", s.acc));
      tr.append(totCell("chat", s.acc), nt); tb.append(tr);
    });
    pane.append(el("p", "hint", "Bấm vào ô để nhập số giờ care chat."), tw);
  };

  const GROUPS = () => [...new Set(["Nghe", "Gọi", "Chat", "XL Mail CA", ...W.staff.map((s) => s.group).filter(Boolean)])];
  const drawStaff = (pane) => {
    const dl = el("datalist"); dl.id = "cc-groups"; dl.append(...GROUPS().map((g) => { const o = el("option"); o.value = g; return o; }));
    const h = el("tr", "hd"); h.append(el("th", "stt", "STT"), el("th", "", "Acc"), el("th", "", "Nhóm"), el("th", "", ""));
    const [tw, tb] = table([h]);
    const staffSave = async (changes, after) => { if (await save(changes)) { if (after) after(); fillMe(); render(); return true; } render(); return false; };
    W.staff.forEach((s, n) => {
      const tr = el("tr", s.acc === me() ? "mine" : ""); tr.append(el("td", "stt", n + 1));
      const a = el("td", "wide"), ai = el("input"); ai.value = s.acc; ai.setAttribute("aria-label", `Tên acc dòng ${n + 1}`);
      ai.onchange = () => { const v = ai.value.trim(), wasMe = s.acc === me();
        if (!v || v === s.acc) { ai.value = s.acc; return; }
        staffSave([{ table: "staff", acc: s.acc, col: "rename", value: v }], () => { if (wasMe) store.set(ME_KEY, v); }); };
      a.append(ai);
      const g = el("td", "wide"), gi = el("input"); gi.value = s.group || ""; gi.setAttribute("list", "cc-groups");
      gi.setAttribute("aria-label", `Nhóm của ${s.acc}`);
      gi.onchange = () => staffSave([{ table: "staff", acc: s.acc, col: "group", value: gi.value }]);
      g.append(gi);
      const d = el("td"), x = el("button", "del", "Xóa"); x.type = "button"; x.setAttribute("aria-label", `Xóa ${s.acc}`);
      x.onclick = () => { if (confirm(`Xóa ${s.acc} khỏi Chấm công từ tuần này? (số đã chấm vẫn được giữ, thêm lại là hiện)`))
        staffSave([{ table: "staff", acc: s.acc, col: "del", value: "" }]); };
      d.append(x); tr.append(a, g, d); tb.append(tr);
    });
    const tr = el("tr", "addrow"); tr.append(el("td", "stt", "+"));
    const a = el("td", "wide"), ai = el("input"); ai.placeholder = "Acc mới, vd AnNV"; ai.setAttribute("aria-label", "Acc mới"); a.append(ai);
    const g = el("td", "wide"), gi = el("input"); gi.placeholder = "Nhóm"; gi.setAttribute("list", "cc-groups"); gi.setAttribute("aria-label", "Nhóm của acc mới"); g.append(gi);
    const d = el("td"), add = el("button", "add-btn", "Thêm"); add.type = "button"; d.append(add);
    add.onclick = () => { if (ai.value.trim()) staffSave([{ table: "staff", acc: ai.value.trim(), col: "add", value: gi.value }]); else ai.focus(); };
    ai.onkeydown = gi.onkeydown = (e) => { if (e.key === "Enter") add.click(); };
    tr.append(a, g, d); tb.append(tr);
    pane.append(dl, el("p", "hint", "Sửa tên / nhóm: gõ rồi bấm ra ngoài là lưu. Thay đổi áp dụng cho tuần đang xem và các tuần tạo sau."), tw);
  };

  const drawTong = (pane) => {
    const asc = [...D.keys].reverse();
    const pick = (id, val) => { const s = el("select"); s.id = id; s.append(...asc.map(([k, t]) => { const o = el("option", "", t); o.value = k; return o; })); s.value = val; return s; };
    const bar = el("div", "rota"); const a = pick("t-a", D.a), b = pick("t-b", D.b);
    const btn = el("button", "btn primary", "Xem"); btn.type = "button";
    btn.onclick = () => { location.search = `?view=tong&a=${a.value}&b=${b.value}`; };
    const xl = el("a", "btn", "⬇ Excel"); xl.href = `${D.base}/tong.xlsx?a=${D.a}&b=${D.b}`; xl.download = "";
    bar.append(el("b", "", "Tổng giờ làm thêm từ"), a, el("span", "", "đến"), b, btn, xl);
    pane.append(bar);
    const S = D.summary;
    if (!S || !S.keys.length) { pane.append(el("p", "empty", "Chọn tuần rồi bấm Xem.")); return; }
    const h = el("tr", "hd"); h.append(el("th", "nm", "NV"), ...S.keys.map((k) => el("th", "", "Tuần " + Number(k.slice(6)))), el("th", "", "Tổng"));
    const [tw, tb] = table([h]);
    Object.entries(S.rows).sort((x, y) => (x[0] === me() ? -1 : y[0] === me() ? 1 : 0)).forEach(([acc, per]) => {
      const tr = el("tr", acc === me() ? "mine" : ""); tr.append(nameCell({ acc }));
      S.keys.forEach((k) => tr.append(el("td", "", per[k] == null ? "" : fmt(per[k]))));
      tr.append(el("td", "tot", fmt(sum(per)))); tb.append(tr);
    });
    pane.append(tw);
  };

  const TABS = [["att", "Chấm công"], ["ot", "Giờ làm thêm"], ["chat", "Care chat"], ["tong", "Tổng giờ làm thêm"], ["nv", "Danh sách NV"]];
  $("seg").append(...TABS.map(([k, l]) => { const b = el("button", "", l); b.type = "button"; b.dataset.k = k;
    b.onclick = () => { if (k === "tong" && D.view !== "tong") { store.set(TAB_KEY, "tong"); location.search = "?view=tong"; return; }
      if (k !== "tong" && D.view === "tong") { store.set(TAB_KEY, k); location.search = ""; return; }
      tab = k; store.set(TAB_KEY, k); render(); }; return b; }));
  const drawLog = () => { $("log").replaceChildren(...((W && W.log) || []).slice(-60).reverse().map((l) => el("li", "", `${l.at} · ${l.by} · ${l.what}`))); };
  const render = () => {
    document.querySelectorAll("#seg button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.k === tab)));
    const pane = $("pane"); pane.replaceChildren();
    $("logbox").hidden = tab === "tong" || !W;
    if (tab === "tong") { drawTong(pane); return; }
    if (!W) { pane.append(el("p", "empty", "Chưa có tuần nào.")); return; }
    ({ att: drawAtt, ot: drawOt, chat: drawChat, nv: drawStaff })[tab](pane); totals(); drawLog();
  };
  // người khác vừa sửa: quay lại trang thì tải lại số mới (không làm khi đang gõ dở)
  document.addEventListener("visibilitychange", async () => {
    if (document.hidden || !W || tab === "tong" || document.activeElement?.tagName === "INPUT") return;
    try { const r = await fetch(`${D.base}/${D.key}.json`); if (r.ok) { W = await r.json(); render(); } } catch (e) {}
  });
  // 📋 Copy: chép các bảng đang xem (giá trị ô, bỏ nút / ô chọn) dạng HTML + TSV để dán vào Excel
  $("cc-copy").onclick = async () => {
    const src = [...$("pane").querySelectorAll("table")];
    if (!src.length) { status("Không có bảng để copy.", true); return; }
    const html = [], text = [];
    src.forEach((t) => {
      const c = t.cloneNode(true), oi = t.querySelectorAll("input");
      c.querySelectorAll("input").forEach((i, k) => { const v = oi[k].value;      // clone không giữ giá trị đang gõ -> lấy từ bảng gốc
        i.replaceWith(oi[k].type === "number" && v !== "" ? fmt(Number(v)) : v); });
      c.querySelectorAll("td").forEach((td) => { const nm = td.querySelectorAll(".rn span");
        if (nm.length) td.textContent = [...nm].map((x) => x.textContent).join(", "); });   // lịch 17h: gộp tên trong 1 ô
      c.querySelectorAll("select, button.mini, .you").forEach((x) => x.remove());
      c.querySelectorAll("button").forEach((x) => x.replaceWith(x.textContent));
      c.querySelectorAll("small").forEach((x) => x.prepend(" "));
      c.setAttribute("border", "1");
      html.push(c.outerHTML);
      text.push([...c.rows].map((r) => [...r.cells].map((x) => x.textContent.trim() + "\\t".repeat(x.colSpan - 1)).join("\\t")).join("\\n"));
    });
    const h = html.join("<br>"), tx = text.join("\\n\\n");
    try {
      await navigator.clipboard.write([new ClipboardItem({ "text/html": new Blob([h], { type: "text/html" }),
        "text/plain": new Blob([tx], { type: "text/plain" }) })]);
    } catch (e) {        // trình duyệt chặn Clipboard API: chọn bảng tạm rồi execCommand
      const box = el("div"); box.innerHTML = h; box.style.cssText = "position:fixed;left:-9999px;top:0"; document.body.append(box);
      const r = document.createRange(), sel = getSelection(); r.selectNodeContents(box); sel.removeAllRanges(); sel.addRange(r);
      const ok = document.execCommand("copy"); sel.removeAllRanges(); box.remove();
      if (!ok) { status("Trình duyệt chặn copy – dùng ⬇ Excel tuần.", true); return; }
    }
    status("Đã copy bảng – dán (Ctrl+V) vào Excel ✓");
  };
  fillMe(); render();
})();
</script>"""

_DK_BODY = """
<div class="bar" id="dk-new" hidden><input id="dk-title" maxlength="80" placeholder="vd Trực lễ 24/11/2026 hoặc Trực Tết từ 14/02 - 20/02/2027 (tự điền Ngày trực)" aria-label="Tiêu đề danh sách mới">
  <button class="btn primary" type="button" id="dk-create">+ Tạo danh sách</button>
  <span class="ccst" id="dk-st" role="status" aria-live="polite"></span></div>
<p class="ccst" id="dk-st2" role="status" aria-live="polite"></p>
<datalist id="dk-staff"></datalist>
<section id="dk"></section>
"""

_DK_JS = """<script>
(() => {
  const D = JSON.parse(document.getElementById("dk-data").textContent);
  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  let data = D.data, archOpen = false;
  const stEl = D.manager ? $("dk-st") : $("dk-st2");
  const status = (t, bad) => { stEl.textContent = t; stEl.classList.toggle("bad", !!bad); };
  $("dk-staff").append(...D.staff.map((a) => { const o = el("option"); o.value = a; return o; }));
  const call = async (op, id, value, onOk) => {
    status("Đang lưu…");
    try {
      const r = await fetch(D.base, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": D.csrf },
        body: JSON.stringify({ op, id, value }) });
      const j = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(j.detail || `Lỗi ${r.status}`);
      data = j.data; if (onOk) onOk(); status("Đã lưu ✓"); render(); return true;
    } catch (err) { status(err.message, true); return false; }
  };
  // ---- Bảng lịch trực (chỉ admin sửa; sửa trên bản nháp trong trình duyệt, tự lưu sau ~1,2 giây) ----
  const drafts = {};                                        // id danh sách -> {t, dirty, ver, timer, saving}
  // tự lưu bảng (anh HuyLV 19/11 – hay quên bấm Lưu): ngừng sửa ~1,2 giây là ghi, KHÔNG vẽ lại bảng (giữ con trỏ đang gõ)
  const autoSave = async (id) => {
    const d = drafts[id];
    if (!d || !d.dirty) return true;
    clearTimeout(d.timer); d.timer = null;
    if (d.saving) { d.again = true; return d.saving; }
    const ver = d.ver;
    status("Đang lưu bảng…");
    d.saving = (async () => {
      try {
        const r = await fetch(D.base, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": D.csrf },
          body: JSON.stringify({ op: "t_save", id, value: d.t }) });
        const j = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(j.detail || `Lỗi ${r.status}`);
        data = j.data;
        if (d.ver === ver) d.dirty = false;              // có sửa thêm trong lúc gửi -> còn dirty, lưu tiếp
        status("Đã lưu bảng ✓"); return true;
      } catch (err) { status("Chưa lưu được bảng: " + err.message, true); return false; }
      finally { d.saving = null; if (d.again && d.dirty) { d.again = false; d.timer = setTimeout(() => autoSave(id), 300); } }
    })();
    return d.saving;
  };
  const finalize = async (id, replace) => {      // Chốt = đưa sang Lịch trực lễ (nháp); 409 = đang có đợt khác -> hỏi thay
    status("Đang chốt + đưa sang Lịch trực lễ…");
    try {
      const r = await fetch(D.base, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": D.csrf },
        body: JSON.stringify({ op: "t_final", id, value: { replace } }) });
      const j = await r.json().catch(() => ({}));
      if (r.status === 409) return confirm(j.detail) ? finalize(id, true) : status("Chưa chốt – giữ đợt đang có bên Lịch trực lễ.", true);
      if (!r.ok) throw new Error(j.detail || `Lỗi ${r.status}`);
      data = j.data; render(); status(j.pushed || "Đã chốt ✓");
    } catch (err) { status(err.message, true); }
  };
  const touch = (id) => { const d = drafts[id]; d.ver = (d.ver || 0) + 1; d.dirty = true;
    clearTimeout(d.timer); d.timer = setTimeout(() => autoSave(id), 1200); status("Đang chờ lưu…"); };
  const clone = (o) => JSON.parse(JSON.stringify(o));
  const norm = (s) => String(s || "").toLowerCase().replace(/\\s+/g, " ").trim();
  const accOf = (v) => (String(v || "").trim().match(/^[A-Za-z][\\w.]*/) || [""])[0].toLowerCase();
  const WD = ["Chủ nhật", "Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7"];
  const dayHead = (iso) => { const d = new Date(iso + "T00:00:00"); return [WD[d.getDay()], dmy(iso)]; };
  const nextDay = (iso) => { const d = new Date(iso + "T00:00:00"); d.setDate(d.getDate() + 1);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`; };
  const sortCols = (t) => {          // sắp cột theo ngày, ô trong các dòng đi theo cột
    const order = t.days.map((_, k) => k).sort((a, b) => t.days[a].localeCompare(t.days[b]));
    t.days = order.map((k) => t.days[k]);
    t.shifts.forEach((s) => { s.rows = s.rows.map((r) => order.map((k) => r[k])); });
  };
  window.addEventListener("beforeunload", (e) => { if (Object.values(drafts).some((d) => d.dirty)) { e.preventDefault(); e.returnValue = ""; } });
  const btn = (text, cls, fn, title) => { const b = el("button", "btn" + (cls ? " " + cls : ""), text); b.type = "button";
    if (title) b.title = title; b.onclick = fn; return b; };
  const tableBox = (l) => {
    const t0 = l.table;
    if (!t0) {
      if (!D.admin || l.archived) return null;
      const box = el("div", "bt");
      box.append(btn("+ Tạo bảng lịch trực", "primary", () => call("t_create", l.id), "Dựng bảng theo mẫu lịch trực lễ – cột = các ngày trực của danh sách"));
      return box;
    }
    const edit = D.admin && !t0.final && !t0.archived;
    let d = drafts[l.id];
    if (!edit) { delete drafts[l.id]; d = null; }
    else if (!d || !d.dirty) d = drafts[l.id] = { t: clone(t0), dirty: false };
    const t = d ? d.t : t0;
    const box = el("div", "bt"), head = el("div", "dkhead");
    head.append(el("span", "dkbadge " + (t0.archived ? "off" : t0.final ? "on" : "wait"),
      t0.archived ? "Bảng đã lưu trữ" : t0.final ? `Đã chốt ${t0.final_at}` : "Chờ duyệt"), el("b", "", "Bảng lịch trực"));
    const fileUrl = (ext) => `${D.base}/bang/${l.id}.${ext}`;
    const needSaved = (fn) => async () => { if (drafts[l.id] && drafts[l.id].dirty && !(await autoSave(l.id))) return; fn(); };
    const img = btn("📷 Tải ảnh", "", needSaved(() => { location.href = fileUrl("png"); }));
    const xls = btn("📊 Xuất Excel", "", needSaved(() => { location.href = fileUrl("xlsx"); }), "Đúng mẫu lịch trực lễ – import thẳng vào Lịch trực lễ được");
    head.append(el("span", "dkgap"));
    head.append(img, xls);
    if (D.admin && t0.archived) head.append(btn("↩ Khôi phục", "", () => call("t_restore", l.id)));
    else if (D.admin) {
      head.append(t0.final ? btn("↩ Bỏ chốt", "", () => call("t_unfinal", l.id), "Mở lại để sửa / xóa")
        : btn("✔ Chốt lịch", "primary", needSaved(() => {
          if (confirm(`Chốt bảng '${t0.title}'?
- Bảng sẽ khóa (muốn sửa phải Bỏ chốt)
- Bảng được đưa sang task Xếp lịch trực → Lịch trực Lễ dạng NHÁP để phân việc + chốt bên đó`)) finalize(l.id, false); }),
          "Khóa bảng + đưa sang Lịch trực lễ (nháp)"));
      if (t0.final && t0.pushed_at) {
        const go = el("a", "", "→ Mở Lịch trực Lễ để phân việc + chốt"); go.href = "/tasks/xep_lich";
        go.title = `Đã đưa sang Lịch trực lễ (nháp) lúc ${t0.pushed_at}`;
        go.onclick = () => { try { localStorage.setItem("ppc-roster-view", "holiday"); } catch (e) { /* bỏ qua */ } };
        head.append(go);
      }
      head.append(btn("🗄 Lưu trữ", "", () => { if (confirm("Lưu trữ bảng? NV sẽ không thấy nữa, khôi phục được.")) call("t_archive", l.id); }));
      const del = btn("🗑 Xóa bảng", "", () => { if (confirm(`Xóa hẳn bảng '${t0.title}'? Không khôi phục được.`)) call("t_delete", l.id, null, () => { delete drafts[l.id]; }); },
        t0.final ? "Bảng đã chốt – Bỏ chốt trước rồi mới xóa được" : "");
      del.disabled = !!t0.final; head.append(del);
    }
    const mark = () => { touch(l.id); refresh(); };
    const redraw = () => { touch(l.id); render(); };
    const reg = new Map(l.names.map((n) => [n.acc.toLowerCase(), n.acc]));
    const dl = el("datalist"); dl.id = `dk-reg-${l.id}`;
    dl.append(...[...l.names.map((n) => n.acc), ...D.staff.filter((a) => !reg.has(a.toLowerCase()))].map((a) => { const o = el("option"); o.value = a; return o; }));
    const tb = el("table"), thead = el("thead"), tbody = el("tbody"), cellTds = [];
    const r1 = el("tr"), r2 = el("tr"), tt = el("th", "bttitle"); tt.colSpan = t.days.length + 1 + (edit ? 1 : 0);
    if (edit) { const i = el("input"); i.value = t.title; i.maxLength = 120; i.setAttribute("aria-label", "Tên bảng lịch trực");
      i.oninput = () => { t.title = i.value; mark(); }; tt.append(i); } else tt.textContent = t.title;
    r1.append(tt); r2.append(el("th", "", "Ca làm việc"));
    t.days.forEach((iso, k) => {
      const th = el("th");
      if (edit) {
        const i = el("input"); i.type = "date"; i.value = iso; i.setAttribute("aria-label", `Ngày cột ${k + 1}`);
        i.onchange = () => { if (!i.value) { i.value = t.days[k]; return; }
          if (t.days.includes(i.value) && t.days[k] !== i.value) { i.value = t.days[k]; return status(`Ngày ${dmy(i.value)} đã có cột.`, true); }
          t.days[k] = i.value; sortCols(t); redraw(); };
        const x = el("button", "x", "✕"); x.type = "button"; x.title = "Xóa cột ngày này"; x.setAttribute("aria-label", `Xóa cột ${dmy(iso)}`);
        x.onclick = () => { if (t.days.length < 2) return status("Bảng cần ít nhất 1 cột ngày.", true);
          t.days.splice(k, 1); t.shifts.forEach((s) => s.rows.forEach((r) => r.splice(k, 1))); redraw(); };
        th.append(el("div", "", dayHead(iso)[0]), i, x);
      } else { const [a, b] = dayHead(iso); th.append(a, el("br"), b); }
      r2.append(th);
    });
    if (edit) r2.append(el("th"));                 // cột chứa nút ✕ xóa dòng
    thead.append(r1, r2);
    t.shifts.forEach((s, si) => s.rows.forEach((row, ri) => {
      const tr = el("tr");
      if (ri === 0) {
        const lab = el("td", "btlab"); lab.rowSpan = s.rows.length;
        if (edit) {
          const i = el("input"); i.value = s.name; i.maxLength = 60; i.style.textAlign = "left"; i.setAttribute("aria-label", "Tên ca");
          i.oninput = () => { s.name = i.value; mark(); };
          const add = btn("+ dòng", "", () => { s.rows.push(t.days.map(() => "")); redraw(); });
          const rm = btn("− dòng", "", () => {         // bỏ dòng cuối của ca (nút ✕ từng dòng ở mép phải bảng)
            if (s.rows.length < 2) return status("Mỗi ca cần ít nhất 1 dòng – xóa cả ca bằng ✕ ca.", true);
            const last = s.rows[s.rows.length - 1];
            if (last.some((v) => v.trim()) && !confirm(`Dòng cuối của '${s.name}' có tên: ${last.filter((v) => v.trim()).join(", ")} – vẫn xóa?`)) return;
            s.rows.pop(); redraw(); }, "Xóa dòng cuối của ca này");
          const xs = btn("✕ ca", "", () => { if (t.shifts.length < 2) return status("Bảng cần ít nhất 1 ca.", true);
            if (confirm(`Xóa ca '${s.name}'?`)) { t.shifts.splice(si, 1); redraw(); } });
          lab.append(i, add, rm, xs);
        } else lab.textContent = s.name;
        tr.append(lab);
      }
      row.forEach((v, k) => {
        const td = el("td", "btv");
        if (edit) { const i = el("input"); i.value = v; i.maxLength = 60; i.setAttribute("list", dl.id);
          i.setAttribute("aria-label", `${s.name} ${dmy(t.days[k])} dòng ${ri + 1}`);
          i.oninput = () => { row[k] = i.value; mark(); }; td.append(i); }
        else td.textContent = v;
        cellTds.push([td, () => row[k]]); tr.append(td);
      });
      if (edit) { const td = el("td"); const x = el("button", "x", "✕"); x.type = "button"; x.title = "Xóa dòng";
        x.setAttribute("aria-label", `Xóa dòng ${ri + 1} của ${s.name}`);
        x.onclick = () => { if (s.rows.length < 2) return status("Mỗi ca cần ít nhất 1 dòng – xóa cả ca bằng ✕ ca.", true);
          s.rows.splice(ri, 1); redraw(); };
        td.append(x); tr.append(td); }
      tbody.append(tr);
    }));
    tb.append(thead, tbody);
    const wrap = el("div", "ccwrap"); wrap.append(tb);
    const warn = el("p", "btwarn"), note = el("p", "btnote");
    const refresh = () => {          // cảnh báo lệch với danh sách đăng ký (cập nhật tại chỗ, không vẽ lại để giữ con trỏ)
      const msgs = [], bad = new Set(), placed = new Set();
      if (norm(t.title) !== norm(l.title)) msgs.push(`⚠ Tên bảng khác tên danh sách đăng ký '${l.title}' – sửa cho khớp.`);
      cellTds.forEach(([td, get]) => { const a = accOf(get()); td.classList.toggle("warn", !!a && !reg.has(a));
        if (a) (reg.has(a) ? placed.add(a) : bad.add(get().trim())); });
      if (bad.size) msgs.push(`⚠ Không có trong danh sách đăng ký (ô tô vàng): ${[...bad].join(", ")}`);
      warn.textContent = msgs.join("  ·  "); warn.hidden = !msgs.length;
      const left = [...reg.keys()].filter((a) => !placed.has(a)).map((a) => reg.get(a));
      note.textContent = left.length ? `Đăng ký nhưng chưa xếp (${left.length}): ${left.join(", ")}` : "";
      note.hidden = !left.length;
    };
    refresh();
    box.append(head, wrap, warn, note, dl);
    if (edit) box.append(btn("+ Cột ngày", "", () => {
      // lấp ngày còn thiếu ở giữa trước (vd vừa xóa nhầm), không có thì thêm sau ngày cuối
      let day = t.days[0];
      while (t.days.includes(day)) day = nextDay(day);
      t.days.push(day); t.shifts.forEach((s) => s.rows.forEach((r) => r.push(""))); sortCols(t); redraw();
    }, "Thêm 1 cột ngày – cột luôn xếp theo thứ tự ngày"), " ",
      btn("+ Ca", "", () => { t.shifts.push({ name: "Ca mới", rows: [t.days.map(() => "")] }); redraw(); }, "Thêm 1 ca (dải dòng mới)"));
    return box;
  };
  if (D.manager) {
    $("dk-new").hidden = false;
    const create = async () => { if (await call("create", null, $("dk-title").value)) $("dk-title").value = ""; };
    $("dk-create").onclick = create;
    $("dk-title").onkeydown = (e) => { if (e.key === "Enter") create(); };
  }
  const dmy = (iso) => iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "";
  const card = (l) => {
    const sec = el("section", "dkcard");
    const head = el("div", "dkhead");
    head.append(el("span", "dkbadge " + (l.archived ? "off" : l.open ? "on" : "off"), l.archived ? "Đã lưu trữ" : l.open ? "Đang mở" : "Đã khóa"),
      el("span", "dkcount", `${l.names.length} người`));
    if (D.manager) {
      const lab = el("label", "dkdates", "Ngày trực "), a = el("input"), b = el("input");
      // trực 1 ngày: ô 'đến ngày' để trống (không ghi 24/11 → 24/11)
      const toVal = () => (l.to && l.to !== l.from ? l.to : "");
      a.type = b.type = "date"; a.value = l.from || ""; b.value = toVal();
      a.setAttribute("aria-label", "Trực từ ngày"); b.setAttribute("aria-label", "Trực đến ngày (trống = 1 ngày)");
      b.title = "Bỏ trống nếu chỉ trực 1 ngày";
      const put = async () => {
        if (!(await call("dates", l.id, `${a.value}|${b.value || a.value}`))) { a.value = l.from || ""; b.value = toVal(); } };
      a.onchange = b.onchange = put; lab.append(a, " đến ", b, el("small", "", "(trống = 1 ngày)")); head.append(lab);
    } else if (l.from) head.append(el("span", "dkcount", `Ngày trực: ${dmy(l.from)}${l.to !== l.from ? " – " + dmy(l.to) : ""}`));
    if (D.manager && l.archived) {
      const rs = el("button", "btn", "↩ Khôi phục"); rs.type = "button"; rs.onclick = () => call("restore", l.id);
      head.append(el("span", "dkgap"), rs);
    } else if (D.manager) {
      const op = el("button", "btn" + (l.open ? "" : " primary"), "🔓 Mở đăng ký"); op.type = "button"; op.disabled = l.open;
      const lk = el("button", "btn" + (l.open ? " primary" : ""), "🔒 Khóa"); lk.type = "button"; lk.disabled = !l.open;
      op.onclick = () => call("open", l.id); lk.onclick = () => call("lock", l.id);
      const del = el("button", "btn", "🗄 Lưu trữ"); del.type = "button";
      del.title = "Ẩn khỏi NV và khóa; dữ liệu vẫn giữ để Xếp lịch trực Lễ dùng, khôi phục được";
      del.onclick = () => { if (confirm(`Lưu trữ '${l.title}'? NV sẽ không thấy nữa; dữ liệu vẫn giữ, khôi phục được.`)) call("archive", l.id); };
      head.append(el("span", "dkgap"), op, lk, del);
    }
    if (D.admin) {            // xóa hẳn (anh HuyLV 19/11): bảng đã chốt -> server chặn, phải Bỏ chốt trước
      const kill = btn("🗑 Xóa hẳn", "", () => {
        if (l.table && l.table.final) return status("Bảng lịch trực của danh sách này đã chốt – Bỏ chốt bảng trước rồi mới xóa được.", true);
        if (confirm(`XÓA HẲN danh sách '${l.title}' (${l.names.length} người)${l.table ? " và bảng lịch trực bên dưới" : ""}? Không khôi phục được trên web.`))
          call("delete", l.id, null, () => { delete drafts[l.id]; });
      }, "Xóa hẳn danh sách (và bảng lịch trực chưa chốt) – không khôi phục được");
      head.append(kill);          // admin luôn là người quản lý -> đã có dkgap phía trước
    }
    const th = el("tr", "hd"); th.append(el("th", "stt", "STT"));
    const tt = el("th", "dktt");
    if (D.manager) { const i = el("input", "dkti"); i.value = l.title; i.maxLength = 80; i.setAttribute("aria-label", "Tiêu đề cột");
      i.title = "Sửa tiêu đề rồi bấm ra ngoài"; i.onchange = async () => { if (!(await call("title", l.id, i.value))) i.value = l.title; }; tt.append(i);
    } else tt.textContent = l.title;
    th.append(tt);
    const canEdit = !l.archived && (l.open || D.manager);     // nút Bỏ: QL vẫn có khi đã khóa
    const canAdd = !l.archived && l.open;                    // ô Đăng ký: chỉ khi đang Mở (kể cả QL)
    if (canEdit) th.append(el("th", "", ""));
    const tb = el("table", "ccg"); tb.append(th);
    l.names.forEach((n, i) => {
      const tr = el("tr"); tr.append(el("td", "stt", i + 1));
      const td = el("td", "dkacc"); td.append(el("b", "", n.acc), el("small", "", n.at)); tr.append(td);
      if (canEdit) { const x = el("button", "del", "Bỏ"); x.type = "button"; x.setAttribute("aria-label", `Bỏ ${n.acc}`);
        x.onclick = () => { if (confirm(`Bỏ ${n.acc} khỏi '${l.title}'?`)) call("remove", l.id, n.acc); };
        const c = el("td"); c.append(x); tr.append(c); }
      tb.append(tr);
    });
    if (canAdd) {
      const tr = el("tr", "addrow"); tr.append(el("td", "stt", "+"));
      const td = el("td", "wide"), i = el("input"); i.placeholder = "Acc của bạn, vd TuanTT"; i.setAttribute("list", "dk-staff");
      i.setAttribute("aria-label", `Acc đăng ký ${l.title}`); td.append(i);
      const c = el("td"), b = el("button", "add-btn", "Đăng ký"); b.type = "button"; c.append(b);
      b.onclick = () => { if (i.value.trim()) call("add", l.id, i.value.trim()); else i.focus(); };
      i.onkeydown = (e) => { if (e.key === "Enter") b.click(); };
      tr.append(td, c); tb.append(tr);
    }
    const tw = el("div", "ccwrap"); tw.append(tb);
    sec.append(head, tw);
    const bt = tableBox(l);
    if (bt) sec.append(bt);
    return sec;
  };
  const render = () => {
    const live = data.lists.filter((l) => !l.archived), old = data.lists.filter((l) => l.archived);
    const parts = live.length ? live.map(card)
      : [el("p", "empty", D.manager ? "Chưa có danh sách nào – nhập tiêu đề rồi bấm + Tạo danh sách." : "Chưa có đợt đăng ký trực nào.")];
    if (old.length) { const det = el("details", "t7more"); det.open = archOpen;          // giữ trạng thái mở khi vẽ lại sau mỗi lần lưu
      det.ontoggle = () => { archOpen = det.open; };
      det.append(el("summary", "", `Đã lưu trữ (${old.length})`), ...old.map(card)); parts.push(det); }
    $("dk").replaceChildren(...parts);
  };
  render();
})();
</script>"""

_PUBLIC_ROSTER_BODY = """
<div class="bar" role="search">
  <label class="search"><span aria-hidden="true">🔍</span>
    <input id="q" type="search" list="names" placeholder="Tìm theo tên NV, vd TaoDV" autocomplete="off" aria-label="Tìm theo tên nhân viên">
    <button id="q-clear" type="button" aria-label="Xóa tìm kiếm" hidden>×</button></label>
  <datalist id="names"></datalist>
  <div class="chips" id="types" role="group" aria-label="Loại lịch">
    <button class="chip" type="button" data-t="">Tất cả</button>
    <button class="chip" type="button" data-t="t7cn">Thứ 7 – CN</button>
    <button class="chip" type="button" data-t="t2t6">Ngày thường</button>
    <button class="chip" type="button" data-t="le">Lễ</button>
  </div>
  <select id="when" aria-label="Thời gian"></select>
  <select id="week" aria-label="Tuần"></select>
</div>
<p class="count" id="count" aria-live="polite"></p>
<section class="mine" id="mine" hidden></section>
<div class="grid" id="grid"></div>
<dialog id="lb" aria-label="Xem ảnh lịch"><div class="lb-top"><span id="lb-title"></span>
  <a id="lb-dl" download>Tải ảnh</a><button type="button" id="lb-close">Đóng ✕</button></div>
  <div class="lb-body"><img id="lb-img" alt=""></div></dialog>
"""

_PUBLIC_ROSTER_JS = """<script>
(() => {
  const D = JSON.parse(document.getElementById("roster-data").textContent);
  const today = D.today, $ = (id) => document.getElementById(id);
  const TYPE = { t7cn: "Thứ 7 – CN", t2t6: "Ngày thường", le: "Lễ" };
  const norm = (s) => (s || "").normalize("NFD").replace(/[\\u0300-\\u036f]/g, "").replace(/đ/gi, "d").toLowerCase().trim();
  const status = (x) => x.end < today ? "past" : x.start > today ? "next" : "now";
  const STATUS = { now: "Đang áp dụng", next: "Sắp tới", past: "Đã qua" };
  const DOW = ["CN", "Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7"];
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
  const ddmm = (iso) => iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "";
  const month = (iso) => iso.slice(0, 7);

  // tên NV cho gợi ý + tháng cho ô Thời gian
  const allNames = [...new Set(D.items.flatMap((x) => Object.keys(x.duty || {})))].sort((a, b) => a.localeCompare(b));
  $("names").append(...allNames.map((n) => { const o = el("option"); o.value = n; return o; }));
  const months = [...new Set(D.items.flatMap((x) => [month(x.start), month(x.end)]))].filter(Boolean).sort().reverse();
  const hasCurrent = D.items.some((x) => status(x) !== "past");
  const whenOpts = [["cur", "Đang áp dụng & sắp tới"], ["all", "Tất cả thời gian"],
    ...months.map((m) => [m, `Tháng ${Number(m.slice(5))}/${m.slice(0, 4)}`])];
  $("when").append(...whenOpts.map(([v, t]) => { const o = el("option", "", t); o.value = v; return o; }));
  // tuần (Thứ 2 – CN) có lịch: 1 lịch thuộc mọi tuần mà khoảng ngày của nó chạm vào
  const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const addDays = (iso, n) => { const d = new Date(iso + "T00:00:00"); d.setDate(d.getDate() + n); return isoDay(d); };
  const mondayOf = (iso) => addDays(iso, -((new Date(iso + "T00:00:00").getDay() + 6) % 7));
  const weekNo = (mon) => { const th = new Date(addDays(mon, 3) + "T00:00:00"), j1 = new Date(th.getFullYear(), 0, 1);
    return 1 + Math.floor((th - j1) / 864e5 / 7); };
  const weeks = new Set();
  D.items.forEach((x) => { for (let m = mondayOf(x.start); m <= x.end; m = addDays(m, 7)) weeks.add(m); });
  const weekOpts = [["", "Mọi tuần"], ...[...weeks].sort().reverse().map((m) => {
    const sun = addDays(m, 6);
    return [m, `Tuần ${weekNo(m)} · ${m.slice(8)}/${m.slice(5, 7)} – ${sun.slice(8)}/${sun.slice(5, 7)}/${sun.slice(0, 4)}`
      + (m <= today && today <= sun ? " (tuần này)" : "")];
  })];
  $("week").append(...weekOpts.map(([v, t]) => { const o = el("option", "", t); o.value = v; return o; }));

  // trạng thái lọc: lấy từ link (?q=&t=&m=) để gửi link cho nhau
  const qs = new URLSearchParams(location.search);
  const st = { q: qs.get("q") || "", t: qs.get("t") || "", m: qs.get("m") || (D.k || !hasCurrent ? "all" : "cur"), k: D.k || "",
    w: qs.get("w") || "" };
  if (!whenOpts.some(([v]) => v === st.m)) st.m = "all";
  if (!weeks.has(st.w)) st.w = "";
  $("q").value = st.q;

  let first = true;
  const matchName = (x, q) => Object.keys(x.duty || {}).filter((n) => norm(n).includes(q));
  const render = () => {
    const q = norm(st.q);
    document.querySelectorAll("#types .chip").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.t === st.t)));
    $("when").value = st.m;
    $("week").value = st.w;
    $("q-clear").hidden = !st.q;
    const shown = D.items.filter((x) => (!st.k || x.key === st.k) && (!st.t || x.type === st.t)
      && (!st.w || (x.start <= addDays(st.w, 6) && st.w <= x.end))
      && (st.m === "all" || (st.m === "cur" ? status(x) !== "past" : month(x.start) <= st.m && st.m <= month(x.end)))
      && (!q || matchName(x, q).length));
    // hiện tại & sắp tới: gần nhất trước; còn lại: mới nhất trước
    if (st.m === "cur") shown.sort((a, b) => a.start.localeCompare(b.start) || a.type.localeCompare(b.type));
    const grid = $("grid");
    grid.replaceChildren();
    grid.classList.remove("intro", "swap");
    void grid.offsetWidth;                         // khởi động lại hiệu ứng mỗi lần lọc
    grid.classList.add(first ? "intro" : "swap");
    first = false;
    $("count").textContent = (st.k ? "Đang xem 1 lịch · " : "") + `${shown.length} ảnh lịch`;
    if (st.k) {
      const a = el("a", "", "« Xem tất cả lịch"); a.href = location.pathname;
      a.onclick = (e) => { e.preventDefault(); st.k = ""; sync(); };
      $("count").append(" ", a);
    }
    // ô "Lịch trực của <tên>": mỗi ngày 1 ô (ngày + các ca), sắp tới trước, ca đã qua gom vào mục thu gọn
    const mine = $("mine");
    mine.hidden = true;
    if (q) {
      const byDay = new Map(), seen = new Set();
      shown.forEach((x) => matchName(x, q).forEach((n) => x.duty[n].forEach(([d, sh]) => {
        if (seen.has(n + d + sh)) return;          // ngày lễ có thể nằm trong cả ảnh lễ lẫn ảnh tuần
        seen.add(n + d + sh);
        if (!byDay.has(d)) byDay.set(d, []);
        byDay.get(d).push([n, sh]);
      })));
      const people = [...new Set([...byDay.values()].flat().map((r) => r[0]))];
      if (byDay.size && people.length <= 3) {
        const days = [...byDay.keys()].sort();
        const next = days.filter((d) => d >= today), past = days.filter((d) => d < today).reverse();
        const head = el("div", "mine-head");
        head.append(el("h2", "", `📅 Lịch trực của ${people.join(", ")}`),
          el("span", "mine-sum", `${next.length} ngày sắp tới · ${past.length} ngày đã qua`));
        const dayBox = (d) => {
          const dt = new Date(d + "T00:00:00");
          const box = el("div", "day" + (d === today ? " today" : d < today ? " past" : ""));
          const tile = el("div", "dtile");
          tile.append(el("b", "", d.slice(8)), el("small", "", "Th " + Number(d.slice(5, 7))));
          const info = el("div", "dinfo");
          const dw = el("div", "dw", `${DOW[dt.getDay()]} · ${ddmm(d)}`);
          if (d === today) dw.append(el("span", "tag t-now", "Hôm nay"));
          info.append(dw);
          byDay.get(d).forEach(([n, sh]) => {
            const line = el("div", "shift");
            if (people.length > 1) line.append(el("span", "who", n));
            line.append(document.createTextNode(sh));
            info.append(line);
          });
          box.append(tile, info);
          return box;
        };
        const grid1 = el("div", "days");
        grid1.append(...next.map(dayBox));
        mine.replaceChildren(head);
        if (next.length) mine.append(grid1);
        else mine.append(el("p", "mine-sum", "Không có ca nào sắp tới trong các lịch đang lọc."));
        if (past.length) {
          const det = el("details");
          det.append(el("summary", "", `Xem ${past.length} ngày đã qua`));
          const grid2 = el("div", "days");
          grid2.append(...past.map(dayBox));
          det.append(grid2);
          mine.append(det);
        }
        mine.hidden = false;
      }
    }
    if (!shown.length) {
      grid.append(el("p", "empty", q ? `Không thấy "${st.q}" trong các lịch đang lọc – thử chọn "Tất cả thời gian".`
        : "Không có lịch nào khớp bộ lọc."));
      return;
    }
    shown.forEach((x, i) => {
      const s = status(x);
      const card = el("article", "card" + (s !== "past" || st.k ? " big" : ""));
      card.style.setProperty("--i", Math.min(i, 8));
      const head = el("header");
      head.append(el("span", "tag t-type", TYPE[x.type] || x.type), el("h3", "", x.title), el("span", `tag t-${s}`, STATUS[s]),
        el("span", "meta", `${ddmm(x.start)} – ${ddmm(x.end)} · chốt lúc ${x.at}`));
      card.append(head);
      if (q) {
        matchName(x, q).forEach((n) => {
          const p = el("div", "hits");
          p.append(el("span", "who", n + ":"), ...x.duty[n].map(([d, sh]) =>
            el("span", "pill", `${DOW[new Date(d + "T00:00:00").getDay()]} ${d.slice(8)}/${d.slice(5, 7)} · ${sh}`)));
          card.append(p);
        });
      }
      const shot = el("button", "shot"); shot.type = "button"; shot.setAttribute("aria-label", "Xem to: " + x.title);
      const img = el("img"); img.src = x.src; img.alt = x.title; img.loading = "lazy";
      // ảnh chụp ở tỉ lệ 2x -> hiện đúng cỡ gốc, ảnh hẹp (lịch lễ 1 ngày) không bị kéo giãn hết bề ngang
      img.onload = () => { img.style.maxWidth = `${Math.round(img.naturalWidth / 2)}px`; shot.classList.add("loaded"); };
      img.onerror = () => shot.classList.add("loaded");
      if (img.complete && img.naturalWidth) img.onload();     // ảnh đã có sẵn trong bộ nhớ: không nháy khung chờ
      shot.append(img);
      shot.onclick = () => openLb(x);
      const foot = el("footer");
      const dl = el("a", "", "Tải ảnh"); dl.href = x.src; dl.download = x.file;
      const open = el("a", "", "Mở ảnh gốc ↗"); open.href = x.src; open.target = "_blank"; open.rel = "noopener";
      foot.append(dl, open);
      if (D.can_delete && x.type === "le") {      // chỉ quản trị web: xóa lịch lễ xếp nhầm
        const del = el("a", "", "🗑 Xóa lịch"); del.href = "#"; del.style.marginLeft = "auto"; del.style.color = "#b42318";
        del.onclick = async (ev) => {
          ev.preventDefault();
          if (!confirm(`Xóa "${x.title}"?\\n\\n• Bỏ ca lễ các ngày này khỏi Lịch đã chốt\\n• Bỏ các ngày khỏi danh sách ngày lễ `
            + "(xếp lịch tuần xếp lại bình thường)\\n• Xóa mốc tổng đài / Work 59 ngày lễ đã lập\\n• Gỡ ảnh này\\n\\nKhông hoàn tác được.")) return;
          try {
            const r = await fetch(`${D.base}/xoa/${encodeURIComponent(x.key)}`, {method: "POST", headers: {"X-CSRF-Token": D.csrf}});
            const j = await r.json().catch(() => ({}));
            if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Không xóa được.");
            alert(j.notice || "Đã xóa.");
            location.reload();
          } catch (e) { alert(e.message); }
        };
        foot.append(del);
      }
      card.append(shot, foot);
      grid.append(card);
    });
  };
  const sync = () => {
    const p = new URLSearchParams();
    if (st.q) p.set("q", st.q);
    if (st.t) p.set("t", st.t);
    if (st.m !== (hasCurrent ? "cur" : "all")) p.set("m", st.m);
    if (st.k) p.set("k", st.k);
    if (st.w) p.set("w", st.w);
    history.replaceState(null, "", location.pathname + (p.toString() ? "?" + p : ""));
    render();
  };
  // lightbox: xem to, bấm ảnh để phóng 100%
  const lb = $("lb"), lbImg = $("lb-img");
  const openLb = (x) => {
    lbImg.src = x.src; lbImg.alt = x.title; lbImg.classList.remove("full");
    $("lb-title").textContent = x.title; $("lb-dl").href = x.src; $("lb-dl").download = x.file;
    lb.showModal();
  };
  lbImg.onclick = () => lbImg.classList.toggle("full");
  const closeLb = () => {             // mờ dần rồi mới đóng
    if (!lb.open || lb.classList.contains("closing")) return;
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) { lb.close(); return; }
    lb.classList.add("closing");
    setTimeout(() => { lb.classList.remove("closing"); lb.close(); }, 160);
  };
  $("lb-close").onclick = closeLb;
  lb.addEventListener("cancel", (e) => { e.preventDefault(); closeLb(); });
  lb.addEventListener("click", (e) => { if (e.target === lb || e.target.classList.contains("lb-body")) closeLb(); });

  $("q").addEventListener("input", () => { st.q = $("q").value; sync(); });
  $("q-clear").onclick = () => { st.q = ""; $("q").value = ""; $("q").focus(); sync(); };
  $("types").addEventListener("click", (e) => { const b = e.target.closest(".chip"); if (b) { st.t = b.dataset.t; sync(); } });
  $("when").onchange = () => { st.m = $("when").value; sync(); };
  // chọn 1 tuần cụ thể -> bỏ giới hạn 'đang áp dụng' / tháng (kẻo tuần cũ ra trống)
  $("week").onchange = () => { st.w = $("week").value; if (st.w) st.m = "all"; sync(); };
  render();
})();
</script>"""


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    if _session(request):
        return RedirectResponse("/", status_code=303)
    return _render(request, "login.html", login_csrf=auth.login_page_token(), error="")


@app.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    acc: str = Form(...),
    password: str = Form(...),
    login_csrf: str = Form(...),
):
    if not auth.valid_login_page_token(login_csrf):
        return _render(
            request,
            "login.html",
            login_csrf=auth.login_page_token(),
            error="Biểu mẫu đăng nhập đã hết hạn. Hãy thử lại.",
        )
    ip = request.client.host if request.client else "unknown"
    user, error = auth.authenticate(acc, password, ip)
    if error:
        return _render(
            request,
            "login.html",
            login_csrf=auth.login_page_token(),
            error=error,
        )

    session_id, _csrf = auth.create_session(user["id"])
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(
        settings.COOKIE_NAME,
        security.sign_session(session_id),
        max_age=settings.SESSION_MAX_AGE_SECONDS,
        httponly=True,
        secure=True,
        samesite="lax",
        path="/",
    )
    return response


@app.post("/logout")
def logout(request: Request, csrf_token: str = Form(...)):
    user = _require_login(request)
    _require_csrf(user, csrf_token)
    auth.delete_session(user["session_id"])
    db.audit(user["id"], "logout", user["acc"])
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(settings.COOKIE_NAME, path="/", secure=True, httponly=True, samesite="lax")
    return response


@app.get("/admin", response_class=HTMLResponse)
def admin_page(
    request: Request,
    notice: str = "",
    error: str = "",
    section: str = "users",
    group_id: int | None = None,
):
    user = _require_login(request)
    permissions.require_admin(user)
    sections = {"users", "groups", "settings", "sessions", "runs", "audit"}
    section = section if section in sections else "users"
    session_rows, session_schedules = [], []
    if section == "sessions":
        from web.tasks import giu_phien

        session_rows = giu_phien.overview(settings.DATA_ROOT / "profiles")
        with db.connect() as conn:
            session_schedules = [dict(r) for r in conn.execute(
                """SELECT s.group_id, g.name AS group_name, s.enabled, s.last_note FROM schedules s
                   LEFT JOIN groups g ON g.id = s.group_id WHERE s.task_id = ?""", (giu_phien.TASK_ID,)).fetchall()]
    groups = permissions.list_groups()
    selected_group = next(
        (group for group in groups if group["id"] == group_id),
        groups[0] if groups else None,
    )
    run_data = run_manager.list_runs()
    admin_runs = [_run_json(run) for run in run_data["runs"]]
    return _render(
        request,
        "admin.html",
        csrf_token=user["csrf_token"],
        bootstrap_admin=settings.BOOTSTRAP_ADMIN,
        is_root_admin=user["acc"].casefold() == settings.BOOTSTRAP_ADMIN.casefold(),
        users=permissions.list_users(),
        groups=groups,
        tasks=settings.TASK_CATALOG,
        task_phases=settings.TASK_PHASES,
        section=section,
        session_rows=session_rows,
        session_schedules=session_schedules,
        selected_group=selected_group,
        selected_group_id=selected_group["id"] if selected_group else None,
        run_data=run_data,
        admin_runs=admin_runs,
        run_tasks=sorted(
            {task_id: name for task_id, name, _menu in settings.TASK_CATALOG}.items()
        ),
        runtime_config={
            "max_concurrent": config_store.system_config()["max_concurrent_runs"],
            "hang_timeout_minutes": config_store.system_config()["run_hang_timeout_minutes"],
        },
        notice=ADMIN_NOTICES.get(notice, ""),
        error=ADMIN_ERRORS.get(error, ""),
    )


@app.post("/admin/groups")
def create_group(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    csrf_token: str = Form(...),
):
    user = _require_login(request)
    permissions.require_admin(user)
    _require_csrf(user, csrf_token)
    name = name.strip()
    if not name or len(name) > 100 or len(description) > 500:
        raise HTTPException(status_code=400, detail="Tên nhóm hoặc mô tả không hợp lệ.")
    try:
        with db.connect() as conn:
            cursor = conn.execute(
                "INSERT INTO groups(name, description, created_at) VALUES (?, ?, ?)",
                (name, description.strip(), datetime.now(timezone.utc).isoformat()),
            )
            group_id = cursor.lastrowid
            conn.executemany(
                """INSERT INTO group_task_perms(group_id, task_id, can_use, can_edit_config)
                   VALUES (?, ?, 0, 0)""",
                ((group_id, task_id) for task_id, _, _ in settings.TASK_CATALOG),
            )
    except Exception as exc:
        if "UNIQUE constraint failed" in str(exc):
            raise HTTPException(status_code=409, detail="Tên nhóm đã tồn tại.") from exc
        raise
    db.audit(user["id"], "create_group", name)
    return _admin_form_redirect("notice=group_created", section="groups", group_id=group_id)


@app.post("/admin/groups/{group_id}/rename")
def rename_group(
    request: Request,
    group_id: int,
    name: str = Form(...),
    description: str = Form(""),
    csrf_token: str = Form(...),
):
    user = _require_login(request)
    permissions.require_admin(user)
    _require_csrf(user, csrf_token)
    name = name.strip()
    if not name or len(name) > 100 or len(description) > 500:
        return _admin_form_redirect("error=invalid", section="groups", group_id=group_id)
    with db.connect() as conn:
        old = conn.execute("SELECT name, description FROM groups WHERE id = ?", (group_id,)).fetchone()
        if not old:
            return _admin_form_redirect("error=not_found", section="groups")
        try:
            conn.execute("UPDATE groups SET name = ?, description = ? WHERE id = ?", (name, description.strip(), group_id))
        except Exception as exc:
            if "UNIQUE constraint failed" in str(exc):
                return _admin_form_redirect("error=conflict", section="groups", group_id=group_id)
            raise
    db.audit(user["id"], "rename_group", name, f"'{old['name']}' → '{name}'")
    return _admin_form_redirect("notice=group_renamed", section="groups", group_id=group_id)


@app.post("/admin/groups/{group_id}/delete")
def delete_group(
    request: Request,
    group_id: int,
    confirm_name: str = Form(""),
    csrf_token: str = Form(...),
):
    """Xóa nhóm: thành viên, quyền task, cấu hình + bí mật cấp nhóm, lịch hẹn giờ (theo khóa ngoại). Lượt chạy cũ vẫn giữ
    (cột nhóm để trống). Thư mục dữ liệu của nhóm trên máy chủ KHÔNG xóa (an toàn) – xóa tay nếu cần."""
    user = _require_login(request)
    permissions.require_admin(user)
    _require_csrf(user, csrf_token)
    with db.connect() as conn:
        group = conn.execute("SELECT name FROM groups WHERE id = ?", (group_id,)).fetchone()
        if not group:
            return _admin_form_redirect("error=not_found", section="groups")
        if confirm_name.strip() != group["name"]:
            return _admin_form_redirect("error=group_confirm", section="groups", group_id=group_id)
        if conn.execute("SELECT COUNT(*) AS n FROM groups").fetchone()["n"] <= 1:
            return _admin_form_redirect("error=group_last", section="groups", group_id=group_id)
        busy = conn.execute(
            "SELECT 1 FROM runs WHERE group_id = ? AND status IN ('queued','running','paused','stopping') LIMIT 1",
            (group_id,),
        ).fetchone()
        if busy:
            return _admin_form_redirect("error=group_busy", section="groups", group_id=group_id)
        conn.execute("DELETE FROM config_entries WHERE scope = 'group' AND scope_id = ?", (str(group_id),))
        conn.execute("DELETE FROM secrets WHERE scope = 'group' AND scope_id = ?", (str(group_id),))
        conn.execute("DELETE FROM groups WHERE id = ?", (group_id,))
    db.audit(user["id"], "delete_group", group["name"], f"Xóa nhóm #{group_id}")
    with db.connect() as conn:
        roots = {row["id"] for row in conn.execute(
            "SELECT id FROM users WHERE acc = ? COLLATE NOCASE AND status = 'active'", (settings.BOOTSTRAP_ADMIN,))}
    notifications.notify(roots - {user["id"]}, "schedule_changed", f"🗑 {user['acc']} đã xóa nhóm '{group['name']}'",
                         "Thành viên, quyền, cấu hình, lịch hẹn giờ của nhóm đã bị xóa; lịch sử lượt chạy vẫn giữ.",
                         "/admin?section=groups", ("group", group_id))
    return _admin_form_redirect("notice=group_deleted", section="groups")


@app.post("/admin/users/{user_id}/groups")
def update_membership(
    request: Request,
    user_id: int,
    group_ids: list[int] = Form([]),
    csrf_token: str = Form(...),
):
    admin = _require_login(request)
    permissions.require_admin(admin)
    _require_csrf(admin, csrf_token)
    with db.connect() as conn:
        target = conn.execute("SELECT id, acc, status FROM users WHERE id = ?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
        valid_groups = {
            row["id"] for row in conn.execute("SELECT id FROM groups").fetchall()
        }
        requested = set(group_ids)
        if not requested.issubset(valid_groups):
            raise HTTPException(status_code=400, detail="Nhóm được chọn không hợp lệ.")
        conn.execute("DELETE FROM group_members WHERE user_id = ?", (user_id,))
        conn.executemany(
            "INSERT INTO group_members(group_id, user_id) VALUES (?, ?)",
            ((group_id, user_id) for group_id in requested),
        )
        group_names = [
            row["name"] for row in conn.execute(
                f"SELECT name FROM groups WHERE id IN ({','.join('?' for _ in requested)}) ORDER BY name",
                tuple(requested),
            ).fetchall()
        ] if requested else []
        if requested and target["status"] == "pending":
            conn.execute("UPDATE users SET status = 'active' WHERE id = ?", (user_id,))
    db.audit(admin["id"], "update_membership", target["acc"], f"Số nhóm: {len(set(group_ids))}")
    if requested:
        notifications.notify(
            [user_id], "user_approved", "Bạn đã được cấp quyền PPC Web",
            "Bạn đã được thêm vào nhóm " + ", ".join(group_names) + ".",
            "/", ("user", user_id),
        )
    return _admin_form_redirect("notice=membership_updated")


@app.post("/admin/users/{user_id}/status")
def update_user_status(
    request: Request,
    user_id: int,
    status: str = Form(...),
    csrf_token: str = Form(...),
):
    admin = _require_login(request)
    permissions.require_admin(admin)
    _require_csrf(admin, csrf_token)
    if status not in {"active", "locked"}:
        raise HTTPException(status_code=400, detail="Trạng thái người dùng không hợp lệ.")
    with db.connect() as conn:
        target = conn.execute("SELECT id, acc, is_admin, status FROM users WHERE id = ?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
        if target["is_admin"] and status == "locked":
            raise HTTPException(status_code=400, detail="Không thể khóa tài khoản quản trị.")
        conn.execute("UPDATE users SET status = ? WHERE id = ?", (status, user_id))
    db.audit(admin["id"], "update_user_status", target["acc"], status)
    if target["status"] != status:
        kind = "user_locked" if status == "locked" else "user_unlocked"
        notifications.notify(
            [user_id], kind,
            "Tài khoản bị khóa" if status == "locked" else "Tài khoản đã được mở khóa",
            "Liên hệ quản trị nếu bạn cần hỗ trợ.",
            "/login" if status == "locked" else "/",
            ("user", user_id),
        )
    return _admin_form_redirect("notice=user_locked" if status == "locked" else "notice=user_unlocked")


@app.post("/admin/users/{user_id}/permissions")
async def update_user_permissions(request: Request, user_id: int):
    """Quyền RIÊNG của 1 người theo từng task: mỗi task 2 ô 'Dùng' / 'Sửa cấu hình' = group (theo nhóm) | 1 (cho) | 0 (chặn)"""
    admin = _require_login(request)
    permissions.require_admin(admin)
    form = await request.form()
    _require_csrf(admin, str(form.get("csrf_token") or ""))
    with db.connect() as conn:
        target = conn.execute("SELECT id, acc FROM users WHERE id = ?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
        rows, changed = [], 0
        for task_id, _name, _menu in settings.TASK_CATALOG:
            values = []
            for field in ("use", "edit"):
                raw = str(form.get(f"{field}_{task_id}") or "group")
                values.append(None if raw not in {"1", "0"} else int(raw))
            if values == [None, None]:
                continue
            rows.append((user_id, task_id, values[0], values[1]))
        before = conn.execute("SELECT COUNT(*) AS n FROM user_task_perms WHERE user_id = ?", (user_id,)).fetchone()["n"]
        conn.execute("DELETE FROM user_task_perms WHERE user_id = ?", (user_id,))
        conn.executemany(
            "INSERT INTO user_task_perms(user_id, task_id, can_use, can_edit_config) VALUES (?, ?, ?, ?)", rows)
        changed = len(rows)
    db.audit(admin["id"], "update_user_permissions", target["acc"], f"{changed} task có quyền riêng (trước {before})")
    notifications.notify(
        [user_id], "permissions_changed", "Quyền task của bạn đã được cập nhật",
        "Quản trị vừa đổi quyền riêng của bạn. Tải lại trang để thấy menu mới.", "/", ("user", user_id),
    )
    return _admin_form_redirect("notice=user_permissions_updated")


@app.post("/admin/users/{user_id}/admin")
def update_user_admin(request: Request, user_id: int, make_admin: str = Form(...), csrf_token: str = Form(...)):
    """Đặt / bỏ quyền quản trị (quản trị: xem mọi task, mọi lượt chạy, sửa cấu hình hệ thống / mọi nhóm, cấp quyền)"""
    admin = _require_login(request)
    permissions.require_admin(admin)
    _require_csrf(admin, csrf_token)
    if admin["acc"].casefold() != settings.BOOTSTRAP_ADMIN.casefold():
        # Chỉ quản trị gốc được đặt / bỏ quản trị; quản trị khác làm mọi việc quản trị còn lại
        raise HTTPException(status_code=403, detail=f"Chỉ quản trị gốc ({settings.BOOTSTRAP_ADMIN}) được đặt / bỏ quản trị.")
    want = make_admin == "1"
    with db.connect() as conn:
        target = conn.execute("SELECT id, acc, is_admin, status FROM users WHERE id = ?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
        if not want:
            if target["id"] == admin["id"]:
                raise HTTPException(status_code=400, detail="Không tự bỏ quyền quản trị của chính mình.")
            if target["acc"].casefold() == settings.BOOTSTRAP_ADMIN.casefold():
                raise HTTPException(status_code=400, detail=f"{target['acc']} là quản trị gốc của hệ thống, không bỏ được.")
        if want and target["status"] != "active":
            raise HTTPException(status_code=400, detail="Chỉ đặt quản trị cho tài khoản đang hoạt động.")
        conn.execute("UPDATE users SET is_admin = ? WHERE id = ?", (int(want), user_id))
    db.audit(admin["id"], "set_admin", target["acc"], "Đặt quản trị" if want else "Bỏ quản trị")
    with db.connect() as conn:
        root = conn.execute("SELECT id FROM users WHERE acc = ?", (settings.BOOTSTRAP_ADMIN,)).fetchone()
    if root:
        notifications.notify(
            [root["id"]], "role_changed_audit",
            f"{target['acc']} {'được đặt làm' if want else 'bị bỏ'} quản trị",
            f"Thao tác bởi {admin['acc']}.", "/admin?section=users", ("user", user_id),
        )
    notifications.notify(
        [user_id], "role_changed", "Bạn đã được đặt làm quản trị PPC Web" if want else "Bạn không còn là quản trị PPC Web",
        "Tải lại trang để thấy thay đổi.", "/", ("user", user_id),
    )
    return _admin_form_redirect("notice=admin_set" if want else "notice=admin_unset")


@app.post("/admin/users/{user_id}/reverify")
def force_user_reverify(request: Request, user_id: int, csrf_token: str = Form(...)):
    """Bắt xác minh lại CCS: đăng xuất người đó khỏi mọi trình duyệt; lần đăng nhập sau phải đúng mật khẩu CCS hiện tại
    (dùng khi người đó đổi mật khẩu CCS, nghi lộ mật khẩu, hoặc các task CCS / Vala báo sai mật khẩu)"""
    admin = _require_login(request)
    permissions.require_admin(admin)
    _require_csrf(admin, csrf_token)
    with db.connect() as conn:
        target = conn.execute("SELECT id, acc FROM users WHERE id = ?", (user_id,)).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Không tìm thấy người dùng.")
        conn.execute("UPDATE users SET need_pwd_update = 1 WHERE id = ?", (user_id,))
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    db.audit(admin["id"], "force_reverify", target["acc"], "Đăng xuất + bắt đăng nhập lại bằng mật khẩu CCS")
    if user_id == admin["id"]:
        return RedirectResponse("/login", status_code=303)
    return _admin_form_redirect("notice=user_reverify")


@app.post("/admin/groups/{group_id}/permissions")
def update_group_permissions(
    request: Request,
    group_id: int,
    use_task: list[str] = Form([]),
    edit_task: list[str] = Form([]),
    csrf_token: str = Form(...),
):
    admin = _require_login(request)
    permissions.require_admin(admin)
    _require_csrf(admin, csrf_token)
    allowed = {task_id for task_id, _, _ in settings.TASK_CATALOG}
    use_ids, edit_ids = set(use_task), set(edit_task)
    if not use_ids.issubset(allowed) or not edit_ids.issubset(allowed):
        raise HTTPException(status_code=400, detail="Quyền task không hợp lệ.")
    with db.connect() as conn:
        group = conn.execute("SELECT name FROM groups WHERE id = ?", (group_id,)).fetchone()
        if not group:
            raise HTTPException(status_code=404, detail="Không tìm thấy nhóm.")
        for task_id, _, _ in settings.TASK_CATALOG:
            conn.execute(
                """UPDATE group_task_perms SET can_use = ?, can_edit_config = ?
                   WHERE group_id = ? AND task_id = ?""",
                (int(task_id in use_ids), int(task_id in use_ids and task_id in edit_ids), group_id, task_id),
            )
    db.audit(admin["id"], "update_group_permissions", group["name"], f"Số task được dùng: {len(use_ids)}")
    return _admin_form_redirect("notice=permissions_saved", section="groups", group_id=group_id)


def _firewall_command(port: int) -> str:
    return (f"New-NetFirewallRule -DisplayName 'PPC Web {port}' -Direction Inbound -Protocol TCP "
            f"-LocalPort {port} -Action Allow")


def _port_free(port: int) -> bool:
    """Thử giữ cổng giống hệt cách server sẽ mở (0.0.0.0, độc quyền trên Windows) rồi nhả ra ngay"""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind((settings.HOST, port))
        return True
    except OSError:
        return False
    finally:
        sock.close()


def _port_owner(port: int) -> str:
    """'BkavCA Signer Plugin 2.0.exe (PID 24652)' – phần mềm đang giữ cổng; không xác định được -> ''"""
    try:
        out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True, timeout=10,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        pid = next((line.split()[-1] for line in out.splitlines()
                    if "LISTEN" in line.upper() and len(line.split()) >= 5
                    and line.split()[1].rsplit(":", 1)[-1] == str(port)), "")
        if not pid:
            return ""
        task = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"], capture_output=True,
                              text=True, timeout=10, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        name = task.strip().split('","')[0].strip('"') if task.strip().startswith('"') else ""
        return f"{name} (PID {pid})" if name else f"PID {pid}"
    except Exception:
        return ""


def _say(message: str, level=logging.INFO):
    """In ra cửa sổ run_web.bat (người chạy thấy ngay) và ghi server.log"""
    try:
        print(message, flush=True)
    except Exception:
        pass
    logging.getLogger("ppc_web").log(level, message)


def _choose_port() -> int:
    """Cổng cấu hình còn trống -> dùng luôn. Bị chiếm -> báo rõ ai chiếm + tự chuyển sang cổng dự phòng trống đầu tiên.
    Không còn cổng nào -> báo cách xử lý rồi thoát (mã lỗi 1)."""
    wanted = settings.PORT
    if _port_free(wanted):
        return wanted
    owner = _port_owner(wanted)
    line = "=" * 78
    _say(line, logging.WARNING)
    _say(f"[!] CỔNG {wanted} ĐANG BỊ PHẦN MỀM KHÁC CHIẾM: {owner or 'không xác định được phần mềm'}", logging.WARNING)
    if "bkavca" in owner.lower() or "signer" in owner.lower():
        _say("    (Plugin ký số BkavCA cũng dùng cổng 8443 – bật trước PPC Web thì PPC Web không mở được cổng này.)",
             logging.WARNING)
    for port in settings.FALLBACK_PORTS:
        if port != wanted and _port_free(port):
            _say(f"[+] Tự chuyển PPC Web sang cổng dự phòng {port}.", logging.WARNING)
            _say(f"    Địa chỉ mới:  https://localhost:{port}   (máy khác: https://<tên máy hoặc IP>:{port})",
                 logging.WARNING)
            _say("    Máy khác vào được cần mở tường lửa cổng mới (chỉ khi IT đồng ý, PowerShell quyền quản trị):",
                 logging.WARNING)
            _say(f"    {_firewall_command(port)}", logging.WARNING)
            _say(f"    Muốn dùng CỐ ĐỊNH cổng này (không đổi qua lại theo plugin): tạo file {settings.PORT_FILE} "
                 f"chỉ chứa dòng {port}", logging.WARNING)
            _say(f"    Muốn quay về cổng {wanted}: tắt phần mềm đang chiếm cổng rồi chạy lại run_web.bat.",
                 logging.WARNING)
            _say(line, logging.WARNING)
            return port
    _say(f"[-] Các cổng dự phòng {', '.join(map(str, settings.FALLBACK_PORTS))} cũng đều bận -> PPC Web không mở được.",
         logging.ERROR)
    _say(f"    Cách xử lý: tắt phần mềm đang chiếm cổng {wanted} rồi chạy lại, hoặc ghi 1 cổng trống khác vào file "
         f"{settings.PORT_FILE}.", logging.ERROR)
    _say(line, logging.ERROR)
    raise SystemExit(1)


def main():
    settings.LOG_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=settings.SERVER_LOG_PATH,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        encoding="utf-8",
    )
    db.initialize()
    security.initialize()
    security.ensure_tls_certificate()
    log_config = copy.deepcopy(LOGGING_CONFIG)
    log_config["handlers"]["file"] = {
        "class": "logging.FileHandler",
        "formatter": "default",
        "filename": str(settings.SERVER_LOG_PATH),
        "encoding": "utf-8",
    }
    log_config["loggers"]["uvicorn"]["handlers"] = ["file"]
    log_config["loggers"]["uvicorn"]["propagate"] = False
    log_config["loggers"]["uvicorn.error"]["handlers"] = []
    log_config["loggers"]["uvicorn.error"]["propagate"] = True
    log_config["loggers"]["uvicorn.access"]["handlers"] = ["file"]
    log_config["loggers"]["uvicorn.access"]["propagate"] = False
    settings.PORT = _choose_port()
    _say(f"PPC Web đang chạy: https://localhost:{settings.PORT}  (máy khác: https://<tên máy hoặc IP>:{settings.PORT})")
    uvicorn.run(
        app,
        host=settings.HOST,
        port=settings.PORT,
        ssl_certfile=str(settings.CERT_PATH),
        ssl_keyfile=str(settings.KEY_PATH),
        access_log=False,
        log_config=log_config,
    )


if __name__ == "__main__":
    main()
