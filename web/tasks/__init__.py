"""Task registry for PPC Web."""

import os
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
    # Chỉ hiện ô này khi ô khác đang chọn 1 trong các giá trị: (id ô kia, (giá trị, ...)). Ẩn vẫn gửi giá trị mặc định.
    show_if: tuple = ()


@dataclass
class RunResult:
    summary: str
    problems: int = 0
    files: list[str] = field(default_factory=list)
    # Việc cần gọi tiếp khi lượt này chạy XONG: [{"task_id", "params", "reason", "dedupe": [tên tham số so trùng]}]
    # vd Báo cáo đầu ngày tỷ lệ < ngưỡng -> tự tạo lượt "Kiểm tra tỷ lệ đáp ứng thấp" cho đúng ngày đó
    followups: list[dict] = field(default_factory=list)
    # lượt không làm gì đáng xem (vd Gán thư quét lặp 15 phút mà không có thư mới) -> lượt do HẸN GIỜ tạo, chạy xong bình
    # thường thì máy chủ tự xóa khỏi danh sách lượt (lượt người dùng bấm tay luôn giữ)
    discard: bool = False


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
class ScheduleSpec:
    """Task hẹn giờ được (⏰). fixed_params: tham số luôn cố định khi chạy theo lịch (vd ngày báo cáo = hôm qua);
    dedupe_params: đã có lượt chạy XONG cho cùng giá trị các tham số này (sau khi đổi 'hôm qua' ra ngày) -> không chạy trùng."""
    default_days: tuple[int, ...] = (0, 1, 2, 3, 4, 5)     # 0 = Thứ 2 ... 6 = Chủ nhật
    default_time: str = "08:00"
    default_stop_time: str = ""                             # task chạy liên tục: giờ tắt
    # task chạy lặp trong ngày (planner): khác rỗng -> tab Hẹn giờ hiện ô 'Giờ kết thúc' (lưu vào stop_time) với chú thích này
    end_time_help: str = ""
    # mốc planner tới giờ mà lượt trước của task (cùng nhóm) chưa xong -> bỏ mốc đó, không tạo lượt mới xếp hàng chồng
    skip_if_running: bool = False
    fixed_params: dict = field(default_factory=dict)
    dedupe_params: tuple[str, ...] = ()
    skip_holidays: bool = True
    retry_count: int = 1
    retry_minutes: int = 10
    note: str = ""                                          # gợi ý hiện trên tab Hẹn giờ
    # Mốc chạy thêm trong ngày do chính task lập ra: planner(group_id, ngày) -> [{"id", "time": "HH:MM", "label", "params"}]
    planner: Any = None
    # Chữ hiện thay cho giá trị tham số cố định trên tab Hẹn giờ (None = không hiện, vd tham số không dùng tới)
    fixed_labels: dict = field(default_factory=dict)
    # Tài khoản chạy lịch bị đánh dấu 'phải đăng nhập lại': True = VẪN chạy bằng mật khẩu đã lưu (cờ có thể bật nhầm),
    # chỉ tạm dừng khi chính lượt gần nhất của lịch báo sai mật khẩu. Dùng cho lịch không được phép lỡ (Cấu hình trực)
    keep_on_reverify: bool = False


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
    schedule: ScheduleSpec | None = None
    # mỗi nhóm chỉ 1 lượt cùng lúc (cùng xử lý 1 hàng đợi CCS -> chạy song song sẽ xung đột). Task 'continuous' luôn vậy
    single_run: bool = False
    # Thứ tự lấy khỏi hàng đợi (nhỏ chạy trước; cùng mức thì lượt tạo trước chạy trước). 10 = cấu hình trực (mốc giờ cố
    # định), 20 = báo cáo đầu ngày, 30 = rà soát / thống kê, 50 = còn lại (Gán thư, Mail AI, chạy tay...)
    priority: int = 50
    # Tài nguyên dùng chung trong NHÓM mà task sửa (vd 'work59' = % nhận việc Work 59, 'pbx' = tổng đài): 2 lượt cùng
    # tài nguyên của cùng nhóm không chạy song song, dù khác người chạy (lượt sau xếp hàng)
    locks: tuple[str, ...] = ()
    # Bấm Dừng -> chờ bao lâu rồi mới ngắt cứng (0 = settings.RUN_STOP_GRACE_SECONDS). Task dừng giữa 2 việc (Mail AI
    # dừng sau khi xong hồ sơ đang làm) cần chờ lâu hơn 1 việc dài nhất, không thì bị ngắt giữa chừng
    stop_grace_seconds: int = 0

    @property
    def one_at_a_time(self) -> bool:
        return self.kind == "continuous" or self.single_run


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


# ===== Form "Gửi Vala" DÙNG CHUNG cho các task gửi kết quả qua Vala (Báo cáo đầu ngày, Số liệu HTKH Thứ 7...) =====
# Cùng tên, cùng chú thích, cùng nhóm "Gửi Vala" -> tab Chạy / Cấu hình / Hẹn giờ của các task trông giống nhau.
VALA_RECIPIENTS_HELP = ("Acc (vd HuyLV) hoặc ĐÚNG nguyên tên nhóm chat Vala, nhiều người cách nhau dấu ; "
                        "(vd: HuyLV; Nhóm trực HTKH Phòng 1). Để trống = gửi cho chính người chạy.")


def vala_params(send_help="Gửi kết quả qua Vala (lần đầu web sẽ hỏi mã OTP gửi về điện thoại của bạn).", default=True):
    """2 tham số chạy: Gửi Vala (có / không) + Gửi tới (trống = theo tab Cấu hình)"""
    return (
        Param("send_vala", "Gửi Vala", "bool", default, send_help),
        Param("vala_to", "Gửi tới (để trống = theo cấu hình)", "text", "",
              "Acc hoặc ĐÚNG tên nhóm chat Vala, nhiều người cách nhau dấu ; (vd: HuyLV; Nhóm trực HTKH Phòng 1). "
              "Để trống = dùng 'Người nhận Vala' ở tab Cấu hình; cấu hình cũng trống = gửi cho chính bạn.", required=False),
    )


def vala_config_field(key):
    """Ô cấu hình 'Người nhận Vala' (nhóm 'Gửi Vala')"""
    return ConfigField(key, "Người nhận Vala", "text", "", VALA_RECIPIENTS_HELP, category="Gửi Vala")


MYSQL_DEFAULT_HOST, MYSQL_DEFAULT_PORT, MYSQL_DEFAULT_USER = "10.3.45.15", 3306, "bkavca"


def mysql_config(cfg, password) -> dict:
    """Kết nối MySQL tổng đài từ cấu hình lượt (Quản trị → Cấu hình hệ thống); trước 11/11 dựng tay ở 4 task"""
    return {"host": cfg.get("mysql_host") or MYSQL_DEFAULT_HOST, "port": int(cfg.get("mysql_port") or MYSQL_DEFAULT_PORT),
            "user": cfg.get("mysql_user") or MYSQL_DEFAULT_USER, "password": password}


def vala_recipients(ctx, config_key):
    """Người nhận thực tế: ô 'Gửi tới' của lượt > cấu hình 'Người nhận Vala' > '' (= chính người chạy)"""
    return str(ctx.params.get("vala_to") or ctx.cfg.get(config_key) or "").strip()


def tldu_followup(day, rate_text, source_label):
    """Tỷ lệ < ngưỡng dùng chung -> việc gọi tiếp 'Kiểm tra tỷ lệ đáp ứng thấp' cho đúng ngày (khung giờ tự động).
    Trả về (danh sách followups, câu log). Không tính được tỷ lệ / đạt -> ([], câu log hoặc '')"""
    import re

    from task_kiem_tra_tldu import rate_threshold

    match = re.search(r"(\d+(?:[.,]\d+)?)\s*%", str(rate_text or ""))
    if not match:
        return [], f"[↪] Không tính được tỷ lệ đáp ứng ({source_label}) -> không tự gọi Kiểm tra tỷ lệ đáp ứng thấp."
    rate = float(match.group(1).replace(",", "."))
    threshold = rate_threshold()
    if rate >= threshold:
        return [], ""
    reason = f"Tỷ lệ đáp ứng {source_label} {rate:g}% < ngưỡng {threshold:g}%"
    return [{
        "task_id": "kiem_tra_tldu",
        "params": {"day": day.isoformat(), "sql_from": "auto", "sql_to": "auto",
                   "evening_forced": False, "check_even_if_ok": False, "send_vala": True, "vala_to": ""},
        "reason": reason,
        "dedupe": ["day"],
        "retry": 2,
    }], f"[↪] {reason} -> sẽ tự tạo lượt 'Kiểm tra tỷ lệ đáp ứng thấp' cho ngày {day:%d/%m/%Y}."


def date_keyword(value, today):
    """Từ khóa ngày mặc định thêm (ngoài today/yesterday/last_saturday) -> date, không phải từ khóa -> None.
    last_21 = hạn cuối kỳ kê khai thuế gần nhất đã tới; prev_month_end = ngày cuối tháng trước"""
    from datetime import timedelta
    prev_end = today.replace(day=1) - timedelta(days=1)
    if value == "last_21":
        return today.replace(day=21) if today.day >= 21 else prev_end.replace(day=21)
    if value == "prev_month_end":
        return prev_end
    return None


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
        # task thử bộ chạy: chỉ cho bộ test tự động (tests/conftest.py bật PPC_TEST_TASKS), ẩn trên web (anh HuyLV 11/11)
        if module.name == "demo" and not os.environ.get("PPC_TEST_TASKS"):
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
