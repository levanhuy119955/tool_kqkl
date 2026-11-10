"""Rà soát TVAN / IVAN: ngày mặc định, gom trang, đoạn văn. Không gọi API thật."""
from datetime import date

from web.tasks import date_keyword
from web.tasks.ra_soat_tvan_ivan import _fetch_all, _obj, build_message


def test_date_keyword():
    assert date_keyword("last_21", date(2026, 10, 5)) == date(2026, 9, 21)
    assert date_keyword("last_21", date(2026, 10, 21)) == date(2026, 10, 21)
    assert date_keyword("prev_month_end", date(2026, 10, 5)) == date(2026, 9, 30)
    assert date_keyword("prev_month_end", date(2026, 3, 1)) == date(2026, 2, 28)
    assert date_keyword("2026-01-01", date(2026, 3, 1)) is None


class _Resp:
    def __init__(self, data, code=200):
        self.data, self.status_code = data, code

    def json(self):
        return self.data


def test_obj_tvan_and_ivan_wrapping():
    assert _obj(_Resp({"IsOk": True, "Object": {"a": 1}}), "T") == {"a": 1}
    assert _obj(_Resp({"d": {"isOk": True, "Object": {"b": 2}}}), "I") == {"b": 2}
    try:
        _obj(_Resp({"IsOk": False, "ErrorCode": 403101}, 403), "T")
        assert False
    except RuntimeError as e:
        assert "403101" in str(e)


def test_fetch_all_pages_and_ivan_minus_one():
    pages = {1: {"totalFailedTransactions": 3, "transactions": [{"id": 1}, {"id": 2}], "hasNextPage": True},
             2: {"totalFailedTransactions": -1, "transactions": [{"id": 3}], "hasNextPage": False}}
    rows, total = _fetch_all(lambda p: pages[p], 2, None)
    assert [r["id"] for r in rows] == [1, 2, 3] and total == 3


D21, D19, D29, D30 = date(2026, 9, 21), date(2026, 9, 19), date(2026, 9, 29), date(2026, 9, 30)


def test_message_zero_matches_template():
    m = build_message(D21, D19, [], [], D29, D30, [])
    assert "kỳ kê khai thuế tháng 8 (TVAN) và 02 ngày cuối tháng 9/2026 (IVAN)" in m
    assert "Hạn cuối kỳ kê khai tháng 8 là ngày 21/9. Qua rà soát, không phát sinh giao dịch chưa nhận" in m
    assert "không có hồ sơ bị treo" in m
    assert "trong 02 ngày cuối tháng 9, không phát sinh trường hợp nào có trạng thái CXL hoặc ERR." in m


def test_message_with_items_lists_them():
    failed = [{"taxCode": f"010{i}", "transactionType": "Gửi hồ sơ"} for i in range(25)]
    ivan = [{"taxCode": "01", "status": "CXL"}, {"unitCode": "TE1", "status": "ERR"}]
    m = build_message(D21, D19, failed, [], D29, D30, ivan)
    assert "Phát sinh 25 giao dịch" in m and "(gửi từ ngày 19/9 đến 21/9)" in m and "và 5 trường hợp khác" in m
    assert "- Không có hồ sơ bị treo" in m
    assert "phát sinh 2 trường hợp có trạng thái CXL/ERR (CXL: 1, ERR: 1)" in m


def test_message_cg_only():
    m = build_message(D21, D21, [], [{"taxCode": "0101", "transactionId": 7}], D29, D30, [])
    assert "- Không phát sinh giao dịch chưa nhận" in m and "Có 1 hồ sơ bị treo (trạng thái CG" in m and "ID 7" in m


def test_drop_test_mst():
    from web.tasks.ra_soat_tvan_ivan import drop_test, skip_list
    rows = [{"taxCode": "0101360697-999"}, {"taxCodeOrUnitCode": "0101360697-999 "}, {"taxCode": "0102"}]
    assert drop_test(rows, skip_list("0101360697-999; ")) == [{"taxCode": "0102"}]
    assert drop_test(rows, []) == rows


def test_ivan_hasnext_and_minus_one_total():
    pages = {1: {"totalPendingTransactions": 3, "totalPages": 2, "hasNext": True, "transactions": [{"a": 1}, {"a": 2}]},
             2: {"totalPendingTransactions": -1, "totalPages": -1, "hasNext": False, "transactions": [{"a": 3}]}}
    rows, total = _fetch_all(lambda p: pages[p], 2, None)
    assert len(rows) == 3 and total == 3


def test_lines_use_documented_fields():
    from web.tasks.ra_soat_tvan_ivan import ivan_line, tvan_line
    t = tvan_line({"taxCode": "0101234567", "transactionCode": "", "errorCode": "", "errorDescription": "Mô tả lỗi",
                   "transactionType": "Gửi hồ sơ", "transactionTime": "2026-09-21T08:15:22"})
    assert t == "MST 0101234567 – Gửi hồ sơ – gửi lúc 08:15 21/09/2026 – mã GD chưa có – lỗi: Mô tả lỗi"
    i = ivan_line({"taxCodeOrUnitCode": "0101234567", "taxCode": "0101234567", "unitCode": "TE1961E",
                   "transactionType": "Gửi hồ sơ", "status": "CXL", "transactionTime": "2026-09-30T09:30:00+07:00"})
    assert i == "MST 0101234567 / mã ĐV TE1961E – Gửi hồ sơ – gửi lúc 09:30 30/09/2026 – trạng thái CXL"
    assert ivan_line({"unitCode": "TE1", "status": "CXL"}).startswith("mã ĐV TE1 –")


def test_error_reads_lowercase_errorcode():
    try:
        _obj(_Resp({"isOk": False, "errorCode": 400004, "Object": "Khoảng thời gian tra cứu tối đa 31 ngày"}, 400), "IVAN")
        assert False
    except RuntimeError as e:
        assert "400004" in str(e) and "31 ngày" in str(e)
