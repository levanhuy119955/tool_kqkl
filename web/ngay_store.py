"""Số liệu đầu ngày lưu trên web (anh HuyLV 17/11): nội dung tin 'Báo cáo số liệu HTKH đầu ngày' mỗi ngày, task
Báo cáo đầu ngày tự lưu sau khi lập báo cáo; task Báo cáo KPI tháng đọc ở đây thay vì cuộn nhóm chat Vala.
Tab /lich-truc/<gid>/so-lieu-dau-ngay chỉ Quản trị (admin web) xem / sửa.

File JSON: DATA_ROOT/groups/<gid>/so_lieu_dau_ngay/ngay.json, khóa = ngày báo cáo ISO:
  {"text": str, "edited": bool, "updated_at", "updated_by", "log": [{at, by, what}]}
"""
import datetime
import json
import re
import threading

from web import settings

TASK_ID = "so_lieu_dau_ngay"
TEXT_MAX = 8000
LOG_KEEP = 30
_LOCK = threading.Lock()
_FILE_RE = re.compile(r"^Bao_cao_ngay_(\d{2})_(\d{2})_(\d{4})\.txt$")


def data_dir(group_id):
    path = settings.DATA_ROOT / "groups" / str(int(group_id)) / TASK_ID
    path.mkdir(parents=True, exist_ok=True)
    return path


def load(group_id) -> dict:
    try:
        data = json.loads((data_dir(group_id) / "ngay.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(group_id, data):
    folder = data_dir(group_id)
    tmp = folder / "ngay.json.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(folder / "ngay.json")


def _stamp(rec, by, what):
    now = datetime.datetime.now().strftime("%H:%M %d/%m/%Y")
    rec["updated_at"], rec["updated_by"] = now, by or ""
    rec["log"] = ((rec.get("log") or []) + [{"at": now, "by": by or "", "what": what}])[-LOG_KEEP:]


def _clean(text) -> str:
    return str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def text_for(group_id, day: datetime.date):
    """Nội dung báo cáo của 1 ngày (None = chưa có)"""
    rec = load(group_id).get(day.isoformat())
    return (rec or {}).get("text") or None


def save_from_task(group_id, day: datetime.date, text, by="", log=print):
    """Task Báo cáo đầu ngày lưu nội dung vừa lập. Ngày đã được Quản trị sửa tay -> giữ bản sửa tay."""
    text = _clean(text)
    if not text:
        return
    # shortcut: khóa chỉ trong 1 tiến trình (lượt task là tiến trình con) – trùng lúc task ghi và admin sửa rất hiếm
    with _LOCK:
        data = load(group_id)
        old = data.get(day.isoformat())
        if old and old.get("edited"):
            log(f"[Số liệu đầu ngày] [i] Ngày {day:%d/%m/%Y} đã được Quản trị sửa tay -> giữ bản sửa tay, không ghi đè.")
            return
        rec = old or {"log": []}
        rec["text"], rec["edited"] = text, False
        _stamp(rec, by, "Chạy task" + (" (chạy lại)" if old else ""))
        data[day.isoformat()] = rec
        _write(group_id, data)
    log(f"[Số liệu đầu ngày] [+] Đã lưu báo cáo ngày {day:%d/%m/%Y} lên tab Số liệu đầu ngày (Lịch trực).")


def apply_edit(group_id, day_iso, text, by):
    """Quản trị sửa / thêm tay 1 ngày"""
    day = datetime.date.fromisoformat(str(day_iso))
    if day >= datetime.date.today():
        raise ValueError("Chỉ nhập số liệu cho ngày đã qua.")
    text = _clean(text)
    if not text:
        raise ValueError("Nội dung báo cáo trống.")
    if len(text) > TEXT_MAX:
        raise ValueError(f"Nội dung dài quá {TEXT_MAX} ký tự.")
    with _LOCK:
        data = load(group_id)
        old = data.get(day.isoformat())
        if old and old.get("text") == text:
            return
        rec = old or {"log": []}
        rec["text"], rec["edited"] = text, True
        _stamp(rec, by, "Sửa tay" if old else "Tạo mới")
        data[day.isoformat()] = rec
        _write(group_id, data)


def backfill_from_runs(group_id) -> str:
    """Lần đầu mở tab: lấy nội dung các lượt Báo cáo đầu ngày ĐÃ CHẠY XONG trên máy chủ (file Bao_cao_ngay_dd_mm_yyyy.txt
    trong thư mục kết quả của lượt). Lượt sau cùng của 1 ngày thắng; ngày đã có trên tab thì không đụng. Chạy 1 lần."""
    from web import db

    mark = data_dir(group_id) / "backfill.json"
    if mark.exists():
        return ""
    with db.connect() as conn:
        run_ids = [r["id"] for r in conn.execute(
            "SELECT id FROM runs WHERE task_id = 'bao_cao_ngay' AND group_id = ? AND status = 'completed' ORDER BY id",
            (int(group_id),)).fetchall()]
    found = {}
    for run_id in run_ids:
        folder = settings.RUNS_ROOT / str(run_id) / "files"
        for path in folder.glob("Bao_cao_ngay_*.txt") if folder.is_dir() else ():
            m = _FILE_RE.match(path.name)
            if not m:
                continue
            try:
                day = datetime.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
                text = _clean(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if text:
                found[day.isoformat()] = (text, run_id)
    added = 0
    with _LOCK:
        data = load(group_id)
        for day_iso, (text, run_id) in found.items():
            if day_iso in data:
                continue
            rec = {"text": text, "edited": False, "log": []}
            _stamp(rec, "", f"Lấy từ lượt chạy #{run_id} trên máy chủ")
            data[day_iso] = rec
            added += 1
        _write(group_id, data)
    note = f"Đã lấy {added} ngày từ {len(run_ids)} lượt Báo cáo đầu ngày cũ trên máy chủ"
    mark.write_text(json.dumps({"at": datetime.datetime.now().isoformat(timespec="seconds"), "note": note},
                               ensure_ascii=False), encoding="utf-8")
    return note
