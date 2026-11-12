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


def test_message_is_short_overview():
    failed = [{"taxCode": "0101", "transactionType": "Gửi hồ sơ"}] * 3 + [{"taxCode": "0102", "transactionType": "Gửi hồ sơ"}]
    ivan = [{"taxCode": "01", "status": "CXL"}, {"unitCode": "TE1", "status": "ERR"}, {"unitCode": "TE2", "status": "ERR"}]
    m = build_message(D21, D19, failed, [], D29, D30, ivan)
    assert len(m.splitlines()) == 3                              # mở đầu + TVAN + IVAN, không liệt kê từng KH
    assert "phát sinh 4 giao dịch chưa nhận được Thông báo tiếp nhận bước 1" in m and "từ ngày 19/9 đến 21/9 của 2 khách hàng" in m
    assert "; không có hồ sơ bị treo. Danh sách chi tiết trong file đính kèm." in m
    assert "phát sinh 3 trường hợp có trạng thái CXL/ERR (1 CXL, 2 ERR) của 3 đơn vị." in m


def test_message_cg_only():
    m = build_message(D21, D21, [], [{"taxCode": "0101", "transactionId": 7}], D29, D30, [])
    assert "không phát sinh giao dịch chưa nhận" in m and "; 1 hồ sơ bị treo (chưa hoàn tất gửi) của 1 khách hàng." in m


def test_group_by_mst_and_one_line_error():
    from web.tasks.ra_soat_tvan_ivan import group_by_mst
    rows = [{"taxCode": "A", "transactionType": "Gửi hồ sơ", "transactionTime": "2026-10-31T22:16:00",
             "errorDescription": "Lỗi XSD.\n Chi tiết: cvc"},
            {"taxCode": "A", "transactionType": "Gửi phụ lục", "transactionTime": "2026-10-31T18:10:00"},
            {"taxCode": "B", "transactionType": "Gửi hồ sơ", "transactionTime": "2026-10-31T08:00:00"}]
    g = group_by_mst(rows)
    assert [x["MST"] for x in g] == ["A", "B"] and g[0]["Số lần gửi lỗi"] == 2
    assert g[0]["Lần đầu"] == "18:10 31/10/2026" and g[0]["Lỗi lần cuối"] == "Lỗi XSD. Chi tiết: cvc"
    assert g[0]["Loại"] == "Gửi hồ sơ, Gửi phụ lục"


def test_group_by_mst_v11_fields():
    from web.tasks.ra_soat_tvan_ivan import group_by_mst
    rows = [{"taxCode": "A", "applicationName": "TK GTGT", "declarationPeriod": "10/2026", "declarationType": "Chính thức"},
            {"taxCode": "A", "applicationName": "TK GTGT", "declarationPeriod": "10/2026", "declarationType": "Bổ sung"},
            {"taxCode": "B", "applicationName": "", "declarationPeriod": "", "declarationType": ""}]
    a, b = group_by_mst(rows)
    assert (a["Tên tờ khai"], a["Kỳ kê khai"], a["Chính thức / Bổ sung"]) == ("TK GTGT", "10/2026", "Chính thức, Bổ sung")
    assert b["Tên tờ khai"] == b["Kỳ kê khai"] == ""


def test_exclude_resubmitted_only_api3():
    from datetime import date as d

    from web.tasks import ra_soat_tvan_ivan as m
    calls = []

    class _Http:
        def post(self, url, **kw):
            return _Resp({"IsOk": True, "Object": {"access_token": "t"}})

        def get(self, url, params=None, **kw):
            calls.append((url.rsplit("/", 1)[-1], params))
            return _Resp({"IsOk": True, "Object": {"transactions": [], "hasNextPage": False}})
    old = m._http
    m._http = lambda base, proxy="": _Http()
    try:
        m.tvan_check("https://x", "g", "t", d(2026, 10, 19), d(2026, 10, 21), d(2026, 10, 19), d(2026, 10, 21))
    finally:
        m._http = old
    q = dict(calls)
    assert q["failed-transactions"]["excludeResubmitted"] == "true"
    assert "excludeResubmitted" not in q["cg-applications"]


def test_api3_500970_falls_back_without_filter():
    from datetime import date as d

    from web.tasks import ra_soat_tvan_ivan as m
    calls, logs = [], []

    class _Http:
        def post(self, url, **kw):
            return _Resp({"IsOk": True, "Object": {"access_token": "t"}})

        def get(self, url, params=None, **kw):
            calls.append(dict(params))
            if params.get("excludeResubmitted"):
                return _Resp({"IsOk": False, "ErrorCode": 500970, "Object": "Lỗi truy vấn"}, 500)
            return _Resp({"IsOk": True, "Object": {"transactions": [{"transactionType": "Gửi hồ sơ"}], "hasNextPage": False}})
    old = m._http
    m._http = lambda base, proxy="": _Http()
    try:
        failed, _ = m.tvan_check("https://x", "g", "t", d(2026, 10, 30), d(2026, 11, 1), d(2026, 10, 30), d(2026, 11, 1),
                                 log=logs.append)
    finally:
        m._http = old
    assert len(failed) == 1 and "500970" in logs[0]
    assert calls[0].get("excludeResubmitted") == "true" and "excludeResubmitted" not in calls[1]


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


def test_error_reads_lowercase_errorcode():
    try:
        _obj(_Resp({"isOk": False, "errorCode": 400004, "Object": "Khoảng thời gian tra cứu tối đa 31 ngày"}, 400), "IVAN")
        assert False
    except RuntimeError as e:
        assert "400004" in str(e) and "31 ngày" in str(e)


def test_proxy_config():
    import types

    from web.tasks.ra_soat_tvan_ivan import _http, _proxy
    ctx = types.SimpleNamespace(cfg={})
    assert _proxy(ctx, "tvan") == _proxy(ctx, "ivan") == "http://proxybsh.bkav.com:3128"
    ctx.cfg = {"tvan_proxy": "không"}
    assert _proxy(ctx, "tvan") == ""
    s = _http("https://api-tvan.bkav.com", "http://p:3128")
    assert s.trust_env is False and s.proxies["https"] == "http://p:3128"
