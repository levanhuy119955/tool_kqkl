"""Web runner adapter for the existing desktop monthly error report."""

from web.tasks import ConfigField, Param, TaskSpec, _run_thong_ke_loi

TASK = TaskSpec(
    id="thong_ke_loi",
    name="Thống kê lỗi CKS, IVAN, TVAN theo tháng",
    menu="Báo cáo",
    kind="report",
    services=("google",),
    supports_pause=True,
    params=(
        Param("month", "Tháng thống kê", "month_year", "last_month", "Mặc định là tháng trước."),
    ),
    run=_run_thong_ke_loi,
    description="Tổng hợp lỗi CKS, IVAN và TVAN từ Google Sheets thành file Excel.",
    config_schema=(
        ConfigField(
            "google_sheet_url",
            "Đường dẫn Google Sheets",
            default="https://docs.google.com/spreadsheets/d/1OnBme_2zLS9VgumqCHkIrD20B2Y2ynvUclUn-TuT5Ts/edit?gid=0#gid=0",
            help="File Google Sheets có 3 sheet CKS / IVAN / TVAN, chia sẻ quyền Xem cho 'Bất kỳ ai có đường liên kết'. "
                 "Dán nguyên đường dẫn trên trình duyệt, ví dụ: https://docs.google.com/spreadsheets/d/1OnBme…/edit. "
                 "Bỏ trống = dùng đường dẫn mặc định của tool desktop.",
            category="Google Sheets",
        ),
    ),
)
