"""
Cấu hình chấm cho Task 7 / 7.1 (thiết kế: THIET_KE_BO_CHAM.md - bản 2).

Mỗi cấu hình = 1 file .cauhinh.json trong %APPDATA%\\PPC_Tool\\cau_hinh_cham\\ gồm: thông tin, bối cảnh chung, danh sách
cột đánh giá do người dùng tự thêm (tên, kiểu, prompt / điều kiện, điểm trừ, lỗi nghiêm trọng, Bật / Tắt),
cột hệ thống bật / tắt, thang xếp loại. Nhiều cấu hình; card Task 7 và card Task 7.1 mỗi card chọn cấu hình riêng.

Phần "khung" giữ trong code (người dùng không sửa): quy tắc chống suy đoán, cấu trúc JSON AI trả về, cách tính điểm.
"""
import os
import re
import json
import copy
import shutil
import datetime
import unicodedata

from app_config import get_data_dir, is_runtime_overridden, read_config, update_config

SCHEMA_VERSION = 1
ACTIVE_KEY = "task7_active_profile"          # id cấu hình đang chọn của Task 7 (config.json)
ACTIVE_KEYS = {"task7": ACTIVE_KEY, "task71": "task71_active_profile"}     # Task 7 / 7.1 chọn cấu hình riêng
FILE_EXT = ".cauhinh.json"

TASK_KEYS = ("task7", "task71")
TASK_LABEL = {"task7": "Task 7", "task71": "Task 7.1"}

KIEU_LABEL = {"danh_gia": "Đánh giá", "phan_loai": "Phân loại", "nhan_xet": "Nhận xét"}
DAT, KHONG_DAT, KHONG_PS, CHUA_DU = "ĐẠT", "KHÔNG ĐẠT", "KHÔNG PHÁT SINH", "CHƯA ĐỦ CĂN CỨ"
VERDICTS = [DAT, KHONG_DAT, KHONG_PS, CHUA_DU]

# Cột hệ thống (tool tự điền, không cần prompt) - bật / tắt trong từng cấu hình
SYS_COLS = [("chieu_goi", "Chiều gọi"), ("nkxl", "NKXL (CCS)"), ("link_ccs", "Link hồ sơ CCS"), ("diem", "Điểm"),
            ("xep_loai", "Xếp loại"), ("loi_tru", "Lỗi trừ điểm"), ("ket_luan", "Kết luận chung")]
SYS_LABEL = dict(SYS_COLS)

# Nguồn cuộc gọi của từng cấu hình: lọc chiều gọi (tên file: máy lẻ đứng trước = gọi ra)
CHIEU_GOI = {"ca_hai": "Cả gọi vào và gọi ra", "goi_vao": "Chỉ cuộc KH gọi vào", "goi_ra": "Chỉ cuộc NV gọi ra"}
STAFF_MIGRATED_KEY = "cauhinh_staff_migrated"     # đã chuyển danh sách NV Task 7 cũ vào cấu hình chấm


def _clean_staff(raw) -> list:
    """Danh sách NV của cấu hình: [{acc, ext (máy lẻ), bat (rà soát), so_log, sdt (SĐT chỉ định)}], bỏ dòng hỏng / trùng acc"""
    out, seen = [], set()
    for s in raw if isinstance(raw, list) else []:
        if not isinstance(s, dict):
            continue
        acc = str(s.get("acc") or "").strip()
        if not acc or acc.lower() in seen:
            continue
        seen.add(acc.lower())
        try:
            so_log = max(1, int(s.get("so_log") or 1))
        except (TypeError, ValueError):
            so_log = 1
        out.append({"acc": acc, "ext": str(s.get("ext") or "").strip(), "bat": bool(s.get("bat", True)),
                    "so_log": so_log, "sdt": str(s.get("sdt") or "").strip()})
    return out


def staff_ext_map(cfg: dict) -> dict:
    """{acc: máy lẻ} của cấu hình (dùng để nhận NV từ tên file ghi âm)"""
    return {s["acc"]: s["ext"] for s in cfg.get("nhan_vien") or [] if s.get("ext")}


def staff_targets(cfg: dict) -> dict:
    """{acc: {"enabled", "count", "phone"}} - dạng chỉ tiêu Task 7 đang dùng"""
    return {s["acc"]: {"enabled": bool(s.get("bat", True)), "count": int(s.get("so_log") or 1), "phone": s.get("sdt", "")}
            for s in cfg.get("nhan_vien") or []}


def migrate_legacy_staff(legacy_targets: dict, legacy_ext_map: dict, legacy_src: dict) -> int:
    """
    Chạy 1 lần khi nâng cấp: danh sách NV + ca / dung lượng của Task 7 cũ (lưu chung trong config.json) chuyển vào cấu hình
    chấm đang chọn cho Task 7 (thường là 'HTKT Phòng 1'); các cấu hình khác giữ danh sách NV trống, chỉ nhận ca / dung lượng.
    Trả về số NV đã chuyển.
    """
    if read_config().get(STAFF_MIGRATED_KEY):
        return 0
    moved = 0
    # Cấu hình Task 7 đang dùng thật (chưa chọn / đã bị xóa -> cấu hình đầu tiên, giống lúc chạy Task 7)
    try:
        t7_id = load_active("task7")["id"]
    except Exception:
        return 0            # chưa đọc được cấu hình -> để lần mở sau chuyển (chưa đánh dấu đã chuyển)
    target_written = False
    for p in list_profiles():
        try:
            with open(_path(p["id"]), "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            continue
        has_staff = bool(raw.get("nhan_vien"))
        changed = False
        if "nguon" not in raw and legacy_src:
            raw["nguon"] = dict(legacy_src)
            changed = True
        if p["id"] == t7_id and not has_staff and legacy_ext_map:
            raw["nhan_vien"] = [{"acc": acc, "ext": ext,
                                 "bat": bool((legacy_targets.get(acc) or {}).get("enabled", True)),
                                 "so_log": (legacy_targets.get(acc) or {}).get("count", 1) or 1,
                                 "sdt": (legacy_targets.get(acc) or {}).get("phone", "")}
                                for acc, ext in legacy_ext_map.items()]
            moved = len(raw["nhan_vien"])
            changed = True
        if changed:
            raw["id"] = p["id"]
            save_profile(raw, bump=False)
        if p["id"] == t7_id:
            target_written = True       # đã xử lý cấu hình đích (chuyển xong, hoặc cấu hình đã có NV sẵn)
    # Chỉ đánh dấu 'đã chuyển' khi đã xử lý được cấu hình đích hoặc không có gì để chuyển -> lỗi đọc file thì lần sau thử lại
    if target_written or not legacy_ext_map:
        update_config({STAFF_MIGRATED_KEY: True})
    return moved
DEFAULT_SCALE = [[90, "XUẤT SẮC"], [75, "ĐẠT"], [60, "CẦN CẢI THIỆN"], [0, "KHÔNG ĐẠT"]]


# ==================== LƯU / TẢI ====================
def profiles_dir() -> str:
    path = os.path.join(get_data_dir(), "cau_hinh_cham")
    os.makedirs(path, exist_ok=True)
    return path


def _slug(text: str) -> str:
    s = unicodedata.normalize("NFD", str(text or "")).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_").lower()
    return s[:40] or "cau_hinh"


def _path(pid: str) -> str:
    return os.path.join(profiles_dir(), pid + FILE_EXT)


def new_profile(name: str = "Cấu hình mới", task: str = "task7") -> dict:
    return normalize({"ten": name, "cot": [], "task": task})


def normalize(cfg: dict) -> dict:
    """Bổ sung các trường thiếu (file cũ / file người khác gửi) để code phía sau không phải kiểm tra từng trường"""
    cfg = copy.deepcopy(cfg or {})
    cfg["schema_version"] = SCHEMA_VERSION
    cfg["ten"] = str(cfg.get("ten") or "Cấu hình mới").strip()
    cfg["id"] = str(cfg.get("id") or _slug(cfg["ten"]))
    cfg["task"] = cfg["task"] if cfg.get("task") in TASK_KEYS else ""      # cấu hình thuộc task nào (mỗi task có kho cấu hình RIÊNG)
    for k in ("phong_ban", "mo_ta", "boi_canh"):
        cfg[k] = str(cfg.get(k) or "")
    try:
        cfg["phien_ban"] = int(cfg.get("phien_ban") or 0)
    except (TypeError, ValueError):
        cfg["phien_ban"] = 0
    raw_cols = [dict(c) for c in (cfg.get("cot") if isinstance(cfg.get("cot"), list) else []) if isinstance(c, dict)]
    # Mã cột hợp lệ giữ nguyên (lịch sử chấm lưu kết quả theo mã); chỉ cột mã hỏng / trùng mới cấp mã mới (2 lượt:
    # cột mã hỏng đứng trước không được lấy mất mã của cột hợp lệ đứng sau)
    valid_ids = {str(c.get("id")) for c in raw_cols if re.fullmatch(r"c\d+", str(c.get("id") or ""))}
    try:
        counter = int(cfg.get("next_col") or 0)
    except (TypeError, ValueError):
        counter = 0
    counter = max([counter] + [int(x[1:]) + 1 for x in valid_ids])
    cols, seen = [], set()
    for c in raw_cols:
        cid = str(c.get("id") or "")
        if not re.fullmatch(r"c\d+", cid) or cid in seen:
            cid = f"c{max(counter, 1)}"
            counter = max(counter, 1) + 1
        seen.add(cid)
        kieu = c.get("kieu") if c.get("kieu") in KIEU_LABEL else "danh_gia"
        try:
            pts = max(0, min(100, int(c.get("diem_tru") or 0)))
        except (TypeError, ValueError):
            pts = 0
        cols.append({
            "id": cid, "ten": str(c.get("ten") or "").strip(), "kieu": kieu,
            "dieu_kien": str(c.get("dieu_kien") or "").strip(),
            "gia_tri": list(dict.fromkeys(str(v).strip() for v in (c.get("gia_tri") if isinstance(c.get("gia_tri"), list)
                                                                   else []) if str(v).strip()))
                       if kieu == "phan_loai" else [],
            "diem_tru": pts if kieu == "danh_gia" else 0,
            "nghiem_trong": bool(c.get("nghiem_trong")) and kieu == "danh_gia",
            # Bật / Tắt cột. File bản đầu (tick riêng Task 7 / Task 7.1): tick ít nhất 1 task = Bật
            "bat": bool(c["bat"]) if "bat" in c else bool(c.get("task7", True) or c.get("task71", True)),
        })
    cfg["cot"] = cols
    # Cột hệ thống: {khóa: bật/tắt}. File bản đầu lưu riêng từng task {task7: {...}, task71: {...}} -> lấy theo Task 7
    sysc = cfg.get("cot_he_thong") if isinstance(cfg.get("cot_he_thong"), dict) else {}
    if any(isinstance(v, dict) for v in sysc.values()):
        sysc = sysc.get("task7") if isinstance(sysc.get("task7"), dict) else {}
    cfg["cot_he_thong"] = {k: bool(sysc.get(k, True)) for k, _ in SYS_COLS}
    cfg["nhan_vien"] = _clean_staff(cfg.get("nhan_vien"))
    src = cfg.get("nguon") if isinstance(cfg.get("nguon"), dict) else {}
    try:
        min_kb, max_kb = int(src.get("min_kb", 300)), int(src.get("max_kb", 1000))
    except (TypeError, ValueError):
        min_kb, max_kb = 300, 1000
    cfg["nguon"] = {"ca": str(src.get("ca") or ""), "min_kb": min_kb, "max_kb": max_kb,
                    "chieu": src.get("chieu") if src.get("chieu") in CHIEU_GOI else "ca_hai"}
    scale = []
    raw_scale = cfg.get("thang") if isinstance(cfg.get("thang"), list) else DEFAULT_SCALE
    for item in raw_scale or DEFAULT_SCALE:
        try:
            scale.append([int(item[0]), str(item[1]).strip()])
        except Exception:               # dòng hỏng (file sửa tay / file người khác gửi) -> bỏ qua
            continue
    scale = [s for s in scale if s[1]] or copy.deepcopy(DEFAULT_SCALE)
    cfg["thang"] = sorted(scale, key=lambda s: -s[0])
    # Bộ đếm mã cột: xóa cột c12 rồi thêm cột mới -> c13 (không dùng lại c12, để lịch sử phiên bản / kết quả cũ không
    # nhầm cột mới với cột đã xóa)
    cfg["next_col"] = max([counter, 1] + [int(c["id"][1:]) + 1 for c in cols])
    return cfg


def next_col_id(cfg) -> str:
    """Mã cho cột mới thêm: theo bộ đếm của cấu hình (không dùng lại mã của cột đã xóa)"""
    try:
        n = int(cfg.get("next_col") or 0)
    except (TypeError, ValueError):
        n = 0
    n = max([n, 1] + [int(c["id"][1:]) + 1 for c in cfg.get("cot") or [] if re.fullmatch(r"c\d+", str(c.get("id", "")))])
    cfg["next_col"] = n + 1
    return f"c{n}"


def list_profiles(task: str = None) -> list:
    """[{id, ten, phong_ban, phien_ban, task}] sắp theo tên. task: chỉ các cấu hình của task đó (mỗi task có kho RIÊNG);
    cấu hình cũ chưa gán task coi như của Task 7 (sẽ được tách khi mở tool - xem migrate_split_tasks)"""
    out = []
    for fn in os.listdir(profiles_dir()):
        if not fn.endswith(FILE_EXT):
            continue
        try:
            with open(os.path.join(profiles_dir(), fn), "r", encoding="utf-8") as f:
                cfg = json.load(f)
            owner = cfg.get("task") if cfg.get("task") in TASK_KEYS else "task7"
            if task and owner != task:
                continue
            out.append({"id": fn[:-len(FILE_EXT)], "ten": str(cfg.get("ten") or fn), "phong_ban": cfg.get("phong_ban", ""),
                        "phien_ban": cfg.get("phien_ban", 0), "task": owner})
        except Exception:
            continue
    return sorted(out, key=lambda p: p["ten"].lower())


def load_profile(pid: str) -> dict:
    with open(_path(pid), "r", encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["id"] = pid
    return normalize(cfg)


def save_profile(cfg: dict, bump: bool = True, note: str = None) -> dict:
    """
    Ghi file (nguyên khối). bump: tăng phiên bản (Lưu từ cửa sổ Sửa cấu hình) -> lưu thêm 1 bản vào Lịch sử phiên bản kèm
    tóm tắt thay đổi so với bản trước (note: ghi chú riêng, vd 'Khôi phục từ v5'). bump=False (sửa NV / nguồn gọi, nhập
    file, chuyển đổi) không tạo phiên bản mới. Trả về cấu hình đã chuẩn hóa
    """
    cfg = normalize(cfg)
    path = _path(cfg["id"])
    old = None
    if bump and os.path.exists(path):
        try:
            old = load_profile(cfg["id"])
            # Bản đang có chưa từng được lưu vào lịch sử (cấu hình tạo trước khi có chức năng này) -> giữ lại trước khi ghi đè
            if not os.path.exists(_version_path(cfg["id"], old["phien_ban"])):
                _write_version(old, "Bản trước khi có Lịch sử phiên bản")
        except Exception:
            old = None
    if bump:
        cfg["phien_ban"] += 1
    cfg["sua_luc"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    if bump:
        try:
            changes = "; ".join(diff_summary(old, cfg)) if old else "Tạo cấu hình"
            _write_version(cfg, f"{note}. {changes}" if note else changes)
            _prune_versions(cfg["id"])
        except Exception:
            pass        # lỗi ghi lịch sử phiên bản không được làm hỏng việc lưu cấu hình
    return cfg


# ==================== LỊCH SỬ PHIÊN BẢN ====================
# Mỗi lần Lưu cấu hình (tăng phiên bản) giữ 1 bản đầy đủ trong cau_hinh_cham\phien_ban\<id cấu hình>\vNNNN.json
# kèm tóm tắt thay đổi -> xem lại / so sánh / khôi phục. Giữ KEEP_VERSIONS bản gần nhất mỗi cấu hình
VERSIONS_SUBDIR = "phien_ban"
KEEP_VERSIONS = 30


def _versions_dir(pid: str) -> str:
    return os.path.join(profiles_dir(), VERSIONS_SUBDIR, pid)


def _version_path(pid: str, ver: int) -> str:
    return os.path.join(_versions_dir(pid), f"v{int(ver):04d}.json")


def _write_version(cfg: dict, note: str):
    os.makedirs(_versions_dir(cfg["id"]), exist_ok=True)
    data = {"meta": {"phien_ban": cfg["phien_ban"], "luu_luc": cfg.get("sua_luc") or
                     datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), "ghi_chu": note},
            "cfg": cfg}
    with open(_version_path(cfg["id"], cfg["phien_ban"]), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _prune_versions(pid: str):
    vers = list_versions(pid)
    for v in vers[KEEP_VERSIONS:]:
        try:
            os.remove(v["file"])
        except Exception:
            pass


def list_versions(pid: str) -> list:
    """[{phien_ban, luu_luc, ghi_chu, file}] mới nhất trước"""
    out = []
    d = _versions_dir(pid)
    if not os.path.isdir(d):
        return out
    for fn in os.listdir(d):
        if not re.fullmatch(r"v\d+\.json", fn):
            continue
        p = os.path.join(d, fn)
        try:
            with open(p, "r", encoding="utf-8") as f:
                meta = (json.load(f).get("meta") or {})
            out.append({"phien_ban": int(meta.get("phien_ban") or int(fn[1:-5])), "luu_luc": meta.get("luu_luc", ""),
                        "ghi_chu": meta.get("ghi_chu", ""), "file": p})
        except Exception:
            continue
    return sorted(out, key=lambda v: -v["phien_ban"])


def load_version(pid: str, ver: int) -> dict:
    with open(_version_path(pid, ver), "r", encoding="utf-8") as f:
        cfg = json.load(f).get("cfg") or {}
    cfg["id"] = pid
    return normalize(cfg)


def restore_version(pid: str, ver: int) -> dict:
    """
    Khôi phục bản ver: chép nội dung bản cũ thành 1 PHIÊN BẢN MỚI (không xóa các bản mới hơn -> lỡ tay vẫn quay lại được).
    Giữ nguyên danh sách NV + nguồn gọi hiện tại (đó là dữ liệu vận hành, không phải cách chấm). Tên cũ trùng cấu hình
    khác -> giữ tên hiện tại. Trả về cấu hình đã lưu
    """
    cur = load_profile(pid)
    old = load_version(pid, ver)
    new = copy.deepcopy(old)
    new["id"] = pid
    new["phien_ban"] = cur["phien_ban"]
    new["nhan_vien"], new["nguon"] = cur["nhan_vien"], cur["nguon"]
    others = {p["ten"].strip().lower() for p in list_profiles() if p["id"] != pid}
    if new["ten"].strip().lower() in others:
        new["ten"] = cur["ten"]
    return save_profile(new, bump=True, note=f"Khôi phục từ v{ver}")


def _fmt_scale(scale) -> str:
    return " · ".join(f"{lo} {name}" for lo, name in scale or [])


def diff_summary(old: dict, new: dict) -> list:
    """Tóm tắt dễ đọc những gì khác nhau giữa 2 bản cấu hình (old -> new)"""
    import difflib
    if not old:
        return ["Tạo cấu hình"]
    old, new = normalize(old), normalize(new)
    out = []
    if old["ten"] != new["ten"]:
        out.append(f'Đổi tên "{old["ten"]}" → "{new["ten"]}"')
    if old["phong_ban"] != new["phong_ban"]:
        out.append("Sửa phòng ban")
    if old["mo_ta"] != new["mo_ta"]:
        out.append("Sửa mô tả")
    if old["boi_canh"] != new["boi_canh"]:
        a, b = old["boi_canh"].splitlines(), new["boi_canh"].splitlines()
        added = removed = 0
        for line in difflib.ndiff(a, b):
            if line.startswith("+ "):
                added += 1
            elif line.startswith("- "):
                removed += 1
        out.append(f"Sửa Bối cảnh chung (+{added} / -{removed} dòng)")
    for row in compare_columns(old, new):
        o, n = row["old"], row["cur"]
        if row["status"] == "only_cur":
            out.append(f'Thêm cột "{n["ten"]}"')
        elif row["status"] == "only_old":
            out.append(f'Xóa cột "{o["ten"]}"')
        elif row["status"] == "changed":
            out.append(f'Cột "{n["ten"]}": ' + ", ".join(row["changes"]))
    common = [c["id"] for c in old["cot"] if c["id"] in {x["id"] for x in new["cot"]}]
    common_new = [c["id"] for c in new["cot"] if c["id"] in set(common)]
    if common != common_new:
        out.append("Đổi thứ tự cột")
    on = [SYS_LABEL[k] for k in new["cot_he_thong"] if new["cot_he_thong"][k] and not old["cot_he_thong"].get(k, True)]
    off = [SYS_LABEL[k] for k in new["cot_he_thong"] if not new["cot_he_thong"][k] and old["cot_he_thong"].get(k, True)]
    if on or off:
        out.append("Cột hệ thống: " + "; ".join(([f"bật {', '.join(on)}"] if on else []) +
                                                 ([f"tắt {', '.join(off)}"] if off else [])))
    if old["thang"] != new["thang"]:
        out.append(f"Thang xếp loại: {_fmt_scale(old['thang'])} → {_fmt_scale(new['thang'])}")
    if old["nhan_vien"] != new["nhan_vien"]:
        out.append(f"Danh sách NV: {len(old['nhan_vien'])} → {len(new['nhan_vien'])} người" if
                   len(old["nhan_vien"]) != len(new["nhan_vien"]) else "Sửa danh sách NV")
    for key, label in (("ca", "Ca"), ("chieu", "Chiều gọi")):
        if old["nguon"].get(key) != new["nguon"].get(key):
            fmt = (lambda v: CHIEU_GOI.get(v, v)) if key == "chieu" else (lambda v: v or "Cả ngày")
            out.append(f"{label}: {fmt(old['nguon'].get(key))} → {fmt(new['nguon'].get(key))}")
    if (old["nguon"]["min_kb"], old["nguon"]["max_kb"]) != (new["nguon"]["min_kb"], new["nguon"]["max_kb"]):
        out.append(f"Dung lượng: {old['nguon']['min_kb']}-{old['nguon']['max_kb']} → "
                   f"{new['nguon']['min_kb']}-{new['nguon']['max_kb']} KB")
    return out or ["Không đổi nội dung (chỉ lưu lại)"]


def compare_columns(old: dict, cur: dict) -> list:
    """
    So từng cột (khớp theo mã cột) giữa bản cũ và bản đang dùng.
    [{status: same / changed / only_old / only_cur, old, cur, changes: [mô tả], fields: {trường khác}}] theo thứ tự bản cũ,
    cột chỉ có ở bản đang dùng xếp cuối
    """
    cur_by = {c["id"]: c for c in cur.get("cot") or []}
    old_ids = {c["id"] for c in old.get("cot") or []}
    rows = []
    for o in old.get("cot") or []:
        n = cur_by.get(o["id"])
        if not n:
            rows.append({"status": "only_old", "old": o, "cur": None, "changes": [], "fields": set()})
            continue
        changes, fields = [], set()
        if o["ten"] != n["ten"]:
            changes.append(f'đổi tên "{o["ten"]}" → "{n["ten"]}"')
            fields.add("ten")
        if o["kieu"] != n["kieu"]:
            changes.append(f'kiểu {KIEU_LABEL[o["kieu"]]} → {KIEU_LABEL[n["kieu"]]}')
            fields.add("kieu")
        if o["dieu_kien"] != n["dieu_kien"]:
            changes.append("sửa prompt / điều kiện")
            fields.add("dieu_kien")
        if o["gia_tri"] != n["gia_tri"]:
            changes.append("sửa danh sách giá trị")
            fields.add("gia_tri")
        if o["diem_tru"] != n["diem_tru"]:
            changes.append(f'điểm trừ {o["diem_tru"] or 0} → {n["diem_tru"] or 0}')
            fields.add("diem_tru")
        if o["nghiem_trong"] != n["nghiem_trong"]:
            changes.append("bật lỗi nghiêm trọng" if n["nghiem_trong"] else "bỏ lỗi nghiêm trọng")
            fields.add("nghiem_trong")
        if o.get("bat", True) != n.get("bat", True):
            changes.append("bật cột" if n.get("bat", True) else "tắt cột")
            fields.add("bat")
        rows.append({"status": "changed" if changes else "same", "old": o, "cur": n, "changes": changes, "fields": fields})
    for n in cur.get("cot") or []:
        if n["id"] not in old_ids:
            rows.append({"status": "only_cur", "old": None, "cur": n, "changes": [], "fields": set()})
    return rows


def delete_profile(pid: str):
    try:
        os.remove(_path(pid))
    except FileNotFoundError:
        pass
    shutil.rmtree(_versions_dir(pid), ignore_errors=True)     # xóa luôn lịch sử phiên bản của cấu hình
    cfg = read_config()
    cleared = {key: "" for key in ACTIVE_KEYS.values() if cfg.get(key) == pid}
    if cleared:
        update_config(cleared)


def unique_id(name: str, exclude: str = "") -> str:
    base, i = _slug(name), 1
    pid = base
    existing = {p["id"] for p in list_profiles()} - {exclude}
    # Bỏ qua cả mã còn sót thư mục lịch sử phiên bản (cấu hình cũ cùng tên đã xóa) -> cấu hình mới không nhận nhầm phiên bản cũ
    while pid in existing or (pid != exclude and os.path.isdir(_versions_dir(pid))):
        i += 1
        pid = f"{base}_{i}"
    return pid


SPLIT_FLAG = "cauhinh_tach_v2"          # đã tách KHO cấu hình của Task 7 / 7.1 (chỉ làm 1 lần)
_SUFFIX_71 = re.compile(r"\(Task 7\.1\)( \d+)?\s*$")


def clone_profile_for(pid: str, task: str, suffix: bool = True) -> dict:
    """Tạo BẢN SAO của cấu hình 'pid' thuộc về 'task' (tên '<tên> (Task 7.1)'): mỗi task có kho cấu hình RIÊNG, thêm / sửa / xóa ở
    task này không ảnh hưởng task kia"""
    src = load_profile(pid)
    label = TASK_LABEL.get(task, task)
    base = f"{src['ten']} ({label})" if suffix else src["ten"]
    names = {p["ten"].strip().lower() for p in list_profiles(task)}
    name, k = base, 2
    while name.strip().lower() in names:
        name, k = f"{base} {k}", k + 1
    cfg = copy.deepcopy(src)
    cfg["ten"] = name
    cfg["id"] = unique_id(name)
    cfg["phien_ban"] = 0
    cfg["task"] = task
    return save_profile(cfg, bump=True, note=f"Tách riêng cho {label} từ '{src['ten']}'")


def _set_owner(pid: str, owner: str):
    """Ghi trường 'task' (chủ sở hữu) vào file cấu hình cũ mà KHÔNG đổi phiên bản"""
    with open(_path(pid), "r", encoding="utf-8") as f:
        raw = json.load(f)
    raw["task"] = owner
    tmp = _path(pid) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=2)
    os.replace(tmp, _path(pid))


def migrate_split_tasks() -> str:
    """MỘT LẦN: tách kho cấu hình dùng chung cũ thành 2 kho độc lập. (1) Cấu hình cũ chưa có chủ: bản tên '... (Task 7.1)' hoặc đang
    chỉ chọn cho 7.1 -> của Task 7.1, còn lại -> của Task 7. (2) Mỗi cấu hình của Task 7 chưa có bản sao '(Task 7.1)' được tạo
    bản sao cho Task 7.1 (giữ nguyên cột, NV, nguồn gọi). (3) Ô chọn của mỗi task trỏ vào cấu hình của CHÍNH task đó.
    Trả về thông báo nếu có tách, '' nếu không"""
    cfg0 = read_config()
    if cfg0.get(SPLIT_FLAG):
        return ""
    a7, a71 = str(cfg0.get(ACTIVE_KEYS["task7"]) or ""), str(cfg0.get(ACTIVE_KEYS["task71"]) or "")
    made = []
    try:
        for fn in os.listdir(profiles_dir()):                    # (1) gán chủ
            if not fn.endswith(FILE_EXT):
                continue
            pid = fn[:-len(FILE_EXT)]
            with open(os.path.join(profiles_dir(), fn), "r", encoding="utf-8") as f:
                raw = json.load(f)
            if raw.get("task") in TASK_KEYS:
                continue
            owner = "task71" if (_SUFFIX_71.search(str(raw.get("ten") or "")) or (pid == a71 and pid != a7)) else "task7"
            _set_owner(pid, owner)
        mapping = {}                                              # (2) bản sao cho Task 7.1
        owned71 = list_profiles("task71")
        for p in list_profiles("task7"):
            want = f"{p['ten']} (Task 7.1)".strip().lower()
            same = next((q for q in owned71 if q["ten"].strip().lower() == want), None)
            if same:
                mapping[p["id"]] = same["id"]
            else:
                new = clone_profile_for(p["id"], "task71")
                mapping[p["id"]] = new["id"]
                owned71.append({"id": new["id"], "ten": new["ten"]})
                made.append(new["ten"])
        ids7 = [p["id"] for p in list_profiles("task7")]          # (3) ô chọn của mỗi task
        ids71 = [p["id"] for p in list_profiles("task71")]
        if ids7 and a7 not in ids7:
            set_active_id(ids7[0], "task7")
        if ids71 and a71 not in ids71:
            set_active_id(mapping.get(a71) or mapping.get(a7) or ids71[0], "task71")
    except Exception:       # noqa: BLE001 - chưa tách được thì lần mở sau thử lại (không đặt cờ), không làm hỏng việc chấm
        return ""
    update_config({SPLIT_FLAG: True})
    return (f"Đã tách kho cấu hình: Task 7.1 có {len(made)} cấu hình riêng ({', '.join(made[:3])}{'...' if len(made) > 3 else ''})."
            if made else "")


def get_active_id(task: str = "task7") -> str:
    """id cấu hình đang chọn của task (mỗi task chọn trong kho RIÊNG của mình); chưa chọn -> '' (load_active sẽ chọn cái đầu tiên)"""
    return str(read_config().get(ACTIVE_KEYS.get(task, ACTIVE_KEY)) or "")


def set_active_id(pid: str, task: str = "task7"):
    update_config({ACTIVE_KEYS.get(task, ACTIVE_KEY): pid})


def ensure_default(task: str = None) -> list:
    """Bảo đảm mỗi task có kho cấu hình: máy mới -> tạo 'HTKT Phòng 1' cho Task 7 + bản sao riêng cho Task 7.1; máy cũ -> tách kho dùng
    chung (1 lần). Trả về danh sách cấu hình của task (None = của cả 2 task)"""
    if is_runtime_overridden():
        return list_profiles(task)
    migrate_split_tasks()
    if not list_profiles():
        cfg = default_htkt_profile()
        cfg["task"] = "task7"
        cfg = save_profile(cfg, bump=True)
        set_active_id(cfg["id"], "task7")
    for t in TASK_KEYS:                 # task nào chưa có cấu hình nào: tạo từ 1 cấu hình có sẵn
        if not list_profiles(t):
            src = (list_profiles() or [None])[0]
            if src:
                set_active_id(clone_profile_for(src["id"], t)["id"], t)
    update_config({SPLIT_FLAG: True})
    return list_profiles(task)


def load_active(task: str = "task7") -> dict:
    """Cấu hình đang chọn của task (trong kho riêng của task); chưa chọn / file bị xóa -> cấu hình đầu tiên"""
    profiles = ensure_default(task)
    if not profiles:
        raise ValueError(f"Chưa có cấu hình chấm cho {task}. Hãy quản trị nhập cấu hình chấm của nhóm.")
    pid = get_active_id(task)
    if pid not in {p["id"] for p in profiles}:
        pid = profiles[0]["id"]
        set_active_id(pid, task)
    return load_profile(pid)


def export_profile(cfg: dict, path: str):
    """Xuất cấu hình ra file để gửi người / phòng khác - KHÔNG kèm danh sách NV (NV là của riêng từng phòng)"""
    data = normalize(cfg)
    data["nhan_vien"] = []
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def import_profile(path: str, task: str = "task7") -> dict:
    """Đọc file cấu hình người khác gửi -> lưu thành cấu hình mới CỦA TASK 'task' (trùng tên trong task thì thêm ' (nhập)').
    Trả về cấu hình đã lưu"""
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or "cot" not in data:
        raise ValueError("File không phải cấu hình chấm (thiếu danh sách cột).")
    cfg = normalize(data)
    cfg["task"] = task if task in TASK_KEYS else "task7"
    existing = [p["ten"] for p in list_profiles(cfg["task"])]
    names = {n.strip().lower() for n in existing}
    base, k = cfg["ten"] or "Cấu hình nhập", 1
    cfg["ten"] = base
    while cfg["ten"].strip().lower() in names:
        cfg["ten"] = f"{base} (nhập)" if k == 1 else f"{base} (nhập {k})"
        k += 1
    cfg["id"] = unique_id(cfg["ten"])
    errs = validate(cfg, existing)
    if errs:
        raise ValueError("Cấu hình trong file chưa hợp lệ:\n- " + "\n- ".join(errs))
    # Bắt đầu đánh số phiên bản lại từ v1 trên máy này (không mang số phiên bản của máy gửi -> không hiện 'v15' mà lịch sử
    # phiên bản trống)
    cfg["phien_ban"] = 0
    return save_profile(cfg, bump=True, note="Nhập từ file " + os.path.basename(path))


# ==================== KIỂM TRA ====================
def snapshot_for_task(cfg: dict, task: str) -> dict:
    """
    Bản chụp cấu hình CŨ trong Lịch sử chấm (lưu trước khi có ô Bật/Tắt / cột Chiều gọi) -> đưa về đúng dạng LÚC CHẠY của
    task đó, để Xuất lại Excel ra đúng các cột như file gốc: cột chỉ tick cho task kia thì tắt; cột hệ thống lấy theo
    task; chưa có cột Chiều gọi thì tắt. Gọi TRƯỚC normalize()
    """
    cfg = copy.deepcopy(cfg or {})
    cols = []
    for c in cfg.get("cot") or []:
        if isinstance(c, dict):
            c = dict(c)
            if "bat" not in c and task in c:
                c["bat"] = bool(c[task])
            cols.append(c)
    cfg["cot"] = cols
    sysc = cfg.get("cot_he_thong")
    if isinstance(sysc, dict):
        if isinstance(sysc.get(task), dict):
            sysc = dict(sysc[task])
        if sysc and "chieu_goi" not in sysc:
            sysc["chieu_goi"] = False
        cfg["cot_he_thong"] = sysc
    return cfg


def task_columns(cfg: dict, task: str = None) -> list:
    """Các cột đang Bật (mỗi task chọn cấu hình riêng nên dùng mọi cột bật của cấu hình).
    task: chỉ dùng cho bản chụp cấu hình cũ trong Lịch sử (bản đầu tick riêng từng task, chưa có 'bat')"""
    return [c for c in cfg.get("cot") or [] if c.get("bat", c.get(task, True) if task else True)]


def sys_on(cfg: dict, task: str, key: str) -> bool:
    """Cột hệ thống có bật không (task: chỉ dùng cho bản chụp cấu hình cũ lưu riêng từng task)"""
    sysc = cfg.get("cot_he_thong") or {}
    if key in sysc and not isinstance(sysc[key], dict):
        return bool(sysc[key])
    old = sysc.get(task or "task7")
    return bool(old.get(key, True)) if isinstance(old, dict) else True


def has_scoring(cfg: dict, task: str) -> bool:
    return any(c["kieu"] == "danh_gia" and c.get("diem_tru") for c in task_columns(cfg, task))


def validate(cfg: dict, other_names=()) -> list:
    """Danh sách lỗi (rỗng = hợp lệ). other_names: tên các cấu hình khác (không được trùng)"""
    errs = []
    if not cfg.get("ten"):
        errs.append("Chưa đặt tên cấu hình.")
    elif cfg["ten"].strip().lower() in {n.strip().lower() for n in other_names}:
        errs.append(f"Tên cấu hình '{cfg['ten']}' đã có - đặt tên khác.")
    seen = set()
    for i, c in enumerate(cfg.get("cot") or [], start=1):
        label = c.get("ten") or f"cột thứ {i}"
        if not c.get("ten"):
            errs.append(f"Cột thứ {i} chưa có tên.")
        elif c["ten"].lower() in seen:
            errs.append(f"Tên cột '{c['ten']}' bị trùng.")
        seen.add((c.get("ten") or "").lower())
        if c["kieu"] == "phan_loai" and len(c.get("gia_tri") or []) == 1:
            errs.append(f"Cột '{label}' (Phân loại): danh sách giá trị cần ít nhất 2 giá trị (hoặc để trống để AI tự ghi).")
    scale = cfg.get("thang") or []
    mins = [s[0] for s in scale]
    if not scale or mins != sorted(mins, reverse=True) or len(set(mins)) != len(mins):
        errs.append("Thang xếp loại: các mốc điểm phải giảm dần và không trùng.")
    if scale and scale[-1][0] != 0:
        errs.append("Thang xếp loại: mốc cuối cùng phải là 0 điểm.")
    if not task_columns(cfg) and not any(sys_on(cfg, None, k) for k, _ in SYS_COLS):
        errs.append("Chưa có cột nào để xuất (Bật ít nhất 1 cột đánh giá hoặc 1 cột hệ thống).")
    return errs


# ==================== PROMPT + CẤU TRÚC JSON ====================
FIXED_RULES = """QUY TẮC BẮT BUỘC (áp dụng cho mọi cột):
1. CHỈ dựa vào nội dung NGHE ĐƯỢC trong file ghi âm (và NKXL nếu có). Tuyệt đối không suy đoán, không bịa thêm chi tiết.
2. Bóc băng TRƯỚC rồi mới đánh giá. transcript: mỗi lượt nói 1 dòng dạng "[mm:ss] NV: ..." hoặc "[mm:ss] KH: ..."
   (mm:ss = thời điểm bắt đầu câu nói tính từ đầu file ghi âm). Đoạn nghe không rõ ghi "[không nghe rõ]".
3. Cột kiểu Đánh giá - ket_luan chọn đúng 1 trong: ĐẠT / KHÔNG ĐẠT / KHÔNG PHÁT SINH / CHƯA ĐỦ CĂN CỨ.
   - KHÔNG ĐẠT: BẮT BUỘC có ít nhất 1 dẫn chứng gồm mốc thời gian (mm:ss) + trích NGUYÊN VĂN câu nói (ghi rõ NV / KH).
   - KHÔNG PHÁT SINH: tình huống của cột không xảy ra trong cuộc gọi.
   - CHƯA ĐỦ CĂN CỨ: ghi âm không rõ / không đủ thông tin để kết luận chắc chắn.
   - ĐẠT: nên kèm 1 dẫn chứng tiêu biểu.
4. Cột không có điều kiện riêng: tự đánh giá theo góc nhìn một nhân viên hậu kiểm chuyên nghiệp, dựa vào tên cột.
5. Chỉ đánh giá theo điều kiện đã nêu và bối cảnh chung; không tự đặt thêm yêu cầu khác.
6. Nhận xét ngắn gọn (1-3 câu), văn bản thuần, không dùng markdown (không **, *, #, `).
7. Trả lời DUY NHẤT 1 object JSON đúng cấu trúc bên dưới, không thêm chữ nào ngoài JSON."""


def _s(desc: str) -> dict:
    return {"type": "STRING", "description": desc}


def _e(*values) -> dict:
    return {"type": "STRING", "enum": list(values)}


def _o(**props) -> dict:
    # propertyOrdering: AI viết theo đúng thứ tự (bóc băng trước rồi mới đánh giá)
    return {"type": "OBJECT", "properties": props, "required": list(props), "propertyOrdering": list(props)}


def build_schema(cfg: dict, task: str) -> dict:
    """Cấu trúc JSON (responseSchema của Gemini) tự sinh theo các cột của task"""
    cols = {}
    for c in task_columns(cfg, task):
        if c["kieu"] == "danh_gia":
            cols[c["id"]] = _o(
                ket_luan=_e(*VERDICTS),
                nhan_xet=_s("Nhận xét ngắn 1-3 câu"),
                dan_chung={"type": "ARRAY", "items": _o(moc=_s("Mốc thời gian mm:ss"),
                                                        trich=_s("Trích nguyên văn câu nói, ghi rõ NV / KH"))},
            )
        elif c["kieu"] == "phan_loai":
            vals = list(c.get("gia_tri") or [])
            cols[c["id"]] = _o(gia_tri=_e(*(vals + ([CHUA_DU] if CHUA_DU not in vals else []))) if vals
                               else _s("Giá trị phân loại phù hợp"),
                               ly_do=_s("Lý do ngắn"))
        else:
            cols[c["id"]] = _o(nhan_xet=_s("Nhận xét ngắn, có trích dẫn khi nêu ý cụ thể"))
    props = {"transcript": _s('Bóc băng toàn bộ hội thoại, mỗi lượt nói 1 dòng "[mm:ss] NV: ..." / "[mm:ss] KH: ..."')}
    if cols:
        props["cot"] = _o(**cols)
    props["ket_luan_chung"] = _s("Kết luận chung 1-2 câu")
    return _o(**props)


def schema_shape(schema: dict, indent: int = 0) -> str:
    """Mô tả cấu trúc JSON dễ đọc để đưa vào prompt (OpenAI không ép được cấu trúc như Gemini)"""
    pad = "  " * indent
    t = schema.get("type")
    if t == "OBJECT":
        inner = ",\n".join(f'{pad}  "{k}": {schema_shape(v, indent + 1)}' for k, v in schema["properties"].items())
        return "{\n" + inner + "\n" + pad + "}"
    if t == "ARRAY":
        return "[" + schema_shape(schema["items"], indent) + ", ...]"
    if t == "INTEGER":
        return "<số nguyên>"
    if schema.get("enum"):
        return '"' + " | ".join(schema["enum"]) + '"'
    return '"<' + schema.get("description", "") + '>"'


def _column_spec(c: dict) -> str:
    head = f'- {c["id"]} "{c["ten"]}" ({KIEU_LABEL[c["kieu"]]})'
    cond = c.get("dieu_kien") or ""
    if c["kieu"] == "phan_loai":
        vals = c.get("gia_tri") or []
        head += (": chọn đúng 1 trong: " + " | ".join(vals) + " (không đủ căn cứ thì chọn CHƯA ĐỦ CĂN CỨ)") if vals \
            else ": tự ghi giá trị phân loại phù hợp nhất"
    body = ("\n    Điều kiện / hướng dẫn: " + cond.replace("\n", "\n    ")) if cond \
        else "\n    (Không có điều kiện riêng - tự đánh giá theo góc nhìn nhân viên hậu kiểm, dựa vào tên cột)"
    return head + body


def build_prompt(cfg: dict, task: str, nkxl_text: str = "", call_info: dict = None, nkxl_note: str = "") -> str:
    """
    Prompt đầy đủ gửi AI = vai trò + thông tin cuộc gọi + NKXL + bối cảnh chung (người dùng viết) + danh sách cột
    (người dùng khai) + quy tắc cố định + cấu trúc JSON. nkxl_note: ghi chú khi không tra được NKXL (vd thiếu SĐT)
    """
    call_info = call_info or {}
    parts = ["Bạn là nhân viên hậu kiểm chất lượng cuộc gọi"
             + (f" của {cfg['phong_ban']}" if cfg.get("phong_ban") else "")
             + ". Nghe file ghi âm đính kèm và đánh giá cuộc gọi theo các cột bên dưới."]
    info = [f"{lab}: {call_info[k]}" for k, lab in (("acc", "NV"), ("phone", "SĐT KH"), ("time", "Thời điểm gọi"))
            if call_info.get(k)]
    direction = call_info.get("direction") or ""
    if direction:
        info.append(f"Chiều gọi: {direction} ("
                    + ("NV chủ động gọi cho KH" if direction == "Gọi ra" else "KH gọi tới tổng đài, NV nghe máy") + ")")
    if info:
        parts.append("THÔNG TIN CUỘC GỌI: " + " | ".join(info))
    if nkxl_note:
        nk = f"[{nkxl_note}]"
    else:
        nk = nkxl_text.strip() if nkxl_text and nkxl_text.strip() else "[Trống / Không tìm thấy NKXL trên CCS]"
    parts.append(f'NHẬT KÝ XỬ LÝ (NKXL) NV GHI TRÊN CCS:\n"""\n{nk}\n"""')
    if cfg.get("boi_canh", "").strip():
        parts.append("BỐI CẢNH / QUY ĐỊNH CHUNG (áp dụng cho mọi cột):\n" + cfg["boi_canh"].strip())
    cols = task_columns(cfg, task)
    if cols:
        parts.append("CÁC CỘT CẦN ĐÁNH GIÁ (dùng đúng mã cột c1, c2... làm khóa trong JSON):\n"
                     + "\n".join(_column_spec(c) for c in cols))
    else:
        parts.append("Không có cột đánh giá riêng: chỉ cần bóc băng và kết luận chung.")
    parts.append(FIXED_RULES)
    parts.append("CẤU TRÚC JSON (giá trị dạng \"A | B | C\" nghĩa là chọn đúng 1 trong các giá trị đó):\n"
                 + schema_shape(build_schema(cfg, task)))
    return "\n\n".join(parts)


# ==================== CHẤM: CHUẨN HÓA KẾT QUẢ + TÍNH ĐIỂM ====================
def _clean(text) -> str:
    """Bỏ ký hiệu markdown AI hay sinh để ô Excel sạch"""
    out = []
    for line in str(text or "").splitlines():
        s = line.rstrip()
        s = re.sub(r"^\s*#{1,6}\s*", "", s)
        s = s.replace("**", "").replace("__", "").replace("`", "")
        out.append(s)
    return "\n".join(out).strip()


def _norm_verdict(v) -> str:
    s = unicodedata.normalize("NFC", str(v or "")).strip().upper()
    if "CHƯA ĐỦ" in s or "CHUA DU" in s:
        return CHUA_DU
    if "PHÁT SINH" in s or "PHAT SINH" in s:
        return KHONG_PS
    if "KHÔNG ĐẠT" in s or "KHONG DAT" in s:
        return KHONG_DAT
    if s in ("ĐẠT", "DAT") or s.startswith("ĐẠT"):
        return DAT
    return CHUA_DU


def grade_for(cfg: dict, score) -> str:
    if score is None:
        return ""
    for lo, name in cfg.get("thang") or DEFAULT_SCALE:
        if score >= lo:
            return name
    return (cfg.get("thang") or DEFAULT_SCALE)[-1][1]


def low_score_limit(cfg: dict):
    """
    Điểm dưới mốc này vào sheet 'Cần xem lại'. Thang >= 3 mốc: mốc bậc thứ 2 (vd 90 / 75 / 60 / 0 -> dưới 75).
    Thang 2 mốc (vd 80 ĐẠT · 0 KHÔNG ĐẠT): mốc bậc 1 -> mọi cuộc KHÔNG ĐẠT (dưới 80) đều cần xem lại
    """
    scale = cfg.get("thang") or DEFAULT_SCALE
    if len(scale) >= 3:
        return scale[1][0]
    return scale[0][0] if len(scale) == 2 else None


def evaluate(cfg: dict, task: str, data: dict) -> dict:
    """
    JSON AI trả về -> kết quả đã chuẩn hóa + điểm (tool tự tính, không dùng điểm AI tự cộng):
    {"transcript", "cols": {id: {...,"text"}}, "score", "grade", "errors": [{"ten","diem"}], "serious", "ket_luan"}
    KHÔNG ĐẠT mà không có dẫn chứng -> đổi thành CHƯA ĐỦ CĂN CỨ (chống suy đoán).
    """
    cot = data.get("cot") if isinstance(data.get("cot"), dict) else {}
    cols, errors, serious, minus = {}, [], None, 0
    for c in task_columns(cfg, task):
        r = cot.get(c["id"]) if isinstance(cot.get(c["id"]), dict) else None
        if c["kieu"] == "danh_gia":
            verdict = _norm_verdict((r or {}).get("ket_luan"))
            ev = []
            for e in (r or {}).get("dan_chung") or []:
                if isinstance(e, dict) and _clean(e.get("trich")):
                    ev.append((str(e.get("moc") or "").strip().strip("[]"), _clean(e.get("trich"))))
            note = _clean((r or {}).get("nhan_xet"))
            tool_note = ""
            if r is None:
                verdict, tool_note = CHUA_DU, "(AI không trả kết quả cho cột này)"
            elif verdict == KHONG_DAT and not ev:
                verdict, tool_note = CHUA_DU, "(Tool: AI kết luận KHÔNG ĐẠT nhưng không có dẫn chứng -> chuyển CHƯA ĐỦ CĂN CỨ)"
            pts = int(c.get("diem_tru") or 0) if verdict == KHONG_DAT else 0
            if verdict == KHONG_DAT:
                errors.append({"ten": c["ten"], "diem": pts})
                minus += pts
                if c.get("nghiem_trong") and serious is None:
                    serious = c["ten"]
            lines = [verdict + (f" (-{pts})" if pts else "")]
            if note:
                lines.append(note)
            lines += [f"Dẫn chứng: [{m}] {t}" if m else f"Dẫn chứng: {t}" for m, t in ev]
            if tool_note:
                lines.append(tool_note)
            cols[c["id"]] = {"kieu": "danh_gia", "ket_luan": verdict, "nhan_xet": note, "dan_chung": ev,
                             "diem_tru": pts, "text": "\n".join(lines)}
        elif c["kieu"] == "phan_loai":
            val = _clean((r or {}).get("gia_tri")) or CHUA_DU
            reason = _clean((r or {}).get("ly_do"))
            cols[c["id"]] = {"kieu": "phan_loai", "gia_tri": val, "ly_do": reason,
                             "text": val + (f"\n{reason}" if reason else "")}
        else:
            note = _clean((r or {}).get("nhan_xet"))
            cols[c["id"]] = {"kieu": "nhan_xet", "nhan_xet": note, "text": note or "(AI không nhận xét)"}
    scoring = has_scoring(cfg, task)
    score = max(0, 100 - minus) if scoring else None
    if serious:
        grade = f"KHÔNG ĐẠT - {serious}"
    else:
        grade = grade_for(cfg, score) if scoring else ""
    return {"transcript": _clean(data.get("transcript")), "cols": cols, "score": score, "grade": grade,
            "errors": errors, "serious": serious, "ket_luan": _clean(data.get("ket_luan_chung"))}


def errors_text(ev: dict) -> str:
    """Ô 'Lỗi trừ điểm': mỗi cột KHÔNG ĐẠT 1 dòng"""
    return "\n".join(f"{e['ten']} (-{e['diem']})" if e["diem"] else f"{e['ten']} (không trừ điểm)"
                     for e in ev.get("errors") or [])


def log_box(cfg: dict, task: str, ev: dict) -> list:
    """Các dòng khung kết quả 1 cuộc gọi để in log"""
    box = ["", "  ╔" + "═" * 72]

    def _block(title, body):
        if body:
            box.append(f"  ║ {title}:")
            box.extend(f"  ║   {ln.strip()}" for ln in str(body).splitlines() if ln.strip())
            box.append("  ║")
    _block("🎙️ [BÓC BĂNG HỘI THOẠI]", ev.get("transcript"))
    for c in task_columns(cfg, task):
        _block(f"[{c['ten']}]", (ev.get("cols") or {}).get(c["id"], {}).get("text"))
    if ev.get("score") is not None or ev.get("grade"):
        _block("🏆 [ĐIỂM & XẾP LOẠI]", (f"Điểm: {ev['score']}/100\n" if ev.get("score") is not None else "")
               + (f"Xếp loại: {ev['grade']}\n" if ev.get("grade") else "")
               + (("Lỗi trừ điểm:\n" + errors_text(ev)) if ev.get("errors") else ""))
    _block("📝 [KẾT LUẬN CHUNG]", ev.get("ket_luan"))
    box.append("  ╚" + "═" * 72)
    return box


# ==================== CẤU HÌNH MẶC ĐỊNH: HTKT PHÒNG 1 (chuyển từ cách chấm trước đây) ====================
HTKT_CONTEXT = """Quy chuẩn chào hỏi / kết thúc cuộc gọi của tổng đài Bkav (chỉ đánh giá theo đúng quy chuẩn này):
- Đầu cuộc gọi: NV chào "Em chào anh/chị..." hoặc "Alo Bkav xin nghe" (nói một trong hai câu là ĐẠT).
- Cuối cuộc gọi: NV chào "Em chào anh/chị" (chấp nhận biến thể tương đương như "Vâng, em chào chị ạ").
- Không tự đặt thêm yêu cầu (vd bắt buộc nêu tên NV).

Các dịch vụ số của Bkav: Chữ ký số (CKS), IVAN (BHXH điện tử), TVAN (khai thuế), Hóa đơn điện tử (eHoadon), Hợp đồng điện tử (eContract).

Quy chuẩn NKXL trên CCS - phải có đủ 5 mục: MST của KH, SĐT KH, Vấn đề của KH, Quá trình hỗ trợ, Kết quả xử lý
(vd Da_HTTC). Mục có tiêu đề nhưng để trống (vd "MST - SĐT: 09..." không có số MST) cũng tính là thiếu.

Lưu ý nghiệp vụ: KH dùng dịch vụ của nhà cung cấp khác (vd chữ ký số Ban Cơ yếu Chính phủ): NV chỉ cần xác định đúng và
báo KH không phải dịch vụ Bkav; NV KHÔNG bắt buộc tư vấn cách liên hệ bên đó (gợi ý KH tự tìm trên mạng là chấp nhận được)."""


def default_htkt_profile() -> dict:
    cols = [
        ("Thái độ", "danh_gia", 30, True,
         "KHÔNG ĐẠT khi NV thiếu tôn trọng KH: cáu gắt, to tiếng, mỉa mai, đổ lỗi cho KH, nói trống không thiếu lễ phép. "
         "ĐẠT khi lịch sự, kiên nhẫn, tôn trọng KH."),
        ("Nhiệt tình", "danh_gia", 10, False,
         "KHÔNG ĐẠT khi NV uể oải, thờ ơ, trả lời qua loa, thiếu nhiệt tình hỗ trợ."),
        ("Để KH chờ im lặng", "danh_gia", 10, False,
         "KHÔNG ĐẠT khi để KH chờ im lặng lâu (dead air) mà không thông báo / xin phép KH giữ máy. "
         "Không có khoảng chờ đáng kể -> ĐẠT."),
        ("Đồng cảm khi KH bức xúc", "danh_gia", 5, False,
         "Chỉ xét khi KH bức xúc / phàn nàn: KHÔNG ĐẠT khi NV không đồng cảm, không xoa dịu. KH không bức xúc -> KHÔNG PHÁT SINH."),
        ("Lời chào đầu", "danh_gia", 5, False,
         "Đầu cuộc gọi NV chào theo quy chuẩn lời chào (xem bối cảnh chung). Thiếu hoặc sai -> KHÔNG ĐẠT."),
        ("Lời chào kết thúc", "danh_gia", 5, False,
         "Cuối cuộc gọi NV chào kết thúc theo quy chuẩn (xem bối cảnh chung). Thiếu -> KHÔNG ĐẠT."),
        ("Remote bảo mật", "danh_gia", 10, False,
         "Chỉ xét khi NV remote máy KH (Ultraview, Teamviewer...): NV phải xin phép / thông báo KH trước khi kết nối. "
         "Không remote -> KHÔNG PHÁT SINH."),
        ("Chốt vấn đề", "danh_gia", 10, False,
         "Trước khi kết thúc NV phải chốt lại vấn đề / hướng xử lý tiếp theo với KH. Không chốt -> KHÔNG ĐẠT."),
        ("Chuyên môn", "danh_gia", 20, False,
         "Đánh giá chẩn đoán và hướng dẫn kỹ thuật (Token, driver, cổng thuế / BHXH, hóa đơn sai sót, eContract...). "
         "KHÔNG ĐẠT khi chẩn đoán / hướng dẫn SAI chuyên môn. Hướng xử lý đúng nhưng chưa tối ưu vẫn ĐẠT, ghi góp ý trong nhận xét."),
        ("Dịch vụ phát sinh", "phan_loai", 0, False, ""),
        ("NKXL đầy đủ", "danh_gia", 5, False,
         "NKXL phải đủ 5 mục bắt buộc theo quy chuẩn NKXL (xem bối cảnh chung). Thiếu mục nào -> KHÔNG ĐẠT, ghi rõ thiếu mục gì "
         "(dẫn chứng: trích dòng NKXL). NKXL trống / không tra được -> KHÔNG PHÁT SINH (đã xét ở cột NKXL đúng cuộc gọi)."),
        ("NKXL đúng cuộc gọi", "danh_gia", 15, False,
         "KHÔNG ĐẠT khi không có NKXL trên CCS hoặc nội dung NKXL không khớp cuộc gọi (dẫn chứng: so sánh câu nói trong ghi âm "
         "với dòng NKXL). Nếu ghi chú cho biết không có SĐT để tra NKXL -> CHƯA ĐỦ CĂN CỨ (không phải lỗi NV)."),
    ]
    out = []
    for i, (ten, kieu, pts, serious, cond) in enumerate(cols, start=1):
        out.append({"id": f"c{i}", "ten": ten, "kieu": kieu, "dieu_kien": cond,
                    "gia_tri": ["CKS", "IVAN", "TVAN", "Hóa đơn điện tử", "Hợp đồng điện tử", "Khác"] if kieu == "phan_loai" else [],
                    "diem_tru": pts, "nghiem_trong": serious, "bat": True})
    return normalize({"id": "htkt_phong_1", "ten": "HTKT Phòng 1", "phong_ban": "Trung tâm Hỗ trợ kỹ thuật Bkav - Phòng 1",
                      "mo_ta": "Chấm cuộc gọi hỗ trợ kỹ thuật (chuyển từ cách chấm trước đây của Task 7).",
                      "boi_canh": HTKT_CONTEXT, "cot": out, "thang": DEFAULT_SCALE})
