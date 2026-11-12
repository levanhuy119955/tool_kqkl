# 12/11: đóng trùng ICD mà hồ sơ còn thư mới chưa xử lý -> chờ lượt sau, không báo lỗi "NV đóng tay" ngay
from web.tasks.xu_ly_mail_ai import outcome


def test_dup_wait_is_skip_not_error():
    rows = [{"applied": "DONG_TRUNG_CHO",
             "reasoning": "ICD 173686122 chờ đóng trùng: hồ sơ còn thư chưa xử lý (72865355), đóng ở lượt sau (1/5)"}]
    kind, text, _ = outcome(rows, dry=False)
    assert kind == "skip" and "chờ đóng trùng" in text


def test_dup_wait_over_limit_is_error():
    rows = [{"applied": "DONG_TRUNG_LOI", "reasoning": "đóng trùng ICD 1 lỗi: còn thư chưa xử lý (2) sau 5 lượt chờ – NV đóng tay"}]
    assert outcome(rows, dry=False)[0] == "error"
