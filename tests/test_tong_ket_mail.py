import datetime

from web.tasks.tong_ket_mail import _today, build_message


def test_build_message_counts():
    day = datetime.date(2026, 11, 9)
    gtx = [{"result": "assigned"}, {"result": "assigned"}, {"result": "created"}, {"result": "low_score"},
           {"result": "error"}, {"result": "spam"}]
    mai = [{"kind": "done"}, {"kind": "done"}, {"kind": "done"},
           {"kind": "nv", "result": "Chuyển NV HuyLV: Độ tin cậy thấp (0.5)"}, {"kind": "wait", "result": "Để NV xử lý: Nhiều thư"}]
    msg = build_message(day, "12:00", gtx, mai)
    assert "09/11/2026 (tính tới 12:00)" in msg
    assert "Gán thư chưa xác định: 5 thư" in msg          # spam không tính
    assert "Tool gán được: 3 (60%), trong đó tạo hồ sơ mới: 1" in msg
    assert "Cần NV gán tay: 1" in msg
    assert "tồn" not in msg
    assert "Xử lý mail tự động (AI): 5 hồ sơ" in msg
    assert "AI xử lý xong: 3 (60%)" in msg
    assert "Chuyển NV: 2 (40%)" in msg
    assert "Lý do" not in msg and "Độ tin cậy" not in msg     # bỏ phần lý do (phụ trách 17/11)


def test_empty_day_and_filter():
    msg = build_message(datetime.date(2026, 11, 9), "16:55", [], [])
    assert "0 thư" in msg and "0 hồ sơ" in msg and "–" in msg
    rows = [{"at": "2026-11-09T08:00:00"}, {"at": "2026-11-08T23:59:00"}, {}]
    assert _today(rows, datetime.date(2026, 11, 9)) == rows[:1]


def test_report_days_skip_sunday():
    from web.tasks.tong_ket_mail import report_days
    days = report_days(datetime.date(2026, 11, 17))          # T3
    assert len(days) == 11 and days[-1] == datetime.date(2026, 11, 17)
    assert all(d.weekday() != 6 for d in days)               # bỏ CN
    assert datetime.date(2026, 11, 14) in days               # T7 vẫn tính
    assert days[0] == datetime.date(2026, 11, 5)


def test_build_html_table():
    from web.tasks.tong_ket_mail import build_html
    at, old = "2026-11-09T10:00:00", "2026-11-07T10:00:00"   # 07/11 = T7
    gtx = [{"at": at, "result": r} for r in ("assigned", "created", "low_score", "spam")] + [{"at": old, "result": "assigned"}]
    mai = [{"at": at, "kind": "done"}, {"at": at, "kind": "nv", "result": "Chuyển NV A: AI chưa chắc <x>"},
           {"at": at, "kind": "error"}, {"at": "2026-11-08T10:00:00", "kind": "done"}]   # 08/11 = CN -> không có cột
    h = build_html(datetime.date(2026, 11, 9), "16:47", gtx, mai)
    assert "TỔNG KẾT XỬ LÝ MAIL 09/11/2026 (tính tới 16:47) – so với 10 ngày trước" in h
    assert "T7<br>07/11" in h and "08/11" not in h and "T2<br>09/11" in h
    assert h.index("SỐ LƯỢNG") < h.index("TỶ LỆ")
    assert ">67%</td>" in h                                   # tool gán được 2/3 thư hôm nay
    assert "Lý do" not in h and "AI chưa chắc" not in h
    assert "Chạy thử" not in h                                # dòng toàn 0 ẩn


def test_reason_key_keeps_full_department():
    from web.tasks.tong_ket_mail import reason_key
    a = reason_key("Để NV xử lý: AI chọn MuaCKS ngoài nhóm nhãn của thư trả lời bộ phận Kinh doanh IVAN (MuaIvan, KXL)")
    assert a == "AI chọn MuaCKS ngoài nhóm nhãn của thư trả lời bộ phận Kinh doanh IVAN"
    assert reason_key("Chuyển NV HuyLV: AI chưa chắc: thư 12: MuaCKS 0.6") == "AI chưa chắc"
    long = reason_key("x " * 100)
    assert len(long) <= 111 and long.endswith("…")
    assert reason_key("") == "khác"


def test_notes_in_table_and_message():
    from web.tasks.tong_ket_mail import build_html
    h = build_html(datetime.date(2026, 11, 9), "12:00", [], [], mai_retries=4)
    assert "Cách tính:" in h and "tối đa 4 lần" in h and "tối đa 3 lần" in h      # Mail AI theo cấu hình, Gán thư = MAX_ATTEMPTS
    assert h.index("TỶ LỆ") < h.index("Cách tính:") < h.index("</table>")       # nằm trong bảng -> lọt vào ảnh
    assert "Cách tính:" in build_message(datetime.date(2026, 11, 9), "12:00", [], [])
