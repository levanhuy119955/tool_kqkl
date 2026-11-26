"""Xếp lịch trực Phòng 1 (task_xep_lich.py của desktop) trên PPC Web – phần chạy trong máy chủ.

Các bước TÍNH TOÁN (xếp tự động, kiểm tra trùng ca, chốt, xuất Excel / ảnh, phân việc) gọi thẳng hàm desktop trong máy chủ
cho nhanh: nạp dữ liệu lịch trực của NHÓM (cấu hình nhóm, task 'xep_lich') vào app_config.set_runtime_overrides
trong khóa _LOCK, gọi hàm, rồi ghi lại các khóa roster_* hàm đã đổi vào cấu hình nhóm (có lịch sử phiên bản).
Các bước cần ĐĂNG NHẬP CCS (đọc lịch cũ, lấy danh sách ca, nhập lên CCS) chạy thành lượt chạy của task 'xep_lich'
(web/tasks/xep_lich.py) bằng tài khoản của người bấm.

Khóa dạng tuple của desktop đổi sang chuỗi khi đưa ra trình duyệt:
  ô bản nháp (ngày, mã ca)        <-> "YYYY-MM-DD|mã_ca"
  phân việc (acc, ngày, mã ca)    <-> "acc|YYYY-MM-DD|mã_ca"
"""

import copy
import datetime
import json
import threading
from contextlib import contextmanager
from pathlib import Path

from web import config_store, settings

TASK_ID = "xep_lich"
ROSTER_KEYS = (
    "roster_cfg", "roster_swaps", "roster_leave", "roster_done", "roster_holiday",
    "roster_holiday_stats", "roster_holiday_queues", "roster_sat_calls", "roster_holiday_stats_auto",
)
# Khóa thuộc task khác mà hàm xếp lịch có thể ghi: {khóa: task_id chủ} (danh sách ngày lễ dùng chung với Kiểm tra tỷ lệ đáp ứng)
SHARED_KEYS = {"tldu_holidays": "_system"}      # ngày lễ: ⚙ Cấu hình chung của nhóm
SUGGEST_FILE = "roster_suggest.json"        # kết quả 'Đề xuất số người Thứ 7' (lượt chạy ghi)
HISTORY_FILE = "roster_history.json"        # lịch CCS các tuần trước (lượt 'Đọc lịch CCS' ghi)
PUSH_PLAN_FILE = "roster_push_plan.json"    # các ô sẽ nhập CCS (máy chủ ghi, lượt 'Nhập lên CCS' đọc)
_LOCK = threading.RLock()


def data_dir(group_id) -> Path:
    path = settings.DATA_ROOT / "groups" / str(int(group_id)) / TASK_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def export_dir(group_id) -> Path:
    path = data_dir(group_id) / "exports"
    path.mkdir(parents=True, exist_ok=True)
    return path


@contextmanager
def runtime(user_id, group_id, note="Xếp lịch"):
    """Nạp dữ liệu lịch trực của nhóm cho các hàm desktop (read_config / update_config đọc-ghi vào bộ nhớ),
    xong thì lưu các khóa roster_* bị đổi về cấu hình nhóm. Mọi lời gọi task_xep_lich trong máy chủ phải nằm trong đây."""
    import app_config

    with _LOCK:
        cfg = {}
        # Ngày lễ / ngưỡng tỷ lệ dùng chung với 2.2; danh sách máy lẻ NV (mặc định NV khi nhóm chưa có cấu hình lịch)
        for other in ("kiem_tra_tldu", "ra_soat_log_nkxl"):
            cfg.update(config_store.get_effective_config(user_id, group_id, other)["config"])
        cfg.update(config_store.get_effective_config(user_id, group_id, TASK_ID)["config"])
        group_data = config_store._entry("group", str(group_id), TASK_ID)["data"]
        for key in ROSTER_KEYS:
            if key in group_data:
                cfg[key] = copy.deepcopy(group_data[key])
        if cfg.get("staff_master"):
            from web import common_config

            common_config.apply_staff(cfg)          # NV Phòng 1 + việc làm được lấy từ ⚙ Cấu hình chung → Nhân sự
        cfg["_ppc_group_data_dir"] = str(data_dir(group_id))
        before = {key: copy.deepcopy(cfg.get(key)) for key in ROSTER_KEYS + tuple(SHARED_KEYS)}
        # chỉ luồng đang xử lý yêu cầu này thấy cấu hình nhóm (luồng khác của server không đọc nhầm – H2, 11/11)
        with app_config.scoped_runtime_overrides(cfg, {}, str(data_dir(group_id)), str(export_dir(group_id))):
            yield
            after = app_config.read_config()
            changed = {key: after.get(key) for key in ROSTER_KEYS if after.get(key) != before.get(key)}
            if changed:
                config_store.save_config("group", str(group_id), TASK_ID, user_id, values=changed, note_prefix=note)
            # Khóa của task khác bị hàm desktop đổi (vd import kế hoạch lễ thêm ngày lễ vào danh sách của 2.2)
            for key, owner in SHARED_KEYS.items():
                if after.get(key) != before.get(key):
                    config_store.save_config("group", str(group_id), owner, user_id, values={key: after.get(key)},
                                             note_prefix=note)


# ---------- Chuyển đổi dữ liệu desktop <-> JSON ----------
def cells_to_json(cells: dict) -> dict:
    return {f"{d_iso}|{sid}": list(accs) for (d_iso, sid), accs in (cells or {}).items()}


def cells_from_json(raw) -> dict:
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, accs in raw.items():
        if not isinstance(key, str) or "|" not in key or not isinstance(accs, list):
            continue
        d_iso, sid = key.split("|", 1)
        try:
            datetime.date.fromisoformat(d_iso)
        except ValueError:
            continue
        clean, seen = [], set()
        for acc in accs:
            acc = str(acc).strip().split()[0] if str(acc).strip() else ""
            if acc and acc.lower() not in seen:
                seen.add(acc.lower())
                clean.append(acc)
        out[(d_iso, sid)] = clean
    return out


def work_to_json(work: dict) -> dict:
    return {f"{acc}|{d_iso}|{sid}": {"primary": w.get("primary") or "nghe", "extras": list(w.get("extras") or []),
                                     **({"auto": True} if w.get("auto") else {})}
            for (acc, d_iso, sid), w in (work or {}).items()}


def work_from_json(raw) -> dict:
    out = {}
    if not isinstance(raw, dict):
        return out
    groups = {"nghe", "goi", "mail", "chat"}
    for key, w in raw.items():
        parts = str(key).split("|")
        if len(parts) != 3 or not isinstance(w, dict):
            continue
        primary = w.get("primary") if w.get("primary") in groups else "nghe"
        extras = [g for g in (w.get("extras") or []) if g in ("mail", "chat") and g != primary]
        out[(parts[0].lower(), parts[1], parts[2])] = {"primary": primary, "extras": extras}
    return out


def dates_to_json(dates: dict) -> dict:
    return {"sat": dates["sat"].isoformat(), "sun": dates["sun"].isoformat(),
            "wd": [d.isoformat() for d in dates["wd"]], "all": [d.isoformat() for d in dates["all"]]}


def draft_to_json(draft: dict) -> dict:
    out = {k: v for k, v in draft.items() if k not in ("dates", "cells")}
    out["dates"] = dates_to_json(draft["dates"])
    out["cells"] = cells_to_json(draft["cells"])
    return out


def draft_from_json(raw: dict, base: datetime.date) -> dict:
    """Bản nháp trình duyệt gửi lên -> dạng desktop (ngày tính lại từ tuần, không tin dữ liệu ngày của trình duyệt)"""
    import task_xep_lich as xl

    raw = raw if isinstance(raw, dict) else {}
    return {
        "dates": xl.plan_dates(base),
        "cells": cells_from_json(raw.get("cells")),
        "warnings": [],
        "group": [str(a) for a in raw.get("group") or []],
        "swap_notes": {str(k): str(v) for k, v in (raw.get("swap_notes") or {}).items()},
        "lead": str(raw.get("lead") or ""),
        "lead_note": str(raw.get("lead_note") or ""),
        "parity": raw.get("parity") if raw.get("parity") in ("chan", "le") else "",
        "boost": bool(raw.get("boost")),
    }


def week_options(today=None, before=4, after=8) -> list:
    """(Trong runtime) Các tuần cho ô chọn (4 tuần trước -> 8 tuần sau): [{base (thứ 2), label, current, finalized}]"""
    import task_xep_lich as xl

    today = today or datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())
    done = xl.load_done()
    out = []
    for k in range(-before, after + 1):
        base = monday + datetime.timedelta(weeks=k)
        dates = xl.plan_dates(base)
        label = (f"Tuần {base.isocalendar()[1]}: T7 {dates['sat']:%d/%m}, CN {dates['sun']:%d/%m} + "
                 f"T2-T6 {dates['wd'][0]:%d/%m}-{dates['wd'][-1]:%d/%m}")
        out.append({"base": base.isoformat(), "label": label, "current": k == 0,
                    "finalized": _week_done(done, dates)})
    return out


def _week_done(done: dict, dates: dict) -> str:
    """Lúc chốt của tuần (Thứ 7 / CN có ô đã chốt); chưa chốt -> ''"""
    for d in (dates["sat"], dates["sun"]):
        rec = done.get(d.isoformat()) or {}
        if any(not k.startswith("_") and v for k, v in rec.items()):
            return rec.get("_at") or "?"
    return ""


def latest_finalized(today=None):
    """(Trong runtime) Tuần ĐÃ CHỐT gần nhất có Thứ 7 <= tuần này: {base, sat, at}; chưa có -> None"""
    import task_xep_lich as xl

    today = today or datetime.date.today()
    monday = today - datetime.timedelta(days=today.weekday())
    done = xl.load_done()
    for k in range(0, 60):
        base = monday - datetime.timedelta(weeks=k)
        dates = xl.plan_dates(base)
        at = _week_done(done, dates)
        if at:
            return {"base": base.isoformat(), "sat": dates["sat"].isoformat(), "at": at}
    return None


def apply_fetched_options():
    """(Trong runtime) Danh sách dòng ca / ca bộ chia việc lượt 'Lấy danh sách ca từ CCS' vừa đọc -> gộp vào cấu hình.
    Trả về True nếu có cập nhật."""
    import app_config
    import task_xep_lich as xl

    path = Path(app_config.get_persistent_data_dir()) / "roster_ccs_options.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    cfg = xl.load_cfg()
    if data.get("row_options"):
        cfg["row_options"] = list(data["row_options"])
    if data.get("dist_options"):
        cfg["dist_options"] = list(data["dist_options"])
    xl.save_cfg(cfg)
    path.unlink(missing_ok=True)
    return True


def load_json_file(group_id, name):
    try:
        data = json.loads((data_dir(group_id) / name).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def load_history(group_id):
    path = data_dir(group_id) / HISTORY_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and isinstance(data.get("history"), dict) else None
    except (OSError, ValueError):
        return None


# ---------- Trang xem lịch cho NV (/lich-truc, không cần đăng nhập – anh HuyLV 11/11) ----------
PUBLISH_INDEX = "published.json"
_PUB_LOCK = threading.Lock()


def publish_dir(group_id) -> Path:
    path = data_dir(group_id) / "published"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_published(group_id) -> dict:
    """{key: {kind: 'week' | 'le', label, sort / end (ngày ISO đầu / cuối), at, files: [tên ảnh],
    parts: [{file, type: 't7cn' | 't2t6' | 'le', title, start, end}] (từ 12/11; ai trực ca nào: trang lấy từ roster_done)}}"""
    try:
        data = json.loads((publish_dir(group_id) / PUBLISH_INDEX).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def unpublish(group_id, key) -> bool:
    """Gỡ 1 mục (vd ảnh lịch lễ 'le20261123') khỏi trang /lich-truc + xóa file ảnh"""
    folder = publish_dir(group_id)
    with _PUB_LOCK:
        index = load_published(group_id)
        item = index.pop(key, None)
        if item is None:
            return False
        for name in item.get("files") or []:
            (folder / name).unlink(missing_ok=True)
        tmp = folder / f"{PUBLISH_INDEX}.tmp"
        tmp.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
        tmp.replace(folder / PUBLISH_INDEX)
    return True


def publish_images(group_id, key, kind, label, sort, end, images, render, keep_days=400, parts=None):
    """✔ Chốt -> vẽ ảnh lịch (images: [(tên file, html, rộng)]) vào thư mục published + ghi mục lục.
    parts: mô tả từng ảnh (loại, ngày đầu / cuối, tiêu đề) cho lọc trên trang /lich-truc.
    Chốt lại cùng tuần -> ghi đè ảnh cũ. Bỏ mục cũ hơn keep_days (~13 tháng, như roster_done)"""
    folder = publish_dir(group_id)
    files = []
    for name, html, width in images:
        tmp = folder / f"{name}.tmp.png"
        render(html, str(tmp), width)
        tmp.replace(folder / name)
        files.append(name)
    cutoff = (datetime.date.today() - datetime.timedelta(days=keep_days)).isoformat()
    with _PUB_LOCK:
        index = load_published(group_id)
        index[key] = {"kind": kind, "label": label, "sort": sort, "end": end, "files": files,
                      "at": datetime.datetime.now().strftime("%H:%M %d/%m/%Y")}
        if parts:
            index[key]["parts"] = [p for p in parts if p.get("file") in files]
        for old_key in [k for k, v in index.items() if str(v.get("sort", "")) < cutoff]:
            for name in index.pop(old_key).get("files") or []:
                (folder / name).unlink(missing_ok=True)
        tmp = folder / f"{PUBLISH_INDEX}.tmp"
        tmp.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
        tmp.replace(folder / PUBLISH_INDEX)
