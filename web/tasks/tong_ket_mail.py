"""Tổng kết 2 task mail (Gán thư chưa xác định + Xử lý mail tự động) trong ngày -> gửi box chat Vala của phụ trách.

Đọc nhật ký từng thư / hồ sơ mà 2 task ghi sẵn (cùng nguồn với tab 📊 Tổng kết), không vào CCS.
Hẹn giờ: lượt chính lúc 'Giờ chạy' (mặc định 12:00) + các giờ ở ô 'Giờ gửi thêm' (mặc định 16:55).
"""

import datetime
import re

from web.tasks import ConfigField, Param, RunResult, ScheduleSpec, TaskSpec, vala_config_field, vala_params, vala_recipients

TASK_ID = "tong_ket_mail"
RECIPIENTS_KEY = "tkm_vala_recipients"
MANUAL = ("no_info", "ambiguous", "low_score")


def _group_dir(group_id, task_id):
    from web import settings
    return settings.DATA_ROOT / "groups" / str(int(group_id)) / task_id


def reason_key(result, limit=110):
    """Lý do chuyển / để NV -> nhóm để đếm (dùng chung với tab 📊 Tổng kết – server.api_mail_ai_summary).
    Bỏ tiền tố 'Chuyển NV x:' / 'Để NV xử lý:', bỏ phần chi tiết sau ':' / '(' , số -> '…' để các hồ sơ cùng lý do gộp
    1 dòng. Giữ đủ tên bộ phận (vd 'Kinh doanh IVAN'); quá dài thì cắt ở ranh giới từ"""
    why = re.sub(r"^(Chuyển NV \S*|Để NV xử lý):\s*", "", str(result or ""))
    why = re.sub(r"\d[\d.,]*", "…", why.split(":")[0].split("(")[0]).strip()
    if len(why) > limit:
        why = why[:limit].rsplit(" ", 1)[0] + "…"
    return why or "khác"


def _today(entries, day):
    iso = day.isoformat()
    return [e for e in entries if str(e.get("at", ""))[:10] == iso]


def _pct(part, whole):
    return f"{round(100 * part / whole)}%" if whole else "–"


def _counts(gtx, mai) -> dict:
    """gtx / mai: các dòng nhật ký CỦA NGÀY -> số liệu dùng chung cho tin chữ và ảnh bảng"""
    import task_gan_thu as g
    from web.tasks.gan_thu_chua_xac_dinh import MAX_ATTEMPTS

    c = {"assigned": 0, "created": 0, "manual": 0, "error": 0, "dry": 0, "spam": 0}
    for e in g.latest_per_day(gtx):         # thư lỗi rồi lượt sau gán được -> chỉ đếm 1 lần theo kết quả mới nhất
        r = e.get("result", "")
        if r == "error" and e.get("attempts", 1) >= MAX_ATTEMPTS:
            r = "no_info"                   # lỗi hết lượt thử -> đã nhắn NV xử lý tay
        c["manual" if r in MANUAL else r if r in c else "error"] += 1
    k = {"done": 0, "nv": 0, "wait": 0, "error": 0, "dry": 0, "skip": 0}
    for e in g.latest_per_day(mai, "incident"):
        k[e.get("kind") if e.get("kind") in k else "error"] += 1
    return {"g": c, "g_total": c["assigned"] + c["created"] + c["manual"] + c["error"], "g_done": c["assigned"] + c["created"],
            "m": k, "m_total": k["done"] + k["nv"] + k["wait"] + k["error"], "m_nv": k["nv"] + k["wait"]}


def notes(mai_retries=2) -> list:
    """Chú thích cách tính cho người đọc (phụ trách 19/11) – in dưới bảng ảnh và cuối tin chữ.
    mai_retries: ô 'Số lần thử lại khi lỗi' của task Xử lý mail tự động"""
    from web.tasks.gan_thu_chua_xac_dinh import MAX_ATTEMPTS
    return [
        "Mỗi thư / hồ sơ đếm 1 lần/ngày theo kết quả mới nhất. Tỷ lệ = số dòng / Tổng của mục (không tính thư rác).",
        f"Gán thư: Lỗi -> lượt sau thử lại (tối đa {MAX_ATTEMPTS} lần): được thì cộng vào Tool gán được, "
        "vẫn lỗi thì sang Cần NV gán tay (tool nhắn NV).",
        f"Mail AI: Lỗi -> vòng sau thử lại (tối đa {mai_retries} lần): được thì cộng vào AI xử lý xong, vẫn lỗi thì "
        "Chuyển NV. Chuyển NV gồm cả hồ sơ AI không tự làm, để lại cho NV.",
    ]


def report_days(day, n=10) -> list:
    """n ngày liền trước (bỏ Chủ nhật, Thứ 7 vẫn tính – phụ trách 17/11) + ngày day ở cuối"""
    out, d = [], day
    while len(out) < n:
        d -= datetime.timedelta(days=1)
        if d.weekday() != 6:
            out.append(d)
    return out[::-1] + [day]


def build_message(day, now_hm, gtx, mai, mai_retries=2) -> str:
    """gtx / mai: các dòng nhật ký CỦA NGÀY day"""
    s = _counts(gtx, mai)
    c, k, handled, done, total = s["g"], s["m"], s["g_total"], s["g_done"], s["m_total"]
    lines = [f"📊 TỔNG KẾT XỬ LÝ MAIL {day:%d/%m/%Y} (tính tới {now_hm})", ""]
    lines.append(f"1. Gán thư chưa xác định: {handled} thư")
    lines.append(f"   - Tool gán được: {done} ({_pct(done, handled)})" + (f", trong đó tạo hồ sơ mới: {c['created']}" if c["created"] else ""))
    lines.append(f"   - Cần NV gán tay: {c['manual']}")
    if c["error"]:
        lines.append(f"   - Lỗi (thử lại lượt sau): {c['error']}")
    if c["spam"]:
        lines.append(f"   - Thư rác bỏ qua: {c['spam']}")
    if c["dry"]:
        lines.append(f"   - Chạy thử (chưa gán thật): {c['dry']}")
    lines.append("")
    lines.append(f"2. Xử lý mail tự động (AI): {total} hồ sơ")
    lines.append(f"   - AI xử lý xong: {k['done']} ({_pct(k['done'], total)})")
    lines.append(f"   - Chuyển NV: {s['m_nv']} ({_pct(s['m_nv'], total)})")
    if k["error"]:
        lines.append(f"   - Lỗi: {k['error']}")
    if k["dry"]:
        lines.append(f"   - Chạy thử (chưa làm thật): {k['dry']}")
    lines += ["", "Cách tính:"] + [f"• {n}" for n in notes(mai_retries)]
    return "\n".join(lines)


def build_html(day, now_hm, gtx_all, mai_all, mai_retries=2) -> str:
    """Bảng so sánh theo ngày: 10 ngày liền trước (bỏ CN) + ngày day ở cột cuối; phần SỐ LƯỢNG rồi phần TỶ LỆ
    (phụ trách 17/11). gtx_all / mai_all: toàn bộ nhật ký, tự lọc theo từng ngày -> chụp ảnh gửi Vala"""
    import html
    days = report_days(day)
    stats = [_counts(_today(gtx_all, d), _today(mai_all, d)) for d in days]
    rows = []                                        # (nhãn, [ô từng ngày] | None = dòng tiêu đề mục, kiểu dòng)

    def sec(title):
        rows.append((title, None, "sec"))

    def num(label, get, kind="", hide_zero=False):
        vals = [get(s) for s in stats]
        if any(vals) or not hide_zero:
            rows.append((label, [str(v) for v in vals], kind))

    def pct(label, part, whole, kind="", hide_zero=False):
        if any(part(s) for s in stats) or not hide_zero:
            rows.append((label, [_pct(part(s), whole(s)) for s in stats], kind))

    g_total, m_total = (lambda s: s["g_total"]), (lambda s: s["m_total"])
    sec("SỐ LƯỢNG – 1. Gán thư chưa xác định")
    num("Tổng thư đã xét", g_total, "total")
    num("Tool gán được", lambda s: s["g_done"], "good")
    num("Cần NV gán tay", lambda s: s["g"]["manual"], "warn")
    num("Lỗi (thử lại lượt sau)", lambda s: s["g"]["error"], "bad", hide_zero=True)
    num("Thư rác bỏ qua (không tính)", lambda s: s["g"]["spam"], hide_zero=True)
    num("Chạy thử (chưa gán thật)", lambda s: s["g"]["dry"], hide_zero=True)
    sec("SỐ LƯỢNG – 2. Xử lý mail tự động (AI)")
    num("Tổng hồ sơ", m_total, "total")
    num("AI xử lý xong", lambda s: s["m"]["done"], "good")
    num("Chuyển NV", lambda s: s["m_nv"], "warn")
    num("Lỗi", lambda s: s["m"]["error"], "bad", hide_zero=True)
    num("Chạy thử (chưa làm thật)", lambda s: s["m"]["dry"], hide_zero=True)
    sec("TỶ LỆ – 1. Gán thư chưa xác định")
    pct("Tool gán được", lambda s: s["g_done"], g_total, "good")
    pct("Cần NV gán tay", lambda s: s["g"]["manual"], g_total, "warn")
    pct("Lỗi", lambda s: s["g"]["error"], g_total, "bad", hide_zero=True)
    sec("TỶ LỆ – 2. Xử lý mail tự động (AI)")
    pct("AI xử lý xong", lambda s: s["m"]["done"], m_total, "good")
    pct("Chuyển NV", lambda s: s["m_nv"], m_total, "warn")
    pct("Lỗi", lambda s: s["m"]["error"], m_total, "bad", hide_zero=True)

    color = {"good": "#1b7f3b", "warn": "#b26a00", "bad": "#c62828", "total": "#000"}
    wd = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
    head = "".join(f"<th class='{'cur' if d == day else ''}'>{wd[d.weekday()]}<br>{d:%d/%m}</th>" for d in days)
    body = []
    for label, cells, kind in rows:
        if cells is None:
            body.append(f'<tr class="sec"><td colspan="{len(days) + 1}">{html.escape(label)}</td></tr>')
            continue
        st = f"color:{color[kind]};font-weight:bold;" if kind in color else ""
        tds = "".join(f'<td class="n{" cur" if d == day else ""}" style="{st}">{v}</td>' for d, v in zip(days, cells))
        body.append(f"<tr><td>{html.escape(label)}</td>{tds}</tr>")
    # chú thích nằm trong bảng (#tbl) để lọt vào ảnh chụp; width:0 -> không kéo giãn cột Hạng mục
    body.append(f'<tr class="note"><td colspan="{len(days) + 1}"><div><b>Cách tính:</b><ul>'
                + "".join(f"<li>{html.escape(n)}</li>" for n in notes(mai_retries)) + "</ul></div></td></tr>")
    return ("<!doctype html><html><head><meta charset='utf-8'><style>"
            "body{margin:0;padding:12px;background:#fff;font:15px Arial,'Segoe UI',sans-serif;color:#000}"
            "table{border-collapse:collapse}"
            "td,th{border:1px solid #c9c9c9;padding:5px 8px}"
            "th{background:#1f4e79;color:#fff;text-align:center;font-weight:normal}th.cur{font-weight:bold;background:#0d3357}"
            "td.cur{background:#fff7d6}"
            ".cap td{background:#1f4e79;color:#fff;font-weight:bold;font-size:16px}"
            ".sec td{background:#dde8f3;font-weight:bold}.n{text-align:right;white-space:nowrap}"
            ".note td{background:#fafafa;font-size:13px;color:#333}.note div{width:0;min-width:100%}"
            ".note ul{margin:4px 0 0;padding-left:18px}.note li{margin:2px 0}"
            "</style></head><body><table id='tbl'>"
            f"<tr class='cap'><td colspan='{len(days) + 1}'>TỔNG KẾT XỬ LÝ MAIL {day:%d/%m/%Y} (tính tới {html.escape(now_hm)})"
            f" – so với {len(days) - 1} ngày trước</td></tr>"
            "<tr><th style='text-align:left'>Hạng mục</th>" + head + "</tr>" + "".join(body) + "</table></body></html>")


def render_image(html_text, out_path) -> str:
    """Chụp bảng HTML thành PNG bằng Chrome ẩn (cách của task Số liệu Thứ 7)"""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=1.5)
            page.set_content(html_text, wait_until="load")
            page.locator("#tbl").screenshot(path=str(out_path))
        finally:
            browser.close()
    return str(out_path)


def _run(ctx):
    import task_gan_thu as g
    from web.tasks.xu_ly_mail_ai import JOURNAL_FILE

    if ctx.group_id is None:
        raise ValueError("Chọn nhóm (phòng ban) để lấy số liệu.")
    now = datetime.datetime.now()
    day = ctx.params.get("day") or now.date()           # bấm tay chọn ngày cũ để gửi lại báo cáo ngày đó
    upto = now.strftime("%H:%M") if day >= now.date() else "hết ngày"
    gtx_all = g.read_journal(_group_dir(ctx.group_id, "gan_thu_chua_xac_dinh") / g.JOURNAL_FILE)
    mai_all = g.read_journal(_group_dir(ctx.group_id, "xu_ly_mail_ai") / JOURNAL_FILE)
    try:                                                 # số lần thử lại thật của nhóm, để chú thích khớp cấu hình
        from web import config_store
        cfg = config_store.get_effective_config(None, ctx.group_id, "xu_ly_mail_ai")["config"]
        retries = int(float(cfg.get("mai_max_retries", 2)))
    except Exception:
        retries = 2
    message = build_message(day, upto, _today(gtx_all, day), _today(mai_all, day), retries)
    ctx.log("[Tổng kết] 📋 Nội dung:")
    for line in message.splitlines():
        ctx.log(f"    {line}")
    if ctx.params.get("send_vala"):
        from pathlib import Path

        from app_config import get_output_dir
        from task_bao_cao_ngay import send_via_vala
        # gửi 1 dòng tiêu đề rồi ẢNH BẢNG; không chụp được ảnh thì gửi tin chữ đầy đủ như cũ
        image = Path(get_output_dir()) / f"Tong_ket_mail_{day:%d_%m_%Y}_{now:%H%M}.png"
        text = f"Tổng kết xử lý mail {day:%d/%m/%Y} (tính tới {upto}) – chi tiết trong bảng"
        try:
            render_image(build_html(day, upto, gtx_all, mai_all, retries), image)
            ctx.log(f"[Tổng kết] Đã chụp ảnh bảng: {image.name}")
        except Exception as exc:
            ctx.log(f"[Tổng kết] [!] Không chụp được ảnh bảng ({str(exc).splitlines()[0][:150]}) -> gửi tin chữ.")
            image, text = None, message
        send_via_vala(text, ctx.user_acc, ctx.user_pwd, vala_recipients(ctx, RECIPIENTS_KEY) or None,
                      ctx.log, ctx.stop_event, ctx.pause_event, files=[str(image)] if image else None)   # tin chữ trước, ảnh bảng sau
    return RunResult(summary=message.splitlines()[0][:300])


def planner(group_id, today) -> list:
    """Mốc gửi thêm trong ngày (ô 'Giờ gửi thêm'), theo ngày / ngày lễ của tab Hẹn giờ. Chỉ mốc tương lai + mốc vừa qua
    gần nhất -> server tắt một lúc rồi bật lại không gửi dồn"""
    from web import config_store
    from web import scheduler as sch

    try:
        s = sch.get_schedule(TASK_ID, group_id) or {}
        cfg = config_store.get_effective_config(None, group_id, TASK_ID)["config"]
    except Exception:
        return []
    if today.weekday() not in (s.get("days") or [0, 1, 2, 3, 4]):
        return []
    if s.get("skip_holidays", True):
        try:
            if sch.is_holiday(group_id, today):
                return []
        except Exception:
            pass
    times = []
    for raw in re.split(r"[;,\s]+", str(cfg.get("tkm_extra_times", "16:55"))):
        try:
            times.append(datetime.datetime.strptime(raw, "%H:%M").strftime("%H:%M"))
        except ValueError:
            continue
    times = sorted(set(times))
    now = datetime.datetime.now()
    if today == now.date():
        past = [x for x in times if x <= now.strftime("%H:%M")]
        times = past[-1:] + [x for x in times if x > now.strftime("%H:%M")]
    return [{"id": f"tkm:{today.isoformat()}:{x}", "time": x, "label": f"gửi {x}", "params": {}} for x in times]


TASK = TaskSpec(
    id=TASK_ID,
    name="Tổng kết xử lý mail gửi phụ trách",
    menu="Báo cáo",
    kind="report",
    services=("vala",),
    supports_pause=False,
    params=(Param("day", "Ngày báo cáo", "date", "today",
                  "Mặc định hôm nay (số liệu tới giờ bấm chạy). Chọn ngày cũ để gửi lại báo cáo cả ngày đó."),
            *vala_params("Gửi tổng kết qua Vala (bỏ tick = chỉ xem nội dung trong log)."),),
    run=_run,
    description="Số liệu trong ngày của Gán thư chưa xác định + Xử lý mail tự động (AI) → gửi box chat Vala của phụ trách.",
    config_schema=(
        vala_config_field(RECIPIENTS_KEY),
        ConfigField("tkm_extra_times", "Giờ gửi thêm trong ngày", "text", "16:55",
                    "Ngoài 'Giờ chạy' ở tab Hẹn giờ (12:00), gửi thêm vào các giờ này. Dạng HH:MM, nhiều giờ cách nhau "
                    "dấu ; (vd 16:55). Để trống = chỉ gửi 1 lần.", category="Lịch gửi"),
    ),
    schedule=ScheduleSpec(
        default_days=(0, 1, 2, 3, 4), default_time="12:00", planner=planner, skip_if_running=True,
        fixed_params={"send_vala": True, "day": "today"},
        note="Gửi lúc 'Giờ chạy' (12:00) và các giờ ở tab Cấu hình → 'Giờ gửi thêm trong ngày' (16:55). "
             "Số liệu tính từ 00:00 tới lúc gửi. Người nhận: tab Cấu hình → 'Người nhận Vala' (đúng tên box chat).",
    ),
)
