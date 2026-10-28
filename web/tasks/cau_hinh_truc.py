"""Tự động cấu hình trực (thiết kế THIET_KE_TU_DONG_TRUC_CUOI_TUAN.md – anh HuyLV mô tả 23/10/2026).

Thao tác (tham số 'action'):
- plan     (⏰ hẹn giờ mỗi sáng): trả lại như cũ nếu hôm trước tool có đổi; đọc lịch trực CCS hôm nay -> ca kéo dài;
             Thứ 7 / CN: lịch đã chốt -> buổi Sáng / Chiều; lập các mốc chạy (trước giờ ca N phút) cho bộ hẹn giờ.
- session  buổi Thứ 7 / CN: SML người Nghe vào 6801 + 6803 trên cả 2 server (gỡ NV Phòng 1 không Nghe);
             buổi Chiều: thêm người Nghe vào dòng ca Chiều trên CCS + mở nhận việc Work 59 (ghi lại để Báo cáo đầu ngày Thứ 2 ngắt).
- extended ca kéo dài: nới giờ nhóm giờ tổng đài tới giờ hết ca + thêm SML những người trực ca đó (cả Phòng 2).
- shift    Thứ 2-6, trước Ca 4 (ca 'ca4' Thứ 2-6 của Xếp lịch): người trong ca (lịch trực CCS) phải có trong hàng đợi
             như danh sách nghe ngày thường – thiếu thì thêm (không gỡ ai). Đối chiếu lịch đã chốt, lệch thì làm theo CCS.
- restore  trả hàng đợi + giờ tổng đài về 'bình thường' (tab Cấu hình → Tổng đài).
- snapshot đọc hàng đợi + nhóm giờ hiện tại trên tổng đài (nút 'Lấy từ tổng đài hiện tại').
- check    rà soát định kỳ (chỉ đọc, ghi log nếu có người sửa tay).
- verify   ~5 phút sau mỗi việc chạy THẬT: đọc lại 2 server, khác kết quả lúc cấu hình / còn chưa Apply -> 🔔.
- preview  Thứ 5: lịch Thứ 7 / CN chưa chốt -> nhắc; Thứ 6: gửi Vala kế hoạch Thứ 7 + CN (thêm / gỡ ai, ca kéo dài).
Chạy thật / chạy thử theo TỪNG PHẦN (hàng đợi, giờ tổng đài, CCS ca chiều, Work 59) ở tab Cấu hình; ô 'Chạy thử' của lượt
tick -> mọi phần chỉ ghi log. Bấm ✔ Chốt lịch ở Xếp lịch -> resync_sessions() tính lại ngay các mốc Thứ 7 / CN.
"""

import datetime
import json
from pathlib import Path

from web.tasks import ConfigField, Param, RunResult, ScheduleSpec, TaskSpec, vala_config_field

TASK_ID = "cau_hinh_truc"
STATE_FILE = "state.json"
SNAPSHOT_FILE = "pbx_snapshot.json"
# Thao tác: mã nội bộ -> chữ hiện trên ô chọn (lượt cũ / mốc hẹn giờ cũ vẫn dùng mã -> nhận cả 2)
ACTIONS = {
    "plan": "Lập kế hoạch hôm nay (việc của lượt hẹn giờ sáng)",
    "session": "Cấu hình 1 buổi Thứ 7 / CN",
    "extended": "Cấu hình ca kéo dài (nới giờ tổng đài)",
    "restore": "Trả tổng đài về như bình thường",
    "snapshot": "Lấy cấu hình hiện tại của tổng đài",
    "check": "Rà soát tổng đài (chỉ đọc, ghi log thay đổi)",
    "shift": "Kiểm tra SML 1 ca ngày thường (Ca 4)",
    "verify": "Kiểm tra lại sau khi cấu hình (chỉ đọc)",
    "preview": "Xem trước kế hoạch Thứ 7 / CN (gửi Vala)",
    "holiday": "Cấu hình giờ tổng đài ngày lễ",
    "ca4w59": "Mở Work 59 cho người trực Ca 4 (Thứ 2-6, từ 16:45)",
}
# Các mục tool làm – mỗi mục 1 ô ở tab Cấu hình 'duty_step_<mục>': Tắt / Chạy thử (chỉ ghi log) / Chạy thật.
# (tên ngắn trong log, ô bật/tắt cũ, các ô 'Chạy THẬT' cũ – để tự chuyển cấu hình đã lưu trước 26/10)
STEPS = {
    "ss": ("hàng đợi Sáng/Chiều T7/CN", "duty_queues", ("queues",)),
    "ccs": ("CCS ca Chiều T7/CN", "duty_ccs_pm", ("ccs",)),
    "w59": ("Work 59 chiều T7/CN", "duty_w59", ("w59",)),
    "ext": ("ca tối (nới giờ tổng đài)", "duty_extended", ("queues", "timegroup")),
    "ext59": ("Work 59 ca tối", None, ()),          # thêm 26/10 – chưa lưu thì Chạy thử
    "restore": ("trả lại buổi sáng", "duty_restore", ("queues", "timegroup")),
    "ca4": ("Ca 4 Thứ 2-6", "duty_wd_ca4", ("queues",)),
    "ca4w59": ("Work 59 Ca 4 Thứ 2-6", None, ()),   # thêm 27/10 – chưa lưu thì Chạy thử
    # Ngày lễ (thêm 27/10) – nhóm riêng ở tab Cấu hình, chưa lưu thì Chạy thử
    "hol_ss": ("hàng đợi theo ca lễ", None, ()),
    "hol_hours": ("giờ tổng đài ngày lễ", None, ()),
    "hol_w59": ("Work 59 ngày lễ", None, ()),
}
# Ngày lễ dùng mục riêng thay cho mục Thứ 7 / CN cùng việc
HOL_STEPS = {"ss": "hol_ss", "w59": "hol_w59"}
HOL_CATEGORY = "Ngày lễ (lịch đã chốt ở Xếp lịch → Lịch trực Lễ) – mỗi mục chọn: Tắt / Chạy thử / Chạy thật"
STEP_OPTIONS = ("Tắt (tự làm tay)", "Chạy thử (chỉ ghi log)", "Chạy thật")
STEP_CATEGORY = "Việc tool làm – mỗi mục chọn: Tắt / Chạy thử (chỉ ghi log) / Chạy thật"
VERIFY_MINUTES = 5
# Ô 'Buổi' khi chạy tay (mốc hẹn giờ dùng mã 'mHHMM' của duty_auto.session_plan): chọn mốc đầu tiên thuộc buổi đó
SESSION_NAMES = {"sang": "Sáng", "ca4": "Ca 4 (12h)", "chieu": "Chiều", "sau_chieu": "Sau khi 1 ca hết (Work 59)"}


def _find_session(sessions, key):
    """(mã mốc, mốc) theo mã 'mHHMM' hoặc tên buổi cũ (sang / ca4 / chieu / sau_chieu) -> mốc đầu tiên của buổi đó"""
    if key in sessions:
        return key, sessions[key]
    return next(((k, v) for k, v in sessions.items() if v.get("legacy") == key), (key, None))


def _hol_steps(steps) -> dict:
    """Ngày lễ: mục hàng đợi / Work 59 lấy theo nhóm 'Ngày lễ' (không theo mục Thứ 7 / CN); không thêm ca chiều CCS"""
    return {**steps, **{k: steps.get(v, "dry") for k, v in HOL_STEPS.items()}, "ccs": "off", "_hol": True}


def _is_tet(day) -> bool:
    """Ngày thuộc Tết Nguyên đán theo kế hoạch trực lễ đang dùng: âm lịch tháng Chạp / Giêng, hoặc tên đợt có 'Nguyên đán'"""
    import re
    import task_xep_lich as xl

    plan = xl.load_holiday_plan()
    x = next((d for d in plan.get("days") or [] if d.get("date") == day.isoformat()), None)
    if x is None:
        return False
    if re.search(r"/\s*(12|0?1)\s*$", str(x.get("lunar") or "")):
        return True
    return "nguyên đán" in str(plan.get("title") or "").lower()


def _day_pbx(ctx, p, day, hol) -> dict:
    """Ngày Tết (bật ô 'Ngày Tết') -> làm cả hàng đợi Tết (9201, 9202 – Xếp lịch → Lịch trực Lễ) cùng 6801 / 6803"""
    if not hol or not ctx.cfg.get("duty_hol_tet", True) or not _is_tet(day):
        return p
    import task_xep_lich as xl

    extra = [q for q in xl.load_holiday_queues() if q not in p["queues"]]
    return {**p, "queues": p["queues"] + extra, "tet_queues": extra} if extra else p


def _backup_tet(ctx, s, p, real):
    """Trước khi tool sửa hàng đợi Tết lần đầu: lưu danh sách đang có để sáng hôm sau trả lại đúng như cũ"""
    if not real or not p.get("tet_queues"):
        return
    state = load_state(ctx.group_id)
    saved = state.setdefault("tet_backup", {}).setdefault(s.base, {})
    for q in p["tet_queues"]:
        if q not in saved:
            saved[q] = s.read_queue(q)
            ctx.log(f"[{s.name}] Hàng đợi Tết {q}: lưu danh sách hiện tại ({len(saved[q])} người) để sáng mai trả lại.")
    save_state(ctx.group_id, state)


def _when(sess) -> str:
    """'ca bắt đầu 13:00' / 'ca Chiều hết 17:00, chỉ còn Ca 4'"""
    return sess.get("when") or f"ca bắt đầu {sess.get('start') or '?'}"


def _code(value, table, default):
    text = str(value or "").strip()
    for code, label in table.items():
        if text.lower() in (code, label.lower()):
            return code
    return default


def state_dir(group_id) -> Path:
    from web import settings

    return settings.DATA_ROOT / "groups" / str(int(group_id)) / TASK_ID


def load_state(group_id) -> dict:
    try:
        return json.loads((state_dir(group_id) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(group_id, state):
    folder = state_dir(group_id)
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps(state, ensure_ascii=False, indent=1)
    tmp = folder / (STATE_FILE + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    # Windows: file đích đang được tiến trình khác mở (lượt khác đang đọc, phần mềm diệt virus quét) -> replace báo
    # "Access is denied" -> thử lại vài lần, cuối cùng ghi thẳng vào file
    import time

    for attempt in range(8):
        try:
            tmp.replace(folder / STATE_FILE)
            return
        except PermissionError:
            time.sleep(0.25 * (attempt + 1))
    (folder / STATE_FILE).write_text(text, encoding="utf-8")
    try:
        tmp.unlink()
    except OSError:
        pass


def planner(group_id, today: datetime.date) -> list:
    """Bộ hẹn giờ hỏi: hôm nay có những mốc nào cần chạy (lượt 'plan' buổi sáng lập ra / ✔ Chốt lịch cập nhật / kiểm tra
    sau mỗi việc) + Thứ 5, Thứ 6: mốc báo trước kế hoạch Thứ 7 / CN"""
    plan = (load_state(group_id).get("plan") or {}).get(today.isoformat()) or {}
    events = list(plan.get("events") or [])
    pre = preview_event(group_id, today)
    if pre:
        events.append(pre)
    return events


def _group_cfg(group_id) -> dict:
    from web import config_store

    try:
        return config_store.get_effective_config(None, group_id, TASK_ID)["config"]
    except Exception:
        return {}


def preview_event(group_id, today: datetime.date, cfg=None):
    """Thứ 5: nhắc chốt lịch (chỉ báo khi CHƯA chốt) · Thứ 6: gửi Vala kế hoạch Thứ 7 + CN. Giờ ở tab Cấu hình, trống = tắt"""
    if today.weekday() not in (3, 4):
        return None
    cfg = _group_cfg(group_id) if cfg is None else cfg
    at = str(cfg.get("duty_preview_time", "16:00") or "").strip()
    if not at:
        return None
    remind = today.weekday() == 3
    return {"id": f"pre:{today.isoformat()}", "time": at,
            "label": "nhắc chốt lịch Thứ 7 / CN (nếu chưa chốt)" if remind else "báo trước kế hoạch Thứ 7 / CN qua Vala",
            "params": {"action": ACTIONS["preview"], "day": today.isoformat(), "send_vala": True, "vala_to": "",
                       "_remind_only": remind, "_quiet": remind}}


def _pbx(ctx):
    cfg = ctx.cfg.get("pbx") if isinstance(ctx.cfg.get("pbx"), dict) else {}
    from app_config import load_secret

    servers = [str(s).strip().rstrip("/") for s in cfg.get("servers") or [] if str(s).strip()]
    return {
        "servers": servers, "user": str(cfg.get("user") or "").strip(), "password": load_secret("pbx_password") or "",
        "queues": [q for q in (str(cfg.get("queue_main") or "6801"), str(cfg.get("queue_overflow") or "6803")) if q],
        "timegroup": str(cfg.get("timegroup_id") or "").strip(),
        "normal_queues": cfg.get("normal_queues") if isinstance(cfg.get("normal_queues"), dict) else {},
        "normal_rows": cfg.get("normal_rows") if isinstance(cfg.get("normal_rows"), dict) else {},
    }


def _check_pbx(p, need_normal=False):
    missing = []
    if not p["servers"]:
        missing.append("danh sách server")
    if not p["user"] or not p["password"]:
        missing.append("tài khoản / mật khẩu trang quản trị")
    if need_normal and not p["normal_queues"] and not p["normal_rows"]:
        missing.append("cấu hình bình thường (bấm 'Lấy từ tổng đài hiện tại')")
    if missing:
        raise ValueError("Chưa cấu hình tab Cấu hình → Tổng đài: " + ", ".join(missing) + ".")


def _staff(ctx):
    return [p for p in ctx.cfg.get("staff_master") or [] if isinstance(p, dict)]


def _sml_names(staff) -> dict:
    return {str(p.get("sml")).strip(): p.get("acc") for p in staff if str(p.get("sml") or "").strip()}


def _w59_people(plan) -> tuple:
    """(người mở Work 59, lý do không mở). Buổi chiều hôm đó có người được phân Gọi đi -> nhóm Nghe KHÔNG nhận việc 59"""
    if plan.get("goi_pm"):
        return [], f"có người được phân Gọi đi ({', '.join(plan['goi_pm'])}) → nhóm Nghe KHÔNG nhận việc 59"
    return list(plan.get("w59") or []), ""


def _session_actions(ctx, p, plan, key, baseline, staff) -> list:
    """Các thao tác cụ thể 1 buổi sẽ làm (để hậu kiểm). baseline: {hàng đợi: [SML]} trước mốc này – được cập nhật"""
    import duty_auto
    import pbx

    names, out, steps = _sml_names(staff), [], _steps(ctx)
    if plan.get("hol"):
        steps = _hol_steps(steps)
    if _on(steps, "ss"):
        nghe = duty_auto.smls_of(plan["nghe"], staff)
        remove = duty_auto.smls_of(plan["not_nghe_p1"], staff)
        mode = "overwrite" if str(ctx.cfg.get("duty_queue_mode") or "").lower().startswith("ghi") else "add"
        if plan.get("add_only"):
            mode = "add"
        for q in p["queues"]:
            cur = [str(x) for x in baseline.get(q) or []]
            new = duty_auto.queue_target(cur, nghe, remove, _p1_smls(staff), mode, nghe)
            added, removed = [s for s in new if s not in cur], [s for s in cur if s not in new]
            out.append(f"Hàng đợi {q} (cả {len(p['servers'])} server): ➕ thêm {pbx.fmt_smls(added, names)} · "
                       f"➖ gỡ {pbx.fmt_smls(removed, names)} → còn {len(new)} người")
            baseline[q] = new
        no_sml = [a for a in plan["nghe"] + plan["not_nghe_p1"] if not duty_auto.smls_of([a], staff)]
        if no_sml:
            out.append(f"Bỏ qua (chưa có SML trong Nhân sự): {', '.join(no_sml)}")
    else:
        out.append("Hàng đợi: mục 1 đang Tắt – không đổi")
    if _on(steps, "ccs"):
        for r in plan.get("pm_rows") or []:
            out.append(f"CCS dòng '{r['row']}': thêm {', '.join(r['accs'])} (ai đã có thì bỏ qua)")
    if plan.get("rule"):
        out.append(f"Quy tắc Work 59: {plan['rule']}")
    if _on(steps, "w59"):
        if plan.get("w59_close"):
            out.append(f"Work 59: có người Gọi đi vào ca → NGẮT (0%) {', '.join(plan['w59_close'])}")
        w59, why = _w59_people(plan)
        if why:
            out.append(f"Work 59: không mở – {why}")
        daily = {str(a).lower() for a in ctx.cfg.get("daily_day_accs") or []}
        night = {str(a).lower() for a in ctx.cfg.get("daily_night_accs") or []}
        if w59:
            out.append(f"Work 59: mở nhận việc 100% cho {', '.join(w59)}")
            rec = [a for a in w59 if a.lower() not in daily]
            keep = [a for a in w59 if a.lower() in daily]
            if rec:
                also_night = [a for a in rec if a.lower() in night]
                out.append(f"Work 59: ghi lại để sáng ngày làm việc kế tiếp ngắt 0% + chia hồ sơ: {', '.join(rec)}"
                           + (f" ({', '.join(also_night)} vốn là acc trực đêm)" if also_night else ""))
            if keep:
                out.append(f"Work 59: {', '.join(keep)} là acc ca ngày – ngày làm việc kế tiếp giữ nguyên nhận việc")
    return out


def _extended_actions(p, x, baseline, staff, w59=False) -> list:
    import duty_auto
    import pbx

    names, add = _sml_names(staff), duty_auto.smls_of(x["p1"] + x["p2"], staff)
    out = [f"Giờ tổng đài: giờ kết thúc {x['normal_finish']} → {x['end']}"]
    for q in p["queues"]:
        cur = [str(s) for s in baseline.get(q) or []]
        new = duty_auto.queue_target(cur, add, [], set(), "add")
        out.append(f"Hàng đợi {q}: ➕ thêm {pbx.fmt_smls([s for s in new if s not in cur], names)}")
        baseline[q] = new
    if x.get("unknown"):
        out.append(f"Bỏ qua (chưa có trong Nhân sự): {', '.join(x['unknown'])}")
    people = {str(a.get("acc", "")).lower(): a for a in staff}
    p1 = [a for a in x["p1"] if (people.get(a.lower()) or {}).get("dept", "p1") == "p1"]
    if w59 and p1:
        out.append(f"Work 59: mở nhận việc 100% cho {', '.join(p1)} (sáng hôm sau Báo cáo đầu ngày ngắt + chia hồ sơ)")
    out.append("Sáng hôm sau (lượt hẹn giờ buổi sáng): trả giờ tổng đài + hàng đợi về bình thường")
    return out


def _p1_smls(staff):
    return {str(p.get("sml")).strip() for p in staff if p.get("dept") == "p1" and str(p.get("sml") or "").strip()}


def step_mode(cfg, key) -> str:
    """'off' / 'dry' / 'real' của 1 mục theo tab Cấu hình. Chưa lưu ô mới -> tính từ ô bật/tắt + ô 'Chạy THẬT' cũ"""
    value = str(cfg.get(f"duty_step_{key}") or "").strip().lower()
    if value:
        return "off" if value.startswith("tắt") else "real" if value.startswith("chạy thật") else "dry"
    _name, on_key, parts = STEPS[key]
    if on_key is None:
        return "dry"
    if not cfg.get(on_key, True):
        return "off"
    old = not cfg.get("duty_dry_run", True)
    real = [bool(cfg.get(f"duty_real_{p}", old)) for p in parts]
    # trả lại: kiểu cũ chỉ cần 1 phần chạy thật là đã trả thật phần đó -> giữ 'Chạy thật' cho an toàn
    return "real" if (any(real) if key == "restore" else all(real)) else "dry"


def migrate_steps(actor_id=None) -> list:
    """1 lần: cấu hình đã lưu theo kiểu cũ (ô bật/tắt + ô 'Chạy THẬT' từng phần) -> ô Tắt / Chạy thử / Chạy thật
    từng mục (giữ nguyên ý nghĩa). Trả về [(phạm vi, id)] đã chuyển"""
    from web import config_store, db

    names = {"off": STEP_OPTIONS[0], "dry": STEP_OPTIONS[1], "real": STEP_OPTIONS[2]}
    old_keys = {"duty_dry_run"} | {v[1] for v in STEPS.values() if v[1]} | {f"duty_real_{x}" for v in STEPS.values()
                                                                            for x in v[2]}
    with db.connect() as conn:
        rows = conn.execute("SELECT scope, scope_id FROM config_entries WHERE task_id = ?", (TASK_ID,)).fetchall()
    done = []
    for row in rows:
        data = config_store._entry(row["scope"], row["scope_id"], TASK_ID)["data"]
        if not old_keys & set(data) or any(f"duty_step_{k}" in data for k in STEPS):
            continue
        values = {f"duty_step_{k}": names[step_mode(data, k)] for k in STEPS}
        config_store.save_config(row["scope"], row["scope_id"], TASK_ID, actor_id, values=values,
                                 remove_keys=old_keys & set(data),
                                 note_prefix="Gộp 'Các bước' + 'Chạy thật từng phần' thành 1 ô / mục (tự động)")
        done.append((row["scope"], row["scope_id"]))
    return done


def _steps(ctx) -> dict:
    """{mục: 'off' / 'dry' / 'real'}. Ô 'Chạy thử' của lượt tick -> mục Chạy thật cũng chỉ chạy thử"""
    steps = {k: step_mode(ctx.cfg, k) for k in STEPS}
    if ctx.params.get("dry_run"):
        steps = {k: "dry" if v == "real" else v for k, v in steps.items()}
    return steps


def _on(steps, key) -> bool:
    return steps.get(key) != "off"


def _real(steps, key) -> bool:
    return steps.get(key) == "real"


def _mode_text(steps, keys=STEPS) -> str:
    def name(k):
        return STEPS[HOL_STEPS[k]][0] if steps.get("_hol") and k in HOL_STEPS else STEPS[k][0]
    groups = {m: [name(k) for k in keys if steps.get(k) == m] for m in ("real", "dry", "off")}
    if not groups["real"] and not groups["off"]:
        return "CHẠY THỬ (chỉ ghi log, không lưu gì)"
    if not groups["dry"] and not groups["off"]:
        return "CHẠY THẬT"
    parts = [f"{t}: {', '.join(groups[m])}" for m, t in (("real", "chạy THẬT"), ("dry", "chạy thử"), ("off", "tắt"))
             if groups[m]]
    return " · ".join(parts)


# Server chưa Apply Config được trong lượt này (vẫn làm tiếp server sau, cuối lượt báo Lỗi)
_APPLY_FAILED = []


def _for_each_server(ctx, p, real_queues, real_timegroup, fn):
    """Mở từng server tổng đài, đăng nhập, gọi fn(session); có lưu thật (hoặc còn thay đổi chưa Apply từ lần trước)
    -> Apply Config, chờ xong. 1 server Apply lỗi -> ghi lại, vẫn làm server sau"""
    import pbx
    from playwright.sync_api import sync_playwright
    from web.runner.bridge import check_pause_and_stop

    results = []
    with sync_playwright() as pw:
        for base in p["servers"]:
            check_pause_and_stop(ctx.stop_event, ctx.pause_event)
            browser, page = pbx.open_browser(pw)
            try:
                session = pbx.PbxSession(page, base, p["user"], p["password"], ctx.log, dry_run=not real_queues,
                                         names=_sml_names(_staff(ctx)), dry_timegroup=not real_timegroup)
                session.login()
                results.append(fn(session))
                if (real_queues or real_timegroup) and (session.changed or session.pending_apply()):
                    if not session.changed:
                        ctx.log(f"[{session.name}] Còn thay đổi đã lưu nhưng CHƯA Apply Config (lần trước?) – Apply luôn.")
                    if not session.apply_config():
                        _APPLY_FAILED.append(session.name)
                        ctx.log(f"[{session.name}] [!] CHƯA Apply Config được – vẫn làm tiếp server sau; cuối lượt báo Lỗi.")
            finally:
                browser.close()
    return results


def _who(accs, staff) -> str:
    """'GiangNTLb (3018), ChienMTc (chưa có SML)'"""
    people = {str(x.get("acc", "")).lower(): x for x in staff}
    out = []
    for a in accs:
        sml = str((people.get(a.lower()) or {}).get("sml") or "").strip()
        out.append(f"{a} ({sml})" if sml else f"{a} (chưa có SML)")
    return ", ".join(out) or "không có"


def _title(ctx, text, steps, keys=STEPS):
    ctx.log(f"===== {text} – {_mode_text(steps, keys)} =====")


def _read_server(s, p) -> dict:
    return {"queues": {q: s.read_queue(q) for q in p["queues"]},
            "rows": s.read_timegroup(p["timegroup"]) if p["timegroup"] else {}}


def _remember(ctx, s, p, day, label):
    """Sau khi tool cấu hình xong 1 server: đọc lại hiện trạng làm MỐC cho các lượt rà soát sau"""
    try:
        seen = _read_server(s, p)
    except Exception as exc:
        ctx.log(f"[Rà soát] [!] Không đọc lại được {s.name} để làm mốc so sánh: {str(exc).splitlines()[0][:150]}")
        return
    state = load_state(ctx.group_id)
    watch = state.get("watch") if (state.get("watch") or {}).get("day") == day.isoformat() else {"day": day.isoformat()}
    watch.setdefault("servers", {})[s.base] = {**seen, "at": datetime.datetime.now().strftime("%H:%M"), "by": label}
    state["watch"] = watch
    save_state(ctx.group_id, state)


def _diff_server(old, new, names) -> list:
    import pbx

    out = []
    for q, now in (new.get("queues") or {}).items():
        before = (old.get("queues") or {}).get(q)
        if before is None:
            continue
        added, removed = [x for x in now if x not in before], [x for x in before if x not in now]
        if added or removed:
            out.append(f"Hàng đợi {q}: ➕ thêm {pbx.fmt_smls(added, names)} · ➖ gỡ {pbx.fmt_smls(removed, names)} "
                       f"(giờ có {len(now)} người)")
    for rid, row in (new.get("rows") or {}).items():
        prev = (old.get("rows") or {}).get(rid)
        if prev is None:
            out.append(f"Giờ tổng đài: có dòng mới {pbx.row_days(row)} "
                       f"{pbx.row_time(row, 'start')}–{pbx.row_time(row, 'finish')}")
            continue
        a = f"{pbx.row_time(prev, 'start')}–{pbx.row_time(prev, 'finish')}"
        b = f"{pbx.row_time(row, 'start')}–{pbx.row_time(row, 'finish')}"
        if a != b or str(prev.get("wday_start")) != str(row.get("wday_start")) \
                or str(prev.get("wday_finish")) != str(row.get("wday_finish")):
            out.append(f"Giờ tổng đài {pbx.row_days(prev)} {a} → {pbx.row_days(row)} {b}")
    for rid, row in (old.get("rows") or {}).items():
        if rid not in (new.get("rows") or {}):
            out.append(f"Giờ tổng đài: dòng {pbx.row_days(row)} {pbx.row_time(row, 'start')}–{pbx.row_time(row, 'finish')} "
                       "đã bị xóa")
    return out


CHECK_VALA_OPTIONS = ("Gửi mọi lượt (kể cả không thay đổi)", "Chỉ khi có thay đổi / lỗi", "Không gửi")


def _check(ctx, p, day) -> tuple:
    """Rà soát: đọc lại 2 server, so với lần cấu hình / rà soát trước -> GHI LOG thay đổi (vd có người sửa tay) + gửi Vala
    cho quản trị (Người nhận Vala) + người chạy: không thay đổi -> tin ngắn; có thay đổi / lỗi -> tin chi tiết để vào
    kiểm tra (anh HuyLV 27/10). Không sửa lại gì; chỉ lỗi (server không đọc được, chưa Apply) mới 🔔"""
    import duty_auto

    _check_pbx(p)
    names = _sml_names(_staff(ctx))
    state = load_state(ctx.group_id)
    watch = state.get("watch") if (state.get("watch") or {}).get("day") == day.isoformat() else None
    found, fresh, errors = [], False, []
    reads = {}

    def work(s):
        reads[s.base] = _read_server(s, p)
        if s.pending_apply():
            errors.append(f"{s.name}: còn thay đổi đã lưu nhưng CHƯA Apply Config (nút Apply Config đang đỏ) – vào trang "
                          "tổng đài bấm Apply.")
            ctx.log(f"[{s.name}] [!] Còn thay đổi CHƯA Apply Config.")
    now = datetime.datetime.now().strftime("%H:%M")
    ctx.log(f"===== RÀ SOÁT TỔNG ĐÀI lúc {now} (chỉ đọc, không sửa gì) =====")
    ctx.log("Bước 1/2 – Đọc hàng đợi + giờ tổng đài trên từng server, so với lần tool cấu hình / rà soát trước:")
    try:
        _for_each_server(ctx, p, False, False, work)
    except InterruptedError:
        raise
    except Exception as exc:
        errors.append(f"Không đọc được tổng đài: {str(exc).splitlines()[0][:200]}")
        ctx.log(f"   [!] {errors[-1]}")
    for base in p["servers"]:
        if base not in reads and not any(base.split("//")[-1].split(".")[0] in e for e in errors):
            errors.append(f"{base.split('//')[-1]}: chưa đọc được (lỗi đăng nhập / mạng?).")
    for base, seen in reads.items():
        name = base.split("//")[-1].split(".")[0]
        old = ((watch or {}).get("servers") or {}).get(base)
        if not old:
            ctx.log(f"[{name}] Hôm nay chưa có mốc để so – ghi lại hiện trạng, lần rà soát sau sẽ so với lần này.")
            fresh = True
            continue
        diff = _diff_server(old, seen, names)
        if not diff:
            ctx.log(f"[{name}] ✔ Không ai sửa – giống lúc {old.get('at')} ({old.get('by')}).")
        else:
            ctx.log(f"[{name}] [!] CÓ NGƯỜI SỬA so với lúc {old.get('at')} ({old.get('by')}):")
        for line in diff:
            ctx.log(f"      • {line}")
            found.append({"at": now, "server": name, "text": line, "since": old.get("at")})
    state = load_state(ctx.group_id)
    watch = state.get("watch") if (state.get("watch") or {}).get("day") == day.isoformat() else {"day": day.isoformat()}
    for base, seen in reads.items():
        watch.setdefault("servers", {})[base] = {**seen, "at": now, "by": "rà soát"}
    state["watch"] = watch
    if found:
        state["watch_changes"] = ((state.get("watch_changes") or []) + [{**f, "day": day.isoformat()} for f in found])[-100:]
    save_state(ctx.group_id, state)
    if found:
        summary = f"Rà soát {now}: phát hiện {len(found)} thay đổi so với lần trước (xem log)."
    else:
        summary = f"Rà soát {now}: " + ("đã ghi hiện trạng làm mốc so sánh." if fresh else "không thay đổi.")
    if errors:
        summary += f" {len(errors)} lỗi."
    # ---- Bước 2: gửi Vala
    mode = str(ctx.cfg.get("duty_check_vala") or CHECK_VALA_OPTIONS[0])
    bad = bool(found or errors)
    ctx.log("Bước 2/2 – Gửi Vala:")
    if mode.startswith("Không") or (mode.startswith("Chỉ") and not bad):
        ctx.log("   • Không gửi (" + ("tab Cấu hình chọn 'Không gửi'" if mode.startswith("Không") else
                                    "không có thay đổi / lỗi – tab Cấu hình chọn 'Chỉ khi có thay đổi / lỗi'") + ").")
        return summary, []
    head = f"[Rà soát tổng đài] {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m} lúc {now}"
    if not bad:
        lines = [f"{head}: ✔ Không có thay đổi"
                 + (" (lượt đầu – đã ghi hiện trạng làm mốc so sánh)." if fresh else
                    f" so với lần trước ({', '.join(sorted({str(((watch or {}).get('servers') or {}).get(b, {}).get('at') or '?') for b in reads}))}).")]
    else:
        lines = [f"{head}: ⚠ CÓ THAY ĐỔI / LỖI – vào kiểm tra, xử lý:"]
        for f in found:
            lines.append(f"• [{f['server']}] {f['text']} (so với lúc {f['since']})")
        for e in errors:
            lines.append(f"• [LỖI] {e}")
        lines.append("Tool KHÔNG tự sửa lại. Xem log lượt rà soát" + (f" #{ctx.run_id}" if getattr(ctx, "run_id", None) else "")
                     + " / tab 📅 Hôm nay & sắp tới của 'Tự động cấu hình trực'.")
    problems = []
    try:
        _send_vala(ctx, "\n".join(lines), with_runner=True)
    except InterruptedError:
        raise
    except Exception as exc:
        problems.append(f"Chưa gửi được Vala rà soát: {str(exc).splitlines()[0][:200]}")
    return summary, problems + (errors if bad else [])


def _send_vala(ctx, message, with_runner=False):
    """Gửi Vala cho 'Người nhận Vala' (tab Cấu hình) – with_runner: thêm cả người chạy (acc của lượt / lịch hẹn giờ)"""
    from task_bao_cao_ngay import send_via_vala
    from web.tasks import vala_recipients

    to = [x.strip() for x in (vala_recipients(ctx, "duty_vala_recipients") or "").split(";") if x.strip()]
    if with_runner and ctx.user_acc and ctx.user_acc.lower() not in {x.lower() for x in to}:
        to.append(ctx.user_acc)
    ctx.log(f"   • Gửi tới: {', '.join(to) or ctx.user_acc}")
    for line in message.splitlines():
        ctx.log(f"     | {line}")
    send_via_vala(message, ctx.user_acc, ctx.user_pwd, "; ".join(to) or None, ctx.log, ctx.stop_event, ctx.pause_event)


def _mark_pending(group_id, what, day):
    state = load_state(group_id)
    pending = state.get("pending_restore") or {"since": day.isoformat(), "what": []}
    pending["what"] = list(dict.fromkeys(pending.get("what", []) + [what]))[-20:]
    state["pending_restore"] = pending
    save_state(group_id, state)


# ------------------------------------------------------------------ các thao tác
def _ongoing_extended(ctx, p, now) -> tuple:
    """Bấm tay 'Trả về bình thường': đọc lịch CCS hôm nay, ca kéo dài ĐANG trực (hoặc sắp bắt đầu trong N phút)
    -> (danh sách ca, lỗi). Không đọc được CCS -> ([], câu lỗi)"""
    import duty_auto

    before = int(ctx.cfg.get("duty_minutes_before") or 30)
    try:
        shifts = duty_auto.extended_shifts(_ccs_roster(ctx, now.date()), p["normal_rows"], now.date(), _staff(ctx))
    except Exception as exc:
        return [], str(exc).splitlines()[0][:200]
    hm = now.strftime("%H:%M")
    return [x for x in shifts if duty_auto.event_time(x["start"], before) <= hm <= x["end"]], ""


def _restore(ctx, p, steps, reason="", check_ccs=False) -> str:
    """check_ccs (bấm tay): đang có ca kéo dài trên lịch CCS -> giữ giờ nới + SML người trực ca đó, chỉ trả phần còn lại"""
    import duty_auto

    _check_pbx(p, need_normal=True)
    real = _real(steps, "restore")
    dry = not real
    _title(ctx, "TRẢ TỔNG ĐÀI VỀ BÌNH THƯỜNG", steps, ("restore",))
    ctx.log(f"Đưa hàng đợi {', '.join(p['queues'])} + giờ tổng đài về cấu hình bình thường đã lưu ở tab Cấu hình → "
            f"Tổng đài {reason}".rstrip() + ".")
    keep_rows, keep_smls, skip_tg = {}, [], False
    if check_ccs:
        now = datetime.datetime.now()
        ctx.log("Kiểm tra trước: lịch trực CCS hôm nay có ca kéo dài ĐANG trực không (để không thu giờ tổng đài giữa ca):")
        ongoing, err = _ongoing_extended(ctx, p, now)
        close = _close_time(p, now.date(), [])
        if err:
            if now.strftime("%H:%M") >= duty_auto.event_time(close, 60):
                skip_tg = True
                ctx.log(f"   [!] Không đọc được lịch CCS ({err}) và đã gần / quá giờ đóng tổng đài {close} → GIỮ NGUYÊN giờ "
                        "tổng đài cho an toàn, chỉ trả hàng đợi.")
            else:
                ctx.log(f"   [!] Không đọc được lịch CCS ({err}) – đang ban ngày (trước {close}) nên vẫn trả bình thường.")
        elif not ongoing:
            ctx.log("   • Không có ca kéo dài đang trực → trả về bình thường toàn bộ.")
        for x in ongoing:
            end = max(keep_rows.get(x["row_id"], "00:00"), x["end"])
            keep_rows[x["row_id"]] = end
            keep_smls += [sml for sml in duty_auto.smls_of(x["p1"] + x["p2"], _staff(ctx)) if sml not in keep_smls]
            ctx.log(f"   • ĐANG trực {x['label']} {x['start']}–{x['end']} ({_who(x['p1'] + x['p2'], _staff(ctx))}) → GIỮ giờ "
                    f"tổng đài tới {end} và SML những người này trong hàng đợi; sáng mai lượt hẹn giờ trả nốt.")

    def work(s):
        for q in p["queues"]:
            normal = [str(x) for x in p["normal_queues"].get(q) or []]
            if normal:
                s.write_queue(q, normal + [x for x in keep_smls if x not in normal])
            else:
                ctx.log(f"[{s.name}] [!] Chưa lưu danh sách bình thường của hàng đợi {q} – bỏ qua hàng đợi này.")
        for q, smls in ((load_state(ctx.group_id).get("tet_backup") or {}).get(s.base) or {}).items():
            ctx.log(f"[{s.name}] Hàng đợi Tết {q}: trả về danh sách trước khi tool sửa ({len(smls)} người).")
            s.write_queue(q, list(smls))
        if p["timegroup"] and p["normal_rows"] and not skip_tg:
            rows = {rid: {k: row[k] for k in ("hour_start", "minute_start", "hour_finish", "minute_finish") if k in row}
                    for rid, row in p["normal_rows"].items()}
            for rid, end in keep_rows.items():
                if rid in rows:
                    rows[rid]["hour_finish"], rows[rid]["minute_finish"] = end.split(":")
            s.write_timegroup(p["timegroup"], rows)
        _remember(ctx, s, p, datetime.date.today(), "trả về bình thường" + (" – chạy thử, chưa đổi" if dry else ""))
    _for_each_server(ctx, p, real, real, work)
    if not dry:
        state = load_state(ctx.group_id)
        state.pop("pending_restore", None)
        state.pop("tet_backup", None)
        save_state(ctx.group_id, state)
        if keep_rows or keep_smls or skip_tg:
            _mark_pending(ctx.group_id, "ca kéo dài đang trực lúc bấm tay trả về bình thường", datetime.date.today())
    return ("Trả tổng đài về bình thường" + (" – chạy thử, chưa lưu" if dry else " – xong")
            + (" (giữ giờ nới / SML cho ca kéo dài đang trực)" if keep_rows or keep_smls else "")
            + (" (giữ nguyên giờ tổng đài – không đọc được lịch CCS)" if skip_tg else ""))


def _day_roster(ctx, day):
    """(roster_cfg, cells, work) của lịch ĐÃ CHỐT ngày 'day'; chưa chốt -> None"""
    import task_xep_lich as xl

    cfg = xl.load_cfg()
    rec = xl.load_done().get(day.isoformat())
    if not rec:
        return None
    kind = xl.day_kind(day)
    cells = {(day.isoformat(), s["id"]): list(rec.get(s["id"], [])) for s in cfg["shifts"] if s["days"] in (kind, "hol")}
    work = {xl.work_key(a, day.isoformat(), sid): xl._saved_work(w)
            for sid, m in (rec.get("_work") or {}).items() for a, w in m.items()}
    return cfg, cells, work


def _session(ctx, p, steps, day, key) -> tuple:
    import duty_auto

    name = SESSION_NAMES.get(key, key)
    roster = _day_roster(ctx, day)
    hol = bool(roster) and duty_auto.roster_kind(roster[0], roster[1], day) == "hol"
    if day.weekday() < 5 and not hol:
        raise ValueError(f"{day:%d/%m/%Y} là {duty_auto.WEEKDAY_NAMES[day.weekday()]} – 'Cấu hình 1 buổi' chỉ dùng cho Thứ 7 / "
                         "Chủ nhật / ngày lễ đã chốt lịch lễ. Chọn lại ô Ngày (vd Thứ 7 sắp tới).")
    if roster is None:
        raise ValueError(f"Lịch {day:%d/%m/%Y} CHƯA ✔ Chốt ở Xếp lịch – không cấu hình được. Chốt lịch rồi chạy lại.")
    cfg, cells, work = roster
    staff = _staff(ctx)
    if hol:
        steps = _hol_steps(steps)
        p = _day_pbx(ctx, p, day, True)
        if p.get("tet_queues"):
            ctx.log(f"[i] Ngày Tết: làm cả hàng đợi Tết {', '.join(p['tet_queues'])} cùng hàng đợi thường.")
    key, plan = _find_session(duty_auto.session_plan(cfg, cells, work, day, staff), key)
    if not plan:
        return f"{day:%d/%m}: lịch đã chốt không có mốc {name} – không cần cấu hình.", []
    problems = []
    ccs_part = bool(plan.get("pm_rows")) and _on(steps, "ccs")
    w59_part = _on(steps, "w59") and bool(plan.get("w59") or plan.get("goi_pm") or plan.get("w59_close"))
    afternoon = ccs_part or w59_part
    n_steps = 2 + ccs_part + w59_part
    mode = "overwrite" if str(ctx.cfg.get("duty_queue_mode") or "").lower().startswith("ghi") else "add"
    if plan.get("add_only"):
        mode = "add"            # mốc lúc 1 ca hết: không có ca mới bắt đầu -> chỉ thêm, không gỡ ai
    _title(ctx, f"MỐC {plan['label'].upper()} ({_when(plan)}) – {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m/%Y}",
           steps, ("ss",) + (("ccs",) if ccs_part else ()) + (("w59",) if w59_part else ()))
    dry = not _real(steps, "ss")
    ctx.log(f"Bước 1/{n_steps} – Đọc lịch đã ✔ Chốt ở Xếp lịch trực ({_when(plan)}):")
    _log_present(ctx, plan, staff)
    ctx.log(f"   • Người Nghe ({len(plan['nghe'])}): {_who(plan['nghe'], staff)} → thêm vào hàng đợi nếu chưa có")
    if plan.get("back"):
        ctx.log(f"   • {', '.join(plan['back'])}: lúc trước chỉ còn 1 người nên được thêm Nghe; nay có người khác vào ca → "
                "trả về đúng việc được phân (gỡ khỏi hàng đợi).")
    if plan.get("add_only"):
        ctx.log(f"   • Không có ca mới bắt đầu ({_when(plan)}): CHỈ THÊM, không gỡ ai.")
    else:
        ctx.log(f"   • Phòng 1 có làm nhưng KHÔNG Nghe ({len(plan['not_nghe_p1'])}): {_who(plan['not_nghe_p1'], staff)} "
                "→ gỡ khỏi hàng đợi nếu đang có")
        ctx.log("   • Người không trực lúc này: " + ("giữ nguyên trong hàng đợi (chế độ Thêm)." if mode == "add" else
                                                   "Phòng 1 cũng bị gỡ (chế độ Ghi đè); SML phòng khác giữ nguyên."))
    _compare_ccs(ctx, cfg, cells, work, day, plan, staff)
    nghe_smls = duty_auto.smls_of(plan["nghe"], staff)
    missing = [a for a in plan["nghe"] if not duty_auto.smls_of([a], staff)]
    if missing:
        ctx.log(f"   • Bỏ qua (chưa có SML trong Nhân sự – chỉ ghi log): {', '.join(missing)}")
    remove_smls = duty_auto.smls_of(plan["not_nghe_p1"], staff)
    tally = {"add": set(), "remove": set()}
    ctx.log(f"Bước 2/{n_steps} – Hàng đợi {' + '.join(p['queues'])} trên {len(p['servers'])} server tổng đài:")
    if _on(steps, "ss"):
        _check_pbx(p)
        p1 = _p1_smls(staff)

        def work_q(s):
            _backup_tet(ctx, s, p, _real(steps, "ss"))
            for q in p["queues"]:
                current = s.read_queue(q)
                target = duty_auto.queue_target(current, nghe_smls, remove_smls, p1, mode, nghe_smls)
                tally["add"].update(x for x in target if x not in current)
                tally["remove"].update(x for x in current if x not in target)
                s.write_queue(q, target)
            _remember(ctx, s, p, day, f"mốc {plan['start']} {plan['label']}" + (" – chạy thử, chưa đổi" if dry else ""))
        _for_each_server(ctx, p, _real(steps, "ss"), False, work_q)
        if not dry:
            _mark_pending(ctx.group_id, f"hàng đợi mốc {plan['start']} {plan['label']} {day:%d/%m}", day)
            _schedule_verify(ctx, day, f"mốc {plan['start']} {plan['label']}")
    else:
        ctx.log("   • Mục 1 đang Tắt ở tab Cấu hình – không đổi hàng đợi.")
    if afternoon:
        problems += _afternoon_ccs(ctx, plan, day, steps, ccs_part, w59_part, n_steps)
    names = _sml_names(staff)
    import pbx

    ctx.log("===== KẾT QUẢ" + (" (CHẠY THỬ – chưa lưu gì)" if dry else "") + " =====")
    ctx.log(f"   • Hàng đợi: {'sẽ ' if dry else ''}thêm {pbx.fmt_smls(sorted(tally['add']), names)} · "
            f"{'sẽ ' if dry else ''}gỡ {pbx.fmt_smls(sorted(tally['remove']), names)}")
    summary = (f"Mốc {plan['start']} {plan['label']} {day:%d/%m}" + (" (hàng đợi chạy thử)" if dry else "") +
               f": {'sẽ ' if dry else ''}thêm {len(tally['add'])}, gỡ {len(tally['remove'])} SML hàng đợi")
    return summary, problems


def _log_present(ctx, plan, staff):
    """Log: từng người đang trực lúc mốc (ca, việc được phân) + quy tắc Work 59 áp dụng ở mốc này"""
    present = plan.get("present")
    if present is None:
        ctx.log(f"   • Đang trực lúc {plan['start']}: {_who(plan.get('people') or [], staff)}")
        return
    ctx.log(f"   • Đang trực lúc {plan['start']} ({len({x['acc'].lower() for x in present})} người):")
    for x in present:
        ctx.log(f"      – {_who([x['acc']], staff)} · {x['shift']} · {x['role']}"
                + (" (ca tối – hàng đợi / Work 59 theo mục 4, 4a)" if x.get("evening") else ""))
    if plan.get("rule"):
        ctx.log(f"   • Quy tắc Work 59: {plan['rule']}.")


def _compare_ccs(ctx, roster_cfg, cells, work, day, plan, staff):
    """Đối chiếu lịch đã chốt của buổi với lịch trực CCS (từng dòng ca) – CHỈ GHI LOG, không thêm / bớt ai
    (anh HuyLV chốt 26/10). Chỉ so người Phòng 1 (lịch đã chốt chỉ có Phòng 1). 'Đáng ra có trên CCS' tính đúng như lúc
    Xếp lịch nhập CCS (xl.push_items: bỏ ca không nhập CCS như hành chính sáng Thứ 7, người cả ngày sáng Gọi đi...)"""
    import task_xep_lich as xl

    ctx.log("   • Đối chiếu lịch trực CCS (chỉ ghi log, KHÔNG thêm / bớt ai theo CCS):")
    try:
        ccs = _ccs_roster(ctx, day)
    except Exception as exc:
        ctx.log(f"      [!] Không đọc được lịch CCS ({str(exc).splitlines()[0][:150]}) – bỏ qua đối chiếu.")
        return
    p1 = {str(x.get("acc", "")).lower(): x.get("acc") for x in staff if x.get("dept", "p1") == "p1"}
    by_row = {}
    mine = {}
    for sid in plan.get("shifts") or []:
        shift = next((x for x in roster_cfg.get("shifts", []) if x["id"] == sid), None)
        if shift and shift.get("ccs_row") and shift.get("push", True):
            by_row.setdefault(shift["ccs_row"], set())
            mine[(day.isoformat(), sid)] = list(cells.get((day.isoformat(), sid)) or [])
    items, _notes = xl.push_items(roster_cfg, mine, work)
    for it in items:
        by_row.setdefault(it["row"], set()).update(a.lower() for a in it["accs"])
    will_add = {a.lower() for r in plan.get("pm_rows") or [] for a in r["accs"]}       # tool tự thêm vào ca Chiều CCS
    same = True
    for row, fin in by_row.items():
        on_ccs = {a.lower() for r in ccs if r["label"] == row for a in r.get("accs") or [] if a.lower() in p1}
        only_ccs = sorted(on_ccs - fin)
        only_fin = sorted(a for a in fin - on_ccs if a not in will_add)
        if not only_ccs and not only_fin:
            continue
        same = False
        ctx.log(f"      ⚠ {row}:")
        if only_ccs:
            ctx.log(f"         – CÓ trên CCS nhưng KHÔNG có trong lịch đã chốt: {', '.join(p1[a] for a in only_ccs)} "
                    "(đổi ca trên CCS mà chưa chốt lại?)")
        if only_fin:
            ctx.log(f"         – CÓ trong lịch đã chốt nhưng KHÔNG có trên CCS: {', '.join(p1.get(a, a) for a in only_fin)}")
        ctx.log("         ⇒ Tool vẫn làm theo lịch đã chốt. Nếu CCS mới đúng: sửa + ✔ Chốt lại lịch ở Xếp lịch.")
    if same:
        ctx.log("      ✔ Khớp lịch đã chốt" + (" (người Nghe ca Chiều tool sẽ tự thêm lên CCS ở bước sau)." if will_add else "."))


def _compare_finalized(ctx, day, ccs_label, ccs_p1):
    """Ca kéo dài: người Phòng 1 của dòng ca trên lịch CCS so với lịch đã chốt ở Xếp lịch – CHỈ GHI LOG
    (vẫn làm theo CCS vì CCS có cả Phòng 2; anh HuyLV chốt 26/10)"""
    roster = _day_roster(ctx, day)
    if roster is None:
        ctx.log("      • Đối chiếu lịch đã chốt: ngày này chưa ✔ Chốt lịch – bỏ qua (làm theo CCS).")
        return
    cfg, cells, _work = roster
    sids = [x["id"] for x in cfg.get("shifts", []) if x.get("ccs_row") == ccs_label]
    if not sids:
        ctx.log("      • Đối chiếu lịch đã chốt: ca này không có trong Xếp lịch – bỏ qua (làm theo CCS).")
        return
    fin = [a for sid in sids for a in cells.get((day.isoformat(), sid)) or []]
    only_ccs = [a for a in ccs_p1 if a.lower() not in {f.lower() for f in fin}]
    only_fin = [a for a in fin if a.lower() not in {c.lower() for c in ccs_p1}]
    if not only_ccs and not only_fin:
        ctx.log("      • Đối chiếu lịch đã chốt: ✔ khớp (Phòng 1).")
        return
    ctx.log("      ⚠ Đối chiếu lịch đã chốt (Phòng 1) – chỉ ghi log, vẫn làm theo lịch CCS:")
    if only_ccs:
        ctx.log(f"         – CÓ trên CCS nhưng KHÔNG có trong lịch đã chốt: {', '.join(only_ccs)}")
    if only_fin:
        ctx.log(f"         – CÓ trong lịch đã chốt nhưng KHÔNG có trên CCS: {', '.join(only_fin)}")


def _afternoon_ccs(ctx, plan, day, steps, ccs_part, w59_part, n) -> list:
    """Phần CCS của 1 mốc: ca Chiều bắt đầu -> thêm người Nghe vào dòng ca Chiều trên CCS; mở Work 59 cho người Nghe Phòng 1
    đang trực (lúc đó có người Gọi đi -> không mở)"""
    import task_xep_lich as xl
    from playwright.sync_api import sync_playwright

    problems = []
    w59, why = _w59_people(plan)
    with sync_playwright() as pw:
        browser, page = xl.open_ccs_session(pw, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
        try:
            if ccs_part:
                ctx.log(f"Bước 3/{n} – CCS: thêm người Nghe vào dòng ca chiều của lịch trực:")
                items = [{"date": day, "row": r["row"], "dist": r["dist"], "accs": r["accs"]} for r in plan["pm_rows"]]
                for it in items:
                    ctx.log(f"   • Dòng '{it['row']}': thêm {', '.join(it['accs'])} (ai đã có thì bỏ qua)")
                if not _real(steps, "ccs"):
                    ctx.log("   ⇒ CHƯA GHI lên CCS (mục 2 đang Chạy thử).")
                else:
                    for it, st in xl.push_to_ccs(page, items, ctx.log, ctx.stop_event):
                        if st.startswith("LỖI"):
                            problems.append(f"CCS ca chiều {it['row']}: {st}")
                    if not problems:
                        ctx.log("   ⇒ ✔ Đã ghi lên CCS.")
            if not w59_part:
                return problems
            ctx.log(f"Bước {n}/{n} – Work 59 lúc {plan['start']} (theo quy tắc ở Bước 1): {plan.get('rule') or ''}")
            label = "mục L3" if steps.get("_hol") else "mục 3"
            if plan.get("w59_close"):
                problems += _close_w59(ctx, page, plan["w59_close"], _real(steps, "w59"), label)
            if why:
                ctx.log(f"   • Không mở: {why}.")
            elif not w59:
                ctx.log("   • Không có ai cần mở.")
            else:
                problems += _open_w59(ctx, page, w59, _real(steps, "w59"), label)
        finally:
            browser.close()
    return problems


def _open_w59(ctx, page, accs, real, step_label) -> list:
    """Mở nhận việc Work 59 (100%) cho accs + ghi lại để sáng hôm sau Báo cáo đầu ngày ngắt 0% + chia hồ sơ cho acc ca
    ngày (acc ca ngày vốn nhận việc hằng ngày -> không ghi lại). real=False -> chỉ ghi log. Trả về các vấn đề"""
    daily = {str(a).lower() for a in ctx.cfg.get("daily_day_accs") or []}
    keep = [a for a in accs if a.lower() in daily]
    rec = [a for a in accs if a.lower() not in daily]
    ctx.log(f"   • Mở nhận việc: {', '.join(accs)}")
    if rec:
        ctx.log(f"   • Ghi lại để sáng hôm sau Báo cáo đầu ngày ngắt về 0% + chia hồ sơ: {', '.join(rec)}")
    if keep:
        ctx.log(f"   • Không ghi lại (là Acc CA NGÀY, hôm sau vẫn nhận việc bình thường): {', '.join(keep)}")
    if not real:
        ctx.log(f"   ⇒ CHƯA ĐỔI trên CCS ({step_label} đang Chạy thử).")
        return []
    from task_chuyen_viec_59 import enable_receiving

    frame = page.frame_locator('iframe[name="pnlcontent"]')
    done = enable_receiving(page, frame, accs, ctx.log, ctx.stop_event, ctx.pause_event, percent="100")
    opened = [a for a, ok in done.items() if ok and a.lower() not in daily]
    failed = [a for a, ok in done.items() if not ok]
    if opened:
        state = load_state(ctx.group_id)
        prev = (state.get("w59_opened") or {}).get("accs") or []
        state["w59_opened"] = {"accs": list(dict.fromkeys(prev + opened)), "at": datetime.date.today().isoformat()}
        save_state(ctx.group_id, state)
    ctx.log(f"   ⇒ ✔ Đã mở: {', '.join(a for a, ok in done.items() if ok) or 'không ai'}"
            + (f" · [!] chưa mở được: {', '.join(failed)}" if failed else "")
            + (f" · đã ghi lại: {', '.join(opened)}" if opened else ""))
    return [f"Chưa mở được nhận việc Work 59 cho {a} – kiểm tra tay." for a in failed]


def _close_w59(ctx, page, accs, real, step_label) -> list:
    """Có người được phân Gọi đi vào ca -> ngắt nhận việc Work 59 (0%) người đã mở trước đó. Acc ca ngày (vốn nhận việc
    hằng ngày) không ngắt. Vẫn giữ ghi lại w59_opened -> sáng hôm sau Báo cáo đầu ngày chia hồ sơ như cũ"""
    daily = {str(a).lower() for a in ctx.cfg.get("daily_day_accs") or []}
    cut = [a for a in accs if a.lower() not in daily]
    keep = [a for a in accs if a.lower() in daily]
    ctx.log(f"   • Có người Gọi đi vào ca → NGẮT nhận việc Work 59 (0%): {', '.join(cut) or 'không ai'}"
            + (f" · không ngắt acc ca ngày: {', '.join(keep)}" if keep else ""))
    if not cut:
        return []
    if not real:
        ctx.log(f"   ⇒ CHƯA ĐỔI trên CCS ({step_label} đang Chạy thử).")
        return []
    from task_chuyen_viec_59 import enable_receiving

    frame = page.frame_locator('iframe[name="pnlcontent"]')
    done = enable_receiving(page, frame, cut, ctx.log, ctx.stop_event, ctx.pause_event, percent="0")
    failed = [a for a, ok in done.items() if not ok]
    ctx.log(f"   ⇒ ✔ Đã ngắt: {', '.join(a for a, ok in done.items() if ok) or 'không ai'}"
            + (f" · [!] chưa ngắt được: {', '.join(failed)}" if failed else ""))
    return [f"Chưa ngắt được nhận việc Work 59 cho {a} – kiểm tra tay." for a in failed]


def _ccs_roster(ctx, day):
    import task_kiem_tra_tldu as tl

    return tl.fetch_ccs_roster(day, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)


def _extended(ctx, p, steps, day, label=None) -> tuple:
    import duty_auto

    _check_pbx(p, need_normal=True)
    staff = _staff(ctx)
    real = _real(steps, "ext")
    dry = not real
    w59_on = _on(steps, "ext59")
    n_steps = 3 if w59_on else 2
    _title(ctx, f"CA KÉO DÀI – {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m/%Y}", steps,
           ("ext", "ext59") if w59_on else ("ext",))
    ctx.log(f"Bước 1/{n_steps} – Đọc lịch trực CCS, so với giờ tổng đài bình thường:")
    roster = _ccs_roster(ctx, day)
    for line in duty_auto.explain_extended(roster, p["normal_rows"], day, staff):
        ctx.log(line if line.startswith("   ") else f"   • {line}")
    shifts = duty_auto.extended_shifts(roster, p["normal_rows"], day, staff)
    if label:
        shifts = [x for x in shifts if x["label"] == label] or shifts
    if not shifts:
        ctx.log("===== KẾT QUẢ: không có ca kéo dài cần xử lý – không đổi gì =====")
        return f"{day:%d/%m}: không có ca kéo dài (mọi ca trực CCS đều trong giờ tổng đài) – không cần nới.", []
    problems = []
    add = []
    for x in shifts:
        ctx.log(f"   ⇒ Xử lý {x['label']} {x['start']}–{x['end']}: Phòng 1 {_who(x['p1'], staff)} · "
                f"Phòng 2 {_who(x['p2'], staff)}")
        _compare_finalized(ctx, day, x["label"], x["p1"])
        add += duty_auto.smls_of(x["p1"] + x["p2"], staff)
        missing = [a for a in x["p1"] + x["p2"] if not duty_auto.smls_of([a], staff)]
        # acc chưa có trong Nhân sự / chưa có SML = Phòng 2 / công ty khác -> bỏ qua, chỉ ghi log (anh HuyLV 27/10)
        if missing:
            ctx.log(f"      • Bỏ qua (chưa có SML trong Nhân sự): {', '.join(missing)}")
        if x.get("unknown"):
            ctx.log(f"      • Bỏ qua (không có trong Nhân sự – Phòng 2 / công ty khác): {', '.join(x['unknown'])}")
    end = max(x["end"] for x in shifts)
    row_id = shifts[0]["row_id"]
    hroster = _day_roster(ctx, day)
    p = _day_pbx(ctx, p, day, bool(hroster) and duty_auto.roster_kind(hroster[0], hroster[1], day) == "hol")
    hh, mm = end.split(":")
    ctx.log(f"Bước 2/{n_steps} – Tổng đài ({len(p['servers'])} server): nới giờ kết thúc {shifts[0]['normal_finish']} → {end} "
            "+ thêm SML người trực vào hàng đợi:")

    def work_x(s):
        _backup_tet(ctx, s, p, real)
        for q in p["queues"]:
            current = s.read_queue(q)
            s.write_queue(q, duty_auto.queue_target(current, add, [], set(), "add"))
        if p["timegroup"]:
            s.write_timegroup(p["timegroup"], {row_id: {"hour_finish": hh, "minute_finish": mm}})
        _remember(ctx, s, p, day, f"ca kéo dài tới {end}" + (" – chạy thử, chưa đổi" if dry else ""))
    _for_each_server(ctx, p, real, real, work_x)
    if not dry:
        _mark_pending(ctx.group_id, f"ca kéo dài tới {end} ngày {day:%d/%m}", day)
        _schedule_verify(ctx, day, f"ca kéo dài tới {end}")
    w59 = []
    if w59_on:
        people = {str(a.get("acc", "")).lower(): a for a in staff}
        w59 = list(dict.fromkeys(a for x in shifts for a in x["p1"]
                                 if (people.get(a.lower()) or {}).get("dept", "p1") == "p1"))
        ctx.log("Bước 3/3 – Work 59: mở nhận việc 100% cho người trực ca tối Phòng 1:")
        if not w59:
            ctx.log("   • Ca tối không có ai Phòng 1 – không cần mở.")
        else:
            problems += _extended_w59(ctx, w59, _real(steps, "ext59"))
    ctx.log("===== KẾT QUẢ" + (" (CHẠY THỬ – chưa lưu gì)" if dry else "") + " =====")
    ctx.log(f"   • Giờ tổng đài {'sẽ ' if dry else ''}tới {end}; hàng đợi {'sẽ ' if dry else ''}thêm "
            f"{_who([a for x in shifts for a in x['p1'] + x['p2']], staff)}")
    if w59:
        ctx.log(f"   • Work 59: {'sẽ ' if not _real(steps, 'ext59') else ''}mở nhận việc cho {', '.join(w59)}")
    ctx.log("   • Sáng mai lượt hẹn giờ buổi sáng trả giờ tổng đài + hàng đợi về bình thường"
            + ("; Báo cáo đầu ngày (08:00) ngắt Work 59 + chia hồ sơ cho acc ca ngày." if w59 else "."))
    return f"Ca kéo dài {day:%d/%m}" + (" (chạy thử)" if dry else "") + \
        f": giờ tổng đài tới {end}, thêm {len(add)} SML", problems


def _holiday_hours(ctx, p, steps, day) -> tuple:
    """Ngày lễ: giờ mở tổng đài theo giờ các ca của lịch lễ đã chốt (vd Ca 3 lễ 8h + Ca 4 lễ 21h -> 08:00–20:59) – sửa
    dòng nhóm giờ của thứ đó; sáng hôm sau mục 5 trả về giờ bình thường. Ca kéo dài (mục 4) vẫn nới giờ kết thúc sau đó"""
    import duty_auto
    import pbx

    _check_pbx(p, need_normal=True)
    real = _real(steps, "hol_hours")
    dry = not real
    _title(ctx, f"GIỜ TỔNG ĐÀI NGÀY LỄ – {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m/%Y}", steps, ("hol_hours",))
    roster = _day_roster(ctx, day)
    if not roster or duty_auto.roster_kind(roster[0], roster[1], day) != "hol":
        return f"{day:%d/%m}: không có lịch trực lễ đã chốt – không đổi giờ tổng đài.", []
    if not p["timegroup"]:
        return f"{day:%d/%m}: chưa có mã nhóm giờ – không đổi giờ tổng đài.",             ["Giờ tổng đài ngày lễ: chưa nhập Mã nhóm giờ ở tab Cấu hình → Tổng đài."]
    hours = duty_auto.holiday_hours(roster[0], roster[1], day)
    row_id = next((rid for rid, row in p["normal_rows"].items() if pbx.row_covers(row, day.weekday())), None)
    if not hours or row_id is None:
        return f"{day:%d/%m}: không tính được giờ ca lễ / không có dòng nhóm giờ của thứ này – không đổi.", \
            [f"Giờ tổng đài ngày lễ {day:%d/%m}: không tính được (kiểm tra giờ ca lễ ở tab Ca trực / nhóm giờ ở Tổng đài)."]
    start, finish = hours
    normal = p["normal_rows"][row_id]
    ctx.log(f"Lịch lễ đã chốt: ca sớm nhất bắt đầu {start}, ca muộn nhất hết {duty_auto._hm(duty_auto._minutes(finish) + 1)} "
            f"→ giờ tổng đài {start}–{finish} (bình thường {pbx.row_time(normal, 'start')}–{pbx.row_time(normal, 'finish')}).")
    (hs, ms), (hf, mf) = start.split(":"), finish.split(":")

    def work(s):
        s.write_timegroup(p["timegroup"], {row_id: {"hour_start": hs, "minute_start": ms,
                                                    "hour_finish": hf, "minute_finish": mf}})
        _remember(ctx, s, p, day, f"giờ ngày lễ {start}–{finish}" + (" – chạy thử, chưa đổi" if dry else ""))
    _for_each_server(ctx, p, False, real, work)
    if not dry:
        _mark_pending(ctx.group_id, f"giờ tổng đài ngày lễ {day:%d/%m}", day)
        _schedule_verify(ctx, day, f"giờ ngày lễ {start}–{finish}")
    return f"Ngày lễ {day:%d/%m}: giờ tổng đài {'sẽ ' if dry else ''}là {start}–{finish}" + (" (chạy thử)" if dry else ""), []


def _holiday_event(p, roster, day, before):
    """Mốc đổi giờ tổng đài ngày lễ: trước giờ mở (sớm hơn trong giờ bình thường / giờ ca lễ) N phút"""
    import duty_auto
    import pbx

    hours = duty_auto.holiday_hours(roster[0], roster[1], day)
    if not hours:
        return None
    row = next((r for r in (p.get("normal_rows") or {}).values() if pbx.row_covers(r, day.weekday())), None)
    first = min(hours[0], pbx.row_time(row, "start")) if row else hours[0]
    return {"id": "hol:hours", "time": duty_auto.event_time(first, before),
            "label": f"giờ tổng đài ngày lễ {hours[0]}–{hours[1]}",
            "params": {"action": ACTIONS["holiday"], "day": day.isoformat()}}


def _extended_w59(ctx, accs, real, step_label="mục 4a", who="người trực ca tối") -> list:
    """Đăng nhập CCS, mở Work 59 cho người trực Phòng 1 (ca tối / Ca 4 từ 16:45). Lỗi CCS -> báo, không làm hỏng phần
    tổng đài đã xong"""
    import task_xep_lich as xl
    from playwright.sync_api import sync_playwright

    if not real:
        return _open_w59(ctx, None, accs, False, step_label)
    try:
        with sync_playwright() as pw:
            browser, page = xl.open_ccs_session(pw, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
            try:
                return _open_w59(ctx, page, accs, True, step_label)
            finally:
                browser.close()
    except InterruptedError:
        raise
    except Exception as exc:
        msg = f"Chưa mở được Work 59 cho {who} ({', '.join(accs)}): {str(exc).splitlines()[0][:150]} – mở tay."
        ctx.log(f"   [!] {msg}")
        return [msg]


def _ca4w59_time(ctx) -> str:
    return str(ctx.cfg.get("duty_ca4w59_time") or "16:45").strip() or "16:45"


def _ca4w59_people(rows, staff) -> tuple:
    """Người trực Ca 4 (lịch CCS) -> (acc Phòng 1 sẽ mở, [ghi chú người bỏ qua]). Phòng 2 / không có trong Nhân sự: không mở"""
    people = {str(x.get("acc", "")).lower(): x for x in staff}
    accs, skipped = [], []
    for r in rows:
        for a in r["accs"]:
            person = people.get(a.lower())
            if person and person.get("dept", "p1") == "p1":
                if a.lower() not in {x.lower() for x in accs}:
                    accs.append(a)
            else:
                skipped.append(f"{a} ({'Phòng 2' if person else 'không có trong Nhân sự'})")
    return accs, skipped


def _ca4_w59(ctx, steps, day, label=None) -> tuple:
    """Thứ 2-6 từ 16:45 CCS không chia việc cho NV Gọi nữa, chỉ chia cho NV trực Ca 4 (12h-21h) -> mở nhận việc Work 59
    (100%) cho người trực Ca 4 Phòng 1 (theo lịch CCS lúc chạy). KHÔNG ngắt ai. Acc đã mở được ghi lại -> sáng hôm sau
    Báo cáo đầu ngày ngắt về 0% + chia hồ sơ (như mục 4a)"""
    import duty_auto

    at = _ca4w59_time(ctx)
    real = _real(steps, "ca4w59")
    _title(ctx, f"MỞ WORK 59 CHO NGƯỜI TRỰC CA 4 TỪ {at} – {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m/%Y}", steps,
           ("ca4w59",))
    ctx.log(f"Thứ 2-6 từ {at} CCS không chia việc cho NV Gọi nữa, chỉ chia cho NV trực Ca 4 -> mở nhận việc Work 59 "
            "(100%) cho người trực Ca 4 thuộc Phòng 1. KHÔNG ngắt nhận việc của ai.")
    labels = {label} if label else _ca4_labels()
    ctx.log(f"Bước 1/2 – Đọc lịch trực CCS hôm nay ({', '.join(sorted(labels))}):")
    rows = [r for r in _ccs_roster(ctx, day) if r["label"] in labels and r.get("accs")]
    if not rows:
        ctx.log("   • Lịch CCS không có ai trong Ca 4 – không mở cho ai.")
        return f"{day:%d/%m} {at}: lịch CCS không có ai trực Ca 4 – không mở Work 59.", []
    staff = _staff(ctx)
    for r in rows:
        ctx.log(f"   • CCS {r['label']}: {_who(r['accs'], staff)}")
    accs, skipped = _ca4w59_people(rows, staff)
    if skipped:
        ctx.log(f"   • Không mở (không phải Phòng 1 – chỉ ghi log): {', '.join(skipped)}")
    if not accs:
        return f"{day:%d/%m} {at}: Ca 4 không có ai thuộc Phòng 1 – không mở Work 59.", []
    ctx.log("Bước 2/2 – Mở nhận việc Work 59 trên CCS:")
    problems = _extended_w59(ctx, accs, real, "mục 4b", "người trực Ca 4")
    verb = "đã mở" if real and not problems else "sẽ mở (chạy thử)" if not real else "mở (có lỗi, xem log)"
    return f"{day:%d/%m} {at}: {verb} Work 59 cho người trực Ca 4: {', '.join(accs)}.", problems


def _plan(ctx, p, steps, day) -> tuple:
    import duty_auto

    problems, lines = [], []
    state = load_state(ctx.group_id)
    pending = state.get("pending_restore")
    wd = duty_auto.WEEKDAY_NAMES[day.weekday()]
    dry = not any(v == "real" for v in steps.values())
    _title(ctx, f"LẬP KẾ HOẠCH – {wd} {day:%d/%m/%Y}", steps)
    ctx.log("Bước 1/3 – Hôm trước tool có đổi gì cần trả lại không:")
    if not pending:
        ctx.log("   • Không có gì cần trả lại.")
    elif not _on(steps, "restore"):
        ctx.log("   • Có thay đổi chờ trả lại nhưng mục 5 'trả lại buổi sáng' đang Tắt ở tab Cấu hình.")
    if pending and _on(steps, "restore"):
        try:
            lines.append(_restore(ctx, p, steps, f"(hôm trước tool đã đổi: {'; '.join(pending.get('what', []))})"))
        except Exception as exc:
            problems.append(f"Chưa trả lại được cấu hình bình thường: {str(exc).splitlines()[0][:200]}")
            ctx.log(f"[!] {problems[-1]}")
    before = int(ctx.cfg.get("duty_minutes_before") or 30)
    events, details = [], {}      # details: id mốc -> hàm(baseline) trả các dòng thao tác cụ thể
    roster = _day_roster(ctx, day)
    hol = bool(roster) and duty_auto.roster_kind(roster[0], roster[1], day) == "hol"
    ctx.log("Bước 2/3 – Lịch trực CCS hôm đó: ca kéo dài (hết sau giờ đóng tổng đài)"
            + (" + Ca 4 Thứ 2-6 (kiểm tra SML):" if day.weekday() < 5 and not hol else ":"))
    want_ext = _on(steps, "ext") and p["normal_rows"]
    want_ca4 = day.weekday() < 5 and _on(steps, "ca4") and not hol         # ngày lễ: theo các mốc ca lễ
    want_ca4w59 = day.weekday() < 5 and _on(steps, "ca4w59") and not hol
    if not _on(steps, "ext"):
        ctx.log("   • Mục 4 'ca tối' đang Tắt ở tab Cấu hình – bỏ qua.")
    elif not p["normal_rows"]:
        ctx.log("   • Chưa lưu giờ tổng đài bình thường (tab Cấu hình → Tổng đài) – không xét được ca kéo dài.")
    if want_ext or want_ca4 or want_ca4w59:
        try:
            ccs = _ccs_roster(ctx, day)
            if want_ext:
                for line in duty_auto.explain_extended(ccs, p["normal_rows"], day, _staff(ctx)):
                    ctx.log(line if line.startswith("   ") else f"   • {line}")
                for x in duty_auto.extended_shifts(ccs, p["normal_rows"], day, _staff(ctx)):
                    details[f"ext:{x['label']}"] = lambda base, x=x: _extended_actions(p, x, base, _staff(ctx),
                                                                                       _on(steps, "ext59"))
                    events.append({"id": f"ext:{x['label']}", "time": duty_auto.event_time(x["start"], before),
                                   "end": x["end"], "label": f"ca kéo dài {x['label']}",
                                   "params": {"action": ACTIONS["extended"], "day": day.isoformat(), "shift": x["label"]}})
            if want_ca4:
                labels = _ca4_labels()
                rows = [r for r in ccs if r["label"] in labels and r.get("accs")]
                if not rows:
                    ctx.log(f"   • Ca 4: lịch CCS hôm nay không có ai ({', '.join(sorted(labels))}).")
                for r in rows:
                    start = duty_auto._hm(duty_auto._minutes(r["start"]))
                    ctx.log(f"   • {r['label']} {start}: {', '.join(r['accs'])} → trước ca kiểm tra SML trong hàng đợi")
                    details[f"ca:{r['label']}"] = lambda base, r=r: _shift_actions(p, r, base, _staff(ctx))
                    events.append({"id": f"ca:{r['label']}", "time": duty_auto.event_time(start, before),
                                   "label": f"kiểm tra SML {r['label']}",
                                   "params": {"action": ACTIONS["shift"], "day": day.isoformat(), "shift": r["label"]}})
            if want_ca4w59:
                at = _ca4w59_time(ctx)
                rows = [r for r in ccs if r["label"] in _ca4_labels() and r.get("accs")]
                accs, skipped = _ca4w59_people(rows, _staff(ctx))
                if not rows:
                    ctx.log(f"   • Work 59 Ca 4 từ {at}: lịch CCS hôm nay không có ai trực Ca 4 – không mở.")
                else:
                    ctx.log(f"   • Work 59 Ca 4 từ {at}: mở nhận việc cho {', '.join(accs) or 'không ai (không ai thuộc Phòng 1)'}"
                            + (f" · không mở: {', '.join(skipped)}" if skipped else "") + " – không ngắt ai")
                    details["ca59"] = lambda base, accs=accs, skipped=skipped, at=at: (
                        [f"Work 59: mở nhận việc (100%) cho {', '.join(accs) or 'không ai'} – CCS chỉ chia việc cho Ca 4 từ {at}; "
                         "không ngắt ai; sáng mai Báo cáo đầu ngày ngắt về 0% + chia hồ sơ"]
                        + ([f"Không mở (không phải Phòng 1): {', '.join(skipped)}"] if skipped else []))
                    events.append({"id": "ca59", "time": at, "label": f"mở Work 59 cho người trực Ca 4 (từ {at})",
                                   "params": {"action": ACTIONS["ca4w59"], "day": day.isoformat(), "shift": ""}})
        except Exception as exc:
            problems.append(f"Không đọc được lịch trực CCS hôm nay: {str(exc).splitlines()[0][:200]}")
    if hol:
        hsteps = _hol_steps(steps)
        ctx.log(f"Bước 3/3 – NGÀY LỄ: ai Nghe từng ca theo lịch trực lễ đã ✔ Chốt ({_mode_text(hsteps, ('ss', 'hol_hours', 'w59'))}):")
        if _day_pbx(ctx, p, day, True).get("tet_queues"):
            ctx.log(f"   • Ngày Tết: hàng đợi làm cả {', '.join(_day_pbx(ctx, p, day, True)['queues'])}.")
        ev = _holiday_event(p, roster, day, before) if _on(steps, "hol_hours") and p["normal_rows"] else None
        if ev:
            details["hol:hours"] = lambda base, ev=ev: [f"Giờ tổng đài: {ev['label'].split()[-1]} (theo giờ ca lễ), sáng mai trả "
                                                        "về bình thường"]
            events.append(ev)
        elif not _on(steps, "hol_hours"):
            ctx.log("   • Mục L2 'giờ tổng đài ngày lễ' đang Tắt – giữ giờ tổng đài bình thường.")
    else:
        ctx.log("Bước 3/3 – Thứ 7 / CN: các mốc theo lịch đã ✔ Chốt (mỗi lúc có ca bắt đầu / hết: ai đang trực, ai Nghe, "
                "ai Gọi đi → hàng đợi + Work 59):")
    if day.weekday() < 5 and not hol:
        ctx.log(f"   • {wd} – không phải Thứ 7 / CN / ngày lễ đã chốt lịch lễ, bỏ qua.")
        roster = None
    if day.weekday() >= 5 and roster is None:
        problems.append(f"Lịch {day:%d/%m/%Y} chưa ✔ Chốt ở Xếp lịch – không tự cấu hình buổi Sáng / Chiều.")
    if roster:
        cfg, cells, work = roster
        sessions = duty_auto.session_plan(cfg, cells, work, day, _staff(ctx))
        if not sessions:
            ctx.log("   • Lịch đã chốt nhưng không có ai làm buổi Sáng / Chiều.")
        for key, sess in sessions.items():
            ctx.log(f"   • {sess['start']} – {sess['label']} ({_when(sess)}):")
            if sess.get("present") is not None:
                ctx.log("        đang trực: " + ", ".join(f"{x['acc']} ({x['role']})" for x in sess["present"]))
            ctx.log(f"        hàng đợi: Nghe {', '.join(sess['nghe']) or 'không ai'}"
                    + (" · chỉ thêm, không gỡ ai" if sess.get("add_only") else
                       f" · gỡ Phòng 1 không Nghe: {', '.join(sess['not_nghe_p1']) or 'không ai'}")
                    + (f" (trả về việc được phân: {', '.join(sess['back'])})" if sess.get("back") else ""))
            if sess.get("rule"):
                ctx.log(f"        Work 59: {sess['rule']}"
                        + (f" → mở {', '.join(sess['w59'])}" if sess.get("w59") else "")
                        + (" → không mở thêm ai" if not sess.get("w59") and not sess.get("w59_close") else "") + ".")
            if sess["start"]:
                details[f"ss:{key}"] = lambda base, key=key, sess=sess: _session_actions(
                    ctx, _day_pbx(ctx, p, day, hol), sess, key, base, _staff(ctx))
        events += _session_events(sessions, day, before)
    state = load_state(ctx.group_id)
    state.setdefault("plan", {})
    state["plan"] = {k: v for k, v in state["plan"].items() if k >= (day - datetime.timedelta(days=7)).isoformat()}
    # mốc 'kiểm tra lại' đã hẹn trước lượt này (lượt chạy tay sáng sớm) -> giữ
    keep = [e for e in ((state["plan"].get(day.isoformat()) or {}).get("events") or []) if e["id"].startswith("ver:")]
    every = ctx.cfg.get("duty_recheck_minutes")
    every = 30 if every in (None, "") else max(0, int(every))     # chưa lưu tab Cấu hình -> mặc định 30
    checks = _build_checks(every, p, day, events)
    rasoat = ""
    if checks:
        rasoat = (f"Rà soát tổng đài mỗi {every} phút từ {checks[0]['time']} tới {checks[-1]['time']} "
                  f"({len(checks)} lượt, chỉ đọc, ghi log + gửi Vala kết quả theo ô 'Rà soát tổng đài: gửi Vala').")
    elif events and every <= 0:
        rasoat = "Rà soát định kỳ đang TẮT (tab Cấu hình → 'Rà soát lại mỗi ... phút' = 0)."
    events = sorted(events + checks + keep, key=lambda e: e["time"])
    state["plan"][day.isoformat()] = {"made_at": datetime.datetime.now().strftime("%H:%M %d/%m"), "events": events,
                                      "dry_run": dry, "modes": steps}
    save_state(ctx.group_id, state)
    baseline = {q: [str(s) for s in p["normal_queues"].get(q) or []] for q in p["queues"]}
    main = [e for e in events if e["id"].split(":")[0] in ("ss", "ext", "ca", "ca59", "hol")]
    ctx.log("===== VIỆC SẼ LÀM TRONG NGÀY =====")
    if main:
        ctx.log("(Tính trước từ danh sách hàng đợi ngày thường đã lưu. Tới giờ, tool đọc lại tổng đài thật và ghi đúng "
                "thay đổi thực tế trong log của lượt đó.)")
    for ev in main:
        ctx.log(f"⏰ {ev['time']} – {ev['label']}:")
        try:
            for line in details[ev["id"]](baseline):
                ctx.log(f"   • {line}")
        except Exception as exc:
            ctx.log(f"   • (không tính trước được: {str(exc).splitlines()[0][:150]})")
    if rasoat:
        ctx.log(f"🔍 {rasoat}")
    if not main:
        ctx.log("   • Không có việc gì cần tự cấu hình.")
    else:
        ctx.log(f"⇒ Bộ hẹn giờ sẽ tự chạy {len(main)} mốc trên đúng giờ – {_mode_text(steps)}."
                + (f" Mỗi việc Chạy thật: ~{VERIFY_MINUTES} phút sau tự đọc lại 2 server kiểm tra." if not dry else ""))
        ctx.log("   (Sửa + ✔ Chốt lại lịch ở Xếp lịch → các mốc buổi Thứ 7 / CN / ngày lễ chưa tới giờ tự cập nhật ngay.)")
    lines.append(f"Kế hoạch {day:%d/%m}: {len(main)} mốc" + (" – " + ", ".join(f"{e['time']} {e['label']}" for e in main)
                                                                if main else "")
                 + (f" + {len(checks)} lượt rà soát" if checks else ""))
    return " · ".join(lines), problems


def _session_events(sessions, day, before) -> list:
    """Mốc buổi Sáng / Chiều Thứ 7 / CN (trước giờ bắt đầu ca 'before' phút)"""
    import duty_auto

    return [{"id": f"ss:{key}", "time": duty_auto.event_time(sess["start"], before),
             "label": f"mốc {sess['label']} ({_when(sess)})",
             "params": {"action": ACTIONS["session"], "day": day.isoformat(), "session": key}}
            for key, sess in sessions.items() if sess.get("start")]


def _build_checks(every, p, day, events) -> list:
    """Lượt rà soát mỗi 'every' phút từ sau mốc việc đầu tiên tới giờ đóng tổng đài (bỏ giờ trùng mốc việc)"""
    import duty_auto

    work = sorted((e for e in events if e["id"].split(":")[0] in ("ss", "ext", "ca", "ca59", "hol")), key=lambda e: e["time"])
    if every <= 0 or not work:
        return []
    end = _close_time(p, day, events)
    taken = {e["time"] for e in events}
    out, t = [], duty_auto._minutes(work[0]["time"]) + every
    while t <= duty_auto._minutes(end):
        hm = duty_auto._hm(t)
        if hm not in taken:
            out.append({"id": f"chk:{hm}", "time": hm, "label": "rà soát tổng đài",
                        "params": {"action": ACTIONS["check"], "day": day.isoformat(), "_quiet": True}})
        t += every
    return out


def resync_sessions(group_id, sessions_by_day: dict, cfg: dict, now=None, rosters: dict = None) -> list:
    """✔ Chốt lịch ở Xếp lịch -> tính lại ngay mốc buổi Thứ 7 / CN. sessions_by_day: {iso: duty_auto.session_plan(...)}.
    Hôm nay: chỉ thay mốc CHƯA tới giờ (mốc đã qua / đã chạy giữ nguyên); ngày sau: thay hết; ngày đã qua: bỏ qua.
    rosters: {iso: (roster_cfg, cells, work)} của lịch trực LỄ -> tính lại cả mốc giờ tổng đài ngày lễ.
    Trả về các dòng mô tả (để báo trên màn hình chốt lịch)"""
    now = now or datetime.datetime.now()
    today, hm = now.date(), now.strftime("%H:%M")
    before = int(cfg.get("duty_minutes_before") or 30)
    pbx_cfg = cfg.get("pbx") if isinstance(cfg.get("pbx"), dict) else {}
    p = {"normal_rows": pbx_cfg.get("normal_rows") if isinstance(pbx_cfg.get("normal_rows"), dict) else {}}
    every = cfg.get("duty_recheck_minutes")
    every = 30 if every in (None, "") else max(0, int(every))
    state = load_state(group_id)
    plans = state.setdefault("plan", {})
    out = []
    for iso in sorted(sessions_by_day):
        day = datetime.date.fromisoformat(iso)
        hol = iso in (rosters or {})
        if day < today or (day.weekday() < 5 and not hol):
            continue
        new = _session_events(sessions_by_day[iso], day, before)
        if hol and step_mode(cfg, "hol_hours") != "off":
            ev = _holiday_event(p, rosters[iso], day, before)
            if ev:
                new.append(ev)
        entry = plans.get(iso) or {"made_at": "", "events": []}
        old = list(entry.get("events") or [])
        others = [e for e in old if e["id"].split(":")[0] not in ("ss", "chk", "hol")]
        if day == today:
            past = [e for e in old if e["id"].split(":")[0] in ("ss", "hol") and e["time"] <= hm]
            new = past + [e for e in new if e["time"] > hm and e["id"] not in {x["id"] for x in past}]
            past_chk = [e for e in old if e["id"].startswith("chk:") and e["time"] <= hm]
            checks = past_chk + [c for c in _build_checks(every, p, day, others + new) if c["time"] > hm]
        else:
            checks = []             # ngày sau: lượt lập kế hoạch buổi sáng hôm đó dựng lượt rà soát
        before_txt = ", ".join(f"{e['time']} {e['label']}" for e in old
                               if e["id"].split(":")[0] in ("ss", "hol")) or "không có"
        entry["events"] = sorted(others + new + checks, key=lambda e: e["time"])
        entry["synced_at"] = now.strftime("%H:%M %d/%m")
        plans[iso] = entry
        after_txt = ", ".join(f"{e['time']} {e['label']}" for e in new) or "không có buổi nào"
        if before_txt != after_txt:
            out.append(f"{'Hôm nay' if day == today else f'{day:%d/%m}'}: {after_txt}")
    if out:
        save_state(group_id, state)
    return out


def _close_time(p, day, events) -> str:
    """Giờ tổng đài đóng ngày đó (dòng nhóm giờ bình thường), hoặc giờ hết ca kéo dài nếu muộn hơn"""
    import duty_auto
    import pbx

    ends = [pbx.row_time(r, "finish") for r in (p["normal_rows"] or {}).values() if pbx.row_covers(r, day.weekday())]
    ends += [e.get("end") for e in events if e.get("end")]
    return max(ends, key=duty_auto._minutes) if ends else "20:00"


def _ca4_labels() -> set:
    """Tên dòng ca trên CCS của 'Ca 4' Thứ 2-6 (ca loại ca4, ngày Thứ 2-6 trong Xếp lịch); chưa có -> tên mặc định"""
    try:
        import task_xep_lich as xl

        labels = {s.get("ccs_row") for s in xl.load_cfg().get("shifts", []) if s.get("days") == "wd"
                  and s.get("kind") == "ca4" and s.get("ccs_row")}
    except Exception:
        labels = set()
    return labels or {"Ca 4 (Từ thứ 2 - 6: 12h - 21h00)"}


def _shift_targets(p, accs, staff) -> tuple:
    """Người trong ca -> ({SML: [hàng đợi phải có]}, [dòng ghi chú]). Hàng đợi phải có = hàng đợi người đó có trong danh sách
    nghe ngày thường; không có trong danh sách: Phòng 1 -> cả 6801 + 6803, phòng khác -> bỏ qua"""
    people = {str(x.get("acc", "")).lower(): x for x in staff}
    normal = {q: [str(s) for s in p["normal_queues"].get(q) or []] for q in p["queues"]}
    targets, notes = {}, []
    for acc in accs:
        person = people.get(acc.lower())
        sml = str((person or {}).get("sml") or "").strip()
        if not person or not sml:
            notes.append(f"{acc}: không có trong Nhân sự / chưa có SML – bỏ qua")
            continue
        qs = [q for q in p["queues"] if sml in normal[q]]
        if not qs and person.get("dept", "p1") == "p1":
            qs = list(p["queues"])
            notes.append(f"{acc} ({sml}): không có trong danh sách nghe ngày thường – Phòng 1 nên kiểm tra cả "
                         f"{' + '.join(qs)}")
        elif not qs:
            notes.append(f"{acc} ({sml}): phòng khác, không có trong danh sách nghe ngày thường – bỏ qua")
            continue
        targets[sml] = qs
    return targets, notes


def _shift_actions(p, row, baseline, staff) -> list:
    import pbx

    names = _sml_names(staff)
    targets, notes = _shift_targets(p, row["accs"], staff)
    out = []
    for q in p["queues"]:
        cur = [str(x) for x in baseline.get(q) or []]
        miss = [s for s, qs in targets.items() if q in qs and s not in cur]
        out.append(f"Hàng đợi {q}: theo danh sách ngày thường " +
                   (f"thiếu {pbx.fmt_smls(miss, names)} → sẽ thêm" if miss else "đã đủ – tới giờ đọc tổng đài thật, thiếu ai thì thêm"))
    return out + notes


def _shift(ctx, p, steps, day, label=None) -> tuple:
    """Thứ 2-6 trước Ca 4: người trong ca (lịch CCS) phải có trong hàng đợi – thiếu thì thêm (không gỡ ai)"""
    import duty_auto
    import pbx

    _check_pbx(p)
    staff = _staff(ctx)
    dry = not _real(steps, "ca4")
    _title(ctx, f"KIỂM TRA SML CA NGÀY THƯỜNG – {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m/%Y}", steps, ("ca4",))
    labels = {label} if label else _ca4_labels()
    ctx.log(f"Bước 1/2 – Đọc lịch trực CCS ({', '.join(sorted(labels))}), đối chiếu lịch đã ✔ Chốt ở Xếp lịch:")
    rows = [r for r in _ccs_roster(ctx, day) if r["label"] in labels and r.get("accs")]
    problems = []
    if not rows:
        ctx.log("   • Lịch CCS không có ai trong ca này – không cần kiểm tra.")
        return f"{day:%d/%m}: lịch CCS không có ai trong {', '.join(sorted(labels))} – không cần kiểm tra.", []
    people = {str(x.get("acc", "")).lower(): x for x in staff}
    roster = _day_roster(ctx, day)
    accs = []
    for r in rows:
        ctx.log(f"   • CCS {r['label']}: {_who(r['accs'], staff)}")
        accs += [a for a in r["accs"] if a.lower() not in {x.lower() for x in accs}]
        if roster:
            cfg, cells, _work = roster
            sids = [s["id"] for s in cfg.get("shifts", []) if s.get("days") == "wd" and s.get("ccs_row") == r["label"]]
            fin = [a for sid in sids for a in cells.get((day.isoformat(), sid)) or []]
            ccs_p1 = [a for a in r["accs"] if (people.get(a.lower()) or {}).get("dept") == "p1"]
            if sids and {a.lower() for a in fin} != {a.lower() for a in ccs_p1}:
                msg = (f"{r['label']}: lịch CCS (Phòng 1: {', '.join(ccs_p1) or 'không ai'}) KHÁC lịch đã chốt "
                       f"({', '.join(fin) or 'không ai'}) – làm theo lịch CCS.")
                ctx.log(f"   [!] {msg}")
                problems.append(msg)
            elif sids:
                ctx.log("   • Khớp lịch đã chốt (Phòng 1).")
        else:
            ctx.log("   • Chưa có lịch đã chốt cho ngày này – chỉ theo lịch CCS.")
    targets, notes = _shift_targets(p, accs, staff)
    for n in notes:
        ctx.log(f"   • {n}")
    names = _sml_names(staff)
    added = set()
    ctx.log(f"Bước 2/2 – Hàng đợi {' + '.join(p['queues'])} trên {len(p['servers'])} server: thiếu ai thì thêm (không gỡ ai):")

    def work(s):
        for q in p["queues"]:
            current = s.read_queue(q)
            miss = [sml for sml, qs in targets.items() if q in qs and sml not in current]
            if not miss:
                ctx.log(f"[{s.name}] Hàng đợi {q}: ✔ đã đủ người của ca ({len(current)} người).")
                continue
            added.update(miss)
            s.write_queue(q, current + miss)
        _remember(ctx, s, p, day, "kiểm tra Ca 4" + (" – chạy thử, chưa đổi" if dry else ""))
    _for_each_server(ctx, p, not dry, False, work)
    normal = {str(x) for q in p["queues"] for x in p["normal_queues"].get(q) or []}
    if added and not dry:
        _schedule_verify(ctx, day, "kiểm tra Ca 4")
        if added - normal:
            _mark_pending(ctx.group_id, f"thêm SML Ca 4 ngày {day:%d/%m}", day)
    ctx.log("===== KẾT QUẢ" + (" (CHẠY THỬ – chưa lưu gì)" if dry and added else "") + " =====")
    ctx.log(f"   • {'Sẽ thêm' if dry else 'Đã thêm'}: {pbx.fmt_smls(sorted(added), names)}" if added
            else "   • Hàng đợi đã đủ người của ca – không đổi gì.")
    if added - normal:
        ctx.log("   • SML không có trong danh sách nghe ngày thường → sáng mai lượt hẹn giờ trả về bình thường sẽ gỡ.")
    return (f"Ca 4 {day:%d/%m}: " + (f"{'sẽ ' if dry else ''}thêm {len(added)} SML vào hàng đợi" if added
                                      else "hàng đợi đã đủ người – không đổi")), problems


def _schedule_verify(ctx, day, label):
    """Vừa lưu thật lên tổng đài -> hẹn 1 lượt 'kiểm tra lại' sau VERIFY_MINUTES phút, so với hiện trạng lúc này"""
    if day != datetime.date.today():
        return
    state = load_state(ctx.group_id)
    servers = ((state.get("watch") or {}).get("servers") or {}) if (state.get("watch") or {}).get("day") == day.isoformat() else {}
    if not servers:
        return
    at = (datetime.datetime.now() + datetime.timedelta(minutes=VERIFY_MINUTES)).strftime("%H:%M")
    vid = f"ver:{at}:{label}"
    state.setdefault("verify", {})[vid] = {"day": day.isoformat(), "label": label, "servers": servers,
                                           "at": datetime.datetime.now().strftime("%H:%M")}
    state["verify"] = {k: v for k, v in state["verify"].items() if v.get("day", "") >= (day - datetime.timedelta(days=3)).isoformat()}
    entry = state.setdefault("plan", {}).setdefault(day.isoformat(), {"made_at": "", "events": []})
    entry["events"] = sorted((entry.get("events") or []) + [{
        "id": vid, "time": at, "label": f"kiểm tra lại sau {label}",
        "params": {"action": ACTIONS["verify"], "day": day.isoformat(), "shift": vid, "_quiet": True}}],
        key=lambda e: e["time"])
    save_state(ctx.group_id, state)
    ctx.log(f"   • Đã hẹn {at}: tự đọc lại 2 server kiểm tra (khác kết quả lúc này / chưa Apply → 🔔).")


def _verify(ctx, p, day, vid) -> tuple:
    """Đọc lại 2 server, so với hiện trạng ngay sau khi cấu hình; khác / còn chưa Apply -> mục cần kiểm tra (🔔)"""
    _check_pbx(p)
    rec = (load_state(ctx.group_id).get("verify") or {}).get(vid)
    if not rec:
        return f"Không còn dữ liệu để kiểm tra lại ({vid}).", []
    names = _sml_names(_staff(ctx))
    ctx.log(f"===== KIỂM TRA LẠI SAU {rec['label'].upper()} (cấu hình lúc {rec['at']}, chỉ đọc) =====")
    problems, reads, pending = [], {}, []

    def work(s):
        if s.pending_apply():
            pending.append(s.name)
        reads[s.base] = _read_server(s, p)
    _for_each_server(ctx, p, False, False, work)
    for base, seen in reads.items():
        name = base.split("//")[-1].split(".")[0]
        old = rec["servers"].get(base)
        if name in pending:
            problems.append(f"{name}: còn nút đỏ Apply Config – thay đổi CHƯA có hiệu lực, vào bấm Apply tay.")
            ctx.log(f"[{name}] [!] {problems[-1]}")
        if not old:
            continue
        diff = _diff_server(old, seen, names)
        if not diff:
            ctx.log(f"[{name}] ✔ Đúng như lúc cấu hình {rec['at']}.")
        for line in diff:
            problems.append(f"{name}: khác lúc cấu hình {rec['at']} – {line}")
            ctx.log(f"[{name}] [!] {line}")
    return (f"Kiểm tra lại sau {rec['label']}: " + (f"{len(problems)} điểm khác / chưa Apply" if problems else "đúng như lúc cấu hình")), problems


def _preview(ctx, p, day) -> tuple:
    """Thứ 5: chưa chốt lịch Thứ 7 / CN -> nhắc. Thứ 6 (hoặc chạy tay): kế hoạch Thứ 7 + CN gửi Vala"""
    import duty_auto

    remind = bool(ctx.params.get("_remind_only"))
    sat = day + datetime.timedelta(days=(5 - day.weekday()) % 7)
    days = [sat, sat + datetime.timedelta(days=1)]
    staff = _staff(ctx)
    steps = _steps(ctx)
    before = int(ctx.cfg.get("duty_minutes_before") or 30)
    _title(ctx, f"{'NHẮC CHỐT LỊCH' if remind else 'BÁO TRƯỚC KẾ HOẠCH'} THỨ 7 {sat:%d/%m} + CN {days[1]:%d/%m}", steps)
    missing = [d for d in days if _day_roster(ctx, d) is None]
    problems = [f"Lịch {duty_auto.WEEKDAY_NAMES[d.weekday()]} {d:%d/%m} CHƯA ✔ Chốt ở Xếp lịch – chưa chốt thì tool "
                "không tự cấu hình hàng đợi buổi Sáng / Chiều." for d in missing]
    if remind and not missing:
        ctx.log("✔ Lịch Thứ 7 + CN đã chốt – không cần nhắc.")
        return f"Lịch Thứ 7 {sat:%d/%m} + CN đã chốt – không cần nhắc.", []
    text = ["[Tự động cấu hình trực] " + ("NHẮC chốt lịch" if remind else "Kế hoạch") +
            f" Thứ 7 {sat:%d/%m} + CN {days[1]:%d/%m} ({_mode_text(steps)})"]
    text += [f"⚠ {x}" for x in problems]
    if not remind:
        for d in days:
            wd = duty_auto.WEEKDAY_NAMES[d.weekday()]
            ctx.log(f"--- {wd} {d:%d/%m} ---")
            text.append(f"\n{wd} {d:%d/%m}:")
            baseline = {q: [str(s) for s in p["normal_queues"].get(q) or []] for q in p["queues"]}
            items = []
            roster = _day_roster(ctx, d)
            if roster:
                cfg, cells, work = roster
                sessions = duty_auto.session_plan(cfg, cells, work, d, staff)
                for key, sess in sessions.items():
                    if not sess.get("start"):
                        continue
                    items.append((duty_auto.event_time(sess["start"], before), f"buổi {sess['label']} – Nghe: "
                                  f"{', '.join(sess['nghe']) or 'không ai'}",
                                  _session_actions(ctx, p, sess, key, baseline, staff)))
            if _on(steps, "ext") and p["normal_rows"]:
                try:
                    for x in duty_auto.extended_shifts(_ccs_roster(ctx, d), p["normal_rows"], d, staff):
                        items.append((duty_auto.event_time(x["start"], before), f"ca kéo dài {x['label']}",
                                      _extended_actions(p, x, baseline, staff, _on(steps, "ext59"))))
                except Exception as exc:
                    problems.append(f"Không đọc được lịch trực CCS {d:%d/%m}: {str(exc).splitlines()[0][:150]}")
            if not roster:
                ctx.log("   [!] Chưa ✔ Chốt lịch – chưa biết ai Nghe buổi Sáng / Chiều.")
                text.append("  • ⚠ Chưa chốt lịch – chưa biết ai Nghe buổi Sáng / Chiều.")
            if not items:
                ctx.log("   • Không có việc cần tự cấu hình.")
                text.append("  • Không có việc cần tự cấu hình.")
            for at, label, lines in sorted(items, key=lambda x: x[0]):
                ctx.log(f"⏰ {at} – {label}")
                text.append(f"  ⏰ {at} {label}")
                for line in lines:
                    ctx.log(f"   • {line}")
                    text.append(f"     • {line}")
    message = "\n".join(text)
    if ctx.params.get("send_vala", True):
        from task_bao_cao_ngay import send_via_vala
        from web.tasks import vala_recipients

        try:
            send_via_vala(message, ctx.user_acc, ctx.user_pwd, vala_recipients(ctx, "duty_vala_recipients") or None,
                          ctx.log, ctx.stop_event, ctx.pause_event)
        except InterruptedError:
            raise
        except Exception as exc:
            problems.append(f"Chưa gửi được Vala: {str(exc).splitlines()[0][:200]}")
    if remind:
        return f"Nhắc chốt lịch Thứ 7 {sat:%d/%m} + CN: {len(missing)} ngày chưa chốt", problems
    return f"Báo trước kế hoạch Thứ 7 {sat:%d/%m} + CN" + (" – đã gửi Vala" if ctx.params.get("send_vala", True) else ""), problems


def _snapshot(ctx, p) -> str:
    _check_pbx(p)
    import pbx
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser, page = pbx.open_browser(pw)
        try:
            s = pbx.PbxSession(page, p["servers"][0], p["user"], p["password"], ctx.log, dry_run=True)
            s.login()
            queues = {q: s.read_queue(q) for q in p["queues"]}
            rows = s.read_timegroup(p["timegroup"]) if p["timegroup"] else {}
        finally:
            browser.close()
    names = _sml_names(_staff(ctx))
    ctx.log(f"===== CẤU HÌNH HIỆN TẠI CỦA {p['servers'][0].split('//')[-1]} (chỉ đọc) =====")
    for q, smls in queues.items():
        ctx.log(f"   • Hàng đợi {q} ({len(smls)} người): {pbx.fmt_smls(smls, names)}")
    for rid, row in rows.items():
        ctx.log(f"   • Giờ tổng đài {pbx.row_days(row)}: {pbx.row_time(row, 'start')}–{pbx.row_time(row, 'finish')}")
    folder = state_dir(ctx.group_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / SNAPSHOT_FILE).write_text(json.dumps({
        "server": p["servers"][0], "queues": queues, "rows": rows,
        "at": datetime.datetime.now().strftime("%H:%M %d/%m/%Y"), "by": ctx.user_acc}, ensure_ascii=False), encoding="utf-8")
    return f"Đã lấy cấu hình hiện tại của {p['servers'][0]} – vào tab Cấu hình → Tổng đài bấm 'Dùng kết quả vừa lấy' rồi Lưu."


def _run(ctx):
    from web.runner.bridge import check_pause_and_stop

    check_pause_and_stop(ctx.stop_event, ctx.pause_event)
    if ctx.group_id is None:
        raise ValueError("Task này cần chạy trong 1 nhóm.")
    action = _code(ctx.params.get("action"), ACTIONS, "plan")
    day = ctx.params.get("day")
    if not isinstance(day, datetime.date):
        day = datetime.date.today()
    p = _pbx(ctx)
    steps = _steps(ctx)
    _APPLY_FAILED.clear()
    if action not in ("snapshot", "check", "verify"):
        if not any(v == "real" for v in steps.values()):
            ctx.log("[i] CHẠY THỬ: tool chỉ đọc rồi ghi ra những gì SẼ làm, không lưu gì lên tổng đài / CCS. "
                    "Muốn chạy thật: tab Cấu hình → nhóm 'Việc tool làm' → chọn 'Chạy thật' cho từng mục → Lưu.")
        else:
            ctx.log(f"[i] {_mode_text(steps)}. Mục 'Chạy thật' sẽ lưu lên tổng đài / CCS.")
        if any(_real(steps, k) for k in ("ss", "ext", "ca4", "hol_ss", "hol_hours")) and not _real(steps, "restore"):
            ctx.log("[!] Có mục đang 'Chạy thật' nhưng mục 5 'Trả lại như cũ' KHÔNG để 'Chạy thật' – sáng hôm sau tổng đài sẽ "
                    "KHÔNG được trả về, phải trả tay. Nên chọn 'Chạy thật' cho mục 5.")
        manual = {"restore": "restore", "extended": "ext", "shift": "ca4", "holiday": "hol_hours",
                  "ca4w59": "ca4w59"}.get(action)
        if manual and steps[manual] == "off":
            ctx.log(f"[i] Mục '{STEPS[manual][0]}' đang Tắt ở tab Cấu hình – bấm tay vẫn chạy nhưng CHỈ CHẠY THỬ (ghi log).")
    problems = []
    shift = str(ctx.params.get("shift") or "").strip()
    if action == "snapshot":
        summary = _snapshot(ctx, p)
    elif action == "check":
        summary, problems = _check(ctx, p, day)
    elif action == "verify":
        summary, problems = _verify(ctx, p, day, shift)
    elif action == "preview":
        summary, problems = _preview(ctx, p, day)
    elif action == "restore":
        summary = _restore(ctx, p, steps, "(bấm tay)", check_ccs=True)
    elif action == "session":
        raw = str(ctx.params.get("session") or "").strip()
        key = raw if len(raw) == 5 and raw[0] == "m" and raw[1:].isdigit() else _code(raw, SESSION_NAMES, "sang")
        summary, problems = _session(ctx, p, steps, day, key)
    elif action == "shift":
        summary, problems = _shift(ctx, p, steps, day, shift or None)
    elif action == "holiday":
        summary, problems = _holiday_hours(ctx, p, steps, day)
    elif action == "ca4w59":
        summary, problems = _ca4_w59(ctx, steps, day, shift or None)
    elif action == "extended":
        # mốc cũ (trước 23/10) để tên ca ở "session"
        shift = shift or str(ctx.params.get("session") or "").strip()
        summary, problems = _extended(ctx, p, steps, day, shift or None)
    else:
        summary, problems = _plan(ctx, p, steps, day)
    if problems:
        ctx.log("===== CẦN ANH KIỂM TRA =====")
    for item in problems:
        ctx.log(f"   [!] {item}")
    if _APPLY_FAILED:
        failed = ", ".join(dict.fromkeys(_APPLY_FAILED))
        import pbx

        raise RuntimeError(f"{failed}: CHƯA Apply Config được (chờ {pbx.APPLY_TIMEOUT} giây + bấm lại 1 lần vẫn chưa xong) – vào trang "
                           f"tổng đài kiểm tra, bấm Apply tay. Các việc khác của lượt: {summary[:300]}")
    return RunResult(summary=summary[:900], problems=len(problems))


TASK = TaskSpec(
    id=TASK_ID,
    name="Tự động cấu hình trực (tổng đài, ca chiều, Work 59)",
    menu="Lịch trực",
    kind="report",
    services=("ccs", "pbx", "vala"),
    supports_pause=True,
    supports_screenshot=True,
    params=(
        Param("action", "Thao tác", "select", ACTIONS["plan"],
              "Bật ⏰ Hẹn giờ thì KHÔNG cần chọn – tool tự làm. Chạy tay để xem trước / làm bù: "
              "Lập kế hoạch = xem ngày đó tool làm gì, lúc mấy giờ · Cấu hình 1 buổi = SML nghe (+ chiều: ca chiều CCS, Work 59) "
              "· Ca kéo dài = nới giờ tổng đài + thêm SML · Trả về bình thường · Lấy cấu hình hiện tại = chỉ đọc tổng đài "
              "· Rà soát = đọc lại 2 server, chỉ ghi log nếu có người sửa tay.",
              options=tuple(ACTIONS.values())),
        Param("day", "Ngày", "date", "today", "Ngày cần làm. Mặc định hôm nay. 'Cấu hình 1 buổi' phải chọn Thứ 7 hoặc Chủ nhật đã ✔ Chốt lịch."),
        Param("session", "Buổi (chỉ dùng cho 'Cấu hình 1 buổi')", "select", "Sáng",
              "Buổi của ngày Thứ 7 / CN cần cấu hình. Giờ bắt đầu buổi lấy theo ca trong Xếp lịch. Thao tác khác bỏ qua ô này.",
              options=tuple(SESSION_NAMES.values()), show_if=("action", (ACTIONS["session"],))),
        Param("shift", "Tên ca (chỉ dùng cho 'Ca kéo dài' / 'Kiểm tra SML 1 ca')", "text", "",
              "Để trống = mọi ca kéo dài của ngày / Ca 4 Thứ 2-6 (thường để trống). Muốn làm riêng 1 ca thì gõ đúng tên ca "
              "trên lịch trực CCS. Thao tác khác bỏ qua ô này.", required=False,
              show_if=("action", (ACTIONS["extended"], ACTIONS["shift"]))),
        Param("send_vala", "Gửi Vala", "bool", True, "Gửi kế hoạch Thứ 7 / CN qua Vala.",
              show_if=("action", (ACTIONS["preview"],))),
        Param("vala_to", "Gửi tới (để trống = theo cấu hình)", "text", "",
              "Acc hoặc ĐÚNG tên nhóm chat Vala, cách nhau dấu ;. Để trống = 'Người nhận Vala' ở tab Cấu hình; "
              "cấu hình cũng trống = gửi cho chính bạn.", required=False, show_if=("action", (ACTIONS["preview"],))),
        Param("dry_run", "Chạy thử (chỉ ghi log)", "bool", True,
              "Tick = MỌI mục chỉ ghi log sẽ đổi gì. Bỏ tick = theo ô Tắt / Chạy thử / Chạy thật của từng mục ở tab "
              "Cấu hình."),
    ),
    run=_run,
    description="Theo lịch đã chốt / lịch trực CCS: cấu hình SML nghe 6801 + 6803 trên 2 server tổng đài trước giờ ca, "
                "thêm ca chiều CCS, mở Work 59, nới giờ tổng đài cho ca kéo dài; sáng hôm sau trả lại như cũ.",
    config_schema=(
        ConfigField("duty_minutes_before", "Chạy trước giờ bắt đầu ca (phút)", "number", 30,
                    "Vd 30: ca Chiều 13:00 -> 12:30 cấu hình; ca kéo dài 21:00 -> 20:30.", category="Chung"),
        ConfigField("duty_recheck_minutes", "Rà soát lại tổng đài mỗi ... phút (0 = tắt)", "number", 30,
                    "Ngày tool có tự cấu hình (Thứ 7 / CN / ngày lễ, ca kéo dài, Ca 4 Thứ 2-6): từ mốc đầu tiên + N phút, cứ N "
                    "phút đọc lại hàng đợi + giờ tổng đài trên 2 server tới giờ đóng tổng đài (hoặc hết ca kéo dài), so với lần "
                    "đọc trước – có người sửa tay SML / giờ thì GHI LOG thay đổi + gửi Vala (ô 'Rà soát tổng đài: gửi Vala' nhóm Gửi Vala; không sửa lại). Vd 60: mốc đầu "
                    "07:20 -> rà soát 08:20, 09:20... Xem ở tab 📅 Hôm nay & sắp tới.", category="Chung"),
        ConfigField("duty_preview_time", "Báo trước kế hoạch Thứ 7 / CN lúc", "time", "16:00",
                    "Thứ 5 giờ này: lịch Thứ 7 / CN chưa ✔ Chốt thì nhắc (🔔 + Vala). Thứ 6 giờ này: gửi Vala kế hoạch Thứ 7 + CN "
                    "(ai được thêm / gỡ, ca kéo dài). Xóa trống = tắt.", category="Chung"),
        ConfigField("duty_step_ss", "1. Hàng đợi buổi Sáng / Ca 4 / Chiều – CHỈ Thứ 7, Chủ nhật", "select", STEP_OPTIONS[1],
                    "Áp dụng: Thứ 7, CN đã ✔ Chốt lịch ở Xếp lịch, mỗi mốc trước giờ ca N phút (mục 'Chạy trước giờ bắt đầu "
                    "ca'): Sáng (ca 7h30) – thêm người Nghe, gỡ NV Phòng 1 không Nghe · Ca 4 (ca 12h) – CHỈ THÊM người Nghe "
                    "Ca 4, không gỡ ai (ca Sáng còn làm) · Chiều (ca 13h) – thêm người Nghe, gỡ NV Phòng 1 ca Chiều không "
                    "Nghe. Hàng đợi 6801 + 6803 cả 2 server. Thứ 2-6 không dùng.",
                    options=STEP_OPTIONS, category=STEP_CATEGORY),
        ConfigField("duty_queue_mode", "1a. Cách đổi hàng đợi của mục 1 (Thứ 7, CN)", "select", "Thêm",
                    "Chỉ dùng cho mục 1. Thêm = thêm người Nghe + gỡ NV Phòng 1 có làm buổi đó mà không Nghe (người không "
                    "làm hôm đó giữ nguyên trong hàng đợi). Ghi đè = phần Phòng 1 chỉ còn đúng người Nghe (gỡ mọi SML Phòng 1 "
                    "khác). Cả 2 cách KHÔNG đụng SML phòng khác.",
                    options=("Thêm", "Ghi đè"), category=STEP_CATEGORY),
        ConfigField("duty_step_ccs", "2. CCS: thêm người Nghe vào ca Chiều – CHỈ buổi Chiều Thứ 7, Chủ nhật", "select",
                    STEP_OPTIONS[1],
                    "Áp dụng: buổi Chiều Thứ 7, CN (cùng lúc với mục 1 buổi Chiều, ~12h30). Việc: người Nghe buổi Chiều "
                    "(lịch đã chốt) -> thêm vào dòng 'Ca trực 13h - 17h' trên lịch làm việc CCS (chỉ thêm, ai có rồi thì "
                    "bỏ qua). Buổi Sáng và Thứ 2-6 không dùng.",
                    options=STEP_OPTIONS, category=STEP_CATEGORY),
        ConfigField("duty_step_w59", "3. Work 59: mở nhận việc cho người Nghe – CHỈ Ca 4 + ca Chiều Thứ 7, Chủ nhật", "select",
                    STEP_OPTIONS[1],
                    "Áp dụng: Thứ 7, CN – mốc Ca 4 (trước 12h N phút) mở cho người Nghe Ca 4, mốc ca Chiều (trước 13h N phút) "
                    "mở cho người Nghe ca Chiều (Phòng 1). Buổi chiều hôm đó có người được phân Gọi đi -> KHÔNG mở cho "
                    "nhóm Nghe; hết ca Chiều (17h) mà chỉ còn Ca 4 -> mốc 'Sau ca Chiều' (trước 17h N phút) mở cho người "
                    "Nghe Ca 4. Lúc nào chỉ còn 1 người trực -> người đó vừa Nghe vừa nhận Work 59 (kể cả được phân Gọi đi). "
                    "Ghi lại acc đã mở -> sáng Thứ 2 Báo cáo đầu ngày ngắt về 0% + chia hồ sơ cho acc ca ngày. "
                    "Buổi Sáng và Thứ 2-6 không dùng.",
                    options=STEP_OPTIONS, category=STEP_CATEGORY),
        ConfigField("duty_step_ext", "4. Ca tối: nới giờ đóng tổng đài + thêm SML – MỌI ngày có ca tối", "select",
                    STEP_OPTIONS[1],
                    "Áp dụng: bất kỳ ngày nào (Thứ 2 → CN) lịch trực CCS có ca hết sau giờ đóng tổng đài – vd Ca 5 Thứ 2-6 "
                    "21h-24h, CN tối 20h-24h. Trước giờ ca N phút: nới giờ đóng tổng đài tới hết ca + thêm SML người trực "
                    "(cả Phòng 2) vào 6801 + 6803. Ngày không có ca tối thì không làm gì.",
                    options=STEP_OPTIONS, category=STEP_CATEGORY),
        ConfigField("duty_step_ext59", "4a. Ca tối: mở nhận việc Work 59 cho người trực Phòng 1 – MỌI ngày có ca tối",
                    "select", STEP_OPTIONS[1],
                    "Áp dụng: cùng lúc với mục 4 (trước ca tối N phút), ngày nào có ca tối cũng làm. Việc: mở nhận việc "
                    "Work 59 (100%) cho người trực ca tối thuộc Phòng 1 (Phòng 2 không mở), ghi lại acc đã mở -> sáng hôm "
                    "sau Báo cáo đầu ngày (08:00, Thứ 2-7) ngắt về 0% + chia hồ sơ cho acc nhận cố định ban ngày. Ca tối "
                    "Thứ 7 thì sáng Thứ 2 mới ngắt (Chủ nhật Báo cáo đầu ngày không chạy). Cần mục 4 không Tắt.",
                    options=STEP_OPTIONS, category=STEP_CATEGORY),
        ConfigField("duty_step_ca4w59", "4b. Thứ 2-6: mở nhận việc Work 59 cho người trực Ca 4 từ 16:45", "select",
                    STEP_OPTIONS[1],
                    "Áp dụng: Thứ 2 → Thứ 6 (không phải ngày lễ). Từ 16:45 CCS không chia việc cho NV Gọi nữa, chỉ chia cho NV "
                    "trực Ca 4 (12h-21h) -> đúng giờ ở ô dưới, tool đọc lịch trực CCS lúc đó rồi mở nhận việc Work 59 (100%) "
                    "cho người trực Ca 4 thuộc Phòng 1 (Phòng 2 / không có trong Nhân sự: chỉ ghi log). KHÔNG ngắt nhận việc của "
                    "ai. Acc đã mở được ghi lại -> sáng hôm sau Báo cáo đầu ngày ngắt về 0% + chia hồ sơ (như mục 4a).",
                    options=STEP_OPTIONS, category=STEP_CATEGORY),
        ConfigField("duty_ca4w59_time", "Giờ mở Work 59 cho người trực Ca 4 (mục 4b)", "time", "16:45",
                    "Giờ CCS thôi chia việc cho NV Gọi (mặc định 16:45). Chạy ĐÚNG giờ này – không trừ 'Chạy trước giờ ca'.",
                    category=STEP_CATEGORY),
        ConfigField("duty_step_restore", "5. Trả lại như cũ – MỌI sáng (lượt hẹn giờ buổi sáng)", "select", STEP_OPTIONS[1],
                    "Áp dụng: mỗi sáng lúc lượt hẹn giờ chạy (vd 06:45), chỉ khi hôm trước tool có đổi THẬT hàng đợi / giờ "
                    "tổng đài (mục 1, 4, 6; Work 59 do Báo cáo đầu ngày ngắt). "
                    "Việc: đưa hàng đợi + giờ tổng đài về cấu hình chuẩn ở mục Tổng đài; không đụng thay đổi tay của người "
                    "khác. Nên để 'Chạy thật' khi có mục nào chạy thật – để 'Chạy thử' thì sáng hôm sau chỉ ghi log, "
                    "tổng đài KHÔNG được trả về.",
                    options=STEP_OPTIONS, category=STEP_CATEGORY),
        ConfigField("duty_step_ca4", "6. Kiểm tra SML Ca 4 (12h-21h) – CHỈ Thứ 2 → Thứ 6", "select", STEP_OPTIONS[1],
                    "Áp dụng: Thứ 2-6, ngày lịch trực CCS có người Ca 4; trước 12h N phút (~11h30). Việc: kiểm tra SML của họ "
                    "có trong hàng đợi như danh sách nghe ngày thường; thiếu thì THÊM (không gỡ ai). Đối chiếu lịch đã chốt "
                    "– lệch thì làm theo CCS + báo. Thứ 7, CN không dùng.",
                    options=STEP_OPTIONS, category=STEP_CATEGORY),
        ConfigField("duty_step_hol_ss", "L1. Ngày lễ: hàng đợi theo từng ca lễ", "select", STEP_OPTIONS[1],
                    "Áp dụng: ngày có lịch trực lễ đã ✔ Chốt (Xếp lịch → Lịch trực Lễ), kể cả lễ rơi vào Thứ 7 / CN. "
                    "Như Thứ 7 / CN: trước Ca 3 lễ (8h) N phút thêm người Nghe + gỡ NV Phòng 1 trong ca không Nghe; trước "
                    "Ca 4 lễ (12h) chỉ thêm người Nghe Ca 4. Ngày Tết làm cả hàng đợi Tết (ô dưới).",
                    options=STEP_OPTIONS, category=HOL_CATEGORY),
        ConfigField("duty_step_hol_hours", "L2. Ngày lễ: giờ mở tổng đài theo giờ ca lễ", "select", STEP_OPTIONS[1],
                    "Giờ tổng đài ngày lễ = từ giờ bắt đầu ca sớm nhất tới giờ hết ca muộn nhất của lịch lễ đã chốt "
                    "(vd Ca 3 lễ 8h + Ca 4 lễ 21h -> 08:00–20:59). Đổi trước giờ mở N phút, sáng hôm sau mục 5 trả về giờ "
                    "bình thường. Ca kéo dài trên lịch CCS (mục 4) vẫn nới giờ kết thúc như ngày thường.",
                    options=STEP_OPTIONS, category=HOL_CATEGORY),
        ConfigField("duty_step_hol_w59", "L3. Ngày lễ: mở nhận việc Work 59 cho người Nghe", "select", STEP_OPTIONS[1],
                    "Mốc Ca 3 lễ (8h): Ca 3 không ai được phân Gọi đi -> mở cho cả nhóm Nghe Ca 3 (Phòng 1), có người Gọi đi "
                    "thì không mở. Mốc Ca 4 lễ mở cho người Nghe Ca 4; hôm đó có người Gọi đi (Ca 3 hoặc Ca 4 lễ) -> KHÔNG mở; hết Ca 3 lễ (17h) chỉ còn Ca 4 -> mốc 'Sau Ca 3 lễ' mở cho "
                    "người Nghe Ca 4. Chỉ còn 1 người trực -> người đó vừa Nghe vừa nhận Work 59. Sáng hôm sau (ngày làm "
                    "việc) Báo cáo đầu ngày ngắt về 0% + chia hồ sơ.",
                    options=STEP_OPTIONS, category=HOL_CATEGORY),
        ConfigField("duty_hol_tet", "Ngày Tết: cấu hình cả hàng đợi Tết (9201, 9202) cùng 6801, 6803", "bool", True,
                    "Ngày Tết Nguyên đán (âm lịch tháng Chạp / Giêng của kế hoạch trực lễ): mọi việc thêm / gỡ SML làm trên "
                    "cả 4 hàng đợi cho chắc. Hàng đợi Tết lấy ở Xếp lịch → Lịch trực Lễ. Trước khi sửa, tool lưu danh sách "
                    "đang có của hàng đợi Tết; sáng hôm sau mục 5 trả lại đúng danh sách đó.",
                    category=HOL_CATEGORY),
        vala_config_field("duty_vala_recipients"),
        ConfigField("duty_check_vala", "Rà soát tổng đài: gửi Vala", "select", CHECK_VALA_OPTIONS[0],
                    "Mỗi lượt rà soát định kỳ gửi Vala cho 'Người nhận Vala' (quản trị) + người chạy lịch hẹn giờ: không thay "
                    "đổi -> tin ngắn '✔ Không có thay đổi'; có người sửa tay SML / giờ, server không đọc được, còn thay đổi "
                    "chưa Apply Config -> tin chi tiết để vào kiểm tra, xử lý. Tool không tự sửa lại.",
                    options=CHECK_VALA_OPTIONS, category="Gửi Vala"),
    ),
    schedule=ScheduleSpec(
        default_days=(0, 1, 2, 3, 4, 5, 6), default_time="06:45",
        fixed_params={"action": ACTIONS["plan"], "day": "today", "session": "Sáng", "shift": "", "send_vala": True,
                      "vala_to": "", "dry_run": False},
        dedupe_params=(), skip_holidays=False, retry_count=2, retry_minutes=10, planner=planner,
        fixed_labels={"session": None, "shift": None, "send_vala": None, "vala_to": None,
                      "dry_run": "theo ô Tắt / Chạy thử / Chạy thật của từng mục ở tab Cấu hình"},
        note="Mỗi sáng: trả lại như cũ nếu hôm trước có đổi, rồi lập các mốc trong ngày (trước giờ ca N phút) – bộ hẹn giờ tự chạy "
             "từng mốc. ✔ Chốt lại lịch ở Xếp lịch → mốc Thứ 7 / CN chưa tới giờ tự cập nhật. Thứ 5 / Thứ 6 chiều: nhắc chốt "
             "lịch / báo trước kế hoạch qua Vala. Mỗi mục Tắt / Chạy thử / Chạy thật chọn ở tab Cấu hình.",
    ),
)
TASK_PLANNER = planner
