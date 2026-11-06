"""Cấu hình DÙNG CHUNG của nhóm – dữ liệu nhiều task cùng dùng, LƯU 1 CHỖ để không bao giờ lệch nhau.

Lưu ở tầng "chung của nhóm" của config_store (scope group, task "_system") -> mọi task trong nhóm tự đọc được qua cấu hình
hiệu lực. Từ 26/10/2026 (anh HuyLV chốt) KHÔNG còn trang ⚙ Cấu hình chung riêng: mỗi task hiện + sửa ngay trong tab Cấu hình
đúng các mục task đó dùng (kèm "🔗 Dùng chung với ..."); ai có quyền sửa cấu hình task đó thì sửa được (save(task_id=...)
chỉ nhận các mục task đó dùng). Mỗi mục khai báo rõ: dùng cho task nào, để làm gì, liên kết ra sao.
"""

import re

from web import config_store, db

COMMON_TASK = config_store.GLOBAL_TASK_ID          # "_system"
MIGRATION_FLAG = "_common_config_v1"
RATE_KEY = "rate_params"                            # mục tiêu tỷ lệ + giờ SQL (trước nằm trong tldu_params của Kiểm tra tỷ lệ)
RATE_FIELDS = ("threshold", "invoice_days", "sql_wd", "sql_sat", "sql_sun", "sql_hol", "sql_wd_ca3_end")
WORK59_KEYS = ("daily_night_accs", "daily_day_accs", "work59_config", "work59_all_accs")
CERT_SECRETS = ("ejbca_login_p12", "ejbca_login_password", "cert_password")
TIME_RE = re.compile(r"^([01]?\d|2[0-3]):[0-5]\d$|^24:00$")
HOLIDAY_RE = re.compile(r"^\d{1,2}/\d{1,2}(/\d{4})?$")

TABS = (
    ("le", "Ngày lễ & mục tiêu", "Ngày lễ, ngưỡng tỷ lệ đáp ứng đạt, cao điểm hóa đơn, giờ chạy SQL theo loại ngày."),
    ("work59", "Work 59", "Danh sách acc Work 59, acc ngắt buổi sáng / acc ca ngày (bàn giao sáng), phân chia hồ sơ buổi tối."),
    ("cert", "Chứng thư số", "Chứng thư đăng nhập EJBCA (.p12) + mật khẩu, mật khẩu chung chứng thư số."),
)

# Mỗi mục: tab, nhãn, các task dùng (task_id, dùng để làm gì), liên kết (câu mô tả luồng giữa các task)
ITEMS = (
    {"id": "holidays", "tab": "le", "label": "Ngày lễ",
     "used_by": (("kiem_tra_tldu", "khung giờ SQL ngày lễ, so sánh tải với các ngày lễ trước"),
                 ("bao_cao_ngay", "chọn giờ SQL tính tỷ lệ đáp ứng theo loại ngày"),
                 ("xep_lich", "bỏ ngày lễ khi xếp tuần, lập lịch trực lễ"),
                 ("@schedule", "⏰ Hẹn giờ: tùy chọn 'Bỏ qua ngày lễ' của mọi lịch")),
     "link": "Xếp lịch → nhập file trực lễ cũng ghi thêm ngày lễ vào đây."},
    {"id": "threshold", "tab": "le", "label": "Ngưỡng tỷ lệ đáp ứng đạt (%)",
     "used_by": (("bao_cao_ngay", "so tỷ lệ ngày hôm qua"), ("thong_ke_thu7", "ô Nhận xét Thứ 7"),
                 ("bao_cao_kpi", "đánh giá tỷ lệ trong báo cáo KPI"), ("kiem_tra_tldu", "đạt / không đạt, có phân tích chi tiết"),
                 ("xep_lich", "Đề xuất số người Thứ 7 theo tỷ lệ mục tiêu")),
     "link": "Báo cáo đầu ngày / Số liệu HTKH Thứ 7 có tỷ lệ DƯỚI ngưỡng → tự gọi 'Kiểm tra tỷ lệ đáp ứng thấp' cho đúng ngày đó."},
    {"id": "invoice_days", "tab": "le", "label": "Cao điểm xuất hóa đơn (số ngày cuối tháng)",
     "used_by": (("kiem_tra_tldu", "nêu 'cao điểm hóa đơn' trong đoạn tổng quan"),
                 ("xep_lich", "Đề xuất số người Thứ 7 rơi vào cuối tháng")),
     "link": ""},
    {"id": "sql_windows", "tab": "le", "label": "Giờ chạy SQL theo loại ngày (+ trực tối)",
     "used_by": (("kiem_tra_tldu", "khung giờ lấy cuộc gọi cho lượt ↪ tự gọi; chạy tay thì theo giờ nhập trên form"),
                 ("bao_cao_ngay", "tính tỷ lệ đáp ứng bằng SQL để đối chiếu rps")),
     "link": "Có NV trực sau 21h (đọc lịch CCS) → giờ SQL tự kéo tới giờ 'trực tối'."},
    {"id": "work59_all_accs", "tab": "work59", "label": "Danh sách acc Work 59",
     "used_by": (("chuyen_viec_59", "chọn acc nguồn / đích phân chia"), ("bao_cao_ngay", "đếm tồn việc từng acc"),
                 ("thong_ke_thu7", "Tổng xử lý / tồn việc Thứ 7"), ("xep_lich", "danh sách NV lấy lịch từ CCS")),
     "link": ""},
    {"id": "daily_night_accs", "tab": "work59", "label": "Acc ngắt Work 59 buổi sáng (về 0% + chia hồ sơ)",
     "used_by": (("bao_cao_ngay", "bước Bàn giao Work 59 buổi sáng"),),
     "link": "NV đang được mở nhận Work 59 cần ngắt mỗi sáng (trực tối, được mở / chia tay 59...) → Báo cáo đầu ngày ngắt về 0% và chia hồ sơ còn lại cho acc ca ngày."},
    {"id": "daily_day_accs", "tab": "work59", "label": "Acc CA NGÀY (nhận hồ sơ 59 còn lại)",
     "used_by": (("bao_cao_ngay", "nhận hồ sơ khi bàn giao buổi sáng"),),
     "link": "Hồ sơ 59 còn lại chia đều cho các acc này. Sáng Thứ 2 nhận thêm hồ sơ của các acc được mở Work 59 cuối tuần (Tự động cấu hình trực)."},
    {"id": "work59_config", "tab": "work59", "label": "Phân chia hồ sơ buổi tối (nguồn / đích / chu kỳ)",
     "used_by": (("chuyen_viec_59", "mở nhận việc cho acc nguồn, chia hồ sơ mới cho acc đích"),),
     "link": "Sửa khi task đang chạy → áp dụng ngay từ vòng quét tiếp theo."},
    {"id": "ejbca_login", "tab": "cert", "label": "Chứng thư đăng nhập EJBCA (.p12) + mật khẩu",
     "used_by": (("kiem_tra_cert", "đăng nhập trang quản trị EJBCA"), ("gia_han_cert", "đăng nhập EJBCA để gia hạn")),
     "link": ""},
    {"id": "cert_password", "tab": "cert", "label": "Mật khẩu chung chứng thư số",
     "used_by": (("gia_han_cert", "đặt mật khẩu file .p12 mới + Pass.txt trong zip"),
                 ("export_cert_vpn", "mở file .p12 khi không nhập mật khẩu riêng"),
                 ("kiem_tra_cert", "dự phòng khi chưa có mật khẩu đăng nhập EJBCA")),
     "link": ""},
)


def _task_names():
    from web.tasks import task_catalog

    names = {task_id: spec.name for task_id, spec in task_catalog().items()}
    names["@schedule"] = "⏰ Hẹn giờ (mọi task)"
    return names


def items_for_ui():
    names = _task_names()
    out = []
    for item in ITEMS:
        used = [{"task_id": tid, "task": names.get(tid, tid), "purpose": purpose} for tid, purpose in item["used_by"]]
        out.append({**{k: v for k, v in item.items() if k != "used_by"}, "used_by": used,
                    "tooltip": tooltip(item, names)})
    return out


def tooltip(item, names=None) -> str:
    names = names or _task_names()
    lines = ["Dùng cho:"] + [f"• {names.get(tid, tid)}: {purpose}" for tid, purpose in item["used_by"]]
    if item.get("link"):
        lines.append(f"Liên kết: {item['link']}")
    return "\n".join(lines)


# ------------------------------------------------------------------ đọc
def _defaults():
    import task_kiem_tra_tldu as tl

    return {key: tl.DEFAULT_PARAMS[key] for key in RATE_FIELDS if key in tl.DEFAULT_PARAMS}


def load(group_id) -> dict:
    """Giá trị cấu hình chung đang hiệu lực của nhóm (tầng Hệ thống + chung của nhóm), kèm trạng thái bí mật"""
    import task_kiem_tra_tldu as tl

    entry = config_store._entry("group", str(group_id), COMMON_TASK)
    system = config_store._entry("system", config_store.SYSTEM_SCOPE_ID, COMMON_TASK)
    data = {**system["data"], **entry["data"]}
    rate = _defaults()
    if isinstance(data.get(RATE_KEY), dict):
        rate.update({k: v for k, v in data[RATE_KEY].items() if k in RATE_FIELDS})
    holidays = data.get(tl.HOLIDAYS_KEY)
    holidays = [str(x).strip() for x in holidays if str(x).strip()] if isinstance(holidays, list) else list(tl.DEFAULT_HOLIDAYS)
    work59_config = data.get("work59_config") if isinstance(data.get("work59_config"), dict) else {}
    secrets = {name: config_store.secret_status("group", str(group_id), name)
               for name in CERT_SECRETS + (("pbx_password",) if "pbx_password" not in CERT_SECRETS else ())}
    return {
        "holidays": holidays,
        "rate": rate,
        "work59_all_accs": [str(a) for a in data.get("work59_all_accs") or [] if str(a).strip()],
        "daily_night_accs": [str(a) for a in data.get("daily_night_accs") or [] if str(a).strip()],
        "daily_day_accs": [str(a) for a in data.get("daily_day_accs") or [] if str(a).strip()],
        "work59_config": {
            "source_users": [str(a) for a in work59_config.get("source_users") or []],
            "target_users": [str(a) for a in work59_config.get("target_users") or []],
            "interval_seconds": int(work59_config.get("interval_seconds") or 60),
        },
        "secrets": secrets,
        "pbx": pbx_values(data),
        "staff": [_person(p) for p in data.get(STAFF_KEY) or [] if isinstance(p, dict)],
        "staff_saved": isinstance(data.get(STAFF_KEY), list) and bool(data.get(STAFF_KEY)),
        "version": entry["version"],
        "updated_at": entry["updated_at"],
    }


def summary_for_task(task_id, group_id) -> list:
    """Ô 'Đang dùng cấu hình chung' trong tab Cấu hình của task: [{label, value, tab, tooltip}]"""
    names = _task_names()
    try:
        values = load(group_id) if group_id else None
    except Exception:
        values = None
    out = []
    for item in ITEMS:
        if not any(tid == task_id for tid, _ in item["used_by"]):
            continue
        out.append({"label": item["label"], "tab": item["tab"], "tooltip": tooltip(item, names),
                    "value": _value_text(item["id"], values) if values else ""})
    return out


def _value_text(item_id, v) -> str:
    rate = v["rate"]
    if item_id == "pbx":
        x = v["pbx"]
        normal = sum(len(s) for s in (x.get("normal_queues") or {}).values())
        return (f"{len(x['servers'])} server · {x['queue_main']}/{x['queue_overflow']} · "
                + ("đã có cấu hình bình thường" if normal or x.get("normal_rows") else "CHƯA lấy cấu hình bình thường")
                + ("" if v["secrets"].get("pbx_password", {}).get("set") else " · CHƯA có mật khẩu"))
    if item_id == "staff":
        if not v.get("staff_saved"):
            return "chưa lập (đang dùng danh sách cũ của từng task)"
        working = [p for p in v["staff"] if is_active(p)]
        return f"{len(working)} người đang làm / {len(v['staff'])} người"
    if item_id == "holidays":
        return f"{len(v['holidays'])} ngày"
    if item_id == "threshold":
        return f"{rate.get('threshold')}%"
    if item_id == "invoice_days":
        return f"{rate.get('invoice_days')} ngày"
    if item_id == "sql_windows":
        return f"T2-6 {'–'.join(rate.get('sql_wd') or [])}, trực tối tới {rate.get('sql_wd_ca3_end')}"
    if item_id in ("work59_all_accs", "daily_night_accs", "daily_day_accs"):
        return ", ".join(v[item_id]) or "(chưa chọn)"
    if item_id == "work59_config":
        c = v["work59_config"]
        return f"{', '.join(c['source_users']) or '?'} → {', '.join(c['target_users']) or '?'}, {c['interval_seconds']} giây"
    if item_id == "ejbca_login":
        return "đã đặt" if v["secrets"]["ejbca_login_p12"].get("set") else "CHƯA đặt"
    if item_id == "cert_password":
        return "đã đặt" if v["secrets"]["cert_password"].get("set") else "CHƯA đặt"
    return ""


# ------------------------------------------------------------------ lưu
class CommonConfigError(ValueError):
    pass


def _accs(value, label):
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        raise CommonConfigError(f"{label}: phải là danh sách acc.")
    seen, out = set(), []
    for acc in (x.strip() for x in value):
        if acc and acc.lower() not in seen:
            seen.add(acc.lower())
            out.append(acc)
    return out


def _pair(value, label):
    if not (isinstance(value, list) and len(value) == 2 and all(TIME_RE.match(str(x).strip()) for x in value)):
        raise CommonConfigError(f"{label}: cần giờ bắt đầu và kết thúc dạng HH:MM.")
    return [str(value[0]).strip(), str(value[1]).strip()]


def validate(payload) -> tuple[dict, dict]:
    """payload từ trang Cấu hình chung -> (values lưu tầng chung, secrets). Chỉ nhận các tab có gửi lên"""
    import task_kiem_tra_tldu as tl

    if not isinstance(payload, dict):
        raise CommonConfigError("Dữ liệu không hợp lệ.")
    values, secrets, errors = {}, {}, []
    if "staff" in payload:
        try:
            values[STAFF_KEY] = validate_staff(payload.get("staff"))
        except CommonConfigError as exc:
            errors.append(str(exc))
    if "pbx" in payload:
        try:
            values[PBX_KEY] = validate_pbx(payload.get("pbx"))
        except CommonConfigError as exc:
            errors.append(str(exc))
    if "holidays" in payload:
        holidays = [str(x).strip() for x in payload.get("holidays") or [] if str(x).strip()]
        bad = [x for x in holidays if not HOLIDAY_RE.match(x)]
        if bad:
            errors.append("Ngày lễ sai dạng (đúng: dd/mm hoặc dd/mm/yyyy): " + ", ".join(bad[:10]))
        values[tl.HOLIDAYS_KEY] = holidays
    if "rate" in payload:
        raw = payload.get("rate") if isinstance(payload.get("rate"), dict) else {}
        rate = {}
        try:
            threshold = float(str(raw.get("threshold")).replace(",", "."))
            if not 0 < threshold <= 100:
                raise ValueError
            rate["threshold"] = threshold
        except (TypeError, ValueError):
            errors.append("Ngưỡng tỷ lệ đạt phải là số từ 0 đến 100, vd 95.")
        try:
            invoice = int(raw.get("invoice_days"))
            if not 0 <= invoice <= 15:
                raise ValueError
            rate["invoice_days"] = invoice
        except (TypeError, ValueError):
            errors.append("Cao điểm hóa đơn: số ngày 0 - 15.")
        for key, label in (("sql_wd", "Giờ SQL Thứ 2-6"), ("sql_sat", "Giờ SQL Thứ 7"), ("sql_sun", "Giờ SQL Chủ nhật"),
                           ("sql_hol", "Giờ SQL ngày lễ")):
            try:
                rate[key] = _pair(raw.get(key), label)
            except CommonConfigError as exc:
                errors.append(str(exc))
        end = str(raw.get("sql_wd_ca3_end") or "").strip()
        if TIME_RE.match(end):
            rate["sql_wd_ca3_end"] = end
        else:
            errors.append("Có trực tối – SQL tới: dạng HH:MM, vd 23:59.")
        values[RATE_KEY] = rate
    if "work59" in payload:
        raw = payload.get("work59") if isinstance(payload.get("work59"), dict) else {}
        try:
            all_accs = _accs(raw.get("work59_all_accs") or [], "Danh sách acc Work 59")
            night = _accs(raw.get("daily_night_accs") or [], "Acc ngắt Work 59 buổi sáng")
            day = _accs(raw.get("daily_day_accs") or [], "Acc ca ngày")
            cfg = raw.get("work59_config") if isinstance(raw.get("work59_config"), dict) else {}
            source = _accs(cfg.get("source_users") or [], "Acc nguồn buổi tối")
            target = _accs(cfg.get("target_users") or [], "Acc đích buổi tối")
            interval = int(cfg.get("interval_seconds") or 60)
        except (CommonConfigError, TypeError, ValueError) as exc:
            errors.append(str(exc) if isinstance(exc, CommonConfigError) else "Chu kỳ quét Work 59 phải là số giây.")
        else:
            both = {a.lower() for a in night} & {a.lower() for a in day}
            if both:
                errors.append("Acc vừa ở Acc ngắt buổi sáng vừa ở CA NGÀY: " + ", ".join(sorted(both)))
            both = {a.lower() for a in source} & {a.lower() for a in target}
            if both:
                errors.append("Acc vừa là nguồn vừa là đích (buổi tối): " + ", ".join(sorted(both)))
            if not 10 <= interval <= 3600:
                errors.append("Chu kỳ quét Work 59: 10 - 3600 giây.")
            if values.get(STAFF_KEY):          # đã có bảng Nhân sự: danh sách acc Work 59 = cột Work 59 của bảng
                all_accs = [p["acc"] for p in values[STAFF_KEY] if p["work59"]]
            values.update({"work59_all_accs": all_accs, "daily_night_accs": night, "daily_day_accs": day,
                           "work59_config": {"source_users": source, "target_users": target,
                                             "interval_seconds": interval}})
    raw_secrets = payload.get("secrets") if isinstance(payload.get("secrets"), dict) else {}
    for name, value in raw_secrets.items():
        if name not in CERT_SECRETS or not isinstance(value, str) or not value:
            continue
        if len(value) > 60000:
            errors.append("File / mật khẩu quá lớn.")
            continue
        if name == "ejbca_login_p12":
            import base64
            import binascii

            try:
                base64.b64decode(value, validate=True)
            except (ValueError, binascii.Error):
                errors.append("File chứng thư .p12 không đọc được, hãy chọn lại.")
                continue
        secrets[name] = value
    if errors:
        raise CommonConfigError("\n".join(errors))
    return values, secrets


# Mục -> (khóa lưu, trường trong rate_params, bí mật) – để tab Cấu hình của 1 task chỉ lưu đúng các mục task đó dùng
ITEM_SAVE = {
    "staff": (("staff_master",), (), ()),
    "holidays": (("tldu_holidays",), (), ()),
    "threshold": ((), ("threshold",), ()),
    "invoice_days": ((), ("invoice_days",), ()),
    "sql_windows": ((), ("sql_wd", "sql_sat", "sql_sun", "sql_hol", "sql_wd_ca3_end"), ()),
    "work59_all_accs": (("work59_all_accs",), (), ()),
    "daily_night_accs": (("daily_night_accs",), (), ()),
    "daily_day_accs": (("daily_day_accs",), (), ()),
    "work59_config": (("work59_config",), (), ()),
    "ejbca_login": ((), (), ("ejbca_login_p12", "ejbca_login_password")),
    "cert_password": ((), (), ("cert_password",)),
    "pbx": (("pbx",), (), ("pbx_password",)),
}


def task_items(task_id) -> list:
    """Các mục dùng chung mà task này dùng (theo thứ tự ITEMS)"""
    return [item["id"] for item in ITEMS if any(tid == task_id for tid, _ in item["used_by"])]


def task_tabs(task_id) -> list:
    tabs = {item["tab"] for item in ITEMS if item["id"] in task_items(task_id)}
    return [t for t in TABS if t[0] in tabs]


def save(group_id, payload, user, task_id=None):
    """task_id: lưu từ tab Cấu hình của 1 task -> chỉ nhận các mục task đó dùng (mục khác giữ nguyên)"""
    values, secrets = validate(payload)
    if task_id:
        items = task_items(task_id)
        keys = {k for i in items for k in ITEM_SAVE.get(i, ((), (), ()))[0]}
        rate_fields = {f for i in items for f in ITEM_SAVE.get(i, ((), (), ()))[1]}
        secret_names = {n for i in items for n in ITEM_SAVE.get(i, ((), (), ()))[2]}
        if RATE_KEY in values:
            if rate_fields:
                current = load(group_id)["rate"]
                values[RATE_KEY] = {**{k: v for k, v in current.items() if k in RATE_FIELDS},
                                    **{k: v for k, v in values[RATE_KEY].items() if k in rate_fields}}
                keys.add(RATE_KEY)
        values = {k: v for k, v in values.items() if k in keys}
        secrets = {k: v for k, v in secrets.items() if k in secret_names}
    if not values and not secrets:
        return load(group_id), []
    config_store.save_config("group", str(group_id), COMMON_TASK, user["id"], values=values, secrets=secrets,
                             note_prefix="Cấu hình chung")
    changed = sorted(set(values) | set(secrets))
    db.audit(user["id"], "common_config_saved", f"group:{group_id}", ", ".join(changed)[:900])
    if any(key in values for key in WORK59_KEYS):
        from web.runner.manager import run_manager

        run_manager.apply_live_task_config("chuyen_viec_59", "group", str(group_id))
    return load(group_id), changed


# ------------------------------------------------------------------ chuyển dữ liệu cũ (1 lần / nhóm)
def migrate_all(actor_id=None):
    """Chuyển các mục dùng chung đang nằm trong từng task sang tầng chung của nhóm (giữ phiên bản để quay lại).
    Chạy lúc khởi động server, mỗi nhóm 1 lần (cờ _common_config_v1)."""
    import task_kiem_tra_tldu as tl

    with db.connect() as conn:
        group_ids = [row["id"] for row in conn.execute("SELECT id FROM groups").fetchall()]
    moved_report = {}
    for gid in group_ids:
        common = config_store._entry("group", str(gid), COMMON_TASK)["data"]
        if common.get(MIGRATION_FLAG):
            continue
        moved = {}
        tldu = config_store._entry("group", str(gid), "kiem_tra_tldu")["data"]
        tldu_remove = []
        if isinstance(tldu.get(tl.HOLIDAYS_KEY), list) and tl.HOLIDAYS_KEY not in common:
            moved[tl.HOLIDAYS_KEY] = tldu[tl.HOLIDAYS_KEY]
        if tl.HOLIDAYS_KEY in tldu:
            tldu_remove.append(tl.HOLIDAYS_KEY)
        params = tldu.get(tl.PARAMS_KEY) if isinstance(tldu.get(tl.PARAMS_KEY), dict) else None
        if params and RATE_KEY not in common:
            rate = {k: params[k] for k in RATE_FIELDS if k in params}
            if rate:
                moved[RATE_KEY] = rate
        task_moves = {"bao_cao_ngay": ("daily_night_accs", "daily_day_accs"),
                      "chuyen_viec_59": ("work59_config", "work59_all_accs")}
        task_remove = {}
        for task_id, keys in task_moves.items():
            data = config_store._entry("group", str(gid), task_id)["data"]
            for key in keys:
                if key in data:
                    if key not in common:
                        moved[key] = data[key]
                    task_remove.setdefault(task_id, []).append(key)
        moved[MIGRATION_FLAG] = True
        config_store.save_config("group", str(gid), COMMON_TASK, actor_id, values=moved,
                                 note_prefix="Chuyển sang Cấu hình chung (tự động)")
        if tldu_remove or (params and any(k in params for k in RATE_FIELDS)):
            new_params = {k: v for k, v in (params or {}).items() if k not in RATE_FIELDS}
            config_store.save_config("group", str(gid), "kiem_tra_tldu", actor_id,
                                     values={tl.PARAMS_KEY: new_params} if params is not None else {},
                                     remove_keys=tldu_remove, note_prefix="Chuyển sang Cấu hình chung (tự động)")
        for task_id, keys in task_remove.items():
            config_store.save_config("group", str(gid), task_id, actor_id, remove_keys=keys,
                                     note_prefix="Chuyển sang Cấu hình chung (tự động)")
        moved_report[gid] = sorted(k for k in moved if k != MIGRATION_FLAG)
    return moved_report


# ================================================================== ĐỢT B – BẢNG NHÂN SỰ CHUNG
# 1 bảng người duy nhất cho cả nhóm (thay Danh bạ SML của Kiểm tra tỷ lệ, NV của Xếp lịch, acc Work 59, NV hậu kiểm).
# Các task vẫn đọc khóa cũ (tldu_staff, work59_all_accs, hau_kiem_staff, roster_cfg.staff) – được DỰNG LẠI từ bảng này mỗi lần
# đọc cấu hình (apply_staff), nên không phải sửa code từng task. Chẵn / Lẻ + phụ trách vẫn ở Xếp lịch (chỉ Xếp lịch dùng).
STAFF_KEY = "staff_master"
DEPTS = (("p1", "Phòng 1"), ("p2", "Phòng 2"), ("other", "Khác"))
STATUSES = (("active", "Đang làm"), ("long_leave", "Nghỉ dài ngày (sinh, chế độ...)"), ("left", "Đã nghỉ việc"))
WORK_GROUPS = (("nghe", "Nghe"), ("goi", "Gọi đi"), ("mail", "Mail"), ("chat", "Chat"))
QUEUES = ("6801", "6803")

STAFF_ITEM = {
    "id": "staff", "tab": "staff", "label": "Nhân sự (acc, SML, phòng, nhóm việc, trạng thái)",
    "used_by": (("kiem_tra_tldu", "danh bạ SML, NV hành chính T2-6 (ai nghe hàng đợi nào: tick riêng ở Kiểm tra tỷ lệ)"),
                ("xep_lich", "NV Phòng 1 + việc làm được (Nghe / Gọi / Mail / Chat)"),
                ("thong_ke_thu7", "NV Nghe / Gọi theo lịch đã chốt"),
                ("chuyen_viec_59", "acc Work 59 (cột Work 59)"), ("bao_cao_ngay", "acc Work 59 khi đếm tồn"),
                ("hau_kiem_icd", "NV hậu kiểm (cột Hậu kiểm)"),
                ("cau_hinh_truc", "SML + phòng của người Nghe để thêm / gỡ hàng đợi tổng đài")),
    "link": "Người 'Nghỉ dài ngày' tự ẩn khỏi mọi task trong khoảng ngày nghỉ, hết hạn tự quay lại. Chẵn / Lẻ, phụ trách: ở Xếp lịch.",
}
ITEMS = (STAFF_ITEM,) + ITEMS
TABS = (("staff", "Nhân sự", "1 bảng người dùng chung: acc, SML, phòng, hành chính, nhóm việc, Work 59, hậu kiểm, trạng thái "
                             "(đang làm / nghỉ dài ngày / đã nghỉ)."),) + TABS
# Kiểm tra tỷ lệ: ai NGHE CHÍNH hàng đợi nào (để giải trình cuộc gọi nhỡ) – TÁCH RIÊNG khỏi Nhân sự và khỏi danh sách
# 'SML nghe ngày thường' của Tự động cấu hình trực (anh HuyLV chốt 26/10: 2 task 2 danh sách, đỡ nhầm). {acc thường: [hàng đợi]}
LISTEN_KEY = "tldu_listen_queues"


def _person(raw) -> dict:
    groups = [g for g, _ in WORK_GROUPS if g in (raw.get("groups") or [])]
    return {
        "acc": str(raw.get("acc") or "").strip(),
        "name": str(raw.get("name") or "").strip(),
        "sml": str(raw.get("sml") or "").strip(),
        "dept": raw.get("dept") if raw.get("dept") in dict(DEPTS) else "p1",
        "queues": [q for q in QUEUES if q in (raw.get("queues") or [])],
        "hc": bool(raw.get("hc")),
        "groups": groups,
        "work59": bool(raw.get("work59")),
        "hau_kiem": bool(raw.get("hau_kiem")),
        "status": raw.get("status") if raw.get("status") in dict(STATUSES) else "active",
        "leave_from": str(raw.get("leave_from") or "")[:10],
        "leave_to": str(raw.get("leave_to") or "")[:10],
        "note": str(raw.get("note") or "").strip()[:200],
    }


def is_active(person, day=None) -> bool:
    """Đang làm vào ngày 'day' (mặc định hôm nay): Đã nghỉ việc -> không; Nghỉ dài ngày -> không trong [từ, đến]"""
    from datetime import date

    status = person.get("status", "active")
    if status == "left":
        return False
    if status != "long_leave":
        return True
    day = (day or date.today()).isoformat()
    start, end = person.get("leave_from") or "", person.get("leave_to") or ""
    if start and day < start:
        return True
    if end and day > end:
        return True
    return False


def apply_staff(values: dict, day=None) -> dict:
    """Có bảng Nhân sự -> dựng lại các khóa cũ mà task đang đọc (gọi từ config_store.get_effective_config)"""
    staff = values.get(STAFF_KEY)
    if not isinstance(staff, list) or not staff:
        return values
    people = [_person(p) for p in staff if isinstance(p, dict) and str(p.get("acc") or "").strip()]
    working = [p for p in people if is_active(p, day)]
    not_left = [p for p in people if p["status"] != "left"]
    # Kiểm tra tỷ lệ: danh bạ SML (cả người nghỉ dài ngày – tool tự coi là nghỉ khi máy không online cả ngày);
    # hàng đợi nghe chính theo danh sách riêng của Kiểm tra tỷ lệ (chưa có -> cột hàng đợi cũ của Nhân sự)
    listen = values.get(LISTEN_KEY) if isinstance(values.get(LISTEN_KEY), dict) else None

    def queues_of(p):
        if listen is None:
            return list(p["queues"])
        return [q for q in QUEUES if q in (listen.get(p["acc"].lower()) or [])]
    values["tldu_staff"] = [{"acc": p["acc"], "name": p["name"], "sml": p["sml"], "queues": queues_of(p),
                             "shifts": ["wd_hc"] if p["hc"] and is_active(p, day) else []}
                            for p in not_left if p["sml"]]       # người chưa có SML: không đối chiếu được (bảng Nhân sự đã cảnh báo ⚠)
    values["work59_all_accs"] = [p["acc"] for p in working if p["work59"]]
    values["hau_kiem_staff"] = [p["acc"] for p in working if p["hau_kiem"]]
    roster = values.get("roster_cfg")
    if isinstance(roster, dict):
        roster = dict(roster)
        leads = {str(x.get("acc", "")).lower() for x in roster.get("leads") or [] if isinstance(x, dict)}
        old = {str(s.get("acc", "")).lower(): s for s in roster.get("staff") or [] if isinstance(s, dict)}
        roster["staff"] = [
            {"acc": p["acc"], "name": p["name"], "parity": (old.get(p["acc"].lower()) or {}).get("parity", ""),
             "groups": list(p["groups"]) or ["nghe"]}
            for p in working if p["dept"] == "p1" and p["acc"].lower() not in leads
        ]
        values["roster_cfg"] = roster
    return values


def _legacy_sources(group_id):
    """Dữ liệu 4 danh sách người cũ của nhóm (đọc thẳng các tầng, chưa dựng lại)"""
    def data(task):
        merged = {}
        for scope, sid in (("system", config_store.SYSTEM_SCOPE_ID), ("group", str(group_id))):
            for task_id in (COMMON_TASK, task):
                merged.update(config_store._entry(scope, sid, task_id)["data"])
        return merged
    tldu = data("kiem_tra_tldu").get("tldu_staff") or []
    roster = data("xep_lich").get("roster_cfg") or {}
    return {
        "tldu": [p for p in tldu if isinstance(p, dict)],
        "roster": [p for p in roster.get("staff") or [] if isinstance(p, dict)],
        "leads": [p for p in roster.get("leads") or [] if isinstance(p, dict)],
        "work59": [str(a) for a in data("chuyen_viec_59").get("work59_all_accs") or [] if str(a).strip()],
        "hau_kiem": [str(a) for a in data("hau_kiem_icd").get("hau_kiem_staff") or [] if str(a).strip()],
    }


def draft_from_legacy(group_id) -> list:
    """Gộp tự động 4 danh sách cũ thành bảng Nhân sự (khớp theo acc) + ghi chú nguồn để xem trước"""
    src = _legacy_sources(group_id)
    people, order = {}, []

    def get(acc):
        key = acc.lower()
        if key not in people:
            people[key] = {"acc": acc, "name": "", "sml": "", "dept": "", "queues": [], "hc": False, "groups": [],
                           "work59": False, "hau_kiem": False, "status": "active", "leave_from": "", "leave_to": "",
                           "note": "", "_from": [], "_flags": []}
            order.append(key)
        return people[key]

    for p in src["tldu"]:
        acc = str(p.get("acc") or "").strip()
        if not acc:
            continue
        x = get(acc)
        x["name"] = x["name"] or str(p.get("name") or "")
        x["sml"] = str(p.get("sml") or "")
        x["queues"] = [q for q in QUEUES if q in (p.get("queues") or [])]
        x["hc"] = "wd_hc" in (p.get("shifts") or [])
        x["_from"].append("Danh bạ SML")
    for p in src["roster"]:
        acc = str(p.get("acc") or "").strip()
        if acc:
            x = get(acc)
            x["name"] = x["name"] or str(p.get("name") or "")
            x["groups"] = [g for g, _ in WORK_GROUPS if g in (p.get("groups") or [])]
            x["dept"] = "p1"
            x["_from"].append("NV Xếp lịch")
    for p in src["leads"]:
        acc = str(p.get("acc") or "").strip()
        if acc:
            x = get(acc)
            x["dept"] = "p1"
            x["_from"].append("Phụ trách Xếp lịch")
    for acc in src["work59"]:
        x = get(acc)
        x["work59"] = True
        x["dept"] = "p1"
        x["_from"].append("Acc Work 59")
    for acc in src["hau_kiem"]:
        x = get(acc)
        x["hau_kiem"] = True
        x["dept"] = x["dept"] or "p1"
        x["_from"].append("NV hậu kiểm")
    out = []
    for key in order:
        x = people[key]
        if not x["dept"]:
            x["dept"] = "p2"
            x["_flags"].append("Đoán Phòng 2 (chỉ có trong Danh bạ SML) – kiểm tra lại")
        if not x["sml"]:
            x["_flags"].append("Chưa có SML")
        out.append(x)
    dept_rank = {"p1": 0, "p2": 1, "other": 2}
    return sorted(out, key=lambda p: (dept_rank.get(p["dept"], 3), p["acc"].lower()))


def validate_staff(raw) -> list:
    if not isinstance(raw, list):
        raise CommonConfigError("Bảng Nhân sự không hợp lệ.")
    errors, seen, out = [], set(), []
    for item in raw:
        if not isinstance(item, dict):
            continue
        person = _person(item)
        if not person["acc"]:
            continue
        key = person["acc"].lower()
        if key in seen:
            errors.append(f"Acc '{person['acc']}' bị khai 2 lần.")
        seen.add(key)
        if person["sml"] and not person["sml"].isdigit():
            errors.append(f"SML của '{person['acc']}' phải là số (vd 7601).")
        if person["status"] == "long_leave":
            if not person["leave_from"] or not person["leave_to"]:
                errors.append(f"'{person['acc']}' nghỉ dài ngày: cần nhập từ ngày và đến ngày.")
            elif person["leave_to"] < person["leave_from"]:
                errors.append(f"'{person['acc']}' nghỉ dài ngày: đến ngày phải sau từ ngày.")
        out.append(person)
    if errors:
        raise CommonConfigError("\n".join(errors[:40]))
    return out


# ================================================================== ĐỢT C – TỔNG ĐÀI
PBX_KEY = "pbx"
PBX_DEFAULT = {"servers": ["https://voipca.bkav.com", "https://voipcg.bkav.com"], "user": "", "queue_main": "6801",
               "queue_overflow": "6803", "timegroup_id": "213", "p2_queue_main": "6805", "p2_queue_overflow": "6901",
               "normal_queues": {}, "normal_rows": {}}
PBX_ITEM = {
    "id": "pbx", "tab": "pbx", "label": "Tổng đài (server, tài khoản, hàng đợi, giờ bình thường)",
    "used_by": (("cau_hinh_truc", "cấu hình SML nghe 6801 / 6803, nới giờ tổng đài, trả lại như cũ"),),
    "link": "Tự động cấu hình trực dùng 'SML nghe ngày thường' + 'giờ tổng đài bình thường' để trả lại sáng hôm sau.",
}
ITEMS = ITEMS + (PBX_ITEM,)
TABS = TABS + (
    ("pbx", "Tổng đài", "2 server tổng đài (voipca, voipcg), tài khoản trang quản trị, hàng đợi 6801 / 6803, nhóm giờ, "
                        "SML nghe + giờ tổng đài BÌNH THƯỜNG (để trả lại)."),
)
CERT_SECRETS = CERT_SECRETS + ("pbx_password",)


def pbx_values(data) -> dict:
    raw = data.get(PBX_KEY) if isinstance(data.get(PBX_KEY), dict) else {}
    out = {**PBX_DEFAULT, **{k: v for k, v in raw.items() if k in PBX_DEFAULT}}
    out["servers"] = [str(x) for x in out["servers"] or []]
    return out


def validate_pbx(raw) -> dict:
    if not isinstance(raw, dict):
        raise CommonConfigError("Cấu hình Tổng đài không hợp lệ.")
    errors = []
    servers = [str(x).strip().rstrip("/") for x in raw.get("servers") or [] if str(x).strip()]
    bad = [x for x in servers if not re.match(r"^https?://[\w.-]+(:\d+)?$", x)]
    if bad:
        errors.append("Server tổng đài phải dạng https://voipca.bkav.com: " + ", ".join(bad))
    out = {"servers": servers, "user": str(raw.get("user") or "").strip()[:100]}
    for key, label in (("queue_main", "Hàng đợi chính"), ("queue_overflow", "Hàng đợi tràn"), ("timegroup_id", "Mã nhóm giờ"),
                       ("p2_queue_main", "Hàng đợi chính Phòng 2"), ("p2_queue_overflow", "Hàng đợi tràn Phòng 2")):
        # thiếu khóa (vd lưu từ tab khác, gói cấu hình Tổng đài không mang ô này) -> giữ mặc định, KHÔNG ghi thành trống
        # (03/11: lưu Nhân sự làm mất 6805 / 6901 -> ca kéo dài không thêm SML vào 6901); để trống có chủ ý vẫn giữ trống
        value = str((raw.get(key) if key in raw else PBX_DEFAULT.get(key)) or "").strip()
        if value and not value.isdigit():
            errors.append(f"{label} phải là số.")
        out[key] = value
    queues = {}
    for q, smls in (raw.get("normal_queues") or {}).items():
        lst = [str(x).strip() for x in smls or [] if str(x).strip()]
        wrong = [x for x in lst if not x.isdigit()]
        if wrong:
            errors.append(f"SML nghe bình thường hàng đợi {q}: '{', '.join(wrong[:5])}' không phải số.")
        queues[str(q)] = list(dict.fromkeys(lst))
    out["normal_queues"] = queues
    rows = {}
    for rid, row in (raw.get("normal_rows") or {}).items():
        if not str(rid).isdigit() or not isinstance(row, dict):
            continue
        rows[str(rid)] = {k: str(row.get(k) or "") for k in ("hour_start", "minute_start", "hour_finish", "minute_finish",
                                                               "wday_start", "wday_finish")}
    out["normal_rows"] = rows
    if errors:
        raise CommonConfigError("\n".join(errors))
    return out


def migrate_listen_queues(actor_id=None) -> list:
    """1 lần / nhóm: chép cột hàng đợi cũ của Nhân sự sang danh sách riêng của Kiểm tra tỷ lệ (giữ nguyên dữ liệu,
    anh tự bỏ tick người không nghe chính). Trả về các nhóm đã chép"""
    with db.connect() as conn:
        group_ids = [row["id"] for row in conn.execute("SELECT id FROM groups").fetchall()]
    done = []
    for gid in group_ids:
        staff = config_store._entry("group", str(gid), COMMON_TASK)["data"].get(STAFF_KEY)
        tldu = config_store._entry("group", str(gid), "kiem_tra_tldu")["data"]
        if not isinstance(staff, list) or not staff or LISTEN_KEY in tldu:
            continue
        listen = {str(p.get("acc")).strip().lower(): [q for q in QUEUES if q in (p.get("queues") or [])]
                  for p in staff if isinstance(p, dict) and str(p.get("acc") or "").strip()}
        config_store.save_config("group", str(gid), "kiem_tra_tldu", actor_id,
                                 values={LISTEN_KEY: {k: v for k, v in listen.items() if v}},
                                 note_prefix="Tách 'ai nghe hàng đợi' khỏi Nhân sự (tự động)")
        done.append(gid)
    return done
