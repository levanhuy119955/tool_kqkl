"""Web adapter – Gán thư chưa xác định (task_gan_thu.py). Thiết kế: THIET_KE_GAN_THU_CHUA_XAC_DINH.md

Mỗi lượt: đăng nhập CCS (tài khoản ở tab Cấu hình, trống = người chạy) -> Thư Chưa xác định (W126, Thư thường) -> duyệt
mọi trang, thư chưa xét ở lượt trước: rác -> bỏ qua; còn lại tìm hồ sơ KH + gán ('Gán thư & Chuyển' -> W126 cho Mail AI).
Hẹn giờ: lượt chính lúc giờ bắt đầu + planner thêm mốc mỗi N phút tới giờ kết thúc (tab Cấu hình).
"""

import datetime

from web.tasks import VALA_RECIPIENTS_HELP, ConfigField, Param, RunResult, ScheduleSpec, TaskSpec

TASK_ID = "gan_thu_chua_xac_dinh"
MODE_DRY = "Chạy thử (chỉ ghi log, không bấm)"
MODE_REAL = "Chạy thật"
MODES = (MODE_DRY, MODE_REAL)
RESULT_LABEL = {"assigned": "Đã gán", "created": "Tạo HS mới + gán", "dry": "Chạy thử (sẽ làm)", "spam": "Thư rác – bỏ qua",
                "no_info": "Không tìm được", "ambiguous": "Không phân định được",
                "low_score": "Điểm thấp – để NV xử lý tay", "error": "LỖI"}
MAX_ATTEMPTS = 3            # thư lỗi: thử lại ở các lượt sau tối đa 3 lần


def _lines(value) -> list:
    return [x.strip() for x in str(value or "").replace(";", "\n").replace(",", "\n").splitlines() if x.strip()]


def _group_cfg(group_id) -> dict:
    from web import config_store
    try:
        return config_store.get_effective_config(None, group_id, TASK_ID)["config"]
    except Exception:
        return {}


DEFAULT_END = "17:30"


def _window(group_id) -> dict:
    """ngày / giờ bắt đầu / giờ kết thúc lấy ở tab Hẹn giờ (1 chỗ duy nhất); chưa lưu lịch -> mặc định"""
    from web import scheduler as sch

    try:
        s = sch.get_schedule(TASK_ID, group_id) or {}
    except Exception:
        s = {}
    return {"days": s.get("days") or [0, 1, 2, 3, 4], "start": s.get("run_time") or "08:00",
            "end": s.get("stop_time") or DEFAULT_END, "skip_holidays": s.get("skip_holidays", True)}


def planner(group_id, today: datetime.date) -> list:
    """Lượt lặp mỗi N phút (tab Cấu hình) sau lượt chính lúc 'Giờ chạy' tới 'Giờ kết thúc' (tab Hẹn giờ), chỉ các ngày
    tick ở tab Hẹn giờ. Chỉ trả mốc tương lai + mốc vừa qua gần nhất -> server tắt một lúc rồi bật lại không chạy dồn"""
    from web import scheduler as sch

    win = _window(group_id)
    if today.weekday() not in win["days"]:
        return []
    if win["skip_holidays"]:
        try:
            if sch.is_holiday(group_id, today):
                return []
        except Exception:
            pass
    cfg = _group_cfg(group_id)
    try:
        raw = cfg.get("gtx_every_minutes")
        every = 15 if raw in (None, "") else int(raw)
        start = datetime.datetime.strptime(str(win["start"]), "%H:%M")
        end = datetime.datetime.strptime(str(win["end"]), "%H:%M")
    except ValueError:
        return []
    if every <= 0:
        return []
    now = datetime.datetime.now()
    times, t = [], start + datetime.timedelta(minutes=every)
    while t <= end:
        times.append(t.strftime("%H:%M"))
        t += datetime.timedelta(minutes=every)
    if today == now.date():
        past = [x for x in times if x <= now.strftime("%H:%M")]
        times = past[-1:] + [x for x in times if x > now.strftime("%H:%M")]
    return [{"id": f"gtx:{today.isoformat()}:{x}", "time": x, "label": f"lượt {x}", "params": {}} for x in times]


# Điểm chấm hồ sơ: (khóa trong task_gan_thu.SCORE_DEFAULTS, ô cấu hình, tên, chú thích)
SCORE_FIELDS = (
    ("name_full", "gtx_pt_name_full", "Họ tên hồ sơ TRÙNG họ tên người gửi",
     "Trùng đủ các chữ, không kể thứ tự / dấu (vd 'hương dương thị' = 'Dương Thị Hương'). Tên người gửi lấy ở chữ ký thư, "
     "không có thì lấy tên hiển thị 'Gửi từ'."),
    ("name_part", "gtx_pt_name_part", "Họ tên GẦN GIỐNG người gửi", "Tên này chứa tên kia (vd 'Mai' – 'Nguyễn Mai')."),
    ("open_icd", "gtx_pt_open_icd", "Hồ sơ có ICD đang mở",
     "Cộng 1 lần dù mở nhiều ICD. Lưu ý: hồ sơ đầu mối (dịch vụ kế toán, rất nhiều ICD) hay có ICD mở – để điểm này "
     "quá cao dễ gán nhầm vào hồ sơ đầu mối."),
    ("product", "gtx_pt_product", "Hồ sơ có sản phẩm thư nhắc tới", "Vd thư nói về chữ ký số và hồ sơ có Bkav CA."),
    ("product_icd", "gtx_pt_product_icd", "ICD gần đây nói về sản phẩm thư nhắc tới",
     "Chỉ tính khi hồ sơ không có sẵn sản phẩm đó (5 ICD gần nhất)."),
    ("number", "gtx_pt_number", "Hồ sơ có MST / SĐT trong thư (mỗi số)", "Tính tối đa 2 số."),
    ("email", "gtx_pt_email", "Hồ sơ có email trong thư", ""),
    ("content", "gtx_pt_content", "Nội dung giống ICD / NKXL gần đây (tối đa)",
     "Nhân với tỷ lệ từ khóa trùng: vd tối đa 20, trùng 50% -> +10."),
)


def _weights(cfg) -> dict:
    out = {}
    for key, field, _, _ in SCORE_FIELDS:
        raw = cfg.get(field)
        try:
            out[key] = g_default(key) if raw in (None, "") else max(0, int(raw))
        except (TypeError, ValueError):
            out[key] = g_default(key)
    return out


def g_default(key) -> int:
    import task_gan_thu as g

    return g.SCORE_DEFAULTS[key]


def _run_alive(run_id) -> bool:
    """lượt còn đang chạy / tạm dừng / chờ thật không (theo CSDL); lượt đã xong, bị dừng, bị xóa -> False"""
    from web.runner.manager import run_manager

    run = run_manager.get_run(int(run_id))
    return bool(run) and run.get("status") in ("queued", "running", "paused", "stopping", "waiting_input")


def _account(ctx):
    from app_config import load_secret

    acc = str(ctx.cfg.get("gtx_ccs_user") or "").strip()
    pwd = load_secret("gtx_ccs_password") if acc else ""
    if acc and pwd:
        return acc, pwd, f"{acc} (tài khoản xử lý thư ở tab Cấu hình)"
    if acc and not pwd:
        ctx.log(f"[!] Tab Cấu hình có tài khoản {acc} nhưng CHƯA lưu mật khẩu -> dùng tài khoản người chạy.")
    return ctx.user_acc, ctx.user_pwd, f"{ctx.user_acc} (người chạy)"


def _done(prev, dry_assign) -> bool:
    """thư đã xét ở lượt trước có bỏ qua không: lỗi -> thử lại tới MAX_ATTEMPTS lần; "chạy thử" / chưa nhắn NV -> xét lại khi đã chuyển
    sang Chạy thật (để không sót thư); còn lại (rác, đã gán, đã nhắn NV xử lý tay) -> bỏ qua"""
    if prev.get("result") == "error":
        return prev.get("attempts", 1) >= MAX_ATTEMPTS
    if prev.get("result") == "dry":
        return dry_assign
    if prev.get("result") in ("no_info", "ambiguous", "low_score") and not prev.get("notified"):
        return dry_assign           # chạy thử chưa nhắn NV -> chạy thật xét lại rồi nhắn
    return True


def _run(ctx):
    import task_gan_thu as g
    import task_xep_lich as xl
    from playwright.sync_api import sync_playwright
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    force_dry = bool(ctx.params.get("dry_run"))
    dry_assign = force_dry or ctx.cfg.get("gtx_mode_assign", MODE_DRY) != MODE_REAL
    dry_create = force_dry or ctx.cfg.get("gtx_mode_create", MODE_DRY) != MODE_REAL
    recheck = bool(ctx.params.get("recheck"))
    busy = g.acquire_lock(ctx.run_id, _run_alive)
    if busy:
        ctx.log(f"Bỏ qua lượt này: {busy}.")
        return RunResult(summary=f"Bỏ qua – {busy}.", discard=True)
    try:
        min_score = int(ctx.cfg.get("gtx_min_score") if ctx.cfg.get("gtx_min_score") not in (None, "") else 40)
    except ValueError:
        min_score = 40
    weights = _weights(ctx.cfg)
    cfg = {"min_score": min_score, "weights": weights, "ignore_numbers": _lines(ctx.cfg.get("gtx_ignore_numbers")),
           "ignore_domains": tuple(_lines(ctx.cfg.get("gtx_ignore_domains") or "bkav.com"))}
    acc, pwd, acc_label = _account(ctx)
    ctx.log("===== GÁN THƯ CHƯA XÁC ĐỊNH =====")
    ctx.log(f"Tài khoản CCS: {acc_label} · Gán thư: {'CHẠY THỬ' if dry_assign else 'CHẠY THẬT'} · "
            f"Tạo hồ sơ mới: {'CHẠY THỬ' if dry_create else 'CHẠY THẬT'}"
            + (" (ô 'Chạy thử lượt này' đang tick)" if force_dry else "")
            + (" · xét lại cả thư đã xét ở lượt trước" if recheck else ""))
    ctx.log("Điểm chấm hồ sơ: " + " · ".join(f"{label} +{weights[key]}" for key, _, label, _ in SCORE_FIELDS))
    ctx.log(f"Ngưỡng điểm tối thiểu khi ra nhiều hồ sơ: {min_score} (thấp hơn -> không gán, nhắn NV xử lý tay)")
    raw_senders = ctx.cfg.get("gtx_ignore_senders")
    ignore_senders = _lines("Bkav Corporation" if raw_senders is None else raw_senders)
    ctx.log(f"Bỏ qua số của Bkav: {', '.join(cfg['ignore_numbers']) or '–'} · email đuôi: {', '.join(cfg['ignore_domains'])}"
            f" · người gửi (bỏ qua cả thư): {', '.join(ignore_senders) or '–'}")
    state = g.load_state()
    mails_state = state.setdefault("mails", {})
    rows_state = state.setdefault("rows", {})
    results, skipped_seen = [], 0
    now_iso = lambda: datetime.datetime.now().isoformat(timespec="seconds")      # noqa: E731
    sess = {}
    notifier = None if dry_assign else _Notifier(ctx, mails_state)     # chạy thật: thư cần xử lý tay -> nhắn NV NGAY

    def login(p):
        try:
            # tài khoản xử lý thư có thể không có menu 'Phân công làm việc' -> nhận ra đã vào CCS bằng menu của task này
            return xl.open_ccs_session(p, acc, pwd, ctx.log, ctx.stop_event, menu_name="Thư Chưa xác định")
        except (InterruptedError, KeyboardInterrupt):
            raise
        except Exception as exc:
            if acc == ctx.user_acc or str(exc).startswith("Không truy cập được CCS"):
                raise       # CCS sập / mạng (ccs_common.open_ccs) – không phải lỗi tài khoản, giữ nguyên câu báo
            # không để chữ 'sai mật khẩu' của tài khoản xử lý thư làm web tưởng mật khẩu NGƯỜI CHẠY sai
            raise RuntimeError(f"Không đăng nhập được CCS bằng tài khoản xử lý thư {acc} – kiểm tra lại tài khoản / "
                               f"MK ở tab Cấu hình ({str(exc).splitlines()[0][:80].replace('mật khẩu', 'MK')})") from None

    def start(p):
        sess["browser"], page = login(p)
        sess["ccs"] = g.Ccs(page, ctx.log, ctx.stop_event, ctx.pause_event)
        return sess["ccs"].open_list()

    def recover(p, pg):
        """sau lỗi / timeout: đóng tab phụ, mở lại danh sách đúng trang; không được thì đăng nhập lại từ đầu"""
        ccs = sess["ccs"]
        try:
            for extra in ccs.ctx.pages[1:]:
                extra.close()
            ccs.open_list()
            ccs.goto_page(pg)
            ctx.log("   ↻ Đã mở lại danh sách thư.")
            return
        except (InterruptedError, KeyboardInterrupt):
            raise
        except Exception as exc:
            ctx.log(f"   ↻ Mở lại danh sách không được ({str(exc).splitlines()[0][:120]}) -> đăng nhập CCS lại từ đầu.")
        try:
            sess["browser"].close()
        except Exception:
            pass
        start(p)
        sess["ccs"].goto_page(pg)

    def handle(row, title, key):
        """1 thư -> (kết quả hoặc None nếu đã xét ở lượt trước, mail). Lỗi trình duyệt -> raise để thử lại"""
        nonlocal skipped_seen
        ccs = sess["ccs"]
        # thư gán xong rời danh sách -> các dòng sau DỒN LÊN (mã dòng grdMail_ctl00__N đổi) -> tìm lại đúng dòng của thư
        # này theo Tiêu đề + Người gửi + Ngày nhận trên danh sách HIỆN TẠI rồi mới bấm
        cur = next((r for r in ccs.page_rows() if "|".join((r["cells"] + ["", "", "", ""])[1:4]) == key), None)
        if cur is None:
            ctx.log("   Thư không còn ở trang này (NV vừa xử lý / danh sách dồn sang trang khác) -> bỏ qua, lượt sau xét.")
            return None, None
        mail = ccs.read_mail(cur["id"], title)
        mid = mail["mail_id"]
        rows_state[key] = mid
        prev = mails_state.get(mid, {})
        if prev and not recheck and _done(prev, dry_assign):
            skipped_seen += 1
            ctx.log(f"   Đã xét ở lượt #{prev.get('run')} ({RESULT_LABEL.get(prev.get('result'), '')}) -> bỏ qua.")
            return None, mail
        ctx.log(f"   Mã thư {mid} · Gửi từ: {mail.get('sender_name')} · Hòm thư: {mail.get('mailbox')}")
        who = g.plain(f"{mail.get('sender_name', '')} {mail.get('mailbox', '')}")
        hit = next((s for s in ignore_senders if g.plain(s) and g.plain(s) in who), "")
        if hit:
            why = f"người gửi '{hit}' nằm trong cấu hình 'Người gửi bỏ qua'"
            ctx.log(f"   => BỎ QUA ({why}) -> không làm gì.")
            return {"result": "spam", "note": why}, mail
        spam, why = g.spam_check(mail.get("subject", ""), mail.get("body", ""), mail.get("sender_name", ""),
                                 mail.get("mailbox", ""))
        if spam:
            ctx.log(f"   => THƯ RÁC ({why}) -> bỏ qua, không làm gì (NV tự xóa).")
            return {"result": "spam", "note": why}, mail
        ctx.log(f"   Không phải thư rác ({why}) -> xử lý.")
        return g.process_mail(ccs, mail, cfg, dry_assign, dry_create, ctx.log), mail

    try:
        with sync_playwright() as p:
            try:
                ctx.log("Bước 1 – Mở danh sách Thư Chưa xác định:")
                total, pages = start(p)
                n = 0
                if not recheck:
                    ctx.log("   (Thư đã xét ở lượt trước được bỏ qua, ghi gộp 1 dòng; muốn xét lại hết: tick 'Làm lại cả thư đã "
                            "làm ở các lượt trước' khi bấm Chạy)")
                skipped_now = []

                def flush_skipped():
                    """ghi gộp các thư vừa bỏ qua vì đã xét ở lượt trước: số thứ tự + kết quả + lượt"""
                    if not skipped_now:
                        return
                    kinds = {}
                    for _, prev_ in skipped_now:
                        lab = f"{RESULT_LABEL.get(prev_.get('result'), prev_.get('result'))} (lượt #{prev_.get('run')})"
                        kinds[lab] = kinds.get(lab, 0) + 1
                    nums = [x for x, _ in skipped_now]
                    span = f"{nums[0]}" if len(nums) == 1 else f"{nums[0]}–{nums[-1]}"
                    ctx.log(f"\n·· Thư {span}/{total}: bỏ qua {len(nums)} thư đã xét ở lượt trước – "
                            + "; ".join(f"{k}: {v}" for k, v in kinds.items()))
                    skipped_now.clear()

                def one(row, pg):
                    """xét 1 dòng thư -> kết quả (None nếu bỏ qua)"""
                    nonlocal n, skipped_seen, total
                    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
                    g.touch_lock(ctx.run_id)
                    n += 1
                    title, sender, recv = (row["cells"] + ["", "", "", ""])[1:4]
                    key = f"{title}|{sender}|{recv}"
                    # thư lỗi trước khi đọc được mã thư được lưu theo khóa '?<dòng>' (xem dưới) -> phải tra cả khóa đó,
                    # không thì thư lỗi bị thử lại mãi mỗi lượt (log 23/11: "lỗi lần 156/3")
                    seen = mails_state.get(rows_state.get(key) or f"?{key}", {})
                    if seen and not recheck and _done(seen, dry_assign):
                        skipped_seen += 1
                        skipped_now.append((n, seen))
                        return None
                    flush_skipped()
                    total = max(total, n)           # thư mới đến giữa lượt (log 201: "Thư 29/28")
                    ctx.log(f"\n── Thư {n}/{total} (trang {pg}): \"{title[:90]}\" · từ {sender} · nhận {recv}")
                    res = mail = None
                    for attempt in (1, 2):          # lỗi trình duyệt / timeout / CCS treo -> mở lại rồi thử thêm 1 lần
                        try:
                            res, mail = handle(row, title, key)
                            break
                        except (InterruptedError, KeyboardInterrupt):
                            raise
                        except Exception as exc:
                            err = g.friendly_error(exc)
                            if attempt == 2:
                                res = {"result": "error", "note": err}
                                break
                            ctx.log(f"   [!] Lỗi: {err} -> mở lại CCS, thử lại thư này 1 lần nữa.")
                            recover(p, pg)
                    if res is None:
                        return None
                    if mail is None:
                        mail = {"mail_id": rows_state.get(key) or f"?{key}", "subject": title}
                    mid = mail["mail_id"]
                    prev = mails_state.get(mid, {})
                    ctx.log(f"   => {RESULT_LABEL[res['result']]}" + (f": {res.get('target')}" if res.get("target") else "")
                            + (f" ({res.get('note')})" if res.get("note") else ""))
                    attempts = prev.get("attempts", 0) + 1 if prev.get("result") == "error" else 1
                    if res["result"] == "error":
                        ctx.log(f"   (lỗi lần {attempts}/{MAX_ATTEMPTS} – "
                                + ("lượt sau thử lại)" if attempts < MAX_ATTEMPTS else "hết lượt thử -> để NV xử lý tay)"))
                    mails_state[mid] = {"at": now_iso(), "run": ctx.run_id, "result": res["result"],
                                        "subject": (mail.get("subject") or title)[:150], "sender": sender, "recv": recv,
                                        "attempts": attempts, "note": (res.get("note") or "")[:300],
                                        "notified": prev.get("notified") if prev.get("result") == res["result"] else None}
                    g.save_state(state)
                    rec = {"subject": mail.get("subject", "") or title, "mail_id": mid, "sender": sender, "recv": recv,
                           "mailbox": mail.get("mailbox", ""), "attempts": attempts, **res}
                    if notifier and _manual(rec) and not mails_state[mid].get("notified"):
                        notifier.send(rec)
                    g.append_journal({"at": now_iso(), "run": ctx.run_id, "mail_id": mid, "dry": dry_assign,
                                      "subject": (mail.get("subject") or title)[:200], "sender": sender, "recv": recv,
                                      "mailbox": mail.get("mailbox", ""), "result": res["result"],
                                      "target": res.get("target", ""), "note": (res.get("note") or "")[:400],
                                      "attempts": attempts})
                    results.append(dict(rec))
                    return res

                # thư gán xong RỜI mục -> thư trang sau dồn lên trang đã quét -> quét lại (tối đa 3 vòng), chỉ xét thư chưa xét
                handled = set()                 # thư đã xét trong lượt này: Tiêu đề|Người gửi|Ngày nhận
                for sweep in range(1, 4):
                    if sweep > 1:
                        sess["ccs"].goto_page(1)
                        left, pages = sess["ccs"].page_info()
                        ctx.log(f"\n·· Quét lại danh sách (thư đã gán rời mục, thư trang sau dồn lên): còn {left} thư / "
                                f"{pages} trang – chỉ xét thư chưa xét trong lượt này.")
                    multi = pages > 1
                    moved = fresh = 0
                    pg = 0
                    while pg < pages:
                        pg += 1
                        # thư gán xong rời mục -> danh sách co lại, có thể không còn trang này -> dừng vòng quét
                        if pg > 1 and moved:
                            pages = sess["ccs"].page_info()[1]
                        if pg > pages or not sess["ccs"].goto_page(pg):
                            break
                        for row in sess["ccs"].page_rows():
                            key = "|".join((row["cells"] + ["", "", "", ""])[1:4])
                            if key in handled:
                                continue
                            handled.add(key)
                            fresh += 1
                            res = one(row, pg)
                            if res and res["result"] in ("assigned", "created"):
                                moved += 1
                    flush_skipped()
                    # 1 trang: lần quét đầu đã thấy hết thư; không thư nào rời mục / không còn thư mới -> xong
                    if not (multi and moved and fresh):
                        break
            finally:
                try:
                    sess["browser"].close()
                except Exception:
                    pass
    finally:
        if notifier:
            notifier.close()                    # chờ gửi nốt các tin đang xếp hàng
        g.save_state(state)
        g.release_lock(ctx.run_id)
    # ---- tổng kết
    count = {k: sum(1 for r in results if r["result"] == k) for k in RESULT_LABEL}
    parts = [f"{RESULT_LABEL[k]}: {v}" for k, v in count.items() if v]
    if skipped_seen:
        parts.append(f"đã xét ở lượt trước: {skipped_seen}")
    summary = " · ".join(parts) or "Mục Thư Chưa xác định trống – không có thư nào (NV đã xử lý hết)."
    ctx.log("\n===== TỔNG KẾT: " + summary)
    manual = [r for r in results if _manual(r) and not mails_state.get(r["mail_id"], {}).get("notified")]
    _notify_manual(ctx, manual, dry_assign, mails_state, state)
    problems = [r for r in results if r["result"] in ("error", "no_info", "ambiguous", "low_score")]
    # không có thư MỚI nào (chỉ bỏ qua thư đã xét / mục trống) -> lượt hẹn giờ này tự xóa khỏi danh sách lượt
    return RunResult(summary=summary, problems=len(problems), discard=not results)


def _manual(r) -> bool:
    """thư phải để NV xử lý tay: không tìm được / không phân định / điểm thấp / lỗi hết lượt thử"""
    if r["result"] == "error":
        return r.get("attempts", 1) >= MAX_ATTEMPTS
    return r["result"] in ("no_info", "ambiguous", "low_score")


def _manual_text(manual) -> str:
    """tin Vala ngắn cho NV: mỗi thư Tiêu đề / Người gửi / Hòm thư"""
    return "\n\n".join("Thư chưa xác định cần xử lý tay:\n"
                       f"Tiêu đề: {(r.get('subject') or '(không có tiêu đề)')[:150]}\n"
                       f"Người gửi: {r.get('sender') or '–'}\n"
                       f"Hòm thư: {r.get('mailbox') or '–'}" for r in manual)


class _Notifier:
    """Nhắn Vala cho NV xử lý tay NGAY khi gặp thư (không đợi cuối lượt). Gửi ở luồng riêng vì Vala mở trình duyệt riêng –
    không mở lồng trong phiên CCS đang chạy được; phần xử lý thư trên CCS vẫn chạy tiếp trong lúc gửi"""

    def __init__(self, ctx, mails_state):
        import queue
        import threading

        self.ctx, self.mails_state = ctx, mails_state
        self.q = queue.Queue()
        self.to = str(ctx.cfg.get("gtx_manual_recipients") or "").strip() or ctx.user_acc
        self.thread = threading.Thread(target=self._loop, name="gtx-vala", daemon=True)
        self.started = False

    def send(self, r):
        if not self.started:
            self.thread.start()
            self.started = True
        self.ctx.log(f"   ✉ Xếp hàng nhắn Vala cho NV xử lý tay ({self.to}) – gửi ngay ở nền, tool làm tiếp thư sau.")
        self.q.put(r)

    def _loop(self):
        from task_bao_cao_ngay import send_via_vala

        while True:
            r = self.q.get()
            if r is None:
                return
            subj = r["subject"][:60]
            try:
                send_via_vala(_manual_text([r]), self.ctx.user_acc, self.ctx.user_pwd, self.to, lambda m: None,
                              self.ctx.stop_event, self.ctx.pause_event)
            except Exception as exc:                              # gồm cả bị Dừng giữa lúc gửi
                self.ctx.log(f"   [!] Chưa nhắn được NV về thư \"{subj}\": {str(exc).splitlines()[0][:150]} – cuối lượt "
                             "/ lượt sau nhắn lại.")
                continue
            if r["mail_id"] in self.mails_state:
                self.mails_state[r["mail_id"]]["notified"] = datetime.datetime.now().isoformat(timespec="seconds")
            self.ctx.log(f"   ✉ Đã nhắn Vala cho {self.to}: thư \"{subj}\" cần xử lý tay.")

    def close(self):
        if self.started:
            self.q.put(None)
            self.thread.join(timeout=900)


def _notify_manual(ctx, manual, dry, mails_state, state):
    """Thư chưa xác định không chuyển cho NV trên CCS được -> nhắn Vala tiêu đề thư cho NV xử lý tay (mỗi thư 1 lần)"""
    import task_gan_thu as g

    if not manual:
        return
    ctx.log(f"\nThư cần NV xử lý tay: {len(manual)}")
    for r in manual:
        ctx.log(f"   • \"{r['subject'][:90]}\" · từ {r.get('sender', '')} · nhận {r.get('recv', '')} – {r.get('note', '')[:150]}")
    if dry:
        ctx.log("   CHẠY THỬ -> chưa nhắn NV (chạy thật mới nhắn).")
        return
    to = str(ctx.cfg.get("gtx_manual_recipients") or "").strip() or ctx.user_acc
    ctx.log(f"Nhắn Vala cho NV xử lý tay (các thư chưa nhắn được trong lượt): {to}")
    try:
        from task_bao_cao_ngay import send_via_vala
        send_via_vala(_manual_text(manual), ctx.user_acc, ctx.user_pwd, to, ctx.log, ctx.stop_event, ctx.pause_event)
    except (InterruptedError, KeyboardInterrupt):
        raise
    except Exception as exc:
        ctx.log(f"[!] Chưa nhắn được NV xử lý tay: {str(exc).splitlines()[0][:200]} – lượt sau nhắn lại.")
        return
    for r in manual:
        if r["mail_id"] in mails_state:
            mails_state[r["mail_id"]]["notified"] = datetime.datetime.now().isoformat(timespec="seconds")
    g.save_state(state)


TASK = TaskSpec(
    id=TASK_ID,
    name="Gán thư chưa xác định",
    menu="CCS",
    kind="report",
    single_run=True,                    # cùng quét 1 mục Thư Chưa xác định -> mỗi nhóm 1 lượt (khóa riêng vẫn chặn khác nhóm)
    services=("ccs", "vala"),           # vala: nhắn NV xử lý tay
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("dry_run", "Chạy thử lượt này (không bấm Gán / Tạo HSKH)", "bool", False,
              "Tick: lượt này chỉ ghi log 'sẽ gán vào …' dù tab Cấu hình đang để Chạy thật.", required=False),
        Param("recheck", "Làm lại cả thư đã làm ở các lượt trước", "bool", False,
              "Bình thường tool NHỚ thư đã làm (mã thư) để lượt sau không làm lại: thư rác, thư đã gán, thư đã nhắn NV xử "
              "lý tay -> bỏ qua. (Tự làm lại: thư lỗi – tới 3 lượt; thư chạy thử – khi chuyển Chạy thật.) "
              "Tick ô này = quên hết, xét lại MỌI thư đang có trong Thư Chưa xác định – dùng khi vừa sửa cấu hình (ngưỡng "
              "điểm, số Bkav bỏ qua...) và muốn chạy thử lại để xem kết quả mới. Không ảnh hưởng thư đã gán (đã rời mục này).",
              required=False),
    ),
    run=_run,
    description="Thư Chưa xác định (W126): bỏ qua thư rác, tìm hồ sơ KH theo MST / SĐT / email trong thư (nhiều hồ sơ -> chấm "
                "điểm theo ICD đang mở, sản phẩm, tên, ICD gần nhất; không ra -> tạo hồ sơ mới bằng email) rồi 'Gán thư & "
                "Chuyển' sang W126 cho tool Mail AI.",
    config_schema=(
        ConfigField("gtx_mode_assign", "Gán thư", "select", MODE_DRY,
                    "Chạy thử: tìm + chấm điểm đầy đủ, ghi log 'sẽ gán vào …', KHÔNG bấm 'Gán thư & Chuyển'. "
                    "Nên chạy thử vài ngày, xem log đúng rồi mới chuyển Chạy thật.", options=MODES, category="Chế độ chạy"),
        ConfigField("gtx_mode_create", "Tạo hồ sơ mới (khi không tìm ra hồ sơ nào)", "select", MODE_DRY,
                    "Tách riêng vì tạo hồ sơ khó hoàn tác hơn gán. Chạy thử: chỉ ghi log 'sẽ tạo hồ sơ (email, tên)'.",
                    options=MODES, category="Chế độ chạy"),
        ConfigField("gtx_ccs_user", "Tài khoản CCS dùng để gán thư", "text", "",
                    "Acc đăng nhập CCS để đọc thư, tìm hồ sơ, gán (KHÔNG liên quan Vala). Để trống = tài khoản người chạy "
                    "(lịch hẹn giờ: người tạo lịch).",
                    category="Tài khoản CCS"),
        ConfigField("gtx_ccs_password", "Mật khẩu tài khoản CCS dùng để gán thư", "secret", "",
                    "Chỉ cần khi điền tài khoản ở trên. Mật khẩu lưu mã hóa, không bao giờ gửi lại trình duyệt.",
                    category="Tài khoản CCS"),
        ConfigField("gtx_ignore_numbers", "Số của Bkav (bỏ qua khi bóc MST / SĐT)", "text", "",
                    "MST / SĐT / hotline của Bkav hay nằm trong chữ ký TT CSKH ở phần trích dẫn thư – không dùng để tra "
                    "hồ sơ KH. Nhiều số cách nhau dấu ; hoặc xuống dòng.", category="Bóc thông tin"),
        ConfigField("gtx_ignore_domains", "Đuôi email bỏ qua", "text", "bkav.com",
                    "Email nội bộ / hệ thống không phải của KH (vd bkav.com) – không dùng để tra hồ sơ, thư vẫn được xử lý. "
                    "Nhiều đuôi cách nhau dấu ;", category="Bóc thông tin"),
        ConfigField("gtx_ignore_senders", "Người gửi bỏ qua (cả thư)", "text", "Bkav Corporation",
                    "Thư có tên người gửi ('Gửi từ') hoặc hòm thư chứa một trong các tên này -> BỎ QUA CẢ THƯ, không tìm / "
                    "gán (vd thư hệ thống 'Bkav Corporation'). Không phân biệt hoa thường, có dấu hay không. Nhiều tên "
                    "cách nhau dấu ; hoặc xuống dòng.", category="Bóc thông tin"),
        ConfigField("gtx_every_minutes", "Quét lại sau mỗi (phút)", "number", 15,
                    "Bao lâu tool vào mục Thư Chưa xác định quét lại 1 lần để xử lý thư MỚI đến (thư đã xử lý ở lần trước "
                    "thì không làm lại). Ví dụ nhập 15, tab Hẹn giờ đặt Giờ chạy 08:00 – Giờ kết thúc 17:30 -> tool tự chạy "
                    "lúc 08:00, 08:15, 08:30 … 17:30. Nếu tới 08:15 mà lần 08:00 vẫn chưa làm xong (nhiều thư) thì không "
                    "mở thêm lần 08:15 chồng lên, đợi tới lần 08:30. Nhập 0 = mỗi ngày chỉ chạy 1 lần lúc Giờ chạy.",
                    category="Lịch chạy"),
        ConfigField("gtx_min_score", "Ngưỡng điểm tối thiểu (khi ra nhiều hồ sơ)", "number", 40,
                    "Ra nhiều hồ sơ: tool cộng điểm từng hồ sơ theo các ô bên dưới, chọn hồ sơ điểm CAO NHẤT (ngang điểm -> "
                    "hồ sơ có ICD gần nhất). Hồ sơ cao nhất vẫn thấp hơn ngưỡng này -> KHÔNG gán, nhắn NV xử lý tay. "
                    "0 = luôn gán hồ sơ cao điểm nhất. Ra đúng 1 hồ sơ thì không chấm, gán luôn.",
                    category="Chấm điểm hồ sơ"),
        *[ConfigField(field, f"Điểm: {label}", "number", g_default(key),
                      (help_ + " " if help_ else "") + "Nhập 0 = không tính tiêu chí này.", category="Chấm điểm hồ sơ")
          for key, field, label, help_ in SCORE_FIELDS],
        ConfigField("gtx_manual_recipients", "Người nhận DANH SÁCH THƯ CẦN XỬ LÝ TAY (NV)", "text", "",
                    "NV nhận tin Vala liệt kê thư tool KHÔNG gán được (không tìm ra hồ sơ, điểm thấp, lỗi sau 3 lượt thử): "
                    "tiêu đề, người gửi, ngày nhận, lý do -> vào CCS gán tay (Thư chưa xác định không chuyển cho NV trên CCS "
                    "được nên phải nhắn Vala). Mỗi thư nhắn 1 lần; chạy thử không nhắn. Tin gửi từ acc Vala của người chạy; "
                    "trống = gửi cho chính người chạy. Kết quả từng lượt xem ở tab 📊 Tổng kết (không gửi Vala). "
                    + VALA_RECIPIENTS_HELP, category="Nhắn NV xử lý tay"),
    ),
    schedule=ScheduleSpec(
        default_days=(0, 1, 2, 3, 4), default_time="08:00", default_stop_time=DEFAULT_END,
        end_time_help="Lần quét cuối trong ngày. Từ 'Giờ chạy' tới giờ này, cứ N phút tool quét lại mục Thư Chưa xác "
                      "định 1 lần (N = 'Quét lại sau mỗi (phút)' ở tab Cấu hình, vd 15). Để trống = 17:30.",
        fixed_params={"dry_run": False, "recheck": False},
        retry_count=0, planner=planner, skip_if_running=True,
        fixed_labels={"dry_run": "theo ô Chạy thử / Chạy thật ở tab Cấu hình", "recheck": None},
        note="Các ngày tick: quét lần đầu lúc 'Giờ chạy', sau đó cứ N phút quét lại 1 lần (tab Cấu hình → 'Quét lại "
             "sau mỗi (phút)') tới 'Giờ kết thúc'. Lần trước chưa xong thì không mở lần mới chồng lên, đợi lần kế tiếp.",
    ),
)
