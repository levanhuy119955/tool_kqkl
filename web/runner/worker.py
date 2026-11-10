"""Subprocess entry point: one task execution per child process."""

import queue
import re
import shutil
import threading
from datetime import date, timedelta
from pathlib import Path

from web.tasks import RunContext, RunResult, task_catalog
from web.runner.bridge import ask_user

_BAD_PWD_RE = re.compile(r"(?i)(sai|không đúng|không hợp lệ).{0,35}(mật khẩu|password)|(mật khẩu|password).{0,35}(sai|không đúng|invalid)")
_LOG_ERROR_RE = re.compile(
    # "Lỗi" chỉ tính khi là nhãn đầu dòng ("Lỗi: ...", "[CCS] Lỗi ...") — không bắt chữ "Lỗi" nằm trong nội dung
    # (tên tình huống "ETAX6-Lỗi hệ thống", "Lỗi trừ điểm:" trong kết quả chấm...)
    r"\[-\]|❌|✖|\[LỖI\]|THẤT BẠI|Thất bại|Traceback|^\s*(?:\[[^\]]*\]\s*)?Lỗi\s*:",
    re.UNICODE,
)
_LOG_WARN_RE = re.compile(
    r"\[!\]|⚠|\[⚠\]|CẦN KIỂM TRA|cần kiểm tra|Cảnh báo|ĐÃ DỪNG|⏹|⏸",
    re.UNICODE,
)
_LOG_OK_RE = re.compile(
    r"\[\+\]|✔|✅|🎉|THÀNH CÔNG|\[✔\]",
    re.UNICODE,
)


def _parse_params(task, raw_params):
    parsed = {}
    for param in task.params:
        value = raw_params.get(param.id, param.default)
        if param.type == "month_year":
            if value == "last_month":
                today = date.today()
                value = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
            elif isinstance(value, str):
                year, month = (int(part) for part in value.split("-", 1))
                value = date(year, month, 1)
        elif param.type == "date" and isinstance(value, str):
            # Mặc định "today" / "yesterday" (hoặc ô ngày để trống) -> tính theo ngày lượt chạy bắt đầu
            if value in ("", "today"):
                value = date.today()
            elif value == "yesterday":
                value = date.today() - timedelta(days=1)
            elif value == "last_saturday":      # Thứ 7 gần nhất đã qua (hôm nay thứ 7 -> thứ 7 tuần trước)
                value = date.today() - timedelta(days=(date.today().weekday() - 5) % 7 or 7)
            else:
                from web.tasks import date_keyword
                value = date_keyword(value, date.today()) or date.fromisoformat(value)
        elif param.type == "number":
            value = int(value)
        parsed[param.id] = value
    return parsed


# Dòng kết quả "=> ..." (vd. từng thư của task Gán thư) không có ký hiệu [+]/[!]/[-] -> tính theo nhãn kết quả
_LOG_RESULT_RE = (
    ("error", re.compile(r"^\s*=>\s*LỖI")),
    ("success", re.compile(r"^\s*=>\s*(?:Đã gán|Tạo HS mới|AI xử lý xong)")),
    ("warning", re.compile(r"^\s*=>\s*(?:Không tìm được|Không phân định được|Điểm thấp|Chuyển NV|Để NV|Cần NV kiểm tra)")),
)


def _severity(message):
    text = str(message)
    for level, pattern in _LOG_RESULT_RE:
        if pattern.match(text):
            return level
    if _LOG_ERROR_RE.search(text):
        return "error"
    if _LOG_WARN_RE.search(text):
        return "warning"
    if _LOG_OK_RE.search(text):
        return "success"
    return "info"


def _sanitize_log(message, secrets_to_redact=()):
    text = str(message).replace("\x00", "")[:4000]
    for secret in secrets_to_redact:
        if isinstance(secret, str) and secret:
            text = text.replace(secret, "[đã ẩn]")
    text = re.sub(r"(?i)(password|token|secret|api[_ -]?key)\s*[:=]\s*\S+", r"\1=[đã ẩn]", text)
    path_match = re.search(r"(?i)(?:đã lưu tại|saved to)\s*:\s*(.+)$", text)
    if path_match:
        path = Path(path_match.group(1).strip().strip('"'))
        text = text[: path_match.start(1)] + path.name
    text = re.sub(r"(?i)\b[A-Z]:\\[^\r\n\"']*", "[đường dẫn ẩn]", text)
    # Chỉ ẩn đường dẫn kiểu Unix đứng riêng (vd /home/x/y): KHÔNG đụng ngày "19/10/2026", giờ, link "https://..."
    text = re.sub(r"(?<![\w:/.])/(?:[A-Za-z_][^/\s]*/)+[^/\s,;)]*", "[đường dẫn ẩn]", text)
    return text


def _listen_commands(command_queue, stop_event, pause_event):
    from web.runner import bridge

    while True:
        try:
            command = command_queue.get(timeout=0.2)
        except queue.Empty:
            if stop_event.is_set():
                return
            continue
        if isinstance(command, dict) and bridge.handle_command(command):
            continue
        if isinstance(command, dict) and command.get("type") == "config_update":
            import app_config

            app_config.update_runtime_config(command.get("config", {}))
            continue
        if command == "pause":
            pause_event.clear()
        elif command == "resume":
            pause_event.set()
        elif command == "stop":
            stop_event.set()
            pause_event.set()
            return
        elif command == "shutdown":
            stop_event.set()
            pause_event.set()
            return


def _stage_scoring_profiles(task_id, params, cfg, data_dir):
    if task_id not in ("ra_soat_log_nkxl", "ra_soat_log_nkxl_71"):
        return
    is_71 = task_id.endswith("_71")
    label = "Task 7.1" if is_71 else "Task 7"
    owners = ("task71",) if is_71 else (None, "", "task7")
    profiles = cfg.get("cau_hinh_cham_profiles", [])
    if not isinstance(profiles, list):
        raise ValueError(f"Cấu hình nhóm chưa có kho cấu hình chấm {label}.")
    eligible = [
        profile for profile in profiles
        if isinstance(profile, dict) and profile.get("id")
        and profile.get("task") in owners
    ]
    chosen_id = str(params.get("profile_id") or cfg.get("cau_hinh_cham_active_id") or "")
    profile = next((item for item in eligible if str(item["id"]) == chosen_id), None)
    if not profile:
        raise ValueError(f"Không tìm thấy cấu hình chấm {label} đã chọn trong kho của nhóm.")
    profile_id = str(profile["id"])
    if Path(profile_id).name != profile_id or profile_id in {".", ".."}:
        raise ValueError("Mã cấu hình chấm không hợp lệ.")
    profile_dir = Path(data_dir) / "cau_hinh_cham"
    profile_dir.mkdir(parents=True, exist_ok=True)
    import json

    (profile_dir / f"{profile_id}.cauhinh.json").write_text(
        json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    cfg["task71_active_profile" if is_71 else "task7_active_profile"] = profile_id


def _other_account(text, cfg, user_acc) -> str:
    """Tài khoản phụ của task (ô cấu hình *_ccs_user, vd mai_ccs_user = AI_XL_Mail) có tên trong lỗi và khác người chạy -> tên đó"""
    low = text.lower()
    for key, value in (cfg or {}).items():
        acc = str(value or "").strip()
        if key.endswith("_ccs_user") and acc and acc.lower() != str(user_acc or "").lower() and acc.lower() in low:
            return acc
    return ""


def run_worker(
    run_id,
    task_id,
    raw_params,
    user_acc,
    output_dir,
    cfg,
    secrets,
    data_dir,
    message_queue,
    command_queue,
    user_pwd="",
    group_id=None,
    user_id=None,
    group_data_dir=None,
):
    stop_event = threading.Event()
    pause_event = threading.Event()
    pause_event.set()
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)
    listener = threading.Thread(
        target=_listen_commands,
        args=(command_queue, stop_event, pause_event),
        name=f"run-{run_id}-commands",
        daemon=True,
    )
    listener_started = False

    secret_values = dict(secrets or {})
    if user_pwd:
        secret_values["ccs_pass"] = user_pwd

    def log_callback(message):
        from web.runner import bridge

        bridge.poll()
        text = _sanitize_log(message, secret_values.values())
        message_queue.put({"type": "log", "line": text, "level": _severity(text)})

    app_config = None
    task = None
    persist_sent = False
    try:
        import app_config

        task = task_catalog()[task_id]
        parsed_params = _parse_params(task, raw_params)
        runtime_cfg = dict(cfg or {})
        runtime_cfg["_ppc_run_id"] = run_id
        runtime_cfg["_ppc_user_acc"] = user_acc
        runtime_cfg["_ppc_group_data_dir"] = str(group_data_dir or Path(data_dir).parent / "group-data")
        run_root = Path(data_dir).parent.parent         # <DATA_ROOT>/runs
        if run_root.name == "runs":
            # Profile Chrome đăng nhập (Vala...) giữ cố định theo người dùng: <DATA_ROOT>/profiles/<acc>/vala
            runtime_cfg["_ppc_profiles_root"] = str(run_root.parent / "profiles")
        if "ccs" in task.services or "vala" in task.services:
            runtime_cfg["ccs_user"] = user_acc
            if user_pwd:
                secret_values["ccs_pass"] = user_pwd
        _stage_scoring_profiles(task_id, raw_params, runtime_cfg, data_dir)
        app_config.set_runtime_overrides(runtime_cfg, secret_values, data_dir, str(output_path))
        listener.start()
        listener_started = True
        from web.runner import bridge

        bridge.configure(
            message_queue,
            stop_event,
            pause_event,
            Path(data_dir).parent / "shots",
            screenshots_enabled=task.supports_screenshot,
        )
        if task.supports_screenshot:
            bridge.install_playwright_hooks()
        context = RunContext(
            run_id=run_id,
            params=parsed_params,
            cfg=runtime_cfg,
            user_acc=user_acc,
            user_pwd=user_pwd,
            log=log_callback,
            stop_event=stop_event,
            pause_event=pause_event,
            output_dir=str(output_path),
            ask_user=ask_user,
            group_id=group_id,
            user_id=user_id,
        )
        result = task.run(context)
        persisted = app_config.runtime_persist_values(task.persist_keys)
        if persisted:
            message_queue.put({"type": "persist", "values": persisted})
        persist_sent = True
        if not isinstance(result, RunResult):
            result = RunResult(summary=str(result)[:1000] if result is not None else "Hoàn tất.")
        message_queue.put(
            {
                "type": "result",
                "summary": _sanitize_log(result.summary, secret_values.values())[:1000],
                "problems": max(0, int(result.problems)),
                "files": [_sanitize_log(Path(name).name, secret_values.values())[:255] for name in result.files],
                "followups": [item for item in (result.followups or []) if isinstance(item, dict)][:5],
                "discard": bool(getattr(result, "discard", False)),
            }
        )
        message_queue.put({"type": "finished", "status": "stopped" if stop_event.is_set() else "completed"})
    except InterruptedError as exc:
        message_queue.put({"type": "finished", "status": "stopped", "error": str(exc)[:500]})
    except Exception as exc:
        if app_config is not None:
            from web.runner import bridge

            bridge.screenshot()
        # chỉ xét lỗi làm DỪNG lượt, không xét dòng log: log có thể chứa nội dung mail khách ("bị sai mật khẩu...")
        bad_pwd = bool(_BAD_PWD_RE.search(str(exc)))
        other = _other_account(str(exc), cfg, user_acc) if bad_pwd else ""
        if bad_pwd and not other:
            message_queue.put({"type": "credentials_invalid"})
        if other:
            # sai mật khẩu TÀI KHOẢN PHỤ của task (vd AI_XL_Mail): không đánh dấu người chạy phải đăng nhập lại
            error_text = (f"Sai mật khẩu tài khoản {other} (tab Cấu hình của task) – không ảnh hưởng tài khoản {user_acc}. "
                          + _sanitize_log(f"{type(exc).__name__}: {exc}", secret_values.values()))
        else:
            error_text = (
                "Mật khẩu Bkav đã thay đổi – đăng xuất rồi đăng nhập lại web."
                if bad_pwd
                else _sanitize_log(f"{type(exc).__name__}: {exc}", secret_values.values())
            )
        log_callback(f"[-] Lỗi: {error_text}")
        message_queue.put(
            {"type": "finished", "status": "failed", "error": error_text[:1000]}
        )
    finally:
        if app_config is not None:
            if task is not None and not persist_sent:
                persisted = app_config.runtime_persist_values(task.persist_keys)
                if persisted:
                    message_queue.put({"type": "persist", "values": persisted})
            app_config.clear_runtime_overrides()
        temporary_root = Path(data_dir) / "profiles" / "_tmp"
        temporary_profile = temporary_root / str(run_id)
        if not temporary_root.is_symlink() and temporary_profile.is_dir() and not temporary_profile.is_symlink():
            try:
                shutil.rmtree(temporary_profile)
            except OSError:
                message_queue.put(
                    {"type": "log", "line": "[!] Không dọn được profile Chrome tạm.", "level": "warning"}
                )
        stop_event.set()
        pause_event.set()
        if listener_started:
            listener.join(timeout=1)
