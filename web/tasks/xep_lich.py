"""Web adapter cho Xếp lịch trực Phòng 1 (task_xep_lich.py) – các bước cần ĐĂNG NHẬP CCS, chạy thành lượt chạy:
  - read_history  : đọc lịch CCS N tuần trước tuần đang xếp -> file roster_history.json của nhóm (để xếp cân đối)
  - fetch_options : lấy danh sách dòng ca + 'Ca làm việc cho bộ chia việc' trên trang Tạo lịch làm việc -> lưu vào cấu hình
  - push          : nhập các ô đã chuẩn bị (roster_push_plan.json, máy chủ ghi khi bấm 'Nhập lên CCS') lên CCS
Giao diện bảng xếp lịch nằm ở tab Chạy của task (web/static/roster.js); xếp / chốt / xuất ảnh chạy ngay trên máy chủ (web/roster.py).
"""

import datetime
import json
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, TaskSpec, mysql_config

ACTIONS = ("read_history", "fetch_options", "push", "suggest", "hol_stats")


def _mysql_cfg(ctx):
    from app_config import load_secret

    password = load_secret("mysql_pass")
    if not password:
        raise ValueError("Chưa có mật khẩu MySQL tổng đài – quản trị đặt ở Quản trị → Cấu hình hệ thống.")
    return mysql_config(ctx.cfg, password)


def _extra(ctx):
    try:
        data = json.loads(str(ctx.params.get("extra") or "{}"))
    except ValueError as exc:
        raise ValueError("Dữ liệu kèm theo không hợp lệ.") from exc
    return data if isinstance(data, dict) else {}


def _suggest(ctx, folder):
    """📊 Đề xuất số người Thứ 7 (MySQL số cuộc các Thứ 7 trước + Google Sheet 'SL HTKH' số NV Nghe)"""
    import task_xep_lich as xl

    extra = _extra(ctx)
    base = datetime.date.fromisoformat(str(ctx.params.get("base")))
    cfg = xl.load_cfg()
    sat = xl.plan_dates(base)["sat"]
    group, _ = xl.sat_group(cfg, xl.load_swaps(), sat)
    off = {a.lower() for a in xl.load_leave().get(sat.isoformat(), [])}
    leads = {x["acc"].lower() for x in cfg["leads"]}
    group_size = len([a for a in group if a.lower() not in off and a.lower() not in leads])
    group_low = {a.lower() for a in group}
    boost_size = len([s for s in cfg["staff"] if s["parity"] in ("chan", "le") and s["acc"].lower() not in group_low
                      and s["acc"].lower() not in leads and s["acc"].lower() not in off]) if extra.get("boost") else 0
    counts = {str(k): int(v) for k, v in (extra.get("counts") or {}).items() if str(v).lstrip("-").isdigit()}
    ctx.log(f"[*] Đang tính đề xuất số người Thứ 7 {sat:%d/%m/%Y} (MySQL + Google Sheet Số liệu Thứ 7)...")
    res = xl.suggest_staff(cfg, sat, _mysql_cfg(ctx), ctx.log, ctx.stop_event, group_size, counts, boost_size)
    for line in res["lines"]:
        if line.strip():
            ctx.log(("[!] " if "⚠" in line else "    ") + line)
    (folder / "roster_suggest.json").write_text(json.dumps(dict(res, sat=sat.isoformat(), base=base.isoformat()),
                                                           ensure_ascii=False, default=str), encoding="utf-8")
    return RunResult(summary=f"Đã tính đề xuất số người Thứ 7 {sat:%d/%m} – xem và áp dụng ở bảng xếp lịch.")


def _hol_stats(ctx, p):
    """📈 Số liệu sau lễ: MySQL (cuộc gọi từng ngày) + CCS (người trực, tổng xử lý) -> lưu đợt + Excel"""
    import task_xep_lich as xl
    from app_config import get_output_dir

    extra = _extra(ctx)
    cfg = xl.load_cfg()
    today = datetime.date.today()
    if extra.get("mode") == "range":
        d0 = datetime.date.fromisoformat(str(extra.get("from")))
        d1 = datetime.date.fromisoformat(str(extra.get("to")))
        if d1 < d0 or (d1 - d0).days > 20 or d1 >= today:
            raise ValueError("Khoảng ngày không hợp lệ (đến ≥ từ, tối đa 21 ngày, các ngày phải đã qua).")
        days = [{"date": (d0 + datetime.timedelta(days=k)).isoformat(), "lunar": ""} for k in range((d1 - d0).days + 1)]
        title = str(extra.get("name") or "").strip() or f"{d0:%d/%m} - {d1:%d/%m/%Y}"
        cells, work = None, {}
    else:
        plan = xl.load_holiday_plan()
        days = [x for x in plan.get("days", []) if datetime.date.fromisoformat(x["date"]) < today]
        if not days:
            raise ValueError("Các ngày của đợt lễ đang mở chưa qua – trực xong rồi lấy số liệu.")
        res = xl.load_holiday_finalized(plan)
        cells, work = (res[0], res[2]) if res else (None, {})
        d0, d1 = datetime.date.fromisoformat(days[0]["date"]), datetime.date.fromisoformat(days[-1]["date"])
        name = xl.holiday_name(days)
        title = f"{name + ' · ' if name else ''}{d0:%d/%m} - {d1:%d/%m/%Y}"
    dates = [datetime.date.fromisoformat(x["date"]) for x in days]
    staff_accs = ctx.cfg.get("work59_all_accs") or [s["acc"] for s in cfg["staff"]]
    source = "lịch lễ đã chốt trong tool" if cells is not None else "lịch CCS"
    ctx.log(f"[*] Lấy số liệu đợt lễ {title} ({len(dates)} ngày) – nhân sự theo {source}...")
    calls = xl.count_holiday_calls(dates, _mysql_cfg(ctx), ctx.log, ctx.stop_event)
    shared = [d for d in dates if xl.shared_queue_day(calls.get(d.isoformat(), {}))]
    others = {}
    browser, page = xl.open_ccs_session(p, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
    try:
        read_days = dates if cells is None else shared
        if read_days:
            staff = xl.read_ccs_holiday_staff(page, cfg, read_days, ctx.log, ctx.stop_event)
            others = {d: m.pop("_other", []) for d, m in staff.items()}
            if cells is None:
                cells = {(d, sid): accs for d, m in staff.items() for sid, accs in m.items()}
        xl_by = {}
        xls = xl.read_xl_days(page, dates, staff_accs, ctx.log, ctx.stop_event, per_acc=xl_by)
    finally:
        browser.close()
    period = xl.build_holiday_period(cfg, title, days, cells, work, calls, xls, source, others, xl_by=xl_by)
    xl.save_holiday_period(period)          # lưu vào cấu hình nhóm (persist_keys)
    path = Path(get_output_dir()) / f"So_lieu_truc_le_{period['id'].replace('-', '')}.xlsx"
    path = Path(xl.export_holiday_report(period, str(path)))
    for rec in period["days"]:
        t = xl._day_totals(rec)
        ctx.log(f"[i] {rec['date'][8:]}/{rec['date'][5:7]}: gọi {t['total']}, ĐƯ {t['du']}, CĐƯ {t['cdu']}, "
                + (f"tỷ lệ {t['rate'] * 100:.2f}%" if t["rate"] is not None else "tỷ lệ -")
                + f" · NV Nghe {xl.day_nghe(rec)} · NV gọi {len(rec['goi'])} · Tổng xử lý {rec.get('xl') if rec.get('xl') is not None else '?'}")
    return RunResult(summary=f"Đã lưu số liệu đợt lễ '{period['title']}' + xuất Excel.", files=[path.name])


def _run(ctx):
    import task_xep_lich as xl
    from playwright.sync_api import sync_playwright

    from app_config import get_persistent_data_dir
    from web.runner.bridge import check_pause_and_stop

    action = ctx.params.get("action")
    if action not in ACTIONS:
        raise ValueError("Thao tác xếp lịch không hợp lệ.")
    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    folder = Path(get_persistent_data_dir())
    if action == "suggest":
        return _suggest(ctx, folder)
    if action == "hol_stats":
        with sync_playwright() as p:
            return _hol_stats(ctx, p)
    with sync_playwright() as p:
        browser, page = xl.open_ccs_session(p, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
        try:
            if action == "read_history":
                base = ctx.params.get("base")
                base = datetime.date.fromisoformat(base) if isinstance(base, str) and base else datetime.date.today()
                weeks = max(1, min(26, int(ctx.params.get("weeks") or 4)))
                history = xl.read_history(page, base, weeks, ctx.log, ctx.stop_event)
                (folder / "roster_history.json").write_text(json.dumps({
                    "base": base.isoformat(), "weeks": weeks, "history": history,
                    "at": datetime.datetime.now().strftime("%H:%M %d/%m/%Y"), "by": ctx.user_acc,
                }, ensure_ascii=False), encoding="utf-8")
                return RunResult(summary=f"Đã đọc lịch CCS {weeks} tuần trước tuần {base:%d/%m} ({len(history)} ngày).")
            if action == "fetch_options":
                rows, dist = xl.fetch_options(page, ctx.log)
                # Ghi ra file; máy chủ gộp vào cấu hình nhóm ở lần mở bảng xếp lịch kế tiếp (không ghi đè cả cấu hình
                # NV / ca – có thể đã được người khác sửa trong lúc lượt này chạy)
                (folder / "roster_ccs_options.json").write_text(
                    json.dumps({"row_options": rows, "dist_options": dist}, ensure_ascii=False), encoding="utf-8")
                return RunResult(summary=f"Đã lấy {len(rows)} dòng ca + {len(dist)} lựa chọn ca bộ chia việc từ CCS.")
            plan_path = folder / "roster_push_plan.json"
            try:
                plan = json.loads(plan_path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise ValueError("Chưa có danh sách ô cần nhập – bấm 'Nhập lên CCS' trên bảng xếp lịch.") from exc
            replace = bool(plan.get("replace"))
            items = [dict(it, date=datetime.date.fromisoformat(it["date"]), replace=replace) for it in plan.get("items", [])]
            if not items:
                return RunResult(summary="Không có ô nào cần nhập lên CCS.")
            ctx.log(f"[Nhập CCS] {len(items)} ô của lịch {plan.get('label', '')} (chuẩn bị bởi {plan.get('by', '?')}) – "
                    + ("GHI ĐÈ: xóa người đang có trong ô mà không có trong lịch mới." if replace else "chỉ THÊM người, không xóa ai."))
            if replace:
                # Xem trước người sẽ bị xóa (đọc bảng Tạo lịch làm việc) rồi hỏi xác nhận 1 lần
                preview = xl.preview_replacements(page, items, ctx.log)
                if preview is None:
                    lines = ["Bảng 'Tạo lịch làm việc' không hiện tên NV nên không xem trước được ai sẽ bị xóa."]
                else:
                    lines = [f"{it['date']:%d/%m} | {it['row']}: xóa {', '.join(rm)}" for it, rm in preview if rm]
                    if not lines:
                        lines = ["Không ai bị xóa (các ô chỉ thêm người)."]
                for line in lines:
                    ctx.log(f"[Nhập CCS] [i] {line}")
                answer = ctx.ask_user("confirm", "GHI ĐÈ lịch trên CCS – " + "; ".join(lines[:12])
                                      + (f"; … (+{len(lines) - 12} ô)" if len(lines) > 12 else "") + ". Tiếp tục?", timeout=600)
                if answer is not True:
                    return RunResult(summary="Đã hủy ghi đè – chưa thay đổi gì trên CCS.")

            def _reopen():
                nonlocal browser, page
                try:
                    browser.close()
                except Exception:
                    pass
                browser, page = xl.open_ccs_session(p, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
                return page

            results = xl.push_to_ccs(page, items, ctx.log, ctx.stop_event, reopen=_reopen)
            bad = [(it, st) for it, st in results if st.startswith("LỖI")]
            _mark_pushed(folder, results)
            ok = sum(1 for _it, st in results if st.startswith("ok"))
            skipped = len(results) - ok - len(bad)
            for it, st in bad:
                ctx.log(f"[-] {it['date']:%d/%m} | {it['row']} | {', '.join(it['accs'])}: {st}")
            acs = sorted({st.split("chưa Gửi thông báo tới Acs", 1)[1].split("), vào CCS", 1)[0].lstrip(" (")
                          for _it, st in results if "chưa Gửi thông báo tới Acs" in st})
            for reason in acs:
                ctx.log(f"[-] Chưa Gửi thông báo tới Acs: {reason} – vào CCS bấm tay.")
            return RunResult(summary=f"Nhập CCS: {ok} ô đã ghi, {skipped} ô đã có sẵn, {len(bad)} ô lỗi"
                             + (" · ⚠ chưa Gửi thông báo tới Acs – bấm tay." if acs else
                                " · đã Gửi thông báo tới Acs." if ok + skipped else "."), problems=len(bad) + bool(acs))
        finally:
            try:
                browser.close()
            except Exception:
                pass


PUSHED_FILE = "roster_pushed.json"


def _mark_pushed(folder, results):
    """Ghi lúc nhập lên CCS của từng ngày (mọi ô ngày đó không lỗi) -> Rà soát chỉ lấy CCS làm chuẩn cho ngày đã nhập
    sau lần chốt gần nhất (11/11: chốt xong chưa nhập, Rà soát xóa nhầm người khỏi lịch đã chốt)"""
    by_day = {}
    for it, st in results:
        iso = it["date"].isoformat()
        by_day[iso] = by_day.get(iso, True) and not st.startswith("LỖI")
    path = folder / PUSHED_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    now = datetime.datetime.now().isoformat(timespec="minutes")
    data.update({d: now for d, ok in by_day.items() if ok})
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


TASK = TaskSpec(
    id="xep_lich",
    name="Xếp lịch trực Phòng 1",
    menu="Lịch trực",
    kind="report",
    services=("ccs", "mysql"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("action", "Thao tác", "select", "read_history", "Chọn ở bảng xếp lịch.", options=ACTIONS),
        Param("base", "Tuần đang xếp (thứ 2)", "text", "", required=False),
        Param("weeks", "Số tuần đọc lịch CCS", "number", 4, minimum=1, maximum=26, required=False),
        Param("extra", "Dữ liệu kèm theo", "textarea", "", required=False),
    ),
    run=_run,
    description="Xếp lịch Thứ 7, Chủ nhật + ca trực Thứ 2-6 tuần sau theo cấu hình NV / ca của nhóm; chốt, xuất ảnh / Excel, nhập lên CCS.",
    config_schema=(
        ConfigField("roster_cfg", "Cấu hình NV / phụ trách / ca trực", "json", {}, category="Lịch trực"),
        ConfigField("roster_swaps", "Đổi lịch Thứ 7", "json", [], category="Lịch trực"),
        ConfigField("roster_leave", "Nghỉ phép khai báo", "json", {}, category="Lịch trực"),
        ConfigField("roster_done", "Lịch đã chốt", "json", {}, category="Lịch trực"),
        ConfigField("roster_holiday", "Kế hoạch trực lễ", "json", {}, category="Lịch trực lễ"),
        ConfigField("roster_holiday_stats", "Thống kê các đợt lễ", "json", {}, category="Lịch trực lễ"),
        ConfigField("roster_holiday_queues", "Hàng đợi dự phòng ngày lễ", "json", [], category="Lịch trực lễ"),
        ConfigField("roster_holiday_stats_auto", "Tự lấy số liệu sau lễ", "bool", False, category="Lịch trực lễ"),
        ConfigField("roster_sat_calls", "Số cuộc gọi Thứ 7 đã đếm (MySQL)", "json", {}, category="Đề xuất số người"),
    ),
    config_ui="roster",
    # Chỉ các khóa do LƯỢT CHẠY ghi (cache số cuộc Thứ 7, số liệu đợt lễ) – không có cấu hình NV / ca (sửa trên web)
    persist_keys=("roster_sat_calls", "roster_holiday_stats"),
)
