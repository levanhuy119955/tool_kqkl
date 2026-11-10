"""Rà soát TVAN / IVAN định kỳ (PPC): ngay sau hạn kê khai, tìm hồ sơ KH gửi CHƯA thành công (bị treo / không nhận
được thông báo trả về) để chủ động hỗ trợ trước khi bị phạt. Gọi API Thống kê giao dịch (tài liệu API_ThongKeGiaoDich_*.md)
-> đoạn 'Kết quả thực hiện' để copy, Excel danh sách khi có phát sinh, gửi Vala (tùy chọn).

- TVAN API 3 (chưa nhận TB Bước 1): N ngày sát hạn (mặc định 19–21), chỉ 'Gửi hồ sơ' / 'Gửi phụ lục'. API 3 tính từng
  lần gửi (lần lỗi đã gửi lại thành công vẫn có) -> chỉ rà sát hạn, khi KH không còn kịp tự gửi lại.
- TVAN API 4 (hồ sơ CG = chưa hoàn tất gửi, theo trạng thái hiện tại): cả kỳ, từ ngày 01 tới hạn.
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
LIST_LIMIT = 20          # số dòng liệt kê trong đoạn văn; đủ danh sách nằm trong file Excel
DEFAULT_SKIP = "0101360697-999"
TVAN_SEND_TYPES = ("Gửi hồ sơ", "Gửi phụ lục")          # nghiệp vụ đăng ký... không liên quan phạt nộp chậm
IVAN_STATUS_IDS = "3,4,8"                                # CXL (3, 4) + ERR (8) – trạng thái HIỆN TẠI của hồ sơ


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


def _http(base):
    """Session gọi API. Máy Bkav đặt proxy công ty qua biến môi trường (HTTPS_PROXY) nhưng danh sách 'đi thẳng' (vd *bkav.com,
    *nopbaohiem.vn) chỉ nằm ở cài đặt proxy của Windows -> requests vẫn đi proxy, proxy trả 503. Host thuộc danh sách
    đi thẳng của Windows thì bỏ proxy (như trình duyệt / Postman)"""
    import urllib.request
    from urllib.parse import urlparse

    import requests
    s = requests.Session()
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


def _tvan_list(http, base, tok, path, label, day_from, day_to, stop_event):
    size = 500                                           # TVAN khuyên 100–500 (tối đa 1000)

    def call(page):
        q = {"fromDate": day_from.isoformat(), "toDate": day_to.isoformat(), "excludeInternal": "true",
             "pageNumber": page, "pageSize": size}
        return _obj(http.get(f"{base}/api/v1/statistics/{path}", params=q,
                                 headers={"Authorization": f"Bearer {tok}"}, timeout=90), label)
    return [r for r in _fetch_all(call, size, stop_event)[0] if isinstance(r, dict)]


def tvan_check(base, guid, token, fail_from, fail_to, cg_from, cg_to, stop_event=None):
    """-> (giao dịch chưa nhận TB Bước 1 loại gửi hồ sơ / phụ lục, hồ sơ treo CG)"""
    base = base.rstrip("/")
    http = _http(base)
    tok = _tvan_token(http, base, guid, token)
    failed = _tvan_list(http, base, tok, "failed-transactions", "TVAN API 3", fail_from, fail_to, stop_event)
    failed = [r for r in failed if r.get("transactionType") in TVAN_SEND_TYPES]
    cg = _tvan_list(http, base, tok, "cg-applications", "TVAN API 4", cg_from, cg_to, stop_event)
    return failed, cg


def ivan_pending(base, guid, token, day_from, day_to, stop_event=None):
    base = base.rstrip("/")
    if base.lower().endswith("/webserviceivan.asmx"):    # tài liệu IVAN ghi Base URL kèm đuôi .asmx -> dán nguyên vẫn đúng
        base = base[: -len("/WebserviceIVAN.asmx")]
    http = _http(base)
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


def tvan_line(r):
    """TVAN API 3: taxCode, transactionCode, errorCode, errorDescription, transactionType, transactionTime"""
    err = " ".join(x for x in (r.get("errorCode"), r.get("errorDescription")) if x)
    return (f"MST {r.get('taxCode') or '(không xác định)'} – {r.get('transactionType', '')} – gửi lúc "
            f"{_time(r.get('transactionTime'))} – mã GD {r.get('transactionCode') or 'chưa có'}"
            + (f" – lỗi: {err}" if err else ""))[:300]


def cg_line(r):
    """TVAN API 4: taxCode, transactionId, transactionCode, status, transactionTime"""
    return (f"MST {r.get('taxCode') or '(không xác định)'} – gửi lúc {_time(r.get('transactionTime'))} – "
            f"mã GD {r.get('transactionCode') or 'chưa có'} – ID {r.get('transactionId', '')}")


def ivan_line(r):
    """IVAN API 4: taxCodeOrUnitCode, taxCode, unitCode, transactionType, status, transactionTime"""
    if r.get("taxCode"):
        who = f"MST {r['taxCode']}" + (f" / mã ĐV {r['unitCode']}" if r.get("unitCode") else "")
    else:
        who = f"mã ĐV {r.get('unitCode') or r.get('taxCodeOrUnitCode') or '(không xác định)'}"
    return f"{who} – {r.get('transactionType', '')} – gửi lúc {_time(r.get('transactionTime'))} – trạng thái {r.get('status', '')}"


def _listing(rows, fmt):
    lines = [f"  - {fmt(r)}" for r in rows[:LIST_LIMIT]]
    if len(rows) > LIST_LIMIT:
        lines.append(f"  - ... và {len(rows) - LIST_LIMIT} trường hợp khác (xem file Excel)")
    return lines


def _dm(d):
    return f"{d.day}/{d.month}"


def build_message(deadline, fail_from, failed, cg, ivan_from, ivan_to, ivan) -> str:
    ky = deadline.replace(day=1) - datetime.timedelta(days=1)          # hạn 21/9 -> kỳ kê khai tháng 8
    n_days = (ivan_to - ivan_from).days + 1
    lines = [f"Kết quả thực hiện: TTKH đã rà soát tình hình hoạt động của hệ thống TVAN và IVAN trong kỳ kê khai thuế "
             f"tháng {ky.month} (TVAN) và {n_days:02d} ngày cuối tháng {ivan_to.month}/{ivan_to.year} (IVAN). "
             f"Kết quả như sau:"]
    head = f"Hệ thống TVAN: Hạn cuối kỳ kê khai tháng {ky.month} là ngày {_dm(deadline)}. Qua rà soát, "
    what = "giao dịch chưa nhận được Thông báo tiếp nhận bước 1 (Chấp nhận nộp HSKT qua mạng từ T-VAN)"
    span = f"gửi từ ngày {_dm(fail_from)} đến {_dm(deadline)}" if fail_from != deadline else f"gửi ngày {_dm(deadline)}"
    if not failed and not cg:
        lines.append(head + f"không phát sinh {what}, không có hồ sơ bị treo (chưa hoàn tất gửi).")
    else:
        lines.append(head + "kết quả như sau:")
        if failed:
            lines.append(f"- Phát sinh {len(failed)} {what} ({span}), gồm:")
            lines += _listing(failed, tvan_line)
        else:
            lines.append(f"- Không phát sinh {what}.")
        if cg:
            lines.append(f"- Có {len(cg)} hồ sơ bị treo (trạng thái CG – chưa hoàn tất gửi) trong kỳ, gồm:")
            lines += _listing(cg, cg_line)
        else:
            lines.append("- Không có hồ sơ bị treo (chưa hoàn tất gửi).")
    lines.append("")
    head = f"Hệ thống IVAN: Qua rà soát trong {n_days:02d} ngày cuối tháng {ivan_to.month}, "
    if ivan:
        by = {}
        for r in ivan:
            by[r.get("status") or "?"] = by.get(r.get("status") or "?", 0) + 1
        detail = ", ".join(f"{k}: {v}" for k, v in sorted(by.items()))
        lines.append(head + f"phát sinh {len(ivan)} trường hợp có trạng thái CXL/ERR ({detail}), gồm:")
        lines += _listing(ivan, ivan_line)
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


def _run(ctx):
    deadline = ctx.params["tvan_day"]
    fail_from = deadline - datetime.timedelta(days=max(1, ctx.params["tvan_days"]) - 1)
    cg_from = deadline.replace(day=1)
    ivan_to = ctx.params["ivan_to"]
    ivan_from = ivan_to - datetime.timedelta(days=max(1, ctx.params["ivan_days"]) - 1)
    skip = skip_list(ctx.cfg.get("rtv_skip_mst", DEFAULT_SKIP))

    ctx.log(f"[TVAN] Chưa nhận TB Bước 1 (gửi hồ sơ / phụ lục) {fail_from:%d/%m}–{deadline:%d/%m/%Y}; "
            f"hồ sơ treo CG {cg_from:%d/%m}–{deadline:%d/%m/%Y}...")
    failed, cg = tvan_check(*_creds(ctx, "tvan", "TVAN"), fail_from, deadline, cg_from, deadline, ctx.stop_event)
    failed, cg = drop_test(failed, skip), drop_test(cg, skip)
    ctx.log(f"[TVAN] {'[!]' if failed else '[+]'} {len(failed)} giao dịch chưa nhận TB Bước 1.")
    ctx.log(f"[TVAN] {'[!]' if cg else '[+]'} {len(cg)} hồ sơ treo CG.")
    ctx.log(f"[IVAN] Giao dịch treo trạng thái CXL/ERR {ivan_from:%d/%m}–{ivan_to:%d/%m/%Y}...")
    ivan = drop_test(ivan_pending(*_creds(ctx, "ivan", "IVAN"), ivan_from, ivan_to, ctx.stop_event), skip)
    ctx.log(f"[IVAN] {'[!]' if ivan else '[+]'} {len(ivan)} trường hợp.")

    message = build_message(deadline, fail_from, failed, cg, ivan_from, ivan_to, ivan)
    ctx.log("[Kết quả] 📋 Đoạn văn để copy:")
    for line in message.splitlines():
        ctx.log(f"    {line}")

    files = []
    if failed or cg or ivan:
        out = Path(ctx.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"RaSoat_TVAN_IVAN_{deadline:%d_%m_%Y}.xlsx"
        write_excel(path, [("TVAN chua nhan B1", failed), ("TVAN treo CG", cg), ("IVAN CXL-ERR", ivan)])
        files.append(path.name)
        ctx.log(f"[Kết quả] Đã xuất danh sách chi tiết: {path.name}")

    if ctx.params.get("send_vala"):
        from task_bao_cao_ngay import send_via_vala
        send_via_vala(message, ctx.user_acc, ctx.user_pwd, vala_recipients(ctx, RECIPIENTS_KEY) or None,
                      ctx.log, ctx.stop_event, ctx.pause_event,
                      files=[str(Path(ctx.output_dir) / f) for f in files] or None)
    return RunResult(summary=f"TVAN {len(failed)} chưa nhận B1, {len(cg)} treo CG; IVAN {len(ivan)} CXL/ERR",
                     problems=len(failed) + len(cg) + len(ivan), files=files)


def _api_fields(prefix, label, default_url):
    cat = f"API {label}"
    return (
        ConfigField(f"{prefix}_base_url", f"Địa chỉ API {label}", "text", default_url,
                    "Chỉ tới tên miền, vd https://apidev-tvan.bkav.com (IVAN dán cả đuôi /WebserviceIVAN.asmx cũng được).",
                    category=cat),
        ConfigField(f"{prefix}_partner_guid", "PartnerGUID", "text", "", "Bkav cấp.", category=cat),
        ConfigField(f"{prefix}_partner_token", "PartnerToken", "secret", "",
                    "Bkav cấp. Lưu mã hóa, không gửi lại trình duyệt.", category=cat),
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
              "Mặc định ngày 21 gần nhất đã qua. Hồ sơ treo CG rà từ ngày 01 của tháng này tới ngày hạn."),
        Param("tvan_days", "TVAN: số ngày sát hạn rà 'chưa nhận TB Bước 1'", "number", 3,
              "Rà N ngày tính lùi từ ngày hạn (3 = 19–21). API tính từng lần gửi, lần lỗi đã gửi lại thành công vẫn có "
              "-> chỉ rà sát hạn.", minimum=1, maximum=31),
        Param("ivan_to", "IVAN: ngày cuối tháng", "date", "prev_month_end", "Mặc định ngày cuối tháng trước."),
        Param("ivan_days", "IVAN: số ngày cuối tháng", "number", 2,
              "Rà hồ sơ treo CXL / ERR trong N ngày tính lùi từ ngày trên.", minimum=1, maximum=31),
        *vala_params("Gửi đoạn kết quả (kèm Excel nếu có phát sinh) qua Vala. Bỏ tick = chỉ xem trong log.", default=False),
    ),
    run=_run,
    description="Ngay sau hạn kê khai: tìm hồ sơ KH gửi qua TVAN / IVAN chưa thành công (bị treo, không nhận được thông "
                "báo trả về) để chủ động hỗ trợ → đoạn 'Kết quả thực hiện' để copy, Excel khi có phát sinh, gửi Vala.",
    config_schema=(
        *_api_fields("tvan", "TVAN", "https://apidev-tvan.bkav.com"),
        *_api_fields("ivan", "IVAN", ""),
        ConfigField("rtv_skip_mst", "MST / mã đơn vị bỏ qua (tài khoản test)", "text", DEFAULT_SKIP,
                    "Không đưa vào báo cáo. Nhiều mã cách nhau dấu ; (vd 0101360697-999; 0101360697-998).",
                    category="Lọc"),
        vala_config_field(RECIPIENTS_KEY),
    ),
)
