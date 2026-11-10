"""Rà soát TVAN / IVAN định kỳ (PPC): gọi API Thống kê giao dịch của 2 hệ thống -> đoạn 'Kết quả thực hiện' để copy,
Excel danh sách khi có phát sinh, gửi Vala (tùy chọn).

- TVAN: API 3 (giao dịch chưa nhận được TB tiếp nhận bước 1) trong NGÀY HẠN CUỐI kỳ kê khai (ngày 21).
- IVAN: API 4 (giao dịch treo) với ProfileStatusIDs '3,4' = trạng thái CXL, trong N ngày cuối tháng.
"""

import datetime
import json
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec, vala_config_field, vala_params, vala_recipients

TASK_ID = "ra_soat_tvan_ivan"
RECIPIENTS_KEY = "rtv_vala_recipients"
LIST_LIMIT = 20          # số dòng liệt kê trong đoạn văn; đủ danh sách nằm trong file Excel


# ---------- gọi API ----------
def _obj(resp, system):
    """Bóc phần Object; IVAN (ASMX) bọc trong 'd' và viết isOk thường, TVAN viết IsOk"""
    data = resp.json()
    data = data.get("d", data) if isinstance(data, dict) else data
    ok = data.get("IsOk", data.get("isOk")) if isinstance(data, dict) else None
    if resp.status_code != 200 or not ok:
        raise RuntimeError(f"{system}: HTTP {resp.status_code}, ErrorCode {data.get('ErrorCode', '?') if isinstance(data, dict) else '?'}"
                           f" – {str(data)[:300]}")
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
        more = obj.get("hasNextPage")
        if not part or (more is False) or (more is None and len(part) < page_size) or page >= 500:
            break
        page += 1
    return rows, (total if isinstance(total, int) and total >= 0 else len(rows))


def tvan_failed(base, guid, token, day, stop_event=None):
    import requests
    base = base.rstrip("/")
    r = requests.post(f"{base}/api/auth/token", json={"PartnerGuid": guid, "PartnerToken": token}, timeout=30)
    tok = _obj(r, "TVAN lấy token").get("access_token")
    if not tok:
        raise RuntimeError("TVAN: không nhận được access_token.")
    size = 1000                                          # tối đa TVAN cho phép (lỗi 400903 nếu lớn hơn)

    def call(page):
        q = {"fromDate": day.isoformat(), "toDate": day.isoformat(), "excludeInternal": "false",
             "pageNumber": page, "pageSize": size}
        return _obj(requests.get(f"{base}/api/v1/statistics/failed-transactions", params=q,
                                 headers={"Authorization": f"Bearer {tok}"}, timeout=60), "TVAN API 3")
    return _fetch_all(call, size, stop_event)


def ivan_pending_cxl(base, guid, token, day_from, day_to, stop_event=None):
    import requests
    base = base.rstrip("/")
    r = requests.post(f"{base}/WebserviceIVAN.asmx/Token", json={}, auth=(guid, token), timeout=30)
    tok = _obj(r, "IVAN lấy token").get("accessToken")
    if not tok:
        raise RuntimeError("IVAN: không nhận được accessToken.")
    size = 100

    def call(page):
        body = {"FromDate": day_from.isoformat(), "ToDate": day_to.isoformat(), "PageNumber": str(page),
                "PageSize": str(size), "ProfileStatusIDs": "3,4"}
        return _obj(requests.post(f"{base}/WebserviceIVAN.asmx/GetPendingTransactions", json=body,
                                  headers={"Authorization": f"Bearer {tok}"}, timeout=60), "IVAN API 4")
    return _fetch_all(call, size, stop_event)


# ---------- nội dung ----------
def _brief(row):
    """1 dòng liệt kê: các trường có giá trị, gọn"""
    # shortcut: chưa biết tên trường thật của từng dòng -> lấy 5 trường đầu có giá trị; có mẫu response thì chọn trường cụ thể
    parts = [f"{k}: {v}" for k, v in row.items() if v not in (None, "", [], {})][:5] if isinstance(row, dict) else [str(row)]
    return "; ".join(parts)[:250]


def _listing(rows):
    lines = [f"  - {_brief(r)}" for r in rows[:LIST_LIMIT]]
    if len(rows) > LIST_LIMIT:
        lines.append(f"  - ... và {len(rows) - LIST_LIMIT} trường hợp khác (xem file Excel)")
    return lines


def build_message(tvan_day, tvan_rows, tvan_total, ivan_from, ivan_to, ivan_rows, ivan_total) -> str:
    ky = tvan_day.replace(day=1) - datetime.timedelta(days=1)          # hạn 21/9 -> kỳ kê khai tháng 8
    n_days = (ivan_to - ivan_from).days + 1
    lines = [f"Kết quả thực hiện: TTKH đã rà soát tình hình hoạt động của hệ thống TVAN và IVAN trong kỳ kê khai thuế "
             f"tháng {ky.month} (TVAN) và {n_days:02d} ngày cuối tháng {ivan_to.month}/{ivan_to.year} (IVAN). "
             f"Kết quả như sau:"]
    head = f"Hệ thống TVAN: Hạn cuối kỳ kê khai tháng {ky.month} là ngày {tvan_day.day}/{tvan_day.month}. Qua rà soát, "
    what = "giao dịch chưa nhận được Thông báo tiếp nhận bước 1 (Chấp nhận nộp HSKT qua mạng từ T-VAN)"
    if tvan_total:
        lines.append(head + f"phát sinh {tvan_total} {what}, gồm:")
        lines += _listing(tvan_rows)
    else:
        lines.append(head + f"không phát sinh {what}.")
    lines.append("")
    head = f"Hệ thống IVAN: Qua rà soát trong {n_days:02d} ngày cuối tháng {ivan_to.month}, "
    if ivan_total:
        lines.append(head + f"phát sinh {ivan_total} trường hợp có trạng thái CXL, gồm:")
        lines += _listing(ivan_rows)
    else:
        lines.append(head + "không phát sinh trường hợp nào có trạng thái CXL.")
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
            for k in (r if isinstance(r, dict) else {"value": r}):
                if k not in cols:
                    cols.append(k)
        ws.append(cols)
        for r in rows:
            r = r if isinstance(r, dict) else {"value": r}
            ws.append([json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                       for v in (r.get(c) for c in cols)])
    wb.save(path)
    return str(path)


# ---------- chạy ----------
def _creds(ctx, prefix, label):
    from app_config import load_secret
    base = str(ctx.cfg.get(f"{prefix}_base_url") or "").strip()
    guid = str(ctx.cfg.get(f"{prefix}_partner_guid") or "").strip()
    token = load_secret(f"{prefix}_partner_token") or ""
    if not (base and guid and token):
        raise ValueError(f"Thiếu cấu hình {label}: điền Địa chỉ API, PartnerGUID, PartnerToken ở tab Cấu hình.")
    return base, guid, token


def _run(ctx):
    tvan_day = ctx.params["tvan_day"]
    ivan_to = ctx.params["ivan_to"]
    ivan_from = ivan_to - datetime.timedelta(days=max(1, ctx.params["ivan_days"]) - 1)

    ctx.log(f"[TVAN] Lấy giao dịch chưa nhận TB bước 1 ngày {tvan_day:%d/%m/%Y}...")
    t_rows, t_total = tvan_failed(*_creds(ctx, "tvan", "TVAN"), tvan_day, ctx.stop_event)
    ctx.log(f"[TVAN] {'[!]' if t_total else '[+]'} {t_total} giao dịch.")
    ctx.log(f"[IVAN] Lấy giao dịch trạng thái CXL {ivan_from:%d/%m}–{ivan_to:%d/%m/%Y}...")
    i_rows, i_total = ivan_pending_cxl(*_creds(ctx, "ivan", "IVAN"), ivan_from, ivan_to, ctx.stop_event)
    ctx.log(f"[IVAN] {'[!]' if i_total else '[+]'} {i_total} trường hợp.")

    message = build_message(tvan_day, t_rows, t_total, ivan_from, ivan_to, i_rows, i_total)
    ctx.log("[Kết quả] 📋 Đoạn văn để copy:")
    for line in message.splitlines():
        ctx.log(f"    {line}")

    files = []
    if t_rows or i_rows:
        out = Path(ctx.output_dir)
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"RaSoat_TVAN_IVAN_{tvan_day:%d_%m_%Y}.xlsx"
        write_excel(path, [("TVAN chua nhan B1", t_rows), ("IVAN CXL", i_rows)])
        files.append(path.name)
        ctx.log(f"[Kết quả] Đã xuất danh sách chi tiết: {path.name}")

    if ctx.params.get("send_vala"):
        from task_bao_cao_ngay import send_via_vala
        send_via_vala(message, ctx.user_acc, ctx.user_pwd, vala_recipients(ctx, RECIPIENTS_KEY) or None,
                      ctx.log, ctx.stop_event, ctx.pause_event,
                      files=[str(Path(ctx.output_dir) / f) for f in files] or None)
    return RunResult(summary=f"TVAN {t_total} chưa nhận B1, IVAN {i_total} CXL", problems=t_total + i_total, files=files)


def _api_fields(prefix, label, default_url):
    cat = f"API {label}"
    return (
        ConfigField(f"{prefix}_base_url", f"Địa chỉ API {label}", "text", default_url, "Không có dấu / ở cuối.", category=cat),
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
              "Mặc định ngày 21 gần nhất đã qua. Lấy giao dịch chưa nhận TB tiếp nhận bước 1 trong đúng ngày này."),
        Param("ivan_to", "IVAN: ngày cuối tháng", "date", "prev_month_end", "Mặc định ngày cuối tháng trước."),
        Param("ivan_days", "IVAN: số ngày cuối tháng", "number", 2, "Rà soát trạng thái CXL trong N ngày tính lùi từ ngày trên.",
              minimum=1, maximum=31),
        *vala_params("Gửi đoạn kết quả (kèm Excel nếu có phát sinh) qua Vala. Bỏ tick = chỉ xem trong log.", default=False),
    ),
    run=_run,
    description="Gọi API thống kê TVAN (giao dịch chưa nhận TB bước 1 ngày hạn cuối) + IVAN (trạng thái CXL cuối tháng) "
                "→ đoạn 'Kết quả thực hiện' để copy, Excel khi có phát sinh, gửi Vala.",
    config_schema=(
        *_api_fields("tvan", "TVAN", "https://apidev-tvan.bkav.com"),
        *_api_fields("ivan", "IVAN", ""),
        vala_config_field(RECIPIENTS_KEY),
    ),
)
