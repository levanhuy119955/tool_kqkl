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
    assert "không có giao dịch có trạng thái Chờ gửi (CG)." in m and "treo" not in m.split("IVAN:")[0]
    assert "trong 02 ngày cuối tháng 9, không phát sinh trường hợp nào có trạng thái CXL hoặc ERR." in m


def test_ky_label_by_deadline():
    from web.tasks.ra_soat_tvan_ivan import ky_label
    assert ky_label(date(2026, 9, 21)) == "tháng 8"                    # 20/9 CN -> 21/9
    assert ky_label(date(2026, 11, 20)) == "tháng 10"
    assert ky_label(date(2026, 11, 2)) == "quý 3/2026"                 # 31/10 T7 -> 2/11
    assert ky_label(date(2026, 7, 31)) == "quý 2/2026"
    assert ky_label(date(2027, 2, 1)) == "quý 4/2026"                  # 31/1/2027 CN -> 1/2
    assert ky_label(date(2026, 3, 31)) == "quyết toán năm 2025"
    assert ky_label(date(2026, 4, 30)) == "quý 1/2026 và quyết toán thuế TNCN năm 2025"
    m = build_message(date(2026, 11, 2), date(2026, 10, 31), [], [], D29, D30, [])
    assert "kỳ kê khai thuế quý 3/2026 (TVAN)" in m and "Hạn cuối kỳ kê khai quý 3/2026 là ngày 2/11." in m


R = "Đã gửi lại thành công"


def _tx(mst, name="TK GTGT", period="10/2026", kind="Chính thức", resent="Chưa", t="2026-10-31T08:00:00", err=""):
    return {"taxCode": mst, "transactionType": "Gửi hồ sơ", "applicationName": name, "declarationPeriod": period,
            "declarationType": kind, R: resent, "transactionTime": t, "errorDescription": err}


def test_message_is_short_overview():
    failed = [_tx("0101")] * 3 + [_tx("0102", resent="Có")]
    ivan = [{"taxCode": "01", "status": "CXL"}, {"unitCode": "TE1", "status": "ERR"}, {"unitCode": "TE2", "status": "ERR"}]
    m = build_message(D21, D19, failed, [], D29, D30, ivan)
    assert len(m.splitlines()) == 3                              # mở đầu + TVAN + IVAN; bảng hồ sơ in riêng
    assert "phát sinh 4 giao dịch chưa nhận được Thông báo tiếp nhận bước 1" in m and "từ ngày 19/9 đến 21/9 của 2 khách hàng" in m
    assert "thuộc 2 hồ sơ (1 hồ sơ đã gửi lại thành công, 1 hồ sơ chưa gửi lại thành công)" in m
    assert "; không có giao dịch có trạng thái Chờ gửi (CG). Danh sách chi tiết trong file đính kèm." in m
    assert "phát sinh 3 trường hợp có trạng thái CXL/ERR (1 CXL, 2 ERR) của 3 đơn vị." in m


def test_message_unknown_resent_has_no_clause():
    m = build_message(D21, D19, [_tx("0101", resent="Không rõ")], [], D29, D30, [])
    assert "thuộc 1 hồ sơ;" in m


def test_message_cg_only():
    m = build_message(D21, D21, [], [{"taxCode": "0101", "transactionId": 7}], D29, D30, [])
    assert "không phát sinh giao dịch chưa nhận" in m
    assert "; 1 giao dịch có trạng thái Chờ gửi (CG) của 1 khách hàng." in m


def test_group_by_ho_so():
    from web.tasks.ra_soat_tvan_ivan import build_table_html, group_by_ho_so
    rows = [_tx("A", t="2026-10-31T22:16:00", err="Lỗi XSD.\n Chi tiết: cvc", resent="Có"),
            _tx("A", t="2026-10-31T18:10:00", resent="Có"),
            _tx("A", kind="Bổ sung", resent="Chưa"),                 # khác loại -> hồ sơ khác
            _tx("B", resent="Có"), _tx("B", t="2026-10-31T09:00:00", resent="Chưa")]
    g = group_by_ho_so(rows)
    assert [(x["MST"], x["Chính thức / Bổ sung"], x[R]) for x in g] == \
        [("B", "Chính thức", "Chưa"), ("A", "Bổ sung", "Chưa"), ("A", "Chính thức", "Có")]
    a = g[2]
    assert a["Số lần gửi lỗi"] == 2 and a["Lần đầu"] == "18:10 31/10/2026" and a["Lỗi lần cuối"] == "Lỗi XSD. Chi tiết: cvc"
    assert (a["Tờ khai"], a["Kỳ kê khai"]) == ("TK GTGT", "10/2026")
    html = build_table_html(g)
    assert html.count("<tr>") == 4 and "id='tbl'" in html


def _fake_http(calls, fail_filter=False):
    class _Http:
        def post(self, url, **kw):
            return _Resp({"IsOk": True, "Object": {"access_token": "t"}})

        def get(self, url, params=None, **kw):
            path = url.rsplit("/", 1)[-1]
            calls.append((path, dict(params)))
            if path == "cg-applications":
                return _Resp({"IsOk": True, "Object": {"transactions": [], "hasNextPage": False}})
            if params.get("excludeResubmitted"):
                if fail_filter:
                    return _Resp({"IsOk": False, "ErrorCode": 500970, "Object": "Lỗi truy vấn"}, 500)
                rows = [_tx("A", t="2026-10-31T09:00:00")]                     # chỉ còn lần lỗi chưa gửi lại
            else:
                rows = [_tx("A", t="2026-10-31T09:00:00"), _tx("B", t="2026-10-31T10:00:00")]
            for r in rows:
                r.pop(R)
            return _Resp({"IsOk": True, "Object": {"transactions": rows, "hasNextPage": False}})
    return _Http()


def _check(fail_filter=False):
    from web.tasks import ra_soat_tvan_ivan as m
    calls, logs = [], []
    old = m._http
    m._http = lambda base, proxy="": _fake_http(calls, fail_filter)
    try:
        failed, _ = m.tvan_check("https://x", "g", "t", date(2026, 10, 30), date(2026, 11, 1), date(2026, 10, 30),
                                 date(2026, 11, 1), log=logs.append)
    finally:
        m._http = old
    return {r["taxCode"]: r[R] for r in failed}, calls, logs


def test_api3_called_twice_marks_resent():
    status, calls, _ = _check()
    assert status == {"A": "Chưa", "B": "Có"}
    api3 = [q for p, q in calls if p == "failed-transactions"]
    assert len(api3) == 2 and "excludeResubmitted" not in api3[0] and api3[1]["excludeResubmitted"] == "true"
    assert all("excludeResubmitted" not in q for p, q in calls if p == "cg-applications")


def test_api3_500970_marks_unknown():
    status, _, logs = _check(fail_filter=True)
    assert status == {"A": "Không rõ", "B": "Không rõ"} and "500970" in logs[0]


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
