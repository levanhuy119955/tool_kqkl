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

import contextlib
import dataclasses
import datetime
import json
import logging
import os
import re
import shutil
import threading
import time
import uuid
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
    "early": "Ca sớm Thứ 2-6: thêm SML trước ca (tới 08:00)",
    "early_end": "Ca sớm Thứ 2-6: 08:00 gỡ SML tool đã thêm",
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
    "sync": ("đồng bộ lịch đã chốt ↔ lịch CCS", None, ()),   # thêm 03/11 – chưa lưu thì Chạy thử
    "early": ("ca sớm Thứ 2-6 (trước 08:00)", None, ()),      # thêm 11/11 – chưa lưu thì Chạy thử
    # Ngày lễ (thêm 27/10) – nhóm riêng ở tab Cấu hình, chưa lưu thì Chạy thử
    "hol_ss": ("hàng đợi theo ca lễ", None, ()),
    "hol_hours": ("giờ tổng đài ngày lễ", None, ()),
    "hol_w59": ("Work 59 ngày lễ", None, ()),
}
# Ngày lễ dùng mục riêng thay cho mục Thứ 7 / CN cùng việc
HOL_STEPS = {"ss": "hol_ss", "w59": "hol_w59"}
STEP_OPTIONS = ("Tắt (tự làm tay)", "Chạy thử (chỉ ghi log)", "Chạy thật")
# Nhóm ô ở tab Cấu hình (thứ tự = thứ tự hiện; dòng đầu của chú thích = tóm tắt, phần sau bấm "chi tiết" mới hiện)
CAT_GEN = "⚙️ Chung"
CAT_WE = "📅 Thứ 7, Chủ nhật – theo lịch đã chốt (mục 1–3)"
CAT_EVE = "🌙 Ca tối · Ca 4 Thứ 2-6 · trả lại buổi sáng – theo lịch CCS (mục 4–6)"
CAT_HOL = "🎌 Ngày lễ – theo Xếp lịch → Lịch trực Lễ (mục L1–L3)"
CAT_CHK = "🔎 Rà soát định kỳ – hậu kiểm lịch trực + tổng đài (mục 7)"
VERIFY_MINUTES = 5
# Danh sách SML mặc định ngày thường áp dụng từ 08:00 (anh HuyLV 11/11): ca CCS bắt đầu từ giờ mở tổng đài tới trước giờ này
# = 'ca sớm' -> thêm SML trước ca, tới giờ này gỡ SML tool đã thêm mà không có trong danh sách mặc định
EARLY_UNTIL = "08:00"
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
    have = (load_state(ctx.group_id).get("tet_backup") or {}).get(s.base) or {}
    read = {q: s.read_queue(q) for q in p["tet_queues"] if q not in have}     # đọc tổng đài NGOÀI khóa state
    with state_tx(ctx.group_id) as state:
        saved = state.setdefault("tet_backup", {}).setdefault(s.base, {})
        for q, smls in read.items():
            if q not in saved:
                saved[q] = smls
                ctx.log(f"[{s.name}] Hàng đợi Tết {q}: lưu danh sách hiện tại ({len(smls)} người) để sáng mai trả lại.")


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


STATE_BAK = STATE_FILE + ".bak"
STATE_LOCK = "state.lock"
STATE_LOCK_TIMEOUT = 60.0
_state_guard = threading.RLock()            # server có nhiều luồng; khóa file chỉ phân biệt TIẾN TRÌNH
_state_held = threading.local()             # số tầng state_tx lồng nhau của luồng này -> khóa file chỉ lấy 1 lần


def load_state(group_id) -> dict:
    """Đọc state.json. File hỏng -> đọc bản .bak (bản tốt trước lần ghi cuối) và báo log, KHÔNG trả {} im lặng
    (trả {} rồi ghi lại = xóa sạch sổ trả tổng đài / Work 59 – báo cáo kiến trúc 11/11, C1)"""
    folder = state_dir(group_id)
    for name in (STATE_FILE, STATE_BAK):
        try:
            return json.loads((folder / name).read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as exc:
            logging.getLogger("ppc_web").error("state.json nhóm %s: không đọc được %s (%s) – thử bản dự phòng",
                                               group_id, name, exc)
    return {}


@contextlib.contextmanager
def _state_lock(group_id):
    """Khóa liên tiến trình quanh 1 lần đọc-sửa-ghi state.json (lượt trực, Báo cáo đầu ngày, server khi ✔ Chốt lịch).
    Lồng nhau trong cùng luồng được (chỉ khóa 1 lần)."""
    import msvcrt

    with _state_guard:
        depth = getattr(_state_held, "depth", 0)
        if depth:
            _state_held.depth = depth + 1
            try:
                yield
            finally:
                _state_held.depth = depth
            return
        folder = state_dir(group_id)
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / STATE_LOCK, "a+b") as fh:
            deadline = time.monotonic() + STATE_LOCK_TIMEOUT
            while True:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise TimeoutError(f"state.json nhóm {group_id} đang bị tiến trình khác giữ quá "
                                           f"{STATE_LOCK_TIMEOUT:.0f} giây – thử lại sau.")
                    time.sleep(0.1)
            _state_held.depth = 1
            try:
                yield
            finally:
                _state_held.depth = 0
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)


def _write_state(group_id, state):
    folder = state_dir(group_id)
    folder.mkdir(parents=True, exist_ok=True)
    text = json.dumps(state, ensure_ascii=False, indent=1)
    tmp = folder / f"{STATE_FILE}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"    # tên riêng: tiến trình khác không giẫm
    tmp.write_text(text, encoding="utf-8")
    target = folder / STATE_FILE
    try:
        # Windows: file đích đang bị mở (lượt khác đang đọc, diệt virus quét) -> replace báo Access denied -> thử lại
        for attempt in range(8):
            try:
                if target.exists():
                    shutil.copyfile(target, folder / STATE_BAK)     # bản tốt gần nhất cho load_state khi file chính hỏng
                os.replace(tmp, target)
                return
            except PermissionError:
                time.sleep(0.25 * (attempt + 1))
        raise PermissionError(f"Không ghi được {target} (file đang bị khóa) – lần ghi này bị bỏ, file cũ còn nguyên.")
    finally:
        with contextlib.suppress(OSError):
            tmp.unlink()


def save_state(group_id, state):
    """Ghi đè cả state (có khóa). Đọc-sửa-ghi thì dùng state_tx để không đè phần tiến trình khác vừa ghi."""
    with _state_lock(group_id):
        _write_state(group_id, state)


@contextlib.contextmanager
def state_tx(group_id):
    """with state_tx(gid) as state: ...sửa state... -> đọc + ghi trong 1 khóa. Lỗi giữa chừng -> không ghi gì.
    Không gọi tổng đài / CCS bên trong (giữ khóa lâu làm lượt khác chờ)."""
    outer = getattr(_state_held, "tx", None)
    if outer is not None and outer[0] == group_id:
        yield outer[1]                      # lồng trong 1 state_tx khác -> dùng chung bản đang sửa, khối ngoài ghi 1 lần
        return
    with _state_lock(group_id):
        state = load_state(group_id)
        _state_held.tx = (group_id, state)
        try:
            yield state
        finally:
            _state_held.tx = None
        save_state(group_id, state)         # qua save_state (khóa lồng được) -> test thay load/save_state vẫn đúng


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
        # Hàng đợi Phòng 2 (anh HuyLV 31/10): Phòng 1 bình thường có trong 6901 (tràn P2); 6805 (chính P2) chỉ khi sự vụ.
        # Gỡ NV Phòng 1 ở CẢ 2; thêm người Nghe chỉ vào 6901; KHÔNG BAO GIỜ thêm / gỡ SML Phòng 2. Ô để trống = không làm.
        "p2_queues": [{"q": q, "add": add} for q, add in (
            (str(cfg.get("p2_queue_main", "6805") or "").strip(), False),
            (str(cfg.get("p2_queue_overflow", "6901") or "").strip(), True)) if q],
        "p1_smls": _p1_smls(_staff(ctx)),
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


def _mark_first59(sessions):
    """Đánh dấu mốc đầu tiên trong ngày (mốc đó còn ngắt Work 59 ngày thường – _w59_reset) để 'Việc sẽ làm' ghi ra"""
    first = next((k for k in sorted(sessions) if sessions[k].get("start")), None)
    if first:
        sessions[first]["_first59"] = True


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
            if added or removed:
                out.append(f"Hàng đợi {q}: " + " · ".join(
                    ([f"➕ thêm {pbx.fmt_smls(added, names)}"] if added else [])
                    + ([f"➖ gỡ {pbx.fmt_smls(removed, names)}"] if removed else [])) + f" → {len(new)} người")
            else:
                out.append(f"Hàng đợi {q}: không đổi ({len(new)} người)")
            baseline[q] = new
        for x in p.get("p2_queues") or []:
            q = x["q"]
            cur = [str(s) for s in baseline.get(q) or []]
            new = _p2_target(cur, nghe, remove, p["p1_smls"], mode, x["add"])
            added, removed = [s for s in new if s not in cur], [s for s in cur if s not in new]
            if added or removed:
                out.append(f"Hàng đợi {_q_label(p, q)}: " + " · ".join(
                    ([f"➕ thêm {pbx.fmt_smls(added, names)}"] if added else [])
                    + ([f"➖ gỡ {pbx.fmt_smls(removed, names)}"] if removed else [])))
            else:
                out.append(f"Hàng đợi {_q_label(p, q)}: không đổi")
            baseline[q] = new
        no_sml = [a for a in plan["nghe"] + plan["not_nghe_p1"] if not duty_auto.smls_of([a], staff)]
        if no_sml:
            out.append(f"Bỏ qua (chưa có SML trong Nhân sự): {', '.join(no_sml)}")
        if plan.get("hol") and p["queues"][1:2]:
            out.append(f"Hàng đợi {p['queues'][1]}: ➕ SML Phòng 2 đang trực lễ lúc {plan['start']} (đọc lịch CCS lúc chạy mốc)")
    else:
        out.append("Hàng đợi: mục 1 đang Tắt – không đổi")
    if _on(steps, "ccs"):
        for r in plan.get("pm_rows") or []:
            out.append(f"CCS dòng '{r['row']}': thêm {', '.join(r['accs'])} (ai đã có thì bỏ qua)")
    if _on(steps, "w59"):
        why = f" ({plan['why']})" if plan.get("why") else ""
        if plan.get("_first59"):
            keep = {a.lower() for a in _w59_people(plan)[0]}
            daily = [str(a) for a in ctx.cfg.get("daily_day_accs") or [] if str(a).lower() not in keep]
            out.append("Work 59 (mốc đầu tiên trong ngày): đọc % thật, ai đang nhận mà lịch không cho nhận → ngắt 0%"
                       + (f", gồm acc ca ngày {', '.join(daily)}" if daily else "")
                       + " · ghi lại % ngày thường, sáng ngày làm việc kế tiếp trả")
        if plan.get("w59_close"):
            # người không còn trực lúc mốc -> ngắt vì HẾT CA (không phải lý do Work 59 của mốc, vd 'chỉ 1 người trực')
            on = {a.lower() for a in plan.get("people") or []}
            ended = [a for a in plan["w59_close"] if a.lower() not in on]
            other = [a for a in plan["w59_close"] if a.lower() in on]
            if ended:
                out.append(f"Work 59: ngắt {', '.join(ended)} (hết ca – ngắt nhận việc mới)")
            if other:
                out.append(f"Work 59: ngắt {', '.join(other)}{why}")
        w59, blocked = _w59_people(plan)
        if w59:
            daily = {str(a).lower() for a in ctx.cfg.get("daily_day_accs") or []}
            rec = [a for a in w59 if a.lower() not in daily]
            out.append(f"Work 59: mở {', '.join(w59)}{why}"
                       + ((" · sáng ngày làm việc kế tiếp ngắt" + ("" if rec == w59 else f" {', '.join(rec)}")) if rec else ""))
        elif blocked and not plan.get("w59_close"):
            out.append(f"Work 59: không mở{why}")
    return out


def _extended_actions(p, x, baseline, staff, w59=False) -> list:
    import duty_auto
    import pbx

    names, add = _sml_names(staff), duty_auto.smls_of(x["p1"] + x["p2"], staff)
    out = [f"Giờ tổng đài: giờ kết thúc {x['normal_finish']} → {x['end']}"]
    for q in p["queues"]:
        cur = [str(s) for s in baseline.get(q) or []]
        new = duty_auto.queue_target(cur, add, [], set(), "add")
        added = [s for s in new if s not in cur]
        out.append(f"Hàng đợi {q}: ➕ thêm {pbx.fmt_smls(added, names)}" if added else f"Hàng đợi {q}: không đổi (đã có đủ)")
        baseline[q] = new
    add_p1 = [s for s in add if s in p["p1_smls"]]
    for y in p.get("p2_queues") or []:
        cur = [str(s) for s in baseline.get(y["q"]) or []]
        new = _p2_target(cur, add_p1, [], p["p1_smls"], "add", y["add"])
        if new != cur:
            out.append(f"Hàng đợi {_q_label(p, y['q'])}: ➕ thêm {pbx.fmt_smls([s for s in new if s not in cur], names)}")
        else:
            out.append(f"Hàng đợi {_q_label(p, y['q'])}: không đổi")
        baseline[y["q"]] = new
    if x.get("unknown"):
        out.append(f"Bỏ qua (chưa có trong Nhân sự): {', '.join(x['unknown'])}")
    people = {str(a.get("acc", "")).lower(): a for a in staff}
    p1 = [a for a in x["p1"] if (people.get(a.lower()) or {}).get("dept", "p1") == "p1"]
    if w59 and p1:
        out.append(f"Work 59: mở {', '.join(p1)} · sáng hôm sau ngắt")
    out.append("Sáng hôm sau: trả giờ tổng đài + hàng đợi về bình thường")
    return out


def _p1_smls(staff):
    return {str(p.get("sml")).strip() for p in staff if p.get("dept") == "p1" and str(p.get("sml") or "").strip()}


def _p2_target(current, nghe, remove, p1, mode, add) -> list:
    """Hàng đợi Phòng 2 (6805 / 6901): CHỈ đụng SML Phòng 1. Gỡ như hàng đợi Phòng 1 (Thêm: NV Phòng 1 làm buổi đó mà không
    Nghe · Ghi đè: mọi SML Phòng 1 không Nghe); thêm người Nghe Phòng 1 chỉ khi add (6901). SML Phòng 2 giữ nguyên."""
    drop = (set(p1) - set(nghe)) if mode == "overwrite" else (set(remove) & set(p1))
    out = [s for s in current if s not in drop]
    if add:
        out += [s for s in dict.fromkeys(nghe) if s in p1 and s not in out]
    return out


def _p1_restore(current, p1_normal, p1) -> list:
    """Trả hàng đợi Phòng 2 về bình thường: phần Phòng 2 giữ đúng như đang có trên tổng đài (thứ tự giữ nguyên),
    phần Phòng 1 = đúng danh sách bình thường đã lưu"""
    return [s for s in current if s not in p1] + [s for s in dict.fromkeys(p1_normal) if s in p1]


def _all_queues(p) -> list:
    """Hàng đợi Phòng 1 (6801 / 6803, + hàng đợi Tết) rồi tới hàng đợi Phòng 2 (6805 / 6901)"""
    return p["queues"] + [x["q"] for x in p.get("p2_queues") or [] if x["q"] not in p["queues"]]


def _q_label(p, q) -> str:
    return f"{q} (Phòng 2 – phần Phòng 1)" if q not in p["queues"] else q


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


def _journal(group_id, base, kind, key, added, removed):
    """Sổ ghi tool đã đổi gì (chỉ lần lưu thật) trên từng server: hàng đợi -> SML tool thêm / gỡ (thêm rồi gỡ = triệt
    tiêu), giờ tổng đài -> mã dòng (theo cấu hình bình thường). Sáng hôm sau ô 5a Tắt chỉ trả đúng phần này"""
    with state_tx(group_id) as state:
        srv = state.setdefault("tool_changes", {}).setdefault(base.rstrip("/"), {})
        if kind == "rows":
            srv["rows"] = list(dict.fromkeys(srv.get("rows", []) + [str(r) for r in added]))
        else:
            q = srv.setdefault("queues", {}).setdefault(str(key), {"added": [], "removed": []})
            for mine, other, xs in ((q["added"], q["removed"], added), (q["removed"], q["added"], removed)):
                for x in map(str, xs):
                    if x in other:
                        other.remove(x)
                    elif x not in mine:
                        mine.append(x)


def _undo_tool(current, change, normal) -> list:
    """Chỉ trả phần tool đã đổi về mặc định: gỡ SML tool thêm (nếu không có trong danh sách mặc định), thêm lại SML tool
    gỡ (nếu có trong mặc định). SML người sửa tay giữ nguyên"""
    drop = {x for x in change.get("added", []) if x not in normal}
    back = [x for x in change.get("removed", []) if x in normal and x not in current]
    return [x for x in current if x not in drop] + back


def _for_each_server(ctx, p, real_queues, real_timegroup, fn, record=True):
    """Mở từng server tổng đài, đăng nhập, gọi fn(session); có lưu thật (hoặc còn thay đổi chưa Apply từ lần trước)
    -> Apply Config, chờ xong. 1 server Apply lỗi -> ghi lại, vẫn làm server sau.
    record: ghi sổ tool_changes mọi lần lưu thật (lượt trả về bình thường thì không)"""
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
                if record:
                    session.on_saved = lambda kind, key, a, b, base=session.base: _journal(ctx.group_id, base, kind, key, a, b)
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
    queues = {q: s.read_queue(q) for q in p["queues"]}
    for x in p.get("p2_queues") or []:
        if x["q"] not in queues:
            queues[x["q"]] = [sml for sml in s.read_queue(x["q"]) if sml in p.get("p1_smls", ())]
    return {"queues": queues,
            "rows": s.read_timegroup(p["timegroup"]) if p["timegroup"] else {}}


def _remember(ctx, s, p, day, label):
    """Sau khi tool cấu hình xong 1 server: đọc lại hiện trạng làm MỐC cho các lượt rà soát sau"""
    try:
        seen = _read_server(s, p)
    except Exception as exc:
        ctx.log(f"[Rà soát] [!] Không đọc lại được {s.name} để làm mốc so sánh: {str(exc).splitlines()[0][:150]}")
        return
    with state_tx(ctx.group_id) as state:
        watch = state.get("watch") if (state.get("watch") or {}).get("day") == day.isoformat() else {"day": day.isoformat()}
        watch.setdefault("servers", {})[s.base] = {**seen, "at": datetime.datetime.now().strftime("%H:%M"), "by": label}
        state["watch"] = watch


def pbx_fmt(smls, names) -> str:
    import pbx

    return pbx.fmt_smls(sorted(smls), names)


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
    # so theo ngày áp dụng, không theo mã dòng (FreePBX đổi mã mỗi lần Submit, 2 server khác mã)
    old_rows = {pbx.row_sig(r): r for r in (old.get("rows") or {}).values()}
    new_rows = {pbx.row_sig(r): r for r in (new.get("rows") or {}).values()}
    for sig, row in new_rows.items():
        prev = old_rows.get(sig)
        if prev is None:
            out.append(f"Giờ tổng đài: có dòng mới {pbx.row_days(row)} "
                       f"{pbx.row_time(row, 'start')}–{pbx.row_time(row, 'finish')}")
            continue
        a = f"{pbx.row_time(prev, 'start')}–{pbx.row_time(prev, 'finish')}"
        b = f"{pbx.row_time(row, 'start')}–{pbx.row_time(row, 'finish')}"
        if a != b:
            out.append(f"Giờ tổng đài {pbx.row_days(prev)} {a} → {b}")
    for sig, row in old_rows.items():
        if sig not in new_rows:
            out.append(f"Giờ tổng đài: dòng {pbx.row_days(row)} {pbx.row_time(row, 'start')}–{pbx.row_time(row, 'finish')} "
                       "đã bị xóa")
    return out


CHECK_VALA_OPTIONS = ("Gửi mọi lượt (kể cả không thay đổi)", "Chỉ khi có thay đổi / lỗi", "Không gửi")
SYNC_CCS_OPTIONS = ("Chỉ thêm (CCS thừa người -> chỉ cảnh báo)", "Ghi đè (gỡ người Phòng 1 thừa khỏi CCS)")
SYNC_DAYS_AHEAD = 21        # đồng bộ các ngày đã chốt từ hôm nay tới N ngày tới


def _pushed_since_final(group_id, iso, rec) -> bool:
    """Ngày iso đã 'Nhập lên CCS' (task Xếp lịch ghi roster_pushed.json) sau lần ✔ Chốt gần nhất (rec['_at'])?"""
    from web import settings

    try:
        pushed = json.loads((settings.DATA_ROOT / "groups" / str(int(group_id)) / "xep_lich" / "roster_pushed.json")
                            .read_text(encoding="utf-8")).get(iso)
        at = datetime.datetime.strptime(str(rec.get("_at") or ""), "%H:%M %d/%m/%Y")
    except (OSError, ValueError, TypeError):
        return False
    return bool(pushed) and datetime.datetime.fromisoformat(pushed) >= at


def _sync_rosters(ctx, steps, today, now=None) -> tuple:
    """Đồng bộ Lịch đã chốt ↔ Lịch CCS (anh HuyLV chốt 03/11, THIET_KE §7.16), mọi ngày đã chốt từ hôm nay:
      - Thứ 7 ca hành chính (Trực sớm, Sáng, Chiều) + ngày lễ: LỊCH ĐÃ CHỐT là chuẩn -> sửa CCS (Chỉ thêm / Ghi đè)
      - ca khác (Ca 4, ca tối, Thứ 2-6, CN): LỊCH CCS là chuẩn -> sửa lịch đã chốt (người mới: Nghe mặc định, bôi vàng)
    Ca ĐÃ QUA (hôm nay đã hết giờ ca) -> chỉ ghi log (dòng ⚠ vàng), không sửa gì – hậu kiểm, chỉ cập nhật lịch sắp tới.
    Chỉ người Phòng 1. Người Gọi đi sáng làm cả ngày Thứ 7 không đưa lên ca Chiều trước mốc ca Chiều.
    -> (các dòng thay đổi để báo, vấn đề, hôm nay có đổi lịch đã chốt không)"""
    import duty_auto
    import task_xep_lich as xl
    from playwright.sync_api import sync_playwright

    mode = steps.get("sync", "off")
    if mode == "off":
        ctx.log("   • Mục 'đồng bộ lịch' đang Tắt ở tab Cấu hình – bỏ qua.")
        return [], [], False
    real = mode == "real"
    overwrite = str(ctx.cfg.get("duty_sync_ccs_mode") or "").lower().startswith("ghi")
    now = now or datetime.datetime.now()
    before = int(ctx.cfg.get("duty_minutes_before") or 30)
    cfg, done, staff = xl.load_cfg(), xl.load_done(), _staff(ctx)
    last = today + datetime.timedelta(days=SYNC_DAYS_AHEAD)
    days = sorted(datetime.date.fromisoformat(k) for k, v in done.items()
                  if isinstance(v, dict) and today.isoformat() <= k <= last.isoformat())
    if not days:
        ctx.log("   • Không có ngày nào đã ✔ Chốt lịch từ hôm nay – không có gì để đồng bộ.")
        return [], [], False
    changes, problems, today_fin = [], [], False
    unknown = {}      # acc trên CCS chưa có trong Nhân sự -> gộp 1 dòng cuối (thường là Phòng 2 / phòng khác)
    to_push, fin_changed = [], set()
    with sync_playwright() as pw:
        browser, page = xl.open_ccs_session(pw, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
        try:
            page.get_by_role("link", name="Lịch làm việc", exact=True).click()
            fl = page.frame_locator('iframe[name="pnlcontent"]')
            fl.locator("#cbweek").wait_for(timeout=20000)
            ccs_all = {}
            for mon in sorted({d - datetime.timedelta(days=d.weekday()) for d in days}):
                xl._select_week(page, fl, mon)
                ccs_all.update(xl._read_week_grid(page, mon))
            for day in days:
                iso, rec = day.isoformat(), done[day.isoformat()]
                kind = xl.day_kind(day)
                shifts = [x for x in cfg["shifts"] if x["days"] in (kind, "hol") and x["id"] in rec] or \
                    [x for x in cfg["shifts"] if x["days"] == kind]
                cells = {(iso, x["id"]): list(rec.get(x["id"], [])) for x in shifts}
                work = {xl.work_key(a, iso, sid): xl._saved_work(w)
                        for sid, m in (rec.get("_work") or {}).items() for a, w in m.items()}
                hol = duty_auto.roster_kind(cfg, cells, day) == "hol"
                items, _notes = xl.holiday_push_items(cfg, cells) if hol else xl.push_items(cfg, cells, work)
                expected, dist = {}, {}
                for it in items:
                    if it["date"] == day:
                        row = expected.setdefault(it["row"], [])
                        row.extend(a for a in it["accs"] if a not in row)
                        dist[it["row"]] = it["dist"]
                for x in shifts:
                    if x.get("ccs_row"):
                        dist.setdefault(x["ccs_row"], x.get("ccs_dist") or "")
                tolerate = {}
                if day.weekday() == 5 and not hol:
                    held = xl.goi_full_day(cfg, cells, work, iso)
                    for x in shifts:
                        if x.get("kind") != "pm" or not x.get("ccs_row"):
                            continue
                        accs = [a for a in cells.get((iso, x["id"])) or [] if a.lower() in held]
                        hours = xl.shift_hours(x) or xl.BAND_HOURS.get("pm")
                        at = duty_auto.event_time(duty_auto._hm(hours[0]), before) if hours else "13:00"
                        if day < now.date() or (day == now.date() and now.strftime("%H:%M") >= at):
                            row = expected.setdefault(x["ccs_row"], [])     # đã tới mốc ca Chiều -> phải có trên CCS
                            row.extend(a for a in accs if a not in row)
                        else:
                            tolerate.setdefault(x["ccs_row"], []).extend(accs)
                if hol:
                    fin_rows = {x["ccs_row"] for x in shifts if x.get("ccs_row")}
                elif day.weekday() == 5:
                    fin_rows = {x["ccs_row"] for x in shifts if x.get("ccs_row") and x.get("kind") in ("early", "am", "pm")}
                else:
                    fin_rows = set()
                # nhãn dòng trên CCS có thể khác khoảng trắng / gạch nối -> quy về đúng tên dòng trong Xếp lịch
                by_norm = {xl.norm(label): accs for label, accs in (ccs_all.get(iso) or {}).items()}
                ccs_day = {x["ccs_row"]: by_norm.get(xl.norm(x["ccs_row"]), []) for x in shifts if x.get("ccs_row")}
                diff = duty_auto.roster_sync_diff(shifts, {x["id"]: cells[(iso, x["id"])] for x in shifts}, expected,
                                                  ccs_day, staff, fin_rows, tolerate)
                # ca đã qua (hôm nay, hết giờ ca – mọi ca cùng dòng CCS) -> chỉ ghi log ⚠, không đồng bộ
                ended = set()
                if day == now.date():
                    by_row_end = {}
                    for x in shifts:
                        hours = xl.shift_hours(x) or xl.BAND_HOURS.get(x.get("kind"))
                        if x.get("ccs_row") and hours:
                            by_row_end[x["ccs_row"]] = max(by_row_end.get(x["ccs_row"], 0), hours[1])
                    mins = now.hour * 60 + now.minute
                    ended = {row for row, end in by_row_end.items() if mins >= end}
                for d in diff:
                    head = f"{xl.fmt_day(day)} · {d['row']}"
                    if d["row"] in ended:
                        what = (f"thiếu trên CCS: {', '.join(d['add'])}" if d["dir"] == "to_ccs" and d["add"] else "") or \
                            (f"CCS có thêm: {', '.join(d['add'])}" if d["dir"] == "to_fin" and d["add"] else "")
                        more = (f"CCS thừa: {', '.join(d['extra'])}" if d["dir"] == "to_ccs" and d["extra"] else "") or \
                            (f"lịch đã chốt có mà CCS không có: {', '.join(a for _, a in d['remove'])}"
                             if d["dir"] == "to_fin" and d["remove"] else "")
                        txt = "; ".join(x for x in (what, more) if x) or f"acc ngoài Nhân sự: {', '.join(d['unknown'])}"
                        changes.append(f"⚠ {head} (ca đã qua – chỉ ghi log, không đồng bộ): lịch đã chốt khác CCS – {txt}")
                        continue
                    for acc in d["unknown"]:
                        unknown.setdefault(acc, f"{day:%d/%m}")
                    if d["dir"] == "to_ccs":
                        if (d["add"] or d["extra"]) and not _pushed_since_final(ctx.group_id, iso, rec):
                            # T7 / CN / lễ: chưa 'Nhập lên CCS' sau lần chốt -> không tự ghi lên CCS (anh HuyLV 11/11)
                            diffs = "; ".join(x for x in (
                                f"CCS chưa có {', '.join(d['add'])}" if d["add"] else "",
                                f"CCS có thêm {', '.join(d['extra'])}" if d["extra"] else "") if x)
                            changes.append(f"⚠ {head}: {diffs} – ngày này chưa 'Nhập lên CCS' từ lần chốt gần nhất → "
                                           "KHÔNG ghi lên CCS; nhập lịch lên CCS ở Xếp lịch.")
                            continue
                        if d["add"]:
                            changes.append(f"{head}: Lịch đã chốt có {', '.join(d['add'])} mà CCS chưa có → "
                                           + ("đã thêm lên CCS" if real else "SẼ thêm lên CCS (chạy thử)"))
                        if d["extra"]:
                            changes.append(f"{head}: CCS có {', '.join(d['extra'])} mà Lịch đã chốt không có → "
                                           + (("đã gỡ khỏi CCS" if real else "SẼ gỡ khỏi CCS (chạy thử)") if overwrite else
                                              "giữ nguyên (7a Chỉ thêm) – gỡ tay nếu sai"))
                        if d["add"] or (overwrite and d["extra"]):
                            accs = d["want"] + [a for a in d["keep"] if a not in d["want"]] if overwrite else d["add"]
                            to_push.append({"date": day, "row": d["row"], "dist": dist.get(d["row"], ""), "accs": accs,
                                            "replace": overwrite and bool(d["extra"])})
                        continue
                    if not d["add"] and not d["remove"]:
                        continue
                    if not _pushed_since_final(ctx.group_id, iso, rec):
                        # chốt xong chưa 'Nhập lên CCS' -> CCS là lịch cũ, không được lấy làm chuẩn (lỗi 11/11)
                        diffs = "; ".join(x for x in (
                            f"CCS chưa có {', '.join(a for _, a in d['remove'])}" if d["remove"] else "",
                            f"CCS có thêm {', '.join(d['add'])}" if d["add"] else "") if x)
                        changes.append(f"⚠ {head}: {diffs} – ngày này chưa 'Nhập lên CCS' từ lần chốt gần nhất → "
                                       "KHÔNG sửa Lịch đã chốt; nhập lịch lên CCS ở Xếp lịch.")
                        continue
                    txt = ", ".join(x for x in (f"thêm {', '.join(d['add'])}" if d["add"] else "",
                                                f"bớt {', '.join(a for _, a in d['remove'])}" if d["remove"] else "") if x)
                    changes.append(f"{head}: CCS {txt} → " + ("đã cập nhật Lịch đã chốt" if real else
                                                             "SẼ cập nhật Lịch đã chốt (chạy thử)"))
                    if not real:
                        continue
                    for sid, a in d["remove"]:
                        rec[sid] = [x for x in rec.get(sid, []) if x.lower() != a.lower()]
                        (rec.get("_work") or {}).get(sid, {}).pop(a, None)
                    rec[d["sid"]] = list(rec.get(d["sid"], [])) + d["add"]
                    if day.weekday() >= 5 or hol:       # Thứ 7 / CN / lễ có phân việc -> Nghe mặc định + bôi vàng
                        for a in d["add"]:
                            rec.setdefault("_work", {}).setdefault(d["sid"], {})[a] = {"primary": "nghe", "extras": [],
                                                                                       "auto": True}
                    note = f"đồng bộ từ CCS lúc {now:%H:%M %d/%m} – {d['row']}: {txt}"
                    rec["_sync"] = (list(rec.get("_sync") or []) + [note])[-10:]
                    fin_changed.add(iso)
                    today_fin = today_fin or day == today
            if to_push and real:
                ctx.log(f"   • Ghi lên CCS {len(to_push)} ô:")
                _ccs_roster_changed(ctx)
                for it, st in xl.push_to_ccs(page, to_push, ctx.log, ctx.stop_event):
                    if st.startswith("LỖI") or "chưa Gửi thông báo tới Acs" in st:
                        problems.append(f"Đồng bộ lên CCS {xl.fmt_day(it['date'])} {it['row']}: {st}")
        finally:
            browser.close()
    if unknown:
        changes.append(f"Acc trên lịch CCS chưa có trong Nhân sự (không đồng bộ, ca tối không thêm SML): {', '.join(sorted(unknown, key=str.lower))}"
                       " – nếu là người trực (vd Phòng 2) thì thêm vào Nhân sự.")
    if fin_changed:
        # lượt chạy chỉ ghi vào bộ nhớ của lượt -> 'roster_done_sync' (persist_keys) để máy chủ ghi các ngày này vào
        # Lịch đã chốt của Xếp lịch khi lượt xong
        prev = dict(xl.read_config().get("roster_done_sync") or {})
        xl.update_config({xl.DONE_KEY: done, "roster_done_sync": {**prev, **{d: done[d] for d in fin_changed}}})
    return changes, problems, today_fin


# dòng log kỹ thuật của các bước con (đăng nhập...) – lượt rà soát chạy mỗi N phút nên ẩn cho gọn; lỗi vẫn hiện
_CHECK_QUIET = ("Đăng nhập thành công", "Đã đăng nhập trang quản trị", "[Lịch trực CCS] [i]", "Mở Vala để gửi")


def _outlook(ctx, p, day, hm, exp, steps, events) -> dict:
    """Việc còn lại hôm nay theo kế hoạch (mốc chưa tới giờ, bỏ lượt rà soát) -> {mã mốc: 'HH:MM việc'} – mô tả theo lịch
    CCS vừa đọc (ai được thêm SML / mở Work 59) để người dùng biết mốc tới sẽ làm gì"""
    import duty_auto

    staff = _staff(ctx)
    people = duty_auto.staff_index(staff)
    ccs = (exp or {}).get("ccs") or []
    ext = {x["label"]: x for x in duty_auto.extended_shifts(ccs, p["normal_rows"], day, staff)} if p["normal_rows"] else {}
    rows = {r["label"]: r for r in ccs}
    ran = {x.split(":", 1)[1] for x in _ledger(load_state(ctx.group_id), day)["ran"] if x.startswith("ext:")}

    def mode(key):
        return {"real": "", "dry": " [chạy thử]"}.get(steps.get(key), " [TẮT]")

    out = {}
    for e in sorted(events, key=lambda e: e["time"]):
        kind, _, label = e["id"].partition(":")
        if kind == "chk" or e["time"] <= hm and not e.get("late"):
            continue
        if kind == "ext" and label in ext and label in ran:
            x = ext[label]
            text = (f"{label}: ✔ đã cấu hình sớm (giờ tới {x['end']}) – tới mốc không làm lại; rà soát giữ đúng theo lịch "
                    "CCS (ai bị bỏ: gỡ SML + ngắt Work 59 · ai mới vào: thêm SML + mở Work 59)")
        elif kind == "ext" and label in ext:
            x = ext[label]
            text = f"{label}: nới giờ đóng tổng đài {x['normal_finish']} → {x['end']}{mode('ext')}"
            who = [a for a in x["p1"] + x["p2"] if duty_auto.smls_of([a], staff)]
            no_sml = [a for a in x["p1"] + x["p2"] if a not in who]
            p2q = [x["q"] for x in p.get("p2_queues") or [] if x["add"]] if any(a in x["p1"] for a in who) else []
            text += f" · thêm SML {', '.join(who)} vào {' + '.join(p['queues'] + p2q)}" if who else ""
            text += f" · ⚠ {', '.join(no_sml)} CHƯA CÓ SML trong Nhân sự – không thêm được vào hàng đợi" if no_sml else ""
            text += f" · mở Work 59: {', '.join(x['p1'])}{mode('ext59')}" if x["p1"] else ""
            text += f" · bỏ qua (chưa có trong Nhân sự): {', '.join(x['unknown'])}" if x["unknown"] else ""
        elif kind == "ext":
            text = f"{label}: lịch CCS không còn người trực ca kéo dài → tới mốc sẽ không làm gì"
        elif kind == "ca":
            accs = (rows.get(label) or {}).get("accs") or []
            known = [a for a in accs if a.lower() in people]
            text = f"{label}: kiểm tra SML {', '.join(known) or '(không ai trong Nhân sự)'} có trong hàng đợi, thiếu thì thêm{mode('ca4')}"
            text += f" · bỏ qua (chưa có trong Nhân sự): {', '.join(a for a in accs if a not in known)}" if len(known) < len(accs) else ""
        elif kind == "ca59":
            accs = [a for r in ccs if r["label"] in _ca4_labels() for a in r.get("accs") or []]
            p1 = [a for a in accs if (people.get(a.lower()) or {}).get("dept", "p1") == "p1" and a.lower() in people]
            text = f"mở Work 59 cho người trực Ca 4: {', '.join(p1) or '(không ai)'}{mode('ca4w59')}"
        else:
            text = e.get("label") or e["id"]
        out[e["id"]] = f"{e['time']} {text}"
    return out


def _check_head(synced, found, new_alerts, fixed, gone, plan_new, errors) -> list:
    """Tóm tắt 1 lượt rà soát cho tab 📅 Hôm nay: ['lịch trực đổi 1 chỗ', 'tổng đài lệch lịch 2 chỗ', '2 lỗi'] ([] = không có gì mới)"""
    lech = [x for x in new_alerts if not x.startswith("[LỖI]")]
    parts = ((synced, "lịch trực đổi {} chỗ"), (found, "có người sửa tay tổng đài ({})"), (lech, "tổng đài lệch lịch {} chỗ"),
             (fixed, "đã tự sửa {} chỗ"), (gone, "hết lệch {} chỗ"), (plan_new, "kế hoạch đổi {} mốc"), (errors, "{} lỗi"))
    return [t.format(len(n)) for n, t in parts if n]


def _check(ctx, p, day) -> tuple:
    """Rà soát (hậu kiểm, anh HuyLV 03/11) – log + Vala theo góc nhìn người dùng:
      ① Lịch trực: có gì MỚI so với lần trước (đồng bộ Lịch đã chốt ↔ Lịch CCS, mục 7) – lịch hôm nay đổi -> lập lại mốc
      ② Tổng đài: có người sửa tay không, đúng lịch lúc này không (ô 'tự sửa'), 2 server có giống nhau không
      ③ Kế hoạch còn lại hôm nay: mốc tới sẽ làm gì (🆕 = mới / đổi so với lần rà soát trước)
    Chỗ đã báo mà vẫn còn chỉ ghi 1 dòng đếm, không gửi lại; lỗi mới mới 🔔"""
    import duty_auto

    _check_pbx(p)
    names = _sml_names(_staff(ctx))
    state = load_state(ctx.group_id)
    watch = state.get("watch") if (state.get("watch") or {}).get("day") == day.isoformat() else None
    found, fresh, errors = [], False, []
    reads = {}
    dry_run = bool(ctx.params.get("dry_run"))
    today = day == datetime.date.today()
    log = ctx.log

    def quiet(msg, *a, **k):
        if not any(x in str(msg) for x in _CHECK_QUIET):
            log(msg, *a, **k)

    def work(s):
        reads[s.base] = _read_server(s, p)
        if s.pending_apply():
            errors.append(f"{s.name}: còn thay đổi đã lưu nhưng CHƯA Apply Config (nút Apply Config đang đỏ) – vào trang "
                          "tổng đài bấm Apply.")

    now = datetime.datetime.now().strftime("%H:%M")
    steps = _steps(ctx)
    prev_all = state.get("alerts") or {}
    prev = prev_all if prev_all.get("_day") == day.isoformat() else {"_day": day.isoformat()}
    ctx.log = quiet
    try:
        ctx.log(f"===== RÀ SOÁT {now} · {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m}"
                + (" · CHẠY THỬ (chỉ ghi log, không sửa gì)" if dry_run else "") + " =====")
        # ---- ① lịch trực
        ctx.log("① Lịch trực – Lịch đã chốt so với lịch CCS:")
        synced, sync_problems, today_fin, sync_keys = [], [], False, {}
        try:
            synced, sync_problems, today_fin = _sync_rosters(ctx, steps, day)
        except InterruptedError:
            raise
        except Exception as exc:
            sync_problems.append(f"Chưa đồng bộ được lịch: {str(exc).splitlines()[0][:200]}")
        past = [x for x in synced if x.startswith("⚠")]               # ca đã qua: chỉ ghi log (vàng), không Vala / 🔔
        sync_keys = {f"sync:{x}": x for x in synced if not x.startswith("⚠")}
        synced = [x for k, x in sync_keys.items() if not isinstance(prev.get(k), dict)]
        old = [x for k, x in sync_keys.items() if isinstance(prev.get(k), dict)]
        for k, x in sync_keys.items():
            prev.setdefault(k, {"at": now, "text": x})
        for line in synced + past:
            ctx.log(f"   • {line}")
        for e in sync_problems:
            ctx.log(f"   [!] {e}")
        if old:
            ctx.log(f"   • {len(old)} chỗ đã báo ở lượt trước, vẫn còn (không báo lại) – xem lượt "
                    f"{min(prev[k]['at'] for k in sync_keys if k not in {f'sync:{x}' for x in synced})}.")
        if steps.get("sync") != "off" and not synced and not old and not sync_problems:
            ctx.log("   ✔ Không có gì thay đổi – 2 lịch khớp nhau.")
        if synced and steps.get("sync") == "real" and any("Lịch đã chốt" in x and "đã cập nhật" in x for x in synced):
            ctx.log("   ⇒ Đã lưu Lịch đã chốt: mở Xếp lịch (và tải lại ảnh lịch) sẽ thấy lịch mới – người mới thêm phân "
                    "Nghe, bôi vàng (Thứ 7 / CN / lễ).")
        errors += sync_problems
        # ---- ② tổng đài
        ctx.log("② Tổng đài (voipca, voipcg):")
        try:
            _for_each_server(ctx, p, False, False, work)
        except InterruptedError:
            raise
        except Exception as exc:
            errors.append(f"Không đọc được tổng đài: {str(exc).splitlines()[0][:200]}")
        for base in p["servers"]:
            if base not in reads and not any(base.split("//")[-1].split(".")[0] in e for e in errors):
                errors.append(f"{base.split('//')[-1]}: chưa đọc được (lỗi đăng nhập / mạng?).")
        ok_manual, ok_plan = [], []
        for base, seen in reads.items():
            name = base.split("//")[-1].split(".")[0]
            old_seen = ((watch or {}).get("servers") or {}).get(base)
            if not old_seen:
                fresh = True
                continue
            diff = _diff_server(old_seen, seen, names)
            if not diff:
                ok_manual.append(old_seen.get("at"))
            for line in diff:
                ctx.log(f"   [!] [{name}] có người sửa tay (so với {old_seen.get('at')}): {line}")
                found.append({"at": now, "server": name, "text": line, "since": old_seen.get("at")})
        alerts, fixed, exp, fix_error, remembered = {}, [], None, "", False
        autofix = str(ctx.cfg.get("duty_check_autofix") or "").startswith("Bật")
        fix_real = not dry_run
        if reads and today:
            try:
                exp = _expected_now(ctx, p, day, datetime.datetime.now())
                if not exp["ccs_ok"]:
                    # không biết ca tối / Ca 4 đang có ai -> so tiếp sẽ 'trả giờ' nhầm giữa ca kéo dài: bỏ so + tự sửa lượt này
                    errors.append("Không đọc được lịch CCS → lượt này KHÔNG so tổng đài với lịch và KHÔNG tự sửa "
                                  "(tránh trả giờ / gỡ SML nhầm khi đang có ca kéo dài).")
                    exp = None
                for base, seen in reads.items() if exp else []:
                    name = base.split("//")[-1].split(".")[0]
                    devs = _deviations(exp, seen, p)
                    if not devs:
                        ok_plan.append(name)
                    for key, text in devs:
                        alerts[f"{name}:{key}"] = f"[{name}] {text}"
            except InterruptedError:
                raise
            except Exception as exc:
                errors.append(f"Không so được tổng đài với lịch: {str(exc).splitlines()[0][:300]}")
        bases = list(reads)
        same = True
        for other in bases[1:]:
            for line in _diff_server(reads[bases[0]], reads[other], names):
                same = False
                key = f"2server:{line}"
                alerts[key] = f"{bases[0].split('//')[-1].split('.')[0]} ≠ {other.split('//')[-1].split('.')[0]}: {line}"
        if reads:
            good = []
            if fresh:
                good.append("lượt đầu hôm nay – đã ghi hiện trạng làm mốc so")
            elif len(ok_manual) == len(reads):
                good.append(f"không ai sửa tay từ {max(str(x) for x in ok_manual)}")
            if today and len(ok_plan) == len(reads):
                good.append("đúng như lịch trực lúc này")
            if len(reads) > 1 and same:
                good.append("2 server giống nhau")
            if good:
                ctx.log("   ✔ " + " · ".join(good) + ".")
        if alerts and autofix and exp:
            overwrite = str(ctx.cfg.get("duty_queue_mode") or "").lower().startswith("ghi")
            plan_alerts = [k for k in alerts if not k.startswith("2server:")]
            if plan_alerts:
                try:
                    fixed = _autofix(ctx, p, exp, overwrite, fix_real)
                    remembered = fix_real          # _autofix đã đọc lại 2 server SAU khi sửa làm mốc so
                    if not fix_real:
                        for line in fixed:
                            ctx.log(f"   • Tự sửa (chạy thử – chưa lưu): {line}")
                        fixed = []
                except InterruptedError:
                    raise
                except Exception as exc:
                    fix_error = str(exc).splitlines()[0][:300]
                    errors.append(f"Tự sửa tổng đài chưa được: {fix_error}")
        # Work 59 theo sổ 'tool đã làm': người bị bỏ khỏi lịch -> ngắt 0% (hồ sơ đang giữ để Báo cáo đầu ngày chia);
        # người mới vào ca mà mốc mở 59 đã chạy -> mở bù 100%
        cut59 = [d["acc"] for d in (exp or {}).get("cut59") or []]
        open59 = (exp or {}).get("open59") or []
        for d in (exp or {}).get("cut59") or []:
            alerts[f"w59:cắt:{d['acc']}"] = f"{d['acc']} đã bỏ khỏi {d['row']} nhưng Work 59 vẫn mở (tool đã mở)"
        for d in open59:
            alerts[f"w59:mở:{d['acc']}"] = f"{d['acc']} mới vào {d['why']} nhưng Work 59 chưa mở"
        if (cut59 or open59) and autofix:
            if not fix_real:
                if cut59:
                    ctx.log(f"   • Tự sửa (chạy thử – chưa lưu): SẼ ngắt Work 59 (0%) cho {', '.join(cut59)}")
                if open59:
                    ctx.log(f"   • Tự sửa (chạy thử – chưa lưu): SẼ mở Work 59 (100%) cho {', '.join(d['acc'] for d in open59)}")
            else:
                try:
                    done_cut, done_open, probs = _w59_review(ctx, day, cut59, open59)
                    if done_cut:
                        fixed.append(f"ngắt Work 59 (0%) cho {', '.join(done_cut)} – hồ sơ đang giữ để Báo cáo đầu ngày chia")
                    if done_open:
                        fixed.append(f"mở Work 59 (100%) cho {', '.join(done_open)} – sáng mai Báo cáo đầu ngày ngắt + chia")
                    errors += probs
                except InterruptedError:
                    raise
                except Exception as exc:
                    fix_error = str(exc).splitlines()[0][:300]
                    errors.append(f"Chưa mở / ngắt được Work 59 ({', '.join(cut59 + [d['acc'] for d in open59])}): "
                                  f"{fix_error} – làm tay.")
        if exp and autofix and fix_real and not fix_error and exp.get("duty"):
            # tự sửa đã thêm SML cho người đang trực (kể cả người mới vào ca) -> ghi sổ để lỡ bị bỏ thì gỡ lại
            _ledger_add(ctx.group_id, day, items=exp["duty"])
        for e in errors:
            alerts[f"lỗi:{e[:80]}"] = f"[LỖI] {e}"
        if reads and day.weekday() < 5 and not alerts:
            first = reads[bases[0]]
            for q in p["queues"]:
                normal = {str(x) for x in p["normal_queues"].get(q) or []}
                cur = set(first["queues"].get(q) or [])
                planned = set((exp or {}).get("have", {}).get(q) or {})      # tool chủ động thêm (Ca 4, ca tối) -> không tính
                more, less = cur - normal - planned, normal - cur
                if normal and (more or less):
                    alerts[f"bt:{q}:{','.join(sorted(more))}|{','.join(sorted(less))}"] = (
                        f"Hàng đợi {q} khác danh sách bình thường đã lưu (thêm {pbx_fmt(more, names)}, thiếu {pbx_fmt(less, names)})")
        # chống báo lặp: chỉ báo chỗ lệch MỚI + chỗ đã HẾT lệch; chỗ còn lệch chỉ đếm
        drift = state.get("normal_drift") or {}
        new_alerts, still, gone = [], [], []
        for key, text in alerts.items():
            if key.startswith("bt:"):
                since = drift.setdefault(key, day.isoformat())
                if (day - datetime.date.fromisoformat(since)).days >= DRIFT_DAYS and key not in prev:
                    new_alerts.append(f"{text} liên tục từ {datetime.date.fromisoformat(since):%d/%m} – nếu đây là danh sách "
                                      "mới, vào tab Cấu hình → Tổng đài bấm 'Lấy từ tổng đài hiện tại' rồi 'Dùng kết quả vừa lấy'.")
                    prev[key] = {"at": now, "text": text}
                continue
            if isinstance(prev.get(key), dict):
                still.append(f"{text} (từ {prev[key]['at']})")
            else:
                new_alerts.append(text)
                prev[key] = {"at": now, "text": text}
        for key in [k for k in prev if k != "_day" and k not in alerts and k not in sync_keys]:
            if not key.startswith(("bt:", "sync:")) and isinstance(prev[key], dict):
                old = prev[key]["text"]
                # lỗi cũ: bỏ phần hướng dẫn sau " – " (vd "vào trang tổng đài bấm Apply") để khỏi đọc như lỗi vẫn còn
                gone.append(f"đã ổn, hết lỗi «{old[7:].split(' – ')[0]}»" if old.startswith("[LỖI] ") else old)
            prev.pop(key)
        for text in new_alerts:
            ctx.log(f"   ⚠ {text}" if not text.startswith("[LỖI]") else f"   {text}")
        for line in fixed:
            ctx.log(f"   ✔ Đã tự sửa: {line}")
        if alerts and not autofix and any(not k.startswith(("2server:", "lỗi:", "bt:")) for k in alerts):
            ctx.log("   • Ô 'tự sửa tổng đài' đang Tắt → chỉ báo, không sửa.")
        if still:
            ctx.log(f"   • {len(still)} chỗ lệch đã báo, vẫn còn (không báo lại): " + "; ".join(still))
        for text in gone:
            ctx.log(f"   ✔ Hết lệch: {text}")
        errors = [e for e in errors if f"[LỖI] {e}" in new_alerts]      # lỗi cũ đã báo -> không 🔔 lại
        # ---- ③ kế hoạch còn lại hôm nay
        plan_new, outlook = [], {}
        if today:
            ctx.log("③ Kế hoạch còn lại hôm nay:")
            st = load_state(ctx.group_id)
            events = ((st.get("plan") or {}).get(day.isoformat()) or {}).get("events") or []
            ext_list = duty_auto.extended_shifts(exp["ccs"] or [], p["normal_rows"], day, _staff(ctx))                 if exp and p["normal_rows"] else []
            ext_now = {x["label"] for x in ext_list}
            ext_plan = {e["id"].split(":", 1)[1] for e in events if e["id"].startswith("ext:")}
            changed = today_fin or (exp is not None and _on(steps, "ext") and ext_now != ext_plan)
            if changed and not dry_run:
                buf = []
                ctx.log = lambda m, *a, **k: buf.append(str(m))       # lập lại kế hoạch: chỉ ghi kết quả, không cả trang log
                try:
                    _plan(ctx, p, steps, day, replan=True)
                finally:
                    ctx.log = quiet
                st = load_state(ctx.group_id)
                events = ((st.get("plan") or {}).get(day.isoformat()) or {}).get("events") or []
                ctx.log("   • Lịch hôm nay đổi → đã lập lại các mốc còn lại:")
            elif changed:
                ctx.log("   • Lịch hôm nay đổi → chạy thật sẽ lập lại các mốc (lượt chạy thử: kế hoạch chưa đổi). Mốc ca tối đọc "
                        "lịch CCS lúc chạy nên vẫn theo lịch mới.")
                before = int(ctx.cfg.get("duty_minutes_before") or 30)
                events = events + [{"id": f"ext:{x['label']}", "time": duty_auto.event_time(x["start"], before), "late": True}
                                   for x in ext_list if x["label"] not in ext_plan]
            old_outlook = st.get("outlook") if (st.get("outlook") or {}).get("_day") == day.isoformat() else {}
            if exp is None and old_outlook:
                # chưa đọc được lịch CCS -> không đoán lại kế hoạch (tránh báo nhầm 'không còn ai trực ca tối'), giữ như lần trước
                ctx.log("   • Chưa đọc được lịch CCS – kế hoạch giữ như lượt trước:")
                outlook = {k: v for k, v in (old_outlook or {}).items() if k != "_day" and v.split(" ", 1)[0] > now}
            else:
                outlook = _outlook(ctx, p, day, now, exp, {k: step_mode(ctx.cfg, k) for k in STEPS}, events)
            for key, text in outlook.items():
                is_new = bool(old_outlook) and old_outlook.get(key) != text and not key.startswith("ver:")
                ctx.log(f"   • {'🆕 ' if is_new else ''}{text}")
                if is_new:
                    plan_new.append(text)
            if not outlook:
                ctx.log("   • Không còn mốc nào hôm nay.")
            chk = [e["time"] for e in events if e["id"].startswith("chk:") and e["time"] > now]
            if chk:
                ctx.log(f"   • Rà soát tiếp: {', '.join(chk[:4])}{' …' if len(chk) > 4 else ''}")
            for key in [k for k in old_outlook if k != "_day" and k not in outlook]:
                if old_outlook[key] > now:       # mốc chưa tới mà bị bỏ (lịch đổi)
                    ctx.log(f"   • 🆕 Bỏ mốc: {old_outlook[key]}")
                    plan_new.append(f"Bỏ mốc: {old_outlook[key]}")
        # ---- lưu trạng thái
        # nội dung từng lượt cho tab 📅 Hôm nay (thay vì chỉ đếm "lệch mới 2, 2 lỗi")
        detail = ([f"Lịch trực: {x}" for x in synced] + [f"[{f['server']}] sửa tay: {f['text']}" for f in found]
                  + new_alerts + [f"Đã tự sửa: {x}" for x in fixed] + [f"Hết lệch: {x}" for x in gone]
                  + [f"Kế hoạch: {x}" for x in plan_new])
        head = _check_head(synced, found, new_alerts, fixed, gone, plan_new, errors)
        with state_tx(ctx.group_id) as state:
            state["normal_drift"] = {k: v for k, v in drift.items() if k in alerts}
            state["alerts"] = prev
            if today and not dry_run:
                state["outlook"] = {"_day": day.isoformat(), **outlook}
            watch = state.get("watch") if (state.get("watch") or {}).get("day") == day.isoformat() else {"day": day.isoformat()}
            for base, seen in reads.items() if not remembered else []:      # đã tự sửa -> giữ mốc đọc sau khi sửa
                watch.setdefault("servers", {})[base] = {**seen, "at": now, "by": "rà soát"}
            state["watch"] = watch
            if found:
                state["watch_changes"] = ((state.get("watch_changes") or [])
                                          + [{**f, "day": day.isoformat()} for f in found])[-100:]
            if getattr(ctx, "run_id", None):
                notes = {k: v for k, v in (state.get("check_detail") or {}).items() if v.get("day") == day.isoformat()}
                notes[str(ctx.run_id)] = {"day": day.isoformat(), "head": head, "lines": detail[:30],
                                          "still": len(still), "dry": dry_run}
                state["check_detail"] = notes
        parts = [f"Rà soát {now}:"]
        parts.append(f"lịch đổi {len(synced)}" if synced else "lịch không đổi")
        parts.append(f"tổng đài bị sửa tay {len(found)}" if found else "tổng đài không ai sửa")
        if new_alerts:
            parts.append(f"lệch mới {len(new_alerts)}")
        if fixed:
            parts.append(f"tự sửa {len(fixed)}")
        if plan_new:
            parts.append(f"kế hoạch đổi {len(plan_new)}")
        if errors:
            parts.append(f"{len(errors)} lỗi")
        summary = parts[0] + " " + ", ".join(parts[1:]) + "."
        # ---- gửi Vala
        mode = str(ctx.cfg.get("duty_check_vala") or CHECK_VALA_OPTIONS[0])
        # lịch hẹn giờ của nhóm đang TỰ TẠM DỪNG (vd tài khoản phải đăng nhập lại) -> báo qua Vala mỗi lượt rà soát tới khi bật lại
        try:
            from web.scheduler import paused_schedules
            paused = paused_schedules(ctx.group_id)
        except Exception as exc:  # noqa: BLE001 – đọc DB lỗi không được làm hỏng lượt rà soát
            paused = []
            ctx.log(f"[!] Không đọc được trạng thái lịch hẹn giờ: {str(exc).splitlines()[0][:150]}")
        for name, why in paused:
            ctx.log(f"[!] LỊCH ĐANG TẠM DỪNG: {name} – {why}")
        bad = bool(found or errors or synced or new_alerts or fixed or gone or plan_new or paused)
        if mode.startswith("Không") or (mode.startswith("Chỉ") and not bad):
            ctx.log("Vala: không gửi (" + ("tab Cấu hình chọn 'Không gửi'" if mode.startswith("Không") else
                                        "không có gì mới – tab Cấu hình chọn 'Chỉ khi có thay đổi / lỗi'") + ").")
            return summary, []
        head = f"[Rà soát] {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m} {now}" + (" (chạy thử)" if dry_run else "")
        if not bad:
            lines = [f"{head}: ✔ Không có gì mới – lịch, tổng đài, kế hoạch như lần trước."]
        else:
            lines = [f"{head}: có thay đổi – xem và xử lý nếu cần:"]
            if synced:
                lines.append("① Lịch trực:")
                lines += [f"• {x}" for x in synced]
            tg = ([f"• [{f['server']}] sửa tay: {f['text']}" for f in found] + [f"• {x}" for x in new_alerts]
                  + [f"• Đã tự sửa: {x}" for x in fixed] + [f"• Hết lệch: {x}" for x in gone])
            if fix_error:
                tg.append("• Ô 'tự sửa' Bật nhưng sửa CHƯA ĐƯỢC – vào xử lý tay.")
            elif new_alerts and not autofix:
                tg.append("• (ô 'tự sửa' đang Tắt – tool chỉ báo)")
            if tg:
                lines.append("② Tổng đài:")
                lines += tg
            if plan_new:
                lines.append("③ Kế hoạch (mới / đổi):")
                lines += [f"• {x}" for x in plan_new]
            if paused:
                lines.append("④ ⚠ LỊCH HẸN GIỜ ĐANG TẠM DỪNG – vào web bật lại (tab ⏰ Hẹn giờ của task):")
                lines += [f"• {name}: {why}" for name, why in paused]
            lines.append("Chi tiết: log lượt" + (f" #{ctx.run_id}" if getattr(ctx, "run_id", None) else "")
                         + " · tab 📅 Hôm nay & sắp tới của 'Tự động cấu hình trực'.")
        problems = []
        try:
            _send_vala(ctx, "\n".join(lines), with_runner=True, echo=False)
        except InterruptedError:
            raise
        except Exception as exc:
            problems.append(f"Chưa gửi được Vala rà soát: {str(exc).splitlines()[0][:200]}")
        return summary, (problems + (errors if bad else []) + ([f"Lịch trực: {len(synced)} chỗ mới (xem mục ① trong log)"] if synced else [])
                         + [f"Lệch lịch: {x}" for x in new_alerts if not x.startswith("[LỖI]")])
    finally:
        ctx.log = log


AUTOFIX_OPTIONS = ("Tắt – chỉ báo", "Bật – tự sửa tổng đài cho khớp lịch trực")
DRIFT_DAYS = 2      # tổng đài khác danh sách bình thường liên tục >= N ngày -> nhắc 'Lấy từ tổng đài hiện tại'


def _expected_now(ctx, p, day, now) -> dict:
    """Tổng đài ĐÁNG RA thế nào lúc 'now' theo lịch trực (SAU khi đồng bộ, Đợt 2 §7.16):
      have: {hàng đợi: {SML: lý do}} phải có · absent: {hàng đợi: {SML: lý do}} không được có (NV Phòng 1 đang trực mà không
      Nghe, Thứ 7 / CN / lễ) · hours: (giờ mở, giờ đóng, lý do) của dòng nhóm giờ thứ hôm nay · row: dòng bình thường của thứ đó.
    Chỉ xét việc ĐANG / ĐÃ tới mốc trong hôm nay (trước giờ ca N phút) – mốc chưa tới không tính."""
    import duty_auto
    import pbx

    staff = _staff(ctx)
    names = _sml_names(staff)
    before = int(ctx.cfg.get("duty_minutes_before") or 30)
    hm = now.strftime("%H:%M")
    have, absent = {}, {}
    p1 = {str(x.get("acc", "")).lower() for x in staff if x.get("dept", "p1") == "p1"}
    led = _ledger(load_state(ctx.group_id), day)
    ran = set(led["ran"])
    duty = []       # ai đang phải có SML trong hàng đợi lúc này + theo dòng lịch nào (tự sửa xong -> ghi vào sổ)

    def need(q, smls, why):
        for sml in smls:
            have.setdefault(q, {}).setdefault(str(sml), why)

    def on_duty(acc, src, row, end, smls):
        if smls:
            duty.append({"acc": acc, "src": src, "row": row, "end": end, "smls": list(smls)})

    row = next(((rid, r) for rid, r in (p["normal_rows"] or {}).items() if pbx.row_covers(r, day.weekday())), None)
    hours = (pbx.row_time(row[1], "start"), pbx.row_time(row[1], "finish"), "giờ bình thường") if row else None
    roster = _day_roster(ctx, day)
    hol = bool(roster) and duty_auto.roster_kind(roster[0], roster[1], day) == "hol"
    dp = _day_pbx(ctx, p, day, hol)
    p2_add = [x["q"] for x in p.get("p2_queues") or [] if x["add"]]
    # Thứ 7 / CN / lễ: mốc đang hiệu lực (mốc cuối cùng đã tới giờ)
    if roster and (day.weekday() >= 5 or hol):
        sessions = duty_auto.session_plan(roster[0], roster[1], roster[2], day, staff)
        done = [x for x in sessions.values() if x.get("start") and duty_auto.event_time(x["start"], before) <= hm]
        if done:
            sess = done[-1]
            why = f"mốc {sess['start']} ({sess['label']}) – Nghe"
            for q in dp["queues"] + p2_add:
                need(q, duty_auto.smls_of(sess["nghe"], staff), why)
            for a in sess["nghe"]:
                on_duty(a, "fin", "ngày", "23:59", duty_auto.smls_of([a], staff))
            if not sess.get("lone"):
                nghe = {a.lower() for a in sess["nghe"]}
                off = [x["acc"] for x in sess.get("present") or [] if not x["evening"] and x["acc"].lower() in p1
                       and x["acc"].lower() not in nghe]
                for q in dp["queues"] + [x["q"] for x in p.get("p2_queues") or []]:
                    for sml in duty_auto.smls_of(off, staff):
                        absent.setdefault(q, {})[sml] = f"mốc {sess['start']} – đang trực nhưng không được phân Nghe"
        if hol:
            hh = duty_auto.holiday_hours(roster[0], roster[1], day)
            if hh:
                hours = (hh[0], hh[1], "giờ ca lễ")
    # Lịch CCS: Ca 4 Thứ 2-6 + ca kéo dài (đã tới mốc, chưa hết ca)
    ccs_ok = True
    try:
        ccs = _ccs_roster(ctx, day)
    except Exception as exc:
        ccs, ccs_ok = [], False
        ctx.log(f"   [!] Không đọc được lịch CCS để tính tổng đài đáng ra thế nào: {str(exc).splitlines()[0][:150]}")
    if day.weekday() < 5 and not hol:
        for r in ccs:
            if r["label"] in _ca4_labels() and r.get("accs"):
                start = duty_auto._hm(duty_auto._minutes(r["start"]))
                if duty_auto.event_time(start, before) <= hm < duty_auto._hm(duty_auto._minutes(r["end"])):
                    targets, _n = _shift_targets(p, r["accs"], staff)
                    for sml, qs in targets.items():
                        for q in qs:
                            need(q, [sml], f"{r['label']} đang trực")
                    end = duty_auto._hm(duty_auto._minutes(r["end"]))
                    for a in r["accs"]:
                        on_duty(a, "ccs", r["label"], end, [x for x in duty_auto.smls_of([a], staff) if x in targets])
        # ca sớm: từ trước giờ ca N phút tới EARLY_UNTIL (sau đó theo danh sách mặc định)
        if step_mode(ctx.cfg, "early") != "off":
            for r in _early_rows(p, ccs, day):
                start = duty_auto._hm(duty_auto._minutes(r["start"]))
                if duty_auto.event_time(start, before) <= hm < EARLY_UNTIL:
                    targets, _n = _early_targets(p, r["accs"], staff)
                    for sml, qs in targets.items():
                        for q in qs:
                            need(q, [sml], f"{r['label']} – ca sớm, tới {EARLY_UNTIL}")
                    for a in r["accs"]:
                        on_duty(a, "ccs", r["label"], EARLY_UNTIL,
                                [x for x in duty_auto.smls_of([a], staff) if x in targets])
    ext_list = duty_auto.extended_shifts(ccs, p["normal_rows"], day, staff) if p["normal_rows"] else []
    if p["normal_rows"]:
        for x in ext_list:
            # mốc ca kéo dài đã tới giờ, hoặc đã chạy (kể cả Chạy ngay sớm)
            if (duty_auto.event_time(x["start"], before) <= hm or f"ext:{x['label']}" in ran) and hm <= x["end"]:
                why = f"ca kéo dài {x['label']} {x['start']}–{x['end']}"
                smls = duty_auto.smls_of(x["p1"] + x["p2"], staff)
                for q in dp["queues"]:
                    need(q, smls, why)
                for q in p2_add:
                    need(q, [sml for sml in smls if sml in p["p1_smls"]], why)
                for acc in x["p1"] + x["p2"]:
                    on_duty(acc, "ccs", x["label"], x["end"], duty_auto.smls_of([acc], staff))
                if hours and duty_auto._minutes(x["end"]) > duty_auto._minutes(hours[1]):
                    hours = (hours[0], x["end"], why)
    # Sổ 'tool đã làm' (anh HuyLV 03/11): người tool đã thêm SML / mở Work 59 mà nay KHÔNG còn trên dòng lịch đó (ca chưa
    # hết) -> gỡ SML tool đã thêm + ngắt 59. Ca theo lịch CCS (Ca 4, ca kéo dài): không đọc được CCS -> không kết luận;
    # Thứ 7 / CN / lễ: theo lịch đã chốt (bỏ hẳn khỏi các ca ngày hôm đó – đổi ca thì mốc buổi sau tự xử lý)
    iso = day.isoformat()
    weekend = bool(roster) and (day.weekday() >= 5 or hol)
    fin_day = set()
    if weekend:
        import task_xep_lich as xl
        # như duty_auto.session_plan: loại 'Tối' mà bắt đầu trước 17h (Ca 4 lễ 12h-21h) vẫn là ca ngày
        evening = {x["id"] for x in roster[0].get("shifts", []) if x.get("kind") == "evening"
                   and ((xl.shift_hours(x) or xl.BAND_HOURS["evening"])[0] >= 17 * 60)}
        fin_day = {a.lower() for (d, sid), accs in roster[1].items() if d == iso and sid not in evening for a in accs or []}
    on_row = {}
    for r in ccs:
        on_row.setdefault(r["label"], set()).update(a.lower() for a in r.get("accs") or [])
    drop, dropped = {}, []
    items = list(led["items"].values())
    for it in items:
        if hm > it.get("end", ""):
            continue
        if it["src"] == "ccs" and ccs_ok:
            gone = it["acc"].lower() not in on_row.get(it["row"], set())
        elif it["src"] == "fin" and weekend:
            gone = it["acc"].lower() not in fin_day
        else:
            continue
        if not gone:
            continue
        dropped.append(it)
        where = it["row"] if it["src"] == "ccs" else "lịch đã chốt hôm nay"
        why = f"{it['acc']} đã bỏ khỏi {where} – SML tool đã thêm"
        for q in dp["queues"] + p2_add:
            normal = {str(x) for x in (p["normal_queues"].get(q) or [])}
            for sml in it.get("smls") or []:
                if sml not in (have.get(q) or {}) and sml not in normal:
                    drop.setdefault(q, {})[sml] = why
    # Work 59: ngắt người bị bỏ (tool đã mở, chưa ngắt) nếu không còn dòng lịch nào khác giữ 59 / không còn ca sau đó
    gone_keys = {id(it) for it in dropped}
    cut59 = []
    for it in dropped:
        acc = it["acc"].lower()
        if not it.get("w59") or it.get("cut") or acc in {x["acc"].lower() for x in cut59}:
            continue
        if any(x["acc"].lower() == acc and x.get("w59") and not x.get("cut") and id(x) not in gone_keys for x in items):
            continue
        if any(acc in on_row.get(r["label"], set()) and duty_auto._minutes(r["end"]) > duty_auto._minutes(hm) for r in ccs):
            continue
        cut59.append({"acc": it["acc"], "row": it["row"] if it["src"] == "ccs" else "lịch đã chốt hôm nay"})
    # Work 59: người MỚI vào ca mà mốc mở 59 đã chạy -> mở bù (chỉ khi mục đó Chạy thật; acc ca ngày vốn nhận việc -> bỏ)
    open59 = []
    have59 = {x["acc"].lower() for x in items if x.get("w59") and not x.get("cut")}
    # T7/CN/lễ: acc ca ngày có thể đã bị ngắt ở mốc đầu ngày -> vẫn phải mở bù
    daily = set() if _off_day(ctx, day) else {str(a).lower() for a in ctx.cfg.get("daily_day_accs") or []}

    def want59(acc, src, row, end, why):
        low = acc.lower()
        if low in p1 and low not in have59 and low not in daily and low not in {x["acc"].lower() for x in open59}:
            open59.append({"acc": acc, "src": src, "row": row, "end": end, "why": why})

    if step_mode(ctx.cfg, "ext59") == "real":
        for x in ext_list:
            if f"ext:{x['label']}" in ran and hm <= x["end"]:
                for acc in x["p1"]:
                    want59(acc, "ccs", x["label"], x["end"], f"{x['label']} (mốc ca kéo dài đã chạy)")
    if "ca4w59" in ran and step_mode(ctx.cfg, "ca4w59") == "real" and day.weekday() < 5 and not hol:
        for r in ccs:
            if r["label"] in _ca4_labels() and hm < duty_auto._hm(duty_auto._minutes(r["end"])):
                for acc in _ca4w59_people([r], staff)[0]:
                    want59(acc, "ccs", r["label"], duty_auto._hm(duty_auto._minutes(r["end"])),
                           f"{r['label']} (mốc mở 59 Ca 4 đã chạy)")
    if weekend and step_mode(ctx.cfg, "hol_w59" if hol else "w59") == "real":
        opened = {}
        sessions = duty_auto.session_plan(roster[0], roster[1], roster[2], day, staff)
        for key, sess in sorted(sessions.items(), key=lambda kv: kv[1].get("start") or ""):
            if f"ss:{key}" not in ran:
                continue
            w59, blocked = _w59_people(sess)
            for acc in w59 if not blocked else []:
                opened[acc.lower()] = (acc, sess)
            for acc in sess.get("w59_close") or []:
                opened.pop(acc.lower(), None)
        for acc, sess in opened.values():
            want59(acc, "fin", "ngày", "23:59", f"mốc {sess['start']} {sess['label']} (đã chạy)")
    return {"have": have, "absent": absent, "hours": hours, "row": row, "names": names, "ccs": ccs,
            "drop": drop, "dropped": dropped, "cut59": cut59, "open59": open59, "duty": duty, "ccs_ok": ccs_ok}


def _deviations(exp, seen, p) -> list:
    """Chỗ tổng đài (1 server, đọc lúc này) KHÁC 'đáng ra' -> [(mã, mô tả)]"""
    import pbx

    out = []
    names = exp["names"]
    for q, want in exp["have"].items():
        cur = set((seen.get("queues") or {}).get(q) or [])
        miss = [sml for sml in want if sml not in cur]
        if miss and q in (seen.get("queues") or {}):
            reasons = sorted({want[x] for x in miss})
            out.append((f"thiếu:{q}:{','.join(sorted(miss))}",
                        f"Hàng đợi {q} THIẾU {pbx.fmt_smls(miss, names)} ({'; '.join(reasons)})"))
    for q, bad in exp["absent"].items():
        cur = set((seen.get("queues") or {}).get(q) or [])
        extra = [sml for sml in bad if sml in cur]
        if extra:
            out.append((f"thừa:{q}:{','.join(sorted(extra))}",
                        f"Hàng đợi {q} CÒN {pbx.fmt_smls(extra, names)} ({bad[extra[0]]})"))
    for q, bad in (exp.get("drop") or {}).items():
        cur = set((seen.get("queues") or {}).get(q) or [])
        extra = [sml for sml in bad if sml in cur]
        if extra:
            out.append((f"bỏ:{q}:{','.join(sorted(extra))}",
                        f"Hàng đợi {q} CÒN {pbx.fmt_smls(extra, names)} ({bad[extra[0]]})"))
    if exp["hours"] and exp["row"]:
        hits = pbx.match_row(seen.get("rows") or {}, exp["row"][1])
        start, finish, why = exp["hours"]
        if len(hits) != 1:
            out.append((f"giờ:dòng:{len(hits)}", f"Giờ tổng đài: tìm thấy {len(hits)} dòng {pbx.row_days(exp['row'][1])} "
                                                  "(cần đúng 1) – kiểm tra tay nhóm giờ"))
        else:
            r = (seen.get("rows") or {})[hits[0]]
            now_t = (pbx.row_time(r, "start"), pbx.row_time(r, "finish"))
            if now_t != (start, finish):
                out.append((f"giờ:{now_t[0]}-{now_t[1]}>{start}-{finish}",
                            f"Giờ tổng đài {pbx.row_days(r)} đang {now_t[0]}–{now_t[1]}, đáng ra {start}–{finish} ({why})"))
    return out


def _autofix(ctx, p, exp, overwrite, real=True) -> list:
    """Bật 'tự sửa': sửa TỔNG ĐÀI cho khớp lịch trực (không bao giờ sửa lịch theo tổng đài). Hàng đợi: thiếu thì thêm; người
    đang trực không Nghe chỉ gỡ khi mục 1a Ghi đè. Giờ: đặt đúng giờ đáng ra. real=False (lượt Chạy thử): chỉ ghi log.
    -> các dòng đã làm (Chạy thử: các dòng SẼ làm)"""
    import duty_auto

    done = []
    p1 = p["p1_smls"]

    def work(s):
        for q in _all_queues(p):
            add = list((exp["have"].get(q) or {}).keys())
            rem = list((exp["absent"].get(q) or {}).keys()) if overwrite else []
            drop = set((exp.get("drop") or {}).get(q) or {})       # SML tool tự thêm cho ca đã bị bỏ -> gỡ cả khi Chỉ thêm
            if not add and not rem and not drop:
                continue
            current = s.read_queue(q)
            if q in p["queues"] or q in (_day_pbx(ctx, p, datetime.date.today(), False).get("queues") or []):
                target = duty_auto.queue_target(current, add, rem, p1, "add")
            else:
                target = _p2_target(current, [x for x in add if x in p1], rem, p1, "add", True)
            target = [x for x in target if x not in drop]
            if target != current and s.write_queue(q, target):
                done.append(f"[{s.name}] hàng đợi {q} {'' if real else 'SẼ '}sửa theo lịch")
        if exp["hours"] and exp["row"] and p["timegroup"]:
            (hs, ms), (hf, mf) = exp["hours"][0].split(":"), exp["hours"][1].split(":")
            if s.write_timegroup(p["timegroup"], {exp["row"][0]: {"hour_start": hs, "minute_start": ms,
                                                                  "hour_finish": hf, "minute_finish": mf}},
                                 p["normal_rows"]):
                done.append(f"[{s.name}] giờ tổng đài {'' if real else 'SẼ '}→ {exp['hours'][0]}–{exp['hours'][1]}")
        if real:
            _remember(ctx, s, p, datetime.date.today(), "tự sửa theo lịch (rà soát)")
    _for_each_server(ctx, p, real, real, work)
    return done


def _send_vala(ctx, message, with_runner=False, echo=True):
    """Gửi Vala cho 'Người nhận Vala' (tab Cấu hình) – with_runner: thêm cả người chạy (acc của lượt / lịch hẹn giờ)"""
    from task_bao_cao_ngay import send_via_vala
    from web.tasks import vala_recipients

    to = [x.strip() for x in (vala_recipients(ctx, "duty_vala_recipients") or "").split(";") if x.strip()]
    if with_runner and ctx.user_acc and ctx.user_acc.lower() not in {x.lower() for x in to}:
        to.append(ctx.user_acc)
    ctx.log(f"{'   • ' if echo else 'Vala: '}Gửi tới: {', '.join(to) or ctx.user_acc}")
    for line in message.splitlines() if echo else []:
        ctx.log(f"     | {line}")
    send_via_vala(message, ctx.user_acc, ctx.user_pwd, "; ".join(to) or None, ctx.log, ctx.stop_event, ctx.pause_event)


def _mark_pending(group_id, what, day):
    with state_tx(group_id) as state:
        pending = state.get("pending_restore") or {"since": day.isoformat(), "what": []}
        pending["what"] = list(dict.fromkeys(pending.get("what", []) + [what]))[-20:]
        state["pending_restore"] = pending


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


RESTORE_MANUAL_OPTIONS = ("Tắt – chỉ trả lại phần tool đã đổi", "Bật – trả về mặc định cả phần người sửa tay")


def _force_restore(ctx) -> bool:
    return str(ctx.cfg.get("duty_restore_manual") or "").startswith("Bật")


def _restore(ctx, p, steps, reason="", check_ccs=False, only_tool=False) -> str:
    """check_ccs (bấm tay): đang có ca kéo dài trên lịch CCS -> giữ giờ nới + SML người trực ca đó, chỉ trả phần còn lại.
    only_tool (ô 5a Tắt): chỉ trả đúng SML / dòng giờ tool đã đổi theo sổ tool_changes, phần sửa tay giữ nguyên"""
    import duty_auto

    _check_pbx(p, need_normal=True)
    real = _real(steps, "restore")
    dry = not real
    _title(ctx, "TRẢ TỔNG ĐÀI VỀ BÌNH THƯỜNG", steps, ("restore",))
    journal = load_state(ctx.group_id).get("tool_changes") or {}
    if only_tool and not journal:
        ctx.log("⚠ Không có sổ ghi chi tiết tool đã đổi gì (thay đổi từ trước bản cập nhật 05/11) → lần này trả TOÀN BỘ "
                "về mặc định như cũ (phần sửa tay cũng bị trả).")
        only_tool = False
    if only_tool:
        ctx.log("⚠ Ô 'Trả lại cả phần sửa tay' TẮT → chỉ trả đúng SML / giờ tool đã đổi, phần người sửa tay GIỮ NGUYÊN.")
    ctx.log(f"Đưa hàng đợi {', '.join(p['queues'])} + giờ tổng đài về cấu hình bình thường đã lưu ở tab Cấu hình → "
            f"Tổng đài {reason}".rstrip() + "."
            + (f" Hàng đợi Phòng 2 {', '.join(x['q'] for x in p['p2_queues'])}: chỉ trả phần SML Phòng 1, "
               "SML Phòng 2 giữ nguyên." if p.get("p2_queues") else ""))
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
        jr = journal.get(s.base) or {}
        for q in _all_queues(p) if only_tool else ():
            ch = (jr.get("queues") or {}).get(q) or {}
            if not ch.get("added") and not ch.get("removed"):
                ctx.log(f"[{s.name}] Hàng đợi {q}: tool không đổi gì – giữ nguyên.")
                continue
            ctx.log(f"[{s.name}] Hàng đợi {q}: tool đã thêm {s.fmt(ch.get('added', []))} · đã gỡ "
                    f"{s.fmt(ch.get('removed', []))} → chỉ trả phần này (ai có trong danh sách mặc định thì giữ).")
            s.write_queue(q, _undo_tool(s.read_queue(q), ch, [str(x) for x in p["normal_queues"].get(q) or []]))
        for q in () if only_tool else p["queues"]:
            normal = [str(x) for x in p["normal_queues"].get(q) or []]
            if normal:
                s.write_queue(q, normal + [x for x in keep_smls if x not in normal])
            else:
                ctx.log(f"[{s.name}] [!] Chưa lưu danh sách bình thường của hàng đợi {q} – bỏ qua hàng đợi này.")
        for x in () if only_tool else p.get("p2_queues") or []:
            q = x["q"]
            if x["add"] and q not in p["normal_queues"]:
                ctx.log(f"[{s.name}] [!] Chưa lưu danh sách bình thường của hàng đợi {q} (bấm 'Lấy từ tổng đài hiện tại') – "
                        "bỏ qua, không đụng hàng đợi Phòng 2.")
                continue
            # 6805 (anh HuyLV 14/11): ô Bật -> gỡ cả SML Phòng 1 thêm tay; ngày thường P1 không có ở đây (chưa lưu = rỗng)
            p1_normal = [str(sml) for sml in p["normal_queues"].get(q) or [] if str(sml) in p["p1_smls"]]
            current = s.read_queue(q)
            keep_p1 = [sml for sml in keep_smls if sml in p["p1_smls"] and (x["add"] or sml in current)]
            s.write_queue(q, _p1_restore(current, p1_normal + [k for k in keep_p1 if k not in p1_normal], p["p1_smls"]))
        for q, smls in ((load_state(ctx.group_id).get("tet_backup") or {}).get(s.base) or {}).items():
            ctx.log(f"[{s.name}] Hàng đợi Tết {q}: trả về danh sách trước khi tool sửa ({len(smls)} người).")
            s.write_queue(q, list(smls))
        if p["timegroup"] and p["normal_rows"] and not skip_tg:
            rows = {rid: {k: row[k] for k in ("hour_start", "minute_start", "hour_finish", "minute_finish") if k in row}
                    for rid, row in p["normal_rows"].items()}
            for rid, end in keep_rows.items():
                if rid in rows:
                    rows[rid]["hour_finish"], rows[rid]["minute_finish"] = end.split(":")
            if only_tool:
                rows = {rid: r for rid, r in rows.items() if str(rid) in (jr.get("rows") or [])}
            if rows:
                s.write_timegroup(p["timegroup"], rows, p["normal_rows"])
            else:
                ctx.log(f"[{s.name}] Giờ tổng đài: tool không đổi – giữ nguyên.")
        _remember(ctx, s, p, datetime.date.today(), "trả về bình thường" + (" – chạy thử, chưa đổi" if dry else ""))
    _for_each_server(ctx, p, real, real, work, record=False)
    if not dry:
        with state_tx(ctx.group_id) as state:
            state.pop("pending_restore", None)
            state.pop("tet_backup", None)
            state.pop("tool_changes", None)
        if keep_rows or keep_smls or skip_tg:
            _mark_pending(ctx.group_id, "ca kéo dài đang trực lúc bấm tay trả về bình thường", datetime.date.today())
            for base in p["servers"]:       # phần giữ lại vẫn là của tool -> ghi sổ để sáng mai trả nốt
                for q in _all_queues(p):
                    normal = [str(x) for x in p["normal_queues"].get(q) or []]
                    _journal(ctx.group_id, base, "queue", q, [x for x in keep_smls if x not in normal], [])
                if keep_rows or skip_tg:
                    _journal(ctx.group_id, base, "rows", None, list(keep_rows or p["normal_rows"]), [])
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
    # lần đầu trong ngày T7/CN/lễ: ngắt Work 59 ngày thường của người lịch không cho nhận (kể cả acc ca ngày)
    plan["_reset59"] = load_state(ctx.group_id).get("w59_reset_day") != day.isoformat()
    plan["_keep59"] = _w59_open_after(duty_auto.session_plan(cfg, cells, work, day, staff), key=key)
    w59_part = _on(steps, "w59") and bool(plan.get("w59") or plan.get("goi_pm") or plan.get("w59_close")
                                          or plan["_reset59"])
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
    # Ngày lễ (anh HuyLV 18/11): đọc CCS ở từng mốc -> SML Phòng 2 đang trực lễ vào hàng đợi tràn (6803); hết ca không gỡ,
    # sáng hôm sau mục 5 trả về bình thường (hôm sau vẫn lễ -> mốc đầu ngày thêm lại theo CCS)
    p2_smls, ovf = [], p["queues"][1:2]
    if plan.get("hol") and ovf and _on(steps, "ss"):
        try:
            p2 = duty_auto.p2_on_duty(_ccs_roster(ctx, day), plan["start"], staff)
            p2_smls = duty_auto.smls_of(p2, staff)
            ctx.log(f"   • Phòng 2 đang trực lễ lúc {plan['start']} theo lịch CCS: {_who(p2, staff) if p2 else 'không có'}"
                    + (f" → thêm vào hàng đợi {ovf[0]} nếu chưa có" if p2_smls else ""))
            if [a for a in p2 if not duty_auto.smls_of([a], staff)]:
                ctx.log(f"   • Phòng 2 chưa có SML trong Nhân sự (bỏ qua): "
                        f"{', '.join(a for a in p2 if not duty_auto.smls_of([a], staff))}")
        except Exception as exc:
            problems.append(f"Mốc {plan['start']} lễ: không đọc được lịch CCS để thêm Phòng 2 vào {ovf[0]}: "
                            f"{(str(exc).splitlines() or ['?'])[0][:150]}")
            ctx.log(f"   [!] {problems[-1]}")
    ctx.log(f"Bước 2/{n_steps} – Hàng đợi {' + '.join(p['queues'])} trên {len(p['servers'])} server tổng đài"
            + (f" + hàng đợi Phòng 2 {' + '.join(x['q'] for x in p['p2_queues'])} (chỉ SML Phòng 1: gỡ ở cả hai, thêm người "
               f"Nghe chỉ vào {' + '.join(x['q'] for x in p['p2_queues'] if x['add']) or 'không hàng đợi nào'})"
               if p.get("p2_queues") else "") + ":")
    if _on(steps, "ss"):
        _check_pbx(p)
        p1 = _p1_smls(staff)

        def work_q(s):
            _backup_tet(ctx, s, p, _real(steps, "ss"))
            for q in p["queues"]:
                current = s.read_queue(q)
                target = duty_auto.queue_target(current, nghe_smls, remove_smls, p1, mode, nghe_smls)
                if q in ovf:
                    target += [x for x in p2_smls if x not in target]
                tally["add"].update(x for x in target if x not in current)
                tally["remove"].update(x for x in current if x not in target)
                s.write_queue(q, target)
            for x in p.get("p2_queues") or []:
                current = s.read_queue(x["q"])
                target = _p2_target(current, nghe_smls, remove_smls, p1, mode, x["add"])
                tally["add"].update(sml for sml in target if sml not in current)
                tally["remove"].update(sml for sml in current if sml not in target)
                if target == current:
                    ctx.log(f"[{s.name}] Hàng đợi {_q_label(p, x['q'])}: không cần đổi.")
                else:
                    s.write_queue(x["q"], target)
            _remember(ctx, s, p, day, f"mốc {plan['start']} {plan['label']}" + (" – chạy thử, chưa đổi" if dry else ""))
        _for_each_server(ctx, p, _real(steps, "ss"), False, work_q)
        if not dry:
            _mark_pending(ctx.group_id, f"hàng đợi mốc {plan['start']} {plan['label']} {day:%d/%m}", day)
            _schedule_verify(ctx, day, f"mốc {plan['start']} {plan['label']}")
    else:
        ctx.log("   • Mục 1 đang Tắt ở tab Cấu hình – không đổi hàng đợi.")
    if afternoon:
        problems += _afternoon_ccs(ctx, plan, day, steps, ccs_part, w59_part, n_steps)
    if _real(steps, "ss") or (w59_part and _real(steps, "w59")):
        items = [{"acc": a, "src": "fin", "row": "ngày", "end": "23:59", "smls": duty_auto.smls_of([a], staff)}
                 for a in plan["nghe"]] if _real(steps, "ss") else []
        cut = []
        if w59_part and _real(steps, "w59"):
            w59, blocked = _w59_people(plan)
            bad = _failed_accs(w59 + list(plan.get("w59_close") or []), [x for x in problems if "Work 59" in x])
            items += [{"acc": a, "src": "fin", "row": "ngày", "end": "23:59", "smls": [], "w59": True}
                      for a in ([] if blocked else w59) if a.lower() not in bad]
            cut = [a for a in plan.get("w59_close") or [] if a.lower() not in bad]
        _ledger_add(ctx.group_id, day, ran=[f"ss:{key}"], items=items, cut=cut)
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
    if plan.get("why"):
        ctx.log(f"   • Work 59: {plan['why']}")
    elif plan.get("rule"):
        ctx.log(f"   • Work 59: {plan['rule']}")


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
    mode = step_mode(ctx.cfg, "sync")
    ctx.log("         ⇒ Lịch đã chốt " + ("sẽ được cập nhật theo CCS ở lượt Rà soát kế tiếp (mục 7)." if mode == "real" else
                                         "KHÔNG tự cập nhật: mục 7 'Đồng bộ lịch' đang " + ("Chạy thử" if mode == "dry" else "Tắt")
                                         + " – sửa tay ở Xếp lịch hoặc bật mục 7."))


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
                    _ccs_roster_changed(ctx)
                    for it, st in xl.push_to_ccs(page, items, ctx.log, ctx.stop_event):
                        if st.startswith("LỖI") or "chưa Gửi thông báo tới Acs" in st:
                            problems.append(f"CCS ca chiều {it['row']}: {st}")
                    if not problems:
                        ctx.log("   ⇒ ✔ Đã ghi lên CCS.")
            if not w59_part:
                return problems
            ctx.log(f"Bước {n}/{n} – Work 59 lúc {plan['start']} (theo quy tắc ở Bước 1): {plan.get('rule') or ''}")
            label = "mục L3" if steps.get("_hol") else "mục 3"
            if plan.get("_reset59"):
                problems += _w59_reset(ctx, page, day, plan.get("_keep59") or [], _real(steps, "w59"), label)
            if plan.get("w59_close"):
                problems += _close_w59(ctx, page, plan["w59_close"], _real(steps, "w59"), label, keep_daily=False)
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
        ctx.log(f"   • Sáng hôm sau ngắt + chia hồ sơ: {', '.join(rec)}")
    if not real:
        ctx.log(f"   ⇒ CHƯA ĐỔI trên CCS ({step_label} đang Chạy thử).")
        return []
    from task_chuyen_viec_59 import enable_receiving

    frame = page.frame_locator('iframe[name="pnlcontent"]')
    if rec:
        # ghi sổ TRƯỚC khi mở (C2 – báo cáo 11/11): Dừng / lỗi giữa chừng thì hôm sau Báo cáo đầu ngày vẫn ngắt + chia hồ sơ.
        # Acc mở không được cũng nằm trong sổ: hôm sau ngắt về 0% (vốn đã 0%) – vô hại
        today = datetime.date.today().isoformat()
        with state_tx(ctx.group_id) as state:
            prev = (state.get("w59_opened") or {}).get("accs") or []
            days = dict((state.get("w59_opened") or {}).get("days") or {})
            days.update({a: today for a in rec})
            state["w59_opened"] = {"accs": list(dict.fromkeys(prev + rec)), "at": today,
                                   "days": days}   # days: Báo cáo đầu ngày không ngắt người mới mở trong chính hôm đó
    done = enable_receiving(page, frame, accs, ctx.log, ctx.stop_event, ctx.pause_event, percent="100")
    opened = [a for a, ok in done.items() if ok and a.lower() not in daily]
    failed = [a for a, ok in done.items() if not ok]
    ctx.log(f"   ⇒ ✔ Đã mở: {', '.join(a for a, ok in done.items() if ok) or 'không ai'}"
            + (f" · [!] chưa mở được: {', '.join(failed)}" if failed else "")
            + (f" · đã ghi lại: {', '.join(opened)}" if opened else ""))
    return [f"Chưa mở được nhận việc Work 59 cho {a} – kiểm tra tay." for a in failed]


def _close_w59(ctx, page, accs, real, step_label, keep_daily=True) -> list:
    """Ngắt nhận việc Work 59 mới (0%) người đã mở trước đó (nhóm Gọi vào ca / hết ca giữa ngày). Acc ca ngày (vốn nhận việc
    hằng ngày) không ngắt – trừ mốc T7/CN/lễ (keep_daily=False: chỉ theo lịch đã chốt, sáng ngày làm việc kế tiếp trả lại).
    Vẫn giữ ghi lại w59_opened -> sáng hôm sau Báo cáo đầu ngày chia hồ sơ như cũ"""
    daily = {str(a).lower() for a in ctx.cfg.get("daily_day_accs") or []} if keep_daily else set()
    cut = [a for a in accs if a.lower() not in daily]
    keep = [a for a in accs if a.lower() in daily]
    ctx.log(f"   • NGẮT nhận việc Work 59 mới (0%): {', '.join(cut) or 'không ai'}"
            + (f" · không ngắt acc ca ngày: {', '.join(keep)}" if keep else "")
            + " – hồ sơ đang giữ để Báo cáo đầu ngày chia (acc ca ngày không cần chia)")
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


def _w59_open_after(plans, key=None, upto=None, before=0) -> list:
    """Ai được nhận Work 59 theo lịch đã chốt ngay sau mốc 'key' (hoặc sau mốc cuối đã chạy tới giờ 'upto' HH:MM – mốc chạy
    sớm 'before' phút): cộng dồn mở / ngắt của các mốc từ đầu ngày"""
    import duty_auto

    opened = {}
    for k in sorted(plans):
        pl = plans[k]
        if (key and k > key) or (upto and duty_auto.event_time(pl["start"], before) > upto):
            break
        w59, _why = _w59_people(pl)
        opened.update({a.lower(): a for a in w59})
        for a in pl.get("w59_close") or []:
            opened.pop(a.lower(), None)
    return list(opened.values())


def _w59_candidates(ctx) -> list:
    """Acc Phòng 1 có thể đang nhận Work 59 ngày thường: ô 'Work 59 – tất cả acc' + 'Acc ca ngày'"""
    import duty_auto

    people = duty_auto.staff_index(_staff(ctx))
    seen, out = set(), []
    for a in list(ctx.cfg.get("work59_all_accs") or []) + list(ctx.cfg.get("daily_day_accs") or []):
        a = str(a).strip()
        if a and a.lower() not in seen and (people.get(a.lower()) or {}).get("dept", "p1") == "p1":
            seen.add(a.lower())
            out.append(a)
    return out


def _w59_reset(ctx, page, day, keep, real, step_label) -> list:
    """T7/CN/lễ, mốc đầu tiên trong ngày (anh HuyLV chốt 06/11): lịch đã chốt là chuẩn -> đọc thật % Work 59 của acc
    Phòng 1; ai đang nhận mà lịch không cho nhận lúc này (ngoài 'keep') -> ngắt 0%, kể cả acc ca ngày. Mức % ngày thường
    được ghi lại (w59_weekday) để sáng ngày làm việc kế tiếp trả lại – trừ acc trực đêm (Báo cáo đầu ngày lo) và acc tool
    tự mở (w59_opened). Đã có ghi nhớ từ hôm trước (CN sau T7, lễ liền nhau) thì giữ mức % cũ"""
    from task_chuyen_viec_59 import enable_receiving

    keep_low = {a.lower() for a in keep}
    allc = _w59_candidates(ctx)
    ctx.log(f"   • Mốc đầu tiên hôm nay: bỏ trạng thái Work 59 ngày thường – đọc % nhận việc của "
            f"{', '.join(allc) or 'không ai'} (người lịch cho nhận lúc này: {', '.join(keep) or 'không ai'})")
    state = load_state(ctx.group_id)
    if not allc:
        if real:
            with state_tx(ctx.group_id) as st:
                st["w59_reset_day"] = day.isoformat()
        return []
    frame = page.frame_locator('iframe[name="pnlcontent"]')
    # đọc cả người lịch cho nhận: giữa ngày hết ca họ bị ngắt 0% -> cần biết % ngày thường để sáng ngày làm việc kế tiếp trả
    cur = enable_receiving(page, frame, allc, ctx.log, ctx.stop_event, ctx.pause_event, percent=None)
    on_all = {a: v for a, v in cur.items() if v and v != "0"}
    on = {a: v for a, v in on_all.items() if a.lower() not in keep_low}
    unknown = [a for a, v in cur.items() if v is None]
    night = {str(a).lower() for a in ctx.cfg.get("daily_night_accs") or []}
    tool = {str(a).lower() for a in (state.get("w59_opened") or {}).get("accs") or []}
    rec = {a: v for a, v in on_all.items() if a.lower() not in night | tool}
    ctx.log(f"   • Đang nhận mà lịch không cho nhận → NGẮT 0%: {', '.join(f'{a} ({v}%)' for a, v in on.items()) or 'không ai'}"
            + (f" · ghi lại % ngày thường để sáng ngày làm việc kế tiếp trả: {', '.join(f'{a} {v}%' for a, v in rec.items())}"
               if rec else "")
            + (f" · không đọc được: {', '.join(unknown)}" if unknown else ""))
    if not real:
        ctx.log(f"   ⇒ CHƯA ĐỔI trên CCS ({step_label} đang Chạy thử).")
        return []
    # ghi sổ % ngày thường TRƯỚC khi ngắt (C2 – báo cáo 11/11): Dừng / lỗi giữa lúc ngắt vẫn còn sổ để Thứ 2 trả lại.
    # Acc ngắt không được cũng nằm trong sổ: Thứ 2 đọc thấy đang đúng % ngày thường -> coi như đã trả – vô hại
    daily_now = {str(a).lower() for a in ctx.cfg.get("daily_day_accs") or []}
    with state_tx(ctx.group_id) as st:
        wk = st.get("w59_weekday") or {"accs": {}, "at": day.isoformat()}
        have = {a.lower() for a in wk["accs"]}
        new = {a: v for a, v in rec.items() if a.lower() not in have}     # đã có từ hôm trước (CN sau T7) -> giữ % cũ
        wk["accs"].update(new)
        # ai đang ở ô Acc ca ngày lúc ngắt -> Thứ 2 chỉ trả nếu vẫn còn trong ô (anh bỏ ra cuối tuần thì giữ 0%)
        wk["daily"] = list(wk.get("daily") or []) + [a for a in new if a.lower() in daily_now]
        if wk["accs"]:
            st["w59_weekday"] = wk
    done = enable_receiving(page, frame, list(on), ctx.log, ctx.stop_event, ctx.pause_event, percent="0") if on else {}
    with state_tx(ctx.group_id) as st:
        st["w59_reset_day"] = day.isoformat()
    failed = [a for a, ok in done.items() if not ok]
    return ([f"Chưa ngắt được Work 59 ngày thường của {a} – kiểm tra tay." for a in failed]
            + [f"Không đọc được % Work 59 của {a} (chưa phân công vào work 59?) – kiểm tra tay." for a in unknown])


def restore_weekday_w59(ctx, today=None) -> list:
    """Sáng ngày làm việc kế tiếp sau T7/CN/lễ: trả lại % Work 59 ngày thường đã ghi lúc ngắt (w59_weekday) và bỏ họ khỏi
    w59_opened (để Báo cáo đầu ngày không ngắt lại). Lượt lập kế hoạch sáng + Báo cáo đầu ngày (trước bàn giao) đều gọi –
    ai chạy trước làm, chạy lại không sao. Trả về các vấn đề"""
    from web.scheduler import is_holiday

    today = today or datetime.date.today()
    rec = load_state(ctx.group_id).get("w59_weekday") or {}
    accs = rec.get("accs") or {}
    if not accs or str(rec.get("at") or "") >= today.isoformat() or today.weekday() >= 5 or is_holiday(ctx.group_id, today):
        return []
    import task_xep_lich as xl
    from playwright.sync_api import sync_playwright
    from task_chuyen_viec_59 import enable_receiving

    ctx.log(f"[Work 59] Trả lại mức nhận việc ngày thường (đã ngắt từ {rec.get('at')} theo lịch T7/CN/lễ): "
            + ", ".join(f"{a} {v}%" for a, v in accs.items()))
    # A: lúc ngắt có trong ô Acc ca ngày mà nay anh đã bỏ ra -> giữ 0%, không trả
    daily_now = {str(a).lower() for a in ctx.cfg.get("daily_day_accs") or []}
    dropped = [a for a in rec.get("daily") or [] if a in accs and a.lower() not in daily_now]
    if dropped:
        ctx.log(f"   • Không trả (đã bỏ khỏi ô Acc ca ngày sau khi ngắt): {', '.join(dropped)} → giữ 0%.")
    todo = {a: v for a, v in accs.items() if a not in dropped}
    done, manual = {}, []
    if todo:
        with sync_playwright() as pw:
            browser, page = xl.open_ccs_session(pw, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
            try:
                frame = page.frame_locator('iframe[name="pnlcontent"]')
                # B: đọc lại trước – ai đã có người đặt % (khác 0) thì giữ nguyên, chỉ trả cho ai còn 0%
                cur = enable_receiving(page, frame, list(todo), ctx.log, ctx.stop_event, ctx.pause_event, percent=None)
                # đang đúng % ngày thường (vd tool mở cả ngày tới tối) -> coi như đã trả
                done.update({a: True for a, v in todo.items() if cur.get(a) == v})
                manual = [a for a, v in cur.items() if v and v != "0" and a not in done]
                if manual:
                    ctx.log("   • Không trả (đã có người đặt % tay, giữ nguyên): "
                            + ", ".join(f"{a} {cur[a]}%" for a in manual))
                todo = {a: v for a, v in todo.items() if cur.get(a) == "0"}
                for pct in dict.fromkeys(todo.values()):
                    done.update(enable_receiving(page, frame, [a for a, v in todo.items() if v == pct], ctx.log,
                                                 ctx.stop_event, ctx.pause_event, percent=pct))
            finally:
                browser.close()
    skipped = {a.lower() for a in dropped + manual}
    ok = {a.lower() for a, good in done.items() if good}
    gone = ok | skipped         # đã trả / bỏ qua có lý do -> xoá khỏi sổ; còn lại = lỗi, lượt sau thử lại
    keep_tool = ok | {a.lower() for a in manual}     # dropped vẫn để Báo cáo ngắt + chia hồ sơ nếu tool đã mở cuối tuần
    with state_tx(ctx.group_id) as state:
        left = {a: v for a, v in ((state.get("w59_weekday") or {}).get("accs") or {}).items() if a.lower() not in gone}
        if left:
            state["w59_weekday"]["accs"] = left
        else:
            state.pop("w59_weekday", None)
        w = state.get("w59_opened")
        if w:
            w["accs"] = [a for a in w.get("accs") or [] if a.lower() not in keep_tool]
            w["days"] = {a: d for a, d in (w.get("days") or {}).items() if a.lower() not in keep_tool}
            if not w["accs"]:
                state.pop("w59_opened", None)
    ctx.log(f"[Work 59] ⇒ Đã trả lại: {', '.join(a for a in accs if a.lower() in ok) or 'không ai'}"
            + (f" · [!] chưa trả được: {', '.join(left)}" if left else ""))
    return [f"Chưa trả lại được mức nhận việc Work 59 ngày thường của {a} ({v}%) – kiểm tra tay." for a, v in left.items()]


def w59_receivers_now(ctx, now=None):
    """Báo cáo đầu ngày rơi vào T7/CN/lễ đã chốt lịch + mục Work 59 Chạy thật: người đang được nhận Work 59 theo lịch lúc
    này -> chia hồ sơ cho họ thay 'Acc ca ngày' (acc ca ngày có thể nghỉ hôm nay, đã bị ngắt). Không áp dụng -> None"""
    import duty_auto

    now = now or datetime.datetime.now()
    day = now.date()
    roster = _day_roster(ctx, day)
    if not roster:
        return None
    cfg, cells, work = roster
    hol = duty_auto.roster_kind(cfg, cells, day) == "hol"
    duty_cfg = _group_cfg(ctx.group_id)
    if (day.weekday() < 5 and not hol) or step_mode(duty_cfg, "hol_w59" if hol else "w59") != "real":
        return None
    plans = duty_auto.session_plan(cfg, cells, work, day, _staff(ctx))
    return _w59_open_after(plans, upto=now.strftime("%H:%M"), before=int(duty_cfg.get("duty_minutes_before") or 30))


def _ccs_roster(ctx, day):
    """Lịch trực CCS của ngày (bỏ người đã nghỉ việc). Trong 1 lượt chỉ đọc 1 lần / ngày (Rà soát trước 11/11 mở Chrome +
    đăng nhập CCS 2-3 lần chỉ để đọc lại cùng lịch – Đợt 3 báo cáo kiến trúc); tool ghi lên CCS thì xóa bản nhớ."""
    import copy

    import task_kiem_tra_tldu as tl
    from web.common_config import is_active

    cache = ctx.__dict__.setdefault("_ccs_roster_cache", {})
    if day in cache:
        return copy.deepcopy(cache[day])
    rows = tl.fetch_ccs_roster(day, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
    # Nhân sự Đã nghỉ việc / Nghỉ dài ngày (anh HuyLV 11/11): có tên trên lịch CCS (thêm tay sót) -> bỏ qua, không cấu hình gì
    people = {str(x.get("acc", "")).lower(): x for x in _staff(ctx)}
    for r in rows:
        off = [a for a in r.get("accs") or [] if a.lower() in people and not is_active(people[a.lower()], day)]
        if off:
            r["accs"] = [a for a in r["accs"] if a not in off]
            ctx.log(f"[Lịch trực CCS] [!] Bỏ qua {', '.join(off)} ở {r['label']}: Nhân sự ghi Đã nghỉ việc / Nghỉ dài ngày "
                    "– không cấu hình SML / Work 59 cho người này (lịch CCS có thể bị thêm tay sót).")
    cache[day] = copy.deepcopy(rows)
    return rows


def _ccs_roster_changed(ctx):
    """Tool vừa ghi lịch trực lên CCS -> lần đọc sau phải đọc lại từ CCS"""
    ctx.__dict__.pop("_ccs_roster_cache", None)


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
        # có trong Nhân sự nhưng chưa điền SML -> không thêm được vào hàng đợi: báo LỖI (🔔 + Vala) để điền SML rồi chạy lại
        # mốc; acc không có trong Nhân sự = Phòng 2 / công ty khác -> bỏ qua, chỉ ghi log (anh HuyLV 27/10)
        if missing:
            problems.append(f"{x['label']}: {', '.join(missing)} có trong Nhân sự nhưng CHƯA CÓ SML → không thêm được vào "
                            "hàng đợi. Vào Nhân sự điền SML rồi bấm ↻ Chạy lại mốc ca kéo dài (tab 📅 Hôm nay).")
            ctx.log(f"      [!] {problems[-1]}")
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
        add_p1 = [sml for sml in add if sml in p["p1_smls"]]
        for x in p.get("p2_queues") or []:
            if not x["add"] or not add_p1:
                continue
            current = s.read_queue(x["q"])
            target = _p2_target(current, add_p1, [], p["p1_smls"], "add", True)
            if target != current:
                s.write_queue(x["q"], target)
        if p["timegroup"]:
            s.write_timegroup(p["timegroup"], {row_id: {"hour_finish": hh, "minute_finish": mm}}, p["normal_rows"])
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
    if not dry:
        bad = _failed_accs(w59, [x for x in problems if "Work 59" in x])      # mở 59 không được -> không ghi là đã mở
        ok59 = {a.lower() for a in w59 if _real(steps, "ext59") and a.lower() not in bad}
        _ledger_add(ctx.group_id, day, ran=[f"ext:{x['label']}" for x in shifts],
                    items=[{"acc": a, "src": "ccs", "row": x["label"], "end": x["end"],
                            "smls": duty_auto.smls_of([a], staff), "w59": a.lower() in ok59}
                           for x in shifts for a in x["p1"] + x["p2"]])
    ctx.log("===== KẾT QUẢ" + (" (CHẠY THỬ – chưa lưu gì)" if dry else "") + " =====")
    with_sml = [a for x in shifts for a in x["p1"] + x["p2"] if duty_auto.smls_of([a], staff)]
    ctx.log(f"   • Giờ tổng đài {'sẽ ' if dry else ''}tới {end}; hàng đợi {'sẽ ' if dry else ''}thêm "
            + (_who(with_sml, staff) if with_sml else "KHÔNG AI (người trực chưa có SML – xem lỗi ở trên)"))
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
                                                    "hour_finish": hf, "minute_finish": mf}}, p["normal_rows"])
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


# Sổ 'tool đã làm' trong ngày (anh HuyLV 03/11): mỗi mốc chạy THẬT ghi đã thêm SML / mở Work 59 cho ai, theo dòng lịch nào
# (Ca 4, ca kéo dài: dòng lịch CCS · Thứ 7 / CN / lễ: lịch đã chốt cả ngày) -> Rà soát gỡ lại khi người đó bị bỏ khỏi lịch,
# và bù (thêm SML, mở 59) cho người mới vào ca mà mốc đã chạy rồi
def _ledger(state, day) -> dict:
    led = state.get("tool_done")
    return led if (led or {}).get("day") == day.isoformat() else {"day": day.isoformat(), "items": {}, "ran": []}


def _ledger_add(group_id, day, ran=(), items=(), cut=()):
    """ran: mã mốc đã chạy thật (ext:<ca>, ca:<ca>, ca4w59, ss:<buổi>) · items: [{acc, src 'ccs'|'fin', row, end, smls, w59}]
    · cut: acc vừa ngắt Work 59 (đánh dấu mọi dòng của acc đó)"""
    cut = {a.lower() for a in cut}
    with state_tx(group_id) as state:
        led = _ledger(state, day)
        led["ran"] = list(dict.fromkeys(led["ran"] + list(ran)))
        for it in items:
            key = f"{it['src']}:{it['row']}:{it['acc'].lower()}"
            old = led["items"].get(key) or {}
            new = {**old, "acc": it["acc"], "src": it["src"], "row": it["row"],
                   "end": max(old.get("end", ""), it.get("end", "")),
                   "smls": list(dict.fromkeys((old.get("smls") or []) + [str(x) for x in it.get("smls") or []]))}
            if it.get("w59"):
                new["w59"], new["cut"] = True, False
            led["items"][key] = new
        for it in led["items"].values():
            if it["acc"].lower() in cut and it.get("w59"):
                it["cut"] = True
        state["tool_done"] = led


def _failed_accs(accs, problems) -> set:
    """acc có tên trong các dòng lỗi (mở / ngắt Work 59 không được)"""
    return {a.lower() for a in accs if any(re.search(rf"\b{re.escape(a)}\b", x) for x in problems)}


def _off_day(ctx, day) -> bool:
    """T7 / CN / ngày lễ: Work 59 theo lịch đã chốt, kể cả acc ca ngày"""
    from web.scheduler import is_holiday

    return day.weekday() >= 5 or is_holiday(ctx.group_id, day)


def _w59_review(ctx, day, cut, opens) -> tuple:
    """Rà soát: 1 lần đăng nhập CCS – ngắt Work 59 (0%) người bị bỏ khỏi lịch, mở (100%) người mới vào ca mà mốc đã chạy.
    Ghi sổ. Hồ sơ người bị ngắt đang giữ vẫn để Báo cáo đầu ngày chia -> (đã ngắt, đã mở, vấn đề)"""
    import task_xep_lich as xl
    from playwright.sync_api import sync_playwright

    probs_cut, probs_open = [], []
    with sync_playwright() as pw:
        browser, page = xl.open_ccs_session(pw, ctx.user_acc, ctx.user_pwd, ctx.log, ctx.stop_event)
        try:
            if cut:
                probs_cut = _close_w59(ctx, page, cut, True, "rà soát", keep_daily=not _off_day(ctx, day))
            if opens:
                probs_open = _open_w59(ctx, page, [x["acc"] for x in opens], True, "rà soát")
        finally:
            browser.close()
    bad_cut, bad_open = _failed_accs(cut, probs_cut), _failed_accs([x["acc"] for x in opens], probs_open)
    done_cut = [a for a in cut if a.lower() not in bad_cut]
    done_open = [x for x in opens if x["acc"].lower() not in bad_open]
    _ledger_add(ctx.group_id, day, items=[{**x, "smls": [], "w59": True} for x in done_open], cut=done_cut)
    return done_cut, [x["acc"] for x in done_open], probs_cut + probs_open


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
    if real:
        _ledger_add(ctx.group_id, day, ran=["ca4w59"])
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
    if real:
        bad = _failed_accs(accs, problems)
        row_of = {a.lower(): r for r in rows for a in r["accs"]}
        _ledger_add(ctx.group_id, day, items=[
            {"acc": a, "src": "ccs", "row": row_of[a.lower()]["label"], "smls": [], "w59": True,
             "end": duty_auto._hm(duty_auto._minutes(row_of[a.lower()]["end"]))} for a in accs if a.lower() not in bad])
    verb = "đã mở" if real and not problems else "sẽ mở (chạy thử)" if not real else "mở (có lỗi, xem log)"
    return f"{day:%d/%m} {at}: {verb} Work 59 cho người trực Ca 4: {', '.join(accs)}.", problems


def _plan(ctx, p, steps, day, replan=False) -> tuple:
    """replan: lập lại sau khi rà soát đồng bộ lịch đổi lịch hôm nay – KHÔNG trả lại lần nữa, mốc đã tới giờ giữ nguyên,
    chỉ thay / thêm mốc chưa tới giờ (mốc ca kéo dài mới đang trong ca vẫn thêm để chạy bù)"""
    import duty_auto

    problems, lines = [], []
    state = load_state(ctx.group_id)
    pending = state.get("pending_restore")
    wd = duty_auto.WEEKDAY_NAMES[day.weekday()]
    dry = not any(v == "real" for v in steps.values())
    _title(ctx, f"{'LẬP LẠI' if replan else 'LẬP'} KẾ HOẠCH – {wd} {day:%d/%m/%Y}", steps)
    force = not replan and _force_restore(ctx)
    ctx.log("Bước 1/3 – Hôm trước tool có đổi gì cần trả lại không:")
    tool_did = pending or state.get("tool_changes")       # sổ ghi có cả lần rà soát tự sửa (không đánh dấu pending)
    # Lượt lập kế hoạch chạy lại sau lỗi / server bật muộn: mốc hôm nay đã chạy thật -> trả về mặc định sẽ gỡ người mốc vừa thêm
    ran_today = [] if replan else _ledger(state, day)["ran"]
    if replan:
        ctx.log("   • Lập lại giữa ngày sau khi đồng bộ lịch – không trả lại (đã làm lúc sáng).")
        pending = tool_did = None
    elif ran_today and (tool_did or force):
        ctx.log(f"   [!] Hôm nay đã có {len(ran_today)} mốc chạy thật → KHÔNG trả về mặc định (tránh gỡ người mốc vừa thêm). "
                "Phần lệch còn lại để lượt Rà soát xử lý.")
        tool_did = force = None
    elif not tool_did and not force:
        ctx.log("   • Không có gì cần trả lại.")
    elif not _on(steps, "restore"):
        ctx.log("   [!] Có việc trả lại (" + ("tool hôm trước có đổi" if tool_did else "ô 'trả lại cả phần sửa tay' Bật")
                + ") nhưng mục 5 'trả lại buổi sáng' đang Tắt ở tab Cấu hình → không trả lại.")
    elif force:
        ctx.log("   ⚠ Ô 'Trả lại cả phần sửa tay' đang BẬT → đưa hàng đợi + giờ tổng đài về MẶC ĐỊNH, kể cả chỗ người sửa tay."
                + ("" if tool_did else " (Hôm trước tool không đổi gì.)") + " Chi tiết từng hàng đợi: ➕ thêm / ➖ gỡ bên dưới.")
    else:
        ctx.log("   ⚠ Ô 'Trả lại cả phần sửa tay' đang TẮT → chỉ trả đúng SML / giờ tool đã đổi, phần người sửa tay giữ nguyên.")
    if (tool_did or force) and _on(steps, "restore"):
        try:
            why = ([f"hôm trước tool đã đổi: {'; '.join(pending.get('what', []))}"] if pending else
                   ["rà soát tool đã tự sửa"] if tool_did else [])
            why += ["ô 'Trả lại cả phần sửa tay' Bật"] if force else []
            lines.append(_restore(ctx, p, steps, f"({' + '.join(why)})", only_tool=not force))
        except Exception as exc:
            problems.append(f"Chưa trả lại được cấu hình bình thường: {str(exc).splitlines()[0][:200]}")
            ctx.log(f"[!] {problems[-1]}")
    if not replan:
        try:
            problems += restore_weekday_w59(ctx, day)
        except Exception as exc:
            problems.append(f"Chưa trả lại được Work 59 ngày thường: {str(exc).splitlines()[0][:200]}")
            ctx.log(f"[!] {problems[-1]}")
    before = int(ctx.cfg.get("duty_minutes_before") or 30)
    events, details = [], {}      # details: id mốc -> hàm(baseline) trả các dòng thao tác cụ thể
    roster = _day_roster(ctx, day)
    hol = bool(roster) and duty_auto.roster_kind(roster[0], roster[1], day) == "hol"
    ctx.log("Bước 2/3 – Lịch trực CCS hôm đó: ca kéo dài (hết sau giờ đóng tổng đài)"
            + (f" + ca sớm (trước {EARLY_UNTIL}) + Ca 4 Thứ 2-6 (kiểm tra SML):" if day.weekday() < 5 and not hol else ":"))
    want_ext = _on(steps, "ext") and p["normal_rows"]
    want_ca4 = day.weekday() < 5 and _on(steps, "ca4") and not hol         # ngày lễ: theo các mốc ca lễ
    want_ca4w59 = day.weekday() < 5 and _on(steps, "ca4w59") and not hol
    want_early = day.weekday() < 5 and _on(steps, "early") and not hol and p["normal_rows"]
    if day.weekday() < 5 and not hol and not _on(steps, "early"):
        ctx.log("   • Mục 6a 'ca sớm' đang Tắt ở tab Cấu hình – không thêm SML cho ca sớm.")
    if not _on(steps, "ext"):
        ctx.log("   • Mục 4 'ca tối' đang Tắt ở tab Cấu hình – bỏ qua.")
    elif not p["normal_rows"]:
        ctx.log("   • Chưa lưu giờ tổng đài bình thường (tab Cấu hình → Tổng đài) – không xét được ca kéo dài.")
    if want_ext or want_ca4 or want_ca4w59 or want_early:
        try:
            ccs = _ccs_roster(ctx, day)
            if want_early:
                import pbx

                rows = _early_rows(p, ccs, day)
                if not rows:
                    ctx.log(f"   • Ca sớm (bắt đầu từ giờ mở tổng đài tới trước {EARLY_UNTIL}): lịch CCS không có ai.")
                else:
                    accs = list(dict.fromkeys(a for r in rows for a in r["accs"]))
                    targets, notes = _early_targets(p, accs, _staff(ctx))
                    for r in rows:
                        ctx.log(f"   • {r['label']} {duty_auto._hm(duty_auto._minutes(r['start']))}: {', '.join(r['accs'])} → "
                                f"CA SỚM: trước ca thêm SML (Phòng 1: "
                                f"{' + '.join(p['queues'] + [x['q'] for x in p.get('p2_queues') or [] if x['add']])} · Phòng 2: "
                                f"{' + '.join(p['queues'][-1:])}), {EARLY_UNTIL} gỡ ai không có trong danh sách mặc định")
                    for n in notes:
                        ctx.log(f"        {n}")
                    first = min((duty_auto._hm(duty_auto._minutes(r["start"])) for r in rows), key=duty_auto._minutes)
                    names = _sml_names(_staff(ctx))
                    details["early"] = lambda base, targets=targets, notes=notes, names=names: [
                        f"Hàng đợi {q}: theo danh sách ngày thường "
                        + (f"thiếu {pbx.fmt_smls(miss, names)} → sẽ thêm" if miss else "đã đủ")
                        for q in _all_queues(p)
                        for miss in [[s for s, qs in targets.items() if q in qs and s not in (base.get(q) or [])]]
                        if any(q in qs for qs in targets.values())] + notes
                    details["early_end"] = lambda base: [
                        f"Gỡ SML mốc ca sớm đã thêm mà không có trong danh sách mặc định (danh sách mặc định áp dụng "
                        f"từ {EARLY_UNTIL})"]
                    events.append({"id": "early", "time": duty_auto.event_time(first, before),
                                   "label": f"ca sớm: thêm SML (tới {EARLY_UNTIL})",
                                   "params": {"action": ACTIONS["early"], "day": day.isoformat()}})
                    events.append({"id": "early_end", "time": EARLY_UNTIL,
                                   "label": f"ca sớm: {EARLY_UNTIL} gỡ SML tool đã thêm",
                                   "params": {"action": ACTIONS["early_end"], "day": day.isoformat()}})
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
        if state.get("w59_reset_day") != day.isoformat():
            _mark_first59(sessions)
        for key, sess in sessions.items():
            ctx.log(f"   • {sess['start']} – {sess['label']} ({_when(sess)}):")
            if sess.get("present") is not None:
                # 1 người có ở 2 ca chồng nhau (trực sớm + hành chính) -> chỉ in 1 lần
                ctx.log("        đang trực: " + ", ".join(dict.fromkeys(f"{x['acc']} ({x['role']})" for x in sess["present"])))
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
        if sessions and _on(_hol_steps(steps) if hol else steps, "w59") and state.get("w59_reset_day") != day.isoformat():
            ctx.log("   • Work 59 – mốc đầu tiên trong ngày: đọc % nhận việc thật của acc Phòng 1 (ô Work 59 – tất cả acc + Acc "
                    "ca ngày); ai đang nhận mà lịch đã chốt không cho nhận → ngắt 0% (kể cả acc ca ngày). Mức % ngày thường "
                    "được ghi lại → sáng ngày làm việc kế tiếp trả lại (acc trực đêm / acc tool tự mở: không trả).")
        events += _session_events(sessions, day, before)
    with state_tx(ctx.group_id) as state:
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
                      f"({len(checks)} lượt: đồng bộ lịch theo mục 7, tổng đài "
                      f"{'tự sửa' if str(ctx.cfg.get('duty_check_autofix') or '').startswith('Bật') else 'chỉ báo'} khi lệch lịch, "
                      f"gửi Vala theo ô 'Rà soát tổng đài: gửi Vala').")
        elif events and every <= 0:
            rasoat = "Rà soát định kỳ đang TẮT (tab Cấu hình → 'Rà soát lại mỗi ... phút' = 0)."
        if replan:
            hm = datetime.datetime.now().strftime("%H:%M")
            old = (state["plan"].get(day.isoformat()) or {}).get("events") or []
            old_ids = {e["id"] for e in old}
            late = [e for e in events if e["time"] <= hm and e["id"].startswith("ext:") and e["id"] not in old_ids
                    and hm <= (e.get("end") or "23:59")]       # ca tối mới thêm khi đã vào ca -> chạy bù ngay
            keep = [e for e in old if e["time"] <= hm]
            events = [e for e in events if e["time"] > hm] + late
            checks = [e for e in checks if e["time"] > hm]
        events = sorted(events + checks + keep, key=lambda e: e["time"])
        # lượt bấm tay tick 'Chạy thử': chỉ ghi log – mốc lưu vào kế hoạch sẽ được bộ hẹn giờ chạy THẬT (14/11)
        if not ctx.params.get("dry_run"):
            state["plan"][day.isoformat()] = {"made_at": datetime.datetime.now().strftime("%H:%M %d/%m"), "events": events,
                                              "dry_run": dry, "modes": steps}
    baseline = {q: [str(s) for s in p["normal_queues"].get(q) or []] for q in _all_queues(p)}
    main = [e for e in events if e["id"].split(":")[0] in ("ss", "ext", "ca", "ca59", "hol", "early", "early_end")]
    live = _live_vs_normal(ctx, p, baseline) if main and baseline and not replan else None
    if live:
        baseline = {q: list(v) for q, v in live[1].items()}
    ctx.log("===== VIỆC SẼ LÀM TRONG NGÀY =====")
    if main:
        ctx.log((f"(Tính trước từ hàng đợi đang có trên {live[0]} lúc lập kế hoạch" if live else
                 "(Tính trước từ danh sách hàng đợi ngày thường đã lưu")
                + ". Tới giờ, tool đọc lại tổng đài thật và ghi đúng "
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
        if ctx.params.get("dry_run"):
            ctx.log("   [i] Lượt Chạy thử: KHÔNG lưu các mốc trên – bộ hẹn giờ giữ nguyên kế hoạch đang có của ngày này.")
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
    """Lượt rà soát mỗi 'every' phút từ giờ mở tổng đài (hoặc sau mốc việc đầu tiên nếu mốc đó sớm hơn / trùng giờ mở)
    tới giờ đóng tổng đài (bỏ giờ trùng mốc việc)"""
    import duty_auto

    import pbx

    work = sorted((e for e in events if e["id"].split(":")[0] in ("ss", "ext", "ca", "ca59", "hol")), key=lambda e: e["time"])
    if every <= 0:
        return []
    # ngày không có mốc việc vẫn rà soát (đồng bộ lịch đã chốt ↔ CCS, anh HuyLV 03/11): từ giờ mở tổng đài
    opens = [pbx.row_time(r, "start") for r in (p["normal_rows"] or {}).values() if pbx.row_covers(r, day.weekday())]
    open_m = duty_auto._minutes(min(opens, key=duty_auto._minutes) if opens else "07:30")
    end = _close_time(p, day, events)
    taken = {e["time"] for e in events}
    # ngày thường mốc đầu là 11:50 (SML Ca 4) -> trước đây bỏ trống ca sớm 07:30–11:50 (log 11/11): rà soát ngay từ giờ mở
    if work and duty_auto._minutes(work[0]["time"]) <= open_m:
        t = duty_auto._minutes(work[0]["time"]) + every
    else:
        t = open_m
    out = []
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
    with state_tx(group_id) as state:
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
    p2_add = [x["q"] for x in p.get("p2_queues") or [] if x["add"] and x["q"] not in p["queues"]]
    normal = {q: [str(s) for s in p["normal_queues"].get(q) or []] for q in p["queues"] + p2_add}
    targets, notes = {}, []
    for acc in accs:
        person = people.get(acc.lower())
        sml = str((person or {}).get("sml") or "").strip()
        if not person or not sml:
            notes.append(f"{acc}: không có trong Nhân sự / chưa có SML – bỏ qua")
            continue
        qs = [q for q in p["queues"] if sml in normal[q]]
        if qs or person.get("dept", "p1") == "p1":
            # hàng đợi Phòng 2: chỉ người Phòng 1 có trong danh sách ngày thường của 6901
            qs += [q for q in p2_add if sml in normal[q] and sml in p.get("p1_smls", ())]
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
    for q in _all_queues(p):
        cur = [str(x) for x in baseline.get(q) or []]
        miss = [s for s, qs in targets.items() if q in qs and s not in cur]
        if q not in p["queues"] and not miss:
            continue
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
        for q in _all_queues(p):
            if q not in p["queues"] and not any(q in qs for qs in targets.values()):
                continue
            current = s.read_queue(q)
            miss = [sml for sml, qs in targets.items() if q in qs and sml not in current]
            if not miss:
                ctx.log(f"[{s.name}] Hàng đợi {q}: ✔ đã đủ người của ca ({len(current)} người).")
                continue
            added.update(miss)
            s.write_queue(q, current + miss)
        _remember(ctx, s, p, day, "kiểm tra Ca 4" + (" – chạy thử, chưa đổi" if dry else ""))
    _for_each_server(ctx, p, not dry, False, work)
    normal = {str(x) for q in _all_queues(p) for x in p["normal_queues"].get(q) or []}
    if not dry:
        _ledger_add(ctx.group_id, day, ran=[f"ca:{r['label']}" for r in rows],
                    items=[{"acc": a, "src": "ccs", "row": r["label"], "end": duty_auto._hm(duty_auto._minutes(r["end"])),
                            "smls": [x for x in duty_auto.smls_of([a], staff) if x in targets]}
                           for r in rows for a in r["accs"]])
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


def _early_rows(p, ccs, day) -> list:
    """Ca sớm Thứ 2-6: ca CCS có người, bắt đầu từ giờ mở tổng đài tới trước EARLY_UNTIL (Ca 1 / Ca 2 trước giờ mở -> bỏ)"""
    import duty_auto
    import pbx

    row = next((r for r in (p["normal_rows"] or {}).values() if pbx.row_covers(r, day.weekday())), None)
    if row is None:
        return []
    opens, until = duty_auto._minutes(pbx.row_time(row, "start")), duty_auto._minutes(EARLY_UNTIL)
    return [r for r in ccs or [] if r.get("accs") and opens <= duty_auto._minutes(r["start"]) < until]


def _early_targets(p, accs, staff) -> tuple:
    """Người ca sớm -> ({SML: [hàng đợi]}, [ghi chú]). Phòng 1: 6801 + 6803 + 6901; Phòng 2: chỉ hàng đợi tràn 6803
    (anh HuyLV 11/11). Người nghỉ việc đã bị _ccs_roster bỏ trước."""
    people = {str(x.get("acc", "")).lower(): x for x in staff}
    p2_add = [x["q"] for x in p.get("p2_queues") or [] if x["add"] and x["q"] not in p["queues"]]
    targets, notes = {}, []
    for acc in accs:
        person = people.get(acc.lower())
        sml = str((person or {}).get("sml") or "").strip()
        dept = (person or {}).get("dept", "p1")
        if not person or not sml:
            notes.append(f"{acc}: không có trong Nhân sự / chưa có SML – bỏ qua")
        elif dept == "p1":
            targets[sml] = list(p["queues"]) + p2_add
        elif dept == "p2":
            targets[sml] = list(p["queues"][-1:])         # hàng đợi tràn (6803)
        else:
            notes.append(f"{acc} ({sml}): không thuộc Phòng 1 / Phòng 2 – bỏ qua")
    return targets, notes


def _early(ctx, p, steps, day) -> tuple:
    """Thứ 2-6 trước ca sớm: SML người trong ca (lịch CCS) thiếu trong hàng đợi thì thêm (không gỡ ai), ghi lại SML đã
    thêm từng server / hàng đợi để mốc EARLY_UNTIL gỡ đúng phần tool thêm"""
    import duty_auto
    import pbx

    _check_pbx(p)
    staff = _staff(ctx)
    names = _sml_names(staff)
    dry = not _real(steps, "early")
    _title(ctx, f"CA SỚM – THÊM SML TỚI {EARLY_UNTIL} – {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m/%Y}", steps,
           ("early",))
    ctx.log(f"Bước 1/2 – Đọc lịch trực CCS: ca bắt đầu từ giờ mở tổng đài tới trước {EARLY_UNTIL}:")
    rows = _early_rows(p, _ccs_roster(ctx, day), day)
    if not rows:
        ctx.log("   • Không có ca sớm nào có người – không cần thêm.")
        return f"{day:%d/%m}: không có ca sớm – không đổi.", []
    accs = []
    for r in rows:
        ctx.log(f"   • {r['label']} {duty_auto._hm(duty_auto._minutes(r['start']))}–"
                f"{duty_auto._hm(duty_auto._minutes(r['end']))}: {_who(r['accs'], staff)}")
        accs += [a for a in r["accs"] if a.lower() not in {x.lower() for x in accs}]
    targets, notes = _early_targets(p, accs, staff)
    for n in notes:
        ctx.log(f"   • {n}")
    for sml, qs in targets.items():
        ctx.log(f"   • {pbx.fmt_smls([sml], names)} → phải có trong {' + '.join(qs)}")
    ctx.log(f"Bước 2/2 – Hàng đợi trên {len(p['servers'])} server: thiếu ai thì thêm (không gỡ ai). {EARLY_UNTIL} tool gỡ lại "
            "người tool thêm mà không có trong danh sách SML mặc định:")
    added = {}          # {server: {hàng đợi: [SML tool vừa thêm]}}

    def work(s):
        for q in _all_queues(p):
            want = [sml for sml, qs in targets.items() if q in qs]
            if not want:
                continue
            current = s.read_queue(q)
            miss = [sml for sml in want if sml not in current]
            if not miss:
                ctx.log(f"[{s.name}] Hàng đợi {q}: ✔ đã có {pbx.fmt_smls(want, names)} – không đổi.")
                continue
            added.setdefault(s.base, {})[q] = miss
            s.write_queue(q, current + miss)
        _remember(ctx, s, p, day, "ca sớm – thêm SML" + (" – chạy thử, chưa đổi" if dry else ""))
    _for_each_server(ctx, p, not dry, False, work)
    all_added = sorted({x for qs in added.values() for v in qs.values() for x in v})
    if not dry:
        with state_tx(ctx.group_id) as state:
            old = state.get("early_added") if (state.get("early_added") or {}).get("day") == day.isoformat() else None
            old = old or {"day": day.isoformat(), "servers": {}}
            for base, qs in added.items():
                for q, smls in qs.items():
                    have = old["servers"].setdefault(base, {}).setdefault(q, [])
                    have += [x for x in smls if x not in have]
            state["early_added"] = old
        _ledger_add(ctx.group_id, day, ran=["early"],
                    items=[{"acc": a, "src": "ccs", "row": r["label"], "end": EARLY_UNTIL,
                            "smls": [x for x in duty_auto.smls_of([a], staff) if x in targets]}
                           for r in rows for a in r["accs"]])
        if all_added:
            _schedule_verify(ctx, day, "ca sớm – thêm SML")
            _mark_pending(ctx.group_id, f"thêm SML ca sớm ngày {day:%d/%m}", day)
    ctx.log("===== KẾT QUẢ" + (" (CHẠY THỬ – chưa lưu gì)" if dry and all_added else "") + " =====")
    ctx.log(f"   • {'Sẽ thêm' if dry else 'Đã thêm'}: {pbx.fmt_smls(all_added, names)} – {EARLY_UNTIL} gỡ lại ai không có "
            "trong danh sách SML mặc định." if all_added else "   • Hàng đợi đã đủ người ca sớm – không đổi gì.")
    return (f"Ca sớm {day:%d/%m}: " + (f"{'sẽ ' if dry else ''}thêm {len(all_added)} SML" if all_added
                                         else "hàng đợi đã đủ – không đổi")), []


def _early_end(ctx, p, steps, day) -> tuple:
    """EARLY_UNTIL Thứ 2-6: gỡ SML tool đã thêm cho ca sớm mà KHÔNG có trong danh sách SML mặc định của hàng đợi đó
    (có trong danh sách mặc định -> giữ; ai đó đã gỡ trước -> thôi)"""
    import duty_auto
    import pbx

    _check_pbx(p)
    names = _sml_names(_staff(ctx))
    dry = not _real(steps, "early")
    _title(ctx, f"CA SỚM – {EARLY_UNTIL} GỠ SML TOOL ĐÃ THÊM – {duty_auto.WEEKDAY_NAMES[day.weekday()]} {day:%d/%m/%Y}",
           steps, ("early",))
    state = load_state(ctx.group_id)
    ea = state.get("early_added") if (state.get("early_added") or {}).get("day") == day.isoformat() else None
    if not ea or not any(ea.get("servers", {}).values()):
        ctx.log("   • Hôm nay tool không thêm SML nào cho ca sớm (hoặc mốc thêm chạy thử) – không cần gỡ.")
        return f"{day:%d/%m}: ca sớm – không có SML cần gỡ.", []
    ctx.log(f"Danh sách SML mặc định áp dụng từ {EARLY_UNTIL}: gỡ người tool thêm cho ca sớm mà không có trong danh sách "
            "mặc định của hàng đợi đó; có trong danh sách mặc định thì giữ:")
    removed = set()

    def work(s):
        for q, smls in (ea["servers"].get(s.base) or {}).items():
            normal = {str(x) for x in p["normal_queues"].get(q) or []}
            keep = [x for x in smls if x in normal]
            if keep:
                ctx.log(f"[{s.name}] Hàng đợi {q}: giữ {pbx.fmt_smls(keep, names)} – có trong danh sách mặc định.")
            rm = [x for x in smls if x not in normal]
            if not rm:
                continue
            current = s.read_queue(q)
            gone = [x for x in rm if x not in current]
            if gone:
                ctx.log(f"[{s.name}] Hàng đợi {q}: {pbx.fmt_smls(gone, names)} đã không còn (có người gỡ trước) – bỏ qua.")
            rm = [x for x in rm if x in current]
            if rm:
                removed.update(rm)
                s.write_queue(q, [x for x in current if x not in rm])
        _remember(ctx, s, p, day, f"ca sớm – {EARLY_UNTIL} gỡ SML" + (" – chạy thử, chưa đổi" if dry else ""))
    _for_each_server(ctx, p, not dry, False, work)
    if not dry:
        with state_tx(ctx.group_id) as state:
            state.pop("early_added", None)
        if removed:
            _schedule_verify(ctx, day, f"ca sớm – {EARLY_UNTIL} gỡ SML")
    ctx.log("===== KẾT QUẢ" + (" (CHẠY THỬ – chưa lưu gì)" if dry and removed else "") + " =====")
    ctx.log(f"   • {'Sẽ gỡ' if dry else 'Đã gỡ'}: {pbx.fmt_smls(sorted(removed), names)}" if removed
            else "   • Không phải gỡ ai.")
    return (f"Ca sớm {day:%d/%m} {EARLY_UNTIL}: " + (f"{'sẽ ' if dry else ''}gỡ {len(removed)} SML" if removed
                                                       else "không phải gỡ ai")), []


def _schedule_verify(ctx, day, label):
    """Vừa lưu thật lên tổng đài -> hẹn 1 lượt 'kiểm tra lại' sau VERIFY_MINUTES phút, so với hiện trạng lúc này"""
    if day != datetime.date.today():
        return
    with state_tx(ctx.group_id) as state:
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
            baseline = {q: [str(s) for s in p["normal_queues"].get(q) or []] for q in _all_queues(p)}
            items = []
            roster = _day_roster(ctx, d)
            if roster:
                cfg, cells, work = roster
                sessions = duty_auto.session_plan(cfg, cells, work, d, staff)
                _mark_first59(sessions)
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


def _live_vs_normal(ctx, p, baseline):
    """Lập kế hoạch: đọc tổng đài thật (chỉ đọc, MỌI server — 2 server có thể bị sửa tay khác nhau) so với danh sách bình thường đã lưu — phần tính trước bên dưới
    tính từ hàng đợi thật (server đầu đọc được) thay cho danh sách đã lưu. Hàng đợi Phòng 2: chỉ so / tính phần SML Phòng 1.
    Trả về (tên server, {hàng đợi: [SML]}) hoặc None khi không đọc được server nào."""
    import pbx
    from playwright.sync_api import sync_playwright

    names = _sml_names(_staff(ctx))
    try:
        _check_pbx(p)
    except Exception as exc:
        ctx.log(f"[!] Không đọc được tổng đài để so với danh sách bình thường: {str(exc).splitlines()[0][:150]}")
        return None
    any_diff, first = False, None
    for base in p["servers"]:
        server = base.split("//")[-1]
        try:
            with sync_playwright() as pw:
                browser, page = pbx.open_browser(pw)
                try:
                    s = pbx.PbxSession(page, base, p["user"], p["password"], ctx.log, dry_run=True)
                    s.login()
                    live = _read_server(s, p)["queues"]
                finally:
                    browser.close()
        except Exception as exc:
            ctx.log(f"[!] Không đọc được {server} để so với danh sách bình thường: {str(exc).splitlines()[0][:150]}")
            continue
        first = first or (server, live)
        diff = []
        for q, now in live.items():
            before = [x for x in baseline.get(q) or [] if q in p["queues"] or x in p["p1_smls"]]
            added, removed = [x for x in now if x not in before], [x for x in before if x not in now]
            if added or removed:
                diff.append(f"Hàng đợi {_q_label(p, q)}: " + " · ".join(
                    ([f"đang có thêm {pbx.fmt_smls(added, names)}"] if added else [])
                    + ([f"đang thiếu {pbx.fmt_smls(removed, names)}"] if removed else [])))
        if not diff:
            ctx.log(f"Tổng đài hiện tại {server}: hàng đợi khớp danh sách bình thường đã lưu.")
            continue
        any_diff = True
        ctx.log(f"[!] Tổng đài hiện tại {server} KHÁC danh sách bình thường đã lưu (có người sửa tay / mốc trước đã chạy):")
        for line in diff:
            ctx.log(f"   ⚠ {line}")
    if any_diff and not _force_restore(ctx):
        ctx.log("   ⚠ Ô 'Trả lại cả phần sửa tay' đang TẮT → giữ nguyên phần sửa tay ở trên, không ép về mặc định.")
    if any_diff:
        ctx.log("   → Phần tính trước bên dưới tính từ hàng đợi đang có này; tới giờ mỗi mốc tool đọc lại từng server rồi mới "
                "thêm / gỡ (người Nghe đang thiếu sẽ được thêm lại).")
    return first


def _snapshot(ctx, p) -> str:
    _check_pbx(p)
    import pbx
    from playwright.sync_api import sync_playwright

    # đọc MỌI server (2 server có thể bị sửa tay khác nhau); danh sách bình thường lấy theo server đầu, server sau lệch -> cảnh báo
    names = _sml_names(_staff(ctx))
    reads = {}
    with sync_playwright() as pw:
        for base in p["servers"]:
            browser, page = pbx.open_browser(pw)
            try:
                s = pbx.PbxSession(page, base, p["user"], p["password"], ctx.log, dry_run=True)
                s.login()
                reads[base] = ({q: s.read_queue(q) for q in _all_queues(p)},
                               s.read_timegroup(p["timegroup"]) if p["timegroup"] else {})
            except Exception as exc:
                if base == p["servers"][0]:
                    raise
                ctx.log(f"[!] Không đọc được {base.split('//')[-1]}: {str(exc).splitlines()[0][:150]}")
            finally:
                browser.close()
    for base, (qs, rs) in reads.items():
        ctx.log(f"===== CẤU HÌNH HIỆN TẠI CỦA {base.split('//')[-1]} (chỉ đọc) =====")
        for q, smls in qs.items():
            ctx.log(f"   • Hàng đợi {q} ({len(smls)} người): {pbx.fmt_smls(smls, names)}")
        for rid, row in rs.items():
            ctx.log(f"   • Giờ tổng đài {pbx.row_days(row)}: {pbx.row_time(row, 'start')}–{pbx.row_time(row, 'finish')}")
    queues, rows = reads[p["servers"][0]]
    first = p["servers"][0].split("//")[-1]
    for base, (qs, rs) in list(reads.items())[1:]:
        diff = _diff_server({"queues": queues, "rows": rows}, {"queues": qs, "rows": rs}, names)
        if diff:
            ctx.log(f"[!] {base.split('//')[-1]} KHÁC {first} – danh sách bình thường lấy theo {first}; kiểm tra lại server kia:")
            for line in diff:
                ctx.log(f"   • {line}")
        else:
            ctx.log(f"✔ {base.split('//')[-1]} giống {first}.")
    # lấy đúng lúc tool đang nới giờ / thêm SML chưa trả lại -> kết quả KHÔNG phải cấu hình bình thường (log 431: T2–T6 tới 23:59)
    pend = load_state(ctx.group_id).get("pending_restore")
    if pend:
        ctx.log(f"[!] CẢNH BÁO: tool đang có thay đổi chưa trả lại ({pend if isinstance(pend, str) else 'ca kéo dài / buổi cuối tuần'})"
                " – giờ tổng đài / hàng đợi vừa lấy có thể ĐANG NỚI, không phải bình thường. Chỉ 'Dùng kết quả vừa lấy' sau khi đã trả về.")
    late = [r for r in rows.values() if pbx.row_time(r, "finish") > "21:00"]
    if late:
        ctx.log("[!] Lưu ý: dòng giờ kết thúc sau 21:00 – " + "; ".join(
            f"{pbx.row_days(r)} {pbx.row_time(r, 'start')}–{pbx.row_time(r, 'finish')}" for r in late)
            + ". Nếu đây là giờ đang nới cho ca tối, đừng dùng làm giờ bình thường.")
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
                    "Muốn chạy thật: tab Cấu hình → chọn 'Chạy thật' cho từng mục → Lưu.")
        else:
            ctx.log(f"[i] {_mode_text(steps)}. Mục 'Chạy thật' sẽ lưu lên tổng đài / CCS.")
        if any(_real(steps, k) for k in ("ss", "ext", "ca4", "hol_ss", "hol_hours")) and not _real(steps, "restore"):
            ctx.log("[!] Có mục đang 'Chạy thật' nhưng mục 5 'Trả lại như cũ' KHÔNG để 'Chạy thật' – sáng hôm sau tổng đài sẽ "
                    "KHÔNG được trả về, phải trả tay. Nên chọn 'Chạy thật' cho mục 5.")
        manual = {"restore": "restore", "extended": "ext", "shift": "ca4", "holiday": "hol_hours",
                  "ca4w59": "ca4w59", "early": "early", "early_end": "early"}.get(action)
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
    elif action == "early":
        summary, problems = _early(ctx, p, steps, day)
    elif action == "early_end":
        summary, problems = _early_end(ctx, p, steps, day)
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
    priority=10,                  # mốc giờ cố định: chạy trước mọi task khác trong hàng đợi
    locks=("work59", "pbx"),     # không chạy song song với Báo cáo đầu ngày (Work 59) / lượt cấu hình trực khác
    supports_pause=True,
    supports_screenshot=True,
    persist_keys=("roster_done_sync",),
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
        # ⚙ Chung
        ConfigField("duty_minutes_before", "Chạy trước giờ bắt đầu ca (phút)", "number", 30,
                    "Mốc cấu hình = giờ bắt đầu ca trừ N phút.\n"
                    "Vd 30: ca Chiều 13:00 -> 12:30 cấu hình; ca kéo dài 21:00 -> 20:30.", category=CAT_GEN),
        ConfigField("duty_preview_time", "Báo trước kế hoạch Thứ 7 / CN lúc", "time", "16:00",
                    "Thứ 5: nhắc chốt lịch · Thứ 6: gửi Vala kế hoạch Thứ 7 + CN. Xóa trống = tắt.\n"
                    "Thứ 5 giờ này: lịch Thứ 7 / CN chưa ✔ Chốt thì nhắc (🔔 + Vala). Thứ 6 giờ này: gửi Vala kế hoạch Thứ 7 + CN "
                    "(ai được thêm / gỡ, ca kéo dài).", category=CAT_GEN),
        dataclasses.replace(vala_config_field("duty_vala_recipients"), category=CAT_GEN),
        # 📅 Thứ 7, Chủ nhật
        ConfigField("duty_step_ss", "1. Hàng đợi theo từng ca (Sáng / Ca 4 / Chiều)", "select", STEP_OPTIONS[1],
                    "Trước mỗi ca: thêm người Nghe vào 6801 + 6803, gỡ NV Phòng 1 đang trực mà không Nghe.\n"
                    "Áp dụng: Thứ 7, CN đã ✔ Chốt lịch ở Xếp lịch, mỗi mốc trước giờ ca N phút: Sáng (ca 7h30) – thêm người "
                    "Nghe, gỡ NV Phòng 1 không Nghe · Ca 4 (ca 12h) – CHỈ THÊM người Nghe Ca 4, không gỡ ai (ca Sáng còn làm) · "
                    "Chiều (ca 13h) – thêm người Nghe, gỡ NV Phòng 1 ca Chiều không Nghe. Hàng đợi 6801 + 6803 cả 2 server.",
                    options=STEP_OPTIONS, category=CAT_WE),
        ConfigField("duty_queue_mode", "1a. Cách đổi hàng đợi của mục 1", "select", "Thêm",
                    "Thêm: chỉ đụng người làm buổi đó · Ghi đè: phần Phòng 1 chỉ còn đúng người Nghe.\n"
                    "Thêm = thêm người Nghe + gỡ NV Phòng 1 có làm buổi đó mà không Nghe (người không làm hôm đó giữ nguyên "
                    "trong hàng đợi). Ghi đè = phần Phòng 1 chỉ còn đúng người Nghe (gỡ mọi SML Phòng 1 khác). Cả 2 cách KHÔNG "
                    "đụng SML phòng khác. Ô 'tự sửa tổng đài' ở mục Rà soát cũng theo ô này khi gỡ người.",
                    options=("Thêm", "Ghi đè"), category=CAT_WE),
        ConfigField("duty_step_ccs", "2. CCS: thêm người Nghe vào ca Chiều", "select", STEP_OPTIONS[1],
                    "Buổi Chiều (~12h30): thêm người Nghe vào dòng 'Ca trực 13h - 17h' trên CCS (chỉ thêm).\n"
                    "Cùng lúc với mục 1 buổi Chiều. Người Nghe buổi Chiều (lịch đã chốt) -> thêm vào dòng 'Ca trực 13h - 17h' "
                    "trên lịch làm việc CCS; ai có rồi thì bỏ qua.",
                    options=STEP_OPTIONS, category=CAT_WE),
        ConfigField("duty_step_w59", "3. Work 59: mở / ngắt nhận việc theo từng ca", "select", STEP_OPTIONS[1],
                    "Có nhóm Gọi đi đang trực → mở 59 cho nhóm Gọi; không có → nhóm Nghe vừa Nghe vừa nhận 59.\n"
                    "Áp dụng mọi ca Thứ 7, CN (Phòng 1): nhóm Nghe KHÔNG nhận 59 khi có nhóm Gọi (ai đang mở thì ngắt). Chỉ "
                    "còn 1 người trực -> người đó vừa Nghe vừa nhận 59 (kể cả được phân Gọi đi). Hết ca giữa ngày -> ngắt "
                    "nhận việc mới (0%) ngay; ca cuối ngày giữ tới sáng hôm sau. Hồ sơ đang giữ để Báo cáo đầu ngày (sáng "
                    "Thứ 2) chia – acc nhận 59 hàng ngày thì không ngắt, không chia.",
                    options=STEP_OPTIONS, category=CAT_WE),
        # 🌙 Ca tối · Ca 4 Thứ 2-6 · trả lại buổi sáng
        ConfigField("duty_step_ext", "4. Ca tối: nới giờ đóng tổng đài + thêm SML", "select", STEP_OPTIONS[1],
                    "Mọi ngày có ca tối trên lịch CCS: nới giờ đóng tới hết ca + thêm SML người trực.\n"
                    "Áp dụng: bất kỳ ngày nào (Thứ 2 → CN) lịch trực CCS có ca hết sau giờ đóng tổng đài – vd Ca 5 Thứ 2-6 "
                    "21h-24h, CN tối 20h-24h. Trước giờ ca N phút: nới giờ đóng tổng đài tới hết ca + thêm SML người trực "
                    "(Phòng 1 + Phòng 2) vào 6801 + 6803. Ngày không có ca tối thì không làm gì.",
                    options=STEP_OPTIONS, category=CAT_EVE),
        ConfigField("duty_step_ext59", "4a. Ca tối: mở Work 59 cho người trực Phòng 1", "select", STEP_OPTIONS[1],
                    "Cùng lúc mục 4: mở 59 (100%) cho người ca tối Phòng 1; sáng hôm sau Báo cáo đầu ngày ngắt + chia.\n"
                    "Phòng 2 không mở. Acc đã mở được ghi lại -> sáng hôm sau Báo cáo đầu ngày (08:00, Thứ 2-7) ngắt về 0% + "
                    "chia hồ sơ cho acc nhận cố định ban ngày. Ca tối Thứ 7 thì sáng Thứ 2 mới ngắt (Chủ nhật Báo cáo đầu "
                    "ngày không chạy). Cần mục 4 không Tắt.",
                    options=STEP_OPTIONS, category=CAT_EVE),
        ConfigField("duty_step_ca4w59", "4b. Ca 4 Thứ 2-6: mở Work 59 cho người trực Ca 4", "select", STEP_OPTIONS[1],
                    "Đúng giờ ở ô dưới: mở 59 (100%) cho người trực Ca 4 Phòng 1, không ngắt ai.\n"
                    "Áp dụng: Thứ 2 → Thứ 6 (không phải ngày lễ). Từ 16:45 CCS không chia việc cho NV Gọi nữa, chỉ chia cho NV "
                    "trực Ca 4 (12h-21h) -> tool đọc lịch trực CCS lúc đó rồi mở nhận việc Work 59 cho người trực Ca 4 thuộc "
                    "Phòng 1 (Phòng 2 / không có trong Nhân sự: chỉ ghi log). Acc đã mở được ghi lại -> sáng hôm sau Báo cáo "
                    "đầu ngày ngắt về 0% + chia hồ sơ (như mục 4a).",
                    options=STEP_OPTIONS, category=CAT_EVE),
        ConfigField("duty_ca4w59_time", "4b. Giờ mở Work 59 Ca 4", "time", "16:45",
                    "Giờ CCS thôi chia việc cho NV Gọi. Chạy ĐÚNG giờ này – không trừ 'Chạy trước giờ ca'.",
                    category=CAT_EVE),
        ConfigField("duty_step_restore", "5. Trả lại như cũ mỗi sáng", "select", STEP_OPTIONS[1],
                    "Sáng hôm sau đưa hàng đợi + giờ tổng đài về chuẩn. Có mục nào Chạy thật thì để Chạy thật.\n"
                    "Áp dụng: mỗi sáng lúc lượt hẹn giờ chạy (vd 06:45), chỉ khi hôm trước tool có đổi THẬT hàng đợi / giờ "
                    "tổng đài (mục 1, 4, 6, L1, L2, rà soát tự sửa; Work 59 do Báo cáo đầu ngày ngắt). Trả về cấu hình chuẩn ở mục "
                    "Tổng đài – phần người sửa tay giữ hay trả theo ô 5a. Để 'Chạy thử' thì sáng hôm sau chỉ ghi log, tổng đài KHÔNG được "
                    "trả về.",
                    options=STEP_OPTIONS, category=CAT_EVE),
        ConfigField("duty_restore_manual", "5a. Trả lại cả phần người sửa tay", "select", RESTORE_MANUAL_OPTIONS[0],
                    "Bật: mỗi sáng ép hàng đợi + giờ tổng đài về mặc định (mục Tổng đài), kể cả khi có người sửa tay.\n"
                    "Tắt: chỉ trả đúng SML / giờ tổng đài tool đã đổi (tool tự ghi sổ mỗi lần lưu); SML người sửa tay "
                    "giữ nguyên, chỉ ghi cảnh báo (vàng) trong log. "
                    "Chạy thử / Chạy thật theo mục 5; mục 5 Tắt thì ô này không có tác dụng.",
                    options=RESTORE_MANUAL_OPTIONS, category=CAT_EVE),
        ConfigField("duty_step_ca4", "6. Ca 4 Thứ 2-6: kiểm tra SML trong hàng đợi", "select", STEP_OPTIONS[1],
                    "~11h30 Thứ 2-6: SML người Ca 4 (lịch CCS) thiếu trong hàng đợi thì thêm (không gỡ ai).\n"
                    "Áp dụng: Thứ 2-6, ngày lịch trực CCS có người Ca 4; trước 12h N phút. Kiểm tra SML của họ có trong hàng "
                    "đợi như danh sách nghe ngày thường; thiếu thì THÊM. Đối chiếu lịch đã chốt – lệch thì làm theo CCS + báo.",
                    options=STEP_OPTIONS, category=CAT_EVE),
        ConfigField("duty_step_early", "6a. Ca sớm Thứ 2-6 (trước 08:00): thêm SML trước ca, 08:00 gỡ", "select",
                    STEP_OPTIONS[1],
                    "Ca CCS bắt đầu từ giờ mở tổng đài tới trước 08:00 (vd Ca 3 Plus 7h30): trước ca N phút thêm SML người "
                    "trong ca; 08:00 gỡ lại ai tool đã thêm mà không có trong danh sách SML mặc định.\n"
                    "Phòng 1: thêm vào 6801 + 6803 + 6901; Phòng 2: chỉ 6803. Không gỡ ai lúc thêm. 08:00 chỉ gỡ SML do tool "
                    "thêm (người sửa tay giữ nguyên). Ca 1 / Ca 2 (bắt đầu trước giờ mở tổng đài) bỏ qua. Nhân sự Đã nghỉ "
                    "việc / Nghỉ dài ngày: bỏ qua ở mọi ca.",
                    options=STEP_OPTIONS, category=CAT_EVE),
        # 🎌 Ngày lễ
        ConfigField("duty_step_hol_ss", "L1. Hàng đợi theo từng ca lễ", "select", STEP_OPTIONS[1],
                    "Như mục 1 nhưng theo lịch trực lễ đã chốt (kể cả lễ rơi vào Thứ 7 / CN).\n"
                    "Trước Ca 3 lễ (8h) N phút thêm người Nghe + gỡ NV Phòng 1 trong ca không Nghe; trước Ca 4 lễ (12h) chỉ "
                    "thêm người Nghe Ca 4. Ngày Tết làm cả hàng đợi Tết (ô cuối nhóm này).",
                    options=STEP_OPTIONS, category=CAT_HOL),
        ConfigField("duty_step_hol_hours", "L2. Giờ mở tổng đài theo giờ ca lễ", "select", STEP_OPTIONS[1],
                    "Giờ tổng đài = từ ca lễ sớm nhất tới hết ca lễ muộn nhất; sáng hôm sau mục 5 trả về.\n"
                    "Vd Ca 3 lễ 8h + Ca 4 lễ 21h -> 08:00–20:59. Đổi trước giờ mở N phút. Ca kéo dài trên lịch CCS (mục 4) vẫn "
                    "nới giờ kết thúc như ngày thường.",
                    options=STEP_OPTIONS, category=CAT_HOL),
        ConfigField("duty_step_hol_w59", "L3. Work 59 ngày lễ", "select", STEP_OPTIONS[1],
                    "Quy tắc như mục 3: có nhóm Gọi → mở cho nhóm Gọi; không có → nhóm Nghe nhận 59.\n"
                    "Chỉ còn 1 người trực -> người đó vừa Nghe vừa nhận Work 59. Hết ca giữa ngày -> ngắt nhận việc mới (0%) "
                    "ngay; ca cuối ngày giữ tới sáng ngày làm việc kế tiếp, Báo cáo đầu ngày ngắt + chia hồ sơ.",
                    options=STEP_OPTIONS, category=CAT_HOL),
        ConfigField("duty_hol_tet", "Ngày Tết: làm cả hàng đợi Tết (9201, 9202)", "bool", True,
                    "Tết Nguyên đán: mọi việc thêm / gỡ SML làm trên cả 4 hàng đợi.\n"
                    "Hàng đợi Tết lấy ở Xếp lịch → Lịch trực Lễ. Trước khi sửa, tool lưu danh sách đang có của hàng đợi Tết; "
                    "sáng hôm sau mục 5 trả lại đúng danh sách đó.",
                    category=CAT_HOL),
        # 🔎 Rà soát định kỳ
        ConfigField("duty_recheck_minutes", "Rà soát mỗi ... phút (0 = tắt)", "number", 30,
                    "Mọi ngày, cứ N phút: đồng bộ lịch (mục 7) → so tổng đài với lịch → gửi Vala.\n"
                    "Từ mốc việc đầu tiên (ngày không có mốc: giờ mở tổng đài) + N phút, cứ N phút tới giờ đóng tổng đài / hết "
                    "ca kéo dài. Mỗi lượt 3 bước: (1) đồng bộ Lịch đã chốt ↔ Lịch CCS theo mục 7 / 7a; (2) đọc hàng đợi + giờ "
                    "tổng đài 2 server: so lần đọc trước (sửa tay), so lịch trực lúc đó (lệch lịch), so voipca ↔ voipcg – sửa "
                    "hay chỉ báo theo ô dưới; (3) gửi Vala theo ô 'Rà soát tổng đài: gửi Vala'. Xem ở tab 📅 Hôm nay & sắp tới.",
                    category=CAT_CHK),
        ConfigField("duty_check_autofix", "Rà soát tổng đài: tự sửa tổng đài cho khớp lịch trực", "select", AUTOFIX_OPTIONS[0],
                    "Chuẩn = lịch SAU khi đồng bộ (mục 7). Chỉ sửa tổng đài cho ca đã tới mốc; ca sắp tới vẫn theo kế hoạch.\n"
                    "Lịch đã chốt là chuẩn cho ca Thứ 7 hành chính + ngày lễ, Lịch CCS cho các ca còn lại. Tool chỉ sửa TỔNG "
                    "ĐÀI (hàng đợi + giờ tổng đài), không bao giờ sửa lịch theo tổng đài. Hàng đợi: thiếu người đang phải nghe "
                    "thì thêm; người đang trực mà không được phân Nghe chỉ gỡ khi mục 1a là Ghi đè. Giờ tổng đài: ca tối đã "
                    "tới mốc mà chưa nới thì nới; chưa trả về thì trả. Tắt: chỉ ghi log + gửi Vala chỗ lệch, không đổi gì.",
                    options=AUTOFIX_OPTIONS, category=CAT_CHK),
        ConfigField("duty_step_sync", "7. Đồng bộ Lịch đã chốt ↔ Lịch CCS", "select", STEP_OPTIONS[1],
                    "T7 ca hành chính + lễ: lịch đã chốt là chuẩn → sửa CCS · ca khác: CCS là chuẩn → sửa lịch đã chốt.\n"
                    "Mỗi lượt rà soát: so lịch đã chốt (Xếp lịch) với lịch trực CCS cho mọi ngày đã chốt từ hôm nay. Thứ 7 ca "
                    "hành chính (Trực sớm, Sáng, Chiều) + ngày lễ: LỊCH ĐÃ CHỐT là chuẩn → sửa CCS. Ca 4, ca tối, Thứ 2-6, "
                    "Chủ nhật: LỊCH CCS là chuẩn → sửa lịch đã chốt (người mới phân Nghe mặc định, bôi vàng ở Xếp lịch) + lập "
                    "lại các mốc còn lại hôm nay. Ca đã qua chỉ ghi log (vàng). Chỉ người Phòng 1. Có thay đổi → log + Vala + 🔔.",
                    options=STEP_OPTIONS, category=CAT_CHK),
        ConfigField("duty_sync_ccs_mode", "7a. Đồng bộ lên CCS: Chỉ thêm / Ghi đè", "select", SYNC_CCS_OPTIONS[0],
                    "CCS có người Phòng 1 không có trong lịch đã chốt: Chỉ thêm = giữ + cảnh báo · Ghi đè = gỡ.\n"
                    "Chỉ dùng khi LỊCH ĐÃ CHỐT là chuẩn (Thứ 7 hành chính, ngày lễ). Người Phòng 2 / ngoài Nhân sự trên dòng "
                    "dùng chung không bao giờ bị gỡ.",
                    options=SYNC_CCS_OPTIONS, category=CAT_CHK),
        ConfigField("duty_check_vala", "Rà soát tổng đài: gửi Vala", "select", CHECK_VALA_OPTIONS[0],
                    "Gửi 'Người nhận Vala' + người chạy lịch hẹn giờ: tin ngắn khi ổn, tin chi tiết khi có chỗ cần xử lý.\n"
                    "Không thay đổi -> tin ngắn '✔ Không có thay đổi'; có đồng bộ lịch, lệch lịch MỚI (lệch cũ chỉ ghi log), "
                    "đã tự sửa, hết lệch, người sửa tay SML / giờ, 2 server khác nhau, server không đọc được, còn thay đổi chưa "
                    "Apply Config -> tin chi tiết để vào kiểm tra, xử lý.",
                    options=CHECK_VALA_OPTIONS, category=CAT_CHK),
    ),
    schedule=ScheduleSpec(
        default_days=(0, 1, 2, 3, 4, 5, 6), default_time="06:45",
        fixed_params={"action": ACTIONS["plan"], "day": "today", "session": "Sáng", "shift": "", "send_vala": True,
                      "vala_to": "", "dry_run": False},
        dedupe_params=(), skip_holidays=False, retry_count=2, retry_minutes=10, planner=planner,
        keep_on_reverify=True,        # cuối tuần không ai mở web: cờ 'đăng nhập lại' bật nhầm không được làm mất cấu hình trực
        fixed_labels={"session": None, "shift": None, "send_vala": None, "vala_to": None,
                      "dry_run": "theo ô Tắt / Chạy thử / Chạy thật của từng mục ở tab Cấu hình"},
        note="Mỗi sáng: trả lại như cũ nếu hôm trước có đổi, rồi lập các mốc trong ngày (trước giờ ca N phút) – bộ hẹn giờ tự chạy "
             "từng mốc. ✔ Chốt lại lịch ở Xếp lịch → mốc Thứ 7 / CN chưa tới giờ tự cập nhật. Thứ 5 / Thứ 6 chiều: nhắc chốt "
             "lịch / báo trước kế hoạch qua Vala. Mỗi mục Tắt / Chạy thử / Chạy thật chọn ở tab Cấu hình.",
    ),
)
TASK_PLANNER = planner
