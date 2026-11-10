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


def test_message_zero_matches_template():
    m = build_message(date(2026, 9, 21), [], 0, date(2026, 9, 29), date(2026, 9, 30), [], 0)
    assert "kỳ kê khai thuế tháng 8 (TVAN) và 02 ngày cuối tháng 9/2026 (IVAN)" in m
    assert "Hạn cuối kỳ kê khai tháng 8 là ngày 21/9. Qua rà soát, không phát sinh giao dịch chưa nhận" in m
    assert "trong 02 ngày cuối tháng 9, không phát sinh trường hợp nào có trạng thái CXL." in m


def test_message_with_items_lists_them():
    rows = [{"mst": f"010{i}", "status": "x"} for i in range(25)]
    m = build_message(date(2026, 9, 21), rows, 25, date(2026, 9, 29), date(2026, 9, 30), rows[:1], 1)
    assert "phát sinh 25 giao dịch" in m and "và 5 trường hợp khác" in m and "phát sinh 1 trường hợp" in m
