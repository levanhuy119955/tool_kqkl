"""Admin-only task used to verify worker controls, log levels, and file delivery."""

from web.tasks import Param, TaskSpec, _run_demo

TASK = TaskSpec(
    id="demo",
    name="Task thử nghiệm bộ chạy",
    menu="Báo cáo",
    kind="report",
    services=(),
    supports_pause=True,
    params=(Param("count", "Số bước", "number", 60, "Mặc định 60 giây.", minimum=1, maximum=60),),
    run=_run_demo,
    description="Đếm từng giây, ghi log nhiều mức và tạo file kết quả để kiểm tra runner.",
    admin_only=True,
)
