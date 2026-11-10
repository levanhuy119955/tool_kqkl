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
    assert "Độ tin cậy thấp (1)" in msg


def test_empty_day_and_filter():
    msg = build_message(datetime.date(2026, 11, 9), "16:55", [], [])
    assert "0 thư" in msg and "0 hồ sơ" in msg and "–" in msg
    rows = [{"at": "2026-11-09T08:00:00"}, {"at": "2026-11-08T23:59:00"}, {}]
    assert _today(rows, datetime.date(2026, 11, 9)) == rows[:1]


def test_build_html_table():
    from web.tasks.tong_ket_mail import build_html
    gtx = [{"result": "assigned"}, {"result": "created"}, {"result": "low_score"}, {"result": "spam"}]
    mai = [{"kind": "done"}, {"kind": "nv", "result": "Chuyển NV A: AI chưa chắc <x>"}, {"kind": "error"}]
    h = build_html(datetime.date(2026, 11, 9), "16:47", gtx, mai)
    assert "TỔNG KẾT XỬ LÝ MAIL 09/11/2026 (tính tới 16:47)" in h
    assert ">Tool gán được</td>" in h and ">67%</td>" in h          # 2/3 thư
    assert "Lý do chuyển NV nhiều nhất" in h and "AI chưa chắc &lt;x&gt;" in h   # lý do được escape
    assert "Chạy thử" not in h                                       # dòng 0 ẩn


def test_reasons_other_row_sums_to_total():
    from web.tasks.tong_ket_mail import build_html
    mai = [{"kind": "nv", "result": f"Chuyển NV A: lý do {c}"} for c in "aaaaabbbcdef"]   # 12 hồ sơ, 6 lý do
    h = build_html(datetime.date(2026, 11, 9), "16:47", [], mai)
    assert ">Lý do khác</td>" in h and ">25%</td>" in h                 # d, e, f = 3/12 ngoài top 3
    assert "lý do khác (3)" in build_message(datetime.date(2026, 11, 9), "16:47", [], mai)


def test_reason_key_keeps_full_department():
    from web.tasks.tong_ket_mail import reason_key
    a = reason_key("Để NV xử lý: AI chọn MuaCKS ngoài nhóm nhãn của thư trả lời bộ phận Kinh doanh IVAN (MuaIvan, KXL)")
    assert a == "AI chọn MuaCKS ngoài nhóm nhãn của thư trả lời bộ phận Kinh doanh IVAN"
    assert reason_key("Chuyển NV HuyLV: AI chưa chắc: thư 12: MuaCKS 0.6") == "AI chưa chắc"
    long = reason_key("x " * 100)
    assert len(long) <= 111 and long.endswith("…")
    assert reason_key("") == "khác"
