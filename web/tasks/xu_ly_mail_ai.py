"""Web adapter – Xử lý mail tự động (AI phân loại mail hàng đợi Work 126). Thiết kế: THIET_KE_XU_LY_MAIL_AI.md

Lõi chép từ tool desktop Desktop\\Mail AI (gói mail_ai/, giữ nguyên quy tắc nghiệp vụ); bản web độc lập với desktop:
cấu hình ở tab Cấu hình, tài khoản CCS riêng của task, API key trả phí của web, dữ liệu ở thư mục nhóm.
Chạy LIÊN TỤC: đăng nhập CCS 1 lần, cứ N phút quét hàng đợi 1 vòng, tới khi bấm Dừng / tới giờ tắt ở tab Hẹn giờ.
"""

import contextlib
import datetime
import json
import os
import re
import sys
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, ScheduleSpec, TaskSpec

TASK_ID = "xu_ly_mail_ai"
MODE_DRY = "Chạy thử (chỉ đọc + phân loại, ghi 'sẽ làm gì')"
LINK_OTHER_OFF, LINK_OTHER_LOG, LINK_OTHER_ON = "Tắt", "Chỉ ghi log (chạy thử)", "Bật"
MODE_REAL = "Chạy thật (đóng hồ sơ / tạo ICD / chuyển NV trên CCS)"
JOURNAL_FILE = "mail_ai_log.jsonl"
THU_MAU_FILE = "thu_mau_ccs.json"          # kết quả lượt "Lấy thư mẫu từ CCS" (tab Cấu hình đọc để duyệt)
SUBJECT_OLD = "Cũ – Mẫu tiêu đề thư Bkav (đoạn chữ trong tiêu đề)"
SUBJECT_NEW = "Mới – Thư mẫu CCS (khớp nguyên tiêu đề)"
SAMPLE_MAIL_URL = "/Managements/Mail/SampleMail.aspx?TypeSample=1&F=43"
# kết quả 1 hồ sơ (tab 📊 Tổng kết): khóa -> nhãn
KINDS = {"done": "AI xử lý xong", "nv": "Chuyển NV", "wait": "Để NV (chưa chuyển)", "error": "Lỗi",
         "dry": "Chạy thử", "skip": "Bỏ qua"}
_PKG = Path(__file__).resolve().parents[2] / "mail_ai"


def _default_json(name):
    try:
        return json.loads((_PKG / f"{name}.default.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _num(value, default, cast=float):
    try:
        return cast(value) if value not in (None, "") else default
    except (TypeError, ValueError):
        return default


class _LogWriter:
    """print() của lõi desktop -> từng dòng log web (giữ dòng trống đầu dòng '── ' để web mở khung hồ sơ)"""

    def __init__(self, log):
        self.log, self.buf = log, ""

    def write(self, text):
        self.buf += str(text)
        while "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            if line.strip():
                self.log(line.rstrip())
        return len(text)

    def flush(self):
        if self.buf.strip():
            self.log(self.buf.rstrip())
        self.buf = ""


def _handoff_target(text):
    m = re.search(r"Đã chuyển hồ sơ cho (\S+)", text or "")
    return m.group(1) if m else ""


def _handoff_reason(text):
    """'Đã chuyển hồ sơ cho X (mục chọn: '...') (AI chưa chắc: ...)' -> 'AI chưa chắc: ...'"""
    m = re.search(r"\(mục chọn: '[^']*'\) \((.*)\)\s*$", text or "", re.S) or re.search(r"\((.*)\)\s*$", text or "", re.S)
    return m.group(1) if m else (text or "")


ACTION_RE = re.compile(r"((?:chuyển sang Work|đóng hồ sơ)[^|]*?\(trạng thái [^)]+\))")


def _action(row, cat):
    """câu hành động trong tóm tắt cập nhật thư ('chuyển sang Work 59 – ... (trạng thái HTKT)'); không có -> theo nhãn"""
    m = ACTION_RE.search((row or {}).get("reasoning") or "")
    return m.group(1) if m else f"lưu trạng thái {cat or '–'}"


def outcome(rows, dry) -> tuple:
    """các dòng log (rpa_log) của 1 hồ sơ trong 1 vòng -> (loại, chữ kết quả, ghi chú). Loại: khóa của KINDS"""
    applied = [str(r.get("applied") or "") for r in rows]
    by = {a: r for a, r in zip(applied, rows)}
    req = next((r for r in rows if r.get("category")), {})
    cat = req.get("category", "")
    conf = req.get("confidence", "")
    label = f"{cat} ({conf})" if cat else ""
    linked = by.get("LINKED_ICD") or by.get("LINKED_ICD_OTHER_PROFILE") or by.get("DRY_RUN_WOULD_LINK_ICD")
    link_txt = (f" + ICD liên kết cho {linked.get('linked_to_handler')}"
                + (f" ({linked.get('reasoning', '')[:80]})" if linked.get("applied") == "LINKED_ICD_OTHER_PROFILE" else "")
                if linked else "")
    # ICD liên kết bản 2 – chế độ 'chỉ ghi log' tìm ở hồ sơ khác: ghi kèm 'sẽ làm gì' để anh đối chiếu
    trial = by.get("WOULD_LINK_OTHER_PROFILE") or by.get("WOULD_HANDOFF_MANY_OTHER_PROFILES")
    if trial:
        link_txt += (f" [thử hồ sơ khác: sẽ nối cho {trial.get('linked_to_handler')} – {trial.get('reasoning', '')[:80]}]"
                     if trial.get("applied") == "WOULD_LINK_OTHER_PROFILE"
                     else f" [thử hồ sơ khác: nhiều NV – {trial.get('reasoning', '')[:80]}, sẽ chuyển NV]")
    # đóng trùng ICD của thư khác (hồ sơ nhiều thư)
    dup_ok = [r.get("incident_id_target") for r in rows if r.get("applied") == "DONG_TRUNG_OK"]
    # không thấy ICD riêng của thư phụ = thư nằm luôn trong ICD vừa xử lý, không có gì để đóng (anh HuyLV kiểm tra 03/11)
    # -> chỉ ghi log, không bắt NV kiểm tra; nếu sau này ICD đó hiện ra, lượt hồ sơ kẹt tự đóng trùng
    dup_bad = [r for r in rows if r.get("applied") in ("DONG_TRUNG_LOI", "DONG_TRUNG_BO_QUA")]
    link_txt += (f" + đóng trùng ICD {', '.join(dup_ok)}" if dup_ok else "") + (
        f" (đóng trùng chưa xong: {dup_bad[0].get('reasoning', '')[:120]})" if dup_bad else "")
    if not cat and dup_ok and not dup_bad:
        return "done", f"AI xử lý xong: đóng trùng ICD {', '.join(dup_ok)} bằng KXL (thư đã xử lý chung ở ICD khác)", label
    if not cat and dup_bad and "HANDOFF_OK" not in by:
        return "error", f"LỖI: {dup_bad[0].get('reasoning', '')[:220]}", label
    if not cat and "DONG_TRUNG_CHO" in by:
        return "skip", by["DONG_TRUNG_CHO"].get("reasoning", "")[:220], label
    if "HANDOFF_OK" in by:
        text = by["HANDOFF_OK"].get("reasoning", "")
        return "nv", f"Chuyển NV {_handoff_target(text)}: {_handoff_reason(text)}", label
    if "CAP_NHAT_THU_OK" in by or ("True" in by and not dry):
        done = f"{_action(by.get('CAP_NHAT_THU_OK'), cat)}{link_txt}"
        # việc chính xong nhưng còn phần phụ chưa chắc -> dòng "Cần kiểm tra", không tính là trơn tru
        todo = ([f"tạo / kiểm tra ICD {by['NEEDS_MANUAL_EXTRA_ICD'].get('category')} cho thư phụ"]
                if "NEEDS_MANUAL_EXTRA_ICD" in by else []) + (["đóng trùng ICD của thư phụ"] if dup_bad else [])
        if todo:
            done = done.split(" (đóng trùng chưa xong")[0]
            return "done", f"Cần NV kiểm tra: AI đã {done}; NV còn phải {', '.join(todo)}", label
        return "done", f"AI xử lý xong: {done}", label
    if dry:
        held = next((by[a] for a in ("CAN_NV_XEM_NHIEU_THU", "CAN_NV_XEM") if a in by), None)
        if held:
            return "dry", f"Chạy thử: sẽ để / chuyển NV – {(held.get('reasoning') or '')[:200]}", label
    if any(a.startswith("DRY_RUN") for a in applied):
        steps = []
        if linked:
            steps.append(f"tạo ICD liên kết cho {linked.get('linked_to_handler')}")
        if "DRY_RUN_WOULD_CREATE_ICD" in by:
            steps.append("tạo ICD phụ")
        dups = [r.get("incident_id_target") for r in rows if r.get("applied") == "DRY_RUN_WOULD_DONG_TRUNG"]
        if "DRY_RUN_WOULD_HANDOFF" in by:
            steps.append("chuyển NV – " + _handoff_reason(by["DRY_RUN_WOULD_HANDOFF"].get("reasoning", "")))
        elif cat:
            steps.append(_action(by.get("DRY_RUN_WOULD_CAP_NHAT_THU"), cat))
        if dups:
            steps.append(f"đóng trùng ICD {', '.join(dups)} bằng KXL")
        return "dry", "Chạy thử: sẽ " + ", ".join(steps or ["xử lý"]), label
    err = next((by[a] for a in ("CAP_NHAT_THU_LOI", "ERROR_SKIPPED", "HANDOFF_LOI") if a in by), None)
    if err:
        return "error", f"LỖI: {(err.get('reasoning') or '')[:220]}", label
    wait = next((by[a] for a in ("CAN_NV_XEM_NHIEU_THU", "CAN_NV_XEM", "SKIPPED_OUT_OF_GROUP", "SKIPPED_LOW_CONFIDENCE",
                                 "SKIPPED_NO_MAPPING", "NEEDS_MANUAL_EXTRA_ICD") if a in by), None)
    if wait:
        why = wait.get("reasoning") or {"SKIPPED_LOW_CONFIDENCE": "AI chưa chắc", "SKIPPED_NO_MAPPING": "nhãn chưa có mã"}.get(
            wait.get("applied"), "")
        return "wait", f"Để NV xử lý: {why[:220]}", label
    return "skip", "Bỏ qua (đã làm dở ở lượt trước / không có việc)", label


def _label_thresholds(raw) -> dict:
    """{nhãn: %} ở tab Cấu hình -> {nhãn: 0..1.01} (> 100% = nhãn luôn để NV)"""
    out = {}
    for key, value in (raw if isinstance(raw, dict) else {}).items():
        pct = _num(value, None)
        if pct is not None and str(key).strip():
            out[str(key).strip()] = min(101.0, max(0.0, pct)) / 100
    return out


def _account(ctx):
    from app_config import load_secret

    acc = str(ctx.cfg.get("mai_ccs_user") or "").strip()
    pwd = load_secret("mai_ccs_password") if acc else ""
    if not acc or not pwd:
        raise ValueError("Chưa cấu hình tài khoản CCS cho task (tab Cấu hình → 'Tài khoản CCS chạy tool' + mật khẩu). "
                         "Task này KHÔNG dùng tài khoản đăng nhập web.")
    return acc, pwd


def _prepare_data_dir(ctx) -> Path:
    """thư mục dữ liệu của nhóm cho task; ghi categories.json / link_rules.json theo tab Cấu hình"""
    from app_config import get_persistent_data_dir

    data = Path(get_persistent_data_dir())
    data.mkdir(parents=True, exist_ok=True)
    for key, name in (("mai_categories", "categories"), ("mai_link_rules", "link_rules"), ("mai_subject_rules", "subject_rules"),
                      ("mai_thu_mau", "thu_mau")):
        value = ctx.cfg.get(key)
        if isinstance(value, (dict, list)) and value:
            target = data / f"{name}.json"
            text = json.dumps(value, ensure_ascii=False, indent=2)
            if not target.exists() or target.read_text(encoding="utf-8") != text:
                target.write_text(text, encoding="utf-8")
    return data


def _run(ctx):
    from app_config import load_secret
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    # cfg của lượt chạy chỉ có mục đã LƯU -> mục chưa lưu lấy giá trị mặc định đang hiện ở tab Cấu hình
    ctx.cfg = {**{f.key: f.default for f in TASK.config_schema if f.type != "secret"}, **(ctx.cfg or {})}
    if ctx.params.get("action") == "lay_thu_mau":
        return _fetch_thu_mau(ctx)
    dry = bool(ctx.params.get("dry_run")) or ctx.cfg.get("mai_mode", MODE_DRY) != MODE_REAL
    once = bool(ctx.params.get("once"))
    only = re.sub(r"\D", "", str(ctx.params.get("only_incident") or ""))
    acc, pwd = _account(ctx)
    every = max(1.0, _num(ctx.cfg.get("mai_every_minutes"), 3.0))
    threshold = min(100.0, max(0.0, _num(ctx.cfg.get("mai_threshold"), 90.0))) / 100
    users = [u.strip() for u in re.split(r"[,;\n]+", str(ctx.cfg.get("mai_handoff_users") or "")) if u.strip()]
    data_dir = _prepare_data_dir(ctx)
    # Lõi mail_ai chốt thư mục dữ liệu (_paths.DATA_DIR) lúc import lần đầu -> phải import SAU khi đặt MAILAI_DATA_DIR.
    # Đã bị import sớm (vd lúc nạp module) thì nó đang đọc mail_ai/_data mặc định chứ không phải cấu hình của nhóm.
    early = sys.modules.get("mail_ai._paths")
    if early is not None and Path(early.DATA_DIR).resolve() != Path(data_dir).resolve():
        raise RuntimeError(f"Lõi Mail AI đã nạp với thư mục dữ liệu {early.DATA_DIR} (không phải của nhóm) – báo quản trị.")
    # Lõi desktop đọc cấu hình từ biến môi trường lúc import (mỗi lượt web là 1 tiến trình riêng -> đặt ở đây là đủ)
    os.environ.update({
        "MAILAI_DATA_DIR": str(data_dir),
        "MAILAI_SUBJECT_MODE": "new" if ctx.cfg.get("mai_subject_mode") == SUBJECT_NEW else "old",
        "RPA_DRY_RUN": "1" if dry else "0",
        "RPA_CONFIDENCE_THRESHOLD": f"{threshold:.4f}",
        "RPA_ONLY_INCIDENT": only,
        "RPA_HANDOFF_USERS": ",".join(users),
        "RPA_HANDOFF_DEPT": str(ctx.cfg.get("mai_handoff_dept") or "").strip(),
        "RPA_MAX_RETRIES": str(int(_num(ctx.cfg.get("mai_max_retries"), 2, int))),
        "RPA_CAP_NHAT_THU": "1" if ctx.cfg.get("mai_cap_nhat_thu", True) else "0",
        "RPA_CHECK_OWNER": "1" if ctx.cfg.get("mai_check_owner", True) else "0",
        "RPA_MAX_RUN_MINUTES": "0",
        "RPA_HEADLESS": "1",
        "RPA_SCREENSHOTS": "1",                 # chỉ chụp lúc LỖI (cập nhật thư / không đọc được thư) -> file của lượt
        "MAILAI_SHOT_DIR": str(ctx.output_dir),
        "RPA_LABEL_THRESHOLDS": json.dumps(_label_thresholds(ctx.cfg.get("mai_label_thresholds"))),
        "RPA_LINK_OTHER_PROFILES": {LINK_OTHER_OFF: "off", LINK_OTHER_ON: "on"}.get(
            ctx.cfg.get("mai_link_other_profiles"), "log"),
        "RPA_LINK_SENDER": {LINK_OTHER_OFF: "off", LINK_OTHER_ON: "on"}.get(ctx.cfg.get("mai_link_sender"), "log"),
    })
    import mail_ai.classify as ai
    import mail_ai.queue_runner as q

    ai.configure(load_secret("gemini_api_key"), load_secret("openai_api_key"),
                 prefer=ctx.cfg.get("mai_ai_provider") or "Gemini", gemini_model=ctx.cfg.get("mai_gemini_model"),
                 openai_model=ctx.cfg.get("mai_openai_model"), proxy=ctx.cfg.get("mai_ai_proxy"))
    ctx.log("===== XỬ LÝ MAIL TỰ ĐỘNG (Work 126) =====")
    ctx.log(f"Tài khoản CCS: {acc} (tab Cấu hình) · {'CHẠY THỬ – chỉ đọc + phân loại' if dry else 'CHẠY THẬT'}"
            + (" (ô 'Chạy thử lượt này' đang tick)" if ctx.params.get("dry_run") else "")
            + (f" · chỉ hồ sơ {only}" if only else "")
            + (" · quét 1 vòng rồi dừng" if once else f" · quét hàng đợi mỗi {every:g} phút tới khi Dừng / giờ tắt"))
    lt = _label_thresholds(ctx.cfg.get("mai_label_thresholds"))
    ctx.log(f"AI: {ai.describe()} · ngưỡng tự tin {threshold:.0%}"
            + (" (riêng: " + ", ".join(f"{k} {v:.0%}" for k, v in lt.items()) + ")" if lt else "")
            + f" · chuyển NV: {', '.join(users) or 'TẮT (để nguyên hàng đợi)'}"
            + (f" (phòng {os.environ['RPA_HANDOFF_DEPT']})" if os.environ["RPA_HANDOFF_DEPT"] else ""))
    if not (ai._cfg["gemini_keys"] or ai._cfg["openai_keys"]):
        raise ValueError("Chưa có API key AI – nhập ở ⚙ Cấu hình hệ thống → AI (Gemini / OpenAI).")

    totals = {k: 0 for k in KINDS}
    pass_counts = {k: 0 for k in KINDS}
    state = {"pass": 0, "last_ok": datetime.datetime.now(), "notified": False}

    def on_item(item, rows, kind):
        k, text, label = outcome(rows, dry)
        ctx.log(f"   => {text}")
        totals[k] += 1
        pass_counts[k] += 1
        if k == "skip":
            return
        req = next((r for r in rows if r.get("category")), {})
        entry = {"at": datetime.datetime.now().isoformat(timespec="seconds"), "run": ctx.run_id, "dry": dry,
                 "incident": item.get("incident_id"), "customer": item.get("customer_id"), "stuck": kind == "stuck",
                 "subject": str(next((r.get("subject") for r in rows if r.get("subject")), ""))[:200],
                 "category": req.get("category", ""), "confidence": req.get("confidence", ""), "kind": k,
                 "result": text[:400], "nv": _handoff_target(next((r.get("reasoning", "") for r in rows
                                                                    if r.get("applied") == "HANDOFF_OK"), ""))}
        try:
            with open(data_dir / JOURNAL_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def on_pass(n_items, n_stuck):
        state["pass"] += 1
        state["last_ok"], state["notified"] = datetime.datetime.now(), False
        done = {k: v for k, v in pass_counts.items() if v}
        ctx.log(f"\n·· Vòng quét {state['pass']} xong lúc {datetime.datetime.now():%H:%M}: {n_items} hồ sơ chưa xử lý"
                + (f" + {n_stuck} hồ sơ kẹt" if n_stuck else "")
                + (" → " + " · ".join(f"{KINDS[k]}: {v}" for k, v in done.items()) if done else "")
                + ("" if once else f". Vòng sau lúc {datetime.datetime.now() + datetime.timedelta(minutes=every):%H:%M}."))
        for k in pass_counts:
            pass_counts[k] = 0

    def sleep(seconds):
        """chờ tới vòng sau; báo 🔔 1 lần nếu lỗi (không vào được CCS / AI) kéo dài quá 30 phút"""
        if not state["notified"] and datetime.datetime.now() - state["last_ok"] > datetime.timedelta(minutes=30 + every):
            state["notified"] = True
            _notify(ctx, "⚠ Xử lý mail tự động: lỗi kéo dài",
                    f"Hơn 30 phút chưa quét được hàng đợi (lượt #{ctx.run_id}) – xem log để biết lỗi CCS / AI.")
        end = datetime.datetime.now() + datetime.timedelta(seconds=seconds)
        while datetime.datetime.now() < end:
            check_pause_and_stop(ctx.stop_event, ctx.pause_event)
            ctx.stop_event.wait(1)

    q.CREDENTIALS = (acc, pwd)
    q.CHECKPOINT = lambda: check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    q.ON_ITEM_DONE = on_item
    q.ON_PASS_DONE = on_pass
    writer = _LogWriter(ctx.log)
    stopped = False
    try:
        with contextlib.redirect_stdout(writer):
            q.run_loop(every, once or bool(only), sleep)
    except InterruptedError:
        stopped = True
    finally:
        writer.flush()
    summary = " · ".join(f"{KINDS[k]}: {v}" for k, v in totals.items() if v) or "không có hồ sơ nào cần xử lý"
    ctx.log(f"\n===== TỔNG KẾT ({state['pass']} vòng quét): {summary}")
    if stopped:
        raise InterruptedError("Người dùng đã dừng tiến trình.")
    return RunResult(summary=summary, problems=totals["error"])


_READ_ROWS_JS = r"""() => [...document.querySelectorAll('tr')]
  .filter(r => r.cells.length >= 5 && /^\d+$/.test((r.cells[1].textContent || '').trim()))
  .map(r => ({id: r.cells[1].textContent.trim(), name: r.cells[2].textContent.replace(/\s+/g, ' ').trim(),
              subject: r.cells[3].textContent.replace(/\s+/g, ' ').trim()}))"""


def _fetch_thu_mau(ctx):
    """Nút 'Lấy thư mẫu từ CCS' (tab Cấu hình): đọc trang Quản lý thư -> Thư mẫu theo từng Work (CHỈ ĐỌC) bằng tài khoản
    CCS của NGƯỜI BẤM (không đụng phiên của tài khoản AI đang chạy liên tục), so với bảng đang lưu -> thu_mau_ccs.json."""
    from playwright.sync_api import sync_playwright

    import task_xep_lich as xl
    from app_config import get_persistent_data_dir
    from mail_ai import thu_mau
    from web.runner.bridge import check_pause_and_stop

    table = ctx.cfg.get("mai_thu_mau") if isinstance(ctx.cfg.get("mai_thu_mau"), dict) else {}
    works = [str(w).strip() for w in table.get("works", []) if str(w).strip().isdigit()]
    if not works:
        raise ValueError("Chưa có Work nào trong dòng 'Work lấy thư mẫu' (tab Cấu hình → Thư mẫu & nhãn).")
    ctx.log(f"===== LẤY THƯ MẪU TỪ CCS ({len(works)} Work) – tài khoản {ctx.user_acc}, chỉ đọc =====")
    templates, read = {}, {}
    with sync_playwright() as p:
        browser, page = xl.open_ccs_session(p, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event, menu_name="Thư mẫu")
        try:
            host = re.match(r"https?://[^/]+", page.url).group(0)
            page.goto(host + SAMPLE_MAIL_URL, wait_until="domcontentloaded", timeout=60000)
            page.locator("#ddlFindWork").wait_for(state="attached", timeout=30000)
            options = set(page.eval_on_selector_all("#ddlFindWork option", "os => os.map(o => o.value)"))
            for i, work in enumerate(works, 1):
                check_pause_and_stop(ctx.stop_event, ctx.pause_event)
                if work not in options:
                    read[work] = "không có Work này trong danh sách Work của trang Thư mẫu"
                    continue
                try:
                    with page.expect_navigation(wait_until="domcontentloaded", timeout=60000):
                        page.evaluate("w => { document.getElementById('ddlFindWork').value = w; "
                                      "document.getElementById('btnFind').click(); }", work)
                    page.locator("#ddlFindWork").wait_for(state="attached", timeout=30000)
                    if page.eval_on_selector("#ddlFindWork", "s => s.value") != work:
                        raise RuntimeError("trang không chuyển sang Work này")
                    rows = page.evaluate(_READ_ROWS_JS)
                except Exception as exc:  # noqa: BLE001 – 1 Work lỗi thì ghi lại, đọc tiếp Work khác
                    read[work] = f"lỗi đọc: {str(exc).splitlines()[0][:120]}"
                    continue
                read[work] = len(rows)
                for r in rows:
                    t = templates.setdefault(r["id"], {**r, "works": []})
                    t["works"].append(work)
                if i % 10 == 0:
                    ctx.log(f"  … đã đọc {i}/{len(works)} Work")
        finally:
            browser.close()
    report = thu_mau.compare(table, list(templates.values()), read)
    report.update({"at": datetime.datetime.now().isoformat(timespec="seconds"), "by": ctx.user_acc, "run": ctx.run_id})
    data = Path(get_persistent_data_dir())
    data.mkdir(parents=True, exist_ok=True)
    (data / THU_MAU_FILE).write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    ctx.log(f"Đọc {len(works)} Work · {report['templates']} thư mẫu · {report['subjects']} tiêu đề.")
    news = report["new"]
    if not (report["added"] or news or report["removed"]):
        summary = f"Không có thư mẫu mới – vẫn {report['templates']} mẫu / {report['subjects']} tiêu đề như bảng đang lưu."
    else:
        summary = " · ".join(x for x in (
            f"{sum(len(a['templates']) for a in report['added'])} mẫu mới thuộc tiêu đề đã có" if report["added"] else "",
            f"{len(news)} tiêu đề mới ({sum(n['confidence'] == 'cao' for n in news)} có gợi ý nhãn tin cậy cao)" if news else "",
            f"{len(report['removed'])} mẫu không còn trên CCS" if report["removed"] else "") if x)
        for n in news:
            ctx.log(f"  🆕 {n['subject']} → tool hiểu là {n['situation']} · {n['product'] or '?'} – gợi ý {', '.join(n['labels'])}")
    ctx.log(summary)
    for prob in report["problems"]:
        ctx.log(f"  ⚠ Work {prob['work']}: {prob['detail']}. 💡 Gợi ý: kiểm tra lại số Work, hoặc bỏ Work này khỏi danh sách.")
    ctx.log("👉 Mở tab Cấu hình → Thư mẫu & nhãn để xem bảng kết quả, bấm Cập nhật rồi Lưu.")
    return RunResult(summary=summary, problems=len(report["problems"]))


def _notify(ctx, title, body):
    try:
        from web import notifications

        notifications.notify([ctx.user_id], "run_failed", title, body, f"/tasks/{TASK_ID}?run={ctx.run_id}",
                             ("run", str(ctx.run_id)))
    except Exception:  # noqa: BLE001 – không gửi được thông báo thì thôi, log vẫn có
        pass


TASK = TaskSpec(
    id=TASK_ID,
    name="Xử lý mail tự động (AI)",
    menu="CCS",
    kind="continuous",
    # 1 hồ sơ dài nhất ~350 giây (log 26/11: 1785 hồ sơ, p99 258s) -> Dừng chờ xong hồ sơ đang làm rồi mới ngắt cứng
    stop_grace_seconds=420,
    services=("ccs", "ai"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("dry_run", "Chạy thử lượt này (chỉ đọc + phân loại)", "bool", False,
              "Tick: lượt này không ghi gì lên CCS dù tab Cấu hình đang để Chạy thật – log ghi 'sẽ làm gì'.", required=False),
        Param("only_incident", "Chỉ xử lý 1 hồ sơ (mã Incident)", "text", "",
              "Nhập mã Incident (vd 171695254) để thử đúng 1 hồ sơ trong hàng đợi rồi dừng – dùng khi mới bật Chạy thật. "
              "Để trống = cả hàng đợi.", required=False),
        Param("once", "Chỉ quét 1 vòng rồi dừng", "bool", False,
              "Tick: quét hàng đợi 1 lần rồi dừng (để thử nhanh). Không tick = chạy liên tục, cứ N phút quét lại.",
              required=False),
    ),
    run=_run,
    description="AI đọc mail hàng đợi Work 126, phân loại theo nhãn rồi tự xử lý trên CCS: đóng hồ sơ theo nhãn, ICD liên kết "
                "cho NV đang giữ ICD mua / gia hạn, ICD phụ cho yêu cầu thêm; không chắc / không xử lý được -> chuyển NV.",
    config_schema=(
        ConfigField("mai_mode", "Chế độ", "select", MODE_DRY,
                    "Chạy thử: đọc + phân loại + ghi log 'sẽ làm gì', KHÔNG ghi gì lên CCS. Nên chạy thử vài ngày, đối chiếu "
                    "với bản desktop rồi mới chuyển Chạy thật. KHÔNG chạy thật cùng lúc với bản desktop (tranh hồ sơ).",
                    options=(MODE_DRY, MODE_REAL), category="Chế độ chạy"),
        ConfigField("mai_ccs_user", "Tài khoản CCS chạy tool", "text", "",
                    "Tài khoản giữ hồ sơ hàng đợi Work 126 (hồ sơ phải do tài khoản này giữ mới đóng / chuyển được). "
                    "KHÔNG dùng tài khoản đăng nhập web.", category="Tài khoản CCS"),
        ConfigField("mai_ccs_password", "Mật khẩu tài khoản CCS", "secret", "",
                    "Lưu mã hóa, không bao giờ gửi lại trình duyệt.", category="Tài khoản CCS"),
        ConfigField("mai_every_minutes", "Quét hàng đợi mỗi (phút)", "number", 3,
                    "Tool đăng nhập 1 lần rồi cứ N phút quét hàng đợi 1 vòng, tới giờ tắt ở tab Hẹn giờ.",
                    category="Lịch chạy"),
        ConfigField("mai_threshold", "Ngưỡng tự tin của AI (%)", "number", 90,
                    "Yêu cầu AI tự chấm dưới ngưỡng -> không tự xử lý, chuyển NV. Lưu ý: AI sai mà vẫn rất tự tin vẫn lọt "
                    "qua ngưỡng – ngưỡng chỉ chặn ca AI ngập ngừng.", category="AI"),
        ConfigField("mai_label_thresholds", "Ngưỡng riêng theo nhãn (%)", "json", {},
                    "Nhãn hay sai / rủi ro cao đặt ngưỡng cao hơn ngưỡng chung, vd {\"HOPDONG\": 97, \"KXL\": 95}. "
                    "Đặt 101 = nhãn đó LUÔN chuyển NV, không bao giờ tự xử lý. {} = mọi nhãn dùng ngưỡng chung.",
                    category="AI"),
        ConfigField("mai_ai_provider", "AI ưu tiên", "select", "Gemini",
                    "Dùng API key TRẢ PHÍ ở ⚙ Cấu hình hệ thống → AI. AI ưu tiên lỗi -> tự dùng AI còn lại (nếu có key).",
                    options=("Gemini", "OpenAI"), category="AI"),
        ConfigField("mai_gemini_model", "Model Gemini", "text", "gemini-3.8-flash", "", category="AI"),
        ConfigField("mai_openai_model", "Model OpenAI", "text", "gpt-4o-mini", "", category="AI"),
        ConfigField("mai_ai_proxy", "Proxy gọi AI", "text", "",
                    "Để trống = gọi thẳng. Mạng chặn Google / OpenAI thì điền proxy, vd http://proxybsh.bkav.com:3128",
                    category="AI"),
        ConfigField("mai_handoff_users", "Chuyển NV: tài khoản nhận", "text", "ThanhTTb",
                    "Hồ sơ AI không tự xử lý được (không chắc, nhãn chưa có mã, nhiều thư, lỗi hết lượt thử) chuyển cho các "
                    "tài khoản này, chia vòng tròn. Nhiều người cách nhau dấu phẩy. Để trống = tắt (hồ sơ để nguyên "
                    "trong hàng đợi).", category="Chuyển NV"),
        ConfigField("mai_handoff_dept", "Chuyển NV: phòng (value trong popup Chuyển)", "text", "80",
                    "Vd 80 = AC1. Chỉ cần khi NV nhận thuộc phòng khác mặc định của popup.", category="Chuyển NV"),
        ConfigField("mai_max_retries", "Số lần thử lại khi lỗi", "number", 2,
                    "Hồ sơ lỗi (chưa tạo ICD) được thử lại ở các vòng sau tối đa ngần này lần, rồi chuyển NV.",
                    category="Chuyển NV"),
        ConfigField("mai_cap_nhat_thu", "Cập nhật thư + đóng hồ sơ", "bool", True,
                    "Bỏ tick = chỉ chọn trạng thái, không cập nhật thư / đóng hồ sơ (như desktop RPA_CAP_NHAT_THU=0).",
                    category="Xử lý hồ sơ"),
        ConfigField("mai_check_owner", "Kiểm tra hồ sơ do tài khoản tool giữ", "bool", True,
                    "Hồ sơ người khác giữ thì không đụng tới.", category="Xử lý hồ sơ"),
        ConfigField("mai_link_other_profiles", "ICD liên kết: tìm ở hồ sơ khác của khách", "select", LINK_OTHER_LOG,
                    "Hồ sơ đang chứa mail không có ICD cũ phù hợp -> tìm HSKH khác theo MST / email / SĐT trong mail. Chỉ ghi "
                    "log = chỉ ghi 'sẽ nối sang hồ sơ X' rồi xử lý như bình thường (để anh kiểm tra trước). Bật = tạo ICD 136 "
                    "trên hồ sơ có ICD cũ, NKXL hồ sơ mail ghi link hồ sơ đó.",
                    options=(LINK_OTHER_OFF, LINK_OTHER_LOG, LINK_OTHER_ON), category="Nhãn & ICD liên kết"),
        ConfigField("mai_link_sender", "ICD liên kết: ưu tiên NV đã gửi thư Bkav", "select", LINK_OTHER_LOG,
                    "Khách trả lời thư Bkav -> đọc chữ ký NV (họ tên + Staff ID) trong phần trích, tìm ICD đang mở của chính NV "
                    "đó trước (mọi Work, ở hồ sơ này rồi hồ sơ khác), không có mới tìm NV khác như cũ. Chỉ áp dụng nhãn bật "
                    "ICD liên kết. Chỉ ghi log = ghi 'sẽ nối vào ICD của NV gửi' rồi xử lý như cũ. Nối vào ICD ở Work chưa "
                    "cấu hình -> log [CẢNH BÁO ICD liên kết] để anh bổ sung Work.",
                    options=(LINK_OTHER_OFF, LINK_OTHER_LOG, LINK_OTHER_ON), category="Nhãn & ICD liên kết"),
        ConfigField("mai_categories", "Nhãn phân loại", "json", _default_json("categories"),
                    "Mỗi thẻ là 1 nhãn: mã nhãn, mô tả cho AI, mã trạng thái xử lý, Work tạo ICD và bật / tắt ICD liên kết. "
                    "Lấy từ bản desktop ngày 28/10/2026. Sửa nhãn / mô tả -> AI phân loại lại các mail chưa xử lý.",
                    category="Nhãn & ICD liên kết"),
        ConfigField("mai_link_rules", "ICD liên kết – điều kiện chung", "json", _default_json("link_rules"),
                    "Các trường hợp không nối vào ICD cũ, áp dụng cho mọi nhãn. Bật / tắt và từ khóa của từng nhãn nằm trong "
                    "thẻ nhãn ở trên. Lấy từ bản desktop.",
                    category="Nhãn & ICD liên kết"),
        ConfigField("mai_subject_mode", "Cách nhận diện tiêu đề thư Bkav", "select", SUBJECT_OLD,
                    "Khách trả lời thư Bkav -> tool nhận ra thư mẫu nào để giới hạn nhóm nhãn AI được chọn. "
                    "Cũ = bảng 'Mẫu tiêu đề thư Bkav' (tìm đoạn chữ trong tiêu đề, như trước 13/11). "
                    "Mới = bảng 'Thư mẫu & nhãn' lấy từ CCS (khớp nguyên tiêu đề). Đổi qua lại bất cứ lúc nào, "
                    "2 bảng giữ nguyên; lượt đang chạy áp dụng khi chạy lại lượt.",
                    options=(SUBJECT_OLD, SUBJECT_NEW), category="Mẫu tiêu đề thư"),
        ConfigField("mai_thu_mau", "Thư mẫu & nhãn (cách Mới)", "json", _default_json("thu_mau") or {},
                    "Dùng khi chọn cách nhận diện Mới. Bảng tiêu đề thư mẫu CCS -> nhóm nhãn; nút 'Lấy thư mẫu từ CCS' "
                    "đọc lại thư mẫu theo các Work trong danh sách. Lập ban đầu từ CCS ngày 13/11/2026.",
                    category="Mẫu tiêu đề thư"),
        ConfigField("mai_subject_rules", "Mẫu tiêu đề thư Bkav", "json", _default_json("subject_rules") or [],
                    "KH trả lời thư Bkav -> tiêu đề mang mẫu của bộ phận gửi. Khớp mẫu: AI chỉ chọn trong nhóm nhãn của "
                    "mẫu (dựa vào nội dung để chọn sản phẩm); AI chọn ngoài nhóm -> chuyển NV. Nhóm nhãn để trống = chưa "
                    "xác định (chỉ báo bộ phận cho AI). Lập từ log bản desktop 15/9 – 29/10/2026.",
                    category="Mẫu tiêu đề thư"),
    ),
    schedule=ScheduleSpec(
        default_days=(0, 1, 2, 3, 4, 5), default_time="08:00", default_stop_time="18:00",
        fixed_params={"dry_run": False, "only_incident": "", "once": False},
        fixed_labels={"dry_run": "theo ô Chế độ ở tab Cấu hình", "only_incident": None, "once": None},
        retry_count=2, retry_minutes=5,
        note="Tới 'Giờ chạy' tool bật 1 lượt chạy liên tục (quét hàng đợi mỗi N phút – tab Cấu hình), tới 'Giờ tắt' tự dừng.",
    ),
)
