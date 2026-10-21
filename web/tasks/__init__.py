"""Task registry for PPC Web."""

from dataclasses import dataclass, field
from functools import lru_cache
from importlib import import_module
from pathlib import Path
from pkgutil import iter_modules
from typing import Any, Callable


@dataclass(frozen=True)
class Param:
    id: str
    label: str
    type: str = "text"
    default: Any = None
    help: str = ""
    required: bool = True
    minimum: int | None = None
    maximum: int | None = None
    options: tuple[str, ...] = ()


@dataclass
class RunResult:
    summary: str
    problems: int = 0
    files: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ConfigField:
    key: str
    label: str
    type: str = "text"
    default: Any = None
    help: str = ""
    options: tuple[str, ...] = ()
    category: str = "Cấu hình"


@dataclass(frozen=True)
class TaskSpec:
    id: str
    name: str
    menu: str
    kind: str
    services: tuple[str, ...]
    supports_pause: bool
    params: tuple[Param, ...]
    run: Callable[[Any], RunResult]
    description: str = ""
    phase: int = 1
    admin_only: bool = False
    config_schema: tuple[ConfigField, ...] = ()
    config_ui: str = ""
    persist_keys: tuple[str, ...] = ()
    supports_screenshot: bool = False


@dataclass
class RunContext:
    run_id: int
    params: dict[str, Any]
    cfg: dict[str, Any]
    user_acc: str
    user_pwd: str
    log: Callable[[str], None]
    stop_event: Any
    pause_event: Any
    output_dir: str
    ask_user: Callable[..., Any]
    group_id: int | None = None
    user_id: int | None = None


def _run_thong_ke_loi(ctx: RunContext) -> RunResult:
    import task_thong_ke_loi
    from app_config import get_output_dir

    from web.runner.bridge import check_pause_and_stop

    month = ctx.params["month"]
    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    rows, problems = task_thong_ke_loi.run_thong_ke_loi_thang(
        target_month=month.month,
        target_year=month.year,
        log_callback=ctx.log,
        stop_event=ctx.stop_event,
        pause_event=ctx.pause_event,
        sheet_url=ctx.cfg.get("google_sheet_url") or None,
    )
    from pathlib import Path
    files = [path.name for path in Path(get_output_dir()).iterdir() if path.is_file()]
    return RunResult(
        summary=f"{rows} dòng, {problems} mục cần kiểm tra",
        problems=problems,
        files=files,
    )


def _run_demo(ctx: RunContext) -> RunResult:
    import time
    from pathlib import Path

    from web.runner.bridge import check_pause_and_stop

    count = ctx.params["count"]
    markers = ("[+] Hoàn tất bước", "[!] Cần lưu ý bước", "[-] Đã xử lý mục")
    output = Path(ctx.output_dir) / "demo-result.txt"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8") as result_file:
        for number in range(1, count + 1):
            check_pause_and_stop(ctx.stop_event, ctx.pause_event)
            ctx.log(f"{markers[(number - 1) % len(markers)]} {number}/{count}")
            result_file.write(f"{number}\n")
            result_file.flush()
            deadline = time.monotonic() + 1
            while time.monotonic() < deadline:
                check_pause_and_stop(ctx.stop_event, ctx.pause_event)
                time.sleep(min(0.1, max(0, deadline - time.monotonic())))
    return RunResult(summary=f"Đã đếm đến {count}", files=[output.name])


def load_tasks():
    task_map = {}
    for module in iter_modules([str(Path(__file__).parent)]):
        if module.name.startswith("_") or module.name == "__init__":
            continue
        loaded = import_module(f"{__name__}.{module.name}")
        spec = getattr(loaded, "TASK", None)
        specs = spec if isinstance(spec, (tuple, list)) else (spec,)
        for task in specs:
            if isinstance(task, TaskSpec):
                if task.id in task_map:
                    raise ValueError(f"Task id bị trùng: {task.id}")
                task_map[task.id] = task
    return task_map


@lru_cache(maxsize=1)
def task_catalog():
    return load_tasks()
