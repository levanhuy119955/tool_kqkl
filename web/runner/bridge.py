"""Worker-side bridge for prompts and Playwright screenshots."""

import os
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

_state_lock = threading.RLock()
_answer_condition = threading.Condition(_state_lock)
_message_queue = None
_stop_event = None
_pause_event = None
_shots_dir = None
_answers = {}
_pages = []
_screenshot_requested = threading.Event()
_screenshots_enabled = False


def configure(message_queue, stop_event, pause_event, shots_dir, screenshots_enabled=True):
    global _message_queue, _stop_event, _pause_event, _shots_dir, _screenshots_enabled
    with _state_lock:
        _message_queue = message_queue
        _stop_event = stop_event
        _pause_event = pause_event
        _shots_dir = Path(shots_dir)
        _screenshots_enabled = bool(screenshots_enabled)
        _answers.clear()
        _pages.clear()
        _screenshot_requested.clear()


def handle_command(command):
    if not isinstance(command, dict):
        return False
    if command.get("type") == "prompt_answer":
        with _answer_condition:
            _answers[command.get("request_id")] = command.get("answer")
            _answer_condition.notify_all()
        return True
    if command.get("type") == "screenshot":
        _screenshot_requested.set()
        return True
    return False


def open_prompt(kind, message, timeout=300, options=None):
    """Mở 1 hộp hỏi trên web, KHÔNG chờ (để chờ song song kênh khác, vd trả lời qua Vala). -> request_id hoặc None"""
    if _message_queue is None:
        return None
    if kind not in {"otp", "confirm", "choice", "text"}:
        raise ValueError("Loại yêu cầu người dùng không hợp lệ.")
    request_id = uuid.uuid4().hex
    _message_queue.put(
        {
            "type": "prompt_request",
            "request_id": request_id,
            "kind": kind,
            "message": str(message)[:1000],
            "timeout": max(1, min(int(timeout), 3600)),
            "options": [str(option)[:200] for option in (options or [])][:50],
        }
    )
    return request_id


_NO_ANSWER = object()


def take_answer(request_id, wait=0.0):
    """Câu trả lời trên web của hộp request_id (lấy ra 1 lần), chưa có -> _NO_ANSWER"""
    poll()
    with _answer_condition:
        if request_id not in _answers and wait > 0:
            _answer_condition.wait(wait)
        return _answers.pop(request_id) if request_id in _answers else _NO_ANSWER


def close_prompt(request_id, expired=False):
    """Đóng hộp hỏi trên web (đã có câu trả lời ở kênh khác / hết hạn)"""
    if _message_queue is not None and request_id:
        _message_queue.put({"type": "prompt_expired" if expired else "prompt_cancelled", "request_id": request_id})


def ask_user(kind, message, timeout=300, options=None):
    request_id = open_prompt(kind, message, timeout, options)
    if request_id is None:
        return None
    deadline = time.monotonic() + max(1, min(int(timeout), 3600))
    while True:
        if _stop_event and _stop_event.is_set():
            close_prompt(request_id)
            raise InterruptedError("Đã hủy yêu cầu do lượt chạy bị dừng.")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            close_prompt(request_id, expired=True)
            raise TimeoutError("Hết thời gian chờ người dùng trả lời.")
        answer = take_answer(request_id, min(0.25, remaining))
        if answer is not _NO_ANSWER:
            return answer


def register_page(page):
    with _state_lock:
        _pages.append(page)
    return page


def install_playwright_hooks():
    try:
        from playwright.sync_api import BrowserContext, BrowserType
    except ImportError:
        return False
    if getattr(BrowserContext.new_page, "_ppc_bridge_wrapped", False):
        return True

    original_new_page = BrowserContext.new_page

    def tracked_new_page(context, *args, **kwargs):
        return register_page(original_new_page(context, *args, **kwargs))

    tracked_new_page._ppc_bridge_wrapped = True
    BrowserContext.new_page = tracked_new_page

    original_persistent = BrowserType.launch_persistent_context
    if not getattr(original_persistent, "_ppc_bridge_wrapped", False):
        def tracked_persistent(browser_type, *args, **kwargs):
            context = original_persistent(browser_type, *args, **kwargs)
            for page in context.pages:
                register_page(page)
            return context

        tracked_persistent._ppc_bridge_wrapped = True
        BrowserType.launch_persistent_context = tracked_persistent
    return True


def poll():
    if not _screenshot_requested.is_set():
        return []
    _screenshot_requested.clear()
    return _capture_screenshots()


def _capture_screenshots():
    if not _screenshots_enabled or _shots_dir is None or _message_queue is None:
        return []
    _shots_dir.mkdir(parents=True, exist_ok=True)
    with _state_lock:
        pages = list(_pages)
    saved = []
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    for index, page in enumerate(pages, 1):
        try:
            if page.is_closed():
                continue
            name = f"{timestamp}-{index}.png"
            page.screenshot(path=str(_shots_dir / name), full_page=False, timeout=5000)
            saved.append(name)
            _message_queue.put({"type": "screenshot", "name": name})
        except Exception as exc:
            _message_queue.put(
                {"type": "screenshot_error", "error_type": type(exc).__name__}
            )
            continue
    return saved


def screenshot():
    if _message_queue is None:
        return None
    _screenshot_requested.set()
    return poll()


def check_pause_and_stop(stop_event, pause_event):
    poll()
    if stop_event.is_set():
        raise InterruptedError("Người dùng đã dừng tiến trình.")
    while not pause_event.wait(0.3):
        poll()
        if stop_event.is_set():
            raise InterruptedError("Người dùng đã dừng tiến trình.")
    poll()
