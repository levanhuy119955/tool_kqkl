"""Rà soát TVAN / IVAN định kỳ (PPC): ngay sau hạn kê khai, tìm hồ sơ KH gửi CHƯA thành công (bị treo / không nhận
được thông báo trả về) để chủ động hỗ trợ trước khi bị phạt. Gọi API Thống kê giao dịch (tài liệu API_ThongKeGiaoDich_*.md)
-> đoạn 'Kết quả thực hiện' để copy, Excel danh sách khi có phát sinh, gửi Vala (tùy chọn).

- TVAN API 3 (không nhận được TB/kết quả): N ngày sát hạn (mặc định 19–21), chỉ 'Gửi hồ sơ' / 'Gửi phụ lục'. Gọi 2 lần
  (không lọc + excludeResubmitted=true, bản 1.1) -> mỗi hồ sơ (MST + tờ khai + kỳ + loại) biết đã gửi lại thành công chưa.
- TVAN API 4 (giao dịch Chờ gửi CG = chưa hoàn tất gửi, theo trạng thái hiện tại): cùng khoảng ngày với API 3.
- IVAN API 4 (giao dịch treo, chưa có mã GD) lọc trạng thái hiện tại CXL (3,4) + ERR (8), N ngày cuối tháng.
- TVAN bỏ giao dịch tài khoản nội bộ Bkav (excludeInternal); cả 2 bỏ MST test ở tab Cấu hình.
"""

import datetime
import json
import re
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec, vala_config_field, vala_params, vala_recipients

TASK_ID = "ra_soat_tvan_ivan"
RECIPIENTS_KEY = "rtv_vala_recipients"
DEFAULT_SKIP = "0101360697-999"
TVAN_SEND_TYPES = ("Gửi hồ sơ", "Gửi phụ lục")          # nghiệp vụ đăng ký... không liên quan phạt nộp chậm
# Lỗi nghĩa là KH ĐÃ có tờ khai được chấp nhận -> không có nguy cơ phạt nộp chậm, bỏ khỏi danh sách (anh HuyLV 10/11)
TVAN_SKIP_ERRORS = ("Đã tồn tại tờ khai chính thức được chấp nhận",)
IVAN_STATUS_IDS = "3,4,8"                                # CXL (3, 4) + ERR (8) – trạng thái HIỆN TẠI của hồ sơ
RESENT = "Đã gửi lại thành công"                         # cột thêm vào mỗi giao dịch lỗi TVAN: Có / Chưa / Không rõ


def _tx_key(r):
    """Khớp 1 giao dịch giữa 2 lần gọi API 3 (có / không excludeResubmitted); mã GD có thể rỗng nên ghép nhiều trường"""
    return tuple(str(r.get(k) or "") for k in ("taxCode", "transactionCode", "transactionTime", "transactionType",
                                                 "applicationName", "declarationPeriod", "declarationType"))


# ---------- gọi API ----------
def _obj(resp, system):
    """Bóc phần Object; IVAN (ASMX) có thể bọc trong 'd' và viết isOk / errorCode thường, TVAN viết IsOk / ErrorCode"""
    data = resp.json()
    data = data.get("d", data) if isinstance(data, dict) else data
    ok = data.get("IsOk", data.get("isOk")) if isinstance(data, dict) else None
    if resp.status_code != 200 or not ok:
        code = (data.get("ErrorCode", data.get("errorCode", "?")) if isinstance(data, dict) else "?")
        msg = data.get("Object") if isinstance(data, dict) and isinstance(data.get("Object"), str) else str(data)[:300]
        raise RuntimeError(f"{system}: HTTP {resp.status_code}, mã lỗi {code} – {msg}")
    return data.get("Object") or {}


def _rows_and_total(obj):
    """Tên mảng / tổng khác nhau giữa các API (transactions, applications...) -> lấy mảng đầu tiên + số 'total...' đầu tiên"""
    rows = next((v for v in obj.values() if isinstance(v, list)), [])
    total = next((v for k, v in obj.items() if k.lower().startswith("total") and k.lower() != "totalpages"
                  and isinstance(v, int)), None)
    return rows, total


def _fetch_all(call, page_size, stop_event):
    """call(page) -> Object; gom mọi trang. Tổng chỉ tin ở trang 1 (IVAN trang 2+ trả -1)"""
    rows, total, page = [], None, 1
    while True:
        if stop_event is not None and stop_event.is_set():
            raise InterruptedError("Đã dừng.")
        obj = call(page)
        part, t = _rows_and_total(obj)
        if page == 1:
            total = t
        rows += part
        more = obj.get("hasNextPage", obj.get("hasNext"))            # TVAN hasNextPage, IVAN hasNext
        if not part or (more is False) or (more is None and len(part) < page_size) or page >= 500:
            break
        page += 1
    return rows, (total if isinstance(total, int) and total >= 0 else len(rows))


def _http(base, proxy=""):
    """Session gọi API. Máy Bkav đặt proxy công ty qua biến môi trường (HTTPS_PROXY) nhưng danh sách 'đi thẳng' (vd *bkav.com,
    *nopbaohiem.vn) chỉ nằm ở cài đặt proxy của Windows -> requests vẫn đi proxy, proxy trả 503. Host thuộc danh sách
    đi thẳng của Windows thì bỏ proxy (như trình duyệt / Postman)"""
    import urllib.request
    from urllib.parse import urlparse

    import requests
    s = requests.Session()
    if proxy:                     # ô 'Proxy' ở tab Cấu hình: luôn đi qua proxy này (vd máy server bật VPN chặn 10.x)
        s.trust_env = False
        s.proxies = {"http": proxy, "https": proxy}
        return s
    try:
        bypass = getattr(urllib.request, "proxy_bypass_registry", None)       # chỉ có trên Windows
        if bypass and bypass(urlparse(base).hostname or ""):
            s.trust_env = False
    except Exception:
        pass
    return s


def _tvan_token(http, base, guid, token):
    r = http.post(f"{base}/api/auth/token", json={"PartnerGuid": guid, "PartnerToken": token}, timeout=30)
    tok = _obj(r, "TVAN lấy token").get("access_token")
    if not tok:
        raise RuntimeError("TVAN: không nhận được access_token.")
    return tok


def _tvan_list(http, base, tok, path, label, day_from, day_to, stop_event, extra=None):
    size = 500                                           # TVAN khuyên 100–500 (tối đa 1000)

    def call(page):
        q = {"fromDate": day_from.isoformat(), "toDate": day_to.isoformat(), "excludeInternal": "true",
             "pageNumber": page, "pageSize": size, **(extra or {})}
        return _obj(http.get(f"{base}/api/v1/statistics/{path}", params=q,
                                 headers={"Authorization": f"Bearer {tok}"}, timeout=90), label)
    return [r for r in _fetch_all(call, size, stop_event)[0] if isinstance(r, dict)]


def tvan_check(base, guid, token, fail_from, fail_to, cg_from, cg_to, stop_event=None, proxy="", log=None):
    """-> (giao dịch chưa nhận TB Bước 1 loại gửi hồ sơ / phụ lục, mỗi dòng có cột RESENT = Có / Chưa / Không rõ;
    giao dịch Chờ gửi CG)"""
    base = base.rstrip("/")
    http = _http(base, proxy)
    tok = _tvan_token(http, base, guid, token)
    # gọi 2 lần: không lọc = mọi lần lỗi; excludeResubmitted (bản 1.1) = lần lỗi CHƯA gửi lại được Thuế tiếp nhận
    failed = _tvan_list(http, base, tok, "failed-transactions", "TVAN API 3", fail_from, fail_to, stop_event)
    try:
        still = {_tx_key(r) for r in _tvan_list(http, base, tok, "failed-transactions", "TVAN API 3", fail_from, fail_to,
                                                stop_event, extra={"excludeResubmitted": "true"})}
    except RuntimeError as exc:
        if "500970" not in str(exc):
            raise
        if log:                                          # máy chủ TVAN từng lỗi khi lọc (12/11)
            log("[TVAN] [!] API 3 lỗi 500970 khi lọc 'đã gửi lại thành công' – cột gửi lại để 'Không rõ'. Báo đội TVAN.")
        still = None
    for r in failed:
        r[RESENT] = "Không rõ" if still is None else ("Chưa" if _tx_key(r) in still else "Có")
    failed = [r for r in failed if r.get("transactionType") in TVAN_SEND_TYPES
              and not any(x in str(r.get("errorDescription") or "") for x in TVAN_SKIP_ERRORS)]
    cg = _tvan_list(http, base, tok, "cg-applications", "TVAN API 4", cg_from, cg_to, stop_event)
    return failed, cg


def ivan_pending(base, guid, token, day_from, day_to, stop_event=None, proxy=""):
    base = base.rstrip("/")
    if base.lower().endswith("/webserviceivan.asmx"):    # tài liệu IVAN ghi Base URL kèm đuôi .asmx -> dán nguyên vẫn đúng
        base = base[: -len("/WebserviceIVAN.asmx")]
    http = _http(base, proxy)
    r = http.post(f"{base}/WebserviceIVAN.asmx/Token", json={}, auth=(guid, token), timeout=30)
    tok = _obj(r, "IVAN lấy token").get("accessToken")
    if not tok:
        raise RuntimeError("IVAN: không nhận được accessToken.")
    size = 500                                           # IVAN tối đa 500 / trang

    def call(page):
        body = {"FromDate": day_from.isoformat(), "ToDate": day_to.isoformat(), "PageNumber": str(page),
                "PageSize": str(size), "ProfileStatusIDs": IVAN_STATUS_IDS}
        return _obj(http.post(f"{base}/WebserviceIVAN.asmx/GetPendingTransactions", json=body,
                                  headers={"Authorization": f"Bearer {tok}"}, timeout=90), "IVAN API 4")
    return [r for r in _fetch_all(call, size, stop_event)[0] if isinstance(r, dict)]


def skip_list(text):
    return [x for x in re.split(r"[;,\s]+", str(text or "")) if x]


def drop_test(rows, skip):
    """Bỏ dòng có MST / mã đơn vị nằm trong danh sách bỏ qua (tài khoản test)"""
    skip = {x.strip().upper() for x in skip if x.strip()}
    keys = ("taxCode", "taxCodeOrUnitCode", "unitCode")
    return [r for r in rows if not any(str(r.get(k) or "").strip().upper() in skip for k in keys)]


# ---------- nội dung ----------
def _time(value):
    """'2026-08-18T09:30:00+07:00' -> '09:30 18/08/2026'"""
    try:
        return datetime.datetime.fromisoformat(str(value)).strftime("%H:%M %d/%m/%Y")
    except ValueError:
        return str(value or "")


def _one_line(text, limit=180):
    """Mô tả lỗi có thể nhiều dòng (lỗi XSD 'Chi tiết: cvc-...') -> 1 dòng, cắt gọn"""
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def _err(r):
    return _one_line(" ".join(str(x) for x in (r.get("errorCode"), r.get("errorDescription")) if x))


def group_by_ho_so(rows):
    """Giao dịch lỗi -> mỗi BỘ HỒ SƠ 1 dòng (cùng MST + tờ khai + kỳ + chính thức/bổ sung, như điều kiện 'gửi lại' của
    TVAN mục 3.1). Bộ còn lần lỗi chưa gửi lại được -> 'Chưa', xếp trước; rồi lỗi nhiều lần trước"""
    groups = {}
    for r in rows:
        key = (r.get("taxCode") or "(không xác định)", r.get("applicationName") or "", r.get("declarationPeriod") or "",
               r.get("declarationType") or "")
        groups.setdefault(key, []).append(r)
    out = []
    for (mst, name, period, kind), items in groups.items():
        items = sorted(items, key=lambda x: str(x.get("transactionTime") or ""))
        states = {x.get(RESENT) for x in items}
        resent = "Chưa" if "Chưa" in states else ("Có" if states == {"Có"} else "Không rõ")
        out.append({"MST": mst, "Tờ khai": name, "Kỳ kê khai": period, "Chính thức / Bổ sung": kind,
                    "Số lần gửi lỗi": len(items),
                    "Lần đầu": _time(items[0].get("transactionTime")), "Lần cuối": _time(items[-1].get("transactionTime")),
                    "Lỗi lần cuối": _err(items[-1]), RESENT: resent})
    order = {"Chưa": 0, "Không rõ": 1, "Có": 2}
    return sorted(out, key=lambda g: (order[g[RESENT]], -g["Số lần gửi lỗi"], g["MST"]))


TABLE_COLS = ("MST", "Tờ khai", "Kỳ kê khai", "Chính thức / Bổ sung", "Số lần gửi lỗi", "Lần cuối", RESENT)
TABLE_MAX = 50                                           # bảng dưới đoạn văn; nhiều hơn -> xem đủ trong Excel


def build_table_html(groups) -> str:
    """Bảng hồ sơ TVAN lỗi -> HTML để chụp PNG gửi Vala sau đoạn văn (cách của Tổng kết mail)"""
    import html
    head = "".join(f"<th>{html.escape(c)}</th>" for c in ("STT",) + TABLE_COLS)
    color = {"Chưa": "#c62828", "Có": "#1b7f3b"}
    body = []
    for i, g in enumerate(groups[:TABLE_MAX], 1):
        cells = [f"<td class='n'>{i}</td>"]
        for c in TABLE_COLS:
            st = f" style='color:{color[g[c]]};font-weight:bold'" if c == RESENT and g[c] in color else ""
            cls = " class='n'" if c == "Số lần gửi lỗi" else ""
            cells.append(f"<td{cls}{st}>{html.escape(str(g[c]))}</td>")
        body.append("<tr>" + "".join(cells) + "</tr>")
    more = (f"<tr><td colspan='{len(TABLE_COLS) + 1}'>… còn {len(groups) - TABLE_MAX} hồ sơ, xem file Excel</td></tr>"
            if len(groups) > TABLE_MAX else "")
    return ("<!doctype html><html><head><meta charset='utf-8'><style>"
            "body{margin:0;padding:12px;background:#fff;font:14px Arial,'Segoe UI',sans-serif;color:#000}"
            "table{border-collapse:collapse}td,th{border:1px solid #c9c9c9;padding:4px 8px}"
            "th{background:#1f4e79;color:#fff;text-align:left}.n{text-align:right}"
            "</style></head><body><table id='tbl'>"
            f"<tr>{head}</tr>{''.join(body)}{more}</table></body></html>")


def _dm(d):
    return f"{d.day}/{d.month}"


def _status_counts(rows):
    by = {}
    for r in rows:
        by[r.get("status") or "?"] = by.get(r.get("status") or "?", 0) + 1
    return ", ".join(f"{v} {k}" for k, v in sorted(by.items()))


def _customers(rows):
    return len({r.get("taxCode") or r.get("taxCodeOrUnitCode") or r.get("unitCode") or id(r) for r in rows})


def ky_label(deadline) -> str:
    """Kỳ kê khai theo hạn nộp (Luật QLT 38/2019 Điều 44): tháng -> ngày 20 tháng sau; quý -> ngày cuối tháng đầu quý sau;
    quyết toán năm -> 31/3 (tổ chức), 30/4 (cá nhân TNCN). Hạn rơi ngày nghỉ lùi sang ngày làm việc kế tiếp -> dò ngược
    tối đa 9 ngày tìm hạn danh nghĩa gần nhất (vd 2/11/2026 -> 31/10 rơi T7 -> quý 3)."""
    for back in range(10):
        d = deadline - datetime.timedelta(days=back)
        month_end = (d + datetime.timedelta(days=1)).day == 1
        if d.day == 20:
            prev = d.replace(day=1) - datetime.timedelta(days=1)
            return f"tháng {prev.month}"
        if month_end and d.month in (1, 4, 7, 10):
            q, y = ((d.month - 1) // 3 or 4), (d.year if d.month > 1 else d.year - 1)
            extra = f" và quyết toán thuế TNCN năm {d.year - 1}" if d.month == 4 else ""
            return f"quý {q}/{y}{extra}"
        if month_end and d.month == 3:
            return f"quyết toán năm {d.year - 1}"
    prev = deadline.replace(day=1) - datetime.timedelta(days=1)            # không khớp hạn nào: giữ cách cũ
    return f"tháng {prev.month}"


def build_message(deadline, fail_from, failed, cg, ivan_from, ivan_to, ivan, attached=True) -> str:
    """Đoạn 'Kết quả thực hiện' NGẮN GỌN, chỉ số liệu tổng quan để dán thẳng vào báo cáo (chi tiết: build_details + Excel)"""
    ky = ky_label(deadline)
    n_days = (ivan_to - ivan_from).days + 1
    see = " Danh sách chi tiết trong file đính kèm." if attached else ""
    lines = [f"Kết quả thực hiện: TTKH đã rà soát tình hình hoạt động của hệ thống TVAN và IVAN trong kỳ kê khai thuế "
             f"{ky} (TVAN) và {n_days:02d} ngày cuối tháng {ivan_to.month}/{ivan_to.year} (IVAN). "
             f"Kết quả như sau:"]
    head = f"Hệ thống TVAN: Hạn cuối kỳ kê khai {ky} là ngày {_dm(deadline)}. Qua rà soát, "
    what = "giao dịch chưa nhận được Thông báo tiếp nhận bước 1 (Chấp nhận nộp HSKT qua mạng từ T-VAN)"
    span = f"từ ngày {_dm(fail_from)} đến {_dm(deadline)}" if fail_from != deadline else f"ngày {_dm(deadline)}"
    no_cg = "không có giao dịch có trạng thái Chờ gửi (CG)"
    if not failed and not cg:
        lines.append(head + f"không phát sinh {what}, {no_cg}.")
    else:
        # giao dịch = từng lần gửi; hồ sơ = cả bộ (MST + tờ khai + kỳ + loại) gồm nhiều giao dịch (anh HuyLV 13/11)
        groups = group_by_ho_so(failed)
        n = {s: sum(g[RESENT] == s for g in groups) for s in ("Có", "Chưa")}
        resent = (f" ({n['Có']} hồ sơ đã gửi lại thành công, {n['Chưa']} hồ sơ chưa gửi lại thành công)"
                  if n["Có"] + n["Chưa"] else "")
        part1 = (f"phát sinh {len(failed)} {what} {span} của {_customers(failed)} khách hàng, thuộc {len(groups)} "
                 f"hồ sơ{resent}" if failed else f"không phát sinh {what}")
        part2 = (f"{len(cg)} giao dịch có trạng thái Chờ gửi (CG) của {_customers(cg)} khách hàng" if cg else no_cg)
        lines.append(head + f"{part1}; {part2}.{see}")
    head = f"Hệ thống IVAN: Qua rà soát trong {n_days:02d} ngày cuối tháng {ivan_to.month}, "
    if ivan:
        lines.append(head + f"phát sinh {len(ivan)} trường hợp có trạng thái CXL/ERR ({_status_counts(ivan)}) "
                            f"của {_customers(ivan)} đơn vị.{see}")
    else:
        lines.append(head + "không phát sinh trường hợp nào có trạng thái CXL hoặc ERR.")
    return "\n".join(lines)


def write_excel(path, sheets):
    """sheets: [(tên sheet, rows)]; cột = hợp các khóa của mọi dòng"""
    from openpyxl import Workbook
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets:
        ws = wb.create_sheet(name)
        cols = []
        for r in rows:
            for k in r:
                if k not in cols:
                    cols.append(k)
        ws.append(cols)
        for r in rows:
            ws.append([json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                       for v in (r.get(c) for c in cols)])
    wb.save(path)
    return str(path)


# ---------- chạy ----------
def _creds(ctx, prefix, label):
    from app_config import load_secret
    # cấu hình lượt chạy chỉ có ô ĐÃ LƯU; ô để nguyên giá trị mặc định (Địa chỉ API TVAN) không có -> lấy mặc định
    defaults = {f.key: f.default for f in TASK.config_schema}
    base = str(ctx.cfg.get(f"{prefix}_base_url") or defaults.get(f"{prefix}_base_url") or "").strip()
    guid = str(ctx.cfg.get(f"{prefix}_partner_guid") or "").strip()
    token = load_secret(f"{prefix}_partner_token") or ""
    missing = [name for name, v in (("Địa chỉ API", base), ("PartnerGUID", guid), ("PartnerToken", token)) if not v]
    if missing:
        raise ValueError(f"Thiếu cấu hình {label}: {', '.join(missing)} (tab Cấu hình, đúng nhóm đang chạy).")
    return base, guid, token


def _proxy(ctx, prefix):
    """Ô Proxy: chưa lưu -> mặc định của ô; ghi 'không' / để trống -> tự động (theo danh sách đi thẳng của Windows)"""
    raw = ctx.cfg.get(f"{prefix}_proxy")
    if raw is None:
        raw = {f.key: f.default for f in TASK.config_schema}.get(f"{prefix}_proxy", "")
    raw = str(raw or "").strip()
    return "" if raw.lower() in ("", "không", "khong", "no", "none") else raw


def _run(ctx):
    deadline = ctx.params["tvan_day"]
    fail_from = deadline - datetime.timedelta(days=max(0, ctx.params["tvan_days"]))     # 0 = chỉ ngày hạn
    ivan_to = ctx.params["ivan_to"]
    ivan_from = ivan_to - datetime.timedelta(days=max(1, ctx.params["ivan_days"]) - 1)
    skip = skip_list(ctx.cfg.get("rtv_skip_mst", DEFAULT_SKIP))

    # chưa nhận TB Bước 1 và giao dịch CG cùng khoảng ngày đã chọn (anh HuyLV 10/11: CG không rà cả kỳ)
    span = f"ngày {deadline:%d/%m/%Y}" if fail_from == deadline else f"{fail_from:%d/%m}–{deadline:%d/%m/%Y}"
    ctx.log(f"[TVAN] Giao dịch chưa nhận TB Bước 1 (gửi hồ sơ / phụ lục) + giao dịch Chờ gửi (CG), {span}...")
    failed, cg = tvan_check(*_creds(ctx, "tvan", "TVAN"), fail_from, deadline, fail_from, deadline, ctx.stop_event,
                            proxy=_proxy(ctx, "tvan"), log=ctx.log)
    failed, cg = drop_test(failed, skip), drop_test(cg, skip)
    groups = group_by_ho_so(failed)
    open_groups = sum(g[RESENT] == "Chưa" for g in groups)
    ctx.log(f"[TVAN] {'[!]' if failed else '[+]'} {len(failed)} giao dịch chưa nhận TB Bước 1, {len(groups)} hồ sơ "
            f"({open_groups} chưa gửi lại thành công).")
    ctx.log(f"[TVAN] {'[!]' if cg else '[+]'} {len(cg)} giao dịch Chờ gửi (CG).")
    ctx.log(f"[IVAN] Giao dịch treo trạng thái CXL/ERR {ivan_from:%d/%m}–{ivan_to:%d/%m/%Y}...")
    ivan = drop_test(ivan_pending(*_creds(ctx, "ivan", "IVAN"), ivan_from, ivan_to, ctx.stop_event,
                                   proxy=_proxy(ctx, "ivan")), skip)
    ctx.log(f"[IVAN] {'[!]' if ivan else '[+]'} {len(ivan)} trường hợp.")

    message = build_message(deadline, fail_from, failed, cg, ivan_from, ivan_to, ivan)
    ctx.log("[Kết quả] 📋 Đoạn văn để copy:")
    for line in message.splitlines():
        ctx.log(f"    {line}")
    if groups:                                           # bảng hồ sơ ngay dưới đoạn văn
        ctx.log("[Kết quả] Bảng hồ sơ TVAN chưa nhận TB Bước 1:")
        ctx.log("    " + " | ".join(("STT",) + TABLE_COLS))
        for i, g in enumerate(groups[:TABLE_MAX], 1):
            ctx.log(f"    {i} | " + " | ".join(str(g[c]) for c in TABLE_COLS))
        if len(groups) > TABLE_MAX:
            ctx.log(f"    … còn {len(groups) - TABLE_MAX} hồ sơ, xem file Excel")

    files = []
    out = Path(ctx.output_dir)
    if groups:
        out.mkdir(parents=True, exist_ok=True)
        image = out / f"RaSoat_TVAN_{deadline:%d_%m_%Y}.png"
        try:
            from web.tasks.tong_ket_mail import render_image
            render_image(build_table_html(groups), image)
            files.append(image.name)
        except Exception as exc:                         # không chụp được ảnh: vẫn còn bảng trong log + Excel
            ctx.log(f"[Kết quả] [!] Không chụp được ảnh bảng ({str(exc).splitlines()[0][:150]}).")
    if failed or cg or ivan:
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"RaSoat_TVAN_IVAN_{deadline:%d_%m_%Y}.xlsx"
        write_excel(path, [("TVAN theo ho so", groups), ("TVAN chua nhan B1", failed),
                           ("TVAN cho gui CG", cg), ("IVAN CXL-ERR", ivan)])
        files.append(path.name)
        ctx.log(f"[Kết quả] Đã xuất danh sách chi tiết: {path.name}")

    if ctx.params.get("send_vala"):
        from task_bao_cao_ngay import send_via_vala
        send_via_vala(message, ctx.user_acc, ctx.user_pwd, vala_recipients(ctx, RECIPIENTS_KEY) or None,
                      ctx.log, ctx.stop_event, ctx.pause_event,
                      files=[str(out / f) for f in files] or None)          # tin chữ trước, ảnh bảng + Excel sau
    return RunResult(summary=f"TVAN {len(failed)} GD chưa nhận B1 ({open_groups} hồ sơ chưa gửi lại TC), "
                             f"{len(cg)} GD CG; IVAN {len(ivan)} CXL/ERR",
                     problems=sum(g[RESENT] != "Có" for g in groups) + len(cg) + len(ivan), files=files)


def _api_fields(prefix, label, default_url, default_proxy=""):
    cat = f"API {label}"
    return (
        ConfigField(f"{prefix}_base_url", f"Địa chỉ API {label}", "text", default_url,
                    "Chỉ tới tên miền, vd https://api-tvan.bkav.com (IVAN dán cả đuôi /WebserviceIVAN.asmx cũng được).",
                    category=cat),
        ConfigField(f"{prefix}_partner_guid", "PartnerGUID", "text", "", "Bkav cấp.", category=cat),
        ConfigField(f"{prefix}_partner_token", "PartnerToken", "secret", "",
                    "Bkav cấp. Lưu mã hóa, không gửi lại trình duyệt.", category=cat),
        ConfigField(f"{prefix}_proxy", "Proxy", "text", default_proxy,
                    "Gọi API qua proxy này, vd http://proxybsh.bkav.com:3128 (máy server bật VPN không tới thẳng được "
                    "máy chủ 10.x). Để trống = tự động theo cài đặt proxy của Windows.", category=cat),
    )


TASK = TaskSpec(
    id=TASK_ID,
    name="Rà soát TVAN / IVAN",
    menu="Báo cáo",
    kind="report",
    services=("vala",),
    supports_pause=False,
    params=(
        Param("tvan_day", "TVAN: ngày hạn cuối kỳ kê khai", "date", "last_21",
              "Mặc định ngày 21 gần nhất đã qua."),
        Param("tvan_days", "TVAN: rà thêm bao nhiêu ngày trước hạn", "number", 2,
              "Áp dụng cho cả 'chưa nhận TB Bước 1' và 'giao dịch Chờ gửi (CG)'. 0 = chỉ ngày hạn; 2 = 19–21. Bảng kết quả ghi rõ hồ sơ đã gửi lại thành công hay chưa (xét tới lúc chạy).",
              minimum=0, maximum=30),
        Param("ivan_to", "IVAN: ngày cuối tháng", "date", "prev_month_end", "Mặc định ngày cuối tháng trước."),
        Param("ivan_days", "IVAN: số ngày cuối tháng", "number", 2,
              "Rà hồ sơ treo CXL / ERR trong N ngày tính lùi từ ngày trên.", minimum=1, maximum=31),
        *vala_params("Gửi đoạn kết quả (kèm Excel nếu có phát sinh) qua Vala. Bỏ tick = chỉ xem trong log.", default=False),
    ),
    run=_run,
    description="Ngay sau hạn kê khai: tìm hồ sơ KH gửi qua TVAN / IVAN chưa thành công (bị treo, không nhận được thông "
                "báo trả về) để chủ động hỗ trợ → đoạn 'Kết quả thực hiện' để copy, Excel khi có phát sinh, gửi Vala.",
    config_schema=(
        *_api_fields("tvan", "TVAN", "https://api-tvan.bkav.com", "http://proxybsh.bkav.com:3128"),
        *_api_fields("ivan", "IVAN", "https://api.nopbaohiem.vn/WebserviceIVAN.asmx", "http://proxybsh.bkav.com:3128"),
        ConfigField("rtv_skip_mst", "MST / mã đơn vị bỏ qua (tài khoản test)", "text", DEFAULT_SKIP,
                    "Không đưa vào báo cáo. Nhiều mã cách nhau dấu ; (vd 0101360697-999; 0101360697-998).",
                    category="Lọc"),
        vala_config_field(RECIPIENTS_KEY),
    ),
)
