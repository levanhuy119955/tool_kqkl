"""Tự nhập dữ liệu cũ từ Google Sheet vào tab Số liệu HTKH Thứ 7 / Tổng hợp NS (anh HuyLV 16/11: không phải chạy
script trên máy chủ). Lần đầu mở tab -> chạy nền 1 lần; xong ghi dấu sheet_import.json, không nhập lại.
Lỗi (vd máy chủ không tải được Google) -> mở trang sau 10 phút thử lại."""
import datetime
import json
import logging
import threading

# shortcut: 2 Google Sheet cũ là của Phòng 1 = nhóm mã 1; nhóm khác không tự nhập (tránh chép số Phòng 1 sang)
SHEET_GROUP_ID = 1
RETRY_MINUTES = 10
_RUNNING: set = set()
_LOCK = threading.Lock()


def _importer(kind):
    if kind == "thu7":
        from tools import import_thu7_sheet
        from web import thu7_store

        def run(group_id):
            added, skipped, failed = import_thu7_sheet.import_all(group_id, log=lambda *_: None)
            if not added + skipped:
                raise RuntimeError("không đọc được khối Thứ 7 nào" + (f" ({failed[0]})" if failed else ""))
            return f"ghi {added} Thứ 7, bỏ qua {skipped}" + (f", {len(failed)} khối lỗi" if failed else "")
        return thu7_store.data_dir, run
    if kind == "cc":
        from tools import import_cham_cong_sheet
        from web import cham_cong_store

        def run(group_id):
            added, total = import_cham_cong_sheet.import_all(group_id, log=lambda *_: None)
            if not total:
                raise RuntimeError("không đọc được tab tuần nào trên Sheet Chấm công")
            return f"ghi {added}/{total} tuần"
        return cham_cong_store.data_dir, run
    from tools import import_ns_sheet
    from web import ns_store

    def run(group_id):
        added, total = import_ns_sheet.import_all(group_id, log=lambda *_: None)
        if not total:
            raise RuntimeError("không đọc được ngày nào trên Sheet")
        return f"ghi {added}/{total} ngày"
    return ns_store.data_dir, run


def status_text(kind, group_id) -> str:
    """Bắt đầu nhập nền nếu cần. Trả về câu ngắn để hiện dưới tiêu đề trang ('' = đã nhập xong, không cần báo)"""
    if int(group_id) != SHEET_GROUP_ID:
        return ""
    data_dir, run = _importer(kind)
    mark = data_dir(group_id) / "sheet_import.json"
    try:
        state = json.loads(mark.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if state.get("ok"):
        return ""
    key = (kind, int(group_id))
    with _LOCK:
        if key in _RUNNING:
            return "⏳ Đang nhập dữ liệu cũ từ Google Sheet – tải lại trang sau 1–2 phút."
        last = state.get("at")
        if last and datetime.datetime.now() - datetime.datetime.fromisoformat(last) < datetime.timedelta(minutes=RETRY_MINUTES):
            return f"⚠ Nhập dữ liệu cũ từ Google Sheet lỗi: {state.get('msg', '')} – sẽ thử lại sau ít phút."
        _RUNNING.add(key)

    def go():
        try:
            msg, ok = run(group_id), True
        except Exception as exc:
            logging.getLogger("ppc_web").exception("Tự nhập Google Sheet (%s) lỗi", kind)
            msg, ok = str(exc).splitlines()[0][:200] if str(exc) else type(exc).__name__, False
        try:
            mark.write_text(json.dumps({"at": datetime.datetime.now().isoformat(timespec="seconds"), "ok": ok, "msg": msg},
                                       ensure_ascii=False), encoding="utf-8")
        finally:
            with _LOCK:
                _RUNNING.discard(key)
        logging.getLogger("ppc_web").info("Tự nhập Google Sheet (%s, nhóm %s): %s", kind, group_id, msg)

    threading.Thread(target=go, daemon=True, name=f"sheet-import-{kind}-{group_id}").start()
    return "⏳ Đang nhập dữ liệu cũ từ Google Sheet – tải lại trang sau 1–2 phút."
